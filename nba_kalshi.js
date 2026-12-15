"use strict";
// v0.21.10: the NBA "Kalshi picks & parlay" tab. All content comes from kalshi_sport.js.
document.addEventListener("DOMContentLoaded", () => {
  const api = window.JLKalshi && window.JLKalshi.get("NBA");
  if (api) api.mountDetails(document.getElementById("kalshi"));
});
