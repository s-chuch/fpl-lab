# P(60+ minutes) vs P(start): backtest (28 Dec 2026, read-only)

Script `calibrate_minutes60.py` (needs numpy), raw numbers `docs/minutes60_backtest.json`. No live constant was changed.

**Data and method.** vaastav `merged_gw.csv`, 2023-24, 2024-25, 2025-26. One row per player-gameweek where his club had one match (double gameweeks left
out, "60+ in a match" is per match), gameweek 6+, 3+ earlier club matches, 1+ prior minute: 47,168 rows (33,474 "regulars" with 270+ prior minutes, the
`calibrate.py` set). 41.2% played 60+, 44.0% started, 59.8% played at all. Features use earlier gameweeks only. **Leave-one-season-out**: the models for
season S are fitted on the other two. Standard errors are paired and clustered by player-season. Fitness / news are not in the history; the fitness
multiplier of `start_model.py` is a factor on every minutes figure, so it cancels here. `model_xp` was rebuilt term by term and equals `ai_team.model_xp`
to 2e-15 on every row.

## 1. Predicting "played 60+" (Brier, lower is better)

| predictor | all | regulars | DEF | MID | by season (23-24 / 24-25 / 25-26, all) |
|---|---|---|---|---|---|
| constant | 0.2423 | 0.2646 | 0.2495 | 0.2359 | |
| implied now, appearance point: mp^2 (live mp) | 0.1556 | 0.1836 | 0.1658 | 0.1552 | .154 / .153 / .160 |
| implied now, clean sheet: mp (live mp) | 0.1386 | 0.1650 | 0.1476 | 0.1388 | .137 / .137 / .142 |
| implied now, clean sheet: mp (season share only) | 0.1684 | 0.2030 | | | |
| P(start) used as P(60+) (start model refit without holdout) | 0.1294 | 0.1534 | 0.1370 | 0.1319 | .125 / .130 / .132 |
| P(start) x P(60+ given start), by position (reference) | 0.1283 | 0.1520 | 0.1359 | 0.1306 | .125 / .129 / .131 |
| logistic on start features, aimed at 60+ | 0.1286 | 0.1523 | | | |
| logistic + last-3 60+ flags, season 60+ share, his own "starts last 60+" rate | 0.1270 | 0.1503 | 0.1341 | 0.1296 | .123 / .128 / .130 |
| ... + position | 0.1271 | 0.1505 | 0.1341 | 0.1297 | .123 / .129 / .130 |
| two-stage: P(start) x P(60+ given start) + P(sub on) x P(60+ given sub) | **0.1268** | **0.1502** | 0.1340 | 0.1294 | .123 / .128 / .130 |

Paired differences in Brier (all rows): reference vs the clean-sheet mp figure -0.0103 +- 0.0006; best two-stage vs reference -0.0015 +- 0.0002 (regulars
-0.0019 +- 0.0002). The start model's own start Brier on this pooled holdout is 0.1243 (constant 0.2464); the deployed `start_model.json` on 2023-24, the
one season it never saw, scores 0.1195 on starting and 0.1248 x position P(60|start) on 60+ (the 60+-specific logistic 0.1229, implied mp 0.1368).

Calibration (all rows, deciles of the prediction, predicted -> actual 60+ rate):
- implied mp (clean-sheet use): 0.006->0.012, 0.115->0.092, 0.214->0.174, 0.328->0.276, 0.469->0.436, 0.877->0.827, 0.979->0.912. About 5 points too high in the
  middle and top deciles.
- implied mp^2 (appearance use): 0.014->0.092, 0.047->0.174, 0.109->0.276, 0.222->0.436, 0.386->0.606, 0.568->0.739, 0.771->0.827. It is far too low
  everywhere below the top decile: mp is a share of the game, and it is squared.
- start x position q: 0.051->0.013, 0.081->0.075, 0.222->0.260, 0.422->0.443, 0.637->0.636, 0.839->0.855, 0.891->0.907. Good except the bottom decile (5% said, 1% did).
- two-stage: the same shape (0.042->0.008 at the bottom, within 1-2 points elsewhere).

