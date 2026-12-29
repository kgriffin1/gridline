"""Turns prop prices into one distribution per stat, then into fantasy-point quantiles."""
import numpy as np
from scipy.stats import norm, nbinom, poisson
from scipy.optimize import minimize

LEVELS = np.r_[.001, np.arange(1, 100)/100, .999]
YARDS = {"pass_yds", "rush_yds", "rec_yds"}
TAIL = {"pass_yds": 1.15, "rec_yds": 1.12, "rush_yds": 1.08}   # upper-tail decay shape (1 = exponential)

def monotone(anchors):
    """anchors: [(n, P(X>=n), weight)] -> weighted isotonic (non-increasing) survival points."""
    a = sorted(anchors); blocks = []
    for n, p, w in a:
        blocks.append([[n], p, w])
        while len(blocks) > 1 and blocks[-2][1] < blocks[-1][1]:
            b = blocks.pop(); c = blocks[-1]
            c[0] += b[0]; c[1] = (c[1]*c[2]+b[1]*b[2])/(c[2]+b[2]); c[2] += b[2]
    return [(n, min(max(p, .001), .995)) for ns, p, _ in blocks for n in ns]

BOOKS = .5                                                # how far Kalshi's curve moves toward the sportsbooks when the big books are all quoting (study notes in propline.py)

def blend(K, B):
    """K, B: [(n, chance, weight)] from Kalshi and from the sportsbooks; a book weight of 1 means full coverage. They rarely quote the same number (62.5 against 60 and 70),
    so averaging line by line would hardly ever mix them. Instead Kalshi's whole curve, which has the shape, is shifted to where the books put the level."""
    lo = lambda p: np.log(np.clip(p, .003, .997)/(1-np.clip(p, .003, .997))); K, B = sorted(K), sorted(B); x = np.array([a[0] for a in K], float)
    on = [b for b in B if len(K) and x[0] <= b[0] <= x[-1]]
    if not on: return K+[(n, p, w*FULL) for n, p, w in B]
    n, p, w = (np.array(v, float) for v in zip(*on)); own = np.interp(n, x, lo(np.array([a[1] for a in K]))); g = w*p*(1-p)      # lines near even money say the most about the level
    d = BOOKS*min(1., w.max())*float(((lo(p)-own)*g).sum()/g.sum()); return [(a, float(1/(1+np.exp(-(lo(q)+d)))), v) for a, q, v in K]
FULL = 30.                                                # weight of a full set of books where Kalshi has nothing to compare with

class Yards:
    def __init__(self, anchors, stat, zero=.02):
        s = monotone(anchors); self.k = TAIL[stat]
        if len(s) > 1 and s[0][1]-s[-1][1] < .12:        # several books around one line say where the middle is, nothing about the spread
            w = np.array([a[2] for a in sorted(anchors)], float); s = [(float(np.average([a[0] for a in s], weights=w)), float(np.average([a[1] for a in s], weights=w)))]
        x = np.array([n-.5 for n, _ in s], float); S = np.array([p for _, p in s])
        S = np.minimum(S, 1-1e-4); keep = np.r_[True, np.diff(S) < -1e-6]; x, S = x[keep], S[keep]
        if len(x) == 1:                                  # main line only: shape borrowed, flagged low confidence
            c = {"pass_yds": 3.5, "rec_yds": 1.6, "rush_yds": 1.6}[stat]          # typical single-game shape
            r = max(-np.log(S[0]/(1-zero)), 1e-3)**(1/c)/x[0]; x = np.array([.25,.5,.75,1,1.4,1.8,2.3])*x[0]; S = (1-zero)*np.exp(-(r*x)**c)
            keep = S > .004; x, S = x[keep], S[keep]
        H = -np.log(S); m = min(4, len(x))
        self.rate = max(np.polyfit(x[-m:], H[-m:], 1)[0], (1.3 if S[-1] > .25 else .5)*H[-1]/x[-1], 1e-4)      # lines that stop near the middle get a typical tail; longer ladders set their own, within reason
        self.x = np.r_[0, x]; self.S = np.r_[max(1-zero, S[0]), S]
    def ppf(self, u):
        s = 1-np.asarray(u); y = np.interp(-np.log(np.maximum(s, 1e-12)), -np.log(self.S), self.x)
        t = s < self.S[-1]; y[t] = self.x[-1] + (np.log(self.S[-1]/np.maximum(s[t], 1e-9)))**(1/self.k)/self.rate
        y[s > self.S[0]] = 0
        return y

