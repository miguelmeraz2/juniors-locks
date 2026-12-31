"""v0.21.39 One result per game: Best Pick, Lean or Pass, the same on every page.

This is the only place the result is worked out. Every page reads model/recommendations_results.json
through recommend.js, so two pages can't disagree.

What is looked at for a game
  the bet      the game's main pick (game_results.py): our pick to win when that costs 40c to 60c, otherwise
               the same team on the spread closest to -150. Soccer and CDL follow the same rule here.
  the others   the winner, the posted spread and the posted total. They are listed with the reason they
               can't be the result: no spread or total rule has beaten Kalshi's price in our past tests.

The result, in order
  Pass   no bet from -150 to +150 is for sale, there is no price yet, our own model has no number, or
         our own chance for the bet doesn't cover its price plus Kalshi's fee.
  Lean   our own chance covers the price and fee, but something the Best Pick rule needs is missing.
  Best   our own chance is at least 60% and covers the price and fee; the price is fresh; nothing about
         the game needs checking (a quarterback out or changed, a price that looks like news); and the
         sport's past picks under this rule hit 60% or more over at least 100 picks (confidence.py).
All chances are compared in whole percents, as the pages show them.

Three different chances appear on a game, and they are not the same thing:
  win.chance   how likely the picked team is to win (follows Kalshi's price)
  pick.chance  how likely the bet itself is to hit, from Kalshi's price
  pick.own     our own model's chance for the bet, with no market price in it. This decides the result.
               A team can be 73% to win and still only 45% to win by 5 or more.

Player props get the same three words, but none can be a Best Pick: no prop test has passed.
A parlay is a Lean when our chance beats its price after fees, otherwise a Pass. (Today's own picks-to-win rule,
used until v0.21.54, was a Lean for its past record.)

The bet on a game doesn't change once it is set (game_results.py; for soccer and CDL, from a day before
the start). Its price does, and the result with it. A game that has started keeps its last pregame row for
KEEP days, with started: true.

A game, prop or parlay whose data failed its checks (data_checks.py) is a Pass with the headline "Data problem"
and no pick, whatever the rule above says.

Reads  game_results.json, the picks files, the soccer and CDL files, confidence.json, data_health_results.json,
       its own last file
Writes recommendations_results.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import data_checks
import game_results as GR
import kalshi

ROOT = Path(__file__).resolve().parent
OUTPUT = 'recommendations_results.json'
ENGINE = '0.21.39'
BEST, LEAN, PASS = 'best', 'lean', 'pass'
LOW, HIGH = GR.MIN_PRICE, GR.MAX_PRICE       # +150 to -150
FRESH = timedelta(hours=3)                   # an older price can't make a Best Pick
LOCK = timedelta(hours=24)                   # soccer and CDL: the bet stays from this long before the start
KEEP = timedelta(days=3)
SITE_TZ = ZoneInfo('America/Los_Angeles')
SOCCER_WEIGHT = 0.1                          # same as MODEL_WEIGHT in soccer_lines.js
CONF = {'nfl': 'NFL', 'nba': 'NBA', 'cfb': 'NCAAF', 'cdl': 'CDL', 'laliga': 'SOCCER', 'epl': 'SOCCER'}
NAME = {'nfl': 'NFL', 'nba': 'NBA', 'cfb': 'college football', 'cdl': 'CDL', 'laliga': 'soccer', 'epl': 'soccer'}
NFL_TEAMS = {
    'ARI': 'Arizona Cardinals', 'ATL': 'Atlanta Falcons', 'BAL': 'Baltimore Ravens', 'BUF': 'Buffalo Bills', 'CAR': 'Carolina Panthers',
    'CHI': 'Chicago Bears', 'CIN': 'Cincinnati Bengals', 'CLE': 'Cleveland Browns', 'DAL': 'Dallas Cowboys', 'DEN': 'Denver Broncos',
    'DET': 'Detroit Lions', 'GB': 'Green Bay Packers', 'HOU': 'Houston Texans', 'IND': 'Indianapolis Colts', 'JAX': 'Jacksonville Jaguars',
    'KC': 'Kansas City Chiefs', 'LA': 'Los Angeles Rams', 'LAC': 'Los Angeles Chargers', 'LV': 'Las Vegas Raiders', 'MIA': 'Miami Dolphins',
    'MIN': 'Minnesota Vikings', 'NE': 'New England Patriots', 'NO': 'New Orleans Saints', 'NYG': 'New York Giants', 'NYJ': 'New York Jets',
    'PHI': 'Philadelphia Eagles', 'PIT': 'Pittsburgh Steelers', 'SEA': 'Seattle Seahawks', 'SF': 'San Francisco 49ers',
    'TB': 'Tampa Bay Buccaneers', 'TEN': 'Tennessee Titans', 'WAS': 'Washington Commanders'}
NO_PICK = 'No qualifying pick'
DATA_PROBLEM = 'Data problem'

num, r4, iso, parse_time, read = GR.num, GR.r4, GR.iso, GR.parse_time, GR.read


def whole(p) -> int:
    """The percent a page shows. Halves round up, as in JavaScript."""
    return int(p * 100 + 0.5 + 1e-9)


def odds(p) -> str | None:
    """American odds for a price: 0.57 -> '−133'."""
    if p is None or not 0 < p < 1:
        return None
    return f'−{int(100 * p / (1 - p) + 0.5)}' if p >= 0.5 else f'+{int(100 * (1 - p) / p + 0.5)}'


def in_range(price) -> bool:
    return price is not None and LOW - 1e-9 <= price <= HIGH + 1e-9


# ------------------------------------------------------------------ the rule
def decide(sport: str, bet: dict | None, review: list, conf: dict, now: datetime) -> tuple[str, str]:
    """(call, reason) for one bet. bet: label, market, line, ask, fee, own, priced_at, win_chance, team."""
    if not bet:
        return PASS, 'We don’t have a pick on this game yet.'
    own, ask = bet.get('own'), bet.get('ask')
    note = f' {review[0]}' if review else ''
    if ask is None:
        return PASS, 'We don’t have a Kalshi price for this game yet. We decide once we do.' + note
    need = bet['required']
    if not in_range(ask):
        if bet.get('moved'):
            return PASS, f'The price has moved outside −150 to +150 since we picked {bet["label"]}.' + note
        if ask > HIGH:
            return PASS, f'{bet["team"]} to win costs more than −150, and no spread from −150 to +150 is for sale.' + note
        return PASS, 'No result here is likely enough for a bet from −150 to +150.' + note
    if own is None:
        return PASS, 'Our model has no number for this game.' + note
    covers = whole(own) >= whole(ask + (bet.get('fee') or 0))
    if not covers:
        if bet['market'] == 'spread' and (bet.get('win_chance') or 0) > 0.5:
            return PASS, (f'{bet["team"]} should win ({whole(bet["win_chance"])}%), but our model gives them only a {whole(own)}% chance to cover '
                          f'{GR.fmt_line(bet["line"])}. We need {whole(need)}% at this price.' + note)
        if bet['market'] == 'moneyline' and own < 0.5 and sport not in ('laliga', 'epl'):
            return PASS, f'Our model likes the other side: it gives {bet["team"]} only {whole(own)}%. We need {whole(need)}% at this price.' + note
        return PASS, f'Our model gives this bet {whole(own)}%. We need {whole(need)}% at this price.' + note
    likes = f'Our model gives this bet {whole(own)}%, which beats the price'
    if whole(own) < whole(need):
        return LEAN, f'{likes}, but a Best Pick needs {whole(need)}%.' + note
    past = conf['main'][CONF[sport]]
    picks, hits = past['take']['picks'], past['take']['hits']
    if picks < conf['main_min']:
        return LEAN, f'{likes}, but we don’t have enough past {NAME[sport]} results at these prices to trust it yet.' + note
    if not past['proven']:
        rate = f'{hits / picks:.1%}' if whole(hits / picks) >= whole(conf['main_at']) else f'{whole(hits / picks)}%'   # 59.9% is not 60%
        return LEAN, f'{likes}, but {NAME[sport]} picks like this have only hit {rate}. We need {whole(conf["main_at"])}%.' + note
    if review:
        return LEAN, f'{likes}, but something needs checking first.' + note
    seen = parse_time(bet.get('priced_at'))
    if not seen or now - seen > FRESH:
        return LEAN, f'{likes}, but that price is more than {FRESH.seconds // 3600} hours old.'
    return BEST, f'Our model gives this bet {whole(own)}%, and we need {whole(need)}% at this price. Past picks like this hit {whole(hits / picks)}%.'


def finish(row: dict, bet: dict | None, conf: dict, now: datetime) -> dict:
    """Add the call, the reason and the pick to a game's row."""
    if bet and bet.get('ask') is not None and bet.get('fee') is None:
        bet['fee'] = round(kalshi.fee_per_contract(bet['ask']), 4)
    if bet:
        cost = None if bet.get('ask') is None else bet['ask'] + bet['fee']
        bet['required'] = r4(max(conf['main_at'], cost or 0))
        bet['win_chance'] = (row.get('win') or {}).get('chance')
    call, reason = decide(row['sport'], bet, row['review'], conf, now)
    pick = None
    if bet:
        pick = {k: bet.get(k) for k in ('market', 'team_side', 'team', 'line', 'label', 'ticker', 'url', 'ask', 'fee', 'chance', 'own', 'required', 'market_prob', 'priced_at')}
        pick.update(side='yes', odds=odds(bet.get('ask')))
    row.update(call=call, headline=NO_PICK if call == PASS else bet['label'], reason=reason, pick=pick)
    others = [dict(m, call=PASS) for m in row.pop('others', []) if not bet or m['label'] != bet['label']]
    row['markets'] = ([dict(market=bet['market'], label=bet['label'], ask=bet.get('ask'), call=call, reason=reason)] if bet else []) + others
    return row


