"""Shared helpers for the refresh/scrape scripts: a retrying JSON GET, ISO date
parsing, the planning-GW/cutoff window used to line up scrape themes with the
live gameweek, the `window.X = {...};` data-file loader, and the player-mention
trend discovery used by news_scrape.py so a name only has
to actually be talked about somewhere to surface as a theme — never a fixed,
hand-maintained watchlist."""
from __future__ import annotations
import http.client, json, logging, re, sys, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from functools import lru_cache

def get_logger(tag):
    """One logger per script, printing `[tag] LEVEL: message` to stderr (the format the Actions logs have always had)."""
    lg = logging.getLogger(tag)
    if not lg.handlers:
        h = logging.StreamHandler(sys.stderr)
        h.setFormatter(logging.Formatter("[%(name)s] %(levelname)s: %(message)s"))
        lg.addHandler(h)
        lg.setLevel(logging.INFO)
        lg.propagate = False
    return lg


_log = get_logger("fpl_common.py")

USER_AGENT = "ShaalandFPLLab/1.0"


_local = threading.local()


def _connection(host, timeout):
    """One keep-alive HTTPS connection per host per thread, so a run of ~70 requests pays for the TLS
    handshake once instead of every time."""
    conns = getattr(_local, "conns", None)
    if conns is None:
        conns = _local.conns = {}
    c = conns.get(host)
    if c is None:
        c = conns[host] = http.client.HTTPSConnection(host, timeout=timeout)
    return c


def _drop(host):
    c = getattr(_local, "conns", {}).pop(host, None)
    if c is not None:
        try:
            c.close()
        except Exception:
            pass


