"""Hindsight tests of two simple rules on the manager's REAL squads: the Decision log's "Form" and "Fixtures" sections.

For every finished gameweek: take the 15 players the manager actually held, rank them on a rule, and score what the week would have been
had the best 11 on that rule started (the worst four on the bench, in order) and the best player on that rule worn the armband.
  Form      = FPL's own form, rebuilt from each player's match history: the average points over EVERY match his club played in the 30 days
              before the gameweek's deadline (a 0-minute match counts as 0: checked against the form FPL logged in player_log.json it is exact
              for 189 of 189 squad players, while counting only matches he played is not). Ties go to season points before the deadline,
              then to the real lineup (so a tie never changes your team).
  Fixtures  = total ease of the gameweek's fixtures, sum of (6 - difficulty); a double counts twice, a blank counts nothing. Ties go to form.
Three variants per rule so it is clear what drives the result: both (XI + captain), bench only (the real captain stays where he can), captain only.
Everything is scored with ai_team.score_plan (FPL auto-subs, captain -> vice, Triple Captain, Bench Boost, hits) on the week's real chip and hit
cost; a week counts only when re-scoring the REAL plan with the same engine reproduces FPL's own gameweek points (entry_history.points, which
is gross of hits, so you = points - transfer cost). Bench Boost weeks have no bench choice: bench variant None, both = captain only.
Fixtures of a gameweek are the matches in each player's own history for that round (so a club change or a rescheduled match cannot mislead);
difficulty ratings are today's (FPL may have revised them during the season). This is a hindsight check on your own squads, not advice."""
from __future__ import annotations
import re
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import ai_team
import fpl_common
from fplbase import get

RULE_TESTS_VERSION = 2      # v2: the real XI is the one that was picked, before auto-subs
FORM_DAYS = 30
MIN_WEEKS = 8                      # before the page says anything about who is ahead (same bar as the Decision log)
POS = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
VARIANTS = ("both", "bench", "captain")
RULES = ("form", "fixtures")
CHIPS = {"bboost": "bboost", "3xc": "3xc", "freehit": "freehit", "wildcard": "wildcard"}
API = "https://fantasy.premierleague.com/api"


# FPL answers 400 / 403 when it is refusing or rebuilding, not because the squad does not exist: only a 404 says that. Skips stored as
# permanent before this was fixed carry the code in their reason, so they are recognised and tried again.
_REFUSED = re.compile(r"HTTP (?:400|403)\b")


def _final_skip(s):
    return not s.get("retry") and not _REFUSED.search(str(s.get("why") or ""))


def _when(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)


def form_before(history, deadline, days=FORM_DAYS):
    """(form, season points before the deadline). Form = mean points over every match with a kickoff in [deadline - days, deadline);
    a match at the deadline itself is not known yet and is left out, a match exactly `days` before is in. No match in the window = 0."""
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
        pts = int(h.get("total_points") or 0)
        season += pts
        if k >= start:
            window.append(pts)
    return (sum(window) / len(window) if window else 0.0), season


def ease(fixtures):
    """Sum of (6 - difficulty) over the gameweek's fixtures: a double counts twice, a blank (no fixtures) counts nothing."""
    return float(sum(6 - (f.get("fdr") or 3) for f in fixtures or []))


def round_fixtures(history, gw, fixtures_by_id):
    """The fixtures a player's club played in round `gw`, as [{"fdr"}] from his own match history (home side's or away side's difficulty)."""
    out = []
    for h in history or []:
        if h.get("round") != gw:
            continue
        f = fixtures_by_id.get(h.get("fixture")) or {}
        out.append({"fdr": f.get("team_h_difficulty") if h.get("was_home") else f.get("team_a_difficulty")})
    return out


def rule_plans(real, keys, vals_pos):
    """The three variant plans for a real plan. `keys` = {id: rank key, higher is better}, `vals_pos` = {id: pos}. Returns {variant: plan}.
    Ties go to the real lineup (earlier squad slot), so a rule that cannot tell two players apart changes nothing. In a Bench Boost week
    every player scores, so the armband goes to the best of all 15."""
    ids = list(real["xi"]) + list(real["bench"])
    keyed = {i: keys[i] - 1e-9 * n for n, i in enumerate(ids)}
    vals = {i: {"pos": vals_pos[i], "key": keyed[i]} for i in ids}
    xi, bench = ai_team.pick_xi(ids, vals, "key")
    # an armband tie goes to the real captain, then the real vice, so a rule with no opinion leaves the armband alone
    arm = {i: keyed[i] + (1e-7 if i == real["captain"] else 5e-8 if i == real["vice"] else 0) for i in ids}
    best = lambda group: sorted(group, key=lambda i: -arm[i])
    bb = real.get("chip") == "bboost"
    cap_rule = best(ids if bb else xi)
    cap_real_xi = best(ids if bb else real["xi"])
    plans = {"both": {**real, "xi": xi, "bench": bench, "captain": cap_rule[0], "vice": cap_rule[1]}}
    keep = real["captain"] in xi
    cap = real["captain"] if keep else cap_rule[0]
    vice = real["vice"] if keep and real["vice"] in xi and real["vice"] != cap else next(i for i in cap_rule if i != cap)
    plans["bench"] = {**real, "xi": xi, "bench": bench, "captain": cap, "vice": vice}
    plans["captain"] = {**real, "captain": cap_real_xi[0], "vice": cap_real_xi[1]}
    return plans


