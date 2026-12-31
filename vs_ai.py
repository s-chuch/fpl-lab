"""You vs the AI team before the deadline (Plan tab, "YOU VS AI" accordion -> data["vs_ai"]).

Built after the review of GW7-14 (you won on captaincy and earlier form buys, the AI on a steady defensive core it holds and you
do not, and both sides' lineups were decided on gaps of a few tenths of a point). For the next open gameweek it lists:

* captain: the model's captain for your squad against the AI's, with the expected-points gap labelled clear / lean / coin flip;
* ai_only / you_only: players one side holds and the other does not;
* close_calls: bench decisions in your model lineup that are within CLOSE_CALL expected points (a coin flip, your call);
* captains: your top five armband options with xP and the chance of a 10+ point haul;
* cuts: players whose expected points were cut by the rest / minutes / rotation multipliers, with each factor, so a cut you
  disagree with can be overruled.

Imports only ai_team (no refresh.py), like the other builders.
"""
from __future__ import annotations

import ai_team

CLOSE_CALL = 0.3      # bench vs starter within this many expected points = coin flip
CAPTAIN_COIN = 0.5    # captain gap under this = coin flip
CAPTAIN_CLEAR = 1.0   # captain gap at or above this = clear call
CUT_SHOW = 0.97       # list a player whose multipliers took more than 3% off


def call_of(gap):
    gap = abs(gap)
    return "clear" if gap >= CAPTAIN_CLEAR else "lean" if gap >= CAPTAIN_COIN else "coin flip"


def _row(v, extra=None):
    r = {"id": v["id"], "name": v["name"], "club": v["club"], "pos": v["pos"], "xp": round(v["xp"], 2), "fixture": v.get("fixture"), "haul": v.get("haul")}
    r.update(extra or {})
    return r


def _legal(xi_ids, vals):
    c = {p: 0 for p in ai_team.XI_MIN}
    for i in xi_ids:
        c[vals[i]["pos"]] += 1
    return all(ai_team.XI_MIN[p] <= c[p] <= ai_team.XI_MAX[p] for p in c)


START_EDGE = 0.15     # a bench player this much likelier to start than the starter is flagged (information only: the AI does not swap,
                      # a replay of GW8-14 found 1-3 such swaps, +8 and -7, i.e. no evidence either way)


def close_calls(xi, bench, vals, limit=CLOSE_CALL, starts=None):
    """Bench players who could legally replace a starter and are within `limit` expected points of him (the weakest such starter).
    With `starts` ({id: chance of starting}) each row carries both chances and `likelier` = the one clearly likelier to start."""
    out = []
    for b in bench:
        swaps = [s for s in xi if (vals[s]["pos"] == "GKP") == (vals[b]["pos"] == "GKP")
                 and _legal([i for i in xi if i != s] + [b], vals)]
        if not swaps:
            continue
        s = min(swaps, key=lambda i: vals[i]["xp"])
        gap = vals[s]["xp"] - vals[b]["xp"]
        if gap < limit:
            row = {"start": _row(vals[s]), "bench": _row(vals[b]), "gap": round(gap, 2)}
            if starts and s in starts and b in starts:
                row["start"]["p_start"], row["bench"]["p_start"] = round(starts[s], 2), round(starts[b], 2)
                d = starts[b] - starts[s]
                row["likelier"] = "bench" if d >= START_EDGE else "start" if d <= -START_EDGE else None
            out.append(row)
    return sorted(out, key=lambda r: r["gap"])


def cut_of(v):
    """{before, after, factors} when the multipliers took more than CUT_SHOW off, else None. `before` runs the uncut figure through the
    same learned correction (ai_team.adjust_xp) as `after`, so the two are comparable."""
    fs = v.get("adj_factors") or []
    prod = 1.0
    for a in fs:
        prod *= a.get("factor") or 1.0
    if not fs or prod >= CUT_SHOW or prod <= 0:
        return None
    before = ai_team.adjust_xp(v["pos"], (v.get("xp_raw", v["xp"])) / prod, v.get("avail"))
    return {"before": round(before, 2), "after": round(v["xp"], 2), "mult": round(prod, 3),
            "factors": [{"label": a.get("label"), "factor": a.get("factor"), "why": a.get("why")} for a in fs]}


