import unittest

import ai_team
import movers
import vs_ai


def _v(i, pos, xp, club="AAA"):
    return {"id": i, "name": f"P{i}", "club": club, "pos": pos, "cost": 6.0, "xp": xp, "fixture": "X (H)", "owned": 10.0, "haul": 0.1}


def _el(i, pct, tin, tout):
    return {"id": i, "selected_by_percent": str(pct), "transfers_in_event": tin, "transfers_out_event": tout}


class Movers(unittest.TestCase):
    def test_crowd_share(self):
        self.assertAlmostEqual(movers.crowd_share(_el(1, 10.0, 30000, 10000), 1_000_000), 0.2)
        self.assertAlmostEqual(movers.crowd_share(_el(1, 0.0, 500, 0), 1_000_000), 0.5)     # owners floored at 1000

    def test_lists(self):
        vals = {1: _v(1, "MID", 5.0), 2: _v(2, "MID", 4.0), 3: _v(3, "FWD", 2.0), 4: _v(4, "DEF", 4.5)}
        boot = {"total_players": 1_000_000, "elements": [_el(1, 10.0, 30000, 0), _el(2, 10.0, 6000, 0), _el(3, 10.0, 50000, 0), _el(4, 10.0, 0, 9000)]}
        m = movers.build(boot, vals, [4], [1], 15, {1: 3.9, 2: 3.9}, 13)
        self.assertEqual([r["id"] for r in m["buying"]], [1, 2])            # 3 is under 3 xP, 4 is yours
        self.assertTrue(m["buying"][0]["strong"] and m["buying"][0]["ai"])
        self.assertFalse(m["buying"][1]["strong"])
        self.assertEqual([r["id"] for r in m["selling_mine"]], [4])
        self.assertEqual([r["id"] for r in m["rising"]], [1])               # +1.1; 2 rose only 0.1


class Haul(unittest.TestCase):
    def test_bounds_and_order(self):
        big = ai_team.haul_chance({"mp": 0.95, "goals": 0.8, "assists": 0.2, "cs": 0.3, "defcon": 0.1}, "FWD")
        small = ai_team.haul_chance({"mp": 0.95, "goals": 0.1, "assists": 0.1, "cs": 0.3, "defcon": 0.1}, "FWD")
        self.assertTrue(0 < small < big < 1)
        self.assertEqual(ai_team.haul_chance({"mp": 0, "goals": 0, "assists": 0, "cs": 0, "defcon": 0}, "MID"), 0.0)
        a, b = ai_team.HAUL_CAL["FWD"]
        self.assertAlmostEqual(ai_team.haul_cal(0.2, "FWD"), a + b * 0.2)
        self.assertLess(ai_team.haul_cal(0.2, "DEF"), ai_team.haul_cal(0.2, "MID"))

    def test_vs_ai_captains_carry_haul(self):
        vals = {}
        ids = []
        for n, (pos, k) in enumerate((("GKP", 2), ("DEF", 5), ("MID", 5), ("FWD", 3))):
            for j in range(k):
                i = 10 * n + j
                vals[i] = {**_v(i, pos, 2.0 + j + n, club=f"C{i}"), "adj_factors": []}
                ids.append(i)
        out = vs_ai.build(vals, ids, None, 15)
        self.assertEqual(len(out["captains"]), 5)
        self.assertEqual(out["captains"][0]["id"], out["you"]["captain"]["id"])
        self.assertIn("haul", out["captains"][0])


if __name__ == "__main__":
    unittest.main()
