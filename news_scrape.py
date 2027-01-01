#!/usr/bin/env python3
from __future__ import annotations
import json
import os, re, time, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs

from fpl_common import parse_iso, event_window, load_js_object, load_player_index, build_themes, ARTICLE_SEP

ROOT = Path(__file__).resolve().parent
NEWS_PATH = ROOT / "news.js"
PLAYERS_PATH = ROOT / "news_players.json"   # sentences per player for Intel > News, read by refresh.py only (too big to ship to the page)
SEEN_PATH = ROOT / "news_seen.json"     # processed-article URLs: scraper state, not shipped to the page
HEALTH_PATH = ROOT / "news_site_health.json"   # per-site failure record (committed by refresh.yml), not shipped to the page
MUTE_AFTER_DAYS = 14      # a site whose feed / index page failed on this many distinct days (and for 14+ days) is muted
PROBE_EVERY_DAYS = 3      # a muted site is tried once every 3 days so a recovery is noticed
JUNK_TITLE = ("log in", "login", "lost password", "sign in", "privacy", "cookie", "wp-login")
JUNK_PATH_PARTS = (
    "/tag/", "/category/", "/categories/", "/wp-json", "/wp-login",
    "/planner", "/transfer-planner", "/rate-my-team", "/my-team",
    "/assistant_manager", "/premium/", "/oauth", "/auth/",
    "/login", "/signin", "/sign-in", "/cart", "/checkout",
)
JUNK_HOST_TOOLS = (
    "fpl-player-comparison-tool", "fpl-match-centre", "fixture-ticker",
    "projected-points", "price-predictions", "price-changes",
    "live-gameweek", "/fpl/draft", "/fpl/fixtures", "/fpl/stats",
    "/fpl/ticker", "/bonus", "/experts",
)
QUERY_LISTING_KEYS = ("category", "tag", "page", "author", "s", "search")


MAX_BODY_FETCHES = 50     # full-article fetches per run
FETCH_BUDGET_S = 8 * 60  # stop fetching further pages after this, so 20s-per-request can't run forever
_t0 = time.monotonic()
EXCERPT_CHARS = 1000      # a feed body whose readable text is shorter than this is an excerpt, not the article
POLITE_DELAY_S = 0.4      # pause between full-article fetches (plain GETs, at most MAX_BODY_FETCHES per run)
SITEMAP_MAX = 12          # newest sitemap articles taken per site


def load_health(path=None):
    try:
        d = json.loads(Path(path or HEALTH_PATH).read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_health(health, path=None):
    path = Path(path or HEALTH_PATH)
    tmp = path.with_name(path.name + ".tmp")        # atomic, like the other state files
    tmp.write_text(json.dumps(health, indent=1, sort_keys=True))
    os.replace(tmp, path)


def _day(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None


def site_state(health, site, today):
    """'ok' (fetch normally), 'muted' (skip) or 'probe' (muted, but due its every-3-days retry). `today` is a date."""
    rec = health.get(site) or {}
    since, last = _day(rec.get("since")), _day(rec.get("last_fail"))
    if not since or (rec.get("days") or 0) < MUTE_AFTER_DAYS or (today - since).days < MUTE_AFTER_DAYS:
        return "ok"
    probed = _day(rec.get("last_probe")) or last or since
    return "probe" if (today - probed).days >= PROBE_EVERY_DAYS else "muted"


def record_site(health, site, failed, today, probed=False):
    """failed = HTTP error / 404 / empty answer from the site's feed AND index page. 'No article inside the window' is
    never a failure (Hub / Ingenuity publish late in the week). One count per distinct day, however many runs there are."""
    rec = health.get(site) or {}
    if not failed:
        health.pop(site, None)
        return health
    iso = today.isoformat()
    if not rec.get("since"):
        rec = {"since": iso, "days": 0}
    if rec.get("last_fail") != iso:
        rec["days"] = int(rec.get("days") or 0) + 1
    rec["last_fail"] = iso
    if probed:
        rec["last_probe"] = iso
    health[site] = rec
    return health


def muted_since(health, site):
    return (health.get(site) or {}).get("since")


def fetch_html(url):
    if time.monotonic() - _t0 > FETCH_BUDGET_S:
        print(f"news_scrape.py: fetch SKIPPED (time budget {FETCH_BUDGET_S}s spent): {url}")
        return ""
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        })
        with urllib.request.urlopen(req, timeout=20) as r:
            status = r.getcode()
            body = r.read().decode("utf-8", "ignore")
            print(f"news_scrape.py: fetch {url} -> HTTP {status}, {len(body)} bytes")
            return body
    except Exception as e:
        print(f"news_scrape.py: fetch FAILED for {url}: {type(e).__name__}: {e}")
        return ""


def is_excerpt(body_html):
    """True when a feed entry's body is only a teaser. Scout's RSS carries ~400 characters of markup (200 of text),
    which the old `< 400` test caught only when it happened to fall just under the line."""
    return len(article_text(body_html or "", lower=False)) < EXCERPT_CHARS


