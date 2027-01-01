"""Rest-of-season forecast: one small lasso per position and stat, which predicts per-game catches, yards, touchdowns and so on for the games a player has left.
Predicting stats instead of points lets the app score them for any league. Inputs are what was known at the time: this season's real and expected stats per game, the last four games,
shares of his team's work, snaps, last season, age, draft slot and the points Vegas gives his team. Fitted by fit_ros.py; weights are in data/ros_model.json."""
import numpy as np, pandas as pd

STATS = ["rec","ry","rt","uy","ut","py","pt","int","fl"]; END = 17                                     # fantasy seasons end in week 17
BOX = dict(rec="receptions", ry="receiving_yards", rt="receiving_tds", uy="rushing_yards", ut="rushing_tds", py="passing_yards", pt="passing_tds", int="passing_interceptions", tgt="targets", car="carries", att="attempts", ay="receiving_air_yards")
PPR = dict(rec=1, ry=.1, rt=6, uy=.1, ut=6, py=.04, pt=4, int=-1, fl=-2)
OF = {"QB":["uy","ut","py","pt","int","fl"], "RB":["rec","ry","rt","uy","ut","fl"], "WR":["rec","ry","rt","uy","ut","fl"], "TE":["rec","ry","rt","uy","ut","fl"]}
LEAST = dict(QB=8, RB=5, WR=5, TE=4)                       # expected points per game a player needs to be worth forecasting

def weekly(box, T, R, fum, snaps, roster, games, season):
    """One row per player and game. box: player box scores; T, R: throws and runs with expected results (xfp.score)."""
    b = box.loc[(box.season == season)&(box.season_type == "REG"), list(dict.fromkeys(["player_id","player_display_name","position","team","week",*BOX.values(),"sack_fumbles_lost","rushing_fumbles_lost","receiving_fumbles_lost"]))].copy(); b = b.assign(pos=b.position.replace({"FB":"RB","HB":"RB"})); b = b[b.pos.isin(list(OF))]
    D = pd.concat([b[["player_id","player_display_name","pos","team","week"]], *[b[c].fillna(0).rename(k) for k, c in BOX.items()], b[["sack_fumbles_lost","rushing_fumbles_lost","receiving_fumbles_lost"]].fillna(0).sum(axis=1).rename("fl")], axis=1).reset_index(drop=True)
    if T is not None:
        for t in (T.groupby(["receiver_player_id","week"]).agg(xrec=("xrec","sum"), xry=("xyds","sum"), xrt=("xtd","sum")), R.groupby(["rusher_player_id","week"]).agg(xuy=("xyds","sum"), xut=("xtd","sum")), T.groupby(["passer_player_id","week"]).agg(xpy=("xyds","sum"), xpt=("xtd","sum"), xint=("xint","sum"))):
            t.index.names = ["player_id","week"]; D = D.join(t, on=["player_id","week"])
        D[["x"+k for k in STATS[:-1]]] = D[["x"+k for k in STATS[:-1]]].fillna(0); D["xfl"] = np.where(D.pos == "QB", (D.att+D.car)*fum["qb"], D.car*fum["carry"]+D.xrec*fum["catch"])
    ro = roster.dropna(subset=["gsis_id"]).drop_duplicates("gsis_id"); D["snap"] = np.nan
    if snaps is not None:
        pf = ro.dropna(subset=["pfr_id"]).set_index("pfr_id").gsis_id; s = snaps[snaps.game_type == "REG"]; s = s.assign(player_id=s.pfr_player_id.map(pf)).dropna(subset=["player_id"]).groupby(["player_id","week"]).offense_pct.first(); D["snap"] = pd.MultiIndex.from_frame(D[["player_id","week"]]).map(s).astype(float)
    born = pd.to_datetime(ro.birth_date, errors="coerce"); ro = ro.assign(age=season+.67-born.dt.year-born.dt.dayofyear/365).set_index("gsis_id")
    for k, c in (("age","age"), ("exp","years_exp"), ("dr","draft_number")): D[k] = D.player_id.map(ro[c]).astype(float)
    g = games[(games.season == season)&(games.game_type == "REG")]; im = {**{(a, w): (t+s)/2 for a, w, t, s in zip(g.home_team, g.week, g.total_line, g.spread_line)}, **{(a, w): (t-s)/2 for a, w, t, s in zip(g.away_team, g.week, g.total_line, g.spread_line)}}
    D["imp"] = [im.get(k, np.nan) for k in zip(D.team, D.week)]; D["season"] = season
    return D