class Count:
    """Market survival at each posted integer; a negative binomial fills gaps and the tail."""
    def __init__(self, anchors, cap=30):
        s = monotone(anchors); w = {n: ww for n, _, ww in anchors}; n = np.array([a for a, _ in s]); p = np.array([b for _, b in s])
        W = np.array([w[i] for i in n])
        if len(n) == 1:
            lo, hi = 1e-4, 40.
            for _ in range(60):
                m = (lo+hi)/2; lo, hi = (m, hi) if poisson.sf(n[0]-1, m) < p[0] else (lo, m)
            fit = poisson.sf(np.arange(-1, cap), lo)
        else:
            def f(t): r, m = np.exp(t); return (W*(nbinom.sf(n-1, r, r/(r+m))-p)**2).sum()
            t = min((minimize(f, [a, np.log(max(p.sum(), .2))], method="Nelder-Mead") for a in (.5, 2.5)), key=lambda o: o.fun).x
            r, m = np.exp(np.clip(t, -6, 7)); fit = nbinom.sf(np.arange(-1, cap), r, r/(r+m))
        S = fit.copy(); S[0] = 1; d = dict(s)
        for i, q in d.items():
            if i < len(S): S[i] = q
        top = max(d); S[top+1:] = fit[top+1:]*min(1, d[top]/max(fit[top], 1e-9))   # tail continues from the last quote
        self.S = np.minimum.accumulate(S)                 # S[i] = P(X >= i)
    def ppf(self, u):
        return (np.asarray(u)[:, None] >= 1-self.S[None, 1:]).sum(1).astype(float)

def fit(stat, anchors):
    return Yards(anchors, stat) if stat in YARDS else Count(anchors)

class Negbin:
    """Catches with no market: a negative binomial around the expected number."""
    def __init__(self, mean, r): self.F = nbinom.cdf(np.arange(25), r, r/(r+max(mean, .01)))
    def ppf(self, u): return np.minimum((np.asarray(u)[:, None] > self.F[None]).sum(1), 24).astype(float)

class Carries:
    """Rushing yards for someone who often gets no carry: zero, or an exponential amount."""
    def __init__(self, mean, if_any): self.a = max(if_any, mean/.95); self.p = min(max(mean, 0)/self.a, .95)
    def ppf(self, u): v = np.maximum((np.asarray(u)-(1-self.p))/max(self.p, 1e-9), 0); return -np.log(np.maximum(1-v, 1e-6))*self.a

class PerCatch:
    """Receiving yards with no market: added up catch by catch, so no catches means no yards."""
    def __init__(self, ypc, shape): self.ypc, self.k = ypc, shape
    def given(self, rec, rng): return rng.gamma(np.maximum(rec*self.k, 1e-9), self.ypc/self.k)*(rec > 0)

def uncross(L):
    """[(line, bid, ask)] without empty books, and without quotes that contradict each other: someone bidding more for 60+ than 50+ is offered at. No forecast can satisfy both,
    so the quote with the most contradictions goes, or the widest of them. 96 of 337,000 in-game quotes, none before kickoff in weeks 1-16 of 2026."""
    q = sorted((n, max(b or 0., 0.), k if k and k > 0 else 1.) for n, b, k in L); q = [x for x in q if x[1] <= x[2]+1e-9 and (x[1] > 0 or x[2] < 1)]
    while True:
        bad = [sum(x[2] < y[1]-1e-9 for y in q[i+1:])+sum(y[2] < x[1]-1e-9 for y in q[:i]) for i, x in enumerate(q)]
        if not any(bad): return q
        q.pop(max(range(len(q)), key=lambda i: (bad[i], q[i][2]-q[i][1])))

