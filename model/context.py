"""Historical schedule context and descriptive forecast diagnostics; no live feed."""
from collections import defaultdict, deque
import numpy as np
import pandas as pd
from compare import arrays, candidates

def clean(v):
    return None if pd.isna(v) else str(v)

def context(rows, df):
    lookup={str(r.game_id):r for r in df.itertuples()}
    history=defaultdict(lambda:deque(maxlen=8)); output={}
    for date in sorted({r['date'] for r in rows}):
        pending=[]
        for r in (x for x in rows if x['date']==date):
            s=lookup[r['game_id']]; c={k:clean(getattr(s,k,None)) for k in ('stadium','roof','surface','home_qb_name','away_qb_name')}
            for side in ('home','away'):
                qb=clean(getattr(s,side+'_qb_id',None)); h=history[qb] if qb else []
                c[side+'_qb_prior_games']=len(h) if qb else None
                c[side+'_qb_prior_team_points']=float(np.mean(h)) if h else None
                if qb and r['y'] is not None:pending.append((qb,r['y'][0 if side=='home' else 1]))
            # Upcoming records can have missing or retrospectively populated metadata; never use as model features.
            output[r['game_id']]=c
        for qb,points in pending:history[qb].append(points)
    return output

def benchmark(rows, df):
    lookup=df.set_index('game_id'); reports=[]
    for year in (2023,2024,2025):
        tr=[r for r in rows if r['y'] is not None and 2021<=r['season']<year-1]
        te=[r for r in rows if r['y'] is not None and r['season']==year]
        if not tr or not te:continue
        x,m,t=arrays(tr);xt,mt,tt=arrays(te)
        models=[]
        for name in ('Ridge 10','Ridge 100','Random forest'):
            a,b=candidates()[name](),candidates()[name]();a.fit(x,m);b.fit(x,t);models.append((a.predict(xt),b.predict(xt)))
        pm,pt=np.mean(models,axis=0)
        for target,p,y,col in [('margin',pm,mt,'spread_line'),('total',pt,tt,'total_line')]:
            if col not in lookup:continue
            ref=pd.to_numeric(lookup.reindex([r['game_id'] for r in te])[col],errors='coerce').to_numpy(dtype=float);mask=np.isfinite(ref)
            if mask.any():reports.append(dict(season=year,target=target,games=int(mask.sum()),model_mae=float(np.abs(p[mask]-y[mask]).mean()),reference_mae=float(np.abs(ref[mask]-y[mask]).mean())))
    return reports
