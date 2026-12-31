"""Running the AI team and daily check inside a refresh (inputs for the model, the clone of your team, the update)."""
from __future__ import annotations
from datetime import datetime, timezone
from fplbase import *
from fplbase import _warn
from chips import free_transfers_for_next
from signals import _rotation_flagged_players

def build_daily_check(prev, boot, squad_ids, ai_plan, rotation, now):
    """Program-wide daily check: compares today's state of everyone you own and everyone in the AI
    team's plan with the previous run, and lists what changed - new injuries / doubts, news updates,
    price moves and new rotation risks. The snapshot is kept so the next run can diff against it."""
    els = {e["id"]: e for e in boot["elements"]}
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    rot_by_name = {r["name"]: r.get("reason") for r in ((rotation or {}).get("rows") or [])}
    watch = {}
    for i in squad_ids or []:
        watch.setdefault(i, set()).add("your squad")
    for p in (ai_plan or {}).get("squad", []):
        watch.setdefault(p["id"], set()).add("AI team")
    snap = {}
    for i, who in watch.items():
        el = els.get(i)
        if not el:
            continue
        av = player_availability(el)
        snap[str(i)] = {"name": el["web_name"], "club": teams[el["team"]], "kind": av["kind"], "label": av["label"],
                        "news": av["news"], "cost": el["now_cost"] / 10, "rot": rot_by_name.get(el["web_name"]),
                        "who": sorted(who)}
    old = (prev or {}).get("snapshot") or {}
    at = now.isoformat()
    changes = []
    for k, n in snap.items():
        o = old.get(k)
        if not o:
            continue
        who = " & ".join(n["who"])
        tag = f"{n['name']} ({n['club']})"
        if (o["label"] or None) != (n["label"] or None):
            changes.append({"at": at, "who": who, "kind": "availability",
                            "text": f"{tag}: {o['label'] or 'fit'} → {n['label'] or 'fit'}" + (f" — {n['news']}" if n["news"] else "")})
        elif n["news"] and n["news"] != o["news"]:
            changes.append({"at": at, "who": who, "kind": "news", "text": f"{tag}: {n['news']}"})
        if n["cost"] != o["cost"]:
            changes.append({"at": at, "who": who, "kind": "price", "text": f"{tag}: £{o['cost']:.1f} → £{n['cost']:.1f}"})
        if n["rot"] != o.get("rot") and n["rot"]:
            changes.append({"at": at, "who": who, "kind": "rotation", "text": f"{tag}: new {n['rot']} risk on the Rotation tab"})
    history = ((prev or {}).get("history") or []) + changes
    return {"checked_at": at, "previous_check": (prev or {}).get("checked_at"), "watching": len(snap),
            "changes": changes, "history": history[-80:], "snapshot": snap}

def _clone_user_team(boot, team_id, ds, hist, chips_used, team):
    """Snapshot of the user's team right now for the AI team: the locked gameweek's 15 players at the
    prices actually paid (latest transfer in, ignoring Free Hit weeks; otherwise the start price), the
    bank, the free transfers banked for the next gameweek, and the chips already used."""
    import ai_team
    gw = ds.get("locked_gw")
    if not gw:
        return None
    els = {e["id"]: e for e in boot["elements"]}
    fh = {c["event"] for c in (hist or {}).get("chips", []) if c.get("name") == "freehit"}
    # A Free Hit squad reverts after its week, so the squad you carry on with is the last non-Free-Hit one
    # (same walk-back as refresh.build_plan). `gw` becomes that week, the clone's source gameweek.
    ids = []
    for g in range(gw, max(gw - 6, 0), -1):     # a few weeks is plenty (Free Hit weeks are never consecutive)
        if g in fh:
            continue
        try:
            pk = get(f"https://fantasy.premierleague.com/api/entry/{team_id}/event/{g}/picks/")
        except FETCH_ERRORS as e:
            if g == gw:
                raise
            _warn(f"ai_team clone: could not load GW{g} picks: {e}")
            continue
        if pk.get("active_chip") == "freehit":
            continue
        ids = [p["element"] for p in pk.get("picks", [])]
        if len(ids) == 15:
            gw = g
            break
        ids = []
    if len(ids) != 15:
        return None
    paid = {}
    for t in sorted(get(f"https://fantasy.premierleague.com/api/entry/{team_id}/transfers/"), key=lambda t: (t.get("event") or 0, t.get("time") or "")):
        if t.get("event") not in fh:
            paid[t["element_in"]] = (t.get("element_in_cost") or 0) / 10
    buys = {i: paid.get(i) or (els[i]["now_cost"] - (els[i].get("cost_change_start") or 0)) / 10 for i in ids}
    sell = round(sum(ai_team.sell_price(buys[i], els[i]["now_cost"] / 10) for i in ids), 1)
    live_value = (team or {}).get("live_value")
    if live_value is not None and abs(sell - float(live_value)) > 0.05:
        _warn(f"ai_team clone: sell value {sell} differs from the dashboard's live value {live_value}")
    return {"gw": gw, "squad": ids, "buys": buys, "sell_value": sell, "bank": float(team.get("bank") or 0.0),
            "ft": free_transfers_for_next(hist or {}), "chips_used": dict(chips_used)}

