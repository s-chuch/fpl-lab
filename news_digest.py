"""News digest for Intel > News and the Plan tab's FPL NEWS card (v1.6.0).

A pure builder over data the refresh has already made: FPL's own bootstrap (status, chance, news text, news_added, penalty
order), the expected-points values (`ai_team.player_values`, the same numbers behind the Plan captain), the Plan, the planner
and the Target pool. No model change and no new network call. It answers four questions for two groups, each from its OWN
squad (the page's team) and targets (planner buys plus the Target list):

  injuries  confirmed from FPL's status / chance / news line, out first, doubts separate, expected return read from the text
  captains  top 3 by this gameweek's xP; for the squad the Plan's own captain is first
  scorers   goal chance (rounded to 5%) with penalty duty as the tie-break, never shown as more precise than it is
  good/bad  keep / start vs bench / sell for the squad, buy vs avoid for targets, from xP, form and fixtures and the plan

Players are matched by FPL id. Press lines (Exa, the scraped news themes) are optional extras: older than 72h, from before the
last deadline, about a different player who shares the surname, "READ MORE" boilerplate, repeats and "no clear view" themes are
dropped. Heuristics, not an LLM. Never raises: a failure returns {"error": ...} and the page says so.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fplbase import ET, POS, player_availability

FRESH_HOURS = 72          # press older than this is hidden
TOP_CAPTAINS = 3
TOP_SCORERS = 3
CAP_MIN_CHANCE = 75       # a captain option must be at least this fit
GOOD_MAX, BAD_MAX = 3, 4
INJ_MAX = 6               # rows per injury list (out / doubt) and group
TARGET_POOL_N = 30        # first N of the Target list (best xP) joined with the planner's buys
GOAL_ROUND = 5            # goal chance is shown to the nearest 5%
START_OK = 75             # a Target "buy" needs at least this chance of starting
NO_VIEW = "no clear view"
MODEL_SOURCE = "FPL Lab model"
_MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December"


# ---------------------------------------------------------------------------------------------- time
def _utc(s):
    """A UTC datetime from an ISO string ("...Z", "+00:00", "2026-12-29 16:20 UTC") or None."""
    if not s:
        return None
    t = str(s).strip().replace(" UTC", "Z")
    t = re.sub(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})", r"\1T\2", t)
    try:
        d = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def et_text(d):
    """"Dec 29, 11:20 AM ET" (daylight saving handled by zoneinfo)."""
    if d is None:
        return ""
    e = d.astimezone(ET)
    h = e.hour % 12 or 12
    return f"{e.strftime('%b')} {e.day}, {h}:{e.minute:02d} {'AM' if e.hour < 12 else 'PM'} ET"


def last_deadline(boot, now):
    """The latest gameweek deadline that has already passed (UTC), or None."""
    best = None
    for e in boot.get("events") or []:
        d = _utc(e.get("deadline_time"))
        if d and d <= now and (best is None or d > best):
            best = d
    return best


def fresh_cutoff(boot, now):
    """Press older than this is hidden: the later of 72 hours ago and the last deadline."""
    c = now - timedelta(hours=FRESH_HOURS)
    ld = last_deadline(boot, now)
    return max(c, ld) if ld else c


# ---------------------------------------------------------------------------------------------- text helpers
def _fold(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "").lower()) if not unicodedata.combining(c))


def parse_return(news):
    """Expected return read from FPL's own news line: "until 30 Dec", "back 3 Jan", "in January" or None."""
    t = str(news or "")
    m = re.search(rf"\buntil\s+(\d{{1,2}}\s+(?:{_MONTHS})|(?:{_MONTHS})\s+\d{{1,2}})", t, re.I)
    if m:
        return "until " + m.group(1)
    m = re.search(rf"\b(?:expected\s+back|back|return(?:ing)?|return date)\b[^.]{{0,25}}?\b(\d{{1,2}}\s+(?:{_MONTHS})|(?:{_MONTHS})\s+\d{{1,2}})", t, re.I)
    if m:
        return "back " + m.group(1)
    m = re.search(rf"\b(?:in|by|early|late|mid)\s+((?:{_MONTHS}))\b", t, re.I)
    if m and re.search(r"\b(?:back|return|expected|out|miss)", t, re.I):
        return "in " + m.group(1)
    return None


def round5(p):
    """A probability (0-100) to the nearest 5%, never shown as 0 for a real chance."""
    return max(GOAL_ROUND, int(GOAL_ROUND * round(float(p) / GOAL_ROUND))) if p and p > 0 else 0


