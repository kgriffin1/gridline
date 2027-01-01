import os, sys, json, io, gzip, tempfile, shutil; sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pipeline"))
import numpy as np, pandas as pd
import sources as S, ladders as L, project as P

# made-up prices, (line, bid, ask)
TD = [(1,.93,.95),(2,.76,.78),(3,.5,.52),(4,.25,.27),(5,.09,.12),(6,.02,.05)]
YD = [(40,.9,.91),(50,.82,.84),(60,.73,.75),(70,.62,.64),(80,.52,.53),(90,.43,.45),(100,.34,.36),(120,.21,.23),(140,.12,.14),(160,.06,.08)]
NM = {"Tampa Bay Buccaneers":"TB","Atlanta Falcons":"ATL","Carolina Panthers":"CAR","Pittsburgh Steelers":"PIT"}
def book(who, st, L, seen="2026-12-27T19:59:40Z"):
    """An exchange's quotes as PropLine sends them; a side nobody offers is left out"""
    out = []
    for n, b, a in L:
        o = lambda nm, p, **k: dict(name=nm, description=who, point=n-.5, price=-110, price_decimal=round(1/p, 6) if p else None, last_seen_at=seen, **k)
        out += [o("Over", 1, decided="won"), o("Under", 1, decided="lost")] if b == a == 1 else ([o("Over", a)] if a < 1 else [])+([o("Under", 1-b)] if b > 0 else [])
    return dict(key=st, line_type="alternate", period=None, suspended_at=None, last_update="2026-12-27T20:00:00Z", outcomes=out)
model = json.load(open(os.path.join(os.path.dirname(__file__), "..", "data", "model.json")))

def test_weeks_for_league_tab():
    import export, pandas as pd
    d = tempfile.mkdtemp(); q = [10*i for i in range(101)]
    pl = lambda i, n, pos, tm, keys, **k: dict(ko="2026-09-13T17:00Z", id=i, name=n, pos=pos, team=tm, opp="BBB" if tm=="AAA" else "AAA", q={x:q for x in keys}, m={x:9. for x in keys}, slot=1, **k)
    for w in (1, 2):
        json.dump(dict(season=2026, week=w, players=[pl("1","Al One","WR","AAA",["std","half","ppr"],stats=dict(rec=4.,fum=.02)), pl("2","Bo Two","WR","BBB",["half"] if w==2 else ["std","half","ppr"],**({} if w==2 else dict(stats=dict(rec=6.))))]), open(f"{d}/{w}.json","w"))
    G = pd.DataFrame([dict(season=2026,week=w,game_type="REG",home_score=s) for w, s in ((1,20.),(2,17.))])
    A = pd.DataFrame([dict(season=2026,week=w,key="alone",position="WR",team=t) for w in (1,2) for t in ("AAA","BBB")]); sn = pd.DataFrame([dict(week=1,player="Bo Two",offense_snaps=30)])
    fs = [f"{d}/1.json", f"{d}/2.json"]; W = export.weeks(fs, A, sn, G, d+"/o.json")
    assert W[1]["1"][3]==1 and W[1]["2"][3]==1 and W[2]["2"][3]==0                 # box score, snaps only, and a late scratch
    assert W[2]["2"][4]==[6.,9.,12.]                                              # half-PPR-only forecast: his usual six catches
    G.loc[1,"home_score"] = None; assert list(export.weeks(fs, A, sn, G, d+"/o.json"))==[1]      # an unfinished week waits
    shutil.rmtree(d)

def test_games_ahead():
    import xfp, pandas as pd
    d = tempfile.mkdtemp(); [json.dump(dict(mx={"AA":v}), open(f"{d}/2026-{w}.json","w")) for w, v in ((10, {"11":[90,91,92,93],"12":[80,80,80,80]}), (11, {"12":[105,106,107,108]}))]
    g = pd.DataFrame([dict(season=2026,game_type="REG",week=w,home_team=h,away_team=a,home_score=s) for w, h, a, s in ((10,"AA","BB",20), (11,"AA","CC",None), (11,"BB","DD",7), (12,"CC","AA",None), (13,"BB","CC",None), (18,"AA","BB",None))])
    o = xfp.ahead(2026, 11, g, d); shutil.rmtree(d); assert o["AA"] == {11:["CC",1,90,91,92,93], 12:["CC",0,105,106,107,108]} and list(o["BB"]) == [13] and o["CC"][11][1:] == [0,100,100,100,100] and "DD" not in o      # week 13 is AA's bye; played games and Week 18 are left out

def test_record():
    import record as R, datetime as dt, lzma, glob
    d = tempfile.mkdtemp(); T = lambda s: dt.datetime.fromisoformat(s+"+00:00"); ev = [dict(id="1",bookmakers=[dict(key="kalshi",anything="é")])]
    os.environ.pop("RECORD_DIR", None); assert R.keep("/odds?x", ev) is None      # off unless asked for
    os.environ["RECORD_DIR"] = d
    try:
        f = R.keep("/odds?markets=x", ev, T("2027-09-08T14:41:05")); assert f.endswith("2027/2027-09-08/144105-odds.json.xz") and json.load(lzma.open(f)) == dict(at="2027-09-08T14:41:05+00:00", data=ev)      # whole, at any hour
        assert R.keep("/injuries/history", {}, T("2027-09-10T14:41:00")).endswith("144100-injuries-history.json.xz")
        R.LIVE = True; q = lambda n, t, p: dict(key="player_receptions",description=n,last_update=t,outcomes=[dict(name="Over",point=3.5,price=p,last_seen_at=t)]); g = lambda *b: dict(events=[dict(id="1",home_team="H",bookmakers=[dict(key=k,markets=m) for k, m in b])])
        A = [g(("dk",[q("X","t1",-110),q("X","t1",150)]),("kalshi",[q("Y","t1",120)])), g(("dk",[q("X","t2",-110),q("X","t2",160)]),("kalshi",[q("Y","t2",120)])), g(("dk",[q("X","t3",-110)]),("fd",[q("Z","t3",100)]))]      # a price moves; a book goes, another comes
        L = [R.keep("/odds?m", a, T(f"2027-09-12T17:1{i}:09")) for i, a in enumerate(A)]; assert len(set(L)) == 1 and L[0].endswith("171009-live.jsonl") and len(list(R.replay(open(L[0])))) == 3
        bare = lambda ev: [(b["key"], [R.still(m) for m in b["markets"]]) for e in ev for b in e["bookmakers"]]
        for a, (at, r) in zip(A, R.replay(open(L[0]))): assert bare(a["events"]) == bare(r), at
        assert len(open(L[0]).read().split("\n")[1]) < len(open(L[0]).read().split("\n")[0])/2 and R.keep("/odds?m&bookmakers=kalshi", A[0], T("2027-09-12T17:14:09")).endswith("171409-live-kalshi.jsonl"); R.LIVE = False
        assert R.keep("/odds?x", {1}) is None and R.keep("/odds?m", ev, T("2028-01-09T15:00:00")).startswith(d+"/2027/")           # January belongs to the season before
    finally: R.LIVE = False; os.environ.pop("RECORD_DIR"); shutil.rmtree(d); [os.remove(x) for x in glob.glob(d+".*.last")]

def test_live_asks_for_every_book():
    import live as V, propline as P
    old = P.fetch, V.record.LIVE; asked = []; ev = [dict(id="1",bookmakers=[dict(key="dk"),dict(key="kalshi")])]
    def fetch(k, log, books=None):
        asked.append(books)
        if books is None and bad: raise TimeoutError
        return ev
    try:
        P.fetch = fetch; bad = False; assert V.ask("k", {}) == ev and asked == [None]
        bad = True; assert V.ask("k", {}) == ev and asked == [None, None, "kalshi"]
    finally: P.fetch, V.record.LIVE = old

def test_views_never_go_stale():
    import export, views, pandas as pd
    d, here = tempfile.mkdtemp(), os.getcwd(); q = [10*i for i in range(101)]; p = lambda i, n, tm: dict(id=i, name=n, pos="WR", team=tm, opp="BBB" if tm=="AAA" else "AAA", ko="2026-09-13T17:00Z", q={x:q for x in ("std","half","ppr")}, m=dict(std=7.,half=9.,ppr=11.), slot=1)
    os.chdir(d)
    try:
        a, b = "2026-09-10T00:15Z", "2026-09-11T00:15Z"; views.write(views.path(2026, 1), {a:{"1":[5,2,6],"2":[8,2,6],"3":[9,2,6]}, b:{"1":[9,2,6],"3":[9.05,2,6]}})
        json.dump(dict(season=2026, week=1, players=[p("1","Al One","AAA"), p("2","Bo Two","BBB"), p("3","Cy Three","BBB")]), open("w.json","w"))
        A = pd.DataFrame([dict(season=2026,week=1,key=k,position="WR",team=t) for k, t in (("alone","AAA"),("cythree","BBB"))])
        export.weeks(["w.json"], A, None, pd.DataFrame([dict(season=2026,week=1,game_type="REG",home_score=3.)]), "o.json"); v = json.load(open("o.json"))["vw"]["1"]
        assert v[a]=={"1":[5,2,6],"2":[8,2,6]} and v[b]=={"1":[9,2,6],"2":[0,0,0]}      # kept once stored; ruled out in between; unchanged player left out
    finally: os.chdir(here); shutil.rmtree(d)
    assert views.windows(["2026-12-27T21:25Z","2026-12-27T18:00Z","2026-12-27T21:05Z"])==["2026-12-27T18:00Z","2026-12-27T21:05Z"]
    assert views.short(dict(m=dict(p4=18.,p6=22.), q=dict(p4=q, p6=q)))[:2]==[18.,4.]