def model_inputs(boot, team_recovery=None):
    """The extra signals the expected-points model uses: Understat chance volume per player and the daily
    risk checks (recent minutes, club rest, reported rotation). Shared by the AI team and the Plan tab so
    both rank players on the same numbers. Every part fails soft."""
    uwins = {}
    try:
        import understat
        wins, _status = understat.model_windows(2026)        # live, else the last good cache with stale windows faded out (understat.py)
        matched, _ = understat.match_to_fpl(wins, boot)
        if _status.get("stale"):
            _warn(f"model_inputs: {_status['note']}")
        uwins = matched
    except Exception as e:
        _warn(f"model_inputs: Understat unavailable, continuing without it: {e}")
    def live(gw):
        return {el["id"]: {"minutes": int(el["stats"].get("minutes") or 0), "points": int(el["stats"].get("total_points") or 0),
                           "xgi": float(el["stats"].get("expected_goal_involvements") or 0), "ga": int(el["stats"].get("goals_scored") or 0) + int(el["stats"].get("assists") or 0),
                           "starts": int(el["stats"].get("starts") or 0)}
                for el in get(f"https://fantasy.premierleague.com/api/event/{gw}/live/").get("elements", [])}
    risk = {"recent_minutes": {}, "recent_stats": {}, "team_matches": {}, "club_rest": {}, "rot_names": {}}
    try:
        allfx = get("https://fantasy.premierleague.com/api/fixtures/")
        def done(f):
            return bool(f.get("finished") or f.get("finished_provisional"))
        def clubs_over(gw):      # clubs whose every match in `gw` is over (FPL marks the whole gameweek finished only after its checks)
            fx = [f for f in allfx if f.get("event") == gw]
            return {t for f in fx for t in (f["team_h"], f["team_a"]) if all(done(x) for x in fx if t in (x["team_h"], x["team_a"]))}
        for f in allfx:       # matches each club has played so far (the start model's denominator)
            if done(f):
                for t in (f["team_h"], f["team_a"]):
                    risk["team_matches"][t] = risk["team_matches"].get(t, 0) + 1
        started = sorted(e["id"] for e in boot["events"] if e.get("finished") or any(f.get("event") == e["id"] and done(f) for f in allfx))[-3:]
        team_of = {e["id"]: e["team"] for e in boot["elements"]}
        for g in started:
            lv = live(g)
            over_ = clubs_over(g)
            played = {team_of[eid] for eid, st in lv.items() if st["minutes"] and eid in team_of} & over_
            for eid, st in lv.items():
                if team_of.get(eid) in played:      # a club's blank gameweek is not a rest; a club whose match is not over yet is skipped
                    risk["recent_minutes"].setdefault(eid, []).append(min(90, st["minutes"]))
                    risk["recent_stats"].setdefault(eid, []).append({"gw": g, "min": st["minutes"], "pts": st["points"], "xgi": st["xgi"], "ga": st["ga"], "starts": st["starts"]})
    except Exception as e:
        _warn(f"model_inputs: recent minutes unavailable: {e}")
    try:
        short_to_id = {t["short_name"]: t["id"] for t in boot["teams"]}
        for club, rec in (team_recovery or {}).items():
            fol = rec.get("following_match") or {}
            risk["club_rest"][short_to_id[club]] = {"rest_days": rec.get("rest_days"), "turnaround": fol.get("days_after")}
    except Exception as e:
        _warn(f"model_inputs: club rest unavailable: {e}")
    try:
        risk["rot_names"] = _rotation_flagged_players(ROOT)
    except Exception as e:
        _warn(f"model_inputs: reported rotation unavailable: {e}")
    return uwins, risk, live

def _model_ref():
    """Short git sha of the code that produced this run, so a changed AI plan can say which model update caused it."""
    import os, subprocess
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha[:7]
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5, cwd=str(ROOT)).stdout.strip() or None
    except Exception:
        return None


def run_ai_team(data, boot, team_id, ds, chips_used, gws, teams_by_id, team_recovery=None, hist=None, inputs=None, signals=None):
    """Advance the AI team (ai_team.py) one refresh. It gets the same money (your squad's sell
    value + bank) and the same chip availability as you, and Understat chance volume as an extra
    signal when reachable. A failure raises: refresh.py runs this through
    section("ai_team", ...), which keeps the previous state and records it in _health so check_data fails the run."""
    import ai_team
    uwins, risk, live = inputs or model_inputs(boot, team_recovery)
    team = data.get("team") or {}
    clone = None
    if (data.get("ai_team") or {}).get("version") != ai_team.VERSION:      # only needed once, to make the copy
        clone = _clone_user_team(boot, team_id, ds, hist, chips_used, team)
    scan_cache = {}
    def fix_scan(gw):
        if gw not in scan_cache:
            scan_cache[gw] = fixture_scan(gw, teams_by_id)
        return scan_cache[gw]
    ctx = {"now": datetime.now(timezone.utc), "boot": boot, "deadline_state": ds, "fix_scan": fix_scan, "live": live, "risk": risk,
           "clone": clone, "user_points": {g["gw"]: g["points"] - (g.get("hits") or 0) for g in gws}, "uwins": uwins, "signals": signals, "model_ref": _model_ref(), "elite": data.get("elite"),
           "user_picks": lambda g: get(f"https://fantasy.premierleague.com/api/entry/{team_id}/event/{g}/picks/")}
    return ai_team.update(data.get("ai_team"), ctx)


