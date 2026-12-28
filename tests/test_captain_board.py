"""Captain board: process on saved expected points, form fallback, verdict tags, vice takeover, TC, defender margin, AI block."""
import sys, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import refresh

# element ids: 1 GKP, 2-5 DEF, 6-9 MID, 10-11 FWD, 12-15 bench
NAMES = {1: "Keeper", 2: "DefA", 3: "DefB", 4: "DefC", 5: "DefD", 6: "MidA", 7: "MidB", 8: "MidC", 9: "MidD", 10: "Haaland", 11: "FwdB",
         12: "BGk", 13: "BDef", 14: "BMid", 15: "BFwd"}
TYPE = {1: 1, 12: 1, 2: 2, 3: 2, 4: 2, 5: 2, 13: 2, 6: 3, 7: 3, 8: 3, 9: 3, 14: 3, 10: 4, 11: 4, 15: 4}
BOOT = {"elements": [{"id": i, "web_name": n, "element_type": TYPE[i]} for i, n in NAMES.items()],
        "events": [{"id": g, "finished": True} for g in (1, 2, 3, 4, 5)]}


def picks(cap, vc, mult=2, chip=None, cap_mult=None):
    ps = []
    for pos, eid in enumerate(range(1, 16), 1):
        ps.append({"element": eid, "position": pos, "multiplier": 1 if pos <= 11 else 0,
                   "is_captain": eid == cap, "is_vice_captain": eid == vc})
        if eid == cap:
            ps[-1]["multiplier"] = cap_mult if cap_mult is not None else mult
    return {"picks": ps, "active_chip": chip}


def live(points, minutes=None):
    return {"elements": [{"id": i, "stats": {"total_points": points.get(i, 2), "minutes": (minutes or {}).get(i, 90)}} for i in NAMES]}


def run(gw, pk, lv, xp, prior=None):
    """Build the board for one gameweek (gw = 4) with canned data."""
    def fake_get(url, *a, **k):
        if "/picks/" in url:
            return pk
        g = int(url.split("/event/")[1].split("/")[0])
        return lv if g == gw else (prior or live({}))
    with mock.patch.object(refresh, "get", fake_get), mock.patch.object(refresh, "_gw_xp", lambda g: xp if g == gw else {}):
        b = dict(BOOT, events=[{"id": g, "finished": True} for g in range(1, gw + 1)])
        return refresh.build_captain_board(b, 1)[f"gw{gw}"]


FULL_XP = {i: 3.0 for i in range(1, 16)}      # all 15 logged


