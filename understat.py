"""Understat shot data, used for the xG/xA tab's "goal due" / "assist due" lists.

FPL's own API has no shots-on-target or chances-created counts. Understat's JSON endpoints
(the ones its own pages call; need an X-Requested-With header and are gzipped) list every shot
in a match with its player, assist-maker, result and xG. Finished matches never change, so each
one is fetched once and kept in understat_cache.json; later runs only fetch new matches.
Everything here fails soft: on any error the caller falls back to FPL's xG/xA."""
from __future__ import annotations
import fpl_common
import difflib, gzip, json, os, re, unicodedata, urllib.request
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_log = fpl_common.get_logger("understat.py")

BASE = "https://understat.com"
CACHE = Path(__file__).with_name("understat_cache.json")
SCHEMA = 3            # 3: per shot also position, situation, cross flag and minute; per match minutes played
WINDOW = 4            # a player's last N appearances
TEAM_MATCHES = 7      # a team's last N matches fetched, so a rotated player still has N appearances
BIG_CHANCE_XG = 0.3   # a shot worth at least this much xG counts as a big chance
ON_TARGET = {"Goal", "SavedShot", "ShotOnPost"}
PENALTY_XG = 0.761    # Understat gives every penalty this xG
BOX_X, BOX_Y = 0.835, (0.2, 0.8)   # a shot from the penalty area (Understat coordinates run 0-1 along and across the pitch, attacking towards x = 1)
SITUATION = {"OpenPlay": "O", "FromCorner": "C", "SetPiece": "S", "Penalty": "P", "DirectFreekick": "D"}
# Understat club name -> FPL short name where a plain name match is not enough
TEAM_ALIASES = {"manchester city": "MCI", "manchester united": "MUN", "tottenham": "TOT", "newcastle united": "NEW",
                "nottingham forest": "NFO", "wolverhampton wanderers": "WOL", "west ham": "WHU", "leeds": "LEE",
                "leeds united": "LEE", "brighton": "BHA", "coventry": "COV", "hull": "HUL", "ipswich": "IPS"}


