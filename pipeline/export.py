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

def blanks(snaps, A):
    """Who took an offensive snap without leaving a box score: he scored zero. A set of (season, week, name key). A teammate whose name ends the same way and a box score means the two files may spell one man two ways, so he is left out."""
    if snaps is None: return set()
    box = {(r.season, r.week, r.key) for r in A.itertuples()}; on = {(r.season, r.week, r.team) for r in A.itertuples()}; fam = {(r.season, r.week, r.team, r.key[-5:]) for r in A.itertuples()}
    return {(r.season, r.week, key(r.player)) for r in snaps[(snaps.game_type=="REG")&(snaps.offense_snaps>0)].itertuples() if (r.season, r.week, key(r.player)) not in box and (r.season, r.week, r.team) in on and (r.season, r.week, r.team, key(r.player)[-5:]) not in fam}

def accuracy(files, A, out, snaps=None):
    idx = {}; zero = blanks(snaps, A)
    for r in A.itertuples(): idx[(r.season, r.week, r.key, r.position)] = r
    rows = []; cur = {}; SM = {f[-9:-5]: json.load(open(f)) for f in glob.glob("data/sleeper_miss/*.json")}      # Sleeper's misses by season and week
    for f in sorted(files):
        d = json.load(open(f)); s, w = d["season"], d["week"]
        B = [p for p in d["players"] if "Sportsbooks" in p.get("book","")]; K = [p for p in d["players"] if "Kalshi" in p.get("book","") and "Sportsbooks" not in p["book"]]
        who = lambda p: (key(p["name"]), p["pos"], p["team"]); done = {who(p) for p in B+K}      # a man filed under two ids is graded once
        for src, L in ((3, B), (2, K), (1, [p for p in d["players"] if p["src"]=="proj" and who(p) not in done]), (4, [p for p in d["players"] if p["src"]=="kd"])):
            for p in L:
                a = idx.get((s, w, "dst"+p["team"] if p["pos"]=="DST" else key(p["name"]), p["pos"]))
                if a is None and (src not in (1, 2, 3) or (s, w, key(p["name"])) not in zero): continue
                g = {}
                for k, q in p["q"].items():
                    y = 0. if a is None else float(getattr(a, FM[k])); g[k] = [round(p["m"][k],1), round(np.interp(.1,LEVELS,q)/10,1), round(np.interp(.9,LEVELS,q)/10,1), round(pit(q,y),3), round(y,1), round(crps(q,y),2), round(spread(q),1)]      # the spread is part of the yardstick for Z
                rows.append([s, w, p["name"], p["pos"], src, 1, SM.get(str(s), {}).get(str(w), {}).get(p["id"]) if src in (2, 3) else None, g]+([round(abs((0. if a is None else float(a.half))-p["alt"]), 1)] if src in (2, 3) and "alt" in p else []))      # last: how far off the stats alone were
    json.dump(rows, open(out,"w"), separators=(",",":")); return rows

def misses(path, files, done, A, fetch, snaps=None):
    """How far off Sleeper's own projections were, once per finished week, for the comparison on the Accuracy tab: week -> id -> miss in half PPR. The projections themselves aren't kept."""
    from sources import sleeper_points
    have = json.load(open(path)) if os.path.exists(path) else {}; idx = {(r.week, r.key, r.position): r.half for r in A[A.season==done["season"]].itertuples()}; idx |= {(w, k, p): 0. for s, w, k in blanks(snaps, A) if s == done["season"] for p in ("QB","RB","WR","TE")}
    for f in sorted(files):
        d = json.load(open(f)); w = str(d["week"])
        if w in have or w not in done["wk"]: continue
        P = sleeper_points(fetch(d["season"], d["week"])); L = {p["id"]: p for p in d["players"] if p["pos"] in ("QB","RB","WR","TE")}
        have[w] = {i: round(abs(float(idx[(int(w), key(p["name"]), p["pos"])])-P[i]), 1) for i, p in L.items() if i in P and (int(w), key(p["name"]), p["pos"]) in idx}
        os.makedirs(os.path.dirname(path), exist_ok=True); json.dump(have, open(path, "w"), separators=(",",":"))
    return {w: len(v) for w, v in have.items()}

def current(path, model, out, G, A=None, lines=None):
    d = json.load(open(path))
    if A is not None:                                     # final box scores for games already played
        idx = {(r.key, r.position): r for r in A[(A.season==d["season"])&(A.week==d["week"])].itertuples()}; done = {r.team for r in idx.values()}
        for p in d["players"]:
            a = idx.get(("dst"+p["team"] if p["pos"]=="DST" else key(p["name"]), p["pos"]))
            if p.get("final") and p["team"] in done: p["act"] = {k: round(float(getattr(a, FM[k])), 2) if a is not None else 0 for k in p["q"]}
            if "act" in p and a is not None and (x := (lines or {}).get((p["team"], p["pos"]))): p["line"] = x      # the stat line, so the app can score it under the league's rules
    d["games"] = [dict(a=x.away_team, h=x.home_team, sp=None if pd.isna(x.spread_line) else x.spread_line, tot=None if pd.isna(x.total_line) else x.total_line) for x in G[(G.season==d["season"])&(G.week==d["week"])].itertuples()]
    d["levels"] = [round(float(x),3) for x in LEVELS]; json.dump(d, open(out,"w"), separators=(",",":"))
    json.dump(dict(slots=model["slots"], cross=[[round(v,3) for v in r] for r in model["cross"]], games=model["cross_games"], within=model["within"]), open(os.path.join(os.path.dirname(out),"model.json"),"w"), separators=(",",":"))

