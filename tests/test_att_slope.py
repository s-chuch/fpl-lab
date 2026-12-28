import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ai_team


def el(pos_type=3, **kw):
    e = {"element_type": pos_type, "minutes": 1800, "expected_goals_per_90": 0.4, "expected_assists_per_90": 0.2, "clean_sheets_per_90": 0.3,
         "expected_goals_conceded_per_90": 1.2, "saves_per_90": 0.0, "bonus": 10, "defensive_contribution_per_90": 3.0}
    e.update(kw)
    return e


def mult(fdr):
    return ai_team.FDR_ATT_BASE - ai_team.FDR_ATT_SLOPE * fdr


class AttSlope(unittest.TestCase):
    def test_constants(self):
        self.assertAlmostEqual(ai_team.FDR_ATT_SLOPE, 0.20)
        self.assertAlmostEqual(mult(3), 0.94)            # neutral level unchanged, so haul / learned calibrations keep their level
        self.assertGreater(mult(5), 0.5)                 # never near zero or negative at the hardest rating
        self.assertTrue(ai_team.MODEL_TAG_ATT.endswith("0.20"))

    def test_goal_ratios_follow_team_goals_by_fdr(self):
        # team goals by FDR 1..5 relative to the mean (3 seasons, calibrate_att_slope.py): 1.46 / 1.23 / 0.97 / 0.79 / 0.60
        data = {1: 1.46, 2: 1.23, 3: 0.97, 4: 0.79, 5: 0.60}
        for f, r in data.items():
            self.assertAlmostEqual(mult(f) / mult(3), r / data[3], delta=0.09)   # within 0.09 of the goals ratio at every rating (the old 0.06 slope was off by up to 0.38)

    def test_outlook_uses_same_constant(self):
        e = el()
        easy = ai_team.model_outlook(e, [{"fdr": 1}], 20)
        hard = ai_team.model_outlook(e, [{"fdr": 5}], 20)
        self.assertAlmostEqual(easy["goals"] / hard["goals"], mult(1) / mult(5), places=6)
        self.assertAlmostEqual(easy["assists"] / hard["assists"], mult(1) / mult(5), places=6)

    def test_clean_sheet_side_independent_of_slope(self):
        gk = el(1, expected_goals_per_90=0.0, expected_assists_per_90=0.0)
        base = ai_team.model_xp(gk, [{"fdr": 2}], 20)
        old = ai_team.FDR_ATT_BASE, ai_team.FDR_ATT_SLOPE
        try:
            ai_team.FDR_ATT_BASE, ai_team.FDR_ATT_SLOPE = 1.12, 0.06
            other = ai_team.model_xp(gk, [{"fdr": 2}], 20)
            cs = ai_team.model_outlook(gk, [{"fdr": 2}], 20)["cs"]
        finally:
            ai_team.FDR_ATT_BASE, ai_team.FDR_ATT_SLOPE = old
        self.assertAlmostEqual(base, other, places=6)     # a keeper with no attacking numbers: nothing moves
        self.assertAlmostEqual(cs, ai_team.model_outlook(gk, [{"fdr": 2}], 20)["cs"], places=9)

    def test_xp_orders_by_fixture_more_steeply(self):
        e = el()
        easy, hard = ai_team.model_xp(e, [{"fdr": 2}], 20), ai_team.model_xp(e, [{"fdr": 4}], 20)
        self.assertGreater(easy - hard, 0.25)
        self.assertTrue(math.isfinite(easy))

    def test_neutral_fixture_matches_old_value(self):
        e = el()
        new = ai_team.model_xp(e, [{"fdr": 3}], 20)
        old = ai_team.FDR_ATT_BASE, ai_team.FDR_ATT_SLOPE
        try:
            ai_team.FDR_ATT_BASE, ai_team.FDR_ATT_SLOPE = 1.12, 0.06
            was = ai_team.model_xp(e, [{"fdr": 3}], 20)
        finally:
            ai_team.FDR_ATT_BASE, ai_team.FDR_ATT_SLOPE = old
        self.assertAlmostEqual(new, was, places=9)


if __name__ == "__main__":
    unittest.main()
