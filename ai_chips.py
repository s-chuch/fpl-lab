"""Chip decisions for the AI team: when to play Triple Captain, Bench Boost, Free Hit and the Wildcard.

Every refresh (until the plan locks) each chip the AI still holds is scored for this gameweek and for the next few
(inside the current half: chips reset at GW20), using the same expected points as everything else:

  Triple Captain  extra points = the captain's expected points (a third multiple)
  Bench Boost     extra points = the four bench players' expected points
  Free Hit        best 15-player squad for this one gameweek (within the money) minus the current XI's expected points;
                  the squad reverts afterwards
  Wildcard        best 15 for the next six gameweeks minus the current squad over the same six, minus what normal transfers
                  would add anyway (WC_BASELINE)

A chip is played now when its gain reaches a minimum worth spending it on AND is not clearly beaten by a later gameweek in
the window (NEAR_BEST); the bar drops in the final LATE_GWS gameweeks of the half. Only one chip per gameweek: the one furthest above its
minimum. Chips expire at the end of the half, so once as many are held as gameweeks remain each is given its own gameweek (`assign`, the split
with the most expected points) and the one due now is played whatever its minimum: use it or lose it. Pure functions, no I/O."""
from __future__ import annotations
from itertools import permutations

import ai_team as T

MIN_GAIN = {"3xc": 9.0, "bboost": 17.0, "freehit": 15.0, "wildcard": 20.0}   # a normal week gives ~6 (captain) / ~12 (bench): these need a double gameweek or a blank
NEAR_BEST = 0.92            # play now if today's gain is at least this share of the best gain later in the window
LATE_GWS = 4                # in the last N gameweeks of a half the minimum is relaxed...
LATE_FACTOR = 0.6           # ...to this share
HORIZON = 6                 # how far ahead chips are scored (a chip is only ever placed inside its half; a Wildcard squad is scored past the end of it)
WC_BASELINE = 8.0           # points normal transfers would add over a full HORIZON without a wildcard (scaled down for a shorter one)
WC_WEIGHTS = (1.0, 1.0, 1.0, 0.9, 0.8, 0.7)
LAST_GW = 38
NAMES = {"3xc": "Triple Captain", "bboost": "Bench Boost", "freehit": "Free Hit", "wildcard": "Wildcard"}


def window_end(gw):
    return T.HALF_SPLIT - 1 if gw < T.HALF_SPLIT else LAST_GW


def available(chips_used, gw):
    """Chips not yet played in this gameweek's half (the first-half plays stop counting from GW20). FPL does not allow a Free Hit in two
    gameweeks running, so one played last week (GW19, then GW20's new one) is left out."""
    second = gw >= T.HALF_SPLIT
    used = chips_used or {}
    held = [c for c in ("wildcard", "freehit", "bboost", "3xc") if not used.get(c + "_h2" if second else c)]
    if gw - 1 in (used.get("freehit"), used.get("freehit_h2")):
        held = [c for c in held if c != "freehit"]
    return held


def used_key(chip, gw):
    return chip + "_h2" if gw >= T.HALF_SPLIT else chip


def xi_total(ids, vals):
    """Expected points of the best XI for one gameweek, captain doubled."""
    xi, _ = T.pick_xi(list(ids), vals, "xp")
    xs = [vals[i]["xp"] for i in xi]
    return sum(xs) + (vals[T.captain_order(xi, vals)[0]]["xp"] if xs else 0.0)


def tc_gain(ids, vals):
    xi, _ = T.pick_xi(list(ids), vals, "xp")
    return vals[T.captain_order(xi, vals)[0]]["xp"] if xi else 0.0


def bb_gain(ids, vals):
    _, bench = T.pick_xi(list(ids), vals, "xp")
    return sum(vals[i]["xp"] for i in bench)


def _as(vals, key_fn):
    return {i: {**v, "value": key_fn(i, v)} for i, v in vals.items()}


def fh_squad(ids, vals, budget):
    """(gain, squad): the best 15 for this gameweek alone against the current squad."""
    sq = T.build_squad(_as(vals, lambda i, v: v["xp"]), budget)
    return xi_total(sq, vals) - xi_total(ids, vals), sq


def horizon_total(ids, vals_list, weights=WC_WEIGHTS):
    return sum(w * xi_total(ids, v) for w, v in zip(weights, vals_list))


def wc_squad(ids, vals_list, budget, weights=WC_WEIGHTS):
    """(gain, squad): best 15 over the horizon against the current squad, less WC_BASELINE (its share for a shorter horizon)."""
    w = weights[:len(vals_list)]
    comb = {i: {**v, "value": sum(wi * vl[i]["xp"] for wi, vl in zip(w, vals_list) if i in vl)} for i, v in vals_list[0].items()}
    sq = T.build_squad(comb, budget)
    return horizon_total(sq, vals_list, w) - horizon_total(ids, vals_list, w) - WC_BASELINE * len(w) / len(weights), sq


def gws_needed(avail, gw):
    """Gameweeks decide() needs values for: HORIZON from now (past the half's end only for a Wildcard, whose squad stays), plus the later start
    weeks of a Wildcard that shares the end of the half with other chips."""
    end = window_end(gw)
    if "wildcard" not in avail:
        return list(range(gw, min(end, gw + HORIZON - 1) + 1))
    extra = end - gw if (len(avail) > 1 and end - gw < LATE_GWS) else 0
    return list(range(gw, min(LAST_GW, gw + HORIZON - 1 + extra) + 1))


