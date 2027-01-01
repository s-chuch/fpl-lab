"""Review tab overview: one row per gameweek that lines up the audits already in `data`
(captain_board, bench_audit, transfers, chip_net, ai_team history / reviews) and totals them.

`build(data)` is a pure function of the finished data dict: no network, no files, never raises.
Output shape (data["review_overview"]): {"v", "weeks": [...], "totals": {...}}, see CLAUDE.md.
A week is "final" when its captain and bench audits exist (a Bench Boost week has no bench audit
and a Free Hit / Wildcard week is judged as a squad, so those count as final too); otherwise it is
"provisional" and carries whatever fields exist."""
VERSION = 1
SQUAD_CHIPS = ("freehit", "wildcard")


def _int(x, default=None):
    try:
        return int(round(float(str(x).replace("+", "").strip())))
    except (TypeError, ValueError):
        return default


def _d(x):
    return x if isinstance(x, dict) else {}


def _pair(x):
    """[name, raw] -> (name, int) tolerating odd shapes."""
    if isinstance(x, (list, tuple)) and len(x) >= 2:
        return x[0], _int(x[1])
    return None, None


def _moved(pts, other, mult):
    """What giving the armband to the other player would have changed. Both already score once in the XI, so only the extra multiple moves: half the
    gap between the two armband totals for a normal captain, two thirds for a Triple Captain."""
    return round((pts - other) * (mult - 1) / mult) if other is not None else 0


def _captain(cb):
    if not cb:
        return None
    mult = _int(cb.get("mult"), 1) or 1
    name, raw = _pair(cb.get("captain"))
    eff = cb.get("effective") or name
    vice_name, vice_raw = _pair(cb.get("vice"))
    took = bool(eff and name and eff != name)
    if took and vice_raw is not None:
        name, raw = vice_name or eff, vice_raw
    elif took:
        name = eff
    pts = _int(cb.get("you"))
    if pts is None and raw is not None:
        pts = raw * mult
    if pts is None:
        return None
    bn, braw = _pair(cb.get("best"))
    pn, _praw = _pair(cb.get("process_pick"))
    best_pts = _int(cb.get("hindsight"))
    if best_pts is None and braw is not None:
        best_pts = braw * mult
    proc_pts = _int(cb.get("process"))
    return {"name": name or eff, "raw": raw, "mult": mult, "pts": pts, "vice_took_over": took,
            "best": {"name": bn, "pts": best_pts}, "process": {"name": pn, "pts": proc_pts},
            "left_vs_best": _moved(pts, best_pts, mult), "left_vs_process": _moved(pts, proc_pts, mult)}


def _ai_captain(h, review):
    res = _d(_d(h).get("result"))
    lines = [l for l in (res.get("lines") or []) if isinstance(l, dict)]
    if not lines:
        return None
    holders = [l for l in lines if (_int(l.get("mult"), 1) or 1) > 1]
    if not holders:
        return None
    top = max((_int(l.get("mult"), 1) or 1) for l in holders)
    holders = [l for l in holders if (_int(l.get("mult"), 1) or 1) == top]
    cap_id = h.get("captain")
    line = next((l for l in holders if l.get("id") == cap_id), holders[0])
    raw, mult = _int(line.get("pts"), 0), _int(line.get("mult"), 1) or 1
    cap = _d(_d(review).get("captain"))
    regret = _int(cap.get("regret"))
    best = {"name": cap.get("best"), "pts": _int(cap.get("best_pts"))} if cap.get("best") is not None else None
    return {"name": line.get("name"), "raw": raw, "mult": mult, "pts": raw * mult,
            "final": bool(res.get("final")), "regret": regret, "best": best}


def _bench(ba):
    if not ba:
        return None
    you, proc, hind = _int(ba.get("you")), _int(ba.get("process")), _int(ba.get("hindsight"))
    if you is None:
        return None
    return {"vs_process": you - proc if proc is not None else 0,
            "vs_hindsight": you - hind if hind is not None else 0,
            "basis": ba.get("basis") if ba.get("basis") in ("minutes", "xp") else "minutes"}


def _moves(rows, gw):
    out = []
    seen = False
    for t in rows:
        if not isinstance(t, dict) or _int(t.get("gw")) != gw:
            continue
        seen = True
        if t.get("chip") or t.get("inn") == "ROLL" or t.get("out") in ("Free Hit", "Wildcard"):
            continue
        out.append({"out": t.get("out"), "in": t.get("inn"), "net": _int(t.get("net"), 0)})
    return out, seen


