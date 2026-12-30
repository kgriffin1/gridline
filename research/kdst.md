# Kickers and defenses as stats

Code: `pipeline/kdst.py` (forecast), `pipeline/fit_kdst.py` (fit and test), `site/kdst.js` (scoring in the app). Model: `data/kdst_model.json`. Library: `site/data/kd.json`.

Regressions predict a few averages; a library of 1,200 real games per position (2016 on, recent seasons more likely) is reweighted by exponential tilting until its averages match; every library game is scored under the league's rules.

## Test: 2021-2026, each season forecast from earlier ones only, usual Sleeper rules

| | games | corr | was (expert rank + Vegas) | rmse | was | CRPS | was | in 80% range |
|---|---|---|---|---|---|---|---|---|
| defenses | 2,952 | .283 | .251 | 5.742 | 5.794 | 3.19 | 3.226 | .83 |
| kickers | 2,847 | .150 | .118 | 4.566 | 4.587 | 2.588 | 2.613 | .812 |

Squared error saved, by week: t = 2.9 for defenses (before the quarterback input below), 1.7 for kickers. Correlation better in all 6 seasons for both.

## Real leagues' rules (2026 leagues from the lineup study)

106 + 84 of 304 leagues use one of Sleeper's two default kicker rules; 177 of 319 the default defense rules. 88 and 115 different sets in all.
Leagues with other rules: corr .308 with their rules, .298 with the usual ones (defenses); .148 and .147 (kickers). Average miss, in standard deviations: .749 against .805 for the old method, which ignored the rules.
9 leagues whose rules really reorder defenses: .299 against .222.

## Sleeper's stats against nflverse, 2026

Same in 96-100% of games for sacks, interceptions, safeties, return yards, yards allowed and every kick. Points allowed leave out 6 for each touchdown and 2 for each safety scored against the offense. A blocked kick counts as a miss. Fumbles on special teams are listed apart (def_st_ff, def_st_fum_rec).

## Against Sleeper's own projections, 2021-2026 (kdst_compare.py, run by kdst_study.yml)

Usual Sleeper rules, same games. Our Vegas lines are the closing ones; Sleeper's numbers are its last update, made around kickoff or later.

| | games | corr ours | Sleeper | FantasyPros rank* | rmse ours | Sleeper | squared error saved, t by week | top 5 a week, ours / Sleeper |
|---|---|---|---|---|---|---|---|---|
| defenses | 3,198 | .288 | .242 | .259 | 5.771 | 5.867 | 4.0 | 9.76 / 9.88 |
| kickers | 3,122 | .161 | .117 | .123 | 4.627 | 4.682 | 3.8 | 8.84 / 8.63 |

*On the 2,952 and 2,880 games with a rank, where ours are .283 and .157.
All three in one regression: ours t = 5.6 and 5.6, Sleeper 0.8 and 1.4, FantasyPros 1.6 and 0.2. A blend with Sleeper, its weight learned on earlier seasons, made the miss bigger for both.
Sleeper puts all of a defense's chance in one points-allowed step (the one its average falls in), which costs it accuracy.

## FantasyPros' ranks as an input

Rank, less what our inputs already say about it, added to each regression; learned on earlier seasons, tested on 2022-2026. Correlation without and with it: sacks .252/.252, takeaways .090/.089, defensive touchdowns .051/.044, points allowed .402/.401, yards allowed .400/.402, total points .287/.287; kickers' total points .155/.154. No gain has t above 0.6. The ranks come from a weekly file, sometimes days before kickoff.

## Lasso, more inputs

Penalty picked by leaving out one season at a time. 2021-2026, correlation:

| defenses | sacks | takeaways | points allowed | yards allowed | total points |
|---|---|---|---|---|---|
| ridge, 13 inputs (before) | .234 | .096 | .398 | .401 | .287 |
| lasso, same inputs | .235 | .100 | .403 | .402 | .289 |
| lasso, 135 inputs | .249 | .103 | .403 | .403 | .289 |
| lasso + opposing quarterback (now) | .261 | .111 | .403 | .402 | .288 |

Sacks with the quarterback: t = 4.1 against before. After scoring, total points went from .285 to .288 (t = 0.7).
Kickers: lasso .166, ridge .169. His accuracy and share of 50+ tries: .166 to .169. Kept the ridge.
A trap: a team that never attempts a kick has no kicker in the box score. Treating him as unknown leaks the result and made kickers look like .187.
