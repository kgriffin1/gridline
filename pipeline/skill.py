"""Quarterbacks, backs, receivers and tight ends without betting lines, forecast as stats from public data only (nflverse, plus Vegas totals).
1. look() describes every player as he looked before a week's games: recent box scores and snaps, depth chart, who is hurt, the work absent teammates leave behind, Vegas points, the opponent.
   The fit (fit_skill.py), the tests and the live app all call it, so they can't drift apart.
2. One lasso per position and stat predicts his averages: catches, yards, touchdowns, turnovers (predict).
3. projected.py turns those averages into a full range of outcomes.
Fitted one season ahead for 2022 to 2026, its average miss for the players who mattered was about the same as Sleeper's own projections for backs, and a little smaller for the other three."""
import json, os
import numpy as np, pandas as pd
from common import key, team

POS = ("QB","RB","WR","TE"); TOP = {"QB":32,"RB":70,"WR":95,"TE":45}      # how many are listed at each position
C = dict(fp=None, tgt="targets", rec="receptions", ry="receiving_yards", ay="receiving_air_yards", rt="receiving_tds", car="carries", uy="rushing_yards", ut="rushing_tds", ts=None, cs=None, xs=None,
         att="attempts", py="passing_yards", pt="passing_tds", it="passing_interceptions", epa="passing_epa", sk="sacks_suffered")
COL = list(C); USE = {"QB":["fp","att","py","pt","it","epa","sk","car","uy","ut"], "RB":["fp","car","uy","ut","cs","tgt","rec","ry","rt","ts"], "WR":["fp","tgt","rec","ry","ay","rt","ts","xs","car","uy"], "TE":["fp","tgt","rec","ry","ay","rt","ts","xs"]}
SPAN = (3, 8, 24); PULL = (1.5, 2.5, 3.)                 # recent form at three speeds: a game that many games ago counts half; pulled toward a newcomer's averages by that many games
OPP = {"QB":["fp","py","sk","it"], "RB":["fp","uy","ry"], "WR":["fp","ry","tgt"], "TE":["fp","ry","tgt"]}
STATS = {"QB":["pass_yds","pass_tds","ints","rush_yds","tds","fum"], "RB":["rush_yds","rec","rec_yds","tds","fum"], "WR":["rec","rec_yds","rush_yds","tds","fum"], "TE":["rec","rec_yds","tds","fum"]}
GONE = ("Out","Doubtful","IR","PUP","Sus","NA","COV","DNR")

def names(x):
    """Inputs for a position"""
    own = [f"{c}_{h}" for c in USE[x] for h in SPAN]+["games","new","last","moved","draft"]; line = ["imp","oimp","home","wind"]+["o_"+c for c in OPP[x]]
    if x == "QB": return own+line+["dc1","quest"]
    return own+line+["sn3","snl","nosn","dc1","dc2","dc3","nodc","up","e1","e2","prom","snfp","quest","lim","dnp","va_t","va_c","vp_t","vp_c","qb"]+[f"{c}_{h}" for c in (["nt","nc","wc"] if x == "RB" else ["nt"]) for h in ("3","8","i")]

