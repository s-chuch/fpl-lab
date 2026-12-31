"""Players due back, approved hits, blanks / doubles in Buy / Sell windows, and one failed source out of several."""
import json
import unittest
import urllib.error
from datetime import date, datetime, timezone
from unittest import mock

import ai_team
import check_data
import fitness
import fixture_windows as fw
import fixtures_external as fe
import refresh


class DueBack(unittest.TestCase):
    ban = {"status": "s", "news": "Suspended until 6 Jan", "chance_of_playing_next_round": 0}
    injury = {"status": "i", "news": "Thigh injury - Expected back 2 Jan", "chance_of_playing_next_round": 0}

    def test_year_is_the_nearest(self):
        self.assertEqual(fitness.return_date("Suspended until 6 Jan", date(2026, 12, 30)), date(2027, 1, 6))
        self.assertEqual(fitness.return_date("Expected back 28 Dec", date(2027, 1, 2)), date(2026, 12, 28))
        self.assertIsNone(fitness.return_date("Knee injury - Unknown return date", date(2027, 1, 2)))
        self.assertIsNone(fitness.return_date("Suspended until 31 Feb", date(2027, 1, 2)))

    def test_ban_ends_with_the_named_match(self):
        a = lambda ahead, *d: fitness.ahead_avail(self.ban, 0.0, ahead, list(d))
        self.assertEqual(a(0, "2027-01-02"), 0)
        self.assertEqual(a(1, "2027-01-05"), 0)
        self.assertEqual(a(1, "2027-01-06"), 1)
        self.assertEqual(a(1, "2027-01-04", "2027-01-07"), 0.5)     # back for one match of a double
        self.assertEqual(a(1), 0)                                    # blank or no kick-off yet

    def test_injury_comes_back_as_a_doubt_that_fades(self):
        a = lambda d: fitness.ahead_avail(self.injury, 0.0, 1, [d])
        self.assertEqual(a("2027-01-05"), 0.5)
        self.assertEqual(a("2027-01-16"), 1 - 0.5 * 0.25)
        self.assertEqual(fitness.ahead_avail({"status": "i", "news": "Knee injury - Unknown return date"}, 0.0, 3, ["2027-01-16"]), 0)
        self.assertEqual(fitness.ahead_avail({"status": "u", "news": "Joined X until 6 Jan"}, 0.0, 3, ["2027-01-16"]), 0)

    def test_doubts_are_unchanged(self):
        for av in (0.25, 0.5, 0.75, 1.0):
            for k in range(4):
                self.assertEqual(fitness.ahead_avail({"status": "d"}, av, k, ["2027-01-05"]), fitness.fade(av, k))

    def test_player_values(self):
        el = {"id": 1, "web_name": "X", "team": 1, "element_type": 4, "now_cost": 100, "minutes": 1500, "starts": 17, "expected_goals_per_90": "0.8", "expected_assists_per_90": "0.1",
              "expected_goals": "13", "expected_assists": "2", "ep_next": "0.0", "bonus": 10, "selected_by_percent": "50", **self.ban}
        boot = {"teams": [{"id": 1, "short_name": "AAA"}], "elements": [el]}
        fx = lambda d: {1: [{"opp": "BBB", "side": "H", "fdr": 3, "date": d}]}
        v = ai_team.player_values(boot, fx("2027-01-02"), fx("2027-01-06"), 18, fix_third=fx("2027-01-16"))[1]
        self.assertEqual((v["xp"], v["avail"]), (0, 0))
        self.assertGreater(v["xp2"], 3)
        self.assertGreater(v["xp3"], 3)
        w = ai_team.player_values(boot, fx("2027-01-06"), {}, 18, ahead=1)[1]
        self.assertAlmostEqual(w["xp"], v["xp2"], places=1)
        self.assertEqual(w["avail"], 1)


class ApprovedHit(unittest.TestCase):
    def test_counts_as_the_gate_judged_it(self):
        free = {"gain": 3.0, "hit": False}
        hit = {"gain": 3.4, "hit": True, "hit_net": 3.2}
        self.assertAlmostEqual(ai_team._net_gain([free, hit]) - ai_team._net_gain([free]), 3.2)
        self.assertEqual(ai_team._net_gain([{"gain": 3.0, "hit": True}]), -1.0)


def cell(gw, *vals):
    return {"gw": gw, "fixtures": [{"opp": "OPP", "side": "H", "att": v, "def": v} for v in vals]}


