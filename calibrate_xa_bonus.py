"""Read-only backtest of the assist (xA) and bonus-point terms of ai_team.model_xp. Changes NO live constant.

Run: python calibrate_xa_bonus.py [--live]   (writes docs/xa_bonus_backtest.json; prints the tables used in docs/xa_bonus_backtest.md)

Data: vaastav merged_gw.csv for 2023-24, 2024-25, 2025-26 (cached in /tmp/claude-0/calib by calibrate.py, same player-GW selection:
GW6+, 270+ prior minutes, one neutral fixture, no Understat window, no recent-minutes list) plus, with --live, this season's player_log.json
(GW8-17 outcomes) and FPL's /event/N/live/ bonus (fetched once, cached next to the vaastav files).

Each term is rebuilt exactly as model_xp builds it, then the model's total is re-scored with the term swapped:
    xp_alt = xp - term_now + term_alt           (the terms are additive and both are scaled by mp, as in model_xp)
so "MAE of points" is the effect of the change on the number the live model actually produces.
"""
import csv
import json
import math
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_team                                   # noqa: E402
import calibrate as C                            # noqa: E402

SEASONS = ("2023-24", "2024-25", "2025-26")
OUT = Path(__file__).resolve().parent / "docs" / "xa_bonus_backtest.json"
FDR_ATT = ai_team.FDR_ATT_BASE - ai_team.FDR_ATT_SLOPE * 3      # the neutral fixture calibrate.py uses
POSITIONS = C.POSITIONS


# ---------------------------------------------------------------- the two terms as the live model builds them
def mp_of(prior, t, el):
    return min(1.0, el["minutes"] / (90.0 * max(1, t - 1)))


def xa_term(el, mp, k=1.0, shrink=None, prior_scale=1.0, pos=None):
    """Expected assists this match: xa90 (shrunk to the position prior) x fdr_att x mp. k scales the player's own xA rate,
    prior_scale the position prior, shrink replaces SHRINK_MINUTES."""
    pos = pos or ai_team.POS[el["element_type"]]
    w = min(1.0, el["minutes"] / (shrink or ai_team.SHRINK_MINUTES))
    xa90 = w * k * el["expected_assists_per_90"] + (1 - w) * prior_scale * ai_team.PRIOR[pos]["xa"]
    return xa90 * FDR_ATT * mp


def bonus_now(el, t, mp, w=None):
    """model_xp: bonus = season bonus / gameweeks * 0.5 * w, added to the per-fixture total which is then x mp."""
    w = min(1.0, el["minutes"] / ai_team.SHRINK_MINUTES) if w is None else w
    return el["bonus"] / max(1, t - 1) * 0.5 * w * mp


def bonus_p90(el, mp, k, prior_p90, shrink):
    """Alternative: bonus per 90 minutes (shrunk to the position mean with weight minutes/shrink) x k x expected share of a game."""
    w = min(1.0, el["minutes"] / shrink)
    p90 = el["bonus"] * 90.0 / el["minutes"] if el["minutes"] > 0 else 0.0
    return k * (w * p90 + (1 - w) * prior_p90) * mp


# ---------------------------------------------------------------- data
def rows_for(season):
    """One dict per qualifying player-GW with everything both terms need."""
    by_pl = {}
    for r in C.load_season(season):
        by_pl.setdefault(r["element"], []).append(r)
    out = []
    for rows in by_pl.values():
        for t in sorted({int(r["round"]) for r in rows}):
            if t < C.FIRST_GW:
                continue
            prior = [r for r in rows if int(r["round"]) < t]
            if sum(C._f(r["minutes"]) for r in prior) < C.MIN_PRIOR_MINUTES:
                continue
            cur = [r for r in rows if int(r["round"]) == t]
            el = C.build_el(prior)
            pos = C.norm_pos(cur[0]["position"])
            fx = [{"fdr": 3, "opp": "X", "side": "H"} for _ in cur]
            mp = mp_of(prior, t, el)
            out.append({"season": season, "gw": t, "pid": cur[0]["element"], "pos": pos, "el": el, "mp": mp,
                        "n_fx": len(cur), "xp": ai_team.model_xp(el, fx, t - 1, None, None),
                        "a_assist": sum(C._f(r["assists"]) for r in cur), "a_bonus": sum(C._f(r["bonus"]) for r in cur),
                        "a_pts": sum(C._f(r["total_points"]) for r in cur), "mins": sum(C._f(r["minutes"]) for r in cur),
                        "t": t})
    return out