def boxes(P, snaps, people):
    """Every regular-season game a player appeared in, with a row of zeros if he played but recorded nothing"""
    P = P[(P.season_type == "REG")&P.position.isin([*POS,"FB"])]; B = pd.DataFrame({"season":P.season, "week":P.week, "id":P.player_id, "name":P.player_display_name, "tm":P.team.map(team), "opp":P.opponent_team.map(team), "pos":P.position.replace("FB","RB"), **{k: P[c].fillna(0) for k, c in C.items() if c},
        "tds":P[["rushing_tds","receiving_tds","special_teams_tds"]].fillna(0).sum(axis=1), "fum":P[["rushing_fumbles_lost","receiving_fumbles_lost","sack_fumbles_lost"]].fillna(0).sum(axis=1), "two":P[["passing_2pt_conversions","rushing_2pt_conversions","receiving_2pt_conversions"]].fillna(0).sum(axis=1)})
    s = snaps[(snaps.game_type == "REG")&(snaps.offense_snaps > 0)&snaps.position.isin([*POS,"FB","HB"])]; ids = people.dropna(subset=["pfr_id","gsis_id"]).drop_duplicates("pfr_id").set_index("pfr_id").gsis_id
    s = pd.DataFrame(dict(season=s.season, week=s.week, id=s.pfr_player_id.map(ids), name=s.player, tm=s.team.map(team), opp=s.opponent.map(team), pos=s.position.replace({"FB":"RB","HB":"RB"}), snap=s.offense_pct)).dropna(subset=["id"]).drop_duplicates(["season","week","id"])
    B = B.drop_duplicates(["season","week","id"]).merge(s[["season","week","id","snap"]], how="left", on=["season","week","id"]); z = s.merge(B[["season","week","id"]], how="left", on=["season","week","id"], indicator=True); B = pd.concat([B, z[z._merge == "left_only"].drop(columns="_merge")], ignore_index=True)
    n = [c for c in B.select_dtypes("number") if c != "snap"]; B[n] = B[n].fillna(0); B["fp"] = .04*B.py+4*B.pt-B.it+.1*(B.uy+B.ry)+6*B.tds+.5*B.rec-2*B.fum+2*B.two; g = B.groupby(["season","week","tm"])
    for k, c, lo in (("ts","tgt",1),("cs","car",1),("xs","ay",20)): B[k] = B[c]/g[c].transform("sum").clip(lower=lo)
    B["t"] = (B.season*100+B.week).astype(int); return B.sort_values(["id","t"], ignore_index=True)

LONG = ("RES","PUP","SUS","RSN","RSR","EXE","NWT","CUT","RET","TRC","TRD","TRT","UFA","RFA")      # roster statuses of someone who can't play this week

def away(R, more=()):
    """Weekly rosters -> {(t, id)} of the players on injured reserve, suspended or let go. more: other statuses to count, such as INA for game-day inactives"""
    r = R[(R.game_type == "REG")&R.status.isin([*LONG, *more])].dropna(subset=["gsis_id"]); return set(zip((r.season*100+r.week).astype(int), r.gsis_id))

def strings(d):
    """A chart that numbers a team's receivers straight through (1, 2, 3 are the starters) -> the string each one is on at his spot, which is what older charts say. d: tm, pos, spot, dc and whatever says which chart it is (on)"""
    d = d.sort_values("dc"); g = d.groupby([c for c in ("on","t","tm","pos") if c in d]+[d.spot.where(d.pos == "WR", 0)]); return d.assign(dc=g.cumcount()+1)

def charts(D, G=None, off=()):
    """Depth charts -> t, id, tm, dc (1 for a starter, of whom there are up to three among receivers). Old files have one chart a week; since 2025 there is one a day, and each week gets the last from before its games. off: away(), who are still listed on the newer charts."""
    if "depth_team" in D:
        d = D[(D.game_type == "REG")&(D.formation == "Offense")&D.position.isin([*POS,"FB"])]; d = pd.DataFrame(dict(t=(d.season*100+d.week).astype(int), id=d.gsis_id, tm=d.club_code.map(team), pos=d.position.replace("FB","RB"), dc=pd.to_numeric(d.depth_team, errors="coerce")))
    else:
        d = D[D.pos_abb.isin([*POS,"FB"])]; d = d.assign(tm=d.team.map(team), at=pd.to_datetime(d["dt"], utc=True).astype("datetime64[ns, UTC]"), pos=d.pos_abb.replace("FB","RB")); g = G[G.game_type == "REG"]
        g = pd.concat([pd.DataFrame(dict(t=(g.season*100+g.week).astype(int), tm=g[c].map(team), ko=kick(g))) for c in ("home_team","away_team")]); g = g[(g.ko > d["at"].min())&(g.ko < d["at"].max()+pd.Timedelta(days=9))].sort_values("ko")
        s = d[["tm","at"]].drop_duplicates().sort_values("at"); s["on"] = s["at"]; g = pd.merge_asof(g.astype({"tm":object}), s.astype({"tm":object}), left_on="ko", right_on="at", by="tm").dropna(subset=["on"])[["t","tm","on"]]
        d = d.merge(g, left_on=["tm","at"], right_on=["tm","on"]); d = pd.DataFrame(dict(t=d.t, id=d.gsis_id, tm=d.tm, pos=d.pos, spot=d.pos_slot, dc=d.pos_rank, fb=d.pos_abb == "FB")).dropna(subset=["id"]); d = d[[k not in off for k in zip(d.t, d.id)]]; d = strings(d[~d.fb].drop_duplicates(["t","id"]))[["t","id","tm","pos","dc"]]
    return d.dropna(subset=["id","dc"]).sort_values("dc").drop_duplicates(["t","id"])