def run_planner(boot, team_id, ds, hist, chips_used, team, teams_by_id, inputs, signals=None):
    """Multi-gameweek transfer plan for your locked squad (planner.py), on the same model inputs as the AI team."""
    import planner
    clone = _clone_user_team(boot, team_id, ds, hist, chips_used, team)
    uwins, risk, _live = inputs
    cache = {}
    def fix_scan(gw):
        if gw not in cache:
            cache[gw] = fixture_scan(gw, teams_by_id)
        return cache[gw]
    return planner.build_planner(boot, clone, ds, fix_scan, uwins, risk, signals=signals)


def fresh_player(el):
    """The FPL facts `fpl_common.sane_tags` checks a news tag against, from today's bootstrap element."""
    el = el or {}
    try:
        owned = float(el.get("selected_by_percent") or 0)
    except (TypeError, ValueError):
        owned = 0.0
    return {"owned": owned, "status": el.get("status") or "a", "chance": el.get("chance_of_playing_next_round"),
            "net_transfers": int(el.get("transfers_in_event") or 0) - int(el.get("transfers_out_event") or 0)}


def build_news_players(boot, ds, teams_by_id, inputs, news, they_share=(), mine=()):
    """The numbers to put beside each News theme's player: ownership, price, FPL status, the model's expected
    points and next fixture, plus whether you own him and whether 1st and 2nd both own him."""
    import ai_team
    from signals import _rotation_flagged_players  # noqa: F401  (kept for symmetry with model inputs)
    nxt = ds.get("next_gw")
    if not nxt:
        return {}
    uwins, risk, _live = inputs
    events = {e["id"]: e for e in boot["events"]}
    finished = sum(1 for e in boot["events"] if e.get("finished"))
    locked = ds.get("locked_gw")
    played = max(1, finished + (1 if locked and not events.get(locked, {}).get("finished") else 0))
    vals = ai_team.player_values(boot, fixture_scan(nxt, teams_by_id), {}, played, uwins, risk)
    by_key = {(e["web_name"], teams_by_id[e["team"]]["short_name"]): e["id"] for e in boot["elements"]}
    el_by_id = {e["id"]: e for e in boot["elements"]}
    out = {}
    for it in (news.get("agreed") or []) + (news.get("split") or []):
        eid = it.get("id") or by_key.get((it.get("player"), it.get("club")))
        v = vals.get(eid)
        if not v:
            continue
        out[str(eid)] = {"name": v["name"], "club": v["club"], "pos": v["pos"], "cost": v["cost"], "owned": v["owned"], "xp": v["xp"],
                         "fixture": v["fixture"], "status": v["status"], "chance": int(v["avail"] * 100), "news": v["news"],
                         "yours": eid in mine, "top2": v["name"] in set(they_share),
                         "tags": sorted(fpl_common.sane_tags(it.get("tags") or [], fresh_player(el_by_id.get(eid))))}
    return out


# --- everything the program knows, folded into transfer decisions ---------------------------------------------
# The expected-points model (xG/xA, minutes, fixtures, rotation, congestion, availability, DEFCON, Understat) already
# does the heavy lifting. These are the signals it does not contain. Each is a small, capped bonus in expected points,
# applied to the player being bought and (with the sign reversed) to the one being sold. They are judgement priors, not
# fitted values: every one is listed as a reason beside the move so you can see what tipped it.
ADJ_CAP = 1.2
NEWS_W = {"buy": 0.35, "captain": 0.30, "keep": 0.10, "monitor": 0.0, "mixed": 0.0, "sell": -0.35, "avoid": -0.35, "doubt": -0.25}
RULE_VERDICT = {"Leaning buy": "buy", "Captain candidate": "captain", "Leaning sell / avoid": "sell", "Leaning keep / hold": "keep",
                "Fitness or rotation doubts": "doubt"}


SETPIECE_SIGNAL = 0.0     # was 0.25 (penalties) / 0.1 (free kicks, corners): set-piece duty is now counted once, in the xP model (ai_team.set_piece_boosts); the reasons still show

def _ai_team():
    import ai_team
    return ai_team


