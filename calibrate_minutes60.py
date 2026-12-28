"""Read-only backtest: model P(60+ minutes) separately from P(start). Changes NO live constant (ai_team.py / start_model.py untouched).

Run: /usr/bin/python3 calibrate_minutes60.py     (needs numpy; writes docs/minutes60_backtest.json; the tables in docs/minutes60_backtest.md)

Data: vaastav merged_gw.csv for 2023-24, 2024-25, 2025-26 (cached in /tmp/claude-0/calib by calibrate.py). One row per player and gameweek where
his club had ONE match (double gameweeks are left out: "played 60+" is per match), gameweek 6+, at least 3 earlier club matches. Features come only
from earlier gameweeks. Every number is leave-one-season-out: the models for season S are fitted on the other two.

Part 1  P(60+): current implied figures (mp^2 for the appearance point, mp for the clean sheet, as ai_team.model_xp uses them) vs the start model
        (refitted without the holdout), start x P(60 | start), and logistic models fitted straight on "played 60+".
Part 2  Swap P(any minutes) + P(60+) into the appearance point and P(60+) into the clean-sheet term of model_xp, rebuilt term by term (and
        checked to equal ai_team.model_xp), then compare MAE / squared error of the gameweek's points, with and without the per-position linear
        refit that calibrate.py / learn.py apply, and the appearance / clean-sheet components alone.
Part 3  The sub effect: starters taken off before 60, substitutes who come on.
Not in the data: fitness (FPL chance of playing) and news; the fitness multiplier of start_model.py is a plain factor on every minutes figure, so it
cancels in the comparison and is not modelled here."""
from __future__ import annotations
import bisect
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_team                      # noqa: E402
import calibrate as C               # noqa: E402
import calibrate_start as CS        # noqa: E402

SEASONS = ("2023-24", "2024-25", "2025-26")
OUT = Path(__file__).resolve().parent / "docs" / "minutes60_backtest.json"
FIRST_GW, MIN_TEAM_MATCHES = 6, 3
POS = ("GKP", "DEF", "MID", "FWD")
S_FEATS = ["ss", "ms", "s1", "s2", "s3", "rec", "m3"]
X_FEATS = ["p1", "p2", "p3", "r60", "ss60", "sany", "st60"]
P_FEATS = ["dDEF", "dMID", "dFWD"]
SETS = {"S": S_FEATS, "F": S_FEATS + X_FEATS, "FP": S_FEATS + X_FEATS + P_FEATS}
Q_PRIOR, Q_N = 0.83, 3.0                 # shrinkage of "a start lasts 60+" towards the league rate


# ------------------------------------------------------------------ data
def feats(mins, mxs, sts, tm):
    """mins / mxs / sts: per earlier club match, oldest first (minutes summed, longest single match, started)."""
    base = CS.features_from(sts, mins, tm)
    l3 = [1 if x >= 60 else 0 for x in mxs[-3:]]
    r60 = sum(w * s for w, s in zip(CS.REC_W, l3)) / sum(CS.REC_W)
    n60 = sum(1 for x in mxs if x >= 60)
    nst = sum(sts)
    n60s = sum(1 for x, s in zip(mxs, sts) if s and x >= 60)
    extra = [l3[2], l3[1], l3[0], r60, n60 / tm, sum(1 for x in mxs if x > 0) / tm, (n60s + Q_PRIOR * Q_N) / (nst + Q_N)]
    return base + extra