**Reading.** Probability models beat the minutes-share figure by a wide margin (-0.010 Brier). Fitting 60+ separately from starting buys a further
0.0015 (about 1%), which is statistically clear (7 SE, same sign in every season and position) but small. The signal is the same as for starting: last
three matches and season share. Adding "his starts tend to last 60+" and last-3 60+ flags is what moves it.

## 2. Does P(60+) change expected points? (MSE of gameweek points, regulars, all positions)

`model_xp` is `mp x (1 + mp + attack + saves - conceded + bonus + defcon + cs x CS_PTS)`: the appearance point is `mp + mp^2` and the clean sheet is scaled by
`mp`. Variants swap in out-of-fold probabilities (any minutes, 60+) and are scored on FPL points, raw and after a per-position linear refit on the other
seasons (what `learn.py` / `calibrate.py` do, so the refit column is the fair one). Paired difference in MSE vs the current model (negative = better):

| variant | raw | after refit | refit, DEF+GKP | refit, MID+FWD |
|---|---|---|---|---|
| V1 appearance = P(any) + P(60+) | -0.234 +- 0.013 | -0.148 +- 0.009 | -0.122 +- 0.011 | -0.169 +- 0.013 |
| V2 clean sheet x P(60+) | -0.042 +- 0.003 | -0.045 +- 0.003 | -0.075 +- 0.006 | -0.021 +- 0.002 |
| **V3 both** | -0.247 +- 0.014 | **-0.159 +- 0.011** | -0.139 +- 0.016 | -0.175 +- 0.014 |
| V4 V3 + other terms x predicted expected minutes | -0.253 +- 0.017 | -0.168 +- 0.015 | -0.140 +- 0.017 | -0.190 +- 0.023 |
| V5 current form, mp replaced by predicted expected minutes | -0.114 +- 0.015 | -0.141 +- 0.014 | -0.134 +- 0.015 | -0.147 +- 0.022 |
| V6 as V3 but through the start model: P(any) + P(start) x P(60+ given start) | -0.214 +- 0.013 | -0.135 +- 0.010 | -0.112 +- 0.015 | -0.154 +- 0.013 |
| V7 "start" approximation: appearance = P(any) + P(start) | -0.201 +- 0.013 | -0.127 +- 0.008 | -0.098 +- 0.011 | -0.151 +- 0.012 |
| V3 with the true minutes (upper bound, not usable) | -1.490 +- 0.037 | -1.448 +- 0.034 | -1.289 +- 0.051 | -1.578 +- 0.045 |

Baseline MSE after refit 7.279 (regulars); V3 7.120 (-2.2%). Same sign and size in each season (V3 vs now, refit: -0.184, -0.120, -0.173; each
+-0.017 to 0.019). On all rows with a prior minute: V3 -0.140 +- 0.008 (5.756 -> 5.616). MAE is mixed (raw MAE gets slightly worse for V1/V3 because the
extra appearance points shift every low scorer; after refit MAE improves 1.827 -> 1.795), so squared error is the figure to trust. Using the season share
alone for mp, as `calibrate.py` does (not what the live model runs, which blends the last three gameweeks), the gain is about three times larger (-0.50).

What the gain is made of:
- Most of it is a better **minutes figure**, not the 60+ split. V5 (just replacing mp by an expected-minutes regression) gets -0.141, and V7
  (P(any) + P(start), no 60+ at all) gets -0.127. The appearance term `mp + mp^2` is too low on average (bias -0.25 points per player-gameweek, MSE 0.582;
  P(any) + P(60+) bias 0.00, MSE 0.433, -0.149 +- 0.004).
- The part that is specifically **60+ rather than start**: V3 vs V7 -0.032 +- 0.004 (regulars, all positions; DEF+GKP -0.041 +- 0.007, MID+FWD -0.025
  +- 0.005); through the start model (V6) only -0.008 +- 0.003 and for MID+FWD nothing (-0.003 +- 0.002).
