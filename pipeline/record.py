"""Keeps what PropLine sent, for rebuilding and testing forecasts later. Nothing is fetched for this: every answer the app gets anyway passes through keep() (propline.call). The files go to the private
repository gridline-odds (pipeline/keep.sh), never to this one: PropLine's terms allow keeping your own records, not publishing them.
<season>/<yyyy-mm-dd>/<hhmm>-<what>.json.gz, where what is odds (every book, all games), live (Kalshi during games), injuries, injuries-history or lineups."""
import datetime as dt, gzip, json, os
FIELDS = ("name","description","point","price","price_decimal","last_seen_at","decided","liquidity")

def slim(events):
    """Only what a forecast could need; about a third of the size"""
    return [dict(id=e.get("id"), a=e.get("away_team"), h=e.get("home_team"), ko=e.get("commence_time"), live=bool(e.get("live")), b=[dict(k=x.get("key"), m=[{**{k: m[k] for k in ("key","line_type","last_update","suspended_at","period","team","description") if m.get(k) is not None},
                 "o": [{k: o[k] for k in FIELDS if o.get(k) is not None} for o in m.get("outcomes", [])]} for m in x.get("markets", [])]) for x in e.get("bookmakers", [])]) for e in events]

def due(what, now, kos):
    """Every update from four hours before a kickoff on, otherwise every third hour. During games, every fifth minute."""
    if what == "live": return now.minute % 5 == 0
    soon = [h for k in kos if 0 < (h := (dt.datetime.fromisoformat(k.replace("Z", "+00:00"))-now).total_seconds()/3600)]
    return now.hour % 3 == 0 or (min(soon, default=99) < 4)

SOON = []                                                 # kickoffs from the last odds answer, for the smaller files that come after it
def keep(path, data, now=None):
    """path: the address that was asked, without the site. Does nothing unless RECORD_DIR is set, and never raises"""
    root = os.environ.get("RECORD_DIR")
    if not root: return None
    try:
        now = now or dt.datetime.now(dt.timezone.utc); what = path.split("?")[0].strip("/").replace("/", "-")
        if what == "odds": ev = data.get("events", data.get("data", [])) if isinstance(data, dict) else data; what = "live" if "bookmakers=kalshi" in path else "odds"; SOON[:] = [e["commence_time"] for e in ev if e.get("commence_time")]; data = slim(ev)
        if not due(what, now, SOON): return None
        d = f"{root}/{now.year-(now.month < 3)}/{now:%Y-%m-%d}"; os.makedirs(d, exist_ok=True); f = f"{d}/{now:%H%M}-{what}.json.gz"
        with gzip.open(f, "wt", 9, encoding="utf8") as h: json.dump(dict(at=now.isoformat(timespec="seconds"), data=data), h, separators=(",", ":"), ensure_ascii=False)
        return f
    except Exception as e: print("Not recorded:", type(e).__name__); return None
