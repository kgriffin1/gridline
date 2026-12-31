"""Quarterbacks, backs, receivers and tight ends without betting lines, and everyone before their lines are posted: Sleeper's own weekly projection, turned into a full range of outcomes.
Sleeper gives an average for each stat. The averages are used as they are: on 29,000 player games from 2020 to 2026 they were close to unbiased at every level where players without lines sit. What it doesn't give is how
far off a day can be, so each stat gets the spread that real games had around Sleeper's average (fitted on 2020-2024), and the stats are then simulated together as they are for players with
lines (ladders.simulate). On 2,800 player games of 2025 and 2026 that described results a little better than a curve fitted to the points alone, at all four positions.
Sleeper's API is free for non-commercial use only. Its projections aren't kept as a table: only the forecasts of the players listed here are."""
import numpy as np
from scipy.stats import binom, gamma
from ladders import Carries, Negbin, PerCatch, fit, quantiles, simulate

TOP = {"QB":36,"RB":70,"WR":95,"TE":45}; LEAST = 1.       # how many are listed at each position, and the half-PPR points it takes
HALF = dict(pass_yd=.04, pass_td=4, pass_int=-1, pass_2pt=2, rush_yd=.1, rush_td=6, rush_2pt=2, rec=.5, rec_yd=.1, rec_td=6, rec_2pt=2, fum_lost=-2)
WIDE = {"pass_yds":(-.513,1.353), "QB":(.175,.793), "RB":(.085,1.064)}      # gamma shape of yards for a given average m: exp(a + b log(m/30)); rushing by position
CATCH, EACH = {"RB":4.4,"WR":10.,"TE":8.6}, {"RB":.795,"WR":1.201,"TE":1.511}      # negative binomial size of catches; gamma shape of the yards on each

class Gamma:
    """Yards around an average, rounded to whole yards, so a small average means many zeros"""
    def __init__(self, mean, t): self.m = max(mean, .01); self.a = float(np.exp(np.clip(t[0]+t[1]*np.log(self.m/30), -4, 5)))
    def ppf(self, u): return np.maximum(np.round(gamma.ppf(u, self.a, scale=self.m/self.a)), 0)

class Binom:
    """Passing touchdowns: a little narrower than Poisson"""
    def __init__(self, mean, n=12): self.F = binom.cdf(np.arange(n+1), n, min(max(mean, 0)/n, .99))
    def ppf(self, u): return (np.asarray(u)[:, None] > self.F[None]).sum(1).astype(float)

def dists(pos, st, model):
    """Sleeper's averages -> one distribution per stat"""
    g = lambda k: max(float(st.get(k) or 0), 0.); some = lambda m: fit("x", [(1, 1-np.exp(-max(m, .003)), 1)]); D = dict(tds=some(g("rush_td")+g("rec_td")), fum=some(g("fum_lost")))
    if pos == "QB": return dict(D, pass_yds=Gamma(g("pass_yd"), WIDE["pass_yds"]), pass_tds=Binom(g("pass_td")), ints=some(g("pass_int")), rush_yds=Gamma(g("rush_yd"), WIDE["QB"]))
    D.update(rec=Negbin(g("rec"), CATCH[pos]), rec_yds=PerCatch(min(max(g("rec_yd")/max(g("rec"), .05), 3), 20), EACH[pos]))
    if pos == "RB": D["rush_yds"] = Gamma(g("rush_yd"), WIDE["RB"])
    elif pos == "WR": D["rush_yds"] = Carries(g("rush_yd"), model["usage"]["wr_rush_if_any"])
    return D

def points(st): return sum(v*(st.get(k) or 0) for k, v in HALF.items())

def listed(rows, sched, team):
    """[(row, position, team, points)] for the players worth listing, best first; and for kickers and defenses one per team, only to know who they are"""
    by, one = {}, {}
    for x in rows:
        p = x.get("player") or {}; pos = {"FB":"RB","DEF":"DST"}.get(p.get("position"), p.get("position")); tm, st = team(x.get("team") or p.get("team") or ""), x.get("stats") or {}
        if tm not in sched: continue
        if pos in TOP:
            if (v := points(st)) >= LEAST: by.setdefault(pos, []).append((x, pos, tm, v))
        elif pos in ("K","DST"):
            v = float(st.get("pts_std") or st.get("fga") or 0)
            if v > one.get((pos, tm), (0,)*4)[3]: one[pos, tm] = (x, pos, tm, v)
    return [r for pos, L in by.items() for r in sorted(L, key=lambda r: -r[3])[:TOP[pos]]], list(one.values())

def forecast(rows, sched, team, base, names, model, now, n=20000):
    """rows: sources.sleeper_week. names: {Sleeper id: (roster name, position)}. base: project.base. -> (players, kickers and defenses still to be forecast by kdst.py)"""
    L, one = listed(rows, sched, team); out, kd = [], []
    for x, pos, tm, v in L:
        i = str(x["player_id"]); p = x["player"]; b = base(sched, dict(sid=i, name=names.get(i, (f"{p['first_name']} {p['last_name']}",))[0]), None, pos, tm)
        X, means = simulate(pos, dists(pos, x["stats"], model), model, n=n); mv, bn = means.pop("move"), means.pop("bonus"); means.pop("chance")
        b.update(src="proj", book="Sleeper", asof=now, mv=mv, bn=bn, stats={k: round(m[0], 2) for k, m in means.items()}, med={k: round(m[1], 1) for k, m in means.items()}, q={k: [int(round(z*10)) for z in quantiles(y)] for k, y in X.items()}, m={k: round(float(y.mean()), 2) for k, y in X.items()}); out.append(b)
    for x, pos, tm, v in one:
        i, p = str(x["player_id"]), x["player"]; kd.append(base(sched, None if pos == "DST" else dict(sid=i, name=names.get(i, (f"{p['first_name']} {p['last_name']}",))[0]), f"{p['first_name']} {p['last_name']}", pos, tm))
    return out, kd
