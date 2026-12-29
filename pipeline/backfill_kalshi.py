"""Fetches the last pre-game Kalshi quotes for games already played: python pipeline/backfill_kalshi.py 2026 [--probe]
Writes data/history/<season>/wNN.json: one entry per game with rows [stat, player, n, bid, ask], quoted one hour before kickoff.
Recently settled markets sit on the live endpoints; older ones move to /historical, one market per call. Safe to rerun: finished games are skipped."""
import sys, os, re, json, gzip, time, subprocess, threading, datetime as dt, urllib.parse, urllib.error
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import sources as S
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
season, probe = int(sys.argv[1]), "--probe" in sys.argv; RATE = 15.0; lock = threading.Lock(); nxt = [0.0]

def api(path, **q):
    for i in range(7):
        with lock: w = max(0, nxt[0]-time.time()); nxt[0] = max(time.time(), nxt[0])+1/RATE
        time.sleep(w)
        try: return json.loads(S.get(f"{S.KALSHI}{path}?{urllib.parse.urlencode(q)}", tries=1)[0])
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if e.code != 429 and e.code < 500: raise
        except (urllib.error.URLError, TimeoutError, ConnectionError): pass
        time.sleep(min(60, 2**i))
    raise RuntimeError("Kalshi kept refusing "+path)

def pages(path, key, **q):
    out, cur = [], ""
    while True:
        d = api(path, cursor=cur, **q) or {}; out += d.get(key) or []; cur = d.get("cursor") or ""
        if not cur: return out

def price(c, side):
    v = c.get(side) or {}; x = S.num(v.get("close_dollars", v.get("close"))); return None if x is None else x/100 if x > 1 else x

def last_quote(cs, t):
    """Latest candle that closed by time t and has both sides."""
    best = None
    for c in cs or []:
        b, k = price(c, "yes_bid"), price(c, "yes_ask"); e = c.get("end_period_ts") or 0
        if e <= t and k is not None and (best is None or e > best[0]): best = (e, b or 0.0, k)
    return best and best[1:]

def main():
    G = S.csv(f"{S.NFLVERSE}/schedules/games.csv"); G = G[(G.season==season)&(G.game_type=="REG")].copy()
    G["ko"] = pd.to_datetime(G.gameday+" "+G.gametime).dt.tz_localize("America/New_York").dt.tz_convert("UTC"); G = G[G.home_score.notna()]
    cut = pd.Timestamp(api("/historical/cutoff")["market_settled_ts"]).tz_convert("UTC"); print("archive cutoff", cut, "| games", len(G), flush=True)
    ev = {}
    for s in S.SERIES:
        for e in pages("/events", "events", series_ticker=s, limit=200):
            m = re.search(r"-(\d\d)([A-Z]{3})(\d\d)[A-Z]+$", e["event_ticker"]); tm = S.split_teams(e["event_ticker"])
            if m and tm: ev.setdefault((frozenset(tm), dt.datetime.strptime("".join(m.groups()), "%y%b%d").date()), {})[s] = e["event_ticker"]
        print(s, sum(s in v for v in ev.values()), "events", flush=True)
    todo = G.sort_values("ko", ascending=False) if not probe else pd.concat([G.sort_values("ko").head(1), G.sort_values("ko").tail(1)])
    pool = ThreadPoolExecutor(20); wk = None
    for g in todo.itertuples():
        path = f"data/history/{season}/w{g.week:02d}.json"; os.makedirs(os.path.dirname(path), exist_ok=True); H = json.load(open(path)) if os.path.exists(path) else {}; gid = f"{g.away_team}@{g.home_team}"
        have = {r[0] for r in H.get(gid, [])}
        if gid in H and "ints" in have and not probe: continue
        day = g.ko.tz_convert("America/New_York").date(); tk = next((v for (t, d), v in ev.items() if t==frozenset((g.away_team, g.home_team)) and abs((d-day).days) <= 1), {}); t1 = int(g.ko.timestamp())-3600; t0 = t1-86400; rows, n = [], 0
        if gid in H and not probe:                        # already downloaded before interceptions were added: fetch only those
            tk = {s: e for s, e in tk.items() if S.SERIES[s] == "ints"}; rows = list(H[gid])
            if not tk: continue
        for s, e in tk.items():
            old = g.ko+pd.Timedelta(hours=5) < cut; ms = [] if old else pages("/markets", "markets", event_ticker=e, limit=1000)
            if not ms: ms = pages("/historical/markets", "markets", event_ticker=e, limit=1000); old = bool(ms)
            ms = [(m["ticker"], re.match(r"\s*(.+?)\s*:\s*(\d+)\+", m.get("yes_sub_title") or m.get("title") or ""), m) for m in ms]
            if probe: print(e, "archived" if old else "live", len(ms), json.dumps(ms[0][2])[:900] if ms else "none", flush=True)
            ms = [(t, a) for t, a, _ in ms if a and not re.search(r"D/ST|Defense", a.group(1))]; n += len(ms); C = {}
            if old:
                for (t, _), r in zip(ms, pool.map(lambda x: api(f"/historical/markets/{x[0]}/candlesticks", start_ts=t0, end_ts=t1, period_interval=60), ms if not probe else ms[:5])): C[t] = (r or {}).get("candlesticks")
            else:
                for i in range(0, len(ms), 100):
                    r = api("/markets/candlesticks", market_tickers=",".join(t for t, _ in ms[i:i+100]), start_ts=t0, end_ts=t1, period_interval=60) or {}
                    for m in r.get("markets") or []: C[m.get("market_ticker") or m.get("ticker")] = m.get("candlesticks")
            if probe: x = next((c for c in C.values() if c), None); print("  candles for", sum(bool(c) for c in C.values()), "of", len(C), json.dumps(x[-1])[:700] if x else "none", flush=True)
            for t, a in ms:
                q = last_quote(C.get(t), t1)
                if q and S.usable(*q): rows.append([S.SERIES[s], a.group(1), int(a.group(2)), round(q[0],4), round(q[1],4)])
        print(f"week {g.week} {gid}: {len(tk)} series, {n} markets, {len(rows)} usable quotes", flush=True)
        if probe: continue
        H[gid] = rows; json.dump(H, open(path, "w"), separators=(",", ":"))
        if os.environ.get("CI") and wk not in (None, g.week): commit(f"Kalshi history: through week {g.week}")
        wk = g.week
    if os.environ.get("CI") and not probe: commit("Kalshi history: done")

