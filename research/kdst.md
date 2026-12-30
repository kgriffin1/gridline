# Kickers and defenses as stats

Code: `pipeline/kdst.py` (forecast), `pipeline/fit_kdst.py` (fit and test), `site/kdst.js` (scoring in the app). Model: `data/kdst_model.json`. Library: `site/data/kd.json`.

Regressions predict a few averages; a library of 1,200 real games per position (2016 on, recent seasons more likely) is reweighted by exponential tilting until its averages match; every library game is scored under the league's rules.

## Test: 2021-2026, each season forecast from earlier ones only, usual Sleeper rules

| | games | corr | was (expert rank + Vegas) | rmse | was | CRPS | was | in 80% range |
|---|---|---|---|---|---|---|---|---|
| defenses | 2,952 | .280 | .251 | 5.745 | 5.794 | 3.194 | 3.226 | .826 |
| kickers | 2,847 | .150 | .118 | 4.566 | 4.587 | 2.588 | 2.613 | .812 |

Squared error saved, by week: t = 2.9 for defenses, 1.7 for kickers. Correlation better in 5 of 6 seasons for defenses (2023: .258 against .260) and 6 of 6 for kickers. Averaging in the expert ranks didn't help.

## Real leagues' rules (2026 leagues from the lineup study)

106 + 84 of 304 leagues use one of Sleeper's two default kicker rules; 177 of 319 the default defense rules. 88 and 115 different sets in all.
Leagues with other rules: corr .308 with their rules, .298 with the usual ones (defenses); .148 and .147 (kickers). Average miss, in standard deviations: .749 against .805 for the old method, which ignored the rules.
9 leagues whose rules really reorder defenses: .299 against .222.

## Sleeper's stats against nflverse, 2026

Same in 96-100% of games for sacks, interceptions, safeties, return yards, yards allowed and every kick. Points allowed leave out 6 for each touchdown and 2 for each safety scored against the offense. A blocked kick counts as a miss. Fumbles on special teams are listed apart (def_st_ff, def_st_fum_rec).