def full_body(art, fetch=fetch_html):
    """Return (html, got_full): the page fetched from the entry's link when the feed only gave an excerpt, else the feed
    body. A failed or shorter fetch falls back to the excerpt. The page text is untrusted data."""
    excerpt = art.get("body_html") or ""
    page = fetch(art["url"])
    if page and len(article_text(page, lower=False)) > len(article_text(excerpt, lower=False)):
        return page, True
    return excerpt, False


FIX_BASE = "https://www.fantasyfootballfix.com"


def fix_guess_urls(gw):
    """Fix names its tips posts by gameweek, but with no stable slug (the old guessed GW18 one is a 404; real posts are
    `fpl-gameweek-17-captaincy-2026`, `fpl-gw17-top-5-players-2026-27`, ...). Candidates for this gameweek and its neighbours."""
    out = []
    for n in (gw, gw + 1, gw - 1):
        if n < 1:
            continue
        out += [f"{FIX_BASE}/blog-index/fpl-gw{n}-transfer-tips-2026-27/",
                f"{FIX_BASE}/blog-index/fpl-gameweek-{n}-captaincy-2026/",
                f"{FIX_BASE}/blog-index/fpl-gw{n}-top-5-players-2026-27/"]
    return out


HUB_BASE = "https://www.fantasyfootballhub.co.uk"


def hub_guess_urls(gw):
    """Hub's gameweek posts have a steady slug (`articles/fpl-captain-gameweek-17-article-26-27`) but appear only a few days
    before the deadline, and its listing page keeps linking the previous gameweek's until then."""
    return [f"{HUB_BASE}/articles/{k}-gameweek-{gw}-article-26-27" for k in
            ("fpl-captain", "fpl-best-players", "fpl-ai-teams", "fpl-fixtures")] + \
           [f"{HUB_BASE}/articles/fpl-gameweek-{gw}-questions-26-27-article"]


def existing_pages(source, urls, fetch=fetch_html):
    """Candidate articles for every guessed URL that really exists (404s are skipped and not remembered). Never raises."""
    out = []
    for u in urls:
        try:
            if fetch(u):
                out.append({"source": source, "url": u, "title": slug_title(u), "current": True})
        except Exception as e:
            print(f"news_scrape.py: {source} guessed URL {u} failed: {type(e).__name__}: {e}")
    return out


def parse_sitemap(xml_text):
    """[(url, lastmod datetime or None)] from a sitemap.xml."""
    out = []
    for m in re.finditer(r"<(?:url|sitemap)>(.*?)</(?:url|sitemap)>", xml_text or "", re.S):
        loc = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", m.group(1))
        if not loc:
            continue
        lm = re.search(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", m.group(1))
        out.append((unescape(loc.group(1)), parse_iso(lm.group(1)) if lm else None))
    return out


def slug_title(url):
    slug = urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]
    return re.sub(r"\s+", " ", slug.replace("-", " ")).strip().capitalize()[:160]


def sitemap_articles(source, sitemap_xml, path_part, cutoff, limit=SITEMAP_MAX):
    """Articles from a sitemap whose lastmod is on or after the cutoff's day, newest first. The date is only a fallback: the
    page's own published time is read when the body is fetched, since lastmod also moves when an old post is edited."""
    floor = cutoff.replace(hour=0, minute=0, second=0, microsecond=0) if cutoff else None
    rows = [(u, d) for u, d in parse_sitemap(sitemap_xml) if path_part in u and d and (not floor or d >= floor)]
    rows.sort(key=lambda r: r[1], reverse=True)
    return [{"source": source, "url": u, "title": slug_title(u), "current": False, "fallback_date": d} for u, d in rows[:limit]]


def discover_fix(gw, cutoff, sitemap_url=FIX_BASE + "/sitemap.xml", fetch=fetch_html):
    """Find Fix's current posts without trusting one guessed URL. Never raises. Order: guessed slugs for this and
    neighbouring gameweeks (a 404 is skipped and never remembered), then the sitemap's newest blog-index posts. The
    homepage / blog-index link scan in main() is a third route."""
    found, seen = [], set()
    try:
        for u in fix_guess_urls(int(gw or 1)):
            if fetch(u):
                found.append({"source": "Fix", "url": u, "title": slug_title(u), "current": True})
                seen.add(u)
                break
    except Exception as e:
        print(f"news_scrape.py: Fix guessed-URL lookup failed: {type(e).__name__}: {e}")
    try:
        for art in sitemap_articles("Fix", fetch(sitemap_url), "/blog-index/", cutoff):
            if art["url"] not in seen:
                found.append(art)
    except Exception as e:
        print(f"news_scrape.py: Fix sitemap lookup failed: {type(e).__name__}: {e}")
    print(f"news_scrape.py: Fix discovery (guess + sitemap) found {len(found)} URL(s)")
    return found


def parse_pub_date(html, url):
    patterns = [
        r'property=["\']article:published_time["\'][^>]*content=["\']([^"\']+)',
        r'name=["\']article:published_time["\'][^>]*content=["\']([^"\']+)',
        r'property=["\']og:updated_time["\'][^>]*content=["\']([^"\']+)',
        r'<time[^>]+datetime=["\']([^"\']+)',
        r'"datePublished"\s*:\s*"([^"]+)"',
        r'"dateCreated"\s*:\s*"([^"]+)"',
    ]
    for pat in patterns:
        m = re.search(pat, html or "", re.I)
        if m:
            dt = parse_iso(m.group(1))
            if dt:
                return dt
    return url_date(url)


