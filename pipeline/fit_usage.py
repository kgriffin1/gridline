"""Fits model["usage"]: python pipeline/fit_usage.py <dir with p2018..p2026.csv>
Priors, fumble rates, spread of catches and yards: 2018-2025 box scores. Catch scaling: this season's backs with a rushing line."""
import sys, json, glob, os
sys.path.insert(0, os.path.dirname(__file__))
from common import *
from scipy.optimize import minimize
from scipy.special import gammaln
import usage

d = sys.argv[1]; m = json.load(open("data/model.json")); P = pd.concat([pd.read_csv(f, low_memory=False) for f in sorted(glob.glob(f"{d}/p20*.csv")) if f[-8:-4] >= "2018"]); P["position"] = P.position.replace("FB","RB"); R = P[P.season_type=="REG"]; H = R[R.season<=2025]
n = lambda c: H[c].fillna(0); H = H.assign(fum=n("rushing_fumbles_lost")+n("receiving_fumbles_lost")+n("sack_fumbles_lost"), touch=n("carries")+n("receptions"))
low = {"QB":H.attempts>=15, "RB":H.carries.fillna(0).between(3,9), "WR":H.targets.fillna(0).between(2,5), "TE":H.targets.fillna(0).between(2,5)}; pr = {}
for p in low: q = H[(H.position==p)&low[p]]; pr[p] = {s: round(float(q[c].fillna(0).mean()),3) for s, c in usage.COLS.items()}; q = H[H.position==p]; pr[p]["ypc"] = round(float(q.receiving_yards.sum()/max(q.receptions.sum(),1)),2)
u = m["usage"] = dict(prior=pr, prior_games=1.5, ypc_catches=20, catch=[15,.5,1.0])
f = {p: H[H.position==p] for p in ("RB","WR","TE")}; u["fum_per_touch"] = {p: round(float(q.fum.sum()/q.touch.sum()),5) for p, q in f.items()}; q = f["RB"]; u["yds_per_carry"] = round(float(q.rushing_yards.sum()/q.carries.sum()),2)
q = q[q.receptions>0]; yc = q.receiving_yards.sum()/q.receptions.sum(); u["catch_shape"] = round(float(yc**2/((q.receiving_yards-yc*q.receptions)**2/q.receptions).mean()),3)
w = H[H.position.isin(["WR"])]; u["wr_rush_if_any"] = round(float(w[w.rushing_yards.fillna(0)>0].rushing_yards.mean()),2)

# quarterbacks: interceptions and lost fumbles by how good the rest of the day was
from fit_models import trailing_pct
q = H[(H.position=="QB")&(H.attempts>=15)].sort_values(["player_id","season","week"]).copy(); q["x"] = score(q,0,4)+q.passing_interceptions.fillna(0)+2*q.fum; q["pct"] = q.groupby("player_id").x.transform(trailing_pct); t = q.dropna(subset=["pct"]); Q = [t[(t.pct>=a/5)&(t.pct<(a+1)/5+1e-9)] for a in range(5)]
m["qb"]["int_by_quintile"] = [g.passing_interceptions.clip(upper=5).value_counts(normalize=True).reindex(range(6),fill_value=0).round(4).tolist() for g in Q]
m["qb"]["fum_by_quintile"] = [g.fum.clip(upper=3).value_counts(normalize=True).reindex(range(4),fill_value=0).round(4).tolist() for g in Q]

# catch scaling on this season's backs who had a rushing line
S26 = R[(R.season==2026)&(R.position=="RB")]; ix = {(key(r.player_display_name), r.week, r.team): r for r in S26.itertuples()}; T = []
for path in sorted(glob.glob("data/projections/2026-*.json")):
    w = json.load(open(path)); F = usage.form(P, 2026, w["week"], m)
    for p in w["players"]:
        a, x = ix.get((key(p["name"]), w["week"], p["team"])), F.get((key(p["name"]), "RB"))
        if p["pos"]=="RB" and p["src"]=="props" and "Kalshi" in p["book"] and p.get("final") and a is not None and x and p["stats"].get("rush_yds"): T.append((w["week"], "rec" in p["stats"] and "rec" not in p.get("est",[]), x["rec"], x["rush_yds"], p["stats"]["rush_yds"], a.receptions, a.receiving_yards, x["ypc"], p["stats"].get("rec")))
T = pd.DataFrame(T, columns="w mkt rec rush line y yds ypc mrec".split()); print("backs", len(T), "without a receiving line", (~T.mkt).sum())
hat = lambda t, d: np.exp(t[1])*d.rec*((d.line+np.exp(t[2]))/(d.rush+np.exp(t[2])))**t[0]
fit_ = lambda d: minimize(lambda t: (hat(t,d)-d.y*np.log(hat(t,d))).mean()+.002*(t[2]-np.log(15))**2, [.5,0,np.log(15)], method="Nelder-Mead").x
t = fit_(T); u["catch"] = [round(float(np.exp(t[2])),2), round(float(t[0]),3), round(float(np.exp(t[1])),3)]
T["h"] = 0.0
for w in T.w.unique(): T.loc[T.w==w,"h"] = hat(fit_(T[T.w!=w]), T[T.w==w])      # each week predicted without using it
mu = T.h; r = minimize(lambda v: -(gammaln(T.y+np.exp(v[0]))-gammaln(np.exp(v[0]))+np.exp(v[0])*np.log(np.exp(v[0])/(np.exp(v[0])+mu))+T.y*np.log(mu/(np.exp(v[0])+mu))).mean(), [1.], method="Nelder-Mead").x; u["catch_r"] = round(float(np.exp(r[0])),2)
for nm, g in (("no line", T[~T.mkt]), ("has line", T[T.mkt])): print(nm, len(g), "actual", g.y.mean().round(2), "new", g.h.mean().round(2), "recent only", g.rec.mean().round(2), "| miss new", (g.y-g.h).abs().mean().round(3), "recent", (g.y-g.rec).abs().mean().round(3), "zero", g.y.mean().round(3), "market", None if g.mrec.isna().all() else (g.y-g.mrec).abs().mean().round(3), "| yds actual", g.yds.mean().round(1), "new", (g.h*g.ypc).mean().round(1))
json.dump(m, open("data/model.json","w")); print(json.dumps(u, indent=0)); print(m["qb"]["int_by_quintile"][0], m["qb"]["fum_by_quintile"][0])
