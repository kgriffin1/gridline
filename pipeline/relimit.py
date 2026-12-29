"""One-off: puts week 16 of 2026, which was forecast live before the market limits existed (ladders.inside), inside them too: python pipeline/relimit.py 2026 16
The sportsbook lines blended into those forecasts were never saved, but the blended average of every stat was. So each Kalshi curve is moved until it gives that average again, played out
with and without the limits, and the difference between the two is added to what was locked at kickoff. Only prices read before kickoff are used."""
import json, os, sys
import numpy as np
from ladders import fit, simulate, quantiles, uncross, Negbin, YARDS, LEVELS

U = (np.arange(4000)+.5)/4000
def moved(st, L, mean):
    """Kalshi's curve, shifted the way ladders.blend does it, so that it averages `mean`. -> (curve, shift)"""
    n, p, w = (np.array(v, float) for v in zip(*L)); lo = np.log(np.clip(p, .003, .997)/(1-np.clip(p, .003, .997))); f = lambda d: fit(st, [(int(a), float(b), c) for a, b, c in zip(n, 1/(1+np.exp(-(lo+d))), w)])
    a, b = -2., 2.
    for _ in range(18): c = (a+b)/2; a, b = (c, b) if f(c).ppf(U).mean() < mean else (a, c)
    return f((a+b)/2), (a+b)/2

def player(p, model):
    """-> (changed copy, lines outside before, lines, miss of the rebuilt average)"""
    D, M, us = {}, {}, model["usage"]
    for s, m in p["stats"].items():
        R = [r for r in p["props"] if r[0] == s and r[4] is not None]
        if R:
            L = [(r[1], (r[4]+r[5])/2, 1/(r[5]-r[4]+.01)) for r in R]; M[s] = [(r[1], r[4], r[5]) for r in R]; D[s] = moved(s, L, m)[0] if s in (p.get("books") or {}) else fit(s, L)
        elif s == "rec": D[s] = Negbin(m, us["catch_r"])
        elif s in YARDS: D[s] = fit(s, [(max(2, round(p.get("med", {}).get(s) or m*.85)), .5, 1)])
        elif s != "ints": D[s] = fit(s, [(1, 1-np.exp(-max(m, .002)), 1)])
    (a, x), (b, y) = simulate(p["pos"], D, model), simulate(p["pos"], D, model, market=M); q = dict(p); big = 0; n = 0
    for s, L in M.items():
        for l in uncross(L): n += 1; X = D[s].ppf(U) if s in D else None; v = None if X is None else (X >= l[0]-(.5 if s in YARDS else 0)).mean(); big += v is not None and not l[1]-3e-4 <= v <= l[2]+3e-4
    q["q"] = {k: [int(v) for v in np.maximum.accumulate(np.array(p["q"][k])+np.round(10*(quantiles(b[k])-quantiles(a[k]))))] for k in p["q"]}
    q["m"] = {k: round(p["m"][k]+float(b[k].mean()-a[k].mean()), 2) for k in p["m"]}; mv0, mv1, bn0, bn1 = x.pop("move"), y.pop("move"), x.pop("bonus"), y.pop("bonus"); ch = y.pop("chance"); x.pop("chance")
    q["stats"] = {k: round(v+y[k][0]-x[k][0], 2) if k in y else v for k, v in p["stats"].items()}
    if "med" in p: q["med"] = {k: round(v+y[k][1]-x[k][1], 1) if k in y else v for k, v in p["med"].items()}
    if isinstance(p.get("mv"), dict): q["mv"] = {k: [round(c+(e-d), 2) for c, d, e in zip(v, mv0[k], mv1[k])] if k in mv0 and k in mv1 and len(v) == len(mv0[k]) else v for k, v in p["mv"].items()}
    if isinstance(p.get("bn"), dict): q["bn"] = {k: round(min(max(v+bn1.get(k, 0)-bn0.get(k, 0), 0), 1), 3) for k, v in p["bn"].items()}
    q["props"] = [[r[0], r[1], round(100*ch.get(r[0], {}).get(r[1], r[2]/100), 1), *r[3:]] for r in p["props"]]
    f = "p4" if p["pos"] == "QB" else "half"; return q, int(big), n, float(a[f].mean()-p["m"][f]), q["m"][f]-p["m"][f]

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); path = f"data/projections/{sys.argv[1]}-{int(sys.argv[2]):02d}.json"; d = json.load(open(path)); model = json.load(open("data/model.json"))
    if d.get("limits"): sys.exit("Already done.")
    T = []
    for i, p in enumerate(d["players"]):
        if "Kalshi" in p.get("book", "") and p.get("props"): r = player(p, model); d["players"][i] = r[0]; T.append((p["name"], *r[1:]))
    d["limits"] = 1; print(len(T), "players;", sum(t[1] for t in T), "of", sum(t[2] for t in T), "lines were outside; rebuilt averages off by", round(float(np.mean([abs(t[3]) for t in T])), 3), "points on average, most", round(max(abs(t[3]) for t in T), 2), "; averages moved", round(float(np.mean([abs(t[4]) for t in T])), 3), "most", max(T, key=lambda t: abs(t[4])))
    json.dump(d, open(path, "w"), separators=(",", ":"))
