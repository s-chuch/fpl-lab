"""Injury and line-up news that one site is enough for (display only: it never changes expected points).

Two sources, both saved in news.js by news_scrape.py and shown under Intel > News by news_digest.py:
  * Fantasy Football Scout's public predicted line-ups page (one request per run): predicted XI, out, doubts, banned and a short
    team-news paragraph per club. The page keeps the PREVIOUS gameweek's line-ups for days, so a club counts only when its listed
    next match is that club's fixture in the gameweek being planned. Starters are matched on the FPL player code in the photo
    link; names in the out / doubt / banned lists are matched inside the club and dropped when unclear.
  * injury sentences from the scraped articles, from any single site (build_themes drops a player only one site mentions)."""
from __future__ import annotations
import html as _html, re

import fpl_common as fc

URL = "https://www.fantasyfootballscout.co.uk/team-news"
SOURCE = "Scout"
MIN_CLUBS = 15            # fewer blocks than this means the page layout changed: use nothing
MAX_REPORTS = 200         # a busy week has about 60; the cap only stops a runaway file
# injury words only. Bans are left to FPL, which flags them itself: "Kerkez is suspended" in a match report is about the match
# just played, so an unflagged player has served it. Also: "benched" and "rotation" say what happened in the last match, not who is hurt
FITNESS = r"\b(?:injur\w*|doubt\w*|knock|fitness|illness|unwell|ruled out|miss(?:es|ed)? out|sidelined|limped|hamstring|hobbled|scan|surgery)\b"

# the sentence says he is all right now
ALL_CLEAR = re.compile(r"\b(?:is|are|was) (?:fine|fit|available)\b|\binjury-free\b|\bfit again\b|\bfully fit\b|\bnow return\b|\breturns? from\b", re.I)

# "we discuss the fitness of ...": says there is news, not what it is
TEASER = re.compile(r"\bwe (?:also |will |'ll )*(?:discuss|assess|look at|cover|analyse|round up)\b", re.I)
# "Toney's suspension means I'll start Dominguez": the absence belongs to the name with the 's
OWNER = re.compile(r"([A-Z][\w-]+)'s? (?:\w+ )?(?:injury|injuries|suspension|absence|illness|knock|ban)\b")


