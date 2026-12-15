"use strict";
// v0.21.8: the NFL "Kalshi picks & parlay" tab. All content comes from daily_picks.js.
document.addEventListener("DOMContentLoaded", () => {
  if (window.JLMarket && window.JLMarket.mountDetails) window.JLMarket.mountDetails(document.getElementById("kalshi"));
});
