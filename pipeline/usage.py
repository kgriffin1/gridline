"""Recent box-score usage: fills in the stats that have no betting market (a back's catches, a receiver's carries, fumbles).
form(P, season, week) only looks at games before that week, so rebuilt weeks stay honest."""
import numpy as np, pandas as pd
from common import key

HALF, GAMES = 5.0, 16                                     # a game five games ago counts half as much as the last one
COLS = dict(rec="receptions", rec_yds="receiving_yards", rush_yds="rushing_yards")

def form(P, season, week, model):
    """{(name key, position): recent per-game averages, pulled toward a depth player's when there are few games}"""
    u = model["usage"]; P = P[(P.season_type=="REG")&((P.season<season)|((P.season==season)&(P.week<week)))&(P.season>=season-1)&P.position.isin(["QB","RB","FB","WR","TE"])]
    P = P.assign(position=P.position.replace("FB","RB")).sort_values(["season","week"]); out = {}
    for (_, pos), g in P.groupby(["player_id","position"]):
        g = g.tail(GAMES); w = .5**(np.arange(len(g))[::-1]/HALF); pr = u["prior"][pos]; k = u["prior_games"]
        f = {s: float(((w*g[c].fillna(0)).sum()+k*pr[s])/(w.sum()+k)) for s, c in COLS.items()}
        f["ypc"] = float(((w*g.receiving_yards.fillna(0)).sum()+u["ypc_catches"]*pr["ypc"])/((w*g.receptions.fillna(0)).sum()+u["ypc_catches"])); out[(key(g.player_display_name.iloc[-1]), pos)] = f
    return out

def catches(f, rush, u):
    """A back's expected catches: his recent catches, scaled by how today's rushing line compares with his recent rushing."""
    c, g, k = u["catch"]; return k*f["rec"]*((rush+c)/(f["rush_yds"]+c))**g
