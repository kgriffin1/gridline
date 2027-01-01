"""PropLine: every betting line the app uses, from sportsbooks and from the Kalshi exchange, in one request for all games. Needs the PROPLINE_KEY repository secret.
Their terms (read December 30, 2026) allow showing prices in an app, public pages included, and keeping your own records, but not publishing the data in bulk. So no price is ever saved in this repository:
it holds forecasts only. The app gets each source's main line for one player at a time, when a stat is tapped (breakdown.py). Every answer is also kept for testing, in a separate private repository (record.py).
The key travels in a header, never in a web address, so it can't end up in an error message or a log."""
import datetime as dt, gzip, json, re, time, urllib.request, urllib.error
import record
from common import key as key_

BASE = "https://api.prop-line.com/v1/sports/football_nfl"
STAT = {"player_pass_yds":"pass_yds","player_pass_tds":"pass_tds","player_rush_yds":"rush_yds","player_reception_yds":"rec_yds","player_receptions":"rec","player_pass_interceptions":"ints","player_fumbles_lost":"fum","player_anytime_td":"tds","player_2plus_td":"tds"}
YESNO = {"player_fumbles_lost":1,"player_anytime_td":1,"player_2plus_td":2}      # quoted as yes/no, with no number
# read separately (exchange, below), or fixed-payout pick'em games whose "prices" are not odds
SKIP = {"kalshi","polymarket","polymarket_us","prizepicks","underdog","sleeper","dabble","parlayplay","pick6","draftkings_pick6","betr","courtside","rebet","fliff","sportzino","onyx","smarkets"}
# Weight = share of US regulated betting volume (state filings, March 2026). Nobody publishes volume per prop, so one share is used for every line.
# Checked in December 2026 on 2,511 catches and receiving-yards props, weeks 2-16, against results and the other books at the same line: nothing beat these weights by
# more than noise. Equal weights, the median and "trust Pinnacle more" all did worse, and Pinnacle alone was the worst. How the cut is removed made no difference on two-sided lines.
# Kalshi against the books at the same moment, 3,850 props, weeks 10-16: 1.3 points apart on average, near enough equal, best about half and half in the last hours. Its midpoints
# were unbiased over 67,000 quotes. So Kalshi gives the curve and the books pull its level halfway (ladders.blend). Lines came from public archives (azcal/mbm-nfl, dkaps6/imtiredofthis).
SHARE = {"draftkings":.358,"fanduel":.320,"betmgm":.098,"fanatics":.073,"caesars":.053}
SMALL, THIN = .02, .01                                   # books with no published share; betting exchanges whose player props barely trade
EXCHANGE = {"novig","prophetx"}
SAME = {"ballybet":"betrivers","betparx":"betrivers","heritage":"jazzsports","lowvig":"betonlineag","dst_propbuilder":"betonlineag","bet99":"elabet","sevenbet":"elabet"}      # same odds under several names: counted once

GONE = "Suspended or pulled"
def share(b): return SHARE.get(b, THIN if b in EXCHANGE else SMALL)


def implied(o): return 100/(o+100) if o > 0 else -o/(100-o)

def fair(o, u):
    """The exponent that makes both sides add up to 1: takes the book's cut out, more of it from the long shot."""
    lo, hi = .5, 3.
    for _ in range(40): m = (lo+hi)/2; lo, hi = (m, hi) if o**m+u**m > 1 else (lo, m)
    return lo

def call(path, key, log):
    for i in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(BASE+path, headers={"X-API-Key":key,"User-Agent":"gridline/1.0","Accept":"application/json","Accept-Encoding":"gzip"}), timeout=60)
            left = r.headers.get("X-Daily-Remaining")
            if left: log["propline_requests_left"] = int(left)
            time.sleep(.3); b = r.read(); d = json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b); record.keep(path, d); return d
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404) or i == 2: raise RuntimeError(f"PropLine answered {e.code}") from None      # "from None": no request details in the log
            time.sleep(min(30, float(e.headers.get("Retry-After") or 3*(i+1))))

def fetch(key, log, books=None):
    """Every game's lines, games in progress included, in one request -> list of games. books: only these; decided lines are marked "won" or "lost"."""
    ev = call("/odds?includeDecided=true&markets="+",".join(sorted(STAT))+(f"&bookmakers={books}" if books else ""), key, log); ev = ev.get("events", ev.get("data", [])) if isinstance(ev, dict) else ev; log["propline_games"] = len(ev); return ev

