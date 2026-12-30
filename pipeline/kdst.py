"""Kickers and defenses, forecast as stats so any league's rules can be applied. No sportsbook or exchange line covers most of what they score, and expert ranks assume one standard set of rules.
1. Regressions (fit_kdst.py; lasso for defenses, ridge for kickers) predict a few averages from the points Vegas expects from each team, home field, weather, both teams' recent games
   and, for defenses, the quarterback they face: how often he is sacked and intercepted, and how much he has played.
   Defenses: sacks, takeaways, points and yards allowed. Kickers: field goals under 40, 40-49 and 50+, misses, extra points.
2. A library of real games since 2016 (site/data/kd.json) is reweighted, as little as possible, until its averages match the prediction. That keeps the real shape and the real links between stats.
   The weights are exp(sum of th x stat), so a forecast is just the few numbers in th.
3. The app scores every game in the library under the league's rules; the weighted results are the forecast.
On 2021-2026 seasons left out of the fit this beat the expert-rank curves for defenses in five of six seasons and for kickers in all six (research/kdst.md)."""
import json, os
import numpy as np, pandas as pd
from common import team

KC = ["m19","m29","m39","m49","m59","m60","x19","x29","x39","x49","x59","x60","yds","y30","xp","xpx"]
DC = ["sack","int","fr","sfr","ff","sff","safe","td","sttd","blk","pa","ya","tfl","qbh","pd","syd","iyd","fyd","kyd","pyd","two","punt","tao","stop","solo","ast"]
HALF, FULL, PULL = 6, 16, 4                               # recent form: a game six games ago counts half; pulled toward the league average by four games
FORM = {"DST":["sack","tk","pa","ya","qbh"], "K":["fga","xp","a50","miss"]}
KX = dict(DST=["oimp","imp","home"]+["d_"+c for c in FORM["DST"]]+["o_"+c for c in FORM["DST"]]+["qsk","qint","qexp"], K=["imp","oimp","home","dome","wind"]+["d_"+c for c in FORM["K"]]+["o_fga","o_xp"])
AIM = dict(DST=["sack","tk","pa","ya"], K=["short","m49","fifty","miss","xp"])
RULES = dict(K=dict(fgm_0_19=3, fgm_20_29=3, fgm_30_39=3, fgm_40_49=4, fgm_50_59=5, fgm_60p=6, fgmiss=-1, xpm=1, xpmiss=-1),      # Sleeper's defaults, which 60% of the leagues in the lineup study use as they are
             DST=dict(sack=1, int=2, fum_rec=2, def_st_fum_rec=1, ff=1, def_st_ff=1, safe=2, def_td=6, def_st_td=6, blk_kick=2, pts_allow_0=10, pts_allow_1_6=7, pts_allow_7_13=4, pts_allow_14_20=1, pts_allow_28_34=-1, pts_allow_35p=-4))

def points(pos, x, s=None):
    """x: columns KC or DC. The app has its own copy (kdRule in app.js); tests/kdst.test.js checks that they agree."""
    s = s or RULES[pos]; g = lambda k: s.get(k, 0); c = lambda k: np.asarray(x[k], float)
    if pos == "K":
        v = g("fgm_yds")*c("yds")+g("fgm_yds_over_30")*c("y30")+g("xpm")*c("xp")+g("xpmiss")*c("xpx")
        for b, k in (("19","_0_19"),("29","_20_29"),("39","_30_39"),("49","_40_49"),("59","_50_59"),("60","_60p")):
            long = b in ("59","60"); v = v+(g("fgm")+g("fgm"+k)+long*g("fgm_50p"))*c("m"+b)+(g("fgmiss")+g("fgmiss"+k)+long*g("fgmiss_50p"))*c("x"+b)
        return v
    v = g("sack")*c("sack")+g("int")*c("int")+g("fum_rec")*(c("fr")-c("sfr"))+g("def_st_fum_rec")*c("sfr")+g("ff")*(c("ff")-c("sff"))+g("def_st_ff")*c("sff")+g("pts_allow")*c("pa")+g("yds_allow")*c("ya")+.9*(g("tkl_solo")*c("solo")+g("tkl_ast")*c("ast")+g("tkl")*(c("solo")+c("ast")))
    for k, a in (("safe","safe"),("def_td","td"),("def_st_td","sttd"),("blk_kick","blk"),("tkl_loss","tfl"),("qb_hit","qbh"),("def_pass_def","pd"),("sack_yd","syd"),("int_ret_yd","iyd"),("fum_ret_yd","fyd"),("def_kr_yd","kyd"),("def_pr_yd","pyd"),("def_2pt","two"),("def_forced_punts","punt"),("def_3_and_out","tao"),("def_4_and_stop","stop")): v = v+g(k)*c(a)
    for pre, col in (("pts_allow_","pa"),("yds_allow_","ya")):
        for k, w in s.items():
            if k.startswith(pre): lo, hi = tier(k[len(pre):]); v = v+w*((c(col) >= lo)&(c(col) <= hi))
    return v

