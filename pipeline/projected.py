"""Quarterbacks, backs, receivers and tight ends without betting lines, and everyone before their lines are posted: skill.py's averages, turned into a full range of outcomes.
skill.py gives an average for each stat. Each stat gets the spread that real games had around those averages (fitted on forecasts of 2022-2024 made from earlier seasons only), and the stats are then
simulated together as they are for players with lines (ladders.simulate). On 3,200 player games of 2025 and 2026, 79% of scores landed inside the 80% range."""
import numpy as np, pandas as pd
import health, skill
from common import key
from scipy.stats import binom, gamma
from ladders import Carries, Negbin, PerCatch, fit, quantiles, simulate

TOP = {"QB":36,"RB":70,"WR":95,"TE":45}; LEAST = 1.       # how many are listed at each position, and the half-PPR points it takes
HALF = dict(pass_yd=.04, pass_td=4, pass_int=-1, rush_yd=.1, rush_td=6, rec=.5, rec_yd=.1, rec_td=6, fum_lost=-2)
WIDE = {"pass_yds":(-.442,1.378), "QB":(.145,.841), "RB":(-.077,1.271)}      # gamma shape of yards for a given average m: exp(a + b log(m/30)); rushing by position
CATCH, EACH = {"RB":5.3,"WR":10.1,"TE":8.3}, {"RB":.807,"WR":1.304,"TE":1.643}      # negative binomial size of catches; gamma shape of the yards on each

class Gamma:
    """Yards around an average, rounded to whole yards, so a small average means many zeros"""
    def __init__(self, mean, t): self.m = max(mean, .01); self.a = float(np.exp(np.clip(t[0]+t[1]*np.log(self.m/30), -4, 5)))
    def ppf(self, u): return np.maximum(np.round(gamma.ppf(u, self.a, scale=self.m/self.a)), 0)

class Binom:
    """Passing touchdowns: a little narrower than Poisson"""
    def __init__(self, mean, n=12): self.F = binom.cdf(np.arange(n+1), n, min(max(mean, 0)/n, .99))
    def ppf(self, u): return (np.asarray(u)[:, None] > self.F[None]).sum(1).astype(float)

def dists(pos, st, model):
    """Averages -> one distribution per stat"""
    g = lambda k: max(float(st.get(k) or 0), 0.); some = lambda m: fit("x", [(1, 1-np.exp(-max(m, .003)), 1)]); D = dict(tds=some(g("rush_td")+g("rec_td")), fum=some(g("fum_lost")))
    if pos == "QB": return dict(D, pass_yds=Gamma(g("pass_yd"), WIDE["pass_yds"]), pass_tds=Binom(g("pass_td")), ints=some(g("pass_int")), rush_yds=Gamma(g("rush_yd"), WIDE["QB"]))
    D.update(rec=Negbin(g("rec"), CATCH[pos]), rec_yds=PerCatch(min(max(g("rec_yd")/max(g("rec"), .05), 3), 20), EACH[pos]))
    if pos == "RB": D["rush_yds"] = Gamma(g("rush_yd"), WIDE["RB"])
    elif pos == "WR": D["rush_yds"] = Carries(g("rush_yd"), model["usage"]["wr_rush_if_any"])
    return D

def points(st): return sum(v*(st.get(k) or 0) for k, v in HALF.items())

def listed(R):
    """The players worth listing, best first: each team's likely starter among quarterbacks, and the top of the other positions"""
    by = {}
    for x in R:
        if (v := points(x["stats"])) >= LEAST and (x["pos"] != "QB" or x["start"]): by.setdefault(x["pos"], []).append((v, x))
    return [x for p in TOP for _, x in sorted(by.get(p, []), key=lambda r: -r[0])[:TOP[p]]]

def fill(R, sched, base, names, model, now, n=20000):
    """R: skill.rows(), each with a Sleeper id (sid). names: {id: name} -> the players as the app shows them"""
    out = []
    for x in listed(R):
        b = base(sched, dict(sid=x["sid"], name=names[x["sid"]]), None, x["pos"], x["team"])
        if not b: continue
        X, means = simulate(x["pos"], dists(x["pos"], x["stats"], model), model, n=n); mv, bn = means.pop("move"), means.pop("bonus"); means.pop("chance")
        b.update(src="proj", book="Model", asof=now, mv=mv, bn=bn, stats={k: round(m[0], 2) for k, m in means.items()}, med={k: round(m[1], 1) for k, m in means.items()}, q={k: [int(round(z*10)) for z in quantiles(y)] for k, y in X.items()}, m={k: round(float(y.mean()), 2) for k, y in X.items()}); out.append(b)
    return out

