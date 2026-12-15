"use strict";
// v0.21.5 light/dark mode. Saved choice wins; otherwise follow the system setting.
(function () {
  const KEY = "jl-theme";
  const media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  function saved() {
    try {
      const v = localStorage.getItem(KEY);
      return v === "light" || v === "dark" ? v : null;
    } catch { return null; }
  }
  function current() { return saved() || (media && media.matches ? "dark" : "light"); }
  function apply() { document.documentElement.dataset.theme = current(); }
  apply();
  if (media && media.addEventListener) media.addEventListener("change", apply);
  window.addEventListener("storage", (e) => { if (e.key === KEY || e.key === null) apply(); });
  window.JLTheme = {
    current,
    set(v) {
      try { localStorage.setItem(KEY, v); } catch {}
      apply();
    },
    toggle() { this.set(current() === "dark" ? "light" : "dark"); return current(); },
  };
})();
