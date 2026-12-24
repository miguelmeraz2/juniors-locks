"""v0.7 experimental score research; fixed ensemble and prospective local archive."""
import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
import numpy as np
import pandas as pd
from advanced import load
from nfl import URL, features, run
from walkforward import again
from compare import candidates, arrays, compare

MEMBERS=('Ridge 10','Ridge 100','Random forest')
ENSEMBLE='Equal-weight ensemble'
PROTOCOL='v0.7-fixed-equal-weights-train-2021-24-calibrate-2025'

def fit_models(rows):
    train=[r for r in rows if r['y'] is not None and 2021<=r['season']<=2024]
    cal=[r for r in rows if r['y'] is not None and r['season']==2025]
    if min(len(train),len(cal))<30: raise ValueError('Not enough fixed-window training/calibration games')
    x,m,t=arrays(train); xc,mc,tc=arrays(cal)
    fitted={}
    for name in MEMBERS:
        mm,tm=candidates()[name](),candidates()[name]()
        mm.fit(x,m);tm.fit(x,t)
        fitted[name]=(mm,tm)
    residual=mc-np.mean([mm.predict(xc) for mm,tm in fitted.values()],axis=0)
    return fitted,residual

def experimental(rows,fitted,residual):
    future=[r for r in rows if r['y'] is None and r['season']>=2026]
    out={}
    if not future:return out
    x=np.array([r['x'] for r in future]); margins=np.array([fitted[n][0].predict(x) for n in MEMBERS]); totals=np.array([fitted[n][1].predict(x) for n in MEMBERS])
    for i,r in enumerate(future):
        m=float(margins[:,i].mean());t=float(totals[:,i].mean()); samples=m+residual
        out[r['game_id']]=dict(game_id=r['game_id'],date=r['date'],home=r['home'],away=r['away'],home_margin=m,total=t,home_win_probability=float(((samples>0).sum()+.5*(samples==0).sum()+1)/(len(samples)+2)),margin_interval_80=[float(m+q) for q in np.quantile(residual,[.1,.9])],margin_disagreement=float(np.ptp(margins[:,i])),total_disagreement=float(np.ptp(totals[:,i])),members=[dict(model=n,margin=float(margins[j,i]),total=float(totals[j,i])) for j,n in enumerate(MEMBERS)])
    return out

def write_json(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(obj,indent=2,allow_nan=False));tmp.replace(path)

def archive_and_score(path,rows,forecasts,now):
    """First local snapshot per game; strict UTC date guard, no retroactive entries."""
    path=Path(path)
    archive=json.loads(path.read_text()) if path.exists() else {'protocol':PROTOCOL,'entries':{}}
    if archive.get('protocol')!=PROTOCOL:raise ValueError('Archive protocol mismatch; preserve old archive and choose another path')
    entries=archive['entries']; actual={r['game_id']:r for r in rows if r['y'] is not None}
    today=now.date();end=today+timedelta(days=7)
    added=0
    for gid,f in forecasts.items():
        date=datetime.fromisoformat(f['date']).date()
        if today<date<=end and gid not in entries and gid not in actual:
            entries[gid]={**f,'recorded_at':now.isoformat()};added+=1
    write_json(path,archive)
    scored=[]; skipped=0
    for gid,e in entries.items():
        if gid not in actual:continue
        a=actual[gid]
        if a['date']!=e['date'] or a['home']!=e['home'] or a['away']!=e['away'] or datetime.fromisoformat(e['recorded_at']).date()>=datetime.fromisoformat(a['date']).date():skipped+=1;continue
        m=a['y'][0]-a['y'][1];t=sum(a['y']);scored.append((e,m,t))
    non_ties=[(e,m,t) for e,m,t in scored if m!=0]
    mean=lambda xs:float(np.mean(xs)) if len(xs) else None
    return dict(protocol=PROTOCOL,archived=len(entries),new=added,completed=len(scored),non_tie_games=len(non_ties),skipped=skipped,margin_mae=mean([abs(e['home_margin']-m) for e,m,t in scored]),total_mae=mean([abs(e['total']-t) for e,m,t in scored]),winner_accuracy=mean([(e['home_margin']>0)==(m>0) for e,m,t in non_ties]),brier=mean([(e['home_win_probability']-(m>0))**2 for e,m,t in non_ties]),note='Local prospective records only; not tamper-proof or independently audited. Same UTC-day games excluded. Changed dates/teams excluded. Preserve this archive across runs.')

