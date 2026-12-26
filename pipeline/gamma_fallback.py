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

def fit(pos, ecr, sd, pts):
    k = KNOTS[pos]; B = basis(ecr, k); s0 = np.linalg.lstsq(B, sd, rcond=None)[0].clip(.05); d = np.clip(np.log((sd+.5)/(B@s0+.5)), -1, 1); x = np.log(ecr)
    y = np.maximum(pts+SHIFT[pos], .15); n = len(k)
    def f(t):
        mu = np.exp(B@t[:n]+t[n]*d); a = np.exp(t[n+1]+t[n+2]*x)
        return -gamma.logpdf(y, a, scale=mu/a).mean() + .02*(np.diff(t[:n], 2)**2).sum() + 50*(np.maximum(np.diff(t[:n]), 0)**2).sum() + .02*t[n]**2
    m0 = np.log(np.linalg.lstsq(B, y, rcond=None)[0].clip(1)); t = minimize(f, np.r_[m0, 0, 1., 0], method="BFGS").x
    # the likelihood discounts big misses by good players, so centre each knot on the plain average afterwards
    for _ in range(4):
        mu = np.exp(B@t[:n]+t[n]*d); w = B/B.sum(0); t[:n] += np.log((w*y[:, None]).sum(0)/(w*mu[:, None]).sum(0))
    for i in range(1, n): t[i] = min(t[i], t[i-1])
    return dict(knots=k, mean=[round(float(v),4) for v in t[:n]], sd=[round(float(v),3) for v in s0], d=round(float(t[n]),4), shape=[round(float(t[n+1]),4), round(float(t[n+2]),4)], shift=SHIFT[pos])

def dist(model, pos, ecr, sd):
    out = {}
    for k, f in KEYS.get(pos, {"std":"std","half":"half","ppr":"ppr"}).items():
        p = model["gamma"][f"{pos}_{f}"]; mu, a = (float(v[0]) for v in params(p, ecr, sd)); q = gamma.ppf(LEVELS, a, scale=mu/a)-p["shift"]
        out[k] = (q if pos in ("QB","DST","K") else np.maximum(q, 0), mu-p["shift"])
    return out