class WindowLabels(unittest.TestCase):
    def label(self, *cells):
        sw = {"gws": list(range(20, 20 + len(cells))), "clubs": [{"club": "AAA", "own": 1, "cells": [cell(20 + i, *c) for i, c in enumerate(cells)]}]}
        c = fw.build_fixture_windows(sw)["clubs"][0]
        return c["label"], c

    def test_double_is_never_worse_than_a_single(self):
        self.assertEqual(self.label((3.4, 3.4), (3.4,), (3.4,))[0], "Hold")
        self.assertEqual(self.label((3.4,), (3.4,), (3.4,))[0], "Sell")
        self.assertEqual(self.label((4.5, 4.5), (3.0,))[1]["cells"][0]["ease"], 4.5)      # the page still shows the mean

    def test_blanks_count_as_hard(self):
        self.assertEqual(self.label((), (), (3.0,))[0], "Sell")

    def test_an_easier_first_fixture_never_makes_it_worse(self):
        rank = {"Sell": 0, "Hold": 1, "Prepare": 2, "Buy": 3}
        rest = [(2.9, 2.9), (4.0, 2.9), (3.5, 3.5), (4.15, 5.0), (2.3, 2.3), (3.3, 3.4)]
        for r in rest:
            seen = [rank[fw.classify([f / 10, *r], own=1)[0]] for f in range(50, 9, -1)]
            self.assertEqual(seen, sorted(seen), r)

    def test_later_run_is_mentioned(self):
        lab, why, _ = fw.classify([1.65, 4.15, 5.0, 2.3, 2.25, 2.4], own=1)
        self.assertEqual(lab, "Sell")
        self.assertIn("easy this GW, then hard; easy run from +3 GWs", why)


class OneSourceDown(unittest.TestCase):
    NOW = datetime(2027, 1, 21, 9, 0, tzinfo=timezone.utc)
    BOOT = {"teams": [{"id": 1, "short_name": "ARS", "name": "Arsenal"}, {"id": 2, "short_name": "LIV", "name": "Liverpool"}],
            "events": [{"id": 22, "deadline_time": "2027-01-23T13:30:00Z"}]}

    def run_it(self, cache, now, down=()):
        row = lambda d, h, a, s=None: {"DateUtc": d, "HomeTeam": h, "AwayTeam": a, "HomeTeamScore": s, "AwayTeamScore": s}
        feeds = {"epl": [row("2027-01-16 15:00:00Z", "Arsenal", "Liverpool", 1 if now > datetime(2027, 1, 16, 18, tzinfo=timezone.utc) else None), row("2027-01-23 15:00:00Z", "Liverpool", "Arsenal")],
                 "champions-league": [row("2027-01-20 20:00:00Z", "Arsenal", "Inter")]}
        def feed(slug, y):
            if slug in down:
                raise urllib.error.URLError("503")
            return feeds.get(slug, [])
        with mock.patch.object(fe, "_fetch_feed", feed), mock.patch.object(fe, "_fetch_wiki_wikitext", side_effect=OSError("429") if "wiki" in down else None, return_value=""):
            return fe.get_team_recovery(self.BOOT, cache, now)

    def test_the_last_good_copy_is_used(self):
        cache = {}
        before = self.run_it(cache, datetime(2027, 1, 18, 9, 0, tzinfo=timezone.utc))
        self.assertNotIn("stale", before)
        good = self.run_it(json.loads(json.dumps(cache)), self.NOW)["teams"]["ARS"]["rest_days"]
        out = self.run_it(json.loads(json.dumps(cache)), self.NOW, down=("champions-league",))
        self.assertEqual(out["teams"]["ARS"]["rest_days"], good)
        self.assertEqual(good, 3)
        self.assertIn("Champions League not loaded, using the copy from 2027-01-18 09:00 UTC", out["stale"][0])

    def test_without_a_copy_it_says_so(self):
        out = self.run_it({}, self.NOW, down=("champions-league", "wiki"))
        self.assertEqual(len(out["stale"]), 3)
        self.assertIn("no earlier copy", out["stale"][0])


class OneLeagueDown(unittest.TestCase):
    def test_members_come_from_the_last_table(self):
        boot = {"teams": [{"id": 1, "short_name": "AAA"}], "events": [], "elements": [{"id": i, "web_name": f"P{i}", "team": 1, "element_type": 3, "selected_by_percent": "1"} for i in range(1, 16)]}
        picks = {"picks": [{"element": i, "position": i, "multiplier": 1, "is_captain": i == 1} for i in range(1, 16)]}
        def get(url):
            if "leagues-classic" in url:
                raise OSError("503")
            return picks
        entry = {"leagues": {"classic": [{"id": 125784, "name": "L", "entry_rank": 1}]}}
        prev = {"mini": [{"id": 125784, "table": [{"rank": i, "team": f"T{i}", "pts": 100 - i, "entry": i} for i in (1, 2, 3)]}]}
        with mock.patch.object(refresh, "get", get), mock.patch.object(refresh, "rival_context", return_value={}):
            out = refresh.analyze_leagues(boot, entry, refresh.TEAM_ID, 5, deadline_passed=True, prev=prev)
            self.assertEqual(refresh.analyze_leagues(boot, entry, refresh.TEAM_ID, 5, deadline_passed=True)["mini"], [])
        lg = out["mini"][0]
        self.assertEqual([r["pts"] for r in lg["table"]], [99, 98, 97])
        self.assertTrue(lg["stale_since"])
        self.assertEqual(out["_counts_by_league"][125784]["n"], 3)

    def test_a_long_outage_fails_the_check(self):
        d = {"leagues": {"mini": [{"id": 1, "name": "L", "stale_since": "2026-12-01 00:00 UTC"}]}}
        self.assertTrue([p for p in check_data.check("x", d) if "have not loaded since" in p])
