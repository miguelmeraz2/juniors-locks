"""v0.21.37: today's parlay follows its fixed steps, stays put for the day, and is graded by the Pick tracker.
v0.21.54: any number of legs, and a parlay for each soccer league and the CDL.
v0.21.55: every sport and kind of bet compared together, and legs with similar odds."""
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import mixed_parlay as M  # noqa: E402
import tracker as T  # noqa: E402

NOW = datetime(2026, 12, 19, 17, 0, tzinfo=timezone.utc)   # 9 AM Pacific


def game(sport, home, ask, own, start=None, side='home', gap=0.01, age=0, away=None):
    away = away or home + 'X'
    start = start or NOW + timedelta(hours=5)
    team = home if side == 'home' else away
    return dict(key=f'{sport}:{away}@{home}', sport=sport, home=home, away=away, home_name=home + ' Town', away_name=away + ' City',
                kickoff=start.isoformat(), snapshot_at=NOW.isoformat(), market=dict(lines_at=(NOW - timedelta(hours=age)).isoformat()),
                model=dict(home_win=own if side == 'home' else 1 - own),
                winner_quotes={side: dict(ticker='K-' + team, url='https://kalshi.com/markets/x', ask=ask, bid=round(ask - gap, 2), fee=0.01)},
                predictions=[dict(market='winner', side=side, pick=team, model_prob=round(ask - 0.01, 2))])


def build(*games, old=None, now=NOW, files=None):
    return M.build(dict(games=list(games)), old, now, files)


def labels(d):
    return [x['label'] for x in d['parlay']['legs']]


def test_takes_the_most_likely_set_that_pays_2x():
    d = build(game('nba', 'AAA', 0.70, 0.71), game('nba', 'BBB', 0.74, 0.8), game('cfb', 'CCC', 0.72, 0.75, side='away'), game('nfl', 'DDD', 0.62, 0.72))
    p = d['parlay']
    assert labels(d) == ['AAA Town to win', 'CCCX City to win']   # .70 x .72 = .504; .74 x .72 pays under 2x
    assert p['step'] == M.RULE and p['name'] == M.NAME and p['considered'] == {'nba': 2, 'cfb': 1, 'nfl': 1}
    assert p['price_product'] == pytest.approx(0.504) and p['payout_multiple'] == pytest.approx(1 / 0.504, abs=1e-3)
    assert p['price_with_fees'] == pytest.approx(0.71 * 0.73) and p['combined_model_prob'] == pytest.approx(0.69 * 0.71)
    assert d['date'] == '2026-12-19' and d['parlay_note'] is None and p['price_now'] == p['price_product'] and p['changed'] == []


def pick(sport, game, label, ask, p, player=None, kind='total', oi=500, gap=0.01, **kw):
    return dict(dict(ticker='P-' + label, side='yes', label=label, kind='prop' if player else kind, sport=sport, game=game, player=player, team=None, url='https://kalshi.com/markets/y',
                     ask=ask, bid=round(ask - gap, 2), fee=0.01, cost=round(ask + 0.01, 4), model_prob=p, market_prob=ask, open_interest=oi), **kw)


def pool(*legs, at=NOW):
    return dict(kalshi_retrieved_at=at.isoformat(), parlay_pool=list(legs))


def test_every_sport_and_kind_of_bet_is_compared_even_when_our_winners_make_one():
    # Dec 31: three NBA winners paid 1.9x, so 160 other bets on the day were never looked at.
    winners = [game('nba', 'AAA', 0.70, 0.8), game('nba', 'BBB', 0.70, 0.8), game('nfl', 'CCC', 0.95, 0.96)]
    files = {'nfl': pool(pick('nfl', 'CCCX @ CCC', 'Someone: 40+ yards', 0.71, 0.72, player='Someone', market_prob=0.705))}
    d = build(*winners, files=files)
    assert 'Someone: 40+ yards' in labels(d) and d['parlay']['considered'] == {'nba': 2, 'nfl': 1}
    assert build(*winners)['parlay']['considered'] == {'nba': 2}