# ---------------------------------------------------------------- statistics
def mean_se(xs):
    n = len(xs)
    if n < 2:
        return 0.0, 0.0
    m = sum(xs) / n
    v = sum((x - m) ** 2 for x in xs) / (n - 1)
    return m, math.sqrt(v / n)


def pois_dev(y, lam):
    """Per-row Poisson log-loss (negative log-likelihood up to a y-only constant)."""
    lam = max(lam, 1e-6)
    return lam - y * math.log(lam)


def paired(rows, f_base, f_alt, loss):
    """mean(loss_base - loss_alt) over rows (positive = alt is better) and its standard error, clustered by player: the same player's
    gameweeks are not independent, so the naive SE would be too small."""
    groups = {}
    for r in rows:
        groups.setdefault((r["season"], r["pid"]), []).append(loss(r, f_base(r)) - loss(r, f_alt(r)))
    n = sum(len(g) for g in groups.values())
    if n < 2:
        return 0.0, 0.0
    m = sum(sum(g) for g in groups.values()) / n
    var = sum((sum(g) - len(g) * m) ** 2 for g in groups.values()) / (n * n)
    return m, math.sqrt(var)


def pts_gain(rows, f_alt):
    """Effect on the model's total xP of swapping a term: (MAE gain, SE, squared-error gain, SE); f_alt(r) is the alternative total xP.
    Positive = better. MAE rewards the median, and points are skewed (most rows are 2 or less), so adding mean-correct expected points
    raises MAE while lowering squared error: both are shown."""
    a = paired(rows, lambda r: r["xp"], f_alt, lambda r, p: abs(p - r["a_pts"]))
    b = paired(rows, lambda r: r["xp"], f_alt, lambda r, p: (p - r["a_pts"]) ** 2)
    return a + b


def describe(rows, f, key):
    """bias and calibration slope of prediction f against actual `key` (sum pred / sum actual, MAE, Poisson log-loss)."""
    n = len(rows)
    sp = sum(f(r) for r in rows)
    sa = sum(r[key] for r in rows)
    return {"n": n, "pred_mean": sp / n, "act_mean": sa / n, "ratio": sp / sa if sa else float("nan"),
            "mae": sum(abs(f(r) - r[key]) for r in rows) / n, "logloss": sum(pois_dev(r[key], f(r)) for r in rows) / n}


def by_bucket(rows, f, key, edges):
    """Calibration by prediction size: [(lo, hi, n, mean pred, mean actual)]."""
    out = []
    for lo, hi in zip(edges, edges[1:]):
        s = [r for r in rows if lo <= f(r) < hi]
        if s:
            out.append((lo, hi, len(s), sum(f(r) for r in s) / len(s), sum(r[key] for r in s) / len(s)))
    return out


def fmt(x, d=3):
    return f"{x:.{d}f}"


