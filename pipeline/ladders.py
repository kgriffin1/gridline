"""Turns prop prices into one distribution per stat, then into fantasy-point quantiles."""
import numpy as np
from scipy.stats import norm, nbinom, poisson, binom, gamma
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

# Where the quotes stop, a typical curve goes on, by the player's rough median m: below the lowest line, log-odds of zero yards = a+b*log(m/30) and a Weibull shape c+d*log(m/30); above a
# highest line that is still likely, a Weibull shape e+f*log(m/30). The low end is fitted to where players landed when they missed their lowest Kalshi line (4,473 ladders, weeks 1-16 of
# 2026), the high end to full Kalshi ladders. Most sportsbooks quote only the middle: thinning full ladders the same way, on weeks left out of the fit, this cut the miss on passing yards by
# 8-15% against a straight line down to zero, rushing by 2-3% and receiving by up to 1%. Untouched ladders gained too (0.2-1.2%).
ENDS = {"pass_yds":(-4.336,-.196,2.77,.058,-1.183,2.354), "rush_yds":(-3.909,-2.016,1.636,.354,1.606,.527), "rec_yds":(-2.638,-1.417,1.428,-.166,1.448,.517)}
LIKELY = .12                                              # a highest line more likely than this says too little about the top end to set it

class Yards:
    def __init__(self, anchors, stat):
        s = monotone(anchors); self.k = TAIL[stat]; a, b, c, d, e, f = ENDS[stat]
        if len(s) > 1 and s[0][1]-s[-1][1] < .12:        # several books around one line say where the middle is, nothing about the spread
            w = np.array([q[2] for q in sorted(anchors)], float); s = [(float(np.average([q[0] for q in s], weights=w)), float(np.average([q[1] for q in s], weights=w)))]
        x = np.maximum(np.array([n-.5 for n, _ in s], float), .25); S = np.minimum([p for _, p in s], 1-1e-4); keep = np.r_[True, np.diff(S) < -1e-6]; x, S = x[keep], S[keep]; H = -np.log(S); h = np.log(2)
        m = x[0]*(h/H[0])**.8 if H[0] > h else x[-1]*(h/H[-1])**.7 if H[-1] < h else np.interp(h, H, x); lm = np.log(m/30)
        z = min(1/(1+np.exp(-(a+b*lm))), .85*(1-S[0])); t = np.array([.04,.1,.2,.3,.4,.5,.6,.7,.8,.9]); X, P = np.r_[0, t*x[0], x], np.r_[1-z, (1-z)*np.exp(np.log(S[0]/(1-z))*t**np.clip(c+d*lm, .6, 6)), S]
        if S[-1] > LIKELY:
            T = np.array([.9,.8,.7,.6,.5,.42,.34,.27,.21,.15,.1,.06,.03,.012,.004]); T = T[T < min(S[-1], .96)-.004]; t = (np.log(.98/T)/np.log(.98/min(S[-1], .96)))**(1/np.clip(e+f*lm, .8, 6)); X, P = np.r_[X, t*x[-1]], np.r_[P, T]
            H = -np.log(P); self.rate = max((H[-1]-H[-2])/(X[-1]-X[-2]), 1e-4)
        else: q = min(4, len(x)); self.rate = max(np.polyfit(x[-q:], H[-q:], 1)[0] if q > 1 else 0, .5*H[-1]/x[-1], 1e-4)      # the ladder sets its own tail, within reason
        self.x, self.S = X, P
    def ppf(self, u):
        s = 1-np.asarray(u); y = np.interp(-np.log(np.maximum(s, 1e-12)), -np.log(self.S), self.x)
        t = s < self.S[-1]; y[t] = self.x[-1] + (np.log(self.S[-1]/np.maximum(s[t], 1e-9)))**(1/self.k)/self.rate
        y[s > self.S[0]] = 0
        return y

