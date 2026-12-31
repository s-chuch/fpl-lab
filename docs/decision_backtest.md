# Chasing points, FPL's form forecast and the free-transfer hurdle (backtest, 27 Oct 2026)

Script: `python calibrate_decisions.py` (all tests) and `python calibrate_decisions.py --chasing`; raw numbers in `decision_backtest.json`.
Data: vaastav FPL history 2024-25 and 2025-26, GW6 on, players with 270+ prior minutes (about 11.4k player-gameweeks a season). The model is the
simplified backtest version of `ai_team.model_xp` (FDR 3, no Understat / rest / odds), so absolute numbers are indicative, not the live model.

## What "chasing points" is
Buying a player after a big week. Research (FantasyFootballGeek's 20-player test, Fantasy Football Scout's "why does good form end", the 2019 form-streak
analysis) agrees on the mechanism, regression to the mean, and finds hauls are a coin flip as a buy signal: after a 10+ point week the next six games beat
the player's season average about 50% of the time. Nothing there is a rigorous out-of-sample test, so we ran one.

## Findings
1. **After a 10+ point week FPL's form forecast is far too high; our model is close.** Next-gameweek points of players who had just scored 10+:
   2024-25 actual 3.9 (n=377) against model 3.1 and FPL form 6.1; 2025-26 actual 3.5 (n=452) against model 3.1 and form 5.9. Form overshoots by ~2.3 points
   (it keeps about 60% of the haul), the model undershoots by 0.4-0.8. That is the chasing trap, and it is why raw form must not drive decisions.
2. **At the live 20% weight, form is not chasing on average.** Blending 0.2 x form with 0.8 x model leaves a bias of -0.23 (2024-25) and +0.12 (2025-26)
   points for players after a haul, because the model's slight undershoot cancels form's overshoot. MAE improves marginally (1.815 to 1.790 and 1.973 to 1.944);
   what the top-rated players actually score (captain / transfer use) moves by less than one standard error between w = 0 and 0.3, and gets worse at 0.4+
   in 2025-26. Capping form at 1.25-1.5x the model's own number changes nothing measurable. **Decision: `EP_NEXT_WEIGHT` stays 0.2.**
