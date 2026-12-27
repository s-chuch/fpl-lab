"""Hindsight tests of two simple rules on the manager's REAL squads: the Decision log's "Form" and "Fixtures" sections.

For every finished gameweek: take the 15 players the manager actually held, rank them on a rule, and score what the week would have been
had the best 11 on that rule started (the worst four on the bench, in order) and the best player on that rule worn the armband.
  Form      = FPL's own form: average points over the player's matches (minutes > 0) in the 30 days before the gameweek's deadline.
  Fixtures  = total ease of the gameweek's fixtures, sum of (6 - difficulty); a double counts twice, a blank counts nothing. Ties go to form.
Three variants per rule so it is clear what drives the result: both (XI + captain), bench only (the real captain stays where he can), captain only.
Everything is scored with ai_team.score_plan (FPL auto-subs, captain -> vice, Triple Captain, Bench Boost, hits) on the week's real chip and hit
cost; a week counts only when re-scoring the REAL plan with the same engine reproduces FPL's own points.
Difficulty ratings are today's (FPL may have revised them during the season). This is a hindsight check on your own squads, not advice."""
from __future__ import annotations
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import ai_team
from fplbase import get, fixture_scan

RULE_TESTS_VERSION = 1
FORM_DAYS = 30
MIN_WEEKS = 8                      # before the page says anything about who is ahead (same bar as the Decision log)
POS = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
VARIANTS = ("both", "bench", "captain")
CHIPS = {"bboost": "bboost", "3xc": "3xc", "freehit": "freehit", "wildcard": "wildcard"}


def _when(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)


def form_before(history, deadline, days=FORM_DAYS):
    """(form, season points before the deadline): FPL form = mean points over matches with minutes in the `days` before `deadline`."""
    end = _when(deadline)
    start = end - timedelta(days=days)
    window, season = [], 0
    for h in history or []:
        try:
            k = _when(h["kickoff_time"])
        except (KeyError, TypeError, ValueError):
            continue
        if k >= end:
            continue
        season += int(h.get("total_points") or 0)
        if k >= start and int(h.get("minutes") or 0) > 0:
            window.append(int(h.get("total_points") or 0))
    return (sum(window) / len(window) if window else 0.0), season


def ease(fixtures):
    """Sum of (6 - difficulty) over the gameweek's fixtures: a double counts twice, a blank (no fixtures) counts nothing."""
    return float(sum(6 - (f.get("fdr") or 3) for f in fixtures or []))


def rule_plans(real, keys, vals_pos):
    """The three variant plans for a real plan. `keys` = {id: rank key, higher is better}, `vals_pos` = {id: pos}. Returns {variant: plan}."""
    ids = list(real["xi"]) + list(real["bench"])
    vals = {i: {"pos": vals_pos[i], "key": keys[i]} for i in ids}
    xi, bench = ai_team.pick_xi(ids, vals, "key")
    best = lambda group: sorted(group, key=lambda i: -keys[i])
    cap_rule = best(xi)
    cap_real_xi = best(real["xi"])
    plans = {}
    plans["both"] = {**real, "xi": xi, "bench": bench, "captain": cap_rule[0], "vice": cap_rule[1]}
    keep = real["captain"] in xi
    plans["bench"] = {**real, "xi": xi, "bench": bench, "captain": real["captain"] if keep else cap_rule[0],
                      "vice": real["vice"] if keep and real["vice"] in xi and real["vice"] != real["captain"] else next(i for i in cap_rule if i != (real["captain"] if keep else cap_rule[0]))}
    plans["captain"] = {**real, "captain": cap_real_xi[0], "vice": cap_real_xi[1]}
    return plans


def score_week(real, keys, vals_pos, live):
    """{variant: points or None} (None where the variant does not apply: Bench Boost weeks have no bench choice)."""
    plans = rule_plans(real, keys, vals_pos)
    out = {}
    for v in VARIANTS:
        if real.get("chip") == "bboost" and v in ("bench",):
            out[v] = None
            continue
        out[v] = ai_team.score_plan(plans[v], live, True)["points"]
    if real.get("chip") == "bboost":
        out["both"] = out["captain"]                  # every player scores: only the armband can differ
    return out, plans


def moves(real, plan, names, shown):
    """Pairs (dropped from the XI, brought into it) between the real XI and the rule XI, with the rule's value for each."""
    out_ids = [i for i in real["xi"] if i not in plan["xi"]]
    in_ids = [i for i in plan["xi"] if i not in real["xi"]]
    return [{"out": names[o], "out_v": shown[o], "in": names[i], "in_v": shown[i]} for o, i in zip(out_ids, in_ids)]


def totals(weeks):
    """Season summary per variant over the weeks where it applies."""
    t = {"weeks": len(weeks), "min_weeks": MIN_WEEKS, "enough": len(weeks) >= MIN_WEEKS}
    for v in VARIANTS:
        ws = [w for w in weeks if w.get(v) is not None]
        d = [w[v] - w["you"] for w in ws]
        t[v] = {"n": len(ws), "you": sum(w["you"] for w in ws), "rule": sum(w[v] for w in ws), "diff": sum(d),
                "better": sum(1 for x in d if x > 0), "worse": sum(1 for x in d if x < 0), "same": sum(1 for x in d if x == 0),
                "avg": round(statistics.mean(d), 2) if d else 0.0, "sd": round(statistics.pstdev(d), 2) if len(d) > 1 else 0.0,
                "se": round(statistics.pstdev(d) / len(d) ** 0.5, 2) if len(d) > 1 else 0.0}
    return t


