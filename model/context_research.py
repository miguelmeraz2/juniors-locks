"""V0.11: schedule context research; no live odds or inferred injury reports."""
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from compare import arrays, NAMES

ROOFS=('outdoors','dome','closed','open')
SURFACES=('grass','fieldturf','astroturf','matrixturf','sportturf','a_turf','turf')

def enrich(rows,df):
    lookup=df.set_index('game_id'); out=[]; details={}
    for r in rows:
        s=lookup.loc[r['game_id']]; roof=str(s.get('roof','')).lower(); surface=str(s.get('surface','')).lower()
        # Retractable roof position can be determined on game day: use venue class only.
        roofclass='retractable' if roof in ('open','closed') else roof if roof in ('outdoors','dome') else 'unknown'
        surfaceclass='grass' if surface=='grass' else 'synthetic' if surface in SURFACES else 'unknown'
        v=[float(roofclass==k) for k in ('outdoors','dome','retractable','unknown')]+[float(surfaceclass==k) for k in ('grass','synthetic','unknown')]
        # Recorded weather and starters are deliberately not model inputs.
        details[r['game_id']]={'venue_class':roofclass,'surface_class':surfaceclass,'weather_status':'No timestamped pregame forecast connected','injury_status':'No timestamped availability feed connected','starter_status':'Not independently verified'}
        out.append({**r,'x':list(r['x'])+v})
    return out,details

def fit(x,y,alpha,ix):
    model=make_pipeline(StandardScaler(),Ridge(alpha=alpha));model.fit(x[:,ix],y);return model

def evaluate(rows):
    completed=[r for r in rows if r['y'] is not None and r['season']>=2021]; reports=[]
    configs=[(a,c) for a in (10,100,300) for c in (False,True)]
    for year in (2024,2025,2026):
        tr=[r for r in completed if r['season']<year-2]; va=[r for r in completed if r['season']==year-2]; ca=[r for r in completed if r['season']==year-1]; te=[r for r in completed if r['season']==year]
        if min(map(len,(tr,va,ca,te)))<30:continue
        x,m,t=arrays(tr); xv,mv,tv=arrays(va); xc,mc,tc=arrays(ca); xt,mt,tt=arrays(te); mask=mt!=0
        for mode in ('baseline','venue','nested selection'):
            choices=[(a,c) for a,c in configs if mode=='nested selection' or c==(mode=='venue')]
            selected=[]; predictions=[]; residual=None
            for target,y,yv,yc in [('margin',m,mv,mc),('total',t,tv,tc)]:
                ranked=[]
                for a,c in choices:
                    ix=list(range(len(NAMES)+7 if c else len(NAMES))); model=fit(x,y,a,ix)
                    ranked.append((float(np.abs(model.predict(xv[:,ix])-yv).mean()),a,c,ix))
                _,a,c,ix=min(ranked,key=lambda z:z[0]); model=fit(np.concatenate([x,xv]),np.concatenate([y,yv]),a,ix)
                predictions.append(model.predict(xt[:,ix]));selected.append({'target':target,'alpha':a,'venue':c})
                if target=='margin':residual=yc-model.predict(xc[:,ix])
            pm,pt=predictions; samples=pm[:,None]+residual[None,:];p=((samples>0).sum(1)+.5*(samples==0).sum(1)+1)/(len(residual)+2)
            reports.append(dict(season=year,model=mode,games=len(te),non_tie_games=int(mask.sum()),margin_mae=float(abs(pm-mt).mean()),total_mae=float(abs(pt-tt).mean()),winner_accuracy=float(((pm[mask]>0)==(mt[mask]>0)).mean()) if mask.any() else None,brier=float(((p[mask]-(mt[mask]>0))**2).mean()) if mask.any() else None,selection=selected,training_games=len(tr),selection_games=len(va),calibration_games=len(ca)))
        print(f'V0.11 nested contextual evaluation: {year}',flush=True)
    return reports

def research(rows,df):
    extended,details=enrich(rows,df); folds=evaluate(extended)
    from ensemble import aggregate
    return dict(folds=folds,aggregate=aggregate(folds),games={r['game_id']:details[r['game_id']] for r in rows if r['y'] is None},note='Retrospective nested evaluation: training, selection, calibration and test seasons are disjoint. Venue and surface are schedule metadata and may be retrospective. No weather, injuries, confirmed starters or travel data enter the model. Existing rest features retained. All seasons previously explored; no fresh independent holdout or forecast promotion.')
