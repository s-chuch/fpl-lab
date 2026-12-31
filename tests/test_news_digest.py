"""Offline tests for news_digest.py (Intel > News v1.6.0): parsing, ET times, freshness, same-surname split, injuries, captains,
goal chances, good / bad consistency with the plan, and that the page code carries no leftovers.
Run with:  python -m unittest discover -s tests"""
import sys, unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import news_digest as nd

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 29, 17, 0, tzinfo=timezone.utc)


def el(i, web, team, pos=3, first="", second="", form="5.0", status="a", chance=None, news="", added=None, pen=None, owned="10.0"):
    return {"id": i, "web_name": web, "first_name": first, "second_name": second or web, "team": team, "element_type": pos, "form": form,
            "status": status, "chance_of_playing_next_round": chance, "chance_of_playing_this_round": chance, "news": news,
            "news_added": added, "penalties_order": pen, "selected_by_percent": owned, "now_cost": 70}


def boot():
    return {
        "teams": [{"id": 1, "short_name": "BRE", "name": "Brentford"}, {"id": 2, "short_name": "IPS", "name": "Ipswich"},
                  {"id": 3, "short_name": "NEW", "name": "Newcastle"}],
        "events": [{"id": 17, "deadline_time": "2026-12-26T11:00:00Z"}, {"id": 18, "deadline_time": "2026-12-29T18:00:00Z"}],
        "elements": [
            el(1, "O.Dango", 1, first="Dango", second="Ouattara"),
            el(2, "Ouattara", 2, pos=4, first="Kodjo", second="Ouattara"),
            el(3, "Haaland", 3, pos=4, pen=1, form="9.0"),
            el(4, "Barnes", 3, form="8.0", pen=None),
            el(5, "Hurt", 1, status="i", chance=0, news="Hamstring injury - Expected back 3 Jan", added="2026-12-28T15:30:00Z", owned="20.0"),
            el(6, "Doubtful", 1, status="d", chance=50, news="Knock - 50% chance of playing", added="2026-12-20T09:00:00Z", owned="5.0"),
            el(7, "Gone", 2, status="u", chance=0, news="Joined Lazio on loan"),
            el(8, "Banned", 2, status="s", chance=0, news="Suspended until 30 Dec", owned="30.0"),
            el(9, "Taker", 2, pos=4, pen=1),
            el(10, "Rival", 2, pos=4, pen=None),
        ],
    }


def vals():
    d = {}
    for i, xp in ((1, 3.0), (2, 4.0), (3, 7.0), (4, 5.0), (5, 0.0), (6, 2.0), (7, 0.0), (8, 0.0), (9, 4.4), (10, 4.5)):
        d[i] = {"xp": xp, "pos": "FWD" if i in (2, 3, 9, 10) else "MID", "fixture": "XXX (H)", "fdr": 3, "id": i}
    return d


class Parsing(unittest.TestCase):
    def test_return(self):
        self.assertEqual(nd.parse_return("Suspended until 30 Dec"), "until 30 Dec")
        self.assertEqual(nd.parse_return("Hamstring injury - Expected back 3 Jan"), "back 3 Jan")
        self.assertEqual(nd.parse_return("Knee injury - 75% chance of playing"), None)
        self.assertEqual(nd.parse_return("Ankle injury - out, return in January"), "in January")
        self.assertIsNone(nd.parse_return(""))

    def test_round5(self):
        self.assertEqual([nd.round5(x) for x in (0, 2, 3, 12, 33, 51, 62)], [0, 5, 5, 10, 35, 50, 60])

    def test_et_follows_daylight_saving(self):
        self.assertEqual(nd.et_text(datetime(2026, 12, 29, 16, 20, tzinfo=timezone.utc)), "Dec 29, 11:20 AM ET")
        self.assertEqual(nd.et_text(datetime(2026, 6, 15, 16, 0, tzinfo=timezone.utc)), "Jun 15, 12:00 PM ET")
        self.assertEqual(nd.et_text(None), "")

    def test_freshness_is_the_later_of_72h_and_the_last_deadline(self):
        b = boot()
        self.assertEqual(nd.last_deadline(b, NOW), datetime(2026, 12, 26, 11, 0, tzinfo=timezone.utc))
        self.assertEqual(nd.fresh_cutoff(b, NOW), datetime(2026, 12, 26, 17, 0, tzinfo=timezone.utc))      # 72h ago is later than the deadline
        late = datetime(2026, 12, 29, 19, 0, tzinfo=timezone.utc)                                         # deadline GW18 has passed
        self.assertEqual(nd.fresh_cutoff(b, late), datetime(2026, 12, 29, 18, 0, tzinfo=timezone.utc))


