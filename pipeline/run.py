"""Scheduled job: read the odds, rebuild this week's projections, grade finished games, write the site data."""
import glob, os, sys, json, subprocess, traceback
import pandas as pd
import sources as S
from common import actuals, key, team
from project import Roster, base, schedule, from_props, hours, merge, utc
import export, usage, projected, propline, state, views, xfp, breakdown, kdst, health, skill
from ladders import LEVELS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); os.chdir(ROOT)
FULL = {"ARI":"Arizona Cardinals","ATL":"Atlanta Falcons","BAL":"Baltimore Ravens","BUF":"Buffalo Bills","CAR":"Carolina Panthers","CHI":"Chicago Bears","CIN":"Cincinnati Bengals","CLE":"Cleveland Browns","DAL":"Dallas Cowboys","DEN":"Denver Broncos","DET":"Detroit Lions","GB":"Green Bay Packers","HOU":"Houston Texans","IND":"Indianapolis Colts","JAX":"Jacksonville Jaguars","KC":"Kansas City Chiefs","LV":"Las Vegas Raiders","LAC":"Los Angeles Chargers","LA":"Los Angeles Rams","MIA":"Miami Dolphins","MIN":"Minnesota Vikings","NE":"New England Patriots","NO":"New Orleans Saints","NYG":"New York Giants","NYJ":"New York Jets","PHI":"Philadelphia Eagles","PIT":"Pittsburgh Steelers","SEA":"Seattle Seahawks","SF":"San Francisco 49ers","TB":"Tampa Bay Buccaneers","TEN":"Tennessee Titans","WAS":"Washington Commanders"}

NAMES = {v: t for t, v in FULL.items()}

def attempt(name, f, log, default=None):
    try: r = f(); log[name] = "ok"; return r
    except Exception as e: traceback.print_exc(); log[name] = f"failed: {type(e).__name__} {e}"[:200]; return default

def output(x):
    f = os.environ.get("GITHUB_OUTPUT")
    if f: open(f, "a").write(x+"\n")

def week_end(ko):
    """When the app moves on from a week with these kickoffs: midnight Eastern as Monday turns into Tuesday, or 3.5 hours after its last kickoff if that is later (a Monday game after 8:30, or one moved to Tuesday)."""
    f = min(ko).tz_convert("America/New_York").normalize(); return max(f+pd.DateOffset(days=(1-f.weekday()) % 7 or 7), max(ko)+pd.Timedelta(hours=3.5)).tz_convert("UTC")

def in_season(g, ko, now):
    """(season, week) from a week before the opener until two days after the last regular-season game, else None."""
    x = g.assign(ko=ko); x = x[x.ko > now-pd.Timedelta(days=9)]; W = sorted((week_end(list(d.ko)), min(d.ko), s, w) for (s, w), d in x.groupby(["season","week"])); nxt = [w for w in W if w[0] > now]
    if nxt and nxt[0][1] < now+pd.Timedelta(days=7): return int(nxt[0][2]), int(nxt[0][3])
    last = x[(x.ko <= now) & (x.ko > now-pd.Timedelta(hours=48))]
    if last.empty: return None
    r = last.sort_values(["season","week"]).iloc[-1]; return int(r.season), int(r.week)

def coverage(quotes, sched):
    c = {}
    for q in quotes: c.setdefault(tuple(sorted((q["away"], q["home"]))), {}).setdefault(q["stat"], set()).add(key(q["player"]))
    return {"-".join(g): {s: len(c.get(g, {}).get(s, ())) for s in ("pass_yds","pass_tds","rush_yds","rec_yds","rec","tds")} for g in {tuple(sorted((t, s["opp"]))) for t, s in sched.items()}}

