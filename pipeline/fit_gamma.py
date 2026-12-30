import sys;sys.path.insert(0,'app/pipeline')
from common import *
from scipy.optimize import minimize
from scipy.stats import gamma
import json,warnings;warnings.filterwarnings('ignore')
G=pd.read_csv('recon/games.csv',low_memory=False)
A=actuals([f'recon/p{y}.csv' for y in range(2020,2027)],[f'recon/t{y}.csv' for y in range(2020,2027)],G);A.to_pickle('work/act.pkl')
# archive 2020-22
d=pd.read_csv('recon/ecr.csv.gz',low_memory=False,usecols=['page_type','scrape_date','player','pos','team','ecr','sd']);d=d[d.page_type.isin(['weekly-qb','weekly-rb','weekly-wr','weekly-te','weekly-k','weekly-dst'])]
d['scrape_date']=pd.to_datetime(d.scrape_date);G['gd']=pd.to_datetime(G.gameday);wk=G[(G.game_type=='REG')&G.season.between(2020,2022)].groupby(['season','week']).gd.max().reset_index()
d=pd.merge_asof(d.sort_values('scrape_date'),wk.sort_values('gd'),left_on='scrape_date',right_on='gd',direction='forward');d=d[(d.gd-d.scrape_date).dt.days.between(0,6)]
d['pos']=d.page_type.str[7:].str.upper();a1=d[d.scrape_date.dt.year.le(2023)&d.season.le(2022)]
print('archive weeks',a1.groupby('season').week.nunique().to_dict())
a1=a1.rename(columns={'player':'player_name'})[['season','week','player_name','pos','team','ecr','sd']]
o=pd.read_csv('work/ecr_commits.csv');L=[]
for r in o.itertuples():
    x=pd.read_csv(f'work/ecr/{r.h}.csv',low_memory=False)
    if 'page_pos' not in x: continue
    x['pos']=x.page_pos.str.upper();x=x[x.pos.isin(['QB','RB','WR','TE','K','DST'])]
    x=x.assign(season=r.season,week=r.week,kday=r.kday);L.append(x[['season','week','kday','player_name','pos','team','ecr','sd']])
b=pd.concat(L);b['team']=b.team.map(team)
# keep the snapshot taken before that player's own game
S=pd.concat([G[['season','week','gameday','gametime',c]].rename(columns={c:'team'}) for c in('home_team','away_team')])
S['kday']=pd.to_datetime(S.gameday+' '+S.gametime).dt.tz_localize('America/New_York').dt.tz_convert('UTC').dt.date.astype(str)
b=b.merge(S[['season','week','team','kday']],on=['season','week','team','kday'])
E=pd.concat([a1,b]).drop_duplicates(['season','week','player_name','pos']);E['team']=E.team.map(team)
E['key']=np.where(E.pos=='DST','dst'+E.team.astype(str),E.player_name.map(key))
M=E.merge(A[A.position.isin(['QB','RB','WR','TE','K','DST'])],left_on=['season','week','key','pos'],right_on=['season','week','key','position'],suffixes=('','_a'))
print(M.groupby(['season','pos']).size().unstack());print('unmatched top-24 2026',E[(E.season==2026)&(E.ecr<20)].merge(M[['season','week','key']],how='left',indicator=True).query("_merge=='left_only'").groupby('pos').size().to_dict())
E.to_pickle('work/ecr.pkl');M.to_pickle('work/M2.pkl')      # fit_curve.py takes it from here