def started(ev, now): return bool(ev.get("live")) or bool(now and ev.get("commence_time") and ev["commence_time"][:16] <= now[:16])

def exchange(raw, names, book="kalshi"):
    """The Kalshi order book as PropLine passes it on: {(home, player key): (away, player, {stat: [(n, bid, ask)]})}, for n or more. The price to sell is what the other side costs, taken from 1.
    A side nobody offers is 0 or 1. A line already won is (n, 1, 1)."""
    out = {}
    for ev in raw:
        aw, hm = names.get(ev.get("away_team")), names.get(ev.get("home_team"))
        for bk in ev.get("bookmakers", []) if aw and hm else []:
            if bk.get("key") != book: continue
            L = {}
            for m in bk.get("markets", []):
                st = STAT.get(m.get("key"))
                if not st or m.get("period") or m.get("team") or m.get("suspended_at"): continue
                for o in m.get("outcomes", []):
                    who, nm, pt, dec = o.get("description") or m.get("description"), str(o.get("name", "")).lower(), o.get("point"), o.get("price_decimal"); side = "a" if nm in ("over","yes") else "b" if nm in ("under","no") else None
                    if m["key"] in YESNO: pt = YESNO[m["key"]]-.5 if pt is None or pt < 1 else pt
                    if not who or pt is None or side is None or "D/ST" in who or "Defense" in who: continue
                    v = L.setdefault((who, st, int(pt)+1), {})
                    if o.get("decided"): v["won"] = (o["decided"] == "won") == (side == "a"); continue
                    if lag(o, m) > 60: continue
                    if dec is None and o.get("price") and abs(o["price"]) >= 100: dec = 1/implied(o["price"])
                    if dec and dec > 1: v[side] = round(1/dec, 3)
            for (who, st, n), v in L.items():
                if "won" in v and not v["won"]: continue
                b, a = (1., 1.) if v.get("won") else (round(1-v["b"], 3) if "b" in v else 0., v.get("a", 1.))
                if (b, a) != (0., 1.): out.setdefault((hm, key_(who)), (aw, who, {}))[2].setdefault(st, []).append((n, b, a))
    return out

def listed(raw, names, book="kalshi"):
    """Which full-game lines the exchange still shows, whatever their price or state: {(home, player key): {stat: {n, ...}}}"""
    out = {}
    for ev in raw:
        hm = names.get(ev.get("home_team"))
        for m in (m for bk in ev.get("bookmakers", []) if bk.get("key") == book for m in bk.get("markets", [])) if hm else ():
            st = STAT.get(m.get("key"))
            if not st or m.get("period") or m.get("team"): continue
            for o in m.get("outcomes", []):
                who, pt = o.get("description") or m.get("description"), o.get("point")
                if m["key"] in YESNO: pt = YESNO[m["key"]]-.5 if pt is None or pt < 1 else pt
                if who and pt is not None: out.setdefault((hm, key_(who)), {}).setdefault(st, set()).add(int(pt)+1)
    return out

def usable(b, a):
    """Is an exchange quote tight enough to say something?"""
    return not (b is None or a is None or a <= 0 or a > 1 or a < b) and a-b <= min(.15, max(.04, .5*min((a+b)/2, 1-(a+b)/2)))

def two(a):
    """Only the asking price is passed on for two touchdowns. The bid that puts the middle where it usually sits below the ask (1,521 quotes)"""
    return 2*max(a-.0125, .72*a)-a

def rows(X):
    """exchange() -> rows like the ones from quotes(). A set of lines needs one near the middle: with only far-out ones left the fit would be guesswork, so the stat is dropped."""
    out = []
    for (hm, _), (aw, who, D) in X.items():
        for st, L in D.items():
            q = [(n, b, a) for n, b, a in L if usable(b, a)]
            if st == "tds": q = [x for x in q if x[0] != 2 or x[1] > 0]+[(2, two(a), a) for n, b, a in L if n == 2 and b == 0 and a <= .6]      # only the asking price is passed on for two touchdowns: the middle sits this far below it (1,521 quotes)
            if st == "tds" or any(.2 <= (b+a)/2 <= .8 for _, b, a in q): out += [dict(away=aw, home=hm, player=who, stat=st, n=n, p=(b+a)/2, w=1/(a-b+.01), bid=b, ask=a, book="Kalshi") for n, b, a in q]
    return out

