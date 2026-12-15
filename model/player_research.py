"""v0.9 chronological football research; no live lineup assumptions or wagering outputs."""
from collections import defaultdict, deque
from pathlib import Path
import numpy as np
import pandas as pd
from advanced import BASE
from compare import arrays, candidates

COLS=['game_id','season_type','posteam','defteam','play_type','epa','qb_dropback','yards_gained','sack','interception','fumble_lost','passer_player_id','cpoe']
TEAM=['pass_epa','rush_epa','explosive_pass','explosive_rush','sack_rate','turnover_rate','def_pass_epa','def_rush_epa','def_explosive_pass','def_explosive_rush','def_sack_rate','def_turnover_rate']
QB=['qb_epa','qb_cpoe','qb_sack_rate','qb_turnover_rate']
PRIORS=np.array([0,0,.1,.1,.06,.025]*2)
QPRIORS=np.array([0,0,.06,.025])

def summarize(p):
    p=p.loc[(p.season_type=='REG') & p.play_type.isin(['run','pass']) & p.epa.notna()].copy()
    passing=p.qb_dropback.eq(1); rushing=p.play_type.eq('run') & ~passing
    p['pass_epa']=p.epa.where(passing);p['rush_epa']=p.epa.where(rushing)
    p['explosive_pass']=p.yards_gained.ge(20).astype(float).where(passing & p.yards_gained.notna())
    p['explosive_rush']=p.yards_gained.ge(10).astype(float).where(rushing & p.yards_gained.notna())
    p['sack_rate']=p.sack.where(passing)
    p['turnover_rate']=np.where(p.interception.notna() & p.fumble_lost.notna(),(p.interception.eq(1)|p.fumble_lost.eq(1)).astype(float),np.nan)
    o=p.groupby(['game_id','posteam'])[TEAM[:6]].mean(); d=p.groupby(['game_id','defteam'])[TEAM[:6]].mean().add_prefix('def_')
    o.index.names=d.index.names=['game_id','team']; teams=o.join(d,how='outer').reset_index()
    q=p.loc[passing & p.passer_player_id.notna()].groupby(['game_id','passer_player_id']).agg(qb_epa=('epa','mean'),qb_cpoe=('cpoe','mean'),qb_sack_rate=('sack_rate','mean'),qb_turnover_rate=('turnover_rate','mean')).reset_index()
    return teams,q

def load(seasons,cache):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True);ts=[];qs=[]
    for year in seasons:
        tp=cache/f'v09_team_{year}.csv';qp=cache/f'v09_qb_{year}.csv'
        if not(tp.exists() and qp.exists()) or year==max(seasons):
            print(f'Downloading v0.9 play detail: {year}',flush=True)
            t,q=summarize(pd.read_csv(BASE.format(year),usecols=COLS,compression='gzip',low_memory=False));t.to_csv(tp,index=False);q.to_csv(qp,index=False)
        ts.append(pd.read_csv(tp));qs.append(pd.read_csv(qp))
    t=pd.concat(ts).drop_duplicates(['game_id','team']);q=pd.concat(qs).drop_duplicates(['game_id','passer_player_id'])
    return ({(str(r.game_id),r.team):np.array([getattr(r,k) for k in TEAM],float) for r in t.itertuples()}, {(str(r.game_id),str(r.passer_player_id)):np.array([getattr(r,k) for k in QB],float) for r in q.itertuples()})

def roll(history, prior, decay=None):
    h=np.array(history,dtype=float).reshape(-1,len(prior)); w=np.ones((len(h),1)) if decay is None else (decay**np.arange(len(h)-1,-1,-1))[:,None]
    n=(np.isfinite(h)*w).sum(0)
    return ((np.nansum(h*w,axis=0)+3*prior)/(n+3)).tolist()