def _get_urllib(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def get(url, timeout=20, retries=3, backoff=1.5):
    """GET url as JSON over a reused connection. Transient failures (timeouts, dropped connections,
    5xx, 429, bad JSON) are retried with exponential backoff; any other 4xx (e.g. the expected 404 for a
    gameweek that has not locked yet) is raised straight away - retrying cannot change the answer."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https":
        return _get_urllib(url, timeout)
    path = parts.path + (("?" + parts.query) if parts.query else "")
    last_err = None
    for attempt in range(retries):
        try:
            conn = _connection(parts.netloc, timeout)
            conn.request("GET", path, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
            resp = conn.getresponse()
            body = resp.read()
            if resp.status in (301, 302, 303, 307, 308):
                _drop(parts.netloc)
                return _get_urllib(url, timeout)   # let urllib follow the redirect
            if resp.status >= 400:
                err = urllib.error.HTTPError(url, resp.status, resp.reason, resp.headers, None)
                if resp.status < 500 and resp.status != 429:
                    raise err
                raise _Transient(err)
            return json.loads(body.decode())
        except urllib.error.HTTPError as e:
            raise e                                 # a non-retryable 4xx
        except (OSError, http.client.HTTPException, json.JSONDecodeError, _Transient) as e:
            _drop(parts.netloc)
            last_err = e.args[0] if isinstance(e, _Transient) else e
            if attempt < retries - 1:
                _log.info(f"get() retry {attempt + 1}/{retries - 1} after {last_err} — {url}")
                time.sleep(backoff ** attempt)
    raise last_err


class _Transient(Exception):
    pass


def parse_iso(raw):
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def event_window(prev=None):
    """Return (planning_gw, cutoff).

    planning_gw = first event whose deadline has *not* passed (next open GW).
    After GW N locks, themes target GW N+1 even if GW N matches are still unfinished.
    cutoff = deadline of the latest locked GW (or last finished), so in-window articles
    are those published after the previous GW locked.
    """
    gw = (prev or {}).get("gw")
    cutoff = None
    try:
        boot = get("https://fantasy.premierleague.com/api/bootstrap-static/")
        events = sorted(boot["events"], key=lambda e: e["id"])
        now = datetime.now(timezone.utc)
        locked, open_ev = [], []
        for e in events:
            dl = parse_iso(e.get("deadline_time") or "")
            if dl and now >= dl:
                locked.append(e)
            elif dl and now < dl:
                open_ev.append(e)
            elif not dl and not e.get("finished"):
                open_ev.append(e)
        if open_ev:
            gw = open_ev[0]["id"]
        else:
            unfinished = [e for e in events if not e.get("finished")]
            if unfinished:
                gw = unfinished[0]["id"]
            elif any(e.get("is_current") or e.get("is_next") for e in events):
                cur = next(e for e in events if e.get("is_current") or e.get("is_next"))
                gw = cur["id"]
        # Cutoff = most recently locked GW deadline (picks public); else last finished
        if locked:
            cutoff = parse_iso(locked[-1].get("deadline_time") or "")
        else:
            finished = [e for e in events if e.get("finished")]
            if finished:
                cutoff = parse_iso(finished[-1].get("deadline_time") or "")
            elif gw:
                prev_ev = [e for e in events if e["id"] < int(gw)]
                if prev_ev:
                    cutoff = parse_iso(prev_ev[-1].get("deadline_time") or "")
    except Exception as e:
        if cutoff is None:
            # Bootstrap failed: don't silently leave cutoff=None (every dated article
            # would count as new). Reuse the previous run's cutoff when we have one.
            prev_cut = parse_iso(((prev or {}).get("cutoff") or "").replace(" UTC", "+00:00").replace(" ", "T", 1))
            if prev_cut:
                cutoff = prev_cut
                _log.warning(f"event_window bootstrap failed ({e}) — reusing previous cutoff {prev['cutoff']}")
            else:
                _log.warning(f"event_window bootstrap failed ({e}) and no previous cutoff — every dated article will count as new")
    return gw, cutoff


def load_js_object(path):
    """Parse the JSON object embedded in a `window.X = {...};` data file.
    {} only for a missing (or blank) file; a corrupt/merge-conflicted file raises
    ValueError so callers fail loudly instead of rebuilding and overwriting it."""
    if not path.exists():
        return {}
    raw = path.read_text()
    if not raw.strip():
        return {}
    s, e = raw.find("{"), raw.rfind("}")
    if s == -1 or e == -1:
        raise ValueError(f"{path.name}: no JSON object found (corrupt or merge-conflicted?)")
    try:
        return json.loads(raw[s:e + 1])
    except Exception as ex:
        raise ValueError(f"{path.name}: cannot parse embedded JSON ({ex}) — fix or restore the file") from ex


# --- Trend discovery for news_scrape.py (article text)
# (tweet text) so "who's being talked about" is discovered once, the same way,
# from whatever source text each scraper hands it. ---

_APOSTROPHES = str.maketrans({c: "'" for c in "\u2019\u2018\u02bc\u00b4\uff07"})


def straight(s):
    """Typographic apostrophes -> plain ones. Every site writes "wouldn\u2019t", so a rule looking for "n't" never saw a negation."""
    return (s or "").translate(_APOSTROPHES)


@lru_cache(maxsize=16384)
def norm_keep_case(s):
    """Strip accents (Groß->Gross, João->Joao) and straighten apostrophes but keep case, for name and cue matching."""
    s = straight(s).replace("ß", "ss")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def load_player_index(boot=None):
    """Every current FPL player, keyed for matching against raw (case-preserved) source text, so a scraper
    discovers whichever names are actually trending instead of checking a hand-kept watchlist.

    Matching is by name AND club-safe rules, because surnames collide:
      * a name written with an initial ("B.Fernandes") is also matched by its surname alone, since that is how
        articles write it;
      * when several players share a match key (Fernandes: Mateus 0.7% owned, Bruno 34%), the more-owned player
        wins - an article that says "Fernandes" almost always means him;
      * a key that is also the first name of two or more players ("David", "James") is matched only as the
        full "First Surname" form, so the bare word does not turn into a player;
      * every player is also matchable by his full name, which is unambiguous.
    Single-word keys under 5 letters are skipped (Cash, King, Cole... clash with ordinary words).
    Each entry carries ownership, status and transfer momentum so themes can be sanity-checked against FPL.

    Pass an already-fetched `boot` (bootstrap-static response) to avoid a second network round-trip."""
    boot = boot or get("https://fantasy.premierleague.com/api/bootstrap-static/")
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    first_counts = {}
    for el in boot["elements"]:
        fn = norm_keep_case((el.get("first_name") or "").strip()).lower()
        if fn:
            first_counts[fn] = first_counts.get(fn, 0) + 1
    def owned(el):
        try:
            return float(el.get("selected_by_percent") or 0)
        except (TypeError, ValueError):
            return 0.0
    def info(el, key):
        net = int(el.get("transfers_in_event") or 0) - int(el.get("transfers_out_event") or 0)
        return {"id": el["id"], "web_name": (el.get("web_name") or "").strip(), "club": teams.get(el["team"], ""), "match": key,
                "owned": owned(el), "status": el.get("status") or "a", "chance": el.get("chance_of_playing_next_round"), "net_transfers": net}
    keys = {}                     # lower-case match key -> {element id: (key as written, element)}
    def add(key, el):
        if not key:
            return
        keys.setdefault(key.lower(), {})[el["id"]] = (key, el)
    for el in boot["elements"]:
        name = (el.get("web_name") or "").strip()
        if not name:
            continue
        match = norm_keep_case(name)
        # web_name: plain, short single words skipped; a first-name clash is matched only in full
        single = " " not in name and "-" not in name
        first = norm_keep_case((el.get("first_name") or "").strip())
        common_first = first_counts.get(match.lower(), 0) >= 2 and single
        if not (single and len(name) < 5) and not common_first:
            add(match, el)
        if "." in name:                                  # "B.Fernandes" is written "Fernandes" in articles
            sur = match.split(".", 1)[1].strip()
            if len(sur) >= 5 or " " in sur or "-" in sur:
                add(sur, el)
        second = norm_keep_case((el.get("second_name") or "").strip())
        if first and second:
            add(f"{first} {second}", el)
            add(f"{first.split()[0]} {second.split()[-1]}", el)       # "Bruno Fernandes" for Bruno Miguel Borges Fernandes
        if first and match and not match.startswith(first) and single and not common_first and len(match) >= 5:
            add(f"{first} {match}", el)
        elif first and common_first:
            add(f"{first} {match}", el)
    idx, used = [], set()
    for lk, group in keys.items():
        key, el = max(group.values(), key=lambda v: (owned(v[1]), int(v[1].get("minutes") or 0)))
        entry = info(el, key)
        if (entry["id"], lk) in used:
            continue
        used.add((entry["id"], lk))
        idx.append(entry)
    return idx


QUALIFIER_PATTERNS = [
    ("captain talk", r"captain"),
    ("transfer target", r"transfer in|bring (?:him|her)? ?in|priority (?:buy|pick)|target for"),
    ("injury/doubt", r"\b(?:doubt|injury|injured|knock|fitness|illness)\b"),
    ("differential", r"differential|under[- ]?owned|low[- ]?owned"),
    ("fade/sell", r"\bfade\b|sell (?:him|her)?\b"),
    ("rotation risk", r"champions league|europa (?:league|conference)|conference league|uefa|carabao cup|efl cup|fa cup|rotat(?:e|ed|ion)|midweek (?:trip|clash|tie|game|fixture)|squad rotation|rested (?:him|her)?|managed minutes"),
]

ARTICLE_SEP = "\x00"  # joins separate items in a source's blob; never occurs in real text


def _name_re(key):
    """A player's name as a whole token: not inside a longer word or a hyphenated name (so "White" does not match
    "Gibbs-White")."""
    return re.compile(rf"(?<![\w-]){re.escape(key)}(?![\w-])")


_HEADER = re.compile(r"^\x02(.*?)\x03(.*?)\x02", re.S)


def items_of(raw_text):
    """[(url, title, body)] for each article segment of a source blob (url/title are "" for segments without a header,
    e.g. the repeated headlines)."""
    out = []
    for item in raw_text.split(ARTICLE_SEP):
        m = _HEADER.match(item)
        out.append((m.group(1), m.group(2), item[m.end():]) if m else ("", "", item))
    return out


def strip_headers(raw_text):
    return ARTICLE_SEP.join(body for _u, _t, body in items_of(raw_text))


# Market reports ("most sold midfielders", "most popular defender transfer in") say what the crowd did, not what the writer advises.
_MARKET_FACT = re.compile(r"\b(?:managers|owners|in droves|most[- ]sold|most[- ]bought|most[- ]popular|most[- ]transferred|sales|top 10|transfer combinations?)\b", re.I)
# "if in doubt, give Haaland the armband", "no doubt he knows where the net is": idioms, not an injury doubt
_DOUBT_IDIOM = re.compile(r"\b(?:if|when) (?:you(?:'re| are) |we(?:'re| are) |ever )?in doubt\b|\b(?:no|without(?: a| any)?|little|beyond(?: a)?|zero|any) doubts?\b", re.I)
# a player proving he is fit is good news, whatever injury word sits next to it
_POSITIVE_FITNESS = re.compile(r"\bback to (?:full )?fitness\b|\bprov(?:ed|es|ing) (?:his |her )?(?:full )?fitness\b|\bfully fit\b|\bpassed (?:a )?(?:late )?(?:fitness test|fit)\b|\bfit again\b|\bregained fitness\b", re.I)
# scraped table dumps: "Player fixtures Next 5 GWs", "Forward £ 6.8 m N.Jackson FUL ( H )"
_TABLE_DUMP = re.compile(r"\bNext \d+ GWs?\b|\b(?:Goalkeeper|Defender|Midfielder|Forward)s?\s+\u00a3\s?\d|\u00a3\s?\d+(?:\.\d)?\s?m\b[^.]{0,60}\(\s*[HA]\s*\)|(?:\(\s*[HA]\s*\)\s*\S+\s*){2,}", re.I)


def _risk_cue_ok(low, m):
    """A risk/injury cue match `m` in lower-cased `low` counts unless it is an idiom ("if in doubt") or the sentence is
    about the player proving his fitness."""
    if _POSITIVE_FITNESS.search(low):
        return False
    return not _DOUBT_IDIOM.search(low[max(0, m.start() - 22):m.end()])


def qualifiers_near(text, key, window=90):
    """Tags describing HOW a name is being talked about, from the words actually
    surrounding each mention (not a per-player hand-written script). The window is
    clipped at ARTICLE_SEP so a mention in one item can't pick up a qualifier from
    an unrelated sentence in the next item concatenated after it."""
    tags = set()
    for m in _name_re(key).finditer(text):
        left = text.rfind(ARTICLE_SEP, 0, m.start())
        left = 0 if left == -1 else left + 1
        right = text.find(ARTICLE_SEP, m.end())
        right = len(text) if right == -1 else right
        ctx = text[max(left, m.start() - window):min(right, m.end() + window)].lower()
        for tag, pat in QUALIFIER_PATTERNS:
            for cue in re.finditer(pat, ctx):
                if tag in ("fade/sell", "transfer target", "differential") and _MARKET_FACT.search(ctx[max(0, cue.start() - 60):cue.end() + 60]):
                    continue            # a market report, not advice
                if tag == "injury/doubt" and not _risk_cue_ok(ctx, cue):
                    continue
                tags.add(tag)
                break
    return tags


# Chip names are a fixed, closed vocabulary (FPL has exactly four chips), unlike
# player names — so hardcoding these specific words isn't the same problem as a
# hardcoded player watchlist. Kept separate from player-mention discovery below.
CONCEPT_PATTERNS = [
    ("wildcard", r"\bwildcard\b"),
    ("free hit", r"\bfree hit\b"),
]


def concept_themes(blobs, gw, unit="sites"):
    total = len(blobs)
    agreed, split = [], []
    for concept, pat in CONCEPT_PATTERNS:
        sources = sorted(s for s, text in blobs.items() if re.search(pat, text, re.I))
        if len(sources) < 2:
            continue  # a single mention is noise, not worth surfacing as an "emerging" theme
        item = {
            "text": f"GW{gw} coverage is talking about a {concept} window — mentioned by {len(sources)}/{total} {unit}.",
            "sources": sources,
        }
        (agreed if len(sources) >= 3 else split).append(item)
    return agreed, split


def sane_tags(tags, p):
    """Keyword tags come from words near a name, so check them against what FPL itself says: 'injury/doubt' only
    when FPL flags the player, 'differential' only for genuinely low ownership, 'fade/sell' not for a player
    being bought in bulk."""
    out = set(tags)
    if "injury/doubt" in out and p.get("status", "a") == "a" and p.get("chance") in (None, 100):
        out.discard("injury/doubt")
    if "differential" in out and (p.get("owned") or 0) >= 15:
        out.discard("differential")
    if "fade/sell" in out and (p.get("net_transfers") or 0) > 100000:
        out.discard("fade/sell")
    return out


# --- What the articles actually SAY about a player (not just that he is mentioned) ---------------------------
STANCE_PATTERNS = {
    "buy": r"\b(?:buy|buying|bring(?:ing)? (?:him|her) in|transfer(?:ring)? (?:him|her)? ?in|must[- ]have|essential|get (?:him|her) in|"
           r"great value|bargain|top pick|best (?:option|pick|buy)|in form|flying|recommend\w*|(?<!on )(?<!off )(?<!off-)(?<!the )target(?:s|ing)?|differential|priority)\b",
    "sell": r"\b(?:sell|selling|fade|fading|avoid(?! (?:a |an |another )?(?:booking|yellow|card|caution|suspension|ban|defeat|injury))|dump|move (?:him|her) on|overpriced|overrated|not worth|stay away|get rid|offload|bin)\b",
    "hold": r"\b(?:keep(?! (?:(?:a|another|any|more|their|his|\w+) )?clean)(?! (?:starting|playing|scoring|going|an eye|track|tabs))|hold(?! off)|stay put|sit tight|patient|stick with|roll(?:ing)? on)\b",
    "captain": r"\bcaptain(?:s|ed|ing|cy)?\b|\barmband\b",
    "risk": r"\b(?:injur\w*|doubt\w*|knock|fitness|rotat\w*|rested|benched|suspend\w*|illness|ruled out|fitness test)\b",
}
_NEGATION = re.compile(r"(?:\bnot|n't|\bnever|\bno)\s+(?!(?:only|just)\b)(?:\w+\s+){0,4}$", re.I)
# "even less chance of Haaland being rested": the risk word is being talked down
_UNLIKELY = re.compile(r"\b(?:less|little|no|low|minimal|small|slim) (?:chance|risk|danger|likelihood|threat) of\b[^.,;:]{0,40}$", re.I)

# "recovered from a calf injury", "back from injury": good news, unless the sentence says he is not there yet
_RECOVERED = re.compile(r"\b(?:back|recover\w*|return(?:s|ed|ing)?)\b[^.,;:]{0,45}\b(?:from|following|after)\s+(?:[\w-]+\s+){0,3}$", re.I)
_STILL_OUT = re.compile(r"\b(?:continues?|could|may|might|will|hopes?|hoping|yet|until|remain\w*|only just|poorly|set to|due to)\b", re.I)


# --- whose cue is it? One sentence often covers several players ("Calafiori benched, Wirtz starts") ---
_VERDICT = re.compile(r"\bverdict\s*[:\u2013\u2014-]\s*(?:strong |must[- ])?$", re.I)      # "BASH verdict: HOLD - ..." is about whoever the line names
CUE_REACH = 60            # characters (plus CLAUSE_COST per clause break) between a cue and the player it is about
RISK_REACH = 45           # tighter for fitness / rotation words, which cost points
CLAUSE_COST = 25
_CLAUSE = re.compile(r"[,;:\u2013\u2014?!]|\b(?:while|whereas|but|although|though)\b", re.I)
_PAREN = re.compile(r"\([^()]*\)")
# only list punctuation, "and" / "or" and other capitalised names ("Calafiori, Pedro + Tavernier": a bare "Pedro" is not a known key)
_JOINED = re.compile(r"^(?:[\s,+&/]+|and\b|or\b|[A-Z][\w'-]*)*$")


def names_regex(player_index):
    """One pattern for every player's match key (longest first), so a cue can be given to the player it stands next to."""
    keys = sorted({p["match"] for p in player_index or [] if p.get("match")}, key=len, reverse=True)
    return re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, keys)) + r")(?![\w-])") if keys else None