def build(boot, team_id, existing=None, fetch=None):
    """data["rule_tests"] = {"v", "form": {"weeks": [...], "totals"}, "fixtures": {...}, "skipped": [{"gw", "why"}]}.
    Finished weeks already stored (same version) are carried forward; only new ones fetch anything."""
    fetch = fetch or get
    prev = existing if isinstance(existing, dict) and existing.get("v") == RULE_TESTS_VERSION else {}
    carried = {k: {w["gw"]: w for w in (prev.get(k) or {}).get("weeks", [])} for k in ("form", "fixtures")}
    skipped_prev = {s["gw"]: s for s in prev.get("skipped", [])}
    els = {e["id"]: e for e in boot["elements"]}
    teams = {t["id"]: t for t in boot["teams"]}
    events = {e["id"]: e for e in boot["events"]}
    final = sorted(e["id"] for e in boot["events"] if e.get("finished") and e.get("data_checked"))
    todo = [g for g in final if not (g in carried["form"] and g in carried["fixtures"]) and g not in skipped_prev]
    out_w = {"form": dict(carried["form"]), "fixtures": dict(carried["fixtures"])}
    skipped = {g: s for g, s in skipped_prev.items() if g in final}
    histories = {}

    def history(eid):
        try:
            return eid, fetch(f"https://fantasy.premierleague.com/api/element-summary/{eid}/").get("history", [])
        except Exception:
            return eid, None

    weeks = {}
    for g in todo:
        try:
            pk = fetch(f"https://fantasy.premierleague.com/api/entry/{team_id}/event/{g}/picks/")
            live_raw = fetch(f"https://fantasy.premierleague.com/api/event/{g}/live/")
        except Exception as e:
            skipped[g] = {"gw": g, "why": f"picks or live data unavailable ({type(e).__name__})"}
            continue
        picks = sorted(pk.get("picks") or [], key=lambda p: p["position"])
        if len(picks) != 15:
            skipped[g] = {"gw": g, "why": "no 15-player squad"}
            continue
        cap = next((p["element"] for p in picks if p.get("is_captain")), None)
        vice = next((p["element"] for p in picks if p.get("is_vice_captain")), None)
        eh = pk.get("entry_history") or {}
        real = {"squad": [{"id": p["element"], "pos": POS[els[p["element"]]["element_type"]], "name": els[p["element"]]["web_name"]} for p in picks],
                "xi": [p["element"] for p in picks[:11]], "bench": [p["element"] for p in picks[11:]], "captain": cap, "vice": vice,
                "chip": CHIPS.get(pk.get("active_chip")), "hit_cost": int(eh.get("event_transfers_cost") or 0)}
        live = {e["id"]: {"minutes": int((e.get("stats") or {}).get("minutes") or 0), "points": int((e.get("stats") or {}).get("total_points") or 0)} for e in live_raw.get("elements", [])}
        weeks[g] = (real, live, int(eh.get("points") or 0))
    need = {i for real, _, _ in weeks.values() for i in real["xi"] + real["bench"]}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for eid, h in ex.map(history, sorted(need - set(histories))):
            histories[eid] = h
    for g, (real, live, actual) in sorted(weeks.items()):
        ids = real["xi"] + real["bench"]
        if any(histories.get(i) is None for i in ids):
            skipped[g] = {"gw": g, "why": "a player's history could not be loaded"}
            continue
        engine = ai_team.score_plan(real, live, True)
        net = actual - real["hit_cost"]
        if engine["points"] != net and engine["gross"] != actual:
            skipped[g] = {"gw": g, "why": f"engine {engine['points']} does not reproduce FPL's {net}"}
            continue
        you = net
        deadline = events[g]["deadline_time"]
        names = {p["id"]: p["name"] for p in real["squad"]}
        pos = {p["id"]: p["pos"] for p in real["squad"]}
        fx = fixture_scan(g, teams)
        formv, seasonv = {}, {}
        for i in ids:
            formv[i], seasonv[i] = form_before(histories[i], deadline)
        easev = {i: ease(fx.get(els[i]["team"], [])) for i in ids}
        rules = {"form": ({i: formv[i] + 1e-6 * seasonv[i] for i in ids}, formv),
                 "fixtures": ({i: easev[i] + 1e-3 * formv[i] for i in ids}, easev)}
        for name, (keys, shown) in rules.items():
            res, plans = score_week(real, keys, pos, live)
            rec = {"gw": g, "you": you, "chip": real["chip"], "hits": real["hit_cost"], **res,
                   "cap_you": names[real["captain"]], "cap_rule": names[plans["both"]["captain"]],
                   "moves": moves(real, plans["both"], names, {i: round(shown[i], 1) for i in ids}), "v": RULE_TESTS_VERSION}
            out_w[name][g] = rec
    result = {"v": RULE_TESTS_VERSION, "skipped": [skipped[g] for g in sorted(skipped)]}
    for name in ("form", "fixtures"):
        ws = [out_w[name][g] for g in sorted(out_w[name]) if g in final]
        result[name] = {"weeks": ws, "totals": totals(ws)}
    return result