# ------------------------------------------------------------------ NFL, NBA, college football
def bet_label(market: str, name: str, line=None) -> str:
    return f'{name} to win' if market == 'moneyline' else f'{name} {GR.fmt_line(line)}'


def nfl_review(g: dict) -> list:
    """What to check first: a changed or missing starting quarterback, or prices that look like news."""
    out = list(g.get('flags') or [])
    for side in ('home', 'away'):
        qb = g.get(side + '_qb')
        for x in g.get(side + '_injuries') or []:
            if qb and x.get('pos') == 'QB' and GR.norm(x.get('player')) == GR.norm(qb) and x.get('status') in ('Out', 'Doubtful', 'Questionable'):
                out.append(f'{NFL_TEAMS.get(g[side], g[side])} quarterback {qb} is listed as {x["status"].lower()}.')
    return out


def picks_games(folder: Path) -> dict:
    """(sport, away, home) -> (the game in its picks file, when its prices were read)."""
    out = {}
    for sport, name in (('nfl', 'daily_picks_results.json'), ('nba', 'nba_picks_results.json'), ('cfb', 'cfb_picks_results.json')):
        d = read(folder / name) or {}
        for g in d.get('games') or []:
            out[sport, g.get('away'), g.get('home')] = (g, d.get('kalshi_retrieved_at') or d.get('generated_at'))
    return out


