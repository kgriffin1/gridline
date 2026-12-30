"""Fits kdst.py: python pipeline/fit_kdst.py <folder of stats_team_week_YYYY.csv, stats_player_week_YYYY.csv and games.csv> <table of three-and-outs, stops and special-teams fumbles> [test|past]
Needs scikit-learn. Writes data/kdst_model.json, data/kdst_qbs.json and site/data/kd.json, trained through last season. With "test", every season from 2021 on is forecast from earlier ones only; with "past", the same from 2020 on, saved to data/past/kd.json.gz for the lineup test."""
import gzip, json, os, sys, glob
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path.insert(0, "pipeline")
import numpy as np, pandas as pd
from kdst import *
from sklearn.linear_model import lasso_path
DECAY, RIDGE, SIZE, GRID = .7, 200., 1200, np.geomspace(.3, .0005, 40)  # a season ago counts 70%

def lasso(Z, r, w, season):
    """Coefficients for standardised inputs and target. The penalty is the one that forecasts left-out seasons best"""
    path = lambda Z, r, w: lasso_path(Z*np.sqrt(w/w.mean())[:, None], r*np.sqrt(w/w.mean()), alphas=GRID, max_iter=5000, tol=1e-4)[1]; err = []
    for q in np.unique(season):
        h = season == q
        if h.sum() >= 100: err.append((((Z[h]@path(Z[~h], r[~h], w[~h])-r[h][:, None])**2)*w[h][:, None]).sum(0)/w[h].sum())
    return path(Z, r, w)[:, np.mean(err, 0).argmin()]

def with_passers(D, G, B):
    """The record, before each past game, of the quarterback the defense faced"""
    before = passers(B)[1]; qb = {}
    for x in G[G.game_type == "REG"].itertuples(): qb[x.season, x.week, team(x.home_team)], qb[x.season, x.week, team(x.away_team)] = x.away_qb_id, x.home_qb_id      # by defense: the other team's man
    return D.assign(**pd.DataFrame([before.get((s, w, qb.get((s, w, t)))) or passer() for s, w, t in zip(D.season, D.week, D.team)], index=D.index).to_dict("series"))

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
        for y in AIM[pos]: v = t[y].to_numpy(float); a, sy = (v*w).mean(), v.std(); B.append([round(float(x), 5) for x in (a, *(lasso(Z, (v-a)/sy, w, t.season.to_numpy())*sy if pos == "DST" else np.linalg.solve(Z.T@(Z*w[:, None])+RIDGE*np.eye(len(mu)), Z.T@((v-a)*w))))])
        m[pos] = dict(mean=[round(float(x), 4) for x in mu], sd=[round(float(x), 4) for x in sd], b=B, avg={c: round(float(D[(D.season <= last)&(D.season > last-3)][c].mean()), 4) for c in FORM[pos]})
        L = t.sample(SIZE, random_state=7, weights=.85**(last-t.season))[C].copy()
        if pos == "DST": k = D[D.season <= last].groupby("season").kyd.mean(); L["kyd"] = (L.kyd*k[last]/t.loc[L.index].season.map(k)).round()      # kickoff rules changed: return yards doubled
        lib[pos] = [[int(v) for v in r] for r in L.to_numpy(float)]
    return m, lib

if __name__ == "__main__":
    src = sys.argv[1]; T = pd.concat([pd.read_csv(f, low_memory=False) for f in sorted(glob.glob(f"{src}/stats_team_week_*.csv"))]); G = pd.read_csv(f"{src}/games.csv", low_memory=False); D = table(T, G); B = pd.concat([pd.read_csv(f, low_memory=False) for f in sorted(glob.glob(f"{src}/stats_player_week_*.csv"))]); X = pd.read_pickle(sys.argv[2])[["season","week","team","tao","stop","sfr","sff"]]
    D = D.drop(columns=["tao","stop","sfr","sff"]).merge(X, how="left", on=["season","week","team"]).fillna({"tao":2.3,"stop":.6,"sfr":0,"sff":0}); D = with_passers(D, G, B); lv = np.r_[.001, np.arange(1, 100)/100, .999]
    if sys.argv[3:] in (["test"], ["past"]):
        R, L, past = [], {}, sys.argv[3] == "past"
        for s in range(2020, 2026) if past else range(2021, 2027):
            m, lib = train(D, s-1); M = Model(m, lib); L[s] = dict(lib=lib, th={"K":{}, "DST":{}})
            for pos in ("K","DST"):
                for w in sorted(D[D.season == s].week.unique()):
                    P = [dict(pos=pos, team=t) for t in D[(D.season == s)&(D.week == w)].team]; rec = D[(D.season == s)&(D.week == w)].set_index("team")[["qsk","qint","qexp"]].to_dict("index"); apply(P, D, G, s, w, M, lv, {o: rec[t] for t, o in D[(D.season == s)&(D.week == w)][["team","opponent_team"]].itertuples(index=False)}); a = D[(D.season == s)&(D.week == w)].set_index("team")
                    for p in P: L[s]["th"][pos].setdefault(int(w), {})[p["team"]] = p["th"]
                    for p in P: R.append(dict(season=s, week=w, pos=pos, team=p["team"], m=p["m"]["all"], th=p["th"], q=p["q"]["all"]))
            print(s, flush=True)
        if past: json.dump(L, gzip.open("data/past/kd.json.gz", "wt"), separators=(",",":")); sys.exit()
        pd.DataFrame(R).to_pickle(f"{src}/test.pkl"); D.to_pickle(f"{src}/table.pkl")
    else:
        last = int(G[(G.game_type == "REG")&G.home_score.notna()].season.max())-1; m, lib = train(D, last); json.dump(dict(through=last, **m), open("data/kdst_model.json","w"), indent=1); json.dump(lib, open("site/data/kd.json","w"), separators=(",",":")); json.dump(dict(through=last, qb={i: [round(x, 3) for x in v] for i, v in passers(B[B.season <= last])[0].items() if v[0] >= 1}), open("data/kdst_qbs.json","w"), separators=(",",":")); print("through", last, os.path.getsize("site/data/kd.json"))
