"""Fits and tests the rest-of-season lassos: python pipeline/fit_ros.py <folder with pbp20XX.parquet> <player stats p20XX.csv and games.csv> <rosters r20XX.csv and snaps s20XX.csv>
Needs scikit-learn and pyarrow. The test walks forward: each season from 2019 on is forecast by models that saw only the seasons before it. That covers the expected-points model behind the
inputs and the choice of penalty as well as the lassos themselves. The weights that ship are those of the last step (trained through 2025), so 2026 results are true forecasts."""
import sys, os, json, warnings
import numpy as np, pandas as pd
from sklearn.linear_model import Lasso
import xfp as X, ros as Z, fit_xfp as FX
warnings.filterwarnings("ignore"); GRID = (.01,.02,.04,.08,.15,.25); CUTS = range(3, 17); FIRST, LAST = 2019, 2026

def load(pbp, stats, more):
    B = {y: dict(box=pd.read_csv(f"{stats}/p{y}.csv", low_memory=False), snaps=pd.read_csv(f"{more}/s{y}.csv", low_memory=False), roster=pd.read_csv(f"{more}/r{y}.csv", low_memory=False)) for y in range(2015, LAST+1)}
    for y in range(2016, LAST+1): B[y].update(pbp=FX.load(pbp, stats, y), pos=FX.positions(f"{stats}/p{y}.csv"))
    return B, pd.read_csv(f"{stats}/games.csv", low_memory=False)

def rows(B, G, m, last):
    """Every relevant player after every week from 3 to 16, with what he did in the rest of that fantasy season."""
    O, prev = [], None
    for y in range(2015, last+1):
        T = R = None
        if y > 2015: T, R = X.score(B[y]["pbp"], B[y]["pos"], m)
        D = Z.weekly(B[y]["box"], T, R, m["fum"], B[y]["snaps"], B[y]["roster"], G, y)
        if prev is not None:
            end = Z.END if y >= 2021 else Z.END-1; D["fp"] = Z.points(D)
            for w in CUTS:
                if w >= end: continue
                F = Z.features(D, w, prev, True); L = D[(D.week > w)&(D.week <= end)].groupby("player_id"); O.append(F.join(L[Z.STATS+["fp"]].mean().add_prefix("Y_")).join(L.size().rename("n")).assign(season=y).reset_index())
        prev = Z.last_year(D)
    return pd.concat(O, ignore_index=True)

def fit(d, pos, k, a):
    c = Z.names(pos); A = d[c].to_numpy(float); mu, sd = A.mean(0), A.std(0); sd[sd == 0] = 1; y = d["Y_"+k]; s = y.std()
    m = Lasso(alpha=a, max_iter=30000).fit((A-mu)/sd, y/s, sample_weight=np.sqrt(d.n)); w = m.coef_*s/sd; return [round(float(m.intercept_*s-(w*mu).sum()), 5), {n: round(float(v), 6) for n, v, z in zip(c, w, m.coef_) if abs(z) > 1e-4}]
use = lambda d, m: np.maximum(m[0]+d[list(m[1])].to_numpy(float)@np.array(list(m[1].values())), 0)

def step(tr, pos):
    """Lassos for one position. The penalty is picked inside the training seasons, by leaving out one of them at a time."""
    M, S = {}, sorted(tr.season.unique())
    for k in Z.OF[pos]:
        e = {g: np.mean([np.average((v["Y_"+k]-use(v, fit(tr[tr.season != y], pos, k, g)))**2, weights=v.n) for y in S for v in (tr[tr.season == y],)]) for g in GRID}; M[k] = fit(tr, pos, k, min(e, key=e.get))
    return M

ALL, FOLD = [], {}

def scale(P):
    """How big the gap between forecast and pace usually is: its variance = level x (a / games + b). Used for the Z score."""
    out = {}
    for p, d in P.groupby("pos"): X = np.c_[d.model/d.g, d.model]; b, _ = __import__("scipy.optimize").optimize.nnls(X, (d.model-d.fp)**2); out[p] = [round(float(v), 3) for v in b]
    return out