3. **The recent xG/xA window (0.45 weight in the model) is not harmful**: MAE falls slightly as its weight rises (1.805 at 0.45, 1.800 at 1.0). Unchanged.
4. **Predicted swap gains are real.** For every predicted-gain bin the realised gain (this gameweek + 0.35 x next) is about equal to the prediction
   (all pairs: 0.6-1.0 predicted -> 0.5-0.8 realised, 1.5-2.5 -> 1.4-1.8, 2.5-4 -> 2.3-3.0, 4+ -> 3.6-4.5). No winner's-curse correction is needed
   (and the learned `transfers` hurdle multiplier stays off until the AI's own moves show otherwise).
5. **A banked free transfer is worth about 2.5 points.** In a squad drawn from the better half of each position, the best swap realised 2.6-3.5 and the
   *second*-best 2.1-2.7 (se 0.12), i.e. what the extra transfer next week buys. A swap predicted at 0.6-1.5 therefore gives up more than it gains. **Decision:
   a free transfer needs `FREE_HURDLE` = 1.5 expected points (capped well below the measured 2.5 because squads in the sample were not optimised); the old 0.6
   applies only when the bank is already full (5), where waiting wastes one.** `KEEP_FLOOR` follows (0.75); `HYSTERESIS` stays 0.6.
6. Caveat found on the way: the 2025-26 file's `xP` column is on a different scale (mean 0.3-0.9 against 2-4 points), so tests that used FPL's real `xP` in
   2025-26 are not valid; the live `ep_next` equals `form` anyway, so the form tests above are the relevant ones.

## What it means for Calafiori -> Gabriel (GW9)
Gain +3.7 clears the new 1.5 hurdle, so that move still happens: it rests on Calafiori's 75% hip doubt and Gabriel's defensive-contribution rate (9.0 vs 4.0 per 90),
not on chasing his 17-point week. What stops changing is the 0.6-1.5 band of marginal swaps.

## Captain margin for defenders (6 Dec 2026, `calibrate_captain.py`, `docs/captain_backtest.json`)

Question from the You vs AI review: the AI captained Gabriel (GW11) and Van Hecke (GW12) on small expected-points edges. Should a defender
or keeper need a margin before taking the armband from the best attacker?

Method: every gameweek from GW6 of 2024-25 and 2025-26, 300 squads drawn the way managers own players (ownership-weighted, 2/5/5/3, max 3
per club, £100m); live expected-points blend (0.8 model with a last-4 xG/xA window + 0.2 form), FDR 3 for every fixture; XI by `pick_xi`;
captain points = the captain's actual points. Differences are paired by squad, averaged per gameweek, SE across gameweeks.

| Rule (vs "max xP") | 2024-25 | 2025-26 |
|---|---|---|
| DEF/GKP needs 0.5 over the best attacker | +0.13 (se 0.08) | +0.13 (0.10) |
| DEF/GKP needs 1.0 over the best attacker | +0.14 (0.10) | +0.16 (0.13) |
| anyone needs 0.5 over the best premium (£9.5m+) attacker | +0.11 (0.12) | +0.14 (0.08) |
| anyone needs 1.0 over the best premium attacker | +0.08 (0.15) | +0.20 (0.11) |
| never a defender | +0.10 (0.11) | +0.14 (0.17) |

Two more seeds gave the same picture (DEF margin 1.0: +0.13 / +0.20 / +0.17 / +0.16). Mechanism: among players the model rates at 5+ xP,
defenders and keepers scored 0.73-0.78 of their xP, attackers 0.85-1.01. Adopted: `ai_team.CAPTAIN_DEF_MARGIN` = 1.0 in
`ai_team.captain_order`, used by the AI plan, the Plan tab captain, logged-transfer lineups, You vs AI and Wildcard watch. On this
season's saved AI plans it changes two picks per team: GW11 Gabriel -> Haaland (+1), GW12 Van Hecke -> Barry (-5): -4, a two-pick sample.
Caveat: the backtest has no fixture difficulty or odds, which is where live defender captaincy edges come from; re-run when this season's
`player_log.json` has enough graded weeks.

## Why the AI buys form players later than you (6 Dec 2026, scratch analysis)

Every one of your buys GW7-14 that the AI bought later (Jackson, Tavernier, Silva for Shaaland; Hill for Bacalhau) or never bought. The AI
started every gameweek GW7-15 with 1 free transfer and made exactly one move every week: it never banked one and never took a hit. You often
made two moves in a week from banked transfers (Shaaland GW9, GW10; Bacalhau GW10, GW13). The model's own rating of your buy in the week you
made it (`player_log.json` xp rank in position): Tavernier #1 MID (GW9; listed by the AI as a +3.7 alternative in GW9 and GW10), Evanilson #3 FWD,
Vuskovic #5 DEF, Silva #6 DEF; slower: Jackson #6 -> #3 FWD by the AI's buy, Hill #5 -> #2 DEF. So the lag is mostly capacity (one move a week
while there is always a +1.5 move to make), partly the model warming to a player over two weeks. Not changed: `FREE_HURDLE` was calibrated
on two seasons (a banked transfer realises 2.1-2.7 points next week). Worth testing later: whether banking when the best move is barely over
the hurdle, to make two moves the week after, beats one move a week.

## Step 4: haul chance, early movers, banking (6 Dec 2026, `calibrate_upside.py`, `docs/upside_backtest.json`)

