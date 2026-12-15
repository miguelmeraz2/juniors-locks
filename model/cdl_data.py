"""v0.21.4 Call of Duty League data: Liquipedia fetcher, wikitext parser and CSV import.

Source: Liquipedia Call of Duty wiki (https://liquipedia.net/callofduty), MediaWiki API.
Content is CC-BY-SA 3.0; attribution is shown on the CDL page. Liquipedia's API usage
rules ask for: a User-Agent naming the tool and a contact, gzip, and at most one
request every 2 seconds (action=parse is stricter and is not used here). This module
only calls action=query (page lists and raw wikitext), in batches of up to 50 pages.

Output is a list of match dicts in one canonical shape, shared with the CSV importer:
  {match_id, date (UTC ISO or ''), season, event, team1, team2, best_of,
   finished (bool), series1, series2, maps: [{map_no, map, mode, score1, score2, winner}]}

Seasons are derived from dates (season Y runs October Y-1 to September Y), never fixed.
"""
from __future__ import annotations

import csv
import datetime as dt
import gzip
import json
import os
import pathlib
import re
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
CACHE = ROOT / 'cache'
SOURCES = ROOT / 'cdl_sources.json'
ALIASES = ROOT / 'cdl_aliases.csv'
STATE = pathlib.Path.home() / 'Library' / 'Application Support' / 'Edge Analytics' / 'v18'
API = 'https://liquipedia.net/{wiki}/api.php'
MIN_INTERVAL = 2.1  # seconds between requests (Liquipedia: 1 request / 2 s)

MODE_NAMES = {
    'hardpoint': 'Hardpoint', 'hp': 'Hardpoint',
    'searchanddestroy': 'Search & Destroy', 'searchdestroy': 'Search & Destroy',
    'snd': 'Search & Destroy', 'sd': 'Search & Destroy', 'search': 'Search & Destroy',
    'control': 'Control', 'ctrl': 'Control', 'con': 'Control', 'cntrl': 'Control', 'overload': 'Overload', 'ol': 'Overload', 'ovl': 'Overload',
    'uplink': 'Uplink', 'domination': 'Domination', 'dom': 'Domination',
}
# Time-zone abbreviations and UTC offsets, copied from Liquipedia's Module:Timezone/Data
# (https://github.com/Liquipedia/Lua-Modules, lua/wikis/commons/Timezone/Data.lua). ABT = Alberta Time, UTC-6.
TZ = {'ABT': -6, 'ACDT': 10.5, 'ACST': 9.5, 'ADT': -3, 'AEDT': 11, 'AEST': 10, 'AKDT': -8, 'AKST': -9,
      'ALMT': 5, 'AMT': 4, 'AQTT': 5, 'ART': -3, 'AST': 3, 'ATST': -4, 'AZT': 4, 'BDST': 6, 'BNT': 8,
      'BOT': -4, 'BRST': -2, 'BRT': -3, 'BST': 1, 'BTT': 6, 'CAT': 2, 'CDT': -5, 'CEST': 2, 'CET': 1,
      'CKT': -10, 'CLST': -3, 'CLT': -4, 'COT': -5, 'CST': 8, 'CT': -6, 'EAT': 3, 'ECT': -5, 'EDT': -4,
      'EEST': 3, 'EET': 2, 'EST': -5, 'GET': 4, 'GMT': 0, 'GST': 4, 'HKT': 8, 'ICT': 7, 'IDT': 3,
      'IRDT': 4.5, 'IRST': 3.5, 'IST': 5.5, 'JST': 9, 'KGT': 6, 'KST': 9, 'MDT': -6, 'MMT': 6.5, 'MSK': 3,
      'MST': -7, 'MUT': 4, 'MVT': 5, 'MYT': 8, 'NDT': -3.5, 'NPT': 5.75, 'NST': -3.5, 'NZDT': 13, 'NZST': 12,
      'PCT': -7, 'PDT': -7, 'PET': -5, 'PHST': 8, 'PHT': 8, 'PKT': 5, 'PST': -8, 'PYT': -4, 'SAST': 2,
      'SGT': 8, 'SST': -11, 'THA': 7, 'TJT': 5, 'TMT': 5, 'TRT': 3, 'TST': 8, 'ULAT': 8, 'UTC': 0, 'UZT': 5,
      'VET': -4, 'VLAT': 10, 'WAT': 1, 'WEST': 1, 'WET': 0, 'WIB': 7, 'WITA': 8}

