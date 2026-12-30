# Rankings curve (γ) against ridge and lasso

Players with a FantasyPros rank and a box score. Each season 2022-2026 forecast from earlier ones only (from 2020). Half PPR, root mean squared miss; t by week against the curve, minus = worse.

| | games | curve | usage + Vegas, ridge | + opponent, lasso | rank + everything, ridge | rank + everything, lasso |
|---|---|---|---|---|---|---|
| QB | 2,527 | 7.360 | 7.492 (-2.8) | 7.493 (-2.7) | 7.376 (-0.5) | 7.352 (+0.5) |
| RB | 5,312 | 6.194 | 6.358 (-5.7) | 6.368 (-6.2) | 6.202 (-0.7) | 6.191 (+0.3) |
| WR | 7,263 | 6.065 | 6.164 (-5.7) | 6.163 (-5.9) | 6.069 (-0.5) | 6.065 (0.0) |
| TE | 3,296 | 5.020 | 5.073 (-2.4) | 5.071 (-2.3) | 5.014 (+0.2) | 5.010 (+0.8) |

Same picture in standard and full PPR and among low-ranked players only. One of the eight extra checks with the rank (backs, standard scoring, lasso) reached t = 2.2, for 0.3% off the miss.
Inputs: usage at half-lives of 3 and 8 games, target/carry/air-yard shares, games played, team quarterback's record, recent shares of teammates without a rank this week, implied points, home, wind; opponent: what the defense allowed to the position and overall, half-life 6 games.

Opponent: the Vegas step on top of the rank helps backs (t = 3.6, 5 of 5 seasons), receivers (1.9), quarterbacks (1.7), tight ends (0.6). What the defense allowed adds nothing on top.
Defenses, total points: .288 with everything, .283 without the opponent's record (sacks .261 to .188, t = 6.0), .148 without Vegas points for the opponent either. Kickers: .169, .172, .159.

## Players without props score below the curve

Weeks 1-16 of 2026, players on the fallback at kickoff who played a snap, no stat = 0. Actual over forecast points (90% range):
RB 0.64 (0.51-0.76, 139 games), WR 0.69 (0.58-0.80, 87), TE 1.12 (0.75-1.52, 34), QB 0.24 (0.11-0.37, 22; 52 of 74 never played). Players with props and a similar curve: RB 0.91, WR 0.91, TE 1.02, QB 0.99.
Part of the 9% is that the curve was fitted on players who recorded a stat.