# How spread out a count is when only one line is quoted, from full Kalshi ladders: 0 is a Poisson, above it wider (negative binomial), below it narrower (binomial out of that many).
SPREAD = {"rec":25, "pass_tds":-12, "tds":-20, "ints":10}

class Count:
    """Market survival at each posted integer; a negative binomial fills gaps and the tail."""
    def __init__(self, anchors, stat=None, cap=30):
        s = monotone(anchors); w = {n: ww for n, _, ww in anchors}; n = np.array([a for a, _ in s]); p = np.array([b for _, b in s])
        W = np.array([w[i] for i in n])
        if len(n) == 1:
            r = SPREAD.get(stat, 0); top = 40. if r >= 0 else -r*.999; lo, hi = 1e-4, top; at = lambda m, k: poisson.sf(k, m) if not r else nbinom.sf(k, r, r/(r+m)) if r > 0 else binom.sf(k, -r, m/-r)
            for _ in range(60):
                m = (lo+hi)/2; lo, hi = (m, hi) if at(m, n[0]-1) < p[0] else (lo, m)
            fit = at(lo, np.arange(-1, cap))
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
    return Yards(anchors, stat) if stat in YARDS else Count(anchors, stat)

class Negbin:
    """Catches with no market: a negative binomial around the expected number."""
    def __init__(self, mean, r): self.F = nbinom.cdf(np.arange(25), r, r/(r+max(mean, .01)))
    def ppf(self, u): return np.minimum((np.asarray(u)[:, None] > self.F[None]).sum(1), 24).astype(float)

class Carries:
    """Rushing yards for someone who often gets no carry: zero, or an exponential amount."""
    def __init__(self, mean, if_any): self.a = max(if_any, mean/.95); self.p = min(max(mean, 0)/self.a, .95)
    def ppf(self, u): v = np.maximum((np.asarray(u)-(1-self.p))/max(self.p, 1e-9), 0); return -np.log(np.maximum(1-v, 1e-6))*self.a

WIDE = {"pass_yds":(-.442,1.378), "QB":(.145,.841), "RB":(-.077,1.271)}      # gamma shape of yards for a given average m: exp(a + b log(m/30)); rushing by position
class Gamma:
    """Yards around an average, rounded to whole yards, so a small average means many zeros"""
    def __init__(self, mean, t): self.m = max(mean, .01); self.a = float(np.exp(np.clip(t[0]+t[1]*np.log(self.m/30), -4, 5)))
    def ppf(self, u): return np.maximum(np.round(gamma.ppf(u, self.a, scale=self.m/self.a)), 0)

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

def simulate(pos, dists, model, n=20000, seed=7, market=None, lines=None, shapes=None):
    """Correlated stat lines -> {format: sorted points}; also returns {stat: [average, median]}, and under "chance" each quoted line's share of the simulations.
    market: {stat: [(line, bid, ask)]}, every Kalshi quote there is, wide ones too. No line ends up outside its market. lines: {stat: [line]}, more lines to report the chance of.
    shapes: a dict to fill with every stat's own curve, for the charts."""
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
    if shapes is not None: shapes.update({s: shape(s, x) for s, x in X.items()})
    means["move"], means["bonus"] = parts(out["p4" if pos == "QB" else "half"], X)
    return out, means

def shape(stat, x):
    """A stat's curve for its chart. Yards: the chance of none, in percent, and tenths of a yard at LEVELS. Counts: the chance of exactly 0, 1, 2 and so on, in percent, leaving out a tail under 0.3%."""
    if stat in YARDS: return dict(z=round(100*float((x < .5).mean()), 1), q=[int(round(10*v)) for v in np.quantile(x, LEVELS)])
    c = 100*np.bincount(np.maximum(x, 0).astype(int))/len(x); k = int(np.nonzero(100-np.cumsum(c) < .3)[0][0])+1; return dict(c=[round(float(v), 1) for v in c[:k]])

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

def turnovers(quint, model, rng): return pick(quint, model["qb"]["turnover_by_quintile"], rng)

def quantiles(x):
    return np.quantile(x, LEVELS)
