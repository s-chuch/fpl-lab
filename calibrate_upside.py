"""Three backtests behind step 4 of the You vs AI plan (vaastav history, 2024-25 and 2025-26; same data as calibrate.py).

1. Haul chance (ai_team.haul_chance): is the model's chance of a 10+ point gameweek calibrated, and does a captain rule that adds
   upside (xP + k x haul chance) beat plain "max xP" on mean captain points or on how often the captain hauls? Squads are drawn by
   ownership as in calibrate_captain.py; the captain rule is ai_team.captain_order (defender margin included).
2. Early movers: does a player whose expected points rose over the last two gameweeks, or whom the crowd is buying (net transfers
   as a share of ownership), then score more than the model says? If yes, the model is slow and should take the signal in; if no,
   the signal is only worth showing.
3. Banking: one simulated season per ownership-drawn squad (GW6 on), greedy free transfers on this + 0.35 x next gameweek, no hits,
   transfers bank to 5, played XI and captain by xP, actual points. Compared across free-transfer hurdles (the AI uses 1.5): does
   holding out for bigger moves (banking, then two moves) beat one move a week?

Run: python calibrate_upside.py  (writes docs/upside_backtest.json)
"""
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_team
import calibrate as C
import calibrate_captain as CC
import calibrate_decisions as CD

OUT = Path(__file__).resolve().parent / "docs" / "upside_backtest.json"
EP_W = ai_team.EP_NEXT_WEIGHT
KS = (0.0, 2.0, 4.0, 8.0)
HURDLES = (0.6, 1.0, 1.5, 2.0, 2.5, 3.0)
SIM_SQUADS = 40


def blend(r):
    base = r["xp_recent"] if r["xp_recent"] is not None else r["xp"]
    return (1 - EP_W) * base + EP_W * r["form4"]


def mean_se(v):
    return CC.mean_se(v)