def main():
    now, log = utc(), {}; model = json.load(open("data/model.json"))
    G = S.csv(f"{S.NFLVERSE}/schedules/games.csv"); g = G[G.game_type=="REG"].copy()
    ko = pd.to_datetime(g.gameday+" "+g.gametime.fillna("13:00")).dt.tz_localize("America/New_York").dt.tz_convert("UTC")
    sel = in_season(g, ko, pd.Timestamp.now("UTC"))
    if not sel: print("Off season: nothing to do."); output("skip=1"); return
    season, week = sel; sched = schedule(G, season, week); keep = state.load(season, week, sched, now) or os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"      # runs started by hand are always committed
    W = S.csv(f"{S.NFLVERSE}/rosters/roster_{season}.csv"); R = Roster(W); pk = (os.environ.get("PROPLINE_KEY") or "").strip(); q, market, detail, trace = [], {}, {}, {}
    raw = attempt("propline", lambda: propline.fetch(pk, log), log) if pk else log.update(propline="no key") or None
    if raw:                                               # both from the same request: the exchange gives the shape, the sportsbooks pull its level
        up = [e for e in raw if not propline.started(e, now)]; X = propline.exchange(up, NAMES); market = {k: v[2] for k, v in X.items()}; books = propline.quotes(up, NAMES, detail, now)
        q = [x for x in propline.rows(X)+books if sched.get(x["away"], {}).get("opp") == x["home"]]; log["exchange_lines"], log["sportsbook_lines"] = len(q)-len(books), len(books); log["players_by_stat"] = {s: len({key(x["player"]) for x in q if x["stat"] == s}) for s in sorted({x["stat"] for x in q})}
    cov = coverage(q, sched); DF = attempt("sleeper_players", lambda: health.daily(now), log); st = {}
    if DF:                                                # who is hurt and who moves up: Sleeper's file once a day, PropLine's news in between
        nw = (attempt("propline_injuries", lambda: health.news(pk, log, [x["ko"] for x in sched.values()], now), log) if pk else None) or ([], [], []); st, why = health.status(DF, *nw, health.ids(DF["p"], W), {t: x["ko"] for t, x in sched.items()}); dc = health.depth(DF, st)
        health.save(st, dc, now); log["injuries_changed_since_daily"] = {k: sum(v == k for v in why.values()) for k in sorted(set(why.values()))}; log["moved_up"] = sum(len(v) > 2 for v in dc.values())
    box = attempt("box_scores", lambda: S.box_scores(season), log); form = usage.form(box, season, week, model) if box is not None else None
    who = {str(int(i)): (n, p) for i, n, p in zip(W.sleeper_id, W.full_name, W.position) if pd.notna(i)}
    names = {i: n for i, (n, _) in who.items()}; two = lambda tag, f: pd.concat([S.csv(f"{S.NFLVERSE}/{tag}/{f}_{y}.csv") for y in (season-1, season)]); snaps = attempt("snap_counts", lambda: two("snap_counts", "snap_counts"), log); inj = attempt("practice_reports", lambda: S.csv(f"{S.NFLVERSE}/injuries/injuries_{season}.csv"), log)
    lined = {r["sid"] for x in q if (r := R.find(x["player"], (x["away"], x["home"])))}
    def lasso(): people = S.csv(f"{S.NFLVERSE}/players/players.csv"); return projected.averages(json.load(open("data/skill_model.json")), skill.boxes(box, snaps, people), DF, st, G, W, inj, people, season, week, sched, lined)
    av = attempt("lasso", lasso, log) if DF and box is not None and snaps is not None else None; own = projected.own(av) if av else None      # everyone's averages: whole forecasts for those without lines, single stats for the rest
    pr = from_props(q, R, sched, model, now, form, market, detail, trace, own)
    pj = attempt("projected", lambda: projected.forecast(av, DF, W, sched, base, model, now), log, []) if av else []; kd = projected.specialists(DF, st, sched, base, names, FULL) if DF else []      # everyone without lines
    if not q and not pj: sys.exit("No odds and no projections: keeping the last ones.")
    alt = {p["id"]: p["m"].get("half", p["m"].get("p4")) for p in pj}
    for p in pr:
        if p["id"] in alt: p["alt"] = alt[p["id"]]        # what the stats alone said, to compare on the Accuracy tab
    KD = attempt("kicker_defense_stats", lambda: kdst.stats(season, G), log)      # kickers and defenses as stats, so every league's rules can be applied
    qbs = None if box is None else attempt("quarterbacks_faced", lambda: kdst.faced(kdst.record(box, season), pr+[x for x in pj if x["id"] not in {p["id"] for p in pr}], W, {i for i, v in st.items() if v[0] in health.GONE}), log)
    if KD is not None: log["kickers_and_defenses"] = attempt("kicker_defense", lambda: kdst.apply(kd, KD, G, season, week, kdst.load(), LEVELS, qbs), log)
    have = {p["id"] for p in pr}; path = f"data/projections/{season}-{week:02d}.json"
    covered = {t for g, c in cov.items() if c["rec_yds"] >= 6 for t in g.split("-")}      # his game has fresh lines but he has none: trust the projection, not an old line
    merge(path, season, week, pr+[x for x in pj if x["id"] not in have]+[x for x in kd if x.get("src") == "kd"], sched, now, live=bool(pj) and bool(q), covered=covered)
    attempt("espn_ids", lambda: json.dump({str(int(e)): str(int(s)) for e, s, q in zip(W.espn_id, W.sleeper_id, W.position) if pd.notna(e) and pd.notna(s) and q in ("QB","RB","FB","WR","TE","K")}, open("site/data/espn.json","w"), separators=(",",":")), log)
    attempt("breakdown", lambda: breakdown.update(season, week, trace, json.load(open(path))["players"], now), log)
    attempt("views", lambda: views.update(season, week, json.load(open(path))["players"], sched, now), log)
    if box is not None: print("xfp:", attempt("xfp", lambda: xfp.update(season, box, W, G), log))
    def grade():
        for a, b in ((f"stats_player/stats_player_week_{season}.csv","p"), (f"stats_team/stats_team_week_{season}.csv","t")):
            open(f"/tmp/{b}.csv","wb").write(S.get(f"{S.NFLVERSE}/{a}")[0])
        A = actuals(["/tmp/p.csv"], ["/tmp/t.csv"], G); export.current(path, model, "site/data/current.json", G, A, kdst.lines(KD, season, week) if KD is not None else None)
        now_ = None if snaps is None else snaps[snaps.season == season]; export.weeks(glob.glob(f"data/projections/{season}-*.json"), A, now_, G, "site/data/weeks.json")
        export.accuracy(glob.glob("data/projections/*.json"), A, "site/data/accuracy.json", now_)
        subprocess.run(["node","pipeline/backtest_matchups.js"], check=True)
    export.current(path, model, "site/data/current.json", G); attempt("grading", grade, log);
    json.dump(dict(at=now, week=week, props=len(pr), projected=len(pj), sources=log, coverage=cov), open("site/data/status.json","w"), indent=1)
    print(json.dumps(log, indent=1))
    state.save(season, week, now); output("keep=1" if keep else "keep=0")
    if raw and not q and any(0 < hours(now, x["ko"]) < 36 for x in sched.values()): sys.exit("PropLine answered but no lines were read: the format may have changed.")

if __name__ == "__main__": main()
