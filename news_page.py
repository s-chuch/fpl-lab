"""Intel > News: only what the scraped sites wrote (v2.0.0). Display only.

No expected points, Plan picks or FPL flags here: those live on Plan, Target, Predictions and the Injury tab. Two groups, your
squad and every other player the sites wrote about, each with
  injuries  Scout's predicted line-ups (only when they are about this gameweek) and injury sentences from any site
  said      what the sites say about a player: its sentences, with a label only where the site states a verdict itself
Input is news_players.json and news.js (`fitness`, `lineups`), both written by news_scrape.py, and the Exa items. A scrape from before the last deadline
or older than 72h shows nothing. Every line carries its site and link. Never raises: a failure returns {"error": ...}."""
from __future__ import annotations
import json, re
from datetime import datetime, timezone

import news_digest as nd

LINES_MAX = 4             # sentences per player: the first is shown, the rest open on tap
OTHERS_MAX = 40           # players per section in the second group
# the only label shown is a verdict the site states itself; buy / sell guessed from wording was wrong too often
# ("selling him could prove premature" read as sell, "keep him at the club" as keep)
VERDICT = re.compile(r"\bverdict\s*[:\u2013-]\s*(buy|sell|hold|keep|avoid)\b", re.I)
# no subject of its own ("He is top, only Calvert-Lewin beats him"), a question heading, an ownership table row
_NOT_HIS = re.compile(r"^\W*(?:(?:He|His|She|They|Their|Only|Of his|One of those)\b|Q\s*:)|% TSB|opposite could be said|bettered by|\bbeat(?:s|en)? (?:him|that)\b|(?:defender|midfielder|forward|player|goalkeeper) with more\b|\bdiscuss the fitness\b|\b(?:image|graphic|table|chart) below\b", re.I)
_WORDS = re.compile(r"\W+")


def _listed_injury(c, i, text):
    """True for "Mateta (hamstring), Riad (knee) remain out": the injury in brackets after his own name, so a list is still about him."""
    t = nd._fold(text)
    return nd.mentions(c, i, text) and any(re.search(rf"(?<![\w-]){re.escape(k)}\s*\((?!£)[a-z][a-z ,/-]+\)", t) for k in nd._name_keys(c.els[i]))


def _line(c, i, f, listed=False):
    text = nd.usable_fact(c, i, f.get("text")) or (nd._clean_fact(f.get("text")) if listed and _listed_injury(c, i, f.get("text")) else None)
    if not text or not f.get("url"):
        return None
    return {"text": nd._clip(text, 260), "source": f.get("source") or "", "url": f["url"]}


def _row(c, i, key="", lines=()):
    return {"id": i, "name": c.els[i]["web_name"], "club": c.club[i], "key": key, "lines": list(lines)}


def _owned(c, i):
    try:
        return float(c.els[i].get("selected_by_percent") or 0)
    except (TypeError, ValueError):
        return 0.0


def injuries(c, themes, mine):
    """{id: row} from the line-ups page and the injury sentences. "Not starting" is listed for your squad only: for everybody else it
    would be every substitute in the league."""
    rows, L = {}, (themes or {}).get("lineups") or {}
    for club, b in ((L.get("clubs") or {}) if L.get("gw") == c.gw else {}).items():
        src = {"source": f"{L.get('source') or 'Scout'} predicted line-ups", "url": L.get("url") or ""}
        found = {}
        for i in mine:
            if c.club[i] == club and i not in (b.get("xi") or []):
                found[i] = ("Not starting", "Left out of the predicted XI.")
        for i, pct in (b.get("doubt") or {}).items():
            found[int(i)] = (f"{pct}% fit" if pct is not None else "Doubt", "Listed as a doubt.")
        found.update({i: ("Out", "Listed as out.") for i in b.get("out") or []})
        found.update({i: ("Banned", "Listed as banned.") for i in b.get("banned") or []})
        for i, (key, why) in found.items():
            if i in c.els:
                rows[i] = _row(c, i, key, [dict(src, text=why + (f" Updated {b['updated']}." if b.get("updated") else ""))])
    for f in (themes or {}).get("fitness") or []:
        i = f.get("id")
        line = _line(c, i, f, listed=True) if i in c.els else None
        if line:
            rows.setdefault(i, _row(c, i))["lines"].insert(0, line)       # the sentence says more than "Listed as out"
    return rows


