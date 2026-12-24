"""v0.21.10 cloud hosting helper for Junior's Locks (used by .github/workflows/site.yml).

Two commands, both run from the site folder (edge-analytics):

  python model/cloud.py refresh quick|full
      quick: every refresh_all job whose name contains "picks", "injur" or "lineup"
             (Kalshi prices, injury reports, today's picks and parlays). Runs about every 30 minutes on game days.
      full:  every refresh_all job (team models, players, projections, CDL, picks).
      Jobs that fail (a source is down, a key is missing) keep their last good data,
      exactly like refresh_all.command on the Mac. Always exits 0 so the site still
      publishes; the run summary lists what failed.

  python model/cloud.py build OUT
      Copies only what the browser needs into OUT for static hosting:
      no Python, no .command scripts, no tests, caches or private logs, and no CDL
      team logos (cdl_logos.py says they are for the local site only). Adds a
      "do not index" tag to every page, robots.txt and home-screen icons.

Nothing here changes the models or the picks; it only decides what runs and what is published.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

MODEL = pathlib.Path(__file__).resolve().parent
ROOT = MODEL.parent

# Site files that are never published.
SKIP_DIRS = {'.git', '.github', '.venv', 'tests', 'cache', 'docs', '__pycache__', 'cdl_logos', '_site', '_data'}
SKIP_SUFFIXES = {'.py', '.pyc', '.command', '.md', '.csv', '.txt', '.log', '.tmp', '.part', '.lock', '.key'}
SKIP_NAMES = {'.DS_Store', 'requirements.txt'}
# Jobs refreshed every 30 minutes: prices, picks and parlays, and injury or lineup news.
QUICK_KEYS = ('picks', 'injur', 'lineup', 'laliga', 'epl', 'kalshi-prices')  # v0.21.16/17: soccer prices move on match days
# Data files the cloud run keeps between runs (published model outputs).
DATA_GLOBS = ('model/*_results.json', 'model/refresh_status.json', 'model/prospective_v07.json')

HEAD_EXTRA = (
    '<meta name="robots" content="noindex,nofollow">'
    '<meta name="apple-mobile-web-app-capable" content="yes">'
    '<meta name="mobile-web-app-capable" content="yes">'
    '<meta name="apple-mobile-web-app-title" content="Junior’s Locks">'
    '<meta name="theme-color" content="#10231d">'
    '<link rel="apple-touch-icon" href="icon-180.png">'
    '<link rel="manifest" href="manifest.webmanifest">'
)
MANIFEST = {
    'name': 'Junior’s Locks',
    'short_name': 'Locks',
    'start_url': './',
    'scope': './',
    'display': 'standalone',
    'background_color': '#080f1c',
    'theme_color': '#080f1c',
    'icons': [
        {'src': 'icon-180.png', 'sizes': '180x180', 'type': 'image/png'},
        {'src': 'icon-512.png', 'sizes': '512x512', 'type': 'image/png'},
    ],
}
EMPTY_LOGOS = {
    'schema_version': 1, 'generated_at': None, 'source': None,
    'note': 'Team logos are not published on the hosted site; each team shows its three-letter badge.',
    'teams': {}, 'missing': [],
}


def jobs():
    """Job names from refresh_all.JOBS, read as text so new jobs are picked up automatically."""
    src = (MODEL / 'refresh_all.py').read_text(encoding='utf-8')
    block = re.search(r'^JOBS\s*=\s*\{(.*?)\}\s*$', src, re.M | re.S)
    if not block:
        raise SystemExit('Could not read JOBS from refresh_all.py')
    return re.findall(r"'([a-z0-9-]+)'\s*:\s*\(", block.group(1))


def plan(mode, names=None):
    names = jobs() if names is None else names
    if mode == 'quick':
        return [j for j in names if any(k in j for k in QUICK_KEYS)]
    if mode == 'full':
        return list(names)
    raise SystemExit('mode must be quick or full')


def older_nfl_file():
    """True right after an NFL model change: the saved file can't feed the picks until nfl-team has run once."""
    try:
        return 'walk_forward' not in json.loads((MODEL / 'nfl_results.json').read_text())
    except (OSError, ValueError):
        return True