# Liquipedia team-template codes seen on CDL pages (2024-25 checked against real pages).
# model/cdl_aliases.csv overrides these. Unknown short codes are shown in capitals and listed in the parse summary.
TEAM_CODES = {
    'atl': 'Atlanta FaZe', 'bos': 'Boston Breach', 'car': 'Carolina Royal Ravens',
    'lv': 'Las Vegas Legion', 'lvl': 'Las Vegas Legion', 'lag': 'Los Angeles Guerrillas',
    'lagm': 'Los Angeles Guerrillas', 'lagm8': 'Los Angeles Guerrillas', 'lat': 'Los Angeles Thieves',
    'mia': 'Miami Heretics', 'min': 'Minnesota ROKKR', 'ny': 'New York Subliners', 'nys': 'New York Subliners',
    'nysl': 'New York Subliners', 'c9ny': 'Cloud9 New York', 'sea': 'Seattle Surge', 'van': 'Vancouver Surge',
    'tx': 'OpTic Texas', 'optx': 'OpTic Texas', 'tor': 'Toronto Ultra', 'vf': 'Vegas Falcons',
    'lon': 'London Royal Ravens', 'par': 'Paris Legion', 'dal': 'Dallas Empire', 'chi': 'Chicago Huntsmen',
    'fla': 'Florida Mutineers', 'optic': 'OpTic Chicago',
    # Long-form spellings, so seasons written with full names join the coded ones.
    'la thieves': 'Los Angeles Thieves', 'la guerrillas': 'Los Angeles Guerrillas',
    'los angeles guerrillas m8': 'Los Angeles Guerrillas', 'la guerrillas m8': 'Los Angeles Guerrillas',
    # 2026-27 codes, matched to the full names in each page's participant list.
    'fv': 'FaZe Vegas', 'g2m': 'G2 Minnesota', 'g2mn': 'G2 Minnesota', 'pgm': 'Paris Gentle Mates',
    'pm8': 'Paris Gentle Mates', 'riy': 'Riyadh Falcons', 'ryd': 'Riyadh Falcons', 'ldn': 'London Royal Ravens',
    'flo': 'Florida Mutineers', 'bush': 'Telluride Bush Gaming', 'omit': 'OMiT Brooklyn', 'omitb': 'OMiT Brooklyn',
    'war': 'Team WaR', 'roc': 'ROC eSports', 'hunt': 'Huntsmen',
    'ny subliners': 'New York Subliners', 'faze': 'Atlanta FaZe', 'atlanta faze': 'Atlanta FaZe',
}
_TEAM_KEYS = {re.sub(r'[^a-z0-9]', '', k): v for k, v in TEAM_CODES.items()}
UNKNOWN_CODES: dict[str, int] = {}
UNKNOWN_MODES: dict[str, int] = {}
UNKNOWN_ZONES: dict[str, int] = {}


def season_of(date: str | dt.date | dt.datetime) -> int:
    d = dt.date.fromisoformat(str(date)[:10]) if not isinstance(date, dt.date) else date
    return d.year + 1 if d.month >= 10 else d.year


def current_season(today: dt.date | None = None) -> int:
    return season_of(today or dt.datetime.now(dt.timezone.utc).date())


def normalize_mode(s: str) -> str:
    key = re.sub(r'[^a-z]', '', str(s).lower().replace('&', 'and'))
    if key in MODE_NAMES:
        return MODE_NAMES[key]
    # Unknown short codes (e.g. a new game's mode) are shown in capitals and listed in the parse summary.
    raw = str(s).strip()
    if raw and len(raw) <= 4 and ' ' not in raw:
        UNKNOWN_MODES[raw.upper()] = UNKNOWN_MODES.get(raw.upper(), 0) + 1
        return raw.upper()
    return raw.title()


def load_aliases(path: pathlib.Path = ALIASES) -> dict[str, str]:
    out = {}
    if path.exists():
        with path.open(newline='') as f:
            for r in csv.DictReader(line for line in f if not line.lstrip().startswith('#')):
                if r.get('from') and r.get('to'):
                    out[key(r['from'])] = r['to'].strip()
    return out


def key(name: str) -> str:
    return re.sub(r'[^a-z0-9]', '', str(name).lower())


