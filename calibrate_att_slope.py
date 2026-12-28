"""Read-only backtest: the steepness of the attacking multiplier by fixture difficulty (ai_team.FDR_ATT_SLOPE, 0.06 today).

Why: docs/team_rating_backtest.md found team goals by FPL difficulty 1-5 of 2.21 / 1.86 / 1.47 / 1.20 / 0.91 (ratio to the mean: 1.47 / 1.24 /
0.98 / 0.80 / 0.61, a slope of about 0.2 per step) against the model's attack multipliers 1.06 / 1.00 / 0.94 / 0.88 / 0.82, and that a steeper
slope helped player-points error and the weekly top 10 a little but made the single best pick worse (-0.5, SE 0.4). This tests the slope
properly against the CAPTAIN pick before anything is changed.

Run: /usr/bin/python3 calibrate_att_slope.py   (needs numpy; vaastav cache in /tmp/claude-0/calib; writes docs/att_slope_backtest.json)

Setup (three seasons 2023-24, 2024-25, 2025-26 GW1-17, leave-one-season-out):
- Rows: every player-gameweek from GW6 with 270+ prior minutes (calibrate.py's selection). Fixtures carry FPL's difficulty for the player's side
  taken from vaastav fixtures.csv. CAVEAT: that file holds END-OF-SEASON difficulty values, not the values shown at the time (FPL changes them
  in-season), so a steeper slope is tested against a rating the live model would have seen slightly differently.
- Expected points = ai_team.model_xp arithmetic (rebuilt locally and asserted equal to ai_team.model_xp for equal slopes), with the attacking
  multiplier m(fdr) = M3 - slope x (fdr - 3). M3 is held at the live neutral value 0.94 (1.12 - 0.06 x 3), so only the STEEPNESS changes, not the
  level. Clean-sheet, goals-conceded, saves, bonus and DEFCON terms use the unchanged FDR clean-sheet chance. The attack term covers goals,
  assists and the set-piece boosts; variants "goals_only" / "assists_only" steepen just the xG or just the xA part.
- Last-4-appearance xG/xA (Understat-style) window is built from the player's own prior rows, as calibrate_decisions.rows_for does.
- Part 1: points MSE / MAE after a per-position linear refit on the two other seasons (as learn.py does) and raw, GW-clustered paired SE vs 0.06.
- Part 2: weekly top-10 and top-1 by refit xp, mean actual points (SE over weeks).
- Part 3: captain. For every gameweek, 300 squads drawn the way managers own players (calibrate_captain.draw_squad: ownership-weighted, 2/5/5/3,
  max 3 per club, 100.0 budget; the same squads for every slope). XI = ai_team.pick_xi on xp, captain = ai_team.captain_order (with
  CAPTAIN_DEF_MARGIN) on xp = 0.8 x model + 0.2 x FPL form (the live blend). Score = the captain's actual points, per gameweek averaged over
  squads, differences against slope 0.06 paired by gameweek, SE across gameweeks (pooled and per season). Run with the raw model xp and with
  the per-position refit xp.
"""
import json
import math
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_team                                    # noqa: E402
import calibrate as C                             # noqa: E402
import calibrate_captain as CC                    # noqa: E402
import calibrate_team_rating as TR                # noqa: E402

SEASONS = TR.SEASONS
OUT = Path(__file__).resolve().parent / "docs" / "att_slope_backtest.json"
LIVE_SLOPE = 0.06
M3 = ai_team.FDR_ATT_BASE - ai_team.FDR_ATT_SLOPE * 3
EP_W = ai_team.EP_NEXT_WEIGHT
SQUADS = 300
SLOPES = (0.06, 0.10, 0.15, 0.20, 0.25, 0.30)
VARIANTS = {f"s{s:.2f}": (s, s) for s in SLOPES}                     # name -> (goal slope, assist slope)
VARIANTS["goals_only_0.20"] = (0.20, LIVE_SLOPE)
VARIANTS["assists_only_0.20"] = (LIVE_SLOPE, 0.20)
BASE = "s0.06"


def mult(fdr, slope):
    return M3 - slope * (fdr - 3)


