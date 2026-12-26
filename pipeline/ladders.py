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

class Yards:
    def __init__(self, anchors, stat, zero=.02):
        s = monotone(anchors); self.k = TAIL[stat]
        x = np.array([n-.5 for n, _ in s], float); S = np.array([p for _, p in s])
        S = np.minimum(S, 1-1e-4); keep = np.r_[True, np.diff(S) < -1e-6]; x, S = x[keep], S[keep]
        if len(x) == 1:                                  # main line only: shape borrowed, flagged low confidence
            c = {"pass_yds": 3.5, "rec_yds": 1.6, "rush_yds": 1.6}[stat]          # typical single-game shape
            r = max(-np.log(S[0]/(1-zero)), 1e-3)**(1/c)/x[0]; x = np.array([.25,.5,.75,1,1.4,1.8,2.3])*x[0]; S = (1-zero)*np.exp(-(r*x)**c)
            keep = S > .004; x, S = x[keep], S[keep]
        H = -np.log(S); m = min(4, len(x))
        self.rate = max(np.polyfit(x[-m:], H[-m:], 1)[0], 1e-4)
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

def simulate(pos, dists, model, n=20000, seed=7):
    """Correlated stat lines -> {format: sorted points}; also returns mean stats."""
    rng = np.random.default_rng(seed); w = model["within"][pos]; k = len(w["stats"])
    z = rng.standard_normal((n//2, k)); z = np.r_[z, -z]@np.linalg.cholesky(np.array(w["R"])).T; u = norm.cdf(z)
    X = {s: (dists[s].ppf(u[:, i]) if s in dists else np.zeros(n)) for i, s in enumerate(w["stats"])}
    if pos == "TE": X["rush_yds"] = np.zeros(n)
    g = lambda s: X.get(s, 0)
    base = .04*g("pass_yds")+.1*(g("rush_yds")+g("rec_yds"))+6*g("tds")
    if pos == "QB":
        x4 = base+4*g("pass_tds"); q = np.minimum((x4.argsort().argsort()*5)//n, 4); T = turnovers(q, model, rng)
        out = {"p4": x4-T, "p6": x4+2*g("pass_tds")-T}
    else:
        out = {"std": base, "half": base+.5*g("rec"), "ppr": base+g("rec")}
    return out, {s: float(np.mean(v)) for s, v in X.items() if s in dists}

def turnovers(quint, model, rng):
    C = np.cumsum(model["qb"]["turnover_by_quintile"], 1); r = rng.random(len(quint))
    return (r[:, None] > C[quint][:, :-1]).sum(1)

def quantiles(x):
    return np.quantile(x, LEVELS)