def team_name(raw: str, aliases: dict[str, str]) -> str:
    raw = re.sub(r'\s+', ' ', str(raw).replace('_', ' ')).strip()
    if key(raw) in aliases:
        return aliases[key(raw)]
    if key(raw) in _TEAM_KEYS:
        return _TEAM_KEYS[key(raw)]
    if raw and ' ' not in raw and len(raw) <= 5 and raw == raw.lower():
        UNKNOWN_CODES[raw] = UNKNOWN_CODES.get(raw, 0) + 1
        return raw.upper()
    # Liquipedia team templates are lower case ("optic texas"); title-case them for display.
    if raw and raw == raw.lower():
        fixed = {'optic': 'OpTic', 'faze': 'FaZe', 'rokkr': 'ROKKR', 'nysl': 'NYSL'}
        raw = ' '.join(w.upper() if w in {'lv', 'ny', 'la', 'dc'} else fixed.get(w, w.capitalize()) for w in raw.split(' '))
    return raw


# ---------------------------------------------------------------- wikitext parsing
def _blocks(text: str, name_re: str):
    """Yield (start, inner) for each balanced {{Name|...}} template matching name_re."""
    for m in re.finditer(r'\{\{\s*(' + name_re + r')\s*(?=[|}\n])', text, flags=re.I):
        depth, i = 0, m.start()
        while i < len(text) - 1:
            two = text[i:i + 2]
            if two == '{{':
                depth += 1; i += 2; continue
            if two == '}}':
                depth -= 1; i += 2
                if depth == 0:
                    yield m.start(), text[m.end():i - 2]
                    break
                continue
            i += 1


def _params(inner: str) -> tuple[list[str], dict[str, str]]:
    parts, depth, cur, i = [], 0, [], 0
    while i < len(inner):
        two = inner[i:i + 2]
        if two in ('{{', '[['):
            depth += 1; cur.append(two); i += 2; continue
        if two in ('}}', ']]'):
            depth -= 1; cur.append(two); i += 2; continue
        if inner[i] == '|' and depth == 0:
            parts.append(''.join(cur)); cur = []; i += 1; continue
        cur.append(inner[i]); i += 1
    parts.append(''.join(cur))
    pos, named = [], {}
    for p in parts[1:] if parts and not parts[0].strip() else parts:
        if '=' in p and re.match(r'^\s*[\w ]+\s*=', p):
            k, v = p.split('=', 1)
            named[k.strip().lower()] = v.strip()
        elif p.strip():
            pos.append(p.strip())
    return pos, named


def _strip_comments(text: str) -> str:
    return re.sub(r'<!--.*?-->', '', text, flags=re.S)


def parse_date(raw: str) -> str:
    """Return a UTC ISO timestamp, or '' if the date cannot be read."""
    if not raw:
        return ''
    tzm = re.search(r'\{\{\s*abbr/(\w+)\s*\}\}', raw, flags=re.I) or re.search(r'\b(UTC|GMT|[ECMP][SD]T|CES?T|BST|KST|JST)\b', raw)
    zone = tzm.group(1).upper() if tzm else 'UTC'
    if zone not in TZ:
        UNKNOWN_ZONES[zone] = UNKNOWN_ZONES.get(zone, 0) + 1
    offset = TZ.get(zone, 0)
    s = re.sub(r'\{\{.*?\}\}', '', raw)
    s = re.sub(r'\b(UTC|GMT|[ECMP][SD]T|CES?T|BST|KST|JST)\b', '', s).replace(',', ' ')
    s = re.sub(r'(\d)\s*-\s+(\d)', r'\1 \2', s)  # '2025-01-24 - 15:00' and the typo '2026-06-26- 12:00'
    s = re.sub(r'\s+', ' ', s).strip()
    for fmt in ('%B %d %Y %H:%M', '%b %d %Y %H:%M', '%Y-%m-%d %H:%M', '%Y-%m-%dT%H:%M', '%B %d %Y', '%Y-%m-%d'):
        try:
            d = dt.datetime.strptime(s, fmt)
            return (d - dt.timedelta(hours=offset)).replace(tzinfo=dt.timezone.utc).isoformat().replace('+00:00', 'Z')
        except ValueError:
            continue
    return ''


NOT_PLAYED = {'skip', 'np', 'canceled', 'cancelled'}


def _ts(iso: str):
    try:
        return dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp() if iso else None
    except ValueError:
        return None


def _int(v):
    try:
        return int(re.sub(r'[^\d-]', '', str(v)))
    except ValueError:
        return None


