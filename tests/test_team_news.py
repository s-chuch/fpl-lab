"""team_news.py: Scout's predicted line-ups page (parse, only this gameweek's clubs, FPL ids) and single-site injury lines, and the
Team news section news_digest builds from them. Offline."""
import copy, sys, unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
import fpl_common as fc
import news_digest as nd
import team_news as tn
from test_news_digest import NOW, boot, el, vals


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


class Section(unittest.TestCase):
    def ctx(self):
        return nd._Ctx(boot(), {"deadline": {"next_gw": 18}}, vals(), NOW)

    def themes(self, **k):
        t = {"generated_at": "2026-12-29 16:00 UTC", "lineups": {"gw": 18, "url": "https://x/t", "source": "Scout", "read": 20,
             "clubs": {"NEW": {"xi": [3], "out": [], "banned": [], "doubt": {}, "updated": "Tue"}, "BRE": {"xi": [], "out": [1, 5], "banned": [], "doubt": {}, "updated": "Tue"}}},
             "fitness": [{"id": 9, "text": "Taker limped off injured in the second half of the match.", "source": "Fix", "url": "https://x/f"},
                         {"id": 5, "text": "Hurt has a hamstring problem and he is ruled out this week.", "source": "Scout", "url": "https://x/s"}]}
        t.update(k)
        return t

    def test_rows_note_and_no_repeat_of_fpl_flags(self):
        c = self.ctx(); inj = nd.injuries(c, [1, 3, 4, 5, 9], {})
        T = nd.team_news(c, [1, 3, 4, 5, 9], self.themes(), inj)
        self.assertEqual([(r["id"], r["key"]) for r in T["rows"]], [(1, "Out"), (9, "Reported"), (4, "Not starting")])
        self.assertEqual(T["note"], "1 of 4 start in Scout's predicted line-ups.")
        self.assertEqual(inj["out"][0]["press"]["source"], "Scout")          # Hurt is FPL-flagged: his own row gets the line

    def test_own_first_name_is_not_another_player(self):
        b = boot()
        b["elements"] += [el(30, "Hill", 3, first="James"), el(31, "James", 1, first="Reece")]
        c = nd._Ctx(b, {}, vals(), NOW)
        self.assertTrue(nd.usable_fact(c, 30, "The club will assess James Hill after he suffered a facial injury."))
        self.assertIsNone(nd.usable_fact(c, 30, "Reece James and James Hill are both doubts with a hamstring injury."))
        self.assertEqual(nd._clip("word " * 60)[-5:], "word…")

    def test_old_scrape_or_other_gameweek(self):
        c = self.ctx()
        self.assertEqual(nd.team_news(c, [1, 9], self.themes(generated_at="2026-12-20 16:00 UTC"))["rows"], [])
        L = copy.deepcopy(self.themes()["lineups"]); L["gw"] = 17
        T = nd.team_news(c, [1], self.themes(lineups=L, fitness=[]))
        self.assertEqual((T["rows"], T["note"]), ([], "Scout has not updated its predicted line-ups for GW18 yet."))
        self.assertEqual(nd.team_news(c, [1], {}), {"rows": [], "note": "", "n_start": 0, "n": 0})


if __name__ == "__main__":
    unittest.main()