**Haul chance.** `ai_team.haul_chance` turns the model's expected goals / assists, clean-sheet and DEFCON chance into the chance of a 10+ point
gameweek (Poisson goals and assists, bonus guessed from the line), calibrated per position (`HAUL_CAL`; raw figure was too high for defenders,
8% said vs 4-6% happened; keepers get their base rate, saves are not modelled). Top decile after calibration: MID 21% said / 22% happened,
FWD 20 / 22, DEF 9 / 9. Captain rule "xP + k x haul chance" on ownership squads (150 per gameweek), k = 2 / 4 / 8:

| k | 2024-25 captain pts vs max xP | 2025-26 | haul rate change |
|---|---|---|---|
| 2 | +0.07 (se 0.06) | -0.03 (0.02) | +0.1 to +0.3% |
| 4 | +0.03 (0.07) | +0.00 (0.04) | 0 to +0.3% |
| 8 | +0.01 (0.07) | +0.02 (0.06) | -0.1 to +0.2% |

No gain: the captain stays on expected points; haul chance is shown on the YOU VS AI armband options.

**Early movers** (residual = actual minus blended xP, players rated 3+ xP). A rise of 0.8+ xP over two gameweeks: residual -0.2 to +0.4 that
gameweek and negative over the next four, i.e. the model is not slow on average. Crowd: net buys of 15%+ of owners +0.78 (se 0.26) and
+0.49 (0.21) that gameweek, nothing clear over four; 5-15% about 0; net sales of 5%+ -0.56 (0.19) and -1.08 (0.16). The history has no injury
flags, so the crowd signal partly carries team news the live model already has: shown on the Plan tab (EARLY MOVERS), logged as `crowd` in
`player_log.json`, not added to the model.

**Banking.** 40 ownership-drawn squads per season played GW6-38 with greedy free transfers (no hits, bank to 5), XI and captain by xP:

| free-transfer hurdle | 2024-25 season pts vs 1.5 | 2025-26 |
|---|---|---|
| 0.6 | -11 (se 8) | -21 (5) |
| 1.0 | -3 (8) | -4 (5) |
| 1.5 (live) | 0 | 0 |
| 2.0 | -2 (12) | -6 (5) |
| 2.5 | -1 (11) | -26 (8) |
| 3.0 | -18 (13) | -38 (9) |

Holding out for bigger moves (banking, then two at once) does not beat the 1.5 hurdle; `FREE_HURDLE` stays.

## -4 hit threshold (28 Dec 2026, `calibrate_hits.py`)

Question: does "take a hit only at net +4.0 expected points over 3 gameweeks after the 4 (net +2.5 for a flagged / blank starter)" beat the old rule
(`MIN_HIT_GAIN` = 4 + 1.5 on this gameweek + 0.35 x next)? Setup: vaastav 2023-24 to 2025-26, 60 ownership-style squads per gameweek (1,860 per
season), each squad's best swap is its free move and its next-best swap is the hit candidate (in-price <= out-price + 1.0m); the model's xp for the
next three gameweeks against the points actually scored. Realised net = realised 3-gameweek gain - 4. Squads in a gameweek share a player pool, so
the standard errors below are too small (treat differences under ~1 point as noise). No bench or injury-flag effects (a swap is judged player for player).

| season | rule | hits taken | realised net per hit (se) |
|---|---|---|---|
| 2023-24 | old (value gain >= 5.5) | 56 | +9.66 (1.50) |
| | owner (net3 >= 4.0) | 421 | +5.28 (0.52) |
| 2024-25 | old | 8 | +5.88 (2.59) |
| | owner | 159 | +6.45 (0.54) |
| 2025-26 | old | 79 | +5.29 (0.71) |
| | owner | 493 | +4.42 (0.35) |

