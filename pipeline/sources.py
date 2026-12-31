"""Downloads: nflverse files and Sleeper. Betting lines come from propline.py."""
import os, io, json, time, urllib.request
import pandas as pd

NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"

def get(url, tries=3):
    for i in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"props-projections/1.0"}), timeout=60)
            return r.read(), dict(r.headers)
        except Exception as e:
            code = getattr(e, "code", None)
            if code in (401, 403, 404, 422) or i == tries-1: raise
            time.sleep(3*(i+1))

def csv(url): return pd.read_csv(io.BytesIO(get(url)[0]), low_memory=False)

WEEKLY = "https://api.sleeper.app/projections/nfl/{}/{}?season_type=regular&"+"&".join("position[]="+p for p in ("QB","RB","WR","TE","K","DEF"))

def sleeper_week(season, week):
    """Sleeper's own projections for a finished week. No forecast uses them: they are only what the app is compared with on the Accuracy tab (export.misses). This address isn't in Sleeper's documentation."""
    d = json.loads(get(WEEKLY.format(season, week))[0]); assert len(d) > 1000, "short answer"; return d

HALF = dict(pass_yd=.04, pass_td=4, pass_int=-1, pass_2pt=2, rush_yd=.1, rush_td=6, rush_2pt=2, rec=.5, rec_yd=.1, rec_td=6, rec_2pt=2, fum_lost=-2)
def sleeper_points(rows):
    """Sleeper's projection for each player in half PPR with 4-point passing touchdowns"""
    o = {str(x["player_id"]): sum(v*((x.get("stats") or {}).get(k) or 0) for k, v in HALF.items()) for x in rows}; return {i: v for i, v in o.items() if v > 0}

def box_scores(season):
    """This season's and last season's player box scores, for recent usage."""
    return pd.concat([csv(f"{NFLVERSE}/stats_player/stats_player_week_{y}.csv") for y in (season-1, season)], ignore_index=True)