@lru_cache(maxsize=4096)
def _name_spans(plain, names):
    return tuple(m.span() for m in names.finditer(plain))


@lru_cache(maxsize=8192)
def _groups(plain, key, names):
    """[(start, end, is_key)] of the players named in `plain`; names joined only by commas / + / "and" form one group, since
    "Calafiori, Pedro + Tavernier benched" is about all three."""
    own = [m.span() for m in _name_re(key).finditer(plain)]
    spans = set(_name_spans(plain, names)) if names else set()
    spans |= {k for k in own if not any(a <= k[0] and k[1] <= b for a, b in spans)}
    out = []
    for a, b in sorted(spans):
        mine = any(a < y and x < b for x, y in own)
        if out and _JOINED.match(_PAREN.sub("", plain[out[-1][1]:a])):
            out[-1] = (out[-1][0], b, out[-1][2] or mine)
        else:
            out.append((a, b, mine))
    return out


_TEAM_WORD = re.compile(r"rotat|rested", re.I)      # usually about a team ("Hull will rotate their defenders"), so never the longer reach


def _is_about(plain, groups, start, end, reach):
    """True when the cue at plain[start:end] belongs to the key's group: the nearest group wins (a clause break counts as
    CLAUSE_COST characters, the player before the cue wins a tie) and it must be within `reach`."""
    best = None
    for a, b, mine in groups:
        if a <= start and end <= b:
            gap, after = "", 0
        elif b <= start:
            gap, after = plain[b:start], 0
        elif a >= end:
            gap, after = plain[end:a], 1
        else:
            gap, after = "", 0
        gap = _PAREN.sub("", gap)
        cost = (len(gap) + CLAUSE_COST * len(_CLAUSE.findall(gap)), after)
        if best is None or cost < best[0]:
            best = (cost, mine)
    return bool(best) and best[1] and best[0][0] <= reach * (2 if len(groups) == 1 and not _TEAM_WORD.match(plain[start:end]) else 1)      # nobody else it could be about
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


