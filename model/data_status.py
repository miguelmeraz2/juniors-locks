"""Descriptive, timestamped context records; never changes forecasts."""
import csv
from datetime import datetime, timezone
from pathlib import Path

FIELDS = ('game_id','category','team','value','observed_at','source')
CATEGORIES = {'injury','quarterback','weather'}

def stamp(value):
    dt = datetime.fromisoformat(value.replace('Z','+00:00'))
    if dt.tzinfo is None:
        raise ValueError('timestamp must include timezone')
    return dt.astimezone(timezone.utc)

def build_status(result, path, now=None):
    now = now or datetime.now(timezone.utc)
    games = {g['game_id']:g for g in result['forecasts']}
    latest = {}; errors = []
    path = Path(path)
    if path.exists():
        with path.open(newline='',encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            if not set(FIELDS).issubset(reader.fieldnames or []):
                raise ValueError('context CSV missing required columns')
            for i,r in enumerate(reader,2):
                try:
                    r = {k:(r.get(k) or '').strip() for k in FIELDS}
                    if r['game_id'] not in games: continue
                    g = games[r['game_id']]
                    t = stamp(r['observed_at'])
                    if t > now: raise ValueError('future timestamp')
                    if r['category'] not in CATEGORIES: raise ValueError('unknown category')
                    if r['team'] not in (g['home'],g['away'],'GAME'): raise ValueError('team mismatch')
                    if not r['value'] or not r['source']: raise ValueError('missing value or source')
                    key = (r['game_id'],r['category'],r['team'],r['value'].split(':',1)[0] if r['category']=='injury' else '')
                    if key not in latest or t > latest[key][0]: latest[key]=(t,r)
                except (ValueError,TypeError) as e: errors.append(f'Row {i}: {e}')
    records={}
    for t,r in latest.values():
        age=(now-t).total_seconds()/3600
        records.setdefault(r['game_id'],[]).append(dict(r,age_hours=round(age,1),status='stale' if age>24 else 'recent'))
    context = result.get('context_v08',{}).get('games',{})
    coverage={k:sum(bool(context.get(g,{}).get(k)) for g in games) for k in ('stadium','roof','surface','home_qb_name','away_qb_name')}
    return dict(version='0.12',checked_at=now.isoformat(),forecast_generated_at=result.get('generated_at'),latest_completed_game=result.get('latest_completed_game'),forecast_count=len(games),schedule_coverage=coverage,records=records,errors=errors,feeds={'NFL':'historical schedule and play-by-play','NBA':'not connected','NCAAF':'not connected','injuries':'manual only','quarterbacks':'manual only; schedule metadata unconfirmed','weather':'manual only'},note='Manually supplied records are not independently verified. Recent means recorded within 24 hours, not confirmed accurate. Context does not change forecasts.')