def said(c, themes, exa, skip=()):
    """{id: row} of what the sites say. `skip`: sentences already shown under injuries."""
    rows = {}
    for p in (themes or {}).get("players") or []:
        i = p.get("id")
        if i not in c.els:
            continue
        lines, seen, views = [], set(skip), {}
        for f in p.get("lines") or []:
            line = _line(c, i, f)
            k = _WORDS.sub("", nd._fold(line["text"]))[:80] if line else None
            if not line or k in seen or _NOT_HIS.search(line["text"]) or len(lines) >= LINES_MAX:
                continue
            seen.add(k)
            lines.append(line)
            v = VERDICT.search(line["text"])
            if v:
                views[line["source"]] = v.group(1).lower()
        if lines:
            lines.sort(key=lambda l: not VERDICT.search(l["text"]))        # the site's own verdict first
            rows[i] = dict(_row(c, i, "", lines), sites=len(p.get("sites") or []), views=[{"site": s, "view": views[s]} for s in sorted(views)])
    for i, p in nd.exa_press(c, exa).items():
        rows.setdefault(i, dict(_row(c, i), views=[], sites=1))["lines"].insert(0, {"text": p["text"], "source": p["source"], "url": p["url"], "date": p["published"]})
    return rows


def merged(rows):
    """One row per sentence: "McBurnie, Morita and Targett remain out" is one piece of news, not three."""
    out, at = [], {}
    for r in rows:
        k = r["lines"][0]["text"]
        if not r["key"] and len(r["lines"]) == 1 and k in at:
            at[k]["name"] += ", " + r["name"]
            at[k]["club"] = at[k]["club"] if r["club"] in at[k]["club"].split(" / ") else at[k]["club"] + " / " + r["club"]
            continue
        r = dict(r)
        if not r["key"] and len(r["lines"]) == 1:
            at[k] = r
        out.append(r)
    return out


def load_themes(root, themes):
    """news.js themes plus the per-player sentences of the SAME scrape (news_players.json); a file from another scrape is not used."""
    try:
        p = json.loads((root / "news_players.json").read_text())
    except (OSError, ValueError):
        p = {}
    same = p.get("generated_at") and p.get("generated_at") == (themes or {}).get("generated_at")
    return dict(themes or {}, players=p["players"] if same else [])


def build(boot, data, themes=None, exa=None, now=None):
    try:
        return _build(boot, data, themes or {}, exa, now)
    except Exception as ex:
        return {"error": f"{type(ex).__name__}: {str(ex)[:160]}"}


def _build(boot, data, themes, exa, now):
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    c = nd._Ctx(boot, data, {}, now)
    mine = [i for i in (c.data.get("plan") or {}).get("squad_ids") or [] if i in c.els]
    gen = nd._utc(themes.get("generated_at"))
    fresh = bool(gen and gen >= c.cutoff)
    if not fresh:
        themes = {}
    inj = injuries(c, themes, mine)
    shown = {_WORDS.sub("", nd._fold(l["text"]))[:80] for r in inj.values() for l in r["lines"]}
    say = said(c, themes, exa, shown)
    order_inj = sorted(inj, key=lambda i: (-_owned(c, i), i))
    order_say = sorted(say, key=lambda i: (-len(say[i]["views"]), -say[i]["sites"], -len(say[i]["lines"]), -_owned(c, i), i))
    L, own = themes.get("lineups") or {}, set(mine)
    clubs = (L.get("clubs") or {}) if L.get("gw") == c.gw else {}
    covered = [i for i in mine if c.club[i] in clubs]
    note = (f"{sum(i in (clubs[c.club[i]].get('xi') or []) for i in covered)} of {len(covered)} start in Scout's predicted line-ups." if covered
            else f"Scout has not updated its predicted line-ups for GW{c.gw} yet." if L.get("read") else "")
    pick = lambda order, rows, squad: [rows[i] for i in order if (i in own) == squad][:None if squad else OTHERS_MAX]
    groups = {k: {"injuries": merged(pick(order_inj, inj, k == "squad")), "said": pick(order_say, say, k == "squad")} for k in ("squad", "others")}
    return {"gw": c.gw, "fresh": fresh, "scraped_et": nd.et_text(gen) if gen else "", "last_deadline_et": nd.et_text(nd.last_deadline(boot, now)),
            "lineup_note": note, "groups": groups}
