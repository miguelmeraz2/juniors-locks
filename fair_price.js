/* fair_price.js (v0.21.13): the fair-price view for Model picks.
   The season backtests (Dec 14-15, 2026) found Kalshi's pre-game price more accurate than every
   model on the site, and betting the model's "edges" lost money after fees in every sport. So the
   site no longer claims edges. Model picks show the model's lean next to Kalshi's fair price, the
   payout, and the model's honest record.

   window.JLFair:
     leanOf(leg)                       model-alone chance minus cost (ask + fee), or null
     leans(data, band, n)              up to n non-prop legs priced in band, one per game, ranked by leanOf
     payout(ask)                       "$1.85 per $1" (total return per $1 staked, before fees)
     record(parent, sport)             appends the honest record line: season backtest + live graded record
*/
(function () {
  "use strict";
  // Out-of-sample backtests against settled Kalshi markets. These are static: they summarize the
  // studies in model-tuning-2026-12-14 and are updated by hand when a study is re-run.
  const RECORD = {
    NFL: {
      text: "Season check (2026 weeks 6–14, 4,489 settled Kalshi game markets): Kalshi’s price was more accurate than the model. The old top-4 Model picks won 16 of 52 (31%) and lost 24% after fees.",
    },
    NBA: {
      text: "Season check (1,431 games, Oct 2025 to Dec 2026): Kalshi’s price was more accurate than the model. Betting every spot where the model beat Kalshi lost 8.4% after fees over 948 bets.",
    },
    NCAAF: {
      text: "Season check (1,377 games, 2025–26): Kalshi’s price was more accurate than the model. Betting the model’s edges lost 6% after fees over 805 bets, and bowl games were the model’s worst.",
    },
  };
  const pct = (x) => Math.round(x * 100) + "%";

  function leanOf(l) {
    if (!l || !Number.isFinite(l.cost)) return null;
    if (Number.isFinite(l.lean)) return l.lean; // written by kalshi.model_leans (v0.21.13 picks files)
    const w = l.why || {};
    const raw = [l.model_raw, w.model_raw, w.player_model_prob, l.model_prob].find((v) => Number.isFinite(v));
    if (!Number.isFinite(raw)) return null;
    // why.* values are for the YES side; flip for a NO leg.
    const fromWhy = !Number.isFinite(l.model_raw) && (Number.isFinite(w.model_raw) || Number.isFinite(w.player_model_prob));
    const p = fromWhy && l.side === "no" ? 1 - raw : raw;
    return p - l.cost;
  }

  function leans(data, band, n) {
    if (!data) return [];
    if (Array.isArray(data.leans)) return data.leans.slice(0, n); // v0.21.13 picks files
    const lo = band[0],
      hi = band[1];
    const pool = (data.picks || []).concat((data.games || []).flatMap((g) => [g.best_leg, g.best_even_leg].filter(Boolean)));
    const seen = new Set(),
      out = [];
    const ok = pool
      .filter((l) => l && l.kind !== "prop" && Number.isFinite(l.ask) && l.ask >= lo && l.ask <= hi && !(l.flags && l.flags.length) && leanOf(l) !== null)
      .sort((a, b) => leanOf(b) - leanOf(a));
    for (const l of ok) {
      if (seen.has(l.game)) continue;
      seen.add(l.game);
      out.push(l);
      if (out.length >= n) break;
    }
    return out;
  }

  function payout(ask) {
    return Number.isFinite(ask) && ask > 0 ? "$" + (1 / ask).toFixed(2) + " per $1" : "—";
  }

  let live = null;
  function loadLive() {
    if (!live)
      live = fetch("model/game_results.json", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null);
    return live;
  }

  function record(parent, sport) {
    const r = RECORD[sport];
    const p = document.createElement("p");
    p.className = "picks-note fair-record";
    p.textContent = (r ? r.text + " " : "") + "So these are the model’s leans next to Kalshi’s fair price, not proven edges. Bet small.";
    parent.appendChild(p);
    loadLive().then((d) => {
      const t = d && d.totals && d.totals[String(sport).toLowerCase() === "ncaaf" ? "cfb" : String(sport).toLowerCase()];
      if (!t || !(t.hit + t.miss)) return;
      p.textContent += " Live record since Dec 14 (winner, spread and total calls): " + t.hit + "–" + t.miss + (t.push ? "–" + t.push : "") + " (" + pct(t.hit / (t.hit + t.miss)) + ").";
    });
    return p;
  }

  window.JLFair = { leanOf, leans, payout, record, RECORD };
})();
