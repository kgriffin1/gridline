"""Fits everything the app needs from free nflverse box scores (2015 on).
   cross  : 18x18 position correlation (own team + opponent), trailing-16-game percentile space
   within : latent Gaussian correlation between a player's own stats
   qb     : turnover points and passing TDs conditional on the QB's score
Usage: python fit_models.py <dir with stats_player_week_YYYY.csv, stats_team_week_YYYY.csv, games.csv>"""
import sys, json, glob
from common import *
from scipy.stats import norm, rankdata

SLOTS = ["QB1","RB1","RB2","WR1","WR2","WR3","TE1","K1","DST1"]

def trailing_pct(s, n=16, mn=8):
    v = s.values; o = np.full(len(v), np.nan)
    for i in range(mn, len(v)):
        w = v[max(0, i-n):i]; o[i] = ((w < v[i]).sum() + .5*(w == v[i]).sum() + .5)/(len(w)+1)
    return pd.Series(o, s.index)

def cross(A):
    A = A.sort_values(["player_id","season","week"]).reset_index(drop=True)
    op = np.select([A.position=="QB", A.position=="RB", A.position=="K", A.position=="DST"],
                   [A.attempts, A.carries.fillna(0)+A.targets.fillna(0), A.fg_att, 1], A.targets)
    A["op"] = pd.Series(op, A.index).astype(float).fillna(0); r = A.groupby("player_id")
    A["use"] = r.op.transform(lambda s: s.shift().rolling(4, min_periods=1).mean())
    A["u"] = r.half.transform(trailing_pct)
    A["slot"] = A.position + A.groupby(["season","week","team","position"]).use.rank(ascending=False, method="first").fillna(9).astype(int).astype(str)
    w = A[A.slot.isin(SLOTS)].pivot_table(index=["season","week","team","opponent_team"], columns="slot", values="u").reindex(columns=SLOTS)
    z = pd.DataFrame(norm.ppf(w), w.index, w.columns).reset_index()
    m = z.merge(z, left_on=["season","week","team"], right_on=["season","week","opponent_team"], suffixes=("","_o"))
    C = m[SLOTS + [s+"_o" for s in SLOTS]].corr().values
    a = (C[:9,:9]+C[9:,9:])/2; b = (C[:9,9:]+C[9:,:9])/2; b = (b+b.T)/2
    M = np.block([[a,b],[b,a]]); v, Q = np.linalg.eigh(M); M = Q@np.diag(v.clip(1e-3))@Q.T; d = np.sqrt(np.diag(M))
    return (M/np.outer(d,d)).round(4), len(m)//2

STATS = {"QB":["pass_yds","pass_tds","rush_yds","tds"], "RB":["rush_yds","rec","rec_yds","tds"], "WR":["rec","rec_yds","rush_yds","tds"], "TE":["rec","rec_yds","tds"]}
COL = {"pass_yds":"passing_yards","pass_tds":"passing_tds","rush_yds":"rushing_yards","rec":"receptions","rec_yds":"receiving_yards"}

def within(P, rng=np.random.default_rng(1)):
    P = P.copy(); P["tds"] = P.rushing_tds.fillna(0)+P.receiving_tds.fillna(0); out = {}
    vol = {"QB":("attempts",15),"RB":("carries",6),"WR":("targets",3),"TE":("targets",3)}
    for pos, st in STATS.items():
        q = P[(P.position==pos)&(P[vol[pos][0]]>=vol[pos][1])]; gs = [g for _, g in q.groupby("player_id") if len(g)>=24]
        M = np.eye(len(st))
        for i in range(len(st)):
            for j in range(i):
                a, b = COL.get(st[i],st[i]), COL.get(st[j],st[j])
                pr = [(np.sort(g[a].fillna(0).values), np.sort(g[b].fillna(0).values), g[a].fillna(0).corr(g[b].fillna(0), method="spearman")) for g in gs]
                pr = [x for x in pr if np.isfinite(x[2])]
                if len(pr) < 15: continue
                target = np.mean([x[2] for x in pr]); sub = pr[:60]; e1, e2 = rng.standard_normal((2, 2000))
                # find the latent correlation that reproduces the observed rank correlation given lumpy margins
                lo, hi = -.98, .98
                for _ in range(12):
                    r = (lo+hi)/2; u1 = norm.cdf(e1); u2 = norm.cdf(r*e1+np.sqrt(1-r*r)*e2); s = []
                    for x, y, _c in sub:
                        p_, q_ = rankdata(x[(u1*len(x)).astype(int)]), rankdata(y[(u2*len(y)).astype(int)])
                        if p_.std() and q_.std(): s.append(np.corrcoef(p_, q_)[0,1])
                    lo, hi = (r, hi) if np.mean(s) < target else (lo, r)
                M[i,j] = M[j,i] = r
        v, Q = np.linalg.eigh(M); M = Q@np.diag(v.clip(1e-3))@Q.T; d = np.sqrt(np.diag(M))
        out[pos] = dict(stats=st, R=(M/np.outer(d,d)).round(3).tolist(), players=len(gs))
    return out

def qb_tables(P):
    q = P[(P.position=="QB")&(P.attempts>=15)].copy()
    f = q.rushing_fumbles_lost.fillna(0)+q.receiving_fumbles_lost.fillna(0)+q.sack_fumbles_lost.fillna(0)
    q["to"] = (q.passing_interceptions.fillna(0)+2*f).clip(upper=8); q["x"] = score(q,0,4)+q.to
    q["pct"] = q.groupby("player_id").x.transform(trailing_pct); t = q.dropna(subset=["pct"])
    TO = [t[(t.pct>=a/5)&(t.pct<(a+1)/5+1e-9)].to.value_counts(normalize=True).reindex(range(9),fill_value=0).round(4).tolist() for a in range(5)]
    ed = [-99,6,9,12,15,18,21,24,28,33,99]
    TD = [q[(q.x>=a)&(q.x<b)].passing_tds.clip(upper=6).value_counts(normalize=True).reindex(range(7),fill_value=0).round(4).tolist() for a,b in zip(ed,ed[1:])]
    return dict(turnover_by_quintile=TO, td_edges=ed[1:-1], td_by_score=TD)

if __name__ == "__main__":
    d, out = sys.argv[1], sys.argv[2]; G = pd.read_csv(f"{d}/games.csv", low_memory=False)
    pf, tf = sorted(glob.glob(f"{d}/p20*.csv")), sorted(glob.glob(f"{d}/t20*.csv"))
    A = actuals(pf, tf, G); P = pd.concat([pd.read_csv(f, low_memory=False) for f in pf if f[-8:-4] >= "2018"]); P = P[P.season_type=="REG"]
    R, n = cross(A); m = json.load(open(out)) if glob.glob(out) else {}
    m.update(slots=SLOTS, cross=R.tolist(), cross_games=n, within=within(P), qb=qb_tables(P)); json.dump(m, open(out,"w"))
    print(n, "games"); print(pd.DataFrame(R[:9], SLOTS, SLOTS+[s+"_o" for s in SLOTS]).round(2).to_string())
    for k,v in m["within"].items(): print(k, v["players"], v["stats"], v["R"])
    print(m["qb"]["turnover_by_quintile"][0], m["qb"]["turnover_by_quintile"][4])
