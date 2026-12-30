"""Collects what the lineup test needs (site/data/lineups.json, made by pipeline/lineups.js): Sleeper's own weekly projections, and the regular season of a random sample of Megalabowl leagues,
an ordinary 12-team format the Fantasy Footballers run on Sleeper. Their public standings name the teams but not the leagues, so a random sample of teams is looked up through Sleeper's documented API,
and only the contest league is kept. What is stored: player lists, starters and scores, with no league, team or owner. Sleeper asks for fewer than 1,000 calls a minute; this makes at most 600.
python pipeline/lineups.py 2026 1-14 200 out.json.gz"""
import collections, gzip, json, random, re, sys, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import sources as S

PAGE = "https://www.thefantasyfootballers.com/megalabowl/standings/"
API, POS = "https://api.sleeper.app/", "&".join(f"position[]={p}" for p in ("QB","RB","WR","TE","K","DEF"))
_lock, _next = threading.Lock(), [0.]
def js(u):
    """One call, spaced so that all threads together stay near 600 a minute"""
    with _lock: at = max(time.monotonic(), _next[0]); _next[0] = at+.1
    time.sleep(max(0, at-time.monotonic())); return json.loads(S.get(API+u)[0])

def board(season, w):
    """Sleeper's projections for one week: {player id: {stat: value}}"""
    out = {}
    for r in js(f"projections/nfl/{season}/{w}?season_type=regular&{POS}"):
        s = {k: round(v, 3) for k, v in (r.get("stats") or {}).items() if isinstance(v, (int, float)) and v and not k.startswith(("adp", "pos_adp", "rank", "gms"))}
        if s: out[str(r["player_id"])] = s
    return out

def leagues(season, n, seed=16):
    """n different contest leagues, found through randomly chosen teams on the standings page"""
    names = sorted(set(re.findall(r'"sleeper_username"\s*:\s*"([^"]+)"', S.get(PAGE)[0].decode("utf8", "replace")))); random.Random(seed).shuffle(names); found, miss = {}, 0
    def one(u):
        try: i = (js("v1/user/"+urllib.parse.quote(json.loads(f'"{u}"'), safe="")) or {}).get("user_id"); return [l for l in js(f"v1/user/{i}/leagues/nfl/{season}") if re.search("mega ?la ?bowl", l["name"], re.I)] if i else []
        except Exception as e: print("a lookup failed:", type(e).__name__, getattr(e, "code", "")); return []
    with ThreadPoolExecutor(12) as ex:
        for k in range(0, len(names), 40):
            for L in ex.map(one, names[k:k+40]): miss += not L; found.update({l["league_id"]: l for l in L})
            if len(found) >= n or k > 3*n: break
    print(len(names), "teams listed;", len(found), "leagues found;", miss, "lookups without one"); return list(found.values())[:n]

def collect(season, weeks, n):
    A = leagues(season, n); kind = lambda l: json.dumps([l["roster_positions"], {k: v for k, v in sorted(l["scoring_settings"].items()) if v}, l["total_rosters"]]); top = collections.Counter(map(kind, A)).most_common(3); print("formats:", [c for _, c in top], "with an earlier season:", sum(bool(l.get("previous_league_id") and l["previous_league_id"] != "0") for l in A)); A = [l for l in A if kind(l) == top[0][0]]
    def one(l):
        try: return [[dict(p=t.get("players") or [], s=t.get("starters") or [], pts=t.get("custom_points") or t.get("points") or 0, pp=t.get("players_points") or {}, m=t.get("matchup_id")) for t in js(f"v1/league/{l['league_id']}/matchups/{w}")] for w in weeks]
        except Exception as e: print("a league failed:", type(e).__name__, getattr(e, "code", "")); return None
    with ThreadPoolExecutor(12) as ex: L = [x for x in ex.map(one, A) if x]
    return dict(season=season, weeks=weeks, slots=A[0]["roster_positions"], scoring=A[0]["scoring_settings"], leagues=L, proj={w: board(season, w) for w in weeks})

if __name__ == "__main__":
    a, _, b = sys.argv[2].partition("-"); d = collect(int(sys.argv[1]), list(range(int(a), int(b or a)+1)), int(sys.argv[3])); json.dump(d, gzip.open(sys.argv[4], "wt"), separators=(",", ":"))
    print(len(d["leagues"]), "leagues;", d["slots"], {k: v for k, v in d["scoring"].items() if v}, {w: len(d["proj"][w]) for w in d["weeks"]})