# ---------------------------------------------------------------- the two studies
def study_assists(data, hold, fit):
    print("\n=== ASSISTS: model xA term vs actual assists (neutral fixture, GW6+, 270+ prior minutes) ===")
    res = {}
    base = lambda r: xa_term(r["el"], r["mp"], pos=r["pos"])
    for pos in ("ALL",) + POSITIONS:
        rs = [r for r in hold if pos == "ALL" or r["pos"] == pos]
        d = describe(rs, base, "a_assist")
        print(f"{pos:4} holdout {hold[0]['season']} n={d['n']:5d} pred/player-GW {fmt(d['pred_mean'])} actual {fmt(d['act_mean'])} "
              f"ratio {fmt(d['ratio'], 2)} MAE {fmt(d['mae'])} logloss {fmt(d['logloss'])}")
        res.setdefault("base", {})[pos] = d
    print("\nAll three seasons (each season is its own holdout, the model has no fitted parameter on this term):")
    for s in SEASONS:
        for pos in ("ALL",) + POSITIONS:
            rs = [r for r in data if r["season"] == s and (pos == "ALL" or r["pos"] == pos)]
            d = describe(rs, base, "a_assist")
            print(f"  {s} {pos:4} n={d['n']:5d} pred {fmt(d['pred_mean'])} actual {fmt(d['act_mean'])} ratio {fmt(d['ratio'], 2)}")
            res.setdefault("by_season", {}).setdefault(s, {})[pos] = d
    print("\nCalibration by predicted expected assists (all seasons, all positions):")
    for lo, hi, n, p, a in by_bucket(data, base, "a_assist", [0, 0.03, 0.06, 0.09, 0.12, 0.16, 0.22, 1.5]):
        print(f"  pred {lo:.2f}-{hi:.2f} n={n:5d} mean pred {fmt(p)} actual {fmt(a)} ratio {fmt(p / a if a else float('nan'), 2)}")
    res["buckets"] = by_bucket(data, base, "a_assist", [0, 0.03, 0.06, 0.09, 0.12, 0.16, 0.22, 1.5])

    # fit the multiplier on the fit seasons by Poisson log-loss, per position, then test on the holdout with paired SE
    grid = [0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6]
    print("\nWeight on the player's own xA rate (k) and position-prior scale: log-loss on the FIT seasons, then paired holdout test")
    res["fit"] = {}
    for pos in POSITIONS:
        fs = [r for r in fit if r["pos"] == pos]
        hs = [r for r in hold if r["pos"] == pos]
        if not fs or not hs:
            continue
        ll = {k: sum(pois_dev(r["a_assist"], xa_term(r["el"], r["mp"], k=k, prior_scale=k, pos=pos)) for r in fs) / len(fs) for k in grid}
        kbest = min(ll, key=ll.get)
        f_alt = lambda r, k=kbest: xa_term(r["el"], r["mp"], k=k, prior_scale=k, pos=pos)
        m, se = paired(hs, lambda r: xa_term(r["el"], r["mp"], pos=pos), f_alt, lambda r, p: pois_dev(r["a_assist"], p))
        # effect on the model's own points (3 per assist): MAE of total xp against actual points
        f_pts = lambda r, f=f_alt: r["xp"] - 3 * xa_term(r["el"], r["mp"], pos=pos) + 3 * f(r)
        mp_, sep, mq, sq = pts_gain(hs, f_pts)
        print(f"  {pos}: best k on fit = {kbest} (log-loss {fmt(ll[kbest], 4)} vs k=1 {fmt(ll[1.0], 4)}); holdout log-loss gain {fmt(m, 5)} +- {fmt(se, 5)} "
              f"({fmt(m / se if se else 0, 1)} SE); points MAE gain {fmt(mp_, 4)} +- {fmt(sep, 4)}, MSE gain {fmt(mq, 4)} +- {fmt(sq, 4)}")
        res["fit"][pos] = {"k": kbest, "ll_by_k": ll, "holdout_ll_gain": m, "se": se, "pts_mae_gain": mp_, "pts_se": sep, "pts_mse_gain": mq, "pts_mse_se": sq}
    # pooled test of one k for everyone
    ll = {k: sum(pois_dev(r["a_assist"], xa_term(r["el"], r["mp"], k=k, prior_scale=k)) for r in fit) / len(fit) for k in grid}
    kb = min(ll, key=ll.get)
    m, se = paired(hold, lambda r: xa_term(r["el"], r["mp"]), lambda r: xa_term(r["el"], r["mp"], k=kb, prior_scale=kb),
                   lambda r, p: pois_dev(r["a_assist"], p))
    f_pts = lambda r: r["xp"] - 3 * xa_term(r["el"], r["mp"]) + 3 * xa_term(r["el"], r["mp"], k=kb, prior_scale=kb)
    mp_, sep, mq, sq = pts_gain(hold, f_pts)
    print(f"  pooled: k={kb}; holdout log-loss gain {fmt(m, 5)} +- {fmt(se, 5)}; points MAE gain {fmt(mp_, 4)} +- {fmt(sep, 4)}, MSE gain {fmt(mq, 4)} +- {fmt(sq, 4)}")
    res["pooled"] = {"k": kb, "ll_gain": m, "se": se, "pts_mae_gain": mp_, "pts_se": sep, "pts_mse_gain": mq, "pts_mse_se": sq, "ll_by_k": ll}

    # rotate the holdout across the three seasons (fit on the other two): does the best k even stay put?
    print("\nLeave-one-season-out, pooled k fitted on the other two seasons (log-loss gain, paired SE; points MAE gain):")
    res["loso"] = {}
    for s in SEASONS:
        fs = [r for r in data if r["season"] != s]
        hs = [r for r in data if r["season"] == s]
        ll = {k: sum(pois_dev(r["a_assist"], xa_term(r["el"], r["mp"], k=k, prior_scale=k)) for r in fs) / len(fs) for k in grid}
        kb = min(ll, key=ll.get)
        m, se = paired(hs, lambda r: xa_term(r["el"], r["mp"]), lambda r: xa_term(r["el"], r["mp"], k=kb, prior_scale=kb),
                       lambda r, p: pois_dev(r["a_assist"], p))
        f_pts = lambda r, kb=kb: r["xp"] - 3 * xa_term(r["el"], r["mp"]) + 3 * xa_term(r["el"], r["mp"], k=kb, prior_scale=kb)
        mp_, sep, mq, sq = pts_gain(hs, f_pts)
        print(f"  hold {s}: k={kb}  ll gain {fmt(m, 5)} +- {fmt(se, 5)} ({fmt(m / se if se else 0, 1)} SE)  points MAE gain {fmt(mp_, 4)} +- {fmt(sep, 4)}, MSE gain {fmt(mq, 4)} +- {fmt(sq, 4)}")
        res["loso"][s] = {"k": kb, "ll_gain": m, "se": se, "pts_mae_gain": mp_, "pts_se": sep, "pts_mse_gain": mq, "pts_mse_se": sq}

    # shrinkage and prior scale on their own (k = 1)
    print("\nShrinkage minutes (SHRINK_MINUTES live = 500) and prior scale, holdout, paired vs live (k=1), log-loss gain +- SE:")
    res["shrink"] = {}
    for sh in (250, 500, 750, 1000, 1500):
        m, se = paired(hold, lambda r: xa_term(r["el"], r["mp"]), lambda r: xa_term(r["el"], r["mp"], shrink=sh), lambda r, p: pois_dev(r["a_assist"], p))
        print(f"  shrink {sh:5d}: {fmt(m, 5)} +- {fmt(se, 5)}")
        res["shrink"][sh] = (m, se)
    for ps in (0.8, 1.0, 1.2, 1.4, 1.6):
        m, se = paired(hold, lambda r: xa_term(r["el"], r["mp"]), lambda r: xa_term(r["el"], r["mp"], prior_scale=ps), lambda r, p: pois_dev(r["a_assist"], p))
        print(f"  prior x{ps}: {fmt(m, 5)} +- {fmt(se, 5)}")
    return res


