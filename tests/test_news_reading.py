"""How the scraped articles are read: whose cue is it, negations with typographic apostrophes, clean lines, sites that agree.
The sentences are real ones (Dec 2026) that the earlier rules got wrong."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ai_run
import fpl_common as fc
import news_scrape as ns
import signals


def idx(*names):
    return [{"id": i + 1, "web_name": n, "club": "AAA", "match": n} for i, n in enumerate(names)]


NAMES = fc.names_regex(idx("Wirtz", "Calafiori", "Tavernier", "Barcola", "Szoboszlai", "Haaland", "Barry", "Barnes", "Fernandes", "Mateta",
                           "Saliba", "Konsa", "Dowman", "Alysson", "Burn", "Cherki"))


def st(s, key):
    return fc.sentence_stance(s, key, NAMES)


class Apostrophes(unittest.TestCase):
    def test_curly_and_straight_read_the_same(self):
        for q in ("'", "\u2019"):
            s = f"I personally wouldn{q}t sell Haaland, simply because the run is kind."
            self.assertEqual(st(s, "Haaland"), {"hold": 1})
            self.assertNotEqual(fc.tone_of(s, "Haaland", NAMES), "bad")
            self.assertEqual(st(f"Haaland isn{q}t injured.", "Haaland"), {})
            self.assertEqual(st(f"I wouldn{q}t be rushing to buy Haaland.", "Haaland"), {"sell": 1})

    def test_not_only_is_not_a_negation(self):
        self.assertEqual(st("Not only buy Haaland, captain Haaland too.", "Haaland"), {"buy": 1, "captain": 1})


class WhoseCue(unittest.TestCase):
    def test_benched_list_does_not_reach_the_starter(self):
        s = "Weds team news: Calafiori, Pedro + Tavernier benched, Wirtz starts"
        self.assertEqual(st(s, "Wirtz"), {})
        self.assertEqual(st(s, "Calafiori"), {"risk": 1})
        self.assertEqual(st(s, "Tavernier"), {"risk": 1})

    def test_headline_with_three_players(self):
        s = "FPL notes: Barcola injury, Wirtz haul + Szoboszlai better in defence?"
        self.assertEqual([st(s, k) for k in ("Barcola", "Wirtz", "Szoboszlai")], [{"risk": 1}, {}, {}])
        self.assertEqual(st("Palace v Arsenal team news: Calafiori + Dowman start, Konsa benched", "Dowman"), {})

    def test_team_words_far_away_are_not_his(self):
        s = "Wirtz has the fixtures, while Hull will rotate their defenders and Coventry have rested most of the back line this week"
        self.assertEqual(st(s, "Wirtz"), {})

    def test_only_player_in_the_sentence_reaches_further(self):
        self.assertEqual(st("The talking point is his early faith in Barnes, who has only just returned from injury and may now be poorly again.", "Barnes"), {"risk": 1})

    def test_without_the_injured_is_not_a_negation(self):
        s = "Here, without the injured Jean-Philippe Mateta, they lacked a focal point, with a tough time given by Saliba."
        self.assertEqual(st(s, "Mateta"), {"risk": 1})
        self.assertEqual(st(s, "Saliba"), {})

    def test_talked_down_and_recovered_risk(self):
        s = "There\u2019s probably even less chance of Haaland being rested against Spurs."
        self.assertEqual(st(s, "Haaland"), {})
        self.assertNotEqual(fc.tone_of(s, "Haaland", NAMES), "bad")
        self.assertEqual(st("Burn has made a swift recovery from injury to start this evening.", "Burn"), {})
        self.assertEqual(st("Burn could return in January as he continues his recovery from a hamstring injury.", "Burn"), {"risk": 1})

    def test_verdict_line_and_false_friends(self):
        self.assertEqual(st("Verdict: HOLD \u2013 Fresh legs, a favourable fixture and attacking potential make Calafiori worth keeping.", "Calafiori"), {"hold": 1})
        self.assertEqual(st("Haaland should have hit the target.", "Haaland"), {})
        self.assertEqual(st("Haaland must avoid a booking.", "Haaland"), {})
        self.assertEqual(st("Haaland kept trying to keep a clean sheet alive.", "Haaland"), {})

    def test_lowest_xgi_is_not_good_news(self):
        self.assertEqual(fc.tone_of("Haaland\u2019s xGI tally of 0.18 was also his lowest of the season.", "Haaland", NAMES), "bad")


class CleanText(unittest.TestCase):
    PAGE = ("<html><head><title>GW19 captain picks</title></head><body><article><h2>Barnes</h2><p>Barnes is flying.</p>"
            "<p>FESTIVE OFFER: Premium Plus, get live alerts when elite managers move</p><div>187 comments</div>"
            "<p>31 December 2026</p><p>Read more: who to sell</p><p>Wirtz is injured.</p></article></body></html>")

    def test_blocks_are_lines_and_junk_goes(self):
        t = ns.article_text(self.PAGE, lower=False)
        self.assertEqual(t.split("\n"), ["GW19 captain picks", "Barnes", "Barnes is flying.", "Wirtz is injured."])

    def test_long_article_is_not_cut_at_12000(self):
        t = ns.article_text("<article>" + "<p>word word word word</p>" * 900 + "<p>Hull: Wirtz is out.</p></article>", lower=False)
        self.assertGreater(len(t), 12000)
        self.assertIn("Hull: Wirtz is out.", t)

    def test_headline_counts_once(self):
        title = "FPL GW19 notes: Barcola injury, Wirtz haul"
        self.assertEqual(ns.without_title("FPL Gameweek 19 notes: Barcola injury + Wirtz haul\nBarcola limped off.", title), "Barcola limped off.")

    def test_general_articles(self):
        self.assertTrue(ns.is_general("10 FPL New Year\u2019s Resolutions for a Better 2027", "https://x/resolutions", "GW19 Calafiori", 19))
        self.assertTrue(ns.is_general("FPL Effective Ownership (EO): What It Is and How to Use It", "https://x/eo", "Haaland", 19))
        self.assertFalse(ns.is_general("FPL GW19 Ultimate Guide: How to Attack", "https://x/guide", "", 19))
        self.assertFalse(ns.is_general("FPL notes: Hill injury boost", "https://x/2026/12/31/notes", "", 19))
        self.assertFalse(ns.is_general("Who to sell for Pedro", "https://x/who", "in Gameweek 19", 19))


class SitesThatAgree(unittest.TestCase):
    def themes(self, blobs, players):
        ag, sp = fc.build_themes(blobs, 19, players, checked=5)
        return {t["id"]: t for t in ag + sp if t.get("id")}

    def test_one_loud_article_is_one_site(self):
        loud = "Wirtz is a must-have this week.\nI would buy Wirtz right now.\nWirtz is a bargain at that price."
        t = self.themes({"A": loud, "B": "Wirtz played on the left again.", "C": "Wirtz played ninety minutes again."}, idx("Wirtz"))[1]
        self.assertEqual((t["verdict"], t["agree_sites"], len(t["sources"])), ("Leaning buy", ["A"], 3))
        self.assertIn("1 of 3 sites say so", t["text"])

    def test_same_name_two_players_stay_apart(self):
        a, b = idx("Gomez")[0], dict(idx("Gomez")[0], id=2, club="BBB", match="Joe Gomez")
        got = self.themes({"A": "Joe Gomez is injured again.", "B": "Joe Gomez is injured, they said."}, [a, b])
        self.assertEqual(got[2]["club"], "BBB")

    def item(self, agree, verdict="Leaning buy"):
        return {"player": "Wirtz", "id": 1, "sources": ["A", "B", "C"], "agree_sites": agree, "verdict": verdict,
                "tags": ["rotation risk"], "stance": {"risk": 3}}

    def news_sig(self, it):
        return (ai_run.build_transfer_signals({"elements": [], "teams": []}, {"agreed": [it], "split": []}) or {}).get(1)

    def test_points_need_two_agreeing_sites(self):
        self.assertFalse(self.news_sig(self.item(["A"])))
        self.assertTrue(self.news_sig(self.item(["A", "B"])))

    def test_rotation_cut_needs_two_agreeing_sites(self):
        self.assertFalse(signals.rotation_evidence_ok(self.item(["A"], "Fitness or rotation doubts")))
        self.assertTrue(signals.rotation_evidence_ok(self.item(["A", "B"], "Fitness or rotation doubts")))


if __name__ == "__main__":
    unittest.main()
