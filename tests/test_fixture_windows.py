"""Buy/Sell fixture windows and rest-days rotation flags, plus wiring on both dashboards."""
import json
import unittest
from pathlib import Path

import fixture_windows as fw

ROOT = Path(__file__).resolve().parents[1]


def cell(gw, ease, blank=False):
    if blank:
        return {"gw": gw, "fixtures": []}
    return {"gw": gw, "fixtures": [{"opp": "OPP", "side": "H", "att": ease, "def": ease}]}


def swing(rows, gws=None):
    gws = gws or list(range(18, 18 + len(next(iter(rows.values()))[1])))
    clubs = []
    for club, (own, eases) in rows.items():
        clubs.append({"club": club, "own": own, "cells": [cell(g, e, e is None) for g, e in zip(gws, eases)]})
    return {"gws": gws, "clubs": clubs}


class Windows(unittest.TestCase):
    def test_easy_run_now_is_buy(self):
        label, why, runs = fw.classify([2.0, 2.2, 3.5], own=0)
        self.assertEqual(label, "Buy")
        self.assertIn("starts now", why)
        self.assertEqual(runs, [(0, 1)])

    def test_easy_run_soon_is_prepare(self):
        label, why, _ = fw.classify([3.4, 2.1, 2.0, 3.8], own=1)
        self.assertEqual(label, "Prepare")
        self.assertIn("starts in 1 GW", why)

    def test_hard_run_sells_owned_and_avoids_others(self):
        self.assertEqual(fw.classify([3.6, 3.8, 4.0, 3.7], own=2)[0], "Sell")
        self.assertEqual(fw.classify([3.6, 3.8, 4.0, 3.7], own=0)[0], "Avoid")

    def test_mixed_is_hold(self):
        self.assertEqual(fw.classify([3.0, 3.1, 2.9, 3.0], own=0)[0], "Hold")

    def test_blank_breaks_an_easy_run(self):
        self.assertEqual(fw.easy_runs([2.0, None, 2.0]), [])

    def test_build_groups_and_orders_clubs(self):
        out = fw.build_fixture_windows(swing({
            "AAA": (1, [2.0, 2.1, 3.4, 3.6, 3.2, 3.0]),
            "BBB": (0, [3.8, 3.9, 3.7, 3.6, 3.5, 3.8]),
        }))
        self.assertEqual(out["gw"], 18)
        self.assertEqual(out["gws"], [18, 19, 20, 21, 22, 23])
        labels = {c["club"]: c["label"] for c in out["clubs"]}
        self.assertEqual(labels["AAA"], "Buy")
        self.assertEqual(labels["BBB"], "Avoid")
        self.assertEqual([c["label"] for c in out["clubs"]], ["Buy", "Avoid"])
        self.assertEqual(fw.build_fixture_windows({}), {})


class RestDays(unittest.TestCase):
    def boot(self):
        return {"teams": [{"id": 1, "short_name": "AAA"}, {"id": 2, "short_name": "BBB"}]}

    def fixtures(self):
        # AAA plays Saturday then Tuesday (2 full days). BBB plays Saturday then the next Saturday (6).
        return [
            {"event": 17, "kickoff_time": "2026-12-26T15:00:00Z", "team_h": 1, "team_a": 2},
            {"event": 18, "kickoff_time": "2026-12-29T20:00:00Z", "team_h": 1, "team_a": 2},
            {"event": 19, "kickoff_time": "2027-01-02T15:00:00Z", "team_h": 2, "team_a": 1},
        ]

    def test_short_turnaround_is_flagged(self):
        out = fw.build_rest_days(self.boot(), self.fixtures(), {"gws": [18], "clubs": [{"club": "AAA", "own": 2}]},
                                 calendar_path=ROOT / "missing-cup-calendar.json")
        aaa = next(c for c in out["clubs"] if c["club"] == "AAA")
        gw18 = next(c for c in aaa["cells"] if c["gw"] == 18)
        self.assertEqual(gw18["rest"], 2)
        self.assertEqual(gw18["band"], "red")
        self.assertTrue(gw18["flag"])
        self.assertTrue(any(f["club"] == "AAA" and f["gw"] == 18 and f["own"] == 2 for f in out["flags"]))
        self.assertTrue(out["calendar"].startswith("fallback"))

    def test_cup_match_shortens_rest(self):
        cal = ROOT / "tests" / "_cup_calendar_fixture.json"
        cal.write_text(json.dumps({"matches": [
            {"club": "BBB", "kickoff_utc": "2026-12-30T20:00Z", "competition": "EFL Cup"}
        ]}))
        try:
            out = fw.build_rest_days(self.boot(), self.fixtures(), {"gws": [19], "clubs": []}, calendar_path=cal)
        finally:
            cal.unlink()
        bbb = next(c for c in out["clubs"] if c["club"] == "BBB")
        gw19 = next(c for c in bbb["cells"] if c["gw"] == 19)
        # Previous BBB match becomes the Dec 30 cup tie, not the Dec 29 league game.
        self.assertEqual(gw19["prev"], "EFL Cup")
        self.assertEqual(gw19["rest"], 2)
        self.assertEqual(out["calendar"], "cup_calendar.json")

    def test_committed_calendar_loads(self):
        cal, ok = fw.load_calendar()
        self.assertTrue(ok)
        self.assertGreater(sum(len(v) for v in cal.values()), 0)

    def test_bands(self):
        self.assertEqual(fw.rest_band(5), "dark-green")
        self.assertEqual(fw.rest_band(4), "light-green")
        self.assertEqual(fw.rest_band(3), "yellow")
        self.assertEqual(fw.rest_band(2), "red")
        self.assertIsNone(fw.rest_band(None))


class Wiring(unittest.TestCase):
    def test_both_dashboards_load_windows_on_strategy_fixtures(self):
        for page in ("index.html", "bacalhau.html"):
            html = (ROOT / page).read_text()
            self.assertIn('src="windows.js', html, page)
            self.assertIn('id="windowsHost"', html, page)
            for card in ("buySellCard(D)", "restDaysCard(D)"):          # each is built in its own guard
                self.assertIn(card, html, page)
            self.assertIn('src="freehit-view.js', html, page)
            self.assertIn('renderFreeHitPlanner(D,"fh")', html, page)

    def test_refresh_hooks_and_workflow(self):
        refresh = (ROOT / "refresh.py").read_text()
        self.assertIn('data["fixture_windows"]', refresh)
        self.assertIn('data["rest_days"]', refresh)
        self.assertIn('data["freehit_planner"]', refresh)
        wf = (ROOT / ".github/workflows/refresh.yml").read_text()
        self.assertIn("pip install ", wf)
        self.assertIn("scipy>=1.11,<2", wf)
        self.assertIn("actions/checkout@v6", wf)
        self.assertIn("actions/setup-python@v6", wf)
        self.assertIn("fixture_windows.py freehit_planner.py", wf)
        for name in ("fixture_windows.py", "cup_calendar.json", "windows.js", "freehit_planner.py", "freehit-view.js"):
            self.assertIn(f'- "{name}"', wf)

    def test_season_log_fits_mobile(self):
        css = (ROOT / "dashboard.css").read_text()
        self.assertIn("#season .table-scroll th", css)
        self.assertIn("Free Hit planner", css)
