"""Read-only backtest: an xG / goals based team attack-defence rating (Poisson, Dixon-Coles style) against the fixture-difficulty
inputs ai_team.model_xp uses today (FDR guess; bookmaker hooks where present). Changes NO live constant.

NOTE: docs/team_rating_backtest.* were produced with FDR_CS_BASE 0.40 / SLOPE 0.07 (before v1.5.0, which refitted the level to 0.23 / 0.077,
see calibrate_cs_level.py); this script reads the live constants, so a rerun now compares the rating with the refitted FDR chance.

Run: python3 calibrate_team_rating.py   (needs numpy; writes docs/team_rating_backtest.json and prints the tables used in
docs/team_rating_backtest.md)

Data (plain GETs from raw.githubusercontent.com, cached in /tmp/claude-0/calib next to calibrate.py's merged_gw files):
vaastav merged_gw.csv (player-GW rows with xG, team names, scores) and data/<season>/fixtures.csv + teams.csv (FPL's own
team_h_difficulty / team_a_difficulty per fixture, scores, event). 2023-24, 2024-25, 2025-26 (GW1-17 so far).

Rating: log mu(i vs j) = c + h*home + att_i + def_j, ridge-penalised Poisson (att/def shrink to the league mean), time-decayed, fitted
on matches of earlier gameweeks only, target = (1-xw)*goals + xw*xG (xG = sum of the team's players' expected_goals). Hyper-parameters
(ridge, half-life, xG weight) are chosen on the two OTHER seasons by one-step-ahead goal log-likelihood; every held-out number is for
the season left out. Dixon-Coles' low-score correction leaves each team's marginal P(0 goals) unchanged (the tau terms cancel in the
sum), so the clean-sheet chance is exp(-mu_opp) either way; only overdispersion could matter and a logistic recalibration covers it.

Part 1: team-level clean-sheet probability (Brier / log loss) vs the FDR chance model_xp uses (and vs 0.5*own CS rate + 0.5*that, the
structure model_xp has: cs = 0.5*cs90 + 0.5*fdr_cs).
Part 2: model_xp re-scored player-gameweek by player-gameweek (same selection as calibrate.py: GW6+, 270+ prior minutes) with the
fixture multiplier (attack, clean sheet, goals conceded) swapped, evaluated raw and after a per-position linear refit on the other
seasons (as learn.py does), with GW-clustered paired standard errors, plus weekly top-10 / top-1 actual points.
"""
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_team                                   # noqa: E402
import calibrate as C                            # noqa: E402

SEASONS = ("2023-24", "2024-25", "2025-26")
OUT = Path(__file__).resolve().parent / "docs" / "team_rating_backtest.json"
URL = "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data/{s}/{f}.csv"
FIRST_GW = C.FIRST_GW
GRID = [(lam, hl, xw) for lam in (2.0, 5.0, 10.0, 25.0) for hl in (None, 12.0, 24.0) for xw in (0.0, 0.5, 1.0)]
M_ATT = ai_team.FDR_ATT_BASE - ai_team.FDR_ATT_SLOPE * 3        # the model's attack multiplier at a neutral fixture (FDR 3)


