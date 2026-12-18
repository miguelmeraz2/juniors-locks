"""v0.21.14: the pacer that keeps cloud refreshes on time (model/pacer.py, .github/workflows/pacer.yml)."""
import datetime as dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))
import pacer  # noqa: E402

UTC = dt.timezone.utc


def at(pt_text):
    """A UTC datetime from a Pacific wall-clock time like '2026-12-19 09:00'."""
    return dt.datetime.fromisoformat(pt_text).replace(tzinfo=pacer.PT).astimezone(UTC)


def run(pt_text, title='Refresh quick', status='completed', conclusion='success', event='workflow_dispatch'):
    return {'created_at': at(pt_text).strftime('%Y-%m-%dT%H:%M:%SZ'), 'display_title': title,
            'status': status, 'conclusion': conclusion, 'event': event}


FULL_DONE = run('2026-12-19 05:06', 'Refresh full')


def test_quick_when_last_refresh_is_old():
    assert pacer.decide(at('2026-12-19 09:00'), [FULL_DONE, run('2026-12-19 08:20')]) == 'quick'


def test_nothing_when_recent_refresh():
    assert pacer.decide(at('2026-12-19 09:00'), [FULL_DONE, run('2026-12-19 08:45')]) is None


def test_nothing_while_a_refresh_is_queued_or_running():
    for status in ('queued', 'in_progress', 'pending'):
        assert pacer.decide(at('2026-12-19 09:00'), [FULL_DONE, run('2026-12-19 07:00', status=status, conclusion=None)]) is None


def test_full_refresh_once_a_day_from_505():
    yesterday = run('2026-12-18 05:06', 'Refresh full')
    assert pacer.decide(at('2026-12-19 05:00'), [yesterday, run('2026-12-18 23:50')]) is None  # overnight: quiet
    assert pacer.decide(at('2026-12-19 05:06'), [yesterday, run('2026-12-18 23:50')]) == 'full'
    assert pacer.decide(at('2026-12-19 12:00'), [FULL_DONE, run('2026-12-19 11:59')]) is None


def test_failed_full_refresh_retries_once_then_stops():
    fail = run('2026-12-19 05:06', 'Refresh full', conclusion='failure')
    assert pacer.decide(at('2026-12-19 05:20'), [fail]) == 'full'
    fail2 = run('2026-12-19 05:21', 'Refresh full', conclusion='failure')
    assert pacer.decide(at('2026-12-19 06:30'), [fail, fail2]) == 'quick'


def test_publish_and_cancelled_runs_do_not_count_as_refreshes():
    runs = [FULL_DONE, run('2026-12-19 08:00'), run('2026-12-19 08:50', 'Refresh publish', event='push'),
            run('2026-12-19 08:55', conclusion='cancelled')]
    assert pacer.decide(at('2026-12-19 09:00'), runs) == 'quick'


def test_old_scheduled_runs_without_run_name():
    old_full = {'created_at': '2026-12-19T13:25:00Z', 'display_title': 'Refresh and publish site', 'event': 'schedule',
                'status': 'completed', 'conclusion': 'success'}
    assert pacer.run_mode(old_full) == 'full'
    assert pacer.run_mode(dict(old_full, created_at='2026-12-19T15:17:00Z')) == 'quick'


def test_pacer_hands_over_only_when_none_waiting():
    assert pacer.pacer_waiting([{'id': 1, 'status': 'in_progress'}], own_id=1) is False
    assert pacer.pacer_waiting([{'id': 1, 'status': 'in_progress'}, {'id': 2, 'status': 'pending'}], own_id=1) is True


def test_workflows_wire_up_the_pacer():
    wf = (ROOT / '.github' / 'workflows' / 'pacer.yml').read_text()
    assert 'actions: write' in wf and 'model/pacer.py run' in wf
    minutes = int(re.search(r'--minutes (\d+)', wf).group(1))
    assert minutes * 60 < int(re.search(r'timeout-minutes: (\d+)', wf).group(1)) * 60 - 5 * 60
    site = (ROOT / '.github' / 'workflows' / 'site.yml').read_text()
    assert "run-name:" in site and "'Refresh full'" in site and "format('Refresh {0}', inputs.mode)" in site