_BOILERPLATE = re.compile(r"coming soon|player profile|mini-league code|ultimate guide|sign up|subscribe|newsletter|cookie|free trial|related topics|unlock all|% off|start your|membership|discount|click on the image|promo", re.I)


def sentence_stance(sentence, key, names=None, patterns=None):
    """Stance tags for one sentence that contains the player: buy / sell / hold / captain / risk. 'not buy' flips to sell and
    'not sell' to hold; a negated captain or risk word is dropped. A cue counts only for the player it stands next to
    (`names` = names_regex of every player), so one player's news cannot leak to a neighbour in the same sentence."""
    plain = norm_keep_case(sentence)
    low = plain.lower()
    groups = _groups(plain, key, names)
    hits = {}
    for tag, pat in (patterns or STANCE_PATTERNS).items():
        for m in re.finditer(pat, low):
            before = low[max(0, m.start() - 60):m.start()]
            t = tag
            if _VERDICT.search(before):
                if not any(mine for _a, _b, mine in groups[:1]):
                    continue
            elif not _is_about(plain, groups, m.start(), m.end(), RISK_REACH if tag == "risk" else CUE_REACH):
                continue
            if tag in ("buy", "sell", "captain") and _MARKET_FACT.search(sentence):
                continue            # "100,000 managers sold him" reports what the market did, not what the writer advises
            if tag == "risk" and not _risk_cue_ok(low, m):
                continue
            if tag == "risk" and (_UNLIKELY.search(before) or (_RECOVERED.search(before) and not _STILL_OUT.search(low))):
                continue
            if _NEGATION.search(before):
                if tag in ("captain", "risk"):
                    continue
                t = {"buy": "sell", "sell": "hold", "hold": "sell"}[tag]
            hits[t] = hits.get(t, 0) + 1
    return hits


