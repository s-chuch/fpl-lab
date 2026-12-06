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


class Split(unittest.TestCase):
    """vs_ai.split: parts always add up to the gap (checked on real GW7-13 data for both teams: other was 0 every week)."""
    def test_parts(self):
        picks = {"entry_history": {"points": 60, "event_transfers_cost": 4}, "picks": [
            {"element": 1, "multiplier": 2, "is_captain": True}, {"element": 2, "multiplier": 1}, {"element": 3, "multiplier": 0},
            {"element": 5, "multiplier": 1}]}
        plan = {"captain": 2, "squad": [{"id": 1, "name": "A"}, {"id": 2, "name": "B"}, {"id": 3, "name": "C"}, {"id": 4, "name": "D"}]}
        result = {"points": 40, "hits": 0, "lines": [{"id": 1, "mult": 1}, {"id": 2, "mult": 2}, {"id": 3, "mult": 1}, {"id": 4, "mult": 1}]}
        live = {1: {"points": 10}, 2: {"points": 3}, 3: {"points": 6}, 4: {"points": 2}, 5: {"points": 5}}
        s = vs_ai.split(picks, plan, result, live, {5: "E"})
        self.assertEqual(s["gap"], 16)
        self.assertEqual(s["parts"]["captain"], 10 - 3)
        self.assertEqual(s["parts"]["lineup"], -6)            # C: both own, only the AI started him
        self.assertEqual(s["parts"]["squad"], 5 - 2)          # E only yours, D only the AI's
        self.assertEqual(s["parts"]["hits"], -4)
        self.assertEqual(sum(s["parts"].values()), s["gap"])
        self.assertIn("E", [i["name"] for i in s["items"]])
        t = vs_ai.split_totals([s, {**s, "gap": -2, "parts": {"captain": -2}}])
        self.assertEqual((t["won"]["you"], t["won"]["ai"], t["parts"]["captain"]), (1, 1, 5))

    def test_close_call_start_flag(self):
        v = squad()
        xi, bench = __import__("ai_team").pick_xi(list(range(1, 16)), v, "xp")
        rows = vs_ai.close_calls(xi, bench, v, starts={1: 0.6, 2: 0.95})
        gk = next(r for r in rows if r["start"]["id"] == 1)
        self.assertEqual(gk["likelier"], "bench")
