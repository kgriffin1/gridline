"""Kicker and defense forecasts against Sleeper's own projections, 2021-2026. Runs on GitHub (kdst_study.yml), which can reach Sleeper; prints totals only."""
import json, os, sys, gzip, collections
sys.path.insert(0, "pipeline")
import sources as S
raw = sys.argv[1]; os.makedirs(raw, exist_ok=True); f = f"{raw}/p.json.gz"
if not os.path.exists(f):
    P = {}
    for s in range(2021, 2027):
        for w in range(1, 19 if s < 2026 else 17):
            u = f"https://api.sleeper.app/projections/nfl/{s}/{w}?season_type=regular&position[]=K&position[]=DEF"
            for r in json.loads(S.get(u)[0]):
                if r.get("stats"): P.setdefault(f"{s}-{w}", []).append([str(r["player_id"]), (r.get("player") or {}).get("position"), r.get("team"), r["stats"], r.get("updated_at") or r.get("last_modified"), r.get("date"), (r.get("player") or {}).get("first_name","")+" "+(r.get("player") or {}).get("last_name","")])
    json.dump(P, gzip.open(f, "wt"))
P = json.load(gzip.open(f, "rt")); C = collections.Counter(); K = collections.defaultdict(collections.Counter)
for k, L in P.items():
    for i, p, t, st, u, d, n in L:
        C[(k[:4], p)] += 1
        for c in st: K[(k[:4], p)][c] += 1
for k in sorted(C, key=str): print(k, C[k], dict(K[k].most_common(45)))
for k in ("2021-5","2024-8","2026-10"):
    for p in ("K","DEF"): print(k, [x for x in P.get(k, []) if x[1] == p][:1])
