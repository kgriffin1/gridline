"""Temporary: how PropLine's in-game lines look. Prints counts only."""
import os, json, time, gzip, urllib.request, collections as C, datetime as dt
K = os.environ["PROPLINE_KEY"].strip(); B = "https://api.prop-line.com/v1/sports/"
def go(p):
    r = urllib.request.urlopen(urllib.request.Request(B+p, headers={"X-API-Key": K, "User-Agent": "gridline/1.0", "Accept": "application/json", "Accept-Encoding": "gzip"}), timeout=120); b = r.read(); print(p[:50], round(len(b)/1e6, 2), "MB; left", r.headers.get("X-Daily-Remaining")); return json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b)
t = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
for rnd in range(3):
    d = go("basketball_nba/odds?includeDecided=true&markets=player_points,player_rebounds,player_assists"); now = dt.datetime.now(dt.timezone.utc); L = [e for e in d if e.get("live") or t(e["commence_time"]) < now]
    print("round", rnd, len(d), "games,", len(L), "started")
    for e in L:
        print(" started", round((now-t(e["commence_time"])).total_seconds()/3600, 2), "h ago, live flag", e.get("live"), {b["key"]: sum(len(m["outcomes"]) for m in b["markets"]) for b in e["bookmakers"]})
        for b in e["bookmakers"]:
            if b["key"] != "kalshi": continue
            O = [(m, o) for m in b["markets"] for o in m["outcomes"]]; age = sorted((now-t(o["last_seen_at"])).total_seconds() for m, o in O if o.get("last_seen_at")); up = sorted((now-t(m["last_update"])).total_seconds() for m, o in O if m.get("last_update"))
            print("  kalshi fields", sorted({k for m, o in O for k in o}), "\n  seen age s", [round(age[int(q*(len(age)-1))]) for q in (0, .25, .5, .75, 1)] if age else None, "update age", [round(up[int(q*(len(up)-1))]) for q in (0, .5, 1)] if up else None, "suspended", sum(bool(m.get("suspended_at")) for m, o in O), "decided", C.Counter(str(o.get("decided", o.get("result"))) for m, o in O))
            q = C.defaultdict(dict)
            for m, o in O: q[m["key"], o.get("description"), o.get("point")][o["name"].lower()] = (o.get("price_decimal"), o.get("last_seen_at") == max((x.get("last_seen_at") or "") for x in m["outcomes"]))
            sp = [1/v["over"][0]+1/v["under"][0]-1 for v in q.values() if v.get("over") and v.get("under") and v["over"][0] and v["under"][0]]; print("  lines", len(q), "two-sided", len(sp), "spread quartiles", [round(sorted(sp)[int(x*(len(sp)-1))], 3) for x in (0, .25, .5, .75, 1)] if sp else None)
    if not L: break
    time.sleep(60)