_LIST_OF_NAMES = re.compile(r"(?:[A-Z][\w.'\u2019-]+,\s+){2,}[A-Z]|(?:[A-Z][\w.'\u2019-]+ ){5,}[A-Z]")      # "De Cuyper, Pedro, Cherki, Gibbs-White": a roundup headline
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def _noisy(sent):
    """Lineup lists and round-up intros are not claims about one player: two or more emoji, or 'round-up'."""
    return len(_EMOJI.findall(sent)) >= 2 or re.search(r"round-?up", sent, re.I) is not None


_FEED_FOOTER = re.compile(r"\s*The post .*$", re.S)                            # WordPress feeds append "The post X appeared first on Y"


@lru_cache(maxsize=16)
def _sentences_of(raw_text):
    """[(url, title, [(sentence, accent-stripped sentence)])] for a source blob: split once, not once per player."""
    out = []
    for url, atitle, item in items_of(raw_text):
        sents = [_FEED_FOOTER.sub("", s).strip() for s in _SENT_SPLIT.split(item)]
        out.append((url, atitle, [(s, norm_keep_case(s)) for s in sents if len(s) >= 25]))
    return out


def stance_quotes(raw_text, key, names=None):
    """The sentences of `raw_text` that mention `key` and say something about him (a buy/sell/captain/risk cue
    that belongs to him, see sentence_stance).
    Roundup headlines that list several players ('A, B, C, D: buy, keep or sell?') are skipped: one verdict on a
    list is not a verdict on each name."""
    found, seen = [], set()
    pat = _name_re(key)
    for url, atitle, sents in _sentences_of(raw_text):
        for sent, plain in sents:
            if not pat.search(plain):
                continue
            if (_LIST_OF_NAMES.search(sent) or re.search(r"keep or sell|buy, hold or sell", sent, re.I)
                    or _BOILERPLATE.search(sent) or sent.count("\u00a3") >= 3 or _TABLE_DUMP.search(sent)):
                continue
            hits = sentence_stance(sent, key, names)
            if not hits:
                continue
            k = sent.lower()[:80]
            if k in seen:
                continue
            seen.add(k)
            found.append((sum(hits.values()), hits, sent, url, atitle))
    return [{"text": (sent[:230] + "...") if len(sent) > 230 else sent, "key": sent.lower()[:80], "stance": sorted(h), "n": n_,
             "url": u, "title": t} for n_, h, sent, u, t in found]


