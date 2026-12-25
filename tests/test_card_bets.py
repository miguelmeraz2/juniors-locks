"""v0.21.51: the "Kalshi picks" list on an upcoming game card (JLCard.bets in game_card.js)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
URL = 'https://kalshi.com/markets/x'
ROW = dict(call='pass', home_name='Chicago Bears', away_name='Green Bay Packers', win=dict(side='home', team='Chicago Bears', chance=.625),
           pick=dict(label='Chicago Bears −2.5', own=.4929, url=URL),
           markets=[dict(market='spread', label='Chicago Bears −2.5', ask=.58, call='pass'), dict(market='moneyline', label='Chicago Bears to win', ask=.63, call='pass'),
                    dict(market='total', label='Under 47.5', ask=None, call='pass')])
SAVED = dict(predictions=[dict(market='winner', side='home'), dict(market='spread', side='home', line=-2.5, spread_home=-2.5, model_home_margin=3),
                          dict(market='total', side='under', line=47.5, model_total=47.11)])
PRICES = dict(markets=dict(total=dict(url=URL, rows=[dict(line=46.5, over=dict(ask=.6), under=dict(ask=.4)), dict(line=47.5, over=dict(ask=.53), under=dict(ask=.48))])))

DRAW = r"""
class Node {
  constructor(t) { this.tag = t; this.kids = []; this.own = ""; this.className = ""; }
  set textContent(t) { this.own = String(t); this.kids = []; }
  get textContent() { return [this.own, ...this.kids.map((k) => k.textContent)].filter(Boolean).join(" "); }
  append(...k) { this.kids.push(...k); }
  replaceChildren(...k) { this.kids = k; }
}
global.window = {};
global.document = { createElement: (t) => new Node(t) };
require(process.argv[1] + "/recommend.js");
require(process.argv[1] + "/game_card.js");
const rows = (n) => (n.tag === "li" ? [n.textContent] : n.kids.flatMap(rows));
const out = JSON.parse(process.argv[2]).map(([row, saved, prices, props]) => {
  const box = new Node("div");
  window.JLCard.bets(box, row, saved, prices, props);
  return { text: box.textContent, rows: rows(box) };
});
console.log(JSON.stringify(out));
"""


def draw(*cases):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not installed')
    r = subprocess.run([node, '-e', DRAW, str(ROOT), json.dumps(cases)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_all_three_bets_on_a_pass():
    got = draw([ROW, SAVED, PRICES, []])[0]
    assert got['rows'] == ['Moneyline Chicago Bears to win 63% to win −170',
                           'Spread Chicago Bears −2.5 49% to cover −138 ↗',
                           'Total Under 47.5 We project 47.1 points +108 ↗']
    assert 'none of these is a pick to bet' in got['text'] and 'Best Pick' not in got['text']


def test_a_projection_on_the_line_says_so():
    saved = dict(predictions=[*SAVED['predictions'][:2], dict(SAVED['predictions'][2], model_total=47.48)])
    assert 'Our number is right at this line' in draw([ROW, saved, PRICES, []])[0]['rows'][2]


def test_only_the_pick_is_tagged():
    row = dict(ROW, call='best', markets=[dict(ROW['markets'][0], call='best'), *ROW['markets'][1:]])
    prop = dict(call='lean', pick=dict(label='D.J. Moore: 60+ receiving yards', own=.55, ask=.5, url=URL))
    ml, spread, total, moore = draw([row, SAVED, PRICES, [prop]])[0]['rows']
    assert spread.startswith('Spread Best Pick ') and moore.startswith('Player prop Lean D.J. Moore')
    assert not any(t in ml + total for t in ('Best Pick', 'Lean'))


def test_missing_prices_and_bad_data():
    other_line = dict(markets=dict(total=dict(url=URL, rows=[PRICES['markets']['total']['rows'][0]])))
    no_seller = dict(markets=dict(total=dict(url=URL, rows=[dict(line=47.5, over=dict(ask=.53))])))
    a, b, bad, none = draw([ROW, SAVED, other_line, []], [ROW, SAVED, no_seller, []], [dict(ROW, data_problem=True), SAVED, PRICES, []], [dict(call=None, markets=[]), None, None, []])
    assert a['rows'][2].endswith('Not listed') and b['rows'][2].endswith('No seller')
    assert bad['text'] == '' and none['text'] == ''
