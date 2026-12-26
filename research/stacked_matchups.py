import sys,json,warnings;sys.path.insert(0,'app/pipeline');warnings.filterwarnings('ignore')
from common import *
import fit_models as FM,glob
from ladders import LEVELS
from scipy.stats import gamma,norm
from scipy.optimize import minimize
rng=np.random.default_rng(3)
M=pd.read_pickle('work/M.pkl');print(M.groupby('season').week.nunique().to_dict(),list(M.columns)[:20])
G=pd.read_csv('recon/games.csv',low_memory=False)
A=actuals(sorted(glob.glob('recon/p20*.csv')),sorted(glob.glob('recon/t20*.csv')),G)
# ---- correlation matrix leaving a season out
def ztable(A):
    A=A.sort_values(['player_id','season','week']).reset_index(drop=True)
    op=np.select([A.position=='QB',A.position=='RB',A.position=='K',A.position=='DST'],[A.attempts,A.carries.fillna(0)+A.targets.fillna(0),A.fg_att,1],A.targets)
    A['op']=pd.Series(op,A.index).astype(float).fillna(0);r=A.groupby('player_id');A['use']=r.op.transform(lambda s:s.shift().rolling(4,min_periods=1).mean());A['u']=r.half.transform(FM.trailing_pct)
    A['slot']=A.position+A.groupby(['season','week','team','position']).use.rank(ascending=False,method='first').fillna(9).astype(int).astype(str)
    w=A[A.slot.isin(FM.SLOTS)].pivot_table(index=['season','week','team','opponent_team'],columns='slot',values='u').reindex(columns=FM.SLOTS)
    z=pd.DataFrame(norm.ppf(w),w.index,w.columns).reset_index();return z.merge(z,left_on=['season','week','team'],right_on=['season','week','opponent_team'],suffixes=('','_o'))
Z=ztable(A);sc=[c for c in Z.columns if c in('season','season_x')][0]
def corr(ex):
    C=Z[Z[sc]!=ex][FM.SLOTS+[s+'_o' for s in FM.SLOTS]].corr().values;a=(C[:9,:9]+C[9:,9:])/2;b=(C[:9,9:]+C[9:,:9])/2;b=(b+b.T)/2;Q=np.block([[a,b],[b,a]]);v,E=np.linalg.eigh(Q);Q=E@np.diag(v.clip(1e-3))@E.T;d=np.sqrt(np.diag(Q));return Q/np.outer(d,d)
# ---- gamma fallback leaving a season out (half PPR)
SH={'QB':4,'RB':3,'WR':3,'TE':3,'K':4,'DST':7};CUT={'QB':36,'RB':70,'WR':95,'TE':45,'K':32,'DST':32}
import gamma_fallback as GF
M=M.dropna(subset=['ecr','sd','half']);M=M[M.ecr<=M.pos.map(CUT)].drop_duplicates(['season','week','key','pos']).copy();M['mu']=np.nan;M['k']=np.nan
for pos in SH:
  for s in sorted(M.season.unique()):
    tr=M[(M.pos==pos)&(M.season!=s)];te=(M.pos==pos)&(M.season==s);p=GF.fit(pos,tr.ecr.values,tr.sd.values,tr.half.values);mu,k=GF.params(p,M.ecr[te].values,M.sd[te].values);M.loc[te,'mu']=mu;M.loc[te,'k']=k
M['sh']=M.pos.map(SH);M['proj']=M.mu-M.sh;T='team_a' if 'team_a' in M else 'team';M['tm']=M[T];M['op']=M.opponent_team
M['u']=gamma.cdf(np.maximum(M.half+M.sh,.01),M.k,scale=M.mu/M.k).clip(.003,.997);M['z']=norm.ppf(M.u)
M['rk']=M.groupby(['season','week','tm','pos']).proj.rank(ascending=False,method='first').astype(int)
IX={'QB':[0],'RB':[1,2],'WR':[3,4,5],'TE':[6],'K':[7],'DST':[8]};M['ix']=[IX[p][min(r,len(IX[p]))-1] for p,r in zip(M.pos,M.rk)]
# ---- direct check: realised correlation of forecast percentiles vs the matrix
def pair(p1,r1,p2,r2,opp):
    a=M[(M.pos==p1)&(M.rk==r1)][['season','week','tm','op','z']];b=M[(M.pos==p2)&(M.rk==r2)][['season','week','tm','z']]
    j=a.merge(b,left_on=['season','week','op' if opp else 'tm'],right_on=['season','week','tm'],suffixes=('','2'));r=j.z.corr(j.z2);se=(1-r*r)/len(j)**.5;return r,se,len(j)