class Board(unittest.TestCase):
    def test_xp_process_vs_form_fallback(self):
        xp = dict(FULL_XP); xp[10] = 7.0; xp[6] = 5.0
        r = run(4, picks(6, 7), live({6: 4, 10: 12}), xp)
        self.assertEqual(r["basis"], "xp")
        self.assertEqual(r["process_pick"][0], "Haaland")
        self.assertEqual(r["process_pick"][2], 7.0)
        self.assertEqual((r["cap_xp"], r["process_xp"]), (5.0, 7.0))
        self.assertEqual(r["xp"]["Haaland"], 7.0)
        # below XP_COVER (12 of 15 logged): falls back to trailing form, keys keep their meaning
        thin = {i: v for i, v in xp.items() if i <= 12}
        r2 = run(4, picks(6, 7), live({6: 4, 10: 12}), thin, prior=live({7: 9}))
        self.assertEqual(r2["basis"], "form")
        self.assertEqual(r2["process_pick"][0], "MidB")
        self.assertIsNone(r2["cap_xp"]); self.assertEqual(r2["xp"], {})
        for k in ("you", "process", "hindsight", "mult", "chip", "captain", "vice", "effective", "best", "options"):
            self.assertIn(k, r2)

    def test_tags_three_weeks(self):
        xp = dict(FULL_XP); xp[10] = 7.0; xp[6] = 5.0; xp[7] = 6.8
        # process: model favoured Haaland (7.0 vs 5.0) and he outscored the captain
        self.assertEqual(run(4, picks(6, 7), live({6: 3, 10: 12}), xp)["tag"], "process")
        # variance: took the favourite, another starter scored far more
        v = run(4, picks(10, 7), live({10: 3, 8: 14}), xp)
        self.assertEqual(v["tag"], "variance"); self.assertEqual(v["best"][0], "MidC")
        # ok: took a near-equal (6.8 vs 7.0) and scored fine
        self.assertEqual(run(4, picks(7, 6), live({7: 8, 10: 7}), xp)["tag"], "ok")
        # ok: the favourite was not chosen but did no better
        self.assertEqual(run(4, picks(6, 7), live({6: 9, 10: 2}), xp)["tag"], "ok")

    def test_triple_captain_multiplier(self):
        xp = dict(FULL_XP); xp[10] = 7.0
        r = run(4, picks(6, 7, chip="3xc", cap_mult=3), live({6: 4, 10: 10}), xp)
        self.assertEqual((r["mult"], r["you"], r["process"], r["hindsight"]), (3, 12, 30, 30))

    def test_vice_takeover(self):
        xp = dict(FULL_XP); xp[10] = 7.0
        pk = picks(6, 7, cap_mult=0)
        for p in pk["picks"]:
            if p["element"] == 7:
                p["multiplier"] = 2
        r = run(4, pk, live({6: 0, 7: 8, 10: 5}, minutes={6: 0}), xp)
        self.assertEqual(r["effective"], "MidB"); self.assertEqual(r["you"], 16)
        self.assertEqual(r["captain"][0], "MidA")     # the verdict judges the picked captain, points come from the vice

    def test_defender_yields_unless_a_clear_margin(self):
        xp = dict(FULL_XP); xp[2] = 6.5; xp[10] = 6.0          # defender 0.5 ahead: yields to the attacker
        self.assertEqual(run(4, picks(10, 6), live({}), xp)["process_pick"][0], "Haaland")
        xp[2] = 7.2                                             # 1.2 ahead: keeps the armband
        self.assertEqual(run(4, picks(10, 6), live({}), xp)["process_pick"][0], "DefA")

    def test_exact_tie_goes_to_real_captain(self):
        xp = dict(FULL_XP)
        self.assertEqual(run(4, picks(7, 6), live({}), xp)["process_pick"][0], "MidB")


class Ai(unittest.TestCase):
    def state(self, cap_id, pts):
        squad = [{"id": i, "name": NAMES[i], "pos": {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}[TYPE[i]], "xp": x}
                 for i, x in {1: 3, 2: 4, 6: 5, 7: 6.5, 10: 7.0, 11: 3, 3: 3, 4: 3, 5: 3, 8: 3, 9: 3}.items()]
        lines = [{"id": s["id"], "name": s["name"], "pts": pts.get(s["id"], 2), "mult": 2 if s["id"] == cap_id else 1} for s in squad]
        return {"history": {"gw4": {"squad": squad, "xi": [s["id"] for s in squad], "captain": cap_id,
                                    "result": {"lines": lines, "final": True}}}}

    def test_ai_block(self):
        board = {"gw4": {"you": 1}, "gw3": {"you": 1}}
        refresh.add_ai_to_captain_board(board, self.state(10, {10: 3, 7: 12}))
        ai = board["gw4"]["ai"]
        self.assertEqual((ai["name"], ai["raw"], ai["mult"], ai["pts"]), ("Haaland", 3, 2, 6))
        self.assertTrue(ai["process_agrees"]); self.assertEqual(ai["tag"], "variance"); self.assertEqual(ai["cap_xp"], 7.0)
        self.assertNotIn("ai", board["gw3"])
        # a captain who is not the model's favourite and is outscored by him: process
        board = {"gw4": {}}
        refresh.add_ai_to_captain_board(board, self.state(6, {6: 2, 10: 11}))
        self.assertEqual(board["gw4"]["ai"]["tag"], "process"); self.assertFalse(board["gw4"]["ai"]["process_agrees"])

    def test_bad_input_is_ignored(self):
        for st in (None, {}, {"history": {"gw4": "x"}}, {"history": {"gw4": {"result": {}}}}):
            self.assertEqual(refresh.add_ai_to_captain_board({"gw4": {}}, st), {"gw4": {}})


if __name__ == "__main__":
    unittest.main()
