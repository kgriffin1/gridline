"""Fits the xFP models: python pipeline/fit_xfp.py <folder with pbp20XX.parquet and player stats p20XX.csv>. Needs scikit-learn and pyarrow, which the hourly job doesn't."""
import sys, json, os
import numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge
import xfp as X
FIT = range(2021, 2026)

def positions(f):
    s = pd.read_csv(f, usecols=["player_id","position"], low_memory=False).dropna().drop_duplicates("player_id", keep="last"); return dict(zip(s.player_id, s.position.replace({"FB":"RB","HB":"RB"})))

def load(pbp, stats, y): d = pd.read_parquet(f"{pbp}/pbp{y}.parquet", columns=X.COLS); m = positions(f"{stats}/p{y}.csv"); d["_t"], d["_r"] = d.receiver_player_id.map(m).fillna(""), d.rusher_player_id.map(m).fillna("RB"); return d

def train(P):
    raw = pd.concat(P, ignore_index=True); T, R = X.tidy(raw); A = T[T.receiver_player_id.notna()&T.air_yards.notna()]; a = A["_t"].to_numpy(str); F, G = X.pass_x(A, a), X.rtd_x(A, a)
    lr = lambda F, y: [round(v, 5) for v in LogisticRegression(C=50, max_iter=5000, fit_intercept=False).fit(F, y).coef_[0].tolist()]
    ols = lambda F, y: [round(v, 5) for v in Ridge(alpha=1., fit_intercept=False).fit(F, y).coef_.tolist()]
    M = dict(rec=lr(F, A.complete_pass), int=lr(F, A.interception), yds=ols(F, A.receiving_yards.fillna(0)), rtd=lr(G, A.pass_touchdown))
    O = T[T.receiver_player_id.isna()|T.air_yards.isna()]; M["int_other"] = round(float(O.interception.mean()), 5); M["blank"] = [round(float(v), 4) for v in (A.complete_pass.mean(), A.receiving_yards.fillna(0).mean(), A.pass_touchdown.mean())]
    K = R[R.qb_kneel.fillna(0) == 0]; r = K["_r"].to_numpy(str); M["ryd"] = ols(X.rush_x(K, r), K.rushing_yards.fillna(0)); M["rutd"] = lr(X.rutd_x(K, r), K.rush_touchdown)
    two = raw[(raw.two_point_attempt == 1)&(raw.season_type == "REG")]; ok = two.two_point_conv_result == "success"; ps = two.passer_player_id.notna(); tds = (T.pass_touchdown.sum(), R.rush_touchdown.sum()); M["two"] = [round(float((ok&ps).sum()/tds[0]), 4), round(float((ok&~ps).sum()/tds[1]), 4)]
    # fumbles lost per touch: per carry, per catch, and per dropback for quarterbacks (sacks included)
    reg = raw[raw.season_type == "REG"]; L = reg[(reg.fumble_lost == 1)]; own = lambda c: (L.fumbled_1_player_id == L[c]).sum(); qb = R._r == "QB"
    M["fum"] = dict(carry=round(float((L.fumbled_1_player_id == L.rusher_player_id)[L._r != "QB"].sum()/(~qb).sum()), 5), catch=round(float((L.fumbled_1_player_id == L.receiver_player_id).sum()/T.complete_pass.sum()), 5), qb=round(float(((L.fumbled_1_player_id == L.passer_player_id)|((L.fumbled_1_player_id == L.rusher_player_id)&(L._r == "QB"))).sum()/(len(T)+qb.sum())), 5))
    return M

def main(pbp, stats):
    M = train([load(pbp, stats, y) for y in FIT]); M["seasons"] = [FIT[0], FIT[-1]]; json.dump(M, open("data/xfp_model.json","w"), separators=(",",":")); return M

if __name__ == "__main__": os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); print({k: v for k, v in main(*sys.argv[1:3]).items() if k in("two","fum","blank","int_other")})