def _get(path, referer):
    req = urllib.request.Request(BASE + path, headers={"X-Requested-With": "XMLHttpRequest", "Referer": BASE + referer,
                                                       "User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
    try:
        return json.loads(raw.decode())
    except ValueError:
        # Understat answers its maintenance page ("We will come back soon") with HTTP 200 and HTML; say so instead of a bare JSON error
        text = raw.decode("utf8", "ignore")
        raise RuntimeError("Understat is not serving data (" + ("maintenance page" if "come back soon" in text else "reply was not JSON") + ")")


def available(timeout=15):
    """(ok, note): can Understat's league endpoint be read right now? Never raises; used for the health flag."""
    try:
        _get("/getLeagueData/EPL/2026", "/league/EPL/2026")
        return True, ""
    except Exception as e:
        return False, str(e)[:160]


def _norm(s):
    s = str(s or "").translate(str.maketrans({"ø": "o", "Ø": "O", "ð": "d", "đ": "d", "ł": "l", "æ": "ae", "ß": "ss", "ı": "i", "İ": "I", "œ": "oe"}))
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", " ", s.replace("-", " ")).split()


def _load_cache():
    try:
        c = json.loads(CACHE.read_text())
        if c.get("schema") == SCHEMA:
            return c
    except (OSError, ValueError, AttributeError):    # missing/corrupt cache file or a non-dict payload: start empty
        pass
    return {"schema": SCHEMA, "matches": {}}


def fetch_matches(season):
    """{match_id: {...}} for the last TEAM_MATCHES finished matches of every club, plus the fixture list."""
    league = _get(f"/getLeagueData/EPL/{season}", f"/league/EPL/{season}")
    played = sorted((m for m in league.get("dates", []) if m.get("isResult")), key=lambda m: m["datetime"])
    per_team, wanted = {}, set()
    for m in played:
        for side in ("h", "a"):
            per_team.setdefault(m[side]["title"], []).append(m["id"])
    for ids in per_team.values():
        wanted.update(ids[-TEAM_MATCHES:])
    cache = _load_cache()
    todo = [i for i in wanted if i not in cache["matches"]]

    def one(mid):
        try:
            d = _get(f"/getMatchData/{mid}", f"/match/{mid}")
        except Exception as e:
            _log.warning(f"match {mid}: {e}")
            return mid, None
        shots = [[s["player"], s.get("player_assisted") or "", s["result"], round(float(s["xG"]), 3), s["h_a"],
                  round(float(s.get("X") or 0), 3), round(float(s.get("Y") or 0), 3), SITUATION.get(s.get("situation"), "O"),
                  "X" if s.get("lastAction") == "Cross" else "", int(s.get("minute") or 0)]
                 for side in ("h", "a") for s in (d.get("shots", {}).get(side) or [])]
        mins, played = {}, {}
        for side in ("h", "a"):
            for p in (d.get("rosters", {}).get(side) or {}).values():
                if int(p.get("time") or 0) > 0:
                    mins[p["player"]] = p.get("h_a") or side
                    played[p["player"]] = int(p.get("time") or 0)
        return mid, {"shots": shots, "mins": mins, "tm": played}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for mid, rec in ex.map(one, todo):
            if rec:
                cache["matches"][mid] = rec
    cache["matches"] = {i: v for i, v in cache["matches"].items() if i in wanted}
    # what model_windows needs to rebuild windows from this cache when Understat later goes down: each wanted match's kick-off and clubs
    cache["played"] = [{"id": m["id"], "datetime": m["datetime"], "h": {"title": m["h"]["title"]}, "a": {"title": m["a"]["title"]}}
                       for m in played if m["id"] in cache["matches"]]
    cache["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        tmp = CACHE.with_name(CACHE.name + ".tmp")
        tmp.write_text(json.dumps(cache, separators=(",", ":")))
        os.replace(tmp, CACHE)          # a run killed mid-write must not leave half a cache
    except Exception as e:
        _log.warning(f"could not write cache: {e}")
    return played, cache["matches"]


def player_windows(season=2026, before=None, fetched=None):
    """{understat_name: stats over the player's last WINDOW appearances (inside the fetched matches)}.
    `before` ("YYYY-MM-DD HH:MM:SS", UTC) only counts matches kicked off earlier, to rebuild what the
    lists would have shown before a past gameweek; `fetched` reuses an earlier fetch_matches result."""
    played, matches = fetched or fetch_matches(season)
    if before:
        played = [m for m in played if m["datetime"] < before]
    apps = {}  # name -> [(match id, club)] for matches the player played in, oldest first
    for m in played:
        rec = matches.get(m["id"])
        if not rec:
            continue
        for name, side in rec["mins"].items():
            apps.setdefault(name, []).append((m["id"], m[side]["title"]))
    out = {}
    for name, lst in apps.items():
        last = lst[-WINDOW:]
        agg = {"last": next(m["datetime"] for m in played if m["id"] == last[-1][0]), "apps": len(last), "shots": 0, "sot": 0, "big": 0, "goals": 0, "xg": 0.0,
               "cc": 0, "big_cc": 0, "assists": 0, "xa": 0.0, "pens": 0, "pen_xg": 0.0, "box": 0, "npxg": 0.0, "npg": 0, "big_missed": 0,
               "corner_cc": 0, "cross_cc": 0, "mins": 0, "team": last[-1][1]}
        for mid, _club in last:
            agg["mins"] += int((matches[mid].get("tm") or {}).get(name, 0))
            for sh in matches[mid]["shots"]:
                player, assist, result, xg, ha = sh[:5]
                x, y, sit, cross = (sh[5], sh[6], sh[7], sh[8]) if len(sh) >= 9 else (None, None, "", "")
                if player == name:
                    penalty = sit == "P" or (not sit and abs(xg - PENALTY_XG) <= 0.002)       # a penalty (the model must not count its xG a second time as a set-piece boost)
                    agg["shots"] += 1; agg["xg"] += xg
                    agg["sot"] += result in ON_TARGET
                    agg["big"] += xg >= BIG_CHANCE_XG
                    agg["goals"] += result == "Goal"
                    if penalty:
                        agg["pens"] += 1; agg["pen_xg"] += xg
                    else:
                        agg["npxg"] += xg; agg["npg"] += result == "Goal"
                        agg["big_missed"] += (xg >= BIG_CHANCE_XG and result != "Goal")
                        if x is not None and x >= BOX_X and BOX_Y[0] <= y <= BOX_Y[1]:
                            agg["box"] += 1
                if assist == name:
                    agg["cc"] += 1; agg["xa"] += xg
                    agg["big_cc"] += xg >= BIG_CHANCE_XG
                    agg["assists"] += result == "Goal"
                    agg["corner_cc"] += sit == "C"
                    agg["cross_cc"] += cross == "X"
        agg["xg"], agg["xa"], agg["pen_xg"], agg["npxg"] = round(agg["xg"], 2), round(agg["xa"], 2), round(agg["pen_xg"], 3), round(agg["npxg"], 2)
        out[name] = agg
    return out


def gw_process(boot, kick_from, kick_to, season=2026, fetched=None):
    """{fpl element id: {shots, sot, big, cc, big_cc}} summed over the matches kicked off between kick_from and kick_to
    ("YYYY-MM-DD HH:MM:SS" UTC): what each player did in one gameweek, for grading picks on process as well as result.
    Only the last TEAM_MATCHES matches per club are cached, so this must run soon after the gameweek ends."""
    played, matches = fetched or fetch_matches(season)
    agg = {}
    for m in played:
        if not (kick_from <= m["datetime"] <= kick_to) or m["id"] not in matches:
            continue
        rec = matches[m["id"]]
        for name, side in rec["mins"].items():
            agg.setdefault(name, {"shots": 0, "sot": 0, "big": 0, "cc": 0, "big_cc": 0, "team": m[side]["title"]})
        for sh in rec["shots"]:
            player, assist, result, xg = sh[0], sh[1], sh[2], sh[3]
            if player in agg:
                agg[player]["shots"] += 1; agg[player]["sot"] += result in ON_TARGET; agg[player]["big"] += xg >= BIG_CHANCE_XG
            if assist in agg:
                agg[assist]["cc"] += 1; agg[assist]["big_cc"] += xg >= BIG_CHANCE_XG
    matched, _ = match_to_fpl(agg, boot)
    return {i: {k: v for k, v in w.items() if k != "team"} for i, w in matched.items()}


def _close(a, b, cutoff=0.8):
    """Last-resort spelling tolerance (Yarmolyuk/Yarmoliuk, Yeremi/Yéremy): every part of the Understat
    name has a near-identical part in the FPL name. Used only when exactly one player at the club fits."""
    if not a or not b:
        return False
    return all(any(difflib.SequenceMatcher(None, t, x).ratio() >= cutoff for x in b) for t in a)


def match_to_fpl(windows, boot):
    """{fpl element id: window stats}. A name is matched within its club (Understat's
    full name vs FPL's first/second/web name); anything ambiguous or unmatched is skipped."""
    teams = {t["id"]: t for t in boot["teams"]}
    short_of = {}
    for t in boot["teams"]:
        short_of[" ".join(_norm(t["name"]))] = t["short_name"]
    by_club = {}
    for e in boot["elements"]:
        by_club.setdefault(teams[e["team"]]["short_name"], []).append(e)
    out, unmatched = {}, []
    for uname, w in windows.items():
        title = " ".join(_norm(w["team"] or ""))
        club = TEAM_ALIASES.get(title) or short_of.get(title)
        if not club:
            cand = [s for n, s in short_of.items() if n and (n in title or title in n)]
            club = cand[0] if len(cand) == 1 else None
        if not club:
            continue
        u = _norm(uname)
        club_els = by_club.get(club, [])
        def pick(test):
            hits = [e for e in club_els if test(_norm(e["first_name"] + " " + e["second_name"]), _norm(e["web_name"]))]
            return hits[0] if len(hits) == 1 else None
        e = (pick(lambda full, web: u == full)
             or pick(lambda full, web: bool(web) and u == web)
             or pick(lambda full, web: bool(web) and set(web) <= set(u))
             or pick(lambda full, web: bool(full) and u[-1:] == full[-1:] and u[:1] == full[:1])
             or pick(lambda full, web: bool(u) and u[-1] in full and u[0] in full)
             or pick(lambda full, web: _close(u, full)))
        if e:
            out[e["id"]] = w
        else:
            unmatched.append(uname)
    return out, unmatched


# --- Understat down: the model (not the XGA lists) may reuse the last good cache -------------------------------------------------
# Rule. The XGA "high chance volume" lists present shots as current, so they never read the cache (fetch_matches raises and the lists
# fall to ESPN / Premier League / FPL). The expected-points model only blends a player's last-4-appearance xG/xA into his season
# rate (ai_team.blend_recent), so an old window degrades it gently instead of misleading: model_windows(...) gives every window a
# `fresh` factor from the age of its NEWEST match: 1.0 up to FRESH_DAYS, falling in a straight line to 0 at MAX_STALE_DAYS (the window
# is then dropped). blend_recent multiplies the recent weight by `fresh`. The penalty-taker boost is a subtraction of the penalty xG
# "already in his window", which only holds for a window that is really his recent form, so any window with fresh < 1 gets no
# penalty boost (same as having no window). A cache written before `played` / `fetched_at` existed has no kick-off dates and cannot be
# aged, so it is not used (fail closed). Live data (Understat reachable) is never aged: fresh is absent (= 1.0).
FRESH_DAYS = 7
MAX_STALE_DAYS = 21
STATUS = {}      # last model_windows outcome, read by refresh.py for _health["understat"]


def freshness(age_days):
    """1.0 up to FRESH_DAYS old, then a straight line down to 0.0 at MAX_STALE_DAYS."""
    if age_days is None:
        return 0.0
    if age_days <= FRESH_DAYS:
        return 1.0
    return max(0.0, 1.0 - (age_days - FRESH_DAYS) / float(MAX_STALE_DAYS - FRESH_DAYS))


def _parse_kickoff(s):
    return datetime.strptime(s[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def load_cached_fetch():
    """(played, matches) rebuilt from understat_cache.json, or None when the cache is empty or has no kick-off dates."""
    c = _load_cache()
    played = [m for m in c.get("played") or [] if m["id"] in c["matches"]]
    if not played or not c["matches"]:
        return None
    return sorted(played, key=lambda m: m["datetime"]), c["matches"]


def model_windows(season=2026, now=None, fetch=None):
    """(windows, status): player windows for the expected-points model. Live when Understat answers (status["stale"] False); otherwise
    the last good cache with each window's `fresh` factor set (see the rule above). Never raises. status: stale, newest (date of the
    newest cached match), age_days, used (windows with fresh > 0), error, note (health text), empty (nothing usable at all)."""
    global STATUS
    now = now or datetime.now(timezone.utc)
    try:
        wins = player_windows(season, fetched=(fetch or fetch_matches)(season))
        STATUS = {"stale": False}
        return wins, STATUS
    except Exception as e:
        err = str(e)[:160]
    cached = load_cached_fetch()
    if not cached:
        STATUS = {"stale": False, "empty": True, "error": err, "note": f"{err}; no usable cached matches (cache empty or written before match dates were stored)"}
        return {}, STATUS
    wins = player_windows(season, fetched=cached)
    newest = max(m["datetime"] for m in cached[0])
    age = (now - _parse_kickoff(newest)).total_seconds() / 86400.0
    out = {}
    for name, w in wins.items():
        f = freshness((now - _parse_kickoff(w["last"])).total_seconds() / 86400.0)
        if f > 0:
            out[name] = dict(w, fresh=round(f, 3))
    STATUS = {"stale": True, "newest": newest[:10], "age_days": round(age, 1), "used": len(out), "error": err,
              "note": f"using cached matches from {newest[:10]} ({age:.0f} days old); Understat is not serving data ({err}); "
                      f"{len(out)} of {len(wins)} windows are recent enough (full weight to {FRESH_DAYS} days, none after {MAX_STALE_DAYS}), no penalty boost from them"}
    if not out:
        STATUS["empty"] = True
    return out, STATUS
