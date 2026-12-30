"""Temporary: which kicker and defense rules leagues use, and how Sleeper's stat names line up with nflverse. Prints totals only."""
import gzip, json, re, collections, io, urllib.request, time
import pandas as pd, numpy as np
SK = re.compile(r"^(fg|xp|pts_allow|yds_allow|sack$|sack_yd|int$|int_ret|fum_rec|fum_ret|ff|safe|blk|def_|st_|tkl|qb_hit|idp_none)")
rows = [y for l in gzip.open("raw/crawl.jsonl.gz", "rt") for y in json.loads(l)]
print("league seasons", len(rows))
for nm, R in (("all 2026", [y for y in rows if y["season"] == 2026]),):
    for spot in ("K", "DEF"):
        L = [y for y in R if spot in y["slots"]]; print("##", nm, spot, len(L)); C = collections.defaultdict(collections.Counter)
        for y in L:
            for k, v in y["scoring"].items():
                if SK.match(k): C[k][round(v, 3)] += 1
        for k, c in sorted(C.items(), key=lambda t: -sum(t[1].values())): print(k, sum(c.values()), dict(c.most_common(6)))
for nm, rx, spot in (("KCFG", r"^(fg|xp)", "K"), ("DCFG", r"^(pts_allow|yds_allow|sack$|sack_yd|int$|int_ret|fum_rec|fum_ret|ff|safe|blk|def_|st_|tkl|qb_hit)", "DEF")):
    c = collections.Counter(json.dumps({k: round(v, 3) for k, v in sorted(y["scoring"].items()) if re.match(rx, k)}, separators=(",",":")) for y in rows if y["season"] == 2026 and spot in y["slots"]); print("distinct", nm, len(c))
    for k, n in c.most_common(70): print(nm, n, k)
def js(u): time.sleep(.2); return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "gridline/1.0"}), timeout=60).read())
B = "https://github.com/nflverse/nflverse-data/releases/download"; FIX = {"JAC":"JAX","LAR":"LA","WSH":"WAS"}
T = pd.read_csv(f"{B}/stats_team/stats_team_week_2026.csv", low_memory=False); P = pd.read_csv(f"{B}/stats_player/stats_player_week_2026.csv", low_memory=False); G = pd.read_csv("https://github.com/nflverse/nfldata/raw/master/data/games.csv", low_memory=False); G = G[G.season == 2026]
op = T.set_index(["week","team"]); pa = {**{(w, h): a for w, h, a in zip(G.week, G.home_team, G.away_score)}, **{(w, a): h for w, a, h in zip(G.week, G.away_team, G.home_score)}}
D, K, pk = [], [], {"DEF": collections.Counter(), "K": collections.Counter()}
ids = pd.read_csv(f"{B}/weekly_rosters/roster_weekly_2026.csv", low_memory=False).dropna(subset=["sleeper_id"]).drop_duplicates("sleeper_id"); gs = {str(int(s)): g for s, g in zip(ids.sleeper_id, ids.gsis_id)}
for w in range(1, 17):
    for x in js(f"https://api.sleeper.app/stats/nfl/2026/{w}?season_type=regular&position[]=DEF&position[]=K"):
        s = x["stats"]; i = str(x["player_id"])
        if i.isalpha():
            t = FIX.get(i, i)
            if (w, t) in op.index: D.append(dict(w=w, t=t, **s))
        elif i in gs: K.append(dict(w=w, g=gs[i], **s))
    if w in (8, 16):
        for x in js(f"https://api.sleeper.app/projections/nfl/2026/{w}?season_type=regular&position[]=DEF&position[]=K"):
            pk["DEF" if str(x["player_id"]).isalpha() else "K"].update(x["stats"].keys())
