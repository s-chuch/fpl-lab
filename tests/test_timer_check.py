"""The timer starts a refresh or the live loop only when one is due, and never on top of one already queued or running."""
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ai_team
import timer_check as t

ROOT = Path(__file__).resolve().parent.parent
DL = "2027-01-01T18:30:00Z"                       # a Friday; the plan locks at 06:30
EVENTS = [{"id": 18, "deadline_time": "2026-12-29T18:00:00Z"}, {"id": 19, "deadline_time": DL}, {"id": 20, "deadline_time": "2027-01-05T18:00:00Z"}]
LOCKED, OPEN = {"gw": 19, "locked": True}, {"gw": 19, "locked": False}


def at(h, m=0, day=1):
    return datetime(2027, 1, day, h, m, tzinfo=timezone.utc)


def run(now, ago, event="workflow_dispatch", status="completed"):
    return {"created_at": (now - timedelta(minutes=ago)).strftime("%Y-%m-%dT%H:%M:%SZ"), "event": event, "status": status}


def due(now, plans=(LOCKED, LOCKED), data_min=5, live_min=5, refresh=(), live=(), events=EVENTS, fixtures=()):
    return [w for w, _ in t.due(now, events, fixtures, list(plans), data_min, live_min, list(refresh), list(live))]


class Lock(unittest.TestCase):
    def test_from_the_lock_time_until_both_teams_are_locked(self):
        self.assertEqual(due(at(6, 15), (OPEN, OPEN)), [])
        self.assertEqual(due(at(6, 30), (OPEN, OPEN)), ["refresh.yml"])
        self.assertEqual(due(at(6, 45), (LOCKED, OPEN)), ["refresh.yml"])
        self.assertEqual(due(at(6, 45)), [])
        self.assertEqual(due(at(6, 45), ({"gw": 18, "locked": True}, {})), ["refresh.yml"])
        self.assertEqual(t.LOCK_HOURS, ai_team.LOCK_HOURS)

    def test_not_on_top_of_another_refresh(self):
        now = at(6, 45)
        for s in ("queued", "in_progress", "pending"):
            self.assertEqual(due(now, (OPEN, OPEN), refresh=[run(now, 1, "schedule", s)]), [], s)
        self.assertEqual(due(now, (OPEN, OPEN), refresh=[run(now, 10)]), [])
        self.assertEqual(due(now, (OPEN, OPEN), refresh=[run(now, 30)]), ["refresh.yml"])
        self.assertEqual(due(now, (OPEN, OPEN), refresh=[run(now, 5, "schedule")]), ["refresh.yml"])      # a cron run that stopped at its gate


class Slots(unittest.TestCase):
    def test_last_slot(self):
        self.assertEqual(t.last_slot(at(7, 59)), datetime(2026, 12, 31, 20, tzinfo=timezone.utc))
        self.assertEqual(t.last_slot(at(8)), at(8))
        self.assertEqual(t.last_slot(at(17, 0, 2)), at(16, 0, 2))             # Saturday
        self.assertEqual(t.last_slot(at(23, 0, 3)), at(22, 0, 3))             # Sunday
        self.assertEqual(t.last_slot(at(23, 0, 4)), at(20, 0, 4))             # Monday

    def test_one_refresh_per_slot(self):
        self.assertEqual(due(at(8), data_min=60), ["refresh.yml"])
        self.assertEqual(due(at(8, 15), data_min=10), [])
        self.assertEqual(due(at(7, 45), data_min=600), [])                    # the 20:00 slot was met
        self.assertEqual(due(at(8, 30), data_min=99, refresh=[run(at(8, 30), 30)]), [])          # started, failed: wait
        self.assertEqual(due(at(9), data_min=130, refresh=[run(at(9), 60)]), ["refresh.yml"])

    def test_slots_are_the_crons_of_refresh_yml(self):
        crons = [l.split('"')[1] for l in (ROOT / ".github/workflows/refresh.yml").read_text().splitlines() if l.strip().startswith("- cron:")]
        day = lambda d: None if d == "*" else (int(d) - 1) % 7                # cron counts from Sunday, Python from Monday
        want = {(day(c.split()[4]), int(c.split()[1])) for c in crons if not c.startswith("*/30")}
        self.assertEqual(set(t.SLOTS), want)


class Live(unittest.TestCase):
    ON = [{"started": True, "finished": False, "finished_provisional": False}]

    def test_live(self):
        now = at(19)
        self.assertEqual(due(now, fixtures=self.ON, live_min=40), ["live.yml"])
        self.assertEqual(due(now, fixtures=self.ON, live_min=10), [])
        self.assertEqual(due(now, fixtures=self.ON, live_min=40, live=[run(now, 30, status="in_progress")]), [])
        self.assertEqual(due(now, fixtures=[{"started": True, "finished_provisional": True}], live_min=999), [])

    def test_fpl_down_still_checks_the_data(self):
        self.assertEqual(due(at(8, 15), (OPEN, OPEN), data_min=60, events=None, fixtures=None), ["refresh.yml"])
        self.assertEqual(due(at(7), (OPEN, OPEN), events=None, fixtures=None), [])


class Chain(unittest.TestCase):
    """timer.yml starts its own next run."""
    def go(self, waited, *others):
        now = at(12)
        runs = [dict(run(now, waited, status="in_progress"), id=50)] + [dict(run(now, 5, status=st), id=i) for i, st in others]
        return t.keep_going(50, runs, now)[0]

    def test_goes_on_after_a_real_wait(self):
        self.assertTrue(self.go(15))
        self.assertTrue(self.go(200))                                         # GitHub was slow
        self.assertTrue(self.go(15, (49, "waiting"), (51, "completed")))

    def test_never_spins_without_the_wait_timer(self):
        self.assertFalse(self.go(0))
        self.assertFalse(self.go(9))
        self.assertFalse(t.keep_going(50, [], at(12))[0])

    def test_two_chains_become_one(self):
        self.assertFalse(self.go(15, (51, "waiting")))

    def test_workflows(self):
        flow = lambda n: (ROOT / f".github/workflows/{n}.yml").read_text()
        self.assertIn("name: timer-wait", flow("timer"))
        self.assertIn("timer_check.py --next", flow("timer"))
        for n in ("refresh", "watchdog"):
            self.assertIn("timer_check.py --start", flow(n))


if __name__ == "__main__":
    unittest.main()
