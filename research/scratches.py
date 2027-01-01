"""Players who sat out a week of 2026 and had no saved forecast, because Weeks 1 to 16 only kept those who still had betting lines near kickoff. Writes data/scratches.json:
{week: {Sleeper id: [name, position, team, opponent, {scoring: average}, {scoring: spread}, {stat: average}, 1 if the final injury report ruled him out]}}
The forecast is the app's own model (pipeline/skill.py), with only what was known before that week: games up to then, the depth chart, the injury report. Game-day inactives are not marked, since nobody knew yet.
Run by hand: python research/scratches.py [folder that keeps the downloads]"""
import json, os, sys, warnings; warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pipeline"))
import numpy as np, pandas as pd
import fit_skill as F, skill as K, projected as PR
from ladders import simulate, quantiles
from export import spread

folder = sys.argv[1] if len(sys.argv) > 1 else "/tmp/nfl"; F.FIRST = 2024; B, D, _, G, people = F.load(2026, folder); rd = lambda n: pd.read_csv(f"{folder}/{n}.csv", low_memory=False)
R = rd("roster_weekly_2026"); off = K.away(R[["season","week","game_type","status","gsis_id"]]); I = K.hurt(rd("injuries_2026"), off); M, model = json.load(open("data/skill_model.json")), json.load(open("data/model.json"))
sid = R.dropna(subset=["sleeper_id","gsis_id"]).drop_duplicates("gsis_id").set_index("gsis_id").sleeper_id.astype(int).astype(str); out = {}
for w in range(1, 17):
    t = 202600+w; have = {p["id"] for p in json.load(open(f"data/projections/2026-{w:02d}.json"))["players"]}; A = K.games(G, t); d = D[D.t == t]
    r = R[(R.week == w)&(R.game_type == "REG")&R.position.isin(K.POS)].drop_duplicates("gsis_id"); who = pd.DataFrame(dict(id=r.gsis_id, tm=r.team.map(K.team), pos=r.position)); seen = set(B[(B.t < t)&(B.t >= t-6)].id)|set(d.id)
    who = who[who.tm.isin(A)&who.id.isin(seen)&~who.id.map(lambda i: (t, i) in off)]; q = I[I.t == t]; st = dict(zip(q.id, q.st)); played = set(B[B.t == t].id); name = dict(zip(r.gsis_id, r.full_name)); T = out[str(w)] = {}
    for x in K.rows(K.predict(M, K.look(B, D, I, G, people, t, who, M["prior"]))):
        s = sid.get(x["gsis"])
        if not s or s in have or x["gsis"] in played or PR.points(x["stats"]) < 2 or (x["pos"] == "QB" and not x["start"] and st.get(x["gsis"]) not in K.GONE): continue
        X, means = simulate(x["pos"], PR.dists(x["pos"], x["stats"], model), model, n=8000); S_ = {k: round(v[0], 3) for k, v in means.items() if k not in ("move","bonus","chance")}
        T[s] = [name[x["gsis"]], x["pos"], x["team"], A[x["team"]]["opp"], {k: round(float(v.mean()), 2) for k, v in X.items()}, {k: round(spread([int(round(z*10)) for z in quantiles(v)]), 2) for k, v in X.items()}, S_, int(st.get(x["gsis"]) in K.GONE)]
    print(w, len(T), "sat out with no forecast,", sum(1-v[7] for v in T.values()), "of them not ruled out beforehand:", ", ".join(v[0] for v in sorted(T.values(), key=lambda v: -max(v[4].values())) if not v[7])[:160])
json.dump(out, open("data/scratches.json","w"), separators=(",",":"), ensure_ascii=False)