RA=corr(-1);print('pair | realised ±se | matrix | n')
for n,p,i,j in [('QB-WR1',('QB',1,'WR',1,0),0,3),('QB-WR2',('QB',1,'WR',2,0),0,4),('QB-TE',('QB',1,'TE',1,0),0,6),('QB-RB1',('QB',1,'RB',1,0),0,1),('WR1-WR2',('WR',1,'WR',2,0),3,4),('QB-oppQB',('QB',1,'QB',1,1),0,9),('QB-oppWR1',('QB',1,'WR',1,1),0,12),('WR1-oppWR1',('WR',1,'WR',1,1),3,12),('QB-oppDST',('QB',1,'DST',1,1),0,17),('RB1-oppDST',('RB',1,'DST',1,1),1,17),('RB1-DST',('RB',1,'DST',1,0),1,8),('K-DST',('K',1,'DST',1,0),7,8)]:
    r,se,k=pair(*p);print(f'{n:11s} {r:+.2f} ±{se:.2f}  {RA[i,j]:+.2f}  {k}')
# ---- replay
N=4000;need=['QB','RB','RB','WR','WR','WR','TE','K','DST'];pool={'QB':26,'RB':40,'WR':55,'TE':20,'K':24,'DST':24}
SC=['none','stack','double','bringback','facing','qbdst','allout'];rows=[]
wks=[w for w,d in M.groupby(['season','week']) if d.pos.nunique()==6 and len(d)>230];print('weeks',len(wks))
NM=[(0,'QB',1),(1,'RB',1),(2,'RB',2),(3,'WR',1),(4,'WR',2),(5,'WR',3),(6,'TE',1),(7,'K',1),(8,'DST',1)]
W=pd.concat([M[(M.pos==p)&(M.rk==r)].assign(c=i)[['season','week','tm','op','c','z']] for i,p,r in NM]).pivot_table(index=['season','week','tm','op'],columns='c',values='z').reset_index()
ZF=W.merge(W,left_on=['season','week','tm'],right_on=['season','week','op'],suffixes=('','_o'));cols=list(range(9))+[f'{i}_o' for i in range(9)];cols=[c if c in ZF else str(c) for c in cols]
def corrF(ex):
    C=ZF[ZF.season!=ex][cols].corr().values;a=(C[:9,:9]+C[9:,9:])/2;b=(C[:9,9:]+C[9:,:9])/2;b=(b+b.T)/2;Q=np.block([[a,b],[b,a]]);v,E=np.linalg.eigh(Q);Q=E@np.diag(v.clip(1e-3))@E.T;dd=np.sqrt(np.diag(Q));return Q/np.outer(dd,dd)