def season_rows(season):
    raw = C.load_season(season)
    by_pl, team_rounds = {}, {}
    for r in raw:
        rd = int(r["round"])
        team_rounds.setdefault(r["team"], set()).add(rd)
        by_pl.setdefault(r["element"], []).append(r)
    out = []
    for eid, rs in by_pl.items():
        rs.sort(key=lambda r: int(r["round"]))
        rounds = {}
        for r in rs:
            d = rounds.setdefault(int(r["round"]), {"min": 0.0, "mx": 0.0, "st": 0, "n": 0, "pts": 0.0, "cs": 0.0})
            m = C._f(r["minutes"])
            d["min"] += m; d["mx"] = max(d["mx"], m); d["st"] = max(d["st"], int(C._f(r["starts"])))
            d["n"] += 1; d["pts"] += C._f(r["total_points"]); d["cs"] += C._f(r["clean_sheets"])
        flo = [{"round": int(r["round"]), "position": r["position"], **{k: C._f(r.get(k)) for k in (
            "minutes", "expected_goals", "expected_assists", "clean_sheets", "expected_goals_conceded", "saves",
            "defensive_contribution", "bonus")}} for r in rs]
        rnums = [f["round"] for f in flo]
        for t, cur in rounds.items():
            if t < FIRST_GW or cur["n"] != 1:
                continue
            team = [r["team"] for r in rs if int(r["round"]) == t][0]
            tr = sorted(x for x in team_rounds[team] if x < t)
            if len(tr) < MIN_TEAM_MATCHES:
                continue
            pr = [rounds.get(x) for x in tr]
            mins = [(p["min"] if p else 0.0) for p in pr]
            mxs = [(p["mx"] if p else 0.0) for p in pr]
            sts = [(1 if (p and p["st"]) else 0) for p in pr]
            prior_min = sum(mins)
            if prior_min <= 0:
                continue
            el = C.build_el(flo[:bisect.bisect_left(rnums, t)])
            pos = C.norm_pos(rs[0]["position"])
            f = feats(mins, mxs, sts, len(tr))
            rec = [min(90.0, m) for m in mins[-3:]]
            out.append({"season": season, "id": eid, "t": t, "pos": pos, "x": f, "tm": len(tr), "prior_min": prior_min,
                        "y_any": 1.0 if cur["min"] > 0 else 0.0, "y_st": float(cur["st"]), "y60": 1.0 if cur["mx"] >= 60 else 0.0,
                        "min": cur["min"], "pts": cur["pts"], "cs": cur["cs"], "el": el, "recent": rec})
    return out


def design(rows, names):
    allnames = SETS["FP"]
    X = np.array([r["x"] + [1.0 if r["pos"] == p else 0.0 for p in ("DEF", "MID", "FWD")] for r in rows])
    return X[:, [allnames.index(n) for n in names]]


# ------------------------------------------------------------------ stats
def brier(p, y):
    return (p - y) ** 2


def logloss(p, y):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def cluster_se(d, groups):
    """SE of mean(d) with rows clustered by player-season (a player's gameweeks are not independent)."""
    d = np.asarray(d, float)
    n = len(d)
    mu = d.mean()
    sums = {}
    for v, g in zip(d - mu, groups):
        sums[g] = sums.get(g, 0.0) + v
    return float(math.sqrt(sum(s * s for s in sums.values())) / n)


def paired(a, b, groups):
    """mean(a - b) and its clustered SE (a, b: per-row losses)."""
    d = np.asarray(a) - np.asarray(b)
    return round(float(d.mean()), 5), round(cluster_se(d, groups), 5)


def calib(p, y, n=10):
    out = []
    for ix in np.array_split(np.argsort(p), n):
        out.append({"pred": round(float(p[ix].mean()), 3), "actual": round(float(y[ix].mean()), 3), "n": int(len(ix))})
    return out


def fit_pred(Xtr, ytr, Xte):
    return CS.predict(CS.irls(Xtr, ytr), Xte)


