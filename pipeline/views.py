"""What each later game looked like at every earlier kickoff of its week, in short form: data/views/<season>-NN.json, kickoff -> player id -> [points, step, spread].
points and spread are half PPR (4-point passing TDs for quarterbacks); step is half a point per catch, or what 6-point passing TDs add.
Scheduled runs keep it up to date by themselves."""
import os, json
import pandas as pd
from export import spread

def path(season, week): return f"data/views/{season}-{week:02d}.json"
T = lambda s: pd.Timestamp(s)

def windows(kos):
    """Kickoffs that open a new round of lineup decisions: games within an hour of each other count as one."""
    out = []
    for k in sorted(set(kos)):
        if not out or T(k)-T(out[-1]) > pd.Timedelta(hours=1): out.append(k)
    return out

def short(p):
    m, q = p["m"], p["q"]
    a, b, k = (m["p4"], m["p6"]-m["p4"], "p4") if "p4" in m else (m["all"], 0, "all") if "all" in m else (m["half"], (m.get("ppr", m["half"])-m.get("std", m["half"]))/2, "half")
    return [round(a, 2), round(b, 2), round(spread(q[k]), 2)]

def later(players, t): return {p["id"]: short(p) for p in players if T(p["ko"])-T(t) >= pd.Timedelta(hours=3)}

def read(f): return json.load(open(f)) if os.path.exists(f) else {}
def write(f, V): os.makedirs(os.path.dirname(f), exist_ok=True); json.dump(V, open(f, "w"), separators=(",", ":"))

def update(season, week, players, sched, now):
    """Overwrites the view for the next kickoff on every run, so what stays is the last look before it."""
    nxt = [t for t in windows(s["ko"] for s in sched.values()) if t > now]
    if not nxt: return
    f = path(season, week); V = read(f); L = later(players, nxt[0])
    if L: V[nxt[0]] = L; write(f, V)
