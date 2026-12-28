"""Chance a fully fit player plays at all (`any`) and plays 60+ minutes (`p60`) in a gameweek, for ai_team.model_xp.

FPL pays 1 point for playing, a second for 60+, and a clean sheet only for 60+. The old model had these as `mp + mp^2` and `mp` (mp = a minutes
share, which is not a probability: its clean-sheet use ran about 5 points too high and the squared appearance term far too low). Two logistic
models fitted by calibrate_p60.py on three seasons of FPL history (minutes_model.json) replace it. Features use only what the live data has:
season starts / minutes share and the last three matches' starts, minutes and 60+ flags. Fitness (FPL's chance of playing) and reported rotation
are NOT in here: the callers keep multiplying the whole expected-points figure by them, as before.

`minute_probs` returns None when there is not enough history (fewer than 3 recent matches, no minutes yet, no model file); model_xp then runs
its old formula, so a new signing or a broken file changes nothing."""
from __future__ import annotations
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REC_W = (0.2, 0.3, 0.5)             # oldest -> newest, as start_model
MIN_TEAM_MATCHES = 3


def _load():
    try:
        return json.loads((ROOT / "minutes_model.json").read_text())
    except (OSError, ValueError):
        return {}


MODEL = _load()


def features(season_starts, season_minutes, team_matches, recent):
    """[ss, ms, s1, s2, s3, rec, m3, p1, p2, p3, r60]: the start model's seven (calibrate_start.features_from) and the last three matches' 60+ flags
    (p1 = latest) with their recency-weighted share. `recent` = [{"min", "starts"}] oldest first, at least 3 (the last 3 are used)."""
    tm = max(1, int(team_matches))
    r = recent[-3:]
    starts = [min(1, int(x.get("starts") or (1 if (x.get("min") or 0) >= 60 else 0))) for x in r]
    mins = [min(90.0, float(x.get("min") or 0)) for x in r]
    f60 = [1 if (x.get("min") or 0) >= 60 else 0 for x in r]
    ss = min(1.0, float(season_starts or 0) / tm)
    ms = min(1.0, float(season_minutes or 0) / (90.0 * tm))
    rec = sum(w * s for w, s in zip(REC_W, starts)) / sum(REC_W)
    m3 = sum(m / 90.0 for m in mins) / 3.0
    r60 = sum(w * s for w, s in zip(REC_W, f60)) / sum(REC_W)
    return [ss, ms, starts[2], starts[1], starts[0], rec, m3, f60[2], f60[1], f60[0], r60]


def _logistic(m, x):
    z = m["weights"][0] + sum(w * (v - mu) / sd for w, v, mu, sd in zip(m["weights"][1:], x, m["mu"], m["sd"]))
    return 1.0 / (1.0 + math.exp(-z))


def minute_probs(el, recent, team_matches, model=None):
    """{"any", "p60"} for a fully fit player, or None (see module doc). p60 never exceeds any."""
    m = MODEL if model is None else model
    if not m or not m.get("any") or not m.get("p60"):
        return None
    if not recent or len(recent) < 3 or int(team_matches or 0) < MIN_TEAM_MATCHES or float(el.get("minutes") or 0) <= 0:
        return None
    x = features(el.get("starts"), el.get("minutes"), team_matches, recent)
    p_any = _logistic(m["any"], x)
    return {"any": p_any, "p60": min(p_any, _logistic(m["p60"], x))}
