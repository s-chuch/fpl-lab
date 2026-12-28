# Team attack/defence rating vs the fixture-difficulty inputs of `model_xp` (read-only backtest)

Script: `calibrate_team_rating.py` (numpy; run with `python3.13 calibrate_team_rating.py`, about 20 s). Numbers: `docs/team_rating_backtest.json`.
No live constant, `ai_team.py` or `learned.json` was changed.

## Verdict

**No change.** A goals/xG Poisson rating (Dixon-Coles style) is a better *clean-sheet probability* than FPL's difficulty rating (FDR) as the model uses it, but
the improvement is mostly a calibration fix that `learn.py`'s per-position refit already absorbs, and once the team's own clean-sheet rate is in the blend (as
`model_xp` has it) the rating adds nothing measurable. On expected points the rating's gain over FDR is the same size as a no-information control (stretching the
FDR attack slope). Side finding worth its own test: the FDR attack slope looks too flat (see the end).

## Method

* Data: vaastav `merged_gw.csv` (player-gameweek rows with xG, team names, scores) plus `data/<season>/fixtures.csv` and `teams.csv` (FPL's
  `team_h_difficulty` / `team_a_difficulty` per fixture, events, scores). 2023-24, 2024-25, 2025-26 (GW1-17 so far), 380 finished matches each.
  FDR is the value in the final fixtures file (FPL occasionally edits it mid-season; not point-in-time).
* Rating: `log mu(i vs j) = c + h*home + att_i + def_j`, ridge-penalised Poisson IRLS, att/def shrunk to the league mean, optional time decay, fitted on matches of
  EARLIER gameweeks only (event < t), target = (1-w)*goals + w*xG, xG = sum of the team's players' `expected_goals`. Grid: ridge {2,5,10,25} x half-life {none,12,24}
  x xG weight {0,0.5,1}. Chosen per held-out season on the OTHER two seasons by one-step-ahead goal log-likelihood (GW6+). Chosen: ridge 5-10, xG weight 1.0 in all
  three folds (xG beats goals as a target), half-life none / none / 24.
  Held-out goal log-lik per team-match: -1.550 / -1.492 / -1.451 against -1.621 / -1.553 / -1.471 for a league-mean-only baseline.