def parse_page(title: str, text: str, aliases: dict[str, str] | None = None, stats: dict | None = None,
               now: dt.datetime | None = None) -> list[dict]:
    """Parse {{Match}} blocks. If stats is a dict, count blocks and skip reasons and keep one raw sample per reason."""
    aliases = aliases or {}
    stats = stats if stats is not None else {}
    counts = stats.setdefault('counts', {})
    samples = stats.setdefault('samples', {})

    def note(reason, raw):
        counts[reason] = counts.get(reason, 0) + 1
        samples.setdefault(reason, f'{title}: ' + re.sub(r'\s+', ' ', raw)[:600])

    text = _strip_comments(text)
    event = re.sub(r'^Call of Duty League/', 'CDL ', title.replace('_', ' '))
    event = re.sub(r'^CDL Season (\d+)\b', lambda m: f'CDL {int(m.group(1)) + int(DEFAULT_SOURCES["season_offset"])}', event).replace('/', ' · ')
    # Prefer the page's own tournament name, e.g. 'Call of Duty League 2027: Kickoff Classic' -> 'CDL 2027: Kickoff Classic'.
    ib = re.search(r'\{\{\s*Infobox league[^}]*?\|\s*name\s*=\s*([^|\n}]+)', text, flags=re.I)
    if ib and ib.group(1).strip():
        event = re.sub(r'^Call of Duty League\b', 'CDL', ib.group(1).strip())
    out, last_bo = [], None
    now = (now or dt.datetime.now(dt.timezone.utc)).timestamp()
    for n, (start, inner) in enumerate(_blocks(text, r'Match')):
        counts['match blocks'] = counts.get('match blocks', 0) + 1
        pos, p = _params(inner)
        opp = []
        for side in ('opponent1', 'opponent2'):
            raw = p.get(side, '')
            tb = list(_blocks(raw, r'TeamOpponent|Opponent'))
            if tb:
                tpos, tnamed = _params(tb[0][1])
                name = tnamed.get('template') or tnamed.get('1') or (tpos[0] if tpos else '')
                opp.append((name, tnamed.get('score', '')))
            else:
                opp.append((raw, ''))
        if not all(o[0] and key(o[0]) not in {'tbd', 'bye', ''} for o in opp):
            note('skipped: opponent missing or TBD', inner)
            continue
        maps = []
        for i in range(1, 10):
            mraw = p.get(f'map{i}')
            if not mraw:
                continue
            mb = list(_blocks(mraw, r'Map'))
            if not mb:
                continue
            _, mp = _params(mb[0][1])
            s1, s2 = _int(mp.get('score1')), _int(mp.get('score2'))
            wraw = mp.get('winner', '').strip().lower()
            if wraw in NOT_PLAYED or mp.get('finished', '').strip().lower() in NOT_PLAYED:
                counts['maps not played (skip)'] = counts.get('maps not played (skip)', 0) + 1
                continue
            w = _int(wraw) if re.fullmatch(r'\d+', wraw) else next(
                (i + 1 for i, o in enumerate(opp) if wraw and key(wraw) == key(o[0])), None)  # winner=<team code>
            if w not in (1, 2) and s1 is not None and s2 is not None and s1 != s2:
                w = 1 if s1 > s2 else 2
            if not mp.get('map', '').strip():
                note('map dropped: no map name (Liquipedia ignores these too)', mraw)
                continue
            if not mp.get('mode'):
                note('map dropped: no mode', mraw)
                continue
            if w not in (1, 2) and s1 is None and s2 is None and not wraw:
                counts['maps without a result yet'] = counts.get('maps without a result yet', 0) + 1
                continue
            if w not in (1, 2):
                note('map dropped: no winner/scores', mraw)
                continue
            maps.append(dict(map_no=i, map=mp.get('map', '').strip(), mode=normalize_mode(mp['mode']),
                             score1=s1, score2=s2, winner=w))
        date = parse_date(p.get('date', ''))
        fin_raw, win_raw = p.get('finished', '').strip().lower(), p.get('winner', '').strip().lower()
        if fin_raw in NOT_PLAYED or win_raw in NOT_PLAYED:
            note('skipped: marked not played', inner)
            continue
        s1 = _int(opp[0][1]); s2 = _int(opp[1][1])
        if maps:
            s1 = sum(m['winner'] == 1 for m in maps); s2 = sum(m['winner'] == 2 for m in maps)
        started = _ts(date)
        if started and started > now and maps:
            note('future match: entered results ignored', inner)
            maps, s1, s2 = [], None, None
        # Liquipedia carries |bestof= forward to later matches on the same page.
        bo = _int(p.get('bestof')) or last_bo
        last_bo = bo or last_bo
        # Same rule as Liquipedia's Module:MatchGroup/Input/Util: an explicit finished flag wins; otherwise a
        # winner, a won majority, or a start time more than ~8.5 h ago (24 h if the time is inexact) means finished.
        if started and started > now:
            finished = False
        elif fin_raw in {'true', '1', 'yes', 'false', '0', 'no'}:
            finished = fin_raw in {'true', '1', 'yes'}
        else:
            won = max(s1 or 0, s2 or 0)
            exact = bool(re.search(r'\d:\d', p.get('date', '')))
            finished = (_int(win_raw) in (1, 2) or bool(bo and won >= bo // 2 + 1)
                        or bool(started and now > started + (30800 if exact else 86400)))
        if not bo:
            bo = 2 * max(s1 or 0, s2 or 0) - 1 if finished and max(s1 or 0, s2 or 0) else 5
        if finished and not maps:
            note('skipped: finished but no usable maps', inner)
            continue  # completed series without map detail cannot be scored by mode
        if not date:
            note('skipped: no readable date', p.get('date', '') or inner)
            continue
        counts['parsed: completed' if finished else 'parsed: upcoming'] = counts.get('parsed: completed' if finished else 'parsed: upcoming', 0) + 1
        mid = re.sub(r'[^A-Za-z0-9/]+', '_', title) + '#' + (p.get('matchid') or f'M{n + 1}')
        out.append(dict(match_id=mid, date=date, season=season_of(date), event=event,
                        team1=team_name(opp[0][0], aliases), team2=team_name(opp[1][0], aliases),
                        best_of=bo, finished=bool(finished), series1=s1, series2=s2, maps=maps))
    return out


# ---------------------------------------------------------------- CSV import
CSV_COLUMNS = ['match_id', 'date', 'event', 'team1', 'team2', 'best_of', 'map_no', 'map', 'mode', 'score1', 'score2']


def read_csv(path: str | pathlib.Path, aliases: dict[str, str] | None = None) -> list[dict]:
    """One row per map. A match row with an empty map_no and a future date is an upcoming match."""
    aliases = aliases or load_aliases()
    matches: dict[str, dict] = {}
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f))
    missing = [c for c in CSV_COLUMNS if rows and c not in rows[0]]
    if missing:
        raise ValueError(f'CSV missing columns: {missing}')
    for r in rows:
        date = r['date'].strip()
        if date and 'T' not in date:
            date += 'T00:00:00Z'
        m = matches.setdefault(r['match_id'], dict(
            match_id=r['match_id'], date=date, season=season_of(date), event=r.get('event', ''),
            team1=team_name(r['team1'], aliases), team2=team_name(r['team2'], aliases),
            best_of=_int(r.get('best_of')) or 5, finished=False, series1=0, series2=0, maps=[]))
        if str(r.get('map_no', '')).strip():
            s1, s2 = _int(r['score1']), _int(r['score2'])
            if s1 is None or s2 is None or s1 == s2:
                raise ValueError(f'Map {r["match_id"]}/{r["map_no"]} needs two different scores')
            m['maps'].append(dict(map_no=_int(r['map_no']), map=r.get('map', ''), mode=normalize_mode(r['mode']),
                                  score1=s1, score2=s2, winner=1 if s1 > s2 else 2))
    for m in matches.values():
        m['maps'].sort(key=lambda x: x['map_no'])
        m['finished'] = bool(m['maps'])
        m['series1'] = sum(x['winner'] == 1 for x in m['maps'])
        m['series2'] = sum(x['winner'] == 2 for x in m['maps'])
    return list(matches.values())


