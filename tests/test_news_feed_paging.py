"""news_scrape.extend_feed: older feed pages while the oldest item is still inside the window (offline, mocked fetch)."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import news_scrape as ns

CUTOFF = datetime(2026, 12, 29, 18, 0, tzinfo=timezone.utc)


def rss(entries):
    body = "".join(f"<item><title>{t}</title><link>{l}</link><pubDate>{d}</pubDate><description>x</description></item>"
                   for t, l, d in entries)
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{body}</channel></rss>'


P1 = rss([("a", "https://s.test/a", "Wed, 30 Dec 2026 14:45:00 +0000"), ("b", "https://s.test/b", "Wed, 30 Dec 2026 12:50:00 +0000")])
P2 = rss([("c", "https://s.test/c", "Tue, 29 Dec 2026 19:15:00 +0000"), ("d", "https://s.test/d", "Tue, 29 Dec 2026 12:00:00 +0000")])
P3 = rss([("e", "https://s.test/e", "Mon, 28 Dec 2026 12:00:00 +0000")])


class Paging(unittest.TestCase):
    def run_paging(self, pages, **kw):
        calls = []

        def fetch(url):
            calls.append(url)
            return pages.get(url, "")
        items = ns.extend_feed("https://s.test/feed/", ns.parse_feed_items(pages["page1"]), CUTOFF, fetch=fetch, **kw)
        return [i["link"][-1] for i in items], calls

    def test_url(self):
        self.assertEqual(ns.feed_page_url("https://s.test/feed/", 2), "https://s.test/feed/?paged=2")
        self.assertEqual(ns.feed_page_url("https://s.test/?feed=rss2", 3), "https://s.test/?feed=rss2&paged=3")

    def test_reads_back_to_the_cutoff_then_stops(self):
        links, calls = self.run_paging({"page1": P1, "https://s.test/feed/?paged=2": P2, "https://s.test/feed/?paged=3": P3})
        self.assertEqual(links, ["a", "b", "c", "d"])           # page 2 reaches before the cutoff: page 3 is not asked for
        self.assertEqual(calls, ["https://s.test/feed/?paged=2"])

    def test_keeps_going_while_inside_the_window(self):
        pages = {"page1": P1, "https://s.test/feed/?paged=2": rss([("c", "https://s.test/c", "Tue, 29 Dec 2026 19:15:00 +0000")]),
                 "https://s.test/feed/?paged=3": P3}
        links, calls = self.run_paging(pages)
        self.assertEqual(links, ["a", "b", "c", "e"])
        self.assertEqual(len(calls), 2)

    def test_no_paging_when_page_one_reaches_the_cutoff(self):
        links, calls = self.run_paging({"page1": P2 + "", "https://s.test/feed/?paged=2": P3})
        self.assertEqual(calls, [])

    def test_failure_empty_and_repeat_pages_stop_it(self):
        self.assertEqual(self.run_paging({"page1": P1})[1], ["https://s.test/feed/?paged=2"])         # empty page 2
        links, calls = self.run_paging({"page1": P1, "https://s.test/feed/?paged=2": P1})              # repeats only
        self.assertEqual((links, len(calls)), (["a", "b"], 1))

    def test_fetch_raising_is_swallowed(self):
        def boom(url):
            raise OSError("down")
        items = ns.extend_feed("https://s.test/feed/", ns.parse_feed_items(P1), CUTOFF, fetch=boom)
        self.assertEqual(len(items), 2)

    def test_undated_item_or_no_cutoff_stops(self):
        undated = rss([("a", "https://s.test/a", "")])
        calls = []
        ns.extend_feed("https://s.test/feed/", ns.parse_feed_items(undated), CUTOFF, fetch=lambda u: calls.append(u) or "")
        ns.extend_feed("https://s.test/feed/", ns.parse_feed_items(P1), None, fetch=lambda u: calls.append(u) or "")
        self.assertEqual(calls, [])

    def test_max_pages(self):
        pages = {"page1": P1}
        for n in range(2, 9):
            pages[f"https://s.test/feed/?paged={n}"] = rss([(f"p{n}", f"https://s.test/p{n}", "Tue, 29 Dec 2026 20:00:00 +0000")])
        links, calls = self.run_paging(pages, max_pages=3)
        self.assertEqual(len(calls), 3)


if __name__ == "__main__":
    unittest.main()


class UrlDayKeep(unittest.TestCase):
    def test_deadline_day_urls_are_kept_for_the_timestamp_to_decide(self):
        gw = 19
        self.assertTrue(ns.keep_seen("https://www.fantasyfootballscout.co.uk/2026/12/29/tues-team-news-donnarumma-barry-benched", gw, CUTOFF))
        self.assertFalse(ns.keep_seen("https://www.fantasyfootballscout.co.uk/2026/12/28/fpl-notes-bruno-on-cusp-of-ban-cunha-injury", gw, CUTOFF))
        self.assertTrue(ns.keep_seen("https://www.fantasyfootballscout.co.uk/2026/12/30/fpl-notes-kudus-boscagli-injury-update", gw, CUTOFF))

    def test_feed_timestamp_then_rejects_the_morning_post(self):
        early = datetime(2026, 12, 29, 13, 30, tzinfo=timezone.utc)
        late = datetime(2026, 12, 29, 19, 15, tzinfo=timezone.utc)
        self.assertFalse(ns.after_cutoff(early, CUTOFF))
        self.assertTrue(ns.after_cutoff(late, CUTOFF))