def build_transfer_signals(boot, news=None, elite=None, league=None, set_pieces=None):
    """{player id: {"adj": total, "adj_ai": total without the rivals component, "reasons": [...], "parts": {...}}}.
    news: news.js themes (with ids); elite: data["elite"]; league: {"counts": {id: n}, "n": members, "mode": defend|chase|climb};
    set_pieces: data["set_pieces"]."""
    sig = {}
    def put(eid, part, pts, reason):
        """One figure and one reason per part: a second signal of the same kind (a player in two news themes) only replaces a weaker one, so the
        reasons shown are the ones that were counted."""
        s = sig.setdefault(int(eid), {"parts": {}, "why": {}})
        if part in s["parts"] and abs(pts) <= abs(s["parts"][part]):
            return
        s["parts"][part] = round(pts, 2)
        s["why"][part] = reason
    # 1. what the articles recommend (Claude's read when present, else the rule-based verdict)
    for it in (news or {}).get("agreed", []) + (news or {}).get("split", []):
        if it.get("id") is None:
            continue
        llm = it.get("llm") or {}
        verdict = llm.get("verdict") or RULE_VERDICT.get(str(it.get("verdict", "")).split(" (")[0], ("mixed" if str(it.get("verdict", "")).startswith("Mixed") else None))
        if verdict == "no_view":
            verdict = None
        w = NEWS_W.get(verdict)
        if not w:
            continue
        # sites that back the verdict, not sites that merely mention him; one site alone is shown on the page but moves nothing
        sites = len(it.get("sources") or []) if llm else len(it.get("agree_sites", it.get("sources") or []))
        if not llm and sites < 2:
            continue
        conf = {"high": 1.0, "medium": 0.8, "low": 0.5}.get(llm.get("confidence"), 0.7)
        scale = (1.0 if sites >= 3 else 0.6) * conf
        label = ("Claude: " if llm else "") + verdict
        put(it["id"], "news", w * scale, f"News ({sites} sites): {label}")
    # 2. what the best managers hold
    if (elite or {}).get("n"):
        for eid, c in (elite.get("own") or {}).items():
            pct = 100 * c / elite["n"]
            if pct >= 10:
                put(eid, "elite", _ai_team().elite_weight() * min(1.0, pct / 50), f"Top-{elite['n']} own {round(pct)}%")
    # 3. price: buy before a rise, sell before a fall. FPL publishes its own progress towards a change and a likelihood bucket
    # (price_change_projections[0].likelihood: 4 = about to rise ... -4 = about to fall); transfer momentum is the fallback.
    total = boot.get("total_players") or 0
    for el in boot["elements"]:
        proj = (el.get("price_change_projections") or [None])[0]
        pct = el.get("price_change_percent")
        if proj is not None and pct not in (None, ""):
            lk = proj.get("likelihood") or 0
            if lk >= 3:
                put(el["id"], "price", 0.3, "Price likely to rise")
            elif lk == 2:
                put(el["id"], "price", 0.12, "Price may rise")
            elif lk <= -3:
                put(el["id"], "price", -0.3, "Price likely to fall")
            elif lk == -2:
                put(el["id"], "price", -0.12, "Price may fall")
            continue
        net = int(el.get("transfers_in_event") or 0) - int(el.get("transfers_out_event") or 0)
        owners = float(el.get("selected_by_percent") or 0) / 100 * total
        mom = net / owners * 100 if owners >= 1 else 0
        if abs(mom) >= 5 and abs(net) >= 5000:
            put(el["id"], "price", 0.3 if net > 0 else -0.3, f"Price {'rising' if net > 0 else 'falling'} ({net:+,} net transfers)")
    # 4. set-piece duties
    by_name = {}
    for el in boot["elements"]:
        by_name.setdefault((el["web_name"], el["team"]), el["id"])
    teams = {t["short_name"]: t["id"] for t in boot["teams"]}
    for row in (set_pieces or {}).get("rows", []):
        tid = teams.get(row["club"])
        for p in row.get("pens", []):
            eid = by_name.get((p["name"], tid))
            if eid:
                put(eid, "setpiece", SETPIECE_SIGNAL, "Takes penalties")
        for kind, lbl in (("fks", "free kicks"), ("corners", "corners")):
            for p in row.get(kind, []):
                eid = by_name.get((p["name"], tid))
                if eid and "setpiece" not in sig.get(eid, {}).get("parts", {}):
                    put(eid, "setpiece", SETPIECE_SIGNAL, f"Takes {lbl}")
    # 5. your rivals (you only): defend a lead with the template, chase with differentials
    if league and league.get("n"):
        n, mode = league["n"], league.get("mode")
        for el in boot["elements"]:
            c = (league.get("counts") or {}).get(el["id"], 0)
            share = c / n
            if mode == "defend":
                if share >= 0.4:
                    put(el["id"], "league", 0.3, f"{c}/{n} rivals own him (covers a lead)")
                elif share <= 0.1:
                    put(el["id"], "league", -0.2, "differential adds risk while you lead")
            else:
                if c <= 3 and share <= 0.25:
                    put(el["id"], "league", 0.4, f"only {c}/{n} rivals own him (differential)")
                elif share >= 0.5:
                    put(el["id"], "league", -0.1, f"{c}/{n} rivals own him (no gain on them)")
    for eid, s in sig.items():
        s["reasons"] = list(s.pop("why").values())
        total_adj = sum(s["parts"].values())
        s["adj"] = round(max(-ADJ_CAP, min(ADJ_CAP, total_adj)), 2)
        s["adj_ai"] = round(max(-ADJ_CAP, min(ADJ_CAP, total_adj - s["parts"].get("league", 0))), 2)
    return sig


