"""Probability scoring for the model's logged forecasts (pure: no network, no file reads, never raises).

Conversion on read: `p_goal`, `p_assist` and `p_gi` in player_log.json are the model's EXPECTED COUNTS (0.51 expected goals; up to 1.4), not
chances, and learn.py may want them as they are, so the log is unchanged and `chance` turns them into P(at least one) = 1 - exp(-x) here,
the same Poisson step build_predictions uses for the page. p_dc, p_start and haul are logged as probabilities already.

Inputs are the two saved logs (already loaded dicts):
  player_log.json      one row per relevant player and gameweek: the model's numbers (p_goal, p_assist, p_gi = expected counts, p_dc,
                       p_start, haul), expected points `xp`, FPL `form`, and once the gameweek settles the outcome
                       (o_goals, o_assists, o_dc, o_start, o_pts, o_min).  This is every player the model rated, so
                       it is the fair population for Brier / log loss / calibration.
  prediction_log.json  the top-10 lists (goals, assists, goal-or-assist, DEFCON, clean sheets by club) with the
                       probability shown (`p`, after recalibration) and `raw`, plus Target's top 10; graded results.

What it reports (`build` -> the dict stored as data["model_scoring"]):
  * Brier score and log loss for each probability output, and a skill score against a base-rate forecast (the
    mean outcome rate, by position where the player's position is known; it is computed on the same rows, so it
    is slightly kinder to the baseline than a true out-of-sample rate: a conservative yardstick).
  * Bucketed calibration tables: predicted vs actual rate by probability bucket, with n.
  * Bucketed MAE of expected points by xp band and by position, and MAE against two baselines (FPL form and the
    position mean).
  * Paired differences with standard errors clustered by gameweek (players in one gameweek share fixtures and
    luck, so rows are not independent): model vs base rate, expected points vs form, model's top 10 vs Target's.

Nothing here feeds a decision.  Below `MIN_N` rows a metric is marked `small` and the page says "n too small".
"""
import math

MIN_N = 30                  # rows a metric needs before its numbers are more than a hint
THIN_EVENTS = 5             # fewer events (or non-events) than this: still too few to read a skill score
EPS = 1e-3                  # probabilities are clipped to [EPS, 1 - EPS] for log loss
MIN_GWS = 2                 # graded gameweeks needed before anything is reported

# probability buckets per metric: [lower, upper), the last one closed
EDGES = {
    "goal": [0, .05, .10, .20, .35, 1.0], "assist": [0, .05, .10, .20, .35, 1.0], "gi": [0, .10, .20, .35, .50, 1.0],
    "dc": [0, .05, .15, .30, .50, 1.0], "start": [0, .30, .50, .70, .85, 1.0], "haul": [0, .04, .06, .08, .12, 1.0],
    "p_goals": [0, .25, .35, .45, .55, 1.0], "p_assists": [0, .15, .25, .35, 1.0], "p_gi": [0, .30, .40, .50, .60, 1.0],
    "p_defcon": [0, .30, .45, .60, .75, 1.0], "p_clean_sheets": [0, .30, .40, .50, 1.0],
}
LABEL = {"goal": "Goal", "assist": "Assist", "gi": "Goal or assist", "dc": "DEFCON", "start": "Starts", "haul": "Haul (10+ pts)",
         "p_goals": "Top 10 goals", "p_assists": "Top 10 assists", "p_gi": "Top 10 goal or assist", "p_defcon": "Top 10 DEFCON",
         "p_clean_sheets": "Top 10 clean sheets (clubs)"}
XP_BANDS = [0, 1.5, 2.5, 3.5, 4.5, 99]
DEFCON_THR = {"DEF": 10, "MID": 12, "FWD": 12}


# ---------------------------------------------------------------- scalar scores
def chance(expected):
    """P(at least one) for a Poisson count with this mean."""
    return 1 - math.exp(-max(0.0, expected))


def brier(ps, ys):
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ps) if ps else None


def log_loss(ps, ys):
    if not ps:
        return None
    s = 0.0
    for p, y in zip(ps, ys):
        p = min(1 - EPS, max(EPS, p))
        s -= math.log(p) if y else math.log(1 - p)
    return s / len(ps)


def skill(score, base_score):
    """1 - score / base_score: 0 = no better than the base rate, 1 = perfect, negative = worse."""
    if score is None or not base_score:
        return None
    return 1 - score / base_score


