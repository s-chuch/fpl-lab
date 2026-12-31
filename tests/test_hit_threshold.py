"""Offline tests: the -4 hit threshold (HIT_NET_MIN / HIT_NET_MIN_FLAGGED) is the same gate for the AI team and the Plan-tab planner."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ai_team
import planner
from test_ai_flip import world, plan_of


def hit_world(x, avail_out=1.0):
    """No free transfer left, so any move is a hit. Sell A (id 10), buy B (id 20) who is worth x xP in each of the three gameweeks."""
    v, st = world()
    st["ft"] = 0
    v[10]["avail"] = avail_out
    v[20].update(xp=x, xp2=x, xp3=x, value=x * (1 + ai_team.NEXT_WEIGHT))
    v[21].update(xp=1.0, xp2=1.0, xp3=1.0, value=1.0 * (1 + ai_team.NEXT_WEIGHT))
    return v, st


def moves(v, st):
    return ai_team.plan_transfers(st["squad"], {i: 5.0 for i in st["squad"]}, st["bank"], st["ft"], v)[1]


class Constants(unittest.TestCase):
    def test_named_values(self):
        self.assertEqual(ai_team.HIT_NET_MIN, 4.0)
        self.assertEqual(ai_team.HIT_NET_MIN_FLAGGED, 2.5)
        self.assertEqual(ai_team.HIT_HORIZON, 3)
        self.assertFalse(hasattr(ai_team, "MIN_HIT_GAIN"))


class Gate(unittest.TestCase):
    def test_net_is_after_the_four(self):
        ok, net, need, _ = ai_team.hit_check(8.0, False)
        self.assertTrue(ok); self.assertEqual((net, need), (4.0, 4.0))
        self.assertFalse(ai_team.hit_check(7.9, False)[0])

    def test_flagged_needs_less(self):
        self.assertFalse(ai_team.hit_check(6.4, True)[0])
        ok, net, need, why = ai_team.hit_check(6.5, True)
        self.assertTrue(ok); self.assertEqual(need, 2.5)
        self.assertIn("flagged", why); self.assertIn("after the 4", why)

    def test_flagged_means_doubtful_out_or_blank(self):
        self.assertTrue(ai_team.hit_flagged({"avail": 0.5, "fixture": "X (H)"}))
        self.assertTrue(ai_team.hit_flagged({"avail": 0.0, "fixture": "Blank"}))
        self.assertTrue(ai_team.hit_flagged({"avail": 1.0, "fixture": "Blank"}))
        self.assertFalse(ai_team.hit_flagged({"avail": 0.75, "fixture": "X (H)"}))

    def test_gain3_sums_three_gameweeks_of_squad_score(self):
        v, st = hit_world(5.5)
        views = ai_team.horizon_views(v)
        self.assertEqual(len(views), ai_team.HIT_HORIZON)
        new = [20 if i == 10 else i for i in st["squad"]]
        per = [ai_team.squad_score(new, V) - ai_team.squad_score(st["squad"], V) for V in views]
        self.assertAlmostEqual(ai_team.hit_gain3(st["squad"], new, views, 0.5), sum(per) + 0.5)
        self.assertGreater(per[2], 0)                       # the third gameweek counts

    def test_missing_xp3_reuses_xp2(self):
        v, _ = hit_world(5.5)
        v[20].pop("xp3")
        self.assertEqual(ai_team.horizon_views(v)[2][20]["value"], v[20]["xp2"])


class AiTeam(unittest.TestCase):
    def test_small_edge_is_not_worth_a_hit(self):
        v, st = hit_world(4.5)
        self.assertEqual(moves(v, st), [])

    def test_clear_edge_takes_the_hit_and_says_why(self):
        v, st = hit_world(5.5)
        m = moves(v, st)
        self.assertEqual(len(m), 1)
        self.assertTrue(m[0]["hit"]); self.assertFalse(m[0]["flagged"])
        self.assertGreaterEqual(m[0]["hit_net"], ai_team.HIT_NET_MIN)
        self.assertIn("-4 hit", m[0]["hit_why"])
        plan = plan_of(v, st)
        self.assertEqual(plan["hits"], 1)
        self.assertIn("hit_why", plan["transfers"][0])

    def test_flagged_starter_clears_the_lower_bar(self):
        v, st = hit_world(5.0)
        self.assertEqual(moves(v, st), [])                       # healthy seller: net +3.1 is under 4.0
        v, st = hit_world(5.0, avail_out=0.5)
        m = moves(v, st)
        self.assertEqual(len(m), 1)
        self.assertTrue(m[0]["flagged"])
        self.assertTrue(2.5 <= m[0]["hit_net"] < 4.0)

    def test_free_transfers_keep_their_own_hurdle(self):
        v, st = hit_world(4.5)
        st["ft"] = 1
        self.assertEqual(len(moves(v, st)), 1)                  # a free move needs FREE_HURDLE, not the hit gate

    def test_kept_hit_must_clear_the_same_gate(self):
        v, st = hit_world(5.5)
        self.assertIsNotNone(ai_team.rescore_transfers(st, v, [(10, 20)]))
        v, st = hit_world(5.0)
        self.assertIsNone(ai_team.rescore_transfers(st, v, [(10, 20)]))
        v, st = hit_world(5.0, avail_out=0.5)
        self.assertIsNotNone(ai_team.rescore_transfers(st, v, [(10, 20)]))


class Planner(unittest.TestCase):
    """A free transfer arrives each gameweek, so only gameweek 0's moves are hits when the plan starts with none banked."""
    def V(self, x, avail_out=1.0, n=3):
        return [hit_world(x, avail_out)[0] for _ in range(n)]

    def gate(self, x, avail_out=1.0, ft=0):
        V = self.V(x, avail_out)
        ids = list(range(1, 16))
        st = {"squad": ids, "bank": 10, "buys": {i: 5.0 for i in ids}, "ft": ft}
        after = {**st, "squad": [20 if i == 10 else i for i in ids]}
        mv = {"out": 10, "in": 20, "sell": 5.0, "cost": 5.0, "adj": 0.0}
        return planner._gate(mv, 0, st, after, V, 0)

    def test_weak_edge_is_refused_as_a_hit(self):
        self.assertIsNone(self.gate(4.5))
        best, _ = planner.plan_path(list(range(1, 16)), {i: 5.0 for i in range(1, 16)}, 10, 0, self.V(4.5))
        self.assertEqual(best["steps"][0]["moves"], [])

    def test_clear_edge_is_a_hit_with_reason(self):
        mv = self.gate(7.0)
        self.assertTrue(mv["hit"])
        self.assertGreaterEqual(mv["hit_net"], ai_team.HIT_NET_MIN)
        self.assertIn("-4 hit", mv["hit_why"])
        best, _ = planner.plan_path(list(range(1, 16)), {i: 5.0 for i in range(1, 16)}, 10, 0, self.V(7.0))
        m = best["steps"][0]["moves"][0]
        self.assertTrue(m["hit"] and m["hit_why"])

    def test_flagged_seller_uses_the_lower_bar(self):
        self.assertIsNone(self.gate(5.0))
        mv = self.gate(5.0, avail_out=0.5)
        self.assertTrue(mv and mv["hit"])
        self.assertTrue(2.5 <= mv["hit_net"] < 4.0)

    def test_free_move_answers_to_the_free_hurdle_not_the_hit_gate(self):
        mv = self.gate(4.5, ft=1)
        self.assertIsNotNone(mv)
        self.assertNotIn("hit", mv)

    def test_small_free_gain_is_banked_unless_a_transfer_would_be_wasted(self):
        base = self.V(0.0)[0][10]["xp"]
        x = next(base + d / 20 for d in range(1, 100) if self.gate(base + d / 20, ft=ai_team.FT_CAP))      # clears MIN_FREE_GAIN at the bank cap
        self.assertIsNone(self.gate(x, ft=1))                                                               # but not FREE_HURDLE

    def test_same_gate_as_the_ai_team(self):
        for x, av in ((4.5, 1.0), (5.5, 1.0), (5.0, 1.0), (5.0, 0.5)):
            v, st = hit_world(x, av)
            ai_takes = bool(moves(v, st))
            self.assertEqual(ai_takes, bool(self.gate(x, av)), (x, av))


if __name__ == "__main__":
    unittest.main()
