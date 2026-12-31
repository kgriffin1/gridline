"""Hourly runs would add about a megabyte to the repository each time. So the live files travel from run to run in GitHub's cache, and are only
committed once a day, right after a kickoff (which is when forecasts lock), when the week changes, or when past weeks are rebuilt."""
import json, os, shutil, datetime as dt

DIR = "state"
def files(season, week): return [f"data/projections/{season}-{week:02d}.json", f"data/views/{season}-{week:02d}.json", "site/data/injuries.json", "site/data/depth.json", f"data/sleeper_miss/{season}.json", "site/data/research.json", *[f"site/data/outlook/{season}-{w:02d}.json" for w in (week-1, week)], "site/data/status.json"]
def read(p):
    try: return json.load(open(p))
    except Exception: return {}

def kept(f): return f"{DIR}/"+f.replace("/", "__")            # full path in the name: two of these files are both called 2026-16.json

def safe(m, now):
    """Never swap in a file that has lost a forecast already locked at kickoff."""
    f = files(m["season"], m["week"])[0]; ids = lambda d: {p["id"] for p in d.get("players", []) if p["ko"] <= now}
    ok = bool(read(kept(f)).get("players")) and ids(read(f)) <= ids(read(kept(f)))
    if not ok: print("Saved state is missing locked forecasts: using the last commit instead.")
    return ok

def load(season, week, sched, now):
    """Brings back anything newer than the last commit. -> True when this run should be committed."""
    last = read("site/data/status.json").get("at") or ""; m = read(f"{DIR}/meta.json")
    if m.get("at", "") > last and safe(m, now):
        for f in files(m["season"], m["week"]):
            if os.path.exists(kept(f)): os.makedirs(os.path.dirname(f), exist_ok=True); shutil.copy(kept(f), f)
        if (m["season"], m["week"]) != (season, week): return True
    if not last or not os.path.exists(files(season, week)[0]): return True
    p = lambda t: dt.datetime.strptime(t, "%Y-%m-%dT%H:%MZ")
    return p(now)-p(last) >= dt.timedelta(hours=20) or any(last < s["ko"] <= now for s in sched.values())

def save(season, week, now):
    os.makedirs(DIR, exist_ok=True)
    for f in files(season, week):
        if os.path.exists(f): shutil.copy(f, kept(f))
    json.dump(dict(season=season, week=week, at=now), open(f"{DIR}/meta.json", "w"))
