"""Quotes + rankings -> one projection file per week. A player's row freezes at his kickoff, so the accuracy page only ever grades true pre-game forecasts."""
import json, os, sys, datetime as dt
import numpy as np, pandas as pd
from common import key, team
from ladders import fit, blend, simulate, quantiles, YARDS, LEVELS, Negbin, Carries, PerCatch
from usage import catches, fill
import gamma_fallback as gf

SKILL = ("QB","RB","WR","TE")
NEED = {"QB":"pass_yds","RB":"rush_yds","WR":"rec_yds","TE":"rec_yds"}
SL_TEAM = {"LA":"LAR"}
ints = lambda q: [int(round(v*10)) for v in q]
utc = lambda: dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")

def schedule(games, season, week):
    g = games[(games.season==season)&(games.week==week)&(games.game_type=="REG")].copy()
    k = pd.to_datetime(g.gameday+" "+g.gametime).dt.tz_localize("America/New_York").dt.tz_convert("UTC").dt.strftime("%Y-%m-%dT%H:%MZ")
    S = {}
    for a, h, ko, sp, to, hs in zip(g.away_team, g.home_team, k, g.spread_line, g.total_line, g.home_score):
        ok = pd.notna(sp) and pd.notna(to); H, A = ((to+sp)/2, (to-sp)/2) if ok else (None, None)      # Vegas implied points
        S[h] = dict(opp=a, home=1, ko=ko, final=int(pd.notna(hs)), imp=H, oimp=A); S[a] = dict(opp=h, home=0, ko=ko, final=int(pd.notna(hs)), imp=A, oimp=H)
    return S

class Roster:
    def __init__(self, r):
        r = r[r.position.isin(["QB","RB","FB","WR","TE","K"])].copy(); r["pos"] = r.position.replace("FB","RB"); r["k"] = r.full_name.map(key); self.d = {}
        for x in r.itertuples(): self.d.setdefault(x.k, []).append(dict(name=x.full_name,pos=x.pos,team=x.team,sid=None if pd.isna(x.sleeper_id) else str(int(x.sleeper_id)),act=x.status in("ACT","RES","INA")))
    def find(self, name, teams=(), pos=None):
        c = self.d.get(key(name), []); f = [x for x in c if not teams or x["team"] in teams]
        f = [x for x in f if not pos or x["pos"]==pos] or f; f.sort(key=lambda x: (not x["act"], x["sid"] is None))
        return f[0] if f else None

def pid(r, name): return (r or {}).get("sid") or "n:"+key(name)

def base(sched, r, name, pos, tm):
    s = sched.get(tm)
    return s and dict(id=pid(r,name) if pos!="DST" else SL_TEAM.get(tm,tm), name=(r or {}).get("name") or name, pos=pos, team=tm, opp=s["opp"], home=s["home"], ko=s["ko"])

YPC = {"RB":7.4,"WR":12.6,"TE":10.6}

def impute(pos, D, model, f=None, s=None):
    """A stat with no market is worked out from his other lines where they settle it (catches from receiving yards), and otherwise from a
    regression on recent usage and Vegas totals. Returns the list of stats filled in."""
    us = model["usage"]; f = f or us["prior"][pos]; E = []; reg = lambda k: fill(pos, k, f, s, model)
    u = (np.arange(2000)+.5)/2000; mean = {k: float(v.ppf(u).mean()) for k, v in D.items()}
    pois = lambda m: fit("rec", [(1, 1-np.exp(-max(m, .02)), 1)]); yards = lambda st, m: fit(st, [(max(2, round(m*.85)), .5, 1)])
    def put(k, m, d): E.append(k); D[k], mean[k] = d, m
    if "rush_yds" not in D: m = reg("rush_yds"); put("rush_yds", m, yards("rush_yds", m) if pos == "QB" else Carries(m, us["wr_rush_if_any"]))
    if pos == "QB":
        if "pass_tds" not in D: m = reg("pass_tds"); put("pass_tds", m, pois(m))
    else:
        if "rec" not in D and "rec_yds" not in D:                                    # backs without a receiving line
            r = reg("rec"); y = min(max(reg("rec_yds")/max(r, .05), 3), 20); r = catches(r, f, mean["rush_yds"], us) if "rush_yds" not in E else r
            put("rec", r, Negbin(r, us["catch_r"])); put("rec_yds", r*y, PerCatch(y, us["catch_shape"]))
        if "rec_yds" not in D: put("rec_yds", mean["rec"]*f["ypc"], PerCatch(f["ypc"], us["catch_shape"]))      # catches have a line, yards don't: his usual yards per catch
        if "rec" not in D: m = mean["rec_yds"]/YPC[pos]; put("rec", m, pois(m))
    if "tds" not in D: m = reg("tds"); put("tds", m, pois(m))
    return E

