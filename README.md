# Gridline

Prop-based fantasy football projections, a win-probability lineup optimizer for Sleeper leagues, and a running accuracy record.

## Put it online

1. Create a **public** GitHub repository and push this folder to its `main` branch.
2. In the repository, open **Settings → Pages** and set the source to **GitHub Actions**.
3. Open **Actions → Update projections → Run workflow**. The site address appears on the finished run.
4. On an Android phone, open that address in Chrome and choose **Add to Home screen → Install**.

A `PROPLINE_KEY` repository secret is optional and blends sportsbook props from PropLine with Kalshi's. Nothing raw from PropLine is saved, because its terms don't allow republishing the feed. An `ODDS_API_KEY` repository secret is optional. Without it, players missing from Kalshi use the rankings fallback.

## What runs, and when

`.github/workflows/live.yml` keeps time. Each run refreshes in-game odds if a game is on, starts `update.yml` when an hour has passed or a kickoff is near, and starts its own successor, which waits in an environment with a wait timer: 4 minutes during games, 55 otherwise. Create both once, under Settings → Environments: `live` with a 4-minute wait timer and `hourly` with 55. Without them, updates fall back to GitHub's own hourly schedule, which often skips runs, and in-game odds refresh only if a run happens to start during a game.

In-game odds go to `live.json` on the `live` branch, which is overwritten each time. Kalshi has no daily request limit; PropLine is only read by full updates, one request per remaining game plus one, so about 400 a day at most against a free limit of 1,000.

`.github/workflows/update.yml` does the full update. Between commits the live files are kept in GitHub's cache; they are committed once a day and after each kickoff. GitHub switches schedules off after 60 days without commits, so each September open Actions, Update projections, and press Enable workflow. Each run:

| Step | Writes |
|---|---|
| Downloads Kalshi player props and saves the raw response | `data/snapshots/<season>/w<week>/kalshi-*.json.gz` |
| Downloads the day's expert consensus rankings | `data/snapshots/<season>/w<week>/rankings-*.csv.gz` |
| Fits distributions and freezes each player at his kickoff | `data/projections/<season>-<week>.json` |
| Grades finished games against nflverse box scores | `site/data/accuracy.json`, `site/data/winprob.json` |
| Rebuilds expected fantasy points when nflverse posts new plays | `site/data/research.json` |
| Reads Sleeper's injury list, at most once a day | `site/data/sleeper.json` |
| Records what each source covered | `site/data/status.json` |

If `ODDS_API_KEY` is set, The Odds API is called only for a game that starts within 30 hours, is missing from Kalshi, and hasn't been pulled before.

## Code

- `pipeline/sources.py`: downloads and price parsing
- `pipeline/ladders.py`: prop ladders to stat distributions to fantasy points
- `pipeline/gamma_fallback.py`: rankings to a gamma distribution
- `pipeline/project.py`: weekly projection file, freezing, scratches
- `pipeline/backfill_kalshi.py`: past Kalshi quotes, one hour before kickoff (Actions → Backfill Kalshi history); `pipeline/build_history.py` turns them into graded forecasts
- `pipeline/run.py`: the full update; `pipeline/live.py`: in-game forecasts and the clock
- `pipeline/usage.py`: recent usage and the regressions for stats with no market; `pipeline/fit_fill.py` fits them
- `pipeline/xfp.py`: expected fantasy points from play-by-play; `pipeline/fit_xfp.py` fits its models
- `pipeline/ros.py`: rest-of-season forecast; `pipeline/fit_ros.py` fits it and runs the walk-forward test (`site/data/forecast_test.json`)
- `site/trade.js`: trade analyzer and finder in expected wins; constants and replay in `research/trades.md`
- `research/stacked_matchups.py`: the 109-week replay behind the stack results (paths are from the original workspace)
- `pipeline/fit_models.py`: refits correlations and turnovers; `pipeline/fit_gamma.py` is the script that fitted the fallback (paths are from the original workspace)
- `site/engine.js`: simulation and lineup search; `site/app.js`: the pages. Leagues load from Sleeper or ESPN; `eWeek()` turns ESPN's answers into Sleeper's format, using the player ID table in `site/data/espn.json`

Tests: `python tests/test_pipeline.py` and `node tests/engine.test.js`

## Data credits

- Weeks 5 to 16 of 2026 were converted from [dkori/odds-derived-ff-projections](https://github.com/dkori/odds-derived-ff-projections) (AGPL-3.0). Only its published projection data was used, not its code.
- Box scores, rosters and schedules: [nflverse](https://github.com/nflverse/nflverse-data). Consensus rankings: FantasyPros via [DynastyProcess](https://github.com/dynastyprocess/data).

- Sportsbook weights were checked against lines saved publicly by [azcal/mbm-nfl](https://github.com/azcal/mbm-nfl) and [dkaps6/imtiredofthis](https://github.com/dkaps6/imtiredofthis). None of that data is in this repository.

## Known limits

- Raw Kalshi files are saved before they are read, and the job fails visibly if it reads no quotes.
- In a game, players without live prices are approximated as points so far plus a share of the remaining projection.
- Tight end premium, yardage bonuses and individual defensive players aren't modeled.
