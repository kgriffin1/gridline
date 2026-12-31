"""Temporary: which markets hold fantasy points? Prints names and counts only."""
import os, json, collections, propline as P
key, log = os.environ["PROPLINE_KEY"], {}
def tr(path):
    try: return P.call(path, key, log)
    except Exception as e: return str(e)[:80]
ev = tr("/events"); ev = ev if isinstance(ev, list) else ev.get("events", ev.get("data", [])) if isinstance(ev, dict) else print(ev) or []
print(len(ev), "events", list(ev[0]) if ev else "")
for e in ev[:3]:
    m = tr(f"/events/{e['id']}/markets"); s = json.dumps(m); ms = m if isinstance(m, list) else m.get("markets", m) if isinstance(m, dict) else m
    print(e.get("home_team"), type(m).__name__, len(s)); print(sorted({(x.get("key") or x.get("market_key")) if isinstance(x, dict) else x for x in ms}) if not isinstance(ms, str) else ms)
for k in ("player_fantasy_score","player_fantasy_points","player_fantasy_pts","player_fantasy_score_ppr"):
    o = tr(f"/odds?markets={k}"); L = o if isinstance(o, list) else o.get("events", o.get("data", [])) if isinstance(o, dict) else o
    if isinstance(L, str): print(k, L); continue
    c = collections.Counter(); g = collections.defaultdict(set); ex = {}
    for e in L:
        for b in e.get("bookmakers", []):
            for m in b["markets"]:
                c[b["key"], m["key"], m.get("dfs_odds_type")] += len(m["outcomes"]); ex.setdefault(b["key"], (sorted(m), sorted(m["outcomes"][0])))
                for x in m["outcomes"]: g[b["key"]].add(x.get("description") or m.get("description"))
    print(k, len(L), dict(c), {a: len(v) for a, v in g.items()}); print(ex)
    if ex:
        for e in L:
            for b in e.get("bookmakers", []):
                n = 0
                for m in b["markets"]:
                    for x in m["outcomes"]:
                        if n < 4 and e is L[0]: n += 1; print(b["key"], {q: x.get(q) for q in ("name","description","point","price","payout_multiplier","dfs_odds_type")})
print(log)
