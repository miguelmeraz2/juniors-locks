"use strict";
/* v0.21.18 Parlay builder, v0.21.20 Bet Builder. The user types the odds they want (American,
   −1000 to +1000) and picks 1 to 5 legs; the builder returns the single bet or combination of
   legs most likely to hit (by the site's own chance for each leg) that pays at least that much.

   window.JLParlayBuilder
     .parseOdds(text)                  "+200", "200", "-150", "−150" -> {odds} or {error}
     .build(legs, {target, n, kinds})  pure search, returns {legs, prob, market, decimal, american} or {error}
     .fromPicksFile(data)              legs from a Kalshi picks file (NFL, NBA, college football)
     .fromSoccer(data)                 legs from a soccer league file (model/laliga_results.json, model/epl_results.json); fromLaLiga is the same
     .fromCDL(R, forecast)             legs from model/cdl_results.json (model only, no prices)
     .mount(root, {sport, legs, note}) the builder card

   A leg: {id, label, game, group, kind:"prop"|"game", start (ms or null), price (0-1, what one
   contract costs including Kalshi's fee; the fair price when there is no market),
   prob (our chance), market (Kalshi's chance or null), url, priced (bool)}.
   One leg per game, so the legs do not depend on each other and their chances multiply. */
(function () {
  const TARGETS = [100, 150, 200, 250, 300, 400, 500, 600, 700, 800, 900, 1000]; // examples only
  const MAX_ODDS = 1000; // the box takes −1000 to +1000
  // v0.21.18 leg rules from the 2026 Kalshi backtests (model-tuning-2026-12-14, 16,530 settled
  // NFL markets): Kalshi's cheap contracts hit less often than priced (props 5-10¢ won 6.0% vs
  // 7.5% priced; 0-5¢ won 2.9% vs 3.5%; game markets 10-20¢ won 14.3% vs 16.1%), and on a cheap
  // contract the bid-ask gap is a big share of the price. Near-certain legs ran a little rich too
  // (game markets 80-90¢ won 81.6% vs 84.8% priced; props 90-95¢ won 89.8% vs 91.7%) and add
  // almost no payout. Legs priced 12-90¢ were priced fairly, so the builder works in that range.
  const MIN_PRICE = 0.12; // Kalshi ask: long shots under 12¢ are overpriced
  const MAX_PRICE = 0.9; // near-certain legs: slightly overpriced, and they add fees but little payout
  // Skip wide books: the bid-ask gap is a hidden cost. At most 6¢, and at most a quarter of the
  // ask on cheap legs (a 9-15¢ book costs 40% of the price), with 2¢ always allowed.
  const maxGap = (ask) => Math.min(0.06, Math.max(0.02, 0.25 * ask));
  const LALIGA_MODEL_WEIGHT = 0.1; // La Liga leg chance = Kalshi + 10% of the model's gap (as NFL)
  const BAND = 1.4; // prefer profits within 1.4x of the target's, so +200 does not return +450
  const hiOf = (lo) => 1 + (lo - 1) * BAND; // decimal odds: −200 (1.5) allows up to 1.7 (−143)
  const STEP = 0.004; // payout grid for the search (log scale, 0.4%)

  const decOf = (am) => (am >= 100 ? 1 + am / 100 : 1 + 100 / Math.abs(am));
  // American odds typed by the user. −100 and +100 are the same (even money); anything between
  // −100 and +100 isn't American odds.
  function parseOdds(text) {
    const t = String(text == null ? "" : text).trim().replace(/[−–—]/g, "-").replace(/\s+/g, "").toLowerCase();
    if (t === "even" || t === "ev" || t === "evens") return { odds: 100 };
    if (!/^[+-]?\d+(\.\d+)?$/.test(t)) return { error: "Type American odds, like +200 or −150." };
    const v = Math.round(+t);
    if (Math.abs(v) > MAX_ODDS) return { error: "Odds go up to +" + MAX_ODDS + " and down to −" + MAX_ODDS + "." };
    if (Math.abs(v) < 100) return { error: "American odds start at ±100 (even money). Try +" + Math.max(100, Math.abs(v)) + " or −" + Math.max(100, Math.abs(v)) + "." };
    return { odds: v === -100 ? 100 : v };
  }
  const amOf = (d) => (d >= 2 ? "+" + Math.round((d - 1) * 100) : "−" + Math.round(100 / (d - 1)));
  const pct = (x, d = 0) => (x == null || !Number.isFinite(+x) ? "—" : (x * 100).toFixed(d) + "%");
  const cents = (x) => (x == null ? "—" : Math.round(x * 100) + "¢");

  // Best combination of exactly n legs, at most one per group, with payout >= target decimal
  // and <= hi, maximising the product of chances. Dynamic programme over groups.
  function search(groups, n, lo, hi) {
    const L = Math.log(hi),
      B = Math.ceil(L / STEP) + 1;
    // dp[k] = Map(bucket -> {lp, ld, legs})
    const dp = Array.from({ length: n + 1 }, () => new Map());
    dp[0].set(0, { lp: 0, ld: 0, legs: [] });
    for (const g of groups) {
      for (let k = n - 1; k >= 0; k--) {
        if (!dp[k].size) continue;
        for (const s of dp[k].values())
          for (const l of g) {
            const ld = s.ld + l.ld;
            if (ld > L + 1e-12) continue;
            const b = Math.min(B, Math.floor(ld / STEP));
            const lp = s.lp + l.lp;
            const cur = dp[k + 1].get(b);
            if (!cur || lp > cur.lp + 1e-12 || (Math.abs(lp - cur.lp) <= 1e-12 && ld > cur.ld)) dp[k + 1].set(b, { lp, ld, legs: s.legs.concat(l) });
          }
      }
    }
    let best = null;
    const need = Math.log(lo) - 1e-9;
    for (const s of dp[n].values()) if (s.ld >= need && (!best || s.lp > best.lp)) best = s;
    return best;
  }

  const inRange = (p) => p >= MIN_PRICE - 1e-9 && p <= MAX_PRICE + 1e-9;

  function build(all, opt) {
    let target = Math.round(+opt.target || 100);
    if (Math.abs(target) < 100) target = 100;
    target = Math.max(-MAX_ODDS, Math.min(MAX_ODDS, target));
    const n = Math.min(5, Math.max(1, Math.round(+opt.n || 1)));
    const what = n === 1 ? "single bet" : n + "-leg parlay";
    const kinds = opt.kinds || "all";
    const now = opt.now != null ? opt.now : Date.now();
    const lo = decOf(target);
    const legs = (all || []).filter(
      (l) =>
        l && Number.isFinite(l.prob) && l.prob > 0 && l.prob < 1 && Number.isFinite(l.price) &&
        inRange(Number.isFinite(l.ask) && l.ask > 0 ? l.ask : l.price) &&
        !(Number.isFinite(l.ask) && Number.isFinite(l.bid) && l.bid > 0 && l.ask - l.bid > maxGap(l.ask) + 1e-9) &&
        (kinds === "all" || l.kind === kinds) && !(l.start && l.start < now),
    );
    const byGroup = new Map();
    for (const l of legs) {
      const g = l.group || l.game || l.id;
      if (!byGroup.has(g)) byGroup.set(g, []);
      byGroup.get(g).push(Object.assign({}, l, { lp: Math.log(l.prob), ld: -Math.log(l.price) }));
    }
    if (byGroup.size < n)
      return {
        error: byGroup.size
          ? "Only " + byGroup.size + " game" + (byGroup.size === 1 ? "" : "s") + " with open bets right now, so a " + what + " can’t be built (one leg per game). Try fewer legs."
          : "No open bets right now" + (kinds === "all" ? "" : " of that type") + ". Every game may have started, or prices aren’t loaded yet.",
      };
    const groups = [...byGroup.values()];
    const best = search(groups, n, lo, hiOf(lo)) || search(groups, n, lo, 1000);
    if (!best) return { error: "No " + what + " pays " + amOf(lo) + " or more with the bets open now. " + (n < 5 ? "Try more legs or smaller odds." : "Try smaller odds.") };
    const picked = best.legs.slice().sort((a, b) => (a.start || 0) - (b.start || 0) || b.prob - a.prob);
    const decimal = Math.exp(best.ld);
    const prob = Math.exp(best.lp);
    const market = picked.every((l) => l.market != null) ? picked.reduce((a, l) => a * l.market, 1) : null;
    const closest = decimal > hiOf(lo) + 1e-9; // nothing in today's bets lands near the target
    return { legs: picked.map(({ lp, ld, ...l }) => l), prob, market, decimal, american: amOf(decimal), target, targetText: amOf(lo), n, pool: legs.length, games: byGroup.size, closest };
  }

  // ------------------------------------------------------------- adapters
  function fromPicksFile(d) {
    if (!d) return [];
    const games = d.games || [];
    const startOf = (l) => {
      if (l.starts) return Date.parse(l.starts);
      const g = games.find((x) => (l.game_key && (x.key === l.game_key || x.game_key === l.game_key)) || (x.away && x.home && l.game === x.away + " @ " + x.home));
      const s = g && (g.kickoff_utc || g.start);
      return s ? Date.parse(s) : null;
    };
    const out = new Map();
    const add = (l) => {
      if (!l || !l.ticker || l.ask == null || l.model_prob == null) return;
      if ((l.flags || []).length) return;
      const id = l.ticker + "|" + (l.side || "yes");
      if (out.has(id)) return;
      out.set(id, {
        id,
        label: l.label,
        game: l.game,
        group: l.game_key || l.game,
        kind: l.kind === "prop" ? "prop" : "game",
        start: startOf(l),
        price: l.cost != null ? +l.cost : +l.ask + (+l.fee || 0),
        ask: +l.ask,
        bid: l.bid != null ? +l.bid : null,
        prob: +l.model_prob,
        market: l.market_prob != null ? +l.market_prob : null,
        url: l.url || null,
        priced: true,
      });
    };
    // v0.21.18: parlay_pool is every clean leg the picks script priced (model.kalshi.parlay_pool):
    // prices from 12¢ to 97¢, so low payouts with many legs can land near the target.
    for (const l of d.parlay_pool || []) add(l);
    for (const k of ["picks", "leans", "top_picks", "best_plays"]) for (const l of d[k] || []) add(l);
    for (const k of ["parlay", "parlay_alt"]) for (const l of (d[k] && d[k].legs) || []) add(l);
    for (const g of games) {
      for (const l of g.legs || []) add(l);
      for (const l of g.top_props || []) add(l);
      add(g.best_leg);
      add(g.best_even_leg);
    }
    return [...out.values()];
  }

  function fromLaLiga(d) {
    const out = [];
    for (const u of (d && d.upcoming) || []) {
      if (u.started) continue;
      const game = u.home_short + " vs " + u.away_short;
      const start = u.kickoff ? Date.parse(u.kickoff) : null;
      for (const m of u.markets || []) {
        if (m.ask == null || m.model == null) continue;
        const ask = +m.ask,
          bid = m.bid != null ? +m.bid : null;
        const mid = bid != null ? (ask + bid) / 2 : ask;
        // Kalshi beat every model we backtested, so the chance leans on Kalshi's price.
        const blend = (mkt, mod) => mkt + LALIGA_MODEL_WEIGHT * (mod - mkt);
        const base = { game, group: u.event_ticker || game + u.date, kind: "game", start, url: m.url || u.url || null, priced: true };
        out.push(Object.assign({}, base, { id: m.ticker, label: m.label, price: ask + (m.fee != null ? +m.fee : fee(ask)), ask, bid, prob: blend(mid, +m.model), market: mid }));
        // The NO side costs 1 − bid (e.g. "Under 2.5 goals"); it is often the likely leg a low payout needs.
        if (bid != null && bid > 0) {
          const nAsk = +(1 - bid).toFixed(4);
          out.push(
            Object.assign({}, base, { id: m.ticker + "|no", label: noLabel(m.label), price: nAsk + fee(nAsk), ask: nAsk, bid: +(1 - ask).toFixed(4), prob: blend(1 - mid, 1 - m.model), market: 1 - mid }),
          );
        }
      }
    }
    return out;
  }

  // Kalshi taker fee per contract on a 100-contract order (as model/kalshi.fee_per_contract).
  function fee(p) {
    return p > 0 && p < 1 ? Math.ceil(Math.round(0.07 * 100 * p * (1 - p) * 100 * 1e6) / 1e6) / 100 / 100 : 0;
  }
  function noLabel(lab) {
    let m;
    if ((m = /^Over (.+)$/.exec(lab))) return "Under " + m[1];
    if ((m = /^(.+) wins$/.exec(lab))) return m[1] + " does not win";
    if ((m = /^(.+) wins by (.+)$/.exec(lab))) return m[1] + " does not win by " + m[2];
    if (lab === "Draw") return "No draw";
    if ((m = /^Both teams score$/i.exec(lab))) return "Not both teams score";
    return "No: " + lab;
  }

  // CDL has no Kalshi prices for every bet type, so each leg is priced at the model's fair odds.
  function fromCDL(R, forecast) {
    const out = [];
    if (!R || !forecast) return out;
    const now = Date.now();
    for (const m of R.upcoming || []) {
      if (!m.date || Date.parse(m.date) < now || (R.data_through && m.date <= R.data_through)) continue;
      let f;
      try {
        f = forecast(m);
      } catch {
        continue;
      }
      if (!f || !Number.isFinite(f.p_win)) continue;
      const need = (m.best_of + 1) / 2;
      const sc = Object.entries(f.scores || {}).map(([k, v]) => [k.split("-").map(Number), v]);
      const sum = (fn) => sc.filter(([s]) => fn(s[0], s[1])).reduce((a, [, v]) => a + v, 0);
      const game = m.team1 + " vs " + m.team2;
      const group = m.match_id || game + m.date;
      const start = Date.parse(m.date);
      const leg = (label, p, k) =>
        p > 0 && p < 1 && out.push({ id: group + "|" + k, label, game, group, kind: "game", start, price: p, ask: null, prob: p, market: null, url: null, priced: false });
      leg(m.team1 + " wins the series", f.p_win, "w1");
      leg(m.team2 + " wins the series", 1 - f.p_win, "w2");
      if (sc.length) {
        leg(m.team1 + " −1.5 maps", sum((a, b) => a === need && b <= need - 2), "c1");
        leg(m.team2 + " −1.5 maps", sum((a, b) => b === need && a <= need - 2), "c2");
        leg(m.team1 + " +1.5 maps", 1 - sum((a, b) => b === need && a <= need - 2), "p1");
        leg(m.team2 + " +1.5 maps", 1 - sum((a, b) => a === need && b <= need - 2), "p2");
        leg("Goes the full " + m.best_of + " maps", sum((a, b) => a + b === m.best_of), "full");
      }
    }
    return out;
  }

  // ------------------------------------------------------------- view
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function select(parent, label, options, value) {
    const lab = el("label", null, parent, "pb-field");
    el("span", label, lab);
    const s = el("select", null, lab);
    for (const [v, t] of options) {
      const o = el("option", t, s);
      o.value = String(v);
    }
    s.value = String(value);
    return s;
  }
  function copyText(text, done) {
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => {});
  }
  const when = (ms) => (ms ? new Date(ms).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "");

  // opts: {sport, legs: () => leg[] , note, priced (bool)}
  function mount(root, opts) {
    if (!root) return null;
    const box = el("div", null, root, "pb");
    box.dataset.sport = opts.sport || "";
    const head = el("div", null, box, "picks-head");
    el("h2", "Bet Builder", head);
    el("span", "Type the odds you want and pick 1 to 5 legs. We find the bet most likely to hit that pays at least that much.", head);
    const form = el("form", null, box, "pb-form");
    form.setAttribute("aria-label", "Bet Builder settings");
    const store = "jl-pb:" + (opts.sport || "");
    let saved = {};
    try {
      saved = JSON.parse(localStorage.getItem(store) || "{}") || {};
    } catch {}
    // v0.21.20: the odds are typed (−1000 to +1000), not picked from a list.
    const oLab = el("label", null, form, "pb-field");
    el("span", "Odds (−1000 to +1000)", oLab);
    const tIn = el("input", null, oLab, "pb-odds");
    tIn.type = "text";
    tIn.autocomplete = "off";
    tIn.spellcheck = false;
    tIn.placeholder = "+200";
    tIn.setAttribute("aria-describedby", "pb-hint-" + (opts.sport || "").replace(/\W/g, ""));
    const start = parseOdds(saved.target);
    tIn.value = start.odds ? amOf(decOf(start.odds)).replace("−", "-") : "+200";
    const nSel = select(form, "Legs", [1, 2, 3, 4, 5].map((n) => [n, n === 1 ? "1 leg (single bet)" : n + " legs"]), [1, 2, 3, 4, 5].includes(+saved.n) ? saved.n : 1);
    const kSel = select(form, "Bet types", [["all", "All bets"], ["prop", "Player props only"], ["game", "Game bets only"]], ["all", "prop", "game"].includes(saved.kinds) ? saved.kinds : "all");
    const go = el("button", "Build bet", form);
    go.type = "submit";
    const hint = el("p", "Examples: +200 pays $20 profit on $10. −150 means you risk $15 to win $10.", box, "picks-note pb-hint");
    hint.id = "pb-hint-" + (opts.sport || "").replace(/\W/g, "");
    const out = el("div", null, box, "pb-out");
    out.setAttribute("aria-live", "polite");
    function run() {
      const odds = parseOdds(tIn.value);
      out.replaceChildren();
      tIn.toggleAttribute("aria-invalid", !!odds.error);
      if (odds.error) {
        el("p", odds.error, out, "picks-note dp-warn");
        return;
      }
      const o = { target: odds.odds, n: +nSel.value, kinds: kSel.value };
      try {
        localStorage.setItem(store, JSON.stringify(o));
      } catch {}
      const all = opts.legs() || [];
      if (!all.length) {
        el("p", opts.empty || "No bets are loaded for this sport right now.", out, "picks-note");
        return;
      }
      const r = build(all, o);
      if (r.error) {
        el("p", r.error, out, "picks-note dp-warn");
        return;
      }
      if (r.closest)
        el(
          "p",
          (r.n === 1 ? "No single bet open now pays close to " : "The bets open now can’t make " + r.n + " legs pay as little as ") + r.targetText + ", so this is the closest: " + r.american + "." +
            (r.n > 1 ? " Try fewer legs for smaller odds." : ""),
          out,
          "picks-note dp-warn",
        );
      const sum = el("div", null, out, "dp-sum");
      const stat = (v, k, big) => {
        const d = el("div", null, sum, "dp-stat" + (big ? " dp-big" : ""));
        el("b", v, d);
        el("span", k, d);
      };
      stat(r.american, (r.n === 1 ? "single bet · " : r.n + "-leg parlay · ") + (opts.priced === false ? "fair odds (no market price)" : "on Kalshi prices, after fees"), true);
      stat(pct(r.prob, r.prob < 0.1 ? 1 : 0), opts.priced === false ? "model chance to hit" : "our chance to hit");
      if (r.market != null) stat(pct(r.market, r.market < 0.1 ? 1 : 0), "Kalshi’s chance");
      stat("$" + (10 * r.decimal).toFixed(2), "back on a $10 bet if it hits");
      const ol = el("ol", null, out, "pb-legs");
      for (const l of r.legs) {
        const li = el("li", null, ol);
        el("strong", l.label, li);
        const bits = [l.game];
        if (l.start) bits.push(when(l.start));
        bits.push((l.priced ? "Kalshi " + cents(l.ask) + " (" + amOf(1 / l.price) + ")" : "fair " + amOf(1 / l.price)));
        bits.push((opts.priced === false ? "model " : "our chance ") + pct(l.prob));
        if (l.market != null) bits.push("Kalshi " + pct(l.market));
        el("span", " · " + bits.join(" · ") + " ", li, "pb-leg-meta");
        if (l.url) {
          const a = el("a", "Open ↗", li, "dp-link");
          a.href = l.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
        }
      }
      const act = el("div", null, out, "dp-actions");
      const msg = el("span", "", act, "dp-mini-msg");
      if (r.legs.some((l) => l.url)) {
        const openAll = el("button", r.legs.length === 1 ? "Open on Kalshi" : "Open all on Kalshi", act);
        openAll.type = "button";
        openAll.onclick = () => {
          let blocked = 0;
          const urls = [...new Set(r.legs.map((l) => l.url).filter(Boolean))];
          for (const u of urls) if (!window.open(u, "_blank", "noopener")) blocked++;
          msg.textContent = blocked ? "Your browser blocked " + blocked + " tab(s); allow pop-ups or use the Open links." : "Opened " + urls.length + " Kalshi page" + (urls.length === 1 ? "" : "s") + ".";
        };
      }
      const copy = el("button", "Copy", act);
      copy.type = "button";
      copy.onclick = () =>
        copyText(
          (opts.sport || "") + (r.n === 1 ? " bet, " : " parlay, ") + r.american + " (" + r.legs.length + (r.n === 1 ? " leg" : " legs") + "):\n" + r.legs.map((l, i) => i + 1 + ". " + l.label + " (" + l.game + ")" + (l.url ? " " + l.url : "")).join("\n"),
          () => (msg.textContent = "Copied."),
        );
      act.insertBefore(msg, null);
      el(
        "p",
        "Picked from " + r.pool + " bets across " + r.games + " games" + (r.n > 1 ? ", one leg per game, so the chances multiply. " : ". ") +
          (opts.priced === false
            ? "No sportsbook prices are loaded here, so the odds are the model’s fair odds; a real book will pay less. "
            : "Payout uses each leg’s Kalshi ask plus the taker fee. Prices move: check each leg before you buy. ") +
          "Not a lock: it misses about " + Math.max(1, Math.round((1 - r.prob) * 10)) + " times in 10." + (opts.note ? " " + opts.note : ""),
        out,
        "picks-note",
      );
    }
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      run();
    });
    for (const s of [tIn, nSel, kSel]) s.addEventListener("change", run);
    run();
    return { run, box };
  }

  window.JLParlayBuilder = { build, parseOdds, fromPicksFile, fromLaLiga, fromSoccer: fromLaLiga, fromCDL, mount, TARGETS, amOf, decOf, hiOf };
  if (typeof module !== "undefined") module.exports = window.JLParlayBuilder;
})();
