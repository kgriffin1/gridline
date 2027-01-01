"""In-game forecasts. The Kalshi exchange and some sportsbooks keep quoting full-game totals while a game is on, so their prices (read through PropLine) already include what a player has done, the score, the
time left and injuries. They are combined as before kickoff: Kalshi gives the curve, the books pull its level halfway, and no line ends up outside Kalshi's bid and ask. Runs every minute during games (live.yml) and writes live.json to the "live" branch, which the app reads.
Nothing here touches the pre-game forecasts: those stay locked at kickoff."""
import json, os, datetime as dt
import numpy as np, pandas as pd
import propline, record, sources as S
from common import key
from scipy.stats import poisson
from ladders import simulate, quantiles, fit, uncross, Negbin, PerCatch, Carries, YARDS, BOOKS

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
            hi = min(hi, a) if a > 0 else hi; P.append((n, min((b+a)/2, hi) if b >= 1 or propline.usable(b, a) else None, hi, min(max(x[1] for x in L[i:]), hi)))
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
    def pull(self, B):
        """Shifts the curve toward the sportsbooks, as ladders.blend does before a game. B: [(n, chance, weight)]. A line more than 12 points from Kalshi's is left out: one of them hasn't caught up with the
        last play, and Kalshi is the one with a bid and an ask to check. Returns whether it used any"""
        lo = lambda p: np.log(np.clip(p, .003, .997)/(1-np.clip(p, .003, .997))); open_ = (self.S < 1)&(self.S > 0); x, S = self.x, self.S
        on = [(n, p, w, q) for n, p, w in B if x[0] < (at := n-.5 if self.yards else n) <= x[-1] for q in [float(np.interp(at, x[open_], lo(S[open_])))] if abs(p-1/(1+np.exp(-q))) < .12] if open_.any() else []
        if not on: return False
        n, p, w, q = (np.array(v, float) for v in zip(*on)); g = w*p*(1-p); d = BOOKS*min(1., w.max())*float(((lo(p)-q)*g).sum()/g.sum())
        self.S = np.where(open_, 1/(1+np.exp(-(np.log(np.clip(S, 1e-5, 1-1e-5)/(1-np.clip(S, 1e-5, 1-1e-5)))+d))), S); self.last = float(self.S[-1]); self.r = min(max(self.last/max(self.S[-2], 1e-3), .05), .75) if len(x) > 1 else self.r
        return True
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
    """-> {(home, player key): {stat: [(n, bid, ask)]}}, open lines and the ones already won."""
    from run import NAMES
    Q = {k: v[2] for k, v in propline.exchange(raw, NAMES).items()}
    for L in Q.values():                                  # two touchdowns come with an asking price only, which isn't the same as nobody bidding
        if "tds" in L: L["tds"] = [(n, max(propline.two(a), 0.) if n == 2 and b == 0 and 0 < a <= .6 else b, a) for n, b, a in L["tds"]]
    return Q

def reached(seen, now, others):
    """The highest line of each stat that he has already reached. The exchange closes a line once it's reached, and then it's gone from the feed, usually without being marked as won. A count can't be
    lost before the game ends, so a line that was there at kickoff and has vanished from below the ones still open was reached. If all of a stat's lines are gone, they were reached too, as long as the
    feed still has other lines of his and that stat for somebody else in his game; otherwise the feed just isn't showing them.
    seen: {stat: [lines at kickoff]}; now: {stat: {lines still shown}}; others: the stats still shown for anyone else in the game"""
    out = {}
    for s, K in seen.items():
        op = now.get(s); gone = [n for n in K if n < min(op)] if op else list(K) if s in others and any(now.values()) else []
        if gone: out[s] = max(gone)
    return out

class Past:
    """A count whose last line he has reached, with nothing left to bet on: what he has, plus his pre-game rate over the time left"""
    def __init__(self, n, rate): self.n, self.rate = n, max(rate, 1e-4)
    def ppf(self, u): return self.n+poisson.ppf(np.clip(np.asarray(u, float), 0, 1-1e-9), self.rate)

