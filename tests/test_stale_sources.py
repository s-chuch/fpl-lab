"""Understat maintenance page -> model uses the last good cache with a staleness rule; Club Elo timeout -> cache / empty, never raises."""
import json, os, sys, tempfile, unittest, urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import understat, ai_team, elo

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)


def day(n):
    return (NOW - timedelta(days=n)).strftime("%Y-%m-%d %H:%M:%S")


def cache_with(matches_days):
    """{id: days ago} -> cache dict: a striker 'Pen Taker' of club 'Arsenal' in every match, one penalty (0.761) and one open-play shot (0.2)."""
    played, matches = [], {}
    for mid, d in matches_days.items():
        played.append({"id": mid, "datetime": day(d), "h": {"title": "Arsenal"}, "a": {"title": "Chelsea"}})
        matches[mid] = {"shots": [["Pen Taker", "", "Goal", 0.761, "h", 0.9, 0.5, "P", "", 10], ["Pen Taker", "", "MissedShots", 0.2, "h", 0.9, 0.5, "O", "", 50]],
                        "mins": {"Pen Taker": "h"}, "tm": {"Pen Taker": 90}}
    return {"schema": understat.SCHEMA, "matches": matches, "played": played, "fetched_at": day(min(matches_days.values()))}


def down(*a, **k):
    raise RuntimeError("Understat is not serving data (maintenance page)")


class StaleUnderstat(unittest.TestCase):
    def run_with(self, cache):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "understat_cache.json"
            if cache is not None:
                path.write_text(json.dumps(cache))
            with mock.patch.object(understat, "CACHE", path):
                return understat.model_windows(2026, now=NOW, fetch=down)

    def test_maintenance_page_uses_cache_and_flags_stale_with_date_and_age(self):
        wins, st = self.run_with(cache_with({"1": 12, "2": 10}))
        self.assertTrue(st["stale"]); self.assertFalse(st.get("empty"))
        self.assertEqual(st["newest"], day(10)[:10]); self.assertEqual(st["age_days"], 10.0)
        self.assertIn("maintenance page", st["note"]); self.assertIn("10 days old", st["note"])
        self.assertIn("Pen Taker", wins)
        self.assertAlmostEqual(wins["Pen Taker"]["fresh"], 1 - (10 - 7) / 14, places=2)

    def test_no_cache_is_empty(self):
        for cache in (None, {"schema": understat.SCHEMA, "matches": {}}):
            wins, st = self.run_with(cache)
            self.assertEqual(wins, {}); self.assertTrue(st["empty"]); self.assertFalse(st["stale"])

    def test_legacy_cache_without_dates_is_not_used(self):
        c = cache_with({"1": 3}); del c["played"]
        wins, st = self.run_with(c)
        self.assertEqual(wins, {}); self.assertTrue(st["empty"])

    def test_staleness_rule(self):
        self.assertEqual(understat.freshness(0), 1.0); self.assertEqual(understat.freshness(7), 1.0)
        self.assertAlmostEqual(understat.freshness(14), 0.5); self.assertEqual(understat.freshness(21), 0.0)
        self.assertEqual(understat.freshness(60), 0.0); self.assertEqual(understat.freshness(None), 0.0)
        wins, st = self.run_with(cache_with({"1": 5, "2": 4}))
        self.assertEqual(wins["Pen Taker"]["fresh"], 1.0)                 # fresh enough: full weight
        wins, st = self.run_with(cache_with({"1": 45, "2": 40}))          # too old: dropped, and the health says so
        self.assertEqual(wins, {}); self.assertTrue(st["stale"]); self.assertTrue(st["empty"])

    def test_live_windows_are_not_aged(self):
        c = cache_with({"1": 40})
        with mock.patch.object(understat, "player_windows", return_value={"X": {"apps": 1}}):
            wins, st = understat.model_windows(2026, now=NOW, fetch=lambda s: None)
        self.assertEqual(wins, {"X": {"apps": 1}}); self.assertFalse(st["stale"])

    def test_blend_fades_and_penalty_boost_needs_a_fresh_window(self):
        fresh = {"apps": 4, "xg": 4.0, "xa": 0.0, "pen_xg": 0.0}
        half = dict(fresh, fresh=0.5)
        gone = dict(fresh, fresh=0.0)
        a = ai_team.blend_recent(0.2, 0.1, fresh)[0]; b = ai_team.blend_recent(0.2, 0.1, half)[0]; c = ai_team.blend_recent(0.2, 0.1, gone)[0]
        self.assertTrue(a > b > c); self.assertEqual(c, 0.2)
        el = {"penalties_order": 1}
        self.assertGreater(ai_team.set_piece_boosts(el, "FWD", fresh)[0], 0)
        self.assertEqual(ai_team.set_piece_boosts(el, "FWD", half)[0], 0.0)    # stale window: no penalty boost, nothing double counted
        self.assertEqual(ai_team.set_piece_boosts(el, "FWD", None)[0], 0.0)

    def test_xga_lists_never_read_the_cache(self):
        with mock.patch.object(understat, "_get", side_effect=down):
            with self.assertRaises(RuntimeError):
                understat.fetch_matches(2026)       # signals falls to ESPN / PL / FPL on this


