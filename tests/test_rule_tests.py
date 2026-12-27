"""Decision log Form / Fixtures hindsight rules (rule_tests.py): offline, FPL calls mocked."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ai_team
import rule_tests as rt

DEADLINE = "2026-10-10T12:00:00Z"


def mk(kick, pts, rnd=1, fixture=1, home=True, mins=90):
    return {"kickoff_time": kick, "total_points": pts, "minutes": mins, "round": rnd, "fixture": fixture, "was_home": home}


class FormWindow(unittest.TestCase):
    def test_boundaries(self):
        h = [mk("2026-09-10T12:00:00Z", 10),    # exactly 30 days before: in
             mk("2026-09-10T11:59:59Z", 100),   # a second earlier: out of the window (still season points)
             mk("2026-10-01T15:00:00Z", 2),
             mk(DEADLINE, 50)]                   # kickoff == deadline: excluded
        f, season = rt.form_before(h, DEADLINE)
        self.assertEqual(f, 6.0)
        self.assertEqual(season, 112)

    def test_no_match_is_zero_and_zero_minutes_counts(self):
        self.assertEqual(rt.form_before([], DEADLINE), (0.0, 0))
        self.assertEqual(rt.form_before([mk("2026-10-01T15:00:00Z", 6), mk("2026-10-04T15:00:00Z", 0, mins=0)], DEADLINE)[0], 3.0)

    def test_bad_kickoff_is_ignored(self):
        self.assertEqual(rt.form_before([{"kickoff_time": None, "total_points": 9}, mk("2026-10-01T15:00:00Z", 4)], DEADLINE), (4.0, 4))


class Ease(unittest.TestCase):
    def test_single_double_blank(self):
        self.assertEqual(rt.ease([{"fdr": 2}]), 4.0)
        self.assertEqual(rt.ease([{"fdr": 2}, {"fdr": 5}]), 5.0)          # a double adds both
        self.assertEqual(rt.ease([]), 0.0)                                 # a blank is worth nothing
        self.assertEqual(rt.ease([{"fdr": None}]), 3.0)

    def test_round_fixtures_uses_the_right_side(self):
        fx = {7: {"team_h_difficulty": 2, "team_a_difficulty": 4}}
        h = [mk("x", 0, rnd=3, fixture=7, home=True), mk("x", 0, rnd=3, fixture=7, home=False), mk("x", 0, rnd=4, fixture=7)]
        self.assertEqual([f["fdr"] for f in rt.round_fixtures(h, 3, fx)], [2, 4])


def squad15():
    spec = [("G1", "GKP"), ("D1", "DEF"), ("D2", "DEF"), ("D3", "DEF"), ("M1", "MID"), ("M2", "MID"), ("M3", "MID"), ("M4", "MID"),
            ("F1", "FWD"), ("F2", "FWD"), ("F3", "FWD"),
            ("G2", "GKP"), ("D4", "DEF"), ("M5", "MID"), ("D5", "DEF")]
    return [{"id": n + 1, "pos": p, "name": nm} for n, (nm, p) in enumerate(spec)]


def real_plan(**kw):
    sq = squad15()
    ids = [p["id"] for p in sq]
    return {"squad": sq, "xi": ids[:11], "bench": ids[11:], "captain": ids[8], "vice": ids[4], "chip": None, "hit_cost": 0, **kw}


POS = {p["id"]: p["pos"] for p in squad15()}


class RulePlans(unittest.TestCase):
    def keys(self, over=None, **_):
        k = {i: 1.0 for i in POS}
        k.update(over or {})
        return k

    def test_legal_xi_and_bench_order(self):
        # D4 (13) and M5 (14) are the best two in form but D5 (15) is the worst; G2 is a keeper with a huge key
        k = self.keys({13: 9.0, 14: 8.0, 12: 99.0, 2: 0.1, 3: 0.2, 11: 0.3, 10: 0.0})
        plans = rt.rule_plans(real_plan(), k, POS)
        p = plans["both"]
        self.assertEqual(len(p["xi"]), 11)
        self.assertEqual(sum(1 for i in p["xi"] if POS[i] == "GKP"), 1)
        self.assertTrue(ai_team._valid_formation(p["xi"], POS))
        self.assertEqual(POS[p["bench"][0]], "GKP")                     # the spare keeper is always first on the bench
        self.assertEqual(p["xi"][0], 12)                                # the better keeper starts
        self.assertEqual(set(p["xi"]) | set(p["bench"]), set(POS))
        self.assertIn(13, p["xi"])
        self.assertEqual(p["captain"], 12)                              # best key in the rule XI wears the armband
        out = [i for i in p["bench"] if POS[i] != "GKP"]
        self.assertEqual(out, sorted(out, key=lambda i: -k[i]))        # outfield bench best first

    def test_ties_change_nothing(self):
        plans = rt.rule_plans(real_plan(), self.keys(), POS)
        real = real_plan()
        for v in ("both", "bench", "captain"):
            self.assertEqual(set(plans[v]["xi"]), set(real["xi"]))
            self.assertEqual(plans[v]["bench"], real["bench"])
            self.assertEqual((plans[v]["captain"], plans[v]["vice"]), (real["captain"], real["vice"]))

    def test_bench_variant_keeps_a_captain_who_stays_and_replaces_one_who_is_benched(self):
        stay = rt.rule_plans(real_plan(), self.keys({10: 3.0}), POS)["bench"]
        self.assertEqual(stay["captain"], 9)                            # real captain F1 still starts
        k = self.keys({9: -5.0, 10: 3.0, 5: 2.0, 15: 2.5})
        pl = rt.rule_plans(real_plan(), k, POS)
        self.assertNotIn(9, pl["bench"]["xi"])                           # the captain is benched by the rule
        self.assertEqual(pl["bench"]["captain"], 10)
        self.assertNotEqual(pl["bench"]["vice"], pl["bench"]["captain"])
        self.assertIn(pl["bench"]["vice"], pl["bench"]["xi"])
        self.assertEqual(pl["captain"]["xi"], real_plan()["xi"])        # captain only never moves players
        self.assertEqual(pl["captain"]["captain"], 10)

    def test_bench_boost_armband_goes_to_the_best_of_fifteen(self):
        k = self.keys({14: 5.0})
        plans = rt.rule_plans(real_plan(chip="bboost"), k, POS)
        self.assertEqual(plans["both"]["captain"], 14)
        self.assertEqual(plans["captain"]["captain"], 14)


class Scoring(unittest.TestCase):
    def live(self, pts, mins=None):
        return {i: {"points": pts.get(i, 2), "minutes": (mins or {}).get(i, 90)} for i in POS}

    def test_hand_worked_week_with_triple_captain_and_hit(self):
        # F1 (id 9, the real captain) scores 9, F2 (id 10) scores 7, everybody else 2. The rules want F1 benched and F2 captain.
        live = self.live({9: 9, 10: 7})
        k = {i: 1.0 for i in POS}
        k.update({9: -1.0, 10: 5.0})
        real = real_plan(chip="3xc", hit_cost=4)
        # real XI = ids 1-11: 9 players x 2 + 9 + 7 = 34; Triple Captain on F1 adds 2 x 9; the hit takes 4
        self.assertEqual(ai_team.score_plan(real, live, True)["points"], 34 + 18 - 4)
        res, plans = rt.score_week(real, k, POS, live)
        # captain only: F2 trebled instead of F1: 34 + 2 x 7 - 4
        self.assertEqual(res["captain"], 44)
        # the rule XI is ids 1-8, 10, 11, 13 (F1 and F3-less bench swap): 8 x 2 + 7 + 2 + 2 = 27, F2 trebled +14, hit -4
        self.assertEqual(sorted(plans["both"]["xi"]), [1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 13])
        self.assertEqual(res["both"], 27 + 14 - 4)
        self.assertEqual(res["bench"], res["both"])       # F1 is benched, so even the bench variant has to move the armband to F2

    def test_bench_boost_week(self):
        live = self.live({14: 8, 9: 3})
        k = {i: 1.0 for i in POS}
        k[14] = 6.0                                       # M5 sits on the real bench
        real = real_plan(chip="bboost")
        res, _ = rt.score_week(real, k, POS, live)
        total = 13 * 2 + 8 + 3                            # all fifteen score: 37
        self.assertIsNone(res["bench"])
        self.assertEqual(res["both"], res["captain"])
        self.assertEqual(res["captain"], total + 8)       # the armband goes to the best of fifteen, even from the bench
        self.assertEqual(ai_team.score_plan(rt.scoring_plan(real), live, True)["points"], total + 3)   # real captain F1 (3) doubled

    def test_vice_takes_over_when_the_rule_captain_did_not_play(self):
        live = self.live({9: 0}, mins={9: 0})
        k = {i: 1.0 for i in POS}
        k.update({9: 5.0, 5: 3.0})                        # the rule captains F1 (blank), vice M1
        res, plans = rt.score_week(real_plan(), k, POS, live)
        self.assertEqual((plans["captain"]["captain"], plans["captain"]["vice"]), (9, 5))
        # F1 is auto-subbed for D4 (2), the vice M1 takes the armband: ten others x 2 + D4 2 + M1's extra 2
        self.assertEqual(res["captain"], 24)


class Totals(unittest.TestCase):
    def test_none_weeks_are_left_out_of_a_variant(self):
        ws = [{"gw": 1, "you": 50, "both": 60, "bench": None, "captain": 50}, {"gw": 2, "you": 50, "both": 40, "bench": 50, "captain": 55}]
        t = rt.totals(ws)
        self.assertEqual((t["bench"]["n"], t["both"]["n"]), (1, 2))
        self.assertEqual((t["both"]["better"], t["both"]["worse"], t["both"]["diff"]), (1, 1, 0))
        self.assertEqual((t["captain"]["better"], t["captain"]["same"]), (1, 1))
        self.assertFalse(t["enough"])


# -- build() with a fake FPL ---------------------------------------------------------------------------------------------------------------
def boot(finished=(1, 2)):
    els = [{"id": p["id"], "web_name": p["name"], "element_type": {"GKP": 1, "DEF": 2, "MID": 3, "FWD": 4}[p["pos"]], "team": 1} for p in squad15()]
    ev = [{"id": g, "finished": g in finished, "data_checked": g in finished, "deadline_time": f"2026-0{g + 7}-10T12:00:00Z"} for g in (1, 2, 3)]
    return {"elements": els, "events": ev, "teams": [{"id": 1, "short_name": "AAA"}]}


class FakeFpl:
    def __init__(self, actual=None, fail=()):
        self.calls = []
        self.actual = actual or {}
        self.fail = set(fail)

    def __call__(self, url):
        self.calls.append(url)
        if any(f in url for f in self.fail):
            raise OSError("down")
        if "/picks/" in url:
            g = int(url.split("/event/")[1].split("/")[0])
            sq = squad15()
            picks = [{"element": p["id"], "position": n + 1, "is_captain": p["id"] == 9, "is_vice_captain": p["id"] == 5} for n, p in enumerate(sq)]
            return {"picks": picks, "active_chip": None, "entry_history": {"points": self.actual.get(g, 22), "event_transfers_cost": 0}}
        if "/live/" in url:
            return {"elements": [{"id": i, "stats": {"minutes": 90, "total_points": 2}} for i in POS]}
        if "/element-summary/" in url:
            g = int(url.split("/")[-2])
            return {"history": [mk(f"2026-0{m}-0{3 + g % 5}T15:00:00Z", g, rnd=m - 7, fixture=m) for m in (8, 9)]}
        if url.endswith("/fixtures/"):
            return [{"id": 8, "team_h_difficulty": 2, "team_a_difficulty": 4}, {"id": 9, "team_h_difficulty": 3, "team_a_difficulty": 3}]
        raise AssertionError(url)


class Build(unittest.TestCase):
    ACTUAL = {1: 22 + 9 + 0, 2: 31}                # real week: ten at 2 + captain 9 doubled = 20 + 9... computed below

    def engine(self):
        live = {i: {"minutes": 90, "points": 2} for i in POS}
        return ai_team.score_plan(real_plan(), live, True)["gross"]

    def test_week_is_scored_and_engine_check_passes(self):
        e = self.engine()
        fpl = FakeFpl({1: e, 2: e})
        r = rt.build(boot(), 1, None, fpl)
        self.assertEqual(r["skipped"], [])
        for k in ("form", "fixtures"):
            self.assertEqual([w["gw"] for w in r[k]["weeks"]], [1, 2])
            self.assertEqual(r[k]["weeks"][0]["you"], e)
        self.assertEqual(r["v"], rt.RULE_TESTS_VERSION)

    def test_engine_mismatch_skips_the_week_with_a_reason(self):
        e = self.engine()
        r = rt.build(boot(), 1, None, FakeFpl({1: e + 5, 2: e}))
        self.assertEqual([s["gw"] for s in r["skipped"]], [1])
        self.assertIn(f"gives {e}", r["skipped"][0]["why"])
        self.assertIn(f"says {e + 5}", r["skipped"][0]["why"])
        self.assertEqual([w["gw"] for w in r["form"]["weeks"]], [2])

    def test_hit_is_taken_off_fpl_gross_points(self):
        e = self.engine()
        fpl = FakeFpl({1: e, 2: e})
        orig = fpl.__call__
        def with_hit(url):
            out = orig(url)
            if "/picks/" in url and "/event/1/" in url:
                out["entry_history"]["event_transfers_cost"] = 4
            return out
        r = rt.build(boot(finished=(1,)), 1, None, with_hit)
        self.assertEqual(r["form"]["weeks"][0]["you"], e - 4)
        self.assertEqual(r["form"]["weeks"][0]["hits"], 4)

    def test_unavailable_data_is_skipped_for_retry(self):
        e = self.engine()
        r = rt.build(boot(finished=(1,)), 1, None, FakeFpl({1: e}, fail=("/live/",)))
        self.assertEqual(len(r["skipped"]), 1)
        self.assertTrue(r["skipped"][0].get("retry"))
        # the next run tries again, and succeeds
        r2 = rt.build(boot(finished=(1,)), 1, r, FakeFpl({1: e}))
        self.assertEqual(r2["skipped"], [])
        self.assertEqual(len(r2["form"]["weeks"]), 1)

    def test_stored_weeks_are_carried_forward_without_fetching(self):
        e = self.engine()
        first = rt.build(boot(finished=(1,)), 1, None, FakeFpl({1: e}))
        fpl = FakeFpl({1: e, 2: e})
        r = rt.build(boot(finished=(1, 2)), 1, first, fpl)
        self.assertEqual([w["gw"] for w in r["fixtures"]["weeks"]], [1, 2])
        self.assertFalse([c for c in fpl.calls if "/event/1/" in c])    # GW1 picks / live are not fetched again
        self.assertEqual(sum("/element-summary/" in c for c in fpl.calls), 15)
        again = FakeFpl()
        r3 = rt.build(boot(finished=(1, 2)), 1, r, again)
        self.assertEqual(again.calls, [])                              # nothing new: no request at all
        self.assertEqual(r3["form"], r["form"])

    def test_permanent_skip_is_kept_and_not_refetched(self):
        e = self.engine()
        r = rt.build(boot(finished=(1,)), 1, None, FakeFpl({1: e + 1}))
        fpl = FakeFpl({1: e})
        r2 = rt.build(boot(finished=(1,)), 1, r, fpl)
        self.assertEqual(fpl.calls, [])
        self.assertEqual(len(r2["skipped"]), 1)

    def test_version_bump_recomputes(self):
        e = self.engine()
        first = rt.build(boot(finished=(1,)), 1, None, FakeFpl({1: e}))
        old = {**first, "v": rt.RULE_TESTS_VERSION - 1}
        fpl = FakeFpl({1: e})
        r = rt.build(boot(finished=(1,)), 1, old, fpl)
        self.assertTrue([c for c in fpl.calls if "/picks/" in c])
        self.assertEqual(r["v"], rt.RULE_TESTS_VERSION)


if __name__ == "__main__":
    unittest.main()
