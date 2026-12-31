"""Who can play, and who is next in line.
Once a day (the first run after 8 in the morning, Eastern) Sleeper's player file gives every injury status and depth chart. It is their documented source, and they ask for no more than one call a day.
In between, PropLine's injury feed says what has changed since, and its lineups say who is inactive once teams file them, 90 minutes before kickoff.
Only an "inactive" that appears in the last two hours counts. In Week 16 of 2026 all 19 of those sat out, but of the 29 marked hours earlier without an injury to match, 17 played, Daniel Jones and Trevor Lawrence among them: the feed never takes such a mark back.
When someone ahead of him is ruled out, everyone below moves up one place, at every position. Tested on 225 absences of charted starters in 2025 and 2026, that order did best or tied for best against
handing the spot to the missing man's own backup, ranking by recent targets or carries, and mixes of those. It moves the label only: a receiver who becomes WR1 doesn't inherit a WR1's targets (skill.py sizes that)."""
import json, os
import pandas as pd
import propline, sources as S
from common import key, team

PLAYERS, DAILY = "https://api.sleeper.app/v1/players/nfl", "state/sleeper_daily.json"      # the file stays in the job's cache, not in the repository
GONE = ("Out","Doubtful","IR","PUP","Sus","NA","COV","DNR","NFI")                # doubtful players almost never play: 1 of 231 since 2022
CODE = {"injured reserve":"IR","out":"Out","doubtful":"Doubtful","questionable":"Questionable","day-to-day":"Questionable","suspension":"Sus","suspended":"Sus","physically unable to perform":"PUP","non-football injury":"NFI","active":None,"probable":None}
LONG = ("IR","PUP","Sus","NA","COV","DNR","NFI")                                 # only a new daily file takes someone off these lists: he has to be activated first
POS = ("QB","RB","WR","TE","K")
stamp = lambda s: pd.Timestamp(s).tz_convert("UTC") if pd.Timestamp(s).tzinfo else pd.Timestamp(s, tz="UTC")

def daily(now, path=DAILY, load=None):
    """-> {"day", "at", "p": {id: [name, position, team, status, body part, spot, order, last practice]}}. One request a day at most."""
    have = json.load(open(path)) if os.path.exists(path) else {}; day = str((stamp(now).tz_convert("America/New_York")-pd.Timedelta(hours=8)).date())
    if have.get("day") == day: return have
    if have and pd.Timestamp(day) < pd.Timestamp(have["day"]): return have
    P = (load or (lambda: json.loads(S.get(PLAYERS)[0])))(); p = {}
    for i, x in P.items():
        pos = {"FB":"RB"}.get(x.get("position"), x.get("position"))
        if pos not in POS: pos = next((q for q in x.get("fantasy_positions") or [] if q in POS), pos)      # a cornerback who also plays receiver
        if pos in POS and x.get("team"): p[i] = [x.get("full_name") or f"{x.get('first_name', '')} {x.get('last_name', '')}".strip(), pos, team(x["team"]), x.get("injury_status") or "", x.get("injury_body_part") or "", x.get("depth_chart_position") or "", x.get("depth_chart_order") or 0, x.get("practice_participation") or ""]
    ok = len(p) > 600 and sum(bool(v[3]) for v in p.values()) > 20 and len({v[2] for v in p.values() if v[5]}) == 32
    if not ok and have: have["day"] = day; p = have["p"]; at = have["at"]; print("Sleeper's player file looks wrong: keeping yesterday's.")      # and no second call today
    elif not ok: raise ValueError("Sleeper's player file looks wrong")
    else: at = now
    out = dict(day=day, at=at, p=p); os.makedirs(os.path.dirname(path) or ".", exist_ok=True); json.dump(out, open(path, "w"), separators=(",",":")); return out

def ids(P, W):
    """ESPN's number, or name and team -> Sleeper's id"""
    E = {str(int(e)): str(int(s)) for e, s in zip(W.espn_id, W.sleeper_id) if pd.notna(e) and pd.notna(s)}; N = {}
    for i, v in P.items(): N.setdefault((key(v[0]), v[2]), i)
    def find(x, tm=None):
        i = E.get(str(x.get("espn_athlete_id") or x.get("player_id") or "").split(":")[-1]); return i if i in P else N.get((key(x.get("player_name") or ""), team(tm or x.get("team_abbr") or "")))
    return find