def test_fit_reproduces_market():
    u = (np.arange(200000)+.5)/200000
    d = L.fit("pass_tds", [(n,(a+b)/2,1/(b-a+.01)) for n,a,b in TD]).ppf(u)
    for n,a,b in TD: assert abs((d>=n).mean()-(a+b)/2)<.006, n
    y = L.fit("rec_yds", [(n,(a+b)/2,1/(b-a+.01)) for n,a,b in YD]).ppf(u)
    for n,a,b in YD: assert abs((y>=n-.5).mean()-(a+b)/2)<.006, n
    assert 85<y.mean()<97 and np.quantile(y,.999)<330, (y.mean(), np.quantile(y,.999))
    one = L.fit("rec_yds", [(48,.5,1)]).ppf(u); assert abs((one>=47.5).mean()-.5)<.01 and np.quantile(one,.99)<220

def test_crossed_ladder_is_repaired():
    s = L.monotone([(1,.5,1),(2,.55,1),(3,.2,1)]); assert all(a[1]>=b[1] for a,b in zip(s,s[1:]))

def test_correlation_widens_and_keeps_means():
    D = {"rec":L.fit("rec",[(3,.9,9),(5,.65,9),(7,.33,9),(9,.12,9)]),"rec_yds":L.fit("rec_yds",[(40,.85,9),(70,.52,9),(100,.24,9),(130,.09,9)]),"tds":L.fit("tds",[(1,.42,9),(2,.09,9)])}
    a,_ = L.simulate("WR",D,model); m2 = json.loads(json.dumps(model)); m2["within"]["WR"]["R"] = np.eye(4).tolist(); b,_ = L.simulate("WR",D,m2)
    assert abs(a["ppr"].mean()-b["ppr"].mean())<.15 and a["ppr"].std()>1.15*b["ppr"].std()

def test_no_stat_is_left_at_zero():
    """A back with rushing yards and touchdowns quoted, but no receiving lines."""
    rush = [(30,.82),(50,.61),(70,.37),(100,.15)]; Q = [dict(away="TB",home="ATL",player="Brian Robinson",stat=s,n=n,p=p,w=9,bid=p-.01,ask=p+.01,book="Kalshi") for s, L_ in (("rush_yds",rush),("tds",[(1,.48),(2,.14)])) for n, p in L_]
    class R:
        def find(self, *a): return dict(name="Brian Robinson",pos="RB",team="ATL",sid="8154",act=True)
    sc = {"ATL":dict(opp="TB",home=1,ko="x",final=0),"TB":dict(opp="ATL",home=0,ko="x",final=0)}; F = {("brianrobinson","RB"):dict(rec=1.2,rec_yds=9.,rush_yds=40.,ypc=7.5,tgt=1.5,car=9.,tds=.3)}
    p, = P.from_props(Q, R(), sc, model, "", F); assert {"rush_yds","rec","rec_yds","tds","fum"} == set(p["stats"]) == set(p["med"]) and set(p["est"]) == {"rec","rec_yds"}
    assert .8 < p["stats"]["rec"] < 1.8 and 5 < p["stats"]["rec_yds"]/p["stats"]["rec"] < 9 and p["m"]["ppr"]-p["m"]["std"] > .8 and 0 < p["stats"]["fum"] < .15
    fav, = P.from_props(Q, R(), sc, model, "", F, own={"8154":dict(rec=3.,rec_yds=21.,rush_yds=60.,tds=.4)}); assert 2.6 < fav["stats"]["rec"] < 3.4 and 17 < fav["stats"]["rec_yds"] < 25 and fav["stats"]["rush_yds"] == p["stats"]["rush_yds"] and set(fav["est"]) == set(p["est"])      # the lasso fills the gaps and leaves the lines alone
    more, = P.from_props(Q, R(), sc, model, "", {("brianrobinson","RB"):dict(rec=4.,rec_yds=30.,rush_yds=40.,ypc=7.5,tgt=5.,car=9.,tds=.3)}); assert more["stats"]["rec"] > 2.5*p["stats"]["rec"]
    q = [dict(away="TB",home="ATL",player="x",stat=s,n=n,p=p_,w=9,bid=p_,ask=p_,book="Kalshi") for s, n, p_ in (("pass_yds",200,.7),("pass_yds",250,.45),("pass_tds",1,.8),("pass_tds",2,.45),("rush_yds",20,.5),("tds",1,.2))]
    R.find = lambda self, *a: dict(name="x",pos="QB",team="ATL",sid="1",act=True); b, = P.from_props(q, R(), sc, model, ""); s = b["stats"]
    assert {"ints","fum"} < set(s) and abs(b["m"]["p4"]-(.04*s["pass_yds"]+4*s["pass_tds"]+.1*s["rush_yds"]+6*s["tds"]-s["ints"]-2*s["fum"])) < .05

def test_interception_market():
    D = {"pass_yds":L.fit("pass_yds",[(200,.7,9),(250,.45,9),(300,.2,9)]),"pass_tds":L.fit("pass_tds",[(1,.8,9),(2,.45,9)]),"rush_yds":L.fit("rush_yds",[(20,.5,9)]),"tds":L.fit("tds",[(1,.2,9)])}
    sh = {}; L.simulate("QB",D,model,shapes=sh); assert abs(sum(sh["pass_tds"]["c"])-100) < 1 and len(sh["pass_yds"]["q"]) == 101 and sh["pass_yds"]["q"] == sorted(sh["pass_yds"]["q"]) and 0 <= sh["pass_yds"]["z"] < 20      # the curves behind the charts
    x, y = L.simulate("QB",D,model); mv = y["move"]; full = lambda s: np.interp(np.arange(101), L.KNOTS, mv[s])[1:-1].mean(); assert abs(full("ints")-y["ints"][0]) < .06 and abs(full("fum")-y["fum"][0]) < .06
    a, m = L.simulate("QB",D,model); E = dict(D, ints=L.fit("ints",[(1,.66,9),(2,.32,9),(3,.11,9)])); b, k = L.simulate("QB",E,model)
    assert abs(k["ints"][0]-1.13) < .06 and k["ints"][1] == 1 and abs((a["p4"].mean()-b["p4"].mean())-(k["ints"][0]-m["ints"][0])) < .03

def test_rescoring_for_a_league():
    # a curve rescored from its parts must match simulating the league's own rules from scratch
    D = {"rec_yds":L.fit("rec_yds",[(40,.75,9),(60,.52,9),(80,.32,9),(100,.17,9)]),"rec":L.fit("rec",[(3,.85,9),(5,.5,9),(7,.2,9)]),"tds":L.fit("tds",[(1,.4,9),(2,.08,9)]),"rush_yds":L.fit("rush_yds",[(5,.2,9)])}
    import ladders; keep = {}; real = ladders.parts
    def spy(p, X): keep.update(X=X, p=p); return real(p, X)
    ladders.parts = spy
    try: x, y = L.simulate("WR",D,model)
    finally: ladders.parts = real
    X, mv, bn = keep["X"], y["move"], y["bonus"]; w = dict(rec_yds=.05, c100=3, fum=1); true = np.quantile(keep["p"]+.05*X["rec_yds"]+3*((X["rec_yds"]>=100)&(X["rec_yds"]<200))+X["fum"], L.LEVELS)
    mine = np.quantile(keep["p"], L.LEVELS)+sum(v*np.interp(np.arange(101), L.KNOTS, mv[s]) for s, v in w.items()); assert np.abs(mine-true)[3:-3].max() < 1 and np.abs(mine-true)[3:-3].mean() < .3 and abs(bn["c100"]-.17) < .03

def test_expected_points():
    import xfp, pandas as pd
    m = json.load(open("data/xfp_model.json")); mk = lambda **k: dict({c: np.nan for c in xfp.COLS}, game_id="2026_01_AAA_BBB", week=1, season_type="REG", play_type="pass", two_point_attempt=0, down=1, ydstogo=10, qb_scramble=0, qb_kneel=0, sack=0, pass_attempt=0, rush_attempt=0, complete_pass=0, interception=0, pass_touchdown=0, rush_touchdown=0, **k)
    thr = lambda y, a, who="w": dict(mk(yardline_100=y, air_yards=a, pass_location="left", receiver_player_id=who, passer_player_id="q"), pass_attempt=1); run = lambda y, **k: dict(mk(yardline_100=y, run_location="middle", rusher_player_id="r"), rush_attempt=1, play_type="run", **k)
    P = pd.DataFrame([thr(60,2), thr(60,12), thr(60,35), thr(5,8), thr(60,2,"r"), run(1), run(50), dict(thr(60,2), two_point_attempt=1), dict(run(50), qb_kneel=1, play_type="qb_kneel", rusher_player_id="q"), dict(thr(60,5), receiver_player_id=np.nan)]); pos = dict(w="WR", r="RB", q="QB"); T, R = xfp.score(P, pos, m)
    assert len(T) == 6 and len(R) == 3                    # the two-point try is left out, the throwaway counts for the passer only
    c, y, t = (T[k].tolist() for k in ("xrec","xyds","xtd")); assert c[0] > c[1] > c[2] > .15 and .65 < c[0] < .85 and y[2] > y[1] > y[0] > 3 and t[3] > .25 > t[2] > t[0] and c[5] == 0
    assert .4 < R.xtd.iloc[0] < .75 and R.xtd.iloc[1] < .02 and 3.5 < R.xyds.iloc[1] < 5.5 and R.xyds.iloc[0] < 1.01 and R.xyds.iloc[2] == -1
    b = pd.DataFrame([{**{v: 0 for v in xfp.BOX.values()}, "passing_2pt_conversions":0, "rushing_2pt_conversions":0, "receiving_2pt_conversions":0, "player_id":i, "position":pos[i], "player_display_name":i, "team":"AAA", "season":2026, "season_type":"REG", "week":1, "receiving_yards":120 if i == "w" else 0} for i in pos]+[dict(player_id="z", position="WR", player_display_name="z", team="BBB", season=2026, season_type="REG", week=1, receiving_yards=0)])
    rows, wk = xfp.table(P, b.fillna(0), pd.DataFrame(dict(gsis_id=["w","r"], sleeper_id=[11,12])), 2026, m, least=0); r = {x["n"]: x for x in rows}; assert wk == [1] and r["w"]["id"] == "11" and r["w"]["tgt"] == 4 and r["w"]["a"]["c100"] == 1 and r["q"]["att"] == 6 and abs(r["q"]["x"]["py"]-(r["w"]["x"]["ry"]+r["r"]["x"]["ry"])) < .02
    assert xfp.table(P.assign(game_id="2026_01_CCC_DDD"), b.fillna(0), pd.DataFrame(dict(gsis_id=[], sleeper_id=[])), 2026, m)[0] == []      # a game missing from the box scores is left out