def kick(g): return pd.to_datetime(g.gameday.astype(str)+" "+g.gametime.fillna("13:00"), errors="coerce").dt.tz_localize("America/New_York").dt.tz_convert("UTC").astype("datetime64[ns, UTC]")

def hurt(I, off=()):
    """Injury reports -> t, id, st (Out, Doubtful, Questionable or none), pr (last practice: DNP, Limited or none). off: {(t, id)} of others known not to play, such as game-day inactives"""
    I = I[I.game_type == "REG"]; p = I.practice_status.fillna(""); I = pd.DataFrame(dict(t=(I.season*100+I.week).astype(int), id=I.gsis_id, st=I.report_status.fillna(""), pr=np.where(p.str.startswith("Did Not"), "DNP", np.where(p.str.startswith("Limited"), "Limited", "")))).dropna(subset=["id"]).drop_duplicates(["t","id"], keep="last")
    if off: I = I.merge(pd.DataFrame(sorted(off), columns=["t","id"]).assign(no=1), how="outer", on=["t","id"]); I["st"] = I.st.fillna("").where(I.no.isna(), "Out"); I["pr"] = I.pr.fillna(""); I = I.drop(columns="no")
    return I

def games(G, t):
    g = G[(G.game_type == "REG")&(G.season*100+G.week == t)]; out = {}
    for x in g.itertuples():
        ok = pd.notna(x.spread_line) and pd.notna(x.total_line); dome = x.roof in ("dome","closed")
        for a, o, s in ((x.home_team, x.away_team, 1), (x.away_team, x.home_team, -1)): out[team(a)] = dict(opp=team(o), home=int(s == 1), imp=(x.total_line+s*x.spread_line)/2 if ok else 22.5, oimp=(x.total_line-s*x.spread_line)/2 if ok else 22.5, wind=0. if dome else 7. if pd.isna(x.wind) else float(x.wind))
    return out

def fade(ago, h): return .5**(ago/h)

