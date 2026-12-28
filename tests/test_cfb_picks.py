"""v0.21.10 college football Kalshi picks: synthetic end-to-end checks (no network)."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'model'))
import cfb  # noqa: E402
import cfb_picks as cp  # noqa: E402
from cfb_research import forecast_state  # noqa: E402

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


def history(seed=3):
    """Four seasons of a 40-team league; returns CFBD-style raw games per year, closing lines and strengths."""
    rng = np.random.default_rng(seed)
    teams = [(i, f'Team {i}', 'Conf ' + 'ABCD'[i % 4]) for i in range(1, 41)]
    power = {i: rng.normal(0, 10) for i, _, _ in teams}
    raw, lines, gid = {}, [], 1000
    for y in (2022, 2023, 2024, 2025, 2026):
        raw[y] = []
        for week in range(12):
            order = rng.permutation(len(teams))
            for k in range(0, len(order), 2):
                (h, hn, hc), (a, an, ac) = teams[order[k]], teams[order[k + 1]]
                exp = power[h] - power[a] + 3
                m = int(round(exp + rng.normal(0, 14))) or 1
                tot = int(round(55 + rng.normal(0, 14)))
                hp = max(0, (tot + m) // 2); ap = max(0, hp - m)
                day = f'{y}-09-{1 + week * 2:02d}T19:00:00.000Z' if week < 15 else None
                gid += 1
                raw[y].append(dict(id=gid, season=y, seasonType='regular', completed=True, homeClassification='fbs', awayClassification='fbs',
                                   homePoints=hp, awayPoints=ap, neutralSite=False, startDate=day, homeTeam=hn, awayTeam=an,
                                   homeId=h, awayId=a, homeConference=hc, awayConference=ac))
                lines.append(dict(id=gid, lines=[dict(provider='consensus', spread=-round(exp * 2) / 2, overUnder=55.5)]))
    return teams, raw, lines


@pytest.fixture(scope='module')
def world():
    teams, raw, lines = history()
    games = [g for y in raw for g in cfb.normalize(raw[y], y)]
    hist_lines = cp.lines_by_game(lines)
    played = [g for y in raw for g in cfb.every_game(raw[y], y)]
    cal = cp.backtest(games, played, hist_lines)
    state = forecast_state(games, played)
    return dict(teams=teams, games=games, cal=cal, results=dict(forecast_state=state, latest_completed_game=max(g['date'] for g in games)))


def market(series, ev, teams, kind, team=None, strike=None, bid=0.5, ask=0.52, oi=5000):
    sfx = (team or '') + ('' if strike is None else str(int(strike + 0.5)))
    return dict(ticker=f'{series}-{ev}-{sfx}', event=f'{series}-{ev}', series=series, sport='cfb', kind=kind, stat=None,
                title=f'{team} wins' if kind == 'moneyline' else 'x', yes_label=team, date='2026-12-19', event_teams=teams,
                strike=strike, yes_bid=bid, yes_ask=ask, no_bid=round(1 - ask, 2), no_ask=round(1 - bid, 2), last=None, volume=1e4,
                open_interest=oi, occurs='2026-12-19T23:30:00Z', close_time=None, status='active', team=team,
                away_code=teams[:2], home_code=teams[2:], fee_multiplier=1.0, url='https://kalshi.com/x')


def slate(flag_gap=0.30):
    """Four Dec 19 games between teams the line rates a few points apart. Game 1 normal (some Kalshi
    spreads underpriced), game 2 listed home-first on Kalshi, game 3 Kalshi far from the line, game 4 FCS."""
    from math import erf, sqrt
    rng = np.random.default_rng(3)
    power = {i: rng.normal(0, 10) for i in range(1, 41)}
    pairs = [(a, h) for a in power for h in power if a < h and 3 <= power[h] - power[a] + 3 <= 10][:3]
    cdf = lambda x: 0.5 * (1 + erf(x / (14 * sqrt(2))))
    ms, sched, lines = [], [], {}
    codes = [('AA', 'BB'), ('DD', 'CC'), ('EE', 'FF')]
    for n, ((a, h), (ca, ch)) in enumerate(zip(pairs, codes)):
        line = round((power[h] - power[a] + 3) * 2) / 2
        teams = ca + ch
        ev = '26DEC19' + teams
        home_code = ch if n != 1 else ca  # game 2: Kalshi lists the home team first
        away_code = ca if n != 1 else ch
        hw = cdf(line) + (flag_gap if n == 2 else 0)
        hw = min(hw, 0.97)
        names = {home_code: f'Team {h}', away_code: f'Team {a}'}
        for code, w in ((home_code, hw), (away_code, 1 - hw)):
            m = market('KXNCAAFGAME', ev, teams, 'moneyline', code, bid=round(w - 0.01, 2), ask=round(w + 0.01, 2))
            m['yes_label'] = names[code]
            ms.append(m)
        for k in (0.5, 3.5, 7.5, 14.5):
            fair = cdf(line - k)
            off = -0.06 if (n == 0 and k in (0.5, 3.5)) else 0.02
            ms.append(market('KXNCAAFSPREAD', ev, teams, 'spread', home_code, k, bid=round(fair + off - 0.02, 2), ask=round(fair + off, 2)))
        for k in (42.5, 45.5, 52.5, 59.5):
            fair = 1 - cdf(k - 52.5)
            off = -0.05 if (n == 1 and k == 42.5) else 0.02
            ms.append(market('KXNCAAFTOTAL', ev, teams, 'total', None, k, bid=round(fair + off - 0.02, 2), ask=round(fair + off, 2)))
        sched.append(dict(id=9001 + n, seasonType='postseason', startDate='2026-12-19T20:00:00.000Z', neutralSite=False, notes='CFP First Round',
                          homeTeam=f'Team {h}', awayTeam=f'Team {a}', homeId=h, awayId=a, homeClassification='fbs', awayClassification='fbs', venue='Stadium'))
        lines[9001 + n] = dict(spread_home=line, total=52.5, provider='consensus')
    for code in ('GG', 'HH'):
        m = market('KXNCAAFGAME', '26DEC19GGHH', 'GGHH', 'moneyline', code, bid=0.49, ask=0.51)
        m['yes_label'] = {'GG': 'Ga St.', 'HH': 'Hb St.'}[code]
        ms.append(m)
    sched.append(dict(id=9004, seasonType='postseason', startDate='2026-12-19T20:00:00.000Z', neutralSite=False, notes='FCS Playoffs',
                      homeTeam='Hb State', awayTeam='Ga State', homeId=99, awayId=98, homeClassification='fcs', awayClassification='fcs'))
    snap = dict(retrieved_at='2026-12-19T11:00:00+00:00', markets=ms, errors=[], fee_note='fee')
    return snap, sched, lines, pairs


def test_names_match_kalshi_and_cfbd():
    assert cp.norm('Boise St.') == cp.norm('Boise State')
    assert cp.norm('Miami (FL)') == cp.norm('Miami')
    assert cp.norm('Miami (OH)') != cp.norm('Miami')
    assert cp.norm('Appalachian St.') == cp.norm('App State')
    assert cp.norm('San José State') == cp.norm('San Jose St.')
    assert cp.norm("Hawai'i") == cp.norm('Hawaii')


def test_line_uses_consensus_and_home_sign():
    ln = cp.pick_line([dict(provider='Bovada', spread=-6.5, overUnder=50), dict(provider='consensus', spread=-7, overUnder=51.5)])
    assert ln == dict(spread_home=7.0, total=51.5, provider='consensus')
    assert cp.pick_line([dict(provider='x', spread=None)]) is None


def test_backtest_is_season_forward(world):
    cal = world['cal']
    assert cal and cal['games'] >= 300
    assert all(0 <= f['w'] <= 1 for f in cal['folds'])
    assert min(f['season'] for f in cal['folds']) > min(cal['seasons'])
    assert 0 <= cal['weights']['margin'] <= 1


def test_picks_parlay_and_flags(world):
    snap, sched, lines, pairs = slate()
    out = cp.build(snap, '2026-12-19', sched, lines, world['results'], world['cal'], {}, now=NOW)
    games = {g['key']: g for g in out['games']}
    assert len(games) == 4
    # Kalshi listed the home team (Team 4) first; the schedule wins.
    cd = games['cfb:2026-12-19:DDCC']
    assert (cd['away_name'], cd['home_name']) == (f'Team {pairs[1][0]}', f'Team {pairs[1][1]}')
    assert (cd['away'], cd['home']) == ('CC', 'DD')  # Kalshi codes, as kalshi_sport.js matches them
    # FCS and the game whose Kalshi price is far from the line give no legs.
    assert games['cfb:2026-12-19:GGHH']['fcs'] and not games['cfb:2026-12-19:GGHH']['legs']
    assert games['cfb:2026-12-19:EEFF']['flags'] and not games['cfb:2026-12-19:EEFF']['legs']
    assert all(lg['game_key'] not in ('cfb:2026-12-19:EEFF', 'cfb:2026-12-19:GGHH') for lg in out['picks'])
    assert all(lg['edge'] > 0 for lg in out['picks'])
    # Model picks: near even money only, at most 4, one per game, best edge first.
    top = out['top_picks']
    assert len(top) <= 4 and len({lg['game_key'] for lg in top}) == len(top)
    assert all(cp.TOP_PRICE[0] <= lg['ask'] <= cp.TOP_PRICE[1] for lg in top)
    assert [lg['edge'] for lg in top] == sorted([lg['edge'] for lg in top], reverse=True)
    assert top, 'the underpriced spread in game 1 should be a pick'
    p = out['parlay']
    assert p, 'a ~2x parlay should exist'
    if p:
        assert 0.45 <= p['price_product'] <= 0.55
        assert all(lg['model_prob'] > lg['ask'] + lg['fee'] for lg in p['legs'])
        assert len({lg['game_key'] for lg in p['legs']}) == len(p['legs'])
        assert 1.8 <= p['payout_multiple'] <= 2.23
    # Win chances add up; spread chances fall as the margin needed rises.
    ab = games['cfb:2026-12-19:AABB']
    assert abs(sum(ab['win'].values()) - 1) < 1e-3
    assert ab['outlook'] and ab['outlook']['favourite'] == f'Team {pairs[0][1]}'
    assert 'model alone' not in ab['outlook']['text'].lower()  # v0.21.22: one pick, no team-model-alone line
    assert not ab['flags'], ab['flags']
    # Keys shared with the NBA picks file (read by kalshi_sport.js).
    assert ab['model'] and set(ab['model']) == {'home_win', 'home_margin', 'total'}
    assert ab['kalshi_home_win'] is not None and ab['kalshi_spread']['team'] == ab['home'] and ab['kalshi_total'] is not None
    assert all(lg['game'] in {g['away'] + ' @ ' + g['home'] for g in out['games']} for lg in out['picks'])
    assert out['settings']['pick_price'] == cp.TOP_PRICE == (0.40, 0.60) and 'data_through' in out


def test_spread_probability_falls_with_strike(world):
    rm = world['cal']['resid_m']
    ps = [cp.prob_above(7.0, rm, k) for k in (0.5, 3.5, 7.5, 14.5, 21.5)]
    assert ps == sorted(ps, reverse=True) and 0 < ps[-1] < ps[0] < 1


def test_no_model_means_no_picks():
    snap, sched, lines, pairs = slate()
    out = cp.build(snap, '2026-12-19', [], {}, None, None, {}, now=NOW)
    assert out['games'] and not out['picks'] and not out['parlay'] and not out['top_picks']
    assert any('model file is missing' in n for n in out['notes'])


def test_started_games_have_no_picks(world):
    snap, sched, lines, pairs = slate()
    late = datetime(2026, 12, 19, 21, 0, tzinfo=timezone.utc)
    out = cp.build(snap, '2026-12-19', sched, lines, world['results'], world['cal'], {}, now=late)
    assert not out['picks'] and not out['parlay']


def test_parlay_band_search():
    def lg(i, ask, p, date='2026-12-28'):
        return dict(game_key=f'g{i}', date=date, ask=ask, fee=0.01, cost=ask + 0.01, model_prob=p, edge=p - ask - 0.01, open_interest=500, market_prob=ask)
    legs = [lg(1, 0.70, 0.76), lg(2, 0.72, 0.78), lg(3, 0.90, 0.93), lg(4, 0.30, 0.28), lg(5, 0.50, 0.60)]
    p = cp.make_parlay(legs, cp.PARLAY_BAND, 'x', 'y')
    assert p and cp.PARLAY_BAND[0] <= p['price_product'] <= cp.PARLAY_BAND[1] and len(p['legs']) >= 2
    assert all(x['edge'] > 0 for x in p['legs'])
    assert cp.make_parlay([lg(1, 0.95, 0.99)], cp.PARLAY_BAND, 'x', 'y') is None
    # v0.21.54: the first game day comes first, even with a leg 2c short of the price; then the next days are added.
    games = lambda p: {x['game_key'] for x in p['legs']}
    later = [lg(8, 0.70, 0.80, '2026-12-30'), lg(9, 0.72, 0.82, '2026-12-30')]
    assert games(cp.make_parlay([lg(1, 0.70, 0.70), lg(2, 0.72, 0.78)] + later, cp.PARLAY_BAND, 'x', 'y')) == {'g1', 'g2'}
    assert games(cp.make_parlay([lg(1, 0.70, 0.60), lg(2, 0.72, 0.78)] + later, cp.PARLAY_BAND, 'x', 'y')) == {'g8', 'g9'}


def test_refresh_all_knows_the_job():
    import refresh_all
    assert refresh_all.JOBS['picks-cfb'] == ('cfb_picks.py', 'cfb_picks_results.json')
    snap, sched, lines, pairs = slate()
    out = cp.build(snap, '2026-12-19', [], {}, None, None, {}, now=NOW)
    out['generated_at'] = 'x'
    assert refresh_all.validate(out, 'picks-cfb')['markets_seen'] == out['markets_seen']


def _leg(ticker, side='yes', edge=0.03, ask=0.5, game='g1', oi=500):
    return dict(ticker=ticker, side=side, edge=edge, ask=ask, game_key=game, open_interest=oi)


def test_a_game_keeps_its_first_winner_spread_and_total():
    # The Dec 22 case: Under 49.5 was shown first, then both Over 48.5 and Over 49.5 were recorded too.
    tot, spr = 'KXNCAAFTOTAL-26DEC22ASUWASH-', 'KXNCAAFSPREAD-26DEC22ASUWASH-'
    ledger = [dict(category='model_pick', sport='cfb', ticker=tot + '50', side='no'),
              dict(category='model_pick', sport='cfb', ticker=tot + '49', side='yes'),
              dict(category='parlay', sport='cfb', legs=[])]
    shown = cp.shown_picks(ledger)
    assert shown == {tot[:-1]: (tot + '50', 'no')}
    pick = lambda legs: [(x['ticker'], x['side']) for x in cp.choose_top(legs, shown)]
    assert pick([_leg(tot + '50', 'yes', 0.05), _leg(tot + '49', 'yes', 0.04)]) == []       # other side, other line
    assert pick([_leg(tot + '49', 'yes', 0.05), _leg(tot + '50', 'no', 0.02)]) == [(tot + '50', 'no')]
    assert pick([_leg(tot + '49', 'yes', 0.05), _leg(spr + 'WASH14', 'no', 0.02)]) == [(spr + 'WASH14', 'no')]
    assert pick([_leg('KXNCAAFTOTAL-26DEC23ULLJVST-50', game='g2')])                         # other games are untouched
    assert cp.choose_top([_leg(tot + '49')], None)


def test_refreshes_as_prices_move_never_add_a_second_bet(world):
    import random
    import tracker
    rng, ledger, repicks = random.Random(4), [], 0
    for step in range(25):
        snap, sched, lines, _ = slate()
        for m in snap['markets']:
            d = rng.choice((-0.06, -0.03, 0, 0.03, 0.06))
            for k in ('yes_bid', 'yes_ask'):
                m[k] = round(min(0.97, max(0.02, m[k] + d)), 2)
            m['no_ask'], m['no_bid'] = round(1 - m['yes_bid'], 2), round(1 - m['yes_ask'], 2)
        free = cp.build(snap, '2026-12-19', sched, lines, world['results'], world['cal'], {}, now=NOW)['top_picks']
        out = cp.build(snap, '2026-12-19', sched, lines, world['results'], world['cal'], {}, now=NOW, ledger=ledger)
        repicks += [x['ticker'] for x in free] != [x['ticker'] for x in out['top_picks']]
        tracker.record(ledger, tracker.published(Path('cfb_picks_results.json'), out), NOW)
        have = {(e['ticker'], e['side']) for e in ledger if e['category'] == 'model_pick'}
        assert out['leans'] == out['top_picks']
        assert {(x['ticker'], x['side']) for x in out['top_picks']} <= have   # shown = recorded
    markets = [e['ticker'].rsplit('-', 1)[0] for e in ledger if e['category'] == 'model_pick']
    assert markets and len(markets) == len(set(markets))
    assert repicks, 'prices should have moved enough to tempt a re-pick'


def test_picks_jobs_get_every_file_they_read():
    # The NFL picks read the pick record since v0.21.27, but the refresh never handed it to them.
    import re
    import refresh_all
    for job, files in refresh_all.PICKS_INPUTS.items():
        script, own = refresh_all.JOBS[job]
        src = (Path(refresh_all.__file__).parent / script).read_text(encoding='utf-8')
        read = set(re.findall(r"ROOT / '([a-z_]+\.json)'", src)) - {own}
        assert read <= set(files), (job, read - set(files))
        assert 'tracker_results.json' in files or job == 'picks-nba'   # it doesn't read the pick record