def quote_of(ticker: str, quotes: dict) -> dict | None:
    rows = [*((quotes or {}).get('winner') or {}).values(), *((quotes or {}).get('spreads') or [])]
    return next((q for q in rows if q['ticker'] == ticker), None)


def saved_game(rec: dict, files: dict, conf: dict, now: datetime) -> dict:
    """A game saved in game_results.json: its main pick at today's price."""
    sport, kick = rec['sport'], parse_time(rec['kickoff'])
    g, seen = files.get((sport, rec['away'], rec['home']), (None, None))
    if g and g.get('date') and abs((datetime.fromisoformat(g['date']).date() - datetime.fromisoformat(rec['date']).date()).days) > 1:
        g = None                             # another game of the same two teams
    quotes, lines_at = (g or {}).get('quotes') or {}, (rec.get('market') or {}).get('lines_at') or rec['snapshot_at']
    if sport == 'nfl':
        names = {s: NFL_TEAMS.get(rec[s], rec[s]) for s in ('away', 'home')}
        review = nfl_review(g) if g else []
    else:
        names = {s: rec.get(s + '_name') or rec[s] for s in ('away', 'home')}
        review = [f for f in (g or {}).get('flags') or [] if 'news' in f]
    preds = {p['market']: p for p in rec.get('predictions') or []}
    win, main = preds.get('winner'), rec.get('main')
    row = dict(key=rec['key'], sport=sport, date=rec['date'], start=rec['kickoff'], away=rec['away'], home=rec['home'],
               away_name=names['away'], home_name=names['home'], started=False, review=review, projected=None,
               win=win and dict(side=win['side'], team=names[win['side']], chance=win.get('model_prob')))
    pick, market = rec.get('pick') or {}, rec.get('market') or {}
    margin, total = num(pick.get('home_margin')), num(pick.get('total'))
    if margin is not None and total is not None and num(market.get('spread_home')) is not None and num(market.get('total')) is not None:
        row['projected'] = dict(away=round((total - margin) / 2, 1), home=round((total + margin) / 2, 1))
    bet = None
    if main:
        name, now_q = names[main['side']], quote_of(main['ticker'], quotes)
        kind = 'moneyline' if main['market'] == 'winner' else 'spread'
        ask = now_q['ask'] if now_q else main.get('ask_now', main['ask'])
        bid = now_q['bid'] if now_q else main.get('bid')
        mid = r4((ask + bid) / 2) if now_q else ask
        bet = dict(market=kind, team_side=main['side'], team=name, line=main.get('line'), label=bet_label(kind, name, main.get('line')),
                   ticker=main['ticker'], url=main.get('url'), ask=ask, fee=now_q['fee'] if now_q else None, own=main.get('own'),
                   chance=mid, market_prob=mid, priced_at=seen if now_q else lines_at, moved=True)
    elif win:
        q = (quotes.get('winner') or {}).get(rec[win['side']]) or (rec.get('winner_quotes') or {}).get(win['side'])
        fresh = bool((quotes.get('winner') or {}).get(rec[win['side']]))
        mid = r4((q['ask'] + q['bid']) / 2) if q else None
        bet = dict(market='moneyline', team_side=win['side'], team=names[win['side']], line=None, label=bet_label('moneyline', names[win['side']]),
                   ticker=q and q['ticker'], url=q and q.get('url'), ask=q and q['ask'], fee=q and q.get('fee'),
                   own=GR.own_chance(sport, rec['model'], dict(side=win['side'], market='winner')), chance=mid if mid is not None else win.get('model_prob'),
                   market_prob=mid, priced_at=seen if fresh else lines_at)
    others = []
    if win and main and main['market'] != 'winner':
        others.append(dict(market='moneyline', label=bet_label('moneyline', names[win['side']]), ask=win.get('ask'), reason='It costs more than −150.'))
    sp = preds.get('spread')
    if sp and not sp.get('main'):
        others.append(dict(market='spread', label=bet_label('spread', names[sp['side']], sp['line']), ask=None,
                           reason='Our picks against the posted spread haven’t beaten Kalshi’s price in past games.'))
    if preds.get('total'):
        others.append(dict(market='total', label=preds['total']['label'], ask=None, reason='Our over and under picks haven’t beaten Kalshi’s price in past games.'))
    row['others'] = others
    return finish(row, bet, conf, now)


