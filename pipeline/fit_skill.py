"""Fits skill.py's lassos on past seasons and writes data/skill_model.json. Run by hand once a year: python pipeline/fit_skill.py [last season to use] [folder that keeps the downloads] [where to write]
Each season counts 0.8 times as much as the next one. The penalty is chosen by holding out one season at a time."""
import json, os, sys, warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import skill as K, sources as S

FIRST = 2016
Y = dict(pass_yds="y_py", pass_tds="y_pt", ints="y_it", rush_yds="y_uy", rec="y_rec", rec_yds="y_ry", tds="y_tds", fum="y_fum")

def load(last, folder):
    """Every table from two seasons before the first one fitted"""
    os.makedirs(folder, exist_ok=True)
    def rd(tag, name, **k):
        f = f"{folder}/{name}.csv"
        if not os.path.exists(f): open(f, "wb").write(S.get(f"{S.NFLVERSE}/{tag}/{name}.csv")[0])
        return pd.read_csv(f, low_memory=False, **k)
    N = range(FIRST-2, last+1); many = lambda tag, name, **k: pd.concat([rd(tag, f"{name}_{y}", **k) for y in N]); G, people = rd("schedules", "games"), rd("players", "players")
    R = pd.concat([rd("weekly_rosters", f"roster_weekly_{y}", usecols=["season","week","game_type","status","gsis_id"]) for y in range(FIRST-1, last+1)])
    B = K.boxes(many("stats_player", "stats_player_week"), many("snap_counts", "snap_counts"), people); D = pd.concat([K.charts(rd("depth_charts", f"depth_charts_{y}"), G, K.away(R)) for y in N])
    return B, D, K.hurt(many("injuries", "injuries"), K.away(R, ("INA",))), G, people

def newcomers(B, last):
    """What a player averages in his first three games, by position: the starting point for anyone with little history"""
    c = B.groupby("id").cumcount(); b = B[(c < 3)&(B.season > FIRST-2)&(B.season <= min(last, FIRST+4))]; return {p: {k: round(float(b[b.pos == p][k].mean()), 4) for k in K.COL} for p in K.POS}

T_ = None
def one(t):
    B, D, I, G, people, prior = T_; b = B[(B.t == t)&(B.snap.fillna(.01) > 0)]; x = K.look(B, D, I, G, people, t, b[["id","tm","pos"]], prior)
    return x.merge(b.set_index("id")[["name","rec","ry","uy","tds","fum","py","pt","it","att","fp"]].add_prefix("y_"), left_on="id", right_index=True)

def table(D):
    global T_; T_ = D
    with ProcessPoolExecutor() as ex: X = pd.concat(ex.map(one, sorted(t for t in D[0].t.unique() if t >= FIRST*100)), ignore_index=True)
    X["season"], X["qb1"] = X.t//100, X.qb1.fillna(""); pre = (X.fp_3*.6+X.fp_8*.4).where(X.new == 0, 0)+(X.dc == 1)*2-(X.dc >= 3)*1.5; X["prk"] = pre.groupby([X.t, X.pos]).rank(ascending=False, method="first"); return X

def rowsfor(X, p, last):
    """Who is worth learning from: players who could have been listed; for quarterbacks, the starters"""
    q = X[(X.pos == p)&(X.season <= last)&(X.prk <= 1.4*dict(QB=32, RB=70, WR=95, TE=45)[p])]; return q[(q.id == q.qb1)|(q.y_att >= 15)] if p == "QB" else q

def lasso(q, cols, y, decay=.8, grid=np.geomspace(.3, .0003, 30)):
    from sklearn.linear_model import lasso_path
    path = lambda Z, r, w: lasso_path(Z*np.sqrt(w/w.mean())[:, None], r*np.sqrt(w/w.mean()), alphas=grid, max_iter=4000, tol=1e-3)[1]
    A, v, s = q[cols].to_numpy(float), q[y].to_numpy(float), q.season.to_numpy(); w = decay**(s.max()-s.astype(float)); w /= w.mean(); mu, sd = np.average(A, axis=0, weights=w), A.std(0)+1e-9
    Z = np.clip((A-mu)/sd, -6, 6); m, sy = np.average(v, weights=w), v.std()+1e-9; r = (v-m)/sy; e = [(((Z[h]@path(Z[~h], r[~h], w[~h])-r[h][:, None])**2)*w[h][:, None]).sum(0)/w[h].sum() for h in (s == k for k in np.unique(s)[-6:])]
    b = path(Z, r, w)[:, np.mean(e, 0).argmin()]; k = np.abs(b) > 1e-6; f = lambda x: [float(f"{z:.6g}") for z in x]
    return dict(m=float(m), sy=float(sy), cols=[c for c, o in zip(cols, k) if o], mu=f(mu[k]), sd=f(sd[k]), b=f(b[k]))

def fit(X, last): return {p: {st: lasso(rowsfor(X, p, last), K.names(p), Y[st]) for st in K.STATS[p]} for p in K.POS}

if __name__ == "__main__":
    last = int(sys.argv[1]) if len(sys.argv) > 1 else 2026; folder = sys.argv[2] if len(sys.argv) > 2 else "/tmp/skill"; D = load(last, folder); prior = newcomers(D[0], last); X = table((*D, prior)); X.to_pickle(f"{folder}/X.pkl")
    M = dict(last=last, prior=prior, fit=fit(X, last)); json.dump(M, open(sys.argv[3] if len(sys.argv) > 3 else "data/skill_model.json", "w"), separators=(",",":"))
    for p in K.POS: print(p, {st: (len(m["cols"]), m["cols"][:0] or sorted(zip(m["b"], m["cols"]), key=lambda z: -abs(z[0]))[:4]) for st, m in M["fit"][p].items()})
