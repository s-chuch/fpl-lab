"""Premier League shot / chance volume from the league's own stats feed (footballapi.pulselive.com), used while Understat is down.

Free, no key. The feed only gives SEASON TOTALS per player (shots, shots on target, big chances missed / created, chances created),
so a snapshot is stored when a gameweek is complete and the volume over the last N gameweeks is the difference between two snapshots.
Nothing can be backfilled before the first snapshot. No xG and no shot locations. Everything here fails soft.
Undocumented API: keep requests few (5 per refresh) and plain."""
from __future__ import annotations
import json, os, re, unicodedata, urllib.request
from pathlib import Path

import fpl_common

_log = fpl_common.get_logger("pl_stats.py")
BASE = "https://footballapi.pulselive.com/football"
LOG = Path(__file__).with_name("pl_stats_log.json")
STATS = {"shots": "total_scoring_att", "sot": "ontarget_scoring_att", "big": "big_chance_missed", "big_cc": "big_chance_created", "cc": "total_att_assist"}
ORDER = list(STATS)
KEEP = 8                 # snapshots kept


def _get(path):
    req = urllib.request.Request(f"{BASE}/{path}", headers={"User-Agent": "fpl-lab/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def season_id():
    """The latest competition season id (the list is newest first)."""
    d = _get("competitions/1/compseasons?page=0&pageSize=1")
    return int(d["content"][0]["id"])


def fetch_totals(season=None):
    """{pl player id: {"name", "club", stat...}} for every player in the ranked tables."""
    season = season or season_id()
    out = {}
    for key, ent in STATS.items():
        d = _get(f"stats/ranked/players/{ent}?comps=1&compSeasons={season}&pageSize=1000")["stats"]["content"]
        for c in d:
            o = c["owner"]
            pid = int(o["playerId"])
            row = out.setdefault(pid, {"name": (o.get("name") or {}).get("display") or "", "club": ((o.get("currentTeam") or {}).get("club") or {}).get("abbr")})
            row[key] = int(c.get("value") or 0)
    return out


def _tokens(s):
    s = str(s or "").translate(str.maketrans({"ø": "o", "ð": "d", "ł": "l", "æ": "ae", "ß": "ss", "ı": "i"}))
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("-", " ")
    return re.sub(r"[^a-z ]", " ", s).split()


def match_to_fpl(totals, boot):
    """{fpl id: [shots, sot, big, big_cc, cc]} by club + name (display name tokens inside the FPL full name, or equal to web_name)."""
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    by_club = {}
    for e in boot["elements"]:
        by_club.setdefault(teams[e["team"]], []).append((e["id"], set(_tokens(f"{e.get('first_name')} {e.get('second_name')}")), _tokens(e["web_name"])))
    out, used = {}, set()
    for pid, r in totals.items():
        want = _tokens(r["name"])
        if not want:
            continue
        hits = [eid for eid, full, web in by_club.get(r["club"], []) if eid not in used and (set(want) <= full or want == web or (len(want) > 1 and want[-1:] == web[-1:] and want[0][:1] == (web[0][:1] if len(web) > 1 else want[0][:1])))]
        if len(hits) == 1:
            out[hits[0]] = [r.get(k, 0) for k in ORDER]
            used.add(hits[0])
    return out


def load_log(path=LOG):
    try:
        d = json.loads(Path(path).read_text())
        if isinstance(d, dict) and isinstance(d.get("snaps"), dict):
            return d
    except (OSError, ValueError):
        pass
    return {"v": 1, "snaps": {}}


def save_log(log, path=LOG):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(log, separators=(",", ":")))
    os.replace(tmp, path)


def gw_done(allfx):
    """The latest gameweek whose fixtures are all over (None when none)."""
    by = {}
    for f in allfx:
        if f.get("event"):
            by.setdefault(int(f["event"]), []).append(bool(f.get("finished") or f.get("finished_provisional")))
    done = [g for g, v in by.items() if v and all(v)]
    return max(done) if done else None


def add_snapshot(log, gw, matched, keep=KEEP):
    """Store the totals taken once gameweek `gw` is complete (first sight only: later runs may already include the next gameweek's games)."""
    log = {"v": 1, "snaps": dict(log.get("snaps") or {})}
    if str(gw) not in log["snaps"] and matched:
        log["snaps"][str(gw)] = {str(k): v for k, v in matched.items()}
        for old in sorted(log["snaps"], key=int)[:-keep]:
            del log["snaps"][old]
    return log


def window(log, end_gw, n=4):
    """(start_gw, end_gw, {fpl id: [d_shots, d_sot, d_big, d_big_cc, d_cc]}) over the last n complete gameweeks, or None until two snapshots
    at least two gameweeks apart exist."""
    snaps = {int(k): v for k, v in (log.get("snaps") or {}).items() if int(k) <= end_gw}
    if end_gw not in snaps:
        return None
    older = [g for g in snaps if g <= end_gw - n]
    start = max(older) if older else min(snaps)
    if end_gw - start < 2:
        return None
    a, b = snaps[start], snaps[end_gw]
    return start, end_gw, {int(i): [max(0, x - y) for x, y in zip(b[i], a.get(i, [0] * len(b[i])))] for i in b if i in a}
