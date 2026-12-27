"""Fetches the last pre-game Kalshi quotes for games already played: python pipeline/backfill_kalshi.py 2026 [--probe]
Writes data/history/<season>/wNN.json: one entry per game with rows [stat, player, n, bid, ask], quoted one hour before kickoff.
Recently settled markets sit on the live endpoints; older ones move to /historical, one market per call. Safe to rerun: finished games are skipped."""
import sys, os, re, json, time, subprocess, threading, datetime as dt, urllib.parse, urllib.error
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

def commit(msg):
    for c in ("git add data/history", f'git diff --cached --quiet || git commit -qm "{msg}"', "git pull -q --rebase", "git push -q"): subprocess.run(c, shell=True, check=False)

if __name__ == "__main__": main()
