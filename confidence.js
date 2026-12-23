"use strict";
/* v0.21.30 "Take it" / "Skip it" on every winner pick.
   The confidence is the chance our OWN model gives the side we picked. No market price goes into
   it. Cutoffs per sport and how past picks did come from model/confidence.json, written by
   model/confidence.py, which explains where they come from.

   window.JLConfidence:
     ready()                    Promise, resolves once confidence.json is read
     callForPick(sport, pred)   NFL, NBA, NCAAF: pred = JLPrediction.forSlate()
     callForSoccer(u, n)        u = the match in the results file, n = JLSoccerLines.numbers(u)
     callForCdl(pk)             pk = ourPick() on the CDL page
       -> {call: "take"|"skip", confidence: 0..1 or null, cutoff, reason}, or null when there is no pick
     drawCall(parent, call, short)   the label, meter and reason; short = only the label, for a table row */
(function () {
  const LABEL = { take: "Take it", skip: "Skip it" };
  const NAME = { NFL: "NFL", NBA: "NBA", NCAAF: "college football", CDL: "CDL", SOCCER: "soccer" };
  let conf = null,
    loading = null;
  const fin = (x) => typeof x === "number" && Number.isFinite(x);
  const whole = (x) => Math.round(x * 100); // the call uses the same whole percent the card shows
  const pct = (x) => whole(x) + "%";

  function ready() {
    if (!loading)
      loading = fetch("model/confidence.json", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => (conf = d && d.schema_version === 2 ? d : null))
        .catch(() => null);
    return loading;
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

  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function drawCall(parent, c, short) {
    if (!c) return null;
    if (short) return el("span", LABEL[c.call], parent, "call-tag call-" + c.call);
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

  window.JLConfidence = { ready, callForPick, callForSoccer, callForCdl, drawCall };
})();
