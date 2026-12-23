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
                if x is not None and finite(r.get(k)):rows[k].append((season,x,r[k]))
                h.append(r)
            # Same-season inputs only, no roster or next-game eligibility assertion.
            x=features(h,k)
            if x is not None and season==max(c['season'] for c in data['coverage']):latest[k].append((p,x,logs[-1]))
    seasons=sorted(c['season'] for c in data['coverage']); evaluation=[]; profiles=[]
    for k in METRICS:
        a=rows[k]; errors=[]; base=[]; folds=[]
        for y in seasons[1:]:
            train=[r for r in a if r[0]<y];test=[r for r in a if r[0]==y]
            if not train or not test:continue
            m=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit([r[1] for r in train],[r[2] for r in train]);pred=m.predict([r[1] for r in test]);actual=np.array([r[2] for r in test]);e=np.abs(pred-actual);b=np.abs(np.array([r[1][1] for r in test])-actual);errors.extend(e.tolist());base.extend(b.tolist());folds.append(dict(season=y,n=len(test),mae=float(e.mean()),baseline_mae=float(b.mean())))
        if not errors:continue
        evaluation.append(dict(metric=k,n=len(errors),mae=float(np.mean(errors)),baseline_mae=float(np.mean(base)),folds=folds))
        m=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit([r[1] for r in a],[r[2] for r in a]);
        for p,x,last in latest[k]:
            profiles.append(dict(id=p['id'],name=p['name'],team=p['team'],metric=k,season=last['season'],week=last['week'],estimate=float(m.predict([x])[0]),last5=float(x[1])))
    return dict(generated_at=datetime.now(timezone.utc).isoformat(),source_generated_at=data.get('generated_at'),coverage=data['coverage'],evaluation=evaluation,profiles=profiles,note='Conditional next recorded appearance in same season, not a scheduled game projection. All offensive positions pooled; zero statistics retained. No injury, opponent, roster or availability inputs. Historical season-forward evaluation; no independent prospective validation.')
def with_yards(d,yards):
    """v0.21.34: this week's rushing and passing projections from nfl_yards.py replace the box-score-only ones."""
    if not yards or not yards.get('week'):return d
    if yards['season']!=max(c['season'] for c in d['coverage']):return d
    new={k:m['players'] for k,m in yards['models'].items() if m['players']}
    d['profiles']=[p for p in d['profiles'] if p['metric'] not in new]+[dict(id=x['id'],name=x['name'],team=x['team'],opponent=x['opponent'],metric=k,season=x['last_season'],week=x['last_week'],estimate=x['estimate'],last5=x['last5']) for k,v in new.items() for x in v]
    d['evaluation']=[next((e for e in yards['evaluation'] if e['metric']==x['metric']),x) if x['metric'] in new else x for x in d['evaluation']]
    d['upcoming']=dict(season=yards['season'],week=yards['week'],metrics=sorted(new),note=yards['note'])
    return d
def main():
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,default=ROOT/'nfl_players_results.json');p.add_argument('--output',type=Path,default=ROOT/'nfl_player_forecast_results.json');p.add_argument('--offline',action='store_true',help='accepted for refresh_all; no downloads');a=p.parse_args();d=build(json.loads(a.input.read_text()));y=ROOT/'nfl_yards_results.json';d=with_yards(d,json.loads(y.read_text()) if y.exists() else None);tmp=a.output.with_suffix('.tmp');tmp.write_text(json.dumps(d,allow_nan=False));tmp.replace(a.output);print('Saved',a.output);print(json.dumps(d['evaluation'],indent=2))
if __name__=='__main__':main()