# ------------------------------------------------------------------ soccer and CDL
def keep_bet(old: dict | None, start: datetime, now: datetime) -> dict | None:
    """The bet this match already had, once the match is a day away."""
    p = (old or {}).get('pick') or (old or {}).get('held_pick')
    seen = parse_time((old or {}).get('at'))
    return p if p and p.get('ticker') and p.get('ask') is not None and seen and start - seen <= LOCK and in_range(p['ask']) else None


def soccer_game(sport: str, u: dict, at: str, old: dict | None, conf: dict, now: datetime) -> dict:
    model = u['model']
    names = {'home': u['home_short'], 'away': u['away_short'], 'draw': 'Draw'}
    rows = {m['label']: m for m in u.get('markets') or [] if m.get('ask') is not None and m.get('bid') is not None}
    mid = lambda m: (m['ask'] + m['bid']) / 2
    win_label = {'home': f'{names["home"]} wins', 'draw': 'Draw', 'away': f'{names["away"]} wins'}
    ours = {s: mid(rows[lb]) + SOCCER_WEIGHT * (model[s] - mid(rows[lb])) if lb in rows else model[s] for s, lb in win_label.items()}
    ours = {s: p / sum(ours.values()) for s, p in ours.items()}      # soccer_lines.js numbers()
    top = max(ours, key=ours.get)
    row = dict(key=u.get('event_ticker') or f"{sport}:{u['date']}:{u['away']}@{u['home']}", sport=sport, date=u['date'], start=u.get('kickoff'),
               away=u['away'], home=u['home'], away_name=names['away'], home_name=names['home'], started=False, review=[], projected=None,
               win=dict(side=top, team=names[top], chance=r4(ours[top])))

    def bet(side, by2):
        m = rows.get(f'{names[side]} wins by 2+' if by2 else win_label[side])
        own = (model.get(side + '_by') or {}).get('2') if by2 else model[side]
        label = 'Draw' if side == 'draw' else bet_label('spread', names[side], -1.5) if by2 else bet_label('moneyline', names[side])
        return dict(market='spread' if by2 else 'moneyline', team_side=side, team=names[side], line=-1.5 if by2 else None, label=label,
                    ticker=m and m['ticker'], url=m and m.get('url'), ask=m and m['ask'], fee=m and m.get('fee'), own=own,
                    chance=r4(mid(m)) if m else r4(ours[side]), market_prob=r4(mid(m)) if m else None, priced_at=at)
    kept = keep_bet(old, parse_time(u.get('kickoff')) or now + 2 * LOCK, now)
    if kept:
        b = dict(bet(kept['team_side'], kept['market'] == 'spread'), moved=True)
    else:
        b, by2 = bet(top, False), rows.get(f'{names[top]} wins by 2+')
        if b['ask'] is not None and b['ask'] > HIGH and by2 and in_range(by2['ask']):
            b = bet(top, True)
    return finish(row, b, conf, now)