def after_cutoff(dt, cutoff):
    if not cutoff:
        return bool(dt)
    return bool(dt) and dt > cutoff


def load_news():
    return load_js_object(NEWS_PATH)


def page_title(html, url):
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    if not m:
        return url
    return re.sub(r"\s+", " ", unescape(m.group(1))).strip()[:160]


MAX_ARTICLE_CHARS = 40000  # safety cap; 12,000 cut the last clubs off Scout's injury round-up and a fifth of AAFPL's transfer tips
_BLOCK = re.compile(r"(?i)</?(?:p|div|li|ul|ol|h[1-6]|br|hr|tr|td|th|table|thead|tbody|figure|figcaption|blockquote|section|dt|dd)\b[^>]*>")
# lines that are never about a player: site adverts, comment counts, bare dates, "read more" links
_JUNK_LINE = re.compile(r"\b(?:festive offer|premium plus|free fix app|fpl tools on the go|get live alerts|find your next gameweek move|days of premium)\b"
                        r"|^\W*(?:read more|also read|further read|related)\b\W*:?|^\W*\d+ comments?\b"
                        r"|^\W*(?:\d{1,2} )?(?:january|february|march|april|may|june|july|august|september|october|november|december)(?: \d{1,2})?(?:,? 20\d\d)?\W*$", re.I)


def text_lines(html):
    """Readable text with one line per block element. Without the breaks a heading, an advert and the first sentence of the
    next paragraph read as one sentence, and their cue words land on whichever player it names."""
    text = unescape(re.sub(r"<[^>]+>", " ", _BLOCK.sub("\n", re.sub(r"\s+", " ", html or ""))))
    lines = (re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n"))
    return "\n".join(ln for ln in lines if ln and not _JUNK_LINE.search(ln))


def _words(s):
    return set(re.findall(r"[a-z]+|\d+", re.sub(r"\bgw\s?(?=\d)", "gameweek ", s.lower())))


def without_title(text, title):
    """`text` minus the lines that only repeat the headline (feed title, <title> and <h1> differ by a comma or a "+", so one
    headline used to count three times)."""
    tw = _words(title or "")
    def repeats(ln):
        w = _words(ln)
        return len(w) >= 4 and len(w & tw) >= 0.8 * len(w)
    return "\n".join(ln for ln in text.split("\n") if not repeats(ln))


_GENERAL_TITLE = re.compile(r"\bresolutions?\b|\bwhat (?:it|they) (?:is|are)\b|\bhow (?:to|does|do)\b|\bexplained\b|\bbeginners?\b|\bteam names\b|\brules\b|\bglossary\b", re.I)
_GW_NO = re.compile(r"\b(?:gw|gameweeks?)[\s-]?(\d{1,2})\b", re.I)


def is_general(title, url, text, gw):
    """An evergreen piece ("What is EO", "New Year's resolutions") names players as examples; it is not coverage of this
    gameweek and must not count as a site backing a view. A headline or link naming a gameweek always counts as coverage."""
    if _GW_NO.search(f"{title} {url}"):
        return False
    if _GENERAL_TITLE.search(title or ""):
        return True
    near = {int(gw or 1) + d for d in (-1, 0, 1)}
    return not url_date(url) and not any(int(n) in near for n in _GW_NO.findall(text or ""))


def article_text(html, lower=True):
    """Title + main body text only, one line per block — strip scripts/styles/nav noise for theme match."""
    if not html:
        return ""
    h = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html)
    h = re.sub(r"(?is)<(nav|footer|header|aside|form)[^>]*>.*?</\1>", " ", h)
    title = ""
    mt = re.search(r"<title[^>]*>(.*?)</title>", h, re.I | re.S)
    if mt:
        title = unescape(re.sub(r"<[^>]+>", " ", mt.group(1)))
    body = h
    for pat in (
        r'(?is)<article[^>]*>(.*?)</article>',
        r'(?is)<main[^>]*>(.*?)</main>',
        r'(?is)<div[^>]+class=["\'][^"\']*(?:entry-content|post-content|article-content|article-body|content-body)[^"\']*["\'][^>]*>(.*?)</div>',
    ):
        m = re.search(pat, h)
        if m:
            body = m.group(1)
            break
    if body is h:
        body = re.sub(r"(?is)<title[^>]*>.*?</title>", " ", h)      # already in `title`
    result = (re.sub(r"\s+", " ", title).strip() + "\n" + text_lines(body)).strip()
    return (result.lower() if lower else result)[:MAX_ARTICLE_CHARS]


def other_season(url, now=None):
    """True when the address names a season other than the current one (fpl-top-50-tips-...-25-26, 2025-26)."""
    now = now or datetime.now(timezone.utc)
    y = (now.year if now.month >= 7 else now.year - 1) % 100
    pairs = [(int(a), int(b)) for a, b in re.findall(r"(?<!\d)(?:20)?(\d\d)-(\d\d)(?!\d)", urlparse(url or "").path)]
    seasons = [a for a, b in pairs if b == a + 1 and 20 <= a <= y + 1]
    return bool(seasons) and y not in seasons


