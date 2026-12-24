"""Automatic data checks after every refresh (v0.21.44).

Reads the published files, asks ESPN which games have finished, and writes data_health_results.json:

  sports: {nfl|nba|cfb|cdl|laliga|epl: {status, reason, data_through, checks: [{name, status, detail}]}}
  games:  {game key: {status, reason, checks}}
  players: {sport: {player name: reason}}

Statuses: ok; warn (shown, changes nothing); blocked (no recommendation until it is fixed);
none (the site has no source for this, so it isn't checked). Game keys are game_results.py's
(sport:ET date:AWAY@HOME), the Kalshi event ticker for soccer and recommend.py's cdl_key for CDL.

The pick engine calls block_reason(). Nothing here changes a model or a price.
"""
import argparse
import json
import math
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cfb_picks import norm as cfb_norm
from game_results import CODE, ESPN, ROUTES, et_date, fetch_json, iso, parse_time

ROOT = Path(__file__).resolve().parent
OUTPUT = 'data_health_results.json'
SPORTS = ('nfl', 'nba', 'cfb', 'cdl', 'laliga', 'epl')
NAMES = dict(nfl='NFL', nba='NBA', cfb='College football', cdl='CDL', laliga='La Liga', epl='Premier League')
RANK = dict(none=0, ok=0, warn=1, blocked=2)
HEALTH_MAX_HOURS = 3        # an older check file means the checks stopped running
PRICE_MAX_HOURS = 3         # prices refresh every 30 minutes
LINE_DAYS = 3               # sportsbooks have posted a line by this many days before kickoff
# Jobs each sport's picks depend on: (job, hours without a success before picks stop).
JOBS = dict(nfl=(('nfl-team', 72), ('nfl-players', 72), ('nfl-yards', 72), ('picks-daily', 3)),
            nba=(('nba-team', 48), ('nba-players', 48), ('nba-injuries', 24), ('picks-nba', 3)),
            cfb=(('cfb-team', 192), ('cfb-players', 192), ('picks-cfb', 3)),
            cdl=(('cdl-team', 96),), laliga=(('laliga-team', 12),), epl=(('epl-team', 12),))
# Hours after a game starts by which its result must be in our data (one daily full refresh, plus the source's delay).
RESULT_DUE = dict(nfl=60, nba=36, cfb=72, laliga=60, epl=60)
LOOKBACK_DAYS = dict(nfl=9, nba=5, cfb=9, laliga=7, epl=7)
SOCCER_ROUTE = dict(laliga='soccer/esp.1', epl='soccer/eng.1')
# Single-game limits a little above the all-time records, so only a data error crosses them.
LIMITS = dict(
    nfl=dict(passing_yards=(-30, 600), rushing_yards=(-60, 320), receiving_yards=(-60, 350), receptions=(0, 25), targets=(0, 35), carries=(0, 50), attempts=(0, 75), passing_tds=(0, 8)),
    nba=dict(min=(0, 70), pts=(0, 101), reb=(0, 45), ast=(0, 31), stl=(0, 12), blk=(0, 18), fg3m=(0, 16), tov=(0, 15)),
    cfb=dict(passing_yards=(-80, 800), rushing_yards=(-150, 450), receiving_yards=(-80, 420), receptions=(0, 25), carries=(0, 60), attempts=(0, 90)))
PARTS = dict(nfl=(('completions', 'attempts'), ('receptions', 'targets')), nba=(('fgm', 'fga'), ('ftm', 'fta'), ('fg3m', 'fg3a')), cfb=(('completions', 'attempts'),))
# Projected margin (either way) and total that no real matchup produces.
FORECAST = dict(nfl=(28, 25, 68), nba=(35, 180, 280), cfb=(60, 22, 100))
MIN_PLAYERS = dict(nfl=6, nba=8)   # players with a record in a team's latest game


def norm_name(s):
    s = unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z]', '', re.sub(r'\b(jr|sr|ii|iii|iv)\b', '', s))


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def hours(now, stamp):
    t = parse_time(stamp)
    return None if t is None else (now - t).total_seconds() / 3600


