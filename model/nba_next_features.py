"""v0.21.46 Features for the next-game NBA player model (nba_next_forecast.py).

A State holds what each player and team has done so far. Games are added in date order with
State.add(game); State.rows(...) describes a game that has not been added yet, so nothing from
the game being predicted (or later) can leak into its own features.

The features that helped most in testing: who is out, how many minutes and shots that frees up
compared with the player's recent games, and the player's share of the shots among those left.
Then (v0.21.46) his numbers in past games with a similar group of teammates, and on/off impact.
"""
from __future__ import annotations

import re
import unicodedata
from collections import deque

import numpy as np

# Each row also carries pm (box-score plus/minus, None when missing).
STATS = ['min', 'pts', 'reb', 'oreb', 'ast', 'tov', 'fga', 'fg3a', 'fg3m', 'fta', 'ftm', 'stl', 'blk', 'pf', 'starter']
IX = {s: i for i, s in enumerate(STATS)}
NS = len(STATS)
HALF_LIVES = (3, 10, 35, 90)                      # games
DECAY = np.array([.5 ** (1 / h) for h in HALF_LIVES])[:, None]
NEW_SEASON = np.array([.3, .5, .8, .92])[:, None]  # how much of last season's record is kept
RATE_PRIOR = np.array([60, 120, 200, 300])[:, None]  # minutes of position-average play mixed into each rate
RATE_STATS = ('pts', 'reb', 'ast', 'fg3m', 'fg3a', 'fga', 'fta', 'tov', 'oreb', 'pf', 'stl', 'blk')
OPP_STATS = ['pts', 'reb', 'ast', 'fg3m', 'fg3a', 'fta', 'stl', 'blk']
OPP_IX = [IX[s] for s in OPP_STATS]
OPP_POS_PRIOR = np.array([40, 15, 9, 4, 12, 8, 3, 2.])
OPP_ALL_PRIOR = np.array([100, 40, 24, 11, 33, 21, 8, 5.])
GONE_AFTER = 45                                   # days without a game before a player is no longer in the rotation
MIN_GAMES = 3
# Chance of sitting out by injury-report status. From Nov 2025 to Dec 2026, "Out" players never played,
# "Doubtful" played 1-3% of the time, "Questionable" about half, "Probable" about 9 in 10.
SIT_CHANCE = {'Out': 1.0, 'Doubtful': .98, 'Questionable': .5, 'Day-To-Day': .5, 'Probable': .09, 'Available': 0.0}
BENCHED = .6                                      # treated as out from this chance up
# v0.21.46: his numbers in past games with a similar group of teammates (docs/RELEASE_v0.21.46.md)
ALIKE = ('min', 'shots', 'ast', 'reb', 'pts', 'starter')
ALIKE_GAMES = 90                                  # how many of the team's past games are compared
ALIKE_HALF_LIFE = 25                              # games
ALIKE_MINUTES = (20., 70.)                        # how fast a game counts less per minute of different regulars
REGULAR = 12                                      # minutes a game from which a teammate's absence counts
ON_OFF_DECAY, ON_OFF_PRIOR = .985, 300            # per game; minutes of zero impact mixed in
HOME_EDGE = 2.5                                   # points


def name_key(s: str) -> str:
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower().replace('-', ' ')
    return re.sub(r'\b(jr|sr|ii|iii|iv)\b', '', re.sub(r'[^a-z ]', '', s)).replace(' ', '')


def pos_group(pos: str | None) -> int:
    """0 guard, 1 forward (or unknown), 2 center."""
    return {'G': 0, 'F': 1, 'C': 2}.get((pos or 'F')[-1:], 1)


def shots(a) -> float:
    """Possessions a player finishes: shots, trips to the line and turnovers."""
    return a[IX['fga']] + .44 * a[IX['fta']] + a[IX['tov']]


class Player:
    __slots__ = ('sums', 'n', 'last', 'team', 'minutes', 'vacated', 'season_n', 'season', 'role', 'pos', 'impact')

    def __init__(self, pos: int):
        self.sums = np.zeros((4, NS + 1))   # decayed totals per half-life; last column counts games
        self.n = 0
        self.last = self.team = None
        self.minutes = deque(maxlen=10)
        self.vacated = np.zeros(7)          # what teammates' absences usually freed up in his recent games
        self.season_n = self.season = 0
        self.role = np.zeros((2, 2))        # minutes and games off the bench / as a starter
        self.impact = np.zeros(4)           # team margin and minutes with him on the court, then off it
        self.pos = pos

    def on_off(self) -> tuple[float, float]:
        """Team margin per 48 minutes with him on the court, and how much better that is than with him off it."""
        on, off = (48 * self.impact[i] / (self.impact[i + 1] + ON_OFF_PRIOR) for i in (0, 2))
        return on, on - off

    def avg(self):
        return self.sums[:, :NS] / np.maximum(self.sums[:, NS:], 1e-9)

    def rate(self, prior):
        return (self.sums[:, :NS] + RATE_PRIOR * prior[self.pos]) / (self.sums[:, :1] + RATE_PRIOR)


