"""Shared helpers: names, scoring, actual fantasy points from nflverse."""
import re
import numpy as np, pandas as pd

FORMATS = {"std": 0.0, "half": 0.5, "ppr": 1.0}      # points per reception
TEAM_FIX = {"JAC": "JAX", "LAR": "LA", "WSH": "WAS", "OAK": "LV", "SD": "LAC", "STL": "LA"}

def key(name):
    s = re.sub(r"[^a-z ]", "", str(name).lower().replace("-", " "))
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s).replace(" ", "")
    return ALIAS.get(s, s)

ALIAS = {"cameronward": "camward", "hollywoodbrown": "marquisebrown", "gabrieldavis": "gabedavis",
         "joshuapalmer": "joshpalmer", "chigoziemokonkwo": "chigokonkwo", "kennethgainwell": "kennygainwell", "matthibner": "matthewhibner"}

def team(t):
    return TEAM_FIX.get(t, t)

def score(d, ppr=0.5, ptd=4):
    """Sleeper default scoring: INT -1, fumble lost -2, 2-pt conversion 2."""
    g = lambda c: d[c].fillna(0) if c in d else 0
    tds = g("rushing_tds") + g("receiving_tds") + g("special_teams_tds")
    fum = g("rushing_fumbles_lost") + g("receiving_fumbles_lost") + g("sack_fumbles_lost")
    two = g("passing_2pt_conversions") + g("rushing_2pt_conversions") + g("receiving_2pt_conversions")
    return (.04*g("passing_yards") + ptd*g("passing_tds") - g("passing_interceptions") + .1*(g("rushing_yards") + g("receiving_yards"))
            + 6*tds + ppr*g("receptions") - 2*fum + 2*two)

def kicker(d):
    g = lambda c: d[c].fillna(0)
    made = 3*(g("fg_made_0_19")+g("fg_made_20_29")+g("fg_made_30_39")) + 4*g("fg_made_40_49") + 5*(g("fg_made_50_59")+g("fg_made_60_"))
    return made + g("pat_made") - g("fg_missed") - g("pat_missed")

def defense(t, games):
    a = games[["season","week","home_team","away_score"]].set_axis(["season","week","team","pa"], axis=1)
    b = games[["season","week","away_team","home_score"]].set_axis(["season","week","team","pa"], axis=1)
    t = t.merge(pd.concat([a, b]).dropna(), on=["season","week","team"], how="inner")
    pa = np.select([t.pa==0, t.pa<=6, t.pa<=13, t.pa<=20, t.pa<=27, t.pa<=34], [10,7,4,1,0,-1], -4)
    t["pts"] = t.def_sacks + 2*t.def_interceptions + 2*t.fumble_recovery_opp + 6*(t.def_tds+t.special_teams_tds) + 2*t.def_safeties + pa
    return t

def actuals(player_files, team_files, games):
    p = pd.concat([pd.read_csv(f, low_memory=False) for f in player_files]); p = p[p.season_type=="REG"].copy()
    p = p[p.position.isin(["QB","RB","FB","WR","TE","K"])]; p["position"] = p.position.replace("FB","RB")
    out = p[["player_id","player_display_name","season","week","team","opponent_team","position","attempts","carries","targets","fg_att"]].copy()
    k = p.position=="K"
    for f, v in FORMATS.items():
        out[f] = np.where(k, kicker(p), score(p, v, 4)); out[f+"6"] = np.where(k, kicker(p), score(p, v, 6))
    t = pd.concat([pd.read_csv(f, low_memory=False) for f in team_files]); t = defense(t[t.season_type=="REG"], games)
    dst = t[["season","week","team","opponent_team"]].assign(player_id="DST_"+t.team, player_display_name=t.team+" DST", position="DST")
    for f in FORMATS: dst[f] = t.pts; dst[f+"6"] = t.pts
    out = pd.concat([out, dst], ignore_index=True)
    out["key"] = np.where(out.position=="DST", "dst"+out.team, out.player_display_name.map(key))
    return out