class Rest:
    """A stat only the sportsbooks are quoting. Their one line says where the middle is, not how much is still open, so: what he has, plus his pre-game pace over the time left, with what he has set to match
    the line. have: the least he can have (lines reached); m: his pre-game average; w: the share of the game left"""
    def __init__(self, stat, B, m, w, have=0):
        self.yards = stat in YARDS; n, p, _ = min(B, key=lambda b: abs(b[1]-.5)); p = min(max(p, .005), .995); self.have, left_ = float(have), max(m*w, .05); cut = n-.5 if self.yards else n
        if self.yards:
            self.R = fit(stat, [(max(2, round(left_*.9)), .5, 1)]); self.k = 1.; at = float(self.R.ppf(np.array([1-p]))[0]); c = cut-at
            if c < self.have: self.k = max(cut-self.have, 1.)/max(at, 1.)                      # he needs more than his usual pace for this line: stretch what's left instead
            else: self.have = c
        else:
            c = min(range(int(have), max(int(have), n-1)+1), key=lambda c: abs(poisson.sf(n-c-1, left_)-p)); lo, hi = 1e-4, 30.
            for _ in range(50): r = (lo+hi)/2; lo, hi = (r, hi) if poisson.sf(n-c-1, r) < p else (lo, r)
            self.have, self.R = c, lo
    def ppf(self, u): u = np.clip(np.asarray(u, float), 0, 1-1e-9); return self.have+(self.k*self.R.ppf(u) if self.yards else poisson.ppf(u, self.R))

def shown(pos, Q, ch, B={}):
    """Our chance of each line, for his page: {stat: [the highest line already reached, [[line, chance], ...]]}, trimmed as above. The prices themselves aren't saved: this file is public."""
    out = {}
    for s in STATS[pos]:
        L = trim(Q.get(s, [])); hit = max((n for n, b, *_ in L if b >= 1), default=0); L = [[n, round(ch.get(s, {}).get(n, 0), 4)] for n, b, k, p in L if n > hit and b < 1]
        if not L and B.get(s): L = [[n, round(ch[s][n], 4)] for n, *_ in sorted(B[s]) if n > hit and n in ch.get(s, {})]      # only the books quote it
        if hit or L: out[s] = [hit, L]
    return out

def left(ko, now): return min(max(1-(pd.Timestamp(now)-pd.Timestamp(ko)).total_seconds()/3600/LENGTH, 0), 1)

def forecast(p, Q, model, now, hit=None, B=None):
    """One player's in-game forecast, or None when his main stat has no usable price. hit: {stat: the highest line he has reached}. B: {stat: [(n, chance, weight)]}, sportsbooks' live lines"""
    pos = p["pos"]; hit = {s: n for s, n in (hit or {}).items() if s in STATS[pos]}; Q = {**Q, **{s: [(n, 1., 1.)]+[x for x in Q.get(s, []) if x[0] > n] for s, n in hit.items()}}; Q = {s: uncross(L) for s, L in Q.items() if s in STATS[pos]}; q = {s: d for s, L in Q.items() if (d := Ladder(s, L)).ok}
    m0, us, w = p.get("stats") or {}, model["usage"], left(p["ko"], now); top = {s: max((n for n, b, a in Q.get(s, []) if b >= 1), default=0) for s in STATS[pos]}; B = {s: L for s in STATS[pos] if (L := [b for b in (B or {}).get(s, []) if b[0] > top[s]])}
    if not m0: return None
    books = [s for s in q if s in B and q[s].pull(B[s])]
    for s in B:
        if s not in q: q[s] = Rest(s, B[s], m0.get(s, 0), w, top[s]); books.append(s)
    if {"QB":"pass_yds","RB":"rush_yds"}.get(pos, "rec_yds") not in q: return None
    D = dict(q); got = set(D)
    if pos != "QB" and "rec_yds" not in D: r = m0.get("rec", 0) or .02; D.setdefault("rec", Negbin(r, us["catch_r"])); D["rec_yds"] = PerCatch(min(max(m0.get("rec_yds", 0)/r, 3), 20), us["catch_shape"])
    for s in STATS[pos]:                                  # no price: the pre-game expectation still stands
        if s in D or (s == "ints" and not any(b >= 1 for _, b, _ in Q.get(s, []))): continue
        m = m0.get(s, 0); h = max((n for n, b, a in Q.get(s, []) if b >= 1), default=0)
        if h and s not in YARDS: D[s] = Past(h, m*w); got.add(s)
        elif s == "rec": y = D["rec_yds"].ppf((np.arange(400)+.5)/400).mean(); m = m*(y+5)/(m0.get("rec_yds", y)+5); D[s] = Negbin(m, us["catch_r"])      # catches follow the live yards
        elif s == "rush_yds" and pos != "QB": D[s] = Carries(max(m, .01), us["wr_rush_if_any"])
        elif s in YARDS: D[s] = fit(s, [(max(2, round(m*.85)), .5, 1)])
        else: D[s] = fit(s, [(1, 1-np.exp(-max(m, .02)), 1)])
    D["fum"] = fit("fum", [(1, max(1-np.exp(-m0.get("fum", 0)*w), .0011), 1)])      # only fumbles still to come; ones that happened are in his live score
    c = {}; X, means = simulate(pos, D, model, n=8000, market=Q, shapes=c, lines={s: [n for n, *_ in B[s]] for s in books}); means.pop("move"); bn, ch = means.pop("bonus"), means.pop("chance")
    return dict(q={k: [int(round(v*10)) for v in quantiles(x)] for k, x in X.items()}, m={k: round(float(x.mean()), 2) for k, x in X.items()}, s={k: round(v[0], 2) for k, v in means.items()}, bn=bn, by=sorted(got), l=shown(pos, Q, ch, {s: B[s] for s in books}), bk=sorted(books), c={s: c[s] for s in STATS[pos] if s in got and s in c})

