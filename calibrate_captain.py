"""Backtest captain rules on realistic squads (vaastav history, 2024-25 and 2025-26).

Question (You vs AI review, Dec 2026): the AI captained defenders (Gabriel, Van Hecke) on small expected-points edges over Haaland and
lost captaincy points to you. Should a defender / keeper / cheaper player need a clear margin before taking the armband from the top
attacker?

Method: for every gameweek from GW6, draw SQUADS_PER_GW squads the way real managers own players (each slot drawn with probability
proportional to FPL ownership `selected`, 2/5/5/3, max 3 per club, budget 100.0). Expected points = the live blend (0.8 x model with a
last-4 xG/xA window + 0.2 x form, as ai_team.player_values does with ep_next = form), fixtures at FDR 3 (calibrate.py's setting). The XI
is ai_team.pick_xi on that figure. Each rule picks a captain from the XI; its score is the captain's actual points (the extra multiple).
Differences against "max xP" are paired by squad, averaged per gameweek, and the standard error is taken across gameweeks (squads in one
gameweek share the same results, so they are not independent).

Run: python calibrate_captain.py  (uses the vaastav cache in /tmp/claude-0/calib, as calibrate.py; writes docs/captain_backtest.json)
"""
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_team
import calibrate as C
import calibrate_decisions as CD

SQUADS_PER_GW = 300
SLOTS = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}
BUDGET = 100.0
PREMIUM = 9.5          # an attacker at or above this price counts as "premium" (Haaland, Salah, Palmer tier)
OUT = Path(__file__).resolve().parent / "docs" / "captain_backtest.json"
EP_W = ai_team.EP_NEXT_WEIGHT


def gw_meta(season):
    """{(element, gw): (team, selected)} from the first fixture row of each player-gameweek."""
    out = {}
    for r in C.load_season(season):
        k = (r["element"], int(r["round"]))
        if k not in out:
            out[k] = (r["team"], C._f(r.get("selected")))
    return out


def draw_squad(pool, rng, tries=40):
    """pool: list of player dicts {id, pos, team, price, w}. Ownership-weighted squad within the rules, or None."""
    by = {p: [x for x in pool if x["pos"] == p] for p in SLOTS}
    for _ in range(tries):
        squad, clubs, cost, ok = [], {}, 0.0, True
        for pos in ("FWD", "MID", "DEF", "GKP"):          # expensive positions first, so the budget check bites early
            cand = list(by[pos])
            for _n in range(SLOTS[pos]):
                cand = [x for x in cand if clubs.get(x["team"], 0) < 3 and x not in squad]
                if not cand:
                    ok = False
                    break
                pick = rng.choices(cand, weights=[max(1.0, x["w"]) for x in cand])[0]
                squad.append(pick); clubs[pick["team"]] = clubs.get(pick["team"], 0) + 1; cost += pick["price"]
            if not ok:
                break
        if ok and cost <= BUDGET:
            return squad
    return None


def rules(xi, vals):
    """{rule: captain id} for one XI."""
    ranked = sorted(xi, key=lambda i: -vals[i]["xp"])
    top = ranked[0]
    out = {"max_xp": top}
    att = [i for i in ranked if vals[i]["pos"] in ("MID", "FWD")]
    prem = [i for i in att if vals[i]["price"] >= PREMIUM]
    for m in (0.5, 1.0):
        # R1: a defender / keeper keeps the armband only when m+ ahead of the best attacker
        a = att[0] if att else top
        out[f"att_margin_{m}"] = a if (vals[top]["pos"] in ("GKP", "DEF") and vals[top]["xp"] - vals[a]["xp"] < m) else top
        # R2: anyone keeps it over the best premium attacker only when m+ ahead
        p = prem[0] if prem else top
        out[f"prem_margin_{m}"] = p if (top != p and vals[top]["xp"] - vals[p]["xp"] < m) else top
    out["best_attacker"] = att[0] if att else top          # never a defender / keeper
    return out


def mean_se(v):
    n = len(v)
    if n < 2:
        return (v[0] if v else 0.0), 0.0
    m = sum(v) / n
    return m, math.sqrt(sum((x - m) ** 2 for x in v) / (n - 1) / n)


def run(season, seed=11):
    rng = random.Random(seed)
    data = CD.rows_for(season)
    meta = gw_meta(season)
    per_gw = {}
    for (el, gw), r in data.items():
        team, sel = meta.get((el, gw), (None, 0.0))
        base = r["xp_recent"] if r["xp_recent"] is not None else r["xp"]
        per_gw.setdefault(gw, []).append({"id": el, "pos": r["pos"], "team": team, "price": r["price"], "w": sel,
                                          "xp": (1 - EP_W) * base + EP_W * r["form4"], "act": r["act"]})
    names = ["max_xp", "att_margin_0.5", "att_margin_1.0", "prem_margin_0.5", "prem_margin_1.0", "best_attacker"]
    gw_means = {k: [] for k in names}
    changed = {k: 0 for k in names}
    def_caps = 0
    n_squads = 0
    for gw in sorted(per_gw):
        pool = [p for p in per_gw[gw] if p["pos"] in SLOTS]
        vals = {p["id"]: p for p in pool}
        tot = {k: 0.0 for k in names}
        n = 0
        for _ in range(SQUADS_PER_GW):
            sq = draw_squad(pool, rng)
            if not sq:
                continue
            xi, _bench = ai_team.pick_xi([p["id"] for p in sq], vals, "xp")
            caps = rules(xi, vals)
            for k in names:
                tot[k] += vals[caps[k]]["act"]
                changed[k] += caps[k] != caps["max_xp"]
            def_caps += vals[caps["max_xp"]]["pos"] in ("GKP", "DEF")
            n += 1
        if n:
            for k in names:
                gw_means[k].append(tot[k] / n)
            n_squads += n
    res = {"season": season, "gameweeks": len(gw_means["max_xp"]), "squads": n_squads,
           "max_xp_defender_captain_share": round(def_caps / max(1, n_squads), 3), "rules": {}}
    for k in names:
        diffs = [a - b for a, b in zip(gw_means[k], gw_means["max_xp"])]
        m, se = mean_se(diffs)
        res["rules"][k] = {"captain_pts": round(sum(gw_means[k]) / len(gw_means[k]), 3), "vs_max_xp": round(m, 3), "se": round(se, 3),
                           "changed_share": round(changed[k] / max(1, n_squads), 3)}
    return res


def main():
    out = {"method": __doc__.split("\n\n")[1].strip(), "squads_per_gw": SQUADS_PER_GW, "premium": PREMIUM, "seasons": [run(s) for s in CD.SEASONS]}
    OUT.write_text(json.dumps(out, indent=1))
    for s in out["seasons"]:
        print(f"{s['season']}: {s['gameweeks']} GWs, {s['squads']} squads, max-xP captains a DEF/GKP in {100 * s['max_xp_defender_captain_share']:.1f}%")
        for k, v in s["rules"].items():
            print(f"  {k:16s} captain {v['captain_pts']:.2f}  vs max xP {v['vs_max_xp']:+.3f} (se {v['se']:.3f})  changes {100 * v['changed_share']:.1f}% of picks")


if __name__ == "__main__":
    main()
