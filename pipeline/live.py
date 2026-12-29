"""In-game forecasts. Kalshi keeps trading full-game totals while a game is on, so its prices already include what a player has done, the score, the
time left and injuries. Runs every five minutes during games (live.yml) and writes live.json to the "live" branch, which the app reads.
Nothing here touches the pre-game forecasts: those stay locked at kickoff."""
import json, os, re, sys, datetime as dt
import numpy as np, pandas as pd
import sources as S
from common import key
from ladders import simulate, quantiles, fit, uncross, Negbin, PerCatch, Carries, YARDS

LENGTH = 3.15                                             # hours from the scheduled kickoff to the final whistle, on average (2026)
STATS = dict(QB=("pass_yds","pass_tds","rush_yds","tds","ints"), RB=("rush_yds","rec_yds","rec","tds"), WR=("rec_yds","rec","rush_yds","tds"), TE=("rec_yds","rec","rush_yds","tds"))
SURE = .975                                               # a strike this likely has all but happened

STEP = dict(pass_yds=25, rush_yds=10, rec_yds=10, rec=1, tds=1, pass_tds=1, ints=1)

def trim(L):
    """[(line, bid, ask)] -> [(line, bid, ask, chance)], keeping only the highest line nobody offers below 100 and the lowest line nobody bids on. The ones beyond them
    (110+, 120+ ... at 0/1 when a player has 30 yards) add no information, but their midpoints would leave a long thin tail. chance is None for an ordinary quote; the two kept
    lines get the rate at which such lines have hit (376,000 in-game quotes, 88 games, weeks 11-16 of 2026), because their midpoints are far off: 0/1 hit 0.07%, 0/20 hit 1%."""
    L = sorted(q for q in L if q[1] >= .05 or 0 < q[2] < 1)                                   # nobody on either side: says nothing
    top = max((n for n, b, k in L if k >= 1), default=None); L = [q for q in L if top is None or q[0] >= top]
    end = min((n for n, b, k in L if b <= 0), default=None); L = [q for q in L if end is None or q[0] <= end]
    p = lambda b, k: (.001 if k < .015 else .005 if k < .055 else .01) if b <= 0 else (.999 if b >= .945 else .99) if k >= 1 and b < 1 else None
    return [(n, b, k, p(b, k)) for n, b, k in L]

class Ladder:
    """A stat's full-game total from in-game prices: read straight off the strikes, with no smooth curve forced on it, because late in a game the answer is nearly known.
    L: [(n, bid, ask)], settled strikes as (n, 1, 1); trimmed first. A quote too wide to trust still caps the chance, because nobody pays more than the asking price,
    and holds it up: it never falls below a price someone is bidding, for this line or a higher one."""
    def __init__(self, stat, L):
        self.yards = stat in YARDS; L = [(n, b, k) if p is None else (n, p, p) for n, b, k, p in trim(L)]; hi, P = 1., []
        for i, (n, b, a) in enumerate(L):
            hi = min(hi, a) if a > 0 else hi; P.append((n, min((b+a)/2, hi) if b >= 1 or S.usable(b, a) else None, hi, min(max(x[1] for x in L[i:]), hi)))
        done = [n for n, p, *_ in P if p is not None and p >= SURE]; lo = max(done, default=0); P = [x for x in P if x[0] > lo]
        x, s, c = [float(lo)], [1.], 1.
        for k, (n, p, h, bid) in enumerate(P):
            if p is None:                                 # wide quote: keep it only if its asking price rules something out
                nxt = next((q for _, q, *_ in P[k:] if q is not None), 0.)
                if h > .9*c or h < nxt: continue
                p = (h+max(nxt, bid))/2
            c = min(c, p); x.append(n-.5 if self.yards else float(n)); s.append(c)
        for n, _, _, bid in P:                            # a skipped line, or the slope between two lines, can still sit under a bid
            at = n-.5 if self.yards else float(n); i = np.searchsorted(x, at)
            if i < len(x) and x[i] == at: s[i] = max(s[i], bid)
            elif bid > .05 and bid > (0 if i == len(x) else np.interp(at, x, s) if self.yards else s[i]): x.insert(i, at); s.insert(i, bid)
        s = list(np.maximum.accumulate(s[::-1])[::-1]); self.x, self.S = np.array(x), np.array(s); gap = np.diff(self.x); drop = -np.diff(self.S)
        self.ok = len(x) > 1 and not ((gap > 2.01*STEP[stat])&(drop > .3)).any()      # a big fall across missing strikes would be guesswork
        last = self.S[-1]; r = last/max(self.S[-2], 1e-3) if len(x) > 1 else .3; self.r = min(max(r, .05), .75); self.g, self.last = max(gap[-1] if len(gap) else 1., 1.), last
    def ppf(self, u):
        s = 1-np.asarray(u, float)                        # find x where the chance of beating it is s
        if self.yards:
            y = np.interp(-s, -self.S, self.x) if len(self.x) > 1 else np.full(len(s), self.x[0]); t = s < self.last
            y[t] = self.x[-1]+self.g*np.log(np.maximum(s[t], 1e-6)/max(self.last, 1e-6))/np.log(self.r); return y
        y = np.full(len(s), self.x[0])
        for x, c in zip(self.x[1:], self.S[1:]): y[s < c] = x
        c, x = self.last, self.x[-1]
        for _ in range(8): c *= self.r; x += 1; y[s < c] = x
        return y

