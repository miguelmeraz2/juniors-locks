"use strict";
/* The game card, shared by the home page, the NFL, NBA, NCAAF, soccer and CDL pages.
   Display only: the result (Best Pick, Lean or Pass) comes from recommend.js.

   window.JLCard:
     TIER                           {best: "Best Pick", lean: "Lean", pass: "Pass"}
     verdict(parent, row, compact)  the result, the pick with its odds, the three percents and why.
                                    row = JLRecommend.forGame() and friends; null says there is no result yet
     bets(parent, row, saved, prices, props)
                                    every Kalshi pick for a game: our side of the moneyline, spread and total
     draw(parent, v)                a whole home page card, v described below
     when(ms, timed)                "Thu, Dec 24 · 5:15 PM PT"
     tint(card, colors)             a thin band in the two teams' colors
     star(parent, id, name)         a button that saves a favorite team on this device
     isFav(id)                      true for a saved team

   v = {start, timed, venue, status, state, completed, sport, href, row, review,
        teams: [{fav, name, code, logo, color, record, projected, score}],
        result: {text, price, result, note} for our pick on a started game} */
(function () {
  const TIER = { best: "Best Pick", lean: "Lean", pass: "Pass" };
  const WHY = { best: "Why we like it", lean: "Why it’s only a lean", pass: "Why we’re passing" };
  const MARK = { hit: "Won ✓", miss: "Lost ✗", push: "Push" };
  const FAVS = "jl-favorite-teams";
  const fin = (x) => typeof x === "number" && Number.isFinite(x);
  const pct = (x) => Math.round(x * 100) + "%";

  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.append(n);
    return n;
  }

  // ------------------------------------------------------------ favorite teams
  function favs() {
    try {
      const v = JSON.parse(localStorage.getItem(FAVS));
      return Array.isArray(v) ? v : [];
    } catch { return []; }
  }
  const isFav = (id) => favs().includes(id);
  function star(parent, id, name) {
    const b = el("button", null, parent, "gc-star");
    b.type = "button";
    const show = () => {
      const on = isFav(id);
      b.textContent = on ? "★" : "☆";
      b.setAttribute("aria-pressed", String(on));
      b.setAttribute("aria-label", "Favorite " + name);
      b.title = on ? "Remove from favorites" : "Favorite: this team’s games come first";
    };
    b.onclick = () => {
      const list = favs();
      try { localStorage.setItem(FAVS, JSON.stringify(list.includes(id) ? list.filter((x) => x !== id) : [...list, id])); } catch {}
      show();
    };
    show();
    return b;
  }

  // ------------------------------------------------------------ pieces
  function when(ms, timed = true) {
    const d = new Date(ms);
    const day = d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
    return day + " · " + (timed ? d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZoneName: "shortGeneric" }) : "Time not set");
  }
  function tint(card, colors) {
    const [a, b] = colors.map((c) => (/^[0-9a-f]{6}$/i.test(c || "") ? "#" + c : "var(--jl-line)"));
    card.style.setProperty("--team-a", a);
    card.style.setProperty("--team-b", b);
    card.classList.add("gc-tint");
  }
  function logo(parent, t) {
    const badge = () => el("span", t.code || "?", null, "logo fallback");
    if (!/^https:\/\/([a-z0-9-]+\.)*espncdn\.com\//i.test(t.logo || "")) return parent.append(badge());
    const i = el("img", null, parent, "logo");
    i.alt = "";
    i.loading = "lazy";
    i.onerror = () => i.replaceWith(badge());
    i.src = t.logo;
  }
  function metric(parent, name, value, need, tier) {
    const m = el("div", null, parent, "gc-metric");
    el("b", fin(value) ? pct(value) : "—", m);
    el("span", name, m);
    if (need == null || !fin(value)) return;
    const bar = el("div", null, m, "gc-meter gc-" + tier);
    el("i", null, bar).style.width = pct(Math.min(1, Math.max(0, value)));
    if (fin(need)) el("u", null, bar).style.left = pct(need);
  }

  function verdict(parent, row, compact) {
    const call = row && TIER[row.call] ? row.call : null;
    const box = el("section", null, parent, "gc-verdict gc-" + (call || "none"));
    if (!call) {
      el("div", "No result yet", box, "gc-call");
      el("p", (row && row.reason) || "Our result appears once we have checked this game’s price on Kalshi.", box, "gc-why");
      return box;
    }
    const p = row.pick;
    const head = el("div", null, box, "gc-call");
    el("strong", TIER[call], head);
    if (row.headline && call === "pass") el("span", row.headline, head);
    if (p) {
      const line = el("div", null, box, "gc-pick");
      const a = el("div", null, line);
      el("span", call === "best" ? "Our pick" : "Model lean", a);
      el("b", p.label, a);
      const o = el("div", null, line);
      el("span", "Kalshi odds", o);
      if (/^https:\/\/kalshi\.com\//.test(p.url || "")) Object.assign(el("a", p.odds + " ↗", el("b", null, o)), { href: p.url, target: "_blank", rel: "noopener noreferrer" });
      else el("b", p.odds || "Not posted", o);
    }
    const body = compact ? el("details", null, box, "gc-more") : box;
    if (compact) {
      if (row.reason) el("p", row.reason, box, "gc-why");
      el("summary", "The numbers", body);
      box.append(body);
    }
    const m = el("div", null, body, "gc-metrics");
    if (row.win && fin(row.win.chance)) metric(m, row.win.side === "draw" ? "Chance of a draw" : row.win.team + " win chance", row.win.chance);
    if (p) {
      metric(m, "Our confidence in " + p.label, p.own, p.required, call);
      if (fin(p.required)) metric(m, "Needed for a Best Pick", p.required);
    }
    if (!m.children.length) m.remove();
    if (!compact && row.reason) {
      el("h4", WHY[call], box);
      el("p", row.reason, box, "gc-why");
    }
    for (const note of (row.review || []).filter((x) => !(row.reason || "").includes(x))) el("p", note, compact ? body : box, "gc-review");
    if (compact && body.children.length < 2) body.remove();
    return box;
  }

  // v0.21.51: our side of each bet with its Kalshi odds. These are the sides graded after the game. Only a
  // Best Pick or a Lean carries a tag, so the list never reads as three bets to make.
  //   saved = JLResults.saved(), prices = JLPrices.forGame(), props = this game's rows from JLRecommend.props().
  const KINDS = [["moneyline", "Moneyline"], ["spread", "Spread"], ["total", "Total"]];
  const ABOUT = {
    best: "The Best Pick is the one to bet. The rest is our side of each line, for information.",
    lean: "The Lean is the closest to a pick. The rest is our side of each line, for information.",
    pass: "Our side of each line. We’re passing on this game, so none of these is a pick to bet.",
  };
  const lineOf = (p) => (p.market === "total" ? p.line : p.spread_home);
  function quote(prices, p) {
    const kind = p.market === "winner" ? "moneyline" : p.market, box = prices?.markets?.[kind];
    const hit = (box?.rows || []).find((r) => kind === "moneyline" || r.line === lineOf(p));
    return { listed: !!hit, ask: hit?.[p.side]?.ask, url: box?.url };
  }
  function ours(p, row, bet) {
    if (p.market === "winner") return row.win && fin(row.win.chance) ? pct(row.win.chance) + " to win" : "";
    if (bet && fin(bet.own)) return pct(bet.own) + (p.market === "spread" ? " to cover" : " to hit");
    const mine = p.market === "total" ? p.model_total : p.model_home_margin, at = p.market === "total" ? p.line : -p.spread_home;
    if (fin(mine) && fin(at) && (p.lean || mine.toFixed(1) === at.toFixed(1))) return "Our number is right at this line";
    if (p.market === "total") return fin(p.model_total) ? "We project " + p.model_total.toFixed(1) + " points" : "";
    const m = p.model_home_margin;
    if (!fin(m)) return "";
    return Math.abs(m) < 0.05 ? "We project a tie" : "We project " + (m > 0 ? row.home_name : row.away_name) + " by " + Math.abs(m).toFixed(1);
  }
  function bets(parent, row, saved, prices, props) {
    parent.replaceChildren();
    if (!row || !TIER[row.call] || row.data_problem || !row.markets?.length) return null;
    const box = el("section", null, parent, "gc-bets");
    el("h4", "Kalshi picks", box);
    el("p", ABOUT[row.call], box);
    const ul = el("ul", null, box);
    const line = (kind, label, note, ask, url, call, none) => {
      const li = el("li", null, ul);
      const a = el("div", null, li);
      const top = el("span", kind, a, "gc-kind");
      if (call === "best" || call === "lean") el("span", TIER[call], top, "gc-tag gc-" + call);
      el("b", label, a);
      if (note) el("small", note, a);
      const text = fin(ask) ? window.JLRecommend.american(ask) : none;
      const o = el("div", null, li, "gc-odds" + (fin(ask) ? "" : " gc-noodds"));
      if (fin(ask) && /^https:\/\/kalshi\.com\//.test(url || "")) Object.assign(el("a", text + " ↗", o), { href: url, target: "_blank", rel: "noopener noreferrer" });
      else el("b", text, o);
    };
    for (const [market, name] of KINDS) {
      const x = row.markets.find((m) => m.market === market);
      if (!x) { line(name, "No pick", "", null, "", "pass", ""); continue; }
      const p = (saved?.predictions || []).find((q) => (q.market === "winner" ? "moneyline" : q.market) === market);
      const bet = row.pick && row.pick.label === x.label ? row.pick : null;
      const q = p ? quote(prices, p) : {};
      line(name, x.label, p ? ours(p, row, bet) : "", fin(x.ask) ? x.ask : q.ask, bet?.url || q.url || p?.url, x.call, q.listed ? "No seller" : prices ? "Not listed" : "—");
    }
    for (const r of props || []) line("Player prop", r.pick.label, fin(r.pick.own) ? pct(r.pick.own) + " to hit" : "", r.pick.ask, r.pick.url, r.call, "—");
    return box;
  }

  function draw(parent, v) {
    const live = v.state === "in", pre = v.state === "pre";
    const card = el("article", null, parent, "game gc" + (live ? " gc-live" : "") + (v.row && pre ? " gc-is-" + v.row.call : ""));
    tint(card, v.teams.map((t) => t.color));
    const meta = el("div", null, card, "meta");
    const set = pre && !/^(started|postponed|canceled|delayed)/i.test(v.status || "");
    const time = el("span", (live ? "LIVE · " : "") + (set ? when(v.start, v.timed) : v.status), meta);
    if (live) time.className = "gc-on";
    el("span", v.sport + (v.venue ? " · " + v.venue : ""), meta, "gc-venue");
    const table = el("div", null, card, "gc-teams");
    const showScore = v.teams.some((t) => t.score !== "");
    const projected = !showScore && v.teams.some((t) => fin(t.projected));
    if (projected) el("div", "Projected", table, "gc-col");
    const top = Math.max(...v.teams.map((t) => (t.score === "" ? -Infinity : Number(t.score))));
    for (const t of v.teams) {
      const r = el("div", null, table, "team" + (v.completed && Number(t.score) === top ? " gc-won" : ""));
      logo(r, t);
      const n = el("div", null, r, "teamname");
      const nm = el("div", t.name, n);
      if (t.fav) star(nm, t.fav, t.name);
      if (t.record) el("div", t.record, n, "record");
      el("div", showScore ? String(t.score) : fin(t.projected) ? t.projected.toFixed(1) : "", r, "score");
    }
    if (pre && v.start > Date.now()) verdict(card, v.row, true);
    else {
      const box = el("section", null, card, "gc-verdict gc-none");
      const x = v.result;
      const line = el("div", null, box, "gc-pick");
      const a = el("div", null, line);
      el("span", x ? { best: "Our Best Pick", lean: "Our lean", pass: "We passed · model lean" }[v.row?.call] || "Our pregame pick" : "Our pick", a);
      el("b", x ? x.text : "None was saved for this game", a);
      if (x && x.price) { const o = el("div", null, line); el("span", "Kalshi odds", o); el("b", x.price, o); }
      if (MARK[x?.result]) el("b", MARK[x.result], line, "gc-res gc-res-" + x.result);
      if (x?.note) el("p", x.note, box, "gc-why");
    }
    if (v.href) Object.assign(el("a", "Full breakdown", el("div", null, card, "gc-foot")), { href: v.href });
    return card;
  }

  window.JLCard = { TIER, WHY, verdict, bets, draw, when, tint, star, isFav };
})();