# ---------------------------------------------------------------- 1. haul chance
def haul_test(data, season, seed=11):
    # calibration of P(10+) among players the model rates 3+ (the captain / transfer pool)
    bins = [(0, .05), (.05, .1), (.1, .15), (.15, .2), (.2, .3), (.3, 1.01)]
    cal = {b: [0, 0.0, 0] for b in bins}
    hv = {}
    for k, r in data.items():
        h = ai_team.haul_chance(r["out"], r["pos"])
        hv[k] = h
        if blend(r) < 3 or h is None:
            continue
        for b in bins:
            if b[0] <= h < b[1]:
                cal[b][0] += 1; cal[b][1] += h; cal[b][2] += r["act"] >= ai_team.HAUL_POINTS
                break
    calib = [{"bin": f"{b[0]:.2f}-{b[1]:.2f}", "n": n, "pred": round(s / n, 3), "actual": round(a / n, 3)} for b, (n, s, a) in cal.items() if n]
    # captain rules on ownership squads
    rng = random.Random(seed)
    per_gw = {}
    for (el, gw), r in data.items():
        per_gw.setdefault(gw, []).append({"id": el, "pos": r["pos"], "team": r["team"], "price": r["price"], "w": r["sel"],
                                          "xp": blend(r), "act": r["act"], "haul": hv[(el, gw)] or 0.0})
    pts = {k: [] for k in KS}
    hauls = {k: [] for k in KS}
    changed = {k: 0 for k in KS}
    n_sq = 0
    for gw in sorted(per_gw):
        pool = per_gw[gw]
        vals = {p["id"]: p for p in pool}
        tp, th, n = {k: 0.0 for k in KS}, {k: 0 for k in KS}, 0
        for _ in range(CC.SQUADS_PER_GW // 2):
            sq = CC.draw_squad(pool, rng)
            if not sq:
                continue
            xi, _b = ai_team.pick_xi([p["id"] for p in sq], vals, "xp")
            base = ai_team.captain_order(xi, vals)[0]
            for k in KS:
                c = ai_team.captain_order(xi, vals, "xp", {i: k * vals[i]["haul"] for i in xi})[0]
                tp[k] += vals[c]["act"]; th[k] += vals[c]["act"] >= ai_team.HAUL_POINTS; changed[k] += c != base
            n += 1
        if n:
            for k in KS:
                pts[k].append(tp[k] / n); hauls[k].append(th[k] / n)
            n_sq += n
    rules = {}
    for k in KS:
        m, se = mean_se([a - b for a, b in zip(pts[k], pts[0.0])])
        hm, hse = mean_se([a - b for a, b in zip(hauls[k], hauls[0.0])])
        rules[f"k={k:g}"] = {"captain_pts": round(sum(pts[k]) / len(pts[k]), 3), "vs_max_xp": round(m, 3), "se": round(se, 3),
                             "haul_rate": round(sum(hauls[k]) / len(hauls[k]), 4), "haul_vs_max_xp": round(hm, 4), "haul_se": round(hse, 4),
                             "changed_share": round(changed[k] / max(1, n_sq), 3)}
    return {"season": season, "calibration": calib, "squads": n_sq, "rules": rules}


# ---------------------------------------------------------------- 2. early movers
def mover_test(data, season):
    """Residual (actual - blended xP) this gameweek and over the next four, grouped by the 2-gameweek rise in blended xP and by crowd buying."""
    b = {k: blend(r) for k, r in data.items()}
    rise_bins = [(-99, -0.8), (-0.8, -0.3), (-0.3, 0.3), (0.3, 0.8), (0.8, 1.5), (1.5, 99)]
    crowd_bins = [(-99, -0.05), (-0.05, 0.0), (0.0, 0.02), (0.02, 0.05), (0.05, 0.15), (0.15, 99)]
    rise = {x: ([], []) for x in rise_bins}
    crowd = {x: ([], []) for x in crowd_bins}
    for (el, gw), r in data.items():
        if b[(el, gw)] < 3 or (el, gw - 2) not in b:
            continue
        d = b[(el, gw)] - b[(el, gw - 2)]
        res1 = r["act"] - b[(el, gw)]
        nxt = [(el, gw + j) for j in range(4)]
        res4 = (sum(data[k]["act"] - b[k] for k in nxt) if all(k in data for k in nxt) else None)
        share = r["tb"] / max(r["sel"], 1000.0)
        for bins, store, x in ((rise_bins, rise, d), (crowd_bins, crowd, share)):
            for lo_hi in bins:
                if lo_hi[0] <= x < lo_hi[1]:
                    store[lo_hi][0].append(res1)
                    if res4 is not None:
                        store[lo_hi][1].append(res4)
                    break
    fmt = lambda store: [{"bin": f"{lo:g} to {hi:g}", "n": len(a), "resid_gw": [round(v, 3) for v in mean_se(a)],
                          "resid_4gw": [round(v, 3) for v in mean_se(f)] if f else None} for (lo, hi), (a, f) in store.items() if a]
    return {"season": season, "rise": fmt(rise), "crowd": fmt(crowd)}


# ---------------------------------------------------------------- 3. banking
def bank_test(data, season, seed=5):
    rows = C.load_season(season)
    act, price, team = {}, {}, {}
    for r in rows:
        k = (r["element"], int(r["round"]))
        act[k] = act.get(k, 0.0) + C._f(r["total_points"])
        price[k] = C._f(r.get("value")) / 10.0
        team[r["element"]] = r.get("team")
    gws = sorted({g for (_, g) in data})
    bx = {k: blend(r) for k, r in data.items()}
    last_price = {}

    def p_of(e, g):
        if (e, g) in price:
            last_price[e] = price[(e, g)]
        return last_price.get(e, 4.5)

    def vals_for(g, extra):
        v = {}
        for (e, gg), r in data.items():
            if gg != g:
                continue
            v[e] = {"id": e, "pos": r["pos"], "team": r["team"], "cost": p_of(e, g), "xp": bx[(e, g)],
                    "value": bx[(e, g)] + ai_team.NEXT_WEIGHT * bx.get((e, g + 1), 0.0)}
        for e, pos in extra.items():
            if e not in v:
                v[e] = {"id": e, "pos": pos, "team": team.get(e), "cost": p_of(e, g), "xp": 0.0, "value": 0.0}
        return v

    per_gw_vals = {}
    rng = random.Random(seed)
    first = gws[0]
    pool0 = [{"id": e, "pos": r["pos"], "team": r["team"], "price": r["price"], "w": r["sel"]} for (e, g), r in data.items() if g == first]
    squads = []
    while len(squads) < SIM_SQUADS:
        sq = CC.draw_squad(pool0, rng)
        if sq:
            squads.append(([p["id"] for p in sq], round(CC.BUDGET - sum(p["price"] for p in sq), 1), {p["id"]: p["pos"] for p in sq}))
    allpos = {e: r["pos"] for (e, g), r in data.items()}
    for g in gws:
        per_gw_vals[g] = vals_for(g, allpos)
    by_pos = {g: {p: [e for e, v in per_gw_vals[g].items() if v["pos"] == p and v["value"] > 0] for p in ai_team.SQUAD_SIZE} for g in gws}

    def season_total(sq0, bank0, H):
        sq, bank, ft = list(sq0), bank0, 1
        total, moves, ftlog = 0.0, 0, []
        for gi, g in enumerate(gws):
            vals = per_gw_vals[g]
            if gi > 0:
                ft = min(ai_team.FT_CAP, ft + 1)
            n = 0
            ftlog.append(ft)
            while n < ft:
                cur = ai_team.squad_score(sq, vals)
                best = (0.0, None, None)
                for o in sq:
                    vo = vals[o]
                    cands = [i for i in by_pos[g][vo["pos"]] if i not in sq and vals[i]["cost"] <= bank + vo["cost"] + 1e-9
                             and vals[i]["value"] > vo["value"]]
                    cands.sort(key=lambda i: -vals[i]["value"])
                    for i in cands[:4]:
                        if not ai_team._club_ok(sq, vals, i, o):
                            continue
                        gain = ai_team.squad_score([i if x == o else x for x in sq], vals) - cur
                        if gain > best[0]:
                            best = (gain, o, i)
                need = ai_team.MIN_FREE_GAIN if ft - n >= ai_team.FT_CAP else H
                if best[1] is None or best[0] < need:
                    break
                _, o, i = best
                bank = round(bank + vals[o]["cost"] - vals[i]["cost"], 1)
                sq = [i if x == o else x for x in sq]
                n += 1
            ft -= n
            moves += n
            xi, _b = ai_team.pick_xi(sq, vals, "xp")
            cap = ai_team.captain_order(xi, vals)[0]
            total += sum(act.get((e, g), 0.0) for e in xi) + act.get((cap, g), 0.0)
        return total, moves

    res = {}
    for H in HURDLES:
        res[H] = [season_total(sq, bank, H) for sq, bank, _pos in squads]
    base = [t for t, _m in res[ai_team.FREE_HURDLE]]
    out = {}
    for H in HURDLES:
        tot = [t for t, _m in res[H]]
        m, se = mean_se([a - b for a, b in zip(tot, base)])
        out[f"{H:g}"] = {"season_pts": round(sum(tot) / len(tot), 1), "vs_1.5": round(m, 1), "se": round(se, 1),
                         "moves": round(sum(mm for _t, mm in res[H]) / len(tot), 1)}
    return {"season": season, "gameweeks": f"GW{gws[0]}-{gws[-1]}", "squads": len(squads), "hurdles": out}


def haul_fit(datas):
    """Per-position linear calibration of the raw haul chance (ai_team.HAUL_CAL), both seasons pooled, players rated 3+ xP."""
    xs, ys = {}, {}
    for data in datas:
        for r in data.values():
            if blend(r) >= 3:
                xs.setdefault(r["pos"], []).append(ai_team.haul_chance(r["out"], r["pos"]) or 0.0)
                ys.setdefault(r["pos"], []).append(1.0 if r["act"] >= ai_team.HAUL_POINTS else 0.0)
    out = {}
    for p in xs:
        a, b = C.fit_linear(xs[p], ys[p])
        out[p] = {"a": round(a, 3), "b": round(b, 3), "n": len(xs[p]), "rate": round(sum(ys[p]) / len(ys[p]), 3)}
    return out


def main():
    out = {"method": __doc__.split("\n\n")[1].strip(), "haul": [], "movers": [], "banking": []}
    datas = []
    for s in CD.SEASONS:
        data = CD.rows_for(s)
        datas.append(data)
        out["haul"].append(haul_test(data, s))
        out["movers"].append(mover_test(data, s))
        out["banking"].append(bank_test(data, s))
        print(json.dumps({"haul": out["haul"][-1], "movers": out["movers"][-1], "banking": out["banking"][-1]}, indent=1), flush=True)
    out["haul_fit"] = haul_fit(datas)
    print("haul_fit", out["haul_fit"])
    OUT.write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
