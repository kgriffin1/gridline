"""Kicker and defense forecasts against Sleeper's own projections, 2021-2026. Runs on GitHub (kdst_study.yml), which can reach Sleeper; Sleeper's numbers stay in the workflow's storage and only totals are printed.
research/kdst_test.csv.gz: each season forecast from earlier ones only. m: ours, m_o: the version before, ecr: FantasyPros' average rank, y: actual points under Sleeper's default rules, then the actual stats."""
import json, os, sys, gzip
import numpy as np, pandas as pd
sys.path.insert(0, "pipeline")
import sources as S
from common import team
raw = sys.argv[1]; os.makedirs(raw, exist_ok=True); f = f"{raw}/p.json.gz"
if not os.path.exists(f):
    P = {}
    for s in range(2021, 2027):
        for w in range(1, 19 if s < 2026 else 17):
            u = f"https://api.sleeper.app/projections/nfl/{s}/{w}?season_type=regular&position[]=K&position[]=DEF"
            for r in json.loads(S.get(u)[0]):
                if r.get("stats"): P.setdefault(f"{s}-{w}", []).append([str(r["player_id"]), (r.get("player") or {}).get("position"), r.get("team"), r["stats"], r.get("updated_at") or r.get("last_modified"), r.get("date"), ""])
    json.dump(P, gzip.open(f, "wt"))
R = []
for k, L in json.load(gzip.open(f, "rt")).items():
    s, w = map(int, k.split("-"))
    for i, p, t, x, u, d, _ in L:
        if not t or x.get("pts_std") is None: continue
        g = lambda c: x.get(c, 0) or 0; row = dict(season=s, week=w, pos="DST" if p == "DEF" else "K", team=team(t), u=u, d=d)
        if p == "DEF": row.update(sl=x["pts_std"], sack_s=g("sack"), tk_s=g("int")+g("fum_rec"), pa_s=x.get("pts_allow"), ya_s=x.get("yds_allow"), notier=x["pts_std"]-sum(v*{"pts_allow_0":10,"pts_allow_1_6":7,"pts_allow_7_13":4,"pts_allow_14_20":1,"pts_allow_28_34":-1,"pts_allow_35p":-4}.get(c, 0) for c, v in x.items()))
        else: row.update(sl=3*(g("fgm_0_19")+g("fgm_20_29")+g("fgm_30_39"))+4*g("fgm_40_49")+5.05*(g("fgm_50p") or g("fgm_50_59")+g("fgm_60p"))+g("xpm")-g("xpmiss")-sum(v for c, v in x.items() if c.startswith("fgmiss_")), std=x["pts_std"], short_s=g("fgm_0_19")+g("fgm_20_29")+g("fgm_30_39"), m49_s=g("fgm_40_49"), fifty_s=g("fgm_50p") or g("fgm_50_59")+g("fgm_60p"), xp_s=g("xpm"))
        R.append(row)