def tier(t):
    """'14_20' -> (14, 20), '35p' -> 35 and up, '0' -> none (or fewer: a defense can finish below zero yards)"""
    if t.endswith("p"): return int(t[:-1]), 1e9
    a = [int(v) for v in t.split("_")]; lo, hi = a[0], a[-1]; return (-1e9 if lo == 0 else lo), (99 if (lo, hi) == (0, 100) else hi)

def table(T, G):
    """One row per team and finished game, from nflverse team stats and the schedule. pa follows Sleeper: points the offense gave up on returns and safeties aren't charged to its defense."""
    T = T[T.season_type == "REG"].copy(); T["team"], T["opponent_team"] = T.team.map(team), T.opponent_team.map(team); g = G[(G.game_type == "REG")&G.home_score.notna()]; S = []
    for a, b, h in (("home","away",1),("away","home",0)): S.append(pd.DataFrame(dict(season=g.season, week=g.week, team=g[a+"_team"].map(team), home=h, raw=g[b+"_score"], imp=(g.total_line+(2*h-1)*g.spread_line)/2, oimp=(g.total_line-(2*h-1)*g.spread_line)/2, dome=g.roof.isin(["dome","closed"]).astype(int), wind=np.where(g.roof.isin(["dome","closed"]), 0, g.wind.fillna(7)))))
    T = T.merge(pd.concat(S), on=["season","week","team"]).reset_index(drop=True); num = T.select_dtypes("number").columns; T[num] = T[num].fillna({c: 0 for c in num if c not in ("imp","oimp")}); O = T.set_index(["season","week","team"]); O = O[~O.index.duplicated()].reindex(list(zip(T.season, T.week, T.opponent_team))).reset_index(drop=True)
    D = T[["season","week","team","opponent_team","home","imp","oimp","dome","wind"]].copy()
    for k, c in dict(sack="def_sacks", int="def_interceptions", fr="fumble_recovery_opp", ff="def_fumbles_forced", safe="def_safeties", sttd="special_teams_tds", tfl="def_tackles_for_loss", qbh="def_qb_hits", pd="def_pass_defended", iyd="def_interception_yards", fyd="fumble_recovery_yards_opp", kyd="kickoff_return_yards", pyd="punt_return_yards", two="def_2pt_made", solo="def_tackles_solo", ast="def_tackle_assists", yds="fg_made_distance", xp="pat_made").items(): D[k] = T[c]
    D["td"], D["blk"], D["syd"], D["punt"], D["sfr"], D["sff"], D["tao"], D["stop"] = T.def_tds+T.fumble_recovery_tds, T.def_punt_blocks+T.def_pat_blocks+T.def_fg_blocks, T.def_sack_yards.abs(), O.pt_att, 0, 0, 2.3, .6
    D["pa"], D["ya"], D["tk"] = T.raw-6*(O.def_tds+O.fumble_recovery_tds).fillna(0)-2*O.def_safeties.fillna(0), O.passing_yards+O.rushing_yards-O.sack_yards_lost.abs(), D["int"]+D.fr
    ls = lambda s: [int(float(v)) for v in str(s).split(";") if v not in ("nan","","0","0.0")]; B, M = [ls(s) for s in T.fg_blocked_list], [ls(s) for s in T.fg_made_list]
    for b, c, lo, hi in (("19","0_19",0,19),("29","20_29",20,29),("39","30_39",30,39),("49","40_49",40,49),("59","50_59",50,59),("60","60_",60,99)): D["m"+b], D["x"+b] = T["fg_made_"+c], T["fg_missed_"+c]+[sum(lo <= d <= hi for d in x) for x in B]      # a blocked kick counts as a miss
    D["y30"], D["xpx"] = [sum(max(d-30, 0) for d in x) for x in M], T.pat_missed+T.pat_blocked; D["short"], D["fifty"], D["miss"] = D.m19+D.m29+D.m39, D.m59+D.m60, D[[c for c in KC if c[0] == "x" and c[1].isdigit()]].sum(axis=1); D["fga"], D["a50"] = D.short+D.m49+D.fifty+D.miss, D.fifty+D.x59+D.x60
    return D

def form(D, col, stats, avg, pre):
    """{team: averages of its last games}, newest first in weight. col 'team' for what a team did, 'opponent_team' for what was done against it"""
    out = {}
    for t, g in D.sort_values(["season","week"]).groupby(col):
        w = .5**(np.arange(len(g))[::-1]/HALF); n = min(len(g), FULL); f = n/(n+PULL); out[t] = {pre+c: f*float((w*g[c]).sum()/w.sum())+(1-f)*avg[c] for c in stats}
    return out