def look(B, D, I, G, people, t, who, prior):
    """who: players to describe, columns id, tm, pos. B, D, I: boxes(), charts(), hurt(), of which only what was known before week t is used. prior: newcomers' averages by position. -> one row each, columns names()"""
    s, w = t//100, t % 100; H = B[(B.t < t)&(B.season >= s-1)]; d = D[D.t == t]; i = I[I.t == t]; st = dict(zip(i.id, i.st)); pq = dict(zip(i.id, i.pr)); gone = {j for j, v in st.items() if v in GONE}; ask = set(who.id); x = pd.concat([who[["id","tm","pos"]], d[~d.id.isin(gone)][["id","tm","pos"]]]).drop_duplicates("id").reset_index(drop=True); A = games(G, t); x = x[x.tm.isin(A)].reset_index(drop=True); ix = pd.Index(x.id); n = len(x)
    h = H[H.id.isin(ix)]; k = ix.get_indexer(h.id); ago = h.groupby("id").cumcount(ascending=False).to_numpy(float); V = h[COL].to_numpy(float); pr = np.array([[prior[p][c] for c in COL] for p in x.pos]).reshape(n, len(COL)); F = {}
    for sp, pl in zip(SPAN, PULL):
        q = fade(ago, sp); S = np.zeros((n, len(COL))); np.add.at(S, k, V*q[:, None]); N = np.bincount(k, q, n); M = (S+pl*pr)/(N+pl)[:, None]; F.update({f"{c}_{sp}": M[:, j] for j, c in enumerate(COL)})
    cnt = np.bincount(k, minlength=n); L = h.groupby("id").tail(1).set_index("id"); F["games"], F["new"] = np.log1p(cnt), (cnt == 0)*1.; F["last"] = ix.map(L.fp).to_numpy(float) if len(L) else np.zeros(n); F["last"] = np.where(cnt == 0, 0, np.nan_to_num(F["last"])); lt = np.array([L.tm.get(i) for i in ix], object); F["moved"] = np.array([a is not None and a != b for a, b in zip(lt, x.tm)])*1.
    dr = people.drop_duplicates("gsis_id").set_index("gsis_id").draft_pick; F["draft"] = np.log(260/pd.Series(ix.map(dr)).astype(float).fillna(260).clip(1, 260).to_numpy())*np.exp(-cnt/6)      # where he was drafted matters until there are games to go on
    for c in ("imp","oimp","home","wind"): F[c] = np.array([A[m][c] for m in x.tm], float)
    # what each opponent has allowed to the position, against the average so far
    q = H.groupby(["t","opp","pos"], as_index=False)[["fp","py","sk","it","uy","ry","tgt"]].sum(); q = q[q.t >= t-150]; op = np.array([A[m]["opp"] for m in x.tm], object)
    for c in ("fp","py","sk","it","uy","ry","tgt"): F["o_"+c] = np.zeros(n)
    for p in POS:
        g = q[q.pos == p].sort_values("t"); cc = OPP[p]
        if g.empty: continue
        m = g[cc].mean(); a = g.groupby("opp").cumcount(ascending=False).to_numpy(float); W = fade(a, 6); z = ((g[cc]-m).mul(W, axis=0)).groupby(g.opp).sum().div(pd.Series(W, g.index).groupby(g.opp).sum()+4, axis=0); on = (x.pos == p).to_numpy()
        for c in cc: F["o_"+c][on] = [z[c].get(o, 0.) for o in op[on]]
    # snaps, depth chart, injuries
    r = h[h.snap.notna()&(h.t > (s-1)*100+13 if w <= 4 else h.season == s)]; a = r.groupby("id").cumcount(ascending=False).to_numpy(float); kk = ix.get_indexer(r.id); ww = fade(a, 3); N = np.bincount(kk, ww, n); sn = np.bincount(kk, ww*r.snap.to_numpy(float), n)/np.maximum(N, 1e-9); last = np.zeros(n); last[kk[a == 0]] = r.snap.to_numpy(float)[a == 0]
    dc = pd.Series(ix.map(d.set_index("id").dc)).astype(float).to_numpy() if len(d) else np.full(n, np.nan); nodc = np.isnan(dc); dc = np.where(nodc, 4, np.clip(dc, 1, 5)); nos = N == 0; sn = np.where(nos, np.select([dc == 1, dc == 2], [.55, .25], .1), sn); F.update(sn3=sn, snl=np.where(nos, sn, last), nosn=nos*1., nodc=nodc*1., dc1=(dc == 1)*1., dc2=(dc == 2)*1., dc3=(dc == 3)*1.)
    F["quest"] = np.array([st.get(j) == "Questionable" for j in ix])*1.; F["lim"], F["dnp"] = (np.array([pq.get(j) == v for j in ix])*1. for v in ("Limited","DNP"))
    dp = dict(zip(d.id, d.pos)); byt = {}
    for j, m, p, v in zip(d.id, d.tm, d.pos, d.dc):
        if j in gone: byt.setdefault((m, p), []).append(v)
    up = np.array([sum(v < c for v in byt.get((m, p), ())) for m, p, c in zip(x.tm, x.pos, dc)]); eff = np.clip(dc-up, 1, 5); F.update(up=up*1., e1=(eff == 1)*1., e2=(eff == 2)*1., prom=((up > 0)&(eff == 1)&(dc > 1))*1., snfp=sn*F["fp_3"])
    # work left behind by teammates who won't play: listed out, or off the depth chart after playing in the last three weeks
    y = H[(H.season == s)&(H.t >= t-5)]; va = {}
    if len(y) and len(d):
        g = y.groupby("id").agg(tm=("tm","last"), pos=("pos","last"), a=("ts","mean"), b=("cs","mean"), l=("t","max")); g = g[(g.l >= t-3)&np.array([(j in gone) or (j not in dp) for j in g.index], bool)]
        for j, v in g.iterrows():
            for q_ in ((v.tm, None), (v.tm, v.pos)): c = va.setdefault(q_, {}); c[j] = (v.a, v.b)
    tot = lambda m, p, j, e: sum(v[e] for q_, v in va.get((m, p), {}).items() if q_ != j); F.update({k_: np.array([tot(m, p if own else None, j, e) for m, p, j in zip(x.tm, x.pos, x.id)], float) for k_, own, e in (("va_t",0,0),("va_c",0,1),("vp_t",1,0),("vp_c",1,1))})
    # his share of the work among the teammates who can play this week, returning ones included, times what the team runs and throws
    for k_, src in (("nt","ts"),("nc","cs")):
        for h_ in (3, 8):
            v = pd.Series(F[f"{src}_{h_}"]*np.where(cnt == 0, .5, 1)); F[f"{k_}_{h_}"] = (v/v.groupby(x.tm).transform("sum").clip(lower=.4)).to_numpy()
        F[k_+"_i"] = (F[k_+"_3"]+F[k_+"_8"])/2*F["imp"]
    v = pd.Series(F["cs_3"]+F["cs_8"]); g = v.groupby([x.tm, x.pos]); F["wc_3"], F["wc_8"] = (v/g.transform("sum").clip(lower=.2)).to_numpy(), (g.rank(ascending=False, method="first") == 1).to_numpy()*1.; F["wc_i"] = F["wc_3"]*F["imp"]
    # how good the quarterback he plays with has been
    qb = starters(d, gone); z = H[(H.pos == "QB")&H.id.isin(qb.values())]; a = z.groupby("id").cumcount(ascending=False); W = fade(a.to_numpy(float), 8); e = {j: (v.e.sum()-5.)/(v.n.sum()+100) for j, v in pd.DataFrame(dict(id=z.id, e=z.epa*W, n=z.att*W)).groupby("id")}; F["qb"] = np.array([e.get(qb.get(m), -.05) for m in x.tm])
    return pd.concat([x, pd.DataFrame(F, index=x.index)], axis=1).assign(t=t, opp=op, dc=dc, out=[j in gone for j in ix], qb1=[qb.get(m) for m in x.tm]).loc[x.id.isin(ask)].reset_index(drop=True)

