"""Fits model["fill"], the linear regressions for stats with no market: python pipeline/fit_fill.py <dir with p2015..p2025.csv and games.csv>
average = a + b x recent usage + c x Vegas implied points + d x Vegas spread, by ordinary least squares on 2016-2025 box scores (nflverse).
2026 was left out to test it: on the players and stats that had no market it did as well as the outside projections used before."""
import sys, json, os, glob
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np, pandas as pd
from common import team
import usage

d = sys.argv[1]; m = json.load(open("data/model.json")); u = m["usage"]
P = pd.concat([pd.read_csv(f"{d}/p{y}.csv", low_memory=False) for y in range(2015, 2026)]); P = P[(P.season_type=="REG")&P.position.isin(["QB","RB","FB","WR","TE"])].copy(); P["position"] = P.position.replace("FB","RB"); P["team"] = P.team.map(team)
P["tds_"] = P.rushing_tds.fillna(0)+P.receiving_tds.fillna(0); low = {"QB":P.attempts>=15, "RB":P.carries.fillna(0).between(3,9), "WR":P.targets.fillna(0).between(2,5), "TE":P.targets.fillna(0).between(2,5)}
C = {**usage.COLS, **usage.MORE}
for p in low:                                             # what a depth player averages: the starting point for anyone with few games
    for s, c in usage.MORE.items(): u["prior"][p][s] = round(float(P[(P.position==p)&low[p]&(P.season>=2018)][c].fillna(0).mean()), 3)
G = pd.read_csv(f"{d}/games.csv", low_memory=False); G = G[(G.game_type=="REG")&G.spread_line.notna()&G.total_line.notna()]
V = pd.concat([pd.DataFrame(dict(season=G.season, week=G.week, team=G[t].map(team), imp=(G.total_line+s*G.spread_line)/2, sp=s*G.spread_line)) for t, s in (("home_team",1),("away_team",-1))])
P = P.merge(V, on=["season","week","team"]).sort_values(["player_id","season","week"]).reset_index(drop=True); X = P[list(C.values())].fillna(0).to_numpy(float); S = P.season.to_numpy(); F = np.full(X.shape, np.nan)
for pid, ix in P.groupby("player_id").indices.items():    # the same recent average as usage.form
    q = np.array([u["prior"][P.position.iat[ix[0]]][s] for s in C])
    for j, i in enumerate(ix):
        h = [k for k in ix[max(0, j-usage.GAMES):j] if S[k] >= S[i]-1]; w = .5**(np.arange(len(h))[::-1]/usage.HALF); F[i] = ((w[:,None]*X[h]).sum(0)+u["prior_games"]*q)/(w.sum()+u["prior_games"]) if h else q
for j, s in enumerate(C): P["f_"+s] = F[:, j]
USE = {"QB":dict(rush_yds=["rush_yds","car"], pass_tds=["pass_tds"], tds=["tds","car"]), "RB":dict(rec=["rec","tgt"], rec_yds=["rec_yds","tgt"], rush_yds=["rush_yds","car"], tds=["tds","car","tgt"]),
       "WR":dict(rush_yds=["rush_yds","car"], rec=["rec","tgt"], rec_yds=["rec_yds","tgt"], tds=["tds","tgt"]), "TE":dict(rec=["rec","tgt"], rec_yds=["rec_yds","tgt"], tds=["tds","tgt"])}      # a tight end's 0.1 rushing yards: his recent average is as good
m["fill"] = {}
for p, st in USE.items():
    D = P[(P.position==p)&(P.season>=2016)]; D = D[D.attempts>=10] if p == "QB" else D; m["fill"][p] = {}
    for s, x in st.items():
        A = np.c_[np.ones(len(D)), D[["f_"+k for k in x]], D.imp, D.sp]; y = D[C[s]].fillna(0); b = np.linalg.lstsq(A, y, rcond=None)[0]
        m["fill"][p][s] = dict(x=x, b=[round(float(v), 4) for v in b]); print(p, s, x, b.round(3), "r2", round(1-((y-A@b)**2).sum()/((y-y.mean())**2).sum(), 3))
json.dump(m, open("data/model.json", "w"))
