"""Second-half chip windows card: pure builder, wiring, and the promise that nothing decides on it."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import chip_windows as cw


def club(name, own, cells, players=None):
    return {"club": name, "own": own, "players": players or [f"{name}{i}" for i in range(own)],
            "cells": [{"gw": g, "fixtures": [{"opp": "X", "side": "H"}] * n} for g, n in cells]}


def swing(gws, spec):
    """spec: {club: (own, [fixtures per gw])}"""
    return {"gws": gws, "clubs": [club(c, o, list(zip(gws, ns))) for c, (o, ns) in spec.items()]}


def chips(**windows):
    out = []
    for name, (status, used) in windows.items():
        out.append({"chip": name, "label": name, "windows": [
            {"number": 1, "start": 1, "stop": 19, "used_gw": 3, "status": "used"},
            {"number": 2, "start": 20, "stop": 38, "used_gw": used, "status": status}]})
    return out


GWS = [20, 21, 22, 23]
SW = swing(GWS, {
    "AAA": (3, [1, 0, 2, 1]),   # blank GW21, double GW22
    "BBB": (2, [1, 0, 1, 1]),   # blank GW21
    "CCC": (1, [1, 1, 2, 1]),   # double GW22
    "DDD": (0, [1, 0, 1, 2]),   # blank GW21, double GW23 (nobody owned)
})
ALL = chips(freehit=("upcoming", None), bboost=("upcoming", None), **{"3xc": ("upcoming", None)}, wildcard=("upcoming", None))


class Facts(unittest.TestCase):
    def test_counts(self):
        f = {r["gw"]: r for r in cw.gw_facts(SW)}
        self.assertEqual(f[21]["blank_clubs"], ["AAA", "BBB", "DDD"])
        self.assertEqual(f[21]["own_blank"], 5)
        self.assertEqual(f[22]["double_clubs"], ["AAA", "CCC"])
        self.assertEqual(f[22]["own_double"], 4)
        self.assertEqual(f[22]["own_double_clubs"], 2)
        self.assertEqual(f[23]["own_double"], 0)      # the only double is a club nobody owns
        self.assertEqual(f[23]["double_clubs"], ["DDD"])

    def test_no_swing(self):
        self.assertEqual(cw.build_chip_windows(ALL, {}), {})
        self.assertEqual(cw.build_chip_windows(ALL, None), {})


class Candidates(unittest.TestCase):
    def setUp(self):
        self.r = cw.build_chip_windows(ALL, SW, next_gw=18)
        self.by = {c["chip"]: c for c in self.r["chips"]}

    def test_free_hit_is_the_blank(self):
        c = self.by["freehit"]["candidates"]
        self.assertEqual([x["gw"] for x in c], [21])
        self.assertEqual(c[0]["own_blank"], 5)

    def test_bench_boost_and_triple_captain_are_the_double(self):
        self.assertEqual([x["gw"] for x in self.by["bboost"]["candidates"]], [22])
        self.assertEqual(self.by["bboost"]["candidates"][0]["own_double"], 4)
        self.assertEqual([x["gw"] for x in self.by["3xc"]["candidates"]], [22])

    def test_wildcard_plays_the_week_before(self):
        c = self.by["wildcard"]["candidates"]
        self.assertEqual({x["gw"]: x["play_gw"] for x in c}, {21: 20, 22: 21})
        self.assertEqual(c[0]["gw"], 21)               # 5 blanks beat 4 doubles

    def test_zero_is_not_listed_and_top_n(self):
        many = swing(list(range(20, 28)), {"A": (2, [0, 2, 0, 2, 0, 2, 0, 2])})
        c = {x["chip"]: x for x in cw.build_chip_windows(ALL, many, next_gw=20)["chips"]}
        self.assertEqual(len(c["freehit"]["candidates"]), 3)
        self.assertEqual([x["gw"] for x in c["freehit"]["candidates"]], [20, 22, 24])   # tie: earliest first
        quiet = swing(GWS, {"A": (2, [1, 1, 1, 1])})
        q = cw.build_chip_windows(ALL, quiet, next_gw=20)
        self.assertTrue(all(not x["candidates"] for x in q["chips"]))

    def test_chip_not_held_is_left_out(self):
        ch = chips(freehit=("used", 25), bboost=("upcoming", None))
        r = cw.build_chip_windows(ch, SW, next_gw=20)
        self.assertEqual([c["chip"] for c in r["chips"]], ["bboost"])

    def test_window_bounds(self):
        # a window that closes at GW21 cannot offer GW22; one that opens at GW22 cannot offer GW21
        ch = [{"chip": "bboost", "windows": [{"number": 2, "start": 20, "stop": 21, "used_gw": None, "status": "open"}]}]
        self.assertEqual(cw.build_chip_windows(ch, SW, next_gw=20)["chips"][0]["candidates"], [])
        ch = [{"chip": "freehit", "windows": [{"number": 2, "start": 22, "stop": 38, "used_gw": None, "status": "upcoming"}]}]
        self.assertEqual(cw.build_chip_windows(ch, SW, next_gw=18)["chips"][0]["candidates"], [])

    def test_expired_window_skipped(self):
        ch = [{"chip": "freehit", "windows": [{"number": 1, "start": 1, "stop": 19, "used_gw": None, "status": "expired"}]}]
        self.assertEqual(cw.build_chip_windows(ch, SW, next_gw=20)["chips"], [])

    def test_missing_pieces_do_not_raise(self):
        sw = {"gws": [20, 21], "clubs": [{"club": "A", "cells": []}, {"club": "B"}]}
        r = cw.build_chip_windows(ALL, sw, next_gw=20)
        self.assertTrue(r["advisory"])


class Wiring(unittest.TestCase):
    def test_refresh_wraps_in_section_after_swing(self):
        src = (ROOT / "refresh.py").read_text()
        self.assertRegex(src, r'section\("chip_windows",\s*chip_windows\.build_chip_windows')
        self.assertLess(src.index('section("swing"'), src.index('section("chip_windows"'))

    def test_no_decision_code_reads_it(self):
        for f in ("planner.py", "ai_chips.py", "ai_team.py", "ai_run.py", "ai_decisions.py", "freehit_planner.py",
                  "wildcard_recommend.py", "chips.py", "signals.py"):
            self.assertIsNone(re.search(r"import chip_windows|from chip_windows|[\"']chip_windows[\"']|\bchip_windows\.", (ROOT / f).read_text()), f)

    def test_both_pages_render_it(self):
        js = (ROOT / "dashboard-common.js").read_text()
        self.assertIn("function chipWindowsCard", js)
        self.assertIn("chipWindowsCard(D", js[js.index("function labChips"):js.index("function labLeague")])
        for page in ("index.html", "bacalhau.html"):
            self.assertIn("chipWindowsCard(D", (ROOT / page).read_text(), page)


if __name__ == "__main__":
    unittest.main()