def some(items, n=4):
    items = list(items)
    return ', '.join(items[:n]) + (f' and {len(items) - n} more' if len(items) > n else '')


def count(n, word):
    return f'{n:,} {word}' + ('' if n == 1 else 's')


class Report:
    def __init__(self):
        self.sports = {s: dict(checks=[], data_through=None) for s in SPORTS}
        self.games, self.players = {}, {s: {} for s in SPORTS}

    def add(self, sport, name, status, detail, reason=None):
        self.sports[sport]['checks'].append(dict(name=name, status=status, detail=detail, **({'reason': reason} if reason else {})))

    def game(self, g, status, reason, check):
        """g: key, sport, start and the matchup as text."""
        g = self.games.setdefault(g['key'], dict(sport=g['sport'], start=iso(g['start']), game=g['game'], status=status, reason=reason, checks=[]))
        if RANK[status] > RANK[g['status']]:
            g.update(status=status, reason=reason)
        g['checks'].append(check)

    def finish(self):
        for s, d in self.sports.items():
            worst = max(d['checks'], key=lambda c: RANK[c['status']], default=None)
            d['status'] = 'ok' if not worst or not RANK[worst['status']] else worst['status']
            d['reason'] = None if d['status'] == 'ok' else worst.get('reason') or worst['detail']
        return dict(sports=self.sports, games=self.games, players={s: p for s, p in self.players.items() if p})


# ------------------------------------------------------------------ ESPN finals
def finals(payload, sport):
    """Finished regular-season games: [{start, week, teams: [{code, id, name}]}]."""
    out = []
    for e in (payload or {}).get('events') or []:
        st = (e.get('status') or {}).get('type') or {}
        comp = (e.get('competitions') or [{}])[0]
        notes = ' '.join(str(n.get('headline') or '') for n in comp.get('notes') or [])
        if st.get('completed') is not True or 'FINAL' not in str(st.get('name')) and 'FULL_TIME' not in str(st.get('name')):
            continue
        if sport in ROUTES and ((e.get('season') or {}).get('type') != 2 or 'championship' in notes.lower() and sport == 'nba'):
            continue   # our histories are regular season only; the NBA Cup final doesn't count in them
        teams = []
        for c in comp.get('competitors') or []:
            t = c.get('team') or {}
            ab = str(t.get('abbreviation') or '').upper()
            teams.append(dict(code=CODE.get(sport, {}).get(ab, ab), id=str(t.get('id')), name=t.get('displayName') or ab))
        if len(teams) == 2 and parse_time(e.get('date')):
            out.append(dict(start=parse_time(e['date']), week=(e.get('week') or {}).get('number'), teams=teams))
    return out


def recent_finals(now, fetch=fetch_json):
    """{sport: (finished games due in our data by now, error or None)}"""
    jobs = []
    for sport, back in LOOKBACK_DAYS.items():
        route, extra = ROUTES.get(sport) or (SOCCER_ROUTE[sport], '')
        first, last = now - timedelta(days=back), now - timedelta(hours=RESULT_DUE[sport])
        days = sorted({et_date(first + timedelta(days=i)) for i in range(back + 1) if first + timedelta(days=i) <= last} | {et_date(last)})
        jobs += [(sport, ESPN.format(route=route, day=d.replace('-', ''), extra=extra)) for d in days]

    def one(job):
        try:
            return job[0], finals(fetch(job[1]), job[0]), None
        except Exception as e:
            return job[0], [], str(e)[:120]
    out = {s: ([], None) for s in LOOKBACK_DAYS}
    with ThreadPoolExecutor(8) as ex:
        for sport, games, err in ex.map(one, jobs):
            due = [g for g in games if (now - g['start']).total_seconds() >= RESULT_DUE[sport] * 3600]
            out[sport] = (out[sport][0] + due, out[sport][1] or err)
    return out


