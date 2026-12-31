import unittest
import review_overview as RO


def base():
    return {
        "gameweeks": [
            {"gw": 1, "points": 64, "bench": 0, "hits": 0, "rank": 5, "field_avg": 50, "chip": "bboost"},
            {"gw": 3, "points": 80, "bench": 4, "hits": 0, "rank": 5, "field_avg": 50, "chip": "3xc"},
            {"gw": 4, "points": 90, "bench": 9, "hits": 0, "rank": 5, "field_avg": 69, "chip": "freehit"},
            {"gw": 7, "points": 60, "bench": 6, "hits": 4, "rank": 5, "field_avg": 55, "chip": None},
            {"gw": 8, "points": 55, "bench": 3, "hits": 0, "rank": None, "field_avg": None, "chip": None},
        ],
        "captain_board": {
            "gw1": {"you": 20, "process": 20, "hindsight": 20, "mult": 2, "captain": ["Haaland", 10], "vice": ["X", 3], "effective": "Haaland", "best": ["Haaland", 10], "process_pick": ["Haaland", 10, 6]},
            "gw3": {"you": 27, "process": 6, "hindsight": 27, "mult": 3, "chip": "3xc", "captain": ["Haaland", 9], "vice": ["Cherki", 3], "effective": "Haaland", "best": ["Haaland", 9], "process_pick": ["Fernandes", 2, 12]},
            "gw4": {"you": 10, "process": 10, "hindsight": 10, "mult": 2, "captain": ["A", 5], "vice": ["B", 5], "effective": "A", "best": ["A", 5], "process_pick": ["A", 5, 1]},
            "gw7": {"you": 14, "process": 18, "hindsight": 30, "mult": 2, "captain": ["Haaland", 0], "vice": ["De Cuyper", 7], "effective": "De Cuyper", "best": ["Gomez", 15], "process_pick": ["Silva", 9, 5]},
        },
        "bench_audit": {
            "gw3": {"you": 80, "process": 84, "hindsight": 90, "basis": "xp"},
            "gw4": {"you": 90, "process": 90, "hindsight": 95, "basis": "minutes"},
            "gw7": {"you": 60, "process": 63, "hindsight": 70, "basis": "xp"},
        },
        "transfers": [
            {"gw": 4, "out": "Free Hit", "inn": "10 moves", "net": "0", "chip": "freehit"},
            {"gw": 7, "out": "A", "inn": "B", "net": "+16"},
            {"gw": 7, "out": "C", "inn": "D", "net": "-5"},
            {"gw": 8, "out": "E", "inn": "F", "net": "+3"},
            {"gw": 3, "out": "\u2014", "inn": "ROLL", "net": "0"},
        ],
        "chips_official": {"bboost": 1, "3xc": 3, "freehit": 4, "wildcard": None},
        "chip_net": {"bboost": {"net": 12}, "3xc": {"net": 18}, "freehit": {"net": -9}},
        "ai_team": {
            "history": {
                "gw7": {"captain": 2, "result": {"final": True, "lines": [
                    {"id": 1, "name": "Raya", "pts": 5, "mult": 1}, {"id": 2, "name": "Haaland", "pts": 6, "mult": 2}]},
                    "vs_you": {"you": 56, "ai": 50, "gap": 6}},
                "gw8": {"captain": 2, "result": {"final": False, "lines": [{"id": 2, "name": "Haaland", "pts": 3, "mult": 3}]}},
            },
            "reviews": {"7": {"captain": {"regret": 7, "best": "Gomez", "best_pts": 19, "mult": 2}}},
        },
    }