def _text(s):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _tokens(s):
    return re.findall(r"[a-z0-9]+", fc.norm_keep_case(s or "").lower().translate(str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ı": "i"})))


def parse(page):
    """[{code, opp, home, xi: [FPL player codes], out: [names], doubt: [(name, pct)], banned: [names], notes, updated}] per club."""
    names = {_text(n).lower(): c for c, n in re.findall(r'<option value="(\w{3})"[^>]*>([^<]+)</option>', page or "") if c != "all"}
    out = []
    for b in re.split(r'<li class="team-news-item"', page or "")[1:]:
        code = re.search(r'data-team-code="(\w+)"', b)
        nxt = re.search(r"Next Match:\s*</strong>\s*([^<(]+?)\s*\(([HA])\)", b)
        opp = names.get(_text(nxt.group(1)).lower()) if nxt else None
        if not code or not opp:
            continue
        def listed(label):
            m = re.search(rf"(?is)<strong>\s*{label}:?\s*</strong>(.*?)(?=<strong>|<!--)", b)
            items = [_text(x) for x in re.findall(r"(?is)<li[^>]*>(.*?)</li>", m.group(1))] if m else []
            got = []
            for x in items:
                pct = re.search(r"(\d{1,3})\s*%", x)
                name = re.sub(r"\(?\d{1,3}\s*%\)?", "", x).strip()
                if name:
                    got.append((name, int(pct.group(1)) if pct else None))
            return got
        notes = re.search(r"(?is)<strong>\s*Latest News:?\s*</strong>(.*?)</li>", b)
        upd = re.search(r"Last Updated\s+([^<]+)", b)
        out.append({"code": code.group(1).upper(), "opp": opp.upper(), "home": nxt.group(2) == "H",
                    "xi": [int(x) for x in re.findall(r"photos/players/\w+/p?(\d+)\.png[^>]*alt=\"Avatar of", b)],
                    "out": [n for n, _p in listed("Out")], "doubt": listed("Doubts"), "banned": [n for n, _p in listed("Banned")],
                    "notes": "\n".join(t for t in map(_text, re.split(r"(?i)</p>|<br[^>]*>", notes.group(1))) if t) if notes else "", "updated": _text(upd.group(1)) if upd else ""})
    return out


def _find(name, players):
    """FPL id of `name` among one club's players, or None when nobody or more than one fits."""
    want = _tokens(name)
    if not want:
        return None
    exact = [e["id"] for e in players if _tokens(e.get("web_name")) == want]
    if len(exact) == 1:
        return exact[0]
    hits = [e["id"] for e in players if set(want) <= set(_tokens(f"{e.get('first_name')} {e.get('second_name')} {e.get('web_name')}"))]
    return hits[0] if len(hits) == 1 else None


def fixture_pairs(boot, fixtures, gw):
    """{(club, opponent, home)} for one gameweek."""
    short = {t["id"]: t["short_name"] for t in boot["teams"]}
    out = set()
    for f in fixtures or []:
        if f.get("event") == gw:
            out |= {(short[f["team_h"]], short[f["team_a"]], True), (short[f["team_a"]], short[f["team_h"]], False)}
    return out


def lineups(clubs, boot, fixtures, gw):
    """{club: {xi, out, banned: [ids], doubt: {id: pct}, updated, notes}} for the clubs whose page is about `gw`; {} for a page that
    does not look right."""
    if len(clubs) < MIN_CLUBS:
        return {}
    pairs, short = fixture_pairs(boot, fixtures, gw), {t["id"]: t["short_name"] for t in boot["teams"]}
    squads = {}
    for e in boot["elements"]:
        squads.setdefault(short.get(e["team"]), []).append(e)
    out = {}
    for c in clubs:
        players = squads.get(c["code"]) or []
        by_code = {e.get("code"): e["id"] for e in players}
        xi = [by_code[x] for x in c["xi"] if x in by_code]
        if (c["code"], c["opp"], c["home"]) not in pairs or len(xi) != 11:      # last gameweek's page, or a broken XI
            continue
        ids = lambda names: [i for i in (_find(n, players) for n in names) if i]
        out[c["code"]] = {"xi": xi, "out": ids(c["out"]), "banned": ids(c["banned"]),
                          "doubt": {str(i): p for i, p in ((_find(n, players), p) for n, p in c["doubt"]) if i},
                          "updated": c["updated"], "notes": c["notes"]}
    return out


def fitness_reports(blobs, player_index, gw=None):
    """[{id, player, club, text, source, url, title, sites}] one line per player who any site says is hurt or doubtful:
    the most informative sentence that is about him (sentence_stance rules), headlines last."""
    everything = "\n".join(fc.norm_keep_case(t) for t in blobs.values())
    here = [p for p in player_index if p["match"] in everything]
    names, best = fc.names_regex(here), {}
    for source, raw in blobs.items():
        for url, title, sents in fc._sentences_of(raw):
            for sent, plain in sents:
                if not re.search(FITNESS, plain, re.I) or ALL_CLEAR.search(sent) or TEASER.search(plain) or fc._BOILERPLATE.search(sent) or len(sent) > 400 or fc.names_old_gameweek(sent, gw):
                    continue
                owner = OWNER.search(plain)
                for p in here:
                    if owner and owner.group(1).lower() not in _tokens(p["match"]):
                        continue
                    if not fc._name_re(p["match"]).search(plain) or not fc.sentence_stance(sent, p["match"], names, {"risk": FITNESS}):
                        continue
                    rec = best.setdefault(p["id"], {"id": p["id"], "player": p["web_name"], "club": p["club"], "sites": set(), "rank": None})
                    rec["sites"].add(source)
                    rank = (sent.strip() == title.strip() or sent.strip().endswith("?"), len(fc._groups(plain, p["match"], names)), len(sent))
                    if rec["rank"] is None or rank < rec["rank"]:
                        rec.update(rank=rank, text=sent, source=source, url=url, title=title[:120])
    out = [dict({k: v for k, v in r.items() if k != "rank"}, sites=sorted(r["sites"])) for r in best.values() if not r["rank"][0]]
    return sorted(out, key=lambda r: (-len(r["sites"]), r["player"]))[:MAX_REPORTS]


def collect(blobs, player_index, gw, fetch, get=fc.get):
    """(lineups block or None, fitness reports) for news.js. The current clubs' notes are read as one more Scout article. Never raises."""
    block = None
    try:
        boot = get("https://fantasy.premierleague.com/api/bootstrap-static/")
        clubs = parse(fetch(URL))
        got = lineups(clubs, boot, get(f"https://fantasy.premierleague.com/api/fixtures/?event={int(gw)}"), int(gw))
        if len(clubs) >= MIN_CLUBS:
            notes = [n for n in (c.pop("notes") for c in got.values()) if n]
            block = {"gw": int(gw), "url": URL, "source": SOURCE, "clubs": got, "read": len(clubs)}
            if notes:
                blobs = dict(blobs)
                blobs[SOURCE] = blobs.get(SOURCE, "") + "".join(f"{fc.ARTICLE_SEP}\x02{URL}\x03Predicted line-ups\x02{n}" for n in notes)
        print(f"team_news.py: {len(clubs)} club(s) on Scout's line-ups page, {len(got)} about GW{gw}")
    except Exception as ex:
        print(f"team_news.py: line-ups skipped: {type(ex).__name__}: {str(ex)[:120]}")
    try:
        reports = fitness_reports(blobs, player_index, gw)
    except Exception as ex:
        print(f"team_news.py: fitness reports skipped: {type(ex).__name__}: {str(ex)[:120]}")
        reports = []
    print(f"team_news.py: {len(reports)} player(s) with an injury line")
    return block, reports
