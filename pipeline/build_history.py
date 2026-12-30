"""Rebuilds past weeks from data/history (Kalshi, one hour before kickoff): python pipeline/build_history.py 2026 15
Order of preference per player: Kalshi, then the FanDuel-based archive, then rankings. The other forecasts are kept beside it so all can be graded."""
import sys, os, json
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pandas as pd
import sources as S
import usage
from project import Roster, schedule, from_props, SL_TEAM

VERSION = 9                                               # raise it to rebuild every past week with the current method

def rebuild(season, week, G, W, model, box=None):
    path, hist = f"data/projections/{season}-{week:02d}.json", f"data/history/{season}/w{week:02d}.json"
    if not os.path.exists(hist) or not os.path.exists(path): return None
    d = json.load(open(path)); H = json.load(open(hist)); size = sum(map(len, H.values()))
    if d.get("hist") == size and d.get("ver") == VERSION: return None   # nothing new since the last rebuild
    if not d.get("hist") and any("Kalshi" in p["book"] for p in d["players"]): return None      # forecast live, week 16 of 2026 on: what was locked at each kickoff stands
    sched = schedule(G, season, week); R = Roster(W[W.week==week]); rows = []
    for gid, L in H.items():
        a, h = gid.split("@"); rows += [dict(away=a, home=h, player=p, stat=s, n=n, p=(b+k)/2, w=1/(k-b+.01), bid=b, ask=k, book="Kalshi") for s, p, n, b, k in L]
    K = from_props(S.centered(rows), R, sched, model, "", usage.form(box, season, week, model) if box is not None else None)
    for p in K: p["asof"] = (pd.Timestamp(p["ko"])-pd.Timedelta(hours=1)).strftime("%Y-%m-%dT%H:%MZ"); p.pop("props"); p["final"] = sched[p["team"]]["final"]
    F = {p["id"]: p for p in d.get("fanduel", [])+[p for p in d["players"] if p["book"]=="FanDuel"]}; old = {p["id"]: p for p in d["players"] if p["src"] in ("gamma","kd")}
    blend = {**old, **F, **{p["id"]: p for p in K}}
    for p in d.get("gamma_all", []):                      # players who only ever had a rankings forecast
        if p["id"] not in blend and p["team"] in sched: s = sched[p["team"]]; blend[p["id"]] = dict(p, opp=s["opp"], home=s["home"], ko=s["ko"], src="gamma", book="Expert consensus", asof="", final=s["final"])
    main = lambda p: p["m"].get("half", p["m"].get("p4", p["m"].get("all", 0))); pl = sorted(blend.values(), key=main, reverse=True); c = {}
    for p in pl: k = (p["team"], p["pos"]); c[k] = c.get(k, 0)+1; p["slot"] = c[k]
    d.update(players=pl, fanduel=list(F.values()), hist=size, ver=VERSION); json.dump(d, open(path, "w"), separators=(",", ":")); return len(K), len(F), len(d.get("gamma_all", [])), len(pl)

def catch_up(season, week, G, model, box=None):
    """Called by every scheduled run: folds in any past weeks whose Kalshi history has arrived."""
    todo = [w for w in range(1, week) if os.path.exists(f"data/history/{season}/w{w:02d}.json")]
    if todo: W = S.csv(f"{S.NFLVERSE}/weekly_rosters/roster_weekly_{season}.csv"); return {w: r for w in todo if (r := rebuild(season, w, G, W, model, box))}

if __name__ == "__main__":
    season, last = int(sys.argv[1]), int(sys.argv[2]); G = S.csv(f"{S.NFLVERSE}/schedules/games.csv"); W = S.csv(f"{S.NFLVERSE}/weekly_rosters/roster_weekly_{season}.csv"); model = json.load(open("data/model.json")); box = S.box_scores(season)
    for w in range(1, last+1): print(w, rebuild(season, w, G, W, model, box), flush=True)
