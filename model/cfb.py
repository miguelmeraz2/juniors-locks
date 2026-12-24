"""Completed FBS-vs-FBS games, descriptive summaries and retrospective reference."""
import argparse, collections, datetime as dt, getpass, json, os, pathlib, statistics as st, cfbd
ROOT=pathlib.Path(__file__).resolve().parent
YEARS=range(2022,2027)
def atomic(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)); tmp.replace(path)
def normalize(raw,year):
    if not isinstance(raw,list): raise ValueError('Expected a list of games')
    games={}
    for r in raw:
        if r.get('season')!=year or r.get('seasonType')!='regular' or r.get('completed') is not True: continue
        if r.get('homeClassification')!='fbs' or r.get('awayClassification')!='fbs': continue
        h,a=r.get('homePoints'),r.get('awayPoints')
        if type(h)!=int or type(a)!=int or min(h,a)<0: raise ValueError('Invalid completed score')
        if not isinstance(r.get('neutralSite'),bool): raise ValueError('Missing venue status')
        day=dt.datetime.fromisoformat(r['startDate'].replace('Z','+00:00')).date().isoformat()
        if day>dt.datetime.now(dt.timezone.utc).date().isoformat(): raise ValueError('Future completed game')
        g=dict(id=r['id'],date=day,season=year,home=str(r['homeTeam']),away=str(r['awayTeam']),home_id=r['homeId'],away_id=r['awayId'],home_conf=r.get('homeConference'),away_conf=r.get('awayConference'),hp=h,ap=a,neutral=r['neutralSite'])
        if g['home_id']==g['away_id']: raise ValueError('Same team twice')
        if g['id'] in games and games[g['id']]!=g: raise ValueError('Conflicting duplicate game')
        games[g['id']]=g
    if not games: raise ValueError(f'No completed FBS games for {year}')
    return sorted(games.values(),key=lambda g:(g['date'],g['id']))
def every_game(raw,year):
    """Finished regular-season games of FBS teams, games against FCS teams included. Only the scoring ratings use these."""
    out={}
    for r in raw:
        if r.get('season')!=year or r.get('seasonType')!='regular' or r.get('completed') is not True: continue
        if 'fbs' not in (r.get('homeClassification'),r.get('awayClassification')): continue
        h,a=r.get('homePoints'),r.get('awayPoints')
        if type(h)!=int or type(a)!=int: continue
        day=dt.datetime.fromisoformat(r['startDate'].replace('Z','+00:00')).date().isoformat()
        out[r['id']]=dict(id=r['id'],date=day,season=year,home_id=r['homeId'],away_id=r['awayId'],hp=h,ap=a,neutral=bool(r.get('neutralSite')),
                          home_fbs=r.get('homeClassification')=='fbs',away_fbs=r.get('awayClassification')=='fbs')
    return list(out.values())
def fetch(year,key): return cfbd.get('/games',dict(year=year,seasonType='regular',classification='fbs'),key,cache=ROOT/'cache')
def waiting(raw,fetched,now=None):
    """Regular-season FBS games that should be final by now but aren't in this saved file.
    A game already five days old and still not final when the file was saved was cancelled."""
    now=now or dt.datetime.now(dt.timezone.utc); out=[]
    for r in raw:
        if r.get('completed') is True or r.get('seasonType')!='regular' or r.get('homeClassification')!='fbs' or r.get('awayClassification')!='fbs' or not r.get('startDate'): continue
        start=dt.datetime.fromisoformat(r['startDate'].replace('Z','+00:00'))
        if start.tzinfo is None: start=start.replace(tzinfo=dt.timezone.utc)
        if start+dt.timedelta(hours=6)<now and start+dt.timedelta(days=5)>fetched: out.append(r['id'])
    return out
def current_season(path,year,key,now=None):
    """(raw games, source). Downloads only when a game has finished since the last download, or weekly for score corrections."""
    now=now or dt.datetime.now(dt.timezone.utc); saved=None; missing=[]
    if path.exists():
        saved=json.loads(path.read_text()); fetched=cfbd.fetched_at(path); missing=waiting(saved,fetched,now)
        if not missing and now-fetched<dt.timedelta(days=7): return saved,'saved file, nothing new to download'
    try:
        print(f'Fetching college football {year}',flush=True); raw=fetch(year,key); normalize(raw,year); atomic(path,raw); return raw,'CFBD API'
    except (OSError,ValueError) as e:
        if saved is None or missing: raise ValueError(f'{e}'+(f'; {len(missing)} finished games are missing' if missing else '')) from None
        print(f'Using the saved {year} games, which are complete: {e}',flush=True); return saved,'saved file, complete'
