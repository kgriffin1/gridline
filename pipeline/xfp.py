"""Expected fantasy points (xFP): what a league-average player would have scored with the same carries, targets and throws.
Built from nflverse play-by-play, following the method ESPN describes for its xFP tables: every opportunity counts as it happened, and its result is replaced by the average result
of plays like it. Catches, receiving yards and interceptions depend on depth of throw, where it went and the target's position; rushing yards on position, direction and situation;
touchdowns on how close to the end zone the ball was handed off or thrown to. Fitted by fit_xfp.py on 2021-2025; the weights are in data/xfp_model.json.
ESPN also uses the number of defenders in the box, which nflverse only publishes after the season; down, distance and field position stand in for it."""
import json, os, sys, io, datetime as dt
import numpy as np, pandas as pd

COLS = """game_id week season_type play_type two_point_attempt two_point_conv_result yardline_100 down ydstogo qb_scramble qb_kneel qb_spike sack pass_attempt rush_attempt complete_pass interception
air_yards pass_location run_location run_gap receiver_player_id passer_player_id rusher_player_id receiving_yards passing_yards rushing_yards pass_touchdown rush_touchdown td_player_id
fumble_lost fumbled_1_player_id lateral_reception lateral_rush""".split()
POS = ("QB","RB","WR","TE")

def spline(x, knots): x = np.asarray(x, float); return [x]+[np.maximum(x-k, 0) for k in knots]

def pass_x(d, pos):
    """Features of a throw. pos: the target's position."""
    a = np.clip(d.air_yards.fillna(0).to_numpy(float), -8, 50)/10; y = d.yardline_100.to_numpy(float); left = np.maximum(y-d.air_yards.fillna(0).to_numpy(float), -10); mid = (d.pass_location == "middle").to_numpy(float)
    ez = (left <= 0).astype(float); near = np.exp(-np.maximum(left, 0)/4); S = spline(a, (0,.5,1,1.5,2,3)); rb, te = (pos == "RB").astype(float), (pos == "TE").astype(float); oth = (~np.isin(pos, POS)).astype(float)
    return np.column_stack([np.ones(len(d)), *S, mid, mid*a, mid*np.maximum(a-1.5, 0), ez, ez*np.maximum(-left, 0)/10, ez*mid, near*(1-ez), np.exp(-y/6), np.minimum(y, 60)/60, rb, te, oth, rb*a, te*a, rb*np.maximum(a-.5, 0), rb*mid])

def rtd_x(d, pos):
    """Will this throw be a touchdown? Mostly how far short of the goal line it was aimed."""
    a = d.air_yards.fillna(0).to_numpy(float); y = d.yardline_100.to_numpy(float); left = np.maximum(y-a, -10); mid = (d.pass_location == "middle").to_numpy(float); ez = (left <= 0).astype(float); l = np.log1p(np.maximum(left, 0)); rb, te = (pos == "RB").astype(float), (pos == "TE").astype(float)
    return np.column_stack([np.ones(len(d)), ez, *spline(l, (1,2,3)), ez*np.maximum(-left, 0)/10, ez*mid, (1-ez)*mid, ez*np.clip(a, 0, 50)/10, (1-ez)*np.clip(a, -5, 50)/10, ez*np.exp(-y/4), rb, te, (1-ez)*rb*np.exp(-y/10), ez*rb])

def rush_x(d, pos):
    y = d.yardline_100.to_numpy(float); wr = np.isin(pos, ("WR","TE")).astype(float); qb = (pos == "QB").astype(float); sc = d.qb_scramble.fillna(0).to_numpy(float); side = d.run_location.isin(["left","right"]).to_numpy(float); end = (d.run_gap == "end").to_numpy(float); grd = (d.run_gap == "guard").to_numpy(float)
    tg = np.clip(d.ydstogo.fillna(10).to_numpy(float), 1, 20); dn = d.down.fillna(1).to_numpy(float); short = (tg <= 2).astype(float); long3 = ((dn >= 3)&(tg >= 7)).astype(float)
    return np.column_stack([np.ones(len(d)), np.minimum(y, 10)/10, np.minimum(y, 30)/30, np.minimum(y, 80)/80, side, end, grd, short, short*(dn >= 3), long3, (dn == 2)*1., tg/10, wr, qb, qb*sc, qb*(1-sc)*short, qb*sc*np.minimum(y, 20)/20, wr*end])