* Dixon-Coles' tau correction leaves each team's marginal P(0 goals) unchanged (the tau terms cancel when summed over the opponent's goals), so the clean-sheet chance is
  `exp(-mu_opp)` with or without it; a logistic recalibration (`rating_cal`) covers overdispersion.
* Held out in turn: every number below is for the season left out; Platt recalibrations, the rating hyper-parameters and the per-position linear refit are fitted on the
  other two seasons. Standard errors are **GW-clustered paired** (the two teams in a match, and a player's rows in a week, are not independent; the naive SE is in the
  JSON and is 10-35% smaller). Rolling 38-GW samples still overlap, so treat 2 SE as the floor of evidence, not proof.
* Local copy of the `model_xp` arithmetic (swappable per-fixture attack multiplier, clean-sheet chance, goals-conceded scale) reproduces `ai_team.model_xp` to 1e-9
  for the FDR and neutral cases (asserted on 3,000 rows). Player-gameweeks: GW6+, 270+ prior minutes, as in `calibrate.py` (34,325 rows, 99 gameweeks pooled).

## 1. Clean-sheet probability (team level, 1,982 team-matches GW6+, three held-out seasons)

Actual clean-sheet rate 22.9%. The model's `fdr_cs` averages **40.1%** (FDR 3 -> 0.40), `0.5*own CS rate + 0.5*fdr_cs` averages 31.7%.

| predictor | Brier | log loss | AUC | mean pred |
|---|---|---|---|---|
| league rate (training seasons) | 0.1769 | 0.5389 | 0.479 | 0.229 |
| FDR as the model uses it (`fdr_cs`) | 0.2004 | 0.5906 | 0.615 | 0.401 |
| FDR, logistic-recalibrated | 0.1719 | 0.5235 | 0.607 | 0.231 |
| rating `exp(-mu_opp)` | 0.1678 | 0.5124 | 0.655 | 0.248 |
| rating, recalibrated | 0.1677 | 0.5116 | 0.654 | 0.228 |
| 0.5 FDR + 0.5 rating | 0.1765 | 0.5370 | 0.662 | 0.325 |
| model structure: 0.5 own + 0.5 FDR | 0.1793 | 0.5431 | 0.619 | 0.317 |
| 0.5 own + 0.5 FDR (recalibrated) | 0.1716 | 0.5229 | 0.619 | 0.231 |
| 0.5 own + 0.5 rating | 0.1717 | 0.5224 | 0.621 | 0.240 |
| 0.5 own + 0.25 FDR + 0.25 rating | 0.1736 | 0.5281 | 0.624 | 0.278 |

Log-loss differences (negative = first is better; GW-clustered SE):

* rating vs FDR as used: -0.078 (0.008). FDR as a probability is badly calibrated (predicts 0.40 / 0.48 where 0.24 / 0.31 happen; by FDR: 1 -> 0.44, 2 -> 0.28,
  3 -> 0.24, 4 -> 0.14, 5 -> 0.09 actual against the model's 0.54 / 0.47 / 0.40 / 0.33 / 0.26). It is worse than the league rate (+0.052).
* rating (recalibrated) vs FDR (recalibrated, same freedom): **-0.012 (0.006)**, AUC 0.654 vs 0.607. A real but small discrimination gain (about 2 SE).
* model structure with the rating in place of FDR (`own+rating` vs `own+fdr` as used): -0.021 (0.005); against `own+fdr` recalibrated: **-0.0005 (0.0026)**, i.e.
  nothing. The team's own clean-sheet rate already carries the information, and the level error of the FDR base (0.40) is what the rating mostly "fixes".
* Mixing FDR and rating 50/50 is no better than the rating alone; FDR adds nothing the rating lacks (and its level error hurts).

## 2. Expected points: swapping the fixture multiplier (34,325 held-out player-gameweeks, 99 weeks)

Variants: `fdr` = the live rule without odds (attack `1.12 - 0.06*FDR`, clean sheet `0.40 - 0.07*(FDR-3)`, conceded = own xGC rate); `rate_att_sK` = attack multiplier
`M*(1 + K*(ratio-1))` where ratio = rating's expected goals for this opponent and venue / vs an average opponent at a neutral venue (so a team's own strength, already in
the player's xG/90, is not counted twice); `rate_cs` = clean sheet `exp(-mu_opp)` and conceded scaled by the opponent's attack ratio; `rate_all` = both; `blend_*` =
50/50 with FDR; `hook` = the bookmaker-hook path (`xg_for / 1.4`, `cs`, `xg_against` blended 50/50 with FDR); `fdr_att_xK` = **control with no rating**: the FDR attack
slope multiplied by K. `*_cv`: strength K picked per fold on the training seasons. `oracle_cs` = the real clean sheet as the input (ceiling, not attainable).

After the per-position linear refit (as `learn.py` does; "refit"), pooled; differences against `fdr`, negative = better:

| variant | MAE | MSE | dMAE (SE) | dMSE (SE) | weekly top-10 pts (diff, SE) | weekly top-1 pts (diff, SE) |
|---|---|---|---|---|---|---|
| fdr (live) | 1.9455 | 7.9201 | - | - | 5.081 | 7.10 |
| neutral (FDR 3) | 1.9521 | 7.9650 | +0.0066 (0.0007) | +0.0449 (0.0046) | -0.055 (0.055) | -0.12 (0.24) |
| fdr_att_cv (control, picks x6 / x8 / x6) | 1.9364 | 7.8761 | -0.0091 (0.0017) | -0.0440 (0.0110) | +0.160 (0.084) | -0.53 (0.38) |
| rate_att_s1 | 1.9418 | 7.8950 | -0.0037 (0.0007) | -0.0251 (0.0054) | +0.084 (0.062) | -0.20 (0.29) |
| rate_att_cv (s = 2 in every fold) | 1.9383 | 7.8803 | -0.0072 (0.0014) | -0.0398 (0.0113) | +0.313 (0.091) | -0.45 (0.38) |
| rate_cs (rating CS + conceded) | 1.9413 | 7.8960 | -0.0042 (0.0014) | -0.0241 (0.0054) | +0.018 (0.045) | -0.15 (0.15) |
| blend_cs | 1.9430 | 7.9053 | -0.0025 (0.0007) | -0.0148 (0.0027) | +0.051 (0.028) | 0.00 (0.00) |
| rate_all_s1 | 1.9378 | 7.8726 | -0.0077 (0.0018) | -0.0475 (0.0089) | +0.118 (0.072) | -0.20 (0.29) |
| rate_all_cv (s = 2) | 1.9346 | 7.8601 | -0.0109 (0.0023) | -0.0600 (0.0142) | +0.261 (0.098) | -0.45 (0.38) |
| blend_all_s1 | 1.9409 | 7.8907 | -0.0046 (0.0009) | -0.0293 (0.0045) | +0.045 (0.044) | -0.17 (0.23) |
| hook (odds-hook style) | 1.9399 | 7.8848 | -0.0056 (0.0009) | -0.0353 (0.0060) | +0.027 (0.055) | -0.02 (0.25) |
| oracle_cs (ceiling) | 1.8308 | 7.3184 | -0.1147 (0.0034) | -0.6017 (0.0295) | +1.42 (0.13) | +0.30 (0.47) |

Raw (no refit) MAE moves more (`rate_cs` -0.037, `rate_all_cv` -0.041) because the rating's lower clean-sheet level shifts the xp scale, not because it ranks players
better: raw bias gets worse (-0.35 vs -0.25) and MSE does not move (+0.000 to -0.03). That is the same level fix as in section 1 and the refit removes it.

What the numbers say:

* The best rating variant gains 0.6-0.8% of squared error and 0.5% of MAE. Small, consistent in sign in all three seasons (MSE diff -0.088 / -0.055 / -0.037 for `rate_all_cv`),
  but not larger than the **no-information control**: `rate_att_cv - fdr_att_cv` = dMSE +0.004 (0.010), dMAE +0.0019 (0.0017), top-10 +0.15 (0.08). Making the FDR attack effect
  steeper explains the attack-side gain; the rating's information adds nothing on top of it.
* The clean-sheet side is where the rating helps: `rate_all_cv - rate_att_cv` dMSE -0.020 (0.005), dMAE -0.0037 (0.0013), concentrated in DEF (MSE -0.051 on `rate_cs`, GKP -0.028)
  as expected. Against the stretched-FDR control the whole package is -0.016 (0.012) MSE, -0.0018 (0.0025) MAE: under 1.5 SE.
* Weekly top-10 by xp: +0.1 to +0.3 points per player (SE 0.06-0.10) for anything with a steeper attack effect, rating or not; the best captain (top-1) pick is worse for all of
  them, -0.2 to -0.5 (SE 0.3-0.4, 99 noisy weeks), the same sign as the existing captain-rule findings: no evidence for a better armband.
* `hook` (what plugging the rating into the odds hooks would do) is about as good as FDR-stretching and `rate_all_s1`; its double counting of the team's own attack costs nothing visible.
* The ceiling is a perfect clean-sheet call (-0.60 MSE, +1.4 top-10 points). The rating closes about 10% of the MSE gap between FDR and that oracle. Clean sheets are mostly luck.
* Per position (refit MSE vs FDR, `rate_all_cv`): GKP -0.029 (0.018), DEF -0.072 (0.016), MID -0.047 (0.019), FWD -0.096 (0.047).

## Recommendation

1. Do not replace or blend the rating into `fixture_scan` / `model_xp`: the gain over FDR is 0.5-0.8% of error, no larger than a pure slope change, and nothing at the captain
   level. A rating would also add a data dependence (goals / xG history, ratings refits) for no measurable benefit. `fixture_swing.py` / `ai_run._team_form` already hold a goals-for/against form table
   for display; that is enough.
2. Side findings, **not applied** (untested on live data; each would need a decision):
   * The FDR clean-sheet base (0.40 at FDR 3) is far above reality (23%; FDR 5: 9%). It does not bias ranking (the per-position refit absorbs the level) but it distorts the
     clean-sheet probabilities shown on the Predictions page (`own+fdr` averages 0.32 against 0.23 actual).
     Actual rates by FDR 1-5: 0.44 / 0.28 / 0.24 / 0.14 / 0.09, so the slope is about right and the base is what is off.
   * The attack multiplier `1.12 - 0.06*FDR` is too flat: team goals by FDR 1-5 are 2.21 / 1.86 / 1.47 / 1.20 / 0.91 (ratio to FDR 3: 1.51 / 1.27 / 1 / 0.82 / 0.62) against the model's
     1.06 / 1.00 / 0.94 / 0.88 / 0.82 (1.13 / 1.06 / 1 / 0.94 / 0.87). Part of the raw slope is team quality (weak sides face the "hard" fixtures), so the right per-player slope is smaller
     than that; the held-out player-level fit prefers 6-8 times the current slope (dMSE -0.044 (0.011), top-10 +0.16 (0.08), but the weekly best-player pick -0.5 (0.4)), flat-ish between 4x and 8x.
     If anyone wants to test it for real: run `calibrate.py`-style with FDR from the fixtures file and a 2-4x slope, check the captain pick separately, and only then touch `FDR_ATT_SLOPE`.
3. Caveats: three seasons, 2025-26 only to GW17; FDR is end-of-season not point-in-time; hyper-parameter grid small; the nested choice of strength K is made on two seasons only;
   no promoted-club prior (ratings start at the league mean each season, GW6+ so 5 games); bookmaker odds are not in the data, so `hook` stands in for them with rating numbers.