def bonus_prior(rows):
    """Mean bonus per 90 by position from a set of rows (the fit seasons)."""
    out = {}
    for pos in POSITIONS:
        rs = [r for r in rows if r["pos"] == pos]
        mins = sum(r["mins"] for r in rs)
        out[pos] = sum(r["a_bonus"] for r in rs) * 90.0 / mins if mins else 0.0
    return out


def study_bonus(data, hold, fit):
    print("\n=== BONUS: model bonus term vs actual bonus points ===")
    res = {}
    base = lambda r: bonus_now(r["el"], r["t"], r["mp"])
    for pos in ("ALL",) + POSITIONS:
        rs = [r for r in hold if pos == "ALL" or r["pos"] == pos]
        d = describe(rs, base, "a_bonus")
        print(f"{pos:4} holdout n={d['n']:5d} pred {fmt(d['pred_mean'])} actual {fmt(d['act_mean'])} ratio {fmt(d['ratio'], 2)} MAE {fmt(d['mae'])} logloss {fmt(d['logloss'])}")
        res.setdefault("base", {})[pos] = d
    for s in SEASONS:
        rs = [r for r in data if r["season"] == s]
        d = describe(rs, base, "a_bonus")
        print(f"  {s}: pred {fmt(d['pred_mean'])} actual {fmt(d['act_mean'])} ratio {fmt(d['ratio'], 2)}")
        res.setdefault("by_season", {})[s] = d
    edges = [0, 0.05, 0.10, 0.15, 0.2, 0.3, 0.45, 0.7, 3]
    print("\nCalibration by predicted bonus (all seasons):")
    for lo, hi, n, p, a in by_bucket(data, base, "a_bonus", edges):
        print(f"  pred {lo:.2f}-{hi:.2f} n={n:5d} mean pred {fmt(p)} actual {fmt(a)} ratio {fmt(p / a if a else float('nan'), 2)}")
    res["buckets"] = by_bucket(data, base, "a_bonus", edges)
    print("\nBy position, predicted bonus bucket 0.10-0.30 vs actual (does the flat 0.5 hold across positions?):")
    for pos in POSITIONS:
        rs = [r for r in data if r["pos"] == pos and 0.10 <= base(r) < 0.30]
        if rs:
            print(f"  {pos}: n={len(rs)} pred {fmt(sum(base(r) for r in rs) / len(rs))} actual {fmt(sum(r['a_bonus'] for r in rs) / len(rs))}")

    # alternatives; priors fitted on the fit seasons only
    prior = bonus_prior(fit)
    grid = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.4, 1.6, 1.8, 2.0]
    print("\nAlternatives (fit on the fit seasons, graded on the holdout, paired vs the live term):")
    print(f"  per-90 bonus prior by position (fit seasons): " + ", ".join(f"{p} {fmt(prior[p])}" for p in POSITIONS))
    llfun = lambda r, p: pois_dev(r["a_bonus"], p)
    cands = {}
    # (a) live formula, scaled
    ll = {k: sum(llfun(r, k * bonus_now(r["el"], r["t"], r["mp"])) for r in fit) / len(fit) for k in grid}
    ka = min(ll, key=ll.get)
    cands[f"live x{ka}"] = lambda r, k=ka: k * bonus_now(r["el"], r["t"], r["mp"])
    # (b) per-90 rate x expected share of a game, prior-shrunk, for a few shrink weights
    for sh in (500, 1000, 1500):
        ll = {k: sum(llfun(r, bonus_p90(r["el"], r["mp"], k, prior[r["pos"]], sh)) for r in fit) / len(fit) for k in grid}
        kb = min(ll, key=ll.get)
        cands[f"per-90 x mp, shrink {sh}, k={kb}"] = lambda r, k=kb, sh=sh: bonus_p90(r["el"], r["mp"], k, prior[r["pos"]], sh)
    # (c) live formula without the mp factor (bonus/gws already includes his minutes) - the double-count hypothesis
    ll = {k: sum(llfun(r, k * bonus_now(r["el"], r["t"], 1.0) * min(1.0, 1.0)) for r in fit) / len(fit) for k in grid}
    cands["live without the second mp (x mp only once via total) k=1"] = lambda r: bonus_now(r["el"], r["t"], 1.0)
    res["alts"] = {}
    for name, f in cands.items():
        m, se = paired(hold, base, f, llfun)
        f_pts = lambda r, f=f: r["xp"] - base(r) + f(r)
        mp_, sep, mq, sq = pts_gain(hold, f_pts)
        d = describe(hold, f, "a_bonus")
        print(f"  {name:62s} ratio {fmt(d['ratio'], 2)}  bonus log-loss gain {fmt(m, 5)} +- {fmt(se, 5)} ({fmt(m / se if se else 0, 1)} SE)  points MAE gain {fmt(mp_, 4)} +- {fmt(sep, 4)}, MSE gain {fmt(mq, 4)} +- {fmt(sq, 4)}")
        res["alts"][name] = {"ll_gain": m, "se": se, "pts_mae_gain": mp_, "pts_se": sep, "pts_mse_gain": mq, "pts_mse_se": sq, "ratio": d["ratio"]}

    # leave-one-season-out for the best simple change (live x k)
    print("\nLeave-one-season-out for 'live x k' (k fitted on the other two seasons):")
    res["loso"] = {}
    for s in SEASONS:
        fs = [r for r in data if r["season"] != s]
        hs = [r for r in data if r["season"] == s]
        ll = {k: sum(llfun(r, k * bonus_now(r["el"], r["t"], r["mp"])) for r in fs) / len(fs) for k in grid}
        kb = min(ll, key=ll.get)
        f = lambda r, kb=kb: kb * bonus_now(r["el"], r["t"], r["mp"])
        m, se = paired(hs, base, f, llfun)
        f_pts = lambda r, f=f: r["xp"] - base(r) + f(r)
        mp_, sep, mq, sq = pts_gain(hs, f_pts)
        print(f"  hold {s}: k={kb}  ll gain {fmt(m, 5)} +- {fmt(se, 5)} ({fmt(m / se if se else 0, 1)} SE)  points MAE gain {fmt(mp_, 4)} +- {fmt(sep, 4)}, MSE gain {fmt(mq, 4)} +- {fmt(sq, 4)}")
        res["loso"][s] = {"k": kb, "ll_gain": m, "se": se, "pts_mae_gain": mp_, "pts_se": sep, "pts_mse_gain": mq, "pts_mse_se": sq}

    # contribution of the bonus term to total xp, for scale
    avg = sum(base(r) for r in data) / len(data)
    print(f"\nScale: the live bonus term averages {fmt(avg)} xP per player-GW (all rows), actual bonus {fmt(sum(r['a_bonus'] for r in data) / len(data))}; "
          f"the assist term averages {fmt(3 * sum(xa_term(r['el'], r['mp'], pos=r['pos']) for r in data) / len(data))} xP (x3), actual assist points {fmt(3 * sum(r['a_assist'] for r in data) / len(data))}.")
    return res


