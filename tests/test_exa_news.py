"""Offline tests for exa_news.py (no network, no key): matching, snippet picking, cache and the never-break rules."""
import io, json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import exa_news

NOW = datetime(2026, 10, 28, 18, 0, tzinfo=timezone.utc)


def cand(id, name, team, club, first, second, status="d", chance=75, squads=()):
    return {"id": id, "name": name, "full": f"{first} {second}", "first": first, "second": second, "team": team, "club": club,
            "status": status, "chance": chance, "news": "", "owned": 10.0, "squads": list(squads)}


def res(title, highlights, url="https://www.bbc.co.uk/sport/x", days=0):
    return {"title": title, "url": url, "highlights": highlights, "publishedDate": (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000Z")}


class Matching(unittest.TestCase):
    def test_thomas_does_not_match_thomas_asante(self):
        c = cand(1, "Thomas", "COV", "Coventry", "Luke", "Thomas")
        r = [res("Coventry report", ["Brandon Thomas-Asante continues to play out of position on the right wing for Coventry."])]
        self.assertEqual(exa_news.items_from_results(r, [c], NOW, only=c), {})

    def test_initial_name_needs_full_name(self):
        c = cand(2, "N.Williams", "NFO", "Nott'm Forest", "Neco", "Williams")
        r = [res("Forest injuries", ["Dylan Williams (hamstring) remains out while others return soon."])]
        self.assertEqual(exa_news.items_from_results(r, [c], NOW, only=c), {})
        r = [res("Forest injuries", ["Neco Williams (arm) is a doubt for Saturday after a knock in training."])]
        self.assertIn(2, exa_news.items_from_results(r, [c], NOW, only=c))

    def test_long_surname_matches_and_snippet_is_trimmed_sentence(self):
        c = cand(3, "Calafiori", "ARS", "Arsenal", "Riccardo", "Calafiori", squads=["1360999"])
        long = "Calafiori is a doubt for Sunday with a hip problem " + "and the manager will decide later " * 12 + "."
        out = exa_news.items_from_results([res("Arsenal news", [long])], [c], NOW, only=c)[3]
        self.assertLessEqual(len(out["snippet"]), exa_news.MAX_SNIPPET)
        self.assertTrue(out["snippet"].startswith("Calafiori is a doubt"))
        self.assertEqual(out["yours"], ["1360999"])
        self.assertEqual(out["published"], "2026-10-28")

    def test_old_or_undated_results_dropped(self):
        c = cand(3, "Calafiori", "ARS", "Arsenal", "Riccardo", "Calafiori")
        old = res("Arsenal news", ["Calafiori is out with a hip problem for a few weeks."], days=5)
        undated = {**old, "publishedDate": None}
        self.assertEqual(exa_news.items_from_results([old, undated], [c], NOW, only=c), {})

    def test_fragment_snippets_rejected(self):
        c = cand(3, "Calafiori", "ARS", "Arsenal", "Riccardo", "Calafiori")
        r = [res("Arsenal news", ["-winning team, with Calafiori continuing to play on the left of the back three."])]
        self.assertEqual(exa_news.items_from_results(r, [c], NOW, only=c), {})

    def test_trusted_domain_wins_over_blog(self):
        c = cand(3, "Calafiori", "ARS", "Arsenal", "Riccardo", "Calafiori")
        blog = res("FPL blog", ["Calafiori is 75% to start on Sunday after a hip problem."], url="https://some-fpl-blog.com/a")
        good = res("BBC", ["Calafiori is a doubt for the trip to Liverpool with a hip injury."], url="https://www.bbc.co.uk/s/1", days=1)
        self.assertEqual(exa_news.items_from_results([blog, good], [c], NOW, only=c)[3]["source_domain"], "bbc.co.uk")


class Safety(unittest.TestCase):
    def test_missing_key_exits_cleanly_and_keeps_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "exa-news.js"
            p.write_text('window.EXA_NEWS = {"items": [1]};\n')
            old_out, old_env = exa_news.OUT, os.environ.pop("EXA_API_KEY", None)
            exa_news.OUT = p
            try:
                self.assertEqual(exa_news.main(), 0)
            finally:
                exa_news.OUT = old_out
                if old_env is not None:
                    os.environ["EXA_API_KEY"] = old_env
            self.assertIn('"items": [1]', p.read_text())

    def test_write_output_is_valid_js_under_60kb(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.js"
            items = [{"player": "P%d" % i, "snippet": "x" * 220, "headline": "h" * 140, "url": "https://e.com/" + "u" * 200} for i in range(300)]
            exa_news.write_output({"generated_at": "2026-10-28T18:00:00Z", "items": items}, p)
            raw = p.read_text()
            self.assertLess(len(raw.encode()), 60_000)
            self.assertTrue(raw.startswith("window.EXA_NEWS = "))
            json.loads(raw[raw.index("{"): raw.rindex("}") + 1])

    def test_month_counter_resets(self):
        prev = {"month_usage": {"month": "2026-09", "searches": 99, "cost_usd": 1.0}}
        self.assertEqual(exa_news.carry_counter(prev, NOW)["searches"], 0)
        prev = {"month_usage": {"month": "2026-10", "searches": 20, "cost_usd": 0.14}}
        self.assertEqual(exa_news.carry_counter(prev, NOW)["searches"], 20)

    def test_cap_constants(self):
        self.assertLessEqual(exa_news.MAX_SEARCHES, 10)


def _ago(h):
    return (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Pacing(unittest.TestCase):
    def prev(self, hours, searches=10, **kw):
        return {"generated_at": _ago(hours), "last_attempt": _ago(hours), "items": [{"player": "X"}],
                "month_usage": {"month": "2026-10", "searches": searches, "cost_usd": 0.0}, **kw}

    def test_fresh_file_is_cached_stale_file_searches(self):
        self.assertEqual(exa_news.plan_run(self.prev(3), NOW)["action"], "cached")
        self.assertEqual(exa_news.plan_run(self.prev(exa_news.CACHE_HOURS - 0.1), NOW)["action"], "cached")
        p = exa_news.plan_run(self.prev(exa_news.CACHE_HOURS + 0.1), NOW)
        self.assertEqual((p["action"], p["budget"]), ("search", exa_news.MAX_SEARCHES))
        self.assertEqual(exa_news.plan_run(self.prev(1), NOW, force=True)["action"], "search")
        self.assertEqual(exa_news.plan_run({}, NOW)["action"], "search")

    def test_twelve_hour_crons_both_search(self):
        self.assertLess(exa_news.CACHE_HOURS, 12)

    def test_per_run_cap_and_month_budget_arithmetic(self):
        self.assertEqual(exa_news.MAX_SEARCHES, 6)
        self.assertLess(exa_news.MAX_SEARCHES * 3 * 31, exa_news.MONTH_CAP - exa_news.SAFETY_MARGIN)   # even 3 runs a day

    def test_deadline_day_allows_eight(self):
        soon = NOW + timedelta(hours=23)
        p = exa_news.plan_run(self.prev(20), NOW, deadline=soon)
        self.assertEqual((p["action"], p["budget"]), ("search", exa_news.DEADLINE_MAX_SEARCHES))
        self.assertEqual(exa_news.DEADLINE_MAX_SEARCHES, 8)
        for far in (NOW + timedelta(hours=25), None, NOW - timedelta(hours=1)):
            self.assertEqual(exa_news.plan_run(self.prev(20), NOW, deadline=far)["budget"], exa_news.MAX_SEARCHES)

    def test_deadline_day_never_breaches_month_guard(self):
        left = exa_news.MONTH_CAP - exa_news.SAFETY_MARGIN
        soon = NOW + timedelta(hours=2)
        self.assertEqual(exa_news.plan_run(self.prev(20, searches=left - 3), NOW, deadline=soon)["budget"], 3)
        self.assertEqual(exa_news.plan_run(self.prev(20, searches=left), NOW, deadline=soon)["action"], "capped")
        self.assertEqual(exa_news.plan_run(self.prev(3), NOW, deadline=soon)["action"], "cached")

    def test_next_deadline_from_bootstrap(self):
        boot = {"events": [{"deadline_time": "2026-10-01T10:00:00Z"}, {"deadline_time": "2026-10-20T10:00:00Z"},
                           {"deadline_time": "2026-11-01T10:00:00Z"}, {"deadline_time": None}]}
        self.assertEqual(exa_news.next_deadline(boot, NOW), datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc))
        self.assertIsNone(exa_news.next_deadline({}, NOW))
        self.assertIsNone(exa_news.next_deadline(None, NOW))

    def test_deadline_arithmetic(self):
        worst = 5 * 3 * exa_news.DEADLINE_MAX_SEARCHES + 26 * 3 * exa_news.MAX_SEARCHES
        self.assertLess(worst, exa_news.MONTH_CAP - exa_news.SAFETY_MARGIN)

    def test_budget_shrinks_near_the_cap(self):
        left = exa_news.MONTH_CAP - exa_news.SAFETY_MARGIN
        p = exa_news.plan_run(self.prev(20, searches=left - 2), NOW)
        self.assertEqual((p["action"], p["budget"]), ("search", 2))

    def test_monthly_cap_refuses_and_stamps(self):
        left = exa_news.MONTH_CAP - exa_news.SAFETY_MARGIN
        p = exa_news.plan_run(self.prev(20, searches=left), NOW)
        self.assertEqual((p["action"], p["budget"]), ("capped", 0))
        self.assertIn("limit", p["reason"])
        self.assertEqual(exa_news.plan_run(self.prev(20, searches=600), NOW, force=True)["action"], "capped")

    def test_new_month_clears_cap_and_block(self):
        prev = self.prev(20, searches=600)
        prev["month_usage"]["blocked"] = True
        later = datetime(2026, 11, 1, 0, 1, tzinfo=timezone.utc)
        self.assertEqual(exa_news.plan_run(prev, later)["action"], "search")
        prev["month_usage"]["month"] = "2026-10"
        self.assertEqual(exa_news.plan_run(prev, NOW)["action"], "paused")

    def test_reset_is_next_utc_month_start(self):
        self.assertEqual(exa_news.next_reset(NOW), "2026-11-01T00:00:00Z")
        self.assertEqual(exa_news.next_reset(datetime(2026, 12, 27, tzinfo=timezone.utc)), "2027-01-01T00:00:00Z")
        s = exa_news.stamp({"items": [1]}, "capped", "why", datetime(2026, 12, 27, tzinfo=timezone.utc))
        self.assertEqual((s["status"], s["status_reason"], s["reset_at"], s["items"]), ("capped", "why", "2027-01-01T00:00:00Z", [1]))

    def test_limit_errors(self):
        self.assertTrue(exa_news.ExaError("x", 429).limit)
        self.assertTrue(exa_news.ExaError("x", 402).limit)
        self.assertFalse(exa_news.ExaError("x", 500).limit)
        self.assertFalse(exa_news.ExaError("x").limit)

    def test_main_capped_keeps_items_and_stamps_once(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "exa-news.js"
            prev = {"generated_at": "2026-12-24T06:21:38Z", "items": [{"player": "Keep"}],
                    "month_usage": {"month": "2026-12", "searches": 600, "cost_usd": 4.2}}
            p.write_text("window.EXA_NEWS = " + json.dumps(prev) + ";\n")
            old = (exa_news.OUT, exa_news.utcnow, os.environ.get("EXA_API_KEY"))
            boot = mock.patch.object(exa_news.fpl_common, "get", return_value={"events": []})      # no live call to FPL
            boot.start()
            self.addCleanup(boot.stop)
            exa_news.OUT = p
            exa_news.utcnow = lambda: datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
            os.environ["EXA_API_KEY"] = "k"
            try:
                self.assertEqual(exa_news.main(), 0)
                out = exa_news.read_previous(p)
                self.assertEqual((out["status"], out["reset_at"]), ("capped", "2027-01-01T00:00:00Z"))
                self.assertEqual(out["items"], [{"player": "Keep"}])
                self.assertEqual(out["generated_at"], "2026-12-24T06:21:38Z")
                mtime = p.stat().st_mtime_ns
                self.assertEqual(exa_news.main(), 0)
                self.assertEqual(p.stat().st_mtime_ns, mtime)      # unchanged status: no rewrite
            finally:
                exa_news.OUT, exa_news.utcnow = old[0], old[1]
                if old[2] is None:
                    os.environ.pop("EXA_API_KEY", None)
                else:
                    os.environ["EXA_API_KEY"] = old[2]


class Http429(unittest.TestCase):
    """A plain 429 pauses for a few hours; only 402 or a quota / credit message blocks the month."""
    def test_quota_wording(self):
        for body in ('{"error":"You have run out of credits"}', "Monthly quota exceeded"):
            self.assertTrue(exa_news.says_quota(body), body)
        for body in ("", "Too many requests", "Rate limit exceeded: 5 per second", "rate limit quota of 5 requests per second"):
            self.assertFalse(exa_news.says_quota(body), body)

    def http(self, code, body):
        err = exa_news.urllib.error.HTTPError("https://x", code, "SECRET-REASON", {}, io.BytesIO(body))
        with mock.patch.object(exa_news.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(exa_news.ExaError) as c:
                exa_news.exa_search("KEY", "q", NOW)
        return c.exception

    def test_body_decides_and_never_leaks(self):
        e = self.http(429, b"slow down SECRET-BODY")
        self.assertTrue(e.limit); self.assertFalse(e.quota)
        q = self.http(429, b"no credits left SECRET-BODY")
        self.assertTrue(q.quota)
        self.assertTrue(self.http(402, b"").quota)
        self.assertFalse(self.http(500, b"quota").limit)
        self.assertNotIn("SECRET", str(e) + str(q))

    def run_main(self, prev, search, now=NOW):
        boot = {"events": [{"id": 9, "is_next": True}], "teams": [], "elements": []}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"EXA_API_KEY": "k"}), \
                mock.patch.object(exa_news.fpl_common, "get", side_effect=lambda u: boot if "bootstrap" in u else []), \
                mock.patch.object(exa_news, "load_squads", return_value={}), mock.patch.object(exa_news, "utcnow", return_value=now), \
                mock.patch.object(exa_news, "exa_search", side_effect=search):
            p = Path(d) / "exa-news.js"
            exa_news.write_output(prev, p)
            with mock.patch.object(exa_news, "OUT", p):
                try:
                    exa_news.main()
                except RuntimeError:
                    pass                      # __main__ swallows it: what matters is what is on disk
                return exa_news.read_previous(p)

    PREV = {"generated_at": "2026-10-20T00:00:00Z", "items": [{"player": "Keep"}], "month_usage": {"month": "2026-10", "searches": 10, "cost_usd": 0.0}}

    def test_rate_limit_pauses_hours_then_resumes(self):
        out = self.run_main(self.PREV, exa_news.ExaError("HTTP 429", 429))
        self.assertNotIn("blocked", out["month_usage"])
        self.assertEqual((out["month_usage"]["searches"], out["status"], out["reset_at"]), (11, "paused", "2026-10-28T21:00:00Z"))
        self.assertEqual(out["items"], [{"player": "Keep"}])
        self.assertEqual(exa_news.plan_run(out, NOW + timedelta(hours=2))["action"], "paused")
        later = exa_news.plan_run(out, NOW + timedelta(hours=exa_news.RATE_BLOCK_HOURS, minutes=1))
        self.assertEqual(later["action"], "search")
        self.assertNotIn("blocked_at", later["usage"])

    def test_quota_blocks_the_month(self):
        out = self.run_main(self.PREV, exa_news.ExaError("HTTP 429", 429, quota=True))
        self.assertTrue(out["month_usage"]["blocked"])
        self.assertEqual(exa_news.plan_run(out, NOW + timedelta(days=2))["action"], "paused")
        self.assertEqual(out["reset_at"], "2026-11-01T00:00:00Z")

    def test_spend_survives_a_crash_after_the_search(self):
        with mock.patch.object(exa_news, "items_from_results", side_effect=RuntimeError("bad result")):
            out = self.run_main(self.PREV, [{"results": [], "costDollars": {"total": 0.01}}])
        self.assertEqual((out["month_usage"]["searches"], out["month_usage"]["cost_usd"]), (11, 0.01))
        self.assertEqual(out["last_attempt"], "2026-10-28T18:00:00Z")
        self.assertEqual(out["items"], [{"player": "Keep"}])


if __name__ == "__main__":
    unittest.main()