# ------------------------------------------------------------------ one check each
def check_jobs(r, sport, status, now):
    bad, stopped = [], None
    for job, limit in JOBS[sport]:
        e = (status.get('jobs') or {}).get(job) or {}
        age = hours(now, e.get('last_success'))
        if age is None:
            stopped = stopped or f'{NAMES[sport]} data has never been refreshed ({job}).'
        elif age > limit:
            stopped = stopped or f"{NAMES[sport]} data hasn't refreshed since {parse_time(e['last_success']):%b %-d} ({job})."
        if e.get('state') == 'failed':
            bad.append(f"{job}: {e.get('error') or 'failed'}")
        elif age is None or age > limit:
            bad.append(f'{job}: no recent success')
    if stopped:
        r.add(sport, 'Refreshes', 'blocked', '; '.join(bad), stopped)
    elif bad:
        r.add(sport, 'Refreshes', 'warn', '; '.join(bad) + '. The last good data is still recent enough to use.')
    else:
        r.add(sport, 'Refreshes', 'ok', f'All {count(len(JOBS[sport]), "job")} succeeded.')


def missing_results(sport, games, have):
    """Teams whose finished games aren't in our data: {team code or id: name}. have(team, game) -> bool."""
    return {t['id' if sport == 'cfb' else 'code']: t['name'] for g in games for t in g['teams'] if not have(t, g)}


def check_missing_games(r, sport, due, d, upcoming):
    games, err = due
    if err and not games:
        r.add(sport, 'Missing games', 'warn', f'ESPN could not be asked which games have finished ({err}).')
        return
    if sport == 'nfl':
        logs = d['nfl_players']
        season = max(c['season'] for c in logs['coverage'])
        have_week = {(x['team'], x['week']) for p in logs['players'] for x in p['logs'] if x['season'] == season}
        missing = missing_results(sport, games, lambda t, g: (t['code'], g['week']) in have_week)
    elif sport == 'nba':
        last = {k: v['last_date'] for k, v in d['nba_player_forecast']['teams'].items()}
        by_name = {t['team']: t['last_game'] for t in d['nba']['teams']}
        missing = missing_results(sport, games, lambda t, g: min(last.get(t['code'], ''), by_name.get(t['name'], last.get(t['code'], ''))) >= et_date(g['start']))
    else:
        last = {str(t['team_id']): t['last_date'] for t in d['cfb']['forecast_state']['teams']}
        # FCS teams aren't in our data at all, and a game against one isn't used.
        games = [g for g in games if all(t['id'] in last for t in g['teams'])]
        missing = missing_results(sport, games, lambda t, g: last[t['id']] >= et_date(g['start']))
    if not missing:
        r.add(sport, 'Missing games', 'ok', f'Every finished game ESPN lists is in our data ({count(len(games), "recent game")} checked).')
        return
    hit = 0
    for g in upcoming:
        names = [missing[k] for k in g['team_keys'] if k in missing]
        if names:
            hit += 1
            r.game(g, 'blocked', f"The latest result for the {' and '.join(dict.fromkeys(names))} isn't in our data yet.", 'Missing games')
    r.add(sport, 'Missing games', 'warn', f'Latest result missing for {some(sorted(set(missing.values())))}. {count(hit, "coming game")} held back.')


def check_missing_soccer(r, sport, due, d):
    games, err = due
    if err:
        r.add(sport, 'Missing games', 'warn', f'ESPN could not be asked which matches have finished ({err}).')
        return
    if not games:
        r.add(sport, 'Missing games', 'ok', 'No recent finished matches to check.')
        return
    first = min(et_date(g['start']) for g in games)
    have = sum(x['date'] >= first for x in d[sport]['results'])
    gone = len(games) - have
    if gone <= 0:
        r.add(sport, 'Missing games', 'ok', f'Every finished match ESPN lists is in our data ({len(games)} checked).')
    else:
        text = f'{gone} of {len(games)} recent matches are missing from our data.'
        r.add(sport, 'Missing games', 'blocked' if gone >= 5 else 'warn', text, f'{NAMES[sport]}: {text}')