def aggregate(folds):
    out=[]
    for n in dict.fromkeys(f['model'] for f in folds):
        fs=[f for f in folds if f['model']==n];r={'model':n,'games':sum(f['games'] for f in fs)}
        for k in ('margin_mae','total_mae','winner_accuracy','brier'):
            w='non_tie_games' if k in ('winner_accuracy','brier') else 'games'; valid=[f for f in fs if f[k] is not None and f[w]>0]
            r[k]=sum(f[k]*f[w] for f in valid)/sum(f[w] for f in valid) if valid else None
        out.append(r)
    return out

def main():
    root=Path(__file__).parent;ap=argparse.ArgumentParser();ap.add_argument('--csv',default=URL);ap.add_argument('--cache',default=str(root/'cache'));ap.add_argument('--output',default=str(root/'nfl_results.json'));ap.add_argument('--archive',default=str(root/'prospective_v07.json'));a=ap.parse_args()
    now=datetime.now(timezone.utc);schedule=again(lambda:pd.read_csv(a.csv));df=schedule.copy();df['gameday']=pd.to_datetime(df.gameday,errors='raise');df=df[(df.game_type=='REG')&(df.season>=2019)].drop_duplicates('game_id').copy()
    # Reject future-dated completed outcomes instead of accidentally using them.
    if ((df.gameday.dt.date>now.date()) & df.home_score.notna() & df.away_score.notna()).any():raise ValueError('Future-dated completed games in source')
    adv=load(sorted(df.loc[df.home_score.notna(),'season'].unique().astype(int).tolist()),Path(a.cache));rows=features(df,adv)
    import nfl_model
    # v0.21.46: the published forecasts come from nfl_model.py; run() supplies the rest of the file and the comparison.
    result=nfl_model.apply(run(df,adv),nfl_model.forecast(schedule,Path(a.cache),now));result['source']=a.csv
    research=compare(rows);research['note']='2023–2025 development comparison, including an equal-weight ensemble selected after inspecting earlier results; not independent evidence. The active forecasts come from nfl_model.py.'
    result['research_comparison']=research
    fitted,residual=fit_models(rows); forecasts=experimental(rows,fitted,residual)
    result['ensemble_research']={'protocol':PROTOCOL,'members':list(MEMBERS),'aggregate':aggregate(research['folds']),'forecasts':forecasts,'prospective':archive_and_score(a.archive,rows,forecasts,now),'note':'Experimental models trained on 2021–2024, calibrated on 2025, equal weights fixed. 2023–2025 retrospective comparison uses expanding training windows. Active forecasts come from nfl_model.py, not from these. Disagreement is range across member point forecasts, not uncertainty or confidence. No market data.'}
    from context import context, benchmark
    result['context_v08']={'games':context(rows,df),'historical_benchmarks':benchmark(rows,df),'note':'Historical closing reference lines are descriptive benchmarks only, not live prices. Quarterback history is prior team points when listed as starter, not individual efficiency. Schedule metadata may be missing or retrospective; not used in forecasts.'}
    from player_research import research as player_research
    result['player_research_v09']=player_research(rows,df,Path(a.cache))
    from context_research import research as context_research
    result['context_research_v11']=context_research(rows,df)
    from data_status import build_status
    result['data_status_v12']=build_status(result,root/'context_records.csv',now)
    write_json(a.output,result);print(json.dumps({'aggregate':result['ensemble_research']['aggregate'],'prospective':result['ensemble_research']['prospective']},indent=2));print('Saved',a.output,flush=True)
if __name__=='__main__':main()