# ------------------------------------------------------------------ rows
def prelude(el, t, uw):
    """model_xp's per-player terms split into goal and assist attack (same arithmetic as ai_team.model_xp)."""
    pos = ai_team.POS[el["element_type"]]
    mp = min(1.0, el["minutes"] / (90.0 * max(1, t - 1)))
    w = min(1.0, el["minutes"] / ai_team.SHRINK_MINUTES)
    pr = ai_team.PRIOR[pos]
    xg90 = w * el["expected_goals_per_90"] + (1 - w) * pr["xg"]
    xa90 = w * el["expected_assists_per_90"] + (1 - w) * pr["xa"]
    xg90, xa90 = ai_team.blend_recent(xg90, xa90, uw)
    pkb, cnb = ai_team.set_piece_boosts(el, pos, uw)
    ag = (xg90 + pkb) * ai_team.GOAL_PTS[pos]
    aa = xa90 * 3 + cnb * 3
    cs90 = w * el["clean_sheets_per_90"] + (1 - w) * pr["cs"]
    saves = el["saves_per_90"] / 3 if pos == "GKP" else 0.0
    bonus = el["bonus"] / max(1, t - 1) * 0.5 * w
    defcon = 0.0
    thr = ai_team.DEFCON_THRESHOLD.get(pos)
    if thr:
        mu = w * el["defensive_contribution_per_90"] + (1 - w) * pr["dc"]
        defcon = 2.0 / (1.0 + math.exp(-(mu - thr) / (0.18 * thr)))
    return {"pos": pos, "mp": mp, "ag": ag, "aa": aa, "cs90": cs90, "xgc": el["expected_goals_conceded_per_90"] / 2 if pos in ("GKP", "DEF") else 0.0,
            "saves": saves, "bonus": bonus, "defcon": defcon, "csp": ai_team.CS_PTS[pos]}


def xp_from(pre, fdrs, sg, sa):
    tot = 0.0
    for fdr in fdrs:
        cs = 0.5 * pre["cs90"] + 0.5 * TR.fdr_cs(fdr)
        tot += (1 + pre["mp"] + pre["ag"] * mult(fdr, sg) + pre["aa"] * mult(fdr, sa) + cs * pre["csp"] + pre["saves"]
                - pre["xgc"] + pre["bonus"] + pre["defcon"])
    return tot * pre["mp"]


def cs_part(pre, fdrs):
    """Clean-sheet points term alone (minutes-weighted), to show it does not depend on the attack slope."""
    return sum((0.5 * pre["cs90"] + 0.5 * TR.fdr_cs(f)) * pre["csp"] for f in fdrs) * pre["mp"]


def build_rows(season, data):
    matches, _idx = data[season]
    by_id = {m["id"]: m for m in matches}
    by_pl = {}
    for r in C.load_season(season):
        by_pl.setdefault(r["element"], []).append(r)
    out = []
    for el_id, rows in by_pl.items():
        for t in sorted({int(r["round"]) for r in rows}):
            if t < C.FIRST_GW:
                continue
            prior = [r for r in rows if int(r["round"]) < t]
            if sum(C._f(r["minutes"]) for r in prior) < C.MIN_PRIOR_MINUTES:
                continue
            cur = [r for r in rows if int(r["round"]) == t]
            fdrs, ok = [], True
            for r in cur:
                m = by_id.get(int(r["fixture"]))
                if m is None:
                    ok = False
                    break
                fdrs.append(m["dh"] if str(r["was_home"]) == "True" else m["da"])
            if not ok:
                continue
            el = C.build_el(prior)
            apps = [r for r in prior if C._f(r["minutes"]) > 0][-4:]
            uw = {"apps": len(apps), "xg": sum(C._f(r.get("expected_goals")) for r in apps), "xa": sum(C._f(r.get("expected_assists")) for r in apps)} if apps else None
            last4 = sorted({int(r["round"]) for r in prior})[-4:]
            pts4 = [sum(C._f(r["total_points"]) for r in prior if int(r["round"]) == g) for g in last4]
            form4 = (sum(pts4) / len(pts4)) * len(cur) if pts4 else 0.0
            out.append({"season": season, "id": el_id, "gw": t, "pos": C.norm_pos(cur[0]["position"]), "team": cur[0].get("team"),
                        "price": C._f(cur[0].get("value")) / 10.0, "w": C._f(cur[0].get("selected")), "fdrs": fdrs, "el": el, "uw": uw,
                        "pre": prelude(el, t, uw), "form4": form4, "actual": sum(C._f(r["total_points"]) for r in cur)})
    return out


