"use strict";
/* v0.21.32 The main pick and its "Take it" / "Skip it" call.
   Main pick: the bet to make on a game, priced from −150 to +150. It is our pick to win when that costs
   40¢ to 60¢, otherwise the same team on the spread closest to −150. For NFL, NBA and college football
   model/game_results.py chooses it, saves it before kickoff and grades it.
   Confidence: the chance our OWN model gives that bet. No market price goes into it. The cutoffs and how
   past picks did come from model/confidence.json (model/confidence.py explains them).

   window.JLConfidence:
     ready()                Promise, resolves once confidence.json (and, for soccer, the tracker's record) is read
     inRange(price)         true from −150 to +150
     mainPick(sport, pred)  NFL, NBA, NCAAF: pred = JLPrediction.forSlate()
     mainSoccer(u, n)       u = the match in the results file, n = JLSoccerLines.numbers(u)
     mainCdl(pk)            pk = JLCdlPick.ourPick()
       -> {label, market: "winner"|"spread", chance, price, call: "take"|"skip", confidence, cutoff, reason},
          or null when nothing from −150 to +150 is for sale
          chance = the chance the price implies or the card shows; price = Kalshi's, null when it has none
     waiting(sport, pred), waitingSoccer(u, n), waitingCdl(pk)
       -> the same call fields for a game with no main pick (always "skip", and why), or null with no pick
     callForPick(sport, pred), callForSoccer(u, n), callForCdl(pk)
       -> {call, confidence, cutoff, reason} for our pick to win at any price, or null
     drawCall(parent, call, how)   the label, meter and reason; how = true for only the label (a table row),
                                   "line" for the label, a small meter and the percent on one line */