START_FLOOR = 0.50      # Target drops a player whose chance of starting is below this
START_WARN = 0.75       # ...and tags one below this ("might not start")
def trend_of(el, stats, played):
    """Did he do well or badly in the last gameweek(s) he was available for? -> {"dir": "up"|"down"|"flat", "why": [...]}.
    Compares the latest gameweek with his own season norm (points per appearance, xGI per appearance, minutes) and FPL's form with his
    points per game, so a defender's 6 and a striker's 6 are each read against what is normal for him. Needs two points of evidence."""
    if not stats:
        return None
    last = stats[-1]
    apps = max(1, int(el.get("starts") or 0) + 0)
    ppg = (el.get("total_points") or 0) / max(1, played)
    avg_min = (el.get("minutes") or 0) / max(1, played)
    ppa = (el.get("total_points") or 0) / max(1, apps)
    xgi_pa = float(el.get("expected_goal_involvements") or 0) / max(1, apps)
    form = float(el.get("form") or 0)
    pts = 0.0
    why = []
    gw = f"GW{last['gw']}"
    if last["min"] <= 15 and avg_min >= 45:
        pts -= 2; why.append(f"{gw}: {last['min']} min (usually ~{round(avg_min)})")
    elif last["min"] >= 60 and avg_min >= 30 and last["min"] >= 1.2 * avg_min:
        pts += 0.5
    if last["min"] >= 30:
        if last["pts"] >= ppa + 3:
            pts += 1; why.append(f"{gw}: {last['pts']} pts (avg {ppa:.1f})")
        elif last["pts"] <= ppa - 3 and last["pts"] <= 2:
            pts -= 1; why.append(f"{gw}: {last['pts']} pts (avg {ppa:.1f})")
        if last["xgi"] >= xgi_pa + 0.3:
            pts += 1; why.append(f"{gw}: {last['xgi']:.2f} xGI (avg {xgi_pa:.2f})")
        elif last["xgi"] <= xgi_pa - 0.3 and last["min"] >= 60:
            pts -= 1; why.append(f"{gw}: {last['xgi']:.2f} xGI (avg {xgi_pa:.2f})")
    if len(stats) >= 2 and stats[-2]["min"] >= 30 and last["min"] >= 30:      # two decent games in a row in the same direction
        prev = stats[-2]
        if prev["pts"] >= ppa + 3 and last["pts"] >= ppa + 3:
            pts += 1; why.append("two big games in a row")
        elif prev["pts"] <= ppa - 3 and last["pts"] <= ppa - 3:
            pts -= 1; why.append("two poor games in a row")
    if ppg > 0.5 and form >= 1.25 * ppg:
        pts += 2 if form >= 1.6 * ppg else 1; why.append(f"form {form:.1f} vs {ppg:.1f} per game")
    elif ppg > 0.5 and form <= 0.75 * ppg:
        pts -= 2 if form <= 0.6 * ppg else 1; why.append(f"form {form:.1f} vs {ppg:.1f} per game")
    return {"dir": "up" if pts >= 2 else "down" if pts <= -2 else "flat", "why": why[:3]}


def player_start(el, v, risk, played):
    """Chance he starts next gameweek (start_model: his starts / minutes history, fitness doubt, reported rotation). One number for the
    rotation list, Target and the scorecards. `v` is his ai_team.player_values entry (for the reported-rotation factor)."""
    import start_model
    rot = 1.0
    for x in ((v or {}).get("adj_factors") or []):
        if x.get("label") == "rotation":
            rot *= x.get("factor", 1.0)
    rs = (risk or {}).get("recent_stats") or {}
    tm = ((risk or {}).get("team_matches") or {}).get(el["team"]) or played
    return start_model.start_prob(el, rs.get(el["id"]), tm, rot)


