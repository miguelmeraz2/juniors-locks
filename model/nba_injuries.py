"""v0.21.11 NBA injury report for the game cards (refreshed every 30 minutes).

Downloads ESPN's league-wide NBA injury list (the same provider the game cards
already use for the schedule and scores) and saves it as
nba_injuries_results.json, grouped by team:

  teams: [{team_id, team, abbreviation, players: [{player, pos, status,
           detail, comment, updated}]}]

Statuses are kept as ESPN publishes them (Out, Doubtful, Questionable,
Day-To-Day, Probable...). Nothing here changes a model or a pick: the NBA
model still does not adjust for injuries, which is why the cards show them.
If ESPN cannot be reached the run fails and the last good file stays published.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUTPUT = 'nba_injuries_results.json'
URL = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries'
# Most serious first; anything unknown sorts after these.
STATUS_ORDER = ('out', 'doubtful', 'questionable', 'day-to-day', 'probable')


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def fetch(url: str = URL, tries: int = 4) -> dict:
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'juniors-locks-refresh/1.0', 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:  # retry, then give up so the old file stays published
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f'ESPN injury download failed: {last}')


def _s(x) -> str | None:
    return x.strip() if isinstance(x, str) and x.strip() else None


def status_rank(s: str | None) -> int:
    s = (s or '').lower()
    return STATUS_ORDER.index(s) if s in STATUS_ORDER else len(STATUS_ORDER)


def player_row(x: dict) -> dict | None:
    a = x.get('athlete') or {}
    name = _s(a.get('displayName')) or _s(a.get('fullName'))
    status = _s(x.get('status')) or _s((x.get('type') or {}).get('description'))
    if not name or not status:
        return None
    det = x.get('details') or {}
    detail = ' '.join(v for v in (_s(det.get('side')) if det.get('side') not in (None, 'Not Specified') else None,
                                   _s(det.get('type')), _s(det.get('detail'))) if v) or None
    return dict(player=name, pos=_s((a.get('position') or {}).get('abbreviation')),
                status=status[:1].upper() + status[1:], detail=detail,
                comment=_s(x.get('shortComment')) or _s(x.get('longComment')),
                return_date=_s(det.get('returnDate')), updated=_s(x.get('date')))


def parse(raw: dict) -> list[dict]:
    """ESPN's {"injuries": [{id, displayName, injuries: [...]}]} -> our team list."""
    teams = []
    for t in raw.get('injuries') or []:
        players, abbr = [], _s(t.get('abbreviation'))
        for x in t.get('injuries') or []:
            r = player_row(x)
            if r:
                players.append(r)
            abbr = abbr or _s((((x.get('athlete') or {}).get('team')) or {}).get('abbreviation'))
        name = _s(t.get('displayName'))
        if not name and not abbr:
            continue
        players.sort(key=lambda p: (status_rank(p['status']), p['player']))
        teams.append(dict(team_id=str(t['id']) if t.get('id') is not None else None, team=name, abbreviation=abbr, players=players))
    teams.sort(key=lambda t: t['team'] or t['abbreviation'] or '')
    return teams


def build(raw: dict, at: str | None = None) -> dict:
    teams = parse(raw)
    return dict(schema_version=1, sport='nba', generated_at=at or now_iso(), source='ESPN NBA injuries', source_url=URL,
                teams=teams, players=sum(len(t['players']) for t in teams),
                note='Statuses as ESPN lists them. The NBA model does not adjust for injuries or late scratches.')


def validate(d: dict) -> dict:
    if d.get('schema_version') != 1 or not isinstance(d.get('teams'), list) or not d.get('generated_at'):
        raise ValueError('Bad NBA injury file')
    # During the season ESPN always lists someone; an empty list means a broken download, not a healthy league.
    if not d['teams'] or not d['players']:
        raise ValueError('NBA injury list is empty; keeping the last good file')
    for t in d['teams']:
        for p in t['players']:
            if not p.get('player') or not p.get('status'):
                raise ValueError('Injury row without player or status')
    return dict(teams=len(d['teams']), players=d['players'])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--output', type=Path, default=ROOT / OUTPUT)
    ap.add_argument('--offline', action='store_true', help='re-save the existing file (no download)')
    a = ap.parse_args()
    if a.offline:
        if not a.output.exists():
            raise SystemExit('Offline run needs an existing nba_injuries_results.json')
        print('Offline: kept', a.output.name)
        return 0
    out = build(fetch())
    info = validate(out)
    tmp = a.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(out, indent=1, allow_nan=False))
    tmp.replace(a.output)
    print(f"Saved {a.output.name}: {info['players']} players on {info['teams']} teams.")
    return 0


if __name__ == '__main__':
    sys.exit(main())
