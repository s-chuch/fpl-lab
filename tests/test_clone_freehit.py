"""_clone_user_team must carry on from the last non-Free-Hit squad, and rec_log.build_snapshot must accept a plan built from it."""
import unittest
from datetime import datetime, timezone
import ai_run, rec_log

POSN = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}


def boot_():
    # 15 squad players (ids 1-15) + 5 extra (16-20, the Free Hit squad's different players)
    shape = [1, 1, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 4, 4, 4, 1, 2, 3, 4, 2]
    els = [{"id": i + 1, "web_name": f"P{i + 1}", "team": 1 + i % 4, "element_type": t, "now_cost": 50, "cost_change_start": 0,
            "stats": {}} for i, t in enumerate(shape)]
    return {"elements": els, "teams": [{"id": i, "short_name": f"T{i}"} for i in range(1, 5)], "events": []}


SQUAD16 = list(range(1, 16))
FH17 = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 16, 17]       # contains players 16, 17 not in the real squad


def picks(ids, chip=None):
    return {"active_chip": chip, "picks": [{"element": i} for i in ids]}


class Clone(unittest.TestCase):
    def run_clone(self, pk_by_gw, hist, locked=17, gw_missing_raises=False):
        calls = []
        def fake(url):
            calls.append(url)
            if url.endswith("/transfers/"):
                return []
            g = int(url.split("/event/")[1].split("/")[0])
            if g not in pk_by_gw:
                raise OSError("404")
            return pk_by_gw[g]
        orig = ai_run.get
        ai_run.get = fake
        try:
            return ai_run._clone_user_team(boot_(), 1, {"locked_gw": locked}, hist, {}, {"bank": 0.5}), calls
        finally:
            ai_run.get = orig

    def test_skips_free_hit_week(self):
        hist = {"chips": [{"name": "freehit", "event": 17}]}
        c, _ = self.run_clone({15: picks(SQUAD16), 16: picks(SQUAD16), 17: picks(FH17, "freehit")}, hist)
        self.assertEqual(sorted(c["squad"]), SQUAD16)
        self.assertEqual(c["gw"], 16)
        self.assertEqual(set(c["buys"]), set(SQUAD16))

    def test_detects_free_hit_by_payload_only(self):
        c, _ = self.run_clone({16: picks(SQUAD16), 17: picks(FH17, "freehit")}, {"chips": []})
        self.assertEqual(sorted(c["squad"]), SQUAD16)

    def test_detects_free_hit_by_chips_only_without_fetching_it(self):
        hist = {"chips": [{"name": "freehit", "event": 17}]}
        c, calls = self.run_clone({16: picks(SQUAD16), 17: picks(FH17)}, hist)
        self.assertEqual(sorted(c["squad"]), SQUAD16)
        self.assertFalse(any("/event/17/" in u for u in calls))

    def test_normal_week_unchanged(self):
        c, calls = self.run_clone({16: picks(FH17), 17: picks(SQUAD16)}, {"chips": []})
        self.assertEqual(sorted(c["squad"]), SQUAD16)
        self.assertEqual(c["gw"], 17)
        self.assertFalse(any("/event/16/" in u for u in calls))
        self.assertEqual(c["bank"], 0.5)

    def test_free_hit_then_missing_earlier_picks_gives_none(self):
        hist = {"chips": [{"name": "freehit", "event": 17}]}
        c, _ = self.run_clone({17: picks(FH17, "freehit")}, hist)
        self.assertIsNone(c)

    def test_free_hit_then_one_missing_week_falls_back_further(self):
        hist = {"chips": [{"name": "freehit", "event": 17}]}
        c, _ = self.run_clone({15: picks(SQUAD16), 16: {"picks": []}, 17: picks(FH17, "freehit")}, hist)
        self.assertEqual(c["gw"], 15)
        self.assertEqual(sorted(c["squad"]), SQUAD16)

    def test_locked_gw_fetch_failure_still_raises(self):
        with self.assertRaises(OSError):
            self.run_clone({16: picks(SQUAD16)}, {"chips": []})


class SnapshotFromRevertedSquad(unittest.TestCase):
    def test_build_snapshot_valid_when_plan_and_planner_use_the_same_squad(self):
        boot = boot_()
        names = {e["id"]: e for e in boot["elements"]}
        rows = [[POSN[names[i]["element_type"]], names[i]["web_name"], f"T{names[i]['team']}"] for i in SQUAD16]
        out, inn = names[15], names[20]       # sell a FWD from the squad (id 15), buy P20 (DEF) would break position: use id 14 -> 19
        out, inn = names[14], names[19]
        self.assertEqual(out["element_type"], inn["element_type"])
        step = {"gw": 18, "hits": 0, "captain": "P13", "moves": [{"out": out["web_name"], "in": inn["web_name"], "pos": POSN[inn["element_type"]],
                                                                   "in_club": f"T{inn['team']}", "xp_in": [4.0]}]}
        data = {"deadline": {"next_gw": 18}, "plan": {"next_gw": 18, "rows": rows}, "planner": {"steps": [step], "xp0": {r[1]: 3.0 for r in rows}}}
        snap = rec_log.build_snapshot(data, boot, datetime(2026, 12, 28, tzinfo=timezone.utc), sha="x")
        self.assertIsNotNone(snap)
        self.assertEqual(snap["gw"], 18)

    def test_build_snapshot_none_when_move_sells_a_player_outside_the_plan_squad(self):
        boot = boot_()
        names = {e["id"]: e for e in boot["elements"]}
        rows = [[POSN[names[i]["element_type"]], names[i]["web_name"], f"T{names[i]['team']}"] for i in SQUAD16]
        out, inn = names[16], names[1]      # P16 (GKP) is not in the rows
        step = {"gw": 18, "hits": 1, "captain": "P13", "moves": [{"out": "P16", "in": "P17", "pos": "GKP", "in_club": "T1", "xp_in": [4.0]}]}
        data = {"deadline": {"next_gw": 18}, "plan": {"next_gw": 18, "rows": rows}, "planner": {"steps": [step], "xp0": {}}}
        self.assertIsNone(rec_log.build_snapshot(data, boot, datetime(2026, 12, 28, tzinfo=timezone.utc)))


if __name__ == "__main__":
    unittest.main()
