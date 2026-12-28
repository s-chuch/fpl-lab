"""Free Hit planner pool and exact squad selection."""
import unittest

import freehit_planner as fp

try:
    import scipy  # noqa: F401
    HAVE_SCIPY = True
except ImportError:
    HAVE_SCIPY = False


def player(i, pos, club, cost, xp):
    return {"id": i, "name": f"P{i}", "pos": pos, "club": club, "cost": cost, "xp": xp, "status": "a"}


def pool():
    players = []
    i = 1
    # Enough legal players, spread across clubs, with a few standouts.
    spec = [("GKP", 6), ("DEF", 12), ("MID", 12), ("FWD", 8)]
    for pos, n in spec:
        for k in range(n):
            club = f"C{(i % 8) + 1}"
            cost = 4.0 + (k % 5) * 0.5
            xp = [2.0 + (k % 6) * 0.7 + (0.3 if pos == "MID" else 0)] * 3
            players.append(player(i, pos, club, cost, xp))
            i += 1
    return players


class Squad(unittest.TestCase):
    @unittest.skipUnless(HAVE_SCIPY, 'scipy not installed')
    def test_optimal_squad_is_legal(self):
        players = pool()
        ids = fp.optimal_squad(players, 0, 100.0)
        self.assertIsNotNone(ids)
        self.assertEqual(len(ids), 15)
        by = {p["id"]: p for p in players}
        counts = {pos: 0 for pos in fp.NEED}
        clubs = {}
        cost = 0
        for pid in ids:
            p = by[pid]
            counts[p["pos"]] += 1
            clubs[p["club"]] = clubs.get(p["club"], 0) + 1
            cost += p["cost"]
        self.assertEqual(counts, fp.NEED)
        self.assertLessEqual(max(clubs.values()), 3)
        self.assertLessEqual(cost, 100.0 + 1e-6)

    @unittest.skipUnless(HAVE_SCIPY, 'scipy not installed')
    def test_budget_is_respected(self):
        players = pool()
        ids = fp.optimal_squad(players, 0, 70.0)
        self.assertIsNotNone(ids)
        by = {p["id"]: p for p in players}
        self.assertLessEqual(sum(by[i]["cost"] for i in ids), 70.0 + 1e-6)

    def test_deadline_is_shown_in_et(self):
        self.assertEqual(fp._deadline_et("2026-12-29T18:00:00Z"), "Tue Dec 29, 1:00 PM ET")


class View(unittest.TestCase):
    def test_view_reads_planner_and_has_empty_state(self):
        from pathlib import Path
        js = (Path(__file__).resolve().parents[1] / "freehit-view.js").read_text()
        self.assertIn("D.freehit_planner", js)
        self.assertIn("No Free Hit projections saved yet", js)
        self.assertIn("window.renderFreeHitPlanner", js)