def inputs(pos, D, sched, avg):
    """What is known before the games in sched ({team: opp, home, imp, oimp, dome, wind}), from the finished games in D"""
    F = FORM[pos]; me, op = form(D, "team", F, avg, "d_"), form(D, "opponent_team", F, avg, "o_"); none = lambda pre: {pre+c: avg[c] for c in F}
    return {t: {**{k: s.get(k) for k in ("imp","oimp","home","dome","wind")}, **me.get(t, none("d_")), **op.get(s["opp"], none("o_"))} for t, s in sched.items()}

def tilt(F, t):
    """th so that the library's averages, with weights exp(F th), equal t. F and t in the same units"""
    m, s = F.mean(0), F.std(0); Z = (F-m)/s; z = (np.asarray(t, float)-m)/s; th = np.zeros(len(z))
    for _ in range(60):
        a = Z@th; w = np.exp(a-a.max()); w /= w.sum(); g = w@Z-z; H = (Z*w[:, None]).T@Z-np.outer(w@Z, w@Z)+1e-5*np.eye(len(z)); th -= np.clip(np.linalg.solve(H, g), -1, 1)
        if abs(g).max() < 1e-6: break
    return th/s

def curve(v, a, levels):
    """Weighted average and quantiles of the points v, weights exp(a)"""
    w = np.exp(a-a.max()); w /= w.sum(); o = np.argsort(v, kind="stable"); c = np.cumsum(w[o])-w[o]/2; return float(w@v), np.interp(levels, c, v[o])

# The quarterback a defense faces. His record is a running sum, so a season only adds to what is stored for the end of the last one (data/kdst_qbs.json).
FADE = .5**(1/12)                                         # a game twelve games ago counts half
def passer(v=None):
    """Dropbacks, sacks, interceptions -> inputs. Few games: pulled toward a typical backup"""
    a, b, c = v or (0., 0., 0.); return dict(qsk=float((b+11.25)/(a+150)), qint=float((c+7.8)/(a+300)), qexp=float(np.log1p(a)))

def passers(B, start=None):
    """Player box scores on top of `start` -> ({player: sums after his last game}, {(season, week, player): inputs before that game})"""
    B = B[(B.season_type == "REG")&(B.attempts.fillna(0)+B.sacks_suffered.fillna(0) > 0)].sort_values(["season","week"]); S, before = {i: list(v) for i, v in (start or {}).items()}, {}
    for i, s, w, a, k, n in zip(B.player_id, B.season, B.week, B.attempts.fillna(0), B.sacks_suffered.fillna(0), B.passing_interceptions.fillna(0)):
        v = S.setdefault(i, [0., 0., 0.]); before[s, w, i] = passer(v); v[:] = [v[0]*FADE+a+k, v[1]*FADE+k, v[2]*FADE+n]
    return S, before

def record(B, season):
    """Quarterbacks' sums up to now: the stored ones plus this season's games"""
    m = json.load(open("data/kdst_qbs.json")); return passers(B[(B.season > m["through"])&(B.season <= season)], m["qb"])[0]

def faced(S, players, W, out=()):
    """{team: inputs for the quarterback it is expected to start}: the one with the best forecast this week. S: record(); W: rosters, for the player ids; out: ids of players ruled out"""
    ids = {str(int(a)): b for a, b in zip(W.sleeper_id, W.gsis_id) if pd.notna(a) and pd.notna(b)}; best = {}
    for p in players:
        if p["pos"] == "QB" and p["id"] not in out and p["m"].get("p4", 0) > best.get(p["team"], (0,))[0]: best[p["team"]] = (p["m"]["p4"], p["id"])
    return {t: passer(S.get(ids.get(i))) for t, (_, i) in best.items()}

class Model:
    def __init__(self, m, lib): self.m = m; self.L = {p: pd.DataFrame(lib[p], columns=KC if p == "K" else DC) for p in ("K","DST")}; self.F = {p: aims(p, L).to_numpy(float) for p, L in self.L.items()}; self.v = {p: points(p, L) for p, L in self.L.items()}
    def predict(self, pos, x):
        m = self.m[pos]; f = {**x}
        if f.get("imp") is None or f.get("oimp") is None: f["imp"], f["oimp"] = 22.5, 22.5
        if f.get("wind") is None: f["wind"] = 0 if f.get("dome") else 7
        f = {**passer(), **f}
        z = [(f[k]-a)/s for k, a, s in zip(KX[pos], m["mean"], m["sd"])]; return [max(b0+float(np.dot(b, z)), lo) for (b0, *b), lo in zip(m["b"], (.8,.4,8,200) if pos == "DST" else (.3,.1,.05,.05,.8))]
    def forecast(self, pos, x, levels):
        """-> (th, average, quantiles) under the default rules"""
        th = np.array([float(f"{v:.4g}") for v in tilt(self.F[pos], self.predict(pos, x))]); return th.tolist(), *curve(self.v[pos], self.F[pos]@th, levels)