def inputs(D, st, W, I, season, week, off=()):
    """Sleeper's daily file and the latest statuses -> what skill.look needs about this week: who to describe, the depth chart and the injury report. I: nflverse's report, used for practice only"""
    t, P = season*100+week, D["p"]; G = {str(int(s)): g for s, g in zip(W.sleeper_id, W.gsis_id) if pd.notna(s) and pd.notna(g)}; L = [dict(i=i, id=G[i], tm=v[2], pos=v[1], spot=v[5], dc=v[6] or 99, name=v[0]) for i, v in P.items() if i in G and v[1] in skill.POS]
    A = pd.DataFrame(L).drop_duplicates("id"); d = A[(A.spot != "")&~A.spot.isin(["KR","PR"])].assign(t=t); d = skill.strings(d)[["t","id","tm","pos","dc"]]; pr = {} if I is None else dict(zip(*[skill.hurt(I)[lambda q: q.t == t][c] for c in ("id","pr")])); say = {"DNP":"DNP","LP":"Limited"}
    h = pd.DataFrame([dict(t=t, id=x.id, st="Out" if (s := st.get(x.i, [""])[0]) in health.GONE else "Questionable" if s else "", pr=pr.get(x.id) or say.get(P[x.i][7], "")) for x in A.itertuples()])
    return A, d, h

def averages(M, B, D, st, G, W, I, people, season, week, sched, also=()):
    """The lasso's averages for everyone who could play this week, as skill.rows() with a Sleeper id (sid). also: Sleeper ids of players with betting lines, who are expected to play whatever the chart says"""
    A, d, h = inputs(D, st, W, I, season, week); t = season*100+week; live = B[(B.t < t)&(B.t >= t-4)&(B.season == season)]; on = set(d.id)|set(live.id)      # on the chart, or on the field in the last few weeks
    w = A[(A.id.isin(on)|A.i.isin(set(also)))&~A.i.map(lambda i: st.get(i, [""])[0] in health.GONE)&A.tm.isin(sched)]; X = skill.look(B, d, h, G, people, t, w[["id","tm","pos"]], M["prior"]); sid = dict(zip(A.id, A.i)); return [dict(x, sid=sid[x["gsis"]]) for x in skill.rows(skill.predict(M, X))]

def own(R):
    """averages() -> {Sleeper id: {stat: average}} under the names the betting lines use, to fill in what nobody quotes for a player who does have lines"""
    g = lambda s, *k: sum(s.get(i) or 0 for i in k) if any(i in s for i in k) else None; N = dict(pass_yds=("pass_yd",), pass_tds=("pass_td",), rush_yds=("rush_yd",), rec=("rec",), rec_yds=("rec_yd",), tds=("rush_td","rec_td"))
    return {x["sid"]: {k: v for k, i in N.items() if (v := g(x["stats"], *i)) is not None} for x in R}

def forecast(R, D, W, sched, base, model, now):
    """averages() -> players in the app's format"""
    return fill(R, sched, base, {str(int(s)): n for s, n in zip(W.sleeper_id, W.full_name) if pd.notna(s)}|{i: v[0] for i, v in D["p"].items() if i not in set(W.sleeper_id.dropna().astype(int).astype(str))}, model, now)

def specialists(D, st, sched, base, names, clubs):
    """One kicker and one defense per team, still to be forecast by kdst.py: the first healthy kicker on the depth chart, or the first on the roster"""
    K = {}
    for i, v in sorted(D["p"].items(), key=lambda kv: (not kv[1][5], kv[1][6] or 99)):
        if v[1] == "K" and v[2] in sched and st.get(i, [""])[0] not in health.GONE: K.setdefault(v[2], i)
    return [base(sched, dict(sid=i, name=names.get(i) or D["p"][i][0]), None, "K", t) for t, i in K.items()]+[base(sched, None, clubs[t], "DST", t) for t in sched]
