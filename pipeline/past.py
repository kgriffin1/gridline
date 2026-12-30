"""Rebuilds earlier seasons for the lineup test, in the same form as site/data/weeks.json: python pipeline/past.py <expert ranks pickle> <box scores pickle> <games.csv> -> data/past/<season>.json.gz
No betting lines were saved back then, so these are the rankings-only forecasts (gamma_fallback.py): archived FantasyPros ranks from before each kickoff plus the Vegas matchup.
Every season's curves are fitted without that season."""
import gzip, json, os, sys
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, pandas as pd
import gamma_fallback as gf, sources as S
from common import key, team
from export import spread
from project import Roster, from_ecr, schedule

E, A, G = pd.read_pickle(sys.argv[1]), pd.read_pickle(sys.argv[2]), pd.read_csv(sys.argv[3], low_memory=False)
E = E[E.pos.isin(list(gf.CUT))&(E.ecr <= E.pos.map(gf.CUT))].dropna(subset=["ecr","sd"]).copy(); E["season"] = E.season.astype(int); E["week"] = E.week.astype(int)
V = pd.concat([pd.DataFrame(dict(season=G.season, week=G.week, team=G[t].map(team), imp=(G.total_line+s*G.spread_line)/2, oimp=(G.total_line-s*G.spread_line)/2)) for t, s in (("home_team",1),("away_team",-1))])
M = E.merge(A.drop(columns=["team"]), left_on=["season","week","key","pos"], right_on=["season","week","key","position"]).merge(V, on=["season","week","team"]).dropna(subset=["imp"])

def fitted(out):
    """The rankings model's curves, fitted on every season but one"""
    g = {}
    for pos in gf.CUT:
        m = M[(M.pos==pos)&(M.season!=out)]
        for f in (["half","half6"] if pos=="QB" else ["half"] if pos in ("K","DST") else ["std","half","ppr"]):
            x = (m.ecr.values, m.sd.values, m[f].values); p = gf.fit(pos, *x); p["line"] = gf.fit_line(p, *x, m.imp.values, m.oimp.values); g[f"{pos}_{f}"] = p
    return dict(gamma=g)

os.makedirs("data/past", exist_ok=True)
for s in range(2020, 2026):
    model = fitted(s); W = S.csv(f"{S.NFLVERSE}/weekly_rosters/roster_weekly_{s}.csv"); W["team"] = W.team.map(team); N = S.csv(f"{S.NFLVERSE}/snap_counts/snap_counts_{s}.csv"); pl, wk, ko, miss = {}, {}, {}, 0
    for w in sorted(E[E.season==s].week.unique()):
        sched = schedule(G, s, w); L = from_ecr(E[(E.season==s)&(E.week==w)], Roster(W[W.week==w]), sched, model, ""); a = A[(A.season==s)&(A.week==w)]; box = {(r.key, r.position) for r in a.itertuples()}; on = {key(n) for n in N[(N.week==w)&(N.offense_snaps>0)].player}
        main = lambda p: p["m"].get("half", p["m"].get("p4", p["m"].get("all", 0))); T = wk[str(w)] = {}; ko[str(w)] = {t: x["ko"] for t, x in sched.items()}; n = {}
        for p in sorted(L, key=main, reverse=True):
            g = (p["team"], p["pos"]); n[g] = n.get(g, 0)+1; miss += p["id"].startswith("n:") and main(p) > 5
            if p["id"] in T: continue
            k = key(p["name"]); pl[p["id"]] = [p["name"], p["pos"]]; T[p["id"]] = [p["team"], p["opp"], n[g], int(p["pos"]=="DST" or k in on or (k, p["pos"]) in box), [float(v) for v in p["m"].values()], [round(spread(q), 2) for q in p["q"].values()], None, None, None]
    json.dump(dict(season=s, pl=pl, wk=wk, ko=ko, vw={}), gzip.open(f"data/past/{s}.json.gz", "wt"), separators=(",",":")); print(s, len(wk), "weeks", sum(map(len, wk.values())), "forecasts; no Sleeper id, over 5 points:", miss, "played", round(np.mean([x[3] for t in wk.values() for x in t.values()]), 3))