def enrich_with_model(data, boot, ds, teams_by_id, inputs, signals):
    """Put the expected-points model and the extra signals beside every scouting list (Target 1/3/6, transfer targets):
    each row gets `xp` (expected points over its horizon, or the next gameweek) and `sig` (the reasons behind its
    signal adjustment), so no list recommends a player the model and the other data disagree with unseen."""
    import ai_team
    uwins, risk, _live = inputs
    nxt = ds.get("next_gw")
    if not nxt:
        return
    events = {e["id"]: e for e in boot["events"]}
    gws = [g for g in range(nxt, nxt + 6) if g in events]
    finished = sum(1 for e in boot["events"] if e.get("finished"))
    locked = ds.get("locked_gw")
    played = max(1, finished + (1 if locked and not events.get(locked, {}).get("finished") else 0))
    fx_by_gw = [fixture_scan(g, teams_by_id) for g in gws]
    per_gw = [ai_team.player_values(boot, fx, {}, played, uwins, risk, ahead=k) for k, fx in enumerate(fx_by_gw)]
    by_key = {(e["web_name"], teams_by_id[e["team"]]["short_name"]): e["id"] for e in boot["elements"]}
    def xp_sum(eid, n):
        return round(sum((v.get(eid) or {}).get("xp", 0) for v in per_gw[:n]), 1)
    def annotate(row, n):
        eid = row.get("id") or by_key.get((row.get("name"), row.get("club")))
        if eid is None:
            return
        row["xp"] = xp_sum(eid, n)
        row["xp_n"] = min(n, len(per_gw))
        s = (signals or {}).get(eid)
        if s:
            row["sig"] = s["reasons"][:4]
            row["adj"] = s["adj"]
    els = {e["id"]: e for e in boot["elements"]}
    rec_min = (risk or {}).get("recent_minutes") or {}
    def starts_of(r):
        eid = r.get("id") or by_key.get((r.get("name"), r.get("club")))
        if eid not in els:
            return None
        return player_start(els[eid], (per_gw[0] if per_gw else {}).get(eid), risk, played)["p"]
    rec_stats = (risk or {}).get("recent_stats") or {}
    def gate(rows):
        """Remove players unlikely to start and tag the doubtful ones, so Target does not recommend someone who sits on the bench."""
        keep = []
        for r in rows:
            s = starts_of(r)
            eid_ = r.get("id") or by_key.get((r.get("name"), r.get("club")))
            if eid_ in els:
                t_ = trend_of(els[eid_], rec_stats.get(eid_), played)
                if t_:
                    r["trend"] = t_
            if s is not None:
                r["start"] = round(100 * s)
                if s < START_FLOOR:
                    continue
                if s < START_WARN:
                    r["why"] = list(r.get("why") or []) + [f"Rotation risk · starts ~{r['start']}%"]
            keep.append(r)
        return keep
    for key, h in ((data.get("targets") or {}).get("horizons") or {}).items():
        for r in h.get("top") or []:
            annotate(r, int(h.get("horizon") or key))
        h["top"] = sorted(gate(h.get("top") or []), key=lambda r: (-(r.get("xp") or 0), -(r.get("score") or 0)))     # best expected points first; the rule score breaks ties
    for r in (data.get("targets") or {}).get("wc_top3") or []:
        annotate(r, 6)
    tt = data.get("transfer_targets") or {}
    for r in (tt.get("xg") or []) + (tt.get("defcon") or []):
        annotate(r, 1)
    # Target pool: every outfield player and keeper with 180+ minutes and a fit status, ranked by expected points over the horizon
    # (the model already combines minutes, rotation, fitness, fixtures, odds, xG/xA, clean sheets, DEFCON and the capped news / ownership /
    # price signals), after the start gate, with the trend badge. Every Target filter is a view of this one ordering.
    short = {t["id"]: t["short_name"] for t in boot["teams"]}
    cand = [e for e in boot["elements"] if int(e.get("minutes") or 0) >= 180 and (e.get("status") or "a") in ("a", "d")]
    pool = {}
    for key in ((data.get("targets") or {}).get("horizons") or {}):
        n = int(key)
        rows = []
        for e in cand:
            eid = e["id"]
            xp_n = xp_sum(eid, n)
            if xp_n < 2.5 * min(n, len(per_gw)):
                continue
            et = e["element_type"]
            xgi_raw = float(e.get("expected_goal_involvements_per_90") or 0)
            xgi_adj = round(ai_team.shrunk_per90(xgi_raw, int(e.get("minutes") or 0), POS[et]), 2) if et in (2, 3) else round(xgi_raw, 2)
            big = (["DC per 90", round(float(e.get("defensive_contribution_per_90") or 0), 1)] if et == 2 else
                   ["Saves per 90", round(float(e.get("saves_per_90") or 0), 1)] if et == 1 else
                   ["xG", round(float(e.get("expected_goals") or 0), 1)] if et == 4 else
                   ["xGI per 90", round(float(e.get("expected_goal_involvements_per_90") or 0), 2)])
            r = {"id": eid, "name": e["web_name"], "club": short[e["team"]], "pos": POS[et], "cost": e["now_cost"] / 10,
                 "form": float(e.get("form") or 0), "owned_pct": float(e.get("selected_by_percent") or 0), "xp": xp_n, "xp_n": min(n, len(per_gw)),
                 "xgi90": xgi_adj, "big": big if et != 3 else ["xGI per 90", xgi_adj],
                 "pts": int(e.get("total_points") or 0), "vpm": round((e.get("total_points") or 0) / (e["now_cost"] / 10), 2) if e["now_cost"] else 0}
            if et in (2, 3) and abs(xgi_raw - xgi_adj) >= 0.03:       # a thin sample: say so on the card
                r["why"] = [f"xGI per 90 {xgi_raw:.2f} on {int(e.get('minutes') or 0)} min, pulled towards the position average"]
            s = starts_of(r)
            if s is not None:
                r["start"] = round(100 * s)
                if s < START_FLOOR:
                    continue
                if s < START_WARN:
                    r["why"] = [f"Rotation risk · starts ~{r['start']}%"] + (r.get("why") or [])
            t_ = trend_of(e, rec_stats.get(eid), played)
            if t_:
                r["trend"] = t_
            fl = [f for fx in fx_by_gw[:n] for f in fx.get(e["team"], [])]
            fd = [f["fdr"] for f in fl if f.get("fdr") is not None]
            r["fdr"] = round(sum(fd) / len(fd), 2) if fd else None
            if et in (1, 2):
                o = ai_team.model_outlook(e, fx_by_gw[0].get(e["team"], []), played, (uwins or {}).get(eid), rec_min.get(eid))
                if o:
                    r["cs"] = round(100 * o["cs"]); r["dc"] = round(100 * o["defcon"]) if et == 2 else None
            rows.append(r)
        rows.sort(key=lambda r: -r["xp"])
        pool[key] = rows[:150]
    (data.setdefault("targets", {}))["pool"] = pool