- The **clean-sheet** term alone: V2 -0.045 (DEF+GKP -0.075 +- 0.006). For DEF+GKP regulars the clean-sheet component MSE falls 1.864 -> 1.835
  (-0.029 +- 0.003) and its bias 0.236 -> 0.189 points, so it is better, but still too high. Bucket calibration of the clean-sheet points (predicted ->
  actual, 8 buckets): now 0.13->0.08, 0.30->0.21, 0.48->0.32, 0.69->0.47, 0.87->0.61, 1.04->0.76, 1.22->0.87, 1.52->1.04; with P(60+) 0.09->0.06,
  0.16->0.15, 0.35->0.29, 0.67->0.56, 0.89->0.61, 1.05->0.81, 1.20->0.88, 1.47->1.00. The remaining gap is not minutes: a 60+ DEF/GKP regular's clean-sheet term
  is 1.28 points against 0.95 realised (24% clean-sheet rate x 4). In this backtest every fixture is a neutral FDR 3 with a 0.40 base, so the live
  figure (real fixtures, bookmaker odds) may differ; it is worth a look separately.
- Knowing the minutes would remove 1.3-1.5 MSE, six to nine times what any history-based minutes model does. Most of the minutes noise is not forecastable
  from history (injury in-game, tactical subs, rest), which is why the figure is "small but safe".

## 3. The sub effect (regulars; "all rows" in the JSON)

| | GKP | DEF | MID | FWD | all |
|---|---|---|---|---|---|
| starts / rows | 66% | 58% | 56% | 53% | 57% |
| starters taken off before 60 | 1.0% | 4.9% | 7.9% | 7.0% | 6.1% |
| minutes of those who go off early (mean) | 42 | 45 | 48 | 49 | 47 |
| mean minutes of starters | 89 | 86 | 81 | 80 | 83 |
| substitutes who come on, share of appearances | 0.5% | 13.6% | 25.5% | 29.8% | 20.0% |
| their mean minutes | 34 | 19 | 20 | 20 | 20 |
| of those, reach 60+ | 0% | 2.1% | 1.0% | 0.6% | 1.2% |
| clean-sheet points lost per start to an early exit | 0.009 | 0.047 | 0.022 | | |
| appearance points "start = 2, sub on = 1" is off by (mean / MAE) | 0.007 | 0.026 / 0.030 | 0.042 / 0.046 | 0.036 / 0.039 | 0.033 / 0.036 |

Starter minutes (regulars): 5th percentile 58, 10th 65, 25th 81, median 90. A start rule overstates appearance points by about 0.03 per player-gameweek
(0.04 for MID), and the clean-sheet points lost by early exits are about 0.05 for a DEF start: both are small, which is why start versus 60+ moves
the points MSE by only 0.03.

## Recommendation

- **Not worth changing `start_model.py`.** A separate 60+ probability is about 1% better in Brier and calibrated no better where it matters; the start model already does
  almost all the work.
- **A change is warranted in `ai_team.model_xp`, but for a different reason**: its minutes handling (`mp`, with the appearance point as `mp + mp^2`) is a
  poor probability. Replacing the appearance point with P(any) + P(60+) and the clean-sheet scaling with P(60+) cuts squared error about 2% (-0.16 +- 0.01, same
  in all three seasons) even after the position refit. Most of that comes from using probabilities at all (V7, V5); the 60+ split is the extra 0.03.
  If it is done: use `start_model.start_prob` for P(start) (already per player in `ai_run.player_start`), add a P(any) model and a P(60+ | start) rate
  (position / own history, shrunk), keep the fitness multiplier on all of them, and re-run `learn.py` since its `xp_raw` baseline would move.
- Not recommended on this evidence: scaling attacking terms by predicted expected minutes (V4 adds -0.01, inside noise).
- "No change" remains acceptable: the gain is 2% of squared error, concentrated in appearance points rather than in captain or transfer ranking
  (not tested here; check a rank metric before shipping).
- Side finding for later: the clean-sheet term overstates 60+ DEF/GKP clean-sheet points by about 30% on neutral fixtures. The learned per-position
  linear correction partly absorbs it, but only on the total.

Caveats: no fitness / news inputs; double gameweeks excluded; neutral fixtures and no Understat window (as `calibrate.py`); the refit column fits
a, b per position on two seasons, where `learn.py` uses this season only with shrinkage.
