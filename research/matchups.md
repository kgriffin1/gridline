# Do future opponents matter?

The rest-of-season forecast is points per game, the same for every game left. This asks whether adjusting each future week for its opponent predicts better.

**Rating a defense** (`pipeline/ros.py`, `ratings` and `matchups`): how many points past betting lines expected its opponents to score, plus the points it has given up to the position against what had been forecast for those players, both with recent games counting more and pulled toward average; plus home field. `FACE` holds the weights. The result is a percentage per team, week and position, kept between 80 and 120, stored as `mx` in `site/data/outlook/`.

**Test**: 135,115 player games, 2020 to 2026. Each season used weights fitted on other, earlier data, and each forecast only games already played. t values treat an NFL week as one observation.

| | t |
|---|---|
| All positions | 3.6 |
| QB | 3.1 to 3.5 |
| RB | 3.2 to 3.4 |
| TE | 1.7 |
| WR | 0.3 |

Better in six of seven seasons. Easiest fifth of matchups: forecast +6%, actual +4.4%. Hardest fifth: −5.7% and −5.7%.

- Betting lines implied by the ratings match the real ones with r = .80 one week ahead and .66 eight weeks ahead.
- Over all remaining games, 90% of players move by less than about 2.6%, because schedules even out.
- Correcting a player's average so far for the defenses he had already faced did not help, so it's left out.