def test_as_good_as_tied_sets_go_to_the_most_sports():
    nba = [game('nba', 'AAA', 0.71, 0.8), game('nba', 'BBB', 0.71, 0.8)]
    assert labels(build(*nba, game('nfl', 'CCC', 0.70, 0.8))) != ['AAA Town to win', 'BBB Town to win']
    assert labels(build(*nba, game('nfl', 'CCC', 0.66, 0.8))) == ['AAA Town to win', 'BBB Town to win'], 'not when it is clearly less likely to hit'


def test_a_big_claimed_edge_counts_for_one_point_at_most():
    assert M.chance(dict(market_prob=0.60, model_prob=0.75)) == pytest.approx(0.61)
    assert M.chance(dict(market_prob=0.60, model_prob=0.52)) == pytest.approx(0.59)
    assert M.chance(dict(market_prob=0.60, model_prob=0.604)) == pytest.approx(0.604)


def test_legs_have_similar_odds():
    P = M.search
    leg = lambda g, ask: dict(game=g, ask=ask, cost=ask + 0.01, model_prob=ask)
    assert P.choose([leg('a', 0.55), leg('b', 0.90)]) is None, '-122 with -900 is never a parlay'
    assert P.choose([leg('a', 0.55), leg('b', 0.90), leg('c', 0.70), leg('d', 0.70)]) == [leg('c', 0.70), leg('d', 0.70)]
    assert len(P.choose([leg('a', 0.64), leg('b', 0.77)])) == 2, 'up to 2 times the profit when nothing is closer'
    assert P.odds_gap([leg('a', 0.50), leg('b', 0.75)]) == pytest.approx(3)


def test_there_is_no_cap_on_legs():
    d = build(*[game('nba', c * 3, 0.90, 0.93) for c in 'ABCDEFGH'])
    assert len(d['parlay']['legs']) == 7   # .9 to the 7th is .478


@pytest.mark.parametrize('why,bad', [
    ('a thin market', dict(oi=50)), ('a wide gap', dict(gap=0.08)), ('our number is under 50%', dict(p=0.48)), ('our own model leans the other way', dict(model_raw=0.4)),
    ('against our pick', dict(kind='spread', team='BBBX')),
])
def test_other_bets_have_rules_too(why, bad):
    games = [game('nba', 'AAA', 0.72, 0.85), game('nfl', 'BBB', 0.95, 0.96)]
    leg = lambda **kw: {'nfl': pool(pick(**{**dict(sport='nfl', game='BBBX @ BBB', label='X', ask=0.69, p=0.70), **kw}))}
    assert labels(build(*games, files=leg())) == ['AAA Town to win', 'X']
    assert build(*games, files=leg(**bad))['parlay'] is None, why
    old = {'nfl': dict(leg()['nfl'], kalshi_retrieved_at=(NOW - timedelta(hours=4)).isoformat())}
    assert build(*games, files=old)['parlay'] is None, 'old prices'


def soccer(*matches, at=NOW):
    return dict(generated_at=at.isoformat(), upcoming=[dict(home_short=h, away_short=a, event_ticker='E-' + h, kickoff=k.isoformat(), started=False, markets=[
        dict(label=h + ' wins', ticker='K-' + h, model=0.6, ask=ask, bid=round(ask - 0.02, 2), url='https://kalshi.com/markets/z')]) for h, a, ask, k in matches])