# ------------------------------------------------------------------ model_xp rebuilt term by term
def comps(el, pos):
    """(rest, cs_term): everything in model_xp's per-fixture bracket except the appearance 1 + mp, for a neutral (FDR 3) fixture, no Understat window."""
    mins = el["minutes"]
    w = min(1.0, mins / ai_team.SHRINK_MINUTES)
    pr = ai_team.PRIOR[pos]
    xg90 = w * el["expected_goals_per_90"] + (1 - w) * pr["xg"]
    xa90 = w * el["expected_assists_per_90"] + (1 - w) * pr["xa"]
    xg90, xa90 = ai_team.blend_recent(xg90, xa90, None)
    attack = xg90 * ai_team.GOAL_PTS[pos] + xa90 * 3
    pk, cn = ai_team.set_piece_boosts(el, pos, None)
    attack += pk * ai_team.GOAL_PTS[pos] + cn * 3
    cs90 = w * el["clean_sheets_per_90"] + (1 - w) * pr["cs"]
    saves = el["saves_per_90"] / 3 if pos == "GKP" else 0.0
    return {"w": w, "attack": attack, "cs90": cs90, "xgc90": el["expected_goals_conceded_per_90"], "saves": saves, "pr": pr}


def rest_cs(el, pos, gws_played):
    c = comps(el, pos)
    fdr = 3
    fdr_cs = max(ai_team.FDR_CS_RANGE[0], min(ai_team.FDR_CS_RANGE[1], ai_team.FDR_CS_BASE - ai_team.FDR_CS_SLOPE * (fdr - 3)))
    fdr_att = ai_team.FDR_ATT_BASE - ai_team.FDR_ATT_SLOPE * fdr
    cs = 0.5 * c["cs90"] + 0.5 * fdr_cs
    concede = c["xgc90"] / 2 if pos in ("GKP", "DEF") else 0.0
    bonus = el["bonus"] / max(1, gws_played) * 0.5 * c["w"]
    defcon = 0.0
    thr = ai_team.DEFCON_THRESHOLD.get(pos)
    if thr:
        mu = c["w"] * el["defensive_contribution_per_90"] + (1 - c["w"]) * c["pr"]["dc"]
        defcon = 2.0 / (1.0 + math.exp(-(mu - thr) / (0.18 * thr)))
    rest = c["attack"] * fdr_att + c["saves"] - concede + bonus + defcon
    return rest, cs * ai_team.CS_PTS[pos]


def mp_of(el, gws_played, recent):
    mp = min(1.0, el["minutes"] / (90.0 * max(1, gws_played)))
    if recent and len(recent) >= 2:
        mp = 0.5 * mp + 0.5 * min(1.0, sum(min(90, m) for m in recent) / (90.0 * len(recent)))
    return mp


def fx():
    return [{"fdr": 3, "opp": "X", "side": "H"}]


