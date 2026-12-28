# Trades in expected wins

Code: `site/trade.js` (runs in the page's worker). Inputs: `site/data/outlook/{season}-{week}.json`, the rest-of-season forecast for every player as of that week.

## Constants (2017-2026 regular seasons)

- Active next game by team games missed in a row (0, 1, 2, 3, 4+): .94, .38, .29, .26, .16. After playing: .915. After sitting: .25 to .30, or .15 after 4+.
- Variance of a player's true level around the forecast, now + per week ahead: QB 4.5 + .67, RB 7.4 + .46, WR 4.4 + .55, TE 3.4 + .30.
- Variance of one game's score at level m: QB 32 + 1.2m, RB 1 + 4.1m, WR -4 + 5m, TE -7.5 + 5m (floor 9).
- Same-team correlation with the quarterback: WR .27, TE .25, RB .05. Kickers and defenses: 8 points, variance 24.

These use all seasons, including the ones replayed below. The player forecasts are walk-forward: fitted only on earlier seasons.

## Replay

320 mock 12-team leagues (snake draft on the forecast, with random position leanings per manager), 2019-2026, after weeks 4, 6, 8, 10 and 12. One team per league ran the finder; its top 6 deals by its own gain were graded with real scores. A week's result is graded against the other ten teams instead of one opponent, to cut noise.

| | forecast | actual | s.e. across 8 seasons |
|---|---|---|---|
| finder's side, wins | .52 | .68 | .07 |
| partner's side, wins | .16 | .19 | .07 |

Finder's side gained in 75% of trades, partner 57%, both 36%. Season averages: finder's side positive in 8 of 8, partner 7 of 8 (2022: -.03).
Random 1-for-1 trades: actual gain rose about 1.06 per 1.00 forecast.

Win chances, 32,640 team-weeks (forecast -> actual): .32 -> .32, .38 -> .37, .43 -> .42, .48 -> .47, .52 -> .53, .57 -> .58, .62 -> .63, .68 -> .68.

## Waivers

Same engine, one team. Free agents (top 10-20 healthy per position plus a few injured) are each tried against the 8 cheapest drops, then the best 3 drops per player are valued on 300-900 futures.
Replay: 800 mock leagues, 2019-2026, after weeks 4 to 12, top 5 suggestions each (4,000 pickups). Standard errors across the 8 seasons.

| | forecast | actual | with a random drop instead |
|---|---|---|---|
| all five | .034 | .025 +- .012 | -.139 +- .008 |
| top one | .049 | .063 +- .019 | -.126 +- .026 |

Top one helped 34%, hurt 30%. Season averages: positive in 6 of 8 (2019: -.02, 2024: -.02).