def build_predictions(boot, ds, teams_by_id, inputs, top_n=10, scale=None):
    """Next-gameweek predictions: the top `top_n` players likeliest to score, to assist and to reach the DEFCON threshold, the clubs
    likeliest to keep a clean sheet, plus rotation risks. Same inputs as the expected-points model; players who are out or unlikely
    to play are left out. `scale` ({category: factor}, from pred_track.calibration) corrects the probabilities for how the earlier
    predictions actually performed; `raw` keeps the uncorrected value so the correction can be judged later."""
    import ai_team, math
    scale = scale or {}
    uwins, risk, _live = inputs
    nxt = ds.get("next_gw")
    if not nxt:
        return {}
    events = {e["id"]: e for e in boot["events"]}
    finished = sum(1 for e in boot["events"] if e.get("finished"))
    locked = ds.get("locked_gw")
    played = max(1, finished + (1 if locked and not events.get(locked, {}).get("finished") else 0))
    fixtures = fixture_scan(nxt, teams_by_id)
    vals = ai_team.player_values(boot, fixtures, {}, played, uwins, risk)
    rec = (risk or {}).get("recent_minutes") or {}
    rows, club_cs = [], {}
    for el in boot["elements"]:
        v = vals.get(el["id"])
        fx = fixtures.get(el["team"], [])
        if not v or not fx:
            continue
        o = ai_team.model_outlook(el, fx, played, (uwins or {}).get(el["id"]), rec.get(el["id"]))
        if not o:
            continue
        pos = v["pos"]
        sp = player_start(el, v, risk, played)
        playing = v["avail"] > 0.5 and o["mp"] >= 0.5
        rows.append({"id": el["id"], "team": el["team"], "name": v["name"], "club": v["club"], "pos": pos, "fixture": v["fixture"], "avail": v["avail"],
                     "goals": o["goals"] * v["avail"], "assists": o["assists"] * v["avail"], "cs": o["cs"], "defcon": o["defcon"] * v["avail"],
                     "mp": o["mp"], "playing": playing, "risks": v["risks"], "news": v.get("news") or "", "start": sp["p"], "start_raw": sp["raw"], "factors": v.get("adj_factors") or [], "xp": v["xp"], "xp_raw": v.get("xp_raw", v["xp"]), "haul": v.get("haul"),
                     "cost": v["cost"], "own": float(el.get("selected_by_percent") or 0), "form": float(el.get("form") or 0), "minutes": int(el.get("minutes") or 0),
                     "xg90": float(el.get("expected_goals_per_90") or 0), "xa90": float(el.get("expected_assists_per_90") or 0),
                     "fdr": (fx[0].get("fdr") if fx else None), "home": 1 if fx and fx[0].get("side") == "H" else 0,
                     "vol": {k: int(((uwins or {}).get(el["id"]) or {}).get(k, 0)) for k in ("apps", "shots", "sot", "big", "cc", "big_cc")}})
        if pos in ("GKP", "DEF") and playing:
            club_cs.setdefault(v["club"], {"team": el["team"], "fixture": v["fixture"], "cs": [], "who": []})
            club_cs[v["club"]]["cs"].append(o["cs"])
            club_cs[v["club"]]["who"].append((v["xp"], v["name"]))
    def pct(x, cat):
        return round(100 * min(0.97, (1 - math.exp(-x)) * scale.get(cat, 1.0)))
    def raw(x):
        return round(100 * (1 - math.exp(-x)))
    def item(r, cat, val, extra):
        return {"id": r["id"], "name": r["name"], "club": r["club"], "pos": r["pos"], "fixture": r["fixture"], "p": pct(val, cat), "raw": raw(val), "vol": r.get("vol"), **extra}
    gpts = ai_team.GOAL_PTS
    for x in rows:
        x["ap"] = x["goals"] * gpts.get(x["pos"], 4) + x["assists"] * 3          # expected attacking points: goals x 4-6 + assists x 3
    aps = sorted((x for x in rows if x["playing"] and x["pos"] != "GKP"), key=lambda x: -x["ap"])[:top_n]
    gis = sorted((r for r in rows if r["playing"] and r["pos"] != "GKP"), key=lambda r: -(r["goals"] + r["assists"]))[:top_n]
    # every player's chances for the Predictions table and the News digest (display only; the logs keep the uncorrected numbers)
    chances = {}
    for r in rows:
        if r["pos"] != "GKP" and r["xp"] >= 1.0:
            g, a = pct(r["goals"], "goals"), pct(r["assists"], "assists")          # corrected, like `p` in the lists: the page says the correction applies
            chances[f"{r['name']}|{r['club']}"] = [g, a, max(g, a, pct(r["goals"] + r["assists"], "gi"))]
    scorers = sorted((r for r in rows if r["playing"] and r["pos"] != "GKP"), key=lambda r: -r["goals"])[:top_n]
    assisters = sorted((r for r in rows if r["playing"] and r["pos"] != "GKP"), key=lambda r: -r["assists"])[:top_n]
    dcs = sorted((r for r in rows if r["playing"] and r["pos"] != "GKP"), key=lambda r: -r["defcon"])[:top_n]
    sheets = []
    for c, d in club_cs.items():
        p = sum(d["cs"]) / len(d["cs"])
        sheets.append({"team": d["team"], "club": c, "fixture": d["fixture"], "p": round(100 * min(0.97, p * scale.get("clean_sheets", 1.0))), "raw": round(100 * p),
                       "who": [n for _x, n in sorted(d["who"], reverse=True)[:2]]})
    sheets = sorted(sheets, key=lambda r: -r["raw"])[:top_n]
    # rotation = the chance he does not play a full part: benched, rested or too hurt to start (1 - start_model chance, the same figure Target
    # uses). A doubt belongs here and ranks high; only players FPL has ruled out (availability 0) are left off, and "worth watching" is judged
    # on his points when fit.
    def fit_xp(r):
        return r["xp"] / r["avail"] if r["avail"] > 0 else 0.0
    rot = sorted((r for r in rows if r["avail"] > 0 and fit_xp(r) >= 3.0 and 1 - r["start"] >= 0.15), key=lambda r: r["start"])[:top_n]
    rs_all = (risk or {}).get("recent_stats") or {}
    def rot_kind(r):
        """Why he is on the list: a fitness doubt, reported rotation news, or just his minutes history (graded separately: injuries are no skill)."""
        if r["avail"] < 1:
            return "fitness"
        return "news" if any(str(x).startswith("rotation reported") for x in (r["risks"] or [])) else "minutes"
    def rot_why(r):
        out = []
        if r["avail"] < 1:
            out.append(r["news"] if r.get("news") else f"{round(100 * r['avail'])}% chance of playing")
        out += [x for x in (r["risks"] or []) if str(x).startswith("rotation reported")][:1]
        rec = (rs_all.get(r["id"]) or [])[-3:]
        if len(rec) == 3:
            out.append(f"started {sum(1 for x in rec if x.get('starts'))} of his last 3 ({', '.join(str(min(90, x['min'])) + chr(39) for x in rec)})")
        return out[:2] or [f"started {round(100 * r['start'])}% likely on his minutes history"]
    return {
        "gw": nxt,
        "goals": [item(r, "goals", r["goals"], {"xg": round(r["goals"], 2), "xa": round(r["assists"], 2)}) for r in scorers],
        "assists": [item(r, "assists", r["assists"], {"xg": round(r["goals"], 2), "xa": round(r["assists"], 2)}) for r in assisters],
        "ap": [{"id": x["id"], "name": x["name"], "club": x["club"], "pos": x["pos"], "fixture": x["fixture"], "ap": round(x["ap"], 2), "xg": round(x["goals"], 2), "xa": round(x["assists"], 2)} for x in aps],
        "gi": [item(r, "gi", r["goals"] + r["assists"], {"xg": round(r["goals"], 2), "xa": round(r["assists"], 2)}) for r in gis],
        "defcon": [item(r, "defcon", -math.log(max(1e-9, 1 - min(0.999, r["defcon"]))), {}) for r in dcs],
        "chances": chances,
        "_rows": [r for r in rows if r["xp"] >= 1.0],
        "clean_sheets": sheets,
        "rotation": [{"id": r["id"], "team": r["team"], "name": r["name"], "club": r["club"], "pos": r["pos"], "fixture": r["fixture"], "rotate": round(100 * (1 - r["start"])), "start": round(100 * r["start"]), "kind": rot_kind(r),
                      "why": rot_why(r)} for r in rot],
        "scale": {c: s for c, s in scale.items() if s != 1.0},
    }


