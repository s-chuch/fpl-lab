"""Clean-sheet level (v1.5.0): the FDR clean-sheet chance is calibrated, its effects stay local, and learned.json / player_log rows saved at the
old level cannot leak into the new model (MODEL_TAG)."""
import unittest
from datetime import datetime, timezone

import ai_team
import learn
import pred_track

try:
    import numpy  # noqa: F401
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False

# (clean sheets, team-matches) by FPL difficulty 1..5, GW6+ of 2023-24, 2024-25 and 2025-26 (calibrate_cs_level.py)
BY_FDR = {1: (44, 100), 2: (150, 529), 3: (199, 843), 4: (45, 328), 5: (16, 182)}
OLD = (0.40, 0.07, (0.08, 0.60))


def chance(params, fdr):
    base, slope, (lo, hi) = params
    return max(lo, min(hi, base - slope * (fdr - 3)))


def brier(params):
    tot = n = 0
    for fdr, (cs, m) in BY_FDR.items():
        p = chance(params, fdr)
        tot += cs * (1 - p) ** 2 + (m - cs) * p ** 2
        n += m
    return tot / n


def _el(pos_type, **kw):
    el = {"element_type": pos_type, "minutes": 1800, "expected_goals_per_90": 0.05, "expected_assists_per_90": 0.05, "clean_sheets_per_90": 0.3,
          "expected_goals_conceded_per_90": 1.0, "saves_per_90": 0.0, "defensive_contribution_per_90": 8.0, "bonus": 6}
    el.update(kw)
    return el


class Level(unittest.TestCase):
    NEW = (ai_team.FDR_CS_BASE, ai_team.FDR_CS_SLOPE, ai_team.FDR_CS_RANGE)

    def test_neutral_fixture_is_the_league_rate_not_forty_percent(self):
        league = sum(c for c, _ in BY_FDR.values()) / sum(m for _, m in BY_FDR.values())     # 0.229
        self.assertAlmostEqual(chance(self.NEW, 3), league, delta=0.03)
        self.assertGreater(chance(OLD, 3), 0.35)

    def test_mean_chance_matches_the_actual_rate(self):
        n = sum(m for _, m in BY_FDR.values())
        actual = sum(c for c, _ in BY_FDR.values()) / n
        mean = lambda p: sum(chance(p, f) * m for f, (_, m) in BY_FDR.items()) / n
        self.assertAlmostEqual(mean(self.NEW), actual, delta=0.01)
        self.assertGreater(mean(OLD) - actual, 0.15)

    def test_each_difficulty_is_closer_and_brier_falls(self):
        for fdr, (cs, m) in BY_FDR.items():
            self.assertLess(abs(chance(self.NEW, fdr) - cs / m), abs(chance(OLD, fdr) - cs / m) - 0.03, fdr)
        self.assertLess(brier(self.NEW), brier(OLD) - 0.02)

    def test_harder_fixture_never_raises_the_chance_and_range_holds(self):
        vals = [chance(self.NEW, f) for f in (1, 2, 3, 4, 5)]
        self.assertEqual(vals, sorted(vals, reverse=True))
        lo, hi = ai_team.FDR_CS_RANGE
        self.assertTrue(all(lo <= v <= hi for v in vals))
        self.assertTrue(all(lo <= chance(self.NEW, f) <= hi for f in (0, 9)))


class Downstream(unittest.TestCase):
    def _with(self, params, fn):
        keep = (ai_team.FDR_CS_BASE, ai_team.FDR_CS_SLOPE, ai_team.FDR_CS_RANGE)
        ai_team.FDR_CS_BASE, ai_team.FDR_CS_SLOPE, ai_team.FDR_CS_RANGE = params
        try:
            return fn()
        finally:
            ai_team.FDR_CS_BASE, ai_team.FDR_CS_SLOPE, ai_team.FDR_CS_RANGE = keep

    def test_clean_sheet_term_moves_defenders_and_keepers_more_than_midfielders_and_not_forwards(self):
        fx = [{"fdr": 3, "opp": "X", "side": "H"}]
        delta = {}
        for name, t in (("GKP", 1), ("DEF", 2), ("MID", 3), ("FWD", 4)):
            el = _el(t)
            new = ai_team.model_xp(el, fx, 20, None, None)
            old = self._with(OLD, lambda: ai_team.model_xp(el, fx, 20, None, None))
            delta[name] = old - new
        self.assertGreater(delta["MID"], 0)
        self.assertGreater(delta["DEF"], 3 * delta["MID"])
        self.assertAlmostEqual(delta["GKP"], delta["DEF"], delta=0.02)
        self.assertAlmostEqual(delta["FWD"], 0.0, places=9)
        # a full-time regular loses 0.5 x (0.40 - 0.23) x 4 points = about 0.34 at a neutral fixture
        self.assertAlmostEqual(delta["DEF"], 0.5 * (0.40 - ai_team.FDR_CS_BASE) * ai_team.CS_PTS["DEF"], delta=0.05)

    def test_outlook_clean_sheet_chance_follows_the_level(self):
        fx = [{"fdr": 3, "opp": "X", "side": "H"}]
        el = _el(2)
        new = ai_team.model_outlook(el, fx, 20)["cs"]
        old = self._with(OLD, lambda: ai_team.model_outlook(el, fx, 20)["cs"])
        self.assertLess(new, old)
        self.assertAlmostEqual(new, 0.5 * 0.3 + 0.5 * chance((ai_team.FDR_CS_BASE, ai_team.FDR_CS_SLOPE, ai_team.FDR_CS_RANGE), 3), delta=0.01)

    def test_odds_still_blend_half_and_half(self):
        el = _el(2)
        fx = [{"fdr": 3, "opp": "X", "side": "H", "cs": 0.40}]
        no = [{"fdr": 3, "opp": "X", "side": "H"}]
        a = ai_team.model_outlook(el, fx, 20)["cs"]
        b = ai_team.model_outlook(el, no, 20)["cs"]
        self.assertAlmostEqual(a - b, 0.5 * 0.5 * (0.40 - chance((ai_team.FDR_CS_BASE, ai_team.FDR_CS_SLOPE, ai_team.FDR_CS_RANGE), 3)), delta=1e-6)

    def test_haul_calibration_still_holds_at_the_new_level(self):
        # backtest (calibrate_upside.haul_fit run at the new level): calibrated mean haul chance vs actual rate for players rated 3+ xP
        for pos, raw_mean, actual in (("MID", 0.089, 0.103), ("FWD", 0.091, 0.102), ("DEF", 0.078, 0.059)):
            self.assertAlmostEqual(ai_team.haul_cal(raw_mean, pos), actual, delta=0.008, msg=pos)


