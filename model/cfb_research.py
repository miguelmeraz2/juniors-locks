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


# v0.21.46: the published model adds opponent-adjusted scoring ratings to the 32 columns above. Games against
# FCS teams count, with every FCS team treated as one opponent. This was the best single addition in our tests.
REST_CAP=14; WINDOW=4; ALPHA=100
def scoring_ratings(played,teams,when):
    """{team id: (offence, defence)} in points against an average FBS schedule, from games before week `when`."""
    from walkforward import ratings
    index={t:i for i,t in enumerate(teams)}; fcs=len(teams); rows=[]
    for g in played:
        h=index.get(g['home_id'],fcs) if g['home_fbs'] else fcs; a=index.get(g['away_id'],fcs) if g['away_fbs'] else fcs; n=0 if g['neutral'] else 1
        rows+=[(g['week'],h,a,n,g['hp']),(g['week'],a,h,-n,g['ap'])]
    rows=np.array(rows,float); out={}
    for w in when:
        fit=ratings(rows,len(teams)+1,w,half_life=10,span=44,shrink=2)
        out[w]={t:(float(fit[0][i]),float(fit[1][i])) for t,i in index.items()} if fit else {}
    return out

def with_weeks(played,first):
    """Adds a running week number: 28 for each season, weeks counted from the season's first game."""
    start={}
    for g in played: start[g['season']]=min(start.get(g['season'],g['date']),g['date'])
    day=lambda d:__import__('datetime').date.fromisoformat(d)
    return [dict(g,week=(g['season']-first)*28+(day(g['date'])-day(start[g['season']])).days//7) for g in played]

def walk_forward(games,played):
    """Every game forecast by a model refitted for its week: (rows of features(), X, Y, predictions, week numbers, ratings input)."""
    from walkforward import walk
    import pandas as pd
    first=min(g['season'] for g in games); played=with_weeks(played,first); week={g['id']:g['week'] for g in played}
    rows=[r for r in features(games) if r[5] in week]
    if len(rows)<500: return None
    by={g['id']:g for g in games}; teams=sorted({g[s] for g in games for s in ('home_id','away_id')}); block=np.array([week[r[5]] for r in rows])
    rated=scoring_ratings(played,teams,sorted(set(block.tolist())))
    none=(0.,0.)
    X=np.array([list(r[2])+[*rated[w].get(by[r[5]]['home_id'],none),*rated[w].get(by[r[5]]['away_id'],none)] for r,w in zip(rows,block)],float)
    Y=np.array([r[3] for r in rows],float); day=pd.to_datetime([r[1] for r in rows]).to_numpy().astype('datetime64[D]').astype(int); season=np.array([r[0] for r in rows])
    return rows,X,Y,walk(X,Y,day,season,block,ALPHA,WINDOW,first+1),season,teams,played

def forecast_state(games,played):
    """Export the fitted model and each team's current numbers. Win chances come from its week-by-week forecasts of past games."""
    from walkforward import logistic, ridge_fit
    w=walk_forward(games,played)
    if w is None: return None
    rows,X,Y,P,season,teams,played=w; year=int(season.max()); _,hist,elo,_=features(games,return_state=True)
    ok=np.isfinite(P[:,0]); train=season>=year-WINDOW; wins=Y[ok,0]>0
    if train.sum()<300 or ok.sum()<100 or len(set(wins))<2: return None
    mean,scale,coef,intercept=ridge_fit(X[train],Y[train],ALPHA); b,a=logistic(P[ok,0],wins.astype(float))
    now=max(g['week'] for g in played)+1; rated=scoring_ratings(played,teams,[now])[now]; names={}
    for g in sorted(games,key=lambda g:(g['date'],g['id'])):
        if g['season']==year:
            for side in ('home','away'): names[g[side+'_id']]=(g[side],g[side+'_conf'])
    states=[]
    for tid,(name,conf) in names.items():
        h=hist[year,tid]
        if len(h)<3: continue
        vec=np.concatenate([np.mean([x[:4] for x in h[-n:]],axis=0) for n in (3,5,8)]).tolist()+[float(elo[tid])]
        states.append(dict(team=name,team_id=str(tid),conference=conf,features=vec,ratings=list(rated[tid]),games=len(h),last_date=h[-1][4]))
    miss=Y[ok]-P[ok]
    return dict(margin_residual_q80=np.quantile(miss[:,0],[.1,.9]).tolist(),total_residual_q80=np.quantile(miss[:,1],[.1,.9]).tolist(),model='NCAAF v0.3 scoring ratings',season=year,
        train_games=int(train.sum()),calibration_games=int(ok.sum()),calibration_start=min(r[1] for r,k in zip(rows,ok) if k),mean=mean.tolist(),scale=scale.tolist(),coef=coef.T.tolist(),intercept=intercept.tolist(),
        logit_coef=a,logit_intercept=b,teams=states,note='Trained on completed regular-season FBS games of the last four seasons and this one. The scoring ratings also count games against FCS teams. Rest is measured from the last FBS game. No injuries, opt-outs or transfers. Bowl games are forecast from regular-season numbers.')