TOPICS = [
    ("fitness", r"\b(?:injur\w*|knock|doubt\w*|fitness|ruled out|suspend\w*|illness|hamstring|ankle|calf|groin|thigh|muscle|(?:return|back) from|miss(?:es|ed|ing)?\s+(?:\w+\s+){0,3}(?:match(?:es)?|games?|gameweeks?|gws?|weeks?|training|fixtures?|start))\b"),
    ("role", r"\b(?:penalt\w*|set[- ]pieces?|corners?|free[- ]kicks?|minutes|rotat\w*|rested|benched|bench|subbed?|wing[- ]?back|plays? (?:as|on|up)|starting (?:xi|eleven|lineup)|starter)\b"),
    ("fixture", r"\b(?:fixtures?|against|facing|faces?|vs\.?|home|away|double gameweek|blank gameweek|dgw|bgw|opponents?|run of)\b|\([HA]\)"),
    ("form", r"\b(?:xgi?|xa|goals?|assists?|shots?|big chances?|hauls?|clean sheets?|bonus|in form|form)\b"),
    ("price", r"\u00a3\s?\d|\b(?:price|rises?|falls?|owned|ownership|differential|template|transfers? (?:in|out)|bought|sold)\b"),
    ("captain", r"\bcaptain\w*\b|\barmband\b"),
]
TOPIC_ORDER = [t for t, _p in TOPICS]


_GW_MENTION = re.compile(r"\b(?:gw|gameweek)\s?(\d{1,2})(?:\s?[-\u2013]\s?(\d{1,2}))?\b", re.I)


def names_old_gameweek(sent, gw):
    """True when the sentence names gameweeks and every one of them (a range counts by its end) is before `gw`."""
    nums = [int(m.group(2) or m.group(1)) for m in _GW_MENTION.finditer(sent)]
    return bool(nums) and gw is not None and max(nums) < int(gw)


def fact_sentences(raw_text, key, window=110, gw=None, names=None):
    """Specific claims about a player: sentences that mention him with a concrete cue (fitness, role, fixture, form, price,
    captaincy), tagged by topic, with the article link and headline. Numbers and short sentences rank first."""
    out, seen = [], set()
    pat = _name_re(key)
    for url, atitle, sents in _sentences_of(raw_text):
        for sent, plain in sents:
            if not pat.search(plain):
                continue
            if (len(sent) < 30 or len(sent) > 400 or _noisy(sent) or _LIST_OF_NAMES.search(sent) or _BOILERPLATE.search(sent)
                    or re.search(r"keep or sell|buy, hold or sell", sent, re.I) or sent.count("\u00a3") >= 3
                    or _TABLE_DUMP.search(sent) or names_old_gameweek(sent, gw)):
                continue
            near = " ".join(plain[max(0, m.start() - window):m.end() + window] for m in pat.finditer(plain))
            topics = [t for t, p in TOPICS if re.search(p, near, re.I)]
            k = sent.lower()[:80]
            if not topics or k in seen:
                continue
            seen.add(k)
            score = (2 if re.search(r"\d", sent) else 0) + (1 if len(sent) < 200 else 0) - 0.5 * (len(topics) - 1)
            out.append({"topic": topics[0], "topics": topics, "tone": tone_of(sent, key, names), "text": (sent[:260] + "...") if len(sent) > 260 else sent, "url": url, "title": atitle[:120], "score": score, "key": k})
    return out


# --- Is a sentence good news, bad news or neutral for someone who owns (or wants) the player? -------------------------
_GOOD = re.compile(r"\b(?:great|excellent|easy|favourable|favorable|good|strong|superb|brilliant|flying|in form|in-form|must[- ]have|"
                   r"essential|bargain|value|differential|penalty taker|takes? penalties|on penalties|set[- ]pieces?|clean sheet|haul|brace|hat[- ]trick|"
                   r"(?<!have )scored|assist(?:s|ed)?|returns?|back (?:in|from)|available|fit again|passed (?:a )?fitness|cleared|starts?|nailed|safe|"
                   r"most[- ]captained|standout|top pick|best (?:option|pick|buy)|recommend\w*|target|priority|upgrade|bring (?:him )?in)\b", re.I)
_BAD = re.compile(r"\b(?:injur\w*|knock|doubt\w*|fitness test|ruled out|miss(?:es|ed|ing)?\s+(?:\w+\s+){0,3}(?:match(?:es)?|games?|gameweeks?|gws?|weeks?|training|fixtures?|start)|suspend\w*|ban(?:ned)?|illness|hamstring|ankle|calf|groin|"
                  r"rotat\w*|rested|benched|bench|dropped|out of the (?:team|squad)|sub(?:bed)? off|tough|difficult|hard|poor|struggl\w*|"
                  r"avoid|sell|fade|dump|overpriced|overrated|not worth|stay away|lacklustre|blank(?:ed|s)?|no returns?|dry|slump|price fall|"
                  r"unwanted|lowest|worst|risk(?:y)?|worry|(?:injury|fitness) concerns?)\b", re.I)
_FITNESS_WORD = re.compile(r"injur|knock|doubt|fitness|hamstring|ankle|calf|groin|illness", re.I)
TONE_REACH = 90
_TONE_NEG = re.compile(r"(?:\bnot|n't|\bnever|\bno|\bwithout(?! the\b))\s+(?:\w+\s+){0,2}$", re.I)


