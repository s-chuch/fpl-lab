"""Rest counted once per gameweek and the combined cut floored (ai_team.COMBINED_FACTOR_FLOOR)."""
import unittest
import ai_team

BOOT = {"teams": [{"id": 1, "short_name": "MCI"}], "elements": [
    {"id": 10, "web_name": "Haaland", "element_type": 4, "team": 1, "now_cost": 150, "status": "a", "minutes": 900,
     "expected_goals_per_90": 0.9, "expected_assists_per_90": 0.15, "clean_sheets_per_90": 0.3, "ep_next": "6.0",
     "chance_of_playing_next_round": None, "chance_of_playing_this_round": None, "news": "", "selected_by_percent": "60"}]}
FX = {1: [{"opp": "LEE", "side": "H", "fdr": 3}]}


def vals(risk):
    return ai_team.player_values(BOOT, FX, {}, 10, {}, risk)[10]


def product(v):
    f = 1.0
    for a in v["adj_factors"]:
        f *= a["factor"]
    return f


class FactorCap(unittest.TestCase):
    def test_rest_both_sides_is_one_cut(self):
        v = vals({"club_rest": {1: {"rest_days": 3, "turnaround": 3}}})
        rest = [a for a in v["adj_factors"] if a["label"] == "rest"]
        self.assertEqual(len(rest), 1)
        self.assertEqual(len(v["risks"]), 2)          # both reasons still shown

    def test_combined_cut_never_below_floor(self):
        base = vals({})["xp_raw"]
        v = vals({"club_rest": {1: {"rest_days": 3, "turnaround": 3}}, "rot_names": {"id:10": "rested"}})
        self.assertAlmostEqual(product(v), ai_team.COMBINED_FACTOR_FLOOR, places=3)
        self.assertAlmostEqual(v["xp_raw"], base * ai_team.COMBINED_FACTOR_FLOOR, places=1)
        self.assertTrue(any(a["label"] == "cap" for a in v["adj_factors"]))

    def test_single_rest_cut_is_not_capped(self):
        v = vals({"club_rest": {1: {"rest_days": 2}}})
        self.assertFalse(any(a["label"] == "cap" for a in v["adj_factors"]))
        self.assertGreater(product(v), ai_team.COMBINED_FACTOR_FLOOR)


if __name__ == "__main__":
    unittest.main()


class CaptainMargin(unittest.TestCase):
    def v(self):
        return {1: {"xp": 6.6, "pos": "DEF"}, 2: {"xp": 6.1, "pos": "FWD"}, 3: {"xp": 5.0, "pos": "MID"}, 4: {"xp": 4.0, "pos": "GKP"}}

    def test_defender_needs_margin(self):
        self.assertEqual(ai_team.captain_order([1, 2, 3, 4], self.v())[:2], [2, 1])      # GW11: Gabriel 6.61 vs Haaland 6.12

    def test_clear_defender_keeps_it(self):
        v = self.v(); v[1]["xp"] = 7.2
        self.assertEqual(ai_team.captain_order([1, 2, 3, 4], v)[0], 1)

    def test_attacker_on_top_unchanged(self):
        v = self.v(); v[2]["xp"] = 7.0
        self.assertEqual(ai_team.captain_order([1, 2, 3, 4], v), [2, 1, 3, 4])

    def test_bonus_counts(self):
        self.assertEqual(ai_team.captain_order([1, 2], self.v(), bonus={1: 1.0})[0], 1)
