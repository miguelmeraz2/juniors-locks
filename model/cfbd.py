"""CollegeFootballData requests that stay inside the free plan (v0.21.38).

The free key allows 1,000 requests a month and then answers HTTP 429 until the 1st. The 30-minute
refresh used to ask twice every time, which used the month up in about ten days and stopped every
college football refresh. Now:
  - each file is downloaded only when it can have changed (see the callers),
  - requests are counted in cache/cfbd_usage.json, and optional ones stop at SOFT_CAP,
  - after a 429 nothing is asked again for BLOCK_HOURS, so a used-up month costs no more requests.
"""
import datetime as dt
import json
import pathlib
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
API = 'https://api.collegefootballdata.com'
MONTHLY_LIMIT = 1000
SOFT_CAP = 800      # price updates stop here, so the scores and player stats always have requests left
BLOCK_HOURS = 6


class Unavailable(OSError):
    """CollegeFootballData can't be asked right now; callers fall back to their saved file."""


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def usage(cache, now=None):
    now = now or now_utc()
    try:
        u = json.loads((cache / 'cfbd_usage.json').read_text())
        u['calls'] = int(u['calls'])
    except (OSError, ValueError, KeyError, TypeError):
        u = {}
    if u.get('month') != f'{now:%Y-%m}':  # the allowance starts over on the 1st
        u = dict(month=f'{now:%Y-%m}', calls=0, blocked_until=None)
    return u


def _save(cache, u):
    cache.mkdir(exist_ok=True)
    tmp = cache / 'cfbd_usage.tmp'
    tmp.write_text(json.dumps(u))
    tmp.replace(cache / 'cfbd_usage.json')


def blocked(cache, optional=False, now=None):
    """Why a request should not be made now, or None."""
    now = now or now_utc()
    u = usage(cache, now)
    until = u.get('blocked_until')
    if until and dt.datetime.fromisoformat(until) > now:
        return 'CollegeFootballData refused more requests (HTTP 429): this month\'s free requests are used up'
    if optional and u['calls'] >= SOFT_CAP:
        return f'{u["calls"]} of {MONTHLY_LIMIT} free CollegeFootballData requests used this month; the rest are kept for scores and stats'
    return None


def get(path, params, key, cache=None, optional=False, timeout=90):
    cache = cache or ROOT / 'cache'
    why = blocked(cache, optional)
    if why:
        raise Unavailable(why)
    req = urllib.request.Request(f'{API}{path}?{urllib.parse.urlencode(params)}', headers={
        'Authorization': 'Bearer ' + key, 'Accept': 'application/json', 'User-Agent': 'EdgeAnalytics/0.21'})
    for attempt in range(2):
        u = usage(cache)
        u['calls'] += 1
        _save(cache, u)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                u['blocked_until'] = (now_utc() + dt.timedelta(hours=BLOCK_HOURS)).isoformat(timespec='seconds')
                _save(cache, u)
                raise Unavailable(blocked(cache)) from None
            if e.code < 500 or attempt:
                raise
        except OSError:
            if attempt:
                raise
        time.sleep(2)


def fetched_at(path):
    return dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc)
