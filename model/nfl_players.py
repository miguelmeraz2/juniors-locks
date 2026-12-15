"""Descriptive historical NFL player records; no upcoming projections."""
import argparse,json,math
from pathlib import Path
from datetime import datetime,timezone
import pandas as pd
ROOT=Path(__file__).resolve().parent
URL='https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{}.csv'
METRICS=['attempts','completions','passing_yards','passing_tds','carries','rushing_yards','rushing_tds','targets','receptions','receiving_yards','receiving_tds']
def normalize(df,year):
    df=df.copy(); df.columns=df.columns.str.strip().str.lower()
    if 'team' not in df and 'recent_team' in df: df['team']=df.recent_team
    if 'player_display_name' not in df and 'player_name' in df: df['player_display_name']=df.player_name
    required=['player_id','player_display_name','position','team','season','week','season_type']+METRICS
    missing=set(required)-set(df.columns)
    if missing: raise ValueError(f'Missing columns: {sorted(missing)}')
    df=df.loc[df.season_type.eq('REG')].copy()
    df=df[df.position.isin(['QB','RB','WR','TE','FB'])].copy()
    if df.empty or df.player_id.isna().any(): raise ValueError('Missing player records or IDs')
    for k in ['season','week']+METRICS: df[k]=pd.to_numeric(df[k],errors='raise')
    if not df.season.eq(year).all() or not df.week.between(1,18).all(): raise ValueError('Unexpected season or week')
    if df.duplicated(['player_id','season','week']).any(): raise ValueError('Duplicate player-week records')
    return df[required].sort_values(['season','week'])
def build(frames):
    df=pd.concat(frames,ignore_index=True).sort_values(['season','week']); players=[]
    for pid,g in df.groupby('player_id'):
        last=g.iloc[-1]; logs=[]
        for _,r in g.iterrows():
            logs.append({'season':int(r.season),'week':int(r.week),'team':str(r.team),**{k:float(r[k]) if pd.notna(r[k]) and math.isfinite(r[k]) else None for k in METRICS}})
        players.append(dict(id=str(pid),name=str(last.player_display_name),position=str(last.position),team=str(last.team),logs=logs))
    return dict(schema_version=1,generated_at=datetime.now(timezone.utc).isoformat(),source=URL,metrics=METRICS,records=len(df),players=sorted(players,key=lambda p:p['name'].lower()),coverage=[dict(season=int(y),records=len(g),latest_week=int(g.week.max())) for y,g in df.groupby('season')],note='Regular-season offensive-position weekly records only. Missing records are not zero or proof of absence. Latest team is last recorded team, not a confirmed roster. Statistics describe observed records only; no forecasts.')
def main():
    p=argparse.ArgumentParser();p.add_argument('--offline',action='store_true');p.add_argument('--years',nargs='+',type=int,default=[2023,2024,2025,2026]);a=p.parse_args(); frames=[];cache=ROOT/'cache';cache.mkdir(exist_ok=True)
    for y in sorted(set(a.years)):
        path=cache/f'nfl_players_week_{y}.csv'
        if a.offline or (path.exists() and y<max(a.years)):
            print(f'Loading cached player data {y}',flush=True); frame=normalize(pd.read_csv(path,dtype={'player_id':str}),y)
        else:
            print(f'Downloading NFL player data {y}',flush=True);frame=normalize(pd.read_csv(URL.format(y),dtype={'player_id':str}),y);tmp=path.with_suffix('.tmp');frame.to_csv(tmp,index=False);tmp.replace(path)
        frames.append(frame)
    data=build(frames);out=ROOT/'nfl_players_results.json';tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps(data,allow_nan=False));tmp.replace(out);print(f'Saved {out} ({len(data["players"])} players; {data["records"]} records)')
if __name__=='__main__': main()
