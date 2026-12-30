"""Fits kdst.py: python pipeline/fit_kdst.py <folder of stats_team_week_YYYY.csv and games.csv> <table of three-and-outs, stops and special-teams fumbles> [test]
Writes data/kdst_model.json and site/data/kd.json, trained through last season. With "test", every season from 2021 on is forecast from earlier ones only."""
import json, os, sys, glob
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path.insert(0, "pipeline")
import numpy as np, pandas as pd
from kdst import *
DECAY, RIDGE, SIZE = .7, 200., 1200                       # a season ago counts 70%

def with_form(pos, D):
    """Inputs for every past game, using only earlier ones (same formulas as form(), vectorised)"""
    D = D.sort_values(["season","week"]).copy(); F = FORM[pos]; avg = D.groupby("season")[F].mean()
    prior = pd.DataFrame({s: avg.loc[[y for y in avg.index if s-3 <= y < s] or [s]].mean() for s in avg.index}).T
    for col, pre in (("team","d_"),("opponent_team","o_")):
        g = D.groupby(col); n = np.minimum(g.cumcount(), FULL); f = n/(n+PULL)
        for c in F: a = D.season.map(prior[c]); D[pre+c] = f*g[c].transform(lambda s: s.shift().ewm(halflife=HALF, min_periods=1).mean()).fillna(a)+(1-f)*a
    return D

def train(D, last):
    """Everything through season `last`"""
    m, lib = {}, {}
    for pos, C in (("K", KC), ("DST", DC)):
        t = with_form(pos, D[D.season <= last]); t = t[t.season >= 2016].dropna(subset=KX[pos]); w = (DECAY**(last-t.season)).to_numpy(); w = w/w.mean(); X = t[KX[pos]].to_numpy(float); mu, sd = (X*w[:, None]).mean(0), X.std(0); Z = (X-mu)/sd; B = []
        for y in AIM[pos]: v = t[y].to_numpy(float); a = (v*w).mean(); B.append([round(float(x), 5) for x in (a, *np.linalg.solve(Z.T@(Z*w[:, None])+RIDGE*np.eye(len(mu)), Z.T@((v-a)*w)))])
        m[pos] = dict(mean=[round(float(x), 4) for x in mu], sd=[round(float(x), 4) for x in sd], b=B, avg={c: round(float(D[(D.season <= last)&(D.season > last-3)][c].mean()), 4) for c in FORM[pos]})
        L = t.sample(SIZE, random_state=7, weights=.85**(last-t.season))[C].copy()
        if pos == "DST": k = D[D.season <= last].groupby("season").kyd.mean(); L["kyd"] = (L.kyd*k[last]/t.loc[L.index].season.map(k)).round()      # kickoff rules changed: return yards doubled
        lib[pos] = [[int(v) for v in r] for r in L.to_numpy(float)]
    return m, lib

if __name__ == "__main__":
    src = sys.argv[1]; T = pd.concat([pd.read_csv(f, low_memory=False) for f in sorted(glob.glob(f"{src}/stats_team_week_*.csv"))]); G = pd.read_csv(f"{src}/games.csv", low_memory=False); D = table(T, G); X = pd.read_pickle(sys.argv[2])[["season","week","team","tao","stop","sfr","sff"]]
    D = D.drop(columns=["tao","stop","sfr","sff"]).merge(X, how="left", on=["season","week","team"]).fillna({"tao":2.3,"stop":.6,"sfr":0,"sff":0}); lv = np.r_[.001, np.arange(1, 100)/100, .999]
    if sys.argv[3:] == ["test"]:
        R = []
        for s in range(2021, 2027):
            M = Model(*train(D, s-1))
            for pos in ("K","DST"):
                for w in sorted(D[D.season == s].week.unique()):
                    P = [dict(pos=pos, team=t) for t in D[(D.season == s)&(D.week == w)].team]; apply(P, D, G, s, w, M, lv); a = D[(D.season == s)&(D.week == w)].set_index("team")
                    for p in P: R.append(dict(season=s, week=w, pos=pos, team=p["team"], m=p["m"]["all"], th=p["th"], q=p["q"]["all"]))
            print(s, flush=True)
        pd.DataFrame(R).to_pickle(f"{src}/test.pkl"); D.to_pickle(f"{src}/table.pkl")
    else:
        last = int(G[(G.game_type == "REG")&G.home_score.notna()].season.max())-1; m, lib = train(D, last); json.dump(dict(through=last, **m), open("data/kdst_model.json","w"), indent=1); json.dump(lib, open("site/data/kd.json","w"), separators=(",",":")); print("through", last, os.path.getsize("site/data/kd.json"))
