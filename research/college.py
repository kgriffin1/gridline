"""Temporary, January 1, 2027: records a college bowl from every book, a minute apart, to learn which sportsbooks keep quoting players during a game. Goes to the private repository only.
python research/college.py <minutes>   (0: one look, totals printed)"""
import collections, datetime as dt, os, subprocess, sys, time
sys.path.insert(0, "pipeline"); import propline as P, record as R
P.BASE = "https://api.prop-line.com/v1/sports/football_ncaaf"; root = os.environ["RECORD_DIR"]; os.environ["RECORD_DIR"] = root+"/college"; R.LIVE = True; end = time.time()+60*int(sys.argv[1]); i = 0
while True:
    t = time.time(); log = {}; i += 1
    try:
        ev = P.fetch(os.environ["PROPLINE_KEY"].strip(), log); left = log.get("propline_requests_left") or 0
        if i % 15 == 1:
            for e in ev:
                n = collections.Counter({b["key"]: sum(len(m["outcomes"]) for m in b["markets"]) for b in e["bookmakers"]}); print(e["commence_time"][:16], "live" if e.get("live") else "", len(n), "books,", sum(n.values()), "prices, kalshi", n["kalshi"], flush=True)
            print(dt.datetime.now(dt.timezone.utc).strftime("%H:%M"), left, "requests left", flush=True)
        if left < 250: break
    except Exception as e: print("failed", type(e).__name__, str(e)[:60], flush=True)
    if i % 30 == 0: subprocess.Popen(["bash", "pipeline/keep.sh"], env={**os.environ, "RECORD_DIR": root})
    if time.time() >= end: break
    time.sleep(max(0, 60-(time.time()-t)))
