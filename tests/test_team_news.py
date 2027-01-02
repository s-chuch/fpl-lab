"""team_news.py: Scout's predicted line-ups page (parse, only this gameweek's clubs, FPL ids) and single-site injury lines; the
section news_page builds from them. Offline."""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
import fpl_common as fc
import team_news as tn
from test_news_digest import el


def club(code, nxt, xi, out="", doubt="", ban=""):
    li = "".join(f'<li title="P"><img src="https://x/photos/players/110x140/{c}.png?v=1" alt="Avatar of P"><span>P</span></li>' for c in xi)
    return (f'<li class="team-news-item" data-team-code="{code}"><div class="next-match"><strong>Next Match:</strong> {nxt}</div><ul>{li}</ul>'
            f'<ul class="story-parts"><li class="headers"><strong>Out:</strong><ul class="players">{out}</uL></li><li><strong>Doubts:</strong>{doubt}</li>'
            f'<li><strong>Banned:</strong>{ban}</li><!--<li><p>x</p></li>--><li><p><strong>Latest News: </strong>All&#39;s well.</p></li>'
            f'<li><em>Last Updated Fri 1st Jan</em></li></ul></li>')


OPTS = '<option value="all">All</option><option value="bre">Brentford</option><option value="ips">Ipswich Town</option>'


class Page(unittest.TestCase):
    def setUp(self):
        self.min, tn.MIN_CLUBS = tn.MIN_CLUBS, 2
        self.boot = {"teams": [{"id": 1, "short_name": "BRE"}, {"id": 2, "short_name": "IPS"}],
                     "elements": [dict(el(i, f"P{i}", 1), code=1000 + i) for i in range(1, 12)] + [dict(el(i + 20, f"Q{i}", 2), code=2000 + i) for i in range(1, 12)]
                     + [dict(el(12, "Nørgaard", 1, first="Christian"), code=1), dict(el(13, "Henry", 1, first="Rico"), code=2),
                        dict(el(14, "R.Smith", 1, first="Rob", second="Smith"), code=3), dict(el(15, "T.Smith", 1, first="Tom", second="Smith"), code=4)]}
        self.page = OPTS + club("bre", "Ipswich Town (H)", range(1001, 1012), "<li>Norgaard</li><li>Smith</li>", "<ul><li>Henry <span>50%</span></li></ul>") + \
            club("ips", "Brentford (A)", range(2001, 2012), ban="<ul><li>Q3</li></ul>")

    def tearDown(self):
        tn.MIN_CLUBS = self.min

    def test_parse_and_match(self):
        L = tn.lineups(tn.parse(self.page), self.boot, [{"event": 19, "team_h": 1, "team_a": 2}], 19)
        self.assertEqual(L["BRE"]["xi"], list(range(1, 12)))
        self.assertEqual(L["BRE"]["out"], [12])                       # two Smiths: unclear, dropped
        self.assertEqual(L["BRE"]["doubt"], {"13": 50})
        self.assertEqual((L["IPS"]["banned"], L["IPS"]["updated"], L["BRE"]["notes"]), ([23], "Fri 1st Jan", "All's well."))

    def test_last_gameweeks_page_is_not_used(self):
        clubs = tn.parse(self.page)
        self.assertEqual(tn.lineups(clubs, self.boot, [{"event": 19, "team_h": 2, "team_a": 1}], 19), {})      # venue differs
        self.assertEqual(tn.lineups(clubs, self.boot, [{"event": 18, "team_h": 1, "team_a": 2}], 19), {})

    def test_changed_layout_gives_nothing(self):
        self.assertEqual(tn.parse("<html>nothing</html>"), [])
        self.assertEqual(tn.lineups([], self.boot, [], 19), {})
        broken = tn.parse(OPTS + club("bre", "Ipswich Town (H)", range(1001, 1008)) + club("ips", "Brentford (A)", range(2001, 2012)))
        self.assertEqual(list(tn.lineups(broken, self.boot, [{"event": 19, "team_h": 1, "team_a": 2}], 19)), ["IPS"])

    def test_collect_survives_a_dead_site(self):
        def boom(_u):
            raise OSError("down")
        self.assertEqual(tn.collect({}, [], 19, boom, get=lambda u: self.boot), (None, []))


class Reports(unittest.TestCase):
    def got(self, text):
        idx = [{"id": i, "web_name": n, "club": "AAA", "match": n} for i, n in ((1, "Barcola"), (2, "Tavernier"), (3, "Boscagli"))]
        return {r["id"]: r for r in tn.fitness_reports({"Scout": f"\x02https://x/a\x03Title\x02{text}"}, idx, 19)}

    def test_one_site_is_enough_and_carries_the_link(self):
        r = self.got("Barcola limped off injured in the second half.")[1]
        self.assertEqual((r["source"], r["url"], r["sites"]), ("Scout", "https://x/a", ["Scout"]))

    def test_benched_or_all_clear_is_not_an_injury(self):
        self.assertEqual(self.got("Barcola is suspended, so a winger comes in.\nTavernier was benched as part of the rotation.\nBoscagli is fine after he missed out in midweek with an illness."), {})

    def test_teasers_and_another_mans_absence_are_dropped(self):
        self.assertEqual(self.got("We also discuss the fitness of Barcola after his cameo.\nToney’s suspension for yellow cards means I’ll start Tavernier in his place."), {})
        self.assertIn(1, self.got("Barcola’s hamstring injury will keep him out for a month."))


if __name__ == "__main__":
    unittest.main()