(function () {
  const LOW = 0.4, HIGH = 0.6; // +150 and −150; same as model/game_results.py and tracker.py
  const LABEL = { take: "Take it", skip: "Skip it" };
  const NAME = { NFL: "NFL", NBA: "NBA", NCAAF: "college football", CDL: "CDL", SOCCER: "soccer" };
  let conf = null,
    locks = new Map(), // soccer match -> the pick the tracker recorded for it (one per match, on the last day)
    loading = null;
  const fin = (x) => typeof x === "number" && Number.isFinite(x);
  const whole = (x) => Math.round(x * 100); // the call uses the same whole percent the card shows
  const pct = (x) => whole(x) + "%";

  function ready() {
    if (!loading)
      loading = fetch("model/confidence.json", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => (conf = d && d.schema_version === 3 ? d : null))
        .catch(() => null)
        .then(() => window.JLSoccerLines && fetch("model/tracker_results.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).then(setLocks).catch(() => null));
    return loading;
  }

  function setLocks(d) {
    locks = new Map(((d && d.ledger) || []).filter((x) => x.category === "model_pick" && x.match).map((x) => [x.match, x]));
  }

  // own: our model's chance for the picked side. leansAway: our model likes another result more.
  function decide(sport, own, leansAway) {
    const s = conf && conf.sports[sport];
    if (!s) return null;
    const cutoff = s.take_at;
    const out = (call, reason) => ({ call, confidence: fin(own) ? own : null, cutoff, reason });
    if (!fin(own)) return out("skip", "We don’t have enough data of our own on this game.");
    if (leansAway) return out("skip", "Our own data leans the other way.");
    if (cutoff == null || whole(own) < whole(cutoff)) return out("skip", cutoff == null ? "Our data hasn’t been reliable enough here." : "We only take " + NAME[sport] + " picks at " + pct(cutoff) + " or higher.");
    return out("take", "Past picks this strong hit " + Math.round((100 * s.take.hits) / s.take.picks) + "% of the time. Check the price first.");
  }

  function callForPick(sport, p) {
    if (!p || p.even) return null;
    return decide(sport, p.own, fin(p.own) && p.own < 0.5);
  }
  function callForSoccer(u, n) {
    if (!u || !n || u.started) return null;
    const m = u.model || {},
      own = m[n.pick.who];
    return decide("SOCCER", own, Math.max(m.home, m.draw, m.away) > own);
  }
  function callForCdl(pk) {
    if (!pk || pk.even) return null;
    return decide("CDL", pk.own, fin(pk.own) && pk.own < 0.5);
  }

  // ------------------------------------------------------------ the main pick, −150 to +150
  const inRange = (price) => fin(price) && price >= LOW - 1e-9 && price <= HIGH + 1e-9;
  const dash = (x) => (x > 0 ? "+" : "−") + Math.abs(x);
  function decideMain(sport, own, bet, leansAway) {
    const s = conf && conf.main[sport];
    if (!s) return null;
    const cutoff = conf.main_at,
      hit = Math.round((100 * s.take.hits) / s.take.picks);
    const out = (call, reason) => Object.assign({}, bet, { call, confidence: fin(own) ? own : null, cutoff, reason });
    if (!fin(own)) return out("skip", "We don’t have enough data of our own on this game.");
    if (fin(bet.now) && bet.now > HIGH + 1e-9) return out("skip", "The price has moved past −150 since we picked it.");
    if (leansAway == null ? bet.market === "winner" && own < 0.5 : leansAway) return out("skip", "Our own data leans the other way.");
    if (whole(own) < whole(cutoff)) return out("skip", (bet.price == null ? "We want " : "At this price we want ") + pct(cutoff) + " or higher from our own data.");
    if (s.take.picks < conf.main_min) return out("skip", "Our numbers like it, but we don’t have enough past " + NAME[sport] + " results at these prices yet.");
    if (!s.proven) return out("skip", "Our numbers like it, but " + NAME[sport] + " picks like this have only hit " + hit + "%.");
    return out("take", "Past picks like this hit " + hit + "%. A −150 bet needs 60% to break even.");
  }
  function mainPick(sport, p) {
    if (!p || p.even) return null;
    const m = p.main;
    if (m) {
      const name = (m.side === "home") === p.homeFav ? p.favName : p.other;
      const label = m.market === "winner" ? name + " to win" : name + " " + dash(m.line);
      return decideMain(sport, m.own, { label, market: m.market, chance: m.market === "winner" ? p.prob : (m.ask + m.bid) / 2, price: m.ask, now: m.ask_now });
    }
    // Not saved yet (no Kalshi price): a close game's winner is already in the range by our own chance.
    return inRange(p.prob) ? decideMain(sport, p.own, { label: p.favName + " to win", market: "winner", chance: p.prob, price: null }) : null;
  }
  const kalshi = (u, label) => (u.markets || []).find((r) => r.label === label && r.ask != null && r.bid != null) || null;
  const topped = (m, who) => Math.max(m.home, m.draw, m.away) > m[who]; // our goals model likes another result more
  // Recorded by the tracker: that bet and its price stay on the card, as they are what gets graded.
  function lockedSoccer(u, n, lock) {
    if (!inRange(+lock.ask)) return null;
    const by2 = / wins by 2\+$/.test(lock.label),
      who = lock.label === "Draw" ? "draw" : lock.label.replace(/ wins( by 2\+)?$/, "") === u.home_short ? "home" : "away",
      name = who === "home" ? u.home_short : u.away_short,
      now = kalshi(u, lock.label);
    const bet = { label: who === "draw" ? "Draw" : name + (by2 ? " −1.5" : " to win"), market: by2 ? "spread" : "winner", chance: by2 ? +lock.model_prob : n[who], price: +lock.ask, now: now ? +now.ask : null };
    return decideMain("SOCCER", by2 ? (u.model[who + "_by"] || {})["2"] : u.model[who], bet, !by2 && topped(u.model, who));
  }
  function mainSoccer(u, n) {
    if (!u || !n || u.started) return null;
    const lock = locks.get(u.event_ticker);
    if (lock) return lockedSoccer(u, n, lock);
    const m = u.model || {},
      who = n.pick.who,
      win = kalshi(u, who === "draw" ? "Draw" : n.pick.name + " wins");
    if (win ? inRange(+win.ask) : inRange(n.pick.prob))
      return decideMain("SOCCER", m[who], { label: who === "draw" ? "Draw" : n.pick.name + " to win", market: "winner", chance: n.pick.prob, price: win ? +win.ask : null }, topped(m, who));
    const by2 = who !== "draw" && win && win.ask > HIGH && kalshi(u, n.pick.name + " wins by 2+");
    if (!by2 || !inRange(+by2.ask)) return null;
    return decideMain("SOCCER", (m[who + "_by"] || {})["2"], { label: n.pick.name + " −1.5", market: "spread", chance: (+by2.ask + +by2.bid) / 2, price: +by2.ask }, false);
  }
  // CDL: Kalshi only sells the winner, so a big favorite has nothing in the range.
  function mainCdl(pk) {
    if (!pk || pk.even || !inRange(pk.pFav)) return null;
    return decideMain("CDL", pk.own, { label: pk.fav + " to win", market: "winner", chance: pk.pFav, price: pk.kalshi ? pk.pFav : null });
  }
  function hold(own, reason) {
    return { call: "skip", confidence: fin(own) ? own : null, cutoff: null, reason };
  }
  const COSTS = "To win costs more than −150, and ";
  function waiting(sport, p) {
    if (!conf || !p || p.even) return null;
    return hold(p.own, p.source === "model" ? "No price yet. We pick a bet from −150 to +150 once Kalshi posts one." : COSTS + "no spread from −150 to +150 is posted yet.");
  }
  function waitingSoccer(u, n) {
    if (!conf || !u || !n || u.started) return null;
    return hold((u.model || {})[n.pick.who], n.pick.prob < LOW ? "No result here is likely enough for a bet from −150 to +150." : COSTS + "no spread from −150 to +150 is posted yet.");
  }
  function waitingCdl(pk) {
    if (!conf || !pk || pk.even) return null;
    return hold(pk.own, COSTS + "Kalshi doesn’t sell map spreads.");
  }

  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function drawCall(parent, c, how) {
    if (!c) return null;
    if (how === "line") {
      const row = el("span", null, parent, "call-line");
      el("span", LABEL[c.call], row, "call-tag call-" + c.call);
      if (c.confidence != null) {
        el("span", null, el("span", null, row, "call-meter call-" + c.call)).style.width = pct(c.confidence);
        el("b", pct(c.confidence), row);
      }
      row.title = c.reason;
      return row;
    }
    if (how) return el("span", LABEL[c.call], parent, "call-tag call-" + c.call);
    const box = el("div", null, parent, "call");
    const top = el("div", null, box, "call-top");
    el("span", LABEL[c.call], top, "call-tag call-" + c.call);
    if (c.confidence != null) {
      el("span", "Our confidence " + pct(c.confidence), top, "call-conf");
      const meter = el("div", null, box, "call-meter call-" + c.call);
      el("span", null, meter).style.width = pct(c.confidence);
      if (c.cutoff != null) el("i", null, meter).style.left = pct(c.cutoff); // where Take it starts
    }
    el("div", c.reason, box, "call-why");
    return box;
  }

  window.JLConfidence = { ready, inRange, mainPick, mainSoccer, mainCdl, waiting, waitingSoccer, waitingCdl, callForPick, callForSoccer, callForCdl, drawCall };
})();