def paired_cluster(blocks):
    """Mean of paired per-row differences with a cluster-robust (by gameweek) standard error.
    `blocks` = {gw: [d, ...]} where d = (score of forecast A) - (score of forecast B) for one row.
    Ratio estimator: diff = sum(d) / N, SE = sqrt(G/(G-1) * sum_g (S_g - diff * n_g)^2) / N, so a gameweek with more
    players counts for more but its rows are treated as one correlated block, not independent draws.
    -> {"diff", "se", "n", "g"}; se is None with fewer than two gameweeks."""
    blocks = {g: list(v) for g, v in blocks.items() if v}
    n = sum(len(v) for v in blocks.values()); g = len(blocks)
    if not n:
        return {"diff": None, "se": None, "n": 0, "g": 0}
    diff = sum(sum(v) for v in blocks.values()) / n
    if g < 2:
        return {"diff": diff, "se": None, "n": n, "g": g}
    ss = sum((sum(v) - diff * len(v)) ** 2 for v in blocks.values())
    return {"diff": diff, "se": math.sqrt(g / (g - 1) * ss) / n, "n": n, "g": g}


def calibration_table(ps, ys, edges):
    """[[lo, hi, n, mean predicted, actual rate], ...] for buckets with at least one row."""
    out = []
    for i in range(len(edges) - 1):
        lo, hi = edges[i], edges[i + 1]
        last = i == len(edges) - 2
        idx = [j for j, p in enumerate(ps) if p >= lo and (p < hi or (last and p <= hi))]
        if idx:
            out.append([lo, hi, len(idx), round(sum(ps[j] for j in idx) / len(idx), 4), round(sum(ys[j] for j in idx) / len(idx), 4)])
    return out


def _r(x, k=4):
    return None if x is None else round(x, k)


# ---------------------------------------------------------------- rows from the logs
def _player_rows(plog):
    """Graded player_log rows as dicts (only gameweeks with outcomes; columns differ by gameweek)."""
    out = []
    for key, d in ((plog or {}).get("gws") or {}).items():
        try:
            cols = d.get("cols") or []
            if not d.get("graded") or "o_min" not in cols:
                continue
            ix = {c: i for i, c in enumerate(cols)}
            gw = int(d.get("gw", key))
            for r in d.get("rows") or []:
                if len(r) < len(cols):
                    continue
                row = {c: r[i] for c, i in ix.items()}
                if row.get("o_min") is None:
                    continue
                row["gw"] = gw
                out.append(row)
        except Exception:
            continue
    return out


def _outcomes(row):
    """-> {metric: (p, y)} available on this row (None parts skipped)."""
    res = {}
    pos = row.get("pos")
    og, oa = row.get("o_goals"), row.get("o_assists")
    if row.get("p_goal") is not None and og is not None:
        res["goal"] = (chance(row["p_goal"]), 1 if og >= 1 else 0)
    if row.get("p_assist") is not None and oa is not None:
        res["assist"] = (chance(row["p_assist"]), 1 if oa >= 1 else 0)
    if row.get("p_gi") is not None and og is not None and oa is not None:
        res["gi"] = (chance(row["p_gi"]), 1 if og + oa >= 1 else 0)
    if row.get("p_dc") is not None and row.get("o_dc") is not None and pos in DEFCON_THR:
        res["dc"] = (row["p_dc"], 1 if row["o_dc"] >= DEFCON_THR[pos] else 0)
    if row.get("p_start") is not None and row.get("o_start") is not None:
        res["start"] = (row["p_start"], 1 if row["o_start"] else 0)
    if row.get("haul") is not None and row.get("o_pts") is not None:
        res["haul"] = (row["haul"], 1 if row["o_pts"] >= 10 else 0)
    return res


def _base_rates(items):
    """items = [(pos, y)] -> ({pos: rate}, overall rate); a position with under 10 rows uses the overall rate."""
    tot = [y for _, y in items]
    overall = sum(tot) / len(tot) if tot else None
    by = {}
    for pos, y in items:
        by.setdefault(pos, []).append(y)
    return {p: (sum(v) / len(v) if len(v) >= 10 else overall) for p, v in by.items()}, overall