def rutd_x(d, pos):
    y = d.yardline_100.to_numpy(float); wr = np.isin(pos, ("WR","TE")).astype(float); qb = (pos == "QB").astype(float); sc = d.qb_scramble.fillna(0).to_numpy(float); l = np.log(np.maximum(y, 1))
    return np.column_stack([np.ones(len(d)), *spline(l, (.69,1.1,1.6,2.3,3)), qb*(1-sc), qb*(1-sc)*l, qb*sc, qb*sc*l, wr, wr*l])

logit = lambda z: 1/(1+np.exp(-np.clip(z, -30, 30)))

def tidy(p):
    """Play-by-play -> (throws, runs), real plays only: no penalties that wiped the play out, no two-point tries."""
    p = p[(p.season_type == "REG")&(p.play_type.isin(["pass","run","qb_kneel","qb_spike"]))&(p.two_point_attempt.fillna(0) == 0)]
    return p[(p.pass_attempt == 1)&(p.sack.fillna(0) == 0)&p.passer_player_id.notna()].copy(), p[(p.rush_attempt == 1)&p.rusher_player_id.notna()].copy()

def score(p, pos, m):
    """Adds the expected result to every throw and run. pos: player id -> position."""
    T, R = tidy(p); at = T.receiver_player_id.map(pos).fillna("").to_numpy(str); aimed = (T.receiver_player_id.notna()&T.air_yards.notna()).to_numpy(); X = pass_x(T, at); f = lambda k, x: x@np.array(m[k])
    T["xrec"], T["xint"] = np.where(aimed, logit(f("rec", X)), 0), np.where(aimed, logit(f("int", X)), m["int_other"]); T["xyds"] = np.where(aimed, np.clip(f("yds", X), 0, T.yardline_100), 0); T["xtd"] = np.where(aimed, logit(f("rtd", rtd_x(T, at))), 0)
    un = T.receiver_player_id.notna().to_numpy()&~aimed; T.loc[un, "xrec"], T.loc[un, "xyds"], T.loc[un, "xtd"] = m["blank"]      # a target whose depth wasn't charted
    rp = R.rusher_player_id.map(pos).fillna("RB").to_numpy(str); kn = (R.qb_kneel.fillna(0) == 1).to_numpy(); R["xyds"] = np.where(kn, -1., np.clip(f("ryd", rush_x(R, rp)), -1, R.yardline_100)); R["xtd"] = np.where(kn, 0, logit(f("rutd", rutd_x(R, rp))))
    return T, R

VERSION = 6
BOX = dict(rec="receptions", ry="receiving_yards", rt="receiving_tds", uy="rushing_yards", ut="rushing_tds", cmp="completions", py="passing_yards", pt="passing_tds", int="passing_interceptions", fl="fumbles_lost_total", fa="fumbles_total", fp="passing_first_downs", fu="rushing_first_downs", fr="receiving_first_downs", st="special_teams_tds")
BIG = dict(c100=("receiving_yards",100,200), c200=("receiving_yards",200,1e9), r100=("rushing_yards",100,200), r200=("rushing_yards",200,1e9), p300=("passing_yards",300,400), p400=("passing_yards",400,1e9))