def study_combined(data):
    """What matters for the live model: learn.py already re-fits actual = a + b * xp per position, so a term that is merely too small
    (a constant shortfall) is absorbed. Swap the terms, RE-FIT the per-position line on the other seasons, grade on the held-out season:
    squared error of points (clustered paired SE), plus Spearman rank correlation. Variants: assists k, bonus per-90 shrink 1500 k=1."""
    print("\n=== COMBINED: swap the terms, then re-fit the per-position line (as learn.py does) on the other seasons ===")
    res = {}
    prior_all = {s: bonus_prior([r for r in data if r["season"] != s]) for s in SEASONS}
    variants = {
        "assist k=1.5 (xA and prior)": lambda r, pr: r["xp"] - 3 * xa_term(r["el"], r["mp"], pos=r["pos"]) + 3 * xa_term(r["el"], r["mp"], k=1.5, prior_scale=1.5, pos=r["pos"]),
        "assist shrink 1000": lambda r, pr: r["xp"] - 3 * xa_term(r["el"], r["mp"], pos=r["pos"]) + 3 * xa_term(r["el"], r["mp"], shrink=1000, pos=r["pos"]),
        "bonus per-90 x mp (shrink 1500, k=1)": lambda r, pr: r["xp"] - bonus_now(r["el"], r["t"], r["mp"]) + bonus_p90(r["el"], r["mp"], 1.0, pr[r["pos"]], 1500),
        "bonus live x2": lambda r, pr: r["xp"] + bonus_now(r["el"], r["t"], r["mp"]),
        "both (assist k=1.5 + bonus per-90)": lambda r, pr: r["xp"] - 3 * xa_term(r["el"], r["mp"], pos=r["pos"]) + 3 * xa_term(r["el"], r["mp"], k=1.5, prior_scale=1.5, pos=r["pos"])
        - bonus_now(r["el"], r["t"], r["mp"]) + bonus_p90(r["el"], r["mp"], 1.0, pr[r["pos"]], 1500),
    }
    for name, f in variants.items():
        gains, ses, rho_b, rho_a = [], [], [], []
        for s in SEASONS:
            fs = [r for r in data if r["season"] != s]
            hs = [r for r in data if r["season"] == s]
            pr = prior_all[s]
            line_b, line_a = {}, {}
            for pos in POSITIONS:
                sub = [r for r in fs if r["pos"] == pos]
                line_b[pos] = C.fit_linear([r["xp"] for r in sub], [r["a_pts"] for r in sub])
                line_a[pos] = C.fit_linear([f(r, pr) for r in sub], [r["a_pts"] for r in sub])
            fb = lambda r: max(0.0, line_b[r["pos"]][0] + line_b[r["pos"]][1] * r["xp"])
            fa = lambda r: max(0.0, line_a[r["pos"]][0] + line_a[r["pos"]][1] * f(r, pr))
            m, se = paired(hs, fb, fa, lambda r, p: (p - r["a_pts"]) ** 2)
            gains.append((m, se))
            rho_b.append(C._pearson(C._ranks([fb(r) for r in hs]), C._ranks([r["a_pts"] for r in hs])))
            rho_a.append(C._pearson(C._ranks([fa(r) for r in hs]), C._ranks([r["a_pts"] for r in hs])))
        gm = sum(g for g, _ in gains) / 3
        print(f"  {name:42s} MSE gain by held-out season " + ", ".join(f"{g:+.4f}+-{e:.4f}" for g, e in gains) +
              f"  mean {gm:+.4f}; Spearman {sum(rho_b) / 3:.4f} -> {sum(rho_a) / 3:.4f}")
        res[name] = {"mse_gain": [g for g, _ in gains], "se": [e for _, e in gains], "spearman_before": rho_b, "spearman_after": rho_a}
    sse = sum((r["xp"] - r["a_pts"]) ** 2 for r in data) / len(data)
    print(f"  (scale: mean squared error of the raw total xP is {sse:.3f})")
    return res


