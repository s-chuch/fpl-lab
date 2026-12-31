"""Reviews and grading: the lineup you really picked, equal rules on both sides, doubles match by match, chip weeks, and the players back at the mean."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import fpl_common
import movers
import news_scrape
import pred_track
import rec_log
import refresh
import regression

POS = [1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 1, 2, 3, 4]          # ids 1-11 start (4-4-2), 12-15 bench


def picks(captain=10, vice=9, subs=(), chip=None):
    """FPL's /picks/ after auto-subs: positions and multipliers of each pair already swapped."""
    ps = [{"element": i, "position": i, "multiplier": 1 if i <= 11 else 0, "is_captain": i == captain, "is_vice_captain": i == vice} for i in range(1, 16)]
    by = {p["element"]: p for p in ps}
    by[captain]["multiplier"] = 2
    for out, inn in subs:
        a, b = by[out], by[inn]
        a["position"], b["position"] = b["position"], a["position"]
        if a["is_captain"]:
            by[vice]["multiplier"] = 2
        a["multiplier"], b["multiplier"] = 0, 1
    return {"picks": sorted(ps, key=lambda p: p["position"]), "automatic_subs": [{"element_out": o, "element_in": i} for o, i in subs], "active_chip": chip}


class Audits(unittest.TestCase):
    def audit(self, pk, stats, xp, points):
        boot = {"events": [{"id": 5, "finished": True}], "elements": [{"id": i, "web_name": f"P{i}", "element_type": POS[i - 1]} for i in range(1, 16)]}
        live = {"elements": [{"id": i, "stats": {"minutes": m, "total_points": p}} for i, (m, p) in stats.items()]}
        pk = {**pk, "entry_history": {"points": points}}
        with mock.patch.object(refresh, "get", lambda u: live if "/live/" in u else pk), mock.patch.object(refresh, "_gw_xp", lambda g, raw=False: xp):
            return refresh.build_bench_audit(boot, 1)["gw5"], refresh.build_captain_board(boot, 1)["gw5"]

    def test_as_picked_undoes_auto_subs(self):
        pk = picks(subs=[(3, 13), (6, 14)])
        self.assertEqual([p["element"] for p in fpl_common.as_picked(pk)], list(range(1, 16)))
        self.assertEqual(pk["picks"][12]["element"], 3)                       # the input is left alone
        self.assertEqual({p["element"]: p["multiplier"] for p in fpl_common.as_picked(pk)}[13], 1)

    def test_bench_is_the_one_you_picked_and_process_gets_auto_subs(self):
        stats = {i: (90, 2) for i in range(1, 16)}
        stats[3], stats[13] = (0, 0), (90, 6)
        xp = {i: 5.0 - i / 100 for i in range(1, 16)}                         # the model agrees with your XI
        b, _ = self.audit(picks(subs=[(3, 13)]), stats, xp, 28)
        self.assertEqual([n for n, _ in b["your_bench"]], ["P12", "P13", "P14", "P15"])
        self.assertEqual(b["process"], b["you"])                              # same XI, same rules, same score
        self.assertEqual(b["better_bench"], [])

    def test_hindsight_is_never_below_your_score_when_the_captain_misses(self):
        stats = {i: (90, 5) for i in range(1, 16)}
        stats[10], stats[9] = (0, 0), (90, 12)
        you = 5 * 9 + 12 * 2 + 5
        b, c = self.audit(picks(subs=[(10, 15)]), stats, {i: 4.0 for i in range(1, 16)}, you)
        self.assertGreaterEqual(b["hindsight"], you)
        self.assertEqual(c["effective"], "P9")

    def test_captain_options_are_players_who_could_wear_the_armband(self):
        stats = {i: (90, 2) for i in range(1, 16)}
        stats[3], stats[13] = (0, 0), (90, 15)
        xp = {i: 4.0 for i in range(1, 16)}
        xp[13] = 9.0
        _, c = self.audit(picks(subs=[(3, 13)]), stats, xp, 41)
        self.assertNotEqual(c["process_pick"][0], "P13")
        self.assertNotEqual(c["best"][0], "P13")

    def test_corrected_xp_is_preferred(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "player_log.json").write_text(json.dumps({"gws": {"5": {"cols": ["id", "xp", "xp_adj"], "rows": [[1, 5.0, 4.0]]}, "4": {"cols": ["id", "xp"], "rows": [[1, 5.0]]}}}))
            with mock.patch.object(refresh, "ROOT", Path(d)):
                self.assertEqual((refresh._gw_xp(5), refresh._gw_xp(5, raw=True), refresh._gw_xp(4)), ({1: 4.0}, {1: 5.0}, {1: 5.0}))
        self.assertEqual(pred_track.PLAYER_COLS[-1], "xp_adj")