def test_rest_of_season_sees_no_future():
    import ros, pandas as pd
    rng = np.random.default_rng(3); L = []
    for i, pos in enumerate(["QB","RB","WR","TE"]*3):
        for w in range(1, 13):
            d = dict(player_id=f"p{i}", pos=pos, team="AB"[i%2], week=w, season=2026, age=25., exp=3., dr=40., snap=.7, imp=23., tgt=8, car=6, att=30 if pos == "QB" else 0, ay=60)
            for k in ros.STATS: v = {"rec":5,"ry":60,"rt":.5,"uy":30,"ut":.3,"py":240,"pt":1.6,"int":.8,"fl":.1}[k]*(k in ros.OF[pos]); d[k], d["x"+k] = v*rng.uniform(.5, 1.5), v
            L.append(d)
    D = pd.DataFrame(L); prev = ros.last_year(D); m = json.load(open("data/ros_model.json")); a = ros.features(D, 6, prev); E = D.copy(); late = E.week > 6; E.loc[late, ros.STATS+["x"+k for k in ros.STATS]+["snap","imp","tgt","car"]] *= 9
    pd.testing.assert_frame_equal(a, ros.features(E, 6, prev)); p = ros.predict(a, m); assert set(p) == set(a.index) and all(set(v) == set(ros.OF[a.pos[i]]) and min(v.values()) >= 0 for i, v in p.items())
    pts = {i: sum(v[k]*ros.PPR[k] for k in v) for i, v in p.items()}; assert all(4 < x < 30 for x in pts.values())
    A = ros.features(D, 6, prev, everyone=True); q = ros.predict_all(A, m); assert set(a.index) <= set(q) and set(m["z"]) == {"QB","RB","WR","TE"} and all(min(v.values()) >= 0 for v in q.values())
    # one big debut isn't a habit, and a player who was good last season keeps the old rule
    d = A[(A.pos == "WR")].iloc[:1].copy(); d[[c for c in d if c[0] == "P" or c in ("hasP","Pfp_few","hasP_few")]] = 0.; box = dict(rec=6,ry=61,rt=1,uy=0,ut=0,py=0,pt=0,int=0,fl=0,xrec=4.5,xry=55,xrt=.4,xuy=0,xut=0,xfl=0,fp=18.1,xfp=12.4,tgt=7,car=0,g=1,tw=10,gone=0,miss=0,few=1,fp_few=18.1,xfp_few=12.4,snap=.31,L_snap=.31,ts=.2,cs=0,role=False)
    for k, v in box.items(): d[k] = v
    pts = lambda x: sum(ros.PPR[k]*v for k, v in next(iter(ros.predict_all(x, m).values())).items()); one = pts(d); assert 1 < one < 9 and pts(d.assign(Pfp=14.)) > 13
    assert all(set(w) <= set(ros.names(pos)) for pos, M in m["w"].items() for _, w in M.values())

def test_exchange_through_propline():
    import propline as Q
    ev = lambda *m, **k: [dict(dict(away_team="Tampa Bay Buccaneers", home_team="Atlanta Falcons", live=False, commence_time="2026-12-27T21:00:00Z", bookmakers=[dict(key="kalshi", markets=list(m))]), **k)]
    X = Q.exchange(ev(book("Al One Jr.","player_reception_yds",YD), book("Bo Two","player_pass_yds",[(125,.2,.93),(150,.49,.88),(300,.04,.06)]), book("Atlanta Falcons D/ST","player_anytime_td",[(1,.1,.12)])), NM); assert set(X) == {("ATL","alone"),("ATL","botwo")} and [(n, b, a) for n, b, a in X["ATL","alone"][2]["rec_yds"]] == YD
    q = Q.rows(X); assert {x["player"] for x in q} == {"Al One Jr."} and len(q) == len(YD) and abs(q[0]["p"]-.905) < 1e-9 and (q[0]["away"], q[0]["home"], q[0]["book"]) == ("TB","ATL","Kalshi")      # nothing tight near the middle: dropped
    two = dict(key="player_2plus_td", outcomes=[dict(name="Yes", description="Al One", point=None, price=900, price_decimal=10.)]); t = Q.rows(Q.exchange(ev(two), NM)); assert [(x["n"], round(x["p"], 4)) for x in t] == [(2,.0875)]      # an asking price only
    L = Q.exchange(ev(book("Al One","player_receptions",[(2,1,1),(3,0,.05),(4,.6,1)])), NM)["ATL","alone"][2]["rec"]; assert L == [(2,1.,1.),(3,0.,.05),(4,.6,1.)]
    assert Q.exchange(ev(book("Al One","player_receptions",[(3,.4,.42)], seen="2026-12-27T19:55:00Z")), NM) == {}                       # pulled five minutes ago
    assert Q.started(ev()[0], "2026-12-27T21:00Z") and not Q.started(ev()[0], "2026-12-27T20:59Z") and Q.started(dict(live=True), "")

def test_projected_from_the_model():
    """The averages survive the simulation, only likely starters are listed at quarterback, and a man who is out hands his work to the next one"""
    import projected as J, skill as K, pandas as pd
    from project import base
    rng = np.random.default_rng(5); G = pd.DataFrame([dict(season=2026, week=w, game_type="REG", home_team="KC", away_team="LV", spread_line=3., total_line=45., roof="outdoors", wind=5., gameday="2026-10-01", gametime="13:00", home_score=None) for w in range(1, 8)])
    P = pd.DataFrame([dict(season=2026, week=w, season_type="REG", position=p, player_id=i, player_display_name=i, team=t, opponent_team="LV" if t == "KC" else "KC", attempts=a, passing_yards=a*7, passing_tds=a/20, carries=c, rushing_yards=c*4.3, rushing_tds=c/30, targets=g, receptions=g*.7, receiving_yards=g*7.5, receiving_air_yards=g*8, receiving_tds=g/20)
        for w in range(1, 7) for t in ("KC","LV") for i, p, a, c, g in ((t+"q","QB",34,3,0),(t+"q2","QB",0,0,0),(t+"r1","RB",0,16,4),(t+"r2","RB",0,5,2),(t+"w1","WR",0,0,9),(t+"w2","WR",0,0,6),(t+"w3","WR",0,0,4),(t+"w4","WR",0,0,1),(t+"t","TE",0,0,5))])
    for c in ("passing_interceptions","passing_epa","sacks_suffered","special_teams_tds","rushing_fumbles_lost","receiving_fumbles_lost","sack_fumbles_lost","passing_2pt_conversions","rushing_2pt_conversions","receiving_2pt_conversions"): P[c] = 0.
    S_ = pd.DataFrame([dict(season=2026, week=r.week, game_type="REG", offense_snaps=40, position=r.position, pfr_player_id=r.player_id, player=r.player_id, team=r.team, opponent=r.opponent_team, offense_pct=min(.95, (r.attempts+r.carries*3+r.targets*8)/60)) for r in P.itertuples()]); people = pd.DataFrame(dict(pfr_id=P.player_id.unique(), gsis_id=P.player_id.unique(), draft_pick=50))
    M = json.load(open("data/skill_model.json")); B = K.boxes(P, S_, people); names = list(P.player_id.unique()); W = pd.DataFrame(dict(sleeper_id=range(len(names)), gsis_id=names, full_name=names)); order = {"q":1,"q2":2,"r1":1,"r2":2,"w1":1,"w2":2,"w3":3,"w4":4,"t":1}; spot = {"w1":"LWR","w2":"RWR","w3":"SWR","w4":"LWR"}
    D = dict(day="", at="2026-10-01T12:00Z", p={str(k): [n, {"q":"QB","r":"RB","w":"WR","t":"TE"}[n[2]], n[:2], "", "", spot.get(n[2:], n[2].upper()), order[n[2:]], ""] for k, n in enumerate(names)}); sc = {"KC":dict(opp="LV",home=1,ko="2026-10-20T17:00Z"),"LV":dict(opp="KC",home=0,ko="2026-10-20T17:00Z")}; model = json.load(open("data/model.json"))
    run = lambda st: {p["name"]: p for p in J.forecast(J.averages(M, B, D, st, G, W, None, people, 2026, 7, sc), D, W, sc, base, model, "now")}; a = run({}); one = str(names.index("KCr1")); b = run({one: ["Out", ""]}); q = run({str(names.index("KCq")): ["IR", ""]})
    O = J.own(J.averages(M, B, D, {}, G, W, None, people, 2026, 7, sc)); assert set(O[one]) == {"rush_yds","rec","rec_yds","tds"} and O[one]["rush_yds"] > 35 and set(O[str(names.index("KCt"))]) == {"rec","rec_yds","tds"}      # single stats for players with lines
    assert "KCq2" not in a and a["KCq"]["m"]["p4"] > 10 and all(p["src"] == "proj" and p["book"] == "Model" for p in a.values()); assert "KCr1" not in b and b["KCr2"]["m"]["half"] > a["KCr2"]["m"]["half"]+2 and abs(b["LVr2"]["m"]["half"]-a["LVr2"]["m"]["half"]) < 1; assert "KCq2" in q and "KCq" not in q
    assert a["KCw1"]["m"]["half"] > a["KCw2"]["m"]["half"] > a["KCw3"]["m"]["half"]; X = J.simulate("WR", J.dists("WR", dict(rec=4, rec_yd=50, rec_td=.3, fum_lost=.02), model), model, n=20000)[0]["half"]; assert abs(X.mean()-(2+5+1.8)) < .35
    C = K.strings(pd.DataFrame(dict(tm="KC", pos=["WR"]*5+["RB"]*2, spot=[1,2,8,1,2,1,1], dc=[1,2,3,4,5,1,2]))); assert list(C.sort_values(["pos","dc"], kind="stable").dc) == [1,2,1,1,1,2,2]      # three starters among receivers

