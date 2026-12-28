"""Recent box-score usage: fills in the stats that have no betting market (a back's catches, a receiver's carries, fumbles).
form(P, season, week) only looks at games before that week, so rebuilt weeks stay honest."""
import numpy as np, pandas as pd
from common import key

HALF, GAMES = 5.0, 16                                     # a game five games ago counts half as much as the last one
COLS = dict(rec="receptions", rec_yds="receiving_yards", rush_yds="rushing_yards")
MORE = dict(tgt="targets", car="carries", tds="tds_", pass_tds="passing_tds")      # also used by the regressions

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

def fill(pos, stat, f, s, model):
    """A stat with no market: a linear regression on his recent usage, his team's Vegas implied points and the spread (fit_fill.py)."""
    r = model["fill"].get(pos, {}).get(stat)
    if not r: return f.get(stat, 0.)
    imp, opp = (s or {}).get("imp"), (s or {}).get("oimp"); imp, sp = (22.5, 0.) if imp is None or opp is None else (imp, imp-opp)
    return max(float(np.dot(r["b"], [1, *(f[x] for x in r["x"]), imp, sp])), .02)

def catches(m, f, rush, u):
    """A back's expected catches move with his role today: compares today's rushing line with his recent rushing."""
    c, g, _ = u["catch"]; return m*((rush+c)/(f["rush_yds"]+c))**g
