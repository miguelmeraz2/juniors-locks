"""Historical-only season-held-out evaluation; no upcoming predictions."""
from collections import defaultdict
from itertools import groupby
import numpy as np
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge, LogisticRegression
from sklearn.ensemble import RandomForestRegressor, HistGradientBoostingRegressor
from sklearn.multioutput import MultiOutputRegressor

def features(games, return_state=False):
    hist=defaultdict(list); elo=defaultdict(lambda:1500.); rows=[]; lastyear=None
    for date, batch in groupby(sorted(games,key=lambda g:(g['date'],g['id'])),key=lambda g:g['date']):
        pending=[]
        for g in batch:
            y=g['season']; h,a=g['home_id'],g['away_id']; hp,ap=g['hp'],g['ap']
            if y!=lastyear:
                for t in list(elo): elo[t]=1500+.65*(elo[t]-1500)
                lastyear=y
            H=hist[y,h]; A=hist[y,a]; adj=0 if g['neutral'] else 55
            def vector(t,history):
                out=[]
                for w in (3,5,8):
                    z=history[-w:]; out.extend(np.mean([x[:4] for x in z],axis=0) if z else [0]*4)
                import datetime as dt
                rest=(dt.date.fromisoformat(date)-dt.date.fromisoformat(history[-1][4])).days if history else 14
                return out+[elo[t],min(rest,28),len(history)]
            if len(H)>=3 and len(A)>=3:
                x=vector(h,H)+vector(a,A)+[int(g['neutral']),int(g['home_conf']==g['away_conf'])]
                ph=(np.mean([z[0] for z in H[-5:]])+np.mean([z[1] for z in A[-5:]]))/2
                pa=(np.mean([z[0] for z in A[-5:]])+np.mean([z[1] for z in H[-5:]]))/2
                rows.append((y,date,x,[hp-ap,hp+ap],[ph-pa,ph+pa],g["id"]))  # v0.21.10: game id last, for line backtests
            prob=1/(1+10**((elo[a]-elo[h]-adj)/400)); delta=20*((hp>ap)+.5*(hp==ap)-prob)
            pending.append((h,a,delta,y,(hp,ap,float(hp>ap),elo[a],date),(ap,hp,float(ap>hp),elo[h],date)))
        for h,a,d,y,H,A in pending:
            elo[h]+=d; elo[a]-=d; hist[y,h].append(H); hist[y,a].append(A)
    if return_state: return rows,hist,elo,lastyear
    return rows

def evaluate(games):
    rows=features(games); folds=[]
    for year in sorted({r[0] for r in rows})[1:]:
        past=[r for r in rows if r[0]<year]; test=[r for r in rows if r[0]==year]
        if len(past)<100 or not test: continue
        cutoff=past[int(.8*len(past))][1]; train=[r for r in past if r[1]<cutoff]; cal=[r for r in past if r[1]>=cutoff]
        if not train or len(cal)<10: continue
        X=lambda rr: np.asarray([r[2] for r in rr],float)
        Y=lambda rr: np.asarray([r[3] for r in rr],float)
        yt=Y(test); yc=Y(cal); xt=X(test); xc=X(cal)
        preds={'Rolling 5-game':(np.array([r[4] for r in cal]),np.array([r[4] for r in test]))}
        models={'Ridge 100':make_pipeline(StandardScaler(),Ridge(alpha=100)), 'Random forest':RandomForestRegressor(n_estimators=100,min_samples_leaf=12,random_state=42,n_jobs=2),'Gradient boosting':MultiOutputRegressor(HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=15,l2_regularization=5,random_state=42))}
        for name,m in models.items():
            m.fit(X(train),Y(train)); preds[name]=(m.predict(xc),m.predict(xt))
        preds['Equal ensemble']=tuple(np.mean([preds[k][i] for k in models],axis=0) for i in (0,1))
        for name,(pc,pt) in preds.items():
            if len(np.unique(yc[:,0]>0))==2:
                p=LogisticRegression().fit(pc[:,0:1],yc[:,0]>0).predict_proba(pt[:,0:1])[:,1]
            else: p=np.full(len(test),np.mean(yc[:,0]>0))
            e=pt-yt; folds.append(dict(season=year,model=name,games=len(test),train_games=len(train),calibration_games=len(cal),score_mae=float(np.mean((abs(e[:,0]+e[:,1])+abs(e[:,1]-e[:,0]))/4)),margin_mae=float(np.mean(abs(e[:,0]))),total_mae=float(np.mean(abs(e[:,1]))),winner_accuracy=float(np.mean((p>=.5)==(yt[:,0]>0))),brier=float(np.mean((p-(yt[:,0]>0))**2))))
    aggregate=[]
    for name in dict.fromkeys(r['model'] for r in folds):
        z=[r for r in folds if r['model']==name]; n=sum(r['games'] for r in z); aggregate.append(dict(model=name,games=n,**{k:sum(r[k]*r['games'] for r in z)/n for k in ('score_mae','margin_mae','total_mae','winner_accuracy','brier')}))
    return dict(folds=folds,aggregate=aggregate,features=32,note='Historical only. Earlier seasons train; final 20% by date calibrates. Same-season rolling 3/5/8 scoring, win fraction and opponent pregame Elo; Elo shrinks at season boundaries. Neutral venues have no Elo home adjustment. No EPA, player availability or independent prospective test.')


def forecast_state(games):
    """Export fixed Ridge margin/total model and strictly observed team state."""
    rows,hist,elo,year=features(games,return_state=True)
    if len(rows)<500: return None
    dates=np.array([r[1] for r in rows]); X=np.asarray([r[2] for r in rows],float); Y=np.asarray([r[3] for r in rows],float)
    cutoff=dates[int(.8*len(rows))]; train=dates<cutoff; cal=~train
    if train.sum()<300 or cal.sum()<100: return None
    model=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(X[train],Y[train]); cp=model.predict(X[cal]); wins=Y[cal,0]>0
    if len(set(wins))<2: return None
    lr=LogisticRegression().fit(cp[:,0:1],wins); scaler,ridge=model.steps[0][1],model.steps[1][1]
    names={}
    for g in sorted(games,key=lambda g:(g['date'],g['id'])):
        if g['season']==year:
            for side in ('home','away'): names[g[side+'_id']]=(g[side],g[side+'_conf'])
    states=[]
    for tid,(name,conf) in names.items():
        h=hist[year,tid]
        if len(h)<3: continue
        vec=np.concatenate([np.mean([x[:4] for x in h[-w:]],axis=0) for w in (3,5,8)]).tolist()+[float(elo[tid])]
        states.append(dict(team=name,team_id=str(tid),conference=conf,features=vec,games=len(h),last_date=h[-1][4]))
    return dict(margin_residual_q80=np.quantile(Y[cal,0]-cp[:,0],[.1,.9]).tolist(),total_residual_q80=np.quantile(Y[cal,1]-cp[:,1],[.1,.9]).tolist(),model='NCAAF Ridge 100',season=year,train_games=int(train.sum()),calibration_games=int(cal.sum()),calibration_start=str(cutoff),mean=scaler.mean_.tolist(),scale=scaler.scale_.tolist(),coef=ridge.coef_.tolist(),intercept=ridge.intercept_.tolist(),logit_coef=float(lr.coef_[0,0]),logit_intercept=float(lr.intercept_[0]),teams=states,note='Experimental forecasts using completed regular-season FBS games only; neutral-site indicator included. Rest is measured from last observed FBS game. No future intervening games, injuries, roster changes or independent prospective validation. Postseason excluded.')