def check_missing_cdl(r, d, now):
    from recommend import cdl_key   # recommend.py imports this file
    late = [m for m in d['cdl']['upcoming'] if (hours(now, m['date']) or 0) > 48]
    if late:
        r.add('cdl', 'Missing games', 'warn', f"{count(len(late), 'match')[:-1] + 'es' if len(late) > 1 else '1 match'} played more than 2 days ago still have no result.")
        gone = {t for m in late for t in (m['team1'], m['team2'])}
        for m in d['cdl']['upcoming']:
            names = [t for t in (m['team1'], m['team2']) if t in gone]
            if names and m not in late:
                r.game(dict(key=cdl_key(m, parse_time(m['date'])), sport='cdl', start=parse_time(m['date']), game=f"{m['team1']} vs {m['team2']}"), 'blocked', f"The latest result for {' and '.join(names)} isn't in our data yet.", 'Missing games')
    else:
        r.add('cdl', 'Missing games', 'ok', 'Every scheduled match that should be over has a result.')


def check_players(r, sport, d, upcoming):
    """Missing players and duplicate records in the player history, and impossible box scores."""
    f = d[f'{sport}_players']
    slot = (lambda x: (x['season'], x['week'])) if sport == 'nfl' else (lambda x: (x['date'], x['game_id']))
    latest_season = max(x['season'] for p in f['players'] for x in p['logs'])
    dup, odd, records, last, per = 0, {}, 0, {}, {}
    ids = [p['id'] for p in f['players']]
    for p in f['players']:
        seen = set()
        for x in p['logs']:
            records += 1
            k = slot(x)
            dup += k in seen
            seen.add(k)
            if x['season'] == latest_season:
                last[x['team']] = max(last.get(x['team'], k), k)
                per[(x['team'], k)] = per.get((x['team'], k), 0) + 1
                for m, (lo, hi) in LIMITS[sport].items():
                    v = x.get(m)
                    if v is not None and not (finite(v) and lo <= v <= hi):
                        odd[p['name']] = f"{m.replace('_', ' ')} {v}"
                for a, b in PARTS[sport]:
                    if finite(x.get(a)) and finite(x.get(b)) and x[a] > x[b]:
                        odd[p['name']] = f'{a} {x[a]:g} above {b} {x[b]:g}'
    dup += len(ids) - len(set(ids))
    r.add(sport, 'Duplicate records', 'blocked' if dup else 'ok', f'{count(dup, "duplicate")} in {records:,} player records.' if dup else f'None in {records:,} player records.',
          f'{NAMES[sport]} player history has {count(dup, "duplicate record")}.' if dup else None)
    if odd:
        for name, why in odd.items():
            r.players[sport][name] = f"{name}'s stats include an impossible value ({why})."
        r.add(sport, 'Unexpected stats', 'warn', 'Impossible values for ' + some(f'{n} ({w})' for n, w in odd.items()) + '. Their props are held back.')
    else:
        r.add(sport, 'Unexpected stats', 'ok', 'All of this season’s box scores are inside possible limits.')
    if sport not in MIN_PLAYERS:
        cov = (f.get('coverage') or [{}])[-1]
        gap = (cov.get('expected_games') or 0) - (cov.get('games_with_offensive_stats') or 0)
        r.add(sport, 'Missing players', 'warn' if gap else 'ok', f'{count(gap, "game")} without player stats.' if gap else f"All {cov.get('expected_games')} games this season have player stats.")
        return
    thin = {t: per[(t, k)] for t, k in last.items() if per[(t, k)] < MIN_PLAYERS[sport]}
    for g in upcoming:
        for t, name in zip((g['away'], g['home']), g['names']):
            if t in thin or t not in last:
                r.game(g, 'blocked', f'Player stats for the {name} are incomplete ({thin.get(t, 0)} players in its latest game).', 'Missing players')
    r.add(sport, 'Missing players', 'warn' if thin else 'ok', 'Too few players in the latest game for ' + some(sorted(thin)) + '.' if thin else f'All {len(last)} teams have a full list in their latest game.')


