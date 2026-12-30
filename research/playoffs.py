"""Collects public Sleeper leagues to check the trade analyzer's playoff odds: settings, weekly rosters and scores, standings and brackets of 2026, and last season's settings and brackets. Follows leaguemates out from one league.
Nothing that names a league, team or person is stored or printed. python research/playoffs.py 300 out.jsonl.gz (starting league read from the workflow's event file) | settings out.jsonl.gz"""
import collections, gzip, json, os, random, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "pipeline"); import crawl as C
KEEP = ("playoff_teams","playoff_week_start","playoff_round_type","playoff_seed_type","playoff_type","divisions","league_average_match","type","last_scored_leg","best_ball")

def pack(l, full):
    i = l["league_id"]; s = l["settings"]; W = range(1, 18 if full else 19)
    with ThreadPoolExecutor(6) as ex: b, R, *M = ex.map(lambda u: C.get(f"v1/league/{i}/{u}", []), ["winners_bracket", "rosters", *[f"matchups/{w}" for w in W]])
    ros = [dict(id=r["roster_id"], ir=(r.get("reserve") or [])+(r.get("taxi") or []), **{k: (r.get("settings") or {}).get(k) for k in ("wins","losses","ties","fpts","fpts_decimal","fpts_against","fpts_against_decimal","division")}) for r in R]
    wk = {w: [[t["roster_id"], t.get("matchup_id"), t["custom_points"] if t.get("custom_points") is not None else t.get("points") or 0]+([t.get("players") or []] if full else []) for t in T] for w, T in zip(W, M) if T}
    return dict(season=int(l["season"]), n=l["total_rosters"], set={k: s.get(k) for k in KEEP}, slots=l["roster_positions"], scoring={k: v for k, v in l["scoring_settings"].items() if v} if full else None, bracket=b, rosters=ros, weeks=wk)

if __name__ == "__main__":
    if sys.argv[1] != "settings":
        n, start = int(sys.argv[1]), json.load(open(os.environ["GITHUB_EVENT_PATH"]))["inputs"]["start"].strip(); R = random.Random(5); seen_l, seen_u, wave, got = {start}, set(), [start], 0; f = gzip.open(sys.argv[2], "wt", 5)
        while wave and got < n:
            U = [u["user_id"] for l in wave[:80] for u in C.get(f"v1/league/{l}/users", []) if u["user_id"] not in seen_u]; U = list(dict.fromkeys(U)); R.shuffle(U); seen_u.update(U); wave = []
            for k in range(0, len(U), 24):
                with ThreadPoolExecutor(12) as ex: A = [l for L in ex.map(lambda u: C.get(f"v1/user/{u}/leagues/nfl/2026", []), U[k:k+24]) for l in L]
                new = []
                for l in A:
                    if l["league_id"] not in seen_l: seen_l.add(l["league_id"]); new += [l] if C.ordinary(l) else []
                wave += [l["league_id"] for l in new]
                for l in new:
                    if got >= n: break
                    old = C.get(f"v1/league/{l['previous_league_id']}") if l.get("previous_league_id") not in (None, "", "0") else None; x = [pack(l, True)]+([pack(old, False)] if old and C.ordinary(old) else []); f.write(json.dumps(x, separators=(",", ":"))+"\n"); got += 1
                print(got, "leagues", flush=True)
                if got >= n: break
            R.shuffle(wave)
        f.close(); print("left out", dict(C.why))
    L = [json.loads(x) for x in gzip.open(sys.argv[2], "rt")]; T = collections.Counter(); Q = collections.defaultdict(collections.Counter); D = collections.Counter(); S = collections.Counter()
    for x in L:
        for y in x:
            s = y["set"]; T[(y["season"], "teams in", s["playoff_teams"], "of", y["n"])] += 1; D[("divisions", s["divisions"] or 0)] += 1; D[("median game", s["league_average_match"] or 0)] += 1; b = y["bracket"]
            if y["season"] != 2025 or not b: continue
            k = (s["playoff_round_type"] or 0, s["playoff_seed_type"] or 0); st = s["playoff_week_start"]; top = max(m["r"] for m in b); at = {}
            for m in b:                                    # in which weeks did the two teams of each bracket game meet?
                if m.get("t1") and m.get("t2") and (m["r"] == 1 or m.get("p") == 1 or m.get("t1_from") or m.get("t2_from")): at.setdefault(m["r"], collections.Counter()).update([tuple(int(w)-st for w, G in y["weeks"].items() if int(w) >= st and len({g[1] for g in G if g[0] in (m["t1"], m["t2"])}) == 1 and all(g[1] is not None for g in G if g[0] in (m["t1"], m["t2"])))])
            Q[("round type, seed type", k, "teams", s["playoff_teams"], "rounds", top)][str({r: c.most_common(1)[0][0] for r, c in sorted(at.items())})] += 1
    for k, v in sorted(T.items(), key=lambda z: -z[1])[:14]: print(k, v)
    print(dict(D)); [print(k, v.most_common(3)) for k, v in sorted(Q.items(), key=str)]
    # do records, then points for, then points against give the seeds the bracket really used? Seeds are read off the first round and the byes
    ok = collections.Counter()
    for x in L:
        for y in x:
            s = y["set"]; b = y["bracket"]; N = s["playoff_teams"] or 0
            if not b or not N or any(r["wins"] is None for r in y["rosters"]): continue
            pf = lambda r, a="fpts": (r[a] or 0)+(r[a+"_decimal"] or 0)/100; inn = {t for m in b for t in (m.get("t1"), m.get("t2")) if t and (m["r"] == 1 or m["r"] == 2 and not (m.get("p") or 0) > 1)}
            key = lambda r: (r["wins"]+.5*(r["ties"] or 0), pf(r), pf(r, "fpts_against")); o = sorted(y["rosters"], key=key, reverse=True); dv = s["divisions"] or 0
            if dv > 1: lead = [next((r for r in o if r["division"] == d), None) for d in range(1, dv+1)]; lead = sorted([r for r in lead if r], key=key, reverse=True); o = lead+[r for r in o if r not in lead]
            ok[(y["season"], "divisions" if dv > 1 else "one table", "same teams" if {r["id"] for r in o[:N]} == inn else "different")] += 1
            r1 = [{m["t1"], m["t2"]} for m in b if m["r"] == 1 and m.get("t1") and m.get("t2")]; B = 2
            while B < N: B *= 2
            want = [{o[i]["id"], o[B-1-i]["id"]} for i in range(B-N, B//2)]; ok[(y["season"], "divisions" if dv > 1 else "one table", "same first round" if all(p in r1 for p in want) else "different first round")] += 1
    for k, v in sorted(ok.items(), key=str): print(k, v)
