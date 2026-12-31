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

def box_scores(season):
    """This season's and last season's player box scores, for recent usage."""
    return pd.concat([csv(f"{NFLVERSE}/stats_player/stats_player_week_{y}.csv") for y in (season-1, season)], ignore_index=True)