def check_teams(r, sport, d):
    """A player our data puts on one team while a newer source puts them on another."""
    if sport == 'nba':
        ours = {norm_name(p['name']): p for p in d['nba_player_forecast']['players']}
        now_on = {x['player']: CODE['nba'].get(t['abbreviation'], t['abbreviation']) for t in d['nba_injuries']['teams'] for x in t['players'] if t.get('abbreviation')}
        source = "ESPN's injury report"
    else:
        roster = {norm_name(p['name']): p['team'] for m in d['nfl_yards']['models'].values() for p in m['players']}
        # The yardage projections already use the current roster, so only the other stats can carry an old team.
        ours = {norm_name(p['name']): dict(name=p['name'], team=roster.get(norm_name(p['name']), p['team'])) for p in d['nfl_players']['players']}
        now_on = {x['player']: x['team'] for x in (d['daily_picks'].get('picks') or []) + (d['daily_picks'].get('parlay_pool') or []) if x.get('player') and x.get('team') and x.get('sport') == 'nfl'}
        source = 'Kalshi'
    checked = [(n, t, ours[norm_name(n)]['team']) for n, t in now_on.items() if norm_name(n) in ours]
    wrong = [x for x in checked if x[1] != x[2]]
    for n, t, old in wrong:
        r.players[sport][n] = f'{n} is listed with {t}, but our data still has {old}.'
    r.add(sport, 'Player teams', 'warn' if wrong else 'ok', some(f'{n} ({old} in our data, {t} now)' for n, t, old in wrong) + '. Their props are held back.' if wrong
          else f'{count(len(checked), "player")} match {source}.' if checked else f'No players to compare with {source} right now.')


def check_lineups(r, sport, d, upcoming):
    if sport != 'nfl':
        r.add(sport, 'Starting lineups', 'none', 'No free source of confirmed lineups is connected.' if sport != 'cfb' else 'No free source of college starters is connected.')
        return
    bad = 0
    for g in upcoming:
        for side, team in zip(('away', 'home'), g['names']):
            qb = g['raw'].get(side + '_qb')
            out = {norm_name(x['player']) for x in g['raw'].get(side + '_injuries') or [] if x.get('status') in ('Out', 'Injured Reserve')}
            why = f'No starting quarterback is listed for the {team}.' if not qb else \
                f'{qb} is listed as the starting quarterback for the {team} but is also ruled out, and no replacement is listed yet.' if norm_name(qb) in out else None
            if why:
                bad += 1
                r.game(g, 'blocked', why, 'Starting lineups')
    r.add(sport, 'Starting lineups', 'warn' if bad else 'ok', f'{count(bad, "team")} without a usable starting quarterback.' if bad else
          f'Both quarterbacks are listed and available in {count(len(upcoming), "coming game")}.' if upcoming else 'No coming games in the picks file.')


def check_injuries(r, sport, d, upcoming, now):
    if sport == 'nba':
        age = hours(now, d['nba_injuries']['generated_at'])
        state = 'blocked' if age > 24 else 'warn' if age > 6 else 'ok'
        r.add(sport, 'Injury report', state, f'Updated {age:.0f} hours ago.' if age >= 1 else 'Updated within the last hour.', f'The NBA injury report is {age:.0f} hours old.')
    elif sport == 'nfl':
        empty = []
        for g in upcoming:
            if (g['start'] - now).total_seconds() < 36 * 3600:
                empty += [g[s] for s in ('away', 'home') if not g['raw'].get(s + '_injuries')]
        r.add(sport, 'Injury report', 'warn' if empty else 'ok', 'No injuries listed for ' + some(empty) + ' within 36 hours of kickoff.' if empty else 'Every team playing soon has an injury report.')
    else:
        r.add(sport, 'Injury report', 'none', 'No free injury source is connected.')


