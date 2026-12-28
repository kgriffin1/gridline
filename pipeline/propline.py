"""PropLine: sportsbook player props, blended with Kalshi. Needs the PROPLINE_KEY repository secret; without it this step is skipped.
Their terms allow using the odds and showing single values, but not republishing the feed. So nothing raw is saved, and only the number of books reaches the site.
The key travels in a header, never in a web address, so it can't end up in an error message or a log."""
import gzip, json, time, urllib.request, urllib.error

BASE = "https://api.prop-line.com/v1/sports/football_nfl"
STAT = {"player_pass_yds":"pass_yds","player_pass_tds":"pass_tds","player_rush_yds":"rush_yds","player_reception_yds":"rec_yds","player_receptions":"rec","player_pass_interceptions":"ints","player_fumbles_lost":"fum","player_anytime_td":"tds","player_2plus_td":"tds"}
YESNO = {"player_fumbles_lost":1,"player_anytime_td":1,"player_2plus_td":2}      # quoted as yes/no, with no number
# read directly already, or fixed-payout pick'em games whose "prices" are not odds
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
            time.sleep(.3); b = r.read(); return json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b)
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404) or i == 2: raise RuntimeError(f"PropLine answered {e.code}") from None      # "from None": no request details in the log
            time.sleep(min(30, float(e.headers.get("Retry-After") or 3*(i+1))))

def fetch(key, games, log):
    """games: {(away, home) team names} still to be played -> list of event odds. One request for the list, then one per game."""
    out = []; ev = call("/events", key, log); ev = ev.get("events", ev.get("data", [])) if isinstance(ev, dict) else ev; ask = ",".join(sorted(STAT))
    for e in ev:
        if (e.get("away_team"), e.get("home_team")) not in games: continue
        try: out.append(call(f"/events/{e['id']}/odds?markets={ask}", key, log))
        except RuntimeError as x:
            if "404" not in str(x): raise                 # a game with no props yet is fine, a refused key is not
    log["propline_games"] = len(out); return out

def quotes(raw, names):
    """Two-sided prices give each book's fair chance; its one-sided alternate lines are scaled to agree with them. A book with no two-sided line for a stat is ignored.
    -> the same rows as Kalshi: away, home, player, stat, n (X >= n), p, w"""
    acc = {}
    for ev in raw:
        aw, hm = names.get(ev.get("away_team")), names.get(ev.get("home_team"))
        if ev.get("live") or not aw or not hm: continue
        for bk in ev.get("bookmakers", []):
            dfs = bk.get("key") in SKIP
            if dfs and bk["key"] != "underdog": continue
            L = {}
            for m in bk.get("markets", []):
                st = STAT.get(m.get("key"))
                if dfs and st != "fum": continue                                                                      # Underdog is the only one with fumble lines
                if not st or m.get("period") or m.get("suspended_at") or m.get("team"): continue                       # full game, open lines only
                for o in m.get("outcomes", []):
                    pt, pr, nm = o.get("point"), o.get("price"), str(o.get("name", "")).lower(); side = "o" if nm in ("over","yes") else "u" if nm in ("under","no") else None
                    if m["key"] in YESNO: pt = YESNO[m["key"]]-.5 if pt is None or pt < 1 else pt
                    if pt is None or not pr or abs(pr) < 100 or side is None: continue
                    if o.get("last_seen_at") and m.get("last_update") and o["last_seen_at"][:16] < m["last_update"][:16]: continue   # pulled by the book
                    n = int(pt) if m.get("line_type") == "milestone" and pt % 1 == 0 else int(pt)+1               # "50+" is 50 or more; over 49.5 is too
                    L.setdefault((o.get("description") or m.get("description"), st), {}).setdefault(n, {})[side] = implied(pr)
            for (pl, st), d in L.items():
                g = {n: fair(v["o"], v["u"]) for n, v in d.items() if len(v) == 2 and .97 < v["o"]+v["u"] < 1.18}; two = {n: d[n]["o"]**k for n, k in g.items()}
                if not two or not pl: continue
                if st == "fum" and max(two.values()) > .35: continue                                                  # a flat pick'em payout, not a chance of fumbling
                g = max(g[min(two, key=lambda n: abs(two[n]-.5))], 1)
                for n, v in d.items():
                    p = two.get(n, v["o"]**g if "o" in v and "u" not in v else None)
                    if p is not None and .02 < p < .98: acc.setdefault((aw, hm, pl, st, n), []).append((n in two, p, SAME.get(bk["key"], bk["key"])))
    rows = []
    for (aw, hm, pl, st, n), v in acc.items():
        two = any(t for t, _, _ in v); g = {}
        for t, p, b in v:
            if t == two: g.setdefault(b, []).append(p)
        g = {b: sum(x)/len(x) for b, x in g.items()}
        if two:
            if len(g) > 2:                                # drop a book that is far from the rest: usually a stale line
                mid = sorted(g.values())[len(g)//2]; g = {b: p for b, p in g.items() if abs(p-mid) < .12}
            tot = sum(share(b) for b in g); p = sum(share(b)*p for b, p in g.items())/tot
        elif len(g) > 1: tot = sum(share(b) for b in g); p = min(g.values())      # one-sided long shots carry a big hidden cut, so the lowest price is the closest to fair
        else: continue                                    # and a single book's is not used at all
        k = len(g)
        rows.append(dict(away=aw, home=hm, player=pl, stat=st, n=n, p=p, w=max(min(1, tot/.7), .02), bid=None, ask=None, book="Sportsbooks", books=k))
    return rows
