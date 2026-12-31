"""AI team: a squad the program picks and plays by itself from the same information the
dashboard shows (FPL's expected points, our xG/xA model, fixtures, availability, Understat
chance volume). It starts at GW7 with the same money you have, keeps the same chips, plays a
full season of lineups, and is scored on real FPL points.

Timeline per gameweek (all driven by refresh runs):
  * Until LOCK_HOURS before the deadline the plan is recomputed every run ("what it plans to do").
  * At the first run LOCK_HOURS before the deadline the plan is recomputed one last time and
    LOCKED: transfers, lineup, bench order, captain and vice are fixed from then on.
  * After the deadline the locked plan becomes the squad it carries forward; once matches are
    played the points are computed from FPL's live data (auto-subs, captain, hits included).

Pure functions + a single `update()` entry point so it can be tested offline."""
from __future__ import annotations
import copy
import math
from datetime import datetime, timedelta

import fitness
import learn
import minutes_model

POS = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
SQUAD_SIZE = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}
XI_MIN = {"GKP": 1, "DEF": 3, "MID": 2, "FWD": 1}
XI_MAX = {"GKP": 1, "DEF": 5, "MID": 5, "FWD": 3}
GOAL_PTS = {"GKP": 6, "DEF": 6, "MID": 5, "FWD": 4}
CS_PTS = {"GKP": 4, "DEF": 4, "MID": 1, "FWD": 0}
START_GW = 7
LOCK_HOURS = 12
HIT_COST = 4
NEXT_WEIGHT = 0.35        # weight of the gameweek after the target when scoring a squad
BENCH_WEIGHT = 0.18       # a bench player's xP counts this much towards the squad score
MIN_FREE_GAIN = 0.6       # a free transfer must add at least this many points when a banked one would be lost anyway (already holding FT_CAP)
FREE_HURDLE = 1.5         # otherwise it must add this much: a banked free transfer buys a second swap next week that realised ~2.1-2.7 points in two seasons of history (calibrate_decisions.py)
FT_CAP = 5                # FPL lets 5 free transfers bank
HYSTERESIS = MIN_FREE_GAIN   # a new set of transfers must beat the previous (kept) one by this much to replace it
KEEP_FLOOR = FREE_HURDLE / 2   # kept moves that have decayed below this gain are dropped
KEEP_AVAIL = 0.75          # a kept "in" player below this fitness forces a re-plan
HIT_HORIZON = 3            # a -4 hit is judged on the gameweeks it will pay back over: this one and the next two
HIT_NET_MIN = 4.0          # a -4 hit needs this many expected points over HIT_HORIZON gameweeks AFTER the 4 are paid (raw gain >= HIT_COST + 4.0)
HIT_NET_MIN_FLAGGED = 2.5  # ... or this many when it replaces a flagged starter: out, doubtful under HIT_FLAG_AVAIL, or blank this gameweek
HIT_FLAG_AVAIL = 0.75
HIT_CANDIDATES = 25        # a hit's 3-gameweek gain is worked out for this many best swaps (ranked on this + next gameweek)
MAX_HITS = 2
LEAGUE_AVG_TEAM_XG = 1.4   # goals per team per match, for scaling bookmaker goal expectations
HALF_SPLIT = 20            # chips reset at GW20
MODEL_TAG = "m2"           # which expected-points level the logs and learned.json belong to; bump whenever a change moves xp for many players (learn.py fits only
                           # rows saved under the current tag). m1 = everything before v1.5.0; untagged rows count as m1. m2 = v1.5.0: clean-sheet level
                           # (FDR_CS_BASE 0.40 -> 0.23), attack slope (0.06 -> 0.20) and the P(any) + P(60+) minutes model, all in one step.
RESULT_VERSION = 2         # shape of a stored gameweek result; a settled result with an older one is rescored once (v2: subbed-off player kept on the bench)

# Expected-points model knobs (values unchanged; each is a judgement call, backtested by calibrate.py)
MINUTES_FALLING_FACTOR = 0.85   # a regular whose recent minutes fell well below his season share
MINUTES_FALLING_SHARE = 0.6     # ...recent share of minutes below this fraction of his season share
MINUTES_REGULAR_SEASON = 0.5    # ...only judged for players who have played at least this share of the season
MINUTES_BENCHED_BELOW = 45      # ...or whose last appearance was shorter than this
REST_FACTOR = 0.93              # next match is within CONGESTION_DAYS of the last one, or followed by another soon
CONGESTION_DAYS = 3
ROTATION_REPORTED_FACTOR = 0.8  # news says he is being rotated
CAPTAIN_DEF_MARGIN = 1.0       # a defender / keeper only wears the armband when this many xP ahead of the best attacker in the XI
                                # (calibrate_captain.py: +0.13-0.20 captain points a gameweek in both seasons and every seed; high-xP
                                # defenders score 0.73-0.78 of their xP, attackers 0.85-1.01)
COMBINED_FACTOR_FLOOR = 0.85    # rest x minutes x rotation together never cut a player below this (GW13: 0.92 x 0.92 x 0.8 = 0.68 put Haaland at 3.6 xP
                                # at home to Leeds, below Barry; the start-model backtest found rest days add nothing to whether a player starts)
EP_NEXT_WEIGHT = 0.2            # FPL's ep_next mostly repeats form, so it only gets a light weight
# Clean-sheet chance by difficulty rating, fitted on three seasons (calibrate_cs_level.py, docs/cs_level_backtest.json): leave-one-season-out
# it cuts team-level Brier 0.2004 -> 0.1720 and log loss 0.5906 -> 0.5243 and is calibrated in every bucket (the old 0.40 base was against
# a league rate of 0.23: the chance said 0.40 at a neutral fixture, the real rate there is 0.24; the slope was already right).
FDR_CS_BASE, FDR_CS_SLOPE, FDR_CS_RANGE = 0.23, 0.077, (0.05, 0.5)
FDR_ATT_BASE, FDR_ATT_SLOPE = 1.54, 0.20                            # attacking returns by difficulty rating: 0.94 at FDR 3 (as before), 0.20 a step
                                                                    # (was 1.12 / 0.06: team goals by FDR 1-5 run 1.47 / 1.24 / 0.98 / 0.80 / 0.61 x the mean, calibrate_att_slope.py)

# Recent volume boost (Scout-style underperformance signal): a player with lots of recent chances but few goals/assists has his
# recent Understat rates (xG/xA per appearance over his last understat.WINDOW appearances) trusted more. It raises the weight on the
# recent RATES only; it does not credit "goals owed" (a backtest of 2024-25/2025-26 found no rebound for underperformers).
RECENT_BASE_WEIGHT = 0.45         # weight of the recent window in the Understat blend when the volume signal is off (as before)
RECENT_VOLUME_SHOTS = 10          # min shots in recent Understat window
RECENT_VOLUME_CHANCES = 8         # min chances created in recent window
RECENT_VOLUME_MAX_GOALS = 1       # max goals in that window to count as "imminent"
RECENT_VOLUME_MAX_ASSISTS = 1     # max assists in that window
RECENT_VOLUME_WEIGHT_BOOST = 0.0  # was 0.18 (0.45 -> 0.63): backtest (docs/decision_backtest.md) found no gain for goals and slightly worse assist error, because picking players on high recent chance volume also picks noise; set back to 0.18 to re-enable
RECENT_VOLUME_WEIGHT_MAX = 0.70   # the recent weight never goes above this

# Set-piece boosts (small, capped)
PENALTY_TAKER_XG_BOOST = 0.12     # extra expected goals per fixture if primary PK taker (FPL penalties_order == 1), net of penalty xG already in his recent rate
CORNER_TAKER_XA_BOOST = 0.08      # extra expected assists per fixture if high corner volume
CORNER_TAKER_MIN_CORNERS = 15     # season or recent threshold to count as high volume. NOT USED YET: neither FPL nor Understat gives a corners-taken count,
                                  # so first-choice corner duty (corners_and_indirect_freekicks_order == 1) is the stand-in until a real count exists


def _load_doc():
    try:
        import json
        from pathlib import Path
        return json.loads((Path(__file__).resolve().parent / "learned.json").read_text())
    except (OSError, ValueError, AttributeError):
        return {}


def _for_this_model(doc):
    """learned.json as the current expected-points model may use it. A file fitted under another MODEL_TAG (no tag = m1) keeps what does not depend
    on the xp level: the transfer hurdle, the start bands, the rest / minutes / rotation / elite ratios, and also the per-position line as a bridge
    (the level moved by only about 0.2-0.3 xP for defenders and keepers, and switching the line off changed near-tie Plan picks more than the model
    change did). Dropped: the captain-pool shift `top` (a level shift for xp >= 5). learn.py refits the line from rows saved under MODEL_TAG only,
    so the bridge ends once each position has 150 current-tag rows and the new `learned.json` carries the tag."""
    if not doc or doc.get("model") == MODEL_TAG:
        return doc
    return {k: v for k, v in doc.items() if k != "top"}


