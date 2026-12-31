"""Offline tests for the AI team / model fixes: free transfers through a chip week, chips at the end of a half, the Wildcard horizon, the captain
review, real starts, the shared fitness fade, the correction on the fully fit player and one figure per signal."""
import copy
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import ai_chips as C
import ai_review
import ai_run
import ai_team as T
import fitness
import learn
import minutes_model
import planner
import start_model
from chips import free_transfer_ledger
from test_ai_chips import _vals
from test_ai_review import _plan


def _boot(els=None):
    now = datetime(2026, 11, 1, tzinfo=timezone.utc)
    pos = [1] * 2 + [2] * 5 + [3] * 5 + [4] * 3
    els = els or [_el(i, p) for i, p in enumerate(pos, start=1)]
    events = [{"id": g, "finished": g <= 8, "data_checked": g <= 8, "deadline_time": (now + timedelta(days=7 * (g - 9) + 3)).strftime("%Y-%m-%dT%H:%M:%SZ")}
              for g in range(1, 39)]
    return now, {"teams": [{"id": t, "short_name": f"T{t}"} for t in range(1, 21)], "elements": els, "events": events}


def _el(i, pos, **kw):
    return {"id": i, "element_type": pos, "team": i, "web_name": f"P{i}", "now_cost": 50, "minutes": 720, "starts": 8, "status": "a", "news": "",
            "chance_of_playing_next_round": None, "chance_of_playing_this_round": None, "expected_goals_per_90": 0.3, "expected_assists_per_90": 0.1,
            "clean_sheets_per_90": 0.2, "expected_goals_conceded_per_90": 1.2, "saves_per_90": 2, "bonus": 4, "defensive_contribution_per_90": 6, "ep_next": None, **kw}


FX = {t: [{"opp": "X", "side": "H", "fdr": 3}] for t in range(1, 21)}


class FreeTransfersAfterAChip(unittest.TestCase):
    # entry 1360999 in 2026-27, FPL's own (event, event_transfers, event_transfers_cost); Free Hit GW4, Wildcard GW6
    MADE = {1: 0, 2: 0, 3: 2, 4: 0, 5: 0, 6: 0, 7: 0, 8: 1, 9: 2, 10: 2, 11: 1, 12: 1, 13: 1, 14: 1, 15: 1, 16: 2, 17: 1, 18: 0}

    def test_ledger_reproduces_the_hit_fpl_charged(self):
        """FPL charged 4 points in GW16 only: had a chip week added a transfer as well, two moves would have been free there."""
        rows, _ = free_transfer_ledger({"current": [{"event": g, "event_transfers": n} for g, n in self.MADE.items()],
                                        "chips": [{"name": "freehit", "event": 4}, {"name": "wildcard", "event": 6}]})
        self.assertEqual({r["gw"]: 4 * r["hit"] for r in rows if r["hit"]}, {16: 4})

    def _next_ft(self, chip, ft):
        now, boot = _boot()
        ids = list(range(1, 16))
        plan = {"gw": 8, "locked": True, "locked_at": "x", "squad": [{"id": i, "name": f"P{i}", "pos": T.POS[boot["elements"][i - 1]["element_type"]], "xp": 1.0} for i in ids],
                "xi": [1, 3, 4, 5, 8, 9, 10, 11, 13, 14, 15], "bench": [2, 6, 7, 12], "captain": 13, "vice": 8, "buys": {str(i): 5.0 for i in ids}, "bank": 0.0,
                "ft_before": ft, "ft_after": ft, "chip": chip, "hit_cost": 0, "transfers": []}
        state = {"version": T.VERSION, "start_gw": 7, "budget": 100.0, "bank": 0.0, "ft": ft, "squad": ids, "buys": plan["buys"], "plan": plan, "history": {}, "changes": [],
                 "chips_used": {"wildcard": 1, "freehit": 1, "bboost": 1, "3xc": 1}}
        ctx = {"now": now, "boot": boot, "deadline_state": {"next_gw": 9, "locked_gw": 8}, "fix_scan": lambda g: FX, "live": lambda g: {}}
        return T.update(state, ctx)["ft"]

    def test_ai_keeps_what_it_had_and_gains_none(self):
        self.assertEqual(self._next_ft("freehit", 3), 3)
        self.assertEqual(self._next_ft("wildcard", 5), 5)
        self.assertEqual(self._next_ft(None, 3), 4)
        self.assertEqual(self._next_ft("bboost", 3), 4)

    def test_ai_and_ledger_agree(self):
        hist = {"current": [{"event": g, "event_transfers": 0} for g in range(1, 5)], "chips": [{"name": "freehit", "event": 4}]}
        had = free_transfer_ledger({**hist, "current": hist["current"][:3], "chips": []})[1]         # what GW4 started with
        self.assertEqual(free_transfer_ledger(hist)[1], self._next_ft("freehit", had))


