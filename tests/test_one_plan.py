"""One answer per page: the planner, the Decision log, the AI chips and the pages agree with each other."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ai_chips
import ai_review
import ai_team
import learn
import planner

ROOT = Path(__file__).resolve().parent.parent


class FreeHitNeverTwiceRunning(unittest.TestCase):
    def test_not_offered_the_week_after(self):
        self.assertNotIn("freehit", ai_chips.available({"freehit": 19}, 20))
        self.assertIn("freehit", ai_chips.available({"freehit": 19}, 21))
        self.assertIn("freehit", ai_chips.available({"freehit": 17}, 20))
        self.assertIn("wildcard", ai_chips.available({"freehit": 19}, 20))


class PlannerCaptain(unittest.TestCase):
    def test_defender_yields_to_attacker(self):
        pos = ["GKP"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
        vals = {i: {"name": f"P{i}", "club": f"C{i}", "pos": p, "xp": 3.0, "cost": 5.0, "avail": 1.0, "fixture": "x", "value": 3.0} for i, p in enumerate(pos)}
        vals[2]["xp"], vals[12]["xp"] = 6.6, 6.1
        boot = {"events": [{"id": 5, "finished": False}], "elements": []}
        clone = {"squad": list(vals), "buys": {i: 5.0 for i in vals}, "bank": 0, "ft": 1}
        with mock.patch.object(ai_team, "player_values", lambda *a, **k: {i: dict(v) for i, v in vals.items()}):
            out = planner.build_planner(boot, clone, {"next_gw": 5, "locked_gw": 4}, lambda g: {})
        self.assertEqual(out["steps"][0]["captain"], "P12")


class TransferRecord(unittest.TestCase):
    def plan(self, chip):
        sq = [{"id": i, "pos": p, "name": f"P{i}", "xp": 3.0} for i, p in enumerate(["GKP"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3)]
        return {"gw": 19, "squad": sq, "captain": 12, "chip": chip, "transfers": [{"in": "a", "in_id": 1, "out": "b", "out_id": 99, "xp_in": 3, "xp_out": 5}]}

    def test_chip_rebuild_is_not_a_transfer(self):
        res = {"final": True, "lines": [{"id": 12}]}
        for chip, n in (("freehit", 0), ("wildcard", 0), ("bboost", 1), (None, 1)):
            self.assertEqual(len(ai_review.review(self.plan(chip), res, {})["transfers"]), n, chip)

    def test_each_team_keeps_its_own_hurdle(self):
        bad = {str(g): {"transfers": [{"pred": 2.0, "real": 0.0}]} for g in range(12)}
        good = {str(g): {"transfers": [{"pred": 2.0, "real": 2.0}]} for g in range(12)}
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "learned.json"
            learn.update({"gws": {}}, path=f, reviews=bad, model="m", team_id=1)
            learn.update({"gws": {}}, path=f, reviews=good, model="m", team_id=2)
            doc = json.loads(f.read_text())
        with mock.patch.object(ai_team, "LEARNED_DOC", doc), mock.patch.object(ai_team, "TEAM", None):
            self.assertEqual(ai_team.hurdle_mult(), 1.0)
            ai_team.set_team(1)
            self.assertGreater(ai_team.hurdle_mult(), 1.3)
            ai_team.set_team(2)
            self.assertEqual(ai_team.hurdle_mult(), 1.0)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PageText(unittest.TestCase):
    """plan-intel.js on a leader whose model plan buys a player both rivals own."""

    def run_js(self, extra):
        common = (ROOT / "dashboard-common.js").read_text()
        a = common.index("function planMoves(D){")
        fn = common[a:common.index("const movesLine", a)]
        data = {"deadline": {"next_gw": 20, "locked_gw": 19}, "plan": {"intel_gw": 20, "next_gw": 20, "upcoming": [{"gw": 20}, {"gw": 21}], "rows": [["FWD", "FWD1", "AAA"]], "xis": {}, "transfer": {"ft_available": 2}},
                "planner": {"recommend": "follow", "gain": 5, "gain_extra": 1, "gws": [20, 24], "steps": [{"gw": 20, "moves": [{"out": "A", "in": "Barnes"}, {"out": "B", "in": "Lewin"}]}]},
                "leagues": {"mini": [{"id": 125784, "tactics": {"you_rank": 1, "gap_to_first": -11, "first": {"name": "Reds"}, "second": {"name": "Blues"}, "they_share": [{"name": "Barnes"}, {"name": "Rogers"}]}}]}, **extra}
        news = {"gw": 20, "agreed": [{"text": "x", "player": "Z"}]}
        js = f"global.window={{FPL_NEWS:{json.dumps(news)}}};{fn}\n{(ROOT / 'plan-intel.js').read_text()}\nconsole.log(JSON.stringify(window.planIntel({json.dumps(data)})));"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.js"
            p.write_text(js)
            return json.loads(subprocess.run(["node", str(p)], capture_output=True, text=True, check=True).stdout)

    def test_one_verdict(self):
        r = self.run_js({})
        opt = " ".join(r["optional"])
        self.assertIn("A → Barnes, B → Lewin", r["moveLine"])
        self.assertNotIn("Barnes", opt)
        self.assertIn("Reds and Blues both own Rogers", opt)
        self.assertEqual(r["league"]["transfer"], r["moveLine"])

    def test_logged_moves_win(self):
        r = self.run_js({"logged_transfers": {"gw": 20, "moves": [{"out": "C", "in": "D"}]}})
        self.assertEqual(r["action"], "LOGGED")
        self.assertIn("You logged: C → D", r["league"]["transfer"])
        old = self.run_js({"logged_transfers": {"gw": 19, "moves": [{"out": "C", "in": "D"}]}})
        self.assertEqual(old["action"], "MAKE")
