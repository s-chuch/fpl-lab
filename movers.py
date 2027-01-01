"""Early movers (Plan tab accordion -> data["movers"]): who the crowd is buying and selling since the last deadline, and who the model is
warming to, before either shows up as a recommendation.

Evidence (calibrate_upside.py, docs/upside_backtest.json, two seasons of vaastav history, players the model rates 3+ xP):
* net buys of 15%+ of a player's owners in a gameweek: he then scored 0.5-0.8 points more than the model said that gameweek
  (about 2-3 standard errors), nothing clear over the next four; net sales of 5%+ of owners: 0.6-1.1 points less. Part of that is
  team news the crowd reacts to (the history has no injury flags, the live model does), so it is shown, not added to the model;
  `crowd` is logged in player_log.json so learn.py can test it on this season's own results.
* a rise in the model's own expected points over two gameweeks did NOT go on to beat the model (residual ~0 or below), so
  "model warming to" is where the AI is likely to look next, not a hidden edge.

Imports only ai_team (no refresh.py), like the other builders.
"""
from __future__ import annotations

CROWD_STRONG = 0.15    # net buys of this share of owners: scored above the model that week in both seasons
CROWD_BUY = 0.05       # listed as "being bought"
CROWD_SELL = -0.05     # your player sold by this share of owners: scored below the model in both seasons
RISE = 0.8             # model xP up this much since two gameweeks ago
MIN_XP = 3.0           # only players the model rates as relevant
LIMIT = 8


def crowd_share(el, total_players):
    """Net transfers since the last deadline as a share of the player's owners (owners floored at 1000 so a tiny base cannot explode)."""
    owners = float(el.get("selected_by_percent") or 0) / 100.0 * float(total_players or 0)
    net = float(el.get("transfers_in_event") or 0) - float(el.get("transfers_out_event") or 0)
    return net / max(1000.0, owners)


def _row(v, el, total, extra=None):
    r = {"id": v["id"], "name": v["name"], "club": v["club"], "pos": v["pos"], "cost": v["cost"], "xp": round(v["xp"], 2),
         "fixture": v.get("fixture"), "owned": v.get("owned"), "crowd": round(crowd_share(el, total), 3),
         "net": int(float(el.get("transfers_in_event") or 0) - float(el.get("transfers_out_event") or 0)), "haul": v.get("haul")}
    r.update(extra or {})
    return r


def build(boot, vals, my_ids, ai_ids, gw, xp_before=None, gw_before=None):
    """-> {gw, buying, selling_mine, rising}. `vals` = ai_team.player_values for gameweek `gw`; `xp_before` = {id: xp} the model saved for
    gameweek `gw_before` (player_log.json, before the learned correction, so it is compared with `xp_raw`), or None."""
    total = boot.get("total_players") or 0
    els = {e["id"]: e for e in boot["elements"]}
    mine, ai = set(my_ids or []), set(ai_ids or [])
    rank = {}
    for pos in ("GKP", "DEF", "MID", "FWD"):
        for n, i in enumerate(sorted((i for i, v in vals.items() if v["pos"] == pos), key=lambda i: -vals[i]["xp"]), 1):
            rank[i] = n
    tag = lambda i: {"rank": rank.get(i), "ai": i in ai, "mine": i in mine}
    buying, selling, rising = [], [], []
    for i, v in vals.items():
        el = els.get(i)
        if not el:
            continue
        c = crowd_share(el, total)
        if i not in mine and v["xp"] >= MIN_XP and c >= CROWD_BUY:
            buying.append(_row(v, el, total, {**tag(i), "strong": c >= CROWD_STRONG}))
        if i in mine and c <= CROWD_SELL:
            selling.append(_row(v, el, total, tag(i)))
        rise = v.get("xp_raw", v["xp"]) - xp_before[i] if xp_before and i in xp_before else 0
        if rise >= RISE and i not in mine and v["xp"] >= MIN_XP:
            rising.append(_row(v, el, total, {**tag(i), "before": round(v["xp"] - rise, 2), "rise": round(rise, 2)}))
    return {"gw": gw, "gw_before": gw_before if xp_before else None, "total_players": total,
            "buying": sorted(buying, key=lambda r: -r["crowd"])[:LIMIT],
            "selling_mine": sorted(selling, key=lambda r: r["crowd"]),
            "rising": sorted(rising, key=lambda r: -r["rise"])[:LIMIT]}
