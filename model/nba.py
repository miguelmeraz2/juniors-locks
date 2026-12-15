"""NBA completed-game statistical summaries; no wagering or upcoming-game recommendations."""
import argparse
import json
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd
import numpy as np

ROOT = Path(__file__).parent
REQUIRED = ['GAME_ID','GAME_DATE','TEAM_ID','TEAM_NAME','MATCHUP','PTS','FGA','FGM','FG3M','FTA','OREB','DREB','TOV']

def summarize(raw, research=False):
    missing = set(REQUIRED)-set(raw.columns)
    if missing: raise ValueError(f'Missing columns: {sorted(missing)}')
    d=raw[REQUIRED].copy().drop_duplicates(['GAME_ID','TEAM_ID'])
    d['GAME_DATE']=pd.to_datetime(d.GAME_DATE,errors='raise')
    nums=REQUIRED[5:]
    d[nums]=d[nums].apply(pd.to_numeric,errors='coerce')
    d=d.dropna(subset=nums)
    pairs=[]
    for gid,g in d.groupby('GAME_ID'):
        if len(g)!=2 or g.GAME_DATE.nunique()!=1: continue
        h=g[g.MATCHUP.str.contains(' vs. ',regex=False,na=False)]
        a=g[g.MATCHUP.str.contains(' @ ',regex=False,na=False)]
        if len(h)==1 and len(a)==1:
            h,a=h.iloc[0],a.iloc[0]
            roles=(True,False)
        elif len(h)==0 and len(a)==2:
            h,a=a.iloc[0],a.iloc[1]
            roles=(None,None)  # Venue unclassified; no inferred home advantage.
        else:
            continue
        poss=(h.FGA+.44*h.FTA-h.OREB+h.TOV+a.FGA+.44*a.FTA-a.OREB+a.TOV)/2
        if poss<=0: continue
        for x,y,home in [(h,a,roles[0]),(a,h,roles[1])]:
            pairs.append(dict(game_id=str(gid),date=x.GAME_DATE,team=str(x.TEAM_NAME),team_id=str(x.TEAM_ID),home=home,points=x.PTS,allowed=y.PTS,possessions=poss,off_rating=100*x.PTS/poss,def_rating=100*y.PTS/poss,efg=(x.FGM+.5*x.FG3M)/max(x.FGA,1),ts=x.PTS/max(2*(x.FGA+.44*x.FTA),1),turnover_rate=x.TOV/max(x.FGA+.44*x.FTA+x.TOV,1),oreb_rate=x.OREB/max(x.OREB+y.DREB,1)))
    if not pairs: raise ValueError('No valid paired completed games')
    p=pd.DataFrame(pairs).sort_values(['date','game_id'])
    teams=[]
    for _,g in p.groupby('team_id'):
        recent=g.tail(10)
        row=dict(team=g.iloc[-1].team,games=len(g),last_game=g.iloc[-1].date.strftime('%Y-%m-%d'),recent_games=len(recent))
        for k in ['points','allowed','possessions','off_rating','def_rating','efg','ts','turnover_rate','oreb_rate']:
            row[k]=round(float(recent[k].mean()),4)
        row['net_rating']=round(row['off_rating']-row['def_rating'],4)
        teams.append(row)
    # Historical descriptive validation: fixed league home-score reference, using strictly earlier dates.
    games=p[p.home.eq(True)].copy(); errors=[]; history=[]
    for date,g in games.groupby('date',sort=True):
        if len(history)>=100:
            arr=np.asarray(history); ref=arr.mean(axis=0)
            for x in g.itertuples(): errors.append([abs(x.points-ref[0]),abs(x.allowed-ref[1])])
        history.extend(g[['points','allowed']].to_numpy().tolist())
    result = dict(schema_version=1,generated_at=datetime.now(timezone.utc).isoformat(),latest_completed_game=p.date.max().strftime('%Y-%m-%d'),games=int(len(p)//2),unclassified_venue_games=int(p.home.isna().sum()//2),teams=sorted(teams,key=lambda r:r['team']),reference=dict(games=len(errors),score_mae=float(np.mean(errors)) if errors else None),limitations='Completed regular-season games only. Possessions are estimated; ratings are averages of the last 10 games. Both-away venue records are retained in team summaries but excluded from the home/away reference evaluation. Team summaries are historical; no player availability or live data.')

    if research:
        from nba_research import evaluate, forecast_state
        result["research_v14"] = evaluate(p)
        result["forecast_state"] = forecast_state(p)
        result["limitations"] += " Experimental upcoming score model state is separate from historical evaluation."
    return result

MIRROR = 'https://github.com/sportsdataverse/sportsdataverse-data/releases/download/nba_stats_team_game_logs/team_game_logs_{year}.csv'

def normalize(frame, year=None):
    frame = frame.copy()
    frame.columns = frame.columns.str.strip().str.upper()
    if 'SEASON_TYPE' in frame:
        frame = frame[frame.SEASON_TYPE.str.strip().str.lower().str.replace('-', ' ', regex=False) == 'regular season'].copy()
    if 'SEASON_ID' in frame:
        sid = frame.SEASON_ID.astype(str).str.replace(r'\.0$', '', regex=True)
        frame = frame[sid.str.startswith('2')].copy()
        if year is not None: frame = frame[sid.loc[frame.index] == str(20000 + year)]
    missing = set(REQUIRED) - set(frame.columns)
    if missing: raise ValueError(f'Missing columns: {sorted(missing)}')
    frame = frame[REQUIRED].copy()
    frame['GAME_ID'] = frame.GAME_ID.astype(str).str.zfill(10)
    if year is not None:
        frame = frame[frame.GAME_ID.str.startswith(f'002{year%100:02d}')]
    if frame.empty: raise ValueError('No regular-season rows')
    if frame.duplicated(['GAME_ID','TEAM_ID']).any(): raise ValueError('Duplicate team-game rows')
    if not (frame.groupby('GAME_ID').size() == 2).all(): raise ValueError('Unpaired game rows')
    if frame[REQUIRED[5:]].apply(pd.to_numeric,errors='coerce').isna().any().any(): raise ValueError('Invalid numeric values')
    summary = summarize(frame)
    if summary['games'] * 2 != len(frame): raise ValueError('Invalid game pairs')
    return frame

def read_csv(source):
    return pd.read_csv(source,dtype=str)

def get_season(year, current, cache, direct=False):
    from time import sleep
    from urllib.request import urlopen, Request
    from io import BytesIO
    season=f'{year}-{(year+1)%100:02d}'
    path=cache/f'nba_mirror_{season}.csv'
    def checked(raw):
        frame=normalize(raw,year)
        if not current and len(frame)!=2460:
            raise ValueError(f'{season}: expected 1230 completed regular-season games, got {len(frame)//2}')
        return frame
    if path.exists() and not current:
        try: return checked(read_csv(path)), 'cached mirror or direct data'
        except Exception as exc: print(f'Ignoring invalid cache: {exc}',flush=True)
    for attempt in range(2):
        try:
            if direct:
                from nba_api.stats.endpoints import leaguegamelog
                print(f'Fetching NBA API {season} (attempt {attempt+1})',flush=True)
                raw=leaguegamelog.LeagueGameLog(season=season,season_type_all_star='Regular Season',player_or_team_abbreviation='T',timeout=45).get_data_frames()[0]
            else:
                print(f'Fetching NBA CSV mirror {season} (attempt {attempt+1})',flush=True)
                with urlopen(Request(MIRROR.format(year=year+1),headers={'User-Agent':'EdgeAnalytics historical research'}),timeout=45) as response:
                    raw=read_csv(BytesIO(response.read()))
            frame=checked(raw)
            if path.exists():
                try: old=checked(read_csv(path))
                except Exception: old=None
                if old is not None and len(old)>len(frame):
                    print(f'Using larger existing cache for {season}',flush=True)
                    return old,'cached data'
            tmp=path.with_suffix('.tmp'); frame.to_csv(tmp,index=False); tmp.replace(path)
            return frame,'NBA API' if direct else 'SportsDataverse CSV mirror'
        except Exception as exc:
            print(f'{season}: {exc}',flush=True)
            if attempt==0: sleep(2)
    if path.exists():
        return checked(read_csv(path)), 'cached data (refresh failed)'
    raise RuntimeError(f'Unable to retrieve {season}; previous results unchanged. Try --csv with a local team game log or --direct to retry NBA Stats.')

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--csv',type=Path); ap.add_argument('--direct',action='store_true'); ap.add_argument('--offline',action='store_true'); args=ap.parse_args()
    coverage=[]
    if args.csv:
        raw=normalize(read_csv(args.csv)); source='Local CSV: '+args.csv.name
    else:
        now=datetime.now(); year=now.year if now.month>=10 else now.year-1
        frames=[]; cache=ROOT/'cache'; cache.mkdir(exist_ok=True)
        for y in range(year-3,year+1):
            if args.offline:
                frame=normalize(read_csv(cache/f'nba_mirror_{y}-{(y+1)%100:02d}.csv'),y); source='cached data'
                if y!=year and len(frame)!=2460: raise ValueError('Incomplete historical cache')
            else: frame,source=get_season(y,y==year,cache,args.direct)
            coverage.append(dict(season=f'{y}-{(y+1)%100:02d}',games=len(frame)//2,source=source,latest_date=str(pd.to_datetime(frame.GAME_DATE).max().date())))
            frames.append(frame)
        raw=pd.concat(frames,ignore_index=True); source='Season sources: '+ '; '.join(f'{r["season"]}: {r["source"]}' for r in coverage)
    result=summarize(raw, research=True); result['source']=source; result['season_coverage']=coverage
    result['limitations'] += ' Coverage is based on downloaded rows; current-season completeness is not independently verified.'
    path=ROOT/'nba_results.json'; tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(result,indent=2,allow_nan=False)); tmp.replace(path)
    print(f'Saved {path} ({result["games"]} completed games; {result["unclassified_venue_games"]} unclassified venue games excluded from home/away evaluation)')
if __name__=='__main__':
    try: main()
    except Exception as exc:
        raise SystemExit(f'NBA refresh failed: {exc}')
