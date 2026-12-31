"""Buy/Sell fixture windows and rest-days rotation flags (club level, both dashboards).

Pure functions, no network. refresh.py stores the result as data["fixture_windows"] and
data["rest_days"], and windows.js renders both cards on index.html and bacalhau.html.

Buy/Sell windows use the lab's own fixture ratings from the fixture-swing data (data["swing"]):
each fixture's ease is the mean of its attack and defence difficulty (1 easiest - 5 hardest),
which come from each club's goals for/against this season when FPL's strength ratings are empty.
A gameweek is EASY when that ease is <= EASY_MAX. An easy run is 2+ easy gameweeks in a row.

Rest days are FULL recovery days between matches: (date of this match - date of the previous
match) - 1, using UK dates. Previous match = the club's latest match in ANY competition before
this gameweek's first kickoff: Premier League kickoffs from the FPL API plus the non-league
matches (European ties, EFL Cup, FA Cup) listed in cup_calendar.json. If that file is missing or
unreadable, only Premier League kickoff gaps are used.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

UK = ZoneInfo("Europe/London")
ET = ZoneInfo("America/Toronto")

EASY_MAX = 2.6          # a gameweek at or below this ease counts as easy
WINDOW = 6              # gameweeks shown in the Buy/Sell grid
PREPARE_WITHIN = 2      # an easy run starting within this many GWs = Prepare
HARD_NEAR = 3.3         # mean ease over the next 3 GWs at/above this = Sell (owned) / Avoid
REST_HORIZON = 6        # gameweeks shown in the rest-days grid
CALENDAR = "cup_calendar.json"

LABELS = ["Buy", "Prepare", "Hold", "Sell", "Avoid"]


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 2) if xs else None


def gw_ease(cell):
    """Ease of one swing cell (a gameweek for one club): mean over its fixtures; None for a blank."""
    vals = []
    for f in cell.get("fixtures") or []:
        parts = [v for v in (f.get("att"), f.get("def")) if isinstance(v, (int, float))]
        if parts:
            vals.append(sum(parts) / len(parts))
        elif isinstance(f.get("fdr"), (int, float)):
            vals.append(float(f["fdr"]))
    return round(sum(vals) / len(vals), 2) if vals else None


BLANK_EASE = 4.0        # a gameweek with no match offers nothing, like a very hard one (fixture swing counts it as 0 too)


def gw_rating(cell):
    """What a gameweek is worth on the same 1-5 scale, counting matches as fixture swing does (sum of 4 - difficulty): a blank is BLANK_EASE, a double is
    easier than either match alone, and never rated worse than its better match."""
    vals = []
    for f in cell.get("fixtures") or []:
        e = gw_ease({"fixtures": [f]})
        if e is not None:
            vals.append(e)
    if not vals:
        return None if cell.get("fixtures") else BLANK_EASE
    return round(max(1.0, min(min(vals), 4.0 - sum(4.0 - v for v in vals))), 2)


def easy_runs(eases, easy_max=EASY_MAX):
    """[(start, end)] index ranges of 2+ consecutive easy gameweeks. Blanks break a run."""
    runs, i, n = [], 0, len(eases)
    while i < n:
        if eases[i] is not None and eases[i] <= easy_max:
            j = i
            while j + 1 < n and eases[j + 1] is not None and eases[j + 1] <= easy_max:
                j += 1
            if j > i:
                runs.append((i, j))
            i = j + 1
        else:
            i += 1
    return runs


def classify(eases, own, easy_max=EASY_MAX):
    """Buy / Prepare / Hold / Sell / Avoid for one club, plus a short reason. An easier fixture never makes the label worse."""
    runs = easy_runs(eases, easy_max)
    near = _mean(eases[:3])
    first = eases[0] if eases else None
    if any(a == 0 for a, b in runs):
        end = next(b for a, b in runs if a == 0)
        return "Buy", f"easy run of {end + 1} GWs starts now", runs
    soon = [a for a, b in runs if 1 <= a <= PREPARE_WITHIN]
    if soon:
        a = min(soon)
        b = next(b for s, b in runs if s == a)
        return "Prepare", f"easy run starts in {a} GW{'s' if a > 1 else ''} ({b - a + 1} GWs)", runs
    later = [x for x, _ in runs if x > PREPARE_WITHIN]
    more = f"; easy run from +{min(later)} GWs" if later else ""
    easy_first = first is not None and first <= easy_max
    if near is not None and near >= HARD_NEAR:
        why = ("easy this GW, then hard" if easy_first else "hard next 3 GWs") + (more or "; no easy run ahead")
        return ("Sell" if own else "Avoid"), why, runs
    return "Hold", ("easy this GW, then mixed" if easy_first else "mixed fixtures, no clear window") + more, runs


def build_fixture_windows(swing, window=WINDOW):
    if not swing or not swing.get("clubs") or not swing.get("gws"):
        return {}
    gws = list(swing["gws"])[:window]
    clubs = []
    for c in swing["clubs"]:
        cells = (c.get("cells") or [])[:window]
        shown, eases = [gw_ease(x) for x in cells], [gw_rating(x) for x in cells]      # the figure on the page, and the one the label uses
        own = int(c.get("own") or 0)
        label, why, runs = classify(eases, own)
        out_cells = []
        for i, x in enumerate(cells):
            in_run = any(a <= i <= b for a, b in runs)
            out_cells.append({
                "gw": x.get("gw"),
                "fx": [f"{f.get('opp')} ({f.get('side')})" for f in x.get("fixtures") or []],
                "ease": shown[i],
                "easy": eases[i] is not None and eases[i] <= EASY_MAX,
                "run": in_run,
                "blank": not (x.get("fixtures") or []),
                "double": len(x.get("fixtures") or []) > 1,
            })
        clubs.append({
            "club": c.get("club"), "own": own, "label": label, "why": why,
            "near": _mean(eases[:3]), "window": _mean(eases),
            "runs": [[gws[a], gws[b]] for a, b in runs if a < len(gws)],
            "cells": out_cells,
        })
    order = {l: i for i, l in enumerate(LABELS)}
    clubs.sort(key=lambda c: (order[c["label"]], c["window"] if c["window"] is not None else 9, c["club"]))
    return {"gw": gws[0] if gws else None, "gws": gws, "easy_max": EASY_MAX, "labels": LABELS, "clubs": clubs}


# ---------------------------------------------------------------- rest days

def load_calendar(path=None):
    """Non-league matches from cup_calendar.json -> ({club: [(utc datetime, competition)]}, ok)."""
    path = Path(path) if path else Path(__file__).resolve().parent / CALENDAR
    try:
        doc = json.loads(path.read_text())
        out = {}
        for m in doc.get("matches") or []:
            when = datetime.strptime(m["kickoff_utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            out.setdefault(m["club"], []).append((when, m.get("competition") or "Cup"))
        return out, True
    except Exception:
        return {}, False


def rest_band(days):
    if days is None:
        return None
    if days >= 5:
        return "dark-green"
    if days == 4:
        return "light-green"
    if days == 3:
        return "yellow"
    return "red"


def _parse(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None


def build_rest_days(boot, fixtures, swing=None, start_gw=None, horizon=REST_HORIZON, calendar_path=None):
    """Per club, per upcoming gameweek: full recovery days before the club's first match of that GW."""
    if not fixtures:
        return {}
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    if start_gw is None:
        start_gw = (swing or {}).get("gws", [None])[0]
    if not start_gw:
        return {}
    gws = [g for g in range(start_gw, start_gw + horizon) if any(f.get("event") == g for f in fixtures)]
    cal, cal_ok = load_calendar(calendar_path)
    owned = {c.get("club"): int(c.get("own") or 0) for c in (swing or {}).get("clubs") or []}

    pl = {sn: [] for sn in teams.values()}
    for f in fixtures:
        ko = _parse(f.get("kickoff_time"))
        if ko is None or f.get("event") is None:
            continue
        pl[teams[f["team_h"]]].append((ko, f["event"], "Premier League", teams[f["team_a"]], "H"))
        pl[teams[f["team_a"]]].append((ko, f["event"], "Premier League", teams[f["team_h"]], "A"))

    clubs, flags = [], []
    for sn in sorted(pl):
        every = [(ko, comp) for ko, ev, comp, opp, side in pl[sn]] + list(cal.get(sn, []))
        every.sort(key=lambda m: m[0])
        cells = []
        for g in gws:
            mine = sorted(m for m in pl[sn] if m[1] == g)
            if not mine:
                cells.append({"gw": g, "blank": True, "rest": None, "band": None, "flag": False})
                continue
            ko = mine[0][0]
            prev = [m for m in every if m[0] < ko]
            rest = None
            prev_comp = None
            if prev:
                p_ko, prev_comp = prev[-1]
                rest = max(0, (ko.astimezone(UK).date() - p_ko.astimezone(UK).date()).days - 1)
            between = [comp for t, comp in every if prev and prev[-1][0] < t < ko]
            # turnaround to the next match (any competition), also in full days
            nxt = [m for m in every if m[0] > mine[-1][0]]
            after = max(0, (nxt[0][0].astimezone(UK).date() - mine[-1][0].astimezone(UK).date()).days - 1) if nxt else None
            flag = rest is not None and rest <= 3
            cell = {
                "gw": g, "blank": False, "rest": rest, "band": rest_band(rest), "flag": flag,
                "opp": ", ".join(f"{m[3]} ({m[4]})" for m in mine),
                "kickoff_et": ko.astimezone(ET).strftime("%a %d %b %H:%M ET"),
                "prev": prev_comp, "double": len(mine) > 1, "after": after,
            }
            if between:
                cell["between"] = between
            cells.append(cell)
            if flag:
                flags.append({"club": sn, "gw": g, "rest": rest, "own": owned.get(sn, 0)})
        clubs.append({"club": sn, "own": owned.get(sn, 0), "cells": cells,
                      "min_rest": min([c["rest"] for c in cells if c["rest"] is not None], default=None)})
    clubs.sort(key=lambda c: (c["min_rest"] if c["min_rest"] is not None else 99, c["club"]))
    return {"gw": gws[0] if gws else None, "gws": gws, "clubs": clubs, "flags": flags,
            "calendar": "cup_calendar.json" if cal_ok else "fallback: Premier League kickoffs only",
            "calendar_matches": sum(len(v) for v in cal.values())}
