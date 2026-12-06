"""You vs the AI team before the deadline (Plan tab, "YOU VS AI" accordion -> data["vs_ai"]).

Built after the review of GW7-14 (you won on captaincy and earlier form buys, the AI on a steady defensive core it holds and you
do not, and both sides' lineups were decided on gaps of a few tenths of a point). For the next open gameweek it lists:

* captain: the model's captain for your squad against the AI's, with the expected-points gap labelled clear / lean / coin flip;
* ai_only / you_only: players one side holds and the other does not;
* close_calls: bench decisions in your model lineup that are within CLOSE_CALL expected points (a coin flip, your call);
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
    r = {"id": v["id"], "name": v["name"], "club": v["club"], "pos": v["pos"], "xp": round(v["xp"], 2), "fixture": v.get("fixture")}
    r.update(extra or {})
    return r


def _legal(xi_ids, vals):
    c = {p: 0 for p in ai_team.XI_MIN}
    for i in xi_ids:
        c[vals[i]["pos"]] += 1
    return all(ai_team.XI_MIN[p] <= c[p] <= ai_team.XI_MAX[p] for p in c)


def close_calls(xi, bench, vals, limit=CLOSE_CALL):
    """Bench players who could legally replace a starter and are within `limit` expected points of him (the weakest such starter)."""
    out = []
    for b in bench:
        swaps = [s for s in xi if (vals[s]["pos"] == "GKP") == (vals[b]["pos"] == "GKP")
                 and _legal([i for i in xi if i != s] + [b], vals)]
        if not swaps:
            continue
        s = min(swaps, key=lambda i: vals[i]["xp"])
        gap = vals[s]["xp"] - vals[b]["xp"]
        if gap < limit:
            out.append({"start": _row(vals[s]), "bench": _row(vals[b]), "gap": round(gap, 2)})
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
    before = ai_team.adjust_xp(v["pos"], (v.get("xp_raw", v["xp"])) / prod)
    return {"before": round(before, 2), "after": round(v["xp"], 2), "mult": round(prod, 3),
            "factors": [{"label": a.get("label"), "factor": a.get("factor"), "why": a.get("why")} for a in fs]}


def build(vals, my_ids, ai_plan, gw):
    """-> data["vs_ai"] for gameweek `gw`. `vals` = ai_team.player_values for that gameweek; `my_ids` = your 15 (last locked squad);
    `ai_plan` = data["ai_team"]["plan"] (ignored when it is for another gameweek)."""
    my_ids = [i for i in (my_ids or []) if i in vals]
    if len(my_ids) != 15:
        return None
    xi, bench = ai_team.pick_xi(my_ids, vals, "xp")
    ranked = sorted(xi, key=lambda i: -vals[i]["xp"])
    you_c = ranked[0]
    out = {"gw": gw, "you": {"captain": _row(vals[you_c]), "vice": _row(vals[ranked[1]])},
           "close_calls": close_calls(xi, bench, vals)}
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