def lag(o, m):
    """Seconds between a book's last update and the last time it showed this line; more than a minute means the line was pulled"""
    t = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")); a, b = o.get("last_seen_at"), m.get("last_update"); return (t(b)-t(a)).total_seconds() if a and b and len(a) > 16 and len(b) > 16 else 0.

FRESH, MOVED = 3, 5                                      # minutes: a live line must have been on the book's board this recently, and have moved this recently
def alive(L, ko, now):
    """Is a book really quoting this player's stat during the game? Many leave their pre-game line up after kickoff, or stop updating it. L: its outcomes for him and the stat. One must have changed since
    kickoff and lately: a live line drifts with the clock even when nothing happens. At halftime it stops, so Kalshi is then on its own."""
    t = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")) if s and len(s) > 16 else None; ago = lambda x: (t(now)-x).total_seconds()/60
    seen, moved = [x for o in L if (x := t(o.get("last_seen_at")))], [x for o in L if (x := t(o.get("last_change_at")))]
    return bool(seen and moved) and ago(max(seen)) <= FRESH and max(moved) > t(ko) and ago(max(moved)) <= MOVED

# "50+ Receiving Yards": ladders priced on one side only. During a game they are often all a book has left up (DraftKings at the Cotton Bowl, January 1, 2027), and each book's cut on them is steady: the power
# that makes the ladder agree with the same book's two-sided line, from 1,854 props on January 1, 2027. Eight in ten lie within .03. BetMGM's (1.23) ran from 1.18 to 1.34, too loose to use. Read live only.
# Rungs above 65% are left out: this takes too little off them, 3 to 5 points against Kalshi, where the rest came within 1.2.
LADDER = {"draftkings":1.09,"fanduel":1.11,"fanatics":1.12,"bovada":1.14}
RUNG = re.compile(r"(\d+)\+ ")

def american(i): return round(100/i-100) if i <= .5 else -round(100*i/(1-i))