class SameSurname(unittest.TestCase):
    def setUp(self):
        self.c = nd._Ctx(boot(), {}, vals(), NOW)

    def test_shared_surname_needs_more_than_the_surname(self):
        self.assertFalse(nd.mentions(self.c, 1, "Ouattara scored twice on Saturday."))                 # which one? neither is claimed
        self.assertFalse(nd.mentions(self.c, 2, "Ouattara scored twice on Saturday."))
        self.assertTrue(nd.mentions(self.c, 1, "Dango Ouattara scored twice on Saturday."))
        self.assertTrue(nd.mentions(self.c, 1, "Dango is a doubt for Brentford."))                      # his own token is unique
        self.assertTrue(nd.mentions(self.c, 2, "Kodjo Ouattara is back in training."))
        self.assertTrue(nd.mentions(self.c, 2, "Ipswich striker Ouattara is fit."))                      # club named
        self.assertFalse(nd.mentions(self.c, 2, "Dango Ouattara is the Brentford midfielder."))        # Brentford's, not Ipswich's

    def test_a_sentence_about_two_players_is_not_a_reason_for_either(self):
        self.assertIsNone(nd.usable_fact(self.c, 3, "Haaland and Barnes both look good value for the captaincy this week."))
        self.assertEqual(nd.usable_fact(self.c, 3, "Haaland has scored in each of his last four home games this season."),
                         "Haaland has scored in each of his last four home games this season.")

    def test_boilerplate_questions_and_truncation_are_dropped(self):
        for t in ("Should you start Haaland against Hull in Gameweek 18?", "Haaland READ MORE", "Further Read: Haaland differential picks to target before the deadline",
                  "Haaland is a monster and the most popular captain choice for the…", "Haaland scores"):
            self.assertIsNone(nd.usable_fact(self.c, 3, t), t)
        self.assertEqual(nd.usable_fact(self.c, 3, "FACT: Haaland leads the league with fourteen goals so far this season ."),
                         "Haaland leads the league with fourteen goals so far this season.")


class Press(unittest.TestCase):
    def setUp(self):
        self.c = nd._Ctx(boot(), {}, vals(), NOW)

    def test_exa_window_and_matching(self):
        items = [
            {"player": "Hurt", "team": "BRE", "snippet": "Hurt will miss the next three matches with a hamstring problem.", "url": "https://x/a", "published": "2026-12-28", "source_domain": "brentfordfc.com"},
            {"player": "Doubtful", "team": "BRE", "snippet": "Doubtful trained on Monday and could return soon enough.", "url": "https://x/b", "published": "2026-12-20", "source_domain": "old.com"},
            {"player": "Hurt", "team": "NEW", "snippet": "Hurt will miss the next three matches with a hamstring problem.", "url": "https://x/c", "published": "2026-12-28", "source_domain": "wrong-club.com"},
        ]
        got = nd.exa_press(self.c, {"items": items})
        self.assertEqual(list(got), [5])                          # the 20 Dec item is older than 72h / before the deadline; wrong club has no id
        self.assertEqual(got[5]["source"], "brentfordfc.com")

    def test_themes_dropped_when_old_no_view_other_players_and_repeats(self):
        facts = [{"text": "Haaland has scored in each of his last four home games this season.", "tone": "good", "source": "Scout", "url": "u1"},
                 {"text": "Haaland has scored in each of his last four home games this season!", "tone": "good", "source": "Fix", "url": "u2"},
                 {"text": "Haaland and Barnes both look a good captain choice this week for sure.", "tone": "good", "source": "Hub", "url": "u3"}]
        th = {"generated_at": "2026-12-29 16:00 UTC", "agreed": [{"id": 3, "verdict": "Leaning keep / hold", "sources": ["a", "b"], "facts": facts},
                                                                  {"id": 4, "verdict": "Mentioned, no clear view", "sources": ["a"], "facts": facts}], "split": []}
        got = nd.theme_press(self.c, th)
        self.assertEqual(list(got), [3])                           # "no clear view" theme dropped
        self.assertEqual(len(got[3]["facts"]), 1)                  # repeat and two-player sentence dropped
        th["generated_at"] = "2026-12-25 16:00 UTC"                # scraped before the freshness cutoff
        self.assertEqual(nd.theme_press(self.c, th), {})
        th["generated_at"] = "garbage"
        self.assertEqual(nd.theme_press(self.c, th), {})