def test_soccer_parlay_uses_the_next_match_day_and_both_sides():
    tomorrow, after = NOW + timedelta(days=1), NOW + timedelta(days=2)
    files = {'epl': soccer(('Reds', 'Blues', 0.70, tomorrow), ('Pinks', 'Greys', 0.32, tomorrow), ('Golds', 'Tans', 0.75, after))}
    s = build(files=files)['sections']
    p = s['epl']['parlay']
    assert {x['label'] for x in p['legs']} == {'Reds wins', 'Pinks does not win'} and p['date'] == '2026-12-20'
    assert M.search.PRICE[0] <= p['price_product'] <= M.search.PRICE[1]
    no = next(x for x in p['legs'] if x['side'] == 'no')
    assert no['ask'] == pytest.approx(0.70) and no['model_prob'] == pytest.approx(0.69 + 0.1 * (0.4 - 0.69))
    assert s['laliga']['parlay'] is None and 'La Liga' in s['laliga']['parlay_note'] and s['cdl']['parlay'] is None
    # It stays until its first match day is over, then a new one is made.
    first = build(files=files)
    files['epl']['upcoming'][0]['markets'][0].update(ask=0.74, bid=0.72)
    kept = build(files=files, old=first, now=NOW + timedelta(hours=1))['sections']['epl']['parlay']
    assert kept['price_product'] == p['price_product'] and kept['price_now'] == pytest.approx(0.74 * 0.70)
    only = {'epl': soccer(('Reds', 'Blues', 0.70, tomorrow), ('Golds', 'Tans', 0.70, after))}
    assert len(build(files=only)['sections']['epl']['parlay']['legs']) == 2, 'a day with one match adds the next day'


def test_cdl_parlay_is_kalshis_favourites():
    t = NOW + timedelta(hours=3)
    row = lambda a, b, ask: dict(ticker='C-' + a, url=None, team=a, team1=a, team2=b, yes_bid=round(ask - 0.02, 2), yes_ask=ask, kalshi_mid=round(ask - 0.01, 2))
    files = {'cdl': dict(upcoming=[dict(team1=a, team2=b, date=t.isoformat()) for a, b in (('A', 'B'), ('C', 'D'))]),
             'nfl': dict(kalshi_retrieved_at=NOW.isoformat(), date='2026-12-19', cdl_compare=[row('A', 'B', 0.70), row('C', 'D', 0.72)])}
    p = build(files=files)['sections']['cdl']['parlay']
    assert [x['label'] for x in p['legs']] == ['A to win', 'C to win'] and p['combined_model_prob'] == pytest.approx(0.69 * 0.71)


def test_search_matches_brute_force():
    import itertools, math, random
    rng = random.Random(4)
    for _ in range(40):
        legs = []
        for i in range(12):
            ask = round(rng.uniform(0.5, 0.92), 2)
            legs.append(dict(game=f'g{rng.randrange(7)}', ask=ask, cost=ask + 0.01, model_prob=min(0.97, ask + rng.uniform(-0.03, 0.05))))
        sets = [c for n in range(2, 8) for c in itertools.combinations(legs, n)
                if len({x['game'] for x in c}) == n and M.search.PRICE[0] <= math.prod(x['ask'] for x in c) <= M.search.PRICE[1]]
        near = next((fit for most in M.search.SIMILAR if (fit := [c for c in sets if M.search.odds_gap(c) <= most + 1e-9])), [])
        best = max((math.prod(x['model_prob'] for x in c) for c in near), default=None)
        got = M.search.choose(legs)
        assert (got is None) == (best is None)
        if got:
            assert math.prod(x['model_prob'] for x in got) == pytest.approx(best, rel=0.003)
            assert M.search.PRICE[0] <= math.prod(x['ask'] for x in got) <= M.search.PRICE[1]


