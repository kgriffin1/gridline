"""Hourly runs would add about a megabyte to the repository each time. So the live files travel from run to run in GitHub's cache, and are only
committed once a day, right after a kickoff (which is when forecasts lock), when the week changes, or when past weeks are rebuilt."""
import json, os, shutil, datetime as dt

DIR = "state"
def files(season, week): return [f"data/projections/{season}-{week:02d}.json", f"data/published/{season}-{week:02d}.json", "site/data/sleeper.json", "site/data/status.json"]
def read(p):
    try: return json.load(open(p))
    except Exception: return {}

def load(season, week, sched, now):
    """Brings back anything newer than the last commit. -> True when this run should be committed."""
    last = read("site/data/status.json").get("at") or ""; m = read(f"{DIR}/meta.json")
    if m.get("at", "") > last:
        for f in files(m["season"], m["week"]):
            if os.path.exists(f"{DIR}/{os.path.basename(f)}"): os.makedirs(os.path.dirname(f), exist_ok=True); shutil.copy(f"{DIR}/{os.path.basename(f)}", f)
        if (m["season"], m["week"]) != (season, week): return True
    if not last or not os.path.exists(files(season, week)[0]): return True
    p = lambda t: dt.datetime.strptime(t, "%Y-%m-%dT%H:%MZ")
    return p(now)-p(last) >= dt.timedelta(hours=20) or any(last < s["ko"] <= now for s in sched.values())

def save(season, week, now):
    os.makedirs(DIR, exist_ok=True)
    for f in files(season, week):
        if os.path.exists(f): shutil.copy(f, f"{DIR}/{os.path.basename(f)}")
    json.dump(dict(season=season, week=week, at=now), open(f"{DIR}/meta.json", "w"))