def summarize(games):
    histories=collections.defaultdict(list); names={}; refs=collections.defaultdict(list); coverage=collections.Counter(); league=[]; prior_season=None
    for date, group in __import__('itertools').groupby(sorted(games,key=lambda g:(g['date'],g['id'])),key=lambda g:g['date']):
        pending=[]
        for g in group:
            y=g['season']; coverage[y]+=1
            if y!=prior_season: prior_season=y
            h,a=g['home_id'],g['away_id']; hp,ap=g['hp'],g['ap']; H=histories[h]; A=histories[a]
            # Prior-date, same-season team scoring and opponent quality descriptors.
            H=[x for x in H if x['season']==y]; A=[x for x in A if x['season']==y]
            if len(H)>=3 and len(A)>=3 and league:
                avg=st.mean(league); ph=(st.mean(x['pf'] for x in H[-5:])+st.mean(x['pa'] for x in A[-5:]))/2; pa=(st.mean(x['pf'] for x in A[-5:])+st.mean(x['pa'] for x in H[-5:]))/2
                for label,p,q in [('Prior league mean',avg,avg),('Prior 5-game scoring reference',ph,pa)]:
                    refs[(y,label)].append(( (abs(hp-p)+abs(ap-q))/2,abs((hp-ap)-(p-q)),abs(hp+ap-p-q)))
            for side,opp,pf,pa in [('home','away',hp,ap),('away','home',ap,hp)]:
                tid=g[side+'_id']; oid=g[opp+'_id']; names[tid]=(g[side],g[side+'_conf']); oh=[x for x in histories[oid] if x['season']==y]; strength=st.mean(x['win'] for x in oh) if oh else None
                pending.append((tid,dict(season=y,date=date,pf=pf,pa=pa,win=float(pf>pa)+.5*float(pf==pa),opp_prior_win=strength)))
            pending.append((None,(hp,ap)))
        for tid,r in pending:
            if tid is None: league.extend(r)
            else: histories[tid].append(r)
    current=max(coverage); teams=[]
    for tid,rows in histories.items():
        rows=[x for x in rows if x['season']==current]
        if not rows: continue
        recent=rows[-5:]; opp=[x['opp_prior_win'] for x in rows if x['opp_prior_win'] is not None]; name,conf=names[tid]
        teams.append(dict(team=name,conference=conf,games=len(rows),wins=sum(x['win'] for x in rows),points=st.mean(x['pf'] for x in recent),allowed=st.mean(x['pa'] for x in recent),recent_games=len(recent),opponent_prior_win_rate=st.mean(opp) if opp else None,opponent_coverage=len(opp)))
    folds=[]; aggregate=[]
    for (year,label),vals in sorted(refs.items()): folds.append(dict(season=year,model=label,games=len(vals),**dict(zip(['score_mae','margin_mae','total_mae'],map(st.mean,zip(*vals))))))
    for label in sorted({k[1] for k in refs}):
        vals=[v for k,rows in refs.items() if k[1]==label for v in rows]; aggregate.append(dict(model=label,games=len(vals),**dict(zip(['score_mae','margin_mae','total_mae'],map(st.mean,zip(*vals))))))
    return dict(schema_version=1,generated_at=dt.datetime.now(dt.timezone.utc).isoformat(),latest_completed_game=max(g['date'] for g in games),games=len(games),season=current,teams=sorted(teams,key=lambda x:x['team']),coverage=dict(coverage),folds=folds,aggregate=aggregate,neutral_games=sum(g['neutral'] for g in games),note='Completed regular-season FBS-vs-FBS only. FCS opponents and postseason excluded. References use prior UTC dates only; at least three earlier same-season games per team; league mean expands across seasons. Opponent strength is mean opponent pregame win fraction, not adjusted efficiency. Historical summaries; experimental forecast state is separate.')
def main():
    p=argparse.ArgumentParser(); p.add_argument('--offline',action='store_true'); p.add_argument('--year',type=int,nargs='+',default=list(YEARS)); args=p.parse_args(); key=os.environ.get('CFBD_API_KEY'); games=[]; played=[]; sources={}
    try:
        for year in sorted(set(args.year)):
            path=ROOT/'cache'/f'cfb_games_{year}.json'
            if path.exists() and (args.offline or year<2026): raw=json.loads(path.read_text()); source='cached'; rows=normalize(raw,year)
            elif args.offline: raise ValueError(f'Missing cache for {year}')
            else:
                if not key: key=getpass.getpass('CFBD API key (hidden): ')
                if not key: raise ValueError('API key required')
                raw,source=current_season(path,year,key); rows=normalize(raw,year)
            games.extend(rows); played.extend(every_game(raw,year)); sources[str(year)]=source; print(f'{year}: {len(rows)} completed FBS games ({source})')
        result=summarize(games); from cfb_research import evaluate, forecast_state; result['research_v151']=evaluate(games); result['forecast_state']=forecast_state(games,played); result['sources']=sources; atomic(ROOT/'cfb_results.json',result); print(f'Saved {ROOT / "cfb_results.json"} ({len(games)} games)')
    except (ValueError,OSError,KeyError,TypeError) as e:
        print(f'CFB refresh failed: {e}. Previous results unchanged.'); raise SystemExit(1)
if __name__=='__main__': main()