@pytest.mark.parametrize('why,bad', [
    ('our own data leans the other way', game('cfb', 'BBB', 0.72, 0.45)),
    ('already started', game('cfb', 'BBB', 0.72, 0.8, start=NOW - timedelta(minutes=1))),
    ('tomorrow in Pacific time', game('cfb', 'BBB', 0.72, 0.8, start=NOW + timedelta(hours=16))),
    ('wide bid-ask gap', game('cfb', 'BBB', 0.72, 0.8, gap=0.08)),
    ('old price', game('cfb', 'BBB', 0.72, 0.8, age=4)),
    ('leg too expensive', game('cfb', 'BBB', 0.95, 0.97)),
    ('sport not in the test', dict(game('cfb', 'BBB', 0.72, 0.8), sport='cdl')),
])
def test_a_leg_that_breaks_a_rule_is_never_used(why, bad):
    good = game('nba', 'AAA', 0.70, 0.71)
    d = build(good, bad)
    assert d['parlay'] is None and d['parlay_note'] == M.NONE, why
    assert build(good, game('cfb', 'BBB', 0.72, 0.8))['parlay'], 'the same day with a good second leg has one'


def test_a_parlay_from_an_older_rule_is_made_again_only_before_it_starts():
    a, b = game('nba', 'AAA', 0.70, 0.71), game('cfb', 'BBB', 0.72, 0.8)
    old = build(a, b)
    old['parlay'].update(step='usual', name='Today’s parlay')
    now = [a, b, game('nfl', 'CCC', 0.71, 0.8)]
    assert build(*now, old=old)['parlay']['name'] == M.NAME
    assert build(game('nba', 'AAA', 0.70, 0.71), old=old)['parlay']['step'] == 'usual', 'kept when nothing can replace it'
    later = NOW + timedelta(hours=6)
    for g in now:
        g['market']['lines_at'] = later.isoformat()
    assert build(*now, old=old, now=later)['parlay']['step'] == 'usual'


def test_stays_for_the_day_and_says_when_a_pick_changes():
    a, b = game('nba', 'AAA', 0.70, 0.71), game('cfb', 'BBB', 0.72, 0.8)
    first = build(a, b)
    better = [game('nba', 'AAA', 0.66, 0.71), game('cfb', 'BBB', 0.72, 0.8), game('nfl', 'CCC', 0.75, 0.9)]
    second = build(*better, old=first, now=NOW + timedelta(minutes=30))
    assert [x['ticker'] for x in second['parlay']['legs']] == [x['ticker'] for x in first['parlay']['legs']]
    assert second['parlay']['price_product'] == first['parlay']['price_product'] and second['parlay']['picked_at'] == first['parlay']['picked_at']
    assert second['parlay']['price_now'] == pytest.approx(0.66 * 0.72)
    better[0]['predictions'][0]['side'] = 'away'
    assert build(*better, old=second, now=NOW + timedelta(hours=1))['parlay']['changed'] == ['AAA Town to win']
    # After a game starts there is no price to compare with; the next day starts fresh.
    assert build(*better, old=second, now=NOW + timedelta(hours=6))['parlay']['price_now'] is None
    assert build(*better, old=second, now=NOW + timedelta(days=1))['parlay'] is None


def test_tracker_records_and_grades_it_once(tmp_path):
    d = build(game('nba', 'AAA', 0.70, 0.71), game('cfb', 'BBB', 0.72, 0.8))
    (tmp_path / M.OUTPUT).write_text(json.dumps(d))
    result = {}
    fetch = lambda t: dict(ticker=t, status='finalized' if t in result else 'active', result=result.get(t, ''), yes_bid_dollars='0.70', yes_ask_dollars='0.71')
    led = T.build(tmp_path, None, fetch=fetch, candles=lambda *a, **k: [], at=NOW)
    (e,) = led['ledger']
    assert (e['category'], e['sport'], e['name'], e['date']) == ('parlay', 'mixed', M.NAME, '2026-12-19')
    assert [x['sport'] for x in e['legs']] == ['cfb', 'nba'] or [x['sport'] for x in e['legs']] == ['nba', 'cfb']
    assert e['cost'] == d['parlay']['price_with_fees']
    (tmp_path / M.OUTPUT).write_text(json.dumps(build(game('nba', 'AAA', 0.60, 0.71), game('cfb', 'BBB', 0.72, 0.8), old=d, now=NOW + timedelta(minutes=30))))
    result.update({'K-AAA': 'yes', 'K-BBB': 'yes'})
    led = T.build(tmp_path, led, fetch=fetch, candles=lambda *a, **k: [], at=NOW + timedelta(hours=12))
    T.validate(led)
    assert len(led['ledger']) == 1 and led['ledger'][0]['result'] == 'won'
    assert led['summary']['by_sport']['mixed']['parlay']['won'] == 1


