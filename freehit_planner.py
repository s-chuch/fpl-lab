"""Free Hit planner data: per-gameweek model projections for every player over the next few open
gameweeks, plus this team's Free Hit budget (selling value of the squad + bank).

The dashboard (freehit-view.js) builds the optimal 15-man Free Hit squad from this pool in the browser,
so interactive swaps use exactly the same numbers. Projections come from the same model as the transfer
planner (ai_team.player_values, one gameweek at a time, same availability fade for later weeks)."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

HORIZON = 6
NEED = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}
XI_MIN = {"DEF": 3, "MID": 2, "FWD": 1}
XI_MAX = {"DEF": 5, "MID": 5, "FWD": 3}
POS_ORDER = ["GKP", "DEF", "MID", "FWD"]


def _xi_score(squad, gi):
    """(XI projected points + captain, bench projected points) for a 15-man squad in gameweek index gi."""
    xp = lambda p: p["xp"][gi]
    by = {pos: sorted([p for p in squad if p["pos"] == pos], key=lambda p: -xp(p)) for pos in POS_ORDER}
    xi = [by["GKP"][0]]
    cnt = {"DEF": 0, "MID": 0, "FWD": 0}
    for pos in XI_MIN:
        for p in by[pos][:XI_MIN[pos]]:
            xi.append(p); cnt[pos] += 1
    rest = sorted([p for pos in XI_MIN for p in by[pos] if p not in xi], key=lambda p: -xp(p))
    for p in rest:
        if len(xi) >= 11:
            break
        if cnt[p["pos"]] < XI_MAX[p["pos"]]:
            xi.append(p); cnt[p["pos"]] += 1
    bench = [p for p in squad if p not in xi]
    return sum(xp(p) for p in xi) + max(xp(p) for p in xi), sum(xp(p) for p in bench)


def check_constraints(players, budget, locked=(), excluded=()):
    """Plain-Python feasibility check for Lock / Exclude. Returns "" when a legal squad can exist, else a
    short message (a player both locked and excluded, too many locked in a position or club, no
    position left to fill, or the locked players plus the cheapest legal fill cost more than the budget)."""
    locked, excluded = set(locked), set(excluded)
    by = {p["id"]: p for p in players}
    both = locked & excluded
    if both:
        pid = min(both)
        return "%s is both locked and excluded." % (by[pid]["name"] if pid in by else "A player")
    L = [by[i] for i in locked if i in by]
    for pos, k in NEED.items():
        if sum(1 for p in L if p["pos"] == pos) > k:
            return "More than %d locked %s players." % (k, pos)
    clubs = {}
    for p in L:
        clubs[p["club"]] = clubs.get(p["club"], 0) + 1
        if clubs[p["club"]] > 3:
            return "More than 3 locked players from %s." % p["club"]
    cost = sum(round(p["cost"] * 10) for p in L)
    have = {p["id"] for p in L}
    for pos, k in NEED.items():
        need = k - sum(1 for p in L if p["pos"] == pos)
        cheap = sorted((p for p in players if p["pos"] == pos and p["cost"] > 0 and p["id"] not in excluded
                        and p["id"] not in have), key=lambda p: p["cost"])
        pick = []
        for p in cheap:
            if len(pick) >= need:
                break
            if clubs.get(p["club"], 0) < 3:
                pick.append(p)
                clubs[p["club"]] = clubs.get(p["club"], 0) + 1
        if len(pick) < need:
            return "Not enough %s players left after the exclusions." % pos
        cost += sum(round(p["cost"] * 10) for p in pick)
    if cost > round(budget * 10):
        return "Locked players leave too little budget for a legal squad."
    return ""


def optimal_squad(players, gi, budget, locked=(), excluded=()):
    """Exact best Free Hit 15 for one gameweek: maximise XI + captain projected points (bench breaks ties),
    within budget, 2/5/5/3 by position, max 3 per club. Mixed-integer program (scipy); None if scipy is missing
    or the squad is infeasible. `locked` ids must be in the squad, `excluded` ids never are
    (check_constraints says why when it is infeasible)."""
    try:
        import numpy as np
        from scipy.optimize import milp, LinearConstraint, Bounds
        from scipy.sparse import lil_matrix
    except ImportError:
        return None
    locked, excluded = set(locked), set(excluded)
    if check_constraints(players, budget, locked, excluded):
        return None
    P = [p for p in players if p["cost"] > 0 and p["id"] not in excluded]
    n = len(P)
    xp = np.array([p["xp"][gi] for p in P])
    N = 3 * n                                   # squad pick, starts, captain
    obj = np.zeros(N)
    obj[n:2 * n] = -xp
    obj[2 * n:] = -xp
    obj[:n] = -1e-3 * xp   # bench tie-break; below the 0.01 step of XI scores
    rows, lo, hi = [], [], []

    def add(coefs, a, b):
        rows.append(coefs); lo.append(a); hi.append(b)

    for pos, k in NEED.items():
        add([(i, 1) for i in range(n) if P[i]["pos"] == pos], k, k)
    add([(n + i, 1) for i in range(n)], 11, 11)
    add([(n + i, 1) for i in range(n) if P[i]["pos"] == "GKP"], 1, 1)
    for pos in XI_MIN:
        add([(n + i, 1) for i in range(n) if P[i]["pos"] == pos], XI_MIN[pos], XI_MAX[pos])
    for i in range(n):
        add([(n + i, 1), (i, -1)], -np.inf, 0)
        add([(2 * n + i, 1), (n + i, -1)], -np.inf, 0)
    add([(2 * n + i, 1) for i in range(n)], 1, 1)
    add([(i, round(P[i]["cost"] * 10)) for i in range(n)], -np.inf, round(budget * 10))
    for club in {p["club"] for p in P}:
        add([(i, 1) for i in range(n) if P[i]["club"] == club], -np.inf, 3)
    A = lil_matrix((len(rows), N))
    for r, coefs in enumerate(rows):
        for j, v in coefs:
            A[r, j] = v
    lb = np.zeros(N)
    for i in range(n):
        if P[i]["id"] in locked:
            lb[i] = 1
    res = milp(obj, constraints=LinearConstraint(A.tocsr(), lo, hi), integrality=np.ones(N), bounds=Bounds(lb, 1))
    if res.x is None:
        return None
    x = np.round(res.x).astype(int)
    squad = [P[i] for i in range(n) if x[i]]
    return [p["id"] for p in _polish_bench(squad, P, gi, budget, locked)]


def _polish_bench(squad, pool, gi, budget, locked=()):
    """Keep the optimal XI + captain score, but spend spare budget on the best bench (autosub cover).
    The solver's tiny bench tie-break is below its tolerance, so this pass does it explicitly."""
    xp = lambda p: p["xp"][gi]
    t = lambda p: round(p["cost"] * 10)
    B = round(budget * 10)

    def clubs_ok(sq):
        c = {}
        for p in sq:
            c[p["club"]] = c.get(p["club"], 0) + 1
        return max(c.values()) <= 3

    best_xi = round(_xi_score(squad, gi)[0], 6)
    improved = True
    while improved:
        improved = False
        bench_now = _xi_score(squad, gi)[1]
        pick = None
        for out in squad:
            if out["id"] in locked:
                continue
            for inn in pool:
                if inn["pos"] != out["pos"] or any(inn["id"] == p["id"] for p in squad):
                    continue
                if inn.get("status") in ("u", "n") or xp(inn) <= 0:
                    continue
                cand = [inn if p["id"] == out["id"] else p for p in squad]
                if sum(t(p) for p in cand) > B or not clubs_ok(cand):
                    continue
                xi_s, bench_s = _xi_score(cand, gi)
                if round(xi_s, 6) + 1e-9 < best_xi:
                    continue
                if bench_s > bench_now + 1e-9 and (pick is None or bench_s > pick[0]):
                    pick = (bench_s, cand)
        if pick:
            squad = pick[1]
            improved = True
    return squad
