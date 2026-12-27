"""What each later game looked like at every earlier kickoff of its week, in short form: data/views/<season>-NN.json, kickoff -> player id -> [points, step, spread].
points and spread are half PPR (4-point passing TDs for quarterbacks); step is half a point per catch, or what 6-point passing TDs add.
Scheduled runs keep it up to date by themselves. Past weeks: python pipeline/views.py 2026 <folder of dated rankings files>"""
import os, sys, json, gzip, glob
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

def rebuild(season, week, G, W, model, box, dated):
    """dated: [(time, file)] rankings, oldest first."""
    import sources as S, usage
    from project import Roster, schedule, from_props, from_ecr
    raw = f"data/history/{season}/v{week:02d}.json.gz"
    if not os.path.exists(raw): return None
    H = json.load(gzip.open(raw, "rt")); sched = schedule(G, season, week); R = Roster(W[W.week==week] if (W.week==week).any() else W); f = path(season, week); V = read(f); pub = read(f"data/published/{season}-{week:02d}.json"); form = usage.form(box, season, week, model); n = {}
    for t in sorted({t for v in H.values() for t in v}):
        rows = [dict(away=g.split("@")[0], home=g.split("@")[1], player=p, stat=s, n=k, p=(b+a)/2, w=1/(a-b+.01), bid=b, ask=a, book="Kalshi") for g, v in H.items() for s, p, k, b, a in v.get(t, [])]
        P = {p["id"]: p for p in from_props(S.centered(rows), R, sched, model, t, form, pub)}; k = len(P); old = [x for x in dated if T(x[0]) <= T(t)]
        if old and T(t)-T(old[-1][0]) < pd.Timedelta(days=4):
            e = pd.read_csv(old[-1][1], low_memory=False); e["pos"] = e.page_pos if "page_pos" in e else e.pos
            for p in from_ecr(e, R, sched, model, t): P.setdefault(p["id"], p)
        V[t] = later(P.values(), t); n[t] = (k, len(V[t]))
    write(f, V); return n

if __name__ == "__main__":
    import sources as S
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); season = int(sys.argv[1]); C = pd.read_csv(sys.argv[2]+"_commits.csv"); C = C[C.season==season].sort_values("t")
    dated = [(t, f"{sys.argv[2]}/{h}.csv") for t, h in zip(C.t, C.h) if os.path.exists(f"{sys.argv[2]}/{h}.csv")]
    G = S.csv(f"{S.NFLVERSE}/schedules/games.csv"); W = S.csv(f"{S.NFLVERSE}/weekly_rosters/roster_weekly_{season}.csv"); model = json.load(open("data/model.json")); box = S.box_scores(season)
    for w in [int(x) for x in sys.argv[3:]] or range(1, 19): print(w, rebuild(season, w, G, W, model, box, dated), flush=True)
