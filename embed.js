"use strict";
// v0.21.5: when a page runs inside the home shell (index.html), hide its own site
// header and sport bar (the shell provides them) and send site links to the shell,
// so navigation switches tabs in place instead of leaving the home page.
// Opened directly (not in the shell), pages behave exactly as before.
(function () {
  let shell = null;
  try {
    if (window.parent !== window && window.parent.JLShell) shell = window.parent.JLShell;
  } catch {}
  if (!shell) return;
  const root = document.documentElement;
  root.classList.add("jl-embedded");
  const css = document.createElement("style");
  css.textContent = [
    ".jl-embedded body>header,.jl-embedded .sportbar{display:none!important}",
    ".jl-embedded .hero{padding:18px 0 12px!important}",
    ".jl-embedded .hero h1{font-size:28px!important}",
    ".jl-embedded .edition{display:none!important}",
    ".jl-embedded.jl-nosidebar aside.sidebar{display:none!important}",
    ".jl-embedded.jl-nosidebar main{margin:0 auto!important}",
    ".jl-embedded [data-jl-hide]{display:none!important}",
  ].join("\n");
  (document.head || root).append(css);

  document.addEventListener("DOMContentLoaded", () => {
    // v0.21.18: under a sport tab the shell fixes the sport; under a site tool (Model
    // performance) the page keeps its own sport picker.
    let route = null;
    try { route = shell.route && shell.route(); } catch {}
    const ownSport = !!(route && route.util);
    const side = document.querySelector("aside.sidebar");
    if (side) {
      const pages = side.querySelector("#pages");
      if (!pages) root.classList.add("jl-nosidebar");
      else {
        // research.html: keep its section list, drop links and sport buttons the shell already shows.
        const keep = (n) => n && (n === pages || (ownSport && n.id === "sports"));
        for (const x of side.children) if (!keep(x) && !(x.classList.contains("navlabel") && keep(x.nextElementSibling))) x.dataset.jlHide = "";
        root.classList.remove("jl-nosidebar");
      }
    }
    // The shell picks the sport; hide in-page sport pickers that would contradict it.
    if (!ownSport && new URLSearchParams(location.search).get("sport")) {
      const pick = document.querySelector("select#sport");
      if (pick) (pick.closest("label") || pick).dataset.jlHide = "";
    }
  });

  document.addEventListener(
    "click",
    (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = e.target.closest && e.target.closest("a[href]");
      if (!a || (a.target && a.target !== "_self") || a.hasAttribute("download")) return;
      const href = a.getAttribute("href");
      if (!href || href.startsWith("#") || href.startsWith("javascript:")) return;
      let u;
      try { u = new URL(href, location.href); } catch { return; }
      if (u.origin !== location.origin) return;
      try {
        if (shell.open(u.href)) e.preventDefault();
      } catch {}
    },
    true,
  );
})();