LEARNED_DOC = _for_this_model(_load_doc())
LEARNED = {p: v for p, v in (LEARNED_DOC.get("per_position") or {}).items() if v.get("applied")}


def learned_factor(label, prior):
    """A multiplier (rest / minutes / rotation) as this season's results measured it, else the hand-set constant (learn.fit_factors)."""
    f = (LEARNED_DOC.get("factors") or {}).get(label) or {}
    return f.get("factor", prior) if f.get("applied") else prior


def elite_weight():
    e = LEARNED_DOC.get("elite") or {}
    return e.get("own_weight", 0.4) if e.get("own_applied") else 0.4


def captain_elite_weight():
    e = LEARNED_DOC.get("elite") or {}
    return e.get("cap_weight", 0.0) if e.get("cap_applied") else 0.0


TEAM = None         # entry id of the dashboard being refreshed (set_team): each AI team is held to its own transfer record


def set_team(team_id):
    global TEAM
    TEAM = None if team_id is None else str(team_id)


def hurdle_mult():
    # the old single `transfers` block belonged to whichever team ran last, so it is never applied
    t = (LEARNED_DOC.get("transfers_by_team") or {}).get(TEAM) or {}
    return t.get("mult", 1.0) if t.get("applied") else 1.0


def shrunk_per90(raw, minutes, pos):
    """A per-90 xG + xA rate pulled towards the position's prior by the same weight model_xp uses (full weight after SHRINK_MINUTES), so a rate built on a few
    games cannot outrank a regular's."""
    w = min(1.0, max(0.0, minutes) / SHRINK_MINUTES)
    pr = PRIOR[pos]
    return w * raw + (1 - w) * (pr["xg"] + pr["xa"])


def free_need(ft, n):
    """Points the n-th free transfer of a plan must add: low only when waiting would waste one (already at the bank cap), else FREE_HURDLE (x learned)."""
    return (MIN_FREE_GAIN if ft - n >= FT_CAP else FREE_HURDLE) * hurdle_mult()


def hit_flagged(out_val):
    """True when the player a hit would sell is flagged: ruled out / doubtful under HIT_FLAG_AVAIL, or has no match this gameweek."""
    return out_val["avail"] < HIT_FLAG_AVAIL or out_val.get("fixture") == "Blank"


def horizon_views(vals):
    """vals re-keyed so squad_score reads one gameweek at a time: [gameweek+0, +1, +2], each {id: {..., "value": that gameweek's xp}}.
    Players without xp3 reuse their xp2."""
    keys = (("xp", "xp"), ("xp2", "xp2"), ("xp3", "xp2"))[:HIT_HORIZON]
    return [{i: {**v, "value": v.get(k, v.get(fb, 0.0))} for i, v in vals.items()} for k, fb in keys]


def hit_gain3(squad, new_squad, views, signal_delta=0.0):
    """Expected points a swap adds over HIT_HORIZON gameweeks: the best-XI score (captain doubled, bench a little) of the squad after the swap
    minus before, summed over the views, plus the capped signal bonus (news, ownership, price)."""
    return sum(squad_score(new_squad, V) - squad_score(squad, V) for V in views) + signal_delta


def hit_check(gain3, flagged):
    """(allowed, net, need, why): a -4 hit is taken only when gain3 - HIT_COST reaches HIT_NET_MIN (HIT_NET_MIN_FLAGGED for a flagged starter).
    The same gate is used by the AI team (plan_transfers / rescore_transfers) and the Plan-tab planner."""
    net = gain3 - HIT_COST
    need = (HIT_NET_MIN_FLAGGED if flagged else HIT_NET_MIN) * hurdle_mult()
    why = (f"-4 hit: {gain3:+.1f} over {HIT_HORIZON} gameweeks, {net:+.1f} after the 4 (needs {need:+.1f}"
           + (", replacing a flagged starter)" if flagged else ")"))
    return net >= need, round(net, 2), round(need, 2), why


def adjust_xp(pos, xp, avail=1.0):
    """Expected points nudged by what this season's graded gameweeks showed (see learn.py): the per-position line, then the shift for the
    captain pool (players the model rates highest). `xp` already carries the chance of playing `avail`; the correction is worked out for the
    fully fit player (xp / avail) and scaled back, so its intercept cannot lift a doubt. 0 stays 0 (unavailable)."""
    if xp <= 0:
        return xp
    av = avail if avail and avail > 0 else 1.0
    return av * _adjust_fit(pos, xp / av)


def _adjust_fit(pos, xp):
    c = LEARNED.get(pos)
    if c:
        xp = learn.apply_line(c["a"], c["b"], xp)
    top = LEARNED_DOC.get("top") or {}        # _for_this_model already dropped it when learned.json belongs to another MODEL_TAG
    if top.get("applied") and xp >= top.get("min_xp", 5.0):
        xp = max(0.0, xp + top.get("shift", 0.0))
    return xp