Z = pd.DataFrame(R).sort_values("sl", ascending=False).drop_duplicates(["season","week","pos","team"]); A = pd.read_csv("research/kdst_test.csv.gz"); A = A.merge(Z, on=["season","week","pos","team"]); A["wk"] = A.season*100+A.week
u = pd.to_datetime(pd.to_numeric(A.u, errors="coerce"), unit="ms"); print("projection last updated, days after the game's date:", ((u-pd.to_datetime(A.d)).dt.total_seconds()/86400).groupby(A.season).median().round(1).to_dict())
cor = lambda a, b: np.corrcoef(a, b)[0, 1]; tt = lambda e, k: (lambda g: g.mean()/g.std()*len(g)**.5)(e.groupby(k).mean())
for pos in ("DST","K"):
    a = A[(A.pos == pos)&(A.sl > 1)].copy(); print(f"\n== {pos}: {len(a)} games, {a.wk.nunique()} weeks")
    def show(b, L):
        y = b.y
        for n, x in L.items():
            fix = pd.concat([pd.Series(np.polyval(np.polyfit(x[b.season != s], y[b.season != s], 1), x[b.season == s]), index=b.index[b.season == s]) for s in b.season.unique()])      # after stretching to fit, learned on the other seasons
            rk = b.assign(x=x); wr = rk.groupby("wk").apply(lambda g: g.x.rank().corr(g.y.rank()), include_groups=False).mean(); top = lambda k: rk.sort_values("x", ascending=False).groupby("wk").head(k).y.mean()
            print(f"  {n:22s} corr {cor(x, y):.3f}  rank corr {wr:.3f}  rmse {((x-y)**2).mean()**.5:.3f}  rmse rescaled {((fix-y)**2).mean()**.5:.3f}  mean {x.mean():.2f} (actual {y.mean():.2f})  spread {x.std():.2f}  top5 {top(5):.2f}  top12 {top(12):.2f}")
    L = {"ours, new": a.m, "ours, before": a.m_o, "Sleeper": a.sl}
    if pos == "DST": L["Sleeper, no PA tier"] = a.notier.fillna(0)
    show(a, L); print("  by season, ours/Sleeper:", {int(s): (round(cor(g.m, g.y), 3), round(cor(g.sl, g.y), 3)) for s, g in a.groupby("season")})
    e = (a.sl-a.y)**2-(a.m-a.y)**2; print("  squared error, ours better by %.2f, t %.2f" % (e.mean(), tt(e, a.wk)))
    b = a.dropna(subset=["ecr"]).copy(); b["fp"] = -b.ecr; print(f"  with a FantasyPros rank: {len(b)}"); show(b, {"ours, new": b.m, "Sleeper": b.sl, "FantasyPros rank": b.fp})
    # does either add to ours? weights with week-clustered t values; then blends, weight learned on earlier seasons
    X = np.column_stack([np.ones(len(b)), b.m, b.sl, b.fp]); Q = np.linalg.inv(X.T@X); c = Q@X.T@b.y; r = b.y-X@c; G = pd.DataFrame(X*r.to_numpy()[:, None]).groupby(b.wk.to_numpy()).sum().to_numpy(); se = np.sqrt(np.diag(Q@G.T@G@Q)); print("  together: ours %.2f (t %.1f), Sleeper %.2f (t %.1f), FP per 10 ranks %.2f (t %.1f)" % (c[1], c[1]/se[1], c[2], c[2]/se[2], 10*c[3], 10*c[3]/(10*se[3])))
    for nm, z in (("Sleeper", a.sl),):
        for v in (.1, .2, .3, .5): m = (1-v)*a.m+v*(z-z.mean()+a.m.mean()); print(f"  blend {v:.0%} {nm}: corr {cor(m, a.y):.3f} rmse {((m-a.y)**2).mean()**.5:.3f}")
        out = []
        for s in range(2022, 2027): h = a.season < s; T = a[a.season == s]; k = np.linalg.lstsq(np.column_stack([np.ones(h.sum()), (a.sl-a.m)[h]]), (a.y-a.m)[h], rcond=None)[0]; out.append(pd.DataFrame(dict(e0=(T.m-T.y)**2, e1=(T.m+k[1]*((T.sl-T.m)-(a.sl-a.m)[h].mean())-T.y)**2, wk=T.wk, k=k[1])))
        o = pd.concat(out); print("  blend learned as we go: weight", o.groupby(o.wk//100).k.first().round(2).to_dict(), "squared error saved %.3f, t %.2f" % ((o.e0-o.e1).mean(), tt(o.e0-o.e1, o.wk)))
    print("  Sleeper stat by stat, corr with what happened:", {k: round(cor(a[k+"_s"].fillna(a[k+"_s"].mean()), a[k]), 3) for k in (("sack","tk","pa","ya") if pos == "DST" else ("short","m49","fifty","xp"))})