def table(p, box, roster, season, m, least=8):
    """One row per player: games, chances (targets, carries, throws), expected results (x) and real ones (a), as stats rather than points so the app can score them for any league."""
    b = box[(box.season == season)&(box.season_type == "REG")].copy(); b["pos"] = b.position.replace({"FB":"RB","HB":"RB"}); done = set(zip(p.week, p.game_id.str.split("_").str[2]))|set(zip(p.week, p.game_id.str.split("_").str[3]))
    b = b[[t in done for t in zip(b.week, b.team)]]; have = set(zip(b.week, b.team)); wk = p.game_id.str.split("_"); p = p[[((w, a) in have) and ((w, h) in have) for w, a, h in zip(p.week, wk.str[2], wk.str[3])]]      # only games that both files hold
    pos = dict(zip(b.player_id, b.pos)); T, R = score(p, pos, m); s = lambda d, k, **c: d.groupby(k).agg(**c)
    D = s(T, "receiver_player_id", tgt=("xrec","size"), rec=("xrec","sum"), ry=("xyds","sum"), rt=("xtd","sum")).join(s(R, "rusher_player_id", car=("xyds","size"), uy=("xyds","sum"), ut=("xtd","sum")), how="outer").join(s(T, "passer_player_id", att=("xint","size"), cmp=("xrec","sum"), py=("xyds","sum"), pt=("xtd","sum"), int=("xint","sum")), how="outer").fillna(0)
    for k, (c, lo, hi) in BIG.items(): b[k] = ((b[c].fillna(0) >= lo)&(b[c].fillna(0) < hi)).astype(int)
    b["two"] = b[["passing_2pt_conversions","rushing_2pt_conversions","receiving_2pt_conversions"]].fillna(0).sum(axis=1); A = b.groupby("player_id").agg(g=("week","nunique"), team=("team","last"), name=("player_display_name","last"), **{k: (c, "sum") for k, c in BOX.items()}, **{k: (k, "sum") for k in (*BIG,"two")})
    ids = {g: str(int(i)) for g, i in zip(roster.gsis_id, roster.sleeper_id) if pd.notna(g) and pd.notna(i)}; out = []
    for i, d in D.iterrows():
        q = pos.get(i)
        if q not in POS or i not in A.index: continue
        a = A.loc[i]; f = m["fum"]; x = {k: float(d[k]) for k in ("rec","ry","rt","uy","ut","cmp","py","pt","int")}; x["two"] = x["rt"]*m["two"][0]+x["ut"]*m["two"][1]+x["pt"]*m["two"][0]
        x["fl"] = (d.att+d.car)*f["qb"] if q == "QB" else d.car*f["carry"]+x["rec"]*f["catch"]
        if .04*x["py"]+4*x["pt"]+.1*(x["uy"]+x["ry"])+6*(x["rt"]+x["ut"])+x["rec"] < least: continue
        out.append(dict(gid=i, id=ids.get(i, "g:"+i), n=a["name"], p=q, t=a.team, g=int(a.g), tgt=int(d.tgt), car=int(d.car), att=int(d.att), x={k: round(v, 2) for k, v in x.items() if round(v, 2)}, a={k: round(float(a[k]), 2) for k in (*BOX, *BIG, "two") if a[k] and pd.notna(a[k])}))
    return out, sorted({int(w) for w in p.week})

OUTLOOK = "site/data/outlook"

def forecast(p, box, roster, season, games, snaps, m, w):
    """Per-game stats for the rest of the season, and how many games each team has left."""
    import ros
    b = box[box.season == season]; T, R = score(p, dict(zip(b.player_id, b.position.replace({"FB":"RB","HB":"RB"}))), m); g = games[(games.season == season)&(games.game_type == "REG")&(games.week <= ros.END)&games.home_score.isna()]
    left = {}; [left.update({t: left.get(t, 0)+1}) for t in [*g.home_team, *g.away_team]]
    M = json.load(open("data/ros_model.json"))
    if w < 3: return {}, left, M["z"]
    prev = ros.last_year(ros.weekly(box, None, None, m["fum"], None, roster, games, season-1)); D = ros.weekly(box, T, R, m["fum"], snaps, roster, games, season); two = lambda d: round((d.get("rt", 0)+d.get("pt", 0))*m["two"][0]+d.get("ut", 0)*m["two"][1], 3)
    # outlook files, for trades: everyone's forecast after each week, so a trade can also be tried as of an earlier week
    sl = {a: str(int(b)) for a, b in zip(roster.gsis_id, roster.sleeper_id) if pd.notna(a) and pd.notna(b)}; reg = games[(games.season == season)&(games.game_type == "REG")]; sch = {}
    for h, a, k in zip(reg.home_team, reg.away_team, reg.week): sch.setdefault(h, {})[int(k)] = a; sch.setdefault(a, {})[int(k)] = h
    PT = np.array([ros.PPR[k] for k in ros.STATS]); got = {(sl.get(i), int(k)): v for i, k, v in zip(D.player_id, D.week, ros.points(D))}; past = []
    for k in range(3, min(w, ros.END-1)+1):
        f = f"{OUTLOOK}/{season}-{k:02d}.json"; o = json.load(open(f)) if k < w and os.path.exists(f) else None
        if o is None:
            F = ros.features(D, k, prev, True); A = ros.predict_all(F, M); tm = D[D.week <= k].sort_values("week").groupby("player_id").team.last(); os.makedirs(OUTLOOK, exist_ok=True)
            o = dict(season=season, after=k, stats=[*ros.STATS, "two"], games=sch, players={sl[i]: [F.pos[i], tm[i], int(F.gone[i]), int(F.g[i]), [round(d.get(s, 0), 2) for s in ros.STATS]+[round(two(d), 3)]] for i, d in A.items() if i in sl})
        if "mx" not in o:                                  # how each opponent left on the schedule changes a forecast, from lines and results up to week k
            o["mx"] = ros.matchups(games, season, k, pd.DataFrame(past, columns=["week","opp","pos","m","y"])); json.dump(o, open(f, "w"), separators=(",",":"))
        past += [(k+1, sch.get(v[1], {}).get(k+1), v[0], float(np.dot(v[4][:len(PT)], PT)), got[i, k+1]) for i, v in o["players"].items() if (i, k+1) in got]
    P = ros.predict(ros.features(D, w, prev), M) if left else {}
    for d in P.values(): d["two"] = two(d)
    return P, left, M["z"]

