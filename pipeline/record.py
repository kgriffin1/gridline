"""Keeps every answer PropLine sends, from every book, for rebuilding and testing forecasts later. Nothing is fetched for this: the app's own requests pass through keep() (propline.call). The files go to the private
repository gridline-odds (pipeline/keep.sh), never to this one: PropLine's terms allow keeping your own records, not publishing them.
<season>/<yyyy-mm-dd>/<hhmmss>-<what>.json.xz holds one whole answer: odds (every book, all games), injuries, injuries-history or lineups.
<hhmmss>-live.jsonl.xz holds about half an hour of a game day, one answer a minute. The first line has everything, and each later one has only what changed since the line before.
changes() and replay() say how. Nothing is lost but the times in TIMES, for markets where nothing else changed. Read one with: for at, games in record.replay(lzma.open(file, "rt"))."""
import datetime as dt, glob, json, lzma, os, sys
LIVE = False                                              # live.py sets this: its answers come a minute apart
TIMES = ("last_update", "last_seen_at", "book_updated_at", "book_version", "liquidity_updated_at")      # these move on even when the line doesn't
dump = lambda x: json.dumps(x, separators=(",", ":"), ensure_ascii=False)
games = lambda d: d.get("events", d.get("data", [])) if isinstance(d, dict) else d

def parts(ev):
    """{"game": everything but its books, "game|book": everything but its markets, "game|book|market...": the market}. A number is added if two are named alike"""
    P = {}
    def put(k, v):
        n, i = k, 1
        while n in P: i += 1; n = f"{k}#{i}"
        P[n] = v; return n
    for e in ev:
        g = put(str(e.get("id")), {k: v for k, v in e.items() if k != "bookmakers"})
        for b in e.get("bookmakers", []):
            bk = put(f"{g}|{b.get('key')}", {k: v for k, v in b.items() if k != "markets"})
            for m in b.get("markets", []): put("|".join([bk, *(str(m.get(k) or "") for k in ("key", "line_type", "period", "team", "description"))]), m)
    return P

def still(v):
    """The same without its times, to see whether anything else changed"""
    return {k: [{a: c for a, c in o.items() if a not in TIMES} for o in x] if k == "outcomes" else x for k, x in v.items() if k not in TIMES}

def changes(old, new): return dict(set={k: v for k, v in new.items() if k not in old or (old[k] != v and still(old[k]) != still(v))}, gone=[k for k in old if k not in new])

def replay(lines):
    """-> (time, games) for each answer in a live file, in PropLine's own layout"""
    P = {}
    for s in lines:
        d = json.loads(s)
        if "data" in d: P = parts(games(d["data"]))
        else:
            for k in d["gone"]: P.pop(k, None)
            P.update(d["set"])
        E, B = {}, {}
        for k, v in P.items():
            if "|" not in k: E[k] = dict(v, bookmakers=[])
        for k, v in P.items():
            if k.count("|") == 1: B[k] = dict(v, markets=[]); E[k.split("|")[0]]["bookmakers"].append(B[k])
        for k, v in P.items():
            if k.count("|") > 1: B["|".join(k.split("|")[:2])]["markets"].append(v)
        yield d["at"], list(E.values())

def keep(path, data, now=None):
    """path: the address that was asked, without the site. Does nothing unless RECORD_DIR is set, and never raises"""
    root = os.environ.get("RECORD_DIR")
    if not root: return None
    try:
        now = now or dt.datetime.now(dt.timezone.utc); what = path.split("?")[0].strip("/").replace("/", "-"); at = now.isoformat(timespec="seconds")
        d = f"{root}/{now.year-(now.month < 3)}/{now:%Y-%m-%d}"; os.makedirs(d, exist_ok=True)
        if not (LIVE and what == "odds"):
            f = f"{d}/{now:%H%M%S}-{what}.json.xz"
            with lzma.open(f, "wt", encoding="utf8") as h: h.write(dump(dict(at=at, data=data)))
            return f
        what = "live-kalshi" if "bookmakers=" in path else "live"; f = next(iter(glob.glob(f"{d}/*-{what}.jsonl")), None); last = f"{root}.{what}.last"; P = parts(games(data))      # last: where things stood, outside the folder that gets saved
        if f and os.path.exists(last): line = dict(at=at, **changes(json.load(open(last, encoding="utf8")), P))
        else: f = f or f"{d}/{now:%H%M%S}-{what}.jsonl"; line = dict(at=at, data=data)
        with open(last+"~", "w", encoding="utf8") as h: h.write(dump(P))
        with open(f, "a", encoding="utf8") as h: h.write(dump(line)+"\n")
        os.replace(last+"~", last); return f
    except Exception as e: print("Not recorded:", type(e).__name__, file=sys.stderr); return None
