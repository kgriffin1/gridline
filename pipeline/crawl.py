"""Collects ordinary Sleeper leagues for the lineup test by following leaguemates outward from one user, through Sleeper's documented read-only API: that user's leagues, then the leagues of everyone in them,
and so on until there are enough. Best ball and chopped leagues are left out. Each league's earlier seasons are followed back through previous_league_id.
Stored: scoring, spots, player lists, starters and scores, in a random order. No league, team or member is stored or printed. Sleeper asks for fewer than 1,000 calls a minute; this makes at most 600.
python pipeline/crawl.py 1000 out.jsonl.gz, with the starting user in the workflow's input (read from the event file, so it doesn't end up in the log)"""
import collections, gzip, json, os, random, re, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import lineups as L

NOW, FIRST, SPOTS = 2026, 2020, {"QB","RB","WR","TE","FLEX","SUPER_FLEX","REC_FLEX","WRRB_FLEX"}
why = collections.Counter()

def ordinary(l):
    """A head-to-head league people set lineups in"""
    s = l.get("settings") or {}; ok = lambda t, x: why.update([t]) or False if x else True
    return (ok("not NFL or not played", l.get("sport") != "nfl" or l.get("season_type") != "regular" or l.get("status") not in ("in_season","post_season","complete")) and ok("best ball", s.get("best_ball")) and
            ok("chopped", s.get("type") == 3 or any("chop" in k and s[k] for k in s) or re.search(r"chop|guillotine|survivor|elimin", l.get("name") or "", re.I)) and ok("small or few spots", (l.get("total_rosters") or 0) < 6 or sum(p in SPOTS for p in l.get("roster_positions") or []) < 5))

def get(u, d=None):
    try: x = L.js(u); return d if x is None else x
    except Exception as e: why.update([f"call failed: {type(e).__name__} {getattr(e, 'code', '')}"]); return d

def season(l, weeks):
    """One league season: every regular-season week we have forecasts for, or None if it isn't a normal season"""
    po = (l["settings"].get("playoff_week_start") or 0) or 18; W = [w for w in weeks if w < po]; taxi = {r["roster_id"]: set(r.get("taxi") or []) for r in get(f"v1/league/{l['league_id']}/rosters", [])}; out, full = {}, 0
    for w in W:
        T = get(f"v1/league/{l['league_id']}/matchups/{w}", [])
        if not any((t.get("points") or 0) > 0 for t in T): continue
        full += sum(len(t.get("players") or []) >= 8 for t in T) >= .8*l["total_rosters"]
        out[w] = [dict(p=[i for i in t.get("players") or [] if i not in taxi.get(t["roster_id"], ())], s=t.get("starters") or [], pts=t["custom_points"] if t.get("custom_points") is not None else t.get("points") or 0, pp=t.get("players_points") or {}, m=t.get("matchup_id")) for t in T]
    pairs = sum(any(t["m"] is not None for t in T) for T in out.values())
    if len(out) < 3 or full < .8*len(out) or pairs < .8*len(out): why.update(["season dropped: teams emptied out" if len(out) >= 3 and full < .8*len(out) else "season dropped: no matchups or too short"]); return None
    return dict(season=int(l["season"]), n=l["total_rosters"], kind={0:"redraft",1:"keeper",2:"dynasty"}.get(l["settings"].get("type"), "other"), slots=l["roster_positions"], scoring={k: v for k, v in l["scoring_settings"].items() if v}, weeks=out)

def history(l, have):
    """This season and every earlier one, newest first"""
    out = []; first = season(l, have[NOW])
    if not first: return []
    out.append(first)
    while l.get("previous_league_id") not in (None, "", "0"):
        l = get(f"v1/league/{l['previous_league_id']}")
        if not l or int(l["season"]) < FIRST: break
        if int(l["season"]) in have and ordinary(l): x = season(l, have[int(l["season"])]); out += [x] if x else []
    return out

def crawl(user, n, have, seed=16):
    R = random.Random(seed); me = (get("v1/user/"+urllib.parse.quote(user.strip().lstrip("@"), safe="")) or {}).get("user_id"); assert me, "no such user"
    seen_u, seen_l, out, wave, depth, sizes = {me}, set(), [], [me], 0, []
    with ThreadPoolExecutor(16) as ex:
        while wave and len(out) < n:
            R.shuffle(wave); nxt = []; sizes.append([len(wave), 0])
            for k in range(0, len(wave), 30):                                            # thirty people at a time, in random order, until there are enough leagues
                new = []
                for A in ex.map(lambda u: get(f"v1/user/{u}/leagues/nfl/{NOW}", []), wave[k:k+30]):
                    for l in A:
                        if l["league_id"] not in seen_l: seen_l.add(l["league_id"]); new += [l] if ordinary(l) else []
                R.shuffle(new); new = new[:n+15-len(out)]; H = list(ex.map(lambda l: history(l, have), new)); keep = [(l, h) for l, h in zip(new, H) if h]; out += [h for _, h in keep]; sizes[-1][1] += len(keep)
                for U in ex.map(lambda l: get(f"v1/league/{l['league_id']}/users", []), [l for l, _ in keep]):
                    for u in U:
                        if u["user_id"] not in seen_u: seen_u.add(u["user_id"]); nxt.append(u["user_id"])
                print("wave", depth, "people", min(k+30, len(wave)), "of", len(wave), "leagues", len(out), flush=True)
                if len(out) >= n: break
            wave = nxt; depth += 1
    out = out[:n]; print("waves [people, leagues]:", sizes, "left out:", dict(why)); return out

if __name__ == "__main__":
    have = {NOW: sorted(map(int, json.load(open("site/data/weeks.json"))["wk"]))}; have.update({s: sorted(map(int, json.load(gzip.open(f"data/past/{s}.json.gz"))["wk"])) for s in range(FIRST, NOW)})
    user = json.load(open(os.environ["GITHUB_EVENT_PATH"]))["inputs"]["user"]; out = crawl(user, int(sys.argv[1]), have); random.Random(5).shuffle(out)
    print(len(out), "leagues;", sum(map(len, out)), "league seasons:", dict(sorted(collections.Counter(x["season"] for h in out for x in h).items())), dict(collections.Counter(h[0]["kind"] for h in out)), "teams", dict(collections.Counter(h[0]["n"] for h in out)))
    print("spots:", collections.Counter("superflex" if "SUPER_FLEX" in h[0]["slots"] or h[0]["slots"].count("QB") > 1 else "one QB" for h in out), "catches:", collections.Counter(h[0]["scoring"].get("rec", 0) for h in out))
    used = {s: sorted({int(w) for h in out for x in h if x["season"] == s for w in x["weeks"]}) for s in have}
    with ThreadPoolExecutor(16) as ex: P = {s: dict(zip(W, ex.map(lambda w: L.board(s, w), W))) for s, W in used.items() if W}
    print("projections per week:", {s: [len(x) for x in p.values()] for s, p in P.items()}); f = gzip.open(sys.argv[2], "wt"); f.write(json.dumps(dict(proj=P), separators=(",", ":"))+"\n")      # one line per league, so the file can be read a league at a time
    for h in out: f.write(json.dumps(h, separators=(",", ":"))+"\n")
    f.close()