class EloFallback(unittest.TestCase):
    def boot(self):
        return {"teams": [{"id": 1, "name": "Arsenal", "short_name": "ARS"}]}

    def cache(self, d, days_old):
        p = os.path.join(d, "elo_cache.json")
        json.dump({"ratings": {"ARS": 1900.0}, "date": "2026-11-20", "fetched_at": (datetime.now(timezone.utc) - timedelta(days=days_old)).isoformat(timespec="seconds")}, open(p, "w"))
        return p

    def boom(self, url):
        raise TimeoutError("timed out")

    def test_timeout_uses_cache_marked_stale(self):
        with tempfile.TemporaryDirectory() as d:
            r = elo.fetch_ratings(self.boot(), "2026-12-27", getter=self.boom, cache_path=Path(self.cache(d, 5)))   # a Path, as refresh.py passes
        self.assertEqual(r["ratings"], {"ARS": 1900.0}); self.assertTrue(r["stale"]); self.assertIn("5 days old", r["note"])

    def test_timeout_without_usable_cache_is_empty(self):
        with tempfile.TemporaryDirectory() as d:
            for p in (os.path.join(d, "none.json"), self.cache(d, 90), None):
                r = elo.fetch_ratings(self.boot(), "2026-12-27", getter=self.boom, cache_path=p)
                self.assertEqual(r["ratings"], {}); self.assertIn("timed out", r["error"])

    def test_http_get_retries_once_on_5xx_and_not_on_4xx(self):
        calls = []
        def urlopen(req, timeout):
            calls.append(timeout); raise urllib.error.HTTPError("u", 503 if len(calls) < 5 else 404, "x", {}, None)
        with mock.patch.object(elo.urllib.request, "urlopen", urlopen), mock.patch("time.sleep"):
            with self.assertRaises(urllib.error.HTTPError):
                elo._http_get("http://x")
            self.assertEqual(len(calls), 2); self.assertEqual(set(calls), {elo.TIMEOUT})
            calls[:] = [0, 0, 0, 0]       # next call is a 404: no retry
            with self.assertRaises(urllib.error.HTTPError):
                elo._http_get("http://x")
            self.assertEqual(len(calls), 5)

    def test_path_cache_is_written(self):
        csv = "Rank,Club,Country,Level,Elo,From,To\n1,Arsenal,ENG,1,1900.0,2026-12-01,2026-12-31\n"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "elo_cache.json"
            r = elo.fetch_ratings(self.boot(), "2026-12-27", getter=lambda u: csv, cache_path=p)
            self.assertEqual(r["ratings"], {"ARS": 1900.0}); self.assertTrue(p.exists())


if __name__ == "__main__":
    unittest.main()
