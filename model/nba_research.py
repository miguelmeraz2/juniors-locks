"""Retrospective completed-game evaluation only. No upcoming forecasts."""
from collections import defaultdict
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge, LogisticRegression
from sklearn.ensemble import RandomForestRegressor, HistGradientBoostingRegressor

KEYS=['points','allowed','possessions','off_rating','def_rating','efg','ts','turnover_rate','oreb_rate']

def features(p, return_state=False):
    hist=defaultdict(list); elo=defaultdict(lambda:1500.); last={}; rows=[]
    for date,day in p.groupby('date',sort=True):
        updates=[]
        for gid,g in day.groupby('game_id'):
            if len(g)!=2: continue
            known=g.home.eq(True).sum()==1
            g=g.sort_values('team_id')
            a,b=list(g.itertuples(index=False))
            if known and b.home==True: a,b=b,a
            ids=[a.team_id,b.team_id]
            if known and min(len(hist[i]) for i in ids)>=5:
                x=[]
                for i in ids:
                    for w in (5,10,20):
                        x.extend(np.mean(hist[i][-w:],axis=0))
                    x.extend([elo[i], min(14,(date-last[i]).days),float((date-last[i]).days==1)])
                rows.append((date,int(date.year if date.month>=10 else date.year-1),x,[a.points,b.points]))
            delta=elo[ids[0]]-elo[ids[1]]+(65 if known else 0)
            prob=1/(1+10**(-delta/400)); change=20*(float(a.points>b.points)-prob)
            updates.append((a,b,change))
        for a,b,change in updates:
            elo[a.team_id]+=change;elo[b.team_id]-=change
            for t in (a,b):
                hist[t.team_id].append([getattr(t,k) for k in KEYS]);last[t.team_id]=date
    return (rows, hist, elo, last) if return_state else rows

def evaluate(p):
    rows=features(p)
    if not rows:return {'folds':[],'note':'Insufficient history'}
    years=np.array([r[1] for r in rows]); dates=np.array([r[0] for r in rows]); X=np.array([r[2] for r in rows]); Y=np.array([r[3] for r in rows]); folds=[]; accum=defaultdict(list)
    for year in sorted(set(years))[1:]:
        prev=np.where(years<year)[0]; test=np.where(years==year)[0]
        if len(prev)<300 or len(test)<30:continue
        cutoff=dates[prev[int(len(prev)*.8)]]; train=prev[dates[prev]<cutoff]; cal=prev[dates[prev]>=cutoff]
        if len(train)<100 or len(cal)<50:continue
        models={'League mean':None,'Ridge 100':make_pipeline(StandardScaler(),Ridge(alpha=100)), 'Random forest':RandomForestRegressor(n_estimators=100,min_samples_leaf=15,random_state=14,n_jobs=2),'Gradient boosting':HistGradientBoostingRegressor(max_iter=100,l2_regularization=10,random_state=14)}
        preds={}; cps={}
        for name,m in models.items():
            if m is None:
                cp=np.tile(Y[train].mean(axis=0),(len(cal),1)); pred=np.tile(Y[train].mean(axis=0),(len(test),1))
            elif name=='Gradient boosting':
                from sklearn.base import clone
                mm=[clone(m).fit(X[train],Y[train,j]) for j in range(2)];cp=np.column_stack([z.predict(X[cal]) for z in mm]);pred=np.column_stack([z.predict(X[test]) for z in mm])
            else:
                m.fit(X[train],Y[train]);cp=m.predict(X[cal]);pred=m.predict(X[test])
            preds[name]=pred;cps[name]=cp
        names=['Ridge 100','Random forest','Gradient boosting'];preds['Equal ensemble']=np.mean([preds[n] for n in names],axis=0);cps['Equal ensemble']=np.mean([cps[n] for n in names],axis=0)
        for name,pred in preds.items():
            actual=Y[test]; margin=pred[:,0]-pred[:,1]; cm=cps[name][:,0]-cps[name][:,1]; win=actual[:,0]>actual[:,1];cw=Y[cal,0]>Y[cal,1]
            if len(set(cw))>1 and np.std(cm)>1e-8:
                prob=LogisticRegression().fit(cm.reshape(-1,1),cw).predict_proba(margin.reshape(-1,1))[:,1]
            else:prob=np.full(len(test),cw.mean())
            errors=np.column_stack([np.abs(pred-actual).mean(axis=1),np.abs(margin-(actual[:,0]-actual[:,1])),np.abs(pred.sum(axis=1)-actual.sum(axis=1)),((prob>=.5)==win).astype(float),(prob-win)**2]);accum[name].append(errors)
            folds.append(dict(season=f'{year}-{(year+1)%100:02d}',model=name,games=len(test),train_games=len(train),calibration_games=len(cal),**dict(zip(['score_mae','margin_mae','total_mae','winner_accuracy','brier'],map(float,errors.mean(axis=0))))))
    aggregate=[]
    for name,parts in accum.items():
        e=np.concatenate(parts);aggregate.append(dict(model=name,games=len(e),**dict(zip(['score_mae','margin_mae','total_mae','winner_accuracy','brier'],map(float,e.mean(axis=0))))))
    return dict(folds=folds,aggregate=aggregate,features=60,note='Historical regular-season evaluation only. Strictly prior-date rolling features and Elo; fixed models trained on earlier seasons, final 20% of earlier games reserved by date for calibration. Unclassified venues excluded from evaluation but retained in history. No independent prospective test or upcoming forecasts. Elo uses no home adjustment for unclassified venues. Rest is calendar-day gap; rolling windows may span seasons.')


