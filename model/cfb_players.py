"""Descriptive historical FBS player box scores, joined to completed game cache."""
import argparse, cfbd, collections, datetime as dt, getpass, json, os, math
from cfb import ROOT, atomic, normalize
METRICS={'passing':{'YDS':'passing_yards','TD':'passing_tds','INT':'interceptions'},'rushing':{'YDS':'rushing_yards','TD':'rushing_tds','CAR':'carries'},'receiving':{'YDS':'receiving_yards','TD':'receiving_tds','REC':'receptions'}}
FIELDS=['passing_yards','passing_tds','interceptions','completions','attempts','rushing_yards','rushing_tds','carries','receiving_yards','receiving_tds','receptions']
def parse(raw,games):
    if not isinstance(raw,list): raise ValueError('Expected player game list')
    out={}; matched=set()
    for g in raw:
        gid=str(g['id']); meta=games.get(gid)
        if meta is None: continue
        matched.add(gid)
        for t in g['teams']:
            team=t['team']; side='home' if team==meta['home'] else 'away' if team==meta['away'] else None
            if side is None: raise ValueError('Unexpected team in game '+gid)
            other='away' if side=='home' else 'home'
            for cat in t['categories']:
                c=cat['name'].lower()
                if c not in METRICS: continue
                for typ in cat['types']:
                    k=typ['name'].upper(); field=METRICS[c].get(k)
                    if not field and not (c=='passing' and k=='C/ATT'): continue
                    for a in typ['athletes']:
                        if a.get('id') is None or not str(a['id']).strip(): continue
                        aid=str(a['id']).strip()
                        if aid.startswith('-') or str(a.get('name','')).strip().casefold()=='team': continue
                        key=(aid,gid,team)
                        r=out.setdefault(key,dict(id=aid,name=a['name'],season=meta['season'],date=meta['date'],game_id=gid,team=team,conference=meta[side+'_conf'],matchup=team+(' vs. ' if meta['neutral'] or side=='home' else ' @ ')+meta[other],**{f:None for f in FIELDS}))
                        val=str(a['stat']).strip()
                        if val in ('','None','--','-'): continue
                        pairs={field:float(val)} if field else dict(zip(['completions','attempts'],map(float,val.split('/'))))
                        if not field and len(val.split('/'))!=2: raise ValueError('Invalid completion/attempt value')
                        for f,v in pairs.items():
                            if not math.isfinite(v): raise ValueError('Nonfinite stat')
                            if r[f] is not None and r[f]!=v: raise ValueError('Conflicting duplicate player stat')
                            r[f]=v
    return list(out.values()),matched

def fetch(year,week,key): return cfbd.get('/games/players',dict(year=year,week=week,seasonType='regular'),key,cache=ROOT/'cache')
def saved_week(path,subset):
    """(rows, seen, settled) from the saved week, or None unless it covers every finished game.
    Settled = saved three or more days after the week's last game, when stat corrections are in."""
    if not path.exists(): return None
    rows,seen=parse(json.loads(path.read_text()),subset)
    if {r['game_id'] for r in rows}!=set(subset): return None
    last=dt.datetime.fromisoformat(max(g['date'] for g in subset.values())).replace(tzinfo=dt.timezone.utc)
    return rows,seen,cfbd.fetched_at(path)>=last+dt.timedelta(days=4)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--year',nargs='+',type=int,default=[2023,2024,2025,2026]); p.add_argument('--offline',action='store_true'); args=p.parse_args(); key=os.getenv('CFBD_API_KEY'); players={}; coverage=[]
    try:
        for year in sorted(set(args.year)):
            raw=json.loads((ROOT/'cache'/f'cfb_games_{year}.json').read_text()); games={str(g['id']):g for g in normalize(raw,year)}; weeks=collections.defaultdict(set)
            for g in raw:
                if str(g['id']) in games: weeks[int(g['week'])].add(str(g['id']))
            matched=set(); with_stats=set(); count=0; latest=None
            for week,ids in sorted(weeks.items()):
                path=ROOT/'cache'/f'cfb_players_{year}_{week}.json'; subset={i:games[i] for i in ids}
                if path.exists() and (args.offline or year<dt.datetime.now().year): payload=json.loads(path.read_text()); rows,seen=parse(payload,subset)
                elif args.offline: raise ValueError(f'Missing player cache {year} week {week}')
                else:
                    saved=saved_week(path,subset)
                    if saved and saved[2]: rows,seen=saved[:2]
                    else:
                        if not key: key=getpass.getpass('CFBD API key (hidden): ')
                        if not key: raise ValueError('API key required')
                        print(f'Fetching CFB player stats {year} week {week}',flush=True)
                        try:
                            payload=fetch(year,week,key); rows,seen=parse(payload,subset)
                            if not rows: raise ValueError(f'No matching offensive player stats {year} week {week}')
                            atomic(path,payload)
                        except (OSError,ValueError) as e:
                            if not saved: raise
                            print(f'Using the saved week {week}, which has every game: {e}',flush=True); rows,seen=saved[:2]
                if not rows: raise ValueError(f'No matching offensive player stats {year} week {week}')
                matched.update(seen); with_stats.update(r['game_id'] for r in rows); count+=len(rows)
                for r in rows:
                    aid=r.pop('id'); name=r.pop('name'); player=players.setdefault(aid,dict(id=aid,name=name,logs=[])); player['logs'].append(r); latest=max(latest or r['date'],r['date'])
            coverage.append(dict(season=year,latest_date=latest,records=count,expected_games=len(games),matched_games=len(matched),games_with_offensive_stats=len(with_stats)))
            print(f'{year}: {count} records; {len(with_stats)}/{len(games)} games with offensive stats',flush=True)
        for player in players.values():
            logs=player['logs']; logs.sort(key=lambda r:(r['date'],r['game_id'])); player['team']=logs[-1]['team']; player['role']=max(['passing_yards','rushing_yards','receiving_yards'],key=lambda k:sum(r[k] is not None for r in logs))
            if len({r['game_id'] for r in logs})!=len(logs): raise ValueError('Duplicate player-game')
        result=dict(schema_version=1,generated_at=dt.datetime.now(dt.timezone.utc).isoformat(),metrics=FIELDS,records=sum(len(p['logs']) for p in players.values()),players=sorted(players.values(),key=lambda p:p['name']),coverage=coverage,note='Completed regular-season FBS-vs-FBS games from cached schedule only. Missing categories remain undefined; recorded appearances only. Role inferred from observed categories, not roster position. Coverage is not independently audited. No forecasts.')
        atomic(ROOT/'cfb_players_results.json',result); print(f'Saved {ROOT / "cfb_players_results.json"} ({result["records"]} player-game records)')
    except (OSError,ValueError,KeyError,TypeError) as e:
        print(f'CFB player refresh failed: {e}. Previous results unchanged.'); raise SystemExit(1)
if __name__=='__main__': main()