_BYLINE = re.compile(rf"^(?:(?:\d{{1,2}}\s+)?(?:{_MONTHS})\w*(?:\s+\d{{1,2}})?(?:,?\s+\d{{4}})?\s+[\d,]+\s+comments?\s*)+", re.I)


def _clean_fact(text):
    t = re.sub(r"\bREAD\s+MORE\b\.?", "", str(text or ""), flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -:|")
    return _BYLINE.sub("", t).strip(" -:|")      # "December 31 187 comments 31 December 2026 187 comments Harvey Barnes ..."


# ---------------------------------------------------------------------------------------------- the builder
class _Ctx:
    """Everything the row builders share, built once."""

    def __init__(self, boot, data, vals, now):
        self.boot, self.data, self.vals, self.now = boot, data or {}, vals or {}, now
        self.els = {e["id"]: e for e in boot.get("elements") or []}
        self.teams = {t["id"]: t for t in boot.get("teams") or []}
        self.club = {i: self.teams.get(e["team"], {}).get("short_name", "") for i, e in self.els.items()}
        by = {}
        for i, e in self.els.items():
            by.setdefault((e["web_name"], self.club[i]), []).append(i)
        self.by_key = by
        self.cutoff = fresh_cutoff(boot, now)
        self.generated = now
        self.gw = (self.data.get("deadline") or {}).get("next_gw")

    def pid(self, name, club):
        """FPL id from a web name and club (None when unknown or ambiguous)."""
        ids = self.by_key.get((name, club)) or []
        return ids[0] if len(ids) == 1 else None

    def avail(self, i):
        return player_availability(self.els[i])

    def fix(self, i):
        v = self.vals.get(i) or {}
        f = v.get("fixture") or "-"
        return f, v.get("fdr")

    def form(self, i):
        try:
            return float(self.els[i].get("form") or 0)
        except (TypeError, ValueError):
            return 0.0

    def penalties(self, i):
        return self.els[i].get("penalties_order") == 1


def _row(c, i, key, reason, tags=None, source=MODEL_SOURCE, at=None, **extra):
    e = c.els[i]
    f, fdr = c.fix(i)
    r = {"id": i, "name": e["web_name"], "club": c.club[i], "pos": POS.get(e["element_type"], ""), "fixture": f, "fdr": fdr,
         "key": key, "reason": reason, "tags": tags or [], "source": source, "at": (at or c.generated).strftime("%Y-%m-%dT%H:%MZ"),
         "at_et": et_text(at or c.generated)}
    r.update(extra)
    return r


# ---------------------------------------------------------------------------------------------- press (Exa and news themes)
def _owners(c):
    """{name token: set of player ids who carry it} over every PL player's web-name and second-name tokens (4+ letters)."""
    if not hasattr(c, "_allkeys"):
        owners = {}
        for j, e in c.els.items():
            for k in _name_keys(e):
                owners.setdefault(k, set()).add(j)
        c._allkeys = owners
    return c._allkeys


def mentions(c, i, text):
    """True when `text` is about player `i`. A name token only he carries ("Dango") is enough; a token shared with another player
    ("Ouattara": Brentford's Dango Ouattara and Ipswich's Ouattara) counts only when the sentence also names his first name beside
    it, his dotted web name or his club, so one is never read as the other."""
    e, t = c.els[i], _fold(text)
    owners = _owners(c)
    club = c.teams.get(e["team"], {})
    clubs = [n for n in (_fold(club.get("name") or ""), _fold(club.get("short_name") or "")) if len(n) > 2]
    first = _fold(e.get("first_name") or "")
    for k in _name_keys(e):
        if not re.search(rf"(?<![\w-]){re.escape(k)}(?![\w-])", t):
            continue
        if owners.get(k) == {i}:
            return True
        if first and len(first) > 2 and re.search(rf"(?<![\w-]){re.escape(first)}(?![\w-])", t):
            return True
        if any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", t) for n in clubs):
            return True
        web = _fold(e["web_name"])
        if "." in web and web in t:
            return True
    return False


def _name_keys(e):
    web = _fold(e["web_name"])
    keys = {web.split(".")[-1].strip(), _fold(e.get("second_name") or "").split(" ")[-1]}
    return {k for k in keys if len(k) >= 4}


def names_other_player(c, i, text):
    """True when the sentence also names a different player (a list, a comparison, a quote about someone else), so it cannot
    stand as a one-line reason for `i`. Tokens this player shares with another (same surname) do not count against him."""
    t = _fold(text)
    mine = _name_keys(c.els[i])
    first = _fold(c.els[i].get("first_name") or "")
    if first:                       # his own first name is not somebody else: "James Hill" does not name Reece James
        t = re.sub(rf"(?<![\w-]){re.escape(first)}\s+(?={'|'.join(map(re.escape, mine)) or '$^'})", "", t)
    return any(k not in mine and re.search(rf"(?<![\w-]){re.escape(k)}(?![\w-])", t) for k in _owners(c))


def usable_fact(c, i, text):
    """A theme sentence is a usable reason when it is about this player alone: names him, names nobody else, is a statement
    (not a headline question) and is not boilerplate."""
    t = _clean_fact(re.sub(r"^\s*FACT:\s*", "", str(text or ""), flags=re.I))
    if len(t) < 25 or t.endswith("?") or "…" in t or "..." in t:
        return None
    if re.search(r"sign[- ]?up|subscribe|newsletter|click here|follow us|further read|also read|related:|read more|top fpl gw", t, re.I):
        return None
    if len(t.split()) < 7 or re.match(r"(?:above|below|pictured|left|right)\s*:", t, re.I):      # photo captions
        return None
    t = re.sub(r"\s+([.,;:!?])", r"\1", t)
    if not mentions(c, i, t) or names_other_player(c, i, t):
        return None
    return t


def exa_press(c, exa):
    """{player id: press dict} from exa-news.js items inside the freshness window (date-only dates count from the start of that day)."""
    out = {}
    for it in (exa or {}).get("items") or []:
        try:
            i = c.pid(it.get("player"), it.get("team"))
            d = _utc(it.get("published"))
            if i is None or d is None or d < c.cutoff:
                continue
            text = usable_fact(c, i, it.get("snippet"))
            if not text or not it.get("url"):
                continue
            if i not in out or d > out[i]["_d"]:
                out[i] = {"text": text[:220], "source": it.get("source_domain") or "Exa", "url": it["url"], "published": str(it.get("published")), "_d": d}
        except Exception:
            continue
    for p in out.values():
        p.pop("_d", None)
    return out


def theme_press(c, themes):
    """{player id: {facts, verdict, sites}} from news.js themes: only when the scrape itself is fresh, matched on the theme's
    FPL id, "no clear view" themes dropped, each fact must name this player (not another one), no repeats, no READ MORE."""
    out = {}
    gen = _utc((themes or {}).get("generated_at"))
    if not gen or gen < c.cutoff:
        return out
    for kind, it in [("agreed", t) for t in (themes or {}).get("agreed") or []] + [("split", t) for t in (themes or {}).get("split") or []]:
        i = it.get("id")
        if i not in c.els or str(it.get("verdict") or "").lower().startswith("mentioned, no clear"):
            continue
        seen, facts = set(), []
        for f in it.get("facts") or []:
            t = usable_fact(c, i, f.get("text"))
            k = re.sub(r"\W+", "", _fold(t or ""))[:80]
            if not t or k in seen:
                continue
            seen.add(k)
            facts.append({"text": t[:200], "tone": f.get("tone"), "source": f.get("source") or "", "url": f.get("url") or "", "topic": f.get("topic")})
        names = sorted({str(n) for n in it.get("agree_sites", it.get("sources")) or [] if n})      # the sites behind the verdict, not every site naming him
        if i in out and len(out[i]["names"]) >= len(names):
            continue                                    # the same player in both lists: keep the theme more sites back
        out[i] = {"verdict": str(it.get("verdict") or "").split(" (")[0], "sites": len(names), "facts": facts, "at": gen,
                  "names": names, "kind": kind}
    return out


# ---------------------------------------------------------------------------------------------- agreement tag
AGREE_MIN_SITES = 2
_VIEW_TEXT = {"buy": "lean buy", "sell": "lean sell", "keep": "lean keep", "doubts": "flag fitness doubts"}
_POSITIVE, _NEGATIVE = {"buy", "keep"}, {"sell", "doubts"}


def view_of(verdict):
    """'buy' / 'sell' / 'keep' / 'doubts' from a news.js verdict string, else None ('Mentioned, no clear view' and unknowns)."""
    v = str(verdict or "").lower()
    if v.startswith("mentioned") or "no clear" in v or v.startswith("mixed"):
        return None                                      # "Mixed: some say buy, some say sell" is no consensus either way
    if "fitness" in v or "rotation" in v:
        return "doubts"
    if "sell" in v or "avoid" in v:
        return "sell"
    if "keep" in v or "hold" in v:
        return "keep"
    if "buy" in v:
        return "buy"
    return None


def agree_of(t, section):
    """The agreement tag for one player's theme in a section ("good" / "bad" / "injury"), or None: needs 2+ sites and a real view.
    fit = agrees / differs / info against what the section says about the player (a split is always info)."""
    if not t or len(t.get("names") or []) < AGREE_MIN_SITES:
        return None
    sites = len(t["names"])
    view = view_of(t.get("verdict"))                    # kind "split" in news.js means "emerging" (exactly 2 sites), not that the sites disagree
    if not view:
        return None
    label = f"{sites} sites {_VIEW_TEXT[view]}"
    if section == "injury":
        fit = "agrees" if view == "doubts" else "info"
    elif section == "bad":
        fit = "agrees" if view in _NEGATIVE else "differs"
    else:
        fit = "agrees" if view in _POSITIVE else "differs"
    return {"sites": sites, "names": t["names"], "view": view, "label": label, "fit": fit}


def attach_agreement(groups, press_t):
    """Set `agree` on every row of every section of both groups (one helper, so no section is forgotten). Matching is by FPL id."""
    for G in (groups or {}).values():
        if not isinstance(G, dict):
            continue
        for sec, rows in (("injury", (G.get("injuries") or {}).get("out", []) + (G.get("injuries") or {}).get("doubt", [])),
                          ("good", G.get("captains", []) + G.get("scorers", []) + G.get("good", [])), ("bad", G.get("bad", []))):
            for r in rows:
                try:
                    a = agree_of(press_t.get(r.get("id")), sec)
                except Exception:                       # one odd row must not take the whole digest down
                    a = None
                if a:
                    r["agree"] = a
                else:
                    r.pop("agree", None)


# ---------------------------------------------------------------------------------------------- sections
def injuries(c, ids, press):
    """Confirmed injuries and doubts from FPL's official fields. FPL's status is the current state, so a flag set weeks ago
    stays (its date is shown); only press lines go through the 72h / deadline rule."""
    out, doubt = [], []
    for i in ids:
        a = c.avail(i)
        if a["kind"] == "ok" or a.get("label") == "LEFT":
            continue
        e = c.els[i]
        added = _utc(e.get("news_added"))
        ret = parse_return(a["news"])
        chance = a.get("chance")
        if a["kind"] == "out":
            key = {"i": "Injured", "s": "Suspended", "u": "Unavailable"}.get(a["status"], "Out")
        else:
            key = f"{chance}% chance" if chance is not None else "Doubt"
        reason = (a["news"] or "FPL flags him but gives no news line") + (f" · return: {ret}" if ret else " · no return date given")
        p = press.get(i)
        row = _row(c, i, key, reason, source="FPL", at=added or c.generated, kind=a["kind"], chance=chance,
                   returns=ret or "", assumed=bool(a.get("assumed")), sort=float(e.get("selected_by_percent") or 0))
        if p:
            row["press"] = {k: p[k] for k in ("text", "source", "url", "published")}
        (out if a["kind"] == "out" else doubt).append(row)
    out.sort(key=lambda r: -r["sort"])
    doubt.sort(key=lambda r: ((r["chance"] if r["chance"] is not None else 50), -r["sort"]))
    for r in out + doubt:
        r.pop("sort", None)
    return {"out": out[:INJ_MAX], "doubt": doubt[:INJ_MAX], "n_out": len(out), "n_doubt": len(doubt)}


TEAM_NEWS_MAX = 6


def _clip(t, n=220):
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def team_news(c, ids, themes, injuries_block=None):
    """Line-up and injury news that a single site is enough for, always with its source: {rows, note, n_start, n}. Display only.
    A player FPL already flags is in Injuries, so he is not repeated here; his row there gets the site's line when it has none."""
    rows, seen = [], set()
    L = (themes or {}).get("lineups") or {}
    fresh = (_utc((themes or {}).get("generated_at")) or c.cutoff) > c.cutoff
    clubs = (L.get("clubs") or {}) if fresh and L.get("gw") == c.gw else {}
    n = n_start = 0
    for i in ids:
        b = clubs.get(c.club[i])
        if not b:
            continue
        n += 1
        if i in (b.get("xi") or []):
            n_start += 1
            continue
        if c.avail(i)["kind"] != "ok":
            continue
        pct = (b.get("doubt") or {}).get(str(i))
        if i in (b.get("banned") or []):
            key, why, sev = "Banned", "Listed as suspended. FPL has no flag for him yet.", 0
        elif i in (b.get("out") or []):
            key, why, sev = "Out", "Listed as out. FPL has no flag for him yet.", 0
        elif str(i) in (b.get("doubt") or {}):
            key, why, sev = (f"{pct}% fit" if pct is not None else "Doubt"), "Listed as a doubt. FPL has no flag for him yet.", 1
        else:
            key, why, sev = "Not starting", "Left out of the predicted XI.", 2
        r = _row(c, i, key, why, source=f"{L.get('source') or 'Scout'} predicted line-ups", url=L.get("url") or "", sev=sev)
        r["at_et"] = f"updated {b['updated']}" if b.get("updated") else ""
        rows.append(r)
        seen.add(i)
    listed = {r["id"]: r for r in ((injuries_block or {}).get("out") or []) + ((injuries_block or {}).get("doubt") or [])}
    want = set(ids)
    for f in ((themes or {}).get("fitness") or []) if fresh else []:
        i = f.get("id")
        if i not in want or i in seen:
            continue
        text = usable_fact(c, i, f.get("text"))
        if not text:
            continue
        if c.avail(i)["kind"] != "ok":
            if i in listed and not listed[i].get("press"):
                listed[i]["press"] = {"text": _clip(text), "source": f.get("source") or "", "url": f.get("url") or ""}
            continue
        r = _row(c, i, "Reported", _clip(text), source=f.get("source") or "", url=f.get("url") or "", sev=1)
        r["at_et"] = "FPL has no flag for him"
        rows.append(r)
        seen.add(i)
    rows.sort(key=lambda r: (r["sev"], -(c.vals.get(r["id"], {}).get("xp") or 0)))
    if n:
        note = f"{n_start} of {n} start in Scout's predicted line-ups."
    elif fresh and L.get("read"):
        note = f"Scout has not updated its predicted line-ups for GW{c.gw} yet."
    else:
        note = ""
    return {"rows": rows[:TEAM_NEWS_MAX], "note": note, "n_start": n_start, "n": n}


def _fit(c, i):
    a = c.avail(i)
    return a["kind"] == "ok" or (a["kind"] == "doubt" and (a.get("chance") or 0) >= CAP_MIN_CHANCE)


def _reason(c, i, extra=None, pens=True):
    bits = [f"form {c.form(i):.1f}"]          # the fixture and FDR are shown beside the name, not repeated here
    if pens and c.penalties(i):
        bits.append("takes penalties")
    return " · ".join(bits + ([extra] if extra else []))


def captains(c, ids, plan_cap, plan_vice, squad=True):
    """Top 3 by this gameweek's xP. For the squad the Plan's own captain is first (it is the same ranking, `captain_order`),
    so the two never disagree."""
    import ai_team
    ids = [i for i in ids if i in c.vals and _fit(c, i)]
    if not ids:
        return []
    ranked = ai_team.captain_order(ids, c.vals)
    if squad and plan_cap in ranked:
        ranked.remove(plan_cap)
        ranked.insert(0, plan_cap)
    out = []
    for n, i in enumerate(ranked[:TOP_CAPTAINS]):
        tags = ["Plan captain"] if (squad and i == plan_cap) else ["Plan vice"] if (squad and i == plan_vice) else []
        a = c.avail(i)
        if a["kind"] == "doubt":
            tags.append(f"{a.get('chance')}% fit")
        out.append(_row(c, i, f"xP {c.vals[i]['xp']:.1f}", _reason(c, i), tags, rank=n + 1))
    return out


def scorers(c, ids, chances, bench_names=()):
    """Most likely to score: the model's chance of a goal, shown to the nearest 5%. Penalty duty (FPL's penalties_order = 1)
    breaks ties inside a 5% band; it is already inside the model's xG so it is not added a second time."""
    rows = []
    goals = {r.get("id"): r for r in ((c.data.get("predictions") or {}).get("goals") or []) if isinstance(r, dict)}
    for i in ids:
        a = c.avail(i)
        if a["kind"] == "out" or c.vals.get(i, {}).get("xp", 0) <= 0:
            continue
        ch = (chances or {}).get(f"{c.els[i]['web_name']}|{c.club[i]}")
        if len(c.by_key.get((c.els[i]["web_name"], c.club[i])) or []) != 1 or not ch:
            continue
        raw = float(ch[0])
        if raw <= 0:
            continue
        tags = []
        if c.penalties(i):
            tags.append("Takes penalties")
        if a["kind"] == "doubt":
            tags.append(f"{a.get('chance')}% fit")
        if c.els[i]["web_name"] in bench_names:
            tags.append("On the bench")
        xg = (goals.get(i) or {}).get("xg")
        rows.append((round5(raw), 1 if c.penalties(i) else 0, raw, i, tags, xg))
    rows.sort(key=lambda r: (-r[0], -r[1], -r[2]))
    out = []
    for p5, _pen, raw, i, tags, xg in rows[:TOP_SCORERS]:
        reason = _reason(c, i, f"model xG {xg}" if xg is not None else None, pens=False)
        out.append(_row(c, i, f"~{p5}%", reason, tags, sub="chance of a goal"))
    return out


def squad_good_bad(c, squad_ids, xis, planner, press_t=None):
    """Keep / start vs bench / sell for the squad, consistent with the plan: the plan's XI and bench, the planner's sells and
    FPL's flags decide the label; a flagged, benched or sold player is never listed as good."""
    names = {c.els[i]["web_name"]: i for i in squad_ids}
    xi_names = [re.sub(r"\s*\((?:C|VC)\)$", "", n) for n in (xis or {}).get("xi") or []]
    bench_names = [re.sub(r"\s*\((?:C|VC)\)$", "", n) for n in (xis or {}).get("bench") or []]
    xi = [names[n] for n in xi_names if n in names]
    bench = [names[n] for n in bench_names if n in names]
    steps = (planner or {}).get("steps") or []
    sell_now, sell_later = {}, {}
    for s in steps:
        for m in s.get("moves") or []:
            i = c.pid(m.get("out"), m.get("out_club"))
            if i is None:
                continue
            gain = round(sum(m.get("xp_in") or []) - sum(m.get("xp_out") or []), 1)
            info = {"in": m.get("in"), "gw": s.get("gw"), "gain": gain, "n": len(m.get("xp_in") or [])}
            (sell_now if s.get("gw") == c.gw else sell_later).setdefault(i, info)
    flagged = {i: c.avail(i) for i in squad_ids if c.avail(i)["kind"] != "ok"}
    press_t = press_t or {}
    press_sell = {i: t for i, t in press_t.items() if i in names.values() and t["verdict"].startswith("Leaning sell") and t["sites"] >= 2}
    good, bad = [], []
    for i in sorted((i for i in xi if i in c.vals), key=lambda i: -c.vals[i]["xp"]):
        if i in flagged or i in sell_now or i in sell_later or i in press_sell:
            continue
        good.append(_row(c, i, f"xP {c.vals[i]['xp']:.1f}", _reason(c, i), ["Keep & start"]))
    good = good[:GOOD_MAX]
    seen = set()

    def add(i, label, key, why, sev):
        if i in seen:
            return
        seen.add(i)
        bad.append(_row(c, i, key, why, [label], sev=sev))

    for i, m in sell_now.items():
        add(i, "Sell", f"xP {c.vals.get(i, {}).get('xp', 0):.1f}", f"The plan sells him for {m['in']}: +{m['gain']} xP over {m['n']} gameweeks. " + _reason(c, i), 0)
    for i, a in flagged.items():
        if a["kind"] == "out":
            add(i, "Out", a["label"], (a["news"] or "FPL flags him out") + ". Not in the XI until he is back.", 1)
    for i, a in flagged.items():
        if a["kind"] == "doubt":
            lab = "Bench" if i in bench else "Flagged"
            add(i, lab, f"{a.get('chance')}% chance", (a["news"] or "FPL flags a doubt") + (". The plan benches him." if i in bench else ". Check before the deadline."), 2)
    for i, t in press_sell.items():
        add(i, "Press says sell", f"{t['sites']} sites", f"{t['sites']} FPL sites lean sell / avoid (a heuristic read of their articles). The plan has not sold him, so treat it as a watch. " + _reason(c, i), 3)
    for i, m in sell_later.items():
        add(i, "Sell later", f"xP {c.vals.get(i, {}).get('xp', 0):.1f}", f"The plan moves him on in GW{m['gw']} for {m['in']} (+{m['gain']} xP over {m['n']} gameweeks). " + _reason(c, i), 4)
    for i in sorted((i for i in bench if i in c.vals), key=lambda i: c.vals[i]["xp"]):
        add(i, "Bench", f"xP {c.vals[i]['xp']:.1f}", "On the plan's bench: lowest expected points of the squad. " + _reason(c, i), 5)
    bad.sort(key=lambda r: r["sev"])
    bad = bad[:BAD_MAX]
    return good, bad


def target_good_bad(c, target_ids, buys, pool, press_t):
    tset = set(target_ids)
    pool = [r for r in pool if isinstance(r, dict) and r.get("id") in tset]
    """Buy vs avoid for targets. Buy = healthy, likely to start, not falling, best xP first, the planner's own buys leading.
    Avoid = a flagged target, a rotation risk or a falling trend, and anything the press (2+ sites) says to sell."""
    pool_by = {r["id"]: r for r in pool if isinstance(r, dict)}
    flagged = {i: c.avail(i) for i in target_ids if c.avail(i)["kind"] != "ok"}
    buy, avoid, seen = [], [], set()
    for i, m in buys.items():
        if i in flagged or i in seen or i not in c.vals:
            continue
        seen.add(i)
        p = pool_by.get(i) or {}
        tags = [f"Plan buys in GW{m['gw']}"]
        t = press_t.get(i)
        if t and t["verdict"].startswith("Leaning sell"):
            tags.append(f"press says sell ({t['sites']} site{'' if t['sites'] == 1 else 's'})")
        buy.append(_row(c, i, f"xP {c.vals[i]['xp']:.1f}", f"Replaces {m['out']} in the plan: +{m['gain']} xP over {m['n']} gameweeks. " + _reason(c, i), tags))
    for r in pool:
        i = r.get("id")
        if i in seen or i in flagged or i not in c.vals or i not in c.els:
            continue
        if (r.get("start") or 0) < START_OK or (r.get("trend") or {}).get("dir") == "down":
            continue
        seen.add(i)
        tr = (r.get("trend") or {}).get("dir")
        buy.append(_row(c, i, f"xP {c.vals[i]['xp']:.1f}", _reason(c, i, f"starts ~{r.get('start')}%"), ["Trending up"] if tr == "up" else []))
    buy = buy[:GOOD_MAX]
    # avoid
    for i, a in sorted(flagged.items(), key=lambda kv: (kv[1]["kind"] != "out", -(c.vals.get(kv[0], {}).get("xp") or 0))):
        planned = i in buys
        why = (a["news"] or "FPL flags him") + (". The plan buys him, so check this before using the transfer." if planned else ". Not a buy until he is fit.")
        avoid.append(_row(c, i, a["label"] or "Flagged", why, ["Out" if a["kind"] == "out" else "Flagged"]))
    for r in pool:
        i = r.get("id")
        if i in flagged or i not in c.els or i in buys:
            continue
        tr = r.get("trend") or {}
        bits = []
        if (r.get("start") or 100) < START_OK:
            bits.append(f"only ~{r.get('start')}% to start")
        if tr.get("dir") == "down":
            bits.append("trend falling" + (f" ({'; '.join(tr.get('why') or [])})" if tr.get("why") else ""))
        t = press_t.get(i)
        if t and t["verdict"].startswith("Leaning sell") and t["sites"] >= 2:
            bits.append(f"{t['sites']} sites say sell")
        if bits:
            avoid.append(_row(c, i, f"xP {c.vals[i]['xp']:.1f}" if i in c.vals else "", ". ".join(b[0].upper() + b[1:] for b in bits) + ". " + (_reason(c, i) if i in c.vals else ""), ["Avoid"]))
    seen_a, uniq = set(), []
    for r in avoid:
        if r["id"] not in seen_a:
            seen_a.add(r["id"])
            uniq.append(r)
    return buy, uniq[:BAD_MAX]


def _attach_theme(rows, press_t, tone):
    """Put the best matching news-theme fact on a row as `press` (bad rows prefer a bad-tone fact, good rows a good-tone one;
    a row never gets a fact of the opposite tone, so a press line cannot contradict the label)."""
    for r in rows:
        t = press_t.get(r["id"])
        if not t:
            continue
        pick = next((f for f in t["facts"] if f["tone"] == tone), None)
        if pick:
            r["press"] = {"text": pick["text"], "source": pick["source"], "url": pick["url"], "at_et": et_text(t["at"])}


def _planner_buys(c, planner):
    """{id: {gw, out, gain, n}} for every planned buy (earliest gameweek wins)."""
    out = {}
    for s in (planner or {}).get("steps") or []:
        for m in s.get("moves") or []:
            i = c.pid(m.get("in"), m.get("in_club"))
            if i is not None and i not in out:
                out[i] = {"gw": s.get("gw"), "out": m.get("out"), "gain": round(sum(m.get("xp_in") or []) - sum(m.get("xp_out") or []), 1), "n": len(m.get("xp_in") or [])}
    return out


def goal_note(data):
    """One honest line about the goal chance, from the scored record when it exists."""
    try:
        sc = float(((data.get("predictions") or {}).get("scale") or {}).get("goals") or 1)
        if sc != 1:
            return (f"Goal chances are to the nearest 5% and already {'lowered' if sc < 1 else 'raised'} by {abs(round((1 - sc) * 100))}% "
                    "to match how often the model's scorer picks have come off this season.")
        g = ((data.get("model_scoring") or {}).get("players") or {}).get("goal") or {}
        top = (g.get("bins") or [])[-1]
        if top and top[2] >= 30 and top[4] is not None:
            return (f"Goal chances are to the nearest 5%. Picks rated {round(top[0] * 100)}%+ averaged {round(top[3] * 100)}% "
                    f"and scored {round(top[4] * 100)}% of the time ({top[2]} cases).")
    except Exception:
        pass
    return "Goal chances are to the nearest 5%."


def build(boot, data, vals, themes=None, exa=None, now=None):
    """The digest for one team's data dict. See the module docstring. Never raises."""
    try:
        return _build(boot, data, vals, themes, exa, now)
    except Exception as ex:                                  # a broken digest must not take the refresh down
        return {"error": f"{type(ex).__name__}: {str(ex)[:160]}"}


def _build(boot, data, vals, themes, exa, now):
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    c = _Ctx(boot, data, vals, now)
    plan = c.data.get("plan") or {}
    squad_ids = [i for i in (plan.get("squad_ids") or []) if i in c.els]
    planner = c.data.get("planner") or {}
    buys = _planner_buys(c, planner)
    pool = ((c.data.get("targets") or {}).get("pool") or {}).get("1") or []
    mine = set(squad_ids)
    target_ids = list(buys)
    for r in pool[:TARGET_POOL_N]:
        if r.get("id") in c.els and r["id"] not in target_ids:
            target_ids.append(r["id"])
    for r in ((c.data.get("transfer_targets") or {}).get("xg") or [])[:10]:
        i = c.pid(r.get("name"), r.get("club"))
        if i is not None and i not in target_ids:
            target_ids.append(i)
    target_ids = [i for i in target_ids if i not in mine]
    press_x, press_t = exa_press(c, exa), theme_press(c, themes)
    chances = (c.data.get("predictions") or {}).get("chances") or {}
    xis = (plan.get("xis") or {}).get(f"gw{c.gw}") or {}
    cap_n = next((re.sub(r"\s*\(C\)$", "", n) for n in xis.get("xi") or [] if n.endswith("(C)")), None)
    vice_n = next((re.sub(r"\s*\(VC\)$", "", n) for n in xis.get("xi") or [] if n.endswith("(VC)")), None)
    name_of = {c.els[i]["web_name"]: i for i in squad_ids}
    plan_cap, plan_vice = name_of.get(cap_n), name_of.get(vice_n)
    good, bad = squad_good_bad(c, squad_ids, xis, planner, press_t)
    bench_names = {re.sub(r"\s*\((?:C|VC)\)$", "", n) for n in xis.get("bench") or []}
    tgood, tbad = target_good_bad(c, target_ids, buys, pool, press_t)
    for rows, tone in ((good, "good"), (tgood, "good"), (bad, "bad"), (tbad, "bad")):
        _attach_theme(rows, press_t, tone)
    groups = {
        "squad": {"injuries": injuries(c, squad_ids, press_x), "captains": captains(c, squad_ids, plan_cap, plan_vice),
                  "scorers": scorers(c, squad_ids, chances, bench_names), "good": good, "bad": bad},
        "targets": {"injuries": injuries(c, target_ids, press_x), "captains": captains(c, target_ids, None, None, squad=False),
                    "scorers": scorers(c, target_ids, chances), "good": tgood, "bad": tbad},
    }
    attach_agreement(groups, press_t)
    for k, ids in (("squad", squad_ids), ("targets", target_ids)):
        groups[k]["team_news"] = team_news(c, ids, themes, groups[k]["injuries"])
    return {"gw": c.gw, "generated_at": now.strftime("%Y-%m-%dT%H:%MZ"), "generated_et": et_text(now),
            "fresh_hours": FRESH_HOURS, "since": c.cutoff.strftime("%Y-%m-%dT%H:%MZ"), "since_et": et_text(c.cutoff),
            "last_deadline_et": et_text(last_deadline(boot, now)), "plan_captain": c.els[plan_cap]["web_name"] if plan_cap else None,
            "n_squad": len(squad_ids), "n_targets": len(target_ids), "goal_note": goal_note(c.data),
            "press": {"exa_items": len(exa_press(c, exa)), "theme_players": len(press_t)}, "groups": groups}


def load_js(path, var):
    """The object assigned to `window.<var> = {...};` in a generated .js file, or {} when missing / unreadable."""
    try:
        s = Path(path).read_text()
        return json.loads(s[s.index("{"): s.rindex("}") + 1])
    except Exception:
        return {}
