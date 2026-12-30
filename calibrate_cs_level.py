"""Read-only backtest for the FDR clean-sheet chance (ai_team.FDR_CS_BASE / FDR_CS_SLOPE / FDR_CS_RANGE), leave-one-season-out on
vaastav 2023-24, 2024-25, 2025-26 (GW6+). Reuses the data loaders of calibrate_team_rating.py (cache in /tmp/claude-0/calib).

Part 1, team level (1,982 team-matches): the clean-sheet chance by FPL difficulty rating, old constants against a fit on the other two
seasons (linear in the rating, least squares = Brier-optimal), Brier / log loss / bucket calibration, and the same with the model's own
structure (cs = 0.5 * own rolling CS rate + 0.5 * fdr chance).
Part 2, player level: model_xp rescored with each candidate (same arithmetic as ai_team.model_xp via calibrate_team_rating.xp_from):
raw and per-position-refit MSE / MAE / bias, weekly top-10 and top-1 actual points, Spearman between old and new xp per position.

Run: /usr/bin/python3 calibrate_cs_level.py   (needs numpy; writes docs/cs_level_backtest.json)
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_team                                   # noqa: E402
import calibrate as C                            # noqa: E402
import calibrate_team_rating as T                # noqa: E402

SEASONS = T.SEASONS
FIRST_GW = C.FIRST_GW
OUT = Path(__file__).resolve().parent / "docs" / "cs_level_backtest.json"
OLD = (0.40, 0.07, (0.08, 0.60))


def chance(params, fdr):
    base, slope, (lo, hi) = params
    return max(lo, min(hi, base - slope * (fdr - 3)))


def brier(p, y):
    return (np.asarray(p) - np.asarray(y)) ** 2


def logloss(p, y):
    p = np.clip(np.asarray(p), 1e-4, 1 - 1e-4)
    y = np.asarray(y)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def fit_linear_cs(fdrs, ys):
    """Least-squares line of the clean-sheet outcome on (fdr - 3): the Brier-optimal linear chance. Returns (base, slope)."""
    slope, base = np.polyfit(np.asarray(fdrs, float) - 3, np.asarray(ys, float), 1)
    return float(base), float(-slope)


def team_rows(data):
    """One row per team per finished match GW6+: season, gw, FDR, clean sheet (y), own rolling CS rate before the match (as model_xp's cs90)."""
    out = []
    for s in SEASONS:
        matches, _ = data[s]
        played = {}
        for t in sorted({m["ev"] for m in matches}):
            for m in matches:
                if m["ev"] != t:
                    continue
                for (i, fdr, opp_g) in ((m["h"], m["dh"], m["ag"]), (m["a"], m["da"], m["hg"])):
                    if t >= FIRST_GW:
                        prev = played.get(i, [])
                        n = len(prev)
                        w = min(1.0, 90.0 * n / ai_team.SHRINK_MINUTES)
                        own = w * (sum(prev) / n if n else 0.0) + (1 - w) * ai_team.PRIOR["DEF"]["cs"]
                        out.append({"season": s, "gw": t, "fdr": fdr, "y": int(opp_g == 0), "own": own})
            for m in matches:
                if m["ev"] == t:
                    played.setdefault(m["h"], []).append(int(m["ag"] == 0))
                    played.setdefault(m["a"], []).append(int(m["hg"] == 0))
    return out


def reliability(p, y, edges=(0, 0.1, 0.2, 0.3, 0.4, 0.5, 1.01)):
    out = []
    for lo, hi in zip(edges, edges[1:]):
        mk = (p >= lo) & (p < hi)
        if mk.sum():
            out.append({"bin": f"{lo:.1f}-{min(hi, 1):.1f}", "n": int(mk.sum()), "pred": round(float(p[mk].mean()), 3), "actual": round(float(y[mk].mean()), 3)})
    return out


def part1(data):
    rows = team_rows(data)
    res = {"folds": {}, "pooled": {}, "cs_rate_by_fdr": {}}
    pool = {}
    for hold in SEASONS:
        tr = [r for r in rows if r["season"] != hold]
        ho = [r for r in rows if r["season"] == hold]
        base, slope = fit_linear_cs([r["fdr"] for r in tr], [r["y"] for r in tr])
        new = (base, slope, (0.05, 0.50))
        y = np.array([r["y"] for r in ho], float)
        own = np.array([r["own"] for r in ho])
        fd = {"old": np.array([chance(OLD, r["fdr"]) for r in ho]), "new": np.array([chance(new, r["fdr"]) for r in ho]),
              "league": np.full(len(ho), float(np.mean([r["y"] for r in tr])))}
        P = dict(fd)
        P["own+old"] = 0.5 * own + 0.5 * fd["old"]
        P["own+new"] = 0.5 * own + 0.5 * fd["new"]
        fold = {"fit": {"base": round(base, 3), "slope": round(slope, 3)}, "actual": float(y.mean()), "n": len(ho)}
        for k, p in P.items():
            fold[k] = {"mean": float(p.mean()), "brier": float(brier(p, y).mean()), "logloss": float(logloss(p, y).mean())}
            d = pool.setdefault(k, {"p": [], "y": [], "g": []})
            d["p"] += list(p); d["y"] += list(y); d["g"] += [(r["season"], r["gw"]) for r in ho]
        res["folds"][hold] = fold
    y = np.array(pool["old"]["y"])
    g = pool["old"]["g"]
    for k, d in pool.items():
        p = np.array(d["p"])
        e = {"mean": float(p.mean()), "brier": float(brier(p, y).mean()), "logloss": float(logloss(p, y).mean()), "reliability": reliability(p, y)}
        if k != "old" and k != "own+old":
            ref = "old" if not k.startswith("own") else "own+old"
            pr = np.array(pool[ref]["p"])
            e["brier_vs_" + ref] = T.clustered(brier(p, y) - brier(pr, y), g)
            e["logloss_vs_" + ref] = T.clustered(logloss(p, y) - logloss(pr, y), g)
        res["pooled"][k] = e
    res["actual_rate"] = float(y.mean())
    res["n"] = int(len(y))
    by = {}
    for r in rows:
        by.setdefault(r["fdr"], []).append(r["y"])
    res["cs_rate_by_fdr"] = {str(k): {"n": len(v), "rate": round(sum(v) / len(v), 3), "old": round(chance(OLD, k), 3)} for k, v in sorted(by.items())}
    base, slope = fit_linear_cs([r["fdr"] for r in rows], [r["y"] for r in rows])
    res["all_seasons_fit"] = {"base": round(base, 4), "slope": round(slope, 4)}
    return res


def fixes_for(params, r):
    return [(T.fdr_att(f["fdr"]), chance(params, f["fdr"]), 1.0, 0.0) for f in r["fx"]]


def part2(data, new_params):
    prow = {s: T.player_rows(s, data) for s in SEASONS}
    cand = {"old": OLD, "new": new_params}
    raw = {k: {s: [T.xp_from(r["pre"], fixes_for(p, r)) for r in prow[s]] for s in SEASONS} for k, p in cand.items()}
    act, gids, pos_arr = [], [], []
    store = {k: {"raw": [], "refit": []} for k in cand}
    for hold in SEASONS:
        train = [s for s in SEASONS if s != hold]
        for k in cand:
            lines = {}
            for pos in C.POSITIONS:
                xs = [x for s in train for x, r in zip(raw[k][s], prow[s]) if r["pos"] == pos]
                ys = [r["actual"] for s in train for r in prow[s] if r["pos"] == pos]
                lines[pos] = C.fit_linear(xs, ys)
            store[k]["raw"] += raw[k][hold]
            store[k]["refit"] += [max(0.0, lines[r["pos"]][0] + lines[r["pos"]][1] * x) for x, r in zip(raw[k][hold], prow[hold])]
        act += [r["actual"] for r in prow[hold]]
        gids += [(hold, r["gw"]) for r in prow[hold]]
        pos_arr += [r["pos"] for r in prow[hold]]
    act, pos_arr = np.array(act), np.array(pos_arr)
    res = {"n": int(len(act)), "per_variant": {}, "by_position": {}, "top": {}, "spearman_old_new": {}, "by_season": {}}
    for k in cand:
        res["per_variant"][k] = {}
        for kind in ("raw", "refit"):
            e = np.array(store[k][kind]) - act
            eo = np.array(store["old"][kind]) - act
            res["per_variant"][k][kind] = {"mae": float(np.abs(e).mean()), "mse": float((e ** 2).mean()), "bias": float(e.mean()),
                                           "mae_vs_old": T.clustered(np.abs(e) - np.abs(eo), gids), "mse_vs_old": T.clustered(e ** 2 - eo ** 2, gids)}
    for pos in C.POSITIONS:
        mk = pos_arr == pos
        xo, xn = np.array(store["old"]["raw"])[mk], np.array(store["new"]["raw"])[mk]
        res["spearman_old_new"][pos] = C._pearson(C._ranks(list(xo)), C._ranks(list(xn)))
        res["by_position"][pos] = {"n": int(mk.sum()), "bias_raw_old": float((xo - act[mk]).mean()), "bias_raw_new": float((xn - act[mk]).mean())}
        for k in cand:
            e = np.array(store[k]["refit"])[mk] - act[mk]
            eo = np.array(store["old"]["refit"])[mk] - act[mk]
            res["by_position"][pos]["mse_refit_" + k] = float((e ** 2).mean())
            if k == "new":
                res["by_position"][pos]["mse_refit_diff"] = T.clustered(e ** 2 - eo ** 2, [g for g, m in zip(gids, mk) if m])
    for ss in SEASONS:
        mk = np.array([g[0] == ss for g in gids])
        e, eo = np.array(store["new"]["refit"])[mk] - act[mk], np.array(store["old"]["refit"])[mk] - act[mk]
        res["by_season"][ss] = {"mse_refit_diff": float((e ** 2 - eo ** 2).mean()), "mae_refit_diff": float((np.abs(e) - np.abs(eo)).mean())}
    keys = sorted(set(gids))
    by_g = {}
    for i, g in enumerate(gids):
        by_g.setdefault(g, []).append(i)
    for kind in ("refit", "raw"):
        t = {}
        for k in cand:
            xs = np.array(store[k][kind])
            t10, t1, t3 = [], [], []
            for g in keys:
                ix = np.array(by_g[g])
                order = ix[np.argsort(-xs[ix], kind="stable")]
                t10.append(float(act[order[:10]].mean())); t1.append(float(act[order[0]])); t3.append(float(act[order[:3]].mean()))
            t[k] = {"top10": np.array(t10), "top1": np.array(t1), "top3": np.array(t3)}
        res["top"][kind] = {"weeks": len(keys)}
        for m in ("top10", "top3", "top1"):
            d = t["new"][m] - t["old"][m]
            res["top"][kind][m] = {"old": float(t["old"][m].mean()), "new": float(t["new"][m].mean()), "diff": float(d.mean()), "se": float(d.std(ddof=1) / math.sqrt(len(d)))}
            res["top"][kind][m]["weeks_better"] = int((d > 0).sum()); res["top"][kind][m]["weeks_worse"] = int((d < 0).sum())
    return res


def main():
    merged = {s: C.load_season(s) for s in SEASONS}
    data = {s: T.load_matches(s, merged[s]) for s in SEASONS}
    p1 = part1(data)
    f = p1["all_seasons_fit"]
    new = (round(f["base"], 2), round(f["slope"], 3), (0.05, 0.50))
    print("team level:", json.dumps({k: {m: round(v[m], 4) for m in ("mean", "brier", "logloss")} for k, v in p1["pooled"].items()}))
    for h, fo in p1["folds"].items():
        print(h, fo["fit"], "old", round(fo["old"]["brier"], 4), round(fo["old"]["logloss"], 4), "new", round(fo["new"]["brier"], 4), round(fo["new"]["logloss"], 4), "actual", round(fo["actual"], 3))
    print("by fdr", p1["cs_rate_by_fdr"], "all-seasons fit", f, "-> constants", new)
    p2 = part2(data, new)
    print(json.dumps(p2, indent=1, default=float)[:6000])
    OUT.write_text(json.dumps({"version": 1, "candidate": {"base": new[0], "slope": new[1], "range": list(new[2])}, "team": p1, "xp": p2}, indent=1, default=float) + "\n")


if __name__ == "__main__":
    main()
