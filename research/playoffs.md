# Playoff and title chances

`season()` in `site/trade.js` plays out the rest of a league's season 20,000 times: real standings, schedule and tie-breaks, then the league's own bracket. `standings()` in `site/app.js` reads the rules.

**Sleeper's settings**, checked on the brackets and scores of finished 2025 seasons: `playoff_round_type` 0 is one week a round, 1 a two-week final, 2 two weeks a round. `playoff_seed_type` 1 reseeds. Record, then points for, gave the same playoff teams as the real bracket in 463 of 475 league seasons without divisions, and 41 of 47 with them (division winners first).

**Making the playoffs** (`research/playoffs.js`): 282 public Sleeper leagues, 2026, after Weeks 3, 5, 7, 9, 11 and 13. Brier score, lower is better:

| After week | Ours | Every team equally good | In a playoff spot today |
|---|---|---|---|
| 3 | .157 | .175 | .256 |
| 5 | .133 | .144 | .217 |
| 7 | .112 | .119 | .173 |
| 9 | .090 | .094 | .139 |
| 11 | .065 | .070 | .102 |
| 13 | .041 | .045 | .070 |

Better than equal teams with t = 7.6, one observation per league. All these leagues share one NFL season, so the t value is generous. Calibration, forecast and actual: .02/.02, .15/.15, .25/.25, .35/.33, .45/.45, .55/.55, .65/.63, .75/.78, .85/.86, .98/.98.

**Winning the title**: 2026 finals weren't over, so 625 made-up leagues drafted from 2019-2026 players were replayed with real scores. Forecast and actual: 2.5%/1.7%, 4.8%/4.8%, 7.9%/7.4%, 12.0%/12.4%, 17.0%/19.0%.
