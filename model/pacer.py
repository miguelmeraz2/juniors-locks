"""v0.21.14: keeps the cloud refresh on time (used by .github/workflows/pacer.yml).

GitHub runs scheduled workflows "best effort". In practice site.yml's 30-minute schedule
fired only 4-6 times a day (gaps of 3-6 hours), and some days the 5 AM full refresh never ran.
This pacer runs as a long GitHub job (free on a public repository) and, about once a minute,
asks GitHub what "Refresh and publish site" has done lately:

  - 6 AM to midnight Pacific: start a quick refresh when none has started in the last 28 minutes.
  - From 5:05 AM Pacific: start a full refresh if none has succeeded since then today
    (at most 2 tries a day, so a broken full refresh can't loop).
  - Never start one while another refresh is queued or running.

Before the job's 6-hour limit it starts the next pacer, unless one is already waiting.
site.yml's own schedule stays as a backup, so if the pacer ever stops nothing is worse than before.

  python model/pacer.py run [--minutes N]   (needs GH_TOKEN and GITHUB_REPOSITORY)
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

PT = ZoneInfo('America/Los_Angeles')
SITE_WORKFLOW = 'site.yml'
PACER_WORKFLOW = 'pacer.yml'
QUICK_EVERY = dt.timedelta(minutes=28)
ACTIVE_START_HOUR = 6   # quick refreshes from 6 AM Pacific...
ACTIVE_END_HOUR = 24    # ...to midnight
FULL_HOUR, FULL_MINUTE = 5, 5   # the daily full refresh, as in site.yml ('5 13 * * *' UTC = 5:05 AM PST)
ACTIVE_STATES = {'queued', 'in_progress', 'waiting', 'pending', 'requested'}


def parse_time(s):
    return dt.datetime.fromisoformat(s.replace('Z', '+00:00'))


def run_mode(run):
    """'full', 'quick' or 'publish' from site.yml's run-name ('Refresh full', ...). Older runs: guessed."""
    title = (run.get('display_title') or run.get('name') or '').lower()
    for mode in ('full', 'quick', 'publish'):
        if f'refresh {mode}' in title:
            return mode
    if run.get('event') == 'push':
        return 'publish'
    if run.get('event') == 'schedule':
        # Before run-name existed: the 13:05 UTC schedule was the full refresh.
        t = parse_time(run['created_at'])
        return 'full' if t.hour == 13 and t.minute < 30 else 'quick'
    return 'quick'


def decide(now, runs):
    """What to start now: 'full', 'quick' or None. runs: site.yml runs from GitHub's API, any order."""
    now_pt = now.astimezone(PT)
    if any(r.get('status') in ACTIVE_STATES for r in runs):
        return None
    refreshes = [r for r in runs if r.get('conclusion') not in ('cancelled', 'skipped') and run_mode(r) != 'publish']
    full_due = now_pt.replace(hour=FULL_HOUR, minute=FULL_MINUTE, second=0, microsecond=0)
    if now_pt >= full_due:
        today = [r for r in refreshes if run_mode(r) == 'full' and parse_time(r['created_at']) >= full_due]
        if not any(r.get('conclusion') == 'success' for r in today) and len(today) < 2:
            return 'full'
    if not (ACTIVE_START_HOUR <= now_pt.hour < ACTIVE_END_HOUR):
        return None
    last = max((parse_time(r['created_at']) for r in refreshes), default=None)
    if last is None or now - last >= QUICK_EVERY:
        return 'quick'
    return None


def pacer_waiting(pacer_runs, own_id):
    return any(r.get('id') != own_id and r.get('status') in ACTIVE_STATES for r in pacer_runs)


class GitHub:
    def __init__(self, repo, token):
        self.base = f'https://api.github.com/repos/{repo}'
        self.token = token

    def call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={'Authorization': f'Bearer {self.token}',
                                              'Accept': 'application/vnd.github+json',
                                              'X-GitHub-Api-Version': '2022-11-28'})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
        return json.loads(data) if data else None

    def runs(self, workflow, since):
        q = f'/actions/workflows/{workflow}/runs?per_page=50&created=%3E%3D{since:%Y-%m-%dT%H:%M:%SZ}'
        return self.call('GET', q)['workflow_runs']

    def dispatch(self, workflow, inputs=None):
        self.call('POST', f'/actions/workflows/{workflow}/dispatches', {'ref': 'main', 'inputs': inputs or {}})


def run(minutes):
    gh = GitHub(os.environ['GITHUB_REPOSITORY'], os.environ['GH_TOKEN'])
    own_id = int(os.environ.get('GITHUB_RUN_ID') or 0)
    stop = time.monotonic() + minutes * 60
    while time.monotonic() < stop:
        now = dt.datetime.now(dt.timezone.utc)
        try:
            action = decide(now, gh.runs(SITE_WORKFLOW, now - dt.timedelta(hours=30)))
            if action:
                gh.dispatch(SITE_WORKFLOW, {'mode': action})
                print(f'{now.astimezone(PT):%a %H:%M} PT: started a {action} refresh', flush=True)
                time.sleep(120)  # let GitHub list the new run before checking again
                continue
        except Exception as e:  # GitHub hiccup: try again next minute
            print(f'{now:%H:%M}Z: GitHub API error: {e}', flush=True)
        time.sleep(60)
    now = dt.datetime.now(dt.timezone.utc)
    if pacer_waiting(gh.runs(PACER_WORKFLOW, now - dt.timedelta(hours=8)), own_id):
        print('Another pacer is waiting; not starting a new one.')
    else:
        gh.dispatch(PACER_WORKFLOW)
        print('Started the next pacer.')
    return 0


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args or args[0] != 'run':
        raise SystemExit(__doc__)
    mins = int(args[args.index('--minutes') + 1]) if '--minutes' in args else 330
    sys.exit(run(mins))
