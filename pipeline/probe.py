"""Temporary: do the exchange prices PropLine passes on match the direct feed? Prints counts only."""
import os, sys, json, gzip, urllib.request, collections as C, time
sys.path.insert(0, "pipeline"); import sources as S, live, propline as P, run; from common import key
def feed():
    r = urllib.request.urlopen(urllib.request.Request("https://api.prop-line.com/v1/sports/football_nfl/odds?bookmakers=kalshi&includeDecided=true&markets="+",".join(P.STAT), headers={"X-API-Key": os.environ["PROPLINE_KEY"].strip(), "User-Agent": "gridline/1.0", "Accept-Encoding": "gzip"}), timeout=120); b = r.read(); print(round(len(b)/1e6, 2), "MB"); return json.loads(gzip.decompress(b))
nm = {v: t for t, v in run.FULL.items()}; a = live.quotes(S.kalshi_raw()); raw = feed(); b = {}; T = {}
for e in raw:
    for bk in e["bookmakers"]:
        for m in bk["markets"]:
            for o in m["outcomes"]:
                n = str(o["name"]).lower(); pt = o.get("point"); pt = P.YESNO[m["key"]]-.5 if m["key"] in P.YESNO and pt is None else pt; T.setdefault((nm[e["home_team"]], key(o.get("description") or m.get("description")), P.STAT[m["key"]], int(pt)+1), {})["o" if n in ("over","yes") else "u"] = o.get("price_decimal")
for k, v in T.items(): b[k] = (round(1-1/v["u"], 3) if v.get("u") else 0., round(1/v["o"], 3) if v.get("o") else 1.)
A = {(h, p, s, n): (x, y) for (h, p), D in a.items() for s, L in D.items() for n, x, y in L}; both = set(A)&set(b); good = {k for k in A if S.usable(*A[k])}
print("direct", len(A), "PropLine", len(b), "both", len(both), "usable direct", len(good), "of which PropLine has", len(good&set(b)), "usable PropLine", sum(S.usable(*v) for v in b.values()))
d = [abs(A[k][0]-b[k][0]) for k in both]+[abs(A[k][1]-b[k][1]) for k in both]; g = [abs(sum(A[k])/2-sum(b[k])/2) for k in good&both]; print("same price", round(sum(x < .0051 for x in d)/len(d), 3), "within 2c", round(sum(x < .0251 for x in d)/len(d), 3), "| usable: average gap of midpoints", round(sum(g)/len(g), 4), "within 1c", round(sum(x < .0101 for x in g)/len(g), 3))
print("missing usable by stat", C.Counter(k[2] for k in good-set(b)), "of", C.Counter(k[2] for k in good)); print("only in PropLine", C.Counter(k[2] for k in set(b)-set(A))); print("odd names", len({k[:2] for k in b}-{k[:2] for k in A}), "of", len({k[:2] for k in b}))
print("yes/no both sides", C.Counter((k[3], bool(v.get("o")), bool(v.get("u"))) for k, v in T.items() if k[2] == "tds"))
