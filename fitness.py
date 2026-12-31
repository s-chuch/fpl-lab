"""One reading of FPL's fitness fields, shared by the expected-points model (ai_team.availability) and the page flags
(fplbase.player_availability), so the two never disagree.

FPL gives `chance_of_playing_next_round` and `chance_of_playing_this_round` (0-100 or None) plus a status
(a available, d doubtful, i injured, s suspended, u unavailable, n not available for this match) and a news line. A doubtful player sometimes has
no percentage at all: the old code then guessed 75%. FPL's own doubtful buckets are 25 / 50 / 75, so a doubt with
nothing stated is read from the news text ("50% chance of playing") and, failing that, assumed to be 50%, the
middle of the buckets, and flagged as assumed."""
from __future__ import annotations
import re
from datetime import date

ASSUMED_DOUBT = 50
_PCT = re.compile(r"(\d{1,3})\s*%\s*chance", re.I)


def chance(el):
    """-> (percent 0-100, source) with source one of "next", "this", "news", "assumed" (a doubt with no number) or "status"
    (no number needed: available / out)."""
    st = (el.get("status") or "a").lower()
    if st in ("u", "s", "i", "n"):
        return 0, "status"
    for key, src in (("chance_of_playing_next_round", "next"), ("chance_of_playing_this_round", "this")):
        v = el.get(key)
        if v is not None:
            return max(0, min(100, int(v))), src
    m = _PCT.search(el.get("news") or "")
    if m:
        return max(0, min(100, int(m.group(1)))), "news"
    if st == "d":
        return ASSUMED_DOUBT, "assumed"
    return 100, "status"


FADE_HALVING = 0.5


def fade(avail, ahead=0):
    """Availability (0-1) of a player `ahead` gameweeks after the next one: the doubt halves every gameweek, a player ruled out stays out until FPL
    says otherwise. One curve for the AI team, the planner, the chips and the Free Hit planner; it never falls with distance and never puts a
    25% player level with a 75% one. This season's log agrees at 75% (minutes against his usual share: 0.64 that week, 0.88 the next, 1.03 after;
    the curve says 0.75 / 0.88 / 0.94) and is slower to recover at 50% (0.47 / 0.61 / 0.59 on 13-24 rows), too few rows for its own curve."""
    if avail <= 0:
        return 0.0
    return 1.0 - (1.0 - min(1.0, avail)) * FADE_HALVING ** max(0, ahead)


_MON = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_BACK = re.compile(r"\b(?:until|back)\s+(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.I)


def return_date(news, on):
    """The day FPL says he is available again ("Suspended until 6 Jan", "Expected back 16 Jan"), or None. FPL writes no year, so the one nearest to the
    match day `on` is meant. The date it gives is the day of the match he can play in, not the day after."""
    m = _BACK.search(str(news or ""))
    if not m:
        return None
    best = None
    for y in (on.year - 1, on.year, on.year + 1):
        try:
            d = date(y, _MON[m[2].lower()], int(m[1]))
        except ValueError:
            continue
        if best is None or abs((d - on).days) < abs((best - on).days):
            best = d
    return best


def ahead_avail(el, avail, ahead, dates):
    """Availability `ahead` gameweeks after the next one, for a club whose matches that gameweek are on `dates` (ISO days). A doubt fades (fade). A player
    ruled out now counts from the match FPL names as his return: fully after a ban, as an even doubt that then fades after an injury, since
    those dates slip. No date given, or no match dates: still out."""
    if avail > 0 or ahead <= 0:
        return fade(avail, ahead)
    st = (el.get("status") or "a").lower()
    if st not in ("i", "s", "d", "a") or not dates:
        return 0.0
    days = sorted(date.fromisoformat(d) for d in dates)
    back = return_date(el.get("news"), days[0])
    if back is None:
        return 0.0
    share = sum(1 for d in days if d >= back) / len(days)          # a double gameweek he misses half of
    if st == "s":
        return share
    weeks = max(0, (days[0] - back).days // 7)
    return share * fade(ASSUMED_DOUBT / 100, weeks)