def scoring_plan(plan):
    """The plan as ai_team.score_plan should see it. Bench Boost: all 15 count and the armband can sit on any of them (score_plan only
    doubles XI players), so the whole squad is the XI and there is no bench."""
    if plan.get("chip") == "bboost":
        return {**plan, "xi": list(plan["xi"]) + list(plan["bench"]), "bench": []}
    return plan


def score_week(real, keys, vals_pos, live):
    """({variant: points or None}, plans). None where the variant does not apply: Bench Boost weeks have no bench choice."""
    plans = rule_plans(real, keys, vals_pos)
    bb = real.get("chip") == "bboost"
    out = {}
    for v in VARIANTS:
        out[v] = None if (bb and v == "bench") else ai_team.score_plan(scoring_plan(plans[v]), live, True)["points"]
    if bb:
        out["both"] = out["captain"]                  # every player scores: only the armband can differ
    return out, plans


def moves(real, plan, names, shown):
    """Pairs (dropped from the XI, brought into it) between the real XI and the rule XI, matched by position first, with the rule's value for each."""
    out_ids = [i for i in real["xi"] if i not in plan["xi"]]
    in_ids = [i for i in plan["xi"] if i not in real["xi"]]
    pos = {p["id"]: p["pos"] for p in real["squad"]}
    pairs = []
    for o in out_ids:
        match = next((i for i in in_ids if pos[i] == pos[o]), None) or (in_ids[0] if in_ids else None)
        if match is None:
            break
        in_ids.remove(match)
        pairs.append((o, match))
    return [{"out": names[o], "out_v": shown[o], "in": names[i], "in_v": shown[i]} for o, i in pairs]


def totals(weeks):
    """Season summary per variant over the weeks where it applies (sd / se use the sample standard deviation)."""
    t = {"weeks": len(weeks), "min_weeks": MIN_WEEKS, "enough": len(weeks) >= MIN_WEEKS}
    for v in VARIANTS:
        ws = [w for w in weeks if w.get(v) is not None]
        d = [w[v] - w["you"] for w in ws]
        sd = statistics.stdev(d) if len(d) > 1 else 0.0
        t[v] = {"n": len(ws), "you": sum(w["you"] for w in ws), "rule": sum(w[v] for w in ws), "diff": sum(d),
                "better": sum(1 for x in d if x > 0), "worse": sum(1 for x in d if x < 0), "same": sum(1 for x in d if x == 0),
                "avg": round(statistics.mean(d), 2) if d else 0.0, "sd": round(sd, 2), "se": round(sd / len(d) ** 0.5, 2) if len(d) > 1 else 0.0}
    return t


def _live_of(live_raw):
    return {e["id"]: {"minutes": int((e.get("stats") or {}).get("minutes") or 0), "points": int((e.get("stats") or {}).get("total_points") or 0)}
            for e in live_raw.get("elements", [])}


def build(boot, team_id, existing=None, fetch=None):
    """data["rule_tests"] = {"v", "form": {"weeks": [...], "totals"}, "fixtures": {...}, "skipped": [{"gw", "why"}]}.
    Finished weeks already stored (same version) are carried forward and fetch nothing. A skipped week is carried too, unless it was
    skipped because FPL could not be reached (`retry`), which is tried again. Nothing is skipped silently."""
    fetch = fetch or get
    prev = existing if isinstance(existing, dict) and existing.get("v") == RULE_TESTS_VERSION else {}
    carried = {k: {w["gw"]: w for w in (prev.get(k) or {}).get("weeks", [])} for k in RULES}
    final = sorted(e["id"] for e in boot["events"] if e.get("finished") and e.get("data_checked"))
    skipped = {s["gw"]: s for s in prev.get("skipped", []) if s["gw"] in final and _final_skip(s)}
    todo = [g for g in final if not all(g in carried[k] for k in RULES) and g not in skipped]
    out_w = {k: {g: w for g, w in carried[k].items() if g in final and g not in skipped} for k in RULES}
    if todo:
        _compute(boot, team_id, todo, fetch, out_w, skipped)
    result = {"v": RULE_TESTS_VERSION, "skipped": [skipped[g] for g in sorted(skipped) if g in final]}
    for k in RULES:
        ws = [out_w[k][g] for g in sorted(out_w[k]) if g in final and g not in skipped]
        result[k] = {"weeks": ws, "totals": totals(ws)}
    return result