D = pd.DataFrame(D).fillna(0); K = pd.DataFrame(K).fillna(0); print("PROJECTION KEYS", {k: dict(v.most_common(60)) for k, v in pk.items()})
print("DEF columns, mean", D.drop(columns=["w","t"]).mean(numeric_only=True).round(3).to_dict()); print("K columns, mean", K.drop(columns=["w","g"]).mean(numeric_only=True).round(3).to_dict())
o = [op.loc[(w, op.loc[(w, t)].opponent_team)] for w, t in zip(D.w, D.t)]; m = [op.loc[(w, t)] for w, t in zip(D.w, D.t)]; f = lambda L, *c: np.array([sum(x[k] for k in c) for x in L], float)
N = dict(sack=f(m,"def_sacks"), int=f(m,"def_interceptions"), fum_rec=f(m,"fumble_recovery_opp"), ff=f(m,"def_fumbles_forced"), safe=f(m,"def_safeties"), def_td=f(m,"def_tds"), def_td2=f(m,"def_tds","fumble_recovery_tds"), st_td=f(m,"special_teams_tds"), blk_kick=f(m,"def_punt_blocks","def_pat_blocks","def_fg_blocks"), pts_allow=np.array([pa[(w, t)] for w, t in zip(D.w, D.t)], float), yds_allow=f(o,"passing_yards","rushing_yards")+f(o,"sack_yards_lost"), yds_allow2=f(o,"passing_yards","rushing_yards")-abs(f(o,"sack_yards_lost")), tkl_loss=f(m,"def_tackles_for_loss"), qb_hit=f(m,"def_qb_hits"), def_pass_def=f(m,"def_pass_defended"), sack_yd=abs(f(m,"def_sack_yards")), int_ret_yd=f(m,"def_interception_yards"), fum_ret_yd=f(m,"fumble_recovery_yards_opp"), def_kr_yd=f(m,"kickoff_return_yards"), def_pr_yd=f(m,"punt_return_yards"), def_2pt=f(m,"def_2pt_made"))
for a, b in (("sack","sack"),("int","int"),("fum_rec","fum_rec"),("ff","ff"),("safe","safe"),("def_td","def_td"),("def_td","def_td2"),("st_td","st_td"),("def_st_td","st_td"),("blk_kick","blk_kick"),("pts_allow","pts_allow"),("yds_allow","yds_allow"),("yds_allow","yds_allow2"),("tkl_loss","tkl_loss"),("qb_hit","qb_hit"),("def_pass_def","def_pass_def"),("sack_yd","sack_yd"),("int_ret_yd","int_ret_yd"),("fum_ret_yd","fum_ret_yd"),("def_kr_yd","def_kr_yd"),("def_pr_yd","def_pr_yd"),("def_2pt","def_2pt")):
    if a in D: d = D[a].to_numpy(float)-N[b]; print("MATCH", a, "~", b, "same", round((abs(d) < .01).mean(), 3), "bias", round(d.mean(), 3), "corr", round(np.corrcoef(D[a], N[b])[0, 1], 3) if N[b].std() else None)
d = D.pts_allow-N["pts_allow"]; print("points allowed gaps", d.value_counts().to_dict())
K = K.merge(P, left_on=["g","w"], right_on=["player_id","week"], suffixes=("","_n")); 
for a, b in (("fgm","fg_made"),("fga","fg_att"),("xpm","pat_made"),("fgmiss","fg_missed"),("xpmiss","pat_missed"),("fgm_yds","fg_made_distance"),("fgm_50p","fg_made_50_59"),("fgm_50_59","fg_made_50_59"),("fgm_60p","fg_made_60_"),("fgm_40_49","fg_made_40_49"),("fgm_0_19","fg_made_0_19")):
    c = a if a in K else a+"_x"
    if c in K: d = K[c]-K[b].fillna(0); print("MATCH K", a, "~", b, "same", round((abs(d) < .01).mean(), 3), "bias", round(d.mean(), 3))
b = K.fg_blocked.fillna(0) > 0; print("blocked field goals: Sleeper misses minus nflverse misses", (K.fgmiss-K.fg_missed.fillna(0))[b].value_counts().to_dict() if "fgmiss" in K else None)