def letters(s) -> str:
    return ''.join(c for c in str(s or '').lower() if 'a' <= c <= 'z')


def cdl_key(u: dict, t: datetime) -> str:
    """The match id tracker.py uses."""
    return f"{t.date().isoformat()}|{'|'.join(sorted(letters(x) for x in (u['team1'], u['team2'])))}"


def cdl_game(u: dict, prices: dict, at: str, old: dict | None, conf: dict, now: datetime) -> dict:
    t, teams = parse_time(u['date']), [u['team1'], u['team2']]
    rows = {letters(r['team']): r for r in prices.get('cdl_compare') or [] if {letters(r.get('team1')), letters(r.get('team2'))} == {letters(x) for x in teams} and r.get('kalshi_mid') is not None}
    if prices.get('date') not in {t.date().isoformat(), t.astimezone(SITE_TZ).date().isoformat()}:
        rows = {}                            # another match of the same two teams
    f = u.get('python_forecast') or {}
    own1 = num(f.get('p_win', f.get('series_win_team1')))
    p1 = rows[letters(teams[0])]['kalshi_mid'] if letters(teams[0]) in rows else 1 - rows[letters(teams[1])]['kalshi_mid'] if letters(teams[1]) in rows else own1
    row = dict(key=cdl_key(u, t), sport='cdl', date=t.date().isoformat(), start=iso(t),
               away=teams[0], home=teams[1], away_name=teams[0], home_name=teams[1], started=False, review=[], projected=None, win=None)
    kept = keep_bet(old, t, now)
    if not kept and (p1 is None or abs(p1 - 0.5) < 1e-9):
        return finish(row, None, conf, now)
    first = kept['team_side'] == 'away' if kept else p1 > 0.5   # team1 is listed first, in the away place
    team, chance = teams[0 if first else 1], None if p1 is None else r4(p1 if first else 1 - p1)
    row['win'] = dict(side='away' if first else 'home', team=team, chance=chance)
    q = rows.get(letters(team))
    b = dict(market='moneyline', team_side='away' if first else 'home', team=team, line=None, label=bet_label('moneyline', team), ticker=q and q['ticker'],
             url=q and q.get('url'), ask=q and q['yes_ask'], own=None if own1 is None else r4(own1 if first else 1 - own1), chance=chance,
             market_prob=q and q['kalshi_mid'], priced_at=at, moved=bool(kept))
    return finish(row, b, conf, now)


