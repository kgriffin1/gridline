# Gridline

Prop-based fantasy football projections, a win-probability lineup optimizer for Sleeper leagues, and a running accuracy record.

## Put it online

1. Create a **public** GitHub repository and push this folder to its `main` branch.
2. In the repository, open **Settings → Pages** and set the source to **GitHub Actions**.
3. Open **Actions → Update projections → Run workflow**. The site address appears on the finished run.
4. On an Android phone, open that address in Chrome and choose **Add to Home screen → Install**.

All betting lines come from PropLine, so the app needs a `PROPLINE_KEY` repository secret. Without it, every player gets a projection without lines. PropLine's terms allow showing prices in an app but not publishing its data in bulk, so no price is saved here: this repository holds forecasts only. Records for testing are collected by a separate private repository.

## What runs, and when

`.github/workflows/live.yml` keeps time. Each run refreshes in-game odds if a game is on, starts `update.yml` when an hour has passed or a kickoff is near, and starts its own successor, which waits in an environment with a wait timer: 4 minutes during games, 55 otherwise. Create both once, under Settings → Environments: `live` with a 4-minute wait timer and `hourly` with 55. Without them, updates fall back to GitHub's own hourly schedule, which often skips runs, and in-game odds refresh only if a run happens to start during a game.

In-game forecasts go to `live.json` on the `live` branch, which is overwritten each time. PropLine returns every game in one request, so a busy Sunday takes about 250 of the 1,000 free requests a day.

`.github/workflows/update.yml` does the full update. Between commits the live files are kept in GitHub's cache; they are committed once a day and after each kickoff. GitHub switches schedules off after 60 days without commits, so each September open Actions, Update projections, and press Enable workflow. Each run:

| Step | Writes |
|---|---|
| Reads every line from PropLine and Sleeper's projections, fits distributions and freezes each player at his kickoff | `data/projections/<season>-<week>.json` |
| Grades finished games against nflverse box scores | `site/data/accuracy.json`, `site/data/winprob.json` |
| Rebuilds expected fantasy points when nflverse posts new plays | `site/data/research.json` |
| Reads Sleeper's injury list, at most once a day | `site/data/sleeper.json` |
| Records what each source covered | `site/data/status.json` |

## Code

- `pipeline/propline.py`: reads betting lines; `pipeline/sources.py`: other downloads
- `pipeline/ladders.py`: prop ladders to stat distributions to fantasy points
- `pipeline/projected.py`: players without lines, from Sleeper's projection
- `pipeline/project.py`: weekly projection file, freezing, scratches
- `pipeline/run.py`: the full update; `pipeline/live.py`: in-game forecasts and the clock
- `pipeline/usage.py`: recent usage and the regressions for stats with no market; `pipeline/fit_fill.py` fits them
- `pipeline/xfp.py`: expected fantasy points from play-by-play; `pipeline/fit_xfp.py` fits its models
- `pipeline/ros.py`: rest-of-season forecast; `pipeline/fit_ros.py` fits it and runs the walk-forward test (`site/data/forecast_test.json`)
- `site/trade.js`: trade analyzer and finder in expected wins; constants and replay in `research/trades.md`
- `pipeline/fit_models.py`: refits correlations and turnovers
- `site/engine.js`: simulation and lineup search; `site/app.js`: the pages. Leagues load from Sleeper or ESPN; `eWeek()` turns ESPN's answers into Sleeper's format, using the player ID table in `site/data/espn.json`

Tests: `python tests/test_pipeline.py` and `node tests/engine.test.js`

## Data credits

- Weeks 5 to 16 of 2026 were converted from [dkori/odds-derived-ff-projections](https://github.com/dkori/odds-derived-ff-projections) (AGPL-3.0). Only its published projection data was used, not its code.
- Box scores, rosters and schedules: [nflverse](https://github.com/nflverse/nflverse-data). Injuries, depth charts and projections for players without lines: Sleeper (non-commercial use). Betting lines: PropLine.

- Sportsbook weights were checked against lines saved publicly by [azcal/mbm-nfl](https://github.com/azcal/mbm-nfl) and [dkaps6/imtiredofthis](https://github.com/dkaps6/imtiredofthis). None of that data is in this repository.

## Known limits

- The job fails visibly if it reads no lines within 36 hours of a kickoff.
- In a game, players without live prices are approximated as points so far plus a share of the remaining projection.
- Tight end premium, yardage bonuses and individual defensive players aren't modeled.