# ---------------------------------------------------------------- this season (player_log GW8-17 + FPL live bonus)
def live_bonus(gw):
    f = C.CACHE / f"live_gw{gw}.json"
    if not f.exists():
        req = urllib.request.Request(f"https://fantasy.premierleague.com/api/event/{gw}/live/", headers={"User-Agent": "Mozilla/5.0"})
        f.write_bytes(urllib.request.urlopen(req, timeout=30).read())
    return {e["id"]: e["stats"] for e in json.loads(f.read_bytes())["elements"]}


def study_this_season():
    print("\n=== THIS SEASON (2026-27): player_log.json GW8-17 ===")
    log = json.loads((Path(__file__).resolve().parent / "player_log.json").read_text())["gws"]
    res = {}
    rows = []
    for g, e in log.items():
        cols = e["cols"]
        for row in e["rows"]:
            d = dict(zip(cols, row))
            if d.get("o_min") is None or d.get("o_assists") is None:
                continue
            d["gw"] = int(g)
            rows.append(d)
    played = [d for d in rows if d["o_min"] > 0]
    print(f"graded rows {len(rows)} (played {len(played)}) over GW{min(d['gw'] for d in rows)}-{max(d['gw'] for d in rows)}")
    for pos in ("ALL",) + POSITIONS:
        rs = [d for d in rows if pos == "ALL" or d["pos"] == pos]
        if not rs:
            continue
        pa = sum(d["p_assist"] for d in rs) / len(rs)
        aa = sum(1 for d in rs if d["o_assists"] >= 1) / len(rs)
        aas = sum(d["o_assists"] for d in rs) / len(rs)
        print(f"  {pos:4} n={len(rs):5d} P(assist>=1) predicted {fmt(pa)} actual {fmt(aa)} (ratio {fmt(pa / aa if aa else float('nan'), 2)}); assists per row actual {fmt(aas)}")
        res[pos] = {"n": len(rs), "pred": pa, "act": aa}
    print("  expected assists -ln(1-p_assist) vs actual assists, regulars only (270+ minutes before the deadline, as in the vaastav test):")
    for pos in ("ALL",) + POSITIONS:
        rs = [d for d in rows if d["min"] >= 270 and (pos == "ALL" or d["pos"] == pos)]
        if rs:
            lam = sum(-math.log(max(1e-9, 1 - min(0.999, d["p_assist"]))) for d in rs)
            act = sum(d["o_assists"] for d in rs)
            print(f"    {pos:4} n={len(rs):5d} expected {fmt(lam / len(rs))} actual {fmt(act / len(rs))} ratio {fmt(lam / act if act else float('nan'), 2)}")
            res["lam_" + pos] = {"n": len(rs), "exp": lam / len(rs), "act": act / len(rs)}
    print("  logged xp vs actual points (all graded rows): " + ", ".join(
        f"{pos} {fmt(sum(d['xp'] for d in rows if d['pos'] == pos) / max(1, sum(1 for d in rows if d['pos'] == pos)), 2)} vs "
        f"{fmt(sum(d['o_pts'] for d in rows if d['pos'] == pos) / max(1, sum(1 for d in rows if d['pos'] == pos)), 2)}" for pos in POSITIONS))
    # the same, by bucket of p_assist, rows with xp >= 1 (those the page shows)
    print("  calibration of p_assist (rows with a p_assist > 0):")
    for lo, hi, n, p, a in by_bucket([dict(d, hit=1.0 if d["o_assists"] >= 1 else 0.0) for d in rows if d["p_assist"] > 0], lambda r: r["p_assist"], "hit",
                                     [0, 0.03, 0.06, 0.1, 0.15, 0.2, 0.3, 1.01]):
        print(f"    p {lo:.2f}-{hi:.2f} n={n:5d} predicted {fmt(p)} actual {fmt(a)}")
    try:
        live = {g: live_bonus(g) for g in range(1, max(d["gw"] for d in rows) + 1)}
    except Exception as ex:                       # network may be closed; the vaastav study stands on its own
        print(f"  (FPL live bonus not available: {ex})")
        return res
    # bonus as of the deadline from live stats of earlier gameweeks; model term rebuilt from the logged minutes / mp
    brs = []
    for d in rows:
        g = d["gw"]
        prior_b = sum(live[k].get(d["id"], {}).get("bonus", 0) for k in range(1, g))
        a_b = live[g].get(d["id"], {}).get("bonus", 0)
        w = min(1.0, d["min"] / ai_team.SHRINK_MINUTES)
        brs.append({"pos": d["pos"], "t": g, "mp": d["mp"], "a_bonus": a_b, "now": prior_b / max(1, g - 1) * 0.5 * w * d["mp"],
                    "p90": (prior_b * 90.0 / d["min"] if d["min"] > 0 else 0.0), "w": w, "xp": d["xp"], "a_pts": d["o_pts"], "min": d["min"]})
    print("  bonus term rebuilt from the log (minutes, mp) and FPL live bonus of earlier gameweeks:")
    for pos in ("ALL",) + POSITIONS:
        rs = [b for b in brs if pos == "ALL" or b["pos"] == pos]
        if rs:
            p, a = sum(b["now"] for b in rs) / len(rs), sum(b["a_bonus"] for b in rs) / len(rs)
            print(f"    {pos:4} n={len(rs):5d} predicted {fmt(p)} actual {fmt(a)} ratio {fmt(p / a if a else float('nan'), 2)}")
            res["bonus_" + pos] = {"n": len(rs), "pred": p, "act": a}
    rs = [b for b in brs if b["now"] > 0]
    for lo, hi, n, p, a in by_bucket(rs, lambda r: r["now"], "a_bonus", [0, 0.05, 0.10, 0.15, 0.2, 0.3, 0.45, 0.7, 3]):
        print(f"    pred {lo:.2f}-{hi:.2f} n={n:5d} mean pred {fmt(p)} actual {fmt(a)} ratio {fmt(p / a if a else float('nan'), 2)}")
    return res