def forecast_state(p):
    """Fixed Ridge score model; latest observed history, not simulated future games."""
    rows,hist,elo,last=features(p,return_state=True)
    if len(rows)<500: return None
    dates=np.array([r[0] for r in rows]); X=np.array([r[2] for r in rows]); Y=np.array([r[3] for r in rows]); cutoff=dates[int(len(rows)*.8)]
    train=dates<cutoff; cal=~train
    if train.sum()<300 or cal.sum()<100:return None
    model=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(X[train],Y[train])
    cp=model.predict(X[cal]); margins=cp[:,0]-cp[:,1]; wins=Y[cal,0]>Y[cal,1]
    if len(set(wins))<2:return None
    lr=LogisticRegression().fit(margins.reshape(-1,1),wins)
    scaler,ridge=model.steps[0][1],model.steps[1][1]
    states=[]
    for tid,g in p.groupby('team_id'):
        if len(hist[tid])<5:continue
        vec=np.concatenate([np.mean(hist[tid][-w:],axis=0) for w in (5,10,20)]).tolist()+[float(elo[tid])]
        states.append(dict(team=g.iloc[-1].team,team_id=str(tid),features=vec,last_date=last[tid].strftime('%Y-%m-%d')))
    return dict(margin_residual_q80=np.quantile(Y[cal,0]-Y[cal,1]-(cp[:,0]-cp[:,1]),[.1,.9]).tolist(),total_residual_q80=np.quantile(Y[cal].sum(axis=1)-cp.sum(axis=1),[.1,.9]).tolist(),model='NBA Ridge 100',train_games=int(train.sum()),calibration_games=int(cal.sum()),calibration_start=pd.Timestamp(cutoff).strftime('%Y-%m-%d'),mean=scaler.mean_.tolist(),scale=scaler.scale_.tolist(),coef=ridge.coef_.tolist(),intercept=ridge.intercept_.tolist(),logit_coef=float(lr.coef_[0,0]),logit_intercept=float(lr.intercept_[0]),teams=states,note='Experimental score forecasts. Rest uses days since last observed game, no future intervening games, injuries or roster changes. Calibration is not independent prospective validation.')