def walk(B, G):
    P, W = [], {}
    for y in range(FIRST, LAST+1):
        m = FX.train([B[z]["pbp"] for z in range(max(2016, y-5), y)]); R = rows(B, G, m, y)
        ALL.append(R[R.season == y].assign(fold=y)); R = R[R.role&(R.gone <= 3)&R.n.notna()]
        for pos in Z.OF:
            d = R[R.pos == pos]; tr, te = d[d.season < y], d[d.season == y]; M = step(tr, pos); A = lambda q: np.c_[np.ones(len(q)), q[["fp","xfp"]]]; b = np.linalg.lstsq(A(tr)*np.sqrt(tr[["n"]].to_numpy())**.5, tr.Y_fp*np.sqrt(tr.n)**.5, rcond=None)[0]
            P.append(te[["player_id","pos","season","wk","g","n","fp","xfp","Y_fp"]].assign(ols=A(te)@b, model=sum(use(te, M[k])*Z.PPR[k] for k in Z.OF[pos])))
            FOLD.setdefault(y, {})[pos] = M
            if y == LAST: W[pos] = M
        print(y, "trained on", sorted(R.season.unique())[0], "to", y-1, flush=True)
    return pd.concat(P, ignore_index=True), W

def report(P):
    miss = lambda d, c: round(float(np.average((d.Y_fp-d[c]).abs(), weights=d.n)), 2); r = lambda d, c: round(float(np.corrcoef(d.Y_fp, d[c])[0, 1]), 2); C = ("fp","xfp","ols","model")
    line = lambda d: dict(n=len(d), players=int(d.groupby(["player_id","season"]).ngroups), miss=[miss(d, c) for c in C], r=[r(d, c) for c in C]); P = P.assign(up=P.model-P.fp, real=P.Y_fp-P.fp)
    side = lambda d, s: [len(d), round(float(d.up.mean()), 1), round(float(np.average(d.real, weights=d.n)), 1), round(float((np.sign(d.real) == s).mean()), 2)]; out = dict(first=FIRST, last=LAST, all={p: line(P[P.pos == p]) for p in Z.OF}, season={int(y): line(d) for y, d in P.groupby("season")}, when={k: line(P[P.wk.between(*v)]) for k, v in {"3 to 6":(3,6), "7 to 11":(7,11), "12 to 16":(12,16)}.items()}, total=line(P))
    out["wins"] = {p: int(sum(miss(d, "model") < miss(d, "fp") for _, d in P[P.pos == p].groupby("season"))) for p in Z.OF}; out["wins_ols"] = {p: int(sum(miss(d, "model") < miss(d, "ols") for _, d in P[P.pos == p].groupby("season"))) for p in Z.OF}
    out["buy"], out["sell"] = ({p: side(d[d.up >= 2] if s > 0 else d[d.up <= -2], s) for p, d in [*P.groupby("pos"), ("all", P)]} for s in (1, -1))
    q = pd.cut(P.up, [-99,-6,-4,-3,-2,-1,0,1,2,3,4,99]); out["bins"] = [[round(float(d.up.mean()), 2), round(float(np.average(d.real, weights=d.n)), 2), len(d)] for _, d in P.groupby(q, observed=True) if len(d) >= 40]
    # how sure are we? whole player seasons are redrawn, because one player's weeks are nearly the same forecast repeated
    rng = np.random.default_rng(1); out["gain"] = {}
    for p, d in [*P.groupby("pos"), ("all", P)]:
        g = d.assign(a=((d.Y_fp-d.fp).abs()-(d.Y_fp-d.model).abs())*d.n, b=((d.Y_fp-d.ols).abs()-(d.Y_fp-d.model).abs())*d.n).groupby(["player_id","season"])[["a","b","n"]].sum().to_numpy(); s = np.array([g[rng.integers(0, len(g), len(g))].sum(0) for _ in range(1000)]); out["gain"][p] = [[round(float(v), 2) for v in np.quantile(s[:, j]/s[:, 2], (.025, .975))] for j in (0, 1)]
    return out

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); B, G = load(*sys.argv[1:4]); P, W = walk(B, G); P.to_pickle("/tmp/walk.pkl"); pd.to_pickle((pd.concat(ALL), FOLD), "/tmp/walk_all.pkl"); t = report(P)
    json.dump(dict(w=W, z=scale(P), seasons=[2016, LAST-1]), open("data/ros_model.json","w"), separators=(",",":")); json.dump(t, open("site/data/forecast_test.json","w"), separators=(",",":"))
    for k, v in t.items(): print(k, v)