def test_propline():
    import propline as Q, urllib.error
    N = {"Tampa Bay Buccaneers":"TB","Atlanta Falcons":"ATL"}; o = lambda nm, pr, pt, who="Brian Robinson Jr.", **k: dict(name=nm, description=who, price=pr, point=pt, **k)
    m = lambda key, outs, **k: dict(key=key, line_type="main", period=None, suspended_at=None, outcomes=outs, **k); bk = lambda key, *ms: dict(key=key, title=key, markets=list(ms))
    ev = dict(id="1", away_team="Tampa Bay Buccaneers", home_team="Atlanta Falcons", live=False, bookmakers=[
        bk("draftkings", m("player_receptions",[o("Over",-120,1.5),o("Under",-110,1.5)]), m("player_receptions",[o("Over",380,3.5)]), m("player_rush_yds",[o("Over",-115,59.5),o("Under",-115,59.5)])),
        bk("fanduel", m("player_receptions",[o("Over",-130,1.5),o("Under",100,1.5)]), dict(m("player_rush_yds",[o("Over",300,100)]), line_type="milestone"), m("player_reception_yds",[o("Over",-110,9.5)])),
        bk("betmgm", dict(m("player_receptions",[o("Over",-500,.5),o("Under",350,.5)]), period="1h"), m("player_pass_interceptions",[o("Over",-105,.5,"Daniel Jones"),o("Under",-125,.5,"Daniel Jones")])),
        bk("prizepicks", m("player_receptions",[o("Over",-119,4.5),o("Under",-119,4.5)]))])
    q = {(x["player"][:5],x["stat"],x["n"]): x for x in Q.quotes([ev], N)}
    a = q["Brian","rec",2]; assert a["books"] == 2 and .5 < a["p"] < .56 and (a["away"],a["home"]) == ("TB","ATL")
    assert abs(q["Brian","rush_yds",60]["p"]-.5) < 1e-9 and q["Danie","ints",1]["books"] == 1
    assert set(k[1:] for k in q) == {("rec",2),("rush_yds",60),("ints",1)}      # no first-half line, pick'em line or one-sided-only book
    assert Q.quotes([dict(ev, live=True)], N) == []
    f = lambda a, b: Q.quotes([dict(ev, bookmakers=[bk("underdog", m("player_fumbles_lost",[o("Over",a,.5),o("Under",b,.5)]), m("player_receptions",[o("Over",-112,1.5),o("Under",-112,1.5)]))])], N)
    assert [(x["stat"],x["n"]) for x in f(900,-1800)] == [("fum",1)] and f(-112,-112) == []
    e2 = dict(ev, bookmakers=[bk("draftkings", m("player_fumbles_lost",[o("Yes",800,None),o("No",-1600,None)]), m("player_anytime_td",[o("Yes",110,None),o("No",-140,None)]), m("player_2plus_td",[o("Yes",600,None)])), bk("fanduel", m("player_anytime_td",[o("Yes",110,None),o("No",-140,None)]), m("player_2plus_td",[o("Yes",450,None)]))])
    z = {(x["stat"],x["n"]): x for x in Q.quotes([e2], N)}; assert set(z) == {("fum",1),("tds",1),("tds",2)} and .03 < z["fum",1]["p"] < .1 and z["tds",1]["books"] == 2 and .4 < z["tds",1]["p"] < .47 and z["tds",2]["p"] < 1/7
    class R:
        def find(self, *a): return dict(name="Brian Robinson",pos="RB",team="ATL",sid="8154",act=True)
    K = [dict(away="TB",home="ATL",player="Brian Robinson",stat="rush_yds",n=n,p=p,w=30,bid=p-.01,ask=p+.01,book="Kalshi") for n, p in ((40,.73),(60,.52),(80,.3))]
    r, = P.from_props(K+[x for x in q.values() if x["stat"] != "ints"], R(), {"ATL":dict(opp="TB",home=1,ko="x",final=0)}, model, "")
    assert r["books"] == {"rec":2,"rush_yds":1} and all(len(x) == 3 and x[0] == "rush_yds" for x in r["props"]) and r["book"] == "Kalshi+Sportsbooks" and "rec" not in r["est"] and 1.4 < r["stats"]["rec"] < 2.1
    old, log = Q.urllib.request.urlopen, {}                # a refused key must never show up in what gets logged
    def no(*a, **k): raise urllib.error.HTTPError("https://api.prop-line.com/x?SECRET", 401, "SECRET", {}, None)
    Q.urllib.request.urlopen = no
    try: Q.fetch("SECRET", log); assert False
    except RuntimeError as e: assert "SECRET" not in str(e) and "401" in str(e)
    finally: Q.urllib.request.urlopen = old

def test_blend_moves_the_whole_curve():
    K = [(40,.8,50),(50,.65,50),(60,.5,50),(70,.35,50),(80,.2,50)]; b = L.blend(K, [(63,.55,1)]); p = dict((n, q) for n, q, _ in b)      # books: 55% over 62.5, Kalshi about 45%
    assert [n for n, _, _ in b] == [40,50,60,70,80] and all(p[n] > q for n, q, _ in K) and all(x > y for x, y in zip(list(p.values()), list(p.values())[1:]))
    own = np.interp(63,[60,70],[0,np.log(.35/.65)]); hit = np.interp(63,[60,70],[np.log(p[60]/(1-p[60])),np.log(p[70]/(1-p[70]))]); assert abs((hit-own)-L.BOOKS*(np.log(.55/.45)-own)) < 1e-6
    half = dict((n, q) for n, q, _ in L.blend(K, [(63,.55,.5)])); assert .5 < half[60] < p[60]      # fewer books, smaller move
    assert L.blend(K, []) == K and L.blend([], [(63,.55,1)]) == [(63,.55,L.FULL)] and len(L.blend(K, [(130,.02,1)])) == 6

