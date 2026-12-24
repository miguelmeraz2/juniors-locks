"use strict";
/* Refresh history on the Data status page. v0.21.44: every engine shows how recent its data is,
   what it projects (when that is a later week), and the real reason when it fails. */
(async () => {
  const host = document.querySelector("#refresh-history");
  const when = (v) => (v ? new Date(v).toLocaleString() : "—");
  // "2026-12-23", "2026 week 15", or a full time, which is shown in the reader's timezone.
  const cutoff = (v) => (!v ? "—" : /T\d/.test(v) ? when(v) : v);
  try {
    const r = await fetch("model/refresh_status.json", { cache: "no-store" });
    if (!r.ok) return;
    const jobs = Object.entries((await r.json()).jobs || {});
    host.replaceChildren();
    const table = document.createElement("table");
    table.style.width = "100%";
    const row = (vals, tag = "td") => {
      const tr = document.createElement("tr");
      for (const v of vals) {
        const c = document.createElement(tag);
        c.textContent = v;
        tr.append(c);
      }
      table.append(tr);
    };
    const last = (c) => (Array.isArray(c) && c.length ? c[c.length - 1].latest_date || (c[c.length - 1].latest_week ? c[c.length - 1].season + " week " + c[c.length - 1].latest_week : null) : null);
    row(["Engine", "Last attempt", "Status", "Last success", "Data through", "Projects", "Problem"], "th");
    for (const [name, v] of jobs) {
      const s = v.summary || {};
      row([name, when(v.attempted_at), v.state, when(v.last_success), cutoff(s.data_through || last(s.coverage)), s.projects || "—", v.error || "—"]);
    }
    host.append(table);
  } catch {
    host.textContent = "Refresh status unavailable.";
  }
})();