class Injuries(unittest.TestCase):
    def test_out_first_doubts_apart_left_dropped_and_official_fields_used(self):
        c = nd._Ctx(boot(), {}, vals(), NOW)
        r = nd.injuries(c, [5, 6, 7, 8, 1], {})
        self.assertEqual([x["name"] for x in r["out"]], ["Banned", "Hurt"])          # by ownership; LEFT (Gone) dropped
        self.assertEqual([x["name"] for x in r["doubt"]], ["Doubtful"])
        hurt = r["out"][1]
        self.assertEqual(hurt["returns"], "back 3 Jan")
        self.assertEqual(hurt["source"], "FPL")
        self.assertEqual(hurt["at_et"], "Dec 28, 10:30 AM ET")
        self.assertIn("Expected back 3 Jan", hurt["reason"])
        banned = r["out"][0]
        self.assertEqual(banned["key"], "Suspended")
        self.assertEqual(banned["returns"], "until 30 Dec")
        d = r["doubt"][0]
        self.assertEqual(d["key"], "50% chance")
        self.assertIn("no return date given", d["reason"])
        self.assertEqual(d["at_et"], "Dec 20, 4:00 AM ET")                           # an old FPL flag stays (state), its date is shown

    def test_none_flagged(self):
        c = nd._Ctx(boot(), {}, vals(), NOW)
        self.assertEqual(nd.injuries(c, [3, 4], {}), {"out": [], "doubt": [], "n_out": 0, "n_doubt": 0})


class Captains(unittest.TestCase):
    def test_plan_captain_first_and_flagged_players_excluded(self):
        c = nd._Ctx(boot(), {}, vals(), NOW)
        rows = nd.captains(c, [1, 3, 4, 5, 6, 10], plan_cap=4, plan_vice=3)           # 5 is out, 6 is a 50% doubt
        self.assertEqual([r["name"] for r in rows], ["Barnes", "Haaland", "Rival"])
        self.assertEqual(rows[0]["tags"], ["Plan captain"])
        self.assertEqual(rows[1]["tags"], ["Plan vice"])
        self.assertTrue(all(r["name"] not in ("Hurt", "Doubtful") for r in rows))

    def test_targets_follow_xp(self):
        c = nd._Ctx(boot(), {}, vals(), NOW)
        rows = nd.captains(c, [2, 3, 4, 9, 10], None, None, squad=False)
        self.assertEqual([r["name"] for r in rows], ["Haaland", "Barnes", "Rival"])


class Scorers(unittest.TestCase):
    def test_rounded_penalty_tiebreak_and_out_excluded(self):
        c = nd._Ctx(boot(), {}, vals(), NOW)
        ch = {"Haaland|NEW": [61.0, 5, 62], "Taker|IPS": [33.0, 3, 35], "Rival|IPS": [33.0, 3, 35], "Hurt|BRE": [50.0, 1, 50], "Barnes|NEW": [12.0, 20, 30]}
        rows = nd.scorers(c, [3, 4, 5, 9, 10], ch)
        self.assertEqual([r["name"] for r in rows], ["Haaland", "Taker", "Rival"])          # Taker and Rival are both ~35%: penalties first
        self.assertEqual([r["key"] for r in rows], ["~60%", "~35%", "~35%"])
        self.assertTrue(all(r["key"].startswith("~") and r["sub"] == "chance of a goal" for r in rows))
        self.assertTrue(all(int(r["key"][1:-1]) % 5 == 0 for r in rows))
        self.assertNotIn("Hurt", [r["name"] for r in rows])

    def test_same_band_penalties_first(self):
        c = nd._Ctx(boot(), {}, vals(), NOW)
        rows = nd.scorers(c, [9, 10], {"Taker|IPS": [33.0, 3, 35], "Rival|IPS": [34.0, 3, 35]})
        self.assertEqual([r["key"] for r in rows], ["~35%", "~35%"])
        self.assertEqual([r["name"] for r in rows], ["Taker", "Rival"])                      # penalty taker wins the tie despite a lower raw chance