def test_live():
    import live as V
    u = (np.arange(4000)+.5)/4000; y = V.Ladder("rec_yds",[(10,1,1),(20,.99,1),(30,.55,.57),(40,.2,.22),(50,.05,.07)]); x = y.ppf(u); assert y.ok and x.min() >= 20 and abs((x>=29.5).mean()-.56) < .01 and abs((x>=39.5).mean()-.21) < .01 and 28 < x.mean() < 34
    c = V.Ladder("rec",[(1,1,1),(2,1,1),(3,.6,.62),(4,.2,.22)]).ppf(u); assert c.min() == 2 and abs((c>=3).mean()-.61) < .01 and abs((c>=4).mean()-.21) < .01
    assert not V.Ladder("rec_yds",[(5,0,1),(10,0,1),(40,.01,.03)]).ok and V.Ladder("rec_yds",[(5,0,.06),(10,0,.05),(40,.01,.03)]).ok      # a gap is refused, but asking prices can close it
    late = [(30,.99,1),(40,.99,1),(50,.99,1)]+[(n,0,.01) for n in range(60,170,10)]; assert V.trim(late) == [(50,.99,1,.999),(60,0,.01,.001)] and V.trim([(5,0,1),(10,0,0),(20,.02,1),(30,0,.2),(40,0,.01)]) == [(30,0,.2,.01)]
    y = V.Ladder("rec_yds",late); x = y.ppf(u); assert y.ok and x.min() >= 50 and x.max() < 75 and x.std() < 3.5 and V.Ladder("tds",[(1,1,1),(2,0,.01),(3,0,.01)]).ppf(u).mean() < 1.01      # 50-odd yards with the game nearly over: no density out past 100
    w = V.Ladder("rec_yds",[(50,.87,1),(60,.84,.99),(70,.55,.81),(80,.36,.6),(90,.09,.58),(140,.01,.03)]); x = w.ppf(u); assert all((x>=n-.5).mean() > b-.01 for n, b in ((60,.84),(70,.55),(80,.36),(90,.09)))      # wide quotes: never below a bid
    assert not V.Ladder("pass_yds",[(150,1,1),(175,1,1)]).ok                               # all settled: nothing left to read
    raw = [dict(away_team="Carolina Panthers", home_team="Pittsburgh Steelers", live=True, bookmakers=[dict(key="kalshi", markets=[book("Al One","player_reception_yds",[(20,1,1),(30,.5,.52),(40,.2,.21),(60,.04,.05)]), book("Al One","player_receptions",[(2,.98,.99),(3,.55,.57),(4,.2,.22)]), book("Al One","player_anytime_td",[(1,.1,.12)])])])]
    p = dict(id="1",name="Al One",pos="WR",team="CAR",opp="PIT",home=0,ko="2026-12-27T18:00Z",final=0,stats=dict(rec=5.,rec_yds=60.,rush_yds=.5,tds=.4,fum=.02)); r = V.build(raw,[p,dict(p,id="2",name="Bo Two"),dict(p,id="3",ko="2026-12-27T21:00Z")],model,"2026-12-27T20:00Z")
    assert set(r) == {"1"} and r["1"]["by"] == ["rec","rec_yds","tds"] and 28 < r["1"]["s"]["rec_yds"] < 36 and 4.5 < r["1"]["m"]["half"] < 6 and len(r["1"]["q"]["ppr"]) == 101
    l = r["1"]["l"]; assert {k: (v[0], [x[0] for x in v[1]]) for k, v in l.items()} == {"rec_yds":(20,[30,40,60]),"rec":(0,[2,3,4]),"tds":(0,[1])}; c = dict(l["rec_yds"][1]); assert .5 <= c[30] <= .52 and .2 <= c[40] <= .21 and all(len(x) == 2 for _, L_ in l.values() for x in L_)      # chances only: the file is public
    # lines he has reached vanish from the feed: touchdowns already scored still count, and the curve has almost nothing below the points he has
    R = V.reached; assert R({"tds":[1,2],"rec":[3,4,5],"rec_yds":[40,50]}, {"rec":{5,6},"rec_yds":{50,60}}, {"tds","rec"}) == {"tds":2,"rec":4,"rec_yds":40}
    assert R({"tds":[1,2]}, {"rec":{5}}, {"rec"}) == {} and R({"tds":[1,2]}, {}, {"tds"}) == {} and R({"tds":[1,2]}, {"tds":{1,2}}, {"tds"}) == {} and R({"tds":[1,2]}, {"tds":{2}}, set()) == {"tds":1}      # feed down for a stat, player gone, nothing reached, one scored
    raw = [dict(away_team="Carolina Panthers", home_team="Pittsburgh Steelers", live=True, bookmakers=[dict(key="kalshi", markets=[book("Al One","player_reception_yds",[(50,.8,.84),(60,.6,.62),(70,.4,.42),(80,.2,.22)]), book("Al One","player_receptions",[(5,.9,.92),(6,.6,.62),(7,.3,.32)]), book("Cy Six","player_anytime_td",[(1,.1,.12)])])])]; see = lambda pid: {"tds":[1,2],"rec":[3,4,5],"rec_yds":[40,50]}
    x = V.build(raw,[p],model,"2026-12-27T19:40Z",seen=see)["1"]; assert x["s"]["tds"] > 2 and x["l"]["tds"] == [2,[]] and x["c"]["tds"]["c"][:2] == [0.,0.] and sum(x["c"]["tds"]["c"][:3]) < 99.9 and "tds" in x["by"] and x["l"]["rec"][0] == 4 and min(x["c"]["rec_yds"]["q"]) >= 390
    assert np.quantile(x["q"]["ppr"], .02) > 10*(12+4+3.9-2.1) and V.build(raw,[p],model,"2026-12-27T19:40Z")["1"]["s"]["tds"] < .6      # at least 2 touchdowns, 4 catches and 40 yards; without the kickoff lines there's no telling
    half = lambda a: [dict(raw[0], bookmakers=[dict(key="kalshi", markets=raw[0]["bookmakers"][0]["markets"]+[dict(key="player_2plus_td", last_update=None, outcomes=[dict(name="Yes", description="Al One", price_decimal=1/a)])])])]
    t = V.build(half(.3),[p],model,"2026-12-27T19:40Z",seen=see)["1"]; assert t["l"]["tds"][0] == 1 and .2 < t["l"]["tds"][1][0][1] < .31      # one scored, a second priced with an ask only
    sun = {"L":"2027-10-10T13:30Z",**{f"E{i}":"2027-10-10T17:00Z" for i in range(8)},**{f"M{i}":"2027-10-10T20:25Z" for i in range(4)},"N":"2027-10-11T00:20Z"}      # a London morning, then a full Sunday
    assert V.pace(1000-4*13-4,sun,set(),"2027-10-10T13:31Z") == 60 and V.pace(None,sun,set(),"2027-10-10T13:31Z") == 60 and V.pace(900,sun,set(),"2027-10-10T12:45Z",False) == 240
    left, t, gaps = 944, pd.Timestamp("2027-10-10T13:30Z"), []
    while t < pd.Timestamp("2027-10-11T00:00Z"): e = V.pace(left,sun,set(),t.strftime("%Y-%m-%dT%H:%MZ")); gaps.append(e); t += pd.Timedelta(seconds=e); left -= 1+(5/60)*(e/60)
    assert set(gaps) == {60} and left > 200                                                # the longest day there is, hourly updates included, and it never has to slow down
    left, t = 400, pd.Timestamp("2027-10-10T13:30Z")                                       # most of the allowance already gone: spread out, and never run dry
    while t < pd.Timestamp("2027-10-11T00:00Z"): e = V.pace(left,sun,set(),t.strftime("%Y-%m-%dT%H:%MZ")); assert 60 <= e <= 480; t += pd.Timedelta(seconds=e); left -= 1+(5/60)*(e/60)
    assert left > 20 and V.pace(30,sun,set(),"2027-10-10T17:00Z") == 480
    k = {"A":"2026-12-27T18:00Z","B":"2026-12-28T01:20Z"}; assert V.plan(k,set(),"2026-12-27T19:00Z","2026-12-27T18:30Z") == (True,False,"live") and V.plan(k,{"A"},"2026-12-27T21:30Z","2026-12-27T20:30Z") == (False,True,"hourly")
    assert V.plan(k,{"A"},"2026-12-28T00:30Z","2026-12-28T00:00Z") == (False,False,"live") and V.plan(k,{"A"},"2026-12-28T01:10Z","2026-12-28T00:45Z") == (False,True,"live") and V.plan(k,{"A","B"},"2026-12-29T12:00Z",None) == (False,True,"hourly")

def test_live_books():
    import live as V, propline as P
    u = (np.arange(4000)+.5)/4000; at = "2026-12-27T19:30:30+00:00"; T = lambda m: f"2026-12-27T{19+(30+m)//60:02d}:{(30+m)%60:02d}:10.5Z"
    def line(k, n, o, un, seen=-1, moved=-2, who="Al One"): return dict(key=k, description=who, last_update=T(seen), outcomes=[dict(name=s, point=n, price=x, last_seen_at=T(seen), last_change_at=T(moved)) for s, x in (("Over",o),("Under",un))])
    kal = dict(key="kalshi", markets=[book("Al One","player_reception_yds",[(40,.7,.84),(50,.44,.56),(60,.22,.34)])])
    p = dict(id="1",name="Al One",pos="WR",team="CAR",opp="PIT",home=0,ko="2026-12-27T18:00Z",final=0,stats=dict(rec=5.,rec_yds=60.,rush_yds=.5,tds=.4,fum=.02))
    go = lambda *b, **k: V.build([dict(away_team="Carolina Panthers", home_team="Pittsburgh Steelers", commence_time="2026-12-27T18:00:00Z", live=True, bookmakers=[*([kal] if k.get("kal", 1) else []), *b])],[p],model,"2026-12-27T19:30Z",clock=at).get("1")
    bk = lambda k, *m, **x: dict(key=k, markets=list(m), **x); Y = "player_reception_yds"; a = go(); c = lambda r, s, n: dict(r["l"][s][1])[n]
    assert a["bk"] == [] and abs(c(a,"rec_yds",50)-.5) < .01
    up = go(bk("draftkings",line(Y,49.5,-145,115)), bk("fanduel",line(Y,49.5,-145,115)), bk("betmgm",line(Y,49.5,-145,115))); assert up["bk"] == ["rec_yds"] and .52 < c(up,"rec_yds",50) < .54 and up["s"]["rec_yds"] > a["s"]["rec_yds"]+.5      # 56% at the books, 50% at Kalshi: about halfway
    for stale in (line(Y,49.5,-145,115,moved=-95), line(Y,49.5,-145,115,moved=-40), line(Y,49.5,-145,115,seen=-6), line(Y,70.5,-115,-115)): r = go(bk("draftkings",stale), bk("fanduel",stale)); assert r["bk"] == [] and r["q"] == a["q"]      # left over from before kickoff; frozen; off the board; far from Kalshi, so behind by a play
    assert go(bk("draftkings",line(Y,49.5,-145,115),pregame_only=True))["bk"] == [] and go(bk("tonybet",line(Y,49.5,-145,115)))["bk"] == []                                # a small book on its own
    r = go(bk("draftkings",line("player_receptions",5.5,-110,-110)), bk("fanduel",line("player_receptions",5.5,-110,-110))); assert r["bk"] == ["rec"] and "rec" in r["by"] and abs(c(r,"rec",6)-.5) < .02 and r["c"]["rec"]["c"][0] < 2      # Kalshi has no line for his catches
    r = go(bk("draftkings",line(Y,49.5,-110,-110)), bk("fanduel",line(Y,49.5,-110,-110)), kal=0); assert r["bk"] == ["rec_yds"] and abs(c(r,"rec_yds",50)-.5) < .02      # nor for anything of his
    rung = lambda d, seen=-1, moved=-2: dict(key=Y, description="Al One Receiving Yards", line_type="milestone", last_update=T(seen), outcomes=[dict(name=f"{n}+ Receiving Yards", description="Al One", point=None, price=x, last_seen_at=T(seen), last_change_at=T(moved)) for n, x in d.items()])      # one side only
    i = lambda q, g: P.american(q**(1/g)); D = {30:-700,50:i(.56,1.09),60:i(.34,1.09)}; r = go(bk("draftkings",rung(D))); assert r["bk"] == ["rec_yds"] and a["s"]["rec_yds"] < r["s"]["rec_yds"] < up["s"]["rec_yds"]+.1
    for no in (bk("betmgm",rung(D)), bk("draftkings",rung(D,moved=-95)), bk("draftkings",rung(D,seen=-6)), bk("draftkings",rung({30:-700}))): assert go(no)["bk"] == []
    tag = rung(D); [o.update(description="Al One (CAR)") for o in tag["outcomes"]]; z = P.quotes([dict(away_team="A", home_team="B", commence_time="2026-12-27T18:00:00Z", live=True, bookmakers=[bk("draftkings",tag), bk("fanduel",line(Y,49.5,-110,-110))])], {"A":"CAR","B":"PIT"}, now=at, live=True); assert go(bk("draftkings",tag))["bk"] == ["rec_yds"] and len({q["player"] for q in z}) == 1 and [q["books"] for q in z if q["n"] == 50] == [2]      # DraftKings adds the team to his name in play
    assert go(bk("draftkings",line(Y,49.5,-145,115,moved=-4)), bk("fanduel",line(Y,49.5,-145,115,moved=-4)))["bk"] == ["rec_yds"] and go(bk("draftkings",line(Y,49.5,-145,115,moved=-7)), bk("fanduel",line(Y,49.5,-145,115,moved=-7)))["bk"] == []      # moved in the last five minutes
    g = [dict(away_team="A", home_team="B", commence_time="2026-12-27T18:00:00Z", live=True, bookmakers=[bk("draftkings",rung(D))])]; x = {q["n"]: q["p"] for q in P.quotes(g, {"A":"CAR","B":"PIT"}, {}, now=at, live=True)}; assert set(x) == {50,60} and abs(x[50]-.56) < .005 and abs(x[60]-.34) < .005
    R = V.Rest("rec_yds",[(50,.5,1)],60.,.1,0); x = R.ppf(u); assert abs((x >= 49.5).mean()-.5) < .01 and x.min() > 30 and V.Rest("rec_yds",[(100,.3,1)],60.,.1,90).ppf(u).min() >= 90      # late on, little is left to add
    x = V.Rest("tds",[(2,.2,1)],.5,.5,1).ppf(u); assert x.min() == 1 and abs((x >= 2).mean()-.2) < .01
    assert not P.quotes([dict(away_team="Carolina Panthers", home_team="Pittsburgh Steelers", commence_time="2026-12-27T18:00:00Z", live=True, bookmakers=[bk("draftkings",line(Y,49.5,-145,115))])], {"Carolina Panthers":"CAR","Pittsburgh Steelers":"PIT"}, now=at)      # the pre-game forecast still never reads a game in progress

