"""v0.21.10: checks for the cloud hosting build (model/cloud.py, .github/workflows/site.yml)."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))
import cloud  # noqa: E402


@pytest.fixture(scope='module')
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp('site') / 'out'
    p = subprocess.run([sys.executable, str(ROOT / 'model' / 'cloud.py'), 'build', str(out)],
                       cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stdout + p.stderr
    return out


def test_quick_plan_is_only_picks_jobs():
    assert cloud.plan('quick', ['nfl-team', 'picks-daily', 'picks-nba', 'cdl-team', 'nba-injuries', 'nba-lineups']) == ['picks-daily', 'picks-nba', 'nba-injuries', 'nba-lineups']
    assert 'picks-daily' in cloud.plan('quick')
    assert cloud.plan('full') == cloud.jobs()
    assert len(cloud.jobs()) >= 10


def test_build_publishes_pages_but_no_private_files(site):
    names = {p.relative_to(site).as_posix() for p in site.rglob('*') if p.is_file()}
    for page in (ROOT.glob('*.html')):
        assert page.name in names, page.name
    assert 'index.html' in names and 'robots.txt' in names and 'manifest.webmanifest' in names
    banned = [n for n in names if n.endswith(('.py', '.command', '.md', '.key', '.log'))
              or n.startswith(('tests/', 'docs/', '.github/', '.venv/', 'model/cache/', 'model/cdl_logos/'))]
    assert banned == []
    for name in names:
        if name.startswith('model/') and name.endswith('.json'):
            json.loads((site / name).read_text())


def test_logos_are_not_published(site):
    logos = json.loads((site / 'model' / 'cdl_logos.json').read_text())
    assert logos['teams'] == {}
    assert not (site / 'model' / 'cdl_logos').exists()


def test_every_page_is_noindex_and_home_screen_ready(site):
    for page in site.glob('*.html'):
        html = page.read_text(encoding='utf-8')
        assert html.count('name="robots" content="noindex,nofollow"') == 1, page.name
        assert 'rel="apple-touch-icon" href="icon-180.png"' in html, page.name
    assert (site / 'robots.txt').read_text().strip().endswith('Disallow: /')
    for icon in json.loads((site / 'manifest.webmanifest').read_text())['icons']:
        assert (site / icon['src']).exists()


def test_site_links_are_relative_for_a_subpath(site):
    # GitHub Pages serves the site under /<repo>/, so a leading "/" would break.
    bad = []
    for f in list(site.glob('*.html')) + list(site.glob('*.js')) + list(site.glob('*.css')):
        text = f.read_text(encoding='utf-8')
        for m in re.finditer(r'''(?:href|src|action)\s*=\s*["']/(?!/)|fetch\(\s*["'`]/(?!/)|url\(\s*["']?/(?!/)''', text):
            bad.append(f'{f.name}: {text[m.start():m.start() + 40]}')
    assert bad == []


def test_build_refuses_the_site_folder():
    with pytest.raises(SystemExit):
        cloud.build(ROOT)
    with pytest.raises(SystemExit):
        cloud.build(ROOT / 'model')


def test_workflow_schedules_and_secrets():
    wf = (ROOT / '.github' / 'workflows' / 'site.yml').read_text()
    crons = re.findall(r"cron: '([^']+)'", wf)
    assert len(crons) == 3
    assert f"github.event.schedule }}}}\" = '{crons[0]}'" in wf  # first cron is the full refresh
    assert 'secrets.CFBD_API_KEY' in wf and 'secrets.CDL_CONTACT' in wf
    assert 'model/cloud.py build _site' in wf and 'actions/deploy-pages@' in wf
    # secrets are only passed as environment variables, never echoed or written to files
    assert not re.search(r'echo[^\n]*secrets\.', wf)