def windows(kos):
    """Kickoff times that open a new round of lineup decisions; games starting within an hour of each other count as one."""
    out = []
    for k in sorted(set(kos)):
        if not out or k-out[-1] > pd.Timedelta(hours=1): out.append(k)
    return out

def views():
    """What later games looked like at each earlier kickoff of the same week: data/history/<season>/vNN.json.gz, game -> kickoff -> rows as above.
    Lets the League tab judge a Thursday pick by what was known on Thursday. Only markets that were usable before their own kickoff are asked for."""
    G = S.csv(f"{S.NFLVERSE}/schedules/games.csv"); G = G[(G.season==season)&(G.game_type=="REG")].copy(); now = pd.Timestamp.now("UTC")
    G["ko"] = pd.to_datetime(G.gameday+" "+G.gametime).dt.tz_localize("America/New_York").dt.tz_convert("UTC"); cut = pd.Timestamp(api("/historical/cutoff")["market_settled_ts"]).tz_convert("UTC")
    ev = {}
    for s in S.SERIES:
        for e in pages("/events", "events", series_ticker=s, limit=200):
            m = re.search(r"-(\d\d)([A-Z]{3})(\d\d)[A-Z]+$", e["event_ticker"]); tm = S.split_teams(e["event_ticker"])
            if m and tm: ev.setdefault((frozenset(tm), dt.datetime.strptime("".join(m.groups()), "%y%b%d").date()), {})[s] = e["event_ticker"]
    pool = ThreadPoolExecutor(20); iso = lambda t: t.strftime("%Y-%m-%dT%H:%MZ")
    for week in sorted(G[G.ko < now].week.unique(), reverse=True):
        g_ = G[G.week==week]; W = [t for t in windows(g_.ko) if t < now]; path = f"data/history/{season}/v{week:02d}.json.gz"; own = f"data/history/{season}/w{week:02d}.json"
        V = json.load(gzip.open(path, "rt")) if os.path.exists(path) else {}; H = json.load(open(own)) if os.path.exists(own) else {}; began = time.time(); asked = 0
        for g in g_.itertuples():
            gid = f"{g.away_team}@{g.home_team}"; T = [t for t in W if t <= g.ko-pd.Timedelta(hours=3) and iso(t) not in V.get(gid, {})]
            if not T: continue
            day = g.ko.tz_convert("America/New_York").date(); tk = next((v for (t, d), v in ev.items() if t==frozenset((g.away_team, g.home_team)) and abs((d-day).days) <= 1), {})
            want = {(r[0], r[1], r[2]) for r in H.get(gid, [])}; t0, t1 = int(T[0].timestamp())-3600-86400, int(T[-1].timestamp())-3600; C, info = {}, {}
            for s, e in tk.items():
                old = g.ko+pd.Timedelta(hours=5) < cut; ms = [] if old else pages("/markets", "markets", event_ticker=e, limit=1000)
                if not ms: ms = pages("/historical/markets", "markets", event_ticker=e, limit=1000); old = bool(ms)
                ms = [(m["ticker"], re.match(r"\s*(.+?)\s*:\s*(\d+)\+", m.get("yes_sub_title") or m.get("title") or "")) for m in ms]
                ms = [(t, (S.SERIES[s], a.group(1), int(a.group(2)))) for t, a in ms if a and not re.search(r"D/ST|Defense", a.group(1))]; ms = [x for x in ms if not want or x[1] in want]; info.update(ms); asked += len(ms)
                if old:
                    for (t, _), r in zip(ms, pool.map(lambda x: api(f"/historical/markets/{x[0]}/candlesticks", start_ts=t0, end_ts=t1, period_interval=60), ms)): C[t] = (r or {}).get("candlesticks")
                else:
                    for i in range(0, len(ms), 50):
                        r = api("/markets/candlesticks", market_tickers=",".join(t for t, _ in ms[i:i+50]), start_ts=t0, end_ts=t1, period_interval=60) or {}
                        for m in r.get("markets") or []: C[m.get("market_ticker") or m.get("ticker")] = m.get("candlesticks")
            for t in T:
                rows = []
                for x, k in info.items():
                    q = last_quote(C.get(x), int(t.timestamp())-3600)
                    if q and S.usable(*q): rows.append([*k, round(q[0],4), round(q[1],4)])
                V.setdefault(gid, {})[iso(t)] = rows
        if asked or not os.path.exists(path):
            with gzip.open(path, "wt") as f: json.dump(V, f, separators=(",", ":"))
        print(f"week {week}: {asked} markets, {time.time()-began:.0f}s, usable quotes by kickoff", {t: sum(len(v.get(t, [])) for v in V.values()) for t in sorted({t for v in V.values() for t in v})}, flush=True)
        if os.environ.get("CI"): commit(f"Kalshi views: week {week}")

