// Run by tests/test_shown_vs_graded.py: reads cases on stdin, draws each game card and finished-game panel with the
// site's own code, and prints the text a visitor would see. No picking or grading is done here.
class Node {
  constructor(tag) { this.tag = tag; this.kids = []; this.style = {}; this.dataset = {}; this.className = ""; this.own = ""; }
  set textContent(t) { this.own = String(t); this.kids = []; }
  get textContent() { return this.own + this.kids.map((k) => k.textContent).join(" "); }
  appendChild(k) { this.append(k); return k; }
  append(...ks) { for (const k of ks) { k.remove(); this.kids.push(k); k.up = this; } }
  remove() { if (this.up) this.up.kids = this.up.kids.filter((x) => x !== this); this.up = null; }
  get children() { return this.kids; }
  replaceChildren(...k) { this.own = ""; this.kids = k; }
  setAttribute() {}
  all(cls, out = []) { for (const k of this.kids) { if (k.className.split(" ").includes(cls)) out.push(k); k.all(cls, out); } return out; }
}
global.window = {};
global.document = { createElement: (t) => new Node(t) };
const R = require("../results.js");
window.JLResults = R;
require("../prediction.js");
require("../recommend.js");
require("../game_card.js");
const P = window.JLPrediction, JR = window.JLRecommend;
const byKey = (d) => new Map(((d && d.games) || []).map((x) => [x.away + "@" + x.home, x]));
const out = [];
for (const step of JSON.parse(require("node:fs").readFileSync(0, "utf8"))) {
  if (step.results) JR.use(step.results);
  const f = step.files, nfl = byKey(f.nfl), nba = byKey(f.nba), cfb = byKey(f.cfb);
  const at = (m, g) => m.get(g.away.team.abbreviation + "@" + g.home.team.abbreviation) || m.get(g.home.team.abbreviation + "@" + g.away.team.abbreviation);
  window.JLMarket = { data: () => f.nfl };
  window.JLKalshi = { get: () => ({ game: (g) => at(nba, g) || null, data: () => f.nba }) };
  window.JLCfb = { game: (g) => (at(cfb, g) ? { game: at(cfb, g) } : null), data: () => f.cfb };
  // forSlate finds an NFL game by scanning the list: hand it only this card's game to keep the run short.
  for (const c of step.cards) {
    const { sport, g, forecast, saved } = c;
    if (sport === "NFL") window.JLMarket.data = () => Object.assign({}, f.nfl, { games: [at(nfl, g)].filter(Boolean) });
    R.setData({ games: saved ? [saved] : [] });
    const row = { id: c.id };
    if (g.state === "pre") {
      const p = P.forSlate(g, sport, forecast);
      if (p) {
        const card = window.JLCard.verdict(new Node("div"), JR.forGame(sport, g));
        const box = P.banner(new Node("div"), p, P.lines(p, g, sport));
        const head = card.all("gc-call")[0];
        row.call = (head.kids[0] || head).textContent; // a game with no result has only the words "No result yet"
        const bet = card.all("gc-pick")[0];
        row.main = bet ? bet.kids[0].kids[1].textContent : null;
        for (const cell of box.all("jl-pred-cell")) row[cell.all("jl-pred-k")[0].textContent] = cell.all("jl-pred-v")[0].textContent;
      }
    } else {
      const box = new Node("div");
      R.panel(box, g, sport, null);
      row.rows = box.all("gr-row").map((li) => ["gr-kind", "gr-what", "gr-mark"].map((k) => li.all(k)[0].textContent));
    }
    out.push(row);
  }
}
console.log(JSON.stringify(out));