class GoodBad(unittest.TestCase):
    def setUp(self):
        self.c = nd._Ctx(boot(), {"deadline": {"next_gw": 18}}, vals(), NOW)
        self.squad = [1, 3, 4, 5, 6, 10]
        self.xis = {"xi": ["Haaland (C)", "Barnes (VC)", "Rival", "Doubtful"], "bench": ["O.Dango", "Hurt"]}
        self.planner = {"steps": [{"gw": 18, "moves": [{"out": "Rival", "in": "Taker", "out_club": "IPS", "in_club": "IPS", "xp_in": [4.4, 4], "xp_out": [4.5, 3]}]},
                                  {"gw": 19, "moves": [{"out": "Barnes", "in": "Haaland", "out_club": "NEW", "in_club": "NEW", "xp_in": [7], "xp_out": [5]}]}]}

    def test_flagged_sold_and_benched_are_never_good(self):
        good, bad = nd.squad_good_bad(self.c, self.squad, self.xis, self.planner, {})
        self.assertEqual([r["name"] for r in good], ["Haaland"])                    # Barnes sold later, Rival sold now, Doubtful flagged
        gnames = {r["name"] for r in good}
        for r in bad:
            self.assertNotIn(r["name"], gnames)
        labels = {r["name"]: r["tags"][0] for r in bad}
        self.assertEqual(labels["Rival"], "Sell")
        self.assertEqual(labels["Hurt"], "Out")
        self.assertEqual(labels["Doubtful"], "Flagged")
        self.assertEqual(labels["Barnes"], "Sell later")
        self.assertLessEqual(len(bad), nd.BAD_MAX)
        self.assertEqual(bad[0]["tags"], ["Sell"])                                   # severity order: plan sale first

    def test_press_sell_keeps_a_player_out_of_good(self):
        press = {3: {"verdict": "Leaning sell / avoid", "sites": 3, "facts": [], "at": NOW}}
        good, bad = nd.squad_good_bad(self.c, self.squad, self.xis, self.planner, press)
        self.assertEqual(good, [])
        self.assertIn("Haaland", [r["name"] for r in bad] + [])

    def test_targets_buy_avoid(self):
        pool = [{"id": 9, "start": 90, "trend": {"dir": "up"}}, {"id": 10, "start": 60, "trend": {"dir": "flat"}}, {"id": 4, "start": 95, "trend": {"dir": "down", "why": ["form 2 vs 5"]}},
                {"id": 5, "start": 90, "trend": {}}, {"id": 99, "start": 90}]
        buys = {9: {"gw": 18, "out": "Rival", "gain": 1.0, "n": 2}, 5: {"gw": 19, "out": "X", "gain": 2.0, "n": 2}}
        buy, avoid = nd.target_good_bad(self.c, [9, 10, 4, 5], buys, pool, {})
        self.assertEqual([r["name"] for r in buy], ["Taker"])                        # flagged planned buy (Hurt) is not a buy; weak start / falling are not buys
        names = {r["name"]: r for r in avoid}
        self.assertIn("Hurt", names)
        self.assertIn("check this before using the transfer", names["Hurt"]["reason"])
        self.assertIn("Rival", names)
        self.assertIn("Barnes", names)
        self.assertNotIn("Taker", names)


class Whole(unittest.TestCase):
    def data(self):
        return {"deadline": {"next_gw": 18},
                "plan": {"squad_ids": [1, 3, 4, 5, 6, 10], "xis": {"gw18": {"xi": ["Haaland (C)", "Barnes (VC)", "Rival"], "bench": ["O.Dango", "Hurt", "Doubtful"]}}},
                "planner": {"steps": []}, "targets": {"pool": {"1": [{"id": 2, "start": 90, "trend": {}}, {"id": 9, "start": 88, "trend": {}}]}},
                "predictions": {"chances": {"Haaland|NEW": [61, 5, 62], "Taker|IPS": [33, 3, 35]}},
                "model_scoring": {"players": {"goal": {"bins": [[0, 0.05, 100, 0.02, 0.03], [0.35, 1.0, 94, 0.505, 0.298]]}}}}

    def test_shape_and_squad_targets_are_separate(self):
        out = nd.build(boot(), self.data(), vals(), {}, {}, NOW)
        self.assertNotIn("error", out)
        self.assertEqual(out["plan_captain"], "Haaland")
        self.assertEqual(out["generated_et"], "Dec 29, 12:00 PM ET")
        self.assertEqual(set(out["groups"]), {"squad", "targets"})
        for g in out["groups"].values():
            self.assertEqual(set(g), {"injuries", "captains", "scorers", "good", "bad", "team_news"})
        sq = {r["id"] for sec in ("captains", "scorers", "good", "bad") for r in out["groups"]["squad"][sec]}
        tg = {r["id"] for sec in ("captains", "scorers", "good", "bad") for r in out["groups"]["targets"][sec]}
        self.assertFalse(sq & tg)                                                    # a squad player is never also a target
        self.assertEqual(out["groups"]["squad"]["captains"][0]["name"], "Haaland")
        self.assertIn("35%+", out["goal_note"])
        self.assertIn("30%", out["goal_note"])

    def test_never_raises(self):
        out = nd.build({}, {}, {}, None, None, NOW)                 # nothing to read: an empty digest, not a crash
        self.assertEqual(out["groups"]["squad"]["captains"], [])
        self.assertIn("error", nd.build({"elements": "x"}, {"plan": {"squad_ids": [1]}}, {}, None, None, NOW))
        self.assertIn("error", nd.build(None, None, None))

    def test_load_js_missing_file(self):
        self.assertEqual(nd.load_js(ROOT / "nope.js", "X"), {})