class ModelTag(unittest.TestCase):
    def _log(self, tag, n=200, slope=0.6):
        cols = ["id", "pos", "xp", "o_min", "o_pts"]
        rows = [[i, pos, 1 + (i % 7), 90, slope * (1 + (i % 7))] for pos in learn.POSITIONS for i in range(n)]
        g = {"gw": 8, "graded": True, "cols": cols, "rows": rows}
        if tag:
            g["model"] = tag
        return {"gws": {"8": g}}

    def test_untagged_rows_are_not_fitted_under_a_tag(self):
        d = learn.fit(self._log(None), model=ai_team.MODEL_TAG)
        self.assertFalse(d["applied"])
        self.assertTrue(all(r["n"] == 0 for r in d["per_position"].values()))
        self.assertEqual(d["skipped"]["gws"], [8])
        self.assertEqual(d["skipped"]["rows"], 800)
        self.assertEqual(d["model"], ai_team.MODEL_TAG)

    def test_current_tag_rows_are_fitted(self):
        d = learn.fit(self._log(ai_team.MODEL_TAG), model=ai_team.MODEL_TAG)
        self.assertTrue(d["applied"])
        self.assertEqual(d["skipped"]["gws"], [])

    def test_other_tag_is_excluded_and_mixed_logs_use_only_the_new_rows(self):
        old = self._log("m1")
        new = self._log(ai_team.MODEL_TAG, slope=1.0)
        mixed = {"gws": {"8": old["gws"]["8"], "9": {**new["gws"]["8"], "gw": 9}}}
        d = learn.fit(mixed, model=ai_team.MODEL_TAG)
        self.assertEqual(d["gws"], [9])
        self.assertAlmostEqual(d["per_position"]["DEF"]["b_raw"], 1.0, places=2)

    def test_no_model_means_no_filter_for_plain_callers(self):
        self.assertTrue(learn.fit(self._log(None))["applied"])

    def test_update_writes_the_tag(self):
        import json, tempfile, pathlib
        with tempfile.TemporaryDirectory() as t:
            p = pathlib.Path(t) / "learned.json"
            learn.update(self._log(ai_team.MODEL_TAG), path=p)
            self.assertEqual(json.loads(p.read_text())["model"], ai_team.MODEL_TAG)

    def test_player_record_tags_the_gameweek_and_never_retags_a_graded_one(self):
        now = datetime.now(timezone.utc)
        pl = pred_track.player_record({}, 19, [[1]], now, model="m2")
        self.assertEqual(pl["gws"]["19"]["model"], "m2")
        pl["gws"]["19"]["graded"] = True
        pred_track.player_record(pl, 19, [[2]], now, model="m3")
        self.assertEqual(pl["gws"]["19"]["model"], "m2")
        self.assertNotIn("model", pred_track.player_record({}, 5, [], now)["gws"]["5"])

    def test_old_learned_file_keeps_the_bridge_but_not_the_captain_pool_shift(self):
        doc = {"model": "m1", "per_position": {"DEF": {"a": 0.4, "b": 0.8, "applied": True}}, "factors": {"rest": {"applied": True, "factor": 0.9}},
               "top": {"applied": True, "shift": -1}, "elite": {"own_applied": True}, "transfers": {"applied": True, "mult": 1.2}, "start": {"50": {"mult": 1.1}}}
        out = ai_team._for_this_model(doc)
        self.assertNotIn("top", out)                              # a level shift for xp >= 5
        for k in ("per_position", "factors", "elite", "transfers", "start"):
            self.assertIn(k, out)                                 # bridge until current-tag rows exist; ratios do not depend on the level
        self.assertIs(ai_team._for_this_model({**doc, "model": ai_team.MODEL_TAG})["top"], doc["top"])
        self.assertEqual(ai_team._for_this_model({}), {})