def quotes(raw, names, detail=None, now=None, live=False):
    """Two-sided prices give each book's fair chance; its one-sided alternate lines are scaled to agree with them. A book with no two-sided line for a stat is ignored.
    -> the same rows as rows() gives for the exchange: away, home, player, stat, n (X >= n), p, w
    detail: a dict to fill with what each book said, {(home, player key): {stat: {book: entry}}}, left-out books and the reason included.
    live: read the games in progress instead of the ones to come, and only lines that are really live (alive). now then needs its seconds"""
    acc, names_, det = {}, {}, {} if detail is None else detail; slot = lambda hm, pl, st: det.setdefault((hm, key_(pl or "")), {}).setdefault(st, {})
    def note(hm, pl, st, bk, **e):
        b = SAME.get(bk, bk); S = slot(hm, pl, st); o = S.get(b)
        if o is None or (o["why"] and not e["why"]) or (o["why"] == GONE and e["why"] != GONE):      # of two names with the same odds, keep the one that can be used
            S[b] = dict(dict(n=None, o=None, u=None, p=None, ps={}, why=""), **e, also=o["also"] if o else [])
        if bk != b and bk not in S[b]["also"]: S[b]["also"].append(bk)
    for ev in raw:
        aw, hm = names.get(ev.get("away_team")), names.get(ev.get("home_team"))
        if started(ev, now) != live or not aw or not hm: continue
        for bk in ev.get("bookmakers", []):
            dfs = bk.get("key") in SKIP
            if dfs and bk["key"] != "underdog" or live and bk.get("pregame_only"): continue
            L, gone, raw_, rungs, seen_ = {}, set(), {}, {}, {}
            for m in bk.get("markets", []):
                st = STAT.get(m.get("key"))
                if st and m.get("suspended_at") and not dfs and not m.get("period") and not m.get("team"): gone.update((o.get("description") or m.get("description"), st) for o in m.get("outcomes", []))
                if dfs and st != "fum": continue                                                                      # Underdog is the only one with fumble lines
                if not st or m.get("period") or m.get("suspended_at") or m.get("team"): continue                       # full game, open lines only
                for o in m.get("outcomes", []):
                    pt, pr, nm = o.get("point"), o.get("price"), str(o.get("name", "")).lower(); side = "o" if nm in ("over","yes") else "u" if nm in ("under","no") else None
                    if live and side is None and bk["key"] in LADDER and m["key"] not in YESNO and (r := RUNG.match(nm)) and pr and abs(pr) >= 100 and lag(o, m) <= 60:
                        who = (o.get("description") or m.get("description"), st); rungs.setdefault(who, {})[int(r[1])] = implied(pr); seen_.setdefault(who, []).append(o)
                    if m["key"] in YESNO: pt = YESNO[m["key"]]-.5 if pt is None or pt < 1 else pt
                    if pt is None or not pr or abs(pr) < 100 or side is None: continue
                    if lag(o, m) > 60: gone.add((o.get("description") or m.get("description"), st)); continue   # pulled by the book
                    n = int(pt) if m.get("line_type") == "milestone" and pt % 1 == 0 else int(pt)+1               # "50+" is 50 or more; over 49.5 is too
                    who = (o.get("description") or m.get("description"), st); L.setdefault(who, {}).setdefault(n, {})[side] = implied(pr); raw_.setdefault(who, []).append(o)
            if live:
                L = {k: v for k, v in L.items() if alive(raw_[k], ev.get("commence_time"), now)}; rungs = {k: v for k, v in rungs.items() if k[0] and alive(seen_[k], ev.get("commence_time"), now)}
                for (pl, st), d in rungs.items():
                    f = {n: q for n, i in d.items() if .02 < (q := i**LADDER[bk["key"]]) <= .65}
                    if not f: continue
                    at = min(f, key=lambda n: abs(f[n]-.5)); gone.discard((pl, st)); note(hm, pl, st, bk["key"], n=at, o=american(d[at]), p=f[at])
                    for n, p in f.items():
                        if len(L.get((pl, st), {}).get(n, {})) < 2: acc.setdefault((aw, hm, names_.setdefault((hm, key_(pl)), pl), st, n), []).append((True, p, SAME.get(bk["key"], bk["key"])))
            for pl, st in gone-set(L): note(hm, pl, st, bk["key"], why=GONE)
            for (pl, st), d in L.items():
                g = {n: fair(v["o"], v["u"]) for n, v in d.items() if len(v) == 2 and .97 < v["o"]+v["u"] < 1.18}; two = {n: d[n]["o"]**k for n, k in g.items()}
                flat = st == "fum" and two and max(two.values()) > .35; at = min(two or d, key=lambda n: abs((two[n] if two else d[n].get("o", 1-d[n].get("u", .5)))-.5)); us = lambda s: american(d[at][s]) if s in d[at] and 0 < d[at][s] < 1 else None
                if pl: note(hm, pl, st, bk["key"], n=at, o=us("o"), u=us("u"), p=two.get(at), why="A flat payout, not real odds" if flat else "" if two else "Only one side is quoted" if not any(len(v) == 2 for v in d.values()) else "The two sides don’t add up")
                if not two or not pl: continue
                if flat: continue                                                  # a flat pick'em payout, not a chance of fumbling
                g = max(g[min(two, key=lambda n: abs(two[n]-.5))], 1)
                for n, v in d.items():
                    p = two.get(n, v["o"]**g if "o" in v and "u" not in v else None)
                    if p is not None and .02 < p < .98: acc.setdefault((aw, hm, names_.setdefault((hm, key_(pl)), pl), st, n), []).append((n in two, p, SAME.get(bk["key"], bk["key"])))
    rows = []
    for (aw, hm, pl, st, n), v in acc.items():
        two, S = any(t for t, _, _ in v), slot(hm, pl, st); g = {}
        for t, p, b in v:
            if t == two: g.setdefault(b, []).append(p)
        g = {b: sum(x)/len(x) for b, x in g.items()}
        if two:
            if len(g) > 2:                                # drop a book that is far from the rest: usually a stale line
                mid = sorted(g.values())[len(g)//2]; g = {b: p for b, p in g.items() if abs(p-mid) < .12}
            tot = sum(share(b) for b in g); p = sum(share(b)*p for b, p in g.items())/tot
        elif len(g) > 1: tot = sum(share(b) for b in g); p = min(g.values())      # one-sided long shots carry a big hidden cut, so the lowest price is the closest to fair
        else: continue                                    # and a single book's is not used at all
        for b, p_ in g.items(): S[b]["ps"][n] = p_
        k = len(g)
        rows.append(dict(away=aw, home=hm, player=pl, stat=st, n=n, p=p, w=max(min(1, tot/.7), .02), bid=None, ask=None, book="Sportsbooks", books=k))
    for P in det.values():
        for S in P.values():
            for e in S.values():
                if not e["why"] and not e["ps"]: e["why"] = "Far from the other books, so probably stale"
                elif not e["why"] and e["n"] not in e["ps"]: e["why"] = "This line was far from the other books, so only its other lines count"
    return rows
