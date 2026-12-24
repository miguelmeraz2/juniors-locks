"""Research-only next recorded appearance forecasting; no game/market matching."""
import argparse,json,math
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
ROOT=Path(__file__).resolve().parent
METRICS=['passing_yards','rushing_yards','receiving_yards','receptions']
def finite(x): return isinstance(x,(int,float)) and math.isfinite(x)
def features(h,k):
    v=[r[k] for r in h if finite(r.get(k))]
    if len(v)<5:return None
    return [np.mean(v[-n:]) for n in (3,5,10)]+[np.std(v[-5:]),v[-1],min(len(v),30)]
def build(data):
    rows={k:[] for k in METRICS}; latest={k:[] for k in METRICS}
    for p in data['players']:
        logs=sorted(p['logs'],key=lambda r:(r['season'],r['week']))
        if len({(r['season'],r['week']) for r in logs})!=len(logs):raise ValueError('Duplicate player week')
        for k in METRICS:
            h=[]; season=None
            for r in logs:
                if r['season']!=season:h=[];season=r['season']
                x=features(h,k)
                if x is not None and finite(r.get(k)):rows[k].append((season,x,r[k],p.get('position')))
                h.append(r)
            # Same-season inputs only, no roster or next-game eligibility assertion.
            x=features(h,k)
            if x is not None and season==max(c['season'] for c in data['coverage']):latest[k].append((p,x,logs[-1]))
    seasons=sorted(c['season'] for c in data['coverage']); evaluation=[]; profiles=[]
    for k in METRICS:
        a=rows[k]; errors=[]; base=[]; folds=[]; tight=[]
        for y in seasons[1:]:
            train=[r for r in a if r[0]<y];test=[r for r in a if r[0]==y]
            if not train or not test:continue
            m=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit([r[1] for r in train],[r[2] for r in train]);pred=m.predict([r[1] for r in test]);actual=np.array([r[2] for r in test]);e=np.abs(pred-actual);b=np.abs(np.array([r[1][1] for r in test])-actual);tight.extend((float(u),float(v)) for r,u,v in zip(test,e,b) if r[3]=='TE');errors.extend(e.tolist());base.extend(b.tolist());folds.append(dict(season=y,n=len(test),mae=float(e.mean()),baseline_mae=float(b.mean())))
        if not errors:continue
        evaluation.append(dict(metric=k,n=len(errors),mae=float(np.mean(errors)),baseline_mae=float(np.mean(base)),folds=folds,**({'tight_ends':dict(n=len(tight),mae=float(np.mean([u for u,_ in tight])),baseline_mae=float(np.mean([v for _,v in tight])))} if tight else {})))
        m=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit([r[1] for r in a],[r[2] for r in a]);
        for p,x,last in latest[k]:
            profiles.append(dict(id=p['id'],name=p['name'],team=p['team'],metric=k,season=last['season'],week=last['week'],estimate=float(m.predict([x])[0]),last5=float(x[1])))
    return dict(generated_at=datetime.now(timezone.utc).isoformat(),source_generated_at=data.get('generated_at'),coverage=data['coverage'],evaluation=evaluation,profiles=profiles,note='Conditional next recorded appearance in same season, not a scheduled game projection. All offensive positions pooled; zero statistics retained. No injury, opponent, roster or availability inputs. Historical season-forward evaluation; no independent prospective validation.')
def with_yards(d,yards):
    """This week's projections from nfl_yards.py replace the box-score-only ones.

    Tight end receptions are the exception: the new model did not clearly beat this file's estimate, so they
    keep it. Only tight ends on an active roster this week are listed, taken from the receiving-yards list."""
    if not yards or not yards.get('week'):return d
    if yards['season']!=max(c['season'] for c in d['coverage']):return d
    new={k:m['players'] for k,m in yards['models'].items() if m['players']}
    week=[dict(id=x['id'],name=x['name'],position=x.get('position'),team=x['team'],opponent=x['opponent'],metric=k,season=x['last_season'],week=x['last_week'],estimate=x['estimate'],last5=x['last5']) for k,v in new.items() for x in v]
    ends={x['id']:x for x in week if x['metric']=='receiving_yards' and x['position']=='TE'} if 'receptions' in new else {}
    kept=[dict(p,position='TE',team=ends[p['id']]['team'],opponent=ends[p['id']]['opponent'],estimate=max(p['estimate'],0.0)) for p in d['profiles'] if p['metric']=='receptions' and p['id'] in ends]
    d['profiles']=[p for p in d['profiles'] if p['metric'] not in new]+week+kept
    evaluation=[]
    for old in d['evaluation']:
        k=old['metric'];rows=[e for e in yards['evaluation'] if e['metric']==k] if k in new else []
        evaluation+=rows or [old]
        if rows and k=='receptions' and old.get('tight_ends'):evaluation.append(dict(metric=k,group='TE',**old['tight_ends']))
    d['evaluation']=evaluation
    d['upcoming']=dict(season=yards['season'],week=yards['week'],data_through=yards.get('data_through'),metrics=sorted(new),note=yards['note'])
    if set(METRICS)<=set(new):d['note']=yards['note']+' Tight end receptions use recent box scores only.'
    return d
def main():
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,default=ROOT/'nfl_players_results.json');p.add_argument('--output',type=Path,default=ROOT/'nfl_player_forecast_results.json');p.add_argument('--offline',action='store_true',help='accepted for refresh_all; no downloads');a=p.parse_args();d=build(json.loads(a.input.read_text()));y=ROOT/'nfl_yards_results.json';d=with_yards(d,json.loads(y.read_text()) if y.exists() else None);tmp=a.output.with_suffix('.tmp');tmp.write_text(json.dumps(d,allow_nan=False));tmp.replace(a.output);print('Saved',a.output);print(json.dumps(d['evaluation'],indent=2))
if __name__=='__main__':main()