# ---------------------------------------------------------------- Liquipedia fetcher
PLACEHOLDER_DOMAINS = ('example.com', 'example.org', 'example.net')


def valid_contact(c: str) -> bool:
    """A usable contact: non-empty, one line, no parentheses, not a documentation placeholder."""
    c = c.strip()
    if not c or any(ch.isspace() or ch in '()' for ch in c):
        return False
    host = c.rsplit('@', 1)[-1].lower() if '@' in c else urllib.parse.urlparse(c if '//' in c else '//' + c).hostname or ''
    return not any(host == d or host.endswith('.' + d) for d in PLACEHOLDER_DOMAINS)


def contact() -> str:
    c = os.environ.get('CDL_CONTACT', '').strip()
    f = STATE / 'cdl_contact.txt'
    if not c and f.exists():
        c = f.read_text().strip()
    if not c:
        raise ValueError('Liquipedia asks for contact details in the User-Agent; run bash configure_cdl.command')
    if not valid_contact(c):
        raise ValueError(f'Liquipedia contact "{c}" is a placeholder or invalid; run bash configure_cdl.command '
                         'and enter your real email or URL (or set CDL_CONTACT)')
    return c


class Client:
    def __init__(self, wiki: str, ua_contact: str):
        self.url = API.format(wiki=wiki)
        self.ua = f'JuniorsLocks/0.21.4 (local research tool; {ua_contact})'
        self.last = 0.0

    def get(self, params: dict) -> dict:
        wait = MIN_INTERVAL - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        q = urllib.parse.urlencode({**params, 'format': 'json', 'formatversion': 2})
        req = urllib.request.Request(self.url + '?' + q, headers={'User-Agent': self.ua, 'Accept-Encoding': 'gzip'})
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            if r.headers.get('Content-Encoding') == 'gzip':
                raw = gzip.decompress(raw)
        self.last = time.monotonic()
        d = json.loads(raw)
        if 'error' in d:
            raise ValueError(f'Liquipedia API error: {d["error"].get("info", d["error"])}')
        return d

    def pages(self, prefix: str) -> list[str]:
        titles, cont = [], {}
        while True:
            d = self.get({'action': 'query', 'list': 'allpages', 'apprefix': prefix, 'aplimit': 500,
                          'apfilterredir': 'nonredirects', **cont})
            titles += [p['title'] for p in d['query']['allpages']]
            if 'continue' not in d:
                return titles
            cont = {'apcontinue': d['continue']['apcontinue'], 'continue': d['continue'].get('continue', '')}

    def wikitext(self, titles: list[str]) -> dict[str, str]:
        out = {}
        for i in range(0, len(titles), 50):
            d = self.get({'action': 'query', 'prop': 'revisions', 'rvprop': 'content', 'rvslots': 'main',
                          'titles': '|'.join(titles[i:i + 50])})
            for p in d['query'].get('pages', []):
                rev = (p.get('revisions') or [{}])[0]
                txt = rev.get('slots', {}).get('main', {}).get('content') or rev.get('content')
                if txt:
                    out[p['title']] = txt
        return out