def inside(x, L, yards, tie):
    """Moves simulated totals as little as possible so that every line's share of them lies between the highest bid and the lowest offer, counting the lines around it: a bid on 60+ is
    also a bid on 50+, and an offer on 50+ also caps 60+. Players keep their order (tie decides between equal totals), so links with other stats stay. L: from uncross()."""
    if not L: return x
    N = len(x); t = np.array([l[0]-.5 if yards else l[0] for l in L], float); B = np.maximum.accumulate([l[1] for l in L][::-1])[::-1]; A = np.minimum.accumulate([l[2] for l in L])
    o = np.lexsort((tie, x)); v = np.asarray(x, float)[o]; at = np.searchsorted(v, t, side="left"); have = N-at; lo, hi = np.ceil(B*N-1e-6).astype(int), np.floor(A*N+1e-6).astype(int)
    want = np.minimum(np.maximum(have, np.minimum(lo, hi)), hi)
    if (want == have).all(): return x
    new, old, to = [], np.r_[0, at, N], np.r_[0, N-want, N]
    for i in range(len(t)+1):                             # between two lines, stretch or squeeze what was there; where nothing was, spread evenly
        s, m = v[old[i]:old[i+1]], to[i+1]-to[i]; u = (np.arange(m)+.5)/max(m, 1)
        if not m: continue
        if len(s): new.append(np.interp(u*len(s)-.5, np.arange(len(s)), s) if yards else s[np.minimum((u*len(s)).astype(int), len(s)-1)])
        elif i == len(t): new.append(t[-1]-np.log(1-u)*(t[-1]-t[-2] if len(t) > 1 else 10)/2 if yards else np.full(m, t[-1]))
        elif i == 0: new.append(u*max(t[0], 0) if yards else np.full(m, max(t[0]-1, 0)))
        else: new.append(t[i-1]+u*(t[i]-t[i-1])*.999 if yards else np.full(m, t[i-1]))
    y = np.empty(N); y[o] = np.concatenate(new); return y

