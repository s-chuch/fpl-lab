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
        self.assertIn("data-fh-lock", js)
        self.assertIn("sessionStorage", js)


class LockExclude(unittest.TestCase):
    def test_check_constraints_messages(self):
        players = pool()
        self.assertEqual(fp.check_constraints(players, 100.0), "")
        self.assertIn("both locked and excluded", fp.check_constraints(players, 100.0, {1}, {1}))
        gk = [p["id"] for p in players if p["pos"] == "GKP"][:3]
        self.assertIn("locked GKP", fp.check_constraints(players, 100.0, gk))
        dear = max(players, key=lambda p: p["cost"])["id"]
        self.assertIn("budget", fp.check_constraints(players, 55.0, {dear}))
        allgk = {p["id"] for p in players if p["pos"] == "GKP"}
        self.assertIn("Not enough GKP", fp.check_constraints(players, 100.0, (), allgk))

    def test_infeasible_returns_none_not_crash(self):
        players = pool()
        self.assertIsNone(fp.optimal_squad(players, 0, 100.0, locked={1}, excluded={1}))

    @unittest.skipUnless(HAVE_SCIPY, 'scipy not installed')
    def test_locked_in_excluded_out(self):
        players = pool()
        base = fp.optimal_squad(players, 0, 100.0)
        worst = min((p for p in players if p["id"] not in base and p["pos"] == "MID"), key=lambda p: p["xp"][0])
        ids = fp.optimal_squad(players, 0, 100.0, locked={worst["id"]}, excluded={base[0]})
        self.assertIsNotNone(ids)
        self.assertIn(worst["id"], ids)
        self.assertNotIn(base[0], ids)
        self.assertEqual(len(ids), 15)

    @unittest.skipUnless(HAVE_SCIPY, 'scipy not installed')
    def test_constraints_never_beat_unconstrained(self):
        players = pool()
        by = {p["id"]: p for p in players}
        base = fp.optimal_squad(players, 0, 100.0)
        ids = fp.optimal_squad(players, 0, 100.0, excluded={base[0], base[5]})
        score = lambda s: fp._xi_score([by[i] for i in s], 0)[0]
        self.assertLessEqual(score(ids), score(base) + 1e-9)