# ------------------------------------------------------------------ main
def main():
    rows = []
    for s in SEASONS:
        rows += season_rows(s)
    n = len(rows)
    seas = np.array([r["season"] for r in rows])
    pos = np.array([r["pos"] for r in rows])
    grp = [(r["season"], r["id"]) for r in rows]
    y60 = np.array([r["y60"] for r in rows]); yst = np.array([r["y_st"] for r in rows]); yany = np.array([r["y_any"] for r in rows])
    prior_min = np.array([r["prior_min"] for r in rows])
    regular = prior_min >= C.MIN_PRIOR_MINUTES
    print(f"rows {n} (regulars {int(regular.sum())}); 60+ rate {y60.mean():.3f}, start rate {yst.mean():.3f}, any {yany.mean():.3f}")

    # ---- replica check and implied minutes figures
    mp_s, mp_l, rest, cst, xp0_s, xp0_l = [], [], [], [], [], []
    maxdiff = 0.0
    for r in rows:
        g = r["t"] - 1
        a = mp_of(r["el"], g, None); b = mp_of(r["el"], g, r["recent"])
        rs_, cs_ = rest_cs(r["el"], r["pos"], g)
        mp_s.append(a); mp_l.append(b); rest.append(rs_); cst.append(cs_)
        for mp, rc in ((a, None), (b, r["recent"])):
            mine = mp * (1 + mp + rs_ + cs_)
            ref = ai_team.model_xp(r["el"], fx(), g, None, rc)
            maxdiff = max(maxdiff, abs(mine - ref))
    mp_s, mp_l, rest, cst = map(np.array, (mp_s, mp_l, rest, cst))
    print("max |rebuilt - ai_team.model_xp| =", maxdiff)
    assert maxdiff < 1e-9

    # ---- leave-one-season-out models
    pred = {k: np.zeros(n) for k in ("start_S", "start_x_q", "start_x_qi", "d_S", "d_F", "d_FP", "two_stage", "any_FP", "any_S")}
    emin = np.zeros(n)
    for h in SEASONS:
        te, tr = seas == h, seas != h
        # start model refit without the holdout (same features and ridge as calibrate_start)
        XS = design(rows, SETS["S"]); XF = design(rows, SETS["F"]); XP = design(rows, SETS["FP"])
        ps = fit_pred(XS[tr], yst[tr], XS)
        pred["start_S"][te] = ps[te]
        q_pos = {p: float(y60[tr & (pos == p) & (yst == 1)].mean()) for p in POS}
        q_all = float(y60[tr & (yst == 1)].mean())
        pred["start_x_q"][te] = (ps * np.array([q_pos[p] for p in pos]))[te]
        # same, with the player's own shrunk "starts last 60+" rate instead of the position mean
        qi = XF[:, SETS["F"].index("st60")]
        pred["start_x_qi"][te] = (ps * qi)[te]
        pred["d_S"][te] = fit_pred(XS[tr], y60[tr], XS)[te]
        pred["d_F"][te] = fit_pred(XF[tr], y60[tr], XF)[te]
        dfp = fit_pred(XP[tr], y60[tr], XP)
        pred["d_FP"][te] = dfp[te]
        pst = fit_pred(XP[tr], yst[tr], XP)
        st_rows = tr & (yst == 1)
        p60_st = fit_pred(XP[st_rows], y60[st_rows], XP)
        # P(60+) = P(start) x P(60+ | start) + P(sub on) x P(60+ | sub on): a substitute reaching 60 is rare but not zero
        sub_rows = tr & (yst == 0) & (yany == 1)
        p_on = fit_pred(XP[tr & (yst == 0)], yany[tr & (yst == 0)], XP)
        r60_sub = float(y60[sub_rows].mean())
        pred["two_stage"][te] = (pst * p60_st + (1 - pst) * p_on * r60_sub)[te]
        pred["any_FP"][te] = fit_pred(XP[tr], yany[tr], XP)[te]
        pred["any_S"][te] = fit_pred(XS[tr], yany[tr], XS)[te]
        # expected share of a game (minutes / 90): ridge regression on the same features
        Z = np.c_[np.ones(n), (XP - XP[tr].mean(0)) / (XP[tr].std(0) + 1e-9)]
        mins90 = np.array([r["min"] for r in rows]) / 90.0
        A = Z[tr].T @ Z[tr] + 1.0 * np.diag([0] + [1] * (Z.shape[1] - 1))
        beta = np.linalg.solve(A, Z[tr].T @ mins90[tr])
        emin[te] = np.clip(Z @ beta, 0, 1)[te]

    cands = {
        "constant (train 60+ rate)": np.array([y60[seas != s].mean() for s in seas]),
        "implied now, appearance: mp^2 (live mp)": mp_l ** 2,
        "implied now, appearance: mp^2 (season mp)": mp_s ** 2,
        "implied now, clean sheet: mp (live mp)": mp_l,
        "implied now, clean sheet: mp (season mp)": mp_s,
        "P(start) as P(60+)": pred["start_S"],
        "P(start) x position P(60+|start)": pred["start_x_q"],
        "P(start) x player's own P(60+|start)": pred["start_x_qi"],
        "logistic, start features": pred["d_S"],
        "logistic, + 60+ history": pred["d_F"],
        "logistic, + position": pred["d_FP"],
        "two-stage start x P(60|start)": pred["two_stage"],
    }
    ref_key = "P(start) x position P(60+|start)"
    cur_key = "implied now, clean sheet: mp (live mp)"
    cur2_key = "implied now, appearance: mp^2 (live mp)"
    p1 = {}
    sets = {"all (1+ prior minute)": np.ones(n, bool), "regulars (270+ prior minutes)": regular, "fringe (1-269 prior minutes)": ~regular}
    res = {"rows": n, "regulars": int(regular.sum()), "rate_60": round(float(y60.mean()), 4), "rate_start": round(float(yst.mean()), 4),
           "rate_any": round(float(yany.mean()), 4), "replica_max_diff": maxdiff, "part1": {}}
    for sname, msk in sets.items():
        tab = {}
        for k, p in cands.items():
            b, ll = brier(p, y60)[msk], logloss(p, y60)[msk]
            row = {"brier": round(float(b.mean()), 4), "logloss": round(float(ll.mean()), 4),
                   "brier_by_season": {s: round(float(brier(p, y60)[msk & (seas == s)].mean()), 4) for s in SEASONS},
                   "brier_by_pos": {q: round(float(brier(p, y60)[msk & (pos == q)].mean()), 4) for q in POS}}
            g = [grp[i] for i in np.where(msk)[0]]
            row["vs_ref_brier"] = paired(brier(p, y60)[msk], brier(cands[ref_key], y60)[msk], g)
            row["vs_implied_cs_brier"] = paired(brier(p, y60)[msk], brier(cands[cur_key], y60)[msk], g)
            tab[k] = row
        res["part1"][sname] = tab
    res["calibration_all"] = {k: calib(cands[k], y60) for k in (cur_key, cur2_key, ref_key, "logistic, + position", "two-stage start x P(60|start)")}
    res["calibration_regulars"] = {k: calib(cands[k][regular], y60[regular]) for k in (cur_key, cur2_key, ref_key, "logistic, + position")}
    res["calibration_by_pos"] = {q: {k: calib(cands[k][pos == q], y60[pos == q], 5) for k in (cur_key, ref_key, "logistic, + position")} for q in POS}
    # the start model's own score on starting, and the any-minutes model
    res["start_brier"] = {"start_S (refit)": round(float(brier(pred["start_S"], yst).mean()), 4),
                          "constant": round(float(brier(np.full(n, yst.mean()), yst).mean()), 4)}
    res["any_brier"] = {"any_FP": round(float(brier(pred["any_FP"], yany).mean()), 4), "any_S": round(float(brier(pred["any_S"], yany).mean()), 4),
                        "implied mp": round(float(brier(mp_l, yany).mean()), 4), "constant": round(float(brier(np.full(n, yany.mean()), yany).mean()), 4)}
    # deployed start_model.json: fitted on 2024-25 + 2025-26, so only 2023-24 is out of sample
    import start_model
    m = start_model.MODEL
    XS = design(rows, SETS["S"])
    z = m["weights"][0] + ((XS - np.array(m["mu"])) / np.array(m["sd"])) @ np.array(m["weights"][1:])
    dep = 1 / (1 + np.exp(-z))
    q_pos23 = {p: float(y60[(seas != "2023-24") & (pos == p) & (yst == 1)].mean()) for p in POS}
    dep60 = dep * np.array([q_pos23[p] for p in pos])
    t23 = seas == "2023-24"
    res["deployed_start_model_2023_24"] = {
        "n": int(t23.sum()), "brier_start": round(float(brier(dep, yst)[t23].mean()), 4),
        "brier_start_refit_loso": round(float(brier(pred["start_S"], yst)[t23].mean()), 4),
        "brier_60_dep_x_q": round(float(brier(dep60, y60)[t23].mean()), 4),
        "brier_60_refit_x_q": round(float(brier(pred["start_x_q"], y60)[t23].mean()), 4),
        "brier_60_logistic_FP": round(float(brier(pred["d_FP"], y60)[t23].mean()), 4),
        "brier_60_implied_cs_mp": round(float(brier(mp_l, y60)[t23].mean()), 4)}

    # ---------------------------------------------------------------- part 2: points
    actual = np.array([r["pts"] for r in rows])
    app_act = np.where(np.array([r["min"] for r in rows]) >= 60, 2.0, np.where(np.array([r["min"] for r in rows]) > 0, 1.0, 0.0))
    cs_pts = np.array([ai_team.CS_PTS[r["pos"]] for r in rows])
    cs_act = np.array([r["cs"] for r in rows]) * cs_pts
    p1v, p60v = pred["any_FP"], pred["d_FP"]
    pany_s = pred["any_S"]

    def variants(mp):
        return {
            "V0 current": mp * (1 + mp + rest + cst),
            "V1 appearance = P(any) + P(60+)": p1v + p60v + mp * (rest + cst),
            "V2 clean sheet x P(60+)": mp * (1 + mp + rest) + p60v * cst,
            "V3 both": p1v + p60v + mp * rest + p60v * cst,
            "V4 both, other terms x expected minutes": p1v + p60v + emin * rest + p60v * cst,
            "V5 current form, mp = expected minutes": emin * (1 + emin + rest + cst),
            "V6 both, start-model route (P(any) + start x P(60|start))": pany_s + pred["start_x_q"] + mp * rest + pred["start_x_q"] * cst,
            "V7 appearance = P(any) + P(start) (the 'start' approximation)": pany_s + pred["start_S"] + mp * (rest + cst),
            "V8 clean sheet x P(start) x P(60|start)": mp * (1 + mp + rest) + pred["start_x_q"] * cst,
            "V3-oracle (true minutes, bound)": yany + y60 + mp * rest + y60 * cst,
        }

    def refit(xp):
        """per-position linear refit on the other two seasons (as learn.py / calibrate.py), applied to each holdout."""
        out = np.zeros(n)
        for h in SEASONS:
            for q in POS:
                tr = (seas != h) & (pos == q)
                a, b = C.fit_linear(list(xp[tr]), list(actual[tr]), 0.0)
                te = (seas == h) & (pos == q)
                out[te] = np.maximum(0.0, a + b * xp[te])
        return out

    res["part2"] = {}
    comp_tab = {}
    for mpname, mp in (("live mp (recent 3 + season)", mp_l), ("season mp (as calibrate.py)", mp_s)):
        V = variants(mp)
        tab = {}
        for sname, msk in sets.items():
            if sname.startswith("fringe") and False:
                continue
            for pname, pm in (("all positions", np.ones(n, bool)), ("DEF+GKP", (pos == "DEF") | (pos == "GKP")), ("MID+FWD", (pos == "MID") | (pos == "FWD"))):
                m_ = msk & pm
                g = [grp[i] for i in np.where(m_)[0]]
                base_raw = V["V0 current"]; base_ref = refit(base_raw)
                v7k = [k for k in V if k.startswith("V7")][0]
                v7_ref = refit(V[v7k])
                for vk, xp in V.items():
                    xr = refit(xp)
                    row = {}
                    for lab, x, b0 in (("raw", xp, base_raw), ("refit", xr, base_ref)):
                        e, e0 = (x - actual)[m_], (b0 - actual)[m_]
                        row[lab] = {"mae": round(float(np.abs(e).mean()), 4), "mse": round(float((e ** 2).mean()), 4),
                                    "bias": round(float(e.mean()), 4),
                                    "d_mae": paired(np.abs(e), np.abs(e0), g), "d_mse": paired(e ** 2, e0 ** 2, g),
                                    "d_mse_vs_V7": paired(e ** 2, ((V[v7k] if lab == "raw" else v7_ref) - actual)[m_] ** 2, g),
                                    "d_mse_by_season": {s: paired((e ** 2)[seas[m_] == s], (e0 ** 2)[seas[m_] == s],
                                                                  [gg for gg, ss in zip(g, seas[m_]) if ss == s]) for s in SEASONS}}
                    tab.setdefault(sname, {}).setdefault(pname, {})[vk] = row
        res["part2"][mpname] = tab

    # components alone (live mp)
    mp = mp_l
    comp = {}
    for sname, msk in sets.items():
        d = {}
        app_now = mp * (1 + mp)
        app_alt = p1v + p60v
        g = [grp[i] for i in np.where(msk)[0]]
        d["appearance"] = {"now_mse": round(float(((app_now - app_act) ** 2)[msk].mean()), 4), "alt_mse": round(float(((app_alt - app_act) ** 2)[msk].mean()), 4),
                           "d_mse": paired(((app_alt - app_act) ** 2)[msk], ((app_now - app_act) ** 2)[msk], g),
                           "now_bias": round(float((app_now - app_act)[msk].mean()), 4), "alt_bias": round(float((app_alt - app_act)[msk].mean()), 4),
                           "mean_actual": round(float(app_act[msk].mean()), 4)}
        for pname, pm in (("DEF+GKP", (pos == "DEF") | (pos == "GKP")), ("MID", pos == "MID"), ("DEF", pos == "DEF"), ("GKP", pos == "GKP")):
            m_ = msk & pm
            g = [grp[i] for i in np.where(m_)[0]]
            now_, alt_ = mp * cst, p60v * cst
            # the same clean-sheet term with the player's own chance dropped: both variants share cst, so the gain is purely the minutes factor
            d["cs_" + pname] = {"n": int(m_.sum()), "now_mse": round(float(((now_ - cs_act) ** 2)[m_].mean()), 4), "alt_mse": round(float(((alt_ - cs_act) ** 2)[m_].mean()), 4),
                                "d_mse": paired(((alt_ - cs_act) ** 2)[m_], ((now_ - cs_act) ** 2)[m_], g),
                                "now_bias": round(float((now_ - cs_act)[m_].mean()), 4), "alt_bias": round(float((alt_ - cs_act)[m_].mean()), 4),
                                "mean_actual": round(float(cs_act[m_].mean()), 4), "mean_cs_term": round(float(cst[m_].mean()), 4)}
        comp[sname] = d
    res["components"] = comp
    dg = (pos == "DEF") | (pos == "GKP")
    res["cs_calibration_def_gkp"] = {
        "now (mp x cs term)": calib((mp * cst)[dg & regular], cs_act[dg & regular], 8),
        "alt (P60 x cs term)": calib((p60v * cst)[dg & regular], cs_act[dg & regular], 8)}
    # clean-sheet term vs the realised clean-sheet rate when he plays 60+: how good is the cs term itself?
    pl60 = dg & (y60 == 1) & regular
    res["cs_when_60"] = {"mean_cs_term_pts": round(float(cst[pl60].mean()), 4), "actual_cs_pts": round(float(cs_act[pl60].mean()), 4)}

    # ---------------------------------------------------------------- part 3: sub effect
    sub = {}
    mins_all = np.array([r["min"] for r in rows])
    for sname, msk in sets.items():
        d = {}
        for q in POS + ("all",):
            m_ = msk & ((pos == q) if q != "all" else np.ones(n, bool))
            st = m_ & (yst == 1)
            on = m_ & (yst == 0) & (yany == 1)
            d[q] = {"rows": int(m_.sum()), "starts": int(st.sum()), "start_rate": round(float(st.sum() / max(1, m_.sum())), 3),
                    "starters_off_before_60": round(float((mins_all[st] < 60).mean()), 4) if st.sum() else None,
                    "starters_mean_min": round(float(mins_all[st].mean()), 1) if st.sum() else None,
                    "starters_off_before_60_mean_min": round(float(mins_all[st & (mins_all < 60)].mean()), 1) if (st & (mins_all < 60)).sum() else None,
                    "sub_on": int(on.sum()), "sub_share_of_appearances": round(float(on.sum() / max(1, (m_ & (yany == 1)).sum())), 3),
                    "sub_mean_min": round(float(mins_all[on].mean()), 1) if on.sum() else None,
                    "sub_reach_60": round(float((mins_all[on] >= 60).mean()), 4) if on.sum() else None,
                    "points_start_approx_error": None}
            # appearance points if "start = 2, sub on = 1" were used instead of the minutes rule
            approx = np.where(yst == 1, 2.0, np.where(yany == 1, 1.0, 0.0))
            d[q]["app_points_start_rule_vs_actual_mean"] = round(float((approx - app_act)[m_].mean()), 4)
            d[q]["app_points_start_rule_mae"] = round(float(np.abs(approx - app_act)[m_].mean()), 4)
            d[q]["points_start_approx_error"] = None
            if q in ("GKP", "DEF", "MID"):
                cs_rate60 = float(cs_act[m_ & (y60 == 1)].mean() / ai_team.CS_PTS[q]) if (m_ & (y60 == 1)).sum() else 0.0
                lost = float(((mins_all[st] < 60)).mean()) * cs_rate60 * ai_team.CS_PTS[q] if st.sum() else 0.0
                d[q]["cs_points_missed_per_start"] = round(lost, 4)       # share of starters off before 60 x (clean-sheet rate of 60+ players) x CS points
                d[q]["cs_rate_when_60"] = round(cs_rate60, 3)
        sub[sname] = d
    res["sub_effect"] = sub
    q = np.quantile(mins_all[(yst == 1) & regular], [0.05, 0.1, 0.25, 0.5, 0.75])
    res["starter_minutes_quantiles_regulars"] = [round(float(x), 1) for x in q]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1) + "\n")

    # ---------------------------------------------------------------- printout
    print("\nPART 1  Brier for played-60+ (lower is better); vs ref = start x position P(60|start): diff +- clustered SE")
    for sname in sets:
        print(f"\n  {sname}")
        for k, r in res["part1"][sname].items():
            print(f"   {k:44}{r['brier']:8.4f}{r['logloss']:8.4f}   vs ref {r['vs_ref_brier'][0]:+.4f}+-{r['vs_ref_brier'][1]:.4f}   vs mp {r['vs_implied_cs_brier'][0]:+.4f}+-{r['vs_implied_cs_brier'][1]:.4f}")
    print("\n  start Brier", res["start_brier"], " any-minutes Brier", res["any_brier"])
    print("  deployed start model on 2023-24 (clean):", res["deployed_start_model_2023_24"])
    print("\nPART 2  points MAE / MSE, V0 vs variants (live mp), regulars, all positions")
    for pn in ("all positions", "DEF+GKP", "MID+FWD"):
        for sn in ("regulars (270+ prior minutes)", "all (1+ prior minute)"):
            print(f"\n  {pn} / {sn}")
            for vk, r in res["part2"]["live mp (recent 3 + season)"][sn][pn].items():
                a, b = r["raw"], r["refit"]
                print(f"   {vk:44} raw mae {a['mae']:.4f} mse {a['mse']:.4f} dMSE {a['d_mse'][0]:+.4f}+-{a['d_mse'][1]:.4f} | refit mae {b['mae']:.4f} mse {b['mse']:.4f} dMSE {b['d_mse'][0]:+.4f}+-{b['d_mse'][1]:.4f}")
    print("\nCOMPONENTS (live mp)")
    for sn, d in comp.items():
        print(" ", sn)
        for k, v in d.items():
            print("   ", k, v)
    print("\nCS calibration DEF+GKP regulars", json.dumps(res["cs_calibration_def_gkp"]))
    print("cs when 60+", res["cs_when_60"])
    print("\nSUB EFFECT")
    for sn, d in sub.items():
        print(" ", sn)
        for q_, v in d.items():
            print("   ", q_, v)
    print("starter minutes quantiles (5,10,25,50,75%) regulars:", res["starter_minutes_quantiles_regulars"])


if __name__ == "__main__":
    main()