def code(s):
    s = (s or "").strip().lower(); return CODE.get(s, "IR" if s.startswith("injured reserve") else "")      # "" for a status we don't know: ignored

def status(D, inj, hist, lineups, find, kos=None):
    """The daily file, brought up to date -> ({id: [status, body part]}, {id: why it differs from the daily file}). kos: {team: kickoff}"""
    st = {i: [v[3], v[4]] for i, v in D["p"].items() if v[3]}; why, t0 = {}, stamp(D["at"])
    for x in sorted((x for x in hist or [] if stamp(x["changed_at"]) > t0), key=lambda x: x["changed_at"]):      # what changed since, in order, clearances included
        i, c = find(x), code(x.get("new_status")) if x.get("new_status") else None
        if i is None or c == "": continue
        if c is None:
            if i in st and st[i][0] not in LONG: del st[i]; why[i] = "cleared"
        else: st[i] = [c, st.get(i, ["", ""])[1]]; why[i] = "news"
    for x in inj or []:                                       # the list as it stands: newer entries, body parts, and anyone the daily file has nothing on
        i, c = find(x), code(x.get("status"))
        if i is None or not c: continue
        new = bool(x.get("status_since")) and stamp(x["status_since"]) > t0; body = x.get("injury_type") or x.get("body_part") or ""
        if new or i not in st and why.get(i) != "cleared": st[i] = [c, body]; why[i] = "news"
        elif i in st and not st[i][1]: st[i][1] = body
    for g in lineups or []:
        for t in g.get("teams", []):
            for x in t.get("players", []) if t.get("status") == "confirmed" else []:
                i = find(x, t.get("team_abbr"))
                if i is None: continue
                if x.get("role") == "inactive":
                    ko = (kos or {}).get(team(t.get("team_abbr") or ""))
                    if not ko or not x.get("since") or stamp(x["since"]) < stamp(ko)-pd.Timedelta(hours=2): continue
                    if st.get(i, [""])[0] not in GONE: st[i] = ["Out", st.get(i, ["", ""])[1] or "Inactive"]; why[i] = "inactive"
                elif st.get(i, [""])[0] == "Questionable": del st[i]; why[i] = "active"
    return st, why

def chart(D):
    """{(team, position): [ids in Sleeper's order]}. The order runs through a whole position: receivers 1, 2 and 3 start, whichever side or the slot they play. Anyone without a spot isn't on the chart."""
    C = {}
    for i, v in sorted(D["p"].items(), key=lambda kv: kv[1][6] or 99):
        if v[5] and v[5] not in ("KR","PR") and (v[1] != "WR" or "WR" in v[5]): C.setdefault((v[2], v[1]), []).append(i)
    return C

def depth(D, st):
    """{id: [position, number]}, or [position, number, his usual number, [who is out ahead of him]] when others being out moved him up. Players who are out have no number."""
    out = {}
    for (_, pos), L in chart(D).items():
        if pos == "K": continue
        off = []
        for n, i in enumerate(L, 1):
            if st.get(i, [""])[0] in GONE: off.append(i); continue
            out[i] = [pos, n-len(off)]+([n, off[:]] if off else [])
    return out

def news(k, log, kos, now):
    """PropLine's injury list, the last week of changes, and today's lineups when a game is near (three requests at most)"""
    inj = propline.call("/injuries", k, log).get("players", []); hist = propline.call("/injuries/history", k, log).get("changes", []); near = any(-5*3600 < (stamp(t)-stamp(now)).total_seconds() < 2*3600 for t in kos)
    return inj, hist, propline.call("/lineups", k, log).get("games", []) if near else []

def save(st, dc, now, out="site/data"):
    json.dump({"at": now, "st": {i: v for i, v in st.items()}}, open(f"{out}/injuries.json", "w"), separators=(",",":")); json.dump({"at": now, "dc": dc}, open(f"{out}/depth.json", "w"), separators=(",",":"))