ET = ZoneInfo("America/Toronto")


def _deadline_et(iso):
    if not iso:
        return ""
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(ET)
        return d.strftime("%a %b %-d, %-I:%M %p ET")
    except ValueError:
        return ""


def build_freehit_pool(boot, ds, teams_by_id, inputs, team, fixture_scan, horizon=HORIZON):
    import ai_team
    start = ds.get("next_gw")
    if not start:
        return {}
    events = {e["id"]: e for e in boot["events"]}
    gws = [g for g in range(start, start + horizon) if g in events]
    if not gws:
        return {}
    finished = sum(1 for e in boot["events"] if e.get("finished"))
    locked = ds.get("locked_gw")
    played = max(1, finished + (1 if locked and not events.get(locked, {}).get("finished") else 0))
    uwins, risk, _live = inputs or ({}, {}, None)
    per_gw = []
    for idx, g in enumerate(gws):
        risk_g = risk if (idx == 0 or not risk) else {**risk, "club_rest": {}, "rot_names": {}}
        vals = ai_team.player_values(boot, fixture_scan(g, teams_by_id), {}, played, uwins, risk_g)
        if idx >= 2:      # same fade as planner.py: injuries/doubts matter less further out
            for p in vals.values():
                a = p["avail"]
                if 0 < a < 1:
                    p["xp"] = round(p["xp"] / a * (1 - (1 - a) * 0.5 ** (idx - 1)), 2)
        per_gw.append(vals)
    base = per_gw[0]
    els = {e["id"]: e for e in boot["elements"]}
    players = []
    for pid, v in base.items():
        el = els.get(pid) or {}
        chance = el.get("chance_of_playing_next_round")
        players.append({
            "id": pid, "name": v["name"], "club": v["club"], "pos": v["pos"], "cost": v["cost"],
            "status": v.get("status") or "a", "chance": chance,
            "xp": [round(float((vals.get(pid) or {}).get("xp") or 0), 2) for vals in per_gw],
            "fix": [(vals.get(pid) or {}).get("fixture") or "Blank" for vals in per_gw],
        })
    players.sort(key=lambda p: (p["pos"], -max(p["xp"] or [0])))
    team = team or {}
    sell = team.get("live_value") if team.get("live_value") is not None else team.get("value")
    bank = team.get("bank") or 0
    budget = round(float(sell or 100) + float(bank or 0), 1)
    optimal = {}
    for gi, g in enumerate(gws):
        ids = optimal_squad(players, gi, budget)
        if ids:
            optimal[str(g)] = ids
    return {
        "optimal": optimal,      # {gw: [15 player ids]} exact best squad; the page falls back to its own search if missing
        "gws": [{"gw": g, "deadline_et": _deadline_et(events[g].get("deadline_time"))} for g in gws],
        "budget": budget, "sell_value": sell, "bank": bank,
        "players": players,
        "note": "Projected points are the lab model's own per-gameweek expected points. Budget = squad selling value + bank.",
    }