def _score_set(name, recs, pop_base=None, raw=None):
    """recs = [(gw, pos, p, y)] -> the compact metric dict.  `pop_base` = ({pos: rate}, overall) to use as the
    base-rate forecast (picks use the population's rate); default = this set's own rate by position.  `raw` = the
    uncorrected probabilities for the same rows (picks only)."""
    n = len(recs)
    ps = [r[2] for r in recs]; ys = [r[3] for r in recs]
    k = sum(ys)
    out = {"n": n, "events": k, "small": n < MIN_N, "thin": n >= MIN_N and min(k, n - k) < THIN_EVENTS,
           "gws": len({r[0] for r in recs})}
    if not n:
        return out
    by, overall = pop_base if pop_base else _base_rates([(r[1], r[3]) for r in recs])
    bs = [by.get(r[1], overall) for r in recs]
    bs = [overall if b is None else b for b in bs]
    b_model, b_base = brier(ps, ys), brier(bs, ys)
    ll_model, ll_base = log_loss(ps, ys), log_loss(bs, ys)
    blocks = {}
    for (gw, _, p, y), b in zip(recs, bs):
        blocks.setdefault(gw, []).append((p - y) ** 2 - (b - y) ** 2)
    pc = paired_cluster(blocks)
    out.update({"mean_p": _r(sum(ps) / n), "rate": _r(k / n), "base": _r(overall), "brier": _r(b_model), "brier_base": _r(b_base),
                "skill": _r(skill(b_model, b_base)), "logloss": _r(ll_model), "logloss_base": _r(ll_base),
                "skill_ll": _r(skill(ll_model, ll_base)), "diff": _r(pc["diff"], 5), "se": _r(pc["se"], 5)})
    if raw is not None:
        out["brier_raw"] = _r(brier(raw, ys))
    out["bins"] = calibration_table(ps, ys, EDGES[name])
    return out


# ---------------------------------------------------------------- expected points
def _xp_scores(rows):
    """MAE of expected points by xp band and by position, plus paired MAE differences against FPL form and the
    position mean (negative diff = the model is closer)."""
    rs = [r for r in rows if r.get("xp") is not None and r.get("o_pts") is not None]
    out = {"n": len(rs), "small": len(rs) < MIN_N}
    if not rs:
        return out
    err = lambda r: abs(r["o_pts"] - r["xp"])
    out["mae"] = _r(sum(err(r) for r in rs) / len(rs), 3)
    out["bias"] = _r(sum(r["xp"] - r["o_pts"] for r in rs) / len(rs), 3)      # mean expected minus actual
    bands = []
    for i in range(len(XP_BANDS) - 1):
        lo, hi = XP_BANDS[i], XP_BANDS[i + 1]
        b = [r for r in rs if lo <= r["xp"] < hi]
        if b:
            bands.append([lo, hi, len(b), _r(sum(r["xp"] for r in b) / len(b), 2), _r(sum(r["o_pts"] for r in b) / len(b), 2), _r(sum(err(r) for r in b) / len(b), 2)])
    out["bands"] = bands
    pos = []
    for p in ("GKP", "DEF", "MID", "FWD"):
        b = [r for r in rs if r.get("pos") == p]
        if b:
            pos.append([p, len(b), _r(sum(r["xp"] for r in b) / len(b), 2), _r(sum(r["o_pts"] for r in b) / len(b), 2), _r(sum(err(r) for r in b) / len(b), 2)])
    out["pos"] = pos
    mean_by = {}
    for r in rs:
        mean_by.setdefault(r.get("pos"), []).append(r["o_pts"])
    mean_by = {p: sum(v) / len(v) for p, v in mean_by.items()}
    for key, ref in (("vs_form", lambda r: r.get("form")), ("vs_pos_mean", lambda r: mean_by.get(r.get("pos")))):
        blocks = {}
        for r in rs:
            f = ref(r)
            if f is not None:
                blocks.setdefault(r["gw"], []).append(err(r) - abs(r["o_pts"] - f))
        pc = paired_cluster(blocks)
        if pc["n"]:
            ref_mae = sum(abs(r["o_pts"] - ref(r)) for r in rs if ref(r) is not None) / pc["n"]
            out[key] = {"ref_mae": _r(ref_mae, 3), "diff": _r(pc["diff"], 4), "se": _r(pc["se"], 4), "n": pc["n"], "g": pc["g"]}
    return out


# ---------------------------------------------------------------- prediction_log picks and Target
def _pick_records(log):
    """-> {metric: [(gw, pos, p, y, raw)]} for graded picks, p and raw as probabilities 0-1."""
    out = {k: [] for k in ("p_goals", "p_assists", "p_gi", "p_defcon", "p_clean_sheets")}
    name = {"goals": "p_goals", "assists": "p_assists", "gi": "p_gi", "defcon": "p_defcon", "clean_sheets": "p_clean_sheets"}
    for g in ((log or {}).get("gws") or {}).values():
        if not g.get("graded"):
            continue
        gw = int(g.get("gw", 0))
        for cat, key in name.items():
            for pk, rs in zip((g.get("picks") or {}).get(cat, []), (g.get("results") or {}).get(cat, [])):
                try:
                    p = pk.get("p"); y = rs.get("hit")
                    if p is None or y is None:
                        continue
                    raw = pk.get("raw", p)
                    out[key].append((gw, pk.get("pos"), p / 100.0, 1 if y else 0, (raw if raw is not None else p) / 100.0))
                except Exception:
                    continue
    return out