def test_refresh_runs_it_between_the_saved_picks_and_the_tracker(tmp_path):
    src = (ROOT / 'model' / 'refresh_all.py').read_text(encoding='utf-8')
    assert src.index("'picks-results':(") < src.index("'picks-mixed':('mixed_parlay.py','mixed_picks_results.json')") < src.index("'picks-tracker':(")
    import refresh_all
    d = build(game('nba', 'AAA', 0.70, 0.71), game('cfb', 'BBB', 0.72, 0.8))
    assert refresh_all.validate(d, 'picks-mixed')['parlay_legs'] == 2
    assert refresh_all.validate(build(), 'picks-mixed')['parlay_legs'] == 0
    out = subprocess.run([sys.executable, str(ROOT / 'model' / 'refresh_all.py'), '--only', 'picks-mixed', '--dry-run'], capture_output=True, text=True)
    planned = re.findall(r'picks-\w+', out.stdout)
    assert planned == [] or planned[0] == 'picks-mixed' and len(planned) == len(set(planned))


def test_page_says_what_it_was_picked_from():
    js = (ROOT / 'today.js').read_text(encoding='utf-8')
    assert 'file("mixed_picks")' in js and 'id="td-parlay"' in (ROOT / 'today.html').read_text(encoding='utf-8')
    assert 'mixed: "Today’s parlay"' in (ROOT / 'tracker.js').read_text(encoding='utf-8')
    assert 'p.considered' in js and not re.search(rf'^    {M.RULE}: "', js, re.M)
    for sport in (*M.PICKS, *M.SOCCER):
        assert re.search(rf'LEAGUE = {{.*\b{sport}: "', js), sport


def test_every_section_shows_its_parlay_above_the_games():
    # The Dec 24 redesign moved the parlays under the games and nobody could find them.
    html = lambda p: (ROOT / p).read_text(encoding='utf-8')
    for page, card, games in (('today.html', 'id="td-parlay"', 'id="td-locks"'), ('slate.html', 'id="parlay"', 'id="games"'), ('epl.html', 'id="pod"', 'id="ll-list"'),
                              ('laliga.html', 'id="pod"', 'id="ll-list"'), ('cdl.html', 'id="pod"', 'id="up-list"')):
        s = html(page)
        assert s.count(card) == 1 and s.index(card) < s.index(games), page
    assert html('today.html').index('id="td-parlay"') < html('today.html').index('>Best Picks</h2>') < html('today.html').index('id="td-locks"')
    for page in ('today.html', 'slate.html', 'epl.html', 'laliga.html', 'cdl.html', 'kalshi_picks.html', 'nba_kalshi.html', 'cfb_picks.html'):
        assert 'src="parlay_card.js?v=' in html(page) and 'href="daily_picks.css?v=' in html(page), page


def test_tracker_records_the_soccer_parlay(tmp_path):
    t = NOW + timedelta(days=1)
    d = build(files={'epl': soccer(('Reds', 'Blues', 0.70, t), ('Golds', 'Tans', 0.71, t))})
    (tmp_path / M.OUTPUT).write_text(json.dumps(d))
    fetch = lambda k: dict(ticker=k, status='active', result='', yes_bid_dollars='0.70', yes_ask_dollars='0.71')
    (e,) = T.build(tmp_path, None, fetch=fetch, candles=lambda *a, **k: [], at=NOW)['ledger']
    assert (e['category'], e['sport'], e['name'], e['date'], len(e['legs'])) == ('parlay', 'epl', 'Premier League parlay of the day', '2026-12-20', 2)