def _week(g, data):
    gw = _int(g.get("gw"))
    key = f"gw{gw}"
    chip = g.get("chip") or None
    points, hits = _int(g.get("points"), 0), _int(g.get("hits"), 0) or 0
    cb = _d(data.get("captain_board")).get(key)
    ba = _d(data.get("bench_audit")).get(key)
    chip_week = chip in SQUAD_CHIPS
    ai = _d(data.get("ai_team"))
    hist = _d(_d(ai.get("history")).get(key))
    row = {"gw": gw, "status": "provisional", "points": points, "hits": hits, "net": points - hits,
           "rank": _int(g.get("rank")), "field_avg": _int(g.get("field_avg")), "chip": chip}
    row["captain"] = _safe(_captain, cb)
    row["ai_captain"] = _safe(_ai_captain, hist, _d(ai.get("reviews")).get(str(gw))) if hist else None
    bench = _safe(_bench, ba)
    row["bench"] = {"left_on_bench": _int(g.get("bench"), 0) or 0, **bench} if bench else None
    moves, seen = _moves(data.get("transfers") or [], gw)
    if chip_week:
        moves = []
    if seen or chip_week or hits:
        net = sum(m["net"] for m in moves)
        row["transfers"] = {"moves": moves, "hits": hits, "net": net, "after_hits": net - hits, "chip_week": chip_week}
    else:
        row["transfers"] = None
    vy = _d(hist.get("vs_you"))
    row["vs_ai"] = ({"you": _int(vy.get("you")), "ai": _int(vy.get("ai")), "gap": _int(vy.get("gap"))}
                    if vy.get("gap") is not None else None)
    if chip_week or (row["captain"] and (row["bench"] or chip == "bboost")):
        row["status"] = "final"
    return row


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


def _chips(data, weeks):
    out = {}
    net = _d(data.get("chip_net"))
    for k, gw in _d(data.get("chips_official")).items():
        if not gw:
            continue
        base = k[:-3] if k.endswith("_h2") else k
        n = _d(net.get(k)) or _d(net.get(base))
        out[k] = {"gw": _int(gw), "net": _int(n.get("net"))}
    return out


def build(data):
    data = _d(data)
    weeks = []
    for g in data.get("gameweeks") or []:
        try:
            if isinstance(g, dict) and _int(g.get("gw")) is not None:
                weeks.append(_week(g, data))
        except Exception:
            continue
    weeks.sort(key=lambda w: w["gw"])
    cap = [w for w in weeks if w.get("captain")]
    both = [w for w in weeks if w.get("captain") and w.get("ai_captain") and w["ai_captain"]["final"]]
    ben = [w for w in weeks if w.get("bench")]
    tr = [w["transfers"] for w in weeks if w.get("transfers")]
    ai = [w["vs_ai"] for w in weeks if w.get("vs_ai")]
    cs = lambda k, ws: sum(w["captain"][k] for w in ws)
    totals = {
        "weeks": len(weeks),
        "captain": {"n": len(cap), "you_pts": cs("pts", cap),
                    "best_pts": sum(w["captain"]["best"]["pts"] or 0 for w in cap),
                    "left": sum(w["captain"]["left_vs_best"] for w in cap),
                    "process_pts": sum(w["captain"]["process"]["pts"] or 0 for w in cap),
                    "left_vs_process": sum(w["captain"]["left_vs_process"] for w in cap)},
        "ai_captain": {"n": len(both), "you_pts": cs("pts", both), "ai_pts": sum(w["ai_captain"]["pts"] for w in both)},
        "bench": {"n": len(ben), "left_on_bench": sum(w["bench"]["left_on_bench"] for w in ben),
                  "vs_process": sum(w["bench"]["vs_process"] for w in ben),
                  "vs_hindsight": sum(w["bench"]["vs_hindsight"] for w in ben)},
        "transfers": {"moves": sum(len(t["moves"]) for t in tr), "hits": sum(t["hits"] for t in tr),
                      "net": sum(t["net"] for t in tr), "after_hits": sum(t["after_hits"] for t in tr)},
        "chips": _safe(_chips, data, weeks) or {},
        "vs_ai": {"n": len(ai), "gap": sum(a["gap"] for a in ai)},
    }
    return {"v": VERSION, "weeks": weeks, "totals": totals}
