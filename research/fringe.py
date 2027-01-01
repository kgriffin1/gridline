"""Fits and tests the forecast for players without a real role (ros.predict_all): python research/fringe.py, after saving every feature row since 2019 (ros.features(..., everyone=True), with what each player did afterwards)
to fr_l.pkl. Each season is forecast from the ones before it. The old rule kept 85% of a player's average however few games it rested on. Found through Max Hurleman, who scored 18.1 in his first game of 2026
and was forecast for 14.4 a game; he averaged 2.3. Results, 2021-2026, 22,457 forecasts of players who weren't good the season before (root mean squared error, points per game):
  QB 7.02 -> 6.47   RB 3.22 -> 3.04   WR 3.09 -> 2.92   TE 2.57 -> 2.21, and lower in all six seasons. After one game: 4.24 -> 3.59.
  The 300 forecasts the old rule put at 8 or more averaged 11, and those players went on to score 4.8.
For players who were good last season (mostly hurt early) neither this model nor blends with last season beat the old rule, so they keep it. What ships was fitted through 2025."""
import sys,pickle,warnings,numpy as np,pandas as pd;warnings.filterwarnings('ignore');sys.path.insert(0,'/home/claude/gridline/pipeline');import ros as Z
from sklearn.linear_model import Lasso
from joblib import Parallel,delayed
A=pd.read_pickle('/home/claude/work/fr_l.pkl');A=A[~A.role.astype(bool)&A.m.notna()].copy();GRID=(.005,.01,.02,.04,.08)
FIRST,STAY,BACK=[.94,.38,.29,.26,.16],.915,[.3,.27,.27,.25,.15]      # how often trade.js has him play
def expect(g,left):
    p=FIRST[g];t=p
    for _ in range(left-1): p=p*STAY+(1-p)*BACK[g];t+=p
    return t
A['E']=[expect(g,l) for g,l in zip(A.gone.clip(upper=4),A.left)]
for k in Z.STATS: A['Y_'+k]=A['Y_'+k].fillna(0)*A.n0/A.E
A['y']=A.y.fillna(0)*A.n0/A.E;A['n']=A.E
V=[Z.PPR[k] for k in Z.STATS]
# own stats, pulled by how few games there are: a stat from one game says little about the next
def more(d):
    d=d.copy(); d['away']=(d.tw-d.g).clip(0,8)
    for k in Z.STATS: d['B_'+k]=(d[k]+d['x'+k])/2*d.g/(d.g+2); 
    return d
A=more(A); A['proven']=A.Pfp>=A.pos.map(dict(QB=14,RB=10,WR=10,TE=8)); OLDP=A[A.proven]; A=A[~A.proven]
BASE=['few','g','snap','L_snap','imp','age','exp','dr','rook','miss','away','wk','hasP','Pfp','hasP_few','Pfp_few','fp','xfp','fp_few','xfp_few']
def names(p): return BASE+Z.OF[p]+['x'+k for k in Z.OF[p]]+['P'+k for k in Z.OF[p]]+['B_'+k for k in Z.OF[p]]+(['att'] if p=='QB' else ['tgt','car','ts','cs','Ptgt','Pcar'])
def fit(d,p,k,a):
    c=names(p);X=d[c].to_numpy(float);mu,sd=X.mean(0),X.std(0);sd[sd==0]=1;y=d['Y_'+k].to_numpy(float);s=y.std();m=Lasso(alpha=a,max_iter=20000).fit((X-mu)/sd,y/s,sample_weight=np.sqrt(d.n));w=m.coef_*s/sd;return [round(float(m.intercept_*s-(w*mu).sum()),5),{n:round(float(v),6) for n,v,z in zip(c,w,m.coef_) if abs(z)>1e-4}]
use=lambda d,m:np.maximum(m[0]+d[list(m[1])].to_numpy(float)@np.array(list(m[1].values())),0)
def step(tr,p):
    M={}
    for k in Z.OF[p]:
        S=sorted(tr.season.unique());e={g:np.mean([np.average((v['Y_'+k]-use(v,fit(tr[tr.season!=y],p,k,g)))**2,weights=v.n) for y in S for v in (tr[tr.season==y],)]) for g in GRID} if len(S)>1 else {.02:0};M[k]=fit(tr,p,k,min(e,key=e.get))
    return M
def one(y,p):
    tr,te=A[(A.season<y)&(A.pos==p)],A[(A.season==y)&(A.pos==p)].copy();M=step(tr,p);te['new']=sum(use(te,M[k])*Z.PPR[k] for k in Z.OF[p]);return te,(y,p,M)
if __name__=='__main__':
    R=Parallel(-1)(delayed(one)(y,p) for y in range(2021,2027) for p in Z.OF);P=pd.concat([r[0] for r in R if len(r[0])]);W={r[1][1]:r[1][2] for r in R if r[1][0]==2026};pickle.dump((P,W),open('/home/claude/work/fr9.pkl','wb'))
    f=lambda d:pd.Series(dict(rows=len(d),old=np.average(d.m,weights=d.n),new=np.average(d.new,weights=d.n),actual=np.average(d.y,weights=d.n),miss_old=np.average(abs(d.m-d.y),weights=d.n),miss_new=np.average(abs(d.new-d.y),weights=d.n),rmse_old=np.average((d.m-d.y)**2,weights=d.n)**.5,rmse_new=np.average((d.new-d.y)**2,weights=d.n)**.5))
    print(P.groupby('pos').apply(f).round(2));print(P.groupby('season').apply(f).round(2));print(P.groupby(pd.cut(P.g,[0,1,2,4,8,20])).apply(f).round(2));print('old 8+',P[P.m>=8].groupby('pos').apply(f).round(2));print('by new size',P.groupby(pd.cut(P.new,[-1,2,4,6,8,10,40]),observed=True).apply(f).round(2))
    print(P[(P.season==2026)&(P.wk==11)].sort_values('m',ascending=False)[['player_id','pos','g','fp','snap','m','new','y','n']].head(12).round(1).to_string())