# ------------------------------------------------------------------ data
def _get(season, name):
    p = C.CACHE / f"{name}_{season}.csv"
    if not p.exists() or p.stat().st_size < 100:
        import urllib.request
        C.CACHE.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(URL.format(s=season, f=name), p)
    with open(p, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def load_matches(season, merged):
    """Finished matches: id, ev, home / away team index, goals, xG, FPL difficulty (home view, away view)."""
    teams = {int(r["id"]): r["name"] for r in _get(season, "teams")}
    idx = {name: i for i, name in enumerate(sorted(teams.values()))}
    tid = {k: idx[v] for k, v in teams.items()}
    xg = {}
    for r in merged:
        k = (int(r["fixture"]), r["team"])
        xg[k] = xg.get(k, 0.0) + C._f(r.get("expected_goals"))
    out = []
    for f in _get(season, "fixtures"):
        if f["finished"] != "True" or not f["event"] or f["team_h_score"] == "":
            continue
        h, a = int(f["team_h"]), int(f["team_a"])
        out.append({"id": int(f["id"]), "ev": int(float(f["event"])), "h": tid[h], "a": tid[a], "hg": int(f["team_h_score"]),
                    "ag": int(f["team_a_score"]), "hx": xg.get((int(f["id"]), teams[h]), None), "ax": xg.get((int(f["id"]), teams[a]), None),
                    "dh": int(f["team_h_difficulty"]), "da": int(f["team_a_difficulty"])})
    missing = [m for m in out if m["hx"] is None or m["ax"] is None]
    assert len(missing) < 0.02 * len(out), (season, len(missing))
    for m in missing:                                   # a match with no player rows: fall back to goals
        m["hx"] = m["hx"] if m["hx"] is not None else float(m["hg"])
        m["ax"] = m["ax"] if m["ax"] is not None else float(m["ag"])
    return out, idx


# ------------------------------------------------------------------ rating
def fit_rating(matches, t, T, cfg):
    """Ridge Poisson on matches with ev < t. theta = [c, h, att(T), def(T)]; returns theta."""
    lam, hl, xw = cfg
    rows = [m for m in matches if m["ev"] < t]
    n = 2 * len(rows)
    X = np.zeros((n, 2 + 2 * T))
    y = np.zeros(n)
    w = np.ones(n)
    for k, m in enumerate(rows):
        for s, (i, j, home, g, x) in enumerate(((m["h"], m["a"], 1, m["hg"], m["hx"]), (m["a"], m["h"], 0, m["ag"], m["ax"]))):
            r = 2 * k + s
            X[r, 0] = 1
            X[r, 1] = home
            X[r, 2 + i] = 1
            X[r, 2 + T + j] = 1
            y[r] = (1 - xw) * g + xw * x
            if hl:
                w[r] = 0.5 ** ((t - 1 - m["ev"]) / hl)
    L = np.diag([1e-6, 1e-6] + [lam] * (2 * T))
    th = np.zeros(2 + 2 * T)
    th[0] = math.log(max(1e-3, float((w * y).sum() / w.sum())))
    for _ in range(12):
        mu = np.exp(np.clip(X @ th, -6, 3))
        g = X.T @ (w * (y - mu)) - L @ th
        H = X.T @ (X * (w * mu)[:, None]) + L
        step = np.linalg.solve(H, g)
        th = th + step
        if np.abs(step).max() < 1e-7:
            break
    return th


def mu_pair(th, T, i, j, home):
    """Expected goals of team i against j (home = 1 if i is at home)."""
    return math.exp(th[0] + th[1] * home + th[2 + i] + th[2 + T + j])


def feats(th, T, i, j, home):
    """Fixture factors for team i vs j: mu_for, mu_against, attack ratio (vs an average opponent at a neutral venue), defence ratio
    (opponent's expected goals vs the average opponent at a neutral venue), clean-sheet chance exp(-mu_against)."""
    mu_f = mu_pair(th, T, i, j, home)
    mu_a = mu_pair(th, T, j, i, 1 - home)
    others = [k for k in range(T) if k != i]
    base_f = sum(math.exp(th[0] + th[1] * 0.5 + th[2 + i] + th[2 + T + k]) for k in others) / len(others)
    base_a = sum(math.exp(th[0] + th[1] * 0.5 + th[2 + k] + th[2 + T + i]) for k in others) / len(others)
    return {"mu_f": mu_f, "mu_a": mu_a, "ar": mu_f / base_f, "dr": mu_a / base_a, "cs": math.exp(-mu_a)}


def fdr_cs(fdr):
    return max(ai_team.FDR_CS_RANGE[0], min(ai_team.FDR_CS_RANGE[1], ai_team.FDR_CS_BASE - ai_team.FDR_CS_SLOPE * (fdr - 3)))


def fdr_att(fdr):
    return ai_team.FDR_ATT_BASE - ai_team.FDR_ATT_SLOPE * fdr


class Ratings:
    """Rating parameters per (season, cfg, t), computed lazily; fixture features memoised."""

    def __init__(self, data):
        self.data, self.th, self.ft = data, {}, {}

    def theta(self, season, cfg, t):
        k = (season, cfg, t)
        if k not in self.th:
            matches, idx = self.data[season]
            self.th[k] = fit_rating(matches, t, len(idx), cfg)
        return self.th[k]

    def feats(self, season, cfg, t, i, j, home):
        k = (season, cfg, t, i, j, home)
        if k not in self.ft:
            self.ft[k] = feats(self.theta(season, cfg, t), len(self.data[season][1]), i, j, home)
        return self.ft[k]

    def goal_loglik(self, season, cfg):
        """Sum of Poisson log-likelihood of actual goals, matches of GW6+ predicted from earlier gameweeks only."""
        matches, idx = self.data[season]
        T, tot, n = len(idx), 0.0, 0
        for t in sorted({m["ev"] for m in matches if m["ev"] >= FIRST_GW}):
            th = self.theta(season, cfg, t)
            for m in matches:
                if m["ev"] != t:
                    continue
                for (i, j, home, g) in ((m["h"], m["a"], 1, m["hg"]), (m["a"], m["h"], 0, m["ag"])):
                    mu = mu_pair(th, T, i, j, home)
                    tot += g * math.log(mu) - mu - math.lgamma(g + 1)
                    n += 1
        return tot, n


# ------------------------------------------------------------------ stats helpers
def clustered(d, groups):
    """Mean of paired differences d with a GW-clustered SE (and the naive one); overlapping / correlated samples make the naive SE too small."""
    d = np.asarray(d, float)
    n = len(d)
    m = d.mean()
    by = {}
    for x, g in zip(d, groups):
        by.setdefault(g, []).append(x - m)
    se_cl = math.sqrt(sum(sum(v) ** 2 for v in by.values())) / n
    se_nv = float(d.std(ddof=1) / math.sqrt(n)) if n > 1 else float("nan")
    return {"mean": float(m), "se": se_cl, "se_naive": se_nv, "n": n, "t": float(m / se_cl) if se_cl > 0 else 0.0}


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def platt_fit(p, y):
    """Logistic recalibration y ~ sigmoid(a + b * logit(p)), Newton."""
    z = logit(np.asarray(p))
    y = np.asarray(y, float)
    a, b = 0.0, 1.0
    for _ in range(25):
        q = 1 / (1 + np.exp(-(a + b * z)))
        g = np.array([(y - q).sum(), ((y - q) * z).sum()])
        W = q * (1 - q)
        H = np.array([[W.sum(), (W * z).sum()], [(W * z).sum(), (W * z * z).sum()]]) + 1e-9 * np.eye(2)
        s = np.linalg.solve(H, g)
        a, b = a + s[0], b + s[1]
        if abs(s).max() < 1e-9:
            break
    return float(a), float(b)


def platt_apply(ab, p):
    z = logit(np.asarray(p))
    return 1 / (1 + np.exp(-(ab[0] + ab[1] * z)))


def auc(p, y):
    """Probability a clean sheet got a higher predicted chance than a conceded game (ties half)."""
    r = C._ranks(list(p))
    y = np.asarray(y)
    n1, n0 = int(y.sum()), int(len(y) - y.sum())
    return float((sum(r[k] for k in range(len(y)) if y[k]) - n1 * (n1 + 1) / 2) / (n1 * n0))


def brier(p, y):
    return (np.asarray(p) - np.asarray(y)) ** 2


def logloss(p, y):
    p = np.clip(np.asarray(p), 1e-4, 1 - 1e-4)
    y = np.asarray(y)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


# ------------------------------------------------------------------ part 1: clean sheets (team level)
def team_rows(season, data, R, cfg):
    """One row per team per finished match GW6+: actual clean sheet, FDR, rating features, own rolling CS rate (before the match)."""
    matches, idx = data[season]
    T = len(idx)
    played = {}                                  # team -> list of (ev, cs) before the current gameweek
    out = []
    for t in sorted({m["ev"] for m in matches}):
        for m in matches:
            if m["ev"] != t:
                continue
            for (i, j, home, fdr, opp_g) in ((m["h"], m["a"], 1, m["dh"], m["ag"]), (m["a"], m["h"], 0, m["da"], m["hg"])):
                if t >= FIRST_GW:
                    prev = [c for (e, c) in played.get(i, []) if e < t]
                    n = len(prev)
                    w = min(1.0, 90.0 * n / ai_team.SHRINK_MINUTES)
                    cs90 = w * (sum(prev) / n if n else 0.0) + (1 - w) * ai_team.PRIOR["DEF"]["cs"]
                    f = R.feats(season, cfg, t, i, j, home)
                    out.append({"season": season, "gw": t, "y": 1 if opp_g == 0 else 0, "fdr": fdr, "cs90": cs90, **f})
        for m in matches:
            if m["ev"] == t:
                played.setdefault(m["h"], []).append((t, 1 if m["ag"] == 0 else 0))
                played.setdefault(m["a"], []).append((t, 1 if m["hg"] == 0 else 0))
    return out


CS_VARIANTS = ("league_rate", "fdr", "fdr_cal", "rating", "rating_cal", "fdr+rating", "own+fdr", "own+fdr_cal", "own+rating", "own+rating_cal",
               "own+(fdr+rating)")


def cs_preds(rows, base_rate, ab, abf):
    """Each variant's clean-sheet probability for every row (own = the team's rolling CS rate, as cs90 in model_xp)."""
    fd = np.array([fdr_cs(r["fdr"]) for r in rows])
    rt = np.array([r["cs"] for r in rows])
    rc = platt_apply(ab, rt)
    fc = platt_apply(abf, fd)
    own = np.array([r["cs90"] for r in rows])
    return {"league_rate": np.full(len(rows), base_rate), "fdr": fd, "fdr_cal": fc, "own+fdr_cal": 0.5 * own + 0.5 * fc, "rating": rt, "rating_cal": rc, "fdr+rating": 0.5 * fd + 0.5 * rt,
            "own+fdr": 0.5 * own + 0.5 * fd, "own+rating": 0.5 * own + 0.5 * rt, "own+rating_cal": 0.5 * own + 0.5 * rc,
            "own+(fdr+rating)": 0.5 * own + 0.25 * fd + 0.25 * rt}


# ------------------------------------------------------------------ part 2: expected points with a swapped fixture multiplier
def prelude(el, t):
    """model_xp's per-player terms (no Understat window, no recent-minutes list: as calibrate.py)."""
    pos = ai_team.POS[el["element_type"]]
    mp = min(1.0, el["minutes"] / (90.0 * max(1, t - 1)))
    w = min(1.0, el["minutes"] / ai_team.SHRINK_MINUTES)
    pr = ai_team.PRIOR[pos]
    xg90 = w * el["expected_goals_per_90"] + (1 - w) * pr["xg"]
    xa90 = w * el["expected_assists_per_90"] + (1 - w) * pr["xa"]
    xg90, xa90 = ai_team.blend_recent(xg90, xa90, None)
    attack = xg90 * ai_team.GOAL_PTS[pos] + xa90 * 3
    pkb, cnb = ai_team.set_piece_boosts(el, pos, None)
    attack += pkb * ai_team.GOAL_PTS[pos] + cnb * 3
    cs90 = w * el["clean_sheets_per_90"] + (1 - w) * pr["cs"]
    saves = el["saves_per_90"] / 3 if pos == "GKP" else 0.0
    bonus = el["bonus"] / max(1, t - 1) * 0.5 * w
    defcon = 0.0
    thr = ai_team.DEFCON_THRESHOLD.get(pos)
    if thr:
        mu = w * el["defensive_contribution_per_90"] + (1 - w) * pr["dc"]
        defcon = 2.0 / (1.0 + math.exp(-(mu - thr) / (0.18 * thr)))
    return {"pos": pos, "mp": mp, "attack": attack, "cs90": cs90, "xgc": el["expected_goals_conceded_per_90"] / 2 if pos in ("GKP", "DEF") else 0.0,
            "saves": saves, "bonus": bonus, "defcon": defcon, "csp": ai_team.CS_PTS[pos]}


def xp_from(pre, fixes):
    """fixes: [(att_mult, cs_fixture, concede_scale, concede_extra)] -> expected points, same arithmetic as model_xp."""
    tot = 0.0
    for att, cs_f, sc, extra in fixes:
        cs = 0.5 * pre["cs90"] + 0.5 * cs_f
        concede = pre["xgc"] * sc + (extra if pre["pos"] in ("GKP", "DEF") else 0.0)
        tot += 1 + pre["mp"] + pre["attack"] * att + cs * pre["csp"] + pre["saves"] - concede + pre["bonus"] + pre["defcon"]
    return tot * pre["mp"]


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def variant_fix(name, fx, f, cal):
    """Per-fixture (att, cs, scale, extra) for a variant. fx = {fdr, cs_actual}, f = rating features, cal = Platt (a, b)."""
    fatt, fcs = fdr_att(fx["fdr"]), fdr_cs(fx["fdr"])
    csr = clamp(f["cs"], 0.05, 0.75)
    if name == "neutral":
        return (fdr_att(3), fdr_cs(3), 1.0, 0.0)
    if name == "fdr":
        return (fatt, fcs, 1.0, 0.0)
    if name == "oracle_cs":
        return (fatt, float(fx["cs_actual"]), 1.0, 0.0)
    if name == "hook":                                   # how the bookmaker hooks consume numbers: 50/50 with the FDR guess, total goals / 1.4
        return (0.5 * fatt + 0.5 * clamp(f["mu_f"] / ai_team.LEAGUE_AVG_TEAM_XG, 0.6, 1.6), 0.5 * fcs + 0.5 * csr, 0.5, 0.5 * f["mu_a"] / 2)
    if name.startswith("fdr_att_x"):                     # control: the FDR attack slope stretched k times, nothing else changed
        return (M_ATT + float(name[9:]) * (fatt - M_ATT), fcs, 1.0, 0.0)
    kind, _, s = name.partition("_s")
    s = float(s) if s else 1.0
    ra = M_ATT * (1 + s * (f["ar"] - 1))
    if kind == "rate_att":                               # attack multiplier from the rating, CS / conceded from FDR
        return (ra, fcs, 1.0, 0.0)
    if kind == "rate_cs":                                # clean sheet + goals conceded from the rating, attack from FDR
        return (fatt, csr, f["dr"], 0.0)
    if kind == "rate_cs_cal":
        return (fatt, clamp(1 / (1 + math.exp(-(cal[0] + cal[1] * float(logit(f["cs"]))))), 0.05, 0.75), f["dr"], 0.0)
    if kind == "rate_all":
        return (ra, csr, f["dr"], 0.0)
    if kind == "blend_cs":
        return (fatt, 0.5 * fcs + 0.5 * csr, 0.5 + 0.5 * f["dr"], 0.0)
    if kind == "blend_all":
        return (0.5 * fatt + 0.5 * ra, 0.5 * fcs + 0.5 * csr, 0.5 + 0.5 * f["dr"], 0.0)
    raise KeyError(name)


VARIANTS = ("neutral", "fdr", "fdr_att_x2", "fdr_att_x3", "fdr_att_x4", "fdr_att_x6", "fdr_att_x8", "rate_att_s0.5", "rate_att_s1", "rate_att_s1.5", "rate_att_s2",
            "rate_att_s3", "rate_cs", "rate_cs_cal", "blend_cs", "rate_all_s0.5", "rate_all_s1", "rate_all_s1.5", "rate_all_s2", "rate_all_s3",
            "blend_all_s0.5", "blend_all_s1", "hook", "oracle_cs")
# strength of the attack effect chosen per held-out fold on the training seasons (lowest refit MSE), so no number is picked on the test seasons
FAMILIES = {"fdr_att_cv": ("fdr", "fdr_att_x2", "fdr_att_x3", "fdr_att_x4", "fdr_att_x6", "fdr_att_x8"),
            "rate_att_cv": ("rate_att_s0.5", "rate_att_s1", "rate_att_s1.5", "rate_att_s2", "rate_att_s3"),
            "rate_all_cv": ("rate_all_s0.5", "rate_all_s1", "rate_all_s1.5", "rate_all_s2", "rate_all_s3")}
ALL = VARIANTS + tuple(FAMILIES)


def player_rows(season, data):
    """Qualifying player-gameweeks: prelude terms, actual points, and each fixture's FPL difficulty / venue / opponent / actual CS."""
    matches, idx = data[season]
    by_id = {m["id"]: m for m in matches}
    by_pl = {}
    for r in C.load_season(season):
        by_pl.setdefault(r["element"], []).append(r)
    out = []
    for rows in by_pl.values():
        for t in sorted({int(r["round"]) for r in rows}):
            if t < FIRST_GW:
                continue
            prior = [r for r in rows if int(r["round"]) < t]
            if sum(C._f(r["minutes"]) for r in prior) < C.MIN_PRIOR_MINUTES:
                continue
            cur = [r for r in rows if int(r["round"]) == t]
            el = C.build_el(prior)
            fxs, ok = [], True
            for r in cur:
                m = by_id.get(int(r["fixture"]))
                if m is None:
                    ok = False
                    break
                home = 1 if str(r["was_home"]) == "True" else 0
                i, j = (m["h"], m["a"]) if home else (m["a"], m["h"])
                fxs.append({"fdr": m["dh"] if home else m["da"], "home": home, "i": i, "j": j,
                            "cs_actual": 1 if (m["ag"] if home else m["hg"]) == 0 else 0})
            if not ok:
                continue
            pre = prelude(el, t)
            out.append({"season": season, "gw": t, "pos": C.norm_pos(cur[0]["position"]), "pre": pre, "fx": fxs, "el": el,
                        "actual": sum(C._f(r["total_points"]) for r in cur)})
    return out


# ------------------------------------------------------------------ main
def main():
    merged = {s: C.load_season(s) for s in SEASONS}
    data = {s: load_matches(s, merged[s]) for s in SEASONS}
    R = Ratings(data)
    print({s: len(data[s][0]) for s in SEASONS}, "finished matches")

    # ---- rating hyper-parameters per held-out season (chosen on the other two)
    ll = {}
    for s in SEASONS:
        for cfg in GRID:
            ll[(s, cfg)] = R.goal_loglik(s, cfg)
    chosen, grid_out = {}, {}
    for hold in SEASONS:
        train = [s for s in SEASONS if s != hold]
        score = {cfg: sum(ll[(s, cfg)][0] for s in train) / sum(ll[(s, cfg)][1] for s in train) for cfg in GRID}
        chosen[hold] = max(score, key=score.get)
        grid_out[hold] = {"chosen": {"lam": chosen[hold][0], "half_life": chosen[hold][1], "xg_weight": chosen[hold][2]},
                          "train_ll_per_obs": round(score[chosen[hold]], 4), "heldout_ll_per_obs": round(ll[(hold, chosen[hold])][0] / ll[(hold, chosen[hold])][1], 4)}
    # baseline for context: goal log-lik of a rating-free league mean (same GW6+ matches, mean from earlier GWs)
    for hold in SEASONS:
        matches, _ = data[hold]
        tot, n = 0.0, 0
        for t in sorted({m["ev"] for m in matches if m["ev"] >= FIRST_GW}):
            prev = [m for m in matches if m["ev"] < t]
            hm, am = sum(m["hg"] for m in prev) / len(prev), sum(m["ag"] for m in prev) / len(prev)
            for m in matches:
                if m["ev"] == t:
                    for g, mu in ((m["hg"], hm), (m["ag"], am)):
                        tot += g * math.log(mu) - mu - math.lgamma(g + 1)
                        n += 1
        grid_out[hold]["league_mean_ll_per_obs"] = round(tot / n, 4)
        print(hold, grid_out[hold])

    # ---- part 1
    cs_res = {"per_season": {}, "pooled": {}, "reliability": {}}
    pooled = {v: {"p": [], "y": [], "g": []} for v in CS_VARIANTS}
    for hold in SEASONS:
        cfg = chosen[hold]
        train = [s for s in SEASONS if s != hold]
        tr_rows = [r for s in train for r in team_rows(s, data, R, cfg)]
        ho = team_rows(hold, data, R, cfg)
        base = float(np.mean([r["y"] for r in tr_rows]))
        ab = platt_fit([r["cs"] for r in tr_rows], [r["y"] for r in tr_rows])
        abf = platt_fit([fdr_cs(r["fdr"]) for r in tr_rows], [r["y"] for r in tr_rows])
        P = cs_preds(ho, base, ab, abf)
        y = np.array([r["y"] for r in ho])
        g = [(r["season"], r["gw"]) for r in ho]
        res = {"n": len(ho), "actual_rate": float(y.mean()), "platt_rating": {"a": round(ab[0], 3), "b": round(ab[1], 3)},
               "platt_fdr": {"a": round(abf[0], 3), "b": round(abf[1], 3)}}
        for v in CS_VARIANTS:
            res[v] = {"brier": float(brier(P[v], y).mean()), "logloss": float(logloss(P[v], y).mean()), "mean_pred": float(P[v].mean()), "auc": auc(P[v], y)}
            pooled[v]["p"] += list(P[v]); pooled[v]["y"] += list(y); pooled[v]["g"] += g
        cs_res["per_season"][hold] = res
        print(hold, "CS n", len(ho), {v: (round(res[v]["brier"], 4), round(res[v]["logloss"], 4)) for v in CS_VARIANTS})
    y = np.array(pooled["fdr"]["y"])
    gg = pooled["fdr"]["g"]
    for v in CS_VARIANTS:
        p = np.array(pooled[v]["p"])
        cs_res["pooled"][v] = {"brier": float(brier(p, y).mean()), "logloss": float(logloss(p, y).mean()), "mean_pred": float(p.mean()), "auc": auc(p, y),
                               "vs_fdr_cal_brier": clustered(brier(p, y) - brier(np.array(pooled["fdr_cal"]["p"]), y), gg),
                               "vs_fdr_cal_logloss": clustered(logloss(p, y) - logloss(np.array(pooled["fdr_cal"]["p"]), y), gg),
                               "vs_own+fdr_cal_logloss": clustered(logloss(p, y) - logloss(np.array(pooled["own+fdr_cal"]["p"]), y), gg),
                               "vs_fdr_brier": clustered(brier(p, y) - brier(np.array(pooled["fdr"]["p"]), y), gg),
                               "vs_fdr_logloss": clustered(logloss(p, y) - logloss(np.array(pooled["fdr"]["p"]), y), gg),
                               "vs_own+fdr_brier": clustered(brier(p, y) - brier(np.array(pooled["own+fdr"]["p"]), y), gg),
                               "vs_own+fdr_logloss": clustered(logloss(p, y) - logloss(np.array(pooled["own+fdr"]["p"]), y), gg)}
        edges = [0, 0.15, 0.25, 0.35, 0.45, 0.6, 1.01]
        rel = []
        for lo, hi in zip(edges, edges[1:]):
            mask = (p >= lo) & (p < hi)
            if mask.sum():
                rel.append({"bin": f"{lo:.2f}-{min(hi, 1):.2f}", "n": int(mask.sum()), "pred": round(float(p[mask].mean()), 3), "actual": round(float(y[mask].mean()), 3)})
        cs_res["reliability"][v] = rel
    cs_res["pooled_n"] = int(len(y))
    # FDR as a rank signal: actual CS rate by FDR value
    byf = {}
    for r in [r for s in SEASONS for r in team_rows(s, data, R, chosen[s])]:
        byf.setdefault(r["fdr"], []).append(r["y"])
    gf = {}
    for sn in SEASONS:
        for m in data[sn][0]:
            if m["ev"] >= FIRST_GW:
                gf.setdefault(m["dh"], []).append(m["hg"]); gf.setdefault(m["da"], []).append(m["ag"])
    cs_res["goals_for_by_fdr"] = {str(k): {"n": len(v), "goals": round(sum(v) / len(v), 3), "model_att_mult": round(fdr_att(k), 3)} for k, v in sorted(gf.items())}
    cs_res["cs_rate_by_fdr"] = {str(k): {"n": len(v), "rate": round(sum(v) / len(v), 3), "model_fdr_cs": round(fdr_cs(k), 3)} for k, v in sorted(byf.items())}

    # ---- part 2
    prow = {s: player_rows(s, data) for s in SEASONS}
    print({s: len(prow[s]) for s in SEASONS}, "player-gameweeks")
    # sanity: the local arithmetic must reproduce ai_team.model_xp for the FDR and neutral variants
    bad = 0
    for r in prow["2025-26"][:3000]:
        for name in ("fdr", "neutral"):
            fixes = [variant_fix(name, f, {"cs": 0.3, "mu_f": 1.4, "mu_a": 1.4, "ar": 1.0, "dr": 1.0}, (0, 1)) for f in r["fx"]]
            fixtures = [{"fdr": (3 if name == "neutral" else f["fdr"]), "opp": "X", "side": "H"} for f in r["fx"]]
            ref = ai_team.model_xp(r["el"], fixtures, r["gw"] - 1, None, None)
            if abs(ref - xp_from(r["pre"], fixes)) > 1e-9:
                bad += 1
    assert bad == 0, f"local xp arithmetic differs from ai_team.model_xp in {bad} cases"
    print("local xp arithmetic equals ai_team.model_xp (3000 rows x 2 variants)")

    preds = {v: {} for v in VARIANTS}            # variant -> season -> list of xp (raw, from the held-out season's chosen rating)
    res2 = {"per_variant": {}, "top": {}, "by_position": {}}
    store = {v: {"raw": [], "refit": []} for v in ALL}
    picked = {f: {} for f in FAMILIES}
    meta = []                                    # (season, gw, pos, actual) for held-out rows, aligned with store lists
    for hold in SEASONS:
        cfg = chosen[hold]
        train = [s for s in SEASONS if s != hold]
        tr_rows = [r for s in train for r in team_rows(s, data, R, cfg)]
        ab = platt_fit([r["cs"] for r in tr_rows], [r["y"] for r in tr_rows])
        raw = {}
        for v in VARIANTS:
            raw[v] = {}
            for s in SEASONS:
                xs = []
                for r in prow[s]:
                    fixes = [variant_fix(v, f, R.feats(s, cfg, r["gw"], f["i"], f["j"], f["home"]), ab) for f in r["fx"]]
                    xs.append(xp_from(r["pre"], fixes))
                raw[v][s] = xs
        seg, train_mse = {}, {}
        for v in VARIANTS:
            lines = {}
            for pos in C.POSITIONS:                      # per-position linear refit on the other seasons, as learn.py does
                xs = [x for s in train for x, r in zip(raw[v][s], prow[s]) if r["pos"] == pos]
                ys = [r["actual"] for s in train for r in prow[s] if r["pos"] == pos]
                lines[pos] = C.fit_linear(xs, ys)
            tr_err = [max(0.0, lines[r["pos"]][0] + lines[r["pos"]][1] * x) - r["actual"] for s in train for x, r in zip(raw[v][s], prow[s])]
            train_mse[v] = sum(e * e for e in tr_err) / len(tr_err)
            seg[v] = (raw[v][hold], [max(0.0, lines[r["pos"]][0] + lines[r["pos"]][1] * x) for x, r in zip(raw[v][hold], prow[hold])])
        for fam, opts in FAMILIES.items():
            best = min(opts, key=lambda o: train_mse[o])
            picked[fam][hold] = best
            seg[fam] = seg[best]
        for v in ALL:
            store[v]["raw"] += seg[v][0]
            store[v]["refit"] += seg[v][1]
        meta += [(hold, r["gw"], r["pos"], r["actual"]) for r in prow[hold]]
        print("fold", hold, "done")

    act = np.array([m[3] for m in meta])
    gids = [(m[0], m[1]) for m in meta]
    pos_arr = np.array([m[2] for m in meta])
    res2["picked"] = picked
    for v in ALL:
        res2["per_variant"][v] = {}
        for kind in ("raw", "refit"):
            e = np.array(store[v][kind]) - act
            eF = np.array(store["fdr"][kind]) - act
            d = {"mae": float(np.abs(e).mean()), "mse": float((e ** 2).mean()), "bias": float(e.mean()),
                 "mae_vs_fdr": clustered(np.abs(e) - np.abs(eF), gids), "mse_vs_fdr": clustered(e ** 2 - eF ** 2, gids)}
            res2["per_variant"][v][kind] = d
        res2["by_position"][v] = {}
        for pos in C.POSITIONS:
            mk = pos_arr == pos
            e = np.array(store[v]["refit"])[mk] - act[mk]
            eF = np.array(store["fdr"]["refit"])[mk] - act[mk]
            gp = [g for g, k in zip(gids, mk) if k]
            res2["by_position"][v][pos] = {"n": int(mk.sum()), "mae": float(np.abs(e).mean()), "mse": float((e ** 2).mean()),
                                           "mse_vs_fdr": clustered(e ** 2 - eF ** 2, gp)}
    # weekly top-10 / top-1 by (refit) xp
    gw_keys = sorted(set(gids))
    weekly = {}
    for kind in ("refit", "raw"):
        res2["top"][kind] = {}
        per = {}
        for v in ALL:
            xs = np.array(store[v][kind])
            per[v] = xs
        by_g = {}
        for k, g in enumerate(gids):
            by_g.setdefault(g, []).append(k)
        for v in ALL:
            t10, t1 = [], []
            for g in gw_keys:
                ix = np.array(by_g[g])
                order = ix[np.argsort(-per[v][ix], kind="stable")]
                t10.append(float(act[order[:10]].mean()))
                t1.append(float(act[order[0]]))
            res2["top"][kind][v] = {"top10": t10, "top1": t1}
            weekly.setdefault(kind, {})[v] = t10
        base10, base1 = np.array(res2["top"][kind]["fdr"]["top10"]), np.array(res2["top"][kind]["fdr"]["top1"])
        for v in ALL:
            a10, a1 = np.array(res2["top"][kind][v]["top10"]), np.array(res2["top"][kind][v]["top1"])
            res2["top"][kind][v] = {"top10_mean": float(a10.mean()), "top1_mean": float(a1.mean()),
                                    "top10_vs_fdr": {"mean": float((a10 - base10).mean()), "se": float((a10 - base10).std(ddof=1) / math.sqrt(len(a10)))},
                                    "top1_vs_fdr": {"mean": float((a1 - base1).mean()), "se": float((a1 - base1).std(ddof=1) / math.sqrt(len(a1)))},
                                    "weeks": len(a10)}

    # rating vs its fair control (the same stretch of the FDR slope, no rating information)
    res2["pairs"] = {}
    for a, b in (("rate_att_cv", "fdr_att_cv"), ("rate_all_cv", "fdr_att_cv"), ("rate_all_cv", "rate_att_cv"), ("fdr_att_cv", "fdr")):
        r = {}
        for kind in ("refit",):
            ea, eb = np.array(store[a][kind]) - act, np.array(store[b][kind]) - act
            r[kind] = {"mae": clustered(np.abs(ea) - np.abs(eb), gids), "mse": clustered(ea ** 2 - eb ** 2, gids)}
            ta, tb = np.array(weekly[kind][a]), np.array(weekly[kind][b])
            r[kind]["top10"] = {"mean": float((ta - tb).mean()), "se": float((ta - tb).std(ddof=1) / math.sqrt(len(ta)))}
        res2["pairs"][f"{a} - {b}"] = r
    # by season, for the stability of the main contrast
    res2["by_season"] = {}
    for v in ("fdr_att_cv", "rate_att_cv", "rate_all_cv", "hook"):
        res2["by_season"][v] = {}
        for ss in SEASONS:
            mk = np.array([g[0] == ss for g in gids])
            e, eF = np.array(store[v]["refit"])[mk] - act[mk], np.array(store["fdr"]["refit"])[mk] - act[mk]
            gp = [g for g, k in zip(gids, mk) if k]
            res2["by_season"][v][ss] = {"mse_vs_fdr": clustered(e ** 2 - eF ** 2, gp), "mae_vs_fdr": clustered(np.abs(e) - np.abs(eF), gp)}

    doc = {"version": 1, "seasons": list(SEASONS), "first_gw": FIRST_GW, "rating": grid_out, "clean_sheet": cs_res, "xp": res2,
           "n_player_gws": int(len(act)), "n_weeks": len(gw_keys)}
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    report(doc)


def report(doc):
    cs = doc["clean_sheet"]
    print("\n== Rating: goal log-lik per team-match (held-out season; hyper-parameters from the other two)")
    for s, g in doc["rating"].items():
        print(f"{s}  chosen {g['chosen']}  held-out {g['heldout_ll_per_obs']}  league-mean {g['league_mean_ll_per_obs']}")
    print(f"\n== Clean sheet, team level, pooled n={cs['pooled_n']}  (Brier, log loss, mean pred; diff vs FDR with GW-clustered SE)")
    for v in CS_VARIANTS:
        p = cs["pooled"][v]
        print(f"{v:16} brier {p['brier']:.4f} ll {p['logloss']:.4f} auc {p['auc']:.3f} pred {p['mean_pred']:.3f}  "
              f"dLL vs fdr {p['vs_fdr_logloss']['mean']:+.4f} (se {p['vs_fdr_logloss']['se']:.4f})  vs fdr_cal {p['vs_fdr_cal_logloss']['mean']:+.4f} (se {p['vs_fdr_cal_logloss']['se']:.4f})  "
              f"vs own+fdr {p['vs_own+fdr_logloss']['mean']:+.4f} (se {p['vs_own+fdr_logloss']['se']:.4f})  vs own+fdr_cal {p['vs_own+fdr_cal_logloss']['mean']:+.4f} (se {p['vs_own+fdr_cal_logloss']['se']:.4f})")
    print("\n== xp, player-gameweek, pooled over held-out seasons n=%d, %d weeks (diffs vs FDR; negative = better; GW-clustered SE)" % (doc["n_player_gws"], doc["n_weeks"]))
    for kind in ("raw", "refit"):
        print(f"-- {kind}")
        for v, d in doc["xp"]["per_variant"].items():
            x = d[kind]
            print(f"{v:16} MAE {x['mae']:.4f} MSE {x['mse']:.4f} bias {x['bias']:+.3f}  dMAE {x['mae_vs_fdr']['mean']:+.4f} (se {x['mae_vs_fdr']['se']:.4f})  dMSE {x['mse_vs_fdr']['mean']:+.4f} (se {x['mse_vs_fdr']['se']:.4f})")
    print("-- strength picked per fold on the training seasons:", doc["xp"]["picked"])
    print("-- paired (refit; GW-clustered SE; top10 SE over weeks)")
    for k, d in doc["xp"]["pairs"].items():
        r = d["refit"]
        print(f"{k:30} dMAE {r['mae']['mean']:+.4f} ({r['mae']['se']:.4f})  dMSE {r['mse']['mean']:+.4f} ({r['mse']['se']:.4f})  dTop10 {r['top10']['mean']:+.3f} ({r['top10']['se']:.3f})")
    print("-- by season, refit MSE diff vs FDR")
    for v, d in doc["xp"]["by_season"].items():
        print(v, {s: f"{x['mse_vs_fdr']['mean']:+.3f} ({x['mse_vs_fdr']['se']:.3f})" for s, x in d.items()})
    for kind in ("refit",):
        print(f"-- weekly top-10 / top-1 actual points by {kind} xp (diff vs FDR, mean +- SE over weeks)")
        for v, d in doc["xp"]["top"][kind].items():
            print(f"{v:16} top10 {d['top10_mean']:.3f} ({d['top10_vs_fdr']['mean']:+.3f} +- {d['top10_vs_fdr']['se']:.3f})  top1 {d['top1_mean']:.2f} ({d['top1_vs_fdr']['mean']:+.2f} +- {d['top1_vs_fdr']['se']:.2f})")


if __name__ == "__main__":
    main()