class Overview(unittest.TestCase):
    def setUp(self):
        self.o = RO.build(base())
        self.w = {w["gw"]: w for w in self.o["weeks"]}

    def test_triple_captain(self):
        c = self.w[3]["captain"]
        self.assertEqual((c["raw"], c["mult"], c["pts"]), (9, 3, 27))
        self.assertEqual(c["left_vs_process"], 14)          # two of the three multiples move
        self.assertEqual(c["left_vs_best"], 0)

    def test_vice_takeover(self):
        c = self.w[7]["captain"]
        self.assertTrue(c["vice_took_over"])
        self.assertEqual((c["name"], c["raw"], c["pts"]), ("De Cuyper", 7, 14))
        self.assertEqual((c["left_vs_best"], c["left_vs_process"]), (-8, -2))               # one of the two multiples moves
        self.assertEqual(c["best"], {"name": "Gomez", "pts": 30})

    def test_ai_captain(self):
        a = self.w[7]["ai_captain"]
        self.assertEqual((a["name"], a["raw"], a["mult"], a["pts"], a["final"], a["regret"]), ("Haaland", 6, 2, 12, True, 7))
        self.assertEqual(a["best"], {"name": "Gomez", "pts": 19})
        p = self.w[8]["ai_captain"]
        self.assertFalse(p["final"])
        self.assertEqual((p["pts"], p["regret"], p["best"]), (9, None, None))

    def test_no_ai_before_gw7(self):
        for g in (1, 3, 4):
            self.assertIsNone(self.w[g]["ai_captain"])
            self.assertIsNone(self.w[g]["vs_ai"])
        self.assertEqual(self.w[7]["vs_ai"], {"you": 56, "ai": 50, "gap": 6})

    def test_bench(self):
        self.assertIsNone(self.w[1]["bench"])           # Bench Boost week: no audit
        self.assertEqual(self.w[7]["bench"], {"left_on_bench": 6, "vs_process": -3, "vs_hindsight": -10, "basis": "xp"})

    def test_transfers(self):
        t = self.w[7]["transfers"]
        self.assertEqual([m["net"] for m in t["moves"]], [16, -5])
        self.assertEqual((t["hits"], t["net"], t["after_hits"], t["chip_week"]), (4, 11, 7, False))
        self.assertEqual(t["moves"][0], {"out": "A", "in": "B", "net": 16})
        self.assertEqual(self.w[3]["transfers"]["moves"], [])       # ROLL skipped

    def test_chip_week(self):
        t = self.w[4]["transfers"]
        self.assertEqual((t["moves"], t["net"], t["after_hits"], t["chip_week"]), ([], 0, 0, True))
        self.assertEqual(self.w[4]["status"], "final")

    def test_status(self):
        self.assertEqual(self.w[1]["status"], "final")       # Bench Boost: no bench audit by design
        self.assertEqual(self.w[3]["status"], "final")
        self.assertEqual(self.w[7]["status"], "final")
        p = self.w[8]
        self.assertEqual(p["status"], "provisional")
        self.assertIsNone(p["captain"]); self.assertIsNone(p["bench"])
        self.assertIsNone(p["rank"]); self.assertEqual(p["net"], 55)
        self.assertEqual(p["transfers"]["moves"], [{"out": "E", "in": "F", "net": 3}])

    def test_totals_consistent(self):
        t = self.o["totals"]
        ws = self.o["weeks"]
        self.assertEqual(t["weeks"], len(ws))
        self.assertEqual(t["captain"]["n"], 4)
        self.assertEqual(t["captain"]["you_pts"], 20 + 27 + 10 + 14)
        self.assertEqual(t["captain"]["left"], sum(w["captain"]["left_vs_best"] for w in ws if w["captain"]))
        self.assertEqual(t["captain"]["left_vs_process"], sum(w["captain"]["left_vs_process"] for w in ws if w["captain"]))
        self.assertEqual(t["ai_captain"], {"n": 1, "you_pts": 14, "ai_pts": 12})   # gw8 is provisional and has no captain row
        self.assertEqual(t["bench"], {"n": 3, "left_on_bench": 19, "vs_process": -7, "vs_hindsight": -25})
        self.assertEqual(t["transfers"], {"moves": 3, "hits": 4, "net": 14, "after_hits": 10})
        self.assertEqual(t["vs_ai"], {"n": 1, "gap": 6})
        self.assertEqual(t["chips"], {"bboost": {"gw": 1, "net": 12}, "3xc": {"gw": 3, "net": 18}, "freehit": {"gw": 4, "net": -9}})

    def test_empty_and_odd(self):
        for d in ({}, None, {"gameweeks": []}, {"gameweeks": None}, {"gameweeks": ["x", {"gw": "?"}, {"gw": 2}], "captain_board": [], "ai_team": "no", "transfers": "no", "bench_audit": 5}):
            o = RO.build(d)
            self.assertEqual(o["v"], 1)
            t = o["totals"]
            self.assertEqual(t["captain"]["n"], 0)
            self.assertEqual(t["transfers"]["moves"], 0)
            self.assertEqual(t["weeks"], len(o["weeks"]))
        self.assertEqual(RO.build({})["weeks"], [])

    def test_bad_week_does_not_blank(self):
        d = base()
        d["captain_board"]["gw7"] = {"you": "??", "mult": "x", "captain": 5}
        o = RO.build(d)
        self.assertEqual(len(o["weeks"]), 5)


if __name__ == "__main__":
    unittest.main()
