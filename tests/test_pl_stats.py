import sys, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pl_stats, signals

BOOT = {"teams": [{"id": 1, "short_name": "MUN"}, {"id": 2, "short_name": "LIV"}],
        "elements": [{"id": 10, "team": 1, "first_name": "Bruno Miguel", "second_name": "Borges Fernandes", "web_name": "B.Fernandes", "element_type": 3, "now_cost": 90, "selected_by_percent": "20", "minutes": 1170},
                     {"id": 11, "team": 2, "first_name": "Mohamed", "second_name": "Salah", "web_name": "Salah", "element_type": 3, "now_cost": 140, "selected_by_percent": "40", "minutes": 1100},
                     {"id": 12, "team": 1, "first_name": "Bruno", "second_name": "Other", "web_name": "Other", "element_type": 3, "now_cost": 50, "selected_by_percent": "1", "minutes": 900}]}
TOT = {1: {"name": "Bruno Fernandes", "club": "MUN", "shots": 48, "sot": 13, "big": 3, "big_cc": 6, "cc": 40},
       2: {"name": "Mohamed Salah", "club": "LIV", "shots": 30, "sot": 10, "big": 2, "big_cc": 3, "cc": 20}}


class PlStats(unittest.TestCase):
    def test_matching_by_club_and_name(self):
        m = pl_stats.match_to_fpl(TOT, BOOT)
        self.assertEqual(set(m), {10, 11})
        self.assertEqual(m[10][0], 48)

    def test_gw_done(self):
        fx = [{"event": 3, "finished": True}, {"event": 3, "finished_provisional": True}, {"event": 4, "finished": True}, {"event": 4, "finished": False}]
        self.assertEqual(pl_stats.gw_done(fx), 3)
        self.assertIsNone(pl_stats.gw_done([{"event": 1, "finished": False}]))

    def test_snapshot_once_and_window(self):
        log = {"v": 1, "snaps": {}}
        log = pl_stats.add_snapshot(log, 10, {10: [10, 3, 1, 1, 8]})
        again = pl_stats.add_snapshot(log, 10, {10: [99, 9, 9, 9, 99]})       # first sight wins
        self.assertEqual(again["snaps"]["10"]["10"][0], 10)
        self.assertIsNone(pl_stats.window(log, 10))                            # one snapshot: nothing to difference
        log = pl_stats.add_snapshot(log, 12, {10: [22, 7, 2, 3, 14]})
        start, end, d = pl_stats.window(log, 12)
        self.assertEqual((start, end, d[10]), (10, 12, [12, 4, 1, 2, 6]))

    def test_imminent_list_from_snapshots(self):
        log = {"v": 1, "snaps": {"10": {"10": [10, 3, 1, 1, 8], "11": [10, 3, 1, 1, 8]}}}
        totals = {1: {**TOT[1], "shots": 24, "cc": 20}, 2: {**TOT[2], "shots": 14, "cc": 10}}     # +14 / +12 shots, +12 / +2 chances (Bruno Fernandes: MUN)
        fx = [{"event": 12, "finished": True}]
        boot = {**BOOT, "elements": [dict(e, minutes=1100) for e in BOOT["elements"]]}
        hist = {"history": [{"round": 11, "minutes": 90, "goals_scored": 0, "assists": 0}, {"round": 12, "minutes": 90, "goals_scored": 1, "assists": 0}]}
        with mock.patch.object(signals, "get", return_value=hist), mock.patch.object(signals, "starter_share", return_value=0.9), mock.patch.object(signals, "MIN_PL_MATCHED", 1), \
             mock.patch("pl_stats.match_to_fpl", return_value={10: [24, 6, 2, 3, 20], 11: [14, 5, 1, 2, 10]}):
            res = signals._imminent_pl(boot, [], 10, None, totals=totals, allfx=fx, log=log, save=False)
        self.assertEqual(res["source"], "pl"); self.assertEqual(res["rule"], 3)
        names = [x["name"] for x in res["goal"]]
        self.assertIn("B.Fernandes", names)

    def test_none_until_two_snapshots(self):
        fx = [{"event": 12, "finished": True}]
        with mock.patch("pl_stats.match_to_fpl", return_value={i: [1, 1, 1, 1, 1] for i in range(300)}):
            self.assertIsNone(signals._imminent_pl(BOOT, [], 10, None, totals=TOT, allfx=fx, log={"v": 1, "snaps": {}}, save=False))


if __name__ == "__main__":
    unittest.main()


class PlStatus(unittest.TestCase):
    def test_failure_is_recorded_not_raised(self):
        with mock.patch.object(signals, "_imminent_espn", return_value=None), mock.patch.object(signals, "_imminent_pl", side_effect=OSError("blocked")), \
             mock.patch.object(signals, "_imminent_fpl", return_value={"source": "fpl"}), mock.patch.object(signals, "_imminent_understat", side_effect=RuntimeError("down")):
            r = signals._imminent_returns({}, [], [], [], 10)
        self.assertEqual(r["source"], "fpl")
        self.assertFalse(signals.PL_STATUS["ok"]); self.assertIn("blocked", signals.PL_STATUS["note"])
