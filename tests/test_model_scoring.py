import math
import unittest
import model_scoring as ms


def plog(rows_by_gw, cols=None):
    cols = cols or ["id", "pos", "xp", "form", "p_goal", "p_assist", "p_gi", "p_dc", "p_start", "haul", "o_min", "o_goals", "o_assists", "o_dc", "o_pts", "o_start"]
    return {"gws": {str(g): {"gw": g, "graded": True, "cols": cols, "rows": rows} for g, rows in rows_by_gw.items()}}


def row(i, pos="MID", xp=2.0, form=2.0, p_goal=0.2, goals=0, assists=0, pts=2, start=1, p_start=0.8, dc=0, p_dc=0.1, haul=0.05, p_assist=0.1):
    """p_goal / p_assist are the CHANCES a test wants; the log stores expected counts, so they are converted here (1 - exp(-x) back again)."""
    count = lambda p: -math.log(max(1e-12, 1 - p))
    p_goal, p_assist = count(p_goal), count(p_assist)
    p_gi = p_goal + p_assist
    return [i, pos, xp, form, p_goal, p_assist, p_gi, p_dc, p_start, haul, 90 if start else 0, goals, assists, dc, pts, start]


class Scalars(unittest.TestCase):
    def test_brier_known(self):
        self.assertAlmostEqual(ms.brier([0.5, 0.5], [1, 0]), 0.25)
        self.assertAlmostEqual(ms.brier([1, 0], [1, 0]), 0.0)
        self.assertAlmostEqual(ms.brier([0.8, 0.2, 0.4], [1, 0, 1]), (0.04 + 0.04 + 0.36) / 3)
        self.assertIsNone(ms.brier([], []))

    def test_log_loss_known_and_clipped(self):
        self.assertAlmostEqual(ms.log_loss([0.5], [1]), math.log(2))
        self.assertAlmostEqual(ms.log_loss([0.9, 0.1], [1, 0]), -math.log(0.9))
        self.assertTrue(math.isfinite(ms.log_loss([0.0], [1])))           # a confident miss is large but finite
        self.assertTrue(math.isfinite(ms.log_loss([1.0], [0])))

    def test_skill(self):
        self.assertAlmostEqual(ms.skill(0.15, 0.20), 0.25)
        self.assertAlmostEqual(ms.skill(0.20, 0.20), 0.0)
        self.assertLess(ms.skill(0.25, 0.20), 0)
        self.assertIsNone(ms.skill(0.1, 0))

    def test_calibration_buckets(self):
        t = ms.calibration_table([0.1, 0.12, 0.5, 1.0], [0, 1, 1, 1], [0, 0.2, 0.6, 1.0])
        self.assertEqual(t[0][:3], [0, 0.2, 2]); self.assertAlmostEqual(t[0][4], 0.5)
        self.assertEqual(t[1][2], 1)                                       # 0.5 in [0.2, 0.6)
        self.assertEqual(t[2][2], 1)                                       # p = 1.0 falls in the closed last bucket
        self.assertEqual(sum(b[2] for b in t), 4)


class Clustering(unittest.TestCase):
    def test_known_se(self):
        # two gameweeks, equal size: block sums 2 and 0 over 2 rows each -> diff 0.5; se = sqrt(2/1 * (1^2 + 1^2)) / 4 = 0.5
        r = ms.paired_cluster({1: [1, 1], 2: [0, 0]})
        self.assertAlmostEqual(r["diff"], 0.5); self.assertAlmostEqual(r["se"], 0.5); self.assertEqual((r["n"], r["g"]), (4, 2))

    def test_clustered_se_is_wider_than_row_level_when_a_week_moves_together(self):
        blocks = {g: [v] * 20 for g, v in enumerate([1, -1, 1, -1, 1, -1], 1)}
        rows = [x for b in blocks.values() for x in b]
        m = sum(rows) / len(rows); sd = math.sqrt(sum((x - m) ** 2 for x in rows) / (len(rows) - 1))
        naive = sd / math.sqrt(len(rows))
        r = ms.paired_cluster(blocks)
        self.assertAlmostEqual(r["diff"], 0.0)
        shift = ms.paired_cluster({g: [x + 1 for x in b] for g, b in blocks.items()})     # all blocks move together -> diff 1, same se
        self.assertAlmostEqual(shift["se"], r["se"])
        self.assertGreater(r["se"], 3 * naive)

    def test_single_block_has_no_se(self):
        r = ms.paired_cluster({7: [0.1, 0.2]})
        self.assertIsNone(r["se"]); self.assertAlmostEqual(r["diff"], 0.15)

    def test_empty(self):
        self.assertEqual(ms.paired_cluster({})["n"], 0)