class PredictionScale(unittest.TestCase):
    """The Predictions clean-sheet scale (0.88 at the old level) must not be applied on top of the new, already lower probabilities."""

    def _log(self, tags, raw=50, hit_rate=0.4):
        gws = {}
        for i, tag in enumerate(tags):
            picks = [{"club": f"C{j}", "p": raw, "raw": raw} for j in range(10)]
            res = [{"hit": j < round(10 * hit_rate)} for j in range(10)]
            g = {"gw": 8 + i, "graded": True, "picks": {"clean_sheets": picks, "goals": picks}, "results": {"clean_sheets": res, "goals": res}}
            if tag:
                g["model"] = tag
            gws[str(8 + i)] = g
        return {"gws": gws}

    def test_old_level_picks_do_not_scale_the_new_level(self):
        log = self._log([None] * 6)                                  # six untagged (m1) gameweeks: 60 picks, hit 40% of a 50% forecast
        self.assertLess(pred_track.calibration(log)["clean_sheets"]["scale"], 0.95)            # without a model: the old behaviour
        cal = pred_track.calibration(log, ai_team.MODEL_TAG)
        self.assertEqual(cal["clean_sheets"]["scale"], 1.0)
        self.assertEqual(cal["clean_sheets"]["n"], 60)               # the record still counts them
        self.assertLess(cal["goals"]["scale"], 0.95)                  # goals do not depend on the clean-sheet level: still learned from all picks

    def test_scale_resumes_from_current_model_picks(self):
        log = self._log([None] * 6 + [ai_team.MODEL_TAG] * 3, raw=40, hit_rate=0.4)
        cal = pred_track.calibration(log, ai_team.MODEL_TAG)["clean_sheets"]
        self.assertGreater(cal["scale"], 0.98)                       # 30 current picks that hit as forecast: scale about 1, not the 0.8 of the old rows
        self.assertLess(cal["scale"], 1.02)
        self.assertEqual(pred_track.scales(log, ai_team.MODEL_TAG)["clean_sheets"], cal["scale"])

    def test_record_tags_the_gameweek(self):
        log = pred_track.record({}, 19, {"clean_sheets": []}, datetime.now(timezone.utc), model="m2")
        self.assertEqual(log["gws"]["19"]["model"], "m2")


@unittest.skipUnless(HAVE_NUMPY, "needs numpy")
class Script(unittest.TestCase):
    def test_fit_recovers_a_line(self):
        import calibrate_cs_level as S
        fd = [1, 2, 3, 4, 5] * 10
        ys = []
        for f in fd:                                             # exactly 0.23 - 0.07 (fdr - 3) in expectation: build outcomes on a fine grid
            ys += [1] * round(100 * (0.23 - 0.07 * (f - 3))) + [0] * (100 - round(100 * (0.23 - 0.07 * (f - 3))))
        fds = [f for f in fd for _ in range(100)]
        base, slope = S.fit_linear_cs(fds, ys)
        self.assertAlmostEqual(base, 0.23, delta=0.005)
        self.assertAlmostEqual(slope, 0.07, delta=0.005)


if __name__ == "__main__":
    unittest.main()


class Bridge(unittest.TestCase):
    """The old per-position line must survive the first refresh after a model change (learn.update used to overwrite it with the identity)."""
    def test_old_line_is_carried_until_new_rows_apply(self):
        import learn
        doc = {"per_position": {"DEF": {"n": 3, "a": 0.0, "b": 1.0, "applied": False}, "MID": {"n": 200, "a": 0.1, "b": 0.9, "applied": True}}}
        prev = {"model": "m1", "per_position": {"DEF": {"a": 0.3, "b": 0.8, "applied": True}, "MID": {"a": 0.5, "b": 0.7, "applied": True}}}
        out = learn.bridge_old_line(doc, prev, "m2")
        self.assertEqual((out["per_position"]["DEF"]["a"], out["per_position"]["DEF"]["b"], out["per_position"]["DEF"]["applied"]), (0.3, 0.8, True))
        self.assertEqual(out["per_position"]["DEF"]["n"], 3)                       # shown n is the new count
        self.assertEqual(out["per_position"]["MID"]["a"], 0.1)                      # a position that has enough new rows uses its own fit
        self.assertEqual(out["bridge"], {"DEF": "m1"})
        again = learn.bridge_old_line({"per_position": {"DEF": {"n": 4, "a": 0.0, "b": 1.0, "applied": False}}}, {**out, "model": "m2"}, "m2")
        self.assertEqual(again["per_position"]["DEF"]["b"], 0.8)                    # a second refresh keeps it, still labelled m1
        self.assertEqual(again["bridge"], {"DEF": "m1"})
        self.assertEqual(learn.bridge_old_line({"per_position": {"DEF": {"applied": False}}}, {}, "m2").get("bridge"), None)