def points(D, pre=""): return sum(D[pre+k]*v for k, v in PPR.items())

def last_year(D):
    D = D.assign(fp=points(D)); g = D.groupby("player_id"); return g[STATS+["fp","tgt","car"]].mean().add_prefix("P").assign(Pg=g.size())

def features(D, w, prev, everyone=False):
    """What was known after week w. prev: last_year() of the season before. Only players with a real role who played lately, unless everyone is asked for."""
    A = D[D.week <= w].sort_values("week"); A = A.assign(fp=points(A), xfp=points(A, "x")); t = A.groupby(["team","week"])[["tgt","car"]].transform("sum"); A["ts"], A["cs"] = A.tgt/t.tgt.clip(lower=1), A.car/t.car.clip(lower=1)
    g = A.groupby("player_id"); L = A[g.cumcount(ascending=False) < 4]; col = STATS+["x"+k for k in STATS]+["fp","xfp","tgt","car","att","ay","ts","cs","snap","imp"]
    F = g[col].mean().join(L.groupby("player_id")[["fp","xfp","tgt","car","att","ts","cs","snap"]].mean().add_prefix("L_")).join(g.agg(g=("week","size"), last=("week","max"), pos=("pos","last"), age=("age","last"), exp=("exp","last"), dr=("dr","last"))).join(prev)
    F["hasP"] = (F.Pg.fillna(0) >= 4)*1.; P = [c for c in F if c[0] == "P" and c != "Pg"]; F[P] = F[P].where(F.hasP == 1, 0.); med = F.snap.median(); F["snap"] = F.snap.fillna(med if pd.notna(med) else .5); F["L_snap"] = F.L_snap.fillna(F.snap)
    F["imp"] = F.imp.fillna(22); F["age"] = F.age.fillna(26); F["age2"] = F.age**2/30; F["dr"] = np.log(F.dr.fillna(260).clip(1, 260)); F["exp"] = F.exp.fillna(0); F["rook"] = (F.exp == 0)*1.; F["wk"] = w; tm = A.groupby("player_id").team.last(); on = {t: np.array(sorted(set(v))) for t, v in A.groupby("team").week}
    F["gone"] = [int((on[tm[i]] > l).sum()) for i, l in zip(F.index, F["last"])]; F["tw"] = [len(on[tm[i]]) for i in F.index]; F["miss"] = F.gone.clip(upper=3)      # games his team has played without him; byes and weeks in progress don't count
    h = 1/np.sqrt(F.g); F["few"] = h                      # early in a season, his pace says less and last season says more
    for k in ("fp","xfp","Pfp","hasP"): F[k+"_few"] = F[k]*h
    F["role"] = (F.g >= 2)&(F.xfp >= F.pos.map(LEAST)); return F if everyone else F[F.role&(F.gone <= 3)]

COMMON = ["fp","xfp","L_fp","L_xfp","snap","L_snap","imp","age","age2","exp","dr","rook","miss","wk","hasP","Pfp","few","fp_few","xfp_few","Pfp_few","hasP_few","car","L_car","Pcar"]
def names(pos): return COMMON+OF[pos]+["x"+k for k in OF[pos]]+["P"+k for k in OF[pos]]+(["att","L_att"] if pos == "QB" else ["tgt","L_tgt","Ptgt","ts","L_ts","ay","cs","L_cs"])

PROVEN = dict(QB=14, RB=10, WR=10, TE=8); FRINGE = (.85, 1.3)      # players without a real role who were good last season, usually hurt early: this share of their real and expected average this season, plus about this many points

def fringe(F):
    """The extra inputs of the model for players without a real role. B_: a stat's average pulled toward zero by how few games it rests on, so one big game isn't taken for a habit."""
    F = F.copy(); F["away"] = (F.tw-F.g).clip(0, 8)
    for k in STATS: F["B_"+k] = (F[k]+F["x"+k])/2*F.g/(F.g+2)
    return F