class Team:
    __slots__ = ('pace', 'allowed', 'last', 'days', 'games', 'margin', 'impact')

    def __init__(self):
        self.pace = np.zeros(2)
        self.allowed = np.zeros((3, len(OPP_STATS), 2))  # by position: actual, expected
        self.last = None
        self.days = deque(maxlen=6)
        self.games = deque(maxlen=ALIKE_GAMES)  # {player id: ALIKE numbers} for everyone who played
        self.margin = self.impact = 0.      # recent average margin, and combined on/off of those who played


class State:
    """prior: per-minute rates by position (3 x stats), from the first season on file."""

    def __init__(self, prior):
        self.prior = np.asarray(prior, float)
        self.players: dict[str, Player] = {}
        self.teams: dict[str, Team] = {}
        self.league_pace = np.array([99. * 50, 50.])
        self.done: set[str] = set()

    def team(self, t) -> Team:
        return self.teams.setdefault(t, Team())

    def rotation(self, t, day, season) -> dict[str, Player]:
        return {q: p for q, p in self.players.items()
                if p.team == t and p.season == season and p.last is not None and (day - p.last).days <= GONE_AFTER}

    # ------------------------------------------------------------ one side of one game
    def side(self, t, day, season, listed: dict[str, int], sit: dict[str, float], starters=None) -> dict:
        """listed: {player id: position} on the team tonight. sit: chance each player is out (missing = playing if
        listed, out if not). Starters are guessed from recent games unless given."""
        rot = self.rotation(t, day, season)
        chance = {q: sit.get(q, 0.0 if q in listed else 1.0) for q in set(rot) | set(listed)}
        active = [q for q in chance if chance[q] < BENCHED]
        vac, vac_pos = np.zeros(7), np.zeros(3)
        for q, p in rot.items():
            w = chance[q]
            if w > 0 and p.n >= MIN_GAMES:
                a = p.avg()[1]
                vac += w * np.array([a[0], shots(a), a[IX['ast']], a[IX['reb']], a[IX['fg3a']], a[IX['blk']], a[IX['pts']]])
                vac_pos[p.pos] += w * a[0]
        order, use = [], {}
        for q in active:
            p = self.players.get(q)
            if p:
                a = p.avg()[1]
                order.append((a[0], listed.get(q, p.pos), q))
                use[q] = np.array([shots(a), a[IX['ast']], a[IX['reb']], a[IX['fg3a']], a[IX['pts']]])
            else:
                order.append((8.0, listed.get(q, 1), q))
                use[q] = np.array([4, 1, 2, 1.5, 3.])
        order.sort(reverse=True)

        def started(q):
            p = self.players.get(q)
            return 0.0 if p is None else p.avg()[0][IX['starter']] * 100 + p.avg()[0][0]
        five = set(starters) if starters is not None else set(sorted(sorted(active), key=lambda q: -started(q))[:5])
        return dict(team=t, active=active, chance=chance, vac=vac, vac_pos=vac_pos, order=order, use=use, five=five, listed=listed)

    def rows(self, game: dict, sides: dict[str, dict], who=None) -> list[dict]:
        """Feature rows for the players in `who` (ids; default: everyone active) of an upcoming game.
        game: home, away, day, playoff, and optionally last_day {team: date of the game before this one}."""
        out, day = [], game['day']
        alike = {t: self.alike(t, sides[t]['active']) for t in sides}
        missing = {t: self.impact(sides[t]['active']) - self.team(t).impact for t in sides}
        for t, o, home in ((game['home'], game['away'], 1), (game['away'], game['home'], 0)):
            s, so, T, O = sides[t], sides[o], self.team(t), self.team(o)
            before = game.get('last_day') or {}
            last, olast = before.get(t) or T.last, before.get(o) or O.last
            rest = (day - last).days if last is not None else 10
            orest = (day - olast).days if olast is not None else 10
            days = list(T.days) + ([last] if last is not None and last != T.last else [])
            league = self.league_pace[0] / self.league_pace[1]
            base = dict(home=home, rest=min(rest, 6), b2b=int(rest == 1), orest=min(orest, 6), ob2b=int(orest == 1),
                        n7=sum((day - z).days <= 7 for z in days[-6:]),
                        pace=(T.pace[0] + league * 5) / (T.pace[1] + 5), opace=(O.pace[0] + league * 5) / (O.pace[1] + 5),
                        playoff=int(game['playoff']), sumact=sum(a for a, _, _ in s['order']), nact=len(s['order']),
                        top8=sum(a for a, _, _ in s['order'][:8]), **{f'v{i}': s['vac'][i] for i in range(7)},
                        ov0=so['vac'][0], ov3=so['vac'][3], ov5=so['vac'][5],
                        nst_big=sum((s['listed'].get(q) if q in s['listed'] else self.players[q].pos) == 2 for q in s['five']),
                        im_t=missing[t], im_o=missing[o], mg_t=T.margin, mg_o=O.margin)
            base['mg_exp'] = T.margin - O.margin + missing[t] - missing[o] + (HOME_EDGE if home else -HOME_EDGE)
            base['mg_abs'] = abs(base['mg_exp'])
            by_pos = (O.allowed[:, :, 0] + OPP_POS_PRIOR) / (O.allowed[:, :, 1] + OPP_POS_PRIOR)
            overall = (O.allowed[:, :, 0].sum(0) + OPP_ALL_PRIOR) / (O.allowed[:, :, 1].sum(0) + OPP_ALL_PRIOR)
            top9 = [q for _, _, q in s['order'][:9]]
            for q in (s['active'] if who is None else who.get(t, ())):
                p = self.players.get(q)
                if p is None or p.n < MIN_GAMES:
                    continue
                a, r, h, k, st = p.avg(), p.rate(self.prior), list(p.minutes), s['listed'].get(q, p.pos), int(q in s['five'])
                f = dict(base, pid=q, team=t, opp=o, pg=k, st=st, n=min(p.n, 300), sn=p.season_n if p.season == game['season'] else 0,
                         days=min((day - p.last).days, 60), newteam=int(p.team != t), m1=h[-1], m2=np.mean(h[-2:]), mmed=np.median(h[-5:]),
                         mmax=max(h), msd=np.std(h), mst=(p.role[st, 0] + 3 * a[1, 0]) / (p.role[st, 1] + 3),
                         stsh=a[1, IX['starter']], stsh3=a[0, IX['starter']], samepos=s['vac_pos'][k],
                         rank=sum(z > a[1, 0] for z, _, _ in s['order']), posmin=sum(z for z, kk, i in s['order'] if kk == k and i != q),
                         **{f'dv{j}': s['vac'][j] - p.vacated[j] for j in range(7)})
                rest9 = sum((s['use'][i] for i in top9 if i != q), np.zeros(5))
                rest5 = sum((s['use'][i] for i in s['five'] if i != q and i in s['use']), np.zeros(5))
                for j in range(5):
                    f[f'c9_{j}'], f[f'cs_{j}'] = rest9[j], rest5[j]
                own = s['use'].get(q)
                f['ush'] = own[0] / (own[0] + rest9[0]) if own is not None else np.nan
                f['back'] = min(p.season_n, 20) if p.season == game['season'] else 0
                for j, hl in enumerate(HALF_LIVES):
                    f[f'mn{hl}'] = a[j, 0]
                for x in RATE_STATS:
                    for j, hl in enumerate(HALF_LIVES):
                        f[f'{x}_r{hl}'] = r[j, IX[x]]
                    f[f'{x}_a10'], f[f'{x}_a3'] = a[1, IX[x]], a[0, IX[x]]
                f['on'], f['onoff'] = p.on_off()
                f.update(alike[t].get(q, {}))
                for j, x in enumerate(OPP_STATS):
                    f['of_' + x], f['oa_' + x] = by_pos[k, j], overall[j]
                out.append(f)
        return out

    def impact(self, ids) -> float:
        """Combined on/off of these players at their usual minutes."""
        return sum(p.avg()[1, 0] * p.on_off()[1] for q in ids if (p := self.players.get(q))) / 48

    def alike(self, t: str, active: list[str]) -> dict[str, dict]:
        """Each player's numbers in the team's past games, weighted by how closely the regulars who played match `active`."""
        games, here = self.team(t).games, set(active)
        usual = {q: self.players[q].avg()[1, 0] for q in here.union(*games) if q in self.players}
        regular = {q for q, m in usual.items() if m >= REGULAR}
        past = [(g, .5 ** ((len(games) - 1 - i) / ALIKE_HALF_LIFE), sum(usual[q] for q in regular if (q in here) != (q in g)))
                for i, g in enumerate(games)]
        out = {}
        for q in active:
            if q not in self.players:
                continue
            a = self.players[q].avg()[1]
            mins = max(a[0], 1)
            base = np.array([a[0], shots(a) / mins, a[IX['ast']] / mins, a[IX['reb']] / mins, a[IX['pts']] / mins, a[IX['starter']]])
            v = np.array([g[q] for g, _, _ in past if q in g]).reshape(-1, len(ALIKE))
            age, gap = (np.array([x[i] for x in past if q in x[0]], float) for i in (1, 2))
            f = out[q] = {}
            for scale in ALIKE_MINUTES:
                w = age * np.exp(-gap / scale)
                x = (w @ v + 20 * base) / (w @ v[:, 0] + 20)                                # per minute
                x[[0, 5]] = (w @ v[:, [0, 5]] + 2 * base[[0, 5]]) / (w.sum() + 2)           # per game
                f.update({f'al_{k}{scale:.0f}': x[j] for j, k in enumerate(ALIKE)}, **{f'al_n{scale:.0f}': w.sum()})
                f.update({f'al_d{k}{scale:.0f}': x[j] - base[j] for j, k in enumerate(ALIKE[:5])})
        return out

    # ------------------------------------------------------------ a finished game
    def add(self, game: dict, box: dict[str, list[dict]]) -> None:
        """box: {team: [player rows with id, pos, played, out, and STATS]}. Each game counts once."""
        if game['id'] in self.done:
            return
        self.done.add(game['id'])
        day, season = game['day'], game['season']
        sides = {t: self.played_side(t, day, season, box[t]) for t in (game['home'], game['away'])}
        on = {t: [x for x in box[t] if x['played'] and x['min'] > 0] for t in sides}
        impact = {t: self.impact(x['id'] for x in on[t]) for t in sides}
        score = {t: sum(x['pts'] for x in on[t]) for t in sides}
        for t, o, home in ((game['home'], game['away'], 1), (game['away'], game['home'], 0)):
            rows, T, O = on[t], self.team(t), self.team(o)
            if len(rows) < 5:
                continue
            tot = {s: sum(x[s] for x in rows) for s in STATS}
            length = 1 + max(0, (tot['min'] - 240) / 25) * 5 / 48   # overtime
            poss = (tot['fga'] + .44 * tot['fta'] - tot['oreb'] + tot['tov']) / length
            margin, mins = score[t] - score[o], max(48, tot['min'] / 5)
            T.margin += .06 * (margin - T.margin)
            T.impact += .08 * (impact[t] - T.impact)
            T.games.append({x['id']: np.array([x['min'], shots([x[s] for s in STATS]), x['ast'], x['reb'], x['pts'], x['starter']], float) for x in rows})
            T.pace = T.pace * .94 + [poss, 1]
            self.league_pace = self.league_pace * .9995 + [poss, 1]
            O.allowed *= .95
            for x in rows:
                p, vals = self.players.get(x['id']), np.array([x[s] for s in STATS], float)
                if p is not None and p.n >= MIN_GAMES:
                    O.allowed[x['pos'], :, 0] += vals[OPP_IX]
                    O.allowed[x['pos'], :, 1] += p.rate(self.prior)[2][OPP_IX] * x['min']
                if p is None:
                    p = self.players[x['id']] = Player(x['pos'])
                if p.season != season:
                    p.sums *= NEW_SEASON
                    p.season_n, p.season = 0, season
                    p.vacated = p.vacated * 0
                p.sums *= DECAY
                p.sums += np.r_[vals, 1.]
                p.n += 1
                p.season_n += 1
                p.last, p.team, p.pos = day, t, x['pos']
                p.minutes.append(x['min'])
                p.vacated = p.vacated + (sides[t]['vac'] - p.vacated) * max(.1, 1 / p.season_n)
                if x['pm'] is not None:
                    p.impact = p.impact * ON_OFF_DECAY + [x['pm'], x['min'], margin - x['pm'], max(0, mins - x['min'])]
                b = int(x['starter'] == 1)
                p.role[b] = p.role[b] * .9 + [x['min'], 1]
            T.last = day
            T.days.append(day)

    def played_side(self, t, day, season, rows, starters=None) -> dict:
        """A finished game's side: everyone who dressed was available."""
        listed = {x['id']: x['pos'] for x in rows if x['played'] or not x['out']}
        return self.side(t, day, season, listed, {}, starters)