def spread(q):
    """Standard deviation of a forecast stored as 101 quantiles x10."""
    y = np.interp((np.arange(400)+.5)/400, LEVELS, np.array(q, float)/10); return float(y.std())

def weeks(files, A, snaps, G, out):
    """Every finished week's locked forecasts in short form, for the League tab: who the best lineup was, going by what was known at kickoff.
    pl: id -> [name, pos]; ko: week -> team -> kickoff; vw: week -> earlier kickoff -> id -> [points, step, spread] as in views.py; wk: week -> id -> [team, opp, slot, played, averages by scoring, spreads by scoring, average interceptions, average fumbles lost, average passing, rushing and receiving yards and touchdowns, th for kickers and defenses (kdst.py)]"""
    pl, wk, season, rec, kos, vw, D = {}, {}, None, {}, {}, {}, [json.load(open(f)) for f in sorted(files)]
    for d in D:
        for p in d["players"]:
            if (p.get("stats") or {}).get("rec") is not None: rec.setdefault(p["id"], []).append(p["stats"]["rec"])
    for d in D:
        s, w = d["season"], d["week"]; g = G[(G.season==s)&(G.week==w)&(G.game_type=="REG")]; season = s
        a = A[(A.season==s)&(A.week==w)]
        if g.empty or g.home_score.isna().any() or not {p["team"] for p in d["players"]} <= set(a.team): continue      # not over yet, or box scores still missing
        box = {(r.key, r.position) for r in a.itertuples()}; on = set()
        if snaps is not None: x = snaps[(snaps.week==w)&(snaps.offense_snaps>0)]; on = {key(n) for n in x.player}
        T = wk[w] = {}; kos[w] = {p["team"]: p["ko"] for p in d["players"]}; f = f"data/views/{s}-{w:02d}.json"; V = json.load(open(f)) if os.path.exists(f) else {}
        for p in d["players"]:
            k = "dst"+p["team"] if p["pos"]=="DST" else key(p["name"]); st = p.get("stats") or {}
            F = {"QB":["p4","p6"],"K":["all"],"DST":["all"]}.get(p["pos"], ["std","half","ppr"]); c = st.get("rec")
            if c is None: c = np.mean(rec.get(p["id"]) or [2.5])                      # a few archived forecasts exist in half PPR only: add or take away his usual catches
            m = [p["m"].get(x, p["m"].get("half", 0)+{"std":-.5,"ppr":.5}.get(x, 0)*c) for x in F]
            pl[p["id"]] = [p["name"], p["pos"]]
            T[p["id"]] = [p["team"], p["opp"], p.get("slot") or 1, int(p["pos"]=="DST" or k in on or (k, p["pos"]) in box), [round(float(v),2) for v in m], [round(spread(p["q"].get(x) or p["q"]["half"]),2) for x in F],
                          None if st.get("ints") is None else round(st["ints"],2), None if st.get("fum") is None else round(st["fum"],3), None if "pass_yds" not in st and "rec_yds" not in st else [round(st.get(x) or 0) for x in ("pass_yds","rush_yds","rec_yds")]+[round(st.get("tds") or 0, 2)]]+([p["th"]] if p.get("th") else [])
        depth = {}
        for i in sorted(T, key=lambda i: (not T[i][3], T[i][2])): g = (T[i][0], pl[i][1]); depth[g] = T[i][2] = depth.get(g, 0)+1      # a late scratch gives up his depth spot to the next man
        near = lambda i, v: T[i][3] and abs((T[i][4]+[0,0])[{"QB":0,"K":0,"DST":0}.get(pl[i][1], 1)]-v[0]) < .15      # left out: the kickoff forecast says the same
        vw[w], open_ = {}, set()                          # once a player has a stored view, every later one is stored too, so the app never falls back to a stale one
        for t, L in sorted(V.items()):
            x = {i: v for i, v in L.items() if i in T and (i in open_ or not near(i, v))}
            x.update({i: [0,0,0] for i in open_-set(L) if not T[i][3] and pd.Timestamp(kos[w][T[i][0]])-pd.Timestamp(t) >= pd.Timedelta(hours=3)})      # gone from the odds and never played: ruled out by then
            open_ |= set(x)
            if x: vw[w][t] = x
    json.dump(dict(season=season, pl=pl, wk=wk, ko=kos, vw=vw), open(out,"w"), separators=(",",":")); return wk