def _vs_target(log):
    """Model's top 10 against Target's top 10 on the gameweeks where both were saved and graded: hit rate for
    goal-or-assist and attacking points per pick, paired by gameweek (each gameweek is one block)."""
    out = {}
    both = []
    for g in ((log or {}).get("gws") or {}).values():
        r = g.get("results") or {}
        if g.get("graded") and r.get("target") and r.get("gi"):
            both.append((int(g.get("gw", 0)), r))
    for key, model_cat, field in (("gi", "gi", "hit"), ("pts", "ap", "pts")):
        blocks, m_tot, t_tot, mn, tn = {}, 0.0, 0.0, 0, 0
        for gw, r in both:
            ms = [(1 if x.get(field) else 0) if field == "hit" else x.get(field) for x in r.get(model_cat, [])]
            ts = [(1 if x.get(field) else 0) if field == "hit" else x.get(field) for x in r.get("target", [])]
            ms = [x for x in ms if x is not None]; ts = [x for x in ts if x is not None]
            if not ms or not ts:
                continue
            tbar = sum(ts) / len(ts)
            blocks[gw] = [x - tbar for x in ms]
            m_tot += sum(ms); t_tot += sum(ts); mn += len(ms); tn += len(ts)
        if blocks:
            pc = paired_cluster(blocks)
            out[key] = {"model": _r(m_tot / mn, 3), "target": _r(t_tot / tn, 3), "diff": _r(pc["diff"], 4), "se": _r(pc["se"], 4),
                        "n": mn, "g": pc["g"], "small": mn < MIN_N}
    return out


# ---------------------------------------------------------------- entry point
def build(plog, plan_log=None):
    """The data["model_scoring"] dict.  Never raises: a failing metric is left out and the rest still show.
    -> {"empty": True, "reason": ...} when there are fewer than MIN_GWS graded gameweeks."""
    try:
        rows = _player_rows(plog)
    except Exception:
        rows = []
    gws = sorted({r["gw"] for r in rows})
    if len(gws) < MIN_GWS or not rows:
        return {"empty": True, "reason": f"{len(gws)} graded gameweek{'' if len(gws) == 1 else 's'} so far; scoring needs {MIN_GWS}", "min_n": MIN_N}
    out = {"empty": False, "min_n": MIN_N, "gws": [gws[0], gws[-1]], "n_gws": len(gws), "rows": len(rows), "players": {}, "picks": {}}
    pop = {}
    for name in ("goal", "assist", "gi", "dc", "start", "haul"):
        try:
            recs = []
            for r in rows:
                o = _outcomes(r).get(name)
                if o:
                    recs.append((r["gw"], r.get("pos"), o[0], o[1]))
            if recs:
                out["players"][name] = _score_set(name, recs)
                pop[name] = _base_rates([(x[1], x[3]) for x in recs])
        except Exception:
            continue
    try:
        out["xp"] = _xp_scores(rows)
    except Exception:
        pass
    try:
        picks = _pick_records(plan_log)
        pop_for = {"p_goals": "goal", "p_assists": "assist", "p_gi": "gi", "p_defcon": "dc"}
        for key, recs in picks.items():
            if not recs:
                continue
            base = pop.get(pop_for.get(key))          # the whole logged population's rate; clean sheets have none
            try:
                if base:
                    out["picks"][key] = _score_set(key, [r[:4] for r in recs], pop_base=base, raw=[r[4] for r in recs])
                else:
                    m = _score_set(key, [r[:4] for r in recs], raw=[r[4] for r in recs])
                    for k in ("base", "brier_base", "skill", "logloss_base", "skill_ll", "diff", "se"):
                        m.pop(k, None)               # no population rate exists for clubs: say nothing rather than a trivial skill
                    out["picks"][key] = m
            except Exception:
                continue
    except Exception:
        pass
    try:
        vt = _vs_target(plan_log)
        if vt:
            out["vs_target"] = vt
    except Exception:
        pass
    return out