DEFAULT_SOURCES = {
    'wiki': 'callofduty',
    # Liquipedia numbers CDL seasons: 2020 = "Season 1", 2027 = "Season 8" (season end year - 2019).
    'prefixes': ['Call of Duty League/Season {cdl_season}', 'Call of Duty League/{season}'],
    'season_offset': 2019,
    'first_season': 2020,
}


def sources() -> dict:
    cfg = dict(DEFAULT_SOURCES)
    if SOURCES.exists():
        cfg.update({k: v for k, v in json.loads(SOURCES.read_text()).items() if k != 'note'})
    return cfg


def season_bases(cfg: dict, season: int) -> list[str]:
    """Page-title roots for one season, e.g. 'Call of Duty League/Season 3' for 2022."""
    n = season - int(cfg.get('season_offset', 2019))
    return [p.format(season=season, cdl_season=n).replace('_', ' ').rstrip('/') for p in cfg['prefixes']]


def under(title: str, base: str) -> bool:
    """True for the root page and its subpages only ('Season 1' must not match 'Season 10')."""
    return title == base or title.startswith(base + '/')


def atomic_json(path: pathlib.Path, data) -> None:
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def fetch(seasons: list[int], offline: bool = False, refresh: bool = False, log=print) -> dict[int, dict[str, str]]:
    """Return {season: {page title: wikitext}}. Past seasons reuse caches; the current season refreshes.

    A season with no Liquipedia pages is skipped with a warning; it is an error only if no season has data."""
    CACHE.mkdir(exist_ok=True)
    cfg, cur = sources(), current_season()
    client, out, missing = None, {}, []
    for s in seasons:
        if s < int(cfg.get('first_season', 2020)):
            log(f'Season {s}: before the first CDL season ({cfg.get("first_season", 2020)}); skipped')
            continue
        path = CACHE / f'cdl_liquipedia_{s}.json'
        cached = json.loads(path.read_text()) if path.exists() else None
        if offline or (cached and s < cur and not refresh):
            if cached is None:
                if offline:
                    log(f'Season {s}: no cache (offline); skipped')
                    continue
            else:
                out[s] = cached['pages']
                log(f'Season {s}: {len(cached["pages"])} cached pages from {cached["retrieved_at"]}')
                continue
        client = client or Client(cfg['wiki'], contact())
        bases, titles = season_bases(cfg, s), set()
        for base in bases:
            titles.update(t for t in client.pages(base) if under(t, base))
        pages = client.wikitext(sorted(titles)) if titles else {}
        if not pages:
            if cached:
                log(f'Season {s}: provider returned no pages; keeping cache')
                out[s] = cached['pages']
                continue
            if s >= cur:
                log(f'Season {s}: no pages yet (season may not have started)')
            else:
                log(f'WARNING Season {s}: no Liquipedia pages under {bases}; skipped (check model/cdl_sources.json)')
                missing.append(s)
            continue
        atomic_json(path, {'retrieved_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'season': s, 'pages': pages})
        out[s] = pages
        log(f'Season {s}: {len(pages)} pages downloaded')
    if not out and not offline:
        raise ValueError(f'No Liquipedia pages for any season {seasons}; check model/cdl_sources.json')
    return out


def matches_from_pages(by_season: dict[int, dict[str, str]], aliases: dict[str, str] | None = None,
                       report: dict | None = None, now: dt.datetime | None = None) -> list[dict]:
    """Parse every page. If report is a dict it is filled with {download season: stats} (see summary())."""
    aliases = aliases if aliases is not None else load_aliases()
    report = report if report is not None else {}
    seen, out = set(), []
    for s in sorted(by_season):
        st = report.setdefault(s, {'pages': len(by_season[s]), 'counts': {}, 'samples': {}, 'by_date_season': {}})
        for title, text in sorted(by_season[s].items()):
            for m in parse_page(title, text, aliases, st, now=now):
                # The same match can be transcluded on a parent page; keep the first by teams+time.
                sig = (m['date'], frozenset((m['team1'], m['team2'])))
                if sig in seen:
                    st['counts']['duplicates (kept once)'] = st['counts'].get('duplicates (kept once)', 0) + 1
                    continue
                seen.add(sig)
                if m['finished']:
                    st['by_date_season'][m['season']] = st['by_date_season'].get(m['season'], 0) + 1
                else:
                    st['upcoming'] = st.get('upcoming', 0) + 1
                out.append(m)
    return sorted(out, key=lambda m: (m['date'], m['match_id']))


def summary(report: dict, samples: bool = False) -> str:
    """Human-readable parse report: one block per downloaded season."""
    lines = ['CDL parse summary (per downloaded season):']
    for s in sorted(report):
        st = report[s]
        c = st['counts']
        kept = sum(st['by_date_season'].values())
        flag = '' if kept else '   <-- no completed matches'
        lines.append(f'  {s}: {st["pages"]} pages, {c.get("match blocks", 0)} match blocks, '
                     f'{kept} completed kept, {st.get("upcoming", 0)} upcoming{flag}')
        other = {k: v for k, v in sorted(c.items()) if k not in ('match blocks', 'parsed: completed', 'parsed: upcoming')}
        if other:
            lines.append('      ' + '; '.join(f'{k} {v}' for k, v in other.items()))
        stray = {y: n for y, n in st['by_date_season'].items() if y != s}
        if stray:
            lines.append(f'      completed matches dated in other seasons: {stray}')
        if samples:
            for k, v in sorted(st['samples'].items()):
                lines.append(f'      sample [{k}]: {v}')
    if UNKNOWN_ZONES:
        lines.append('  Unknown time zones (read as UTC, so these times may be off): '
                     + ', '.join(f'{c} ({n})' for c, n in sorted(UNKNOWN_ZONES.items())))
    if UNKNOWN_MODES:
        lines.append('  Unrecognised mode codes (shown in capitals): ' + ', '.join(f'{c} ({n})' for c, n in sorted(UNKNOWN_MODES.items())))
    if UNKNOWN_CODES:
        lines.append('  Unrecognised team codes (shown in capitals; add a row to model/cdl_aliases.csv to name them): '
                     + ', '.join(f'{c} ({n})' for c, n in sorted(UNKNOWN_CODES.items())))
    return '\n'.join(lines)
