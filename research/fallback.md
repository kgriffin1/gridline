# Rankings curve (γ) against ridge and lasso

Players with a FantasyPros rank and a box score. Each season 2022-2026 forecast from earlier ones only (from 2020). Half PPR, root mean squared miss; t by week against the curve, minus = worse.

| | games | curve | usage + Vegas, ridge | + opponent, lasso | rank + everything, ridge | rank + everything, lasso |
|---|---|---|---|---|---|---|
| QB | 2,527 | 7.360 | 7.492 (-2.8) | 7.493 (-2.7) | 7.376 (-0.5) | 7.352 (+0.5) |
| RB | 5,312 | 6.194 | 6.358 (-5.7) | 6.368 (-6.2) | 6.202 (-0.7) | 6.191 (+0.3) |
| WR | 7,263 | 6.065 | 6.164 (-5.7) | 6.163 (-5.9) | 6.069 (-0.5) | 6.065 (0.0) |
| TE | 3,296 | 5.020 | 5.073 (-2.4) | 5.071 (-2.3) | 5.014 (+0.2) | 5.010 (+0.8) |

Same picture in standard and full PPR and among low-ranked players only. One of the 14 extra checks with the rank (backs, standard scoring, lasso) reached t = 2.2, for 0.3% off the miss.
Inputs: usage at half-lives of 3 and 8 games, target/carry/air-yard shares, games played, team quarterback's record, recent shares of teammates without a rank this week, implied points, home, wind; opponent: what the defense allowed to the position and overall, half-life 6 games.

Opponent: the Vegas step on top of the rank helps backs (t = 3.6, 5 of 5 seasons), receivers (1.9), quarterbacks (1.7), tight ends (0.6). What the defense allowed adds nothing on top.
Defenses, total points: .288 with everything, .283 without the opponent's record (sacks .261 to .188, t = 6.0), .148 without Vegas points for the opponent either. Kickers: .169, .172, .159.

## Players without props score below the curve

Weeks 1-16 of 2026, players on the fallback at kickoff who played a snap, no stat = 0. Actual over forecast points (90% range):
RB 0.64 (0.51-0.76, 139 games), WR 0.69 (0.58-0.80, 87), TE 1.12 (0.75-1.52, 34), QB 0.24 (0.11-0.37, 22; 52 of 74 never played). Players with props and a similar curve: RB 0.91, WR 0.91, TE 1.02, QB 0.99.
Part of the 9% is that the curve was fitted on players who recorded a stat.

## What changed in the curve (30 December 2026)

Test: each season 2022-2026 forecast from earlier ones; players who took a snap with no stat are graded as zeros. CRPS, low-ranked players (RB past 36, WR past 48, TE past 18), then startable ones:

| | old curve | + zeros | + a season ago counts 80% (now) | t against old | seasons better |
|---|---|---|---|---|---|
| RB low / startable | 2.315 / 4.057 | 2.281 / 4.059 | 2.273 / 4.058 | 10.1 / -0.5 | 5 / 1 of 5 |
| WR low / startable | 2.634 / 3.849 | 2.600 / 3.848 | 2.597 / 3.849 | 7.3 / 0.5 | 5 / 4 |
| TE low / startable | 2.191 / 3.262 | 2.163 / 3.260 | 2.161 / 3.263 | 5.1 / -0.3 | 5 / 3 |

Quarterbacks: zeros made the startable ones worse (4.231 to 4.248, t = -3.5), so they get the 80% only (4.228, t = 1.4). Counting a season ago as 50-90% gives nearly the same result.

## Backs and receivers without lines (tested, not used)

Left out on 30 December 2026: it rests on one season, and few such players clear the floor. Above 4 forecast points there were 69 in 16 weeks, 6.3 forecast against 4.9 actual.

On top of the new curve, weeks 1-16 of 2026, each week forecast from the weeks before it (186 games): CRPS 1.827 as is, 1.690 with an extra chance of a zero (t = 2.8, 9 of 14 weeks), 1.721 scaled down (t = 3.1), 1.687 with both. Best single chance on all weeks: 25%. Backs alone t = 3.0; receivers alone gain in size but not reliably (60 games, t = -0.3 by week).
14 of them were forecast above 8: 10.4 against 9.9 actual, so the step would fade out from 6 to 9.
Share of a game's final lines already up, week 16: 99% in the last 3 hours, 92% at 6-12 hours, 80% at 12-24, 75% at 24-36, 61% at 36-48. So it would have to phase in from 36 to 12 hours.

## The floor

4 points in the chosen scoring, 8 for quarterbacks (first 5 and 10; lowered for 14-team leagues). It keeps about 54 backs, 78 receivers, 33 tight ends and 31 quarterbacks a week and drops 16% of graded games; the share inside the 80% range goes from 78.3% to 79.1%. At 5 and 10: In 2026 the 48th back averaged 4.8, the 60th receiver 5.3, the 24th tight end 5.6 and the 30th quarterback 11.1. Players forecast under 5 made up 24% of graded games. The share inside the 80% range went from 77% to 79% (QB to TE, floor of 5 for all), because lumpy near-zero scores are hard to cover.
