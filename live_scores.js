/* v0.21.30 Live scores: re-reads the scoreboard while games are on, so scores change without a reload.

   JLLive.watch({
     games: () => [{date, state, completed}]  what the page shows now (ESPN's kickoff time and state)
     fetch: (days) => Promise                 re-read these ESPN days (["2026-12-22"], Eastern time) and
                                              redraw; reject if the scores could not be read
     note:  element                           optional line saying when scores last updated
   }) -> { check() }

   Reads every 20 seconds while a game is live or due to start and the page is on screen. It waits
   longer after a failed read, and makes no requests when nothing is on. */
(function (root) {
  "use strict";
  const EVERY = 20e3; // between reads while a game is on
  const SLOW = 10 * 60e3; // for a game that should have ended long ago (suspended, or never updated)
  const MAX_WAIT = 5 * 60e3; // longest wait after repeated failures
  const RECENT = 12 * 36e5;
  const EARLY = 60e3; // start looking a minute before kickoff
  const TICK = 5e3;

  const ET = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });
  // ESPN files each game under its Eastern-time date.
  const espnDay = (iso) => {
    const p = Object.fromEntries(ET.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
    return p.year + "-" + p.month + "-" + p.day;
  };
  // Live, or its start time has come and it isn't over.
  function on(g, now) {
    if (!g || g.completed || g.state === "post") return false;
    const start = Date.parse(g.date);
    return Number.isFinite(start) && (g.state === "in" || start - EARLY <= now);
  }
  // {days, wait}: which days to re-read and how long to leave between reads. Null when nothing is on.
  function plan(games, now, fails) {
    const active = (games || []).filter((g) => on(g, now));
    if (!active.length) return null;
    const recent = active.some((g) => now - Date.parse(g.date) < RECENT);
    return {
      days: [...new Set(active.map((g) => espnDay(g.date)))].sort(),
      wait: recent ? Math.min(EVERY * 2 ** (fails || 0), MAX_WAIT) : SLOW,
    };
  }
  // Pages stay loaded in hidden frames when you switch tabs (shell.js); those don't need reads.
  function onScreen() {
    if (document.visibilityState === "hidden") return false;
    try {
      if (window.frameElement && window.frameElement.hidden) return false;
    } catch {}
    return true;
  }

  function watch(o) {
    let last = -Infinity, fails = 0, busy = false, good = null;
    const say = (p) => {
      if (!o.note) return;
      const at = good && good.toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" });
      const text = !p ? "" : fails ? "Live scores aren’t loading right now. Trying again" + (at ? " (last update " + at + ")." : ".") : at ? "Live scores · updated " + at : "";
      if (o.note.textContent !== text) o.note.textContent = text;
      o.note.hidden = !text;
    };
    async function check() {
      if (busy || !onScreen()) return;
      const p = plan(o.games(), Date.now(), fails);
      if (!p) return say(null);
      if (Date.now() - last < p.wait) return;
      busy = true;
      last = Date.now();
      try {
        await o.fetch(p.days);
        fails = 0;
        good = new Date();
      } catch {
        fails++;
      }
      busy = false;
      say(plan(o.games(), Date.now(), fails));
    }
    setInterval(check, TICK);
    document.addEventListener("visibilitychange", check);
    window.addEventListener("resize", check); // fires when a hidden frame is shown again
    check();
    return { check };
  }

  root.JLLive = { watch, plan, espnDay };
  if (typeof module !== "undefined") module.exports = root.JLLive;
})(typeof window !== "undefined" ? window : globalThis);
