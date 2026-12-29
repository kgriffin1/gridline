"""Collects what the lineup test needs (site/data/lineups.json, made by pipeline/lineups.js): Sleeper's own weekly projections, what players scored, and the teams of a random sample of
Scott Fish Bowl leagues. The contest publishes its league links itself; the list is read from github.com/tefirman/sfb-odds. Only player lists, starters and scores are kept, in a random order:
no league, team or owner. Sleeper asks for fewer than 1,000 calls a minute; this makes about 300.
python pipeline/lineups.py 2026 1-16 120 out.json.gz"""
import csv, gzip, io, json, random, sys, time
from concurrent.futures import ThreadPoolExecutor
import sources as S

LIST = "https://raw.githubusercontent.com/tefirman/sfb-odds/main/inputs/leagues.csv"
API, POS = "https://api.sleeper.app/", "&".join(f"position[]={p}" for p in ("QB","RB","WR","TE","K","DEF"))
def js(u): time.sleep(.75); return json.loads(S.get(API+u)[0])

def board(kind, season, w):
    """Sleeper's projections or stats for one week: {player id: {stat: value}}"""
    out = {}
    for r in js(f"{kind}/nfl/{season}/{w}?season_type=regular&{POS}"):
        s = {k: round(v, 3) for k, v in (r.get("stats") or {}).items() if isinstance(v, (int, float)) and v and not k.startswith(("adp", "pos_rank", "rank", "gms"))}
        if s: out[str(r["player_id"])] = dict(s, **({"_at": r["updated_at"]} if r.get("updated_at") else {}))
    return out

def collect(season, weeks, n, seed=16):
    ids = [r["league_id"] for r in csv.DictReader(io.StringIO(S.get(LIST)[0].decode())) if r["platform"] == "sleeper"]; random.Random(seed).shuffle(ids); ids = ids[:n]
    def one(i):
        try: return [[dict(p=t.get("players") or [], s=t.get("starters") or [], pts=t.get("points"), m=t.get("matchup_id")) for t in js(f"v1/league/{i}/matchups/{w}")] for w in weeks]
        except Exception as e: print("a league failed:", type(e).__name__, getattr(e, "code", "")); return None
    l = js(f"v1/league/{ids[0]}")
    with ThreadPoolExecutor(4) as ex: L = [x for x in ex.map(one, ids) if x]
    return dict(season=season, weeks=weeks, slots=l["roster_positions"], scoring=l["scoring_settings"], leagues=L, proj={w: board("projections", season, w) for w in weeks}, stat={w: board("stats", season, w) for w in weeks})

if __name__ == "__main__":
    a, _, b = sys.argv[2].partition("-"); d = collect(int(sys.argv[1]), list(range(int(a), int(b or a)+1)), int(sys.argv[3])); json.dump(d, gzip.open(sys.argv[4], "wt"), separators=(",", ":"))
    print(len(d["leagues"]), "leagues;", {w: (len(d["proj"][w]), len(d["stat"][w])) for w in d["weeks"]})