def build(vals, my_ids, ai_plan, gw, starts=None):
    """-> data["vs_ai"] for gameweek `gw`. `vals` = ai_team.player_values for that gameweek; `my_ids` = your 15 (last locked squad);
    `ai_plan` = data["ai_team"]["plan"] (ignored when it is for another gameweek)."""
    my_ids = [i for i in (my_ids or []) if i in vals]
    if len(my_ids) != 15:
        return None
    xi, bench = ai_team.pick_xi(my_ids, vals, "xp")
    ranked = ai_team.captain_order(xi, vals)
    you_c = ranked[0]
    out = {"gw": gw, "you": {"captain": _row(vals[you_c]), "vice": _row(vals[ranked[1]])},
           "close_calls": close_calls(xi, bench, vals, starts=starts),
           # captain options with the chance of a 10+ point haul (ai_team.haul_chance): shown, not used to pick: a backtest of
           # "xP + k x haul chance" captains changed mean captain points by under 0.07 and the haul rate by under 0.4% (calibrate_upside.py)
           "captains": [_row(vals[i]) for i in ranked[:5]]}
    ai = ai_plan if (ai_plan and ai_plan.get("gw") == gw and ai_plan.get("squad")) else None
    ai_ids = [p["id"] for p in ai["squad"]] if ai else []
    if ai:
        ai_c = ai.get("captain")
        ai_xi = set(ai.get("xi") or [])
        ac = vals.get(ai_c)
        out["ai"] = {"captain": _row(ac) if ac else None, "locked": bool(ai.get("locked")), "lock_at": ai.get("lock_at")}
        if ac:
            gap = vals[you_c]["xp"] - ac["xp"]
            out["captain"] = {"same": you_c == ai_c, "gap": round(gap, 2), "call": "same pick" if you_c == ai_c else call_of(gap)}
        mine = set(my_ids)
        buys = {t.get("in_id") for t in (ai.get("transfers") or [])}
        out["ai_only"] = sorted([_row(vals[i], {"ai_xi": i in ai_xi, "ai_buy": i in buys}) for i in ai_ids if i not in mine and i in vals], key=lambda r: -r["xp"])
        out["you_only"] = sorted([_row(vals[i], {"you_xi": i in xi}) for i in my_ids if i not in set(ai_ids)], key=lambda r: -r["xp"])
    cuts = []
    for i in dict.fromkeys(my_ids + ([ai.get("captain")] if ai else [])):
        if i in vals:
            c = cut_of(vals[i])
            if c:
                cuts.append({**_row(vals[i]), **c, "mine": i in set(my_ids)})
    out["cuts"] = sorted(cuts, key=lambda r: r["mult"])
    return out


SPLIT_VERSION = 1


def split(picks, plan, result, live, names=None):
    """Why a settled gameweek's score differed between you and the AI team, in points (positive = you gained):
    captain (the armband's extra multiple), squad (players only one side owned, counted when started), lineup (players both
    owned but only one side started) and hits. `picks` = FPL's entry/{id}/event/{gw}/picks payload (multipliers after auto-subs),
    `plan` = the AI's locked plan for that gameweek, `result` = its score_plan result, `live` = {id: {"points": ...}}.
    `other` is whatever these parts do not explain (0 unless the inputs disagree), so the parts always add up to the gap."""
    pts = lambda i: int(((live or {}).get(i) or {}).get("points") or 0)
    me = {p["element"]: p["multiplier"] for p in picks["picks"]}
    ai = {l["id"]: l.get("mult", 1) for l in result.get("lines") or []}
    ai_squad = {p["id"] for p in plan.get("squad") or []}
    names = {**(names or {}), **{p["id"]: p["name"] for p in plan.get("squad") or []}}
    eh = picks.get("entry_history") or {}
    you_net = int(eh.get("points") or 0) - int(eh.get("event_transfers_cost") or 0)
    parts = {"captain": 0, "squad": 0, "lineup": 0, "hits": int(result.get("hits") or 0) - int(eh.get("event_transfers_cost") or 0)}
    items = []
    for i in set(me) | set(ai):
        p, m1, m2 = pts(i), me.get(i, 0), ai.get(i, 0)
        cap = p * ((m1 - 1 if m1 else 0) - (m2 - 1 if m2 else 0))
        base = p * ((1 if m1 else 0) - (1 if m2 else 0))
        part = "lineup" if (i in me and i in ai_squad) else "squad"
        parts["captain"] += cap
        parts[part] += base
        for k, d in (("captain", cap), (part, base)):
            if d:
                items.append({"id": i, "name": names.get(i), "part": k, "pts": p, "you": m1, "ai": m2, "d": d})
    gap = you_net - int(result.get("points") or 0)
    parts["other"] = gap - sum(parts.values())
    items.sort(key=lambda r: -abs(r["d"]))
    return {"v": SPLIT_VERSION, "you": you_net, "ai": int(result.get("points") or 0), "gap": gap, "parts": parts, "items": items[:8],
            "you_captain": next((p["element"] for p in picks["picks"] if p.get("is_captain")), None), "ai_captain": plan.get("captain")}


def split_totals(splits):
    """Season sums of the settled gameweeks' parts, and how many weeks each side won."""
    tot = {"captain": 0, "squad": 0, "lineup": 0, "hits": 0, "other": 0}
    won = {"you": 0, "ai": 0, "level": 0}
    for s in splits:
        for k in tot:
            tot[k] += s["parts"].get(k, 0)
        won["you" if s["gap"] > 0 else "ai" if s["gap"] < 0 else "level"] += 1
    return {"n": len(splits), "parts": tot, "gap": sum(s["gap"] for s in splits), "won": won}
