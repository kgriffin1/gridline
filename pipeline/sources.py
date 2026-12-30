"""Downloads. Every raw response is saved before it is parsed, so a parsing bug never loses a day of odds."""
import os, re, io, gzip, json, time, datetime as dt, urllib.request, urllib.parse
import pandas as pd
from common import team

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
SERIES = {"KXNFLPASSYDS":"pass_yds","KXNFLPASSTDS":"pass_tds","KXNFLRSHYDS":"rush_yds","KXNFLRECYDS":"rec_yds","KXNFLREC":"rec","KXNFLTD":"tds","KXNFLPASSINT":"ints"}
ODDS = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"
MARKETS = {"player_pass_yds":"pass_yds","player_pass_tds":"pass_tds","player_rush_yds":"rush_yds","player_reception_yds":"rec_yds","player_receptions":"rec","player_anytime_td":"tds"}
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"
ECR = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/fp_latest_weekly.csv"
CODES = set("ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX JAC KC LV LAC LAR LA MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS WSH".split())

def get(url, tries=3):
    for i in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"props-projections/1.0"}), timeout=60)
            return r.read(), dict(r.headers)
        except Exception as e:
            code = getattr(e, "code", None)
            if code in (401, 403, 404, 422) or i == tries-1: raise
            time.sleep(3*(i+1))

def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path, "wt") as f: json.dump(obj, f)

def kalshi_raw():
    out = {}
    for s in SERIES:
        ev, cur = [], ""
        while True:
            q = urllib.parse.urlencode({"series_ticker":s,"status":"open","with_nested_markets":"true","limit":50,"cursor":cur})
            d = json.loads(get(f"{KALSHI}/events?{q}")[0]); ev += d.get("events", []); cur = d.get("cursor") or ""
            if not cur: break
            time.sleep(.2)
        out[s] = ev; time.sleep(.2)
    return out

def split_teams(tk):
    m = re.search(r"-\d\d[A-Z]{3}\d\d([A-Z]+)$", tk); s = m.group(1) if m else ""
    for i in (2, 3):
        if s[:i] in CODES and s[i:] in CODES: return team(s[:i]), team(s[i:])

def num(x):
    try: return float(x)
    except (TypeError, ValueError): return None

def usable(b, k):
    """Quote filter shared by the live feed and the backfill."""
    if b is None or k is None or k <= 0 or k > 1 or k < b: return False
    mid = (b+k)/2; return k-b <= min(.15, max(.04, .5*min(mid, 1-mid)))          # else too wide to mean anything at this price

def kalshi_quotes(raw):
    """-> rows: away, home, player, stat, n (X >= n), p, w, bid, ask"""
    rows = []
    for s, evs in raw.items():
        for e in evs:
            tm = split_teams(e.get("event_ticker",""))
            if not tm: continue
            for m in e.get("markets") or []:
                txt = " ".join(str(m.get(k) or "") for k in ("yes_sub_title","title","rules_primary")); sub = m.get("yes_sub_title") or m.get("title") or ""
                a = re.match(r"\s*(.+?)\s*:\s*(\d+)\+", sub) or re.match(r"\s*(?:Will )?(.+?)(?: to)? (?:record|have|score|get|throw)\w*\s+(\d+)\+", sub)
                if not a or re.search(r"D/ST|Defense", sub): continue
                b, k = num(m.get("yes_bid_dollars")), num(m.get("yes_ask_dollars"))
                if not usable(b, k): continue
                rows.append(dict(away=tm[0],home=tm[1],player=a.group(1).strip(),stat=SERIES[s],n=int(a.group(2)),p=(b+k)/2,w=1/(k-b+.01),bid=b,ask=k,book="Kalshi"))
    return centered(rows)

def centered(rows):
    """A ladder needs a usable quote near the middle. With only far-out strikes left, the fit would be guesswork, so the stat is dropped."""
    ok = {(r["player"], r["home"], r["stat"]) for r in rows if r["stat"]=="tds" or .2 <= r["p"] <= .8}
    return [r for r in rows if (r["player"], r["home"], r["stat"]) in ok]

def implied(o): return 100/(o+100) if o > 0 else -o/(-o+100)

def odds_raw(events, key):
    """One call per game, main + alternate lines, every US book for the same price."""
    out, left = [], None
    mk = ",".join([m for k in MARKETS for m in ([k] if k == "player_anytime_td" else [k, k+"_alternate"])]+["player_tds_over"])
    for eid in events:
        b, h = get(f"{ODDS}/events/{eid}/odds?"+urllib.parse.urlencode({"apiKey":key,"regions":"us","markets":mk,"oddsFormat":"american"}))
        out.append(json.loads(b)); left = num(h.get("x-requests-remaining") or h.get("X-Requests-Remaining"))
        if left is not None and left < 15: break
    return out, left

def odds_quotes(raw, names):
    """De-vig: two-sided lines proportionally; over-only ladders raised to the power that makes them agree with the main line."""
    acc = {}
    for ev in raw:
        aw, hm = names.get(ev.get("away_team")), names.get(ev.get("home_team"))
        for bk in ev.get("bookmakers", []):
            L = {}
            for m in bk.get("markets", []):
                st = "tds" if m["key"] == "player_tds_over" else MARKETS.get(m["key"].replace("_alternate",""))
                if not st: continue
                for o in m["outcomes"]:
                    pt = o.get("point"); pt = .5 if pt is None else pt
                    L.setdefault((o.get("description"), st), {}).setdefault(int(pt+.5) if pt % 1 else int(pt)+1, {})[o["name"]] = implied(o["price"])
            for (pl, st), d in L.items():
                two = {n: v["Over"]/(v["Over"]+v["Under"]) for n, v in d.items() if "Over" in v and "Under" in v}
                if two:
                    n0 = min(two, key=lambda n: abs(two[n]-.5)); g = np_log(two[n0])/np_log(d[n0]["Over"])
                for n, v in d.items():
                    raw_p = v.get("Over", v.get("Yes"))
                    if raw_p is None: continue
                    p = two[n] if n in two else (raw_p**g if two else raw_p/1.06)
                    acc.setdefault((aw, hm, pl, st, n), []).append((p, bk["title"]))
    rows = []
    for (aw, hm, pl, st, n), v in acc.items():
        p = sorted(x for x, _ in v)[len(v)//2]
        rows.append(dict(away=aw,home=hm,player=pl,stat=st,n=n,p=p,w=10.*len(v),bid=None,ask=None,book=", ".join(sorted({b for _, b in v})[:4])))
    return rows

def np_log(x):
    import math
    return math.log(min(max(x, 1e-6), 1-1e-6))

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
