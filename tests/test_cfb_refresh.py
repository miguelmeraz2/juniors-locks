"""v0.21.38: college football refreshes stay inside the free request limit and survive HTTP 429."""
import datetime as dt
import io
import json
import os
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))
import cfb  # noqa: E402
import cfb_picks  # noqa: E402
import cfb_players  # noqa: E402
import cfbd  # noqa: E402
import refresh_all  # noqa: E402

NOW = dt.datetime(2026, 12, 24, 20, tzinfo=dt.timezone.utc)


def game(i, start, done=True, **kw):
    return dict(dict(id=i, season=2026, seasonType='regular', completed=done, homeClassification='fbs', awayClassification='fbs',
                     homePoints=21 if done else None, awayPoints=14 if done else None, neutralSite=False, startDate=start,
                     homeTeam='A', awayTeam='B', homeId=1, awayId=2), **kw)


def save(path, data, at):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data))
    os.utime(path, (at.timestamp(), at.timestamp()))


def refuse(code, calls):
    def urlopen(req, timeout=None):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, code, 'Too Many Requests', {}, io.BytesIO(b''))
    return urlopen


def test_a_429_stops_further_requests(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cfbd.urllib.request, 'urlopen', refuse(429, calls))
    for _ in range(3):
        with pytest.raises(cfbd.Unavailable, match='429'):
            cfbd.get('/games', {}, 'k', cache=tmp_path)
    assert len(calls) == 1
    u = cfbd.usage(tmp_path)
    assert u['calls'] == 1 and cfbd.blocked(tmp_path)
    assert cfbd.blocked(tmp_path, now=cfbd.now_utc() + dt.timedelta(hours=7)) is None


def test_the_count_starts_over_each_month_and_keeps_requests_for_scores(tmp_path):
    cfbd._save(tmp_path, dict(month='2026-12', calls=900, blocked_until='2026-12-31T23:00:00+00:00'))
    before = dt.datetime(2026, 12, 20, tzinfo=dt.timezone.utc)
    assert 'refused' in cfbd.blocked(tmp_path, now=before)
    assert cfbd.usage(tmp_path, dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc))['calls'] == 0
    cfbd._save(tmp_path, dict(month='2026-12', calls=900, blocked_until=None))
    assert cfbd.blocked(tmp_path, optional=True, now=before) and cfbd.blocked(tmp_path, now=before) is None


def test_finished_season_needs_no_download(tmp_path, monkeypatch):
    monkeypatch.setattr(cfb, 'fetch', lambda *a: pytest.fail('downloaded'))
    p = tmp_path / 'cache' / 'g.json'
    save(p, [game(1, '2026-12-12T20:00:00Z'), game(2, '2026-09-05T20:00:00Z', done=False)], NOW - dt.timedelta(days=1))
    assert cfb.current_season(p, 2026, 'k', NOW)[1].startswith('saved')  # game 2 was cancelled in September


def test_old_but_complete_file_survives_a_refused_download(tmp_path, monkeypatch):
    def no(*a): raise cfbd.Unavailable('429')
    monkeypatch.setattr(cfb, 'fetch', no)
    p = tmp_path / 'cache' / 'g.json'
    save(p, [game(1, '2026-12-12T20:00:00Z')], NOW - dt.timedelta(days=9))
    assert cfb.current_season(p, 2026, 'k', NOW)[1] == 'saved file, complete'


def test_missing_finished_games_still_fail(tmp_path, monkeypatch):
    def no(*a): raise cfbd.Unavailable('429')
    monkeypatch.setattr(cfb, 'fetch', no)
    p = tmp_path / 'cache' / 'g.json'
    save(p, [game(1, '2026-12-12T20:00:00Z'), game(2, '2026-12-23T20:00:00Z', done=False)], NOW - dt.timedelta(days=2))
    with pytest.raises(ValueError, match='1 finished games are missing'):
        cfb.current_season(p, 2026, 'k', NOW)