def build(raw, players, model, now, over=(), seen=lambda pid: {}, clock=None):
    from run import NAMES
    Q = quotes(raw); N = propline.listed(raw, NAMES); out = {}; B = {}
    for x in propline.quotes(raw, NAMES, now=dt.datetime.now(dt.timezone.utc).isoformat() if clock is None else clock, live=True):
        if x["w"] >= .1: B.setdefault((x["home"], key(x["player"])), {}).setdefault(x["stat"], []).append((x["n"], x["p"], x["w"]))      # one small book alone doesn't say enough
    for p in players:
        if p["pos"] not in STATS or p.get("final") or not (p["ko"] <= now) or p["team"] in over or (pd.Timestamp(now)-pd.Timestamp(p["ko"])).total_seconds() > 4.75*3600: continue
        h = p["team"] if p["home"] else p["opp"]; k = (h, key(p["name"])); L = Q.get(k, {})
        r = (L or k in B) and forecast(p, L, model, now, reached(seen(p["id"]), N.get(k, {}), {s for o, v in N.items() if o[0] == h and o != k for s in v}), B.get(k))
        if r: out[p["id"]] = r
    return out

def plan(kos, finals, now, last_full, ends=None, turned=False):
    """What to do now. kos: {team: kickoff}; finals: teams whose game is over; last_full: time of the last full update.
    ends: when this week gives way to the next; turned: it just did, and the site still shows the old one.
    -> (games on now?, run a full update?, wait before looking again: "live" (soon), "hourly" or None when the season is over)"""
    t = pd.Timestamp; h = lambda a, b: (t(b)-t(a)).total_seconds()/3600
    on = any(0 <= h(k, now) < LENGTH+1 and tm not in finals for tm, k in kos.items()); nxt = min((h(now, k) for k in kos.values() if k > now), default=None); age = h(last_full, now) if last_full else 99
    full = turned or age >= .8 or (nxt is not None and nxt < .2 and age > .3)      # hourly, and once more just before a kickoff
    return on, full, "live" if on or (nxt is not None and nxt < 1) or (ends and 0 < h(now, ends) < 1) else "hourly"

