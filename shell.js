"use strict";
// v0.21.5 home shell. One page with persistent sport tabs. Each section runs the
// existing page inside a frame that is kept alive, so switching tabs never loses
// your place (date, search, scroll, open cards). Routes live in the URL hash
// (#/nfl, #/nba/projections, #/cdl/ratings …), so Back/Forward and bookmarks work.
(function () {
  const SPORTS = [
    { id: "nfl", label: "NFL", key: "NFL", sections: [
      ["picks", "Games & picks", "slate.html?sport=NFL"],
      ["kalshi", "Kalshi picks & parlay", "kalshi_picks.html"],
      ["prices", "Kalshi prices", "kalshi_prices.html?sport=NFL"], // v0.21.38
      ["projections", "Player projections", "player_forecast.html?sport=NFL"],
    ] },
    { id: "nba", label: "NBA", key: "NBA", sections: [
      ["picks", "Games & picks", "slate.html?sport=NBA"],
      ["kalshi", "Kalshi picks & parlay", "nba_kalshi.html"],
      ["prices", "Kalshi prices", "kalshi_prices.html?sport=NBA"],
      ["projections", "Player projections", "player_forecast.html?sport=NBA"],
    ] },
    { id: "cfb", label: "NCAAF", key: "NCAAF", sections: [
      ["picks", "Games & picks", "slate.html?sport=NCAAF"],
      ["kalshi", "Kalshi picks & parlay", "cfb_picks.html"],
      ["prices", "Kalshi prices", "kalshi_prices.html?sport=NCAAF"],
    ] },
    { id: "cdl", label: "CDL", key: "CDL", sections: [
      ["picks", "Matches", "cdl.html#upcoming"],
      ["matchup", "Matchup", "cdl.html#matchup"],
      ["ratings", "Power ratings", "cdl.html#ratings"],
      ["results", "Results", "cdl.html#results"],
      ["parlay", "Bet Builder", "cdl.html#parlay"], // v0.21.18
      ["validation", "Validation", "cdl.html#validation"],
    ] },
    { id: "epl", label: "EPL", key: "EPL", sections: [ // v0.21.17
      ["picks", "Matches", "epl.html#matches"],
      ["ratings", "Power ratings", "epl.html#ratings"],
      ["results", "Results", "epl.html#results"],
      ["parlay", "Bet Builder", "epl.html#parlay"], // v0.21.18
      ["validation", "Validation", "epl.html#validation"],
    ] },
    { id: "laliga", label: "La Liga", key: "LALIGA", sections: [ // v0.21.16
      ["picks", "Matches", "laliga.html#matches"],
      ["ratings", "Power ratings", "laliga.html#ratings"],
      ["results", "Results", "laliga.html#results"],
      ["parlay", "Bet Builder", "laliga.html#parlay"], // v0.21.18
      ["validation", "Validation", "laliga.html#validation"],
    ] },
  ];
  // The home page is one page with five sections: the sub-tabs, and the bottom bar on phones, scroll to them.
  const TODAY = ["today", "Today", "today.html", [
    ["locks", "Today’s Locks", "today.html"],
    ["games", "Today’s Games", "today.html"],
    ["props", "Player Props", "today.html"],
    ["builder", "Bet Builder", "today.html"],
    ["record", "Model Performance", "today.html"],
  ]];
  const BOTTOM = { // short name and icon (24 by 24 line drawing) for each home section
    locks: ["Locks", "M7 11V8a5 5 0 0 1 10 0v3M5 11h14v10H5z"],
    games: ["Games", "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4"],
    props: ["Props", "M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M4 21a8 8 0 0 1 16 0"],
    builder: ["Builder", "M12 5v14M5 12h14"],
    record: ["Record", "M4 20h16M6 16v-4M11 16V6M16 16v-7"],
  };
  // Site-wide tools, in the menu at the top right. A tool with sections gets its own row of
  // sub-tabs. Old links to Reference data and Models open Data and Model performance.
  const UTIL = [
    ["data", "Data", "overview.html"],
    ["models", "Model performance", "performance.html", [
      ["performance", "Performance", "performance.html"],
      ["tracker", "Pick tracker", "tracker.html"], // v0.21.10
      ["players", "Player history", "explorer.html"],
    ]],
  ];
  const TOOLS = [TODAY, ...UTIL];
  const MOVED = { tracker: { util: "models", section: "tracker" }, references: { util: "data", section: null } };
  const LEGACY = { performance: "performance", models: "performance", players: "players" }; // old sport sections -> models tool
  const VERSION = "0.21.38"; // also added to frame URLs so an upgrade never shows cached pages
  const MAX_FRAMES = 12;
  const STORE = "jl-shell-v0217:sport";
  const byId = Object.fromEntries(SPORTS.map((s) => [s.id, s]));
  const byKey = Object.fromEntries(SPORTS.map((s) => [s.key, s]));
  const $ = (id) => document.getElementById(id);
  const frames = new Map(); // url -> iframe, insertion order = last use
  let current = null;

  function lastSport() {
    try {
      const s = localStorage.getItem(STORE);
      if (byId[s] || s === "today") return s;
    } catch {}
    return "today";
  }

  // "#/nba/projections?team=BOS" -> {sport:"nba", section:"projections", query:"team=BOS"}
  function parse(hash) {
    const raw = String(hash || "").replace(/^#\/?/, "");
    const [path, query = ""] = raw.split("?");
    const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
    if (!parts.length) return null;
    // v0.21.24: old bookmarks for tools that became sub-tabs (#/tracker, #/references).
    if (MOVED[parts[0]]) return { ...MOVED[parts[0]], query };
    const util = TOOLS.find((u) => u[0] === parts[0]);
    if (util) {
      const subs = util[3];
      return { util: util[0], section: subs ? (subs.some((s) => s[0] === parts[1]) ? parts[1] : subs[0][0]) : null, query };
    }
    const sport = byId[parts[0]];
    if (!sport) return null;
    // Old bookmarks such as #/nba/performance open the same page under Model performance.
    if (LEGACY[parts[1]] && !sport.sections.some((s) => s[0] === parts[1]) && !["cdl", "laliga", "epl"].includes(sport.id))
      return { util: "models", section: LEGACY[parts[1]], query: "sport=" + sport.key + (query ? "&" + query : "") };
    const section = sport.sections.find((s) => s[0] === parts[1]) ? parts[1] : "picks";
    return { sport: sport.id, section, query };
  }

  function hashFor(r) {
    const subs = r.util && utilOf(r.util)[3];
    const base = r.util
      ? "#/" + r.util + (subs && r.section && r.section !== subs[0][0] ? "/" + r.section : "")
      : "#/" + r.sport + (r.section && r.section !== "picks" ? "/" + r.section : "");
    return base + (r.query ? "?" + r.query : "");
  }

  const utilOf = (id) => TOOLS.find((u) => u[0] === id);
  function utilPage(r) {
    const u = utilOf(r.util);
    return u[3] ? (u[3].find((s) => s[0] === r.section) || u[3][0])[2] : u[2];
  }
  function label(r) {
    if (!r.util) return byId[r.sport].label + " · " + byId[r.sport].sections.find((s) => s[0] === r.section)[1];
    const u = utilOf(r.util);
    return u[1] + (u[3] ? " · " + (u[3].find((s) => s[0] === r.section) || u[3][0])[1] : "");
  }

  function frameUrl(r) {
    const base = r.util ? utilPage(r) : byId[r.sport].sections.find((s) => s[0] === r.section)[2];
    const u = new URL(base, location.href);
    // A sport tab fixes the sport; a site tool (Model performance) may preselect one.
    for (const [k, v] of new URLSearchParams(r.query)) if ((k !== "sport" || r.util) && k !== "v") u.searchParams.set(k, v);
    u.searchParams.set("v", VERSION);
    return u.pathname.split("/").pop() + u.search + u.hash;
  }

  function link(parent, href, text, active) {
    const a = document.createElement("a");
    a.href = href;
    a.textContent = text;
    if (active) a.setAttribute("aria-current", "page");
    parent.append(a);
    return a;
  }

  function drawNav(r) {
    const tabs = $("sport-tabs"), sub = $("sub-tabs"), util = $("util-links"), bottom = $("bottom-tabs");
    const home = r.util === "today";
    tabs.replaceChildren();
    link(tabs, "#/today", "Today", home);
    for (const s of SPORTS) link(tabs, "#/" + s.id, s.label, r.sport === s.id).dataset.sport = s.id;
    const on = tabs.querySelector("[aria-current]");
    if (on) tabs.scrollLeft = on.offsetLeft - (tabs.clientWidth - on.offsetWidth) / 2; // keep the chosen sport in view on a phone
    util.replaceChildren();
    for (const [id, label, , subs] of UTIL) {
      if (!subs) link(util, "#/" + id, label, r.util === id);
      else for (const [section, name] of subs) link(util, hashFor({ util: id, section }), section === subs[0][0] ? label : name, r.util === id && r.section === section);
    }
    sub.replaceChildren();
    sub.classList.toggle("home", home);
    if (r.sport)
      for (const [id, label] of byId[r.sport].sections)
        link(sub, hashFor({ sport: r.sport, section: id }), label, r.section === id).dataset.section = id;
    const subs = r.util && utilOf(r.util)[3];
    if (subs)
      for (const [id, label] of subs)
        link(sub, hashFor({ util: r.util, section: id }), label, r.section === id).dataset.section = id;
    bottom.replaceChildren();
    for (const [id, [name, path]] of Object.entries(BOTTOM)) {
      const a = link(bottom, hashFor({ util: "today", section: id }), "", home && r.section === id);
      a.dataset.section = id;
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS("http://www.w3.org/2000/svg", "path");
      svg.setAttribute("viewBox", "0 0 24 24");
      svg.setAttribute("aria-hidden", "true");
      p.setAttribute("d", path);
      svg.append(p);
      a.append(svg, name);
    }
  }
  // Scroll the home page to a section. It asks for the section itself once it has loaded.
  function goHome(section) {
    try { frames.get(frameUrl({ util: "today", section, query: "" }))?.contentWindow.JLToday?.open(section); } catch {}
  }

  function show(r) {
    const url = frameUrl(r);
    let f = frames.get(url);
    if (f) frames.delete(url);
    else {
      f = document.createElement("iframe");
      f.src = url; // set before insertion so the first load adds no history entry
      f.title = document.title;
      $("frames").append(f);
    }
    frames.set(url, f);
    for (const [u, x] of frames) x.hidden = u !== url;
    while (frames.size > MAX_FRAMES) {
      const [oldest, x] = frames.entries().next().value;
      if (oldest === url) break;
      x.remove();
      frames.delete(oldest);
    }
    return f;
  }

  function route() {
    let r = parse(location.hash);
    if (!r) {
      const legacy = byKey[new URLSearchParams(location.search).get("sport")];
      const start = legacy ? legacy.id : lastSport();
      r = start === "today" ? { util: "today", section: "locks", query: "" } : { sport: start, section: "picks", query: "" };
      history.replaceState(null, "", location.pathname + hashFor(r));
    }
    current = r;
    const tab = r.sport || (r.util === "today" ? "today" : null);
    if (tab) try { localStorage.setItem(STORE, tab); } catch {}
    const name = label(r);
    document.title = "Junior’s Locks | " + name;
    drawNav(r);
    show(r).title = name;
    if (r.util === "today") goHome(r.section);
  }

  // Map a link clicked inside a section page to a shell route.
  function toRoute(href) {
    let u;
    try { u = new URL(href, location.href); } catch { return null; }
    if (u.origin !== location.origin) return null;
    const file = u.pathname.split("/").pop() || "index.html";
    const q = new URLSearchParams(u.search);
    const sp = byKey[q.get("sport")];
    q.delete("sport");
    q.delete("v");
    const query = q.toString();
    const here = current && current.sport && !["cdl", "laliga", "epl"].includes(current.sport) ? current.sport : "nfl";
    switch (file) {
      case "index.html":
        return parse(u.hash) || { sport: sp ? sp.id : here, section: "picks", query: "" };
      case "today.html":
        return { util: "today", section: (TODAY[3].find((s) => s[0] === u.hash.slice(1)) || TODAY[3][0])[0], query: "" };
      case "slate.html":
        return { sport: sp ? sp.id : here, section: "picks", query };
      case "cdl.html": {
        const v = u.hash.slice(1);
        return { sport: "cdl", section: v === "upcoming" || !byId.cdl.sections.some((s) => s[0] === v) ? "picks" : v, query: "" };
      }
      case "laliga.html":
      case "epl.html": {
        const lg = file === "epl.html" ? "epl" : "laliga";
        const v = u.hash.slice(1);
        return { sport: lg, section: v === "matches" || !byId[lg].sections.some((s) => s[0] === v) ? "picks" : v, query: "" };
      }
      case "player_forecast.html": {
        const s = sp && sp.id !== "cfb" ? sp.id : "nba";
        return { sport: s, section: "projections", query };
      }
      case "explorer.html":
      case "research.html":
      case "performance.html": {
        const k = sp && !["cdl", "laliga", "epl"].includes(sp.id) ? sp.key : null;
        const section = { "explorer.html": "players", "research.html": "performance", "performance.html": "performance" }[file];
        return { util: "models", section, query: (k ? "sport=" + k : "") + (k && query ? "&" : "") + query };
      }
      case "kalshi_picks.html":
        return { sport: "nfl", section: "kalshi", query: "" };
      case "cfb_picks.html":
        return { sport: "cfb", section: "kalshi", query: "" };
      case "nba_kalshi.html":
        return { sport: "nba", section: "kalshi", query: "" };
      case "overview.html":
      case "references.html":
        return { util: "data", section: null, query: "" };
      case "tracker.html":
        return { util: "models", section: "tracker", query: "" };
      default:
        return null;
    }
  }

  window.JLShell = {
    version: VERSION,
    // Called by embed.js when a link inside a section is clicked. Returns true if handled.
    open(href) {
      const r = toRoute(href);
      if (!r || (r.sport && !byId[r.sport].sections.some((s) => s[0] === r.section))) return false;
      const h = hashFor(r);
      if (h === location.hash) return true;
      location.hash = h;
      return true;
    },
    route: () => current && { ...current },
    // today.js: the section now on screen, after the reader scrolled there.
    seen(section) {
      if (!current || current.util !== "today" || current.section === section) return;
      current = { util: "today", section, query: "" };
      history.replaceState(null, "", location.pathname + hashFor(current));
      for (const a of document.querySelectorAll("#sub-tabs a, #bottom-tabs a"))
        a.dataset.section === section ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
    },
  };

  // The link you are already on: scroll back to that section.
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a");
    if (a && a.getAttribute("href") === location.hash && current?.util === "today") goHome(current.section);
  });

  // The menu: site tools, bankroll and light or dark. A click inside a page counts as a click elsewhere.
  function openMenu(open) {
    $("menu").hidden = !open;
    $("menu-btn").setAttribute("aria-expanded", String(open));
    if (open) $("bank").value = bankroll();
  }
  $("menu-btn").onclick = () => openMenu($("menu").hidden);
  $("util-links").onclick = (e) => { if (e.target.closest("a")) openMenu(false); };
  document.addEventListener("click", (e) => { if (!e.target.closest("#menu, #menu-btn")) openMenu(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("menu").hidden) { openMenu(false); $("menu-btn").focus(); } });
  window.addEventListener("blur", () => { if (document.activeElement?.tagName === "IFRAME") openMenu(false); });

  // Bankroll: the same saved amount extras.js reads for bet sizes.
  function bankroll() {
    try { return +localStorage.getItem("jl-bankroll-v1") || 100; } catch { return 100; }
  }
  $("bank-form").onsubmit = (e) => {
    e.preventDefault();
    const v = Math.round(+$("bank").value * 100) / 100;
    let ok = v > 0;
    if (ok) try { localStorage.setItem("jl-bankroll-v1", String(v)); } catch { ok = false; }
    for (const f of ok ? frames.values() : [])
      try { f.contentWindow.JLExtras?.setBankroll(v); } catch {} // update pages that are already open
    $("bank-note").textContent = ok ? "Saved. Bet sizes now use $" + v.toLocaleString() + "." : "Type an amount above 0.";
  };

  // Light/dark toggle (theme.js). Frames share localStorage; also update them directly.
  function drawTheme() {
    const t = window.JLTheme ? JLTheme.current() : "dark", b = $("theme-toggle");
    b.textContent = t === "dark" ? "☀ Light mode" : "☾ Dark mode";
    b.setAttribute("aria-label", "Switch to " + (t === "dark" ? "light" : "dark") + " mode");
    for (const f of frames.values())
      try { if (f.contentDocument) f.contentDocument.documentElement.dataset.theme = t; } catch {}
  }
  $("theme-toggle").onclick = () => { if (window.JLTheme) JLTheme.toggle(); drawTheme(); };
  window.addEventListener("storage", (e) => { if (e.key === "jl-theme") drawTheme(); });
  drawTheme();
  window.addEventListener("hashchange", route);
  route();
})();
