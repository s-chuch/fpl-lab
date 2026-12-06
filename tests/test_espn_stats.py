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


class FetchNew(unittest.TestCase):
    FX = [{"kickoff_time": "2026-11-21T15:00:00Z", "finished": True}]

    def _scoreboard(self, n):
        return {"events": [{"id": str(i), "date": "2026-11-21T15:00Z", "status": {"type": {"completed": True}}} for i in range(n)]}

    def test_matches_over_the_per_run_cap_are_fetched_on_the_next_run(self):
        def fake(url):
            return self._scoreboard(5) if "scoreboard" in url else {"rosters": SUMMARY["rosters"]}
        with mock.patch.object(espn_stats, "_get", side_effect=fake) as g:
            cache, n1, missing1 = espn_stats.fetch_new(self.FX, {"v": 1, "days": {}, "events": {}}, max_fetch=3)
            self.assertEqual((n1, missing1, len(cache["events"])), (3, 2, 3))
            cache, n2, missing2 = espn_stats.fetch_new(self.FX, cache, max_fetch=3)
            self.assertEqual((n2, missing2, len(cache["events"])), (2, 0, 5))
            calls = [c.args[0] for c in g.call_args_list if "scoreboard" in c.args[0]]
            self.assertEqual(len(calls), 1)                      # the finished day was not asked for twice
            cache, n3, _ = espn_stats.fetch_new(self.FX, cache, max_fetch=3)
            self.assertEqual(n3, 0)                              # nothing left to fetch


class FallbackChain(unittest.TestCase):
    ESPN = {"source": "espn", "rule": 4, "goal": [{"name": "A"}], "assist": [], "assist_rule": "x"}
    PL = {"source": "pl", "rule": 3, "goal": [{"name": "P"}], "assist": [{"name": "Q"}], "assist_rule": "y"}

    def run_chain(self, espn, pl):
        with mock.patch("understat.match_to_fpl", side_effect=RuntimeError("down")), mock.patch.object(signals, "_imminent_understat", side_effect=RuntimeError("down")), \
             mock.patch.object(signals, "_imminent_espn", side_effect=espn if isinstance(espn, Exception) else None, return_value=None if isinstance(espn, Exception) else espn), \
             mock.patch.object(signals, "_imminent_pl", side_effect=pl if isinstance(pl, Exception) else None, return_value=None if isinstance(pl, Exception) else pl), \
             mock.patch.object(signals, "_imminent_fpl", return_value={"source": "fpl"}):
            return signals._imminent_returns({}, [], [], [], 10)

    def test_espn_goals_with_pl_assists(self):
        r = self.run_chain(dict(self.ESPN), self.PL)
        self.assertEqual((r["source"], r["assist_source"], r["assist"][0]["name"]), ("espn", "pl", "Q"))

    def test_espn_alone(self):
        self.assertEqual(self.run_chain(dict(self.ESPN), None)["assist"], [])

    def test_pl_when_espn_fails(self):
        self.assertEqual(self.run_chain(OSError("blocked"), self.PL)["source"], "pl")

    def test_fpl_when_both_fail(self):
        self.assertEqual(self.run_chain(OSError("blocked"), OSError("blocked"))["source"], "fpl")
