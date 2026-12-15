"""Fixed-grid retrospective feature ablation. No live selections or forecast changes."""
import numpy as np
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from compare import NAMES, arrays

GROUPS={'offense':list(range(0,6))+[12], 'defense':list(range(6,12)), 'qb':list(range(13,18))}
SETS={'baseline':(), 'offense':('offense',), 'defense':('defense',), 'qb':('qb',), 'offense+defense':('offense','defense'), 'offense+qb':('offense','qb'), 'defense+qb':('defense','qb'), 'all':tuple(GROUPS)}

def indices(groups):
    return list(range(33))+[33+side*18+i for side in range(2) for g in groups for i in GROUPS[g]]

def evaluate(variants):
    from player_research import TEAM,QB
    names=NAMES+[f'{side}_{k}' for side in ('home','away') for k in TEAM+['team_history_count']+QB+['qb_history_count']]
    folds=[]; correlations=[]
    for year in (2023,2024,2025,2026):
        for window,rows in variants.items():
            tr=[r for r in rows if r['y'] is not None and 2021<=r['season']<year-1]; ca=[r for r in rows if r['y'] is not None and r['season']==year-1]; te=[r for r in rows if r['y'] is not None and r['season']==year]
            if min(map(len,(tr,ca,te)))<30:continue
            x,m,t=arrays(tr); xc,mc,_=arrays(ca); xt,mt,tt=arrays(te); mask=mt!=0
            if x.shape[1]!=69 or not np.isfinite(x).all():raise ValueError('Expected 69 finite training features')
            if window=='8 games':
                with np.errstate(invalid='ignore',divide='ignore'): c=np.corrcoef(x,rowvar=False)
                pairs=sorted([(abs(c[i,j]),i,j) for i in range(69) for j in range(i+1,69) if np.isfinite(c[i,j]) and j>=33],reverse=True)[:12]
                correlations.extend(dict(season=year,feature_a=names[i],feature_b=names[j],correlation=float(c[i,j])) for _,i,j in pairs)
            for label,groups in SETS.items():
                if not groups and window!='8 games':continue
                ix=indices(groups)
                for alpha in (10,100,300):
                    a,b=[make_pipeline(StandardScaler(),Ridge(alpha=alpha)) for _ in range(2)]
                    a.fit(x[:,ix],m);b.fit(x[:,ix],t)
                    pm,pt=a.predict(xt[:,ix]),b.predict(xt[:,ix]);res=mc-a.predict(xc[:,ix]);samples=pm[:,None]+res[None,:];p=((samples>0).sum(1)+.5*(samples==0).sum(1)+1)/(len(res)+2)
                    folds.append(dict(season=year,model=f'{label} / {window} / alpha {alpha}',group=label,window=window,alpha=alpha,features=len(ix),games=len(te),non_tie_games=int(mask.sum()),margin_mae=float(abs(pm-mt).mean()),total_mae=float(abs(pt-tt).mean()),winner_accuracy=float(((pm[mask]>0)==(mt[mask]>0)).mean()) if mask.any() else None,brier=float(((p[mask]-(mt[mask]>0))**2).mean()) if mask.any() else None))
        print(f'V0.10 feature evaluation: {year}',flush=True)
    from ensemble import aggregate
    summary=aggregate(folds)
    return dict(folds=folds,aggregate=summary,correlations=correlations,note='Fixed-grid exploratory comparisons, not independent validation. All 2023–2026 results are development data. Separate margin and total fits; no automatic model promotion. Window changes apply only to the 36 added features. QB is last listed starter proxy. Correlations use training data only and are not causal.')
