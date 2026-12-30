"""Fits the rankings curves of gamma_fallback.py: python pipeline/fit_curve.py <expert ranks pickle> <ranks joined to box scores pickle> <games.csv> <folder of snap_counts_YYYY.csv>   (the pickles come from fit_gamma.py)
Trained through 2025; 2026 stays held out. A season ago counts 80%. Backs, receivers and tight ends who took a snap but recorded no stat count as zeros; leaving them out made low ranks look 5-10% too good.
Quarterbacks without a stat are left out: they are backups with a snap or two, and they made the starters' ranges worse. Tests: research/fallback.md"""
import json, os, sys
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, pandas as pd
import gamma_fallback as GF
from common import key, team
DECAY, LAST = .8, 2025
E, M, G = pd.read_pickle(sys.argv[1]), pd.read_pickle(sys.argv[2]), pd.read_csv(sys.argv[3], low_memory=False)
K, F = ["season","week","key","pos"], ["std","half","ppr","half6"]
def rows():
    e = E[E.pos.isin(["QB","RB","WR","TE"])&(E.ecr <= E.pos.map(GF.CUT))].dropna(subset=["ecr","sd"]).astype({"season": int, "week": int}); e = e[e.season <= LAST].assign(tm=lambda d: d.team.map(lambda t: team(t) if isinstance(t, str) else t))
    a = M[K+F].astype({"season": int, "week": int}).drop_duplicates(K); s = pd.concat([pd.read_csv(f"{sys.argv[4]}/snap_counts_{y}.csv") for y in range(2020, LAST+1)]); s = s[(s.game_type=="REG")&(s.offense_snaps > 0)]
    s = s.assign(key=s.player.map(key), tm=s.team.map(team), snap=1)[["season","week","key","tm","snap"]].drop_duplicates()
    g = G[G.game_type=="REG"]; v = pd.concat([pd.DataFrame(dict(season=g.season, week=g.week, tm=g[t].map(team), imp=(g.total_line+x*g.spread_line)/2, oimp=(g.total_line-x*g.spread_line)/2)) for t, x in (("home_team",1),("away_team",-1))])
    d = e.merge(a, how="left", on=K).merge(s, how="left", on=["season","week","key","tm"]).merge(v, how="left", on=["season","week","tm"]).dropna(subset=["imp"]); d["none"] = d.half.isna()
    d = d[~d.none | (d.snap.notna()&(d.pos != "QB"))]; d[F] = d[F].fillna(0); return d
D = rows(); model = json.load(open("data/model.json"))
for pos in ("QB","RB","WR","TE"):
    d = D[D.pos==pos]; w = DECAY**(LAST-d.season.to_numpy(float))
    for f in (["half","half6"] if pos=="QB" else ["std","half","ppr"]):
        x = (d.ecr.values, d.sd.values, d[f].values); p = GF.fit(pos, *x, w); p["line"] = GF.fit_line(p, *x, d.imp.values, d.oimp.values, w); model["gamma"][f"{pos}_{f}"] = p
    print(pos, len(d), "games,", int(d.none.sum()), "without a stat")
json.dump(model, open("data/model.json","w"))
