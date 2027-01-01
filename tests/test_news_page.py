"""news_page.py: Intel > News shows only sentences from the scraped sites. Offline."""
import json, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
import fpl_common as fc
import news_digest as nd
import news_page as np
from test_news_digest import NOW, boot, el, vals


def f(text, source="Scout", url="https://x/a", **k):
    return dict(text=text, source=source, url=url, **k)


class Page(unittest.TestCase):
    data = {"deadline": {"next_gw": 18}, "plan": {"squad_ids": [1, 3, 4, 5]}}

    def themes(self, **k):
        return dict({"generated_at": "2026-12-29 16:00 UTC", "players": [], "fitness": [], "lineups": None}, **k)

    def build(self, exa=None, **k):
        out = np.build(boot(), self.data, self.themes(**k), exa, NOW)
        self.assertNotIn("error", out)
        return out

    def test_squad_and_others_and_no_model_or_fpl_text(self):
        out = self.build(players=[{"id": 3, "sites": ["Scout"], "lines": [f("Haaland has scored in each of his last four home games.")]},
                                  {"id": 9, "sites": ["Fix"], "lines": [f("Taker missed two big chances in the last match he played.", "Fix")]}])
        g = out["groups"]
        self.assertEqual([r["name"] for r in g["squad"]["said"]], ["Haaland"])
        self.assertEqual([r["name"] for r in g["others"]["said"]], ["Taker"])
        self.assertEqual(g["squad"]["injuries"], [])                 # Hurt and Doubtful are flagged by FPL only: not a site's words
        self.assertNotRegex(json.dumps(out), r"xP|Plan|Hamstring injury|chance of playing")
        for G in g.values():
            for r in G["injuries"] + G["said"]:
                self.assertTrue(all(l["url"].startswith("https://") and l["source"] for l in r["lines"]))

    def test_label_only_for_a_verdict_the_site_states(self):
        out = self.build(players=[{"id": 3, "sites": ["AAFPL"], "lines": [f("Selling Haaland ahead of those fixtures could prove premature.", stance=["sell"]),
                                                                          f("BASH verdict: HOLD, Haaland has the form and the fixtures.", "AAFPL", stance=["hold"])]},
                                  {"id": 4, "sites": ["Scout"], "lines": [f("The club want to keep Barnes amid the talk about his future.", stance=["hold"])]}])
        rows = {r["name"]: r for r in out["groups"]["squad"]["said"]}
        self.assertEqual(rows["Haaland"]["views"], [{"site": "AAFPL", "view": "hold"}])
        self.assertIn("verdict", rows["Haaland"]["lines"][0]["text"])       # his verdict line leads
        self.assertEqual(rows["Barnes"]["views"], [])

    def test_lines_that_are_not_about_him_are_dropped(self):
        bad = ["He is top for shots and only Haaland beats him for big chances.", "Erling Haaland (£15.9m) – FWD, Newcastle – 60.1% TSB",
               "Q: What to do with Erling Haaland (£15.9m)", "Even in this lean spell, his xGI is bettered by only Haaland among forwards.", "We also discuss the fitness of Haaland after his cameo.",
               "Haaland and Barnes are both good options for this gameweek."]
        self.assertEqual(self.build(players=[{"id": 3, "sites": ["Scout"], "lines": [f(t) for t in bad]}])["groups"]["squad"]["said"], [])

    def test_injury_lists_are_one_row_and_not_repeated_below(self):
        t = "Based on updates, Taker (thigh) and Rival (knee) will remain out for some weeks."
        out = self.build(fitness=[dict(f(t), id=9), dict(f(t), id=10), dict(f("Barnes limped off injured in the second half."), id=4)],
                         players=[{"id": 4, "sites": ["Scout"], "lines": [f("Barnes limped off injured in the second half.")]}])
        g = out["groups"]
        self.assertEqual([(r["name"], r["club"]) for r in g["others"]["injuries"]], [("Taker, Rival", "IPS")])
        self.assertEqual([r["name"] for r in g["squad"]["injuries"]], ["Barnes"])
        self.assertEqual(g["squad"]["said"], [])

    def test_lineups_only_for_this_gameweek(self):
        L = {"gw": 18, "url": "https://x/t", "source": "Scout", "read": 20, "clubs": {"NEW": {"xi": [3], "out": [], "banned": [], "doubt": {}, "updated": "Tue"},
             "IPS": {"xi": [], "out": [9], "banned": [], "doubt": {"10": 50}, "updated": "Tue"}}}
        out = self.build(lineups=L)
        self.assertEqual([(r["name"], r["key"]) for r in out["groups"]["squad"]["injuries"]], [("Barnes", "Not starting")])
        self.assertEqual({(r["name"], r["key"]) for r in out["groups"]["others"]["injuries"]}, {("Taker", "Out"), ("Rival", "50% fit")})
        self.assertEqual(out["lineup_note"], "1 of 2 start in Scout's predicted line-ups.")
        out = self.build(lineups=dict(L, gw=17))
        self.assertEqual(out["groups"]["others"]["injuries"], [])
        self.assertIn("not updated", out["lineup_note"])

    def test_old_scrape_shows_nothing_and_bad_input_is_an_error(self):
        out = self.build(generated_at="2026-12-20 16:00 UTC", players=[{"id": 3, "sites": ["Scout"], "lines": [f("Haaland has scored in each of his last four home games.")]}])
        self.assertFalse(out["fresh"])
        self.assertEqual(out["groups"]["squad"]["said"], [])
        self.assertIn("error", np.build(None, None, {}, None, NOW))

    def agree(self, *lines, i=3):
        out = self.build(players=[{"id": i, "sites": sorted({l["source"] for l in lines}), "lines": list(lines)}])
        return out["groups"]["squad"]["agree"], out["groups"]["squad"]["said"]

    def test_sites_agree_needs_two_different_sites_saying_it(self):
        a, said = self.agree(f("Haaland was benched after another poor showing at the weekend."), f("In the late game the boss benched Haaland, and Barnes scored twice.", "AAFPL"))
        self.assertEqual([(r["name"], r["topic"], r["sites"], [l["source"] for l in r["lines"]]) for r in a], [("Haaland", "benched", 2, ["AAFPL", "Scout"])])
        self.assertEqual(said, [])                                   # not repeated below
        one = self.agree(f("Haaland was benched after another poor showing at the weekend."), f("It was a surprise to see Haaland benched for the late game."))[0]
        self.assertEqual(one, [])                                    # one site twice
        self.assertEqual(self.agree(f("Haaland was benched after another poor showing at the weekend."), f("Haaland had four shots on target in the last match.", "AAFPL"))[0], [])

    def test_sites_agree_ignores_other_players_negation_and_idioms(self):
        T = lambda t, i=3: np.topics(nd._Ctx(boot(), self.data, {}, NOW), i, t)
        for t in ("A rare off day for Haaland captainers, who expected more from their armband.", "Haaland had an early effort ruled out for offside in the first half.",
                  "It was the first start for Haaland after his injury in November.", "Haaland is not worth buying at that price before the next run.",
                  "The boss recalls Haaland for the benched striker this evening.", "Barnes was benched, and Haaland scored twice in the second half.",
                  "Is Haaland a great option for your team this gameweek?", "Haaland has returned from a hamstring injury and played the full game."):
            self.assertEqual(T(t), [], t)
        for t, k in (("BASH verdict: BUY, Haaland has the form and the fixtures.", "buy"), ("I personally wouldn’t sell Haaland before this run of games.", "keep"),
                     ("Haaland (hamstring), Barnes (knee) and others will remain out.", "injured"), ("Haaland is suspended after his fifth booking of the season.", "suspended"),
                     ("Haaland is the best captain option of the week on these numbers.", "captain"), ("Haaland is finally hitting his stride with five goals in five.", "in form")):
            self.assertIn(k, T(t), t)

    def test_own_first_name_is_not_another_player(self):
        b = boot()
        b["elements"] += [el(30, "Hill", 3, first="James"), el(31, "James", 1, first="Reece")]
        c = nd._Ctx(b, {}, vals(), NOW)
        self.assertTrue(nd.usable_fact(c, 30, "The club will assess James Hill after he suffered a facial injury."))
        self.assertIsNone(nd.usable_fact(c, 30, "Reece James and James Hill are both doubts with a hamstring injury."))
        self.assertEqual(nd._clip("word " * 60)[-5:], "word…")

    def test_player_lines_only_from_the_same_scrape(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(np.load_themes(Path(d), {"generated_at": "A"})["players"], [])
            (Path(d) / "news_players.json").write_text(json.dumps({"generated_at": "A", "players": [{"id": 3}]}))
            self.assertEqual(np.load_themes(Path(d), {"generated_at": "A"})["players"], [{"id": 3}])
            self.assertEqual(np.load_themes(Path(d), {"generated_at": "B"})["players"], [])
            self.assertEqual(np.load_themes(Path(d), {})["players"], [])

    def test_scraper_reports_every_player_even_from_one_site(self):
        idx = [{"id": 1, "web_name": "Zirkzee", "club": "AAA", "match": "Zirkzee", "owned": 1.0, "status": "a", "chance": None, "net_transfers": 0}]
        got = []
        agreed, split = fc.build_themes({"Scout": "\x02https://x/a\x03Title\x02Zirkzee has scored in each of his last four home games this season."}, 18, idx, every=got)
        self.assertEqual((agreed, split), ([], []))
        self.assertEqual((got[0]["id"], got[0]["sites"], got[0]["lines"][0]["url"]), (1, ["Scout"], "https://x/a"))


if __name__ == "__main__":
    unittest.main()