def tone_of(sentence, key=None, names=None):
    """'good' / 'bad' / 'neutral' from the cue words in a sentence. A negation just before a cue flips it ("not worth",
    "no injury"); mixed or cue-less sentences are neutral. Rule-based: it reads wording, not meaning.
    With `key` only the cues that belong to that player count (see _is_about)."""
    good = bad = 0
    low = norm_keep_case(sentence)
    groups = _groups(low, key, names) if key else None
    proved = _POSITIVE_FITNESS.search(low) is not None
    good += proved
    for pat, is_good in ((_GOOD, True), (_BAD, False)):
        for m in pat.finditer(low):
            if groups is not None and not _is_about(low, groups, m.start(), m.end(), TONE_REACH):
                continue
            if not is_good and _FITNESS_WORD.search(m.group(0)) and (proved or _DOUBT_IDIOM.search(low[max(0, m.start() - 22):m.end()])):
                continue            # "back to full fitness", "if in doubt": the injury word is not bad news here
            if not is_good and _UNLIKELY.search(low[max(0, m.start() - 60):m.start()]):
                continue            # "even less chance of Haaland being rested"
            flip = bool(_TONE_NEG.search(low[max(0, m.start() - 26):m.start()]))
            if is_good != flip:
                good += 1
            else:
                bad += 1
    if good and not bad:
        return "good"
    if bad and not good:
        return "bad"
    if good and bad:
        return "good" if good >= bad + 2 else ("bad" if bad >= good + 2 else "neutral")
    return "neutral"


def mention_sentences(raw_text, key, limit=6):
    """Sentences that mention `key` (cue or not), for a language-model read: roundup lists and boilerplate dropped."""
    out, seen = [], set()
    pat = _name_re(key)
    for _u, _t, sents in _sentences_of(raw_text):
        for sent, plain in sents:
            if not pat.search(plain) or _BOILERPLATE.search(sent) or sent.count("\u00a3") >= 3:
                continue
            k = sent.lower()[:80]
            if k in seen:
                continue
            seen.add(k)
            out.append((len(_LIST_OF_NAMES.findall(sent)), sent))
    out.sort(key=lambda t: t[0])              # single-subject sentences first, list-like ones last
    return [(s[:300] + "...") if len(s) > 300 else s for _n, s in out[:limit]]


def stance_verdict(counts):
    """One-line read of the counts: what the coverage is leaning towards."""
    b, se, c, r = (counts.get(k, 0) for k in ("buy", "sell", "captain", "risk"))
    h = counts.get("hold", 0)
    if r >= 2 and r >= max(b, se):
        return "Fitness or rotation doubts"
    if b and se and abs(b - se) <= 1:
        return "Mixed: some say buy, some say sell"
    if se > b:
        return "Leaning sell / avoid"
    if c >= 2 and c >= b:
        return "Captain candidate"
    if b:
        return "Leaning buy"
    if h:
        return "Leaning keep / hold"
    return "Mentioned, no clear view"


VERDICT_TAG = {"Leaning buy": "buy", "Leaning sell / avoid": "sell", "Captain candidate": "captain", "Leaning keep / hold": "hold",
               "Fitness or rotation doubts": "risk"}


def site_verdict(sents):
    """(verdict, [sites that back it]) from the stance sentences ({"source", "stance"}). Sites vote once each, so one long
    article cannot outvote the rest; when the votes give no view (one site alone writing about an injury) the sentence
    counts decide, and the short site list says how thin that is."""
    votes, counts = {}, {}
    for q in sents:
        for t in q["stance"]:
            votes.setdefault(t, set()).add(q["source"])
            counts[t] = counts.get(t, 0) + 1
    verdict = stance_verdict({t: len(s) for t, s in votes.items()})
    if verdict.startswith("Mentioned"):
        verdict = stance_verdict(counts)
    return verdict, sorted(votes.get(VERDICT_TAG.get(verdict), ()))


def overall_tone(facts):
    """Overall read of a player's news: good / bad / mixed (both) / neutral, from the toned facts."""
    g = sum(1 for f in facts if f.get("tone") == "good")
    b = sum(1 for f in facts if f.get("tone") == "bad")
    if g and b:
        return "mixed" if abs(g - b) <= 1 else ("good" if g > b else "bad")
    return "good" if g else ("bad" if b else "neutral")


REPORT_LINES = 14      # enough for every site to be represented, so news_page can tell where they agree


def player_reports(rec):
    """What the sites wrote about one player, for Intel > News: the sites' best sentences (advice first, with its stance,
    then facts by topic), without headlines. Every player, whatever the number of sites."""
    lines = []
    facts = sorted(rec["facts"].values(), key=lambda f: (f["topic"] == "price", f["tone"] == "neutral", -f["score"]))
    for q in sorted(rec["sent"].values(), key=lambda q: -q["n"]) + facts:
        t = q["text"].strip()
        if t != (q.get("title") or "").strip() and t not in [x["text"] for x in lines]:
            lines.append({"text": t[:400], "source": q["source"], "url": q.get("url", ""), "stance": q.get("stance") or []})
    return {"id": rec["p"]["id"], "player": rec["name"], "club": rec["club"], "sites": sorted(rec["sources"]), "lines": lines[:REPORT_LINES]}


