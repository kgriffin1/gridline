"""Recent box-score usage: fills in the stats that have no betting market (a back's catches, a receiver's carries, fumbles).
form(P, season, week) only looks at games before that week, so rebuilt weeks stay honest."""
import numpy as np, pandas as pd
from common import key

HALF, GAMES = 5.0, 16                                     # a game five games ago counts half as much as the last one
COLS = dict(rec="receptions", rec_yds="receiving_yards", rush_yds="rushing_yards")

def fumble_rate(pos, n, fum, u):
    """Lost fumbles per touch (per start for quarterbacks): career fumbles, pulled toward the league rate by sample size.
    Tested on 2006-2025: a raw career rate predicts the next season worse than the league rate; this blend does slightly better. Who recovers is luck, so the league's share is used."""
    rate, lost = u["fum"]["league"][pos]; w = u["fum"]["weight"][pos]; return (fum+w*rate)/(n+w)*lost

def form(P, season, week, model):
    """{(name key, position): recent per-game averages, pulled toward a depth player's when there are few games}"""
    u = model["usage"]; P = P[(P.season_type=="REG")&((P.season<season)|((P.season==season)&(P.week<week)))&(P.season>=season-1)&P.position.isin(["QB","RB","FB","WR","TE"])]
    P = P.assign(position=P.position.replace("FB","RB")).sort_values(["season","week"]); out = {}
    fz = u.get("fum")
    for (pid, pos), g in P.groupby(["player_id","position"]):
        if fz:                                              # career to date: totals through last season plus this season's earlier games
            c = fz["career"].get(pid, [0, 0]) if season > fz["through"] else [0, 0]; h = g[g.season > fz["through"]].fillna(0, axis=0) if len(g) else g
            if pos == "QB": h = h[h.attempts >= 10]
            n = c[0]+(len(h) if pos == "QB" else float((h.carries+h.receptions).sum())); fm = c[1]+float((h.rushing_fumbles+h.receiving_fumbles+h.sack_fumbles).sum())
        g = g.tail(GAMES); w = .5**(np.arange(len(g))[::-1]/HALF); pr = u["prior"][pos]; k = u["prior_games"]
        f = {s: float(((w*g[c].fillna(0)).sum()+k*pr[s])/(w.sum()+k)) for s, c in COLS.items()}
        f["ypc"] = float(((w*g.receiving_yards.fillna(0)).sum()+u["ypc_catches"]*pr["ypc"])/((w*g.receptions.fillna(0)).sum()+u["ypc_catches"])); 
        if fz: f["fum"], f["fum_n"] = fumble_rate(pos, n, fm, u), n
        out[(key(g.player_display_name.iloc[-1]), pos)] = f
    return out

def catches(f, rush, u):
    """A back's expected catches: his recent catches, scaled by how today's rushing line compares with his recent rushing."""
    c, g, k = u["catch"]; return k*f["rec"]*((rush+c)/(f["rush_yds"]+c))**g

PUB = dict(rec="rec", rec_yds="rec_yd", rush_yds="rush_yd", ints="pass_int", pass_tds="pass_td")

def published(df, season, week):
    """Someone else's stat projections for players and stats with no market: {sleeper id: {stat: average}}"""
    df = df[(df.season==season)&(df.week==week)&df.sleeper_id.notna()]; out = {}
    for r in df.to_dict("records"):
        v = {s: round(float(r[c]), 3) for s, c in PUB.items() if c in r and pd.notna(r[c]) and 0 <= float(r[c]) < 400}
        v["tds"] = round(sum(float(r.get(c) or 0) for c in ("rec_td","rush_td") if pd.notna(r.get(c))), 3); v["team"] = str(r["team"]); out[str(int(r["sleeper_id"]))] = v
    return out

def keep_published(path, new, sched, now):
    """Saves them per week. A player's row stops changing once his game starts, so past weeks can be rebuilt fairly."""
    import json, os
    old = json.load(open(path)) if os.path.exists(path) else {}; started = {t for t, s in sched.items() if s["ko"] <= now}
    out = {**{k: v for k, v in old.items() if v["team"] in started}, **{k: v for k, v in new.items() if v["team"] not in started}}
    if new or old: os.makedirs(os.path.dirname(path), exist_ok=True); json.dump(out if new else old, open(path, "w"), separators=(",", ":"))
    return out if new else old