def from_props(quotes, roster, sched, model, now, form=None):
    P = {}
    for q in quotes:
        r = roster.find(q["player"], (q["away"], q["home"]))
        if not r or r["pos"] not in SKILL or r["team"] not in sched: continue
        P.setdefault((r["name"], r["team"]), dict(r=r, q={}))["q"].setdefault(q["stat"], []).append(q)
    out = []
    for (nm, tm), v in P.items():
        r, pos = v["r"], v["r"]["pos"]
        if NEED[pos] not in v["q"] and not ("rec_yds" in v["q"] or "rec" in v["q"]): continue
        if pos == "QB" and "pass_yds" not in v["q"]: continue
        D, props, books = {}, [], {}
        for st, L in v["q"].items():
            if st in ("rec_yds", "rush_yds") and max(x["n"] for x in L) < 5: continue      # "over 0.5 yards" says whether he gets the ball, not how far he goes
            by = {}
            for x in L: by.setdefault(x["n"], []).append(x)
            an = lambda own: [(n, float(np.average([x["p"] for x in o], weights=[x["w"] for x in o])), sum(x["w"] for x in o)) for n, xs in by.items() if (o := [x for x in xs if ("books" not in x) == own])]
            D[st] = fit(st, blend(an(True), an(False)))
            for n in sorted(by):                              # sportsbook lines shape the forecast but are not listed (PropLine's terms)
                o = [x for x in by[n] if "books" not in x]
                if o: props.append([st, n, round(float(np.average([x["p"] for x in o], weights=[x["w"] for x in o]))*100,1), "/".join(sorted({x["book"] for x in o})), o[0]["bid"], o[0]["ask"]])
            if any("books" in x for x in L): books[st] = max(x.get("books", 0) for x in L)
        b = base(sched, r, nm, pos, tm); est = impute(pos, D, model, (form or {}).get((key(nm), pos)), sched[tm])
        fr = (form or {}).get((key(nm), pos), {})
        if "fum" not in D and "fum" in fr: D.update({"fum": fit("fum", [(1, 1-np.exp(-fr["fum"]), 1)])} if pos == "QB" else {"fum_rate": fr["fum"]})
        X, means = simulate(pos, D, model); mv, bn = means.pop("move"), means.pop("bonus")
        b.update(src="props", book="+".join(sorted({x["book"] for L in v["q"].values() for x in L}))[:60], asof=now, props=props, est=est, books=books, mv=mv, bn=bn, car=round(fr.get("fum_n", 0)), stats={k: round(m[0],2) for k,m in means.items()}, med={k: round(m[1],1) for k,m in means.items()},
                 low=int(any(len(set(x["n"] for x in L))==1 for s,L in v["q"].items() if s in YARDS)), q={k: ints(quantiles(x)) for k,x in X.items()}, m={k: round(float(x.mean()),2) for k,x in X.items()})
        out.append(b)
    return out