def ingame():
    """Prices during games, for testing how a ladder should be read once some lines are nearly settled: ingame.json.gz, game -> {ko, at: minutes after kickoff, rows: [[stat, player, n, [bid, ask in cents at each time, -1 if none]]]}.
    Only games still on the live endpoints, where 100 markets come in one call."""
    G = S.csv(f"{S.NFLVERSE}/schedules/games.csv"); G = G[(G.season==season)&(G.game_type=="REG")&G.home_score.notna()].copy()
    G["ko"] = pd.to_datetime(G.gameday+" "+G.gametime).dt.tz_localize("America/New_York").dt.tz_convert("UTC"); cut = pd.Timestamp(api("/historical/cutoff")["market_settled_ts"]).tz_convert("UTC")
    G = G[G.ko+pd.Timedelta(hours=5) >= cut]; print("archive cutoff", cut, "| games", len(G), flush=True); ev, out, AT = {}, {}, list(range(15, 211, 15))
    for s in S.SERIES:
        for e in pages("/events", "events", series_ticker=s, limit=200):
            m = re.search(r"-(\d\d)([A-Z]{3})(\d\d)[A-Z]+$", e["event_ticker"]); tm = S.split_teams(e["event_ticker"])
            if m and tm: ev.setdefault((frozenset(tm), dt.datetime.strptime("".join(m.groups()), "%y%b%d").date()), {})[s] = e["event_ticker"]
    for g in G.sort_values("ko", ascending=False).itertuples():
        day = g.ko.tz_convert("America/New_York").date(); tk = next((v for (t, d), v in ev.items() if t==frozenset((g.away_team, g.home_team)) and abs((d-day).days) <= 1), {}); k0 = int(g.ko.timestamp()); rows = []
        for s, e in tk.items():
            ms = [(m["ticker"], re.match(r"\s*(.+?)\s*:\s*(\d+)\+", m.get("yes_sub_title") or m.get("title") or "")) for m in pages("/markets", "markets", event_ticker=e, limit=1000)]; ms = [(t, a) for t, a in ms if a and not re.search(r"D/ST|Defense", a.group(1))]; C = {}
            for i in range(0, len(ms), 40):
                r = api("/markets/candlesticks", market_tickers=",".join(t for t, _ in ms[i:i+40]), start_ts=k0-1800, end_ts=k0+211*60, period_interval=1) or {}
                for m in r.get("markets") or []: C[m.get("market_ticker") or m.get("ticker")] = m.get("candlesticks")
            for t, a in ms:
                q = []
                for x in AT:                              # a market that stopped quoting more than 10 minutes ago has settled or closed
                    c = [z for z in C.get(t) or [] if k0+(x-10)*60 < (z.get("end_period_ts") or 0) <= k0+x*60]; v = last_quote(c, k0+x*60); q.append([round(v[0]*100), round(v[1]*100)] if v else -1)
                if any(v != -1 for v in q): rows.append([S.SERIES[s], a.group(1), int(a.group(2)), q])
        out[f"{g.week}:{g.away_team}@{g.home_team}"] = dict(ko=g.ko.strftime("%Y-%m-%dT%H:%MZ"), at=AT, rows=rows); print(g.week, g.away_team, g.home_team, len(rows), "markets", flush=True)
        with gzip.open("/tmp/ingame.json.gz", "wt") as f: json.dump(out, f, separators=(",", ":"))

def commit(msg):
    for c in ("git add data/history", f'git diff --cached --quiet || git commit -qm "{msg}"', "git pull -q --rebase", "git push -q"): subprocess.run(c, shell=True, check=False)

if __name__ == "__main__": ingame() if "--ingame" in sys.argv else views() if "--views" in sys.argv else main()