By predicted net: below 0: -9.8 / -8.5 / -8.6 realised (hits lose); 0-2.5: -2.1 / +0.9 / -4.0; 2.5-4: +0.8 / +5.3 / +0.6; 4-6: +4.1 / +8.9 / +4.2;
6-9: +9.3 / +1.7 / +6.2. So a predicted net of 4+ was worth taking in every season, while 2.5-4 was roughly break-even (one season clearly positive), and
the realised net sits close to the predicted one in the 4-6 band. Reading: the owner's bar is supported and is NOT worse than the old rule: each
hit earns a little less on average than under the old rule (which almost never fired: 8-79 candidates against 159-493) but the total points gained are
3-8x larger. The cost is that hits become much more frequent for the AI team and the planner; `MAX_HITS` = 2 per week still caps it. Flagged cases:
only 8-37 candidates per season had a seller with no match that gameweek (the history has no injury flags), none above the 2.5 bar in two seasons
and a handful in the third (-0.5 realised, se 3), so the lower 2.5 bar is untested and rests on the owner's judgement.
Live code: `ai_team.hit_check` (same gate for the AI team and `planner._hit_gate`). The live figure is the squad best-XI score summed over three gameweeks,
not the player-for-player difference used here, so a bench seller counts for less than in this table. Re-run `python calibrate_hits.py` as seasons are added.


## AI team and model fixes (31 Dec 2026)

Data: vaastav 2023-24, 2024-25, 2025-26, one-match gameweeks from GW6 with the real FDR (47,168 player-gameweeks; "regulars" = 270+ earlier minutes), the
minutes model fitted leave-one-season-out, points = 0.8 x model + 0.2 x form. Differences are paired, standard errors clustered by gameweek. No fitness or
odds history exists, so neither is in these tests. Negative MSE differences are better.

**Correction below 1 expected point.** The per-position line (a + b x xP) is fitted on players rated about 1+. Used as it is below that, MSE is 0.180 (SE 0.005)
worse than running it straight to 0, in all three seasons (20,108 rows; a midfielder rated 0-0.25 was corrected to 0.85 and scored 0.08). Regulars'
top 10 and captain are unchanged. Adopted (`learn.apply_line`).

**Does m2 still need the old line?** Tested on DEF / GKP, against the line learned under m1 that is still applied as a bridge.

| DEF / GKP line | MSE, regulars | weekly top 10 | captain |
|---|---|---|---|
| none | +0.0053 (0.0033) | -0.117 (0.044), negative in all 3 seasons | -0.001 (0.010) |
| refitted on m2 xP rebuilt for GW8-18 (GKP 0.152 + 0.928x, DEF 0.333 + 0.885x) | +0.0003 (0.0017) | -0.058 (0.035), negative in all 3 seasons | -0.002 (0.007) |

Defenders and keepers rated 3.5+ before correction scored 3.58 against 3.98 raw and 3.72 with the old line, so the top is still too high without it. On this season's
GW8-18 rows (rebuilt xP matches the logged figure at r = 0.99) old line minus none is -0.007 (0.040) for DEF and +0.077 (0.042) for GKP; refit minus old is
-0.006 (0.020) and -0.003 (0.030). Old line kept.

Not adopted, worth a decision: refitting only MID (0.484 + 0.849x) and FWD (0.057 + 1.049x) the same way gives MSE -0.0129 (0.0034), better in all three seasons, top 10
+0.046 (0.038), captain +0.036 (0.044), but the 2025-26 top 10 is -0.082 (0.069).

**PRIOR["cs"] 0.30 -> 0.23.** Rejected: MSE -0.0001 (0.0001) for regulars and for everyone, sign differs by season; under 500 minutes (DEF / GKP) -0.0005 (0.0008).

**An hour off the bench as a non-start.** Rejected: the three-match start features then match the fit exactly, but on the 287 rows it touches the start chance reads 66%
against 54% actual (Brier 0.258, against 0.233 as it was). Refitting both models with "60+ minutes counts as a start" moves their overall Brier by 0.0001 or less.

**Fitness fade.** One curve, the doubt halves each gameweek (`fitness.fade`). Not a backtest: this season's log gives minutes against the usual share of 0.64 / 0.88 / 1.03 for
75% players in the week, the next and the one after (78 / 67 / 63 rows, relative to fit players) and 0.47 / 0.61 / 0.59 for 50% (24 / 19 / 13 rows).