def refresh(mode):
    selected = plan(mode)
    if mode == 'quick' and older_nfl_file():
        selected.insert(0, 'nfl-team')
    results = {}
    if mode == 'full':
        # One refresh_all run keeps its job order (player history before forecasts, picks last).
        code = subprocess.run([sys.executable, str(MODEL / 'refresh_all.py')], cwd=ROOT).returncode
        results['all jobs'] = code
    else:
        for job in selected:
            results[job] = subprocess.run([sys.executable, str(MODEL / 'refresh_all.py'), '--only', job], cwd=ROOT).returncode
    status = {}
    p = MODEL / 'refresh_status.json'
    if p.exists():
        try:
            status = json.loads(p.read_text()).get('jobs', {})
        except ValueError:
            status = {}
    lines = [f'## Refresh ({mode})', '', '| Job | State | Last success | Error |', '|---|---|---|---|']
    for job in selected:
        e = status.get(job, {})
        lines.append(f"| {job} | {e.get('state', 'not run')} | {e.get('last_success') or '-'} | {(e.get('error') or '-')[:120]} |")
    text = '\n'.join(lines) + '\n' + failure_logs(selected, status)
    print(text)
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            f.write(text)
    return 0


def failure_logs(selected, status):
    """Last lines of each failed job's private log, with secret values blanked, for the run page."""
    runs = pathlib.Path.home() / 'Library' / 'Application Support' / 'Edge Analytics' / 'v18' / 'runs'
    secrets = [v for v in (os.environ.get('CFBD_API_KEY'), os.environ.get('CDL_CONTACT')) if v and v.strip()]
    out = []
    for job in selected:
        if status.get(job, {}).get('state') != 'failed':
            continue
        logs = sorted(runs.glob(f'*/{job}.log'), key=lambda f: f.stat().st_mtime) if runs.exists() else []
        if not logs:
            continue
        tail = logs[-1].read_text(errors='replace').splitlines()[-15:]
        body = '\n'.join(tail)
        for v in secrets:
            body = body.replace(v.strip(), '***')
        out.append(f'\n### {job} log (last lines)\n```\n{body}\n```\n')
    return ''.join(out)


def publishable(rel):
    parts = rel.parts
    if any(p in SKIP_DIRS for p in parts[:-1]):
        return False
    name = parts[-1]
    if name in SKIP_NAMES or name.startswith('.'):
        return False
    if rel.suffix in SKIP_SUFFIXES:
        return False
    return True


def tag_page(html):
    if 'name="robots"' in html:
        return html
    # After <head>, or after <meta charset> on pages that leave <head> implicit.
    for pattern in (r'(<head[^>]*>)', r'(<meta\s+charset[^>]*>)', r'(<html[^>]*>)'):
        new, n = re.subn(pattern, lambda m: m.group(1) + HEAD_EXTRA, html, count=1, flags=re.I)
        if n:
            return new
    raise ValueError('page has no <head>, <meta charset> or <html>')


def build(out):
    out = pathlib.Path(out).resolve()
    if out == ROOT or out in ROOT.parents or (ROOT in out.parents and out != ROOT / '_site'):
        raise SystemExit('Build into _site or a folder outside the site folder')
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    count = 0
    for src in sorted(ROOT.rglob('*')):
        if src.is_dir():
            continue
        rel = src.relative_to(ROOT)
        if not publishable(rel):
            continue
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix == '.html':
            dest.write_text(tag_page(src.read_text(encoding='utf-8')), encoding='utf-8')
        else:
            shutil.copy2(src, dest)
        count += 1
    # Logos are for the local site only: publish an empty list so pages show team badges.
    (out / 'model').mkdir(exist_ok=True)
    (out / 'model' / 'cdl_logos.json').write_text(json.dumps(EMPTY_LOGOS, indent=1))
    (out / 'robots.txt').write_text('User-agent: *\nDisallow: /\n')
    (out / '.nojekyll').write_text('')
    (out / 'manifest.webmanifest').write_text(json.dumps(MANIFEST, indent=1))
    for icon in ('icon-180.png', 'icon-512.png'):
        if not (out / icon).exists():
            raise SystemExit(f'{icon} missing from the site folder')
    # GitHub Pages rejects files that are not world-readable (refresh_all writes 600 files).
    for f in out.rglob('*'):
        f.chmod(0o755 if f.is_dir() else 0o644)
    out.chmod(0o755)
    print(f'Built {out} with {count} files')
    return 0


def save_data(dest):
    """Copy the published model outputs to dest (kept between cloud runs on the site-data branch)."""
    dest = pathlib.Path(dest)
    (dest / 'model').mkdir(parents=True, exist_ok=True)
    n = 0
    for pattern in DATA_GLOBS:
        for f in ROOT.glob(pattern):
            shutil.copy2(f, dest / 'model' / f.name)
            n += 1
    print(f'Saved {n} data files to {dest}')
    return 0


def main(argv):
    if len(argv) == 3 and argv[1] == 'refresh':
        return refresh(argv[2])
    if len(argv) == 3 and argv[1] == 'build':
        return build(argv[2])
    if len(argv) == 3 and argv[1] == 'save-data':
        return save_data(argv[2])
    if len(argv) == 3 and argv[1] == 'plan':
        print(' '.join(plan(argv[2])))
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
