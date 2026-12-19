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
      ["projections", "Player projections", "player_forecast.html?sport=NFL"],
      ["players", "Player history", "explorer.html?sport=NFL"],
      ["models", "Models", "research.html?sport=NFL"],
      ["performance", "Performance", "performance.html?sport=NFL"],
    ] },
    { id: "nba", label: "NBA", key: "NBA", sections: [
      ["picks", "Games & picks", "slate.html?sport=NBA"],
      ["kalshi", "Kalshi picks & parlay", "nba_kalshi.html"],
      ["projections", "Player projections", "player_forecast.html?sport=NBA"],
      ["players", "Player history", "explorer.html?sport=NBA"],
      ["models", "Models", "research.html?sport=NBA"],
      ["performance", "Performance", "performance.html?sport=NBA"],
    ] },
    { id: "cfb", label: "College football", key: "NCAAF", sections: [
      ["picks", "Games & picks", "slate.html?sport=NCAAF"],
      ["kalshi", "Kalshi picks & parlay", "cfb_picks.html"],
      ["players", "Player history", "explorer.html?sport=NCAAF"],
      ["models", "Models", "research.html?sport=NCAAF"],
      ["performance", "Performance", "performance.html?sport=NCAAF"],
    ] },
    { id: "cdl", label: "CDL", key: "CDL", sections: [
      ["picks", "Matches", "cdl.html#upcoming"],
      ["matchup", "Matchup", "cdl.html#matchup"],
      ["ratings", "Power ratings", "cdl.html#ratings"],
      ["results", "Results", "cdl.html#results"],
      ["validation", "Validation", "cdl.html#validation"],
    ] },
    { id: "laliga", label: "La Liga", key: "LALIGA", sections: [ // v0.21.16
      ["picks", "Matches", "laliga.html#matches"],
      ["ratings", "Power ratings", "laliga.html#ratings"],
      ["results", "Results", "laliga.html#results"],
      ["validation", "Validation", "laliga.html#validation"],
    ] },
    { id: "epl", label: "EPL", key: "EPL", sections: [ // v0.21.17
      ["picks", "Matches", "epl.html#matches"],
      ["ratings", "Power ratings", "epl.html#ratings"],
      ["results", "Results", "epl.html#results"],
      ["validation", "Validation", "epl.html#validation"],
    ] },
  ];
  const UTIL = [
    ["data", "Data status", "overview.html"],
    ["references", "Reference data", "references.html"],
    ["tracker", "Pick tracker", "tracker.html"], // v0.21.10
  ];
  const VERSION = "0.21.17"; // also added to frame URLs so an upgrade never shows cached pages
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
      if (byId[s]) return s;
    } catch {}
    return "nfl";
  }

  // "#/nba/projections?team=BOS" -> {sport:"nba", section:"projections", query:"team=BOS"}
  function parse(hash) {
    const raw = String(hash || "").replace(/^#\/?/, "");
    const [path, query = ""] = raw.split("?");
    const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
    if (!parts.length) return null;
    const util = UTIL.find((u) => u[0] === parts[0]);
    if (util) return { util: util[0], query };
    const sport = byId[parts[0]];
    if (!sport) return null;
    const section = sport.sections.find((s) => s[0] === parts[1]) ? parts[1] : "picks";
    return { sport: sport.id, section, query };
  }

  function hashFor(r) {
    const base = r.util ? "#/" + r.util : "#/" + r.sport + (r.section && r.section !== "picks" ? "/" + r.section : "");
    return base + (r.query ? "?" + r.query : "");
  }

  function frameUrl(r) {
    const base = r.util
      ? UTIL.find((u) => u[0] === r.util)[2]
      : byId[r.sport].sections.find((s) => s[0] === r.section)[2];
    const u = new URL(base, location.href);
    for (const [k, v] of new URLSearchParams(r.query)) if (k !== "sport" && k !== "v") u.searchParams.set(k, v);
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
    const tabs = $("sport-tabs"), sub = $("sub-tabs"), util = $("util-links");
    tabs.replaceChildren();
    for (const s of SPORTS) link(tabs, "#/" + s.id, s.label, r.sport === s.id).dataset.sport = s.id;
    util.replaceChildren();
    for (const [id, label] of UTIL) link(util, "#/" + id, label, r.util === id);
    sub.replaceChildren();
    if (r.sport)
      for (const [id, label] of byId[r.sport].sections)
        link(sub, hashFor({ sport: r.sport, section: id }), label, r.section === id).dataset.section = id;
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
      r = { sport: legacy ? legacy.id : lastSport(), section: "picks", query: "" };
      history.replaceState(null, "", location.pathname + hashFor(r));
    }
    current = r;
    if (r.sport) try { localStorage.setItem(STORE, r.sport); } catch {}
    const label = r.util
      ? UTIL.find((u) => u[0] === r.util)[1]
      : byId[r.sport].label + " · " + byId[r.sport].sections.find((s) => s[0] === r.section)[1];
    document.title = "Junior’s Locks | " + label;
    drawNav(r);
    show(r).title = label;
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
        return { sport: sp ? sp.id : here, section: "players", query };
      case "research.html":
        return { sport: sp ? sp.id : here, section: "models", query };
      case "performance.html":
        return { sport: sp ? sp.id : here, section: "performance", query };
      case "kalshi_picks.html":
      case "cfb_picks.html":
        return { sport: "cfb", section: "kalshi", query: "" };
        return { sport: "nfl", section: "kalshi", query: "" };
      case "nba_kalshi.html":
        return { sport: "nba", section: "kalshi", query: "" };
      case "overview.html":
        return { util: "data", query: "" };
      case "references.html":
        return { util: "references", query: "" };
      case "tracker.html":
        return { util: "tracker", query: "" };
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
  };

  // Light/dark toggle (theme.js). Frames share localStorage; also update them directly.
  function drawTheme() {
    const t = window.JLTheme ? JLTheme.current() : "light", b = $("theme-toggle");
    b.textContent = t === "dark" ? "☀ Light mode" : "☾ Dark mode";
    b.setAttribute("aria-label", "Switch to " + (t === "dark" ? "light" : "dark") + " mode");
    for (const f of frames.values())
      try { if (f.contentDocument) f.contentDocument.documentElement.dataset.theme = t; } catch {}
  }
  $("theme-toggle").onclick = () => { if (window.JLTheme) JLTheme.toggle(); drawTheme(); };
  if (window.matchMedia) window.matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => setTimeout(drawTheme));
  window.addEventListener("storage", (e) => { if (e.key === "jl-theme") drawTheme(); });
  drawTheme();
  window.addEventListener("hashchange", route);
  route();
})();