def test_low_and_bunched_lines():
    u = (np.arange(4000)+.5)/4000
    assert L.fit("rec_yds",[(10,.5,9),(11,.499,9)]).ppf(u).mean() < 17                   # two books a yard apart; players at this level really average 15
    y = L.fit("rush_yds",[(58,.56,20),(63,.51,40),(66,.5,48),(69,.42,20)]).ppf(u); assert y.mean() < 1.25*np.median(y)      # ten books around one number
    K = lambda st, n, p: dict(away="TB",home="ATL",player="x",stat=st,n=n,p=p,w=30,bid=p,ask=p,book="Kalshi")
    class R:
        def find(self, *a): return dict(name="x",pos="RB",team="ATL",sid="1",act=True)
    Q = [K("rush_yds",30,.6),K("rush_yds",50,.3),K("rec",1,.45),K("rec_yds",1,.44)]; sc = {"ATL":dict(opp="TB",home=1,ko="x",final=0)}
    p, = P.from_props(Q, R(), sc, model, ""); s = p["stats"]
    assert abs(s["rec_yds"]/s["rec"]-7.5) < .5 and "rec_yds" in p["est"] and p["med"]["rec_yds"] == 0
    Q.append(dict(K("fum",1,.05),books=2,book="Sportsbooks")); p, = P.from_props(Q, R(), sc, model, "", None); assert abs(p["stats"]["fum"]-.05) < .01 and p["books"]["fum"] == 2

def test_career_fumbles():
    import usage, pandas as pd
    u = model["usage"]; lg = lambda p: u["fum"]["league"][p][0]*u["fum"]["league"][p][1]
    assert abs(usage.fumble_rate("RB",0,0,u)-lg("RB")) < 1e-9 and usage.fumble_rate("RB",100,0,u) > .88*lg("RB") and usage.fumble_rate("RB",2000,40,u) > 1.5*lg("RB") > usage.fumble_rate("RB",2000,4,u)
    row = dict(player_id="new",player_display_name="New Back",position="RB",season=2026,season_type="REG",attempts=0,carries=20,receptions=5,receiving_yards=30,rushing_yards=80,rushing_fumbles=1,receiving_fumbles=0,sack_fumbles=0)
    f = usage.form(pd.DataFrame([dict(row,week=w) for w in range(1,9)]), 2026, 5, model)["newback","RB"]; assert f["fum_n"] == 100 and abs(f["fum"]-usage.fumble_rate("RB",100,4,u)) < 1e-9      # weeks 5+ are not seen

def test_book_weights():
    import propline as Q
    o = lambda nm, pr: dict(name=nm, description="Z", price=pr, point=4.5); bk = lambda k, a, b: dict(key=k, markets=[dict(key="player_receptions", line_type="main", outcomes=[o("Over",a), o("Under",b)])])
    f = lambda *B: Q.quotes([dict(away_team="A", home_team="B", bookmakers=list(B))], {"A":"TB","B":"ATL"})[0]
    x = f(bk("draftkings",-110,-110), bk("bovada",-140,110)); assert .5 < x["p"] < .505 and x["books"] == 2                     # 36% against 2%
    y = f(bk("betrivers",-140,110), bk("ballybet",-140,110), bk("betparx",-140,110)); assert y["books"] == 1 and y["w"] < 1.5      # one set of odds under three names
    assert abs(f(bk("draftkings",-110,-110), bk("fanduel",-110,-110), bk("betmgm",-110,-110), bk("bovada",250,-320))["p"]-.5) < 1e-6      # a stale outlier is dropped
    assert f(bk("draftkings",-110,-110), bk("fanduel",-110,-110), bk("betmgm",-110,-110))["w"] == 1

def test_season_window_and_commits():
    import run, state, pandas as pd
    T = lambda s: pd.Timestamp(s, tz="UTC"); g = pd.DataFrame(dict(season=[2026,2026,2026,2027], week=[1,17,18,1])); ko = pd.Series([T("2026-09-10 00:20"),T("2027-01-04 01:20"),T("2027-01-10 21:25"),T("2027-09-09 00:20")]); f = lambda s: run.in_season(g, ko, T(s))
    assert f("2026-08-20") is None and f("2026-09-04") == (2026,1) and f("2027-01-05 05:01") == (2026,18) and f("2027-01-12") == (2026,18) and f("2027-01-14") is None and f("2027-06-01") is None and f("2027-09-03") == (2027,1)
    here, tmp = os.getcwd(), tempfile.mkdtemp(); sc = {"ATL":dict(ko="2026-12-27T18:00Z"),"KC":dict(ko="2026-12-27T21:25Z")}
    try:
        os.chdir(tmp); w = lambda p, d: (os.makedirs(os.path.dirname(p), exist_ok=True), json.dump(d, open(p,"w"))); r = lambda p: json.load(open(p))
        PJ, PB, ST = "data/projections/2026-16.json", "data/views/2026-16.json", "site/data/status.json"; pl = lambda v, *ids: dict(v=v, players=[dict(id=i, ko="2026-12-25T18:00Z") for i in ids])
        w(ST,{"at":"2026-12-27T08:00Z"}); w(PJ,pl("committed","a","b")); w(PB,{"v":"pub committed"}); assert state.load(2026,16,sc,"2026-12-27T09:41Z") is False
        w(PJ,pl("17:41","a","b")); w(PB,{"v":"pub 17:41"}); w(ST,{"at":"2026-12-27T17:41Z"}); state.save(2026,16,"2026-12-27T17:41Z")
        fresh = lambda: (w(PJ,pl("committed","a","b")), w(PB,{"v":"pub committed"}), w(ST,{"at":"2026-12-27T08:00Z"}))
        fresh(); assert state.load(2026,16,sc,"2026-12-27T18:41Z") is True and r(PJ)["v"] == "17:41" and r(PB)["v"] == "pub 17:41"      # the 1 PM games lock with the 12:41 odds, and same-named files stay apart
        w(PJ,pl("bad","a")); w(ST,{"at":"2026-12-27T17:41Z"}); state.save(2026,16,"2026-12-27T17:41Z"); fresh(); state.load(2026,16,sc,"2026-12-27T18:41Z"); assert r(PJ)["v"] == "committed"      # state that lost a locked player is refused
        w(ST,{"at":"2026-12-27T18:41Z"}); w(PJ,pl("newer commit","a","b")); assert state.load(2026,16,sc,"2026-12-27T19:41Z") is False and r(PJ)["v"] == "newer commit"
        assert state.load(2026,16,sc,"2026-12-28T15:41Z") is True
    finally: os.chdir(here); shutil.rmtree(tmp)

def test_quarterbacks_faced():
    import kdst, pandas as pd
    B = pd.DataFrame([dict(season=2026, week=w, season_type="REG", player_id="g1", attempts=30, sacks_suffered=5, passing_interceptions=1) for w in (1, 2)]); S_, before = kdst.passers(B)
    assert before[2026, 1, "g1"] == kdst.passer() and before[2026, 2, "g1"]["qsk"] > kdst.passer()["qsk"] and abs(S_["g1"][0]-(35*kdst.FADE+35)) < 1e-9 and kdst.passers(B[B.week == 2], kdst.passers(B[B.week == 1])[0])[0] == S_      # only earlier games count, and the sums can be carried over
    W = pd.DataFrame(dict(sleeper_id=[1., 2., None], gsis_id=["g1", "g2", "g3"])); P = [dict(id="1", pos="QB", team="KC", m=dict(p4=18.)), dict(id="2", pos="QB", team="KC", m=dict(p4=4.))]
    assert kdst.faced(S_, P, W)["KC"] == kdst.passer(S_["g1"]) and kdst.faced(S_, P, W, {"1"})["KC"] == kdst.passer()                                 # ruled out: the backup, who has no record
    M = kdst.load(); x = dict(imp=22, oimp=22, home=0, dome=0, wind=5, **{a+c: M.m["DST"]["avg"][c] for a in ("d_","o_") for c in kdst.FORM["DST"]}); sacks = lambda q: M.predict("DST", {**x, **q})[0]
    assert sacks(dict(qsk=.11)) > sacks(dict(qsk=.04))+.3