class Agreement(unittest.TestCase):
    """The agreement pill on every row: 2+ sites, real view, fit against the section, matched by FPL id, fresh scrape only."""
    def setUp(self):
        self.c = nd._Ctx(boot(), {}, vals(), NOW)

    def th(self, **kw):
        t = {"generated_at": "2026-12-29 16:00 UTC", "agreed": [], "split": []}
        t.update(kw)
        return t

    def test_three_sites_lean_buy_agrees_in_good_differs_in_bad(self):
        p = nd.theme_press(self.c, self.th(agreed=[{"id": 3, "verdict": "Leaning buy (1 buy mentions)", "sources": ["Scout", "Fix", "AAFPL"], "facts": []}]))
        g = nd.agree_of(p[3], "good")
        self.assertEqual((g["sites"], g["label"], g["fit"], g["names"]), (3, "3 sites lean buy", "agrees", ["AAFPL", "Fix", "Scout"]))
        self.assertEqual(nd.agree_of(p[3], "bad")["fit"], "differs")
        self.assertEqual(nd.agree_of(p[3], "injury")["fit"], "info")

    def test_sell_and_doubts(self):
        p = nd.theme_press(self.c, self.th(agreed=[{"id": 3, "verdict": "Leaning sell / avoid", "sources": ["a", "b"], "facts": []},
                                                   {"id": 4, "verdict": "Fitness or rotation doubts", "sources": ["a", "b", "c", "d"], "facts": []}]))
        self.assertEqual(nd.agree_of(p[3], "bad")["fit"], "agrees")
        self.assertEqual(nd.agree_of(p[3], "good")["fit"], "differs")
        self.assertEqual(nd.agree_of(p[3], "good")["label"], "2 sites lean sell")
        self.assertEqual(nd.agree_of(p[4], "injury")["label"], "4 sites flag fitness doubts")
        self.assertEqual(nd.agree_of(p[4], "injury")["fit"], "agrees")
        self.assertEqual(nd.agree_of(p[4], "good")["fit"], "differs")

    def test_emerging_theme_with_two_sites_uses_its_verdict_and_odd_cases_give_nothing(self):
        # news.js "split" means "emerging" (exactly 2 sites), not that the sites disagree: two sites that both lean sell must read as a sell consensus
        p = nd.theme_press(self.c, self.th(split=[{"id": 3, "verdict": "Leaning sell / avoid", "sources": ["a", "b"], "facts": []},
                                                  {"id": 6, "verdict": "Mixed: some say buy, some say sell", "sources": ["a", "b"], "facts": []}],
                                           agreed=[{"id": 4, "verdict": "Leaning buy", "sources": ["a"], "facts": []},
                                                   {"id": 5, "verdict": "Mentioned, no clear view", "sources": ["a", "b", "c"], "facts": []}]))
        s = nd.agree_of(p[3], "good")
        self.assertEqual((s["label"], s["fit"], s["view"]), ("2 sites lean sell", "differs", "sell"))
        self.assertEqual(nd.agree_of(p[3], "bad")["fit"], "agrees")
        self.assertIsNone(nd.agree_of(p[6], "good"))               # a mixed verdict is no consensus either way
        self.assertIsNone(nd.agree_of(p[6], "bad"))
        self.assertIsNone(nd.agree_of(p[4], "good"))               # one site only
        self.assertNotIn(5, p)                                     # no clear view dropped

    def test_the_theme_more_sites_back_wins_when_a_player_is_in_both_lists(self):
        p = nd.theme_press(self.c, self.th(agreed=[{"id": 3, "verdict": "Leaning buy", "sources": ["a", "b", "c"], "facts": []}],
                                           split=[{"id": 3, "verdict": "Leaning sell / avoid", "sources": ["a", "b"], "facts": []}]))
        self.assertEqual((p[3]["verdict"], len(p[3]["names"])), ("Leaning buy", 3))

    def test_a_broken_row_or_group_never_stops_the_other_pills(self):
        press = nd.theme_press(self.c, self.th(agreed=[{"id": 3, "verdict": "Leaning buy", "sources": ["a", "b", "c"], "facts": []}]))
        groups = {"squad": {"captains": [{"name": "no id"}, {"id": 3}], "scorers": [], "good": [], "bad": [], "injuries": None},
                  "targets": None}
        nd.attach_agreement(groups, press)
        self.assertEqual(groups["squad"]["captains"][1]["agree"]["label"], "3 sites lean buy")
        self.assertNotIn("agree", groups["squad"]["captains"][0])

    def test_attach_covers_every_section_by_id_and_a_stale_scrape_gives_no_tag(self):
        def rows():
            r = lambda i: {"id": i, "name": "x"}
            return {"squad": {"injuries": {"out": [r(4)], "doubt": [r(3)]}, "captains": [r(3)], "scorers": [r(3)], "good": [r(3)], "bad": [r(3)]},
                    "targets": {"injuries": {"out": [], "doubt": []}, "captains": [], "scorers": [], "good": [r(3)], "bad": []}}
        th = self.th(agreed=[{"id": 3, "verdict": "Leaning buy", "sources": ["a", "b"], "facts": []}])
        g = rows()
        nd.attach_agreement(g, nd.theme_press(self.c, th))
        s = g["squad"]
        self.assertEqual([x["agree"]["fit"] for x in (s["captains"][0], s["scorers"][0], s["good"][0], s["bad"][0], s["injuries"]["doubt"][0])],
                         ["agrees", "agrees", "agrees", "differs", "info"])
        self.assertNotIn("agree", s["injuries"]["out"][0])         # another player id with the same name: no tag (matched by id only)
        self.assertEqual(g["targets"]["good"][0]["agree"]["label"], "2 sites lean buy")
        th["generated_at"] = "2026-12-25 16:00 UTC"
        g = rows()
        nd.attach_agreement(g, nd.theme_press(self.c, th))
        self.assertFalse(any("agree" in x for x in s_rows(g)))

    def test_page_shows_the_pill_and_the_note(self):
        js = (ROOT / "dashboard-common.js").read_text()
        row = js[js.index("function ndTags"):js.index("function ndList")]
        self.assertIn("r.agree", row)
        self.assertIn("Sites: ", row)          # names open on tap: iOS has no hover
        self.assertIn("sites lean buy", js)


