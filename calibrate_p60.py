"""Fit minutes_model.json (P(plays) and P(plays 60+) for ai_team.model_xp) and re-run the backtest that decided to use it.

Run: /usr/bin/python3 calibrate_p60.py          (needs numpy; vaastav files cached in /tmp/claude-0/calib by calibrate.py)
          /usr/bin/python3 calibrate_p60.py --no-write    (backtest only, leaves minutes_model.json alone)

Rows and features are calibrate_minutes60.py's (one-match gameweeks, GW6+, 3+ earlier club matches, 1+ prior minute, features from earlier gameweeks only).
The shipped model uses only inputs the live data has: season starts / minutes share and the last three matches' starts, minutes and 60+ flags
(calibrate_minutes60's "S" features plus p1 p2 p3 r60). Everything below is leave-one-season-out: the models for season S are fitted on the other two.

Backtest = real `ai_team.model_xp` with and without `minutes=` (neutral FDR-3 fixture, no Understat window, as calibrate.py), per-position linear refit
on the other seasons (what learn.py does). Reported: points MSE / MAE, weekly Spearman, weekly top-10 mean points (regulars, 0.8 model + 0.2 form,
refit), and the captain on ownership-weighted squads (calibrate_captain.py's draw, `ai_team.captain_order`). Standard errors: points are paired and
clustered by player-season; weekly figures are paired by gameweek and the SE is taken across gameweeks."""
from __future__ import annotations
import json
import math
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_team                      # noqa: E402
import calibrate as C               # noqa: E402
import calibrate_captain as CC      # noqa: E402
import calibrate_minutes60 as M     # noqa: E402
import calibrate_start as CS        # noqa: E402

OUT_MODEL = Path(__file__).resolve().parent / "minutes_model.json"
OUT_DOC = Path(__file__).resolve().parent / "docs" / "p60_backtest.json"
FEATS = ["ss", "ms", "s1", "s2", "s3", "rec", "m3", "p1", "p2", "p3", "r60"]
SQUADS_PER_GW = 200


def fx():
    return [{"fdr": 3, "opp": "X", "side": "H"}]


def se_gw(d):
    d = np.asarray(d, float)
    return float(d.mean()), float(d.std(ddof=1) / math.sqrt(len(d)))