def test_health():
    """Sleeper once a day, PropLine in between, and who moves up"""
    import health as H, pandas as pd
    T = "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS".split(); raw, calls = {}, []
    for t in T:
        for p, sp in [("QB","QB")]*3+[("RB","RB")]*4+[("WR",x) for x in ("LWR","RWR","SWR","LWR","RWR","SWR")]+[("TE","TE")]*3+[("K","K")]+[("WR",None)]*3:
            i = str(len(raw)); n = sum(v["team"] == t and v["position"] == p for v in raw.values())+1; raw[i] = dict(full_name=f"{t} {p}{n}", position=p, team=t, depth_chart_position=sp, depth_chart_order=n, injury_status="IR" if sp is None else None, injury_body_part="Knee" if sp is None else None)
    I = {v["full_name"]: i for i, v in raw.items()}; f = tempfile.mkdtemp()+"/s/d.json"; get = lambda: calls.append(1) or raw
    D = H.daily("2026-12-31T14:00Z", f, get); assert len(D["p"]) == len(raw) and D["day"] == "2026-12-31"
    for now in ("2026-12-31T23:59Z", "2027-01-01T04:00Z", "2027-01-01T12:59Z"): assert H.daily(now, f, get)["day"] == "2026-12-31" and len(calls) == 1      # until 8 in the morning Eastern
    assert H.daily("2027-01-01T13:01Z", f, get)["day"] == "2027-01-01" and len(calls) == 2; bad = H.daily("2027-01-02T14:00Z", f, lambda: calls.append(1) or {}); assert bad["p"] == D["p"] and bad["at"] == "2027-01-01T13:01Z"; H.daily("2027-01-02T15:00Z", f, get); assert len(calls) == 3      # a bad file isn't asked for twice
    W = pd.DataFrame(dict(espn_id=[900., 901.], sleeper_id=[float(I["CIN RB1"]), float(I["GB WR2"])])); find = H.ids(D["p"], W); x = lambda n, s, at, **k: dict(player_name=n, team_abbr=n[:3].strip(), status=s, status_since=at, **k); h = lambda n, a, b, at: dict(player_name=n, team_abbr=n[:3].strip(), old_status=a, new_status=b, changed_at=at)
    st, why = H.status(D, [dict(player_name="C. Back", team_abbr="CIN", espn_athlete_id="900", status="Out", status_since="2026-12-31T20:00:00Z", injury_type="Ankle"), x("KC WR1","Injured Reserve","2026-12-31T21:00:00.123456Z"), x("DAL WR2","Mystery","2026-12-31T21:00:00Z")], [], [], find)
    assert st[I["CIN RB1"]] == ["Out","Ankle"] and st[I["KC WR1"]][0] == "IR" and I["DAL WR2"] not in st; d = H.depth(D, st)
    assert I["CIN RB1"] not in d and d[I["CIN RB2"]] == ["RB",1,2,[I["CIN RB1"]]] and d[I["CIN RB3"]][:3] == ["RB",2,3] and d[I["DAL RB2"]] == ["RB",2]
    assert [d[I[f"KC WR{n}"]][1] for n in range(2, 7)] == [1,2,3,4,5] and I["KC WR7"] not in d and not any(v[0] == "K" for v in d.values())      # receivers move up in the overall order; anyone off the chart has no number
    D["p"][I["GB RB1"]][3] = "Out"; D["p"][I["GB WR1"]][3] = "Questionable"; D["p"][I["GB TE1"]][3] = "IR"                                     # in the daily file
    st, why = H.status(D, [], [h("GB RB1","Out","","2026-12-31T22:00:00Z"), h("GB TE1","Injured Reserve",None,"2026-12-31T22:00:00Z"), h("GB WR1","Questionable",None,"2026-12-31T09:00:00Z")], [], find); assert I["GB RB1"] not in st and st[I["GB TE1"]][0] == "IR" and st[I["GB WR1"]][0] == "Questionable"      # cleared since; reserve lists wait for the next file; older than the file: ignored
    D["p"][I["GB WR2"]][3] = "Questionable"; L = lambda s, at="2027-01-03T16:31:00Z": [dict(teams=[dict(status=s, team_abbr="GB", players=[dict(player_name="GB WR1", role="inactive", since=at), dict(player_name="GB RB1", role="bench", since=at), dict(player_name="Someone", player_id="espn:901", role="starter", since=at)])])]; run = lambda x: H.status(D, [], [], x, find, {"GB":"2027-01-03T18:00Z"})[0]
    st = run(L("confirmed")); assert st[I["GB WR1"]][0] == "Out" and st[I["GB RB1"]][0] == "Out" and I["GB WR2"] not in st; assert run(L("expected"))[I["GB WR1"]][0] == "Questionable" and run(L("confirmed", "2027-01-03T12:39:00Z"))[I["GB WR1"]][0] == "Questionable"      # marked hours before kickoff: often wrong
    assert H.ids(D["p"], W)(dict(player_id="espn:900", player_name="Nobody")) == I["CIN RB1"]

def test_freeze_and_scratch():
    d = tempfile.mkdtemp(); f = d+"/w.json"; s = {"CIN":dict(opp="IND",home=0,ko="2026-12-26T21:30Z",final=0),"IND":dict(opp="CIN",home=1,ko="2026-12-26T21:30Z",final=0),"SF":dict(opp="KC",home=0,ko="2026-12-27T21:25Z",final=0),"KC":dict(opp="SF",home=1,ko="2026-12-27T21:25Z",final=0)}
    row = lambda i,t,m,src="props",at="2026-12-26T12:00Z": dict(id=i,name=i,pos="WR",team=t,ko=s[t]["ko"],src=src,asof=at,q={},m={"half":m})
    P.merge(f,2026,16,[row("a","CIN",10),row("b","SF",11),row("c","KC",9)],s,"2026-12-26T12:00Z",live=True)
    P.merge(f,2026,16,[row("a","CIN",99,at="2026-12-26T22:00Z"),row("b","SF",12,at="2026-12-26T22:00Z")],s,"2026-12-26T22:00Z",live=True)
    r = {p["id"]:p["m"]["half"] for p in json.load(open(f))["players"]}; assert r=={"a":10,"b":12}
    P.merge(f,2026,16,[row("b","SF",4,"proj","2026-12-26T23:00Z")],s,"2026-12-26T23:00Z",live=True); assert [p["m"]["half"] for p in json.load(open(f))["players"] if p["id"]=="b"]==[12]      # odds feed down: keep the line
    P.merge(f,2026,16,[row("b","SF",4,"proj","2026-12-26T23:00Z")],s,"2026-12-26T23:00Z",live=True,covered={"SF"}); assert [p["m"]["half"] for p in json.load(open(f))["players"] if p["id"]=="b"]==[4]; shutil.rmtree(d)

