"""Weekly projection files + nflverse results -> the two files the site reads: current.json and accuracy.json."""
import json, glob, os
import numpy as np, pandas as pd
from common import key
from ladders import LEVELS

def pit(q, x):
    """Percentile of the actual score inside the forecast; ties are split so lumpy scores stay fair."""
    v = np.array(q)/10; return float((np.interp(x-.05, v, LEVELS, left=0, right=1)+np.interp(x+.05, v, LEVELS, left=0, right=1))/2)

def crps(q, x):
    v = np.array(q[1:-1])/10; l = LEVELS[1:-1]; return float(2*np.mean(((x < v)-l)*(v-x)))

FM = {"std":"std","half":"half","ppr":"ppr","p4":"half","p6":"half6","all":"half"}

def accuracy(files, A, out):
    idx = {}
    for r in A.itertuples(): idx[(r.season, r.week, r.key, r.position)] = r
    rows = []; cur = {}
    for f in sorted(files):
        d = json.load(open(f)); s, w = d["season"], d["week"]
        K = [p for p in d["players"] if "Kalshi" in p.get("book","")]; F = [p for p in d["players"] if p["src"]=="props" and "Kalshi" not in p["book"]]; live = {p["id"] for p in F}
        for src, L in ((2, K), (0, F+[p for p in d.get("fanduel", []) if p["id"] not in live]), (1, d.get("gamma_all") or [p for p in d["players"] if p["src"]=="gamma"])):
            used = {p["id"] for p in d["players"] if p["src"]=="gamma"}
            for p in L:
                a = idx.get((s, w, "dst"+p["team"] if p["pos"]=="DST" else key(p["name"]), p["pos"]))
                if a is None: continue
                g = {}
                for k, q in p["q"].items():
                    y = float(getattr(a, FM[k])); g[k] = [round(p["m"][k],1), round(np.interp(.1,LEVELS,q)/10,1), round(np.interp(.9,LEVELS,q)/10,1), round(pit(q,y),3), round(y,1), round(crps(q,y),2)]
                rows.append([s, w, p["name"], p["pos"], src, 1 if src==2 or (src==0 and p["id"] in live) or (src==1 and p["id"] in used) else 0, p.get("yahoo"), g])
    json.dump(rows, open(out,"w"), separators=(",",":")); return rows

def current(path, model, out, G, A=None):
    d = json.load(open(path)); d.pop("gamma_all", None); d.pop("fanduel", None)
    if A is not None:                                     # final box scores for games already played
        idx = {(r.key, r.position): r for r in A[(A.season==d["season"])&(A.week==d["week"])].itertuples()}; done = {r.team for r in idx.values()}
        for p in d["players"]:
            a = idx.get(("dst"+p["team"] if p["pos"]=="DST" else key(p["name"]), p["pos"]))
            if p.get("final") and p["team"] in done: p["act"] = {k: round(float(getattr(a, FM[k])), 2) if a is not None else 0 for k in p["q"]}
    for p in d["players"]: p.pop("yahoo", None); None
    d["games"] = [dict(a=x.away_team, h=x.home_team, sp=None if pd.isna(x.spread_line) else x.spread_line, tot=None if pd.isna(x.total_line) else x.total_line) for x in G[(G.season==d["season"])&(G.week==d["week"])].itertuples()]
    d["levels"] = [round(float(x),3) for x in LEVELS]; json.dump(d, open(out,"w"), separators=(",",":"))
    json.dump(dict(slots=model["slots"], cross=[[round(v,3) for v in r] for r in model["cross"]], games=model["cross_games"], within=model["within"]), open(os.path.join(os.path.dirname(out),"model.json"),"w"), separators=(",",":"))