np.save('work/RF.npy',corrF(-1));print('forecast-percentile games',len(ZF)//2)
Rs={s:(corr(s),corrF(s)) for s in M.season.unique()}
for (s,w) in wks:
    d=M[(M.season==s)&(M.week==w)].reset_index(drop=True);n=len(d);ga=[tuple(sorted(x)) for x in zip(d.tm,d.op)];d['g']=[f'{a}@{b}' for a,b in ga]
    E=rng.standard_normal((N,n));E=(E-E.mean(0))/E.std(0);US=[E.copy(),E.copy()]
    for arm in (0,1):
      for g,ii in d.groupby('g').indices.items():
        R=Rs[s][arm];ix=d.ix.values[ii];t=np.array(d.tm.tolist(),dtype=object)[ii];st=t[:,None]==t[None];C=np.where(st,R[ix][:,ix],R[ix][:,ix+9])
        same=st&(ix[:,None]==ix[None]);C=np.where(same,np.where((ix[:,None]>=3)&(ix[:,None]<=5),R[4,5],np.where(ix[:,None]==2,R[1,2],0)),C);np.fill_diagonal(C,1);sh=1.
        while True:
            try:L=np.linalg.cholesky(np.where(np.eye(len(ii))==1,1,C*sh));break
            except np.linalg.LinAlgError: sh*=.95
        US[arm][:,ii]=E[:,ii]@L.T
    lev=np.linspace(-4,4,161);q=np.stack([gamma.ppf(norm.cdf(lev),k,scale=m/k)-sh for k,m,sh in zip(d.k,d.mu,d.sh)])
    f=lambda V:np.stack([np.interp(V[:,i],lev,q[i]) for i in range(n)]).astype(np.float32);D1,D2,D0=f(US[0]),f(US[1]),f(E);act=d.half.values
    by={p:d[d.pos==p].sort_values('ecr').index.values[:pool[p]] for p in pool};tm,op,pos=[np.array(d[c].tolist(),dtype=object) for c in('tm','op','pos')]
    def draw(p,ban,cond=None):
        L=[i for i in by[p] if i not in ban and (cond is None or cond(i))];return int(rng.choice(L)) if L else None
    for sc_ in SC:
        got=0
        for tr in range(600):
            if got>=200:break
            a,b=[],[];q1=draw('QB',());ga_=(tm[q1],op[q1]);out=lambda i:tm[i] not in ga_
            a.append(q1);need_a=need[1:];need_b=need[:];ok=True
            def take(side,lst,p,cond):
                global ok_
                i=draw(p,a+b,cond)
                if i is None:return False
                side.append(i);lst.remove(p);return True
            pc=lambda:('WR' if rng.random()<.75 else 'TE')
            mine=lambda i:tm[i]==ga_[0];their=lambda i:tm[i]==ga_[1]
            if sc_=='stack':ok=take(a,need_a,pc(),mine)
            elif sc_=='double':ok=take(a,need_a,'WR',mine) and take(a,need_a,pc(),mine)
            elif sc_=='bringback':ok=take(a,need_a,'WR',mine) and take(a,need_a,'WR',their)
            elif sc_=='facing':ok=take(b,need_b,'WR',mine)            # opponent holds my QB's receiver
            elif sc_=='qbdst':ok=take(b,need_b,'DST',their)           # opponent's defense faces my QB
            elif sc_=='allout':ok=take(a,need_a,'WR',mine) and take(a,need_a,pc(),mine) and take(b,need_b,'QB',their) and take(b,need_b,'WR',their)
            if not ok:continue
            for side,lst in((a,need_a),(b,need_b)):
                for p in lst:
                    i=draw(p,a+b,out)
                    if i is None:ok=False;break
                    side.append(i)
            if not ok:continue
            m1=D1[a].sum(0)-D1[b].sum(0);m0=D0[a].sum(0)-D0[b].sum(0);m2=D2[a].sum(0)-D2[b].sum(0);t2=D2[a].sum(0);t1=D1[a].sum(0);t0=D0[a].sum(0);y=act[a].sum()-act[b].sum()
            if y==0:continue
            got+=1;rows.append((s,w,sc_,(m1>0).mean(),(m0>0).mean(),y>0,y,m1.mean(),m1.std(),m0.std(),(m1<y).mean(),(m0<y).mean(),act[a].sum()-t1.mean(),t1.std(),t0.std(),(t1<act[a].sum()).mean(),(t0<act[a].sum()).mean(),(m2>0).mean(),m2.std(),(m2<y).mean(),t2.std(),(t2<act[a].sum()).mean()))
r=pd.DataFrame(rows,columns='s w sc p1 p0 win y mu sd1 sd0 u1 u0 te ts1 ts0 tu1 tu0 p2 sd2 u2 ts2 tu2'.split());r.to_pickle('work/stack.pkl')
r['id']=r.s*100+r.w
def ll(p,w):p=p.clip(.005,.995);return -np.where(w,np.log(p),np.log(1-p))
r['l0']=ll(r.p0,r.win);r['l1']=ll(r.p1,r.win);r['l2']=ll(r.p2,r.win)
rms=lambda v:(v**2).mean()**.5
def ci(x,fn,B=300):
    g=[v for _,v in x.groupby('id')];o=[fn(pd.concat([g[i] for i in rng.integers(0,len(g),len(g))])) for _ in range(B)];return np.percentile(o,[2.5,97.5])
for q in SC+['ALL']:
    x=r if q=='ALL' else r[r.sc==q];lo,hi=ci(x,lambda v:rms(v.y-v.mu))
    print(f"{q:9s} n={len(x)} MARGIN SD actual {rms(x.y-x.mu):.1f} [{lo:.1f},{hi:.1f}] ind {rms(x.sd0):.1f} cur {rms(x.sd1):.1f} new {rms(x.sd2):.1f} | in80 {x.u0.between(.1,.9).mean():.3f} {x.u1.between(.1,.9).mean():.3f} {x.u2.between(.1,.9).mean():.3f} | MY TOTAL SD act {rms(x.te):.1f} {rms(x.ts0):.1f} {rms(x.ts1):.1f} {rms(x.ts2):.1f} in80 {x.tu0.between(.1,.9).mean():.3f} {x.tu1.between(.1,.9).mean():.3f} {x.tu2.between(.1,.9).mean():.3f}")
    a,b=ci(x,lambda v:(v.l1-v.l0).mean()*1000);c,e=ci(x,lambda v:(v.l2-v.l0).mean()*1000)
    # calibration of confident calls
    f=pd.concat([pd.DataFrame(dict(p=x[k],w=x.win.astype(float),k=k)) for k in('p0','p1','p2')]);f.loc[f.p<.5,['p','w']]=np.c_[1-f.p[f.p<.5],1-f.w[f.p<.5]];h=f[f.p>.7].astype({'w':float}).groupby('k').agg(p=('p','mean'),w=('w','mean'),n=('w','size'))
    print(f"          logloss {x.l0.mean():.4f}; x1000 vs ind: cur {(x.l1-x.l0).mean()*1000:+.2f} [{a:+.2f},{b:+.2f}] new {(x.l2-x.l0).mean()*1000:+.2f} [{c:+.2f},{e:+.2f}] | mean|dp| {(x.p2-x.p0).abs().mean()*100:.2f} p95 {(x.p2-x.p0).abs().quantile(.95)*100:.2f} | >70% calls "+'; '.join(f"{k} {v.p:.3f}->{v.w:.3f}" for k,v in h.iterrows()))