def test_no_line_outside_its_market():
    rng = np.random.default_rng(3); n = 5000
    def ok(x, q, yards):
        l = L.uncross(q); y = L.inside(x, l, yards, rng.random(n)); share = [(y >= (a[0]-.5 if yards else a[0])).mean() for a in l]
        for i, c in enumerate(share): assert max(z[1] for z in l[i:])-1e-9 <= c <= min(z[2] for z in l[:i+1])+1e-9
        assert len(y) == n and (yards or (y == y.round()).all()); return y
    for _ in range(150):                                  # random curves against random markets, nothing to do with each other: wide, tight, one-sided, settled, crossed
        yards = rng.random() < .5; x = rng.gamma(2, 30, n) if yards else rng.poisson(rng.uniform(.2, 5), n).astype(float); t = np.sort(rng.choice(np.arange(10, 200, 5) if yards else np.arange(1, 10), rng.integers(1, 8), replace=False))
        p = np.sort(rng.random(len(t)))[::-1]; b = np.round(np.clip(p-rng.random(len(t))*.2, 0, 1), 2); a = np.round(np.clip(p+rng.random(len(t))*.2, 0, 1), 2); ok(x, [(int(i), float(j), float(k)) for i, j, k in zip(t, b, a)], yards)
    x = rng.gamma(2, 30, n); q = [(int(k), float((x>=k-.5).mean()//.01/100), float((x>=k-.5).mean()//.01/100+.01)) for k in (20,40,80,120)]; assert (ok(x, q, True) == x).all()      # already inside: untouched
    y = ok(x, [(40,.9,.92)], True); assert (np.argsort(y, kind="stable") == np.argsort(x, kind="stable")).all()                    # order kept
    assert ok(np.zeros(n), [(1,1,1),(2,.3,.31)], False).mean() > 1.29 and L.uncross([(50,.3,.35),(60,.4,.42),(70,.38,.41),(80,0,1)]) == [(60,.4,.42),(70,.38,.41)]      # settled lines, and the odd one out goes
    D = {"rec":L.fit("rec",[(3,.6,1),(5,.3,1)]),"rec_yds":L.fit("rec_yds",[(40,.55,1),(60,.3,1)]),"tds":L.fit("tds",[(1,.3,1)])}; Q = {"rec":[(3,.62,.63),(5,.33,.34)],"rec_yds":[(40,.5,.52),(60,.33,.34),(90,.02,.2)],"tds":[(1,.25,.26)],"rush_yds":[(10,.02,.05)]}
    c = L.simulate("WR", D, model, market=Q)[1]["chance"]; assert all(b-1e-9 <= c[s][k] <= a+1e-9 for s, l in Q.items() for k, b, a in l)

def test_thin_ladders():
    u = (np.arange(4000)+.5)/4000; F = lambda st, *a: L.fit(st, [(n,p,20) for n, p in a]).ppf(u)
    y = F("pass_yds",(236,.604),(242,.569),(250,.508),(257,.478),(264,.441),(269,.409)); assert 232 < y.mean() < 255 and (y<100).mean() < .07 and abs((y>=241.5).mean()-.569) < .01 and abs((y>=268.5).mean()-.409) < .01      # one book quoting only the middle: lines kept, no pile of disasters
    full, mid = F("rush_yds",(20,.88),(30,.76),(40,.62),(50,.48),(60,.36),(80,.18),(100,.08)), F("rush_yds",(40,.62),(50,.48),(60,.36)); assert abs(full.mean()/mid.mean()-1) < .06
    assert (F("rec_yds",(10,.45)) < .5).mean() > .15 and (F("rec_yds",(70,.5)) < .5).mean() < .05 and abs(F("rec",(5,.5)).mean()-F("rec",(1,.99),(3,.84),(5,.5),(7,.19),(9,.05)).mean()) < .25
    for st in L.YARDS:                                    # any ladder at all: a proper curve that goes through its lines
        for a in ([(1,.02)],[(1,.5)],[(3,.97)],[(400,.5)],[(5,.001),(6,.0009)],[(50,.99),(60,.98)],[(20,.5),(300,.13)],[(20,.5),(300,.12)]): y = F(st,*a); assert np.isfinite(y).all() and (np.diff(y)>=-1e-9).all() and y.max() < 5000

def test_breakdown():
    import propline as Q, breakdown as B
    o = lambda nm, pr, pt: dict(name=nm, description="Al One", price=pr, point=pt); mk = lambda *outs, **k: dict(dict(key="player_receptions", line_type="main", outcomes=list(outs)), **k); two = lambda k, a, b, pt=4.5: dict(key=k, markets=[mk(o("Over",a,pt), o("Under",b,pt))])
    D = {}; q = Q.quotes([dict(away_team="A", home_team="B", bookmakers=[two("draftkings",-130,110), two("fanduel",-125,105), two("betmgm",-120,100), two("bovada",300,-390), two("betrivers",-128,104), two("ballybet",-128,104), dict(key="heritage", markets=[mk(o("Over",-128,4.5))]), two("jazzsports",-126,106),
        dict(key="pinnacle", markets=[mk(o("Over",-140,4.5))]), dict(key="fanatics", markets=[mk(o("Over",-110,4.5), o("Under",-110,4.5), suspended_at="x")])])], {"A":"TB","B":"ATL"}, D)
    d = D["ATL","alone"]["rec"]; assert {b: e["why"] for b, e in d.items() if e["why"]} == {"bovada":"Far from the other books, so probably stale","pinnacle":"Only one side is quoted","fanatics":"Suspended or pulled"} and d["betrivers"]["also"] == ["ballybet"]
    assert (d["draftkings"]["n"], d["draftkings"]["o"], d["draftkings"]["u"]) == (5,-130,110) and .53 < d["draftkings"]["p"] < .56 and q[0]["books"] == 5 and d["jazzsports"]["also"] == ["heritage"] and d["jazzsports"]["why"] == "" and [Q.american(Q.implied(x)) for x in (-130,110,300,-390,100)] == [-130,110,300,-390,100]
    class R:
        def find(self, *a): return dict(name="Al One",pos="WR",team="ATL",sid="7",act=True)
    s = {"ATL":dict(opp="TB",home=1,ko="2026-12-27T18:00Z",imp=24.,oimp=20.),"TB":dict(opp="ATL",home=0,ko="2026-12-27T18:00Z",imp=20.,oimp=24.)}; K = [dict(away="TB",home="ATL",player="Al One",stat="rec",n=n,p=p,w=30,bid=p-.01,ask=p+.01,book="Kalshi") for n, p in ((3,.75),(5,.45),(7,.2))]
    T = {}; r = P.from_props(K+q, R(), s, model, "2026-12-27T17:00Z", None, {("ATL","alone"):{"rec":[(3,.74,.76),(5,.44,.46),(7,.19,.21)],"rec_yds":[(50,.1,.8)]}}, D, T)[0]; t = T["7"]["rec"]
    assert t["k"]["n"] == 5 and t["k"]["used"] == 3 and [b["b"] for b in t["b"]][:3] == ["draftkings","fanduel","betmgm"] and abs(sum(b["w"] for b in t["b"])-100) < .5 and t["step"][0] < t["step"][3] <= t["step"][2] < t["step"][1] and t["step"][3] == r["stats"]["rec"]
    assert [x[0] for x in t["by"]] == [3,5,7] and 44 <= t["by"][1][4] <= 46.01 and T["7"]["rec_yds"]["est"] == 1 and T["7"]["rec_yds"]["k"]["why"]
    d_, here = tempfile.mkdtemp(), os.getcwd(); os.chdir(d_)
    try:
        assert B.update(2026,16,T,[r],"2026-12-27T17:00Z") == 1 and json.load(open("site/data/src/7.json"))["at"] == "2026-12-27T17:00Z"
        B.update(2026,16,{"7":{}},[r],"2026-12-27T19:00Z"); assert json.load(open("site/data/src/7.json"))["s"]["rec"]["k"]["n"] == 5 and B.update(2026,17,{},[r],"2026-12-29T19:00Z") == 0      # frozen at kickoff, gone next week
    finally: os.chdir(here); shutil.rmtree(d_)

def test_new_week():
    import run, pandas as pd
    g = pd.DataFrame([dict(season=2026,week=16),dict(season=2026,week=16),dict(season=2026,week=17)]); ko = pd.to_datetime(pd.Series(["2026-12-27T18:00Z","2026-12-29T01:15Z","2027-01-01T01:15Z"])); at = lambda t: run.in_season(g, ko, pd.Timestamp(t))[1]
    assert [at(t) for t in ("2026-12-28T12:00Z","2026-12-29T04:59Z","2026-12-29T05:00Z","2027-01-01T04:00Z")] == [16,16,17,17]      # midnight Eastern
    e_ = lambda *t: run.week_end([pd.Timestamp(x) for x in t]).strftime("%m-%dT%H:%M"); assert (e_("2026-09-11T00:20Z","2026-09-15T00:15Z"), e_("2026-09-25T00:15Z","2026-09-29T02:15Z"), e_("2027-01-09T21:30Z","2027-01-11T01:20Z")) == ("09-15T04:00","09-29T05:45","01-12T05:00")      # summer time, a late second Monday game, a last week without one
    import live; k = {"A":"2026-12-29T01:15Z"}; end = "2026-12-29T05:00Z"; assert live.plan(k,{"A"},"2026-12-29T04:40Z","2026-12-29T04:30Z",end)[1:] == (False,"live") and live.plan({"B":"2027-01-01T01:15Z"},set(),"2026-12-29T05:02Z","2026-12-29T04:50Z","2027-01-05T05:00Z",True) == (False,True,"hourly")

def test_matchups():
    import ros, pandas as pd
    T, pr = list("ABCDEF"), [[(0,5),(1,4),(2,3)],[(5,3),(4,2),(0,1)],[(1,5),(2,0),(3,4)],[(5,4),(0,3),(1,2)],[(2,5),(3,1),(4,0)]]; imp = lambda o: 28. if o == "A" else 22.; g = pd.DataFrame([dict(game_type="REG",season=2026,week=w,home_team=T[a],away_team=T[b],total_line=imp(T[a])+imp(T[b]),spread_line=imp(T[b])-imp(T[a])) for w in range(1,9) for x in pr[(w-1)%5] for a, b in [x if w<6 else x[::-1]]])
    D, h = ros.ratings(g,2026,5); assert max(D, key=D.get) == "A" and sum(v*0 == 0 for v in D.values()) == 6      # A's opponents are always expected to score more
    F = pd.DataFrame([dict(week=w,opp=o,pos="RB",m=12.,y=18. if o=="B" else 11.) for w in range(1,6) for o in T]); m = ros.matchups(g,2026,5,F)
    assert set(int(w) for t in m.values() for w in t) == {6,7,8} and all(80 <= v <= 120 for t in m.values() for x in t.values() for v in x)      # only weeks to come
    foe = {(r.home_team,r.week):r.away_team for r in g.itertuples()}|{(r.away_team,r.week):r.home_team for r in g.itertuples()}; rb = lambda o: np.mean([x[1] for t, W_ in m.items() for w, x in W_.items() if foe[t,int(w)]==o]); assert rb("B") > rb("C")
    assert ros.matchups(g,2026,5,pd.concat([F, F.assign(week=6,y=90.)])) == m      # a later game changes nothing

if __name__=="__main__":
    for k,v in list(globals().items()):
        if k.startswith("test_"): v(); print("ok", k)

def test_no_play_is_zero_and_files_hold_no_prices():
    """Someone who took a snap without a box score counts as zero; someone who sat out isn't graded; a teammate spelled differently is left alone. Saved weeks before 17 hold no line-by-line numbers."""
    import pandas as pd, export, glob, json
    A = pd.DataFrame([dict(season=2026, week=1, team="NYG", key="johnsmithson"), dict(season=2026, week=1, team="NYG", key="other")])
    sn = pd.DataFrame([dict(season=2026, week=1, game_type="REG", team="NYG", player=n, offense_snaps=s) for n, s in (("Sam Blank", 9), ("Bench Guy", 0), ("Jon Smithson", 30), ("Other", 5))])
    assert export.blanks(sn, A) == {(2026, 1, "samblank")}
    for f in glob.glob("data/projections/2026-*.json"):
        d = json.load(open(f))
        if d["week"] < 17: assert not any("props" in p for p in d["players"]), f