def from_ecr(ecr, roster, sched, model, now, have=()):
    out = []
    e = ecr.copy(); e["pos"] = e["pos"].str.upper()
    for x in e.itertuples():
        if x.pos not in gf.CUT or x.ecr > gf.CUT[x.pos] or pd.isna(x.sd): continue
        tm = team(x.team)
        if tm not in sched: continue
        r = None if x.pos=="DST" else roster.find(x.player_name, (tm,), x.pos)
        b = base(sched, r, x.player_name if x.pos!="DST" else x.player_name, x.pos, tm)
        if b["id"] in have: continue
        s = sched[tm]; d = gf.dist(model, x.pos, x.ecr, x.sd, s["imp"], s["oimp"]); gp = model["gamma"][x.pos+"_half"]
        if s["imp"] is not None: b["mx"] = [round(s["imp"],1), round(s["oimp"],1), round((d["half" if "half" in d else "p4" if "p4" in d else "all"][1]+gp["shift"])/(float(gf.params(gp, x.ecr, x.sd)[0][0]))-1, 3)]
        b.update(src="gamma", book="Expert consensus", asof=now, ecr=[round(x.ecr,1), round(x.sd,1)], q={k: ints(v[0]) for k,v in d.items()}, m={k: round(float(v[1]),2) for k,v in d.items()})
        out.append(b)
    return out

def hours(a, b):
    f = lambda t: dt.datetime.strptime(t, "%Y-%m-%dT%H:%MZ"); return (f(b)-f(a)).total_seconds()/3600

def fp_ranks(ecr, roster, sched):
    out = {}
    for x in ecr.itertuples():
        pos, tm = str(x.pos).upper(), team(x.team)
        if pos not in gf.CUT or tm not in sched: continue
        r = None if pos=="DST" else roster.find(x.player_name, (tm,), pos); out.setdefault(SL_TEAM.get(tm,tm) if pos=="DST" else pid(r, x.player_name), round(float(x.ecr),2))
    return out

def merge(path, season, week, new, sched, now, live=False, gamma_all=None, fp=None, covered=()):
    """Keep frozen rows for kicked-off games; replace the rest. Props beat gamma, and an older props row beats a newer gamma row."""
    prev = json.load(open(path)) if os.path.exists(path) else {}
    keep = {p["id"]: p for p in prev.get("players", [])}
    if live:                                              # not started and in neither source any more: ruled out or scratched
        ids = {p["id"] for p in new}; keep = {i: p for i, p in keep.items() if p["ko"] <= now or i in ids}
    for p in new:
        o = keep.get(p["id"])
        if p["ko"] <= now and o: continue
        if p["ko"] <= now: continue
        if o and o["src"]=="props" and p["src"]=="gamma" and not (live and (p["team"] in covered or hours(o["asof"], now) > 36)): continue
        keep[p["id"]] = p
    pl = [p for p in keep.values() if p["team"] in sched]
    for p in pl:                                          # FantasyPros weekly consensus rank, frozen at kickoff like everything else
        if fp and p["id"] in fp and (p["ko"] > now or "fp" not in p): p["fp"] = fp[p["id"]]
    for p in pl: p.update(final=sched[p["team"]]["final"], ko=sched[p["team"]]["ko"])
    main = lambda p: p["m"].get("half", p["m"].get("p4", p["m"].get("all", 0)))
    for g in {}.fromkeys((p["team"], p["pos"]) for p in pl):
        for i, p in enumerate(sorted((p for p in pl if (p["team"],p["pos"])==g), key=main, reverse=True)): p["slot"] = i+1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out = dict(season=season, week=week, updated=now, players=sorted(pl, key=main, reverse=True))
    if gamma_all is not None:                             # rankings-only forecast for everyone, kept so the two methods can be compared later
        g = {p["id"]: p for p in prev.get("gamma_all", [])}; started = {t for t, s in sched.items() if s["ko"] <= now}
        g.update({p["id"]: {k: p[k] for k in ("id","pos","name","team","q","m")} for p in gamma_all if p["team"] not in started}); out["gamma_all"] = list(g.values())
    json.dump(out, open(path,"w"), separators=(",",":"))
    return pl