def kalshi_errors(f, cdl):
    """Price lists Kalshi did not send, in plain words. The NFL and CDL prices come in one file (daily_picks)."""
    out = []
    for e in f.get('kalshi_errors') or []:
        series, why = (str(e.get('series') or 'a market'), str(e.get('error') or '')) if isinstance(e, dict) else ('a market', str(e))
        if ('KXCOD' in series + why) == cdl:
            out.append(f"Kalshi didn't send {series} prices ({'too many requests' if '429' in why else why.split(': ')[-1] or 'no reason given'})")
    return [some(out)] if out else []


def check_prices(r, sport, f, upcoming, now):
    age = hours(now, f.get('kalshi_retrieved_at') or f.get('generated_at'))
    if age is None or age > PRICE_MAX_HOURS:
        text = 'Kalshi prices have no time on them.' if age is None else f'Kalshi prices are {age:.0f} hours old.'
        r.add(sport, 'Market prices', 'blocked', text, text)
        return
    broken, empty, no_line = 0, 0, 0
    for g in upcoming:
        q = list(((g['raw'].get('quotes') or {}).get('winner') or {}).values())
        if not q:
            empty += 1
        elif any(not (finite(x.get('bid')) and finite(x.get('ask')) and 0 <= x['bid'] <= x['ask'] <= 1) for x in q) or \
                len(q) == 2 and abs(sum((x['bid'] + x['ask']) / 2 for x in q) - 1) > 0.1:
            broken += 1
            r.game(g, 'blocked', "Kalshi's prices for the two teams don't add up, so they may be wrong or out of date.", 'Market prices')
        line = g['raw'].get('line') if sport == 'cfb' else g['raw'].get('line_spread_home') if sport == 'nfl' else True
        if line is None and (g['start'] - now).days < LINE_DAYS:
            no_line += 1
            r.game(g, 'blocked', 'No sportsbook line is available for this game.', 'Market prices')
    bits = [t for n, t in ((broken, f'{count(broken, "game")} with prices that don’t add up'), (no_line, f'{count(no_line, "game")} without a sportsbook line'),
                           (empty, f'{count(empty, "game")} without a winner price')) if n] + kalshi_errors(f, cdl=False)
    r.add(sport, 'Market prices', 'warn' if bits else 'ok', '; '.join(bits) + '.' if bits else f'Prices are current for {count(len(upcoming), "coming game")}.')


def check_forecasts(r, sport, upcoming):
    big, lo, hi = FORECAST[sport]
    odd = 0
    for g in upcoming:
        m = (g['raw'].get('team_model') if sport == 'cfb' else g['raw'].get('model')) or {}
        margin, total = m.get('home_margin'), m.get('total')
        if (margin is not None and not (finite(margin) and abs(margin) <= big)) or (total is not None and not (finite(total) and lo <= total <= hi)):
            odd += 1
            r.game(g, 'blocked', 'Our projected score for this game is outside anything realistic, so the data behind it is suspect.', 'Projected scores')
    r.add(sport, 'Projected scores', 'warn' if odd else 'ok', f'{count(odd, "game")} outside realistic limits.' if odd else 'All inside realistic limits.')


def check_season(r, sport, d, due, upcoming):
    """Regular season and postseason kept apart: histories hold regular-season games only."""
    if sport == 'nba':
        other = sum(x['game_id'][:3] != '002' for p in d['nba_players']['players'] for x in p['logs'])
        r.add(sport, 'Season type', 'blocked' if other else 'ok', f'{count(other, "record")} not from the regular season.' if other else 'Player history is regular season only.', 'NBA player history mixes in games that are not regular season.')
    elif sport == 'nfl':
        other = sum(not 1 <= x['week'] <= 18 for p in d['nfl_players']['players'] for x in p['logs'])
        r.add(sport, 'Season type', 'blocked' if other else 'ok', f'{count(other, "record")} outside weeks 1 to 18.' if other else 'Player history is regular season only.', 'NFL player history mixes in games that are not regular season.')
    else:
        end = (d['cfb'].get('latest_completed_game') or '')
        wrong = [g for g in upcoming if g['raw'].get('postseason') is False and et_date(g['start'])[5:] >= '12-15']
        for g in wrong:
            r.game(g, 'blocked', 'This bowl game is marked as a regular-season game in our data.', 'Season type')
        late = end[5:] >= '12-15' or end[5:7] == '01'
        r.add(sport, 'Season type', 'blocked' if late else 'warn' if wrong else 'ok', f'Bowl games have been mixed into the regular-season data (latest {end}).' if late else
              f'{count(len(wrong), "bowl game")} marked as regular season.' if wrong else 'Bowl games are kept out of the regular-season data.')