# ------------------------------------------------------------------ stats
def clustered(d, groups):
    return TR.clustered(d, groups)


def mean_se(v):
    v = np.asarray(v, float)
    return float(v.mean()), float(v.std(ddof=1) / math.sqrt(len(v))) if len(v) > 1 else 0.0


def fmt(x, nd=3):
    return f"{x['mean']:+.{nd}f} ({x['se']:.{nd}f})"


# ------------------------------------------------------------------ main
def main():
    merged = {s: C.load_season(s) for s in SEASONS}
    data = {s: TR.load_matches(s, merged[s]) for s in SEASONS}
    rows = {s: build_rows(s, data) for s in SEASONS}
    print({s: len(rows[s]) for s in SEASONS}, "player-gameweeks")

    # sanity: the local arithmetic equals ai_team.model_xp for the live slope (uw and no-uw)
    bad = 0
    for r in rows["2025-26"][:4000]:
        fixtures = [{"fdr": f, "opp": "X", "side": "H"} for f in r["fdrs"]]
        ref = ai_team.model_xp(r["el"], fixtures, r["gw"] - 1, r["uw"], None)
        if abs(ref - xp_from(r["pre"], r["fdrs"], ai_team.FDR_ATT_SLOPE, ai_team.FDR_ATT_SLOPE)) > 1e-9:
            bad += 1
    assert bad == 0, bad
    print("local arithmetic equals ai_team.model_xp (4000 rows)")

    # raw xp per variant, per season
    raw = {v: {s: [xp_from(r["pre"], r["fdrs"], *VARIANTS[v]) for r in rows[s]] for s in SEASONS} for v in VARIANTS}
    csx = {s: [cs_part(r["pre"], r["fdrs"]) for r in rows[s]] for s in SEASONS}

    # refit per held-out season
    refit = {v: {} for v in VARIANTS}
    for hold in SEASONS:
        train = [s for s in SEASONS if s != hold]
        for v in VARIANTS:
            lines = {}
            for pos in C.POSITIONS:
                xs = [x for s in train for x, r in zip(raw[v][s], rows[s]) if r["pos"] == pos]
                ys = [r["actual"] for s in train for r in rows[s] if r["pos"] == pos]
                lines[pos] = C.fit_linear(xs, ys)
            refit[v][hold] = [max(0.0, lines[r["pos"]][0] + lines[r["pos"]][1] * x) for x, r in zip(raw[v][hold], rows[hold])]

    # ------------- part 1 + 2: error, top-10
    meta = [(s, r["gw"], r["pos"], r["actual"]) for s in SEASONS for r in rows[s]]
    act = np.array([m[3] for m in meta])
    gids = [(m[0], m[1]) for m in meta]
    posa = np.array([m[2] for m in meta])
    seas = np.array([m[0] for m in meta])
    res = {"n_player_gws": len(meta), "variants": {}}
    store = {v: {"raw": np.concatenate([raw[v][s] for s in SEASONS]), "refit": np.concatenate([refit[v][s] for s in SEASONS])} for v in VARIANTS}
    gw_keys = sorted(set(gids))
    by_g = {}
    for k, g in enumerate(gids):
        by_g.setdefault(g, []).append(k)
    top = {}
    for v in VARIANTS:
        t10, t1 = [], []
        for g in gw_keys:
            ix = np.array(by_g[g])
            order = ix[np.argsort(-store[v]["refit"][ix], kind="stable")]
            t10.append(float(act[order[:10]].mean()))
            t1.append(float(act[order[0]]))
        top[v] = (np.array(t10), np.array(t1))
    for v in VARIANTS:
        d = {}
        for kind in ("raw", "refit"):
            e, eb = store[v][kind] - act, store[BASE][kind] - act
            d[kind] = {"mae": float(np.abs(e).mean()), "mse": float((e ** 2).mean()), "bias": float(e.mean()),
                       "dmae": clustered(np.abs(e) - np.abs(eb), gids), "dmse": clustered(e ** 2 - eb ** 2, gids)}
        d["dmse_by_season"] = {}
        for s in SEASONS:
            mk = seas == s
            e, eb = store[v]["refit"][mk] - act[mk], store[BASE]["refit"][mk] - act[mk]
            d["dmse_by_season"][s] = clustered(e ** 2 - eb ** 2, [g for g, k in zip(gids, mk) if k])
        d["dmse_by_pos"] = {}
        for pos in C.POSITIONS:
            mk = posa == pos
            e, eb = store[v]["refit"][mk] - act[mk], store[BASE]["refit"][mk] - act[mk]
            d["dmse_by_pos"][pos] = clustered(e ** 2 - eb ** 2, [g for g, k in zip(gids, mk) if k])
        t10, t1 = top[v]
        b10, b1 = top[BASE]
        d["top10"] = {"mean": float(t10.mean()), "vs_base": {"mean": float((t10 - b10).mean()), "se": mean_se(t10 - b10)[1]}}
        d["top1"] = {"mean": float(t1.mean()), "vs_base": {"mean": float((t1 - b1).mean()), "se": mean_se(t1 - b1)[1]}}
        d["top10_by_season"] = {}
        for s in SEASONS:
            ix = [i for i, g in enumerate(gw_keys) if g[0] == s]
            d["top10_by_season"][s] = {"mean": float(t10[ix].mean()), "vs_base": float((t10[ix] - b10[ix]).mean()), "se": mean_se(t10[ix] - b10[ix])[1]}
        res["variants"][v] = d

    # clean-sheet side: the clean-sheet points term is identical for every slope (it never reads the attack slope); the DEF / GKP effect is
    # only through their small attacking terms. Report the size of the term, its share of the xp, and the DEF/GKP shifts.
    cs_all = np.concatenate([csx[s] for s in SEASONS])
    gk_def = (posa == "GKP") | (posa == "DEF")
    res["clean_sheet_side"] = {
        "cs_points_term_mean_defgkp": float(cs_all[gk_def].mean()),
        "cs_points_term_changes_with_slope": False,
        "mean_raw_xp_defgkp": {v: float(store[v]["raw"][gk_def].mean()) for v in VARIANTS},
        "mean_attack_term_defgkp_s0.06_vs_s0.20": float(np.mean([store["s0.20"]["raw"][i] - store["s0.06"]["raw"][i] for i in np.where(gk_def)[0]])),
    }

    # ------------- part 3: captain
    cap = {"raw": {}, "refit": {}}
    cap_changed = {}
    per_season_cap = {}
    for kind in ("raw", "refit"):
        gw_scores = {v: {} for v in VARIANTS}            # v -> (season, gw) -> mean captain points
        changed = {v: [0, 0] for v in VARIANTS}
        for si, s in enumerate(SEASONS):
            rng = random.Random(11 + si)
            by_gw = {}
            for k, r in enumerate(rows[s]):
                by_gw.setdefault(r["gw"], []).append(k)
            for gw in sorted(by_gw):
                ix = by_gw[gw]
                pool_base = []
                for k in ix:
                    r = rows[s][k]
                    pool_base.append({"id": k, "pos": r["pos"], "team": r["team"], "price": r["price"], "w": r["w"]})
                pool = [p for p in pool_base if p["pos"] in CC.SLOTS]
                squads = []
                for _ in range(SQUADS):
                    sq = CC.draw_squad(pool, rng)
                    if sq:
                        squads.append([p["id"] for p in sq])
                if not squads:
                    continue
                vals_by_v = {}
                for v in VARIANTS:
                    vals = {}
                    for k in ix:
                        r = rows[s][k]
                        m = (raw[v][s][k] if kind == "raw" else refit[v][s][k])
                        vals[k] = {"pos": r["pos"], "xp": (1 - EP_W) * m + EP_W * r["form4"], "act": r["actual"]}
                    vals_by_v[v] = vals
                picks = {v: [] for v in VARIANTS}
                for sq in squads:
                    for v in VARIANTS:
                        xi, _b = ai_team.pick_xi(sq, vals_by_v[v], "xp")
                        picks[v].append(ai_team.captain_order(xi, vals_by_v[v], "xp")[0])
                for v in VARIANTS:
                    gw_scores[v][(s, gw)] = sum(vals_by_v[v][c]["act"] for c in picks[v]) / len(squads)
                    changed[v][0] += sum(a != b for a, b in zip(picks[v], picks[BASE]))
                    changed[v][1] += len(squads)
        keys = sorted(gw_scores[BASE])
        cap[kind] = {}
        for v in VARIANTS:
            sc = np.array([gw_scores[v][k] for k in keys])
            sb = np.array([gw_scores[BASE][k] for k in keys])
            d = sc - sb
            e = {"mean_pts": float(sc.mean()), "vs_base": {"mean": float(d.mean()), "se": mean_se(d)[1]}, "changed_share": changed[v][0] / max(1, changed[v][1]), "by_season": {}}
            for s in SEASONS:
                ii = [i for i, k in enumerate(keys) if k[0] == s]
                e["by_season"][s] = {"mean_pts": float(sc[ii].mean()), "vs_base": float(d[ii].mean()), "se": mean_se(d[ii])[1]}
            cap[kind][v] = e
    res["captain"] = cap
    res["captain"]["weeks"] = len(keys)
    res["captain"]["squads_per_gw"] = SQUADS

    # ------------- team goals by FDR (context)
    gf = {}
    for s in SEASONS:
        for m in data[s][0]:
            if m["ev"] >= C.FIRST_GW:
                gf.setdefault(m["dh"], []).append(m["hg"])
                gf.setdefault(m["da"], []).append(m["ag"])
    allg = [x for v in gf.values() for x in v]
    mean_g = sum(allg) / len(allg)
    res["goals_by_fdr"] = {str(k): {"n": len(v), "goals": round(sum(v) / len(v), 3), "ratio_to_mean": round(sum(v) / len(v) / mean_g, 3),
                                    **{f"model_s{s:.2f}": round(mult(k, s) / M3, 3) for s in (0.06, 0.20)}} for k, v in sorted(gf.items())}
    doc = {"version": 1, "seasons": list(SEASONS), "m3": M3, "ep_w": EP_W, "captain_def_margin": ai_team.CAPTAIN_DEF_MARGIN, "result": res}
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    report(res)