def ahead(season, w, games, folder=None):
    """The games each team still has to play through the fantasy final, as of week w: {team: {week: [opponent, 1 at home, then how that opponent changes a QB's, RB's, WR's and TE's forecast, in percent]}}. No entry is a bye."""
    M = {}
    for k in (w-1, w):                                     # a week under way still has games to come; week w's own file starts at the next one
        f = f"{folder or OUTLOOK}/{season}-{k:02d}.json"
        if os.path.exists(f):
            for t, x in json.load(open(f)).get("mx", {}).items(): M.setdefault(t, {}).update(x)
    g = games[(games.season == season)&(games.game_type == "REG")&(games.week <= 17)&games.home_score.isna()]; out = {}
    for h, a, k in zip(g.home_team, g.away_team, g.week):
        for t, o, x in ((h, a, 1), (a, h, 0)): out.setdefault(t, {})[int(k)] = [o, x, *M.get(t, {}).get(str(int(k)), [100]*4)]
    return out

def update(season, box, roster, games, out="site/data/research.json"):
    """Rebuilds the table only when nflverse has posted new plays: the file is 17 MB and changes a few times a week."""
    import urllib.request, sources as S
    def mark(u):
        h = urllib.request.urlopen(urllib.request.Request(u, method="HEAD", headers={"User-Agent":"props-projections/1.0"}), timeout=60).headers; return h.get("ETag") or h.get("Last-Modified") or h.get("Content-Length")
    url, sn = f"{S.NFLVERSE}/pbp/play_by_play_{season}.csv.gz", f"{S.NFLVERSE}/snap_counts/snap_counts_{season}.csv"
    b = box[(box.season == season)&(box.season_type == "REG")]; tag = [VERSION, mark(url), mark(sn), int(len(b)), int(games[games.season == season].home_score.notna().sum())]; old = json.load(open(out)) if os.path.exists(out) else {}
    if old.get("tag") == tag: return "unchanged"
    p = pd.read_csv(io.BytesIO(S.get(url)[0]), compression="gzip", usecols=COLS, low_memory=False); m = json.load(open("data/xfp_model.json")); rows, weeks = table(p, box, roster, season, m)
    if len(rows) < len(old.get("rows", []))*.8 and old.get("season") == season: raise ValueError(f"only {len(rows)} players, had {len(old['rows'])}")      # a half-posted file must not wipe the table
    P, left, z = forecast(p, box, roster, season, games, S.csv(sn), m, weeks[-1])
    for x in rows:
        if (d := P.get(x.pop("gid"))) and left.get(x["t"]): x["pr"] = d
    json.dump(dict(tag=tag, left=left, ahead=ahead(season, weeks[-1], games), z=z, season=season, weeks=weeks, at=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), rows=rows), open(out, "w"), separators=(",",":")); return f"{len(rows)} players, {sum('pr' in x for x in rows)} forecasts, through week {weeks[-1]}"
