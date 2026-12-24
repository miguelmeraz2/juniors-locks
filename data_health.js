"use strict";
/* v0.21.39 Data checks on the Data status page: model/data_checks.py's results, one block per sport.
   Problems are listed first and open; everything that passed is folded away. */
(async () => {
  const host = document.querySelector("#data-checks");
  if (!host) return;
  const NAMES = { nfl: "NFL", nba: "NBA", cfb: "College football", cdl: "CDL", laliga: "La Liga", epl: "Premier League" };
  const STATE = { ok: "Passed", warn: "Needs a look", blocked: "Failed, no picks", none: "Not checked" };
  const el = (tag, text, parent, cls) => {
    const n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    if (parent) parent.append(n);
    return n;
  };
  const day = (v) => (v ? new Date(v.slice(0, 10) + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "unknown");
  const table = (rows, parent) => {
    const t = el("table", null, parent);
    for (const [cls, ...cells] of rows) {
      const tr = el("tr", null, t);
      cells.forEach((c, i) => el("td", c, tr, i === 0 && cls ? "dh-state dh-" + cls : ""));
    }
  };
  let d;
  try {
    const r = await fetch("model/data_health_results.json", { cache: "no-store" });
    if (!r.ok) throw Error();
    d = await r.json();
  } catch {
    host.textContent = "The data checks haven’t run yet.";
    return;
  }
  host.replaceChildren();
  const old = Date.now() - Date.parse(d.generated_at) > 3 * 36e5;
  el("p", "Checked " + new Date(d.generated_at).toLocaleString() + "." + (old ? " That is more than 3 hours ago, so these results may be out of date." : ""), host, "muted");
  for (const [key, s] of Object.entries(d.sports)) {
    const box = el("div", null, host, "dh-sport");
    const held = Object.entries(d.games).filter(([, g]) => g.sport === key && g.status === "blocked" && !(Date.parse(g.start) <= Date.now()));
    const props = Object.values((d.players || {})[key] || {});
    const head = el("h3", NAMES[key] || key, box);
    el("span", STATE[s.status], head, "dh-state dh-" + s.status);
    el("p", "Results through " + day(s.data_through) + (s.status === "blocked" ? ". " + s.reason : "."), box, "muted");
    const open = s.checks.filter((c) => c.status === "warn" || c.status === "blocked");
    if (open.length) table(open.map((c) => [c.status, STATE[c.status], c.name, c.detail]), box);
    if (held.length || props.length) {
      el("p", "No recommendation until this is fixed:", box, "dh-held");
      const ul = el("ul", null, box);
      for (const [, g] of held) el("li", g.game + ": " + g.reason, ul);
      for (const why of props) el("li", why, ul);
    }
    const rest = s.checks.filter((c) => c.status === "ok" || c.status === "none");
    const more = el("details", null, box);
    const passed = rest.filter((c) => c.status === "ok").length;
    el("summary", passed + (passed === 1 ? " check" : " checks") + " passed" + (rest.length > passed ? ", " + (rest.length - passed) + " not checked" : ""), more);
    table(rest.map((c) => [c.status, STATE[c.status], c.name, c.detail]), more);
  }
})();