def report(res):
    print("\n== team goals by FPL difficulty (ratio to the mean; model multipliers divided by the FDR-3 value)")
    for k, v in res["goals_by_fdr"].items():
        print(f"FDR {k}: n {v['n']:5d} goals {v['goals']:.2f} ratio {v['ratio_to_mean']:.2f}  model s0.06 {v['model_s0.06']:.2f}  s0.20 {v['model_s0.20']:.2f}")
    print(f"\n== error, {res['n_player_gws']} player-gameweeks pooled over held-out seasons (diff vs s0.06; negative = better; GW-clustered SE)")
    for kind in ("raw", "refit"):
        print(f"-- {kind}")
        for v, d in res["variants"].items():
            x = d[kind]
            print(f"{v:18} MAE {x['mae']:.4f} MSE {x['mse']:.4f}  dMAE {fmt(x['dmae'], 4)}  dMSE {fmt(x['dmse'], 4)}")
    print("-- refit dMSE by season / by position")
    for v, d in res["variants"].items():
        print(f"{v:18}", {s: fmt(x, 3) for s, x in d["dmse_by_season"].items()}, {p: fmt(x, 3) for p, x in d["dmse_by_pos"].items()})
    print("\n== weekly top-10 / top-1 by refit xp (mean actual points; diff vs s0.06 +- SE over weeks)")
    for v, d in res["variants"].items():
        print(f"{v:18} top10 {d['top10']['mean']:.3f} ({d['top10']['vs_base']['mean']:+.3f} +- {d['top10']['vs_base']['se']:.3f})  top1 {d['top1']['mean']:.2f} "
              f"({d['top1']['vs_base']['mean']:+.2f} +- {d['top1']['vs_base']['se']:.2f})  top10 by season {[round(x['vs_base'], 2) for x in d['top10_by_season'].values()]}")
    print(f"\n== captain pick ({res['captain']['weeks']} gameweeks x {res['captain']['squads_per_gw']} squads; points of the captain, diff vs s0.06 +- SE over gameweeks)")
    for kind in ("raw", "refit"):
        print(f"-- xp {kind}")
        for v, d in res["captain"][kind].items():
            print(f"{v:18} {d['mean_pts']:.3f}  {d['vs_base']['mean']:+.3f} +- {d['vs_base']['se']:.3f}  changes {100 * d['changed_share']:.1f}% of picks  by season "
                  f"{[round(x['vs_base'], 3) for x in d['by_season'].values()]}")
    print("\n== clean-sheet side", json.dumps(res["clean_sheet_side"], indent=1))


if __name__ == "__main__":
    main()
