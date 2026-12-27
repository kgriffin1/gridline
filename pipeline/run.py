"""Scheduled job: save today's odds, rebuild this week's projections, grade finished games, write the site data."""
import glob, os, sys, json, subprocess, traceback, datetime as dt
import pandas as pd
import sources as S
from common import actuals, key
from project import Roster, schedule, from_props, from_ecr, merge, utc, fp_ranks
import export, usage, propline
from build_history import catch_up

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); os.chdir(ROOT)
FULL = {"ARI":"Arizona Cardinals","ATL":"Atlanta Falcons","BAL":"Baltimore Ravens","BUF":"Buffalo Bills","CAR":"Carolina Panthers","CHI":"Chicago Bears","CIN":"Cincinnati Bengals","CLE":"Cleveland Browns","DAL":"Dallas Cowboys","DEN":"Denver Broncos","DET":"Detroit Lions","GB":"Green Bay Packers","HOU":"Houston Texans","IND":"Indianapolis Colts","JAX":"Jacksonville Jaguars","KC":"Kansas City Chiefs","LV":"Las Vegas Raiders","LAC":"Los Angeles Chargers","LA":"Los Angeles Rams","MIA":"Miami Dolphins","MIN":"Minnesota Vikings","NE":"New England Patriots","NO":"New Orleans Saints","NYG":"New York Giants","NYJ":"New York Jets","PHI":"Philadelphia Eagles","PIT":"Pittsburgh Steelers","SEA":"Seattle Seahawks","SF":"San Francisco 49ers","TB":"Tampa Bay Buccaneers","TEN":"Tennessee Titans","WAS":"Washington Commanders"}

def attempt(name, f, log, default=None):
    try: r = f(); log[name] = "ok"; return r
    except Exception as e: traceback.print_exc(); log[name] = f"failed: {type(e).__name__} {e}"[:200]; return default

def coverage(quotes, sched):
    c = {}
    for q in quotes: c.setdefault(tuple(sorted((q["away"], q["home"]))), {}).setdefault(q["stat"], set()).add(key(q["player"]))
    return {"-".join(g): {s: len(c.get(g, {}).get(s, ())) for s in ("pass_yds","pass_tds","rush_yds","rec_yds","rec","tds")} for g in {tuple(sorted((t, s["opp"]))) for t, s in sched.items()}}

def main():
    now, log = utc(), {}; model = json.load(open("data/model.json"))
    G = S.csv(f"{S.NFLVERSE}/schedules/games.csv"); g = G[G.game_type=="REG"].copy()
    ko = pd.to_datetime(g.gameday+" "+g.gametime.fillna("13:00")).dt.tz_localize("America/New_York").dt.tz_convert("UTC")
    nxt = g[ko > pd.Timestamp.now("UTC")-pd.Timedelta(hours=10)]
    if nxt.empty: print("Regular season is over."); return
    season, week = (int(x) for x in nxt.sort_values(["season","week"]).iloc[0][["season","week"]]); sched = schedule(G, season, week)
    R = Roster(S.csv(f"{S.NFLVERSE}/rosters/roster_{season}.csv")); snap = f"data/snapshots/{season}/w{week:02d}/"; stamp = now.replace(":","")
    raw = attempt("kalshi", S.kalshi_raw, log)
    q = []
    if raw:
        S.save(f"{snap}kalshi-{stamp}.json.gz", raw)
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
        books = attempt("propline", lambda: propline.quotes(propline.fetch(pk, games, log), nm), log, []); _probe(pk); log["propline_quotes"] = len(books); log["propline_players_by_stat"] = {s: len({x["player"] for x in books if x["stat"] == s}) for s in sorted({x["stat"] for x in books})}; log["propline_players"] = len({x["player"] for x in books}); q += books
    ecr = attempt("rankings", lambda: S.csv(S.ECR), log)
    if ecr is not None:
        ecr["pos"] = ecr.page_pos; ecr.to_csv(_mk(f"{snap}rankings-{now[:10]}.csv.gz"), index=False)
    if not q and ecr is None: sys.exit("No odds and no rankings: keeping the last projections.")
    box = attempt("box_scores", lambda: S.box_scores(season), log); form = usage.form(box, season, week, model) if box is not None else None
    pub = attempt("published_stats", lambda: usage.published(S.csv(S.PUBLISHED), season, week), log, {}); log["published_players"] = len(pub)
    pub = usage.keep_published(f"data/published/{season}-{week:02d}.json", pub, sched, now)
    pr = from_props(q, R, sched, model, now, form, pub); ga = from_ecr(ecr, R, sched, model, now) if ecr is not None else []
    have = {p["id"] for p in pr}; path = f"data/projections/{season}-{week:02d}.json"
    merge(path, season, week, pr+[x for x in ga if x["id"] not in have], sched, now, live=ecr is not None and bool(q), gamma_all=ga, fp=fp_ranks(ecr, R, sched) if ecr is not None else None,
          covered={t for g, c in coverage(q, sched).items() if c["rec_yds"] >= 6 for t in g.split("-")})      # his game has fresh lines but he has none: trust the rankings, not an old line
    attempt("sleeper_status", lambda: S.sleeper_status("site/data/sleeper.json", sched), log)
    attempt("history", lambda: print("rebuilt", catch_up(season, week, G, model, box)), log)
    def grade():
        for a, b in ((f"stats_player/stats_player_week_{season}.csv","p"), (f"stats_team/stats_team_week_{season}.csv","t")):
            open(f"/tmp/{b}.csv","wb").write(S.get(f"{S.NFLVERSE}/{a}")[0])
        A = actuals(["/tmp/p.csv"], ["/tmp/t.csv"], G); export.current(path, model, "site/data/current.json", G, A); export.accuracy(glob.glob("data/projections/*.json"), A, "site/data/accuracy.json")
        subprocess.run(["node","pipeline/backtest_matchups.js"], check=True)
    export.current(path, model, "site/data/current.json", G); attempt("grading", grade, log);
    json.dump(dict(at=now, week=week, props=len(pr), rankings=len(ga), sources=log, coverage=cov), open("site/data/status.json","w"), indent=1)
    print(json.dumps(log, indent=1))
    if raw and not log.get("kalshi_quotes"): sys.exit("Kalshi answered but no quotes were read: the format may have changed. The raw file is saved.")

def _probe(pk):
    import urllib.request, collections
    B = collections.Counter(); K = collections.defaultdict(collections.Counter); f = propline.call
    def rep(path):
        old = propline.BASE; propline.BASE = "https://api.prop-line.com/v1"
        try: return f(path, pk, {})
        finally: propline.BASE = old
    for p in ("/books/accuracy?days=120&sport=football_nfl",):
        try:
            r = rep(p); print("ACC", p, {k: r.get(k) for k in ("days","sport","total_props","method")})
            for b in r.get("books", []): print("ACC", b.get("key"), b.get("props"), b.get("skill_bp"), b.get("skill_ci95_bp"), b.get("verdict"), b.get("margin_pct"))
        except Exception as e: print("ACC failed", type(e).__name__, str(e)[:80])

def _mk(p): os.makedirs(os.path.dirname(p), exist_ok=True); return p
if __name__ == "__main__": main()
