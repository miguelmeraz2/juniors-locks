"use strict";
/* v0.21.21 "Our numbers" for a soccer match card (La Liga, Premier League).
   One set of numbers per match: the goals model's chance for each market, leaned on Kalshi's
   price where Kalshi lists that market (Kalshi's middle price + 10% of the gap to the model, the
   same rule as the Bet Builder, so the card and the builder never disagree). Where Kalshi has no
   price for a market, the goals model's chance is used as it is.

   JLSoccerLines.numbers(u) -> {
     priced,                                  // true when any Kalshi price went in
     home, draw, away,                        // result chances, summing to 1
     pick: {who: "home"|"draw"|"away", name, prob},
     spread: {team, line, prob},              // fair goal handicap for the favourite (e.g. Barcelona −2.5)
     total: {side: "Over"|"Under", line, prob},
   }
   JLSoccerLines.american(p) -> fair American odds for chance p, e.g. "−614" or "+1011". */
(function () {
  const MODEL_WEIGHT = 0.1; // as LALIGA_MODEL_WEIGHT in parlay_builder.js
  const MINUS = "\u2212";

  // Kalshi's middle price for a market, or null when it has no two-sided book (or has kicked off).
  function mid(u, label) {
    if (u.started) return null;
    const m = (u.markets || []).find((r) => r.label === label);
    if (!m || m.ask == null || m.bid == null) return null;
    return (+m.ask + +m.bid) / 2;
  }
  function lean(model, market) {
    return market == null ? model : market + MODEL_WEIGHT * (model - market);
  }
  // Half-goal line as text: 2.5 -> "2.5", with the sign for a handicap.
  const signed = (x) => (x < 0 ? MINUS : "+") + Math.abs(x).toFixed(1);

  function numbers(u) {
    const m = u.model;
    let priced = false;
    const use = (model, label) => {
      const k = mid(u, label);
      if (k != null) priced = true;
      return lean(model, k);
    };
    // Result: lean each of the three, then rescale so they sum to 1 (Kalshi's three books
    // usually add up to a little over 100%).
    let h = use(m.home, u.home_short + " wins"),
      d = use(m.draw, "Draw"),
      a = use(m.away, u.away_short + " wins");
    const s = h + d + a;
    h /= s; d /= s; a /= s;
    const opts = [["home", u.home_short, h], ["draw", "Draw", d], ["away", u.away_short, a]].sort((x, y) => y[2] - x[2]);
    const pick = { who: opts[0][0], name: opts[0][1], prob: opts[0][2] };

    // Spread: P(home wins by k+) and P(away wins by k+). k = 1 is the result itself.
    const by = (side, k) => {
      if (k === 1) return side === "home" ? h : a;
      const name = side === "home" ? u.home_short : u.away_short;
      const model = (side === "home" ? m.home_by : m.away_by)[String(k)];
      return model == null ? null : use(model, name + " wins by " + k + "+");
    };
    // Candidate handicaps for the home side: −(k−0.5) covers when home wins by k+;
    // +(k−0.5) covers unless away wins by k+. Keep the one nearest 50%.
    const cands = [];
    for (let k = 1; k <= 5; k++) {
      const ph = by("home", k), pa = by("away", k);
      if (ph != null) cands.push({ line: -(k - 0.5), p: ph });
      if (pa != null) cands.push({ line: k - 0.5, p: 1 - pa });
    }
    let sp = cands.sort((x, y) => Math.abs(x.p - 0.5) - Math.abs(y.p - 0.5))[0];
    // Shown from the favourite's side, like a sportsbook line: home −2.5 at 48% stays "Barcelona
    // −2.5, 48% to cover"; if the away side is favoured, home +0.5 at 45% is "Away −0.5, 55%".
    const spread = h >= a ? { team: u.home_short, line: signed(sp.line), prob: sp.p } : { team: u.away_short, line: signed(-sp.line), prob: 1 - sp.p };

    // Total goals: the half-goal line nearest 50%.
    let tot = null;
    for (const [line, model] of Object.entries(m.over || {})) {
      const p = use(model, "Over " + line + " goals");
      if (!tot || Math.abs(p - 0.5) < Math.abs(tot.p - 0.5)) tot = { line, p };
    }
    const total = tot.p >= 0.5 ? { side: "Over", line: tot.line, prob: tot.p } : { side: "Under", line: tot.line, prob: 1 - tot.p };

    return { priced, home: h, draw: d, away: a, pick, spread, total };
  }

  function american(p) {
    if (!(p > 0 && p < 1)) return "—";
    return p >= 0.5 ? MINUS + Math.round((100 * p) / (1 - p)) : "+" + Math.round((100 * (1 - p)) / p);
  }

  // v0.21.19 team crests from ESPN's logo CDN (the same source as the NFL, NBA and college football cards),
  // keyed by the club names model/soccer.py uses. Every id was checked against the image it serves.
  // A club that isn't listed, or an image that fails to load, falls back to the letter badge.
  const ESPN_IDS = {
    // La Liga
    "FC Barcelona": 83, "Real Madrid CF": 86, "Club Atlético de Madrid": 1068, "Villarreal CF": 102,
    "Real Betis Balompié": 244, "Athletic Club": 93, "RC Celta de Vigo": 85, "Sevilla FC": 243,
    "Real Sociedad de Fútbol": 89, "Deportivo Alavés": 96, "Rayo Vallecano de Madrid": 101,
    "RCD Espanyol de Barcelona": 88, "Valencia CF": 94, "Elche CF": 3751, "Levante UD": 1538,
    "CA Osasuna": 97, "RC Deportivo La Coruña": 90, "Getafe CF": 2922, "Real Racing Club de Santander": 87,
    "Málaga CF": 99, "Girona FC": 9812, "RCD Mallorca": 84, "Real Valladolid CF": 95, "UD Las Palmas": 98,
    "CD Leganés": 17534, "Real Oviedo": 92, "Cádiz CF": 3842, "UD Almería": 6832, "Granada CF": 3747,
    // Premier League
    "Arsenal FC": 359, "Aston Villa FC": 362, "AFC Bournemouth": 349, "Brentford FC": 337,
    "Brighton & Hove Albion FC": 331, "Chelsea FC": 363, "Coventry City FC": 388, "Crystal Palace FC": 384,
    "Everton FC": 368, "Fulham FC": 370, "Hull City AFC": 306, "Ipswich Town FC": 373, "Leeds United FC": 357,
    "Liverpool FC": 364, "Manchester City FC": 382, "Manchester United FC": 360, "Newcastle United FC": 361,
    "Nottingham Forest FC": 393, "Sunderland AFC": 366, "Tottenham Hotspur FC": 367, "West Ham United FC": 371,
    "Wolverhampton Wanderers FC": 380, "Burnley FC": 379, "Leicester City FC": 375, "Southampton FC": 376,
    "Sheffield United FC": 398, "Luton Town FC": 301,
  };
  const logoUrl = (full) => (ESPN_IDS[full] ? "https://a.espncdn.com/i/teamlogos/soccer/500/" + ESPN_IDS[full] + ".png" : null);

  const api = { numbers, american, MODEL_WEIGHT, ESPN_IDS, logoUrl };
  if (typeof window !== "undefined") window.JLSoccerLines = api;
  if (typeof module !== "undefined") module.exports = api;
})();