def check_duplicate_games(r, sport, rows):
    seen, twice = set(), set()
    for g in rows:
        if g['key'] in seen:
            twice.add(g['key'])
            r.game(g, 'blocked', 'This game appears twice in our data.', 'Duplicate games')
        seen.add(g['key'])
    r.add(sport, 'Duplicate games', 'warn' if twice else 'ok', f'{count(len(twice), "game")} listed twice.' if twice else 'None.')


# ------------------------------------------------------------------ everything
def upcoming_games(sport, f, now):
    """Games in a picks file that haven't started, with the site's game key."""
    from recommend import NFL_TEAMS   # recommend.py imports this file
    out = []
    for g in f.get('games') or []:
        start = parse_time(g.get('kickoff_utc') or g.get('start'))
        if g.get('sport', sport) != sport or g.get('fcs'):
            continue
        if start is None:   # no kickoff time yet: noon Eastern on the listed day
            start = parse_time(g['date'] + 'T17:00:00Z')
        if start <= now:
            continue
        names = [g.get(k + '_name') or (NFL_TEAMS.get(g[k]) if sport == 'nfl' else None) or g[k] for k in ('away', 'home')]
        out.append(dict(key=f"{sport}:{et_date(start)}:{g['away']}@{g['home']}", sport=sport, game=f'{names[0]} at {names[1]}', names=names, start=start, away=g['away'], home=g['home'], raw=g, team_keys=[g['away'], g['home']]))
    return out


def build(d, status, now=None, fetch=fetch_json, offline=False):
    now = now or datetime.now(timezone.utc)
    r = Report()
    due = {s: ([], 'offline') for s in LOOKBACK_DAYS} if offline else recent_finals(now, fetch)
    picks = dict(nfl=d.get('daily_picks') or {}, nba=d.get('nba_picks') or {}, cfb=d.get('cfb_picks') or {})

    def run(sport, name, fn, *a):
        """A check that can't run is reported, and never stops the others."""
        try:
            fn(r, *a)
        except Exception as e:
            r.add(sport, name, 'warn', f'This check could not run ({type(e).__name__}: {str(e)[:100]}).')

    for s in SPORTS:
        run(s, 'Refreshes', check_jobs, s, status, now)
    for s in ('nfl', 'nba', 'cfb'):
        up = upcoming_games(s, picks[s], now)
        if s == 'cfb':   # college codes differ between sites, so teams are matched by id
            team = {cfb_norm(t['team']): str(t['team_id']) for t in ((d.get('cfb') or {}).get('forecast_state') or {}).get('teams', [])}
            for g in up:
                g['team_keys'] = [team.get(cfb_norm(g['raw'].get(k))) for k in ('away_name', 'home_name')]
        run(s, 'Missing games', check_missing_games, s, due[s], d, up)
        run(s, 'Player history', check_players, s, d, up)
        run(s, 'Duplicate games', check_duplicate_games, s, up)
        if s != 'cfb':
            run(s, 'Player teams', check_teams, s, d)
        else:
            r.add(s, 'Player teams', 'none', 'No free source of current college rosters is connected.')
        run(s, 'Starting lineups', check_lineups, s, d, up)
        run(s, 'Injury report', check_injuries, s, d, up, now)
        run(s, 'Projected scores', check_forecasts, s, up)
        run(s, 'Market prices', check_prices, s, picks[s], up, now)
        run(s, 'Season type', check_season, s, d, due[s], up)
    run('cdl', 'Missing games', check_missing_cdl, d, now)
    if d.get('daily_picks'):
        bits = kalshi_errors(d['daily_picks'], cdl=True)
        r.add('cdl', 'Market prices', 'warn' if bits else 'ok', '; '.join(bits) + '.' if bits else 'Kalshi sent its CDL prices.')
    for s in ('laliga', 'epl'):
        run(s, 'Missing games', check_missing_soccer, s, due[s], d)
        soccer = [g for g in (d.get(s) or {}).get('upcoming') or [] if not g.get('started')]
        run(s, 'Duplicate games', check_duplicate_games, s, [dict(key=g['event_ticker'], sport=s, start=parse_time(g.get('kickoff') or g['date']), game=f"{g['away_short']} at {g['home_short']}") for g in soccer if g.get('event_ticker')])
    through = dict(nfl=(d.get('nfl') or {}).get('latest_completed_game'), nba=(d.get('nba') or {}).get('latest_completed_game'), cfb=(d.get('cfb') or {}).get('latest_completed_game'),
                   **{s: str((d.get(s) or {}).get('data_through') or '')[:10] or None for s in ('cdl', 'laliga', 'epl')})
    for s in SPORTS:
        r.sports[s]['data_through'] = through[s]
    return dict(schema_version=1, generated_at=now.isoformat(timespec='seconds'), **r.finish(),
                note='Blocked games get no recommendation until the data is fixed. Warnings are shown but change nothing.')


