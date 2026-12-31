"""Downloads: nflverse files and Sleeper. Betting lines come from propline.py."""
import os, re, io, json, time, urllib.request
import pandas as pd

NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"

def get(url, tries=3):
    for i in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"props-projections/1.0"}), timeout=60)
            return r.read(), dict(r.headers)
        except Exception as e:
            code = getattr(e, "code", None)
            if code in (401, 403, 404, 422) or i == tries-1: raise
            time.sleep(3*(i+1))

def csv(url): return pd.read_csv(io.BytesIO(get(url)[0]), low_memory=False)

WEEKLY = "https://api.sleeper.app/projections/nfl/{}/{}?season_type=regular&"+"&".join("position[]="+p for p in ("QB","RB","WR","TE","K","DEF"))

def sleeper_week(season, week):
    """Sleeper's own weekly projections, with every player's injury status as of the last ten minutes. The full player file has the same statuses, but Sleeper asks for no more than one call a day to that one."""
    d = json.loads(get(WEEKLY.format(season, week))[0]); assert len(d) > 1000, "short answer"; return d

def sleeper_status(path, season, week, rows=None):
    """Who is hurt, read again on every update: id -> [status, body part]"""
    now = pd.Timestamp.now("UTC"); st = {}
    for x in rows or sleeper_week(season, week):
        p = x.get("player") or {}
        if p.get("injury_status") and p.get("position") != "DEF": st[str(x["player_id"])] = [p["injury_status"], p.get("injury_body_part") or ""]
    assert len(st) > 20, "hardly anyone hurt: the format may have changed"
    json.dump({"at": now.strftime("%Y-%m-%dT%H:%MZ"), "st": st}, open(path, "w"), separators=(",", ":"))

CHART, CLUBS = "https://api.sleeper.app/players/nfl/{}/depth_chart", "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS".split()

def spots(c):
    """One team's Sleeper depth chart -> {id: [position, number]}. Quarterbacks, backs and tight ends count along their row. Receivers have a row per spot: WR1, WR2 and WR3 are the starters, then the second string in the same order, and so on."""
    w = sorted((k for k in c if re.fullmatch(r"WR\d*", k)), key=lambda k: int(k[2:] or 1)); rows = {p: list(c.get(p) or []) for p in ("QB","RB","TE")}
    rows["WR"] = [c[k][i] for i in range(max([len(c[k] or []) for k in w] or [0])) for k in w if i < len(c[k] or [])]; out = {}
    for p, L in rows.items():
        for n, i in enumerate(dict.fromkeys(map(str, L)), 1): out.setdefault(i, [p, n])
    return out

def depth_charts(path, load=None):
    """Every team's depth chart as Sleeper shows it, for the RB1 and WR2 labels only. If any team fails, the last file stays."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as ex: C = list(ex.map(load or (lambda t: json.loads(get(CHART.format(t))[0])), CLUBS))
    dc = {}
    for t, c in zip(CLUBS, C):
        s = spots(c); assert {"QB","RB","WR","TE"} <= {p for p, _ in s.values()}, f"{t}: no full depth chart"; dc.update(s)
    json.dump({"at": pd.Timestamp.now("UTC").strftime("%Y-%m-%dT%H:%MZ"), "dc": dc}, open(path, "w"), separators=(",", ":"))

HALF = dict(pass_yd=.04, pass_td=4, pass_int=-1, pass_2pt=2, rush_yd=.1, rush_td=6, rush_2pt=2, rec=.5, rec_yd=.1, rec_td=6, rec_2pt=2, fum_lost=-2)
def sleeper_points(rows):
    """Sleeper's projection for each player in half PPR with 4-point passing touchdowns"""
    o = {str(x["player_id"]): sum(v*((x.get("stats") or {}).get(k) or 0) for k, v in HALF.items()) for x in rows}; return {i: v for i, v in o.items() if v > 0}

def box_scores(season):
    """This season's and last season's player box scores, for recent usage."""
    return pd.concat([csv(f"{NFLVERSE}/stats_player/stats_player_week_{y}.csv") for y in (season-1, season)], ignore_index=True)