def _f(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def tenths(x):
    return int(round(float(x) * 10))


def sell_price(buy, now):
    """FPL sell rule, in whole tenths of a million (no float drift): you keep half of any profit
    since you bought (rounded down to 0.1m); if the price has dropped you take the full loss."""
    b, n = tenths(buy), tenths(now)
    return (b + (n - b) // 2 if n > b else n) / 10


# --------------------------------------------------------------------------- expected points
def availability(el):
    """0-1: how likely he is to play (see fitness.chance: next round, else this round, else the news text, else a doubt is 50%)."""
    pct, _src = fitness.chance(el)
    return max(0.0, min(1.0, pct / 100))


# League-typical per-90 rates by position. A season rate over only a few games is noisy, so each
# player's rate is shrunk towards these until they have ~900 minutes (ten full games).
PRIOR = {"GKP": {"xg": 0.0, "xa": 0.0, "cs": 0.30, "dc": 0.0}, "DEF": {"xg": 0.06, "xa": 0.05, "cs": 0.30, "dc": 8.0},
         "MID": {"xg": 0.15, "xa": 0.11, "cs": 0.30, "dc": 7.0}, "FWD": {"xg": 0.35, "xa": 0.09, "cs": 0.30, "dc": 4.0}}
SHRINK_MINUTES = 500.0     # a player's own rate has full weight after ~five full games (regulars' priors above)
DEFCON_THRESHOLD = {"DEF": 10.0, "MID": 12.0, "FWD": 12.0}   # defensive contributions per match for the +2 points


def recent_weight(uwin):
    """Weight (0-0.70) of the player's recent Understat window in the xG/xA blend: RECENT_BASE_WEIGHT, raised by
    RECENT_VOLUME_WEIGHT_BOOST when he shows Scout-style volume without the returns: lots of shots but at most
    RECENT_VOLUME_MAX_GOALS goals, or lots of chances created but at most RECENT_VOLUME_MAX_ASSISTS assists, in the window.
    Window keys come from understat.player_windows: apps, shots, goals, xg, cc (chances created), assists, xa."""
    w = RECENT_BASE_WEIGHT
    if uwin and uwin.get("apps"):
        if (uwin.get("shots", 0) >= RECENT_VOLUME_SHOTS and uwin.get("goals", 0) <= RECENT_VOLUME_MAX_GOALS) or \
           (uwin.get("cc", 0) >= RECENT_VOLUME_CHANCES and uwin.get("assists", 0) <= RECENT_VOLUME_MAX_ASSISTS):
            w = min(RECENT_VOLUME_WEIGHT_MAX, w + RECENT_VOLUME_WEIGHT_BOOST)
    return w


def blend_recent(xg90, xa90, uwin):
    """(xg90, xa90) with the player's recent Understat xG/xA per appearance blended in at recent_weight(uwin); unchanged without a window.
    The single place both model_xp and model_outlook take this from."""
    if not (uwin and uwin.get("apps")):
        return xg90, xa90
    w = recent_weight(uwin) * uwin.get("fresh", 1.0)      # a window from cached (stale) Understat data counts less the older it is (understat.freshness)
    return (1 - w) * xg90 + w * (uwin["xg"] / uwin["apps"]), (1 - w) * xa90 + w * (uwin["xa"] / uwin["apps"])


def set_piece_boosts(el, pos, uwin):
    """(extra expected goals, extra expected assists) per fixture for set-piece duty; both small, capped and 0 for keepers.
    Penalties: FPL's penalties_order == 1 (first-choice taker). His season and recent xG already contain the penalties he has taken, so the
    boost is only the part not yet in his recent rate: PENALTY_TAKER_XG_BOOST minus the penalty xG per appearance in his Understat window
    (shots worth understat.PENALTY_XG = 0.761, summed into the window's pen_xg). Without a window we cannot tell what is already counted, so no penalty boost.
    Corners: corners_and_indirect_freekicks_order == 1, a stand-in for high corner volume (no corners-taken count exists in the data;
    CORNER_TAKER_MIN_CORNERS is therefore not applied). Corner chances are already part of his xA, so this is a deliberately small nudge."""
    if pos == "GKP":
        return 0.0, 0.0
    pk = corner = 0.0
    if el.get("penalties_order") == 1 and uwin and uwin.get("apps") and uwin.get("fresh", 1.0) >= 1.0:   # stale window: not his recent form, so no "already counted" arithmetic
        pens_xg = uwin.get("pen_xg")
        if pens_xg is None:
            return 0.0, 0.0        # window without penalty info (older cache shape): do not guess, never stack blindly
        pk = max(0.0, min(PENALTY_TAKER_XG_BOOST, PENALTY_TAKER_XG_BOOST - pens_xg / uwin["apps"]))
    if el.get("corners_and_indirect_freekicks_order") == 1:
        corner = CORNER_TAKER_XA_BOOST
    return pk, corner


def model_xp(el, fixtures, gws_played, uwin=None, recent=None, minutes=None):
    """Expected points for one gameweek from the player's own numbers and the fixtures:
    minutes security x (appearance + attacking returns + clean sheet + saves - goals conceded + bonus).
    Everything per fixture, summed (double gameweek = two, blank = zero).

    `minutes` = {"any": P(plays at all), "p60": P(plays 60+)} for a fully fit player (minutes_model.minute_probs; fitness and reported
    rotation are applied by the caller, as always). With it the appearance points are P(any) + P(60+) (what FPL pays: 1 for playing, 2 for
    60+) and the clean-sheet points are scaled by P(60+) (FPL only pays a clean sheet for 60+), instead of mp + mp^2 and mp. The attacking,
    saves, conceded, bonus and DEFCON terms keep the minutes share `mp`. Without `minutes` the old formula runs unchanged."""
    if not fixtures:
        return 0.0
    pos = POS[el["element_type"]]
    mins = _f(el.get("minutes"))
    mp = min(1.0, mins / (90.0 * max(1, gws_played)))
    if recent and len(recent) >= 2:
        # what he has actually played in the last few finished gameweeks counts as much as the season
        mp = 0.5 * mp + 0.5 * min(1.0, sum(min(90, m) for m in recent) / (90.0 * len(recent)))
    w = min(1.0, mins / SHRINK_MINUTES)
    pr = PRIOR[pos]
    xg90 = w * _f(el.get("expected_goals_per_90")) + (1 - w) * pr["xg"]
    xa90 = w * _f(el.get("expected_assists_per_90")) + (1 - w) * pr["xa"]
    # recent shot/chance quality (Understat, last few appearances) blended with the season rate; weight raised for high-volume, low-conversion players
    xg90, xa90 = blend_recent(xg90, xa90, uwin)
    attack = xg90 * GOAL_PTS[pos] + xa90 * 3
    # small explicit set-piece boosts (per fixture, then scaled by minutes and availability like the rest of the attacking terms)
    pk_boost, corner_boost = set_piece_boosts(el, pos, uwin)
    attack += pk_boost * GOAL_PTS[pos] + corner_boost * 3
    cs90 = w * _f(el.get("clean_sheets_per_90")) + (1 - w) * pr["cs"]
    xgc90 = _f(el.get("expected_goals_conceded_per_90"))
    saves = _f(el.get("saves_per_90")) / 3 if pos == "GKP" else 0.0
    bonus = _f(el.get("bonus")) / max(1, gws_played) * 0.5 * w
    defcon = 0.0
    thr = DEFCON_THRESHOLD.get(pos)
    if thr:
        # chance of reaching the defensive-contribution threshold (+2): his own per-90 rate (shrunk to the
        # position's typical rate) against the threshold, as a logistic curve
        mu = w * _f(el.get("defensive_contribution_per_90")) + (1 - w) * pr["dc"]
        defcon = 2.0 / (1.0 + math.exp(-(mu - thr) / (0.18 * thr)))
    total = 0.0
    p_any = p60 = None
    if minutes:
        p_any = max(0.0, min(1.0, float(minutes["any"])))
        p60 = max(0.0, min(p_any, float(minutes["p60"])))
    for fx in fixtures:
        fdr = fx.get("fdr") or 3
        fdr_cs = max(FDR_CS_RANGE[0], min(FDR_CS_RANGE[1], FDR_CS_BASE - FDR_CS_SLOPE * (fdr - 3)))
        fdr_att = FDR_ATT_BASE - FDR_ATT_SLOPE * fdr         # easier fixture -> a few more attacking returns
        # With bookmaker odds for this match (fplbase.ODDS) the market's clean-sheet chance and goal expectations replace
        # half of the difficulty-rating guess; without them (most fixtures) it is the rating alone, as before.
        if fx.get("cs") is not None:
            fdr_cs = 0.5 * fdr_cs + 0.5 * max(0.05, min(0.75, fx["cs"]))
        if fx.get("xg_for") is not None:
            fdr_att = 0.5 * fdr_att + 0.5 * max(0.6, min(1.6, fx["xg_for"] / LEAGUE_AVG_TEAM_XG))
        cs = 0.5 * cs90 + 0.5 * fdr_cs
        concede = xgc90 / 2 if pos in ("GKP", "DEF") else 0.0
        if fx.get("xg_against") is not None and pos in ("GKP", "DEF"):
            concede = 0.5 * concede + 0.5 * fx["xg_against"] / 2
        att = attack * fdr_att
        if minutes:
            total += p_any + p60 + mp * (att + saves - concede + bonus + defcon) + p60 * cs * CS_PTS[pos]
        else:
            total += 1 + mp + att + cs * CS_PTS[pos] + saves - concede + bonus + defcon
    return total if minutes else total * mp


def model_outlook(el, fixtures, gws_played, uwin=None, recent=None, minutes=None):
    """The same ingredients as model_xp, kept apart: {mp, goals, assists, cs} for the fixtures given (expected goals and assists
    this gameweek, chance of a clean sheet, share of the game he is expected to play). Used for the Predictions card.
    `minutes` (as in model_xp) is carried through as `p_any` / `p60` for callers that want the probabilities; goals, assists, cs and defcon keep
    the minutes share `mp`, exactly as model_xp's attacking terms do, so the Predictions chances (calibrated on them) do not move."""
    if not fixtures:
        return None
    pos = POS[el["element_type"]]
    mins = _f(el.get("minutes"))
    mp = min(1.0, mins / (90.0 * max(1, gws_played)))
    if recent and len(recent) >= 2:
        mp = 0.5 * mp + 0.5 * min(1.0, sum(min(90, m) for m in recent) / (90.0 * len(recent)))
    w = min(1.0, mins / SHRINK_MINUTES)
    pr = PRIOR[pos]
    xg90 = w * _f(el.get("expected_goals_per_90")) + (1 - w) * pr["xg"]
    xa90 = w * _f(el.get("expected_assists_per_90")) + (1 - w) * pr["xa"]
    xg90, xa90 = blend_recent(xg90, xa90, uwin)      # same blend and set-piece boosts as model_xp (shared helpers, so they cannot drift)
    pk_boost, corner_boost = set_piece_boosts(el, pos, uwin)
    xg90 += pk_boost
    xa90 += corner_boost
    cs90 = w * _f(el.get("clean_sheets_per_90")) + (1 - w) * pr["cs"]
    goals = assists = 0.0
    p_cs_none = 1.0
    thr = DEFCON_THRESHOLD.get(pos)
    p_dc = 0.0
    if thr:     # chance of reaching the defensive-contribution threshold in a match he plays (same curve as model_xp)
        mu = w * _f(el.get("defensive_contribution_per_90")) + (1 - w) * pr["dc"]
        p_dc = 1.0 / (1.0 + math.exp(-(mu - thr) / (0.18 * thr)))
    p_dc_none = 1.0
    for fx in fixtures:
        fdr = fx.get("fdr") or 3
        fdr_cs = max(FDR_CS_RANGE[0], min(FDR_CS_RANGE[1], FDR_CS_BASE - FDR_CS_SLOPE * (fdr - 3)))
        fdr_att = FDR_ATT_BASE - FDR_ATT_SLOPE * fdr
        if fx.get("cs") is not None:
            fdr_cs = 0.5 * fdr_cs + 0.5 * max(0.05, min(0.75, fx["cs"]))
        if fx.get("xg_for") is not None:
            fdr_att = 0.5 * fdr_att + 0.5 * max(0.6, min(1.6, fx["xg_for"] / LEAGUE_AVG_TEAM_XG))
        goals += xg90 * fdr_att * mp
        assists += xa90 * fdr_att * mp
        p_cs_none *= 1 - (0.5 * cs90 + 0.5 * fdr_cs)
        p_dc_none *= 1 - p_dc * mp
    out = {"mp": mp, "goals": goals, "assists": assists, "cs": 1 - p_cs_none, "defcon": 1 - p_dc_none}
    if minutes:
        out["p_any"], out["p60"] = minutes["any"], minutes["p60"]
    return out


HAUL_POINTS = 10     # a "haul": 10+ points in the gameweek (doubled as captain: 20+)
# actual = a + b x raw chance per position, fitted on two seasons of players rated 3+ xP (calibrate_upside.py, "haul_fit"): the raw Poisson
# figure was too low for small chances and too high for defenders (8% said, 4-6% happened). Keepers: saves are not in the raw figure, so
# it is their base rate (about 4%).
HAUL_CAL = {"GKP": (0.041, 0.0), "DEF": (0.031, 0.333), "MID": (0.026, 0.805), "FWD": (0.039, 0.696)}


def _poisson(lam, kmax=4):
    p = [math.exp(-lam) * lam ** k / math.factorial(k) for k in range(kmax)]
    return p + [max(0.0, 1.0 - sum(p))]          # last bucket = kmax or more


def _bonus_guess(pos, g, a, cs):
    """Rough bonus for a match line (FPL's BPS rewards goals most, then assists; a defender's clean sheet earns some)."""
    if g >= 2 or (g >= 1 and a >= 1):
        return 3
    if g == 1:
        return 2 if pos in ("GKP", "DEF", "MID") else 1
    if a >= 1:
        return 1
    return 1 if (cs and pos in ("GKP", "DEF")) else 0


def haul_chance(outlook, pos, scale=1.0):
    """Chance of HAUL_POINTS+ in the gameweek from model_outlook (expected goals / assists, clean sheet and DEFCON chance, share of the
    game): he plays with probability mp, then goals and assists are Poisson at their per-appearance rate, clean sheet and DEFCON are
    yes/no, and bonus is guessed from the line. A double gameweek is treated as one long match (rates added), which slightly understates
    it. `scale` is the backtest's calibration (calibrate_upside.py). None without an outlook."""
    if not outlook:
        return None
    mp = max(0.0, min(1.0, outlook.get("mp") or 0.0))
    if mp <= 0:
        return 0.0
    pg, pa = _poisson(outlook["goals"] / mp), _poisson(outlook["assists"] / mp)
    cs, dc = outlook.get("cs") or 0.0, min(1.0, (outlook.get("defcon") or 0.0) / mp)
    p = 0.0
    for g, qg in enumerate(pg):
        for a, qa in enumerate(pa):
            for c, qc in ((1, cs), (0, 1 - cs)):
                for d, qd in ((1, dc), (0, 1 - dc)):
                    pts = 2 + g * GOAL_PTS[pos] + 3 * a + c * CS_PTS[pos] + 2 * d + _bonus_guess(pos, g, a, c)
                    if pts >= HAUL_POINTS:
                        p += qg * qa * qc * qd
    return max(0.0, min(1.0, p * mp * scale))


def haul_cal(raw, pos):
    """The calibrated haul chance shown on the pages (None = no figure: not available or no fixture)."""
    if raw is None or raw <= 0:          # no minutes, no haul: the intercept is for players who play
        return 0.0
    a, b = HAUL_CAL[pos]
    return max(0.0, min(1.0, a + b * raw))


def player_values(boot, fix_next, fix_after, gws_played, uwins=None, risk=None, fix_third=None, ahead=0):
    """{element id: {xp, xp2, xp3, value, fixture label...}} for everyone; value = xp + weight * xp2. xp3 (the gameweek after next, for the -4 hit
    test) comes from `fix_third` when given; without it xp3 = xp2. `ahead` = how many gameweeks after the next one `fix_next` is (the planners
    score later gameweeks one at a time). A doubt fades with distance by the one shared curve, fitness.fade."""
    out = {}
    risk = risk or {}
    rec = risk.get("recent_minutes") or {}
    club_rest = risk.get("club_rest") or {}
    rot_names = risk.get("rot_names") or {}
    rstats, tmatches = risk.get("recent_stats") or {}, risk.get("team_matches") or {}
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    for el in boot["elements"]:
        av = availability(el)
        flags, factor, adjf = [], 1.0, []
        recent = rec.get(el["id"])
        if recent and len(recent) >= 2:
            season = min(1.0, _f(el.get("minutes")) / (90.0 * max(1, gws_played)))
            share = sum(min(90, m) for m in recent) / (90.0 * len(recent))
            if season >= MINUTES_REGULAR_SEASON and (share < MINUTES_FALLING_SHARE * season or recent[-1] < MINUTES_BENCHED_BELOW):
                flags.append(f"minutes falling ({' → '.join(str(m) for m in recent)})"); mf = learned_factor("minutes", MINUTES_FALLING_FACTOR); factor *= mf
                adjf.append({"why": flags[-1], "factor": mf, "label": "minutes"})
        cr = club_rest.get(el["team"]) or {}
        rest_why = []
        if cr.get("rest_days") is not None and cr["rest_days"] <= CONGESTION_DAYS:
            rest_why.append(f"only {cr['rest_days']}d rest before its next match")
        if cr.get("turnaround") is not None and cr["turnaround"] <= CONGESTION_DAYS:
            rest_why.append(f"plays again {cr['turnaround']}d after its next match")
        if rest_why:            # one congested gameweek is one rest cut, however many sides of it are tight
            flags.extend(rest_why); rf = learned_factor("rest", REST_FACTOR); factor *= rf
            adjf.append({"why": " · ".join(rest_why), "factor": rf, "label": "rest"})
        rot_txt = rot_names.get(f"id:{el['id']}") or rot_names.get(el["web_name"])
        if rot_txt:
            flags.append(f"rotation reported: {str(rot_txt)[:90]}"); of = learned_factor("rotation", ROTATION_REPORTED_FACTOR); factor *= of
            adjf.append({"why": flags[-1], "factor": of, "label": "rotation"})
        if adjf and factor < COMBINED_FACTOR_FLOOR:   # recorded as its own factor so the product of adj_factors is still what was applied
            adjf.append({"why": f"combined cut capped at ×{COMBINED_FACTOR_FLOOR:g}", "factor": round(COMBINED_FACTOR_FLOOR / factor, 4), "label": "cap"})
            factor = COMBINED_FACTOR_FLOOR
        f1, f2 = fix_next.get(el["team"], []), fix_after.get(el["team"], [])
        uw = (uwins or {}).get(el["id"])
        mins = minutes_model.minute_probs(el, rstats.get(el["id"]), tmatches.get(el["team"]))       # None without history: the old mp formula runs
        days = lambda fx: [x["date"] for x in fx if x.get("date")]
        av1 = fitness.ahead_avail(el, av, ahead, days(f1))
        av2 = fitness.ahead_avail(el, av, ahead + 1, days(f2))
        full = model_xp(el, f1, gws_played, uw, recent, mins) * factor
        m1 = full * av
        ep = _f(el.get("ep_next"), None) if el.get("ep_next") not in (None, "") else None
        # ep_next mirrors recent form this season (a light recency nudge) and is per fixture, so it is scaled
        # by fitness and by the number of fixtures like the model's own figure
        xp1 = ((1 - EP_NEXT_WEIGHT) * m1 + EP_NEXT_WEIGHT * ep * factor * len(f1)) if ep is not None and f1 else m1      # FPL's ep_next already includes its own chance-of-playing
        xp1 = xp1 / av * av1 if av > 0 else full * av1       # out now, back by then: the model's own figure (his ep_next is 0)
        xp2 = model_xp(el, f2, gws_played, uw, recent, mins) * av2 * factor
        raw1 = xp1
        f3 = (fix_third or {}).get(el["team"], []) if fix_third is not None else None
        av3 = fitness.ahead_avail(el, av, ahead + 2, days(f3 or []))
        xp3 = (model_xp(el, f3, gws_played, uw, recent, mins) * av3 * factor) if f3 is not None else None
        pos_ = POS[el["element_type"]]
        haul = haul_cal(haul_chance(model_outlook(el, f1, gws_played, uw, recent, mins), pos_) * factor, pos_) * av1 if (f1 and av1 > 0) else 0.0
        xp1, xp2 = adjust_xp(pos_, xp1, av1), adjust_xp(pos_, xp2, av2)
        xp3 = xp2 if xp3 is None else adjust_xp(pos_, xp3, av3)
        label = " + ".join(f"{fx['opp']} ({fx['side']})" for fx in f1) or "Blank"
        out[el["id"]] = {
            "id": el["id"], "name": el["web_name"], "pos": POS[el["element_type"]], "team": el["team"],
            "club": teams[el["team"]], "cost": el["now_cost"] / 10, "xp": round(xp1, 2), "xp_raw": round(raw1, 2), "xp2": round(xp2, 2), "xp3": round(xp3, 2),
            "value": xp1 + NEXT_WEIGHT * xp2, "fixture": label, "fdr": (f1[0].get("fdr") if f1 else None),
            "avail": av if av > 0 else av1, "status": el.get("status"), "news": el.get("news") or "", "owned": _f(el.get("selected_by_percent")),
            "risks": flags, "adj_factors": adjf, "haul": round(haul, 3),
        }
    return out


# --------------------------------------------------------------------------- lineups
def pick_xi(ids, vals, key="value"):
    """Best legal XI from 15 ids: one keeper, the position minimums, then best remaining. `key` is "value"
    (this + next gameweek, for transfer decisions) or "xp" (this gameweek only, for the lineup actually played)."""
    by = {p: sorted([i for i in ids if vals[i]["pos"] == p], key=lambda i: -vals[i][key]) for p in XI_MIN}
    xi = [by["GKP"][0]]
    counts = {"GKP": 1, "DEF": 0, "MID": 0, "FWD": 0}
    for p in ("DEF", "MID", "FWD"):
        for i in by[p][:XI_MIN[p]]:
            xi.append(i); counts[p] += 1
    rest = sorted([i for p in ("DEF", "MID", "FWD") for i in by[p] if i not in xi], key=lambda i: -vals[i][key])
    for i in rest:
        if len(xi) >= 11:
            break
        p = vals[i]["pos"]
        if counts[p] < XI_MAX[p]:
            xi.append(i); counts[p] += 1
    bench_gk = [i for i in by["GKP"][1:]]
    bench_out = sorted([i for i in ids if i not in xi and vals[i]["pos"] != "GKP"], key=lambda i: -vals[i][key])
    return xi, bench_gk + bench_out


def captain_order(xi, vals, key="xp", bonus=None):
    """XI ids best captain first: highest `key` (plus an optional per-id `bonus`), except that a defender / keeper at the top yields to the
    best MID / FWD unless he is CAPTAIN_DEF_MARGIN ahead. The one captain rule for the AI, the Plan tab, logged lineups and You vs AI."""
    sc = lambda i: vals[i][key] + ((bonus or {}).get(i) or 0)
    ranked = sorted(xi, key=lambda i: -sc(i))
    if len(ranked) > 1 and vals[ranked[0]]["pos"] in ("GKP", "DEF"):
        att = next((i for i in ranked if vals[i]["pos"] in ("MID", "FWD")), None)
        if att is not None and sc(ranked[0]) - sc(att) < CAPTAIN_DEF_MARGIN:
            ranked.remove(att)
            ranked.insert(0, att)
    return ranked


def squad_score(ids, vals):
    xi, bench = pick_xi(ids, vals)
    score = sum(vals[i]["value"] for i in xi) + vals[captain_order(xi, vals, "value")[0]]["value"]  # captain doubled: the one who would wear the armband
    outfield_bench = [i for i in bench if vals[i]["pos"] != "GKP"][:3]
    # the tiny cost term breaks ties towards cheaper cover so spare money can be moved to the XI
    return score + BENCH_WEIGHT * sum(vals[i]["value"] for i in outfield_bench) - 0.004 * sum(vals[i]["cost"] for i in ids)


def formation(xi, vals):
    c = {"DEF": 0, "MID": 0, "FWD": 0}
    for i in xi:
        if vals[i]["pos"] in c:
            c[vals[i]["pos"]] += 1
    return f"{c['DEF']}-{c['MID']}-{c['FWD']}"


def _club_ok(ids, vals, new_id=None, drop_id=None):
    n = {}
    for i in ids:
        if i != drop_id:
            n[vals[i]["team"]] = n.get(vals[i]["team"], 0) + 1
    if new_id is not None:
        n[vals[new_id]["team"]] = n.get(vals[new_id]["team"], 0) + 1
    return all(v <= 3 for v in n.values())


# --------------------------------------------------------------------------- squad building
def build_squad(vals, budget):
    """Initial 15 within `budget`. Bench first: the best playing 4.0-4.6m outfield cover and the
    cheapest sensible second keeper, so the money goes where points are. Then the rest by
    Lagrangian greedy (value - lambda * price, bisecting lambda so the cost fits), then repeated
    best-improvement swaps over the whole squad until nothing improves."""
    pool = [v for v in vals.values() if v["avail"] > 0 and v["cost"] > 0]
    fodder = []
    gk_min = min(v["cost"] for v in pool if v["pos"] == "GKP")
    gk2 = sorted((v for v in pool if v["pos"] == "GKP" and v["cost"] <= gk_min + 0.5), key=lambda v: -v["value"])
    if gk2:
        fodder.append(gk2[0]["id"])
    cover = sorted((v for v in pool if v["pos"] in ("DEF", "MID") and v["cost"] <= 4.6 and v["avail"] >= 0.9 and v["xp"] > 0),
                   key=lambda v: -v["value"])
    clubs0 = {}
    for v in ([vals[i] for i in fodder] + cover):
        if len([i for i in fodder if vals[i]["pos"] != "GKP"]) >= 3:
            break
        if v["id"] in fodder or clubs0.get(v["team"], 0) >= 2:
            continue
        fodder.append(v["id"]); clubs0[v["team"]] = clubs0.get(v["team"], 0) + 1
    need = dict(SQUAD_SIZE)
    for i in fodder:
        need[vals[i]["pos"]] -= 1
    fod_cost = sum(vals[i]["cost"] for i in fodder)
    fod_clubs = {}
    for i in fodder:
        fod_clubs[vals[i]["team"]] = fod_clubs.get(vals[i]["team"], 0) + 1

    def greedy(lam):
        chosen, clubs = [], dict(fod_clubs)
        for pos, k in need.items():
            cand = sorted((v for v in pool if v["pos"] == pos and v["id"] not in fodder), key=lambda v: -(v["value"] - lam * v["cost"]))
            n = 0
            for v in cand:
                if n >= k:
                    break
                if clubs.get(v["team"], 0) >= 3:
                    continue
                chosen.append(v["id"]); clubs[v["team"]] = clubs.get(v["team"], 0) + 1; n += 1
        return chosen

    lo, hi = 0.0, 4.0
    best = greedy(hi)
    for _ in range(30):
        mid = (lo + hi) / 2
        g = greedy(mid)
        if sum(vals[i]["cost"] for i in g) + fod_cost <= budget + 1e-9:
            best, hi = g, mid
        else:
            lo = mid
    squad = list(best) + fodder
    cands = [v for v in pool if v["value"] > 0.4]
    for _ in range(80):
        cur = squad_score(squad, vals)
        spent = sum(vals[i]["cost"] for i in squad)
        top = (0.0, None, None)
        for out in squad:
            for v in cands:
                if v["pos"] != vals[out]["pos"] or v["id"] in squad:
                    continue
                if spent - vals[out]["cost"] + v["cost"] > budget + 1e-9:
                    continue
                if not _club_ok(squad, vals, v["id"], out):
                    continue
                new = [v["id"] if i == out else i for i in squad]
                gain = squad_score(new, vals) - cur
                if gain > top[0] + 1e-9:
                    top = (gain, out, v["id"])
        if top[1] is None or top[0] < 0.003:
            break
        squad = [top[2] if i == top[1] else i for i in squad]
    # Pair moves: one swap alone can't shift money (cheapen one slot to fund an upgrade elsewhere).
    top_by_pos = {pos: sorted((v for v in cands if v["pos"] == pos), key=lambda v: -v["value"])[:35] for pos in SQUAD_SIZE}
    cheap_by_pos = {pos: sorted((v for v in cands if v["pos"] == pos), key=lambda v: v["cost"])[:25] for pos in SQUAD_SIZE}
    for _ in range(4):
        cur = squad_score(squad, vals)
        spent = sum(vals[i]["cost"] for i in squad)
        best = (0.003, None)
        for a in squad:
            for down in cheap_by_pos[vals[a]["pos"]]:
                if down["id"] in squad or down["cost"] >= vals[a]["cost"] or not _club_ok(squad, vals, down["id"], a):
                    continue
                s1 = [down["id"] if i == a else i for i in squad]
                spent1 = spent - vals[a]["cost"] + down["cost"]
                for b in s1:
                    if b == down["id"]:
                        continue
                    for up in top_by_pos[vals[b]["pos"]]:
                        if up["id"] in s1 or up["cost"] <= vals[b]["cost"]:
                            continue
                        if spent1 - vals[b]["cost"] + up["cost"] > budget + 1e-9 or not _club_ok(s1, vals, up["id"], b):
                            continue
                        gain = squad_score([up["id"] if i == b else i for i in s1], vals) - cur
                        if gain > best[0]:
                            best = (gain, [up["id"] if i == b else i for i in s1])
        if best[1] is None:
            break
        squad = best[1]
    return squad


def plan_transfers(squad, buys, bank, ft, vals, signals=None):
    """Best set of swaps from the current squad: free transfers must add MIN_FREE_GAIN each, hits
    must clear hit_check (net HIT_NET_MIN over HIT_HORIZON gameweeks after the -4; HIT_NET_MIN_FLAGGED for a flagged starter). Prices: sell at FPL sell value, buy at today's price."""
    squad = list(squad)
    moves, bank_now = [], bank
    hits, views = 0, None
    signals = signals or {}      # {id: {"adj", "reasons"}}: news, elite ownership, price momentum, set pieces (see ai_run)
    adj = lambda i: (signals.get(i) or {}).get("adj_ai", 0.0)
    for n in range(ft + MAX_HITS):
        cur = squad_score(squad, vals)
        top = (0.0, None, None, 0.0)
        cands = []
        for out in squad:
            sell = sell_price(buys.get(out, vals[out]["cost"]), vals[out]["cost"])
            for v in vals.values():
                if v["pos"] != vals[out]["pos"] or v["id"] in squad or v["avail"] <= 0:
                    continue
                if v["value"] + adj(v["id"]) <= vals[out]["value"] + adj(out) or v["cost"] > bank_now + sell + 1e-9:
                    continue
                if not _club_ok(squad, vals, v["id"], out):
                    continue
                gain = squad_score([v["id"] if i == out else i for i in squad], vals) - cur + adj(v["id"]) - adj(out)
                if n >= ft:
                    cands.append((gain, out, v["id"], sell))
                elif gain > top[0]:
                    top = (gain, out, v["id"], sell)
        hit_info = None
        if n >= ft:      # a hit is ranked on its gain over HIT_HORIZON gameweeks (the best few by this-and-next first), the figure hit_check judges
            views = views or horizon_views(vals)
            best3 = None
            for gain, out, inn, sell in sorted(cands, reverse=True)[:HIT_CANDIDATES]:
                g3 = hit_gain3(squad, [inn if i == out else i for i in squad], views, adj(inn) - adj(out))
                if best3 is None or g3 > best3[0]:
                    best3 = (g3, gain, out, inn, sell)
            if best3 is None:
                break
            ok, net, need_h, why_h = hit_check(best3[0], hit_flagged(vals[best3[2]]))
            if not ok:
                break
            top = (best3[1], best3[2], best3[3], best3[4])
            hit_info = {"gain3": round(best3[0], 2), "hit_net": net, "hit_need": need_h, "hit_why": why_h, "flagged": hit_flagged(vals[best3[2]])}
        elif top[1] is None or top[0] < free_need(ft, n):
            break
        gain, out, inn, sell = top
        moves.append({"out": out, "in": inn, "gain": round(gain, 2), "hit": n >= ft, "sell": sell,
                      "bought_at": buys.get(out, vals[out]["cost"]), "cost_in": vals[inn]["cost"],
                      "adj": round(adj(inn) - adj(out), 2), "reasons_in": (signals.get(inn) or {}).get("reasons", []),
                      "reasons_out": (signals.get(out) or {}).get("reasons", []), **(hit_info or {})})
        bank_now = round((tenths(bank_now) + tenths(sell) - tenths(vals[inn]["cost"])) / 10, 1)
        buys = dict(buys); buys[inn] = vals[inn]["cost"]
        squad = [inn if i == out else i for i in squad]
        hits += 1 if n >= ft else 0
    return squad, moves, bank_now, hits, buys


def rescore_transfers(state, vals, prev_moves, signals=None):
    """Re-apply the previous plan's transfers (pairs of out_id -> in_id) to the carried squad with today's values
    and the same scoring plan_transfers uses. Returns (squad, moves, bank, hits, buys) like plan_transfers, or None
    if any move is no longer legal (out player gone, in player unavailable / unaffordable / club limit) or has
    decayed (gain below KEEP_FLOOR, in player under KEEP_AVAIL fitness)."""
    squad = [int(i) for i in state["squad"]]
    buys = {int(k): v for k, v in state["buys"].items()}
    bank_now, ft = state["bank"], state["ft"]
    signals = signals or {}
    adj = lambda i: (signals.get(i) or {}).get("adj_ai", 0.0)
    moves, hits, views = [], 0, None
    for n, (out, inn) in enumerate(prev_moves):
        if out not in squad or inn in squad or out not in vals or inn not in vals:
            return None
        if vals[inn]["avail"] <= 0 or vals[inn]["avail"] < KEEP_AVAIL or vals[inn]["pos"] != vals[out]["pos"]:
            return None
        sell = sell_price(buys.get(out, vals[out]["cost"]), vals[out]["cost"])
        if vals[inn]["cost"] > bank_now + sell + 1e-9 or not _club_ok(squad, vals, inn, out):
            return None
        cur = squad_score(squad, vals)
        gain = squad_score([inn if i == out else i for i in squad], vals) - cur + adj(inn) - adj(out)
        hit_info = None
        if n >= ft:                      # a kept -4 hit must still clear the same gate as a new one
            views = views or horizon_views(vals)
            g3 = hit_gain3(squad, [inn if i == out else i for i in squad], views, adj(inn) - adj(out))
            ok, net, need_h, why_h = hit_check(g3, hit_flagged(vals[out]))
            if not ok:
                return None
            hit_info = {"gain3": round(g3, 2), "hit_net": net, "hit_need": need_h, "hit_why": why_h, "flagged": hit_flagged(vals[out])}
        elif gain < KEEP_FLOOR:
            return None
        moves.append({"out": out, "in": inn, "gain": round(gain, 2), "hit": n >= ft, "sell": sell,
                      "bought_at": buys.get(out, vals[out]["cost"]), "cost_in": vals[inn]["cost"],
                      "adj": round(adj(inn) - adj(out), 2), "reasons_in": (signals.get(inn) or {}).get("reasons", []),
                      "reasons_out": (signals.get(out) or {}).get("reasons", []), **(hit_info or {})})
        bank_now = round((tenths(bank_now) + tenths(sell) - tenths(vals[inn]["cost"])) / 10, 1)
        buys = dict(buys); buys[inn] = vals[inn]["cost"]
        squad = [inn if i == out else i for i in squad]
        hits += 1 if n >= ft else 0
    return squad, moves, bank_now, hits, buys


def keep_previous(state, vals, prev, new_plan, signals=None):
    """Hysteresis: the rescored previous transfers (same shape as plan_transfers' result) if they should stay,
    else None. They stay while still legal and the fresh plan does not beat them by HYSTERESIS."""
    if set(_pairs(prev)) == set(_pairs(new_plan)):
        return None                      # nothing to keep: identical moves
    kept = rescore_transfers(state, vals, _pairs(prev), signals)
    if kept is None or _net_gain(new_plan["transfers"]) - _net_gain(kept[1]) >= HYSTERESIS:
        return None
    return kept


def _net_gain(moves):
    """What a set of moves is worth. A hit counts as the gate judged it, net of the 4 over HIT_HORIZON gameweeks: on this gameweek's gain alone every
    approved hit looked like a loss, so a hit that appeared after the first plan of the week was always thrown out again."""
    return sum((m["hit_net"] if m.get("hit_net") is not None else m["gain"] - HIT_COST) if m["hit"] else m["gain"] for m in moves)


# --------------------------------------------------------------------------- plans
def _why(v, uwin, role):
    xp_txt = f"xP {v['xp']:.1f}"
    if v.get("adj_factors"):
        xp_txt += " (" + ", ".join(f"{a.get('label', 'adj')} ×{a['factor']:g}" for a in v["adj_factors"]) + ")"
    bits = [xp_txt, v["fixture"] + (f" FDR {v['fdr']}" if v["fdr"] else "")]
    if uwin and uwin.get("apps"):
        if v["pos"] != "GKP" and (uwin.get("sot") or uwin.get("big") or uwin.get("cc")):
            bits.append(f"{uwin.get('sot', 0)} SoT, {uwin.get('big', 0)} big chances, {uwin.get('cc', 0)} chances created in last {uwin['apps']}")
    if v["avail"] < 1:
        bits.append(f"{int(v['avail'] * 100)}% fit" + (f" ({v['news']})" if v["news"] else ""))
    bits.extend("risk: " + r for r in v.get("risks", []))
    return " · ".join(bits)


def make_plan(gw, deadline, vals, state, uwins, now, signals=None, forced=None):
    """Compute (not lock) the plan for `gw` from the carried squad (or build the initial one)."""
    initial = not state.get("squad")
    plan = {"gw": gw, "deadline": deadline.isoformat(), "lock_at": (deadline - timedelta(hours=LOCK_HOURS)).isoformat(),
            "locked": False, "locked_at": None, "computed_at": now.isoformat(), "initial": initial}
    if initial:
        squad = build_squad(vals, state["budget"])
        spent = round(sum(vals[i]["cost"] for i in squad), 1)
        buys = {i: vals[i]["cost"] for i in squad}
        bank, moves, hits, ft_before = round(state["budget"] - spent, 1), [], 0, None
    else:
        ft_before = state["ft"]
        buys = {int(k): v for k, v in state["buys"].items()}
        if forced is not None:       # hysteresis: the previous plan's transfers, rescored (see choose_transfers)
            squad, moves, bank, hits, buys = forced
        else:
            squad, moves, bank, hits, buys = plan_transfers([int(i) for i in state["squad"]], buys, state["bank"], ft_before, vals, signals)
    xi, bench = pick_xi(squad, vals, "xp")          # the lineup played is chosen on this gameweek's expected points
    cw = captain_elite_weight()       # 0 until this season's results show the top managers' captain choice adds something (learn.fit_elite)
    ranked = captain_order(xi, vals, "xp", {i: cw * (vals[i].get("e_cap") or 0) for i in xi})
    captain = ranked[0]
    vice = next((i for i in ranked[1:] if vals[i]["team"] != vals[captain]["team"]), ranked[1])
    ft_after = None if ft_before is None else max(0, ft_before - len(moves))
    plan.update({
        "squad": [{**{k: vals[i][k] for k in ("id", "name", "pos", "club", "cost", "xp", "fixture", "fdr", "avail")},
                   "news": vals[i]["news"], "risks": vals[i].get("risks", []), "adj_factors": vals[i].get("adj_factors", []),
                   "buy": buys.get(i, vals[i]["cost"]), "why": _why(vals[i], (uwins or {}).get(i), "")} for i in xi + bench],
        "xi": xi, "bench": bench, "captain": captain, "vice": vice, "formation": formation(xi, vals),
        "transfers": [{"out": vals[m["out"]]["name"], "out_id": m["out"], "in": vals[m["in"]]["name"], "in_id": m["in"],
                       "gain": m["gain"], "xp_in": vals[m["in"]]["xp"], "xp_out": vals[m["out"]]["xp"], "hit": m["hit"], "sell": m["sell"], "bought_at": m["bought_at"], "cost_in": m["cost_in"],
                       "adj": m.get("adj", 0), "reasons_in": m.get("reasons_in", []), "reasons_out": m.get("reasons_out", []),
                       **{k: m[k] for k in ("gain3", "hit_net", "hit_need", "hit_why", "flagged") if k in m}} for m in moves],
        "hits": hits, "hit_cost": hits * HIT_COST, "ft_before": ft_before, "ft_after": ft_after, "bank": bank,
        "squad_cost": round(sum(vals[i]["cost"] for i in squad), 1),
        # what the squad would sell for today (FPL profit-share rule) - the money that really counts
        "sell_value": round(sum(sell_price(buys.get(i, vals[i]["cost"]), vals[i]["cost"]) for i in squad), 1),
        "xp_xi": round(sum(vals[i]["xp"] for i in xi) + vals[captain]["xp"], 1), "chip": None,
        "buys": {str(k): v for k, v in buys.items()},
    })
    return plan


# --------------------------------------------------------------------------- scoring
def _valid_formation(xi, pos_of):
    c = {"GKP": 0, "DEF": 0, "MID": 0, "FWD": 0}
    for i in xi:
        c[pos_of[i]] += 1
    return c["GKP"] == 1 and all(c[p] >= XI_MIN[p] for p in XI_MIN) and all(c[p] <= XI_MAX[p] for p in XI_MAX)


def score_plan(plan, live, final):
    """Points the locked plan made, using FPL's live minutes/points, with FPL auto-sub and
    captaincy rules. `live` is {id: {"minutes", "points"}}."""
    pos_of = {p["id"]: p["pos"] for p in plan["squad"]}
    name_of = {p["id"]: p["name"] for p in plan["squad"]}
    got = lambda i: (live.get(i) or {}).get("points", 0)
    played = lambda i: ((live.get(i) or {}).get("minutes", 0) or 0) > 0
    xi, bench = list(plan["xi"]), list(plan["bench"])
    subs, swaps = [], []
    # Until the gameweek is over a player on 0 minutes may simply not have kicked off yet: no auto-sub or
    # vice-captain promotion is applied (they would show up and then reverse), so the total is a floor.
    gk_bench = [b for b in bench if pos_of[b] == "GKP"] if final else []
    for b in gk_bench:
        starter = next((s for s in xi if pos_of[s] == "GKP"), None)
        if starter is not None and not played(starter) and played(b):
            xi[xi.index(starter)] = b; subs.append({"out": name_of[starter], "in": name_of[b]}); swaps.append((starter, b))
    for b in [b for b in bench if pos_of[b] != "GKP"] if final else []:
        if not played(b):
            continue
        for s in xi:
            if pos_of[s] == "GKP" or played(s):
                continue
            trial = [b if i == s else i for i in xi]
            if _valid_formation(trial, pos_of):
                xi = trial; subs.append({"out": name_of[s], "in": name_of[b]}); swaps.append((s, b)); break
    cap = plan["captain"] if (not final or played(plan["captain"]) or not played(plan["vice"])) else plan["vice"]
    mult = 3 if plan.get("chip") == "3xc" else 2
    came_on = {b for _, b in swaps}
    lines = [{"id": i, "name": name_of[i], "pos": pos_of[i], "pts": got(i), "mult": mult if i == cap else 1,
              "played": played(i), **({"sub": "in"} if i in came_on else {})} for i in xi]
    gross = sum(l["pts"] * l["mult"] for l in lines)
    bench_pts = sum(got(b) for b in bench if b not in xi)
    if plan.get("chip") == "bboost":
        gross += bench_pts                       # Bench Boost: the bench scores too
    went_off = {b: o for o, b in swaps}          # a player who came on leaves his slot on the bench to the one he replaced
    bench_lines = [{"id": o, "name": name_of[o], "pos": pos_of[o], "pts": got(o), "played": played(o), "off": True} if b in went_off else
                   {"id": b, "name": name_of[b], "pos": pos_of[b], "pts": got(b), "played": played(b)}
                   for b in bench for o in [went_off.get(b)]]
    return {"points": gross - plan.get("hit_cost", 0), "gross": gross, "hits": plan.get("hit_cost", 0),
            "captain": name_of[cap], "lines": lines, "autosubs": subs, "bench_pts": bench_pts, "bench_lines": bench_lines, "final": final,
            "provisional": not final}


# --------------------------------------------------------------------------- main entry
VERSION = 3   # v2: copy of the user's team; v3: same, with prices/sell values in exact tenths


def new_state(clone, start_gw, now):
    """The AI team begins as a snapshot of your team - same 15 players at the prices you paid, same
    bank, same free transfers, same chips, same points so far - and plays on its own from then on."""
    return {"version": VERSION, "start_gw": start_gw, "cloned_from_gw": clone["gw"], "cloned_at": now.isoformat(),
            "budget": round(clone["sell_value"] + clone["bank"], 1), "bank": round(clone["bank"], 1), "ft": int(clone["ft"]),
            "squad": [int(i) for i in clone["squad"]], "buys": {str(k): v for k, v in clone["buys"].items()},
            "chips_used": dict(clone["chips_used"]), "plan": None, "history": {}, "changes": []}


from ai_changes import _flag_text, _pairs, _move_text, _transfer_cause, diff_plans, _entry_pairs, merge_changes, watch_locked  # noqa: E402,F401  (split out; re-exported)


def apply_chips(plan, state, gw, deadline, ctx, gws_played, now):
    """Decide whether the AI plays a chip this gameweek (see ai_chips) and put it in the plan. Triple Captain and Bench Boost just
    flag the plan; Free Hit and Wildcard replace the squad (the Free Hit squad is not carried forward, see update)."""
    import ai_chips
    plan["chip_watch"] = {}
    if plan.get("initial"):
        return plan
    avail = ai_chips.available(state.get("chips_used"), gw)
    if not avail:
        return plan
    boot = ctx["boot"]
    events = {e["id"]: e for e in boot["events"]}
    gws = [g for g in ai_chips.gws_needed(avail, gw) if g in events]
    vals_by_gw = [player_values(boot, ctx["fix_scan"](g), ctx["fix_scan"](g + 1) if g + 1 in events else {}, gws_played, ctx.get("uwins"), ctx.get("risk"), ahead=g - gw) for g in gws]
    squad = [p["id"] for p in plan["squad"]]
    buys = {int(k): v for k, v in plan["buys"].items()}
    dec = ai_chips.decide(squad, buys, plan["bank"], gw, state.get("chips_used"), vals_by_gw)
    plan["chip_watch"] = dec["watch"]
    chip, vals = dec["chip"], vals_by_gw[0]
    if not chip:
        return plan
    info = {"name": ai_chips.NAMES[chip], "reason": dec["reason"]}
    if chip in ("3xc", "bboost"):
        plan["chip"], plan["chip_info"] = chip, info
        plan["xp_xi"] = round(plan["xp_xi"] + (vals[plan["captain"]]["xp"] if chip == "3xc" else sum(vals[i]["xp"] for i in plan["bench"])), 1)
        return plan
    old = [int(i) for i in state["squad"]]
    old_buys = {int(k): v for k, v in state["buys"].items()}
    new = dec["squad"]
    keep = [i for i in new if i in old]
    spend = sum(T_sell(old_buys, vals, i) for i in keep) + sum(vals[i]["cost"] for i in new if i not in old)
    bank = round(dec["money"] - spend, 1)
    if bank < -1e-9:
        return plan                                   # does not fit the money after all: keep the ordinary plan
    new_buys = {i: (old_buys.get(i, vals[i]["cost"]) if i in old else vals[i]["cost"]) for i in new}
    moves = ai_chips.moves_between(old, new, vals, old_buys)
    ft_before = state["ft"]
    newplan = make_plan(gw, deadline, vals, state, ctx.get("uwins"), now, ctx.get("signals"), forced=(new, moves, bank, 0, new_buys))
    newplan.update({"chip": chip, "chip_info": info, "chip_watch": dec["watch"], "ft_after": ft_before, "hits": 0, "hit_cost": 0})
    return newplan


def T_sell(buys, vals, i):
    return sell_price(buys.get(i, vals[i]["cost"]), vals[i]["cost"])


def update(state, ctx):
    """Advance the AI team one refresh. ctx keys: now (datetime, UTC), boot, deadline_state,
    fix_scan (callable gw -> {team: [fixtures]}), live (callable gw -> {id: {minutes, points}}),
    clone (your squad/bank/free transfers/chips at the moment of the copy), user_points ({gw: pts}),
    uwins ({id: window}), risk (daily-check inputs).
    Returns the new state (pure: input is not mutated)."""
    state = copy.deepcopy(state) if state else None
    now, boot, ds = ctx["now"], ctx["boot"], ctx["deadline_state"]
    events = {e["id"]: e for e in boot["events"]}
    target = ds.get("next_gw")
    if state is not None and state.get("version") != VERSION:
        state = None                     # an older AI team that was built from scratch: replace it with the copy
    if state is None:
        clone = ctx.get("clone")
        if not clone or not target or target < START_GW:
            return None
        state = new_state(clone, target, now)
    finished = {i for i, e in events.items() if e.get("finished")}
    settled = {i for i in finished if events[i].get("data_checked")}     # FPL can still adjust points until then
    gws_played = max(1, len(finished) + (1 if ds.get("locked_gw") and ds["locked_gw"] not in finished else 0))

    # 1. a plan whose deadline has passed becomes history and the carried squad
    plan = state.get("plan")
    if plan and (target is None or plan["gw"] < target):
        if not plan["locked"]:
            plan["locked"], plan["locked_at"] = True, now.isoformat()   # missed the window: freeze what we had
        state["history"][f"gw{plan['gw']}"] = plan
        if plan.get("chip"):
            import ai_chips
            state.setdefault("chips_used", {})[ai_chips.used_key(plan["chip"], plan["gw"])] = plan["gw"]
        if plan.get("chip") != "freehit":            # a Free Hit squad lasts one gameweek: the one before it comes back
            state["squad"] = [p["id"] for p in plan["squad"]]
            state["buys"] = plan["buys"]
            state["bank"] = plan["bank"]
        if plan.get("chip") in ("freehit", "wildcard"):
            # FPL: a chip week keeps the free transfers you went into it with and adds none ("four free transfers saved ahead of Gameweek 29 ...
            # still have four free transfers for Gameweek 30", premierleague.com/en/news/4059225); same as chips.free_transfer_ledger
            state["ft"] = min(FT_CAP, plan["ft_before"] if plan.get("ft_before") is not None else 1)
        else:
            state["ft"] = min(FT_CAP, (plan["ft_after"] or 0) + 1)
        state["plan"] = plan = None

    # 2. plan / lock the target gameweek, logging every change the daily check finds
    state.setdefault("changes", [])
    if target and target >= START_GW:
        deadline = datetime.fromisoformat(events[target]["deadline_time"].replace("Z", "+00:00"))
        lock_at = deadline - timedelta(hours=LOCK_HOURS)
        fix1, fix2 = ctx["fix_scan"](target), (ctx["fix_scan"](target + 1) if target + 1 in events else {})
        fix3 = ctx["fix_scan"](target + 2) if target + 2 in events else None
        vals = player_values(boot, fix1, fix2, gws_played, ctx.get("uwins"), ctx.get("risk"), fix3)
        _el = ctx.get("elite") or {}
        for k, c in ((_el.get("cap") or {}).items() if _el.get("n") else []):      # what the top managers captained (their last locked gameweek)
            if int(k) in vals:
                vals[int(k)]["e_cap"] = round(c / _el["n"], 3)
        if not (plan and plan["locked"]):
            # A Free Hit / Wildcard week adds no new free transfer: the next week starts with what the chip week had.
            last = state.get("history", {}).get(f"gw{target - 1}") or {}
            if last.get("chip") in ("freehit", "wildcard") and last.get("ft_before") is not None:
                state["ft"] = last["ft_before"]
            prev = plan
            ref = ctx.get("model_ref")
            plan = make_plan(target, deadline, vals, state, ctx.get("uwins"), now, ctx.get("signals"))
            if prev and prev["gw"] == target and not plan["initial"] and prev.get("transfers") is not None and prev.get("chip") not in ("freehit", "wildcard"):
                # hysteresis: keep the previous transfers (rescored on today's numbers) unless the fresh plan beats them
                kept = keep_previous(state, vals, prev, plan, ctx.get("signals"))
                if kept is not None:
                    plan = make_plan(target, deadline, vals, state, ctx.get("uwins"), now, ctx.get("signals"), forced=kept)
                    plan["kept_transfers"] = True
            try:
                plan = apply_chips(plan, state, target, deadline, ctx, gws_played, now)
            except Exception as e:                    # chips are an add-on: a failure here keeps the ordinary plan
                plan["chip_error"] = f"{type(e).__name__}: {str(e)[:120]}"
            if prev and prev["gw"] == target and (prev.get("chip") or None) != (plan.get("chip") or None):
                state["changes"].append({"at": now.isoformat(), "gw": target, "kind": "chip",
                                         "text": (f"Chip: {plan['chip_info']['reason']}" if plan.get("chip") else f"Chip: no longer playing {prev.get('chip')} this gameweek")})
            plan["model_ref"] = ref
            try:
                import ai_decisions
                plan["decisions"] = ai_decisions.build(plan, vals, state, ctx.get("signals"))
            except Exception as e:                    # an explanation is an add-on: a failure here never touches the plan
                plan["decisions_error"] = f"{type(e).__name__}: {str(e)[:120]}"
            if now >= lock_at:
                plan["locked"], plan["locked_at"] = True, now.isoformat()
            state["plan"] = plan
            if prev and prev["gw"] == target:
                state["changes"] = merge_changes(state["changes"], diff_plans(prev, plan, vals, now, ref))
        else:
            state["changes"] += watch_locked(plan, vals, now)

    # 3. score every played gameweek from live data
    for key, p in state["history"].items():
        gw = p["gw"]
        if p.get("result", {}).get("final") and p["result"].get("v") == RESULT_VERSION:
            continue
        try:
            live = ctx["live"](gw)
        except Exception:
            continue
        res = score_plan(p, live, gw in finished)
        res["final"] = gw in settled
        res["v"] = RESULT_VERSION
        p["result"] = res
        p["user_points"] = (ctx.get("user_points") or {}).get(gw)
    # 3a. you vs the AI for every settled gameweek: captain / squad / lineup / hits (vs_ai.split), once per gameweek
    try:
        import vs_ai
        if ctx.get("user_picks"):
            el_names = {e["id"]: e["web_name"] for e in (ctx.get("boot") or {}).get("elements") or []}
            for p in state["history"].values():
                res = p.get("result") or {}
                if res.get("final") and (p.get("vs_you") or {}).get("v") != vs_ai.SPLIT_VERSION:
                    try:
                        p["vs_you"] = vs_ai.split(ctx["user_picks"](p["gw"]), p, res, ctx["live"](p["gw"]), el_names)
                    except Exception:
                        pass            # no picks for that gameweek (yet): try again next run
            done = [p["vs_you"] for p in sorted(state["history"].values(), key=lambda q: q["gw"]) if p.get("vs_you")]
            state["vs_you_totals"] = vs_ai.split_totals(done)
    except Exception as e:                                   # an add-on: never breaks the plan
        state["vs_you_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    # 3b. look back at every settled gameweek once (and again if the top managers' picks only became public later)
    try:
        import ai_review
        reviews = state.setdefault("reviews", {})
        elite = ctx.get("elite")
        for p in state["history"].values():
            res = p.get("result") or {}
            if not res.get("final"):
                continue
            rv = reviews.get(str(p["gw"]))
            if rv is None or rv.get("v") != ai_review.REVIEW_VERSION or (not rv.get("elite") and elite and elite.get("gw") == p["gw"]):
                try:
                    new = ai_review.review(p, res, ctx["live"](p["gw"]), elite)
                    if rv and rv.get("elite") and not new.get("elite"):
                        new["elite"] = rv["elite"]            # the top managers' picks are only at hand for one gameweek: keep what was stored
                    reviews[str(p["gw"])] = new
                except Exception:
                    pass
        state["review_totals"] = ai_review.totals(reviews)
    except Exception as e:                                   # the review is an add-on: it never breaks the plan
        state["review_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    h = state["history"].values()
    state["total_points"] = sum(p.get("result", {}).get("points", 0) for p in h)
    state["user_total"] = sum(p.get("user_points") or 0 for p in h)
    up = ctx.get("user_points") or {}
    state["baseline_points"] = sum(v for g, v in up.items() if g < state["start_gw"])   # copied from you
    state["season_points"] = state["baseline_points"] + state["total_points"]
    state["user_season"] = sum(up.values())
    # every chip is usable once per half, and the clone's chips_used is only the snapshot taken at the copy:
    # from GW20 on, the first-half plays no longer count
    second = (target or max(finished, default=0) + 1) >= HALF_SPLIT
    state["chips_available"] = [c for c in ("wildcard", "freehit", "bboost", "3xc")
                                if not state["chips_used"].get(c + "_h2" if second else c)]
    state["changes"] = [c for c in state["changes"] if c.get("kind") != "swap"][-60:]      # legacy per-player swap lines repeated the plan
    state["last_check"] = now.isoformat()
    state["generated_at"] = now.isoformat()
    return state
