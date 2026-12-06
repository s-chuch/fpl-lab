import sys, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import espn_stats, signals

SUMMARY = {"rosters": [
    {"team": {"abbreviation": "MNC"}, "roster": [
        {"athlete": {"displayName": "Erling Haaland"}, "stats": [{"name": "appearances", "value": 1}, {"name": "totalShots", "value": 5}, {"name": "shotsOnTarget", "value": 3}, {"name": "totalGoals", "value": 1}, {"name": "goalAssists", "value": 0}]},
        {"athlete": {"displayName": "Bench Guy"}, "stats": [{"name": "appearances", "value": 0}, {"name": "totalShots", "value": 0}]}]}]}
BOOT = {"teams": [{"id": 1, "short_name": "MCI"}],
        "elements": [{"id": 9, "team": 1, "first_name": "Erling", "second_name": "Haaland", "web_name": "Haaland", "element_type": 4, "now_cost": 150, "selected_by_percent": "70", "minutes": 1200},
                     {"id": 8, "team": 1, "first_name": "Phil", "second_name": "Foden", "web_name": "Foden", "element_type": 3, "now_cost": 80, "selected_by_percent": "10", "minutes": 900}]}


class EspnStats(unittest.TestCase):
    def test_parse_summary_keeps_only_players_who_appeared_and_maps_the_club(self):
        rows = espn_stats.parse_summary(SUMMARY)
        self.assertEqual(rows, [["MCI", "Erling Haaland", 5, 3, 1, 0]])

    def test_window_uses_last_n_appearances_and_respects_before(self):
        ev = {str(i): {"d": f"2026-11-{10 + i:02d}T15:00Z", "p": [["MCI", "Erling Haaland", 3, 1, i % 2, 0]]} for i in range(6)}
        w = espn_stats.player_windows({"events": ev}, BOOT, n=4)[9]
        self.assertEqual((w["apps"], w["shots"]), (4, 12))
        early = espn_stats.player_windows({"events": ev}, BOOT, before="2026-11-13T00:00", n=4)[9]
        self.assertEqual(early["apps"], 3)                                     # matches on the 10th, 11th and 12th only

    def test_goal_list_needs_ten_shots_and_at_most_one_goal(self):
        ev = {str(i): {"d": f"2026-11-{10 + i:02d}T15:00Z", "p": [["MCI", "Erling Haaland", 3, 1, 0, 0], ["MCI", "Phil Foden", 3, 1, 1, 0]]} for i in range(12)}
        with mock.patch.object(signals, "starter_share", return_value=0.9):
            res = signals._imminent_espn(BOOT, [], 10, None, cache={"events": ev}, save=False)
        self.assertEqual(res["source"], "espn"); self.assertEqual(res["rule"], 4)
        self.assertEqual([x["name"] for x in res["goal"]], ["Haaland"])     # both have 12 shots in four appearances; Foden scored in each match (4 goals), so he is out