def enrich(rows,df,team_data,qb_data,window=8,decay=None):
    th=defaultdict(lambda:deque(maxlen=window));qh=defaultdict(lambda:deque(maxlen=window));last={};lookup={str(r.game_id):r for r in df.itertuples()};out=[];details={}
    for date in sorted({r['date'] for r in rows}):
        pending=[]
        for r in (z for z in rows if z['date']==date):
            s=lookup[r['game_id']];extra=[];info={}
            for side in ('home','away'):
                t=r[side];qb=last.get(t);tv=roll(th[t],PRIORS,decay);qv=roll(qh[qb],QPRIORS,decay) if qb else QPRIORS.tolist()
                extra+=tv+[len(th[t])]+qv+[len(qh[qb]) if qb else 0]
                info[side]={'last_listed_starter_id':qb,'team_games':len(th[t]),'qb_games':len(qh[qb]) if qb else 0,**dict(zip(TEAM,tv)),**dict(zip(QB,qv))}
                if r['y'] is not None:
                    starter=getattr(s,side+'_qb_id',None);pending.append((r['game_id'],t,str(starter) if pd.notna(starter) else None))
            out.append({**r,'x':list(r['x'])+extra});details[r['game_id']]=info
        for gid,t,qb in pending:
            if (gid,t) in team_data:th[t].append(team_data[gid,t])
            if qb:
                last[t]=qb
                if (gid,qb) in qb_data:qh[qb].append(qb_data[gid,qb])
            else:last.pop(t,None)
    return out,details

def evaluate(base,extended):
    reports=[]
    for year in (2023,2024,2025,2026):
        for name,rows in [('Existing Ridge 100',base),('Extended Ridge 100',extended)]:
            tr=[r for r in rows if r['y'] is not None and 2021<=r['season']<year-1];ca=[r for r in rows if r['y'] is not None and r['season']==year-1];te=[r for r in rows if r['y'] is not None and r['season']==year]
            if min(map(len,(tr,ca,te)))<30:continue
            x,m,t=arrays(tr);xc,mc,_=arrays(ca);xt,mt,tt=arrays(te)
            a,b=candidates()['Ridge 100'](),candidates()['Ridge 100']();a.fit(x,m);b.fit(x,t);pm,pt=a.predict(xt),b.predict(xt);res=mc-a.predict(xc);samples=pm[:,None]+res[None,:];p=((samples>0).sum(1)+.5*(samples==0).sum(1)+1)/(len(res)+2);mask=mt!=0
            reports.append(dict(season=year,model=name,games=len(te),margin_mae=float(abs(pm-mt).mean()),total_mae=float(abs(pt-tt).mean()),winner_accuracy=float(((pm[mask]>0)==(mt[mask]>0)).mean()) if mask.any() else None,brier=float(((p[mask]-(mt[mask]>0))**2).mean()) if mask.any() else None))
    return reports

def research(rows,df,cache):
    years=sorted(df.loc[df.home_score.notna() & df.away_score.notna(),'season'].unique().astype(int).tolist());team,qb=load(years,cache);extended,details=enrich(rows,df,team,qb)
    from feature_research import evaluate as ablation
    variants={'8 games':extended,'4 games':enrich(rows,df,team,qb,4)[0],'16 games':enrich(rows,df,team,qb,16)[0],'EW 16 games':enrich(rows,df,team,qb,16,.85)[0]}
    return {'ablation_v10':ablation(variants),'folds':evaluate(rows,extended),'team_records':len(team),'qb_records':len(qb),'features_added':36,'games':{r['game_id']:details[r['game_id']] for r in rows if r['y'] is None},'note':'Development research only, including partial 2026 retrospective data; no independent holdout. QB proxy is the last listed starter from an earlier completed date, not confirmed upcoming starter. QB metrics use attributed dropbacks only (missing passer IDs excluded); rates are equal-game averages shrunk toward fixed priors. No injuries, pressure, weather or stadium effects modeled. Active forecasts and v0.7 archive unchanged.'}