class Movers(unittest.TestCase):
    def test_a_rise_is_measured_before_the_correction(self):
        boot = {"total_players": 1000, "elements": [{"id": 1, "selected_by_percent": "10"}]}
        v = {1: {"id": 1, "name": "A", "club": "X", "pos": "MID", "cost": 8.0, "xp": 4.6, "xp_raw": 5.4}}
        r = movers.build(boot, v, [], [], 9, {1: 4.5}, 7)["rising"][0]
        self.assertEqual((r["rise"], r["before"]), (0.9, 3.7))
        self.assertEqual(movers.build(boot, v, [], [], 9, {1: 4.7}, 7)["rising"], [])


class Doubles(unittest.TestCase):
    def live(self, mins, dc_total, earned=(), starts=2):
        ex = [{"fixture": n, "stats": [{"identifier": "minutes", "value": m}] + ([{"identifier": "defensive_contribution", "value": earned[n]}] if n < len(earned) and earned[n] else [])} for n, m in enumerate(mins)]
        return {"id": 1, "stats": {"minutes": sum(mins), "defensive_contribution": dc_total, "starts": starts}, "explain": ex}

    def test_defcon_needs_one_match(self):
        el = {1: {"id": 1, "element_type": 2, "team": 1}}
        hit = lambda x: pred_track.grade_pick("defcon", {"id": 1}, {1: pred_track.match_stats(x, el[1])}, [], el)["hit"]
        self.assertFalse(hit(self.live([90, 90], 12)))
        self.assertTrue(hit(self.live([90, 90], 14, [11, 0])))
        self.assertTrue(hit(self.live([90], 12)))                             # one match: FPL's figure as it is

    def test_rotation_in_either_match(self):
        g = lambda x: pred_track.grade_rotation({"id": 1}, {1: pred_track.match_stats(x, {"element_type": 3})})["hit"]
        self.assertTrue(g(self.live([45, 45], 0)))
        self.assertTrue(g(self.live([90, 20], 0, starts=1)))
        self.assertFalse(g(self.live([90, 70], 0)))
        self.assertFalse(g(self.live([90], 0, starts=1)))


class ChipWeeks(unittest.TestCase):
    def test_no_chip_week_counts(self):
        for chip, counts in ((None, True), ("bboost", False), ("3xc", False), ("wildcard", False), ("freehit", False)):
            self.assertEqual(rec_log._counts({"score": {"chip": {"you": chip}}}), counts, chip)


class BackAtTheMean(unittest.TestCase):
    def test_flagged_players_beyond_the_cap_are_still_measured(self):
        n = regression.MAX_TRACKED + 5
        boot = {"teams": [{"id": 1, "short_name": "AAA"}], "elements": [{"id": i, "web_name": f"P{i}", "team": 1, "element_type": 4, "selected_by_percent": "1"} for i in range(1, n + 1)]}
        def hist(i):       # 1..n-1 stay 4 goals ahead; the last one was 3 ahead and came back
            goals = [2, 2, 0, 0, 0, 0] if i < n else [2, 1, 0, 0, 0, 0]
            return [{"round": g, "goals_scored": v, "assists": 0, "expected_goals": "0" if i < n or g < 3 else "0.7", "expected_assists": "0", "minutes": 90} for g, v in enumerate(goals, 1)]
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "log.json"
            log.write_text(json.dumps({"flagged": {str(i): {"flag_gw": 2, "side": "over", "name": f"P{i}"} for i in range(1, n + 1)}}))
            out = regression.build_regression(boot, {"rows": []} | {"top_over": [{"name": "P1", "club": "AAA"}]}, lambda u: {"history": hist(int(u.rstrip("/").split("/")[-1]))}, 6, log_path=log)
            saved = json.loads(log.read_text())["flagged"]
        self.assertEqual(len(out["rows"]), regression.MAX_TRACKED)
        self.assertEqual([r["name"] for r in out["rows"] if r["status"] == "back"], [f"P{n}"])
        self.assertEqual(saved[str(n)]["back_gw"], 6)
        self.assertIn("P1", [r["name"] for r in out["rows"]])


class PageFetches(unittest.TestCase):
    NOW = datetime(2026, 12, 31, tzinfo=timezone.utc)

    def test_sites_take_turns(self):
        arts = [{"source": "Scout", "pub_date": 1, "n": 0}] + [{"source": "Fix", "n": i} for i in range(4)] + [{"source": "Hub", "n": i} for i in range(2)]
        self.assertEqual([(a["source"], a["n"]) for a in news_scrape.share_budget(arts)], [("Scout", 0), ("Fix", 0), ("Hub", 0), ("Fix", 1), ("Hub", 1), ("Fix", 2), ("Fix", 3)])

    def test_other_seasons(self):
        f = lambda u: news_scrape.other_season("https://x.com" + u, self.NOW)
        self.assertTrue(f("/blog/fpl-top-50-tips-25-26"))
        self.assertTrue(f("/a/fpl-guide-2025-26"))
        for u in ("/articles/team-gameweek-19-article-26-27", "/fpl-gw18-tips-2026-27", "/2026/12/31/post", "/2026-12-31-news", "/top-10-11-picks", "/plain"):
            self.assertFalse(f(u), u)