class CleanFacts(unittest.TestCase):
    def test_comment_counter_prefix_is_removed(self):
        t = "December 31 187 comments 31 December 2026 187 comments Harvey Barnes surged to the top."
        self.assertEqual(nd._clean_fact(t), "Harvey Barnes surged to the top.")

    def test_a_real_sentence_with_a_date_is_kept(self):
        t = "December 31 is the date Barnes returns to training."
        self.assertEqual(nd._clean_fact(t), t)


def s_rows(g):
    for G in g.values():
        yield from G["injuries"]["out"] + G["injuries"]["doubt"] + G["captains"] + G["scorers"] + G["good"] + G["bad"]


class PageCode(unittest.TestCase):
    """Source checks on the shared page code (both dashboards load it)."""
    js = (ROOT / "dashboard-common.js").read_text()

    def test_no_raw_template_text_or_old_labels_left_in_news(self):
        a, b = self.js.index("function labNews"), self.js.index("// ---------------------------------------------------------------- PREDICTIONS")
        self.assertNotIn("'${", self.js[a:b])                       # the old single-quoted string that printed "${newsStale(N)...}"
        self.assertNotIn("Theirs", self.js)
        self.assertNotIn("agreed", self.js[self.js.index("function ndRow"):self.js.index("function renderSetPieces")])

    def test_wording_comes_from_the_w_table(self):
        self.assertIn('"Squad":"My squad"', (ROOT / "index.html").read_text())
        self.assertIn('"Squad":"Their squad"', (ROOT / "bacalhau.html").read_text())
        self.assertIn("W.Squad", self.js)

    def test_refresh_registers_the_section(self):
        r = (ROOT / "refresh.py").read_text()
        self.assertIn('section("news_digest"', r)


if __name__ == "__main__":
    unittest.main()
