/* v0.21.10 site upgrades, shared by every page that lists Kalshi bets.
   window.JLExtras:
     stake(p, cost, parlay)   -> {share, dollars, contracts} suggested stake (fractional Kelly, capped)
     bankroll() / setBankroll(n)
     headCells(tr)            -> adds "Stake" and "Price move" headers to a picks table
     legCells(tr, leg)        -> adds the matching cells for one leg (daily_picks leg() schema)
     bankrollNote(parent)     -> one line explaining the stake with an editable bankroll
     injuries(card, g, sport) -> key-player injury flags on an NFL game card; NBA injury report (v0.21.11)
     tracker()                -> Promise of model/tracker_results.json (or null)
   No model maths here: sizing is the published rule below, moves come from tracker_results.json. */
(function () {
  "use strict";
  // Bet sizing (same numbers as model/tracker.py; tests/test_tracker.py checks they match).
  const KELLY_FRACTION = 0.25;
  const MAX_SINGLE = 0.02;
  const PARLAY_KELLY_FRACTION = 0.125;
  const MAX_PARLAY = 0.005;
  const DEFAULT_BANKROLL = 100;
  const STORE = "jl-bankroll-v1";
  const KEY_POS = ["QB", "RB", "WR", "TE", "K"];
  const ESPN_TO_NFLVERSE = { LAR: "LA", WSH: "WAS", JAC: "JAX", LVR: "LV" };

  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  const money = (x) => "$" + (x >= 100 ? Math.round(x).toLocaleString() : x.toFixed(2));
  const cents = (x) => (x == null ? "—" : Math.round(x * 100) + "¢");

  function bankroll() {
    try {
      const v = parseFloat(localStorage.getItem(STORE));
      if (Number.isFinite(v) && v > 0) return v;
    } catch {}
    return DEFAULT_BANKROLL;
  }
  function bankrollSet() {
    try {
      return localStorage.getItem(STORE) != null;
    } catch {
      return false;
    }
  }
  function setBankroll(v) {
    v = parseFloat(v);
    if (!Number.isFinite(v) || v <= 0) return false;
    try {
      localStorage.setItem(STORE, String(Math.round(v * 100) / 100));
    } catch {
      return false;
    }
    document.querySelectorAll("[data-jl-stake]").forEach(fillStake);
    document.querySelectorAll("[data-jl-bankroll]").forEach((n) => (n.textContent = money(bankroll())));
    return true;
  }

  // Full Kelly for a $1 contract bought at cost c (price + fee) that pays with chance p is (p − c) / (1 − c).
  function kelly(p, c) {
    if (!(c > 0 && c < 1) || !(p >= 0 && p <= 1)) return 0;
    return Math.max(0, (p - c) / (1 - c));
  }
  function stake(p, cost, parlay) {
    const share = parlay ? Math.min(MAX_PARLAY, PARLAY_KELLY_FRACTION * kelly(p, cost)) : Math.min(MAX_SINGLE, KELLY_FRACTION * kelly(p, cost));
    const dollars = share * bankroll();
    return { share, dollars, contracts: cost > 0 ? Math.floor(dollars / cost + 1e-9) : 0 };
  }
  function legCost(l) {
    if (l.cost != null) return l.cost;
    if (l.price_with_fees != null) return l.price_with_fees;
    return l.ask != null ? l.ask + (l.fee || 0) : null;
  }
  function fillStake(td) {
    const p = parseFloat(td.dataset.p),
      c = parseFloat(td.dataset.c),
      parlay = td.dataset.parlay === "1";
    const s = stake(p, c, parlay);
    td.replaceChildren();
    if (!(s.share > 0)) {
      td.textContent = "No bet";
      td.title = "The model's chance is not above the price plus fee, so the sizing rule says no stake.";
      td.classList.add("muted");
      return;
    }
    if (!parlay && s.contracts < 1) {
      td.textContent = "< 1 contract";
      td.title = "Suggested " + money(s.dollars) + " is less than one contract at " + cents(c) + ". Skip, or raise your bankroll setting.";
      td.classList.add("muted");
      return;
    }
    td.classList.remove("muted");
    el("b", money(s.dollars), td);
    el("small", parlay ? (s.share * 100).toFixed(2) + "% of bankroll" : s.contracts + " × " + cents(c), td);
    td.title =
      (parlay ? "1/8" : "1/4") + " Kelly, capped at " + (parlay ? MAX_PARLAY : MAX_SINGLE) * 100 + "% of a " + money(bankroll()) + " bankroll. Full Kelly would be " + (kelly(p, c) * 100).toFixed(1) + "%.";
  }
  function stakeCell(parent, p, cost, parlay, tag) {
    const td = el(tag || "td", null, parent, "num jl-stake");
    td.dataset.jlStake = "1";
    td.dataset.p = p;
    td.dataset.c = cost;
    td.dataset.parlay = parlay ? "1" : "";
    fillStake(td);
    return td;
  }

  // ------------------------------------------------------------ tracker / moves
  let tracking = null;
  function tracker() {
    if (!tracking)
      tracking = fetch("model/tracker_results.json", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null);
    return tracking;
  }
  function moveFor(t, l) {
    if (!t || !Array.isArray(t.line_moves)) return null;
    return t.line_moves.find((m) => m.ticker === l.ticker && m.side === l.side) || null;
  }
  function moveText(m) {
    if (!m || m.move == null) return null;
    const c = Math.round(Math.abs(m.move) * 100);
    const base = m.since === "pick" ? m.price_first : m.price_24h;
    const span = m.since === "pick" ? "since the pick" : "in 24 h";
    if (!m.direction) return { short: c ? (m.move > 0 ? "+" : "−") + c + "¢" : "flat", cls: "jl-move", long: "Kalshi " + cents(base) + " → " + cents(m.price_now) + " " + span + ". Small move." };
    const toward = m.direction === "toward";
    return {
      short: (toward ? "▲ " : "▼ ") + c + "¢ " + (toward ? "toward" : "away"),
      cls: "jl-move " + (toward ? "jl-move-to" : "jl-move-away"),
      long:
        "Kalshi " + cents(base) + " → " + cents(m.price_now) + " " + span + ": the market moved " + (toward ? "toward the model (it agrees more now; less value left)." : "away from the model. Often news the model can't see: check injuries before betting.") +
        (m.edge_now != null ? " Edge at the current price: " + (m.edge_now >= 0 ? "+" : "−") + Math.abs(m.edge_now * 100).toFixed(1) + "¢." : ""),
    };
  }
  function moveCell(tr, l) {
    const td = el("td", "…", tr, "jl-movecell");
    tracker().then((t) => {
      const m = moveText(moveFor(t, l));
      td.textContent = m ? m.short : "—";
      td.className = "jl-movecell " + (m ? m.cls : "muted");
      td.title = m ? m.long : t ? "No price history for this contract yet (it updates with each picks refresh)." : "Line movement needs bash refresh_tracker.command.";
      if (m && moveFor(t, l).checked_at) td.title += " Checked " + new Date(moveFor(t, l).checked_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }) + ".";
    });
    return td;
  }

  function headCells(tr) {
    const a = el("th", "Stake", tr, "num");
    a.title = "Suggested stake: 1/4 Kelly from the model's edge, never more than 2% of your bankroll.";
    const b = el("th", "Price move", tr);
    b.title = "How Kalshi's price for this bet moved since the site first showed it (or in the last 24 hours).";
  }
  function legCells(tr, l) {
    if (!l) {
      el("td", "—", tr, "num muted");
      el("td", "—", tr, "muted");
      return;
    }
    stakeCell(tr, l.model_prob, legCost(l), false);
    moveCell(tr, l);
  }
  function bankrollNote(parent) {
    const p = el("p", null, parent, "picks-note jl-bank");
    p.appendChild(document.createTextNode("Stake = 1/4 Kelly on the model's edge, capped at 2% of a "));
    const b = el("b", money(bankroll()), p);
    b.dataset.jlBankroll = "1";
    p.appendChild(document.createTextNode(" bankroll" + (bankrollSet() ? "" : " (example)") + ". "));
    const btn = el("button", "Change bankroll", p, "jl-bank-btn");
    btn.type = "button";
    const form = el("span", null, p, "jl-bank-form");
    form.hidden = true;
    const inp = el("input", null, form);
    inp.type = "number";
    inp.min = "1";
    inp.step = "1";
    inp.inputMode = "decimal";
    inp.value = String(bankroll());
    inp.setAttribute("aria-label", "Bankroll in dollars");
    const save = el("button", "Save", form);
    save.type = "button";
    btn.onclick = () => {
      form.hidden = !form.hidden;
      if (!form.hidden) inp.focus();
    };
    const go = () => {
      if (setBankroll(inp.value)) form.hidden = true;
    };
    save.onclick = go;
    inp.onkeydown = (e) => {
      if (e.key === "Enter") go();
    };
    p.appendChild(document.createTextNode(" Saved on this device only. Small edges mean small stakes on purpose."));
    return p;
  }
  function parlayStake(parent, p) {
    if (!p) return;
    const s = stake(p.combined_model_prob, legCost(p), true);
    const line = el("div", null, parent, "jl-parlay-stake");
    line.textContent =
      s.share > 0
        ? "Suggested stake: " + money(s.dollars) + " (" + (s.share * 100).toFixed(2) + "% of a " + money(bankroll()) + " bankroll, 1/8 Kelly, capped at 0.5%)."
        : "Suggested stake: none. The model's combined chance is not above the combined price.";
    return line;
  }

  // ------------------------------------------------------------ injuries
  function injuryList(card, list, team) {
    const all = (list || []).filter((x) => x && x.status);
    const key = all.filter((x) => KEY_POS.includes(x.pos));
    const rest = all.length - key.length;
    const row = el("div", null, card, "jl-inj-row");
    el("b", team, row, "jl-inj-team");
    if (!key.length) el("span", "No QB/RB/WR/TE/K listed", row, "muted");
    for (const x of key) {
      const s = String(x.status);
      const chip = el("span", null, row, "jl-inj jl-inj-" + s.toLowerCase() + (x.pos === "QB" ? " jl-inj-qb" : ""));
      el("i", s === "Questionable" ? "Q" : s === "Doubtful" ? "D" : "OUT", chip);
      chip.appendChild(document.createTextNode(" " + x.player + " " + x.pos));
      chip.title = x.player + " (" + x.pos + "): " + s + (x.injury ? ", " + x.injury : "");
    }
    if (rest > 0) {
      const more = el("span", "+" + rest + " other" + (rest > 1 ? "s" : ""), row, "muted jl-inj-more");
      more.title = all.filter((x) => !KEY_POS.includes(x.pos)).map((x) => x.player + " " + x.pos + " (" + x.status + ")").join(", ");
    }
    return key;
  }
  // v0.21.11 NBA: model/nba_injuries_results.json (ESPN's injury list, refreshed every 30 minutes).
  const NBA_SHOWN = { out: ["OUT", "out"], doubtful: ["D", "doubtful"], questionable: ["Q", "questionable"], "day-to-day": ["DTD", "questionable"] };
  const NBA_MAX_CHIPS = 5;
  let nbaInj = null;
  function nbaInjuryData() {
    if (!nbaInj)
      nbaInj = fetch("model/nba_injuries_results.json", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null);
    return nbaInj;
  }
  function nbaTeam(d, t) {
    const teams = (d && d.teams) || [];
    const norm = (x) => String(x || "").toLowerCase();
    return (
      teams.find((x) => t.id != null && x.team_id === String(t.id)) ||
      teams.find((x) => x.abbreviation && norm(x.abbreviation) === norm(t.abbreviation)) ||
      teams.find((x) => x.team && norm(x.team) === norm(t.displayName)) ||
      null
    );
  }
  function nbaInjuryRow(slot, entry, label) {
    const all = (entry && entry.players) || [];
    const shown = all.filter((x) => NBA_SHOWN[String(x.status).toLowerCase()]);
    const chips = shown.slice(0, NBA_MAX_CHIPS);
    const rest = all.filter((x) => !chips.includes(x));
    const row = el("div", null, slot, "jl-inj-row");
    el("b", label, row, "jl-inj-team");
    if (!chips.length) el("span", all.length ? "Nobody listed out or questionable" : "Nobody on the injury report", row, "muted");
    for (const x of chips) {
      const [tag, cls] = NBA_SHOWN[String(x.status).toLowerCase()];
      const chip = el("span", null, row, "jl-inj jl-inj-" + cls);
      el("i", tag, chip);
      chip.appendChild(document.createTextNode(" " + x.player + (x.pos ? " " + x.pos : "")));
      chip.title = x.player + (x.pos ? " (" + x.pos + ")" : "") + ": " + x.status + (x.detail ? ", " + x.detail : "") + (x.comment ? ". " + x.comment : "");
    }
    if (rest.length) {
      const more = el("span", "+" + rest.length + " other" + (rest.length > 1 ? "s" : ""), row, "muted jl-inj-more");
      more.title = rest.map((x) => x.player + (x.pos ? " " + x.pos : "") + " (" + x.status + ")").join(", ");
    }
    return chips;
  }
  function nbaInjuries(card, g) {
    if (g.state === "post") return; // finished game: the report no longer matters
    const slot = el("div", null, card, "jl-injuries");
    nbaInjuryData().then((d) => {
      if (!d || !Array.isArray(d.teams)) return;
      const away = nbaTeam(d, g.away.team),
        home = nbaTeam(d, g.home.team);
      const head = el("div", null, slot, "jl-inj-head");
      el("span", "INJURY REPORT", head, "sectionlabel");
      if (d.generated_at) el("small", "ESPN, read " + new Date(d.generated_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }), head, "muted");
      const k = nbaInjuryRow(slot, away, g.away.team.abbreviation || "Away").concat(nbaInjuryRow(slot, home, g.home.team.abbreviation || "Home"));
      if (k.some((x) => /^(out|doubtful)$/i.test(x.status))) el("div", "The NBA model does not adjust for injuries. Check who is out before betting.", slot, "jl-inj-warn");
    });
  }
  function injuries(card, g, sport) {
    if (sport === "NBA" && card && g && g.away && g.home) return nbaInjuries(card, g);
    if (sport !== "NFL" || !card || !g || !window.JLMarket || !window.JLMarket.ready) return;
    const slot = el("div", null, card, "jl-injuries");
    window.JLMarket.ready().then(() => {
      const d = window.JLMarket.data && window.JLMarket.data();
      if (!d) return;
      const code = (a) => ESPN_TO_NFLVERSE[a] || a;
      const away = code(g.away.team.abbreviation),
        home = code(g.home.team.abbreviation);
      const x = (d.games || []).find((y) => y.away === away && y.home === home);
      if (!x || (!x.away_injuries && !x.home_injuries)) return;
      const head = el("div", null, slot, "jl-inj-head");
      el("span", "INJURY REPORT", head, "sectionlabel");
      const upd = ((d.calibration || {}).nfl_data || {}).injuries_updated;
      if (upd) el("small", "read " + (Date.parse(upd) ? new Date(upd).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }) : upd), head, "muted");
      const k = injuryList(slot, x.away_injuries, away).concat(injuryList(slot, x.home_injuries, home));
      const qbOut = k.filter((y) => y.pos === "QB" && y.status !== "Questionable");
      if (qbOut.length) el("div", "⚠ Starting-QB news: " + qbOut.map((y) => y.player + " " + y.status).join(", ") + ". The team model does not adjust for this.", slot, "jl-inj-warn");
    });
  }

  // ------------------------------------------------------------ phone tables
  // On a phone, pick tables stack each row into a small card (theme.css). Each cell gets
  // its column name so the stacked card stays readable. Works for tables built by any script.
  function labelTables(root) {
    for (const t of (root || document).querySelectorAll("table.picks-table")) {
      const heads = Array.from(t.querySelectorAll("thead th")).map((h) => h.textContent.trim());
      if (!heads.length) continue;
      for (const tr of t.querySelectorAll("tbody tr")) {
        const cells = tr.children;
        if (cells.length !== heads.length) continue; // e.g. the full-width "why" rows
        for (let i = 0; i < cells.length; i++) if (!cells[i].dataset.label) cells[i].dataset.label = heads[i];
      }
    }
  }
  let pending = false;
  const watch = () => {
    labelTables();
    if (!window.MutationObserver || !document.body) return;
    new MutationObserver(() => {
      if (pending) return;
      pending = true;
      requestAnimationFrame(() => {
        pending = false;
        labelTables();
      });
    }).observe(document.body, { childList: true, subtree: true });
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", watch);
  else watch();

  window.JLExtras = { stake, kelly, bankroll, setBankroll, headCells, legCells, bankrollNote, parlayStake, stakeCell, injuries, tracker, moveText, moveFor, money, labelTables };
})();
