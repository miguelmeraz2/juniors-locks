"""v0.21.13 fair-price view: kalshi.model_leans and the leans field in every picks file."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'model'))
import kalshi  # noqa: E402


def leg(game, ask, raw, side='yes', kind='total', flags=(), why=None):
    d = dict(game_key=game, game=game, ask=ask, cost=ask + 0.02, side=side, kind=kind, flags=list(flags))
    if why is None:
        d['model_raw'] = raw
    else:
        d['why'] = why
    return d


def test_leans_band_one_per_game_and_ranked():
    legs = [leg('A', 0.45, 0.60), leg('A', 0.50, 0.70), leg('B', 0.40, 0.40), leg('C', 0.80, 0.99),
            leg('D', 0.50, 0.90, flags=['started']), leg('E', 0.50, 0.90, kind='prop')]
    out = kalshi.model_leans(legs, (0.35, 0.60))
    assert [x['game'] for x in out] == ['A', 'B']          # C out of band, D flagged, E is a prop
    assert out[0]['ask'] == 0.50 and abs(out[0]['lean'] - 0.18) < 1e-9
    assert out[1]['lean'] < 0                              # negative leans are shown, never called edges


def test_leans_use_yes_side_why_flipped_for_no():
    no = leg('A', 0.40, None, side='no', why={'model_raw': 0.30})
    out = kalshi.model_leans([no], (0.35, 0.60))
    assert abs(out[0]['model_alone'] - 0.70) < 1e-9


def test_every_picks_file_writes_leans():
    for f in ('daily_picks.py', 'nba_picks.py'):
        assert 'leans=kalshi.model_leans(' in (ROOT / 'model' / f).read_text(encoding='utf-8'), f
    # v0.21.30: college football shows the same picks the Pick tracker records.
    assert 'leans=top,' in (ROOT / 'model' / 'cfb_picks.py').read_text(encoding='utf-8')


def test_pages_load_fair_price_before_kalshi_sport():
    for f in ('slate.html', 'nba_kalshi.html'):
        s = (ROOT / f).read_text(encoding='utf-8')
        assert s.index('fair_price.js') < s.index('kalshi_sport.js'), f