CAP_UPDATE, SPARE = 5, 60                                 # requests one hourly update spends at most, and a cushion for updates started by hand
def pace(left, kos, finals, now, on=True):
    """Seconds until the next refresh. Every minute while a game is on, if today's requests allow it: each refresh spends one, and the count starts over at midnight UTC. What the hourly updates
    need until then is set aside first. If the rest won't cover the games still to come today, the refreshes are spread out evenly, up to eight minutes apart. Every four minutes with no game on yet."""
    if not on: return 240
    if left is None: return 60
    t, end = pd.Timestamp(now), pd.Timestamp(now).floor("D")+pd.Timedelta(days=1); span = []
    for a, b in sorted((max(pd.Timestamp(k), t), min(pd.Timestamp(k)+pd.Timedelta(hours=LENGTH+.35), end)) for tm, k in kos.items() if tm not in finals):      # minutes with at least one game on, overlaps counted once
        if b > a: span[-1:] = [(span[-1][0], max(span[-1][1], b))] if span and a <= span[-1][1] else [*span[-1:], (a, b)]
    need = max(sum((b-a).total_seconds() for a, b in span)/60, 1); free = left-SPARE-CAP_UPDATE*np.ceil((end-t).total_seconds()/3600)
    return int(min(max(np.ceil(4*need/max(free, 1))*15, 60), 480))

def kickoff_lines(pid):
    """{stat: [Kalshi lines quoted at kickoff]}, from the site's own record of what each forecast rests on (breakdown.py). Kept on disk, because this runs every few minutes."""
    f = f"/tmp/kickoff-{pid}.json"
    if not os.path.exists(f):
        try: d = json.loads(S.get(f"https://kgriffin1.github.io/gridline/data/src/{pid}.json", 1)[0]); v = {s: [r[0] for r in t["by"] if r[1] is not None] for s, t in d["s"].items() if t.get("by")}
        except Exception: return {}
        json.dump(v, open(f, "w"))
    return json.load(open(f))

def published():
    """When the live site was last rebuilt, and for which week. This job can run for an hour, so its own copy of the data goes out of date."""
    try: d = json.loads(S.get(f"https://kgriffin1.github.io/gridline/data/status.json?{dt.datetime.now().timestamp():.0f}", 1)[0]); return d.get("at") or "", d.get("week")
    except Exception: return "", None

def ask(key_, log):
    """Every book's live lines, in one request. If that fails, Kalshi's alone, which is a far smaller answer."""
    record.LIVE = True
    try: return propline.fetch(key_, log)
    except Exception as e: print("Every book failed, asking for Kalshi alone:", type(e).__name__); return propline.fetch(key_, log, "kalshi")

def main():
    import state
    from project import schedule
    from run import in_season, week_end, output
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"); G = S.csv(f"{S.NFLVERSE}/schedules/games.csv"); g = G[G.game_type=="REG"].copy(); ko = pd.to_datetime(g.gameday+" "+g.gametime.fillna("13:00")).dt.tz_localize("America/New_York").dt.tz_convert("UTC")
    sel = in_season(g, ko, pd.Timestamp(now))
    if not sel: print("Off season."); return
    season, week = sel; sched = schedule(G, season, week); state.load(season, week, sched, now); d = state.read(f"data/projections/{season}-{week:02d}.json"); kos = {t: s["ko"] for t, s in sched.items()}
    log = {}; at, shows = published(); on, full, wait = plan(kos, {t for t, s in sched.items() if s["final"]}, now, max(state.read("site/data/status.json").get("at") or "", at) or None, week_end([pd.Timestamp(k) for k in kos.values()]).strftime("%Y-%m-%dT%H:%MZ"), shows is not None and shows < week)
    if on:
        key_ = (os.environ.get("PROPLINE_KEY") or "").strip(); out = build(ask(key_, log) if key_ else [], d.get("players", []), json.load(open("data/model.json")), now, seen=kickoff_lines); json.dump(dict(at=now, week=week, p=out), open("live.json", "w"), separators=(",", ":")); print(len(out), "players with live odds;", log.get("propline_requests_left"), "requests left today;", sum(bool(x["bk"]) for x in out.values()), "with sportsbook lines too"); output("push=1")
    every = pace(log.get("propline_requests_left"), kos, {t for t, s in sched.items() if s["final"]}, now, on); output(f"every={every}"); print(dict(games_on=on, full_update=full, next=wait, every=every)); output(f"full={int(full)}"); output(f"next={wait}")

if __name__ == "__main__": os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); main()