def player_week(ids):
    return [dict(id=i, teams=[dict(team='A', categories=[dict(name='rushing', types=[dict(name='YDS', athletes=[dict(id='7', name='X', stat='50')])])])]) for i in ids]


def test_player_week_is_reused_only_when_complete_and_settled(tmp_path):
    games = {str(g['id']): g for g in cfb.normalize([game(1, '2026-12-05T20:00:00Z'), game(2, '2026-12-06T01:00:00Z')], 2026)}
    p = tmp_path / 'w.json'
    assert cfb_players.saved_week(p, games) is None
    save(p, player_week([1]), NOW)
    assert cfb_players.saved_week(p, games) is None          # game 2 is missing
    save(p, player_week([1, 2]), NOW)
    assert cfb_players.saved_week(p, games)[2] is True
    save(p, player_week([1, 2]), dt.datetime(2026, 12, 7, tzinfo=dt.timezone.utc))
    assert cfb_players.saved_week(p, games)[2] is False      # corrections may still come


def event(i=401, spread=-5.5, **kw):
    team = lambda side, tid, name: dict(homeAway=side, team=dict(id=str(tid), location=name))
    odds = [dict(provider=dict(name='DraftKings'), spread=spread, overUnder=50.5)] if spread is not None else [None]
    return dict(id=str(i), date='2026-12-25T00:00Z', season=dict(type=3),
                competitions=[dict(neutralSite=True, competitors=[team('home', 2439, 'UNLV'), team('away', 21, 'San Diego State')], odds=odds,
                                   notes=[dict(headline='Hawaii Bowl')])], **kw)


def test_espn_schedule_and_line():
    games, lines = cfb_picks.espn_games(dict(events=[event(), event(402, None)]))
    assert games[0]['homeId'] == 2439 and games[0]['seasonType'] == 'postseason' and games[0]['notes'] == 'Hawaii Bowl'
    assert lines == {401: dict(spread_home=5.5, total=50.5, provider='DraftKings')}  # home favoured by 5.5


def test_espn_updates_saved_games_and_a_failed_day_keeps_them():
    saved = [dict(id=401, homeId=2439, awayId=21, homeTeam='UNLV', awayTeam='San Diego State', startDate='old', venue='V'), dict(id=5, homeId=1, awayId=2)]
    def get(day):
        if day == 'bad': raise OSError('down')
        return dict(events=[event()])
    sched, lines, at = cfb_picks.add_espn(saved, {401: 'old', 5: 'kept'}, ['good', 'bad'], get)
    by = {g['id']: g for g in sched}
    assert by[401]['startDate'] == '2026-12-25T00:00Z' and by[401]['venue'] == 'V' and 5 in by
    assert lines[401]['spread_home'] == 5.5 and lines[5] == 'kept' and at
    assert cfb_picks.add_espn(saved, {}, ['bad'], get)[2] is None


def test_saved_copy_is_used_when_the_download_is_refused(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cfbd.urllib.request, 'urlopen', refuse(429, calls))
    save(tmp_path / 'x.json', [1], cfbd.now_utc() - dt.timedelta(hours=30))
    assert cfb_picks.cached(tmp_path, 'x.json', '/lines', {}, 'k', 12, False)[0] == [1]
    assert cfb_picks.cached(tmp_path, 'y.json', '/lines', {}, 'k', 12, False) == (None, None)
    save(tmp_path / 'x.json', [2], cfbd.now_utc() - dt.timedelta(hours=1))
    assert cfb_picks.cached(tmp_path, 'x.json', '/lines', {}, 'k', 12, False)[0] == [2]
    assert len(calls) == 1


def test_failure_reason_shows_the_cause_without_secrets(tmp_path):
    log = tmp_path / 'j.log'
    log.write_text('start\nCFB refresh failed: HTTP 429 key=SECRET\n\n')
    e = subprocess.CalledProcessError(1, 'x')
    assert refresh_all.failure_reason(e, log, dict(CFBD_API_KEY='SECRET')) == 'CFB refresh failed: HTTP 429 key=***'
    assert refresh_all.failure_reason(ValueError('bad'), log, {}) == 'bad'