class Build(unittest.TestCase):
    def test_empty_and_one_gameweek(self):
        self.assertTrue(ms.build({}, {})["empty"])
        self.assertTrue(ms.build(None, None)["empty"])
        self.assertTrue(ms.build({"gws": "garbage"}, {})["empty"])
        one = plog({8: [row(i) for i in range(40)]})
        self.assertTrue(ms.build(one, {})["empty"])
        self.assertIn("graded gameweek", ms.build(one, {})["reason"])

    def test_ungraded_and_missing_outcomes_ignored(self):
        p = plog({8: [row(i) for i in range(5)], 9: [row(i) for i in range(5)]})
        p["gws"]["9"]["graded"] = False
        self.assertTrue(ms.build(p, {})["empty"])

    def test_perfect_vs_flat_forecast_and_small_flag(self):
        rows = {g: [row(i, p_goal=1.0 if i % 2 == 0 else 0.0, goals=1 if i % 2 == 0 else 0) for i in range(10)] for g in (8, 9, 10)}
        out = ms.build(plog(rows), {})
        g = out["players"]["goal"]
        self.assertEqual(g["n"], 30); self.assertFalse(g["small"])
        self.assertAlmostEqual(g["brier"], 0.0); self.assertAlmostEqual(g["brier_base"], 0.25)
        self.assertAlmostEqual(g["skill"], 1.0)
        self.assertLess(g["diff"], 0)
        few = ms.build(plog({8: [row(i) for i in range(10)], 9: [row(i) for i in range(10)]}), {})
        self.assertTrue(few["players"]["goal"]["small"])               # 20 rows: honest "n too small"

    def test_logged_counts_are_scored_as_chances(self):
        self.assertAlmostEqual(ms.chance(1.15), 1 - math.exp(-1.15)); self.assertEqual(ms.chance(0), 0)
        cols = ["id", "pos", "p_goal", "p_assist", "p_gi", "p_dc", "o_min", "o_goals", "o_assists", "o_dc"]
        raw = {g: [[i, "MID", 1.2, 0.3, 1.5, 0.4, 90, 1, 0, 5] for i in range(20)] for g in (8, 9)}
        p = ms.build(plog(raw, cols), {})["players"]
        for k, x in (("goal", 1.2), ("assist", 0.3), ("gi", 1.5)):
            self.assertAlmostEqual(p[k]["mean_p"], 1 - math.exp(-x), places=4)
        self.assertAlmostEqual(p["dc"]["mean_p"], 0.4)                   # already a probability
        self.assertEqual(sum(b[2] for b in p["goal"]["bins"]), 40)      # a count over 1 used to fall outside every bucket

    def test_no_skill_when_forecast_is_the_base_rate(self):
        rows = {g: [row(i, p_goal=0.5, goals=i % 2) for i in range(20)] for g in (8, 9)}
        g = ms.build(plog(rows), {})["players"]["goal"]
        self.assertAlmostEqual(g["skill"], 0.0, places=6); self.assertAlmostEqual(g["diff"], 0.0, places=6)

    def test_defcon_threshold_by_position_and_gkp_skipped(self):
        rows = {g: [row(1, pos="DEF", dc=10, p_dc=0.9), row(2, pos="MID", dc=10, p_dc=0.9), row(3, pos="GKP", dc=20, p_dc=0.0)] for g in (8, 9)}
        d = ms.build(plog(rows), {})["players"]["dc"]
        self.assertEqual(d["n"], 4); self.assertEqual(d["events"], 2)       # DEF 10 counts, MID 10 does not, GKP excluded

    def test_xp_mae_bands_and_form_comparison(self):
        rows = {g: [row(i, xp=3.0, form=1.0, pts=3) for i in range(20)] for g in (8, 9, 10)}
        x = ms.build(plog(rows), {})["xp"]
        self.assertAlmostEqual(x["mae"], 0.0); self.assertEqual(x["bands"][0][2] + sum(b[2] for b in x["bands"][1:]), 60)
        self.assertAlmostEqual(x["vs_form"]["ref_mae"], 2.0); self.assertAlmostEqual(x["vs_form"]["diff"], -2.0)

    def test_older_gameweek_without_new_columns_still_scored(self):
        cols = ["id", "pos", "xp", "form", "p_goal", "o_min", "o_goals", "o_assists", "o_pts"]
        rows = {g: [[i, "MID", 2.0, 2.0, 0.2, 90, i % 2, 0, 2] for i in range(20)] for g in (8, 9)}
        out = ms.build(plog(rows, cols), {})
        self.assertIn("goal", out["players"]); self.assertNotIn("start", out["players"]); self.assertNotIn("haul", out["players"])

    def test_picks_and_vs_target(self):
        def gw(n, model_hits, target_hits):
            mk = lambda hits: [{"hit": i < hits, "pts": 3 if i < hits else 0} for i in range(10)]
            return {"gw": n, "graded": True, "picks": {"gi": [{"id": i, "pos": "MID", "p": 40, "raw": 50} for i in range(10)], "clean_sheets": [{"team": i, "p": 40, "raw": 40} for i in range(10)]},
                    "results": {"gi": mk(model_hits), "ap": mk(model_hits), "clean_sheets": mk(3), "target": mk(target_hits)}}
        log = {"gws": {"8": gw(8, 5, 3), "9": gw(9, 4, 3), "10": gw(10, 6, 2)}}
        rows = {g: [row(i, p_goal=0.3, goals=i % 2) for i in range(20)] for g in (8, 9)}
        out = ms.build(plog(rows), log)
        gi = out["picks"]["p_gi"]
        self.assertEqual(gi["n"], 30); self.assertAlmostEqual(gi["mean_p"], 0.4); self.assertAlmostEqual(gi["rate"], 0.5)
        self.assertAlmostEqual(gi["brier"], 0.5 * (0.6 ** 2) + 0.5 * (0.4 ** 2))      # hit at 0.4 -> 0.36, miss at 0.4 -> 0.16
        self.assertNotIn("skill", out["picks"]["p_clean_sheets"])                       # no population rate for clubs
        vt = out["vs_target"]["gi"]
        self.assertAlmostEqual(vt["model"], 0.5); self.assertAlmostEqual(vt["target"], 8 / 30, places=3)
        self.assertAlmostEqual(vt["diff"], 0.5 - 8 / 30, places=3); self.assertEqual(vt["g"], 3)

    def test_never_raises_on_bad_rows(self):
        bad = {"gws": {"8": {"gw": 8, "graded": True, "cols": ["id", "o_min"], "rows": [[1, 90], None, "x"]},
                       "9": {"gw": 9, "graded": True, "cols": None, "rows": None}}}
        out = ms.build(bad, {"gws": {"8": {"graded": True, "picks": {"gi": [{"p": None}]}, "results": {"gi": [{}]}}}})
        self.assertTrue(out["empty"] or isinstance(out, dict))

    def test_compact(self):
        import json
        rows = {g: [row(i, p_goal=0.1 * (i % 5), goals=i % 2) for i in range(60)] for g in range(8, 18)}
        self.assertLess(len(json.dumps(ms.build(plog(rows), {}))), 8000)


if __name__ == "__main__":
    unittest.main()
