"""Historical NBA player appearances, descriptive statistics only."""
import argparse,json,math,time
from pathlib import Path
from datetime import datetime,timezone
import pandas as pd
ROOT=Path(__file__).resolve().parent
URL='https://github.com/sportsdataverse/sportsdataverse-data/releases/download/nba_stats_player_game_logs/player_game_logs_{}.csv'
RAW='min pts reb ast oreb dreb stl blk tov fgm fga fg3m fg3a ftm fta'.split()
METRICS=RAW+['pra','fg_pct','fg3_pct','ft_pct','ts_pct','efg_pct']
def normalize(df,year):
    df=df.copy();df.columns=df.columns.str.strip().str.lower()
    req=['player_id','player_name','team_abbreviation','game_id','game_date','matchup','season_id']+RAW
    if set(req)-set(df): raise ValueError('Missing columns: '+str(sorted(set(req)-set(df))))
    df=df[df.season_id.astype(str).str.replace(r'\.0$','',regex=True).eq(str(20000+year-1))].copy()
    df['game_id']=df.game_id.astype(str).str.replace(r'\.0$','',regex=True).str.zfill(10)
    if df.empty or not df.game_id.str.startswith(f'002{(year-1)%100:02d}').all(): raise ValueError('Invalid regular season IDs')
    if df[['player_id','player_name','team_abbreviation','game_date']].isna().any().any(): raise ValueError('Missing identity/date')
    df['game_date']=pd.to_datetime(df.game_date,errors='raise').dt.strftime('%Y-%m-%d')
    if df.duplicated(['player_id','game_id']).any(): raise ValueError('Duplicate player-game records')
    for k in RAW: df[k]=pd.to_numeric(df[k],errors='raise')
    if (df[RAW]<0).any().any(): raise ValueError('Negative box score count')
    for made,attempt in [('fgm','fga'),('fg3m','fg3a'),('ftm','fta')]:
        if (df[made]>df[attempt]).any(): raise ValueError('Made shots exceed attempts')
    df['season']=year
    return df[req+['season']]
def build(frames):
    df=pd.concat(frames,ignore_index=True).sort_values(['game_date','game_id']);players=[]
    def ratio(n,d): return 100*n/d if d>0 else None
    def clean(v): return float(v) if pd.notna(v) and math.isfinite(v) else None
    for pid,g in df.groupby('player_id'):
        logs=[];last=g.iloc[-1]
        for r in g.itertuples(index=False):
            x={k:clean(getattr(r,k)) for k in RAW}; a=lambda *ks:all(x[k] is not None for k in ks)
            x.update(pra=x['pts']+x['reb']+x['ast'] if a('pts','reb','ast') else None)
            for k,m,d in [('fg_pct','fgm','fga'),('fg3_pct','fg3m','fg3a'),('ft_pct','ftm','fta')]: x[k]=ratio(x[m],x[d]) if a(m,d) else None
            x['ts_pct']=ratio(x['pts'],2*(x['fga']+.44*x['fta'])) if a('pts','fga','fta') else None
            x['efg_pct']=ratio(x['fgm']+.5*x['fg3m'],x['fga']) if a('fgm','fg3m','fga') else None
            logs.append(dict(season=int(r.season),date=r.game_date,game_id=r.game_id,team=str(r.team_abbreviation),matchup=str(r.matchup),**x))
        players.append(dict(id=str(pid),name=str(last.player_name),team=str(last.team_abbreviation),logs=logs))
    return dict(schema_version=1,generated_at=datetime.now(timezone.utc).isoformat(),source=URL,metrics=METRICS,records=len(df),players=sorted(players,key=lambda p:p['name'].casefold()),coverage=[dict(season=int(y),records=len(g),games=g.game_id.nunique(),latest_date=g.game_date.max()) for y,g in df.groupby('season')],note='Historical regular-season records only. Missing appearances are not zeros. Shooting percentages are per-game percentages; zero attempts are undefined. Last team is not a confirmed roster. Coverage not independently verified. No upcoming forecasts.')
def main():
    p=argparse.ArgumentParser();p.add_argument('--offline',action='store_true');p.add_argument('--years',nargs='+',type=int,default=[2024,2025,2026,2027]);a=p.parse_args();frames=[];cache=ROOT/'cache';cache.mkdir(exist_ok=True)
    for y in sorted(set(a.years)):
        path=cache/f'nba_player_logs_{y}.csv'
        if a.offline or (path.exists() and y<max(a.years)):
            print(f'Loading cached NBA player season {y}',flush=True);f=normalize(pd.read_csv(path,dtype=str),y)
        else:
            for attempt in range(1,4):
                try:
                    print(f'Fetching NBA player season {y} (attempt {attempt})',flush=True);f=normalize(pd.read_csv(URL.format(y),dtype=str),y);break
                except Exception as e:
                    print(f'{y}: {e}',flush=True)
                    if attempt==3: raise SystemExit('NBA player refresh failed; previous results unchanged.')
                    time.sleep(attempt)
            tmp=path.with_suffix('.tmp');f.to_csv(tmp,index=False);tmp.replace(path)
        frames.append(f)
    result=build(frames);out=ROOT/'nba_players_results.json';tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps(result,allow_nan=False));tmp.replace(out);print(f'Saved {out} ({len(result["players"])} players; {result["records"]} records)')
if __name__=='__main__':main()
