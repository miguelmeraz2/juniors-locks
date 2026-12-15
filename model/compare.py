"""Retrospective NFL score-model research; no market data or wagering recommendations."""
import argparse,json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor, HistGradientBoostingRegressor, VotingRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.inspection import permutation_importance
from nfl import features, URL, run
from advanced import load

BASE_NAMES=['points_for','points_against','relative_offense','relative_defense','opponent_elo','games','rest','elo','recent_margin']
EFF_NAMES=['off_epa','def_epa_allowed','off_success','def_success_allowed','dropback_epa','redzone_epa','efficiency_games']
NAMES=[f'{s}_{n}' for s in ('home','away') for n in BASE_NAMES]+['home_field']+[f'{s}_{n}' for s in ('home','away') for n in EFF_NAMES]

def candidates():
    models = {'Ridge 10':lambda:make_pipeline(StandardScaler(),Ridge(alpha=10)), 'Ridge 1':lambda:make_pipeline(StandardScaler(),Ridge(alpha=1)), 'Ridge 100':lambda:make_pipeline(StandardScaler(),Ridge(alpha=100)), 'Random forest':lambda:RandomForestRegressor(n_estimators=100,min_samples_leaf=12,max_features=.8,random_state=42,n_jobs=2), 'Gradient boosting':lambda:HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=8,l2_regularization=5,random_state=42)}

    models['Equal-weight ensemble'] = lambda: VotingRegressor([(str(i), models[name]()) for i,name in enumerate(('Ridge 10','Ridge 100','Random forest'))])
    return models

def arrays(rows):
    x=np.array([r['x'] for r in rows]); y=np.array([r['y'] for r in rows]);return x,y[:,0]-y[:,1],y.sum(1)

def compare(rows, years=(2023,2024,2025)):
    completed=[r for r in rows if r['y'] is not None and r['season']>=2021]; reports=[]; imp=[]
    for year in years:
        tr=[r for r in completed if r['season']<year-1];ca=[r for r in completed if r['season']==year-1];te=[r for r in completed if r['season']==year]
        if min(map(len,(tr,ca,te)))<30:continue
        x,m,t=arrays(tr);xc,mc,tc=arrays(ca);xt,mt,tt=arrays(te)
        for name,factory in candidates().items():
            mm,tm=factory(),factory();mm.fit(x,m);tm.fit(x,t)
            pm,pt=mm.predict(xt),tm.predict(xt);res=mc-mm.predict(xc); samples=pm[:,None]+res[None,:];prob=(np.sum(samples>0,axis=1)+.5*np.sum(samples==0,axis=1)+1)/(len(res)+2); mask=mt!=0
            reports.append(dict(season=year,model=name,games=len(te),non_tie_games=int(mask.sum()),training_games=len(tr),calibration_games=len(ca),margin_mae=float(np.abs(pm-mt).mean()),total_mae=float(np.abs(pt-tt).mean()),winner_accuracy=float(np.mean((pm[mask]>0)==(mt[mask]>0))) if mask.any() else None,brier=float(np.mean((prob[mask]-(mt[mask]>0))**2)) if mask.any() else None))
            if name=='Ridge 10':
                for target,model,actual in [('margin',mm,mt),('total',tm,tt)]:
                    vals=permutation_importance(model,xt,actual,scoring='neg_mean_absolute_error',n_repeats=4,random_state=42).importances_mean
                    imp.extend(dict(season=year,target=target,feature=n,mae_increase=float(v)) for n,v in zip(NAMES,vals))
        print(f'Completed retrospective evaluation: {year}',flush=True)
    if not reports:raise ValueError('No eligible historical evaluation windows')
    return {'folds':reports,'importance':imp,'note':'Development comparisons only; no independent future holdout. Models fit separately for margin and total. Permutation importance uses held-out seasons and is not causal. Existing forecast engine unchanged.'}

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--csv',default=URL);ap.add_argument('--cache',default=str(Path(__file__).with_name('cache')));ap.add_argument('--output',default=str(Path(__file__).with_name('nfl_results.json')));a=ap.parse_args()
    df=pd.read_csv(a.csv);df['gameday']=pd.to_datetime(df.gameday,errors='raise');df=df[(df.game_type=='REG')&(df.season>=2019)].drop_duplicates('game_id');years=sorted(df.loc[df.home_score.notna(),'season'].unique().astype(int).tolist());adv=load(years,Path(a.cache));rows=features(df,adv);result=run(df,adv);result['research_comparison']=compare(rows);result['previous_model']=run(df)['model'];result['source']=a.csv;Path(a.output).write_text(json.dumps(result,indent=2,allow_nan=False));print('Saved',a.output)
