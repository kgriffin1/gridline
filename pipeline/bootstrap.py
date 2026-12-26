"""One-off import of the FanDuel-based weekly projections published at github.com/dkori/odds-derived-ff-projections (weeks 5-16, 2026).
That archive stores fitted curves, not raw lines. Turnovers and the 6-pt passing-TD version are added here from nflverse history."""
import sys, glob, re, json
from project import *

def convert(d, roster, sched, model):
    out = []; miss = []
    for nm, p in d["players"].items():
        pos = next((x for x in (p.get("positions") or [p.get("position")]) if x in SKILL), None); tm = team(str(p.get("nfl_team") or "").upper())
        r = roster.find(nm, (tm,) if tm in sched else (), pos)
        if r: pos, tm = pos or r["pos"], tm if tm in sched else r["team"]
        if pos not in SKILL or tm not in sched: miss.append(nm); continue
        S = p.get("scorings") or {"half_ppr": p}; f = lambda s, u: np.interp(u, s["quantiles"]["levels"], s["quantiles"]["values"])
        u = (np.arange(20000)+.5)/20000; b = base(sched, r, nm, pos, tm)
        if pos == "QB":
            rng = np.random.default_rng(sum(map(ord, nm))); x = f(S["half_ppr"], u); T = turnovers((u*5).astype(int), model, rng)
            C = np.cumsum(model["qb"]["td_by_score"], 1)[np.digitize(x, model["qb"]["td_edges"])]; td = (rng.random(len(u))[:,None] > C[:,:-1]).sum(1)
            X = {"p4": x-T, "p6": x-T+2*td}
        else:
            X = {k: f(S[n], u) for k, n in (("std","standard"),("half","half_ppr"),("ppr","ppr")) if n in S}
        b.update(src="props", book="FanDuel", asof=min(d["generated_at"][:16]+"Z", b["ko"]), mk=p.get("markets_present"), arch=1, yahoo=p.get("yahoo_proj"),
                 q={k: ints(np.quantile(x, LEVELS)) for k,x in X.items()}, m={k: round(float(x.mean()),2) for k,x in X.items()})
        if "std" in X and "ppr" in X: b["stats"] = {"rec": round(float(X["ppr"].mean()-X["std"].mean()),2)}
        out.append(b)
    return out, miss