def quotes(raw):
    """-> {(home, player key): {stat: [(n, bid, ask)]}}, open markets and the ones already settled "yes"."""
    out = {}
    for s, evs in raw.items():
        for e in evs:
            tm = S.split_teams(e.get("event_ticker", ""))
            if not tm: continue
            for m in e.get("markets") or []:
                a = re.match(r"\s*(.+?)\s*:\s*(\d+)\+", m.get("yes_sub_title") or m.get("title") or "")
                if not a or re.search(r"D/ST|Defense", a.group(1)): continue
                b, k = S.num(m.get("yes_bid_dollars")), S.num(m.get("yes_ask_dollars"))
                if m.get("result") == "yes": b = k = 1.
                elif m.get("status") not in ("active", "open", None) or b is None or k is None or m.get("result"): continue
                out.setdefault((tm[1], key(a.group(1))), {}).setdefault(S.SERIES[s], []).append((int(a.group(2)), b, k))
    return out

def shown(pos, Q, ch):
    """The prices themselves, for his page: {stat: [the highest line already reached, [[line, bid, ask, its chance in the forecast], ...]]}, trimmed as above"""
    out = {}
    for s in STATS[pos]:
        L = trim(Q.get(s, [])); hit = max((n for n, b, *_ in L if b >= 1), default=0); L = [[n, round(b, 2), round(k, 2), round(ch.get(s, {}).get(n, 0), 4)] for n, b, k, p in L if n > hit and b < 1]
        if hit or L: out[s] = [hit, L]
    return out

def left(ko, now): return min(max(1-(pd.Timestamp(now)-pd.Timestamp(ko)).total_seconds()/3600/LENGTH, 0), 1)

def forecast(p, Q, model, now):
    """One player's in-game forecast, or None when his main stat has no usable price."""
    pos = p["pos"]; Q = {s: uncross(L) for s, L in Q.items() if s in STATS[pos]}; q = {s: d for s, L in Q.items() if (d := Ladder(s, L)).ok}
    if {"QB":"pass_yds","RB":"rush_yds"}.get(pos, "rec_yds") not in q: return None
    m0, us, w = p.get("stats") or {}, model["usage"], left(p["ko"], now); D = dict(q); got = set(D)
    if not m0: return None
    if pos != "QB" and "rec_yds" not in D: r = m0.get("rec", 0) or .02; D.setdefault("rec", Negbin(r, us["catch_r"])); D["rec_yds"] = PerCatch(min(max(m0.get("rec_yds", 0)/r, 3), 20), us["catch_shape"])
    for s in STATS[pos]:                                  # no price: the pre-game expectation still stands
        if s in D or (s == "ints"): continue
        m = m0.get(s, 0)
        if s == "rec": y = D["rec_yds"].ppf((np.arange(400)+.5)/400).mean(); m = m*(y+5)/(m0.get("rec_yds", y)+5); D[s] = Negbin(m, us["catch_r"])      # catches follow the live yards
        elif s == "rush_yds" and pos != "QB": D[s] = Carries(max(m, .01), us["wr_rush_if_any"])
        elif s in YARDS: D[s] = fit(s, [(max(2, round(m*.85)), .5, 1)])
        else: D[s] = fit(s, [(1, 1-np.exp(-max(m, .02)), 1)])
    D["fum"] = fit("fum", [(1, max(1-np.exp(-m0.get("fum", 0)*w), .0011), 1)])      # only fumbles still to come; ones that happened are in his live score
    X, means = simulate(pos, D, model, n=8000, market=Q); means.pop("move"); bn, ch = means.pop("bonus"), means.pop("chance")
    return dict(q={k: [int(round(v*10)) for v in quantiles(x)] for k, x in X.items()}, m={k: round(float(x.mean()), 2) for k, x in X.items()}, s={k: round(v[0], 2) for k, v in means.items()}, bn=bn, by=sorted(got), l=shown(pos, Q, ch))