class ChipsAtTheEndOfAHalf(unittest.TestCase):
    SQ = list(range(1, 16))

    def decide(self, gw, used, vals):
        return C.decide(self.SQ, {i: 5.0 for i in self.SQ}, 0.0, gw, used, vals)

    def test_two_chips_two_gameweeks_both_get_used(self):
        used = {"wildcard": 6, "freehit": 4}
        now, last = _vals(xp={13: 6.0}), _vals(xp={13: 8.0})
        d = self.decide(18, used, [now, last])
        self.assertEqual(d["chip"], "bboost")                         # the captain's better week is the last one
        self.assertEqual(d["watch"]["3xc"]["plan_gw"], 19)
        self.assertIn("each gets its own", d["reason"])
        self.assertEqual(self.decide(19, {**used, "bboost": 18}, [last])["chip"], "3xc")

    def test_one_chip_with_a_spare_gameweek_still_waits(self):
        d = self.decide(18, {"wildcard": 6, "freehit": 4, "bboost": 1}, [_vals(), _vals()])
        self.assertIsNone(d["chip"])

    def test_assign_drops_the_least_valuable_when_gameweeks_run_out(self):
        self.assertEqual(C.assign({"a": [5], "b": [9], "c": [1]}, 1), {"b": 0})
        self.assertEqual(C.assign({"a": [5, 9], "b": [4, 5]}, 2), {"a": 1, "b": 0})

    def test_only_a_wildcard_looks_past_the_half(self):
        self.assertEqual(C.gws_needed(["freehit"], 18), [18, 19])
        self.assertEqual(C.gws_needed(["wildcard"], 18), list(range(18, 24)))
        self.assertEqual(C.gws_needed(["wildcard", "3xc"], 18), list(range(18, 25)))
        self.assertEqual(C.gws_needed(["wildcard"], 37), [37, 38])

    def test_wildcard_gain_counts_the_weeks_after_the_half_and_scales_the_baseline(self):
        weak = _vals(xp={i: 1.0 for i in range(8, 13)})
        better = {i + 100: {**v, "id": i + 100, "team": v["team"] + 500, "xp": 4.0, "value": 4.0} for i, v in _vals().items()}
        vals = {**weak, **better}
        with mock.patch.object(T, "build_squad", return_value=[i + 100 if 8 <= i <= 12 else i for i in self.SQ]):
            one, _ = C.wc_squad(self.SQ, [vals], 75.0)
            six, _ = C.wc_squad(self.SQ, [vals] * 6, 75.0)
        raw = one + C.WC_BASELINE / 6
        self.assertAlmostEqual(six, raw * sum(C.WC_WEIGHTS) - C.WC_BASELINE)
        self.assertGreater(six, one)


class CaptainReview(unittest.TestCase):
    def test_vice_takeover_is_judged_on_the_vice(self):
        plan = _plan()
        live = {i: {"minutes": 90, "points": 2} for i in range(1, 16)}
        live[8], live[13] = {"minutes": 0, "points": 0}, {"minutes": 90, "points": 12}
        lines = [{"id": i, "mult": 2 if i == 13 else 1} for i in plan["xi"]]
        c = ai_review.review(plan, {"final": True, "lines": lines}, live)["captain"]
        self.assertEqual((c["name"], c["pts"], c["regret"], c["picked"]), ("P13", 12, 0, "P8"))

    def test_stored_reviews_of_an_older_version_are_recomputed_and_keep_the_top_managers(self):
        now, boot = _boot()
        plan = {**_plan(), "locked": True, "buys": {str(i): 5.0 for i in range(1, 16)}, "bank": 0.0, "transfers": [],
                "result": {"final": True, "v": T.RESULT_VERSION, "points": 0, "lines": [{"id": i, "mult": 2 if i == 13 else 1} for i in _plan()["xi"]]}}
        state = {"version": T.VERSION, "start_gw": 7, "budget": 100.0, "bank": 0.0, "ft": 1, "squad": list(range(1, 16)), "buys": plan["buys"], "plan": None, "changes": [],
                 "chips_used": {"wildcard": 1, "freehit": 1, "bboost": 1, "3xc": 1}, "history": {"gw8": plan}, "reviews": {"8": {"captain": {"regret": 99}, "elite": {"n": 50, "agrees": True}}}}
        live = {i: {"minutes": 90, "points": 2} for i in range(1, 16)}
        out = T.update(state, {"now": now, "boot": boot, "deadline_state": {"next_gw": 9, "locked_gw": 8}, "fix_scan": lambda g: FX, "live": lambda g: live})
        r = out["reviews"]["8"]
        self.assertEqual((r["v"], r["captain"]["regret"], r["elite"]["n"]), (ai_review.REVIEW_VERSION, 0, 50))


class RealStarts(unittest.TestCase):
    def test_an_hour_off_the_bench_counts_as_a_start_in_both_models(self):
        """Backtested: reading it as a non-start made both models worse (see start_model.started)."""
        sub, start = [{"min": 70, "starts": 0}] * 3, [{"min": 70, "starts": 1}] * 3
        self.assertEqual(minutes_model.features(5, 700, 12, sub), minutes_model.features(5, 700, 12, start))
        self.assertEqual([start_model.started(x) for x in ({"min": 30, "starts": 0}, {"min": 5, "starts": 1}, {"min": 70}, {"min": 0})], [0, 1, 1, 0])


