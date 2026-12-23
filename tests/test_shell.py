"""v0.21.5/6: static checks for the home shell, embed mode and colour theme."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = sorted(p for p in ROOT.glob('*.html'))


def test_every_page_loads_theme_and_embed():
    for p in PAGES:
        s = p.read_text(encoding='utf-8')
        assert 'src="theme.js?v=' in s, p.name
        assert 'href="theme.css?v=' in s, p.name
        if p.name != 'index.html':
            assert 'src="embed.js?v=' in s, p.name
    assert 'src="shell.js?v=' in (ROOT / 'index.html').read_text(encoding='utf-8')


def test_shell_routes_point_to_existing_pages():
    js = (ROOT / 'shell.js').read_text(encoding='utf-8')
    targets = re.findall(r'"([a-z_]+\.html)[?#"]', js)
    assert len(targets) >= 15
    for t in set(targets):
        assert (ROOT / t).exists(), t


def test_shell_has_no_invented_sports():
    js = (ROOT / 'shell.js').read_text(encoding='utf-8')
    ids = re.findall(r'\{ id: "([a-z]+)", label:', js)
    assert ids == ['nfl', 'nba', 'cfb', 'cdl', 'laliga', 'epl']


def test_stylesheets_use_theme_variables():
    for p in ROOT.glob('*.css'):
        if p.name == 'theme.css':
            continue
        assert not re.search(r'#[0-9a-fA-F]{6}\b', p.read_text(encoding='utf-8')), p.name
    for p in PAGES:
        for block in re.findall(r'<style>(.*?)</style>', p.read_text(encoding='utf-8'), re.S):
            assert not re.search(r'#[0-9a-fA-F]{6}\b', block), p.name


def test_theme_has_both_modes_and_dodger_blue():
    css = (ROOT / 'theme.css').read_text(encoding='utf-8').lower()
    assert ':root[data-theme=dark]' in css and ':root[data-theme=light]' in css
    assert '#005a9c' in css and '#ef3e42' in css


def test_no_hard_coded_colours_in_scripts_or_markup():
    # v0.21.6: every colour comes from theme.css, so light/dark mode reaches every page.
    pat = re.compile(r'(?<![&\w])#[0-9a-fA-F]{6}\b|(?<![&\w])#[0-9a-fA-F]{3}\b(?![-\w])|color:\s*(?:white|black)\b')
    for p in list(ROOT.glob('*.js')) + PAGES:
        hits = pat.findall(p.read_text(encoding='utf-8'))
        assert not hits, (p.name, hits[:5])


def test_local_assets_are_versioned():
    # v0.21.6: ?v= on every local script and stylesheet so an upgrade never shows cached files.
    js = (ROOT / 'shell.js').read_text(encoding='utf-8')
    version = re.search(r'const VERSION = "([0-9.]+)"', js).group(1)
    for p in PAGES:
        s = p.read_text(encoding='utf-8')
        for ref in re.findall(r'(?:src|href)="([a-z_]+\.(?:js|css)[^"]*)"', s):
            assert ref.endswith('?v=' + version), (p.name, ref)
        assert 'LOCAL EDITION · 0.21.4' not in s and 'LOCAL EDITION · 0.21.5' not in s


def test_server_disables_stale_cache():
    s = (ROOT / 'model' / 'serve_site.py').read_text(encoding='utf-8')
    assert "'Cache-Control', 'no-cache'" in s and "'127.0.0.1'" in s
    assert 'model/serve_site.py' in (ROOT / 'serve.command').read_text(encoding='utf-8')


def test_model_pages_live_in_the_top_bar_not_sport_tabs():
    # v0.21.18: Performance, Models and Player history moved out of the NFL, NBA and college
    # football tabs into one "Model performance" tool next to Data status and Pick tracker
    # (v0.21.24: those are now sub-tabs of Data and Model performance).
    js = (ROOT / 'shell.js').read_text(encoding='utf-8')
    sports = js[js.index('const SPORTS'):js.index('const UTIL')]
    for page in ('performance.html', 'research.html', 'explorer.html'):
        assert page not in sports, page
    util = js[js.index('const UTIL'):js.index('const LEGACY')]
    assert '"Model performance"' in util
    for page in ('performance.html', 'explorer.html'):
        assert page in util, page


def test_every_sport_has_a_parlay_builder():
    js = (ROOT / 'shell.js').read_text(encoding='utf-8')
    for target in ('kalshi_picks.html', 'nba_kalshi.html', 'cfb_picks.html', 'cdl.html#parlay', 'laliga.html#parlay', 'epl.html#parlay'):
        assert '"' + target + '"' in js, target
    for page in ('kalshi_picks.html', 'nba_kalshi.html', 'cfb_picks.html', 'cdl.html', 'laliga.html', 'epl.html'):
        s = (ROOT / page).read_text(encoding='utf-8')
        assert 'src="parlay_builder.js?v=' in s and 'href="parlay_builder.css?v=' in s, page


def test_top_bar_is_just_data_and_model_performance():
    # v0.21.24: Data status + Reference data became one "Data" tool, and the Pick tracker
    # became a sub-tab of Model performance, so the top right holds two links and Dark mode.
    js = (ROOT / 'shell.js').read_text(encoding='utf-8')
    util = js[js.index('const UTIL = ['):js.index('const MOVED')]
    top = re.findall(r'^    \["([a-z]+)", "([^"]+)"', util, re.M)
    assert top == [('data', 'Data'), ('models', 'Model performance')]
    subs = re.findall(r'^      \["([a-z]+)", "([^"]+)", "([a-z_]+\.html)"', util, re.M)
    assert subs == [
        ('performance', 'Performance', 'performance.html'),
        ('tracker', 'Pick tracker', 'tracker.html'),
        ('players', 'Player history', 'explorer.html'),
    ]


def test_old_tracker_and_reference_links_still_open():
    # Bookmarks such as #/tracker and in-page links to tracker.html land on the new sub-tabs.
    js = (ROOT / 'shell.js').read_text(encoding='utf-8')
    assert 'tracker: { util: "models", section: "tracker" }' in js
    assert 'references: { util: "data", section: null }' in js
    to_route = js[js.index('function toRoute'):js.index('window.JLShell')]
    assert 'return { util: "models", section: "tracker", query: "" }' in to_route
    assert 'return { util: "data", section: null, query: "" }' in to_route
    assert 'util: "tracker"' not in js and 'util: "references"' not in js


def test_hidden_pages_are_not_linked():
    # v0.21.30: Reference data and Models are hidden. The pages stay so old bookmarks still open.
    for p in PAGES:
        assert not re.search(r'href="(?:research|references)\.html', p.read_text(encoding='utf-8')), p.name


def test_pages_have_no_terminal_instructions():
    # v0.21.30: the site refreshes itself, so nothing on a page tells a visitor to run a command.
    for p in PAGES + list(ROOT.glob('*.js')):
        for line in p.read_text(encoding='utf-8').splitlines():
            assert not re.search(r'bash [a-z_" +]+[A-Z]*[" +]*\.command', line) or line.lstrip().startswith(('//', '`', '/*')), (p.name, line[:120])


def test_today_page_shares_the_card_code():
    # v0.21.30: Today is the first tab, and its picks come from the same functions as each sport's cards.
    js = (ROOT / 'shell.js').read_text(encoding='utf-8')
    assert '["today", "Today", "today.html"]' in js and 'case "today.html":' in js
    html = (ROOT / 'today.html').read_text(encoding='utf-8')
    for f in ('slate.js', 'prediction.js', 'results.js', 'soccer_lines.js', 'confidence.js', 'cdl_pick.js', 'today.js'):
        assert f'src="{f}?v=' in html, f
    assert 'id="games"' not in html  # slate.js starts its own page only where this exists
    today = (ROOT / 'today.js').read_text(encoding='utf-8')
    for call in ('P.forSlate(', 'P.lines(', 'RES.grade(', 'L.numbers(', 'JLCdlPick.ourPick(',
                 'C.ready(', 'C.mainPick(', 'C.mainSoccer(', 'C.mainCdl(', 'C.drawCall('):  # v0.21.32: the main pick and its meter
        assert call in today, call
    assert 'cdl_pick.js?v=' in (ROOT / 'cdl.html').read_text(encoding='utf-8')