def aims(pos, L): return pd.DataFrame(dict(sack=L.sack, tk=L["int"]+L.fr, pa=L.pa, ya=L.ya) if pos == "DST" else dict(short=L.m19+L.m29+L.m39, m49=L.m49, fifty=L.m59+L.m60, miss=L.x19+L.x29+L.x39+L.x49+L.x59+L.x60, xp=L.xp))

def load(): return Model(json.load(open("data/kdst_model.json")), json.load(open("site/data/kd.json")))

def games(G, season, week):
    g = G[(G.season == season)&(G.week == week)&(G.game_type == "REG")]; out = {}
    for x in g.itertuples():
        d = int(x.roof in ("dome","closed")); w = 0 if d else None if pd.isna(x.wind) else float(x.wind); ok = pd.notna(x.spread_line) and pd.notna(x.total_line)
        for t, o, h in ((team(x.home_team), team(x.away_team), 1), (team(x.away_team), team(x.home_team), 0)): sg = 2*h-1; out[t] = dict(opp=o, home=h, dome=d, wind=w, imp=(x.total_line+sg*x.spread_line)/2 if ok else None, oimp=(x.total_line-sg*x.spread_line)/2 if ok else None)
    return out

def apply(players, D, G, season, week, M, levels, qbs=None):
    """Replaces the expert-rank forecast of every kicker and defense in the list. D: table() rows; only games before this week are used. qbs: faced(); without it, or for a team not in it, a typical backup's record is used"""
    D = D[(D.season < season)|((D.season == season)&(D.week < week))]; D = D[D.season >= season-1]; S = games(G, season, week); X = {p: inputs(p, D, S, M.m[p]["avg"]) for p in ("K","DST")}; n = 0
    for p in players:
        if p["pos"] not in X or p["team"] not in X[p["pos"]]: continue
        th, m, q = M.forecast(p["pos"], {**X[p["pos"]][p["team"]], **(qbs or {}).get(S[p["team"]]["opp"], {})}, levels); p.update(src="kd", book="Vegas totals and recent games", th=th, m=dict(all=round(m, 2)), q=dict(all=[int(round(v*10)) for v in q])); p.pop("mx", None); n += 1
    return n

def stats(season, G):
    """table() for this season and the last, from nflverse"""
    import sources as S
    return table(pd.concat([S.csv(f"{S.NFLVERSE}/stats_team/stats_team_week_{s}.csv") for s in (season-1, season)]), G)

def lines(D, season, week):
    """{(team, pos): the stat line of a finished game}, for scoring it under any rules"""
    d = D[(D.season == season)&(D.week == week)]; f = lambda r, C: [round(float(getattr(r, "int_" if c == "int" else c)), 1) for c in C]; d = d.rename(columns={"int":"int_"}); return {(r.team, p): f(r, C) for r in d.itertuples() for p, C in (("K", KC), ("DST", DC))}

if __name__ == "__main__":                                # python pipeline/kdst.py 2026 1 16: gives finished weeks this forecast, from what was known before each of them
    import sys, sources as S
    from ladders import LEVELS
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); s, a, b = map(int, sys.argv[1:4]); G = S.csv(f"{S.NFLVERSE}/schedules/games.csv"); D = stats(s, G); M = load(); B = S.box_scores(s); W = S.csv(f"{S.NFLVERSE}/rosters/roster_{s}.csv")
    for w in range(a, b+1):
        f = f"data/projections/{s}-{w:02d}.json"; d = json.load(open(f)); n = apply(d["players"], D, G, s, w, M, LEVELS, faced(record(B[(B.season < s)|(B.week < w)], s), d["players"], W)); d["gamma_all"] = [p for p in d.get("gamma_all", []) if p["pos"] not in ("K","DST")]; main = lambda p: p["m"].get("half", p["m"].get("p4", p["m"].get("all", 0))); d["players"].sort(key=main, reverse=True); json.dump(d, open(f, "w"), separators=(",",":"))
        v = f"data/views/{s}-{w:02d}.json"; ids = {p["id"] for p in d["players"] if p["pos"] in ("K","DST")}
        if os.path.exists(v): V = json.load(open(v)); json.dump({t: {i: x for i, x in L.items() if i not in ids} for t, L in V.items()}, open(v, "w"), separators=(",",":"))
        print(w, n)