# ------------------------------------------------------------------ props and parlays
def prop_rows(sport: str, d: dict) -> list:
    """The props in a picks file whose price our number still beats after the fee. Never a Best Pick."""
    out = []
    for lg in d.get('best_plays') or []:
        if lg.get('kind') != 'prop':
            continue
        why = lg.get('why') or {}
        own = why.get('player_model_prob')
        own = None if own is None else r4(own if lg['side'] == 'yes' else 1 - own)
        cost = lg['ask'] + (lg.get('fee') or 0)
        out.append(dict(key=f"{lg['ticker']}:{lg['side']}", sport=sport, game=lg.get('game'), start=lg.get('starts'), player=lg.get('player'), call=LEAN, headline=lg['label'],
                        reason='Our number is a little better than the price after the fee. Player props haven’t beaten Kalshi in our past tests, so none is a Best Pick.',
                        review=[], pick=dict(market='prop', side=lg['side'], team=lg.get('team'), line=lg.get('strike'), label=lg['label'], ticker=lg['ticker'],
                                             url=lg.get('url'), ask=lg['ask'], fee=lg.get('fee'), odds=odds(lg['ask']), chance=lg.get('model_prob'), own=own,
                                             required=r4(cost), market_prob=lg.get('market_prob'), priced_at=d.get('kalshi_retrieved_at'))))
    return out


def withhold(row: dict, why: str) -> dict:
    """v0.21.44: the data behind this game failed its checks (data_checks.py), so nothing is recommended.
    The bet is kept aside, so a soccer or CDL match gets the same one back when the data is fixed."""
    row.update(call=PASS, headline=DATA_PROBLEM, reason=why, held_pick=row.get('pick'), pick=None, projected=None, data_problem=True)
    row['markets'] = [dict(m, call=PASS, reason=why) for m in row['markets']]
    return row


def game_of(leg: dict, games: dict) -> dict | None:
    """The game a prop or parlay leg belongs to."""
    return games.get(leg.get('key')) or next((x for x in games.values() if not x['started'] and x['sport'] == leg.get('sport') and f"{x['away']} @ {x['home']}" == leg.get('game')), None)


def against(leg: dict, games: dict) -> bool:
    """True when a parlay leg bets against our pick on its game."""
    g = game_of(leg, games)
    if not g or not g.get('win'):
        return False
    ours = (g.get('pick') or {}).get('team_side') or g['win']['side']
    return kalshi.against_pick(leg, g.get(ours), g.get(ours + '_name'))


def parlay_row(name: str, p: dict | None, games: dict) -> dict | None:
    if not p or not p.get('legs'):
        return None
    broken = next((g for g in (game_of(x, games) for x in p['legs']) if g and g.get('data_problem')), None)
    if broken:
        return dict(call=PASS, reason=f"{DATA_PROBLEM} in {broken['away_name']} at {broken['home_name']}: {broken['reason']}")
    if any(against(x, games) for x in p['legs']):
        return dict(call=PASS, reason='One leg now goes against our pick on that game, so we would skip it.')
    t = p.get('tested') or {}
    if name == 'mixed' and p.get('step') == 'usual':
        return dict(call=LEAN, reason=f"{t.get('hits')} of {t.get('parlays')} past parlays picked this way hit, about break-even after fees.")
    if name == 'mixed' and p.get('step') in ('legs', 'any', 'payout', 'thin'):   # made until v0.21.54
        return dict(call=PASS, reason='It’s below our usual standard, so we would skip it.')
    if (p.get('ev_per_dollar') or 0) > 0:
        return dict(call=LEAN, reason='Our numbers are a little better than the price, but these parlays have no winning record yet.')
    return dict(call=PASS, reason='After fees it costs more than our chance is worth, so we would skip it.')


def parlays(d: dict, games: dict) -> dict:
    """Today's, NFL, NBA and college football from their own files; soccer and CDL from the mixed file's sections."""
    made = {n: d[n].get('parlay') for n in d}
    made.update({n: (x or {}).get('parlay') for n, x in (d['mixed'].get('sections') or {}).items()})
    return {n: parlay_row(n, p, games) for n, p in made.items()}


