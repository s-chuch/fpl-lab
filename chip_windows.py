"""Second-half chip windows: where blank / double gameweeks fall, per chip still held.

ADVISORY ONLY. Pure functions, no network. refresh.py stores the result as data["chip_windows"] and the
Chips areas of both dashboards (Plan > Chips, Strategy > Chips & Hits) render it. Nothing reads this key
to make a decision: the weekly transfer plan (planner.py), the AI team's chip choice (ai_chips.py) and
the Plan tab's chip hints do not use it (tests/test_chip_windows.py checks that).

Input is the swing table (data["swing"]: per club per gameweek the fixtures, so a blank is no fixture
and a double is two or more; "own" = how many players of the current squad sit at that club) and the
chip status from data["strategy"]["chips"] (each chip's two half-season windows and whether it is used).
The swing covers only the next few gameweeks, so a window can only be judged up to that horizon.

Per chip (the first window that is still open or yet to open and not used):
  Free Hit      most of the squad blanking (own blank players), a double elsewhere breaks ties
  Bench Boost   most of the squad doubling (own double players)
  Triple Captain  doubles at as many of the squad's clubs as possible (captain choices)
  Wildcard      the gameweek BEFORE a blank / double, so the squad is rebuilt for it
Candidates are ranked by that count (earlier gameweek wins a tie); a gameweek with a count of 0 is not listed.
"""
from __future__ import annotations

TOP_N = 3
CHIP_ORDER = ["freehit", "bboost", "3xc", "wildcard"]
LABEL = {"freehit": "Free Hit", "bboost": "Bench Boost", "3xc": "Triple Captain", "wildcard": "Wildcard"}


def gw_facts(swing):
    """One row per gameweek in the swing: clubs that blank / double and how many squad players sit there."""
    rows = []
    for i, gw in enumerate((swing or {}).get("gws") or []):
        blank, double = [], []
        own_blank = own_double = 0
        own_blank_p, own_double_p = [], []
        own_double_clubs = 0
        for c in (swing.get("clubs") or []):
            cells = c.get("cells") or []
            cell = next((x for x in cells if x.get("gw") == gw), None)
            if cell is None and i < len(cells):
                cell = cells[i]
            if not cell:
                continue
            fx = cell.get("fixtures") or []
            own = int(c.get("own") or 0)
            players = list(c.get("players") or [])
            if not fx:
                blank.append(c.get("club"))
                own_blank += own
                own_blank_p += players
            elif len(fx) > 1:
                double.append(c.get("club"))
                own_double += own
                own_double_p += players
                own_double_clubs += 1 if own else 0
        rows.append({"gw": gw, "blank_clubs": sorted(blank), "double_clubs": sorted(double),
                     "own_blank": own_blank, "own_double": own_double, "own_double_clubs": own_double_clubs,
                     "own_blank_players": sorted(own_blank_p), "own_double_players": sorted(own_double_p)})
    return rows


def held_window(chip):
    """The first window of a chip that is still to play: not used, and open or upcoming (an expired one is gone)."""
    for w in sorted(chip.get("windows") or [], key=lambda w: w.get("start") or 0):
        if not w.get("used_gw") and w.get("status") in ("open", "upcoming"):
            return w
    return None


def _score(name, f, nxt):
    """(score, reason) for one gameweek's facts; score 0 = nothing worth listing."""
    ob, od, nb, nd = f["own_blank"], f["own_double"], len(f["blank_clubs"]), len(f["double_clubs"])
    if name == "freehit":
        s = ob + (0.25 * nd if ob else 0)
        return (s if ob else 0), f"{ob} of the squad blank" + (f", {nd} club{'s' if nd != 1 else ''} double" if nd else "")
    if name == "bboost":
        return od, f"{od} of the squad play twice"
    if name == "3xc":
        n = f["own_double_clubs"]
        return n, f"{n} squad club{'s' if n != 1 else ''} play twice"
    return 0, ""


def build_chip_windows(strategy_chips, swing, next_gw=None, top_n=TOP_N):
    """The advisory card. Returns {} when there is no swing; never raises on missing pieces."""
    facts = gw_facts(swing)
    if not facts:
        return {}
    nxt = next_gw if next_gw is not None else facts[0]["gw"]
    by_gw = {f["gw"]: f for f in facts}
    out_chips = []
    for chip in sorted(strategy_chips or [], key=lambda c: CHIP_ORDER.index(c.get("chip")) if c.get("chip") in CHIP_ORDER else 9):
        name = chip.get("chip")
        w = held_window(chip)
        if not w or name not in LABEL:
            continue
        lo, hi = max(w.get("start") or 0, nxt), w.get("stop") or 99
        cands = []
        if name == "wildcard":
            for f in facts:
                if not (lo <= f["gw"] <= hi) and not (lo <= f["gw"] - 1 <= hi):
                    continue
                aff = f["own_blank"] + f["own_double"]
                if not aff:
                    continue
                play = f["gw"] - 1 if f["gw"] - 1 >= lo else f["gw"]
                n = len(f["blank_clubs"]) + len(f["double_clubs"])
                cands.append({"gw": f["gw"], "play_gw": play, "score": aff + 0.1 * n,
                              "reason": f"{f['own_blank']} blank, {f['own_double']} double in the squad",
                              "target_gw": f["gw"]})
        else:
            for f in facts:
                if not (lo <= f["gw"] <= hi):
                    continue
                s, why = _score(name, f, nxt)
                if s > 0:
                    cands.append({"gw": f["gw"], "score": s, "reason": why})
        cands.sort(key=lambda c: (-c["score"], c["gw"]))
        rows = []
        for c in cands[:top_n]:
            f = by_gw[c["target_gw"] if "target_gw" in c else c["gw"]]
            row = {"gw": c["gw"], "reason": c["reason"], "score": round(c["score"], 2),
                   "blank_clubs": f["blank_clubs"], "double_clubs": f["double_clubs"],
                   "own_blank": f["own_blank"], "own_double": f["own_double"],
                   "own_blank_players": f["own_blank_players"], "own_double_players": f["own_double_players"]}
            if "play_gw" in c:
                row["play_gw"] = c["play_gw"]
            rows.append(row)
        out_chips.append({"chip": name, "label": LABEL[name],
                          "window": {"start": w.get("start"), "stop": w.get("stop"), "status": w.get("status"),
                                     "number": w.get("number")},
                          "seen_to": min(hi, facts[-1]["gw"]), "candidates": rows})
    return {
        "advisory": True,
        "from_gw": facts[0]["gw"], "to_gw": facts[-1]["gw"],
        "gws": [{"gw": f["gw"], "blanks": len(f["blank_clubs"]), "doubles": len(f["double_clubs"]),
                 "own_blank": f["own_blank"], "own_double": f["own_double"]} for f in facts],
        "chips": out_chips,
    }