def predict_all(F, model):
    """Everyone, for trades: the lassos where they apply. Players without a real role have lassos of their own (model["f"]), unless they were good last season: research/fringe.py. Theirs counts the games such a
    player sits out, since trade.js has him in the lineup pool nearly every week."""
    P = predict(F[F.role], model); R = F[~F.role]; ok = R.Pfp >= R.pos.map(PROVEN); P.update(predict(fringe(R[~ok]), dict(w=model["f"])))
    for i, d in R[ok].iterrows(): f = FRINGE[0]+FRINGE[1]/max((d.fp+d.xfp)/2, 1); P[i] = {k: round(f*(d[k]+d["x"+k])/2, 3) for k in OF[d.pos]}
    return P

def predict(F, model):
    """-> {player id: {stat: per game}}"""
    out = {}
    for pos, m in model["w"].items():
        d = F[F.pos == pos]
        if d.empty: continue
        for k, (b, w) in m.items():
            y = b+d[list(w)].to_numpy(float)@np.array(list(w.values()))
            for i, v in zip(d.index, y): out.setdefault(i, {})[k] = round(max(float(v), 0), 3)
    return out

# Who is left on the schedule. A player's forecast for one game is multiplied by 1 + a x (the opponent's defense, from betting lines) + b x (home or away) + c x (what it gave up to his position, against forecast).
# Fitted on 2019-2026, always from what was known at the time: research/matchups.md. A correction for easy or hard schedules already played didn't help.
FACE = {"QB":(.69,.05,.47), "RB":(.56,.04,.62), "WR":(.53,.03,.40), "TE":(.55,.03,.60)}; STEADY = {"QB":240, "RB":480, "WR":600, "TE":280}

def ratings(games, season, w, half=6., carry=.35, pull=2.):
    """Points above average each defense gives up, going by the points Vegas expected from its opponents up to week w. A line six weeks old counts half; last season's count 35% and fade too. -> ({team: points}, home edge)"""
    g = games[(games.game_type == "REG")&(((games.season == season)&(games.week <= w))|(games.season == season-1))].dropna(subset=["total_line","spread_line"])
    d = pd.concat([pd.DataFrame(dict(now=g.season == season, week=g.week, t=g[a], o=g[b], h=s/2, y=(g.total_line+s*g.spread_line)/2)) for a, b, s in (("home_team","away_team",1), ("away_team","home_team",-1))]); T = sorted(set(d.t)); ix = {t: i for i, t in enumerate(T)}; n = len(T)
    v = np.where(d.now, .5**((w-d.week)/half), carry*.5**((18-d.week)/half)); X = np.zeros((len(d), 2*n+1)); k = np.arange(len(d)); X[k, d.t.map(ix)] = 1; X[k, n+d.o.map(ix).to_numpy()] = 1; X[:, 2*n] = d.h
    A = X.T@(X*v[:, None]); A[range(2*n), range(2*n)] += pull; b = np.linalg.solve(A, X.T@(v*(d.y-np.average(d.y, weights=v)))); return {t: float(b[n+i]) for t, i in ix.items()}, float(b[2*n])

def given(F, w, half=8.):
    """How much more than forecast each defense allowed a position. F: rows of week, opp, pos, m (forecast after the week before, PPR) and y (points). -> {(defense, position): share}"""
    d = F[(F.week <= w)&(F.m >= F.pos.map(LEAST))]; v = .5**((w-d.week)/half); g = d.assign(a=v*(d.y-d.m), b=v*d.m).groupby(["opp","pos"])[["a","b"]].sum(); return {k: r.a/(r.b+STEADY[k[1]]) for k, r in g.iterrows()}

def matchups(games, season, w, F):
    """Every team's games after week w: {team: {week: [QB, RB, WR, TE], in percent of his usual forecast}}"""
    D, _ = ratings(games, season, w); G = given(F, w); g = games[(games.game_type == "REG")&(games.season == season)&(games.week > w)]; out = {}
    for h, a, k in zip(g.home_team, g.away_team, g.week):
        for t, o, x in ((h, a, .5), (a, h, -.5)): out.setdefault(t, {})[int(k)] = [round(100*float(np.clip(1+c[0]*D.get(o, 0)/22.5+c[1]*x+c[2]*G.get((o, p), 0), .8, 1.2)), 1) for p, c in FACE.items()]
    return out
