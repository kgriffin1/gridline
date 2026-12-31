"""Temporary: what PropLine's all-games request holds. Prints counts only."""
import os, sys, json, time, gzip, urllib.request, collections as C
sys.path.insert(0, "pipeline")
K = os.environ["PROPLINE_KEY"].strip(); B = "https://api.prop-line.com/v1/sports/football_nfl"; M = "player_pass_yds,player_pass_tds,player_rush_yds,player_reception_yds,player_receptions,player_pass_interceptions,player_fumbles_lost,player_anytime_td,player_2plus_td"
def go(p):
    t = time.time(); r = urllib.request.urlopen(urllib.request.Request(B+p, headers={"X-API-Key": K, "User-Agent": "gridline/1.0", "Accept": "application/json", "Accept-Encoding": "gzip"}), timeout=120); b = r.read()
    print(p.split("&")[0][:60], r.status, round(len(b)/1e6, 2), "MB sent", round(time.time()-t, 1), "s; left today:", r.headers.get("X-Daily-Remaining"), {k: v for k, v in r.headers.items() if k.lower().startswith("x-") and "remaining" in k.lower() or k.lower() in ("etag", "x-propline-hint")})
    return json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b)
d = go("/odds?includeDecided=true&markets="+M); ev = d if isinstance(d, list) else d.get("events", d.get("data")); print(type(d).__name__, len(ev), "games", collections if 0 else sorted(ev[0]))
print("live flags", C.Counter(str(e.get("live")) for e in ev), "kickoffs", sorted(e.get("commence_time", "") for e in ev)[:1], sorted(e.get("commence_time", "") for e in ev)[-1:])
books = C.Counter(b["key"] for e in ev for b in e["bookmakers"]); print("books", dict(books))
S = C.Counter(); side = C.defaultdict(set); fields = C.Counter(); mk = C.Counter(); tot = []; per = C.Counter()
for e in ev:
    for b in e["bookmakers"]:
        if b["key"] != "kalshi": continue
        for m in b["markets"]:
            mk[(m["key"], m.get("line_type"), m.get("period"), bool(m.get("suspended_at")))] += 1; fields.update("m."+k for k in m); q = {}
            for o in m["outcomes"]:
                fields.update("o."+k for k in o); n = str(o["name"]).lower(); side[(e["id"], m["key"], o.get("description") or m.get("description"), o.get("point"))].add(n); S[n] += 1; q.setdefault((o.get("description"), o.get("point")), {})[n] = o.get("price_decimal")
            tot += [1/a["over"]+1/a["under"] for a in q.values() if a.get("over") and a.get("under")]
print("kalshi markets", dict(mk)); print("sides", dict(S)); print("lines", len(side), "both sides", sum(len(v) > 1 for v in side.values())); print("points", C.Counter(str(k[3])[-2:] for k in side)); print("one-sided", C.Counter((k[1], *v) for k, v in side.items() if len(v) == 1)); print("fields", sorted(fields)); print("sum of asks", len(tot), round(sum(tot)/max(len(tot), 1), 3))