def build(raw, players, model, now, over=()):
    Q = quotes(raw); out = {}
    for p in players:
        if p["pos"] not in STATS or p.get("final") or not (p["ko"] <= now) or p["team"] in over or (pd.Timestamp(now)-pd.Timestamp(p["ko"])).total_seconds() > 4.75*3600: continue
        h = p["team"] if p["home"] else p["opp"]; L = Q.get((h, key(p["name"])))
        r = L and forecast(p, L, model, now)
        if r: out[p["id"]] = r
    return out

def plan(kos, finals, now, last_full, ends=None, turned=False):
    """What to do now. kos: {team: kickoff}; finals: teams whose game is over; last_full: time of the last full update.
    ends: when this week gives way to the next; turned: it just did, and the site still shows the old one.
    -> (games on now?, run a full update?, wait before looking again: "live" (5 minutes), "hourly" or None when the season is over)"""
    t = pd.Timestamp; h = lambda a, b: (t(b)-t(a)).total_seconds()/3600
    on = any(0 <= h(k, now) < LENGTH+1 and tm not in finals for tm, k in kos.items()); nxt = min((h(now, k) for k in kos.values() if k > now), default=None); age = h(last_full, now) if last_full else 99
    full = turned or age >= .8 or (nxt is not None and nxt < .2 and age > .3)      # hourly, and once more just before a kickoff
    return on, full, "live" if on or (nxt is not None and nxt < 1) or (ends and 0 < h(now, ends) < 1) else "hourly"

def published():
    """When the live site was last rebuilt, and for which week. This job can run for an hour, so its own copy of the data goes out of date."""
    try: d = json.loads(S.get(f"https://kgriffin1.github.io/gridline/data/status.json?{dt.datetime.now().timestamp():.0f}", 1)[0]); return d.get("at") or "", d.get("week")
    except Exception: return "", None

def main():
    import state
    from project import schedule
    from run import in_season, week_end, output
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"); G = S.csv(f"{S.NFLVERSE}/schedules/games.csv"); g = G[G.game_type=="REG"].copy(); ko = pd.to_datetime(g.gameday+" "+g.gametime.fillna("13:00")).dt.tz_localize("America/New_York").dt.tz_convert("UTC")
    sel = in_season(g, ko, pd.Timestamp(now))
    if not sel: print("Off season."); return
    season, week = sel; sched = schedule(G, season, week); state.load(season, week, sched, now); d = state.read(f"data/projections/{season}-{week:02d}.json"); kos = {t: s["ko"] for t, s in sched.items()}
    at, shows = published(); on, full, wait = plan(kos, {t for t, s in sched.items() if s["final"]}, now, max(state.read("site/data/status.json").get("at") or "", at) or None, week_end([pd.Timestamp(k) for k in kos.values()]).strftime("%Y-%m-%dT%H:%MZ"), shows is not None and shows < week)
    if on:
        out = build(S.kalshi_raw(), d.get("players", []), json.load(open("data/model.json")), now); json.dump(dict(at=now, week=week, p=out), open("live.json", "w"), separators=(",", ":")); print(len(out), "players with live odds"); output("push=1")
    print(dict(games_on=on, full_update=full, next=wait)); output(f"full={int(full)}"); output(f"next={wait}")

if __name__ == "__main__": os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); main()