def starters(d, gone):
    """{team: the first quarterback on its depth chart who isn't out}"""
    q = d[(d.pos == "QB")&~d.id.isin(gone)].sort_values("dc"); return dict(q.drop_duplicates("tm")[["tm","id"]].itertuples(index=False, name=None))

def predict(M, X):
    """M: data/skill_model.json. X: look() -> the same rows with a column for every stat: his averages for this game, never below zero"""
    out = X[["id","tm","pos","opp","dc","qb1"]].copy()
    for p, F in M["fit"].items():
        on = (X.pos == p).to_numpy()
        for st, m in F.items() if on.any() else (): out.loc[on, st] = np.maximum(m["m"]+m["sy"]*(np.clip((X.loc[on, m["cols"]].to_numpy(float)-np.array(m["mu"]))/np.array(m["sd"]), -6, 6)@np.array(m["b"])), 0)
    return out

AS = dict(pass_yds="pass_yd", pass_tds="pass_td", ints="pass_int", rush_yds="rush_yd", rec="rec", rec_yds="rec_yd", tds="rec_td", fum="fum_lost")      # names projected.py uses; it adds the two kinds of touchdown together
def rows(P): return [dict(gsis=x["id"], team=x["tm"], pos=x["pos"], start=x["id"] == x["qb1"], stats={b: float(x[a]) for a, b in AS.items() if a in x and x[a] == x[a]}) for x in P.to_dict("records")]