def build_swing_data(boot, ds, teams_by_id, plan, elo=None, horizon=8):
    """Club-by-club fixture swing for the next `horizon` open gameweeks (fixture_swing.py), highlighting the clubs your
    squad owns. `elo` is {club short name: rating} when Club Elo was reachable."""
    import fixture_swing
    nxt = ds.get("next_gw")
    if not nxt:
        return {}
    events = {e["id"] for e in boot["events"]}
    gws = [g for g in range(nxt, nxt + horizon) if g in events]
    scan = {g: fixture_scan(g, teams_by_id) for g in gws}
    owned = {}
    for row in (plan or {}).get("rows") or []:
        owned.setdefault(row[2], []).append(row[1])
    return fixture_swing.build_swing(boot, scan, owned, elo, form=_team_form(boot))


def _team_form(boot):
    """Goals scored / conceded per game for every club from the season's finished fixtures, shrunk towards the league
    mean (three games' worth), for attack/defence difficulty when FPL's own strength ratings are empty."""
    import fplbase
    fx = fplbase._fixtures_cache.get("all")
    if fx is None:
        fx = get("https://fantasy.premierleague.com/api/fixtures/")
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    gf, ga, n = {}, {}, {}
    for f in fx:
        if not f.get("finished") and not f.get("finished_provisional"):
            continue
        h, a, hs, as_ = f["team_h"], f["team_a"], f.get("team_h_score"), f.get("team_a_score")
        if hs is None or as_ is None:
            continue
        for t, s_for, s_against in ((h, hs, as_), (a, as_, hs)):
            gf[t] = gf.get(t, 0) + s_for; ga[t] = ga.get(t, 0) + s_against; n[t] = n.get(t, 0) + 1
    games = sum(n.values()) / 2 or 1
    mean = sum(gf.values()) / (2 * games) if gf else 1.4
    k = 3
    return {teams[t]: {"gf": (gf.get(t, 0) + mean * k) / (n.get(t, 0) + k), "ga": (ga.get(t, 0) + mean * k) / (n.get(t, 0) + k)} for t in teams}



def setup_odds(boot, ds, teams_by_id, horizon=8):
    """Fetch bookmaker odds (odds.py, football-data.co.uk) and register them for fixture_scan. Free odds cover only the next
    matchweek or so (and nothing during an international break), so most fixtures stay on the difficulty rating.
    Returns a small summary for data["odds"]."""
    import fplbase, odds
    fplbase.set_odds({})
    nxt = ds.get("next_gw")
    res = odds.fetch_odds(boot, cache_path=ROOT / "odds_cache.json")
    matches = res.get("matches") or []
    summary = {"matches": len(matches), "fetched_at": res.get("fetched_at"), "error": res.get("error"), "matched_fixtures": 0}
    if not matches or not nxt:
        return summary
    events = {e["id"] for e in boot["events"]}
    scan = {g: fplbase.fixture_scan(g, teams_by_id) for g in range(nxt, nxt + horizon) if g in events}
    by_gw = odds.by_team(res, scan, boot)
    fplbase.set_odds(by_gw)
    summary["matched_fixtures"] = sum(len(v) for g in by_gw.values() for v in g.values())
    summary["first"] = [{"home": m["home"], "away": m["away"], "date": m.get("date"), "p_home": m["p_home"], "p_draw": m["p_draw"], "p_away": m["p_away"],
                         "xg_home": m["xg_home"], "xg_away": m["xg_away"]} for m in matches[:12]]
    return summary