def main(write=True):
    rows = []
    for s in M.SEASONS:
        rows += M.season_rows(s)
    n = len(rows)
    seas = np.array([r["season"] for r in rows]); pos = np.array([r["pos"] for r in rows]); gw = np.array([r["t"] for r in rows])
    y_any = np.array([r["y_any"] for r in rows]); y60 = np.array([r["y60"] for r in rows]); actual = np.array([r["pts"] for r in rows])
    regular = np.array([r["prior_min"] >= C.MIN_PRIOR_MINUTES for r in rows])
    X = np.array([r["x"][:len(FEATS)] for r in rows])
    grp = [(r["season"], r["id"]) for r in rows]
    # ---- leave-one-season-out probabilities
    p_any, p60 = np.zeros(n), np.zeros(n)
    for h in M.SEASONS:
        te, tr = seas == h, seas != h
        p_any[te] = M.fit_pred(X[tr], y_any[tr], X)[te]
        p60[te] = np.minimum(p_any, M.fit_pred(X[tr], y60[tr], X))[te]
    brier = lambda p, y: float(((p - y) ** 2).mean())
    mp_live = np.array([M.mp_of(r["el"], r["t"] - 1, r["recent"]) for r in rows])
    probs = {"any": {"model": brier(p_any, y_any), "old mp": brier(mp_live, y_any)},
             "p60": {"model": brier(p60, y60), "old mp (clean sheet use)": brier(mp_live, y60), "old mp^2 (appearance use)": brier(mp_live ** 2, y60)}}
    # ---- expected points with and without the minutes model (the real model_xp)
    gp = [r["t"] - 1 for r in rows]
    xp_old = np.array([ai_team.model_xp(r["el"], fx(), g, None, r["recent"]) for r, g in zip(rows, gp)])
    xp_new = np.array([ai_team.model_xp(r["el"], fx(), g, None, r["recent"], minutes={"any": a, "p60": b}) for r, g, a, b in zip(rows, gp, p_any, p60)])

    def refit(v):
        out = np.zeros(n)
        for h in M.SEASONS:
            for q in M.POS:
                tr = (seas != h) & (pos == q)
                a, b = C.fit_linear(list(v[tr]), list(actual[tr]), 0.0)
                te = (seas == h) & (pos == q)
                out[te] = np.maximum(0, a + b * v[te])
        return out
    r_old, r_new = refit(xp_old), refit(xp_new)
    pts = {}
    for name, m in (("regulars", regular), ("all", np.ones(n, bool)), ("DEF+GKP regulars", regular & np.isin(pos, ["DEF", "GKP"])), ("MID+FWD regulars", regular & np.isin(pos, ["MID", "FWD"]))):
        g = [grp[i] for i in np.where(m)[0]]
        e, e0 = (r_new - actual)[m], (r_old - actual)[m]
        pts[name] = {"mse_old": round(float((e0 ** 2).mean()), 4), "mse_new": round(float((e ** 2).mean()), 4), "d_mse": M.paired(e ** 2, e0 ** 2, g), "d_mae": M.paired(np.abs(e), np.abs(e0), g),
                     "d_mse_by_season": {s: M.paired((e ** 2)[seas[m] == s], (e0 ** 2)[seas[m] == s], [x for x, ss in zip(g, seas[m]) if ss == s]) for s in M.SEASONS}}
    g = [grp[i] for i in np.where(regular)[0]]
    pts["raw new vs refit old (regulars): no learned correction on the new model"] = {"d_mse": M.paired(((xp_new - actual) ** 2)[regular], ((r_old - actual) ** 2)[regular], g)}
    pts["bias (mean xp - actual), refit not applied"] = {q: {"old": round(float((xp_old - actual)[regular & (pos == q)].mean()), 3), "new": round(float((xp_new - actual)[regular & (pos == q)].mean()), 3)} for q in M.POS}
    # ---- ranking: weekly Spearman and top-10, blend with form as the live model (EP_NEXT_WEIGHT)
    meta, hist = {}, {}
    for s in M.SEASONS:
        for r in C.load_season(s):
            k = (s, r["element"], int(r["round"]))
            hist.setdefault((s, r["element"]), {})[int(r["round"])] = hist.get((s, r["element"]), {}).get(int(r["round"]), 0) + C._f(r["total_points"])
            if k not in meta:
                meta[k] = (r["team"], C._f(r.get("selected")), C._f(r.get("value")) / 10.0)
    form4 = np.zeros(n)
    for i, r in enumerate(rows):
        h = hist[(r["season"], r["id"])]
        last = sorted(x for x in h if x < r["t"])[-4:]
        form4[i] = float(np.mean([h[x] for x in last])) if last else 0.0
    W = ai_team.EP_NEXT_WEIGHT
    b_old, b_new = refit((1 - W) * xp_old + W * form4), refit((1 - W) * xp_new + W * form4)
    d10, dsp, share = {s: [] for s in M.SEASONS}, {s: [] for s in M.SEASONS}, {"old": [], "new": []}
    for s in M.SEASONS:
        for g_ in sorted(set(gw[seas == s])):
            idx = np.where((seas == s) & (gw == g_) & regular)[0]
            if len(idx) < 30:
                continue
            tops = {}
            for nm, b in (("old", b_old), ("new", b_new)):
                top = idx[np.argsort(-b[idx])[:10]]
                tops[nm] = (float(actual[top].mean()), float(np.isin(pos[top], ["DEF", "GKP"]).mean()),
                            C._pearson(C._ranks(list(b[idx])), C._ranks(list(actual[idx]))))
            d10[s].append(tops["new"][0] - tops["old"][0]); dsp[s].append(tops["new"][2] - tops["old"][2])
            share["old"].append(tops["old"][1]); share["new"].append(tops["new"][1])
    pooled = lambda d: [x for s in M.SEASONS for x in d[s]]
    rank = {"top10_new_minus_old": {"pooled": se_gw(pooled(d10)), "by_season": {s: se_gw(d10[s]) for s in M.SEASONS}, "gameweeks": len(pooled(d10))},
            "spearman_new_minus_old": {"pooled": se_gw(pooled(dsp)), "by_season": {s: se_gw(dsp[s]) for s in M.SEASONS}},
            "def_gkp_share_of_top10": {"old": float(np.mean(share["old"])), "new": float(np.mean(share["new"]))},
            "mean_xp_by_group_regulars": {grp_: {"old_raw": float(xp_old[regular & mk].mean()), "new_raw": float(xp_new[regular & mk].mean()),
                                                  "old_refit": float(b_old[regular & mk].mean()), "new_refit": float(b_new[regular & mk].mean()), "actual": float(actual[regular & mk].mean())}
                                          for grp_, mk in (("DEF+GKP", np.isin(pos, ["DEF", "GKP"])), ("MID+FWD", np.isin(pos, ["MID", "FWD"])))}}
    # ---- captain on ownership-weighted squads (same squads for old and new: the pool is the same)
    cap = {s: [] for s in M.SEASONS}; cap_max = {s: [] for s in M.SEASONS}; changed = tot = 0
    for s in M.SEASONS:
        rng = random.Random(11)
        for g_ in sorted(set(gw[seas == s])):
            idx = np.where((seas == s) & (gw == g_) & regular)[0]
            if len(idx) < 50:
                continue
            old = {int(i): {"id": int(i), "pos": pos[i], "team": meta[(s, rows[i]["id"], rows[i]["t"])][0], "price": meta[(s, rows[i]["id"], rows[i]["t"])][2],
                            "w": meta[(s, rows[i]["id"], rows[i]["t"])][1], "xp": float(b_old[i]), "act": float(actual[i])} for i in idx}
            new = {i: dict(p, xp=float(b_new[i])) for i, p in old.items()}
            pool = list(old.values())
            tl = tm = 0.0; k = 0
            for _ in range(SQUADS_PER_GW):
                sq = CC.draw_squad(pool, rng)
                if not sq:
                    continue
                ids = [p["id"] for p in sq]
                res = []
                for vals in (old, new):
                    xi, _b = ai_team.pick_xi(ids, vals, "xp")
                    c = ai_team.captain_order(xi, vals, "xp")[0]
                    res.append((vals[c]["act"], vals[max(xi, key=lambda i: vals[i]["xp"])]["act"], c))
                tl += res[1][0] - res[0][0]; tm += res[1][1] - res[0][1]; k += 1; changed += res[0][2] != res[1][2]; tot += 1
            if k:
                cap[s].append(tl / k); cap_max[s].append(tm / k)
    captain = {"new_minus_old_captain_points_per_gw": {"pooled": se_gw(pooled(cap)), "by_season": {s: se_gw(cap[s]) for s in M.SEASONS}},
               "pure_max_xp": {"pooled": se_gw(pooled(cap_max))}, "armband_changed_share": changed / max(1, tot)}
    res = {"rows": n, "regulars": int(regular.sum()), "probability_brier_loso": probs, "points": pts, "ranking": rank, "captain": captain}
    OUT_DOC.parent.mkdir(exist_ok=True)
    OUT_DOC.write_text(json.dumps(res, indent=1, default=lambda o: round(float(o), 5)) + "\n")
    print(json.dumps(res, indent=1, default=lambda o: round(float(o), 5)))
    if write:    # final fit on all three seasons
        doc = {"version": 1, "features": FEATS, "rec_weights": list(CS.REC_W), "fitted_on": "+".join(M.SEASONS) + f" ({n} player-gameweeks)",
               "brier_loso": {k: {kk: round(vv, 4) for kk, vv in v.items()} for k, v in probs.items()}}
        for key, y in (("any", y_any), ("p60", y60)):
            w, mu, sd = CS.irls(X, y)
            doc[key] = {"weights": [round(float(v), 5) for v in w], "mu": [round(float(v), 5) for v in mu], "sd": [round(float(v), 5) for v in sd]}
        OUT_MODEL.write_text(json.dumps(doc, indent=1) + "\n")
        print("wrote", OUT_MODEL)


if __name__ == "__main__":
    main(write="--no-write" not in sys.argv)