def simulate(pos, dists, model, n=20000, seed=7, market=None, lines=None):
    """Correlated stat lines -> {format: sorted points}; also returns {stat: [average, median]}, and under "chance" each quoted line's share of the simulations.
    market: {stat: [(line, bid, ask)]}, every Kalshi quote there is, wide ones too. No line ends up outside its market. lines: {stat: [line]}, more lines to report the chance of."""
    M = {s: uncross(L) for s, L in (market or {}).items()}; r2 = np.random.default_rng(seed+1); lim = lambda s, x, tie=None: inside(x, M.get(s), s in YARDS, r2.random(n) if tie is None else tie)
    rng = np.random.default_rng(seed); w = model["within"][pos]; k = len(w["stats"])
    z = rng.standard_normal((n//2, k)); z = np.r_[z, -z]@np.linalg.cholesky(np.array(w["R"])).T; u = norm.cdf(z)
    X = {s: (dists[s].ppf(u[:, i]) if s in dists else np.zeros(n)) for i, s in enumerate(w["stats"]) if not isinstance(dists.get(s), PerCatch)}
    if isinstance(dists.get("rec_yds"), PerCatch): X["rec_yds"] = dists["rec_yds"].given(X["rec"], rng)
    if "rush_yds" not in X: X["rush_yds"] = dists["rush_yds"].ppf(rng.random(n)) if "rush_yds" in dists else np.zeros(n)      # tight ends
    for s in list(X): X[s] = lim(s, X[s], u[:, w["stats"].index(s)] if s in w["stats"] and s in dists and not isinstance(dists[s], PerCatch) else None)
    g = lambda s: X.get(s, 0)
    base = .04*g("pass_yds")+.1*(g("rush_yds")+g("rec_yds"))+6*g("tds")
    if pos == "QB":
        x4 = base+4*g("pass_tds"); q = np.minimum((x4.argsort().argsort()*5)//n, 4)
        X["ints"], X["fum"] = (pick(q, model["qb"][t], rng) for t in ("int_by_quintile", "fum_by_quintile"))
        if "ints" in dists: X["ints"] = dists["ints"].ppf(((X["ints"]+rng.random(n)).argsort().argsort()+.5)/n)      # market odds, same tie to the rest of his day
        if "fum" in dists: X["fum"] = dists["fum"].ppf(((X["fum"]+rng.random(n)).argsort().argsort()+.5)/n)
        X["ints"] = lim("ints", X["ints"]); T = X["ints"]+2*X["fum"]
        out = {"p4": x4-T, "p6": x4+2*g("pass_tds")-T}
    else:
        us = model["usage"]; X["fum"] = dists["fum"].ppf(rng.random(n)) if "fum" in dists else rng.poisson(dists.get("fum_rate", us["fum_per_touch"][pos])*(np.maximum(g("rush_yds"), 0)/us["yds_per_carry"]+g("rec"))).astype(float); base = base-2*X["fum"]
        out = {"std": base, "half": base+.5*g("rec"), "ppr": base+g("rec")}
    means = {s: [float(np.mean(v)), float(np.median(v))] for s, v in X.items() if s in dists or s in ("ints", "fum")}
    means["chance"] = {s: {l[0]: float((X[s] >= l[0]-(.5 if s in YARDS else 0)).mean()) for l in [*L, *((n,) for n in (lines or {}).get(s, []))]} for s, L in {**{s: [] for s in lines or {}}, **M}.items() if s in X}
    means["move"], means["bonus"] = parts(out["p4" if pos == "QB" else "half"], X)
    return out, means

KNOTS = [0,2,5,10,20,30,40,50,60,70,80,90,95,98,100]      # places in LEVELS where the parts below are saved
GAMES = {"p300":("pass_yds",300,400),"p400":("pass_yds",400,1e9),"r100":("rush_yds",100,200),"r200":("rush_yds",200,1e9),"c100":("rec_yds",100,200),"c200":("rec_yds",200,1e9)}

def parts(points, X):
    """What a day at each level of points is made of: average yards, touchdowns, turnovers and big games there. With this the app can rescore a finished
    curve for any league, because changing a stat's value by d moves the curve at each level by d times the average of that stat at that level."""
    n = len(points); o = np.argsort(points, kind="stable"); C = {s: X[s] for s in ("ints","fum","pass_yds","rush_yds","rec_yds","tds") if s in X}; big = {}
    for k, (s, a, b) in GAMES.items():
        if s in X and (m := float(np.mean(v := (X[s] >= a)&(X[s] < b)))) >= .002: C[k] = v; big[k] = round(m, 3)
    out = {}
    for s, v in C.items():
        c = np.r_[0, np.cumsum(np.asarray(v, float)[o])]; L = []
        for k in KNOTS: i = LEVELS[k]*n; h = min(max(.4*min(i, n-i), 30), .015*n); a, b = int(max(i-h, 0)), int(min(i+h, n)); L.append((c[b]-c[a])/(b-a))
        if max(np.abs(L)) > 0: out[s] = [round(x) if s in YARDS else round(x, 2) for x in L]
    return out, big

def pick(quint, table, rng):
    C = np.cumsum(table, 1); r = rng.random(len(quint)); return (r[:, None] > C[quint][:, :-1]).sum(1).astype(float)

def turnovers(quint, model, rng): return pick(quint, model["qb"]["turnover_by_quintile"], rng)      # points, used by bootstrap.py

def quantiles(x):
    return np.quantile(x, LEVELS)