def share_budget(articles):
    """Dated feed entries first, then the undated links one site at a time: in list order one site's evergreen pages used up every page fetch, and
    another site's articles of the day were never opened."""
    dated, queues = [a for a in articles if a.get("pub_date")], {}
    for a in articles:
        if not a.get("pub_date"):
            queues.setdefault(a["source"], []).append(a)
    mixed = []
    while any(queues.values()):
        mixed += [q.pop(0) for q in queues.values() if q]
    return dated + mixed


def is_junk_url(url):
    if not url:
        return True
    try:
        p = urlparse(url)
    except Exception:
        return True
    path = (p.path or "").lower()
    full = url.lower()
    if any(j in full for j in JUNK_PATH_PARTS):
        return True
    if any(j in full for j in JUNK_HOST_TOOLS):
        return True
    # oauth / social auth redirects
    if "redirect_to=" in full or "oauth" in full or "/auth/social/" in full:
        return True
    # query-only listing junk (blog-index?category=..., ?tag=...)
    qs = parse_qs(p.query or "")
    if qs and any(k.lower() in QUERY_LISTING_KEYS for k in qs):
        # allow real articles that happen to have tracking params only if path looks like an article
        if not re.search(r"/\d{4}/\d{2}/", path) and not re.search(r"/blog-index/[^?/]+", path):
            if path.rstrip("/").endswith("blog-index") or path.count("/") <= 2:
                return True
            if any(k.lower() in ("category", "tag", "author", "s", "search") for k in qs):
                return True
    # bare section roots / tool shells
    bare = path.rstrip("/")
    if bare in ("", "/fpl", "/blog-index", "/transfers", "/reveal/captain"):
        return True
    return False


def is_junk(title, url):
    if is_junk_url(url):
        return True
    blob = f"{title} {url}".lower()
    return any(j in blob for j in JUNK_TITLE)


def older_gw_in(url, gw):
    low = (url or "").lower()
    for n in range(1, int(gw or 1)):
        # (?!\d) so gw1 doesn't match gw12; (?<![a-z\d]) so "gw" isn't matched
        # inside other words/digits.
        if re.search(rf"(?<![a-z\d])gw{n}(?!\d)|gameweek[-_ ]{n}(?!\d)", low):
            return True
    return False


def keep_seen(url, gw, cutoff):
    if not url or is_junk("", url):
        return False
    host = urlparse(url).netloc.lower()
    if "rotowire.com" in host:
        return False
    if older_gw_in(url, gw):
        return False
    dt = url_date(url)
    # The URL carries only a day (midnight UTC), so a post from the cutoff's own day, published after the deadline hour (Scout's
    # /2026/12/29/ team news at 19:15 after an 18:00 deadline), must survive here; the feed / page timestamp decides later.
    if dt and cutoff and not after_cutoff(dt + timedelta(days=1), cutoff):
        return False
    return True


def extract_article_links(html, base, source, gw, extra=None):
    host = urlparse(base).netloc
    out, seen = [], set()
    gw_tokens = (f"gw{gw}", f"gameweek-{gw}", f"gameweek {gw}", f"/gw{gw}")
    generic = ("gameweek", "/fpl", "fpl-", "transfer", "captain", "wildcard", "differential", "/2026/", "/blog", "lineup", "preview", "team-reveal")
    if extra:
        generic = generic + tuple(extra)
    # Per-rejection-reason counts — a source silently under-scraping (few
    # candidates from what looks like a busy homepage) is otherwise
    # indistinguishable from a source that genuinely has little linkable
    # content; this makes it visible in the run log which reason dominates
    # (e.g. "no-token" high => the generic/gw_tokens list is too narrow for
    # that site's URL style, not that the page lacks articles).
    total_a = reject_host = reject_junk_url = reject_no_token = reject_short_or_junk_title = reject_dup = 0
    no_token_samples = []
    for href, inner in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.I | re.S):
        total_a += 1
        href = urljoin(base, href.split("#")[0])
        if urlparse(href).netloc != host:
            reject_host += 1
            continue
        if is_junk_url(href):
            reject_junk_url += 1
            continue
        low = href.lower() + " " + unescape(re.sub(r"<[^>]+>", " ", inner)).lower()
        if not any(t in low for t in gw_tokens) and not any(x in low for x in generic):
            reject_no_token += 1
            if len(no_token_samples) < 15:
                no_token_samples.append(href)
            continue
        text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", inner))).strip()
        if href in seen:
            reject_dup += 1
            continue
        if len(text) < 12 or is_junk(text, href):
            reject_short_or_junk_title += 1
            continue
        seen.add(href)
        out.append({"source": source, "url": href, "title": text[:160], "current": any(t in low for t in gw_tokens)})
    print(f"news_scrape.py: {source} link scan of {base} — {total_a} <a> tags, "
          f"{reject_host} other-host, {reject_junk_url} junk-url, {reject_no_token} no-gw/generic-token, "
          f"{reject_short_or_junk_title} short/junk-title, {reject_dup} duplicate, {len(out)} kept")
    # When the no-gw/generic-token bucket is the dominant rejection reason
    # (e.g. Fix: 37/80 same-host links, more than junk-url or other-host),
    # that's the token list being too narrow for this site's URL style, not
    # the page lacking content — print a sample so it's fixable without
    # having to reproduce the scrape by hand.
    if reject_no_token > max(reject_host, reject_junk_url, 5):
        print(f"news_scrape.py: {source} no-gw/generic-token sample rejects: {no_token_samples}")
    out.sort(key=lambda a: (not a["current"], a["title"]))
    return out[:25]