def assign(gains, weeks):
    """Best split of the chips over the next `weeks` gameweeks, one chip a gameweek: {chip: week index}, maximising total gain (a negative gain counts as
    0). `gains` = {chip: [gain in week 0, 1, ...]}; with more chips than weeks the least valuable are left out."""
    chips = list(gains)
    g = lambda c, k: max(0.0, gains[c][k]) if k < len(gains[c]) else 0.0
    best, pick = -1.0, {}
    if len(chips) <= weeks:
        options = (list(zip(chips, p)) for p in permutations(range(weeks), len(chips)))
    else:
        options = (list(zip(p, range(weeks))) for p in permutations(chips, weeks))
    for o in options:
        tot = sum(g(c, k) for c, k in o)
        if tot > best + 1e-9:
            best, pick = tot, dict(o)
    return pick


def moves_between(old, new, vals, buys):
    """Pair up who leaves and who arrives, position by position, for display and for the carried squad."""
    out, moves = [i for i in old if i not in new], []
    inn = [i for i in new if i not in old]
    for pos in ("GKP", "DEF", "MID", "FWD"):
        o = sorted([i for i in out if vals[i]["pos"] == pos], key=lambda i: vals[i]["xp"])
        n = sorted([i for i in inn if vals[i]["pos"] == pos], key=lambda i: vals[i]["xp"])
        for a, b in zip(o, n):
            sell = T.sell_price(buys.get(a, vals[a]["cost"]), vals[a]["cost"])
            moves.append({"out": a, "in": b, "gain": round(vals[b]["xp"] - vals[a]["xp"], 2), "hit": False, "sell": sell,
                          "bought_at": buys.get(a, vals[a]["cost"]), "cost_in": vals[b]["cost"], "adj": 0.0, "reasons_in": [], "reasons_out": []})
    return moves


def decide(squad, buys, bank, gw, chips_used, vals_by_gw):
    """vals_by_gw: [player_values for gw, gw+1, ...] (see gws_needed; only the ones inside the half can take a chip). Returns
    {"chip": name|None, "reason": str, "watch": {chip: {...}}, "squad": [...]|None}."""
    avail = available(chips_used, gw)
    end = window_end(gw)
    left = end - gw                                   # gameweeks left in the half after this one
    vals0 = vals_by_gw[0]
    money = round(sum(T.sell_price(buys.get(i, vals0[i]["cost"]), vals0[i]["cost"]) for i in squad) + bank, 1)
    late = left < LATE_GWS
    in_half = vals_by_gw[:min(left + 1, HORIZON)]     # gameweeks a chip can still be played in
    all_gains = {}
    watch, picks = {}, {}
    squads = {}
    for c in avail:
        minimum = MIN_GAIN[c] * (LATE_FACTOR if late else 1.0)
        if c in ("3xc", "bboost"):
            fn = tc_gain if c == "3xc" else bb_gain
            gains = [fn(squad, v) for v in in_half]
        elif c == "freehit":
            gains, sqs = [], []
            for v in in_half:
                g, sq = fh_squad(squad, v, money)
                gains.append(g); sqs.append(sq)
            squads[c] = sqs[0]
        else:       # wildcard: only the gain from now is scored, except when it has to share the last gameweeks of the half with another chip
            starts = range(len(in_half)) if late and len(avail) > 1 else (0,)
            res = [wc_squad(squad, vals_by_gw[k:k + HORIZON], money) for k in starts]
            gains = [g for g, _ in res]; squads[c] = res[0][1]
        all_gains[c] = gains
        now = gains[0]
        later = gains[1:]
        best_later = max(later) if later else None
        best_gw = (gw + 1 + later.index(best_later)) if later else None
        forced = left == 0
        good = now >= minimum and (best_later is None or now >= NEAR_BEST * best_later)
        watch[c] = {"now": round(now, 1), "min": round(minimum, 1), "best_later": None if best_later is None else round(best_later, 1),
                    "best_gw": best_gw, "play": bool(good or (forced and now > 0))}
        if watch[c]["play"]:
            picks[c] = now / minimum if minimum else 1.0
    chip = max(picks, key=picks.get) if picks else None
    forced = ""
    useful = {c: g for c, g in all_gains.items() if max(g) > 0}
    if late and useful:
        slots = min(left + 1, len(in_half))
        plan = assign(useful, slots)
        for c, k in plan.items():
            watch[c]["plan_gw"] = gw + k
        if len(useful) >= slots:                      # no spare gameweek: play the one whose turn it is, or a chip expires unused
            chip = next((c for c, k in plan.items() if k == 0 and useful[c][0] > 0), None)
            if chip:
                watch[chip]["play"] = True
                forced = (" - last gameweek before the chips reset, use it or lose it" if left == 0
                          else f" - {len(useful)} chips for the last {slots} gameweeks before they reset, so each gets its own")
        elif len(picks) > 1:                          # several are good now: keep the split of the rest in mind
            def rest(c):                              # what the other chips would still make in the gameweeks after this one
                others = {o: g[1:] for o, g in useful.items() if o != c}
                return sum(max(0.0, others[o][k]) for o, k in assign(others, slots - 1).items() if k < len(others[o]))
            chip = max((c for c in picks if c in useful), key=lambda c: useful[c][0] + rest(c), default=chip)
    reason = ""
    if chip:
        w = watch[chip]
        reason = (f"{NAMES[chip]}: +{w['now']} expected points this gameweek"
                  + (f", the best of the window (next best +{w['best_later']} in GW{w['best_gw']})" if w["best_later"] is not None and w["now"] >= w["best_later"]
                     else f" (GW{w['best_gw']} looks similar: +{w['best_later']})" if w["best_later"] is not None else "")
                  + forced)
    return {"chip": chip, "reason": reason, "watch": watch, "squad": squads.get(chip) if chip in ("freehit", "wildcard") else None, "money": money}