def main():
    live = "--live" in sys.argv
    data = []
    for s in SEASONS:
        data += rows_for(s)
    print(f"player-GWs: " + ", ".join(f"{s} {sum(1 for r in data if r['season'] == s)}" for s in SEASONS))
    # sanity: the rebuilt terms add up to the model (xa and bonus enter linearly; check model_outlook agrees with xa_term for single fixtures)
    chk = [r for r in data if r["n_fx"] == 1][:300]
    worst = max(abs(ai_team.model_outlook(r["el"], [{"fdr": 3, "opp": "X", "side": "H"}], r["t"] - 1, None, None)["assists"] - xa_term(r["el"], r["mp"], pos=r["pos"])) for r in chk)
    print(f"max |model_outlook assists - rebuilt xA term| over {len(chk)} rows: {worst:.2e}")
    print("\nTotal model xP vs actual points (all rows, mean per player-GW): " + ", ".join(
        f"{s} {fmt(sum(r['xp'] for r in data if r['season'] == s) / sum(1 for r in data if r['season'] == s), 2)} vs "
        f"{fmt(sum(r['a_pts'] for r in data if r['season'] == s) / sum(1 for r in data if r['season'] == s), 2)}" for s in SEASONS))
    hold = [r for r in data if r["season"] == "2025-26"]
    fit = [r for r in data if r["season"] != "2025-26"]
    out = {"assists": study_assists(data, hold, fit), "bonus": study_bonus(data, hold, fit)}
    out["combined"] = study_combined(data)
    if live:
        out["this_season"] = study_this_season()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=str) + "\n")


if __name__ == "__main__":
    main()
