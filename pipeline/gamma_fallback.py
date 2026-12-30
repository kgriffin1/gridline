"""Expert consensus rank + disagreement -> gamma distribution of fantasy points.
Mean and shape are piecewise linear in log(rank), so the curve can follow the real drop-off after the top few players."""
import numpy as np
from scipy.stats import gamma
from scipy.optimize import minimize
from ladders import LEVELS
CUT = {"QB":36,"RB":70,"WR":95,"TE":45,"K":32,"DST":32}
SHIFT = {"QB":4,"RB":3,"WR":3,"TE":3,"K":4,"DST":7}
KNOTS = {"QB":[1,3,6,12,20,28,36],"RB":[1,2.5,5,9,15,24,36,50,70],"WR":[1,2.5,5,9,15,24,36,55,95],"TE":[1,2.5,5,9,15,24,45],"K":[1,6,15,32],"DST":[1,6,15,32]}
KEYS = {"QB":{"p4":"half","p6":"half6"},"K":{"all":"half"},"DST":{"all":"half"}}

def basis(e, knots):
    x, k = np.log(np.clip(e, knots[0], knots[-1])), np.log(knots); return np.stack([np.interp(x, k, row) for row in np.eye(len(k))], 1)

def params(p, ecr, sd):
    ecr, sd = np.atleast_1d(ecr).astype(float), np.atleast_1d(sd).astype(float); B = basis(ecr, p["knots"]); x = np.log(ecr)
    d = np.clip(np.log((sd+.5)/(B@np.array(p["sd"])+.5)), -1, 1)            # more or less disagreement than usual at this rank
    return np.exp(B@np.array(p["mean"])+p["d"]*d), np.exp(p["shape"][0]+p["shape"][1]*x)

def fit(pos, ecr, sd, pts, w=None):
    """w: weight of each game (recent seasons count more)"""
    w = np.ones(len(ecr)) if w is None else np.asarray(w, float)/np.mean(w); r = np.sqrt(w); lsq = lambda y: np.linalg.lstsq(B*r[:, None], y*r, rcond=None)[0]
    k = KNOTS[pos]; B = basis(ecr, k); s0 = lsq(sd).clip(.05); d = np.clip(np.log((sd+.5)/(B@s0+.5)), -1, 1); x = np.log(ecr)
    y = np.maximum(pts+SHIFT[pos], .15); n = len(k)
    def f(t):
        mu = np.exp(B@t[:n]+t[n]*d); a = np.exp(t[n+1]+t[n+2]*x)
        return -(w*gamma.logpdf(y, a, scale=mu/a)).mean() + .02*(np.diff(t[:n], 2)**2).sum() + 50*(np.maximum(np.diff(t[:n]), 0)**2).sum() + .02*t[n]**2
    m0 = np.log(lsq(y).clip(1)); t = minimize(f, np.r_[m0, 0, 1., 0], method="BFGS").x
    # the likelihood discounts big misses by good players, so centre each knot on the plain average afterwards
    for _ in range(4):
        mu = np.exp(B@t[:n]+t[n]*d); v = B*w[:, None]; t[:n] += np.log((v*y[:, None]).sum(0)/(v*mu[:, None]).sum(0))
    for i in range(1, n): t[i] = min(t[i], t[i-1])
    return dict(knots=k, mean=[round(float(v),4) for v in t[:n]], sd=[round(float(v),3) for v in s0], d=round(float(t[n]),4), shape=[round(float(t[n+1]),4), round(float(t[n+2]),4)], shift=SHIFT[pos])

LINE0 = 22.5
def line_x(imp, oimp):
    f = lambda v: np.log(np.clip(np.asarray(v, float), 10, 38)/LINE0); return np.stack([f(imp), f(oimp)], -1)

def fit_line(p, ecr, sd, pts, imp, oimp, w=None):
    """Matchup step: how much the Vegas implied points (own team, opponent) move a player beyond his expert rank."""
    w = np.ones(len(ecr)) if w is None else np.asarray(w, float)/np.mean(w); mu, a = params(p, ecr, sd); y = np.maximum(pts+p["shift"], .15); X = line_x(imp, oimp)
    def f(b): m = mu*np.exp(X@b[:2]+b[2]); return -(w*gamma.logpdf(y, a, scale=m/a)).mean()+.0005*(b**2).sum()
    b = minimize(f, np.zeros(3), method="BFGS").x; b[2] = np.log((w*y).mean()/(w*mu*np.exp(X@b[:2])).mean()); return [round(float(v), 4) for v in b]

def matchup(p, imp, oimp):
    if imp is None or oimp is None or "line" not in p: return 1.0
    return float(np.exp(line_x(imp, oimp)@np.array(p["line"][:2])+p["line"][2]))

def dist(model, pos, ecr, sd, imp=None, oimp=None):
    out = {}
    for k, f in KEYS.get(pos, {"std":"std","half":"half","ppr":"ppr"}).items():
        p = model["gamma"][f"{pos}_{f}"]; mu, a = (float(v[0]) for v in params(p, ecr, sd)); mu *= matchup(p, imp, oimp); q = gamma.ppf(LEVELS, a, scale=mu/a)-p["shift"]
        out[k] = (q if pos in ("QB","DST","K") else np.maximum(q, 0), mu-p["shift"])
    return out

NONE = .25                                                # backs and receivers the books skip: the extra chance of a near-zero game (fitted on weeks 1-16 of 2026, research/fallback.md)
def skipped(p, hours):
    """The books have posted lines for his game but none for him, which says his role is small. Lines trickle in until kickoff, so this counts fully from 12 hours before and not at all 36 hours before.
    Players the experts expect 9 or more from are left alone (6 or fewer: in full); their lines are just missing."""
    if p["src"] != "gamma" or p["pos"] not in ("RB","WR") or p.get("old"): return p
    c = NONE*float(np.clip((36-hours)/24, 0, 1)*np.clip((9-p["m"]["half"])/3, 0, 1))
    if c < .01: return p
    u = np.clip((LEVELS-c)/(1-c), 0, 1); z = lambda q: [int(v) for v in np.round(np.where(LEVELS < c, np.minimum(q, 0), np.interp(u, LEVELS, q)))]
    return {**p, "nl": round(c, 2), "q": {k: z(np.array(q, float)) for k, q in p["q"].items()}, "m": {k: round(v*(1-c), 2) for k, v in p["m"].items()}}