def _compute(boot, team_id, todo, fetch, out_w, skipped):
    els = {e["id"]: e for e in boot["elements"]}
    events = {e["id"]: e for e in boot["events"]}

    def skip(g, why, retry=False):
        skipped[g] = {"gw": g, "why": why, **({"retry": True} if retry else {})}
        for k in RULES:
            out_w[k].pop(g, None)

    def load_week(g):
        try:
            pk = fetch(f"{API}/entry/{team_id}/event/{g}/picks/")
            live = _live_of(fetch(f"{API}/event/{g}/live/"))
        except Exception as e:
            code = getattr(e, "code", None)
            if code in (400, 403):
                return g, None, f"FPL refused the request (HTTP {code})", True
            if code == 404:
                return g, None, f"FPL has no squad for this gameweek (HTTP {code})", False
            return g, None, f"picks or live data unavailable ({type(e).__name__})", True
        picks = fpl_common.as_picked(pk)
        if len(picks) != 15:
            return g, None, f"the squad has {len(picks)} players, not 15", False
        eh = pk.get("entry_history") or {}
        try:
            real = {"squad": [{"id": p["element"], "pos": POS[els[p["element"]]["element_type"]], "name": els[p["element"]]["web_name"]} for p in picks],
                    "xi": [p["element"] for p in picks[:11]], "bench": [p["element"] for p in picks[11:]],
                    "captain": next(p["element"] for p in picks if p.get("is_captain")), "vice": next(p["element"] for p in picks if p.get("is_vice_captain")),
                    "chip": CHIPS.get(pk.get("active_chip")), "hit_cost": int(eh.get("event_transfers_cost") or 0)}
        except (KeyError, StopIteration):
            return g, None, "a pick is not in FPL's player list or has no captain / vice", False
        return g, (real, live, int(eh.get("points") or 0)), None, False

    with ThreadPoolExecutor(max_workers=6) as ex:
        loaded = list(ex.map(load_week, todo))
    weeks = {}
    for g, got, why, retry in loaded:
        if got is None:
            skip(g, why, retry)
        else:
            weeks[g] = got
    if not weeks:
        return
    need = sorted({i for real, _, _ in weeks.values() for i in real["xi"] + real["bench"]})

    def history(eid):
        try:
            return eid, fetch(f"{API}/element-summary/{eid}/").get("history", [])
        except Exception:
            return eid, None

    with ThreadPoolExecutor(max_workers=6) as ex:
        histories = dict(ex.map(history, need))
    try:
        fixtures_by_id = {f["id"]: f for f in fetch(f"{API}/fixtures/")}
    except Exception:
        fixtures_by_id = None
    for g, (real, live, actual) in sorted(weeks.items()):
        ids = real["xi"] + real["bench"]
        if fixtures_by_id is None or any(histories.get(i) is None for i in ids):
            skip(g, "a player's history or the fixture list could not be loaded", True)
            continue
        engine = ai_team.score_plan(scoring_plan(real), live, True)
        if engine["gross"] != actual:
            skip(g, f"the scoring engine gives {engine['gross']} for the real squad but FPL says {actual}")
            continue
        you = actual - real["hit_cost"]
        deadline = events[g]["deadline_time"]
        names = {p["id"]: p["name"] for p in real["squad"]}
        pos = {p["id"]: p["pos"] for p in real["squad"]}
        formv, seasonv = {}, {}
        for i in ids:
            formv[i], seasonv[i] = form_before(histories[i], deadline)
        easev = {i: ease(round_fixtures(histories[i], g, fixtures_by_id)) for i in ids}
        rules = {"form": ({i: formv[i] + 1e-7 * seasonv[i] for i in ids}, formv),
                 "fixtures": ({i: easev[i] + 1e-2 * formv[i] + 1e-7 * seasonv[i] for i in ids}, easev)}
        for name, (keys, shown) in rules.items():
            res, plans = score_week(real, keys, pos, live)
            out_w[name][g] = {"gw": g, "you": you, "chip": real["chip"], "hits": real["hit_cost"], **res,
                              "cap_you": names[real["captain"]], "cap_rule": names[plans["both"]["captain"]],
                              "moves": moves(real, plans["both"], names, {i: round(shown[i], 1) for i in ids}), "v": RULE_TESTS_VERSION}
