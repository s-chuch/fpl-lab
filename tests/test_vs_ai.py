"""vs_ai.build: captain call, players only one side holds, close bench calls, multiplier cuts."""
import unittest
import vs_ai


def mk(i, pos, xp, factors=None, club="AAA"):
    return {"id": i, "name": f"P{i}", "club": club, "pos": pos, "xp": xp, "xp_raw": xp, "fixture": "X (H)", "adj_factors": factors or []}


def squad():
    v = {}
    v[1] = mk(1, "GKP", 4.0); v[2] = mk(2, "GKP", 3.9)            # 0.1 apart: a close call
    for i, x in zip(range(3, 8), (5.0, 4.8, 4.6, 4.4, 3.0)):
        v[i] = mk(i, "DEF", x)
    for i, x in zip(range(8, 13), (6.0, 5.5, 5.0, 4.5, 4.35)):
        v[i] = mk(i, "MID", x)
    for i, x in zip(range(13, 16), (7.0, 4.0, 2.0)):
        v[i] = mk(i, "FWD", x)
    v[13]["adj_factors"] = [{"label": "rest", "factor": 0.944, "why": "only 3d rest"}]
    v[13]["xp"] = v[13]["xp_raw"] = 6.1
    v[20] = mk(20, "DEF", 5.2, club="BBB")
    return v


class VsAi(unittest.TestCase):
    def test_call_labels(self):
        self.assertEqual(vs_ai.call_of(0.2), "coin flip")
        self.assertEqual(vs_ai.call_of(-0.7), "lean")
        self.assertEqual(vs_ai.call_of(1.4), "clear")

    def test_build(self):
        v = squad()
        ai = {"gw": 15, "squad": [{"id": i} for i in list(range(1, 15)) + [20]], "xi": [1, 3, 4, 5, 20, 8, 9, 10, 11, 13, 14], "captain": 8, "locked": False}
        out = vs_ai.build(v, list(range(1, 16)), ai, 15)
        self.assertEqual(out["you"]["captain"]["id"], 13)
        self.assertEqual(out["captain"]["call"], "coin flip")          # 6.1 vs 6.0, different players
        self.assertEqual([r["id"] for r in out["ai_only"]], [20])
        self.assertEqual([r["id"] for r in out["you_only"]], [15])
        self.assertIn((1, 2), [(c["start"]["id"], c["bench"]["id"]) for c in out["close_calls"]])
        self.assertTrue(all(c["gap"] < vs_ai.CLOSE_CALL for c in out["close_calls"]))
        cut = next(c for c in out["cuts"] if c["id"] == 13)
        self.assertGreater(cut["before"], cut["after"])

    def test_other_gameweek_ai_plan_ignored(self):
        out = vs_ai.build(squad(), list(range(1, 16)), {"gw": 14, "squad": [{"id": 1}]}, 15)
        self.assertNotIn("ai_only", out)

    def test_needs_fifteen(self):
        self.assertIsNone(vs_ai.build(squad(), [1, 2, 3], None, 15))


if __name__ == "__main__":
    unittest.main()