ATOM_NS = "http://www.w3.org/2005/Atom"
CONTENT_ENCODED = "{http://purl.org/rss/1.0/modules/content/}encoded"


def _feed_pub_date(raw):
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)  # RSS pubDate is RFC 822 (email-style)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return parse_iso(raw)  # Atom's dates are ISO 8601


def parse_feed_items(xml_text):
    """Parse an RSS 2.0 or Atom feed into {title, link, pub_date, html}. RSS's
    <content:encoded> (standard for WordPress, which all these sites run on) is
    the full article HTML — objectively cleaner and more reliable to work from
    than scraping the rendered page, since it comes straight from the site's own
    publishing pipeline with no nav/ads/cookie-banner noise to filter out."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    items = []
    for it in root.findall(".//item"):
        items.append({
            "title": (it.findtext("title") or "").strip(),
            "link": (it.findtext("link") or "").strip(),
            "pub_date": _feed_pub_date(it.findtext("pubDate")),
            "html": it.findtext(CONTENT_ENCODED) or it.findtext("description") or "",
        })
    if items:
        return items
    ns = {"a": ATOM_NS}
    for e in root.findall(".//a:entry", ns):
        link_el = e.find("a:link", ns)
        pub_raw = e.findtext("a:published", default="", namespaces=ns) or e.findtext("a:updated", default="", namespaces=ns)
        items.append({
            "title": (e.findtext("a:title", default="", namespaces=ns) or "").strip(),
            "link": (link_el.get("href") if link_el is not None else "") or "",
            "pub_date": _feed_pub_date(pub_raw),
            "html": e.findtext("a:content", default="", namespaces=ns) or e.findtext("a:summary", default="", namespaces=ns) or "",
        })
    return items


MAX_FEED_PAGES = 4        # extra feed pages (?paged=N) read per site while the page's oldest item is still inside the window


def feed_page_url(feed_url, n):
    return feed_url + ("&" if "?" in feed_url else "?") + f"paged={n}"


def extend_feed(feed_url, items, cutoff, fetch=fetch_html, max_pages=MAX_FEED_PAGES):
    """A WordPress feed holds only the newest 10-12 posts (Scout posts 20-30 a day, so its feed reached back about a day and
    the earlier articles of the window dropped out of the themes). While the oldest dated item on the last page read is
    still after the cutoff, read the next page (`?paged=N`). Stops on an empty / unparseable page, a page with nothing new,
    an undated item, or `max_pages`. Never raises; returns items (page 1 first) with repeats removed."""
    out, have = list(items), {i["link"] for i in items}
    last = items
    for n in range(2, 2 + max_pages):
        dates = [i["pub_date"] for i in last]
        if not cutoff or not last or not all(dates) or min(dates) <= cutoff:
            break
        try:
            page = parse_feed_items(fetch(feed_page_url(feed_url, n)))
        except Exception as e:
            print(f"news_scrape.py: feed page {n} of {feed_url} failed: {type(e).__name__}: {e}")
            break
        fresh = [i for i in page if i["link"] and i["link"] not in have]
        if not fresh:
            break
        out.extend(fresh)
        have.update(i["link"] for i in fresh)
        last = page
    return out


FEED_PATH_CANDIDATES = ("feed/", "feed", "rss/", "rss.xml", "?feed=rss2")


def discover_feed_url(base_url, homepage_html=None):
    """Try <link rel=alternate> autodiscovery from the homepage first (authoritative
    when present), then common WordPress/Atom feed paths. Returns (feed_url, items)
    for the first candidate that parses with at least one item, else (None, [])."""
    root = base_url if base_url.endswith("/") else base_url + "/"
    candidates = []
    if homepage_html:
        for m in re.finditer(
            r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]*href=["\']([^"\']+)["\']',
            homepage_html, re.I,
        ):
            candidates.append(urljoin(base_url, m.group(1)))
    candidates.extend(urljoin(root, suffix) for suffix in FEED_PATH_CANDIDATES)
    seen = set()
    for cand in candidates:
        if cand in seen:
            continue
        seen.add(cand)
        xml_text = fetch_html(cand)
        if not xml_text or ("<rss" not in xml_text[:2000].lower() and "<feed" not in xml_text[:2000].lower()):
            continue
        items = parse_feed_items(xml_text)
        if items:
            return cand, items
    return None, []


def load_site_config():
    """Per entry in sources.json:
    - "feed": URL or false
    - "extra_tokens": list of extra strings that mark a link as interesting for this site
    Returns (overrides, no_feed, extra_tokens_by_name)."""
    path = ROOT / "sources.json"
    overrides, no_feed, extras = {}, set(), {}
    if path.exists():
        try:
            for s in json.loads(path.read_text()).get("sites") or []:
                name = s.get("name") or "Site"
                if s.get("feed") is False:
                    no_feed.add(name)
                elif s.get("feed"):
                    overrides[name] = s["feed"]
                if s.get("extra_tokens"):
                    extras[name] = [t.lower() for t in s["extra_tokens"]]
        except Exception:
            pass
    return overrides, no_feed, extras


def site_listings(gw):
    listings = []
    path = ROOT / "sources.json"
    if path.exists():
        try:
            for s in json.loads(path.read_text()).get("sites") or []:
                listings.append((s.get("name") or "Site", s["url"]))
        except Exception:
            listings = []
    if not listings:
        listings = [
            ("Fix", "https://www.fantasyfootballfix.com/"),
            ("Hub", "https://www.fantasyfootballhub.co.uk/fantasy-premier-league-ultimate-guide-fpl-tips"),
            ("Scout", "https://www.fantasyfootballscout.co.uk/"),
            ("AAFPL", "https://allaboutfpl.com/"),
        ]
    # Generic GW-pattern extras (no hardcoded Scout GW5-only URL)
    listings.extend([
        ("Fix", "https://www.fantasyfootballfix.com/blog-index/"),
        ("Scout", f"https://www.fantasyfootballscout.co.uk/the-complete-guide-to-gameweek-{gw}/"),
        ("Scout", f"https://www.fantasyfootballscout.co.uk/fpl-gameweek-{gw}-tips-best-players-predicted-line-ups-team-news-more/"),
        ("Scout", f"https://www.fantasyfootballscout.co.uk/goals-assists-imminent-who-is-due-in-fpl-gameweek-{gw}/"),
        ("Scout", f"https://www.fantasyfootballscout.co.uk/goals-assists-imminent-who-is-due-in-fpl-gameweek-{gw}-2/"),
        ("AAFPL", f"https://allaboutfpl.com/category/fpl-gw{gw}-ultimate-guide-and-tips/"),
    ])
    # Deduplicate while preserving order
    seen, out = set(), []
    for name, url in listings:
        key = (name, url.rstrip("/"))
        if key in seen:
            continue
        seen.add(key)
        out.append((name, url))
    return out


def url_date(url):
    m = re.search(r"/(20\d{2})/(\d{2})/(\d{2})/", url or "")
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=timezone.utc)
    except Exception:
        return None


def main():
    prev = load_news()
    gw, cutoff = event_window(prev)
    # dict (not set) so insertion order = recency survives into the trimmed "seen" list
    try:
        prev_seen = json.loads(SEEN_PATH.read_text()) if SEEN_PATH.exists() else (prev.get("seen") or [])
    except Exception:
        prev_seen = prev.get("seen") or []
    seen_set = {u: None for u in prev_seen if keep_seen(u, gw, cutoff)}
    ok_sources = 0
    listings = site_listings(gw)
    # Per-source blobs (title + article body only, not full page HTML), case
    # preserved for player-mention discovery. Articles are joined with ARTICLE_SEP
    # rather than a bare space so qualifier detection can't bleed across articles.
    blobs, links, discovered, used = {}, [], [], set()
    feed_overrides, no_feed_sources, extra_tokens = load_site_config()
    gw_tokens = (f"gw{gw}", f"gameweek-{gw}", f"gameweek {gw}", f"/gw{gw}")
    by_source = {}
    for source, url in listings:
        by_source.setdefault(source, []).append(url)
        if source not in used:
            links.append({"name": source, "url": url})
            used.add(source)
    health, today = load_health(), datetime.now(timezone.utc).date()
    muted, probing = [], set()
    for source in list(by_source):
        st = site_state(health, source, today)
        if st == "muted":
            muted.append(source)
            print(f"news_scrape.py: {source} muted since {muted_since(health, source)} (failing {health[source].get('days')} days; next probe in "
                  f"{PROBE_EVERY_DAYS} days) - skipped")
            del by_source[source]
        elif st == "probe":
            probing.add(source)
            print(f"news_scrape.py: {source} muted since {muted_since(health, source)} - probing once to see if it is back")
    for source, urls in by_source.items():
        base = urls[0]
        override = feed_overrides.get(source)
        home_html = fetch_html(base)  # needed either way: <link> autodiscovery or the HTML-scrape fallback
        if source in no_feed_sources:
            feed_url, feed_items = None, []
        elif override:
            xml_text = fetch_html(override)
            feed_url, feed_items = (override, parse_feed_items(xml_text)) if xml_text else (None, [])
        else:
            feed_url, feed_items = discover_feed_url(base, home_html)
        if feed_items and feed_url:
            before = len(feed_items)
            feed_items = extend_feed(feed_url, feed_items, cutoff)
            if len(feed_items) > before:
                print(f"news_scrape.py: {source} feed paging added {len(feed_items) - before} older item(s) inside the window")
        if feed_items or home_html:
            ok_sources += 1
        if time.monotonic() - _t0 <= FETCH_BUDGET_S:      # a skipped fetch (time budget) says nothing about the site
            record_site(health, source, not (feed_items or home_html), today, probed=source in probing)
            if source in probing and (feed_items or home_html):
                print(f"news_scrape.py: {source} is back - unmuted")
        if feed_items:
            print(f"news_scrape.py: {source} feed OK ({feed_url}) — {len(feed_items)} items")
            # Feed found: it covers this source's whole output, so use it once
            # instead of also HTML-scraping each of this source's listing URLs.
            site_discovered = 0
            for fi in feed_items:
                link = urljoin(base, fi["link"] or "")
                if is_junk_url(link):
                    continue
                title = (fi["title"] or "")[:160]
                low = (link + " " + title).lower()
                discovered.append({
                    "source": source, "url": link, "title": title,
                    "current": any(t in low for t in gw_tokens),
                    "pub_date": fi["pub_date"], "body_html": fi["html"],
                })
                site_discovered += 1
            print(f"news_scrape.py: {source} {site_discovered} non-junk feed items kept")
        else:
            reason = "marked no-feed in sources.json" if source in no_feed_sources else "no feed found"
            print(f"news_scrape.py: {source} {reason} — falling back to HTML listing scrape of {len(urls)} URL(s)")
            site_discovered = 0
            for u in urls:
                html = home_html if u == base else fetch_html(u)
                links_found = extract_article_links(html, u, source, gw, extra_tokens.get(source))
                site_discovered += len(links_found)
                discovered.extend(links_found)
            print(f"news_scrape.py: {source} HTML scrape found {site_discovered} candidate link(s)")
    if "Fix" in by_source:
        discovered.extend(discover_fix(gw, cutoff))
    if "Hub" in by_source:
        discovered.extend(existing_pages("Hub", hub_guess_urls(int(gw or 1))))
    # Dedupe discovered by URL
    uniq, seen_u = [], set()
    for art in discovered:
        if art["url"] in seen_u:
            continue
        seen_u.add(art["url"])
        uniq.append(art)
    discovered = uniq
    print(f"news_scrape.py: {len(discovered)} unique candidate link(s) across all sources before filtering")
    first_seed = len(seen_set) < 8
    fetched_bodies = 0
    full_texts, excerpt_only, per_source = {}, {}, {}   # per-site accounting for the run log
    new_articles = []
    drop_seen_stale, drop_junk, drop_cutoff, drop_season, unopened = 0, 0, 0, 0, {}
    general = []
    # Feed entries (dated, and the ones whose excerpt we want to upgrade) get the body-fetch budget before undated listing pages.
    discovered = share_budget(sorted(discovered, key=lambda a: (not a.get("pub_date"), not a.get("current"))))
    for art in discovered:
        if not keep_seen(art["url"], gw, cutoff):
            drop_seen_stale += 1
            continue
        url_dt = url_date(art["url"])
        if art.get("pub_date") and not after_cutoff(art["pub_date"], cutoff):
            drop_cutoff += 1          # the feed's own timestamp is exact: no page fetch (and no MAX_BODY_FETCHES slot) for an old post
            continue
        if other_season(art["url"]):
            drop_season += 1
            continue
        body_html = art.get("body_html") or ""
        # A feed's <content:encoded> already gives the full article for free; only
        # fall back to fetching the rendered page when the feed gave us nothing (or
        # just a short <description> summary too thin for good mention detection).
        # Articles inside the window get their full text every run (not only the first time they are seen): the
        # verdict on each player lives in the body, and the feed alone usually carries just the headline.
        if is_excerpt(body_html) and fetched_bodies < MAX_BODY_FETCHES:
            fetched_bodies += 1
            if fetched_bodies > 1:
                time.sleep(POLITE_DELAY_S)
            from_feed = bool(body_html)
            body_html, got_full = full_body(dict(art, body_html=body_html))
            if got_full and not from_feed:
                art["title"] = page_title(body_html, art["url"]) or art["title"]
            if got_full:
                full_texts[art["source"]] = full_texts.get(art["source"], 0) + 1
            elif from_feed:
                excerpt_only[art["source"]] = excerpt_only.get(art["source"], 0) + 1
        elif not body_html:
            unopened[art["source"]] = unopened.get(art["source"], 0) + 1       # out of page fetches: say so, it is not an old article
            continue
        if is_junk(art["title"], art["url"]):
            drop_junk += 1
            continue
        pub = art.get("pub_date") or parse_pub_date(body_html, art["url"]) or url_dt or art.get("fallback_date")
        per_source.setdefault(art["source"], [0, 0])[0] += 1
        if not after_cutoff(pub, cutoff):
            drop_cutoff += 1
            continue
        per_source[art["source"]][1] += 1
        title = art.get("title") or ""
        text_blob = article_text(body_html, lower=False) if body_html else ""
        if is_general(title, art["url"], text_blob, gw):
            general.append(f"{art['source']}: {title[:70]}")
            seen_set[art["url"]] = None
            continue
        match_blob = (title + "\n" + without_title(text_blob, title)).strip()
        if match_blob:
            match_blob = f"\x02{art['url']}\x03{title}\x02" + match_blob      # carries the article's link and headline with its text
        if not match_blob and body_html:
            # last resort: still avoid raw HTML tags by stripping
            match_blob = re.sub(r"<[^>]+>", " ", body_html)[:8000]
        if match_blob:
            blobs[art["source"]] = blobs.get(art["source"], "") + ARTICLE_SEP + match_blob
        if art["url"] not in seen_set:
            new_articles.append({"source": art["source"], "title": art["title"], "url": art["url"]})
        seen_set[art["url"]] = None
    print(f"news_scrape.py: filter funnel — {len(discovered)} candidates, "
          f"{drop_seen_stale} dropped (already seen / before cutoff by URL date), "
          f"{drop_junk} dropped (junk title/url), {drop_cutoff} dropped (pub date not after cutoff), {drop_season} dropped (another season), "
          f"{sum(unopened.values())} not opened (page-fetch limit {MAX_BODY_FETCHES}: {unopened}), "
          f"{len(new_articles)} new")
    print(f"news_scrape.py: per site [read, inside the window]: {per_source}; "
          f"full text fetched {full_texts}; excerpt kept {excerpt_only}")
    if general:
        print(f"news_scrape.py: {len(general)} general article(s) not counted as coverage: {general}")
    seen_set = {u: None for u in seen_set if keep_seen(u, gw, cutoff)}
    try:
        player_index = load_player_index()
    except Exception as e:
        print(f"news_scrape.py: could not load player index for theme discovery: {e}")
        player_index = []
    players = []
    agreed, split = build_themes(blobs, gw, player_index, checked=len(by_source), every=players)   # muted sites are not counted as checked if player_index else ([], [])
    def filter_themes_for_gw(items, gw_id, min_sources=1):
        """Drop carried themes that name a different GW (e.g. GW5 text after roll to 6),
        or that fall below the current source-count floor — e.g. stale 1-source items
        carried forward from before build_themes()'s "Emerging" threshold was raised to
        2+, which would otherwise linger here indefinitely since this path never
        re-runs build_themes() on them."""
        out = []
        for it in items or []:
            t = str(it.get("text") or "")
            mentioned = [int(m) for m in re.findall(r"GW(\d+)", t, flags=re.I)]
            if mentioned and any(m != int(gw_id) for m in mentioned):
                continue
            if len(it.get("sources") or []) < min_sources:
                continue
            out.append(it)
        return out

    if not agreed and not split:
        # Only reuse prior themes within the same planning GW, and only if text
        # does not still name an older locked GW.
        if prev.get("gw") == gw:
            agreed = filter_themes_for_gw(prev.get("agreed") or [], gw, min_sources=3)
            split = filter_themes_for_gw(prev.get("split") or [], gw, min_sources=2)
    # Optional language-model read of each theme (needs the ANTHROPIC_API_KEY secret; otherwise the rule-based
    # verdicts stay). Excerpts are only an input to it and are not shipped to the page.
    try:
        import news_llm
        themed = agreed + split
        facts = {e["id"]: e for e in player_index}
        got = news_llm.summarise(themed, (prev.get("agreed") or []) + (prev.get("split") or []), facts)
        for it in themed:
            if it.get("id") in got:
                it["llm"], it["llm_hash"] = got[it["id"]], news_llm.excerpt_hash(it)
    except Exception as e:
        print(f"news_scrape.py: language-model step skipped: {e}")
    for it in agreed + split:
        it.pop("excerpts", None)
    import team_news
    lineup_block, reports = team_news.collect(blobs, player_index, gw, fetch_html)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if not ok_sources:
        # Every source failed: any themes here are carried over, not fresh — keep the
        # old timestamp so the dashboard doesn't present them as just-refreshed.
        print("news_scrape.py: WARNING — 0 sources fetched successfully; keeping previous generated_at (themes are stale)")
        generated_at = prev.get("generated_at") or generated_at
    news = {
        "gw": gw,
        "cutoff": cutoff.strftime("%Y-%m-%d %H:%M UTC") if cutoff else None,
        "generated_at": generated_at,
        "note": "Public pages only. New = published after last finished GW deadline. Agreed = 3+ sites. Themes are player mentions auto-detected in title+article text, not a fixed watchlist.",
        "agreed": agreed,
        "split": split,
        "lineups": lineup_block,          # Scout's predicted line-ups, only clubs whose page is about this gameweek (team_news.py)
        "fitness": reports,               # injury lines from any single site
        "links": links,
        "new_articles": new_articles[:12],
        "no_new": not new_articles,
        "sites_checked": len(by_source),
        "sites_muted": len(muted),
        "muted": [{"name": m, "since": muted_since(health, m)} for m in muted],
        "sites_with_articles": len(blobs),
    }
    print(f"news_scrape.py: {len(by_source)} site(s) checked, {len(muted)} muted" + (f" ({', '.join(muted)})" if muted else ""))
    try:
        save_health(health)
    except Exception as e:
        print(f"news_scrape.py: could not save {HEALTH_PATH.name}: {e}")
    outputs = [(PLAYERS_PATH, json.dumps({"generated_at": generated_at, "players": [p for p in players if p["lines"]]}, ensure_ascii=False))] if ok_sources else []
    for path, text in outputs + [(SEEN_PATH, json.dumps(list(seen_set)[-200:])), (NEWS_PATH, "window.FPL_NEWS = " + json.dumps(news, indent=2) + ";\n")]:
        tmp = path.with_name(path.name + ".tmp")      # atomic: a killed run must not leave a truncated file to be committed
        tmp.write_text(text)
        os.replace(tmp, path)
    print("news.js", "new" if new_articles else "no-new", len(new_articles), "gw", gw, "cutoff", news["cutoff"], "seen", len(seen_set), "agreed", len(agreed), "split", len(split))


if __name__ == "__main__":
    main()
