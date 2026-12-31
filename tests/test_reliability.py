"""Failure paths that used to be silent: the live loop, corrupt logs, refused FPL requests, half-written caches, data checks, private names."""
import json, os, shutil, stat, subprocess, sys, tempfile, unittest, urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ai_run, check_data, live_update, log_transfers, my_transfers, rec_log, refresh, regression, rule_tests, understat


def loop_script():
    """The `Snapshot loop` shell script, cut out of live.yml by indentation (no YAML library needed)."""
    lines = (ROOT / ".github/workflows/live.yml").read_text().splitlines()
    i = next(n for n, l in enumerate(lines) if "name: Snapshot loop" in l)
    i = next(n for n in range(i, len(lines)) if lines[n].strip() == "run: |")
    return "\n".join(l[10:] for l in lines[i + 1:] if l.startswith(" " * 10) or not l.strip())


@unittest.skipUnless(shutil.which("bash"), "needs bash")
class LiveLoop(unittest.TestCase):
    def run_loop(self, states):
        """Run the loop with live_update.py's output per iteration (the last one repeats). -> (snapshots taken, times re-dispatched)"""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "states").write_text("\n".join(states) + "\n")
            stubs = {"python": f'n=$(cat {d}/n 2>/dev/null || echo 0); n=$((n+1)); echo $n > {d}/n\n'
                               f't=$(wc -l < {d}/states); [ $n -gt $t ] && l=$t || l=$n\nsed -n "${{l}}p" {d}/states',
                     "gh": f"echo x >> {d}/dispatched", "git": "exit 0", "sleep": "exit 0"}
            for name, body in stubs.items():
                p = d / name
                p.write_text("#!/bin/bash\n" + body + "\n"); p.chmod(p.stat().st_mode | stat.S_IEXEC)
            r = subprocess.run(["bash", "-e", "-c", loop_script()], env={**os.environ, "PATH": f"{d}:{os.environ['PATH']}"}, cwd=d, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            return int((d / "n").read_text()), len((d / "dispatched").read_text().split()) if (d / "dispatched").exists() else 0

    L, I, E = live_update.STATE_LIVE, live_update.STATE_IDLE, live_update.STATE_ERROR

    def test_live_runs_all_rounds_and_redispatches(self):
        self.assertEqual(self.run_loop([self.L]), (13, 1))

    def test_idle_stops_at_once(self):
        self.assertEqual(self.run_loop([self.I]), (1, 0))
        self.assertEqual(self.run_loop([self.L, self.I]), (2, 0))

    def test_constant_errors_stop_after_three_and_do_not_redispatch(self):
        self.assertEqual(self.run_loop([self.E]), (3, 0))
        self.assertEqual(self.run_loop(["Traceback: ImportError"]), (3, 0))       # no marker at all is an error too
        self.assertEqual(self.run_loop([self.L, self.E]), (4, 0))

    def test_one_or_two_errors_do_not_end_a_live_session(self):
        self.assertEqual(self.run_loop([self.L, self.E, self.L, self.E, self.E, self.L]), (13, 1))

    def test_script_prints_exactly_one_marker(self):
        r = subprocess.run([sys.executable, "-c", "import runpy, sys, fpl_common\n"
                            "def boom(*a, **k): raise OSError('down')\nfpl_common.get = boom\nsys.argv=['live_update.py']\nrunpy.run_path('live_update.py', run_name='__main__')"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0); self.assertEqual(r.stdout.strip(), self.E)
        with mock.patch.object(live_update, "get", return_value={"events": []}), mock.patch("builtins.print") as p:
            live_update.main([])
        self.assertIn(mock.call(self.I), p.call_args_list)


class CorruptLogs(unittest.TestCase):
    def test_missing_is_empty_and_corrupt_raises(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.json"
            for load in (rec_log.load, regression.load_log, my_transfers.load):
                self.assertEqual(load(Path(d) / "absent.json"), {})
                for bad in ('{"gw8": {', "", "[1]", "<<<<<<< HEAD"):
                    p.write_text(bad)
                    with self.assertRaises(ValueError, msg=(load, bad)):
                        load(p)

    def test_regression_does_not_save_over_a_corrupt_log(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "regression_log.json"
            p.write_text("{broken")
            with self.assertRaises(ValueError):
                regression.build_regression({"elements": [], "teams": []}, {"rows": [{}]}, None, 9, log_path=p)
            self.assertEqual(p.read_text(), "{broken")


class RecLogError(unittest.TestCase):
    def test_score_error_reaches_the_page_data_and_clears_once_scored(self):
        e = {"gw": 8, "status": "frozen", "score_error": "KeyError: 1"}
        self.assertEqual(rec_log.view({"gw8": dict(e)})["rows"][0]["score_error"], "KeyError: 1")
        boot = {"events": [{"id": 8, "finished": True, "data_checked": True, "deadline_time": "2026-10-10T10:00:00Z"}], "elements": [], "teams": []}
        with mock.patch.object(rec_log, "build_snapshot", return_value=None), mock.patch.object(rec_log, "_actual"), mock.patch.object(rec_log, "_live"), \
                mock.patch.object(rec_log, "score_entry", return_value={"model_bench_lines": []}):
            out = rec_log.update({"gw8": dict(e)}, {}, boot, 1, None, now=datetime(2026, 10, 20, tzinfo=timezone.utc), sha="x")
        self.assertEqual(out["gw8"]["status"], "scored"); self.assertNotIn("score_error", out["gw8"])


class RuleTestRetries(unittest.TestCase):
    BOOT = {"events": [{"id": 1, "finished": True, "data_checked": True, "deadline_time": "2026-08-10T12:00:00Z"}], "elements": []}

    def refuse(self, code):
        def fetch(url):
            self.calls += 1
            raise urllib.error.HTTPError(url, code, "x", {}, None)
        return fetch

    def test_refusals_are_retried_and_a_404_is_final(self):
        for code, retry in ((400, True), (403, True), (404, False), (500, True)):
            self.calls = 0
            r = rule_tests.build(self.BOOT, 1, None, self.refuse(code))
            self.assertEqual(bool(r["skipped"][0].get("retry")), retry, code)

    def test_stored_permanent_refusals_are_tried_again(self):
        for code, again in ((400, True), (403, True), (404, False)):
            self.calls = 0
            old = {"v": rule_tests.RULE_TESTS_VERSION, "skipped": [{"gw": 1, "why": f"FPL has no squad for this gameweek (HTTP {code})"}]}
            rule_tests.build(self.BOOT, 1, old, self.refuse(404))
            self.assertEqual(self.calls > 0, again, code)


class SquadBefore(unittest.TestCase):
    NOW = datetime(2026, 11, 8, tzinfo=timezone.utc)
    BOOT = {"events": [{"id": 9, "finished": True, "deadline_time": "2026-10-31T11:00:00Z"}, {"id": 10, "finished": False, "deadline_time": "2026-11-06T18:30:00Z"},
                       {"id": 11, "finished": False, "deadline_time": "2026-11-20T18:30:00Z"}]}

    def squad(self, chip=None, fail=False):
        def get(url):
            gw = int(url.split("/event/")[1].split("/")[0])
            if fail and gw == 10:
                raise urllib.error.HTTPError(url, 404, "x", {}, None)
            return {"active_chip": chip if gw == 10 else None, "picks": [{"element": gw * 100 + i} for i in range(15)]}
        with mock.patch.object(log_transfers, "get", get):
            return log_transfers.squad_before(self.BOOT, 1, self.NOW)

    def test_uses_the_gameweek_in_play(self):
        self.assertEqual(self.squad()[0], 1000)

    def test_free_hit_reverts_to_the_week_before(self):
        self.assertEqual(self.squad(chip="freehit")[0], 900)

    def test_unreadable_latest_squad_is_not_replaced_by_an_older_one(self):
        self.assertEqual(self.squad(fail=True), [])


class Caches(unittest.TestCase):
    def test_failed_recovery_keeps_the_good_cache(self):
        good = {"fetched_at": "2026-12-31T10:00:00+00:00", "teams": {"ARS": {"rest_days": 4}}}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "team_recovery_cache.json"
            p.write_text(json.dumps({"team_recovery": good})); before = p.read_text()
            for kw in ({"side_effect": OSError("down")}, {"return_value": None}, {"return_value": {"teams": []}}):
                with mock.patch.object(refresh.fixtures_external, "get_team_recovery", **kw):
                    self.assertEqual(refresh.load_team_recovery({}, p), good)
                self.assertEqual(p.read_text(), before)
            with mock.patch.object(refresh.fixtures_external, "get_team_recovery", return_value={"fetched_at": None, "teams": {}}):
                refresh.load_team_recovery({}, p)
            self.assertEqual(p.read_text(), before)                    # an empty answer is not saved either
            new = {**good, "fetched_at": "2026-12-31T12:00:00+00:00"}
            with mock.patch.object(refresh.fixtures_external, "get_team_recovery", return_value=new):
                refresh.load_team_recovery({}, p)
            self.assertEqual(json.loads(p.read_text())["team_recovery"], new)
            self.assertEqual(os.listdir(d), [p.name])                  # no temp file left

    def test_understat_cache_survives_a_failed_write(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "understat_cache.json"
            p.write_text('{"good": 1}')
            with mock.patch.object(understat, "CACHE", p), mock.patch.object(understat, "_get", return_value={"dates": []}), \
                    mock.patch.object(understat.os, "replace", side_effect=OSError("disk full")) as rep:
                understat.fetch_matches(2026)
            self.assertTrue(rep.called); self.assertEqual(p.read_text(), '{"good": 1}')


class AiTeamFailure(unittest.TestCase):
    def test_failure_is_raised_for_section_to_record(self):
        with self.assertRaises(ZeroDivisionError), mock.patch.object(ai_run, "model_inputs", side_effect=ZeroDivisionError):
            ai_run.run_ai_team({}, {}, 1, {}, {}, [], {})


class Privacy(unittest.TestCase):
    def test_member_names_are_stripped_from_carried_data(self):
        lg = {"mini": [{"name": "League", "table": [{"team": "T", "player_name": "x"}], "member_squads": [{"team": "T", "manager": "x", "xi": [{"name": "Saka"}]}]}]}
        self.assertEqual(refresh.strip_member_names(lg), {"mini": [{"name": "League", "table": [{"team": "T"}], "member_squads": [{"team": "T", "xi": [{"name": "Saka"}]}]}]})

    def test_league_builder_writes_team_names_only(self):
        rows = [{"entry": i, "entry_name": f"Team{i}", "player_name": f"Private{i}", "rank": i, "total": 100 - i} for i in (1, 2, 3)]
        boot = {"teams": [{"id": 1, "short_name": "AAA"}], "events": [], "elements": [{"id": i, "web_name": f"P{i}", "team": 1, "element_type": 3, "selected_by_percent": "1"} for i in range(1, 16)]}
        picks = {"picks": [{"element": i, "position": i, "multiplier": 1, "is_captain": i == 1} for i in range(1, 16)]}
        get = lambda url: {"standings": {"results": rows}} if "leagues-classic" in url else picks
        entry = {"leagues": {"classic": [{"id": 125784, "name": "L", "entry_rank": 1}]}}
        with mock.patch.object(refresh, "get", get), mock.patch.object(refresh, "rival_context", return_value={}):
            out = refresh.analyze_leagues(boot, entry, refresh.TEAM_ID, 5, deadline_passed=True)
        self.assertEqual([m["team"] for m in out["mini"][0]["member_squads"]], ["Team1", "Team2", "Team3"])
        self.assertNotIn("Private", json.dumps(out))


def stamp(hours):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M UTC")


def data(**kw):
    return {"generated_at": stamp(1), "_health": {"odds": {"ok": True}}, "leagues": {"mini": [{"id": 1}]}, "deadline": {"next_gw": 20, "locked_gw": 19},
            "predictions": {"gw": 20}, "plan": {"last_finished": 19}, "decision_log": {"rows": []}, **kw}


class DataChecks(unittest.TestCase):
    def hits(self, text, **kw):
        return [p for p in check_data.check("x.js", data(**kw)) if text in p]

    def test_baseline_has_none_of_these_problems(self):
        for t in ("generated", "_health", "mini-league", "predictions are", "Decision log", "failed since"):
            self.assertEqual(self.hits(t), [], t)

    def test_age_limit_is_thirty_hours(self):
        self.assertEqual(self.hits("h ago", generated_at=stamp(29)), [])
        self.assertTrue(self.hits("h ago", generated_at=stamp(31)))
        self.assertTrue(self.hits("no readable generated_at", generated_at="soon"))

    def test_future_timestamp(self):
        self.assertEqual(self.hits("future", generated_at=stamp(-0.5)), [])
        self.assertTrue(self.hits("future", generated_at=stamp(-2)))

    def test_age_only_limits(self):
        for h, bad in ((29, 0), (31, 1), (-0.5, 0), (-2, 1)):
            with mock.patch.object(check_data, "load", return_value={"generated_at": stamp(h)}):
                self.assertEqual(check_data.check_age_only(["x.js"]), bad, h)

    def test_news_limit_is_thirty_six_hours(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(check_data, "ROOT", Path(d)):
            for h, bad in ((35, 0), (37, 1)):
                (Path(d) / "news.js").write_text("window.FPL_NEWS = " + json.dumps({"generated_at": stamp(h)}) + ";")
                self.assertEqual(len(check_data.check_news_fresh()), bad, h)

    def test_health_leagues_and_predictions(self):
        self.assertTrue(self.hits("no _health", _health=None)); self.assertTrue(self.hits("no _health", _health={}))
        self.assertTrue(self.hits("'ai_team' failed since", _health={"ai_team": {"ok": False, "error": "x", "since": "y"}}))
        self.assertTrue(self.hits("mini-league", leagues={"mini": []}))
        self.assertTrue(self.hits("predictions are", predictions={"gw": 19})); self.assertTrue(self.hits("predictions are", predictions={}))
        self.assertEqual(self.hits("predictions are", predictions={}, deadline={"next_gw": None, "locked_gw": 38}), [])      # season over

    def test_unscorable_finished_week(self):
        row = {"gw": 19, "status": "frozen", "score_error": "KeyError: 1"}
        self.assertTrue(self.hits("Decision log GW19", decision_log={"rows": [row]}))
        self.assertEqual(self.hits("Decision log GW", decision_log={"rows": [{**row, "status": "scored"}]}), [])
        self.assertEqual(self.hits("Decision log GW", decision_log={"rows": [{**row, "gw": 20}]}), [])


if __name__ == "__main__":
    unittest.main()
