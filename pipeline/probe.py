"""Temporary: does PropLine's injury report match what the app reads now? Prints counts only."""
import os, sys, json, collections as C; sys.path.insert(0, "pipeline")
import propline as P, sources as S; from common import key
log = {}; b = P.BASE; r = P.call("/injuries", os.environ["PROPLINE_KEY"].strip(), log); L = r["players"]; L = L if isinstance(L, list) else [dict(v, name=k) if isinstance(v, dict) else dict(name=k, rows=v) for k, v in L.items()]; print("count", r.get("count"), type(r["players"]).__name__); print(type(r).__name__, list(r)[:8] if isinstance(r, dict) else "", len(L), "rows; fields", sorted(L[0]) if L else "")
if L and not any(k in L[0] for k in ("status",)): print({k: (type(v).__name__, len(v) if hasattr(v, "__len__") else "") for k, v in L[0].items()})
rows = [y for x in L for y in (x.get("players") or x.get("injuries") or [x])]; nm = lambda x: x.get("player_name") or x.get("player") or x.get("name") or (x.get("athlete") or {}).get("name"); print("status", C.Counter(str(x.get("status")) for x in rows).most_common(12))
J = {key(nm(x)): x.get("status") for x in rows if nm(x)}; cur = json.load(open("site/data/current.json"))["players"]; W = {str(x["player_id"]): x["player"].get("injury_status") for x in S.sleeper_week(2026, 17)}
T = C.Counter((W.get(p["id"]) or "-", J.get(key(p["name"])) or "-") for p in cur if p["pos"] != "DST"); print("Sleeper, PropLine:", T.most_common(20)); print("left today", log)
try:
    u = P.call("/lineups", os.environ["PROPLINE_KEY"].strip(), log); u = u if isinstance(u, list) else u.get("games", u.get("events", u.get("data", u))); print("lineups", type(u).__name__, len(u), sorted(u[0])[:14] if isinstance(u, list) and u else "")
except Exception as e: print("lineups", e)
