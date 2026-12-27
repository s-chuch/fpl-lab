"""news_scrape: full-article fetch for feed excerpts, and Fix / Hub URL discovery (offline, canned HTML / RSS / sitemap)."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import news_scrape as ns

EXCERPT = "<p>Kane has a knock ahead of the weekend.</p><p>The post appeared first on Scout.</p>"
FULL_PAGE = ("<html><head><title>Team news | Scout</title></head><body><nav>menu</nav><article>"
             + "<p>Haaland starts at home to Fulham and Saka is a doubt with a hamstring problem.</p>" * 30
             + "</article></body></html>")
RSS = """<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<item><title>Scout team news</title><link>https://scout.test/2026/12/27/team-news</link>
<pubDate>Sun, 27 Dec 2026 12:00:00 +0000</pubDate><description>Short teaser only.</description></item></channel></rss>"""
SITEMAP = """<?xml version="1.0"?><urlset>
<url><loc>https://www.fantasyfootballfix.com/blog-index/fpl-gameweek-18-captaincy-2026/</loc><lastmod>2026-12-27</lastmod></url>
<url><loc>https://www.fantasyfootballfix.com/blog-index/fpl-gw17-top-5-players-2026-27/</loc><lastmod>2026-12-24</lastmod></url>
<url><loc>https://www.fantasyfootballfix.com/pricing/</loc><lastmod>2026-12-27</lastmod></url>
<url><loc>https://www.fantasyfootballfix.com/blog-index/fpl-price-changes-27-dec/</loc><lastmod>2026-12-27</lastmod></url>
</urlset>"""
CUTOFF = datetime(2026, 12, 26, 11, 0, tzinfo=timezone.utc)


class FullBody(unittest.TestCase):
    def test_excerpt_detected(self):
        self.assertTrue(ns.is_excerpt(ns.parse_feed_items(RSS)[0]["html"]))
        self.assertTrue(ns.is_excerpt(EXCERPT))
        self.assertFalse(ns.is_excerpt(FULL_PAGE))

    def test_full_page_replaces_excerpt(self):
        html, got = ns.full_body({"url": "https://scout.test/a", "body_html": EXCERPT}, fetch=lambda u: FULL_PAGE)
        self.assertTrue(got)
        self.assertIn("Saka is a doubt", ns.article_text(html, lower=False))
        self.assertGreater(len(ns.article_text(html, lower=False)), 1000)

    def test_failed_fetch_falls_back_to_excerpt(self):
        html, got = ns.full_body({"url": "https://scout.test/a", "body_html": EXCERPT}, fetch=lambda u: "")
        self.assertFalse(got)
        self.assertEqual(html, EXCERPT)

    def test_shorter_page_does_not_replace_excerpt(self):
        html, got = ns.full_body({"url": "u", "body_html": EXCERPT * 3}, fetch=lambda u: "<p>x</p>")
        self.assertFalse(got)
        self.assertEqual(html, EXCERPT * 3)


class FixDiscovery(unittest.TestCase):
    def test_guess_404_then_neighbour_hit_and_sitemap(self):
        calls = []
        hit = "https://www.fantasyfootballfix.com/blog-index/fpl-gameweek-17-captaincy-2026/"

        def fetch(u):
            calls.append(u)
            if u == hit:
                return "<html>ok</html>"
            if u.endswith("sitemap.xml"):
                return SITEMAP
            return ""            # 404 -> fetch_html returns ""
        found = ns.discover_fix(18, CUTOFF, fetch=fetch)
        urls = [a["url"] for a in found]
        self.assertIn(hit, urls)                                   # neighbouring gameweek found after the guesses 404'd
        self.assertTrue(any("gameweek-18-captaincy" in u for u in urls))   # sitemap route
        self.assertFalse(any("pricing" in u for u in urls))        # not a blog-index post
        self.assertFalse(any("fpl-gw17-top-5" in u for u in urls))  # lastmod before the cutoff's day
        self.assertEqual(len(urls), len(set(urls)))

    def test_everything_404_returns_empty_without_raising(self):
        self.assertEqual(ns.discover_fix(18, CUTOFF, fetch=lambda u: ""), [])

    def test_fetch_exception_never_propagates(self):
        def boom(u):
            raise OSError("down")
        self.assertEqual(ns.discover_fix(18, CUTOFF, fetch=boom), [])
        self.assertEqual(ns.existing_pages("Hub", ["https://x.test/a"], fetch=boom), [])

    def test_sitemap_dates_and_titles(self):
        arts = ns.sitemap_articles("Fix", SITEMAP, "/blog-index/", CUTOFF)
        self.assertEqual(arts[0]["fallback_date"].day, 27)
        self.assertTrue(arts[0]["title"].startswith("Fpl"))
        self.assertEqual(len(arts), 2)      # the 27 Dec captaincy and price-changes posts; the 24 Dec one is before the cutoff day

    def test_hub_guess_only_keeps_existing(self):
        urls = ns.hub_guess_urls(18)
        ok = urls[0]
        found = ns.existing_pages("Hub", urls, fetch=lambda u: "<html/>" if u == ok else "")
        self.assertEqual([a["url"] for a in found], [ok])


if __name__ == "__main__":
    unittest.main()
