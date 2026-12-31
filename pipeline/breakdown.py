"""What each source said about a stat and how that became the forecast. The app loads it one player at a time, when a stat on his page is tapped.
Kept in the state folder between runs and written to site/data/src only for the deployment, never committed: PropLine's prices may be shown, not published as a dataset."""
import json, os, shutil
import numpy as np
from ladders import fit
from propline import share

U = (np.arange(400)+.5)/400
KEEP, OUT = "state/breakdown.json", "site/data/src"
avg = lambda st, L: round(float(fit(st, L).ppf(U).mean()), 2) if L else None
pct = lambda p: None if p is None else round(100*float(p), 1)

def stat(st, K, B, market, books, chance, final, est, curve=None):
    """K, B: the lines that went in, [(line, chance, weight)] from Kalshi and from the books together; market: every Kalshi quote; books: propline.quotes detail; est: the stat had no usable market;
    curve: the finished curve, from ladders.shape."""
    from ladders import blend
    q = [x for x in market if x[1] > 0 or 0 < x[2] < 1]; used = {n for n, _, _ in K}; near = [x for x in q if x[0] in used] or q; k = None
    if near: m = min(near, key=lambda x: abs((x[1]+(x[2] or 1))/2-.5)); k = dict(n=m[0], b=m[1], a=m[2] or 1, used=len(K), all=len(q), avg=avg(st, K), why="" if K else "Too wide, or nothing near even money")
    tot = sum(share(b) for b, e in books.items() if e["ps"]) or 1; rows = []
    for b, e in books.items(): rows.append(dict(b=b, n=e["n"], o=e["o"], u=e["u"], p=pct(e["p"]), avg=avg(st, [(n, p, 1) for n, p in e["ps"].items()]), w=pct(share(b)/tot) if e["ps"] else 0, lines=len(e["ps"]), why=e["why"], also=e["also"]))
    rows.sort(key=lambda r: (-r["w"], r["b"])); kp, bp = {n: p for n, p, _ in K}, {n: p for n, p, _ in B}; cnt = {n: sum(n in e["ps"] for e in books.values()) for n in bp}
    return dict(k=k, b=rows, est=int(est), step=[avg(st, K), avg(st, B), None if est else avg(st, blend(K, B)), final], by=[[n, pct(kp.get(n)), pct(bp.get(n)), cnt.get(n, 0), pct(chance.get(n))] for n in sorted({*kp, *bp})], **({"c": curve} if curve and not est else {}))

def update(season, week, new, players, now):
    """new: {player id: {stat: ...}} from this run. A game that has started keeps what was read last before kickoff."""
    try: old = json.load(open(KEEP))
    except Exception: old = {}
    P = old.get("p", {}) if (old.get("season"), old.get("week")) == (season, week) else {}; ko = {p["id"]: p["ko"] for p in players if p["src"] == "props"}
    P = {i: v for i, v in P.items() if i in ko}; P.update({i: dict(at=now, s=s) for i, s in new.items() if i in ko and ko[i] > now})
    os.makedirs("state", exist_ok=True); json.dump(dict(season=season, week=week, p=P), open(KEEP, "w"), separators=(",", ":")); shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)
    for i, v in P.items(): json.dump(v, open(f"{OUT}/{i.replace(':', '_')}.json", "w"), separators=(",", ":"))
    return len(P)
