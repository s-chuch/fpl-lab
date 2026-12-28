# xA and bonus-point terms of the expected-points model: backtest (28 Dec 2026)

Queue item 3. Read-only: no change to `ai_team.py` or any live constant. Script: `calibrate_xa_bonus.py [--live]` (raw numbers in `docs/xa_bonus_backtest.json`).

## Verdict

**No change recommended.** Both terms are biased low (raw), but (a) the bias is a near-constant shortfall that `learn.py`'s per-position line
(`adjust_xp`, already applied on this season's data) absorbs, and (b) once that line is re-fitted, swapping in better assist or bonus terms moves
squared error by under 0.006 on a base of 8.12 (about 1.5 SE at best) and does not change rank correlation (Spearman 0.3947 -> 0.3943-0.3949).
Revisit only if the learned line is ever switched off.

## Method

- Data on disk (`/tmp/claude-0/calib`, from vaastav): 2023-24, 2024-25, 2025-26; same rows as `calibrate.py` (GW6+, 270+ prior minutes, one neutral
  fixture, no Understat window, no recent-minutes list): 11.4k + 11.4k + 11.5k player-gameweeks. Fit seasons / holdout: fit on the other two, grade on one
  (holdout 2025-26 in the headline rows, all three rotations in the LOSO rows).
- Each term is rebuilt exactly as `model_xp` builds it (checked: rebuilt xA term equals `model_outlook` assists to 0.0 on 300 rows), and the total is re-scored with
  the term swapped (`xp_alt = xp - term_now + term_alt`; both terms are additive and scaled by `mp`).
- Losses: Poisson log-loss of the term against actual assists / bonus points, and the effect on the model's total (MAE and squared error vs actual points).
  Paired differences, standard errors clustered by player (a player's gameweeks are not independent).
- This season: `player_log.json` GW8-17 (2,608 graded rows, `p_assist` vs `o_assists`), and FPL `/event/N/live/` bonus for GW1-17 (the log has no bonus;
  the model's bonus term was rebuilt from the logged minutes / `mp` and the bonus total as of each deadline).

## 1. Assists (xA)

How it is built: `xa90 = w * FPL expected_assists_per_90 + (1-w) * prior` (`w = min(1, minutes/500)`, priors GKP 0 / DEF .05 / MID .11 / FWD .09), blended with the
Understat last-4 window when one exists, plus +0.08 for the first corner taker, x `fdr_att` x `mp`, x 3 points.

**Bias (neutral backtest, no Understat window, no corner boost): the term is low in every season and position.** Predicted / actual assists, per player-gameweek:

| holdout | pred | actual | ratio |
|---|---|---|---|
| 2023-24 | 0.048 | 0.073 | 0.66 |
| 2024-25 | 0.049 | 0.069 | 0.71 |
| 2025-26 | 0.043 | 0.065 | 0.65 |

2025-26 by position: GKP 0.27, DEF 0.69, MID 0.69, FWD 0.36 (the other seasons are the same shape: FWD 0.46-0.48, DEF 0.77-0.86, MID 0.67-0.72).
By predicted size the shortfall is largest for small values and fades for big ones: predicted <0.03 ratio 0.42; 0.06-0.09 0.71; 0.12-0.16 0.82; 0.22+ 0.92.
So the weight on the player's own xA is not "too low" in the high range; the miss is at the low end (priors and shrinkage) and for forwards. FPL's xA also totals
only ~70% of FPL's credited assists in every season (752 xA vs 1071 assists in 2023-24), which explains most of the ratio.

**Does changing the weight help?** Poisson log-loss gain on the 2025-26 holdout (positive = better), k fitted on the other two seasons:

| change | log-loss gain +- SE | points MAE | points MSE |
|---|---|---|---|
| k = 1.5 on own xA and prior (pooled) | +0.0051 +- 0.0012 (4 SE) | -0.017 (worse) | +0.017 +- 0.007 |
| per position best k: GKP 1.6 / DEF 1.2 / MID 1.4 / FWD 1.6 | +0.0008 / +0.0020 / +0.0053 / +0.0179 | worse | MID +0.028, FWD +0.055, DEF / GKP 0 |
| SHRINK_MINUTES 750 / 1000 / 1500 | +0.0014 / +0.0023 / +0.0032 (3.5-4 SE) | - | - |
| prior x1.2 / x1.6 | +0.0003 / +0.0009 | - | - |
| SHRINK_MINUTES 250 | -0.0014 (worse) | - | - |

Leave-one-season-out k is 1.5 every time (log-loss gains 0.0033-0.0055, 2.8-5.2 SE), so the direction is stable. It is a statistically real but tiny
log-loss gain; the same change makes MAE of points worse (MAE rewards the median and points are skewed; mean-correct terms always raise it, which is why
`calibrate.py` also reports slope and mean) and improves squared error by 0.017 +- 0.007 on raw total xP.

**This season (live model, with Understat/corner boosts, GW8-17):** `p_assist` predicts P(assist >= 1) 0.063 vs actual 0.071 (ratio 0.89). Regulars (270+ min)
expected assists / actual: ALL 0.89, DEF 0.83, MID 0.99, FWD 0.50 (n = 217, one position, small). Calibration of `p_assist` by bucket is fine up to 0.15
(0.017->0.032, 0.043->0.069, 0.077->0.094, 0.121->0.137) and **over**-states the top (0.15-0.20: 0.171 vs 0.111; 0.20-0.30: 0.237 vs 0.163; 0.30+: 0.355 vs 0.138, n = 29),
so a bigger weight would worsen exactly the picks the Predictions page highlights. The live term is closer to unbiased than the neutral backtest because the
blend with Understat recent form and the corner boost are on top of it.

## 2. Bonus points

How it is built (`model_xp`): `bonus = season bonus / gameweeks played * 0.5 * w`, added to the per-fixture total, which is then multiplied by `mp`.
Not a function of the fixture, the player's position, minutes played or his xGI; there is no BPS model. Two features of that formula:

1. The `0.5` is a flat haircut and `season bonus / gameweeks` already contains his minutes share, so `mp` is applied twice for part-time players.
2. It is not in `player_log.json` (no bonus column; the log holds only `o_pts`), so bonus was derived from FPL live data / vaastav.

**Bias: the term is about a third of reality, in every season (ratio 0.36-0.37) and position (GKP 0.40, DEF 0.41, MID 0.34, FWD 0.35).** Average bonus term 0.063 xP
vs 0.172 actual. By predicted size the miss is largest at the low end (pred <0.05: ratio 0.11, 0.05-0.10: 0.35, 0.20-0.30: 0.67, 0.45+: 0.76-0.78), i.e. it is a
mean-compressing formula plus a constant shortfall. The same on this season's live data: ALL 0.40 (GKP 0.47, DEF 0.56, MID 0.33, FWD 0.39), buckets 0.19 / 0.38 /
0.46 / 0.72 / 0.56 / 0.73 / 1.00 / 1.15 -> the high end is fine, the low end is not.

Alternatives, fit on 2023-25, graded on 2025-26 (priors from fit seasons: bonus per 90 GKP 0.237, DEF 0.211, MID 0.309, FWD 0.662):

| bonus term | ratio | bonus log-loss gain | points MSE (raw total) |
|---|---|---|---|
| live formula x2.0 (grid edge) | 0.74 | +0.037 +- 0.004 | -0.021 +- 0.009 |
| live formula without the second `mp` | 0.50 | +0.033 +- 0.004 | +0.014 +- 0.003 |
| per 90 rate x `mp`, shrunk to position mean (500 min), k 0.9 | 0.92 | +0.152 +- 0.015 | +0.006 +- 0.011 |
| same, shrink 1000 | 0.93 | +0.278 +- 0.020 | +0.016 +- 0.011 |
| same, shrink 1500, k 1.0 | 1.04 | +0.317 +- 0.022 (15 SE) | +0.023 +- 0.012 |

The per-90 form fixes the bias and is a large improvement on the bonus term itself (log-loss), but bonus is worth only ~0.17 points a match and it is mostly
noise, so the effect on total points is small (MSE gain 0.02 on 8.1, under 2 SE).

## 3. What matters for the live model: re-fit after swapping

`learn.py` already fits `actual = a + b * xp` per position on this season's graded rows (live: GKP +0.09 / 0.93, DEF +0.41 / 0.82, MID +0.68 / 0.75, FWD similar), which
adds a constant 0.4-0.7 points to everyone and absorbs a flat shortfall like the one above. Test of the real question: swap the term, re-fit the per-position line on the
two other seasons, grade on the third (MSE gain, positive = better; mean over the three held-out seasons; raw total MSE is 8.123):

| variant | MSE gain (per season) | mean | Spearman before -> after |
|---|---|---|---|
| assist k = 1.5 | +0.0050, +0.0027, +0.0058 (SE ~0.003) | +0.0045 | 0.3947 -> 0.3949 |
| assist shrink 1000 | -0.0046, -0.0021, -0.0036 | -0.0034 | 0.3947 -> 0.3945 |
| bonus per 90 (shrink 1500, k 1) | -0.0015, +0.0026, -0.0023 (SE ~0.005) | -0.0004 | 0.3947 -> 0.3941 |
| bonus live x2 | -0.0079, -0.0032, -0.0077 | -0.0063 | 0.3947 -> 0.3941 |
| both (assist k 1.5 + bonus per 90) | +0.0022, +0.0044, +0.0024 (SE ~0.006) | +0.0030 | 0.3947 -> 0.3943 |

Nothing clears one SE twice, no variant moves ranking, and two make squared error worse. The raw-term biases are real but the model's own re-fit already removes the
part that mattered for decisions.

## Recommendation

- **No change** to `xa90` weight, `SHRINK_MINUTES`, priors or the bonus term. Do not raise the xA weight: on this season's data it would worsen the top `p_assist` buckets.
- Optional, low value, untested live: replace the bonus term by per-90 rate x `mp` shrunk to the position mean (fixes the 0.37 ratio and the double `mp`). Only worth doing together with
  a `learn.py` refit, since the intercept would otherwise be double-counted; expected gain under 0.005 MSE.
- If bonus ever needs to drive a decision (BPS-aware captain), log `bonus` per graded row in `player_log.json` (`OUTCOME_COLS`); today it can only be rebuilt from FPL live data.

## Caveats

- Backtest is neutral-fixture and has no Understat window, corner boost or recent-minutes list (as `calibrate.py`); the live term is better than its raw backtest ratio (this season 0.89 vs 0.65).
- Different seasons: vaastav 2023-26 vs this season (2026-27); FPL's xA definition may shift. This season's sample is 10 gameweeks (FWD n = 217).
- MAE is not used to judge mean-correct terms (it falls as the mean rises), squared error and log-loss are; SE is clustered by player but not by gameweek.
