"""What does the timer have to start? Run by timer.yml about every 15 minutes; prints one workflow file name per line.

GitHub drops or delays scheduled runs (gaps of 4-8 hours are normal), so timer.yml keeps its own time. Started only when due:
- refresh.yml: inside 12h of the deadline while either AI team's plan is not locked; or the newest refresh slot has passed and data.js is older than it.
- live.yml: a match is in play and live-data.js is over 25 minutes old.
Nothing is started while the same workflow is queued or running: a second pending run would replace the first.

    python timer_check.py           what is due
    python timer_check.py --next    timer.yml if this run may start the next one (see keep_going)
    python timer_check.py --start   timer.yml if no timer run is waiting or running"""
from __future__ import annotations
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

import data_age

LOCK_HOURS = 12                     # ai_team.LOCK_HOURS
LIVE_STALE_MIN = 25
LOCK_RETRY_MIN = 25                 # after a started refresh that did not lock the plan
SLOT_RETRY_MIN = 55                 # after a started refresh that left no fresh data: a broken refresh is not hammered
SLOTS = [(None, 8), (None, 20), (5, 16), (5, 22), (6, 22)]          # (weekday or None = daily, hour UTC): the crons of refresh.yml
MIN_WAIT_MIN = 10                   # a timer run younger than this did not wait: the environment has no wait timer
FPL = "https://fantasy.premierleague.com/api/"


def _time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def last_slot(now):
    """The newest refresh slot at or before `now`."""
    days = [(now - timedelta(days=d)).replace(hour=0, minute=0, second=0, microsecond=0) for d in range(2)]
    return max(t for day in days for wd, h in SLOTS if wd in (None, day.weekday()) for t in [day + timedelta(hours=h)] if t <= now)


def busy(runs):
    return any(r.get("status") != "completed" for r in runs)


def since_started(runs, now):
    """Minutes since the last refresh somebody started. Cron runs do not count: most of them stop at their gate without refreshing."""
    ages = [(now - _time(r["created_at"])).total_seconds() / 60 for r in runs if r.get("event") != "schedule"]
    return min(ages, default=1e9)


def due(now, events, fixtures, plans, data_min, live_min, refresh_runs, live_runs):
    """[(workflow, reason)]. `events` / `fixtures` are None when FPL did not answer; `plans` = both AI teams' plans."""
    out = []
    if not busy(refresh_runs):
        started = since_started(refresh_runs, now)
        nxt = next((e for e in sorted(events or [], key=lambda e: e["deadline_time"]) if _time(e["deadline_time"]) > now), None)
        open_plan = nxt and _time(nxt["deadline_time"]) - timedelta(hours=LOCK_HOURS) <= now and not all(p.get("gw") == nxt["id"] and p.get("locked") for p in plans)
        slot = last_slot(now)
        if open_plan and started >= LOCK_RETRY_MIN:
            out.append(("refresh.yml", f"GW{nxt['id']} AI plan is not locked"))
        elif now - timedelta(minutes=data_min) < slot and started >= SLOT_RETRY_MIN:
            out.append(("refresh.yml", f"data is older than the {slot:%H:%M} UTC refresh"))
    in_play = any(f.get("started") and not (f.get("finished") or f.get("finished_provisional")) for f in fixtures or [])
    if in_play and live_min > LIVE_STALE_MIN and not busy(live_runs):
        out.append(("live.yml", f"matches are on and the live snapshot is {live_min} min old"))
    return out


def keep_going(run_id, runs, now):
    """(True / False, reason): may this timer run start the next one? Not if it never waited (the chain would spin), nor if a newer run is already
    waiting (two chains become one)."""
    me = next((r for r in runs if r["id"] == run_id), None)
    if me is None:
        return False, "this run is not in the list"
    waited = (now - _time(me["created_at"])).total_seconds() / 60
    if waited < MIN_WAIT_MIN:
        return False, f"this run waited only {waited:.0f} min: set a 15 minute wait timer on the timer-wait environment"
    if any(r["id"] > run_id and r["status"] != "completed" for r in runs):
        return False, "a newer timer run is already there"
    return True, f"waited {waited:.0f} min"


def _json(url, token=None):
    head = {"User-Agent": "Mozilla/5.0"} | ({"Authorization": f"Bearer {token}"} if token else {})
    with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=30) as r:
        return json.load(r)


def _fpl(path):
    for _ in range(2):
        try:
            return _json(FPL + path)
        except (OSError, ValueError) as ex:
            print(f"FPL {path}: {ex}", file=sys.stderr)
    return None


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _plan(text):
    try:
        return (json.loads(text[text.index("{"): text.rindex("}") + 1]).get("ai_team") or {}).get("plan") or {}
    except ValueError:
        return {}


def main():
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ.get("GH_TOKEN")
    runs = lambda wf: _json(f"https://api.github.com/repos/{repo}/actions/workflows/{wf}/runs?per_page=30", token)["workflow_runs"]
    now = datetime.now(timezone.utc)
    if "--start" in sys.argv:
        if not busy(runs("timer.yml")):
            print("timer.yml")
        return
    if "--next" in sys.argv:
        ok, why = keep_going(int(os.environ["GITHUB_RUN_ID"]), runs("timer.yml"), now)
        print(why if ok else f"::warning::timer stops here: {why}", file=sys.stderr)
        if ok:
            print("timer.yml")
        return
    data = _read("data.js")
    boot = _fpl("bootstrap-static/") or {}
    found = due(now, boot.get("events"), _fpl("fixtures/"), [_plan(data), _plan(_read("bacalhau-data.js"))],
                data_age.age_minutes(data), data_age.age_minutes(_read("live-data.js")), runs("refresh.yml"), runs("live.yml"))
    for wf, why in found:
        print(f"{wf}: {why}", file=sys.stderr)
        print(wf)
    if not found:
        print("nothing due", file=sys.stderr)


if __name__ == "__main__":
    main()
