"""Pregame NFL research model. All features use earlier game dates only."""
import argparse,json
from collections import defaultdict,deque
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
URL='https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv'

def features(df, advanced=None):
    from advanced import NAMES
    efficiency=defaultdict(lambda:deque(maxlen=8))
    hist=defaultdict(lambda:deque(maxlen=16)); elo=defaultdict(lambda:1500.); rows=[]
    for date, group in df.sort_values('gameday').groupby('gameday'):
        pending=[]
        for r in group.itertuples():
            def team(t):
                h=list(hist[t]); recent=h[-8:]; n=len(recent)
                avg=lambda j,prior:(sum(z[j] for z in recent)+4*prior)/(n+4)
                return [avg(0,22),avg(1,22),avg(3,0),avg(4,0),avg(5,1500),n,min(30,(date-h[-1][2]).days) if h else 7,elo[t],(sum(z[0]-z[1] for z in h[-3:])/(len(h[-3:])+2))]
            home,away=r.home_team,r.away_team; neutral=float(getattr(r,'location','Home')=='Home'); x=team(home)+team(away)+[neutral]
            if advanced is not None:
                def eff(t):
                    h=np.array(efficiency[t],dtype=float).reshape(-1,6); prior=np.array([0,0,.45,.45,0,0]); count=np.isfinite(h).sum(axis=0)
                    return ((np.nansum(h,axis=0)+3*prior)/(count+3)).tolist()+[len(h)]
                x+=eff(home)+eff(away)
            done=pd.notna(r.home_score) and pd.notna(r.away_score)
            rows.append(dict(game_id=str(r.game_id),season=int(r.season),date=str(date.date()),home=home,away=away,x=x,y=[float(r.home_score),float(r.away_score)] if done else None))
            if done: pending.append((r,neutral,team(home),team(away)))
        for r,neutral,h,a in pending:
            if advanced is not None:
                for t in [r.home_team,r.away_team]:
                    if (str(r.game_id),t) in advanced: efficiency[t].append(advanced[(str(r.game_id),t)])
            p=1/(1+10**((a[7]-h[7]-55*neutral)/400)); result=1 if r.home_score>r.away_score else .5 if r.home_score==r.away_score else 0
            delta=20*(result-p); elo[r.home_team]+=delta; elo[r.away_team]-=delta
            hist[r.home_team].append((r.home_score,r.away_score,date,r.home_score-a[1],r.away_score-a[0],a[7]));hist[r.away_team].append((r.away_score,r.home_score,date,r.away_score-h[1],r.home_score-h[0],h[7]))
    return rows

def run(df, advanced=None):
    df=df.copy();df['gameday']=pd.to_datetime(df.gameday,errors='raise');df=df[(df.game_type=='REG')&(df.season>=2019)].drop_duplicates('game_id')
    rows=features(df,advanced); train=[r for r in rows if 2021<=r['season']<=2023 and r['y'] is not None]; cal=[r for r in rows if r['season']==2024 and r['y'] is not None];test=[r for r in rows if r['season']==2025 and r['y'] is not None]
    if min(map(len,[train,cal,test]))<100:raise ValueError('Need at least 100 completed games in each split.')
    def fit(rs):return make_pipeline(StandardScaler(),Ridge(alpha=10)).fit([r['x'] for r in rs],[r['y'] for r in rs])
    def arr(rs):return np.array([r['y'] for r in rs])
    def pred(m,rs):return m.predict([r['x'] for r in rs])
    m=fit(train); residual=arr(cal)-pred(m,cal); y=arr(test);p=pred(m,test);base=np.mean(arr(train),axis=0)
    def probs(predictions):
        margins=(predictions[:,0]-predictions[:,1])[:,None]+(residual[:,0]-residual[:,1])[None,:]
        return (np.sum(margins>0,axis=1)+.5*np.sum(margins==0,axis=1)+1)/(len(residual)+2)
    def metrics(p,prob):
        margin=p[:,0]-p[:,1];actual=y[:,0]-y[:,1];mask=actual!=0
        return dict(score_mae=float(np.abs(p-y).mean()),margin_mae=float(np.abs(margin-actual).mean()),total_mae=float(np.abs(p.sum(1)-y.sum(1)).mean()),winner_accuracy=float(np.mean((margin[mask]>0)==(actual[mask]>0))),brier=float(np.mean((prob[mask]-(actual[mask]>0))**2)))
    baseline=np.tile(base,(len(y),1)); bprob=np.full(len(y),np.mean(arr(train)[:,0]>arr(train)[:,1]));prob=probs(p)
    completed=[r for r in rows if r['y'] is not None and r['season']>=2021]; latest=max(r['date'] for r in completed);upcoming=[r for r in rows if r['y'] is None and r['date']>=latest]; final=fit(completed);forecasts=[]
    for r in upcoming:
        q=pred(final,[r]);a,b=q[0];forecasts.append({k:r[k] for k in ['game_id','date','home','away']}|{'home_score':round(float(a),2),'away_score':round(float(b),2),'home_win_probability':round(float(probs(q)[0]),4),'efficiency':dict(zip(['home_'+k for k in ['off_epa','def_epa_allowed','off_success','def_success_allowed','dropback_epa','redzone_epa','games']]+['away_'+k for k in ['off_epa','def_epa_allowed','off_success','def_success_allowed','dropback_epa','redzone_epa','games']],r['x'][19:])) if advanced is not None else {},'margin_interval_80':[round(float(a-b+z),1) for z in np.quantile(residual[:,0]-residual[:,1],[.1,.9])]})
    bins=[]
    for lo in np.arange(0,1,.2):
        mask=(prob>=lo)&(prob<lo+.2)&(y[:,0]!=y[:,1]);
        if mask.any():bins.append({'range':f'{lo:.0%}–{lo+.2:.0%}','count':int(mask.sum()),'predicted':float(prob[mask].mean()),'observed':float((y[mask,0]>y[mask,1]).mean())})
    return {'schema_version':2,'generated_at':datetime.now(timezone.utc).isoformat(),'latest_completed_game':latest,'training_games':len(train),'calibration_games':len(cal),'test_games':len(test),'test_season':2025,'model':metrics(p,prob),'constant_baseline':metrics(baseline,bprob),'calibration':bins,'forecasts':forecasts,'model_version':'v0.5 efficiency' if advanced is not None else 'v0.4 baseline','limitations':'Empirical 2024 residuals reused for refit forecasts; probability and interval coverage may drift. No injuries, live odds or player models. Dropback EPA is team-level, not starter-specific. 2025 is a development comparison, not fresh independent evidence. Future multiweek forecasts omit intervening games.'}

if __name__=='__main__':
    from advanced import load
    ap=argparse.ArgumentParser();ap.add_argument('--csv',default=URL);ap.add_argument('--output',default=str(Path(__file__).with_name('nfl_results.json')));ap.add_argument('--baseline-only',action='store_true');ap.add_argument('--refresh',action='store_true');a=ap.parse_args()
    df=pd.read_csv(a.csv); baseline=run(df)
    if a.baseline_only: result=baseline
    else:
        years=sorted(df.loc[(df.season>=2019)&df.home_score.notna()&(df.game_type=='REG'),'season'].unique().astype(int).tolist())
        adv=load(years,Path(__file__).with_name('cache'),a.refresh)
        result=run(df,adv);result['previous_model']=baseline['model'];result['efficiency_team_games']=len(adv)
    result['source']=a.csv;Path(a.output).write_text(json.dumps(result,indent=2,allow_nan=False));print(json.dumps({k:v for k,v in result.items() if k!='forecasts'},indent=2))