class Fitness(unittest.TestCase):
    def test_status_n_is_unavailable(self):
        self.assertEqual(fitness.chance({"status": "n"}), (0, "status"))

    def test_fade_is_monotonic_in_fitness_and_distance(self):
        for k in range(6):
            col = [fitness.fade(a, k) for a in (0, .25, .5, .75, 1)]
            self.assertEqual(col, sorted(set(col)))
        for a in (.25, .5, .75):
            self.assertEqual(fitness.fade(a), a)
            row = [fitness.fade(a, k) for k in range(6)]
            self.assertEqual(row, sorted(set(row)))
        self.assertEqual(fitness.fade(0, 5), 0)

    def test_player_values_and_the_planners_use_the_same_curve(self):
        els = [_el(1, 3), _el(2, 3, status="d", chance_of_playing_next_round=75), _el(3, 3, status="d", chance_of_playing_next_round=25)]
        _, boot = _boot(els)
        with mock.patch.object(T, "LEARNED", {}):
            v = T.player_values(boot, FX, FX, 8, fix_third=FX)
            later = [T.player_values(boot, FX, {}, 8, ahead=k) for k in range(3)]
        for i in (1, 2, 3):
            for k, key in enumerate(("xp", "xp2", "xp3")):
                self.assertAlmostEqual(v[i][key], later[k][i]["xp"], places=2)
        for key in ("xp", "xp2", "xp3"):
            self.assertTrue(v[3][key] < v[2][key] < v[1][key])

    def test_no_minutes_no_haul(self):
        self.assertEqual(T.haul_cal(T.haul_chance({"mp": 0.0, "goals": 0, "assists": 0}, "MID"), "MID"), 0.0)


class Correction(unittest.TestCase):
    LINE = {"MID": {"a": 0.684, "b": 0.749, "applied": True}}

    def test_a_doubt_is_the_fit_players_figure_times_his_chance(self):
        with mock.patch.object(T, "LEARNED", self.LINE):
            self.assertAlmostEqual(T.adjust_xp("MID", 1.0, 0.25), 0.25 * T.adjust_xp("MID", 4.0))
            self.assertAlmostEqual(T.adjust_xp("MID", 4.0), 0.684 + 0.749 * 4)

    def test_fringe_players_are_not_lifted_by_the_intercept(self):
        with mock.patch.object(T, "LEARNED", self.LINE):
            self.assertLess(T.adjust_xp("MID", 0.05), 0.08)
            xs = [T.adjust_xp("MID", x / 100) for x in range(0, 300)]
            self.assertEqual(xs, sorted(xs))

    def test_learning_recovers_a_line_defined_on_the_fit_player(self):
        rows = [[i, "MID", av * x, av, av * (0.5 + 0.8 * x)] for i in range(4000) for x, av in [(1 + i % 60 / 10, (1.0, 0.5)[i % 3 == 0])]]
        d = learn.fit({"gws": {"8": {"gw": 8, "graded": True, "cols": ["id", "pos", "xp", "avail", "o_pts"], "rows": rows}}})["per_position"]["MID"]
        self.assertAlmostEqual(d["a_raw"], 0.5, places=2)
        self.assertAlmostEqual(d["b_raw"], 0.8, places=2)


class Signals(unittest.TestCase):
    def test_reasons_shown_are_the_ones_counted(self):
        news = {"agreed": [{"id": 1, "sources": ["a", "b", "c"], "llm": {"verdict": "buy", "confidence": "high"}}],
                "split": [{"id": 1, "sources": ["a"], "llm": {"verdict": "avoid", "confidence": "low"}}]}
        s = ai_run.build_transfer_signals({"teams": [], "elements": []}, news)[1]
        self.assertEqual(len(s["reasons"]), len(s["parts"]))
        self.assertGreater(s["parts"]["news"], 0)
        self.assertIn("buy", s["reasons"][0])


class OneCaptainRule(unittest.TestCase):
    def test_squad_scores_double_the_player_who_wears_the_armband(self):
        ids = list(range(1, 16))
        v = _vals(xp={3: 5.5, 13: 5.0})                          # a defender 0.5 ahead: inside CAPTAIN_DEF_MARGIN
        xi, bench = T.pick_xi(ids, v, "xp")
        want = sum(v[i]["xp"] for i in xi) + 5.0
        cover = T.BENCH_WEIGHT * sum(v[i]["xp"] for i in bench if v[i]["pos"] != "GKP")
        self.assertAlmostEqual(planner.squad_gw_score(ids, v), want + cover)
        self.assertAlmostEqual(T.squad_score(ids, v), want + cover - 0.004 * 75)
        self.assertAlmostEqual(C.xi_total(ids, v), want)


if __name__ == "__main__":
    unittest.main()
