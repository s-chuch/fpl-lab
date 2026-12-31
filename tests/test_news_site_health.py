"""news_scrape site muting: failure record, 14-day mute, 3-day probe, recovery (offline, mocked fetches)."""
import sys, tempfile, unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import news_scrape as ns

D0 = date(2026, 12, 1)


def fail_days(health, site, n, start=D0):
    for i in range(n):
        ns.record_site(health, site, True, start + timedelta(days=i))
    return start + timedelta(days=n - 1)


class Health(unittest.TestCase):
    def test_same_day_runs_count_once(self):
        h = {}
        for _ in range(5):
            ns.record_site(h, "Fix", True, D0)
        self.assertEqual(h["Fix"]["days"], 1)

    def test_muted_after_fourteen_days_not_before(self):
        h = {}
        last = fail_days(h, "Fix", 13)
        self.assertEqual(ns.site_state(h, "Fix", last), "ok")
        last = fail_days(h, "Fix", 14)
        self.assertEqual(ns.site_state(h, "Fix", last + timedelta(days=0)), "ok")   # same day as last failure: probed today
        self.assertIn(ns.site_state(h, "Fix", last + timedelta(days=1)), ("muted", "probe"))

    def test_probe_every_three_days(self):
        h = {}
        last = fail_days(h, "Fix", 14)
        t = last + timedelta(days=1)
        self.assertEqual(ns.site_state(h, "Fix", t), "muted")
        self.assertEqual(ns.site_state(h, "Fix", last + timedelta(days=3)), "probe")
        ns.record_site(h, "Fix", True, last + timedelta(days=3), probed=True)   # still failing
        self.assertEqual(ns.site_state(h, "Fix", last + timedelta(days=4)), "muted")
        self.assertEqual(ns.site_state(h, "Fix", last + timedelta(days=5)), "muted")
        self.assertEqual(ns.site_state(h, "Fix", last + timedelta(days=6)), "probe")

    def test_recovery_clears_record(self):
        h = {}
        last = fail_days(h, "Fix", 20)
        ns.record_site(h, "Fix", False, last + timedelta(days=3), probed=True)
        self.assertNotIn("Fix", h)
        self.assertEqual(ns.site_state(h, "Fix", last + timedelta(days=4)), "ok")

    def test_success_resets_the_streak(self):
        h = {}
        fail_days(h, "Hub", 10)
        ns.record_site(h, "Hub", False, D0 + timedelta(days=10))
        fail_days(h, "Hub", 5, start=D0 + timedelta(days=11))
        self.assertEqual(h["Hub"]["days"], 5)

    def test_file_round_trip_and_bad_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.json"
            self.assertEqual(ns.load_health(p), {})
            h = {}
            fail_days(h, "Fix", 3)
            ns.save_health(h, p)
            self.assertEqual(ns.load_health(p), h)
            self.assertFalse(list(Path(d).glob("*.tmp")))
            p.write_text("{not json")
            self.assertEqual(ns.load_health(p), {})


class MainRun(unittest.TestCase):
    """Whole main() with every fetch mocked: a dead site is recorded; a site with no recent article is not a failure."""
    def run_main(self, fetch, health_path, today_health=None):
        import os
        old = (ns.fetch_html, ns.HEALTH_PATH, ns.SEEN_PATH, ns.NEWS_PATH, ns.PLAYERS_PATH, ns.load_player_index, ns.event_window, ns.site_listings)
        with tempfile.TemporaryDirectory() as d:
            ns.fetch_html = fetch
            ns.HEALTH_PATH = Path(d) / "health.json"
            ns.SEEN_PATH, ns.NEWS_PATH, ns.PLAYERS_PATH = Path(d) / "seen.json", Path(d) / "news.js", Path(d) / "players.json"
            ns.load_player_index = lambda: []
            ns.event_window = lambda prev: (18, None)
            ns.site_listings = lambda gw: [("Dead", "https://dead.test/"), ("Quiet", "https://quiet.test/")]
            if today_health:
                ns.save_health(today_health)
            try:
                ns.main()
                return ns.load_health(), ns.NEWS_PATH.read_text()
            finally:
                (ns.fetch_html, ns.HEALTH_PATH, ns.SEEN_PATH, ns.NEWS_PATH, ns.PLAYERS_PATH, ns.load_player_index, ns.event_window, ns.site_listings) = old

    def test_dead_site_recorded_quiet_site_not(self):
        calls = []
        def fetch(url):
            calls.append(url)
            return "" if "dead.test" in url else "<html><body>nothing recent</body></html>"
        h, news = self.run_main(fetch, None)
        self.assertIn("Dead", h)
        self.assertNotIn("Quiet", h)
        self.assertIn('"sites_muted": 0', news)

    def test_muted_site_is_skipped_and_counted(self):
        from datetime import datetime, timezone
        today = datetime.now(timezone.utc).date()
        since = today - timedelta(days=20)
        health = {"Dead": {"since": since.isoformat(), "days": 15, "last_fail": (today - timedelta(days=1)).isoformat(),
                           "last_probe": (today - timedelta(days=1)).isoformat()}}
        calls = []
        def fetch(url):
            calls.append(url)
            return "<html><body>ok</body></html>"
        h, news = self.run_main(fetch, None, health)
        self.assertFalse([c for c in calls if "dead.test" in c])
        self.assertIn('"sites_muted": 1', news)
        self.assertIn("Dead", h)

    def test_probe_recovers(self):
        from datetime import datetime, timezone
        today = datetime.now(timezone.utc).date()
        health = {"Dead": {"since": (today - timedelta(days=20)).isoformat(), "days": 15,
                           "last_fail": (today - timedelta(days=4)).isoformat(), "last_probe": (today - timedelta(days=4)).isoformat()}}
        h, news = self.run_main(lambda url: "<html><body>back</body></html>", None, health)
        self.assertNotIn("Dead", h)
        self.assertIn('"sites_muted": 0', news)


if __name__ == "__main__":
    unittest.main()
