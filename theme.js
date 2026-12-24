"use strict";
// Dark mode by default; the choice made in the menu is remembered on this device.
(function () {
  const KEY = "jl-theme";
  function current() {
    try {
      if (localStorage.getItem(KEY) === "light") return "light";
    } catch {}
    return "dark";
  }
  function apply() { document.documentElement.dataset.theme = current(); }
  apply();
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
