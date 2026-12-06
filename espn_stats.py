"""Per-match player shots from ESPN's public scoreboard / match-summary JSON (site.api.espn.com), used while Understat is down.

Free, no key. Each finished match gives every player's appearance, total shots, shots on target, goals and assists (the players' shots add up exactly
to the team totals), so the Fantasy Football Scout style window "10+ shots and at most one goal over the last four appearances" can be rebuilt for any
past gameweek (backfill). No chances created, big chances, xG or shot locations, so assist lists are NOT possible from here.
Undocumented API: plain GETs, at most MAX_FETCH match summaries per run (the rest arrive on later runs), everything fails soft."""
from __future__ import annotations
import gzip, json, os, re, unicodedata, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import fpl_common

_log = fpl_common.get_logger("espn_stats.py")
BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1"
CACHE = Path(__file__).with_name("espn_cache.json")
ABBR = {"MNC": "MCI", "MAN": "MUN"}     # ESPN abbreviation -> FPL short name where they differ
MAX_FETCH = 60


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "fpl-lab/1.0", "Accept": "application/json", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return json.loads(raw.decode())


def load_cache(path=CACHE):
    try:
        d = json.loads(Path(path).read_text())
        if isinstance(d, dict) and isinstance(d.get("events"), dict):
            return d
    except (OSError, ValueError):
        pass
    return {"v": 1, "days": {}, "events": {}}


def save_cache(cache, path=CACHE):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(cache, separators=(",", ":")))
    os.replace(tmp, path)


def parse_summary(d):
    """[[team abbr, player name, shots, shots on target, goals, assists]] for everyone who appeared."""
    out = []
    for r in d.get("rosters") or []:
        abbr = ((r.get("team") or {}).get("abbreviation")) or ""
        abbr = ABBR.get(abbr, abbr)
        for p in r.get("roster") or []:
            st = {s["name"]: s.get("value") for s in p.get("stats") or []}
            if not st.get("appearances"):
                continue
            out.append([abbr, (p.get("athlete") or {}).get("displayName") or "", int(st.get("totalShots") or 0), int(st.get("shotsOnTarget") or 0),
                        int(st.get("totalGoals") or 0), int(st.get("goalAssists") or 0)])
    return out


def fetch_new(allfx, cache, today=None, max_fetch=MAX_FETCH):
    """Add every finished Premier League match not yet cached (dates come from FPL's fixture list). Returns (cache, newly fetched, still missing)."""
    days = sorted({str(f["kickoff_time"])[:10] for f in allfx if f.get("kickoff_time") and (f.get("finished") or f.get("finished_provisional"))})
    ids = []
    for day in days:
        known = cache["days"].get(day)
        if known and all(isinstance(x, list) for x in known):          # a finished day is not asked for again, but its matches still count as wanted
            ids += [(x[0], x[1]) for x in known]
            continue
        try:
            ev = _get(f"{BASE}/scoreboard?dates={day.replace('-', '')}").get("events") or []
        except Exception as e:
            _log.warning(f"scoreboard {day}: {e}")
            continue
        done = [e for e in ev if (e.get("status") or {}).get("type", {}).get("completed")]
        if len(done) == len(ev):
            cache["days"][day] = [[e["id"], e["date"]] for e in done]
        ids += [(e["id"], e["date"]) for e in done]
    todo = [(i, d) for i, d in ids if i not in cache["events"]]
    todo = list(dict.fromkeys(todo))[:max_fetch]

    def one(item):
        eid, date = item
        try:
            d = _get(f"{BASE}/summary?event={eid}")
            return eid, {"d": date, "p": parse_summary(d)}
        except Exception as e:
            _log.warning(f"match {eid}: {e}")
            return eid, None
    with ThreadPoolExecutor(max_workers=6) as ex:
        for eid, rec in ex.map(one, todo):
            if rec and rec["p"]:
                cache["events"][eid] = rec
    return cache, len(todo), len([1 for i, _ in ids if i not in cache["events"]])


def _tokens(s):
    s = str(s or "").translate(str.maketrans({"ø": "o", "ð": "d", "ł": "l", "æ": "ae", "ß": "ss", "ı": "i"}))
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("-", " ")
    return re.sub(r"[^a-z ]", " ", s).split()


def player_windows(cache, boot, before=None, n=4):
    """{fpl id: {"apps", "shots", "sot", "goals", "assists"}} over each player's last n appearances (matches kicked off before `before`, ISO text)."""
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    by_club = {}
    for e in boot["elements"]:
        by_club.setdefault(teams[e["team"]], []).append((e["id"], set(_tokens(f"{e.get('first_name')} {e.get('second_name')}")), _tokens(e["web_name"])))
    apps = {}
    for rec in sorted(cache["events"].values(), key=lambda r: r["d"]):
        if before and rec["d"] >= before:
            continue
        for club, name, shots, sot, goals, assists in rec["p"]:
            want = _tokens(name)
            hits = [eid for eid, full, web in by_club.get(club, []) if want and (set(want) <= full or want == web)]
            if len(hits) != 1 and want:       # surname alone, when only one player at the club has it
                hits = [eid for eid, full, web in by_club.get(club, []) if want[-1] in full or want[-1:] == web[-1:]]
            if len(hits) == 1:
                apps.setdefault(hits[0], []).append((shots, sot, goals, assists))
    return {eid: {"apps": len(a[-n:]), "shots": sum(x[0] for x in a[-n:]), "sot": sum(x[1] for x in a[-n:]), "goals": sum(x[2] for x in a[-n:]),
                  "assists": sum(x[3] for x in a[-n:])} for eid, a in apps.items()}