def block_reason(health, sport, key=None, now=None, player=None):
    """Plain sentence saying why this game (or player) must get no recommendation, or None.
    A missing file means the checks haven't run yet, so nothing is held back."""
    if not health:
        return None
    now = now or datetime.now(timezone.utc)
    age = hours(now, health.get('generated_at'))
    if age is None or age > HEALTH_MAX_HOURS:
        return "Our automatic data checks haven't run recently, so nothing is recommended until they do."
    s = (health.get('sports') or {}).get(sport) or {}
    if s.get('status') == 'blocked':
        return s.get('reason')
    g = (health.get('games') or {}).get(key) or {}
    if g.get('status') == 'blocked':
        return g.get('reason')
    if player:
        want = norm_name(player)
        return next((why for n, why in ((health.get('players') or {}).get(sport) or {}).items() if norm_name(n) == want), None)
    return None


def validate(d):
    if d.get('schema_version') != 1 or set(d.get('sports') or {}) != set(SPORTS):
        raise ValueError('Data check file is incomplete')
    if any(not s['checks'] for s in d['sports'].values()):
        raise ValueError('A sport has no data checks')
    return dict(data_through=d['generated_at'], blocked_sports=[s for s, x in d['sports'].items() if x['status'] == 'blocked'],
                blocked_games=sum(g['status'] == 'blocked' for g in d['games'].values()), warnings=sum(c['status'] == 'warn' for x in d['sports'].values() for c in x['checks']))


FILES = ('nfl', 'nfl_players', 'nfl_yards', 'daily_picks', 'nba', 'nba_players', 'nba_player_forecast', 'nba_injuries', 'nba_picks', 'cfb', 'cfb_players', 'cfb_picks', 'cdl', 'laliga', 'epl')


def load(folder):
    out = {}
    for name in FILES:
        try:
            out[name] = json.loads((folder / f'{name}_results.json').read_text())
        except (OSError, ValueError):
            pass   # the checks that need it report that they could not run
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true', help='do not ask ESPN which games finished')
    a = ap.parse_args()
    try:
        status = json.loads((ROOT / 'refresh_status.json').read_text())
    except (OSError, ValueError):
        status = {}
    d = build(load(ROOT), status, offline=a.offline)
    out = ROOT / OUTPUT
    tmp = out.with_suffix('.tmp')
    tmp.write_text(json.dumps(d, indent=1, allow_nan=False))
    tmp.replace(out)
    for s, x in d['sports'].items():
        for c in x['checks']:
            if RANK[c['status']]:
                print(f"{s} {c['status']}: {c['name']}: {c['detail']}")
    for k, g in d['games'].items():
        print(f"{k} {g['status']}: {g['reason']}")
    print(f'Saved {out}')


if __name__ == '__main__':
    main()