# ------------------------------------------------------------------ the file
def build(folder: Path, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    conf = read(folder / 'confidence.json')
    if not conf or 'main' not in conf:
        raise ValueError('confidence.json is missing')
    old = read(folder / OUTPUT) or {}
    before = {g['key']: g for g in old.get('games') or []}
    files, rows = picks_games(folder), []
    for rec in (read(folder / 'game_results.json') or {}).get('games') or []:
        if not rec.get('final') and parse_time(rec['kickoff']) > now:
            rows.append(saved_game(rec, files, conf, now))
    for sport in ('laliga', 'epl'):
        d = read(folder / f'{sport}_results.json') or {}
        for u in d.get('upcoming') or []:
            k = parse_time(u.get('kickoff'))
            if not u.get('started') and u.get('model') and (not k or k > now):
                rows.append(soccer_game(sport, u, d.get('generated_at'), before.get(u.get('event_ticker')), conf, now))
    prices = read(folder / 'daily_picks_results.json') or {}
    for u in (read(folder / 'cdl_results.json') or {}).get('upcoming') or []:
        t = parse_time(u.get('date'))
        if t and t > now and u.get('team1') and u.get('team2'):
            key = cdl_key(u, t)
            rows.append(cdl_game(u, prices, prices.get('kalshi_retrieved_at'), before.get(key), conf, now))
    health = read(folder / data_checks.OUTPUT)
    for r in rows:
        r['at'] = iso(now)
        why = data_checks.block_reason(health, r['sport'], r['key'], now)
        if why:
            withhold(r, why)
    have = {r['key'] for r in rows}
    for key, g in before.items():            # started: the last row from before the start, unchanged
        t = parse_time(g.get('start'))
        if key not in have and t and now - KEEP < t <= now:
            rows.append(dict(g, started=True))
    rows.sort(key=lambda r: (r.get('start') or r['date'], r['key']))
    games = {r['key']: r for r in rows}
    d = {n: read(folder / f) or {} for n, f in (('nfl', 'daily_picks_results.json'), ('nba', 'nba_picks_results.json'), ('cfb', 'cfb_picks_results.json'), ('mixed', 'mixed_picks_results.json'))}
    live = [r for r in rows if not r['started']]
    props = [p for n in ('nfl', 'nba') for p in prop_rows(n, d[n]) if not parse_time(p['start']) or parse_time(p['start']) > now]
    for p in props:
        g = game_of(p, games)
        why = data_checks.block_reason(health, p['sport'], g and g['key'], now, player=p.get('player'))
        if why:
            p.update(call=PASS, headline=DATA_PROBLEM, reason=why, pick=None, data_problem=True)
    return dict(schema_version=1, engine_version=ENGINE, generated_at=iso(now), games=rows,
                props=props,
                parlays=parlays(d, games),
                counts={c: sum(r['call'] == c for r in live) for c in (BEST, LEAN, PASS)},
                rules=dict(required=conf['main_at'], price=[LOW, HIGH], past={s: v['take'] for s, v in conf['main'].items()}))


def validate(d: dict, old: dict | None = None) -> dict:
    if not isinstance(d, dict) or d.get('schema_version') != 1 or not isinstance(d.get('games'), list):
        raise ValueError('recommendations: bad schema')
    seen = set()
    for g in d['games']:
        if g['key'] in seen:
            raise ValueError('duplicate game ' + g['key'])
        seen.add(g['key'])
        p = g.get('pick')
        if g['call'] not in (BEST, LEAN, PASS) or not g.get('reason') or not g.get('headline'):
            raise ValueError('incomplete result: ' + g['key'])
        if g['call'] != PASS and not (p and in_range(p['ask']) and p['ticker'] and whole(p['own']) >= whole(p['ask'] + p['fee'])):
            raise ValueError('a Lean or Best Pick that does not cover its price: ' + g['key'])
        if g['call'] == BEST and (whole(p['own']) < whole(p['required']) or g['review']):
            raise ValueError('a Best Pick below the bar: ' + g['key'])
    now_rows = {g['key']: g for g in d['games']}
    for g in (old or {}).get('games') or []:
        n = now_rows.get(g['key'])
        if g.get('started') and n and n.get('started') and n != g:    # a postponed game may open again
            raise ValueError('result changed after the start: ' + g['key'])
    return d['counts']


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true', help='accepted for the refresh; this script downloads nothing')
    ap.parse_args(argv)
    d = build(ROOT)
    validate(d, read(ROOT / OUTPUT))
    tmp = (ROOT / OUTPUT).with_suffix('.tmp')
    tmp.write_text(json.dumps(d, indent=1, allow_nan=False))
    tmp.replace(ROOT / OUTPUT)
    c = d['counts']
    print(f"Recommendations: {c['best']} best, {c['lean']} lean, {c['pass']} pass, {len(d['props'])} props")
    for g in d['games']:
        if g['call'] == BEST and not g['started']:
            print(f"  Best Pick: {g['headline']} {g['pick']['odds']} ({g['key']})")
    return 0


if __name__ == '__main__':
    sys.exit(main())