def build_themes(blobs, gw, player_index, unit="sites", checked=None, every=None):
    """Discover which players are actually mentioned across the given per-source
    text blobs, instead of checking a fixed list of names someone hand-picked in
    advance. 3+ sources = agreed (matches the "Agreed = 3+ ..." note in the UI).
    `unit` labels what a "source" is in the generated text (sites for news,
    accounts for X). `every`: a list that receives player_reports() for every player, single-site ones included."""
    total = len(blobs)
    mentions = {}
    everything = "\n".join(norm_keep_case(t) for t in blobs.values())
    names = names_regex([p for p in player_index if p["match"] in everything])      # only the players written about: ~700 names per sentence is slow
    for source, raw_text in blobs.items():
        text = norm_keep_case(strip_headers(raw_text))  # match accent-stripped key against accent-stripped text
        for p in player_index:
            if not _name_re(p['match']).search(text):
                continue
            rec = mentions.setdefault(p["id"], {"name": p["web_name"], "club": p["club"], "sources": set(), "tags": set(), "p": p, "sent": {}, "ex": {}, "facts": {}})
            rec["sources"].add(source)
            rec["tags"] |= qualifiers_near(text, p["match"])
            rec["ex"][source] = rec["ex"].get(source, []) + [t for t in mention_sentences(raw_text, p["match"], 4) if t not in rec["ex"].get(source, [])]
            for q in stance_quotes(raw_text, p["match"], names):
                rec["sent"].setdefault((source, q["key"]), {"source": source, **q})      # one record per sentence, however many aliases hit it
            for fct in fact_sentences(raw_text, p["match"], gw=gw, names=names):
                rec["facts"].setdefault((source, fct["key"]), {"source": source, **fct})
    agreed, split = [], []
    for rec in sorted(mentions.values(), key=lambda r: (-len(r["sources"]), r["name"], r["p"]["id"])):
        name = rec["name"]
        n = len(rec["sources"])
        if every is not None:
            every.append(player_reports(rec))
        if n < 2:
            continue  # a single mention is noise, not worth surfacing as an "emerging" theme
        rec["tags"] = sane_tags(rec["tags"], rec["p"])
        club = f" ({rec['club']})" if rec["club"] else ""
        is_agreed = n >= 3
        sents = sorted(rec["sent"].values(), key=lambda q: -q["n"])
        rec["counts"] = {}
        for q in sents:
            for tg in q["stance"]:
                rec["counts"][tg] = rec["counts"].get(tg, 0) + 1
        quotes, seen_src = [], {}
        for q in sents:                    # best sentence per site first, then the next best, up to four
            if seen_src.get(q["source"], 0) < 1:
                quotes.append(q); seen_src[q["source"]] = 1
        for q in sents:
            if len(quotes) >= 4:
                break
            if q not in quotes:
                quotes.append(q)
        rec["quotes"] = [{"source": q["source"], "text": q["text"], "stance": q["stance"], "url": q.get("url", ""), "title": q.get("title", "")} for q in quotes[:4]]
        # specific facts: the best sentence per topic (different sites preferred), in a fixed topic order
        best = {}
        for fct in sorted(rec["facts"].values(), key=lambda f: -f["score"]):
            best.setdefault((fct["topic"], fct["tone"]), fct)
        order = lambda k: (TOPIC_ORDER.index(k[0]), {"bad": 0, "good": 1, "neutral": 2}[k[1]])
        facts = [{"topic": k[0], "tone": k[1], "text": best[k]["text"], "source": best[k]["source"], "url": best[k]["url"], "title": best[k]["title"]}
                 for k in sorted(best, key=order)][:8]
        verdict, agree = site_verdict(sents)
        scope = f"{n}/{total} {unit} with fresh articles" + (f" ({checked} checked)" if checked and checked != total else "")
        cnt = rec["counts"]
        says = ", ".join(f"{cnt[k]} {lbl}" for k, lbl in (("buy", "buy"), ("hold", "keep"), ("sell", "sell/avoid"), ("captain", "captain"), ("risk", "fitness/rotation")) if cnt.get(k))
        text = f"{name}{club} — {verdict}" + (f" ({says} mentions)" if says else "") + (f" · {len(agree)} of {n} {unit} say so" if agree else "") + f" · {scope}"
        item = {"text": text, "sources": sorted(rec["sources"]), "player": name, "club": rec["club"], "tags": sorted(rec["tags"]), "id": rec["p"]["id"],
                "verdict": verdict, "agree_sites": agree, "stance": rec["counts"], "quotes": rec["quotes"], "facts": facts,
                "tone": overall_tone(facts),
                "excerpts": [{"source": src, "text": t} for src, ts in sorted(rec["ex"].items()) for t in ts[:3]][:12]}
        (agreed if is_agreed else split).append(item)
    concept_agreed, concept_split = concept_themes(blobs, gw, unit)
    return (agreed + concept_agreed)[:15], (split + concept_split)[:10]


def as_picked(entry_picks):
    """The 15 picks in the order the manager set them. After a gameweek FPL swaps the two players of every auto-sub in /picks/, so position <= 11 then
    means "ended up scoring", not "was picked to start". `multiplier` is left alone: it says who really scored."""
    picks = [dict(p) for p in (entry_picks or {}).get("picks") or []]
    by = {p["element"]: p for p in picks}
    for sub in reversed((entry_picks or {}).get("automatic_subs") or []):
        a, b = by.get(sub.get("element_in")), by.get(sub.get("element_out"))
        if a and b:
            a["position"], b["position"] = b["position"], a["position"]
    return sorted(picks, key=lambda p: p.get("position") or 99)
