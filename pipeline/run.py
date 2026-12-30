"""Scheduled job: save today's odds, rebuild this week's projections, grade finished games, write the site data."""
import glob, os, sys, json, subprocess, traceback, datetime as dt
import pandas as pd
import sources as S
from common import actuals, key
from project import Roster, schedule, from_props, from_ecr, last_weeks, standin, hours, merge, utc, fp_ranks
import export, usage, propline, state, views, xfp, live, breakdown, kdst, gamma_fallback as gf
from ladders import LEVELS
from build_history import catch_up

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); os.chdir(ROOT)
FULL = {"ARI":"Arizona Cardinals","ATL":"Atlanta Falcons","BAL":"Baltimore Ravens","BUF":"Buffalo Bills","CAR":"Carolina Panthers","CHI":"Chicago Bears","CIN":"Cincinnati Bengals","CLE":"Cleveland Browns","DAL":"Dallas Cowboys","DEN":"Denver Broncos","DET":"Detroit Lions","GB":"Green Bay Packers","HOU":"Houston Texans","IND":"Indianapolis Colts","JAX":"Jacksonville Jaguars","KC":"Kansas City Chiefs","LV":"Las Vegas Raiders","LAC":"Los Angeles Chargers","LA":"Los Angeles Rams","MIA":"Miami Dolphins","MIN":"Minnesota Vikings","NE":"New England Patriots","NO":"New Orleans Saints","NYG":"New York Giants","NYJ":"New York Jets","PHI":"Philadelphia Eagles","PIT":"Pittsburgh Steelers","SEA":"Seattle Seahawks","SF":"San Francisco 49ers","TB":"Tampa Bay Buccaneers","TEN":"Tennessee Titans","WAS":"Washington Commanders"}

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
    W = S.csv(f"{S.NFLVERSE}/rosters/roster_{season}.csv"); R = Roster(W); snap = f"data/snapshots/{season}/w{week:02d}/"; stamp = now.replace(":","")
    raw = attempt("kalshi", S.kalshi_raw, log)
    q, market, detail, trace = [], {}, {}, {}
    if raw:
        market = live.quotes(raw)
        if keep: S.save(f"{snap}kalshi-{stamp}.json.gz", raw)
        q = [x for x in S.kalshi_quotes(raw) if sched.get(x["away"], {}).get("opp")==x["home"]]
        log["kalshi_quotes"] = len(q)
    cov = coverage(q, sched); k = os.environ.get("ODDS_API_KEY")
    if k:                                                 # free tier: only games close to kickoff that Kalshi is missing
        soon = pd.Timestamp.now("UTC")+pd.Timedelta(hours=30)
        gaps = [m for m, c in cov.items() if (c["pass_yds"] < 2 or c["rec_yds"] < 6) and pd.Timestamp.now("UTC") < pd.Timestamp(sched[m.split("-")[0]]["ko"]) < soon]
        done = {x.get("id") for f in glob.glob(f"{snap}odds-*.json.gz") for x in __import__("json").load(__import__("gzip").open(f))}
        if gaps:
            def odds():
                nm = {v: t for t, v in FULL.items()}; ev = json.loads(S.get(f"{S.ODDS}/events?apiKey={k}")[0])
                ids = [e["id"] for e in ev if "-".join(sorted((nm.get(e["away_team"],"?"), nm.get(e["home_team"],"?")))) in gaps and e["id"] not in done]
                r, left = S.odds_raw(ids, k); S.save(f"{snap}odds-{stamp}.json.gz", r); log["odds_credits_left"] = left; return S.odds_quotes(r, nm)
            q += attempt("odds_api", odds, log, [])
    pk = (os.environ.get("PROPLINE_KEY") or "").strip()
    if pk:                                                # sportsbook props, blended with Kalshi for games still to be played
        nm = {v: t for t, v in FULL.items()}; inv = {t: v for v, t in nm.items()}; games = {(inv[s["opp"]], inv[t]) for t, s in sched.items() if s["home"] and s["ko"] > now}
        books = attempt("propline", lambda: propline.quotes(propline.fetch(pk, games, log), nm, detail), log, []); log["propline_quotes"] = len(books); log["propline_players_by_stat"] = {s: len({x["player"] for x in books if x["stat"] == s}) for s in sorted({x["stat"] for x in books})}; log["propline_players"] = len({x["player"] for x in books}); q += books
    ecr = attempt("rankings", lambda: S.csv(S.ECR), log); early = ecr is not None and last_weeks(ecr, sched)
    if early: log["rankings"] = "still last week's: using a stand-in"
    if ecr is not None:
        ecr["pos"] = ecr.page_pos
        if keep: ecr.to_csv(_mk(f"{snap}rankings-{now[:10]}.csv.gz"), index=False)
    if not q and ecr is None: sys.exit("No odds and no rankings: keeping the last projections.")
    box = attempt("box_scores", lambda: S.box_scores(season), log); form = usage.form(box, season, week, model) if box is not None else None
    pr = from_props(q, R, sched, model, now, form, market, detail, trace); ga = [] if ecr is None else from_ecr(standin(ecr, W, state.read(f"site/data/outlook/{season}-{week-1:02d}.json")) if early else ecr, R, sched, model, now)
    for x in ga:
        if early: x["old"] = 1
    KD = attempt("kicker_defense_stats", lambda: kdst.stats(season, G), log)      # kickers and defenses as stats, so every league's rules can be applied; the rankings curve stands in if this fails
    qbs = None if box is None else attempt("quarterbacks_faced", lambda: kdst.faced(kdst.record(box, season), pr+[x for x in ga if x["id"] not in {p["id"] for p in pr}], W, {i for i, v in (state.read("site/data/sleeper.json").get("st") or {}).items() if v[0] not in ("Questionable","Probable")}), log)
    if KD is not None: log["kickers_and_defenses"] = attempt("kicker_defense", lambda: kdst.apply(ga, KD, G, season, week, kdst.load(), LEVELS, qbs), log)
    have = {p["id"] for p in pr}; path = f"data/projections/{season}-{week:02d}.json"
    covered = {t for g, c in coverage(q, sched).items() if c["rec_yds"] >= 6 for t in g.split("-")}      # his game has fresh lines but he has none: trust the rankings, not an old line, and mark him down
    alone = [gf.skipped(x, hours(now, x["ko"])) if x["team"] in covered else x for x in ga if x["id"] not in have]
    merge(path, season, week, pr+alone, sched, now, live=ecr is not None and bool(q), gamma_all=[] if early else [x for x in ga if x["src"]=="gamma"], fp=fp_ranks(ecr, R, sched) if ecr is not None and not early else None,
          covered=covered)
    attempt("espn_ids", lambda: json.dump({str(int(e)): str(int(s)) for e, s, q in zip(W.espn_id, W.sleeper_id, W.position) if pd.notna(e) and pd.notna(s) and q in ("QB","RB","FB","WR","TE","K")}, open("site/data/espn.json","w"), separators=(",",":")), log)
    attempt("breakdown", lambda: breakdown.update(season, week, trace, json.load(open(path))["players"], now), log)
    attempt("views", lambda: views.update(season, week, json.load(open(path))["players"], sched, now), log)
    attempt("sleeper_status", lambda: S.sleeper_status("site/data/sleeper.json", season, week), log)
    attempt("depth_charts", lambda: S.depth_charts("site/data/depth.json"), log)
    if box is not None: print("xfp:", attempt("xfp", lambda: xfp.update(season, box, W, G), log))
    rebuilt = attempt("history", lambda: catch_up(season, week, G, model, box), log); print("rebuilt", rebuilt); keep = keep or bool(rebuilt)
    def grade():
        for a, b in ((f"stats_player/stats_player_week_{season}.csv","p"), (f"stats_team/stats_team_week_{season}.csv","t")):
            open(f"/tmp/{b}.csv","wb").write(S.get(f"{S.NFLVERSE}/{a}")[0])
        A = actuals(["/tmp/p.csv"], ["/tmp/t.csv"], G); export.current(path, model, "site/data/current.json", G, A, kdst.lines(KD, season, week) if KD is not None else None)
        snaps = attempt("snap_counts", lambda: S.csv(f"{S.NFLVERSE}/snap_counts/snap_counts_{season}.csv"), log); export.weeks(glob.glob(f"data/projections/{season}-*.json"), A, snaps, G, "site/data/weeks.json")
        attempt("sleeper_misses", lambda: export.misses(f"data/sleeper_miss/{season}.json", glob.glob(f"data/projections/{season}-*.json"), json.load(open("site/data/weeks.json")), A, S.sleeper_week), log); export.accuracy(glob.glob("data/projections/*.json"), A, "site/data/accuracy.json")
        subprocess.run(["node","pipeline/backtest_matchups.js"], check=True)
    export.current(path, model, "site/data/current.json", G); attempt("grading", grade, log);
    json.dump(dict(at=now, week=week, props=len(pr), rankings=len(ga), sources=log, coverage=cov), open("site/data/status.json","w"), indent=1)
    print(json.dumps(log, indent=1))
    state.save(season, week, now); output("keep=1" if keep else "keep=0")
    if raw and not log.get("kalshi_quotes") and any(0 < hours(now, x["ko"]) < 36 for x in sched.values()): sys.exit("Kalshi answered but no quotes were read: the format may have changed. The raw file is saved.")

def _mk(p): os.makedirs(os.path.dirname(p), exist_ok=True); return p
if __name__ == "__main__": main()
