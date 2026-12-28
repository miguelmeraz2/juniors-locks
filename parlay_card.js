"use strict";
/* v0.21.54 The parlay of the day card: one look on Today and on every sport's page.
   Nothing is worked out here. The parlay comes from the results files (model/parlay.py picks the legs)
   and its Lean or Pass from recommend.js.

   window.JLParlayCard.draw(root, {
     title, sport            "NFL parlay of the day", and its name in recommend.js ("nfl")
     parlay, none            the parlay from the file, or the sentence shown when there isn't one
     warn: [text]            shown above the legs (below standard, old prices)
     notes: [text]           shown under the legs
     marks: ["hit", ...]     each leg's result once its game is over
     name(leg, i), state(leg, i)   replace a leg's label, or its time ("Live", "Final")
     more: {href, text, go}  a link in the card's last line; go() opens a view of the same page
   }) */
(function () {
  const MARK = { hit: "✓", miss: "✗" },
    SAID = { hit: "right", miss: "wrong" };
  const pct = (x) => Math.round(x * 100) + "%";
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  const american = (q) => window.JLRecommend.american(q);
  const localDay = (t) => new Date(t).toLocaleDateString("en-CA");
  // Kalshi's "occurs" is the expected end of a game, about 3 hours after its start.
  const startOf = (l) => Date.parse(l.starts || "") || Date.parse(l.occurs || "") - 3 * 36e5;
  function when(l) {
    const t = startOf(l);
    if (!Number.isFinite(t)) return "";
    const time = new Date(t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    return localDay(t) === localDay(Date.now()) ? time : new Date(t).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) + ", " + time;
  }
  const safe = (url) => (/^https:\/\/kalshi\.com\//.test(url || "") ? url : null);
  function text(o) {
    const p = o.parlay;
    return [o.title + ", pays about " + p.payout_multiple.toFixed(2) + "x on Kalshi"]
      .concat(p.legs.map((l, i) => i + 1 + ". " + l.label + " (" + l.game + ") " + american(l.ask) + (safe(l.url) ? " " + l.url : "")), "Our chance that every leg hits: " + pct(p.combined_model_prob) + ". Not guaranteed.")
      .join("\n");
  }
  function copy(t, done) {
    const fallback = () => {
      const box = el("textarea", t, document.body);
      box.select();
      try {
        if (document.execCommand("copy")) done();
      } finally {
        box.remove();
      }
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done, fallback);
    else fallback();
  }
  function link(parent, more) {
    if (!more) return;
    const a = el("a", more.text, parent, "pc-more");
    a.href = more.href;
    // Inside the home page the shell has already opened the tab (embed.js); on its own the page switches views.
    if (more.go) a.onclick = (e) => { if (!e.defaultPrevented) { e.preventDefault(); more.go(); } };
  }

  function draw(root, o) {
    root.replaceChildren();
    const p = o.parlay,
      card = el("section", null, root, "pc");
    card.setAttribute("aria-label", o.title);
    const head = el("div", null, card, "pc-head");
    el("h2", o.title, head);
    if (!p || !p.legs || !p.legs.length) {
      el("p", o.none, card, "pc-note");
      link(el("div", null, card, "pc-foot"), o.more);
      return card;
    }
    const marks = p.legs.map((l, i) => (o.marks && o.marks[i]) || "");
    const result = marks.includes("miss") ? "miss" : marks.every((m) => m === "hit") ? "hit" : "";
    const mark = (parent, m) => el("span", MARK[m], parent, "pc-mark pc-" + m).setAttribute("aria-label", SAID[m]);
    const sum = el("div", null, head, "pc-sum");
    el("b", american(p.price_product), sum);
    el("span", "pays about " + p.payout_multiple.toFixed(1) + "x", sum);
    if (result) mark(sum, result);
    for (const w of o.warn || []) el("p", w, card, "pc-warn");
    if (p.same_game) el("p", "Only one game is left, so every leg is from it. The legs move together, so the chance is rough. Check Kalshi’s own combo price.", card, "pc-warn");
    const ol = el("ol", null, card, "pc-legs");
    p.legs.forEach((l, i) => {
      const li = el("li", null, ol);
      const what = el("div", null, li);
      el("b", (o.name && o.name(l, i)) || l.label, what);
      if (marks[i]) mark(what, marks[i]);
      el("small", [l.game_names || l.game, (o.state && o.state(l, i)) || when(l), "our chance " + pct(l.model_prob)].filter(Boolean).join(" · "), what);
      const odds = el(safe(l.url) ? "a" : "span", american(l.ask) + (safe(l.url) ? " ↗" : ""), li, "pc-odds");
      if (safe(l.url)) Object.assign(odds, { href: l.url, target: "_blank", rel: "noopener noreferrer", title: "Open on Kalshi" });
    });
    const call = el("p", null, card, "pc-call");
    const R = window.JLRecommend;
    R.ready().then(() => {
      const c = !result && R.parlay(o.sport);
      if (c) {
        R.draw(call, c, "tag");
        call.append(" " + c.reason);
      } else call.remove();
    });
    for (const n of ["Our chance that " + (p.legs.length === 2 ? "both" : "all " + p.legs.length) + " legs hit: " + pct(p.combined_model_prob) + ".", ...(o.notes || [])]) el("p", n, card, "pc-note");
    const foot = el("div", null, card, "pc-foot");
    const b = el("button", "Copy parlay", foot);
    b.type = "button";
    b.onclick = () => copy(text(o), () => { b.textContent = "Copied"; });
    link(foot, o.more);
    return card;
  }

  // The usual way a page fills its card: d is the results file (null when it can't be read).
  function fromFile(root, d, o) {
    const at = d && Date.parse(d.kalshi_retrieved_at || d.generated_at),
      hours = (Date.now() - at) / 36e5;
    const warn = d && hours > 6 ? ["Kalshi prices are " + Math.round(hours) + " hours old. Check them before betting."] : [];
    return draw(root, Object.assign({ warn, parlay: d && d.parlay, none: d ? d.parlay_note || "No parlay right now. No set of bets pays about 2x within our rules." : "The parlay can’t be loaded right now. Try again in a minute." }, o));
  }
  // Soccer and CDL: their parlays are in the same file as Today's.
  function section(root, sport, title, more) {
    return fetch("model/mixed_picks_results.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null)
      .then((d) => {
        const s = d && d.sections && d.sections[sport];
        return fromFile(root, d && Object.assign({ kalshi_retrieved_at: d.kalshi_retrieved_at }, s || { parlay: null }), { title, sport, more });
      });
  }
  window.JLParlayCard = { draw, fromFile, section };
})();
