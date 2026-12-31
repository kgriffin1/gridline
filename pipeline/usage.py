"""Recent box-score usage: fumble rates, yards per catch, and a player's recent averages for a stat that has no betting market when the lasso (skill.py) doesn't cover it.
form(P, season, week) only looks at games before that week, so rebuilt weeks stay honest."""
import numpy as np, pandas as pd
from common import key

HALF, GAMES = 5.0, 16                                     # a game five games ago counts half as much as the last one
COLS = dict(rec="receptions", rec_yds="receiving_yards", rush_yds="rushing_yards")
MORE = dict(tgt="targets", car="carries", tds="tds_", pass_tds="passing_tds")

def fumble_rate(pos, n, fum, u):
    """Lost fumbles per touch (per start for quarterbacks): career fumbles, pulled toward the league rate by sample size.
    Tested on 2006-2025: a raw career rate predicts the next season worse than the league rate; this blend does slightly better. Who recovers is luck, so the league's share is used."""
    rate, lost = u["fum"]["league"][pos]; w = u["fum"]["weight"][pos]; return (fum+w*rate)/(n+w)*lost

def form(P, season, week, model):
    """{(name key, position): recent per-game averages, pulled toward a depth player's when there are few games}"""
    u = model["usage"]; P = P[(P.season_type=="REG")&((P.season<season)|((P.season==season)&(P.week<week)))&(P.season>=season-1)&P.position.isin(["QB","RB","FB","WR","TE"])].copy()
    P = P.assign(position=P.position.replace("FB","RB"), **{c: 0. for c in ("rushing_tds","receiving_tds","targets","passing_tds") if c not in P}); P = P.assign(tds_=P.rushing_tds.fillna(0)+P.receiving_tds.fillna(0)).sort_values(["season","week"]); out = {}
    fz = u.get("fum")
    for (pid, pos), g in P.groupby(["player_id","position"]):
        if fz:                                              # career to date: totals through last season plus this season's earlier games
            c = fz["career"].get(pid, [0, 0]) if season > fz["through"] else [0, 0]; h = g[g.season > fz["through"]].fillna(0, axis=0) if len(g) else g
            if pos == "QB": h = h[h.attempts >= 10]
            n = c[0]+(len(h) if pos == "QB" else float((h.carries+h.receptions).sum())); fm = c[1]+float((h.rushing_fumbles+h.receiving_fumbles+h.sack_fumbles).sum())
        g = g.tail(GAMES); w = .5**(np.arange(len(g))[::-1]/HALF); pr = u["prior"][pos]; k = u["prior_games"]
        f = {s: float(((w*g[c].fillna(0)).sum()+k*pr[s])/(w.sum()+k)) for s, c in {**COLS, **MORE}.items() if s in pr}
        f["ypc"] = float(((w*g.receiving_yards.fillna(0)).sum()+u["ypc_catches"]*pr["ypc"])/((w*g.receptions.fillna(0)).sum()+u["ypc_catches"])); 
        if fz: f["fum"], f["fum_n"] = fumble_rate(pos, n, fm, u), n
        out[(key(g.player_display_name.iloc[-1]), pos)] = f
    return out

def fill(stat, f, own):
    """A stat with no market: what the lasso expects of him this week (own, from projected.averages). His recent average if it says nothing, as for a tight end's carries."""
    v = (own or {}).get(stat); return max(float(f.get(stat, 0.) if v is None else v), .02)
