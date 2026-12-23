/* prediction.js (v0.21.15): one clear "Our pick" for every game, every sport.
   The site's forecast is a blend of the team model and the market (sportsbook line or Kalshi),
   weighted by how accurate each has been. The raw team model on its own can disagree a lot
   (Dec 18: BYU by 8.6 on its own, while the site's pick was Indiana by 0.6). So every game leads
   with the blended pick and labels the raw team model as secondary.

   window.JLPrediction:
     fromNFL(x, data)                    daily_picks_results.json game -> pred
     fromCFB(x, data)                    cfb_picks_results.json game -> pred
     fromNBA(x, data)                    nba_picks_results.json game -> pred
     fromModel(g, f, sport)              slate forecast only (no market blend) -> pred (source "model")
     forSlate(g, sport, f)               the best pred for an ESPN game card (blend if loaded, else model)
     lines(pred, g, sport)               {spread, total}: our side of the real posted line ("NE +10.5", "Over 36.5");
                                         a line nobody has posted yet is left out
     banner(parent, pred, lines, main)   the "Our pick" box: the main pick (or winner + chance), then our moneyline, spread and total
     summary(pred)                       short text for a one-line game row: "Our pick: Indiana by 0.6, 52%"
   pred = {source: "blend"|"model", fav, favName, other, prob, margin, total, homeScore, awayScore,
           own, basis, market, raw: {fav, margin, total, prob} | null, rawDisagrees, best} */
(function () {
  "use strict";
  const pct = (x) => (x == null || !Number.isFinite(+x) ? "—" : Math.round(x * 100) + "%");
  const num = (x, d = 1) => (x == null || !Number.isFinite(+x) ? "—" : (+x).toFixed(d));
  const fin = (x) => x != null && Number.isFinite(+x);
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  // Margin text from a home margin (positive = home wins by that much).
  const by = (homeMargin, home, away) => (Math.abs(homeMargin) < 0.05 ? "even" : (homeMargin > 0 ? home : away) + " by " + num(Math.abs(homeMargin)));
  const lineText = (homeMargin, home, away) => (Math.abs(homeMargin) < 0.05 ? "pick’em" : (homeMargin > 0 ? home : away) + " −" + num(Math.abs(homeMargin)));

  function build(o) {
    // o: {home, away, homeName, awayName, homeWin, homeMargin, total, basis, market, raw: {homeMargin, total, homeWin}, best, source}
    // side: "home", "away" or "even" when the saved record already says who we picked.
    // Otherwise the higher chance, and the margin breaks an exact 50/50 (as in game_results.py).
    const tie = fin(o.homeMargin) ? +o.homeMargin : fin(o.tieMargin) ? +o.tieMargin : null;
    const chance = fin(o.homeWin) ? +(+o.homeWin).toFixed(4) : 0.5;
    const side = o.side || (chance !== 0.5 ? (chance > 0.5 ? "home" : "away") : fin(tie) && +tie.toFixed(2) !== 0 ? (tie > 0 ? "home" : "away") : "even");
    const homeFav = side !== "away";
    const pred = {
      homeFav,
      even: side === "even",
      lean: o.lean || null, // the model's own {home_margin, total}: picks the side when our number sits on the line
      source: o.source || "blend",
      fav: homeFav ? o.home : o.away,
      homeCode: o.home,
      awayCode: o.away,
      favName: homeFav ? o.homeName || o.home : o.awayName || o.away,
      other: homeFav ? o.awayName || o.away : o.homeName || o.home,
      prob: fin(o.homeWin) ? (homeFav ? o.homeWin : 1 - o.homeWin) : null,
      own: fin(o.ownWin) ? (homeFav ? +o.ownWin : 1 - o.ownWin) : null, // v0.21.30: our model's own chance for this side, no market price
      homeMargin: fin(o.homeMargin) ? +o.homeMargin : null,
      line: o.line || null, // the posted line in the picks file: {spread_home, total}
      margin: fin(o.homeMargin) ? (homeFav ? o.homeMargin : -o.homeMargin) : null,
      total: fin(o.total) ? +o.total : null,
      basis: o.basis || "",
      market: o.market || "",
      raw: null,
      rawDisagrees: false,
      notes: (o.notes || []).filter(Boolean),
      best: null,
      main: o.main || null, // v0.21.32: the saved bet from −150 to +150 (game_results.py)
    };
    if (fin(o.homeMargin) && fin(o.total)) {
      pred.homeScore = (o.total + o.homeMargin) / 2;
      pred.awayScore = (o.total - o.homeMargin) / 2;
    }
    if (o.raw && fin(o.raw.homeMargin)) {
      const rHomeFav = fin(o.raw.homeWin) ? o.raw.homeWin >= 0.5 : o.raw.homeMargin >= 0;
      pred.raw = {
        text: by(o.raw.homeMargin, o.homeName || o.home, o.awayName || o.away),
        prob: fin(o.raw.homeWin) ? (rHomeFav ? o.raw.homeWin : 1 - o.raw.homeWin) : null,
        fav: rHomeFav ? o.homeName || o.home : o.awayName || o.away,
        total: fin(o.raw.total) ? +o.raw.total : null,
        weight: o.raw.weight,
        homeFav: rHomeFav,
        homeMargin: +o.raw.homeMargin,
        margin: Math.abs(o.raw.homeMargin),
      };
      pred.rawDisagrees = rHomeFav !== homeFav && Math.abs(o.raw.homeMargin) >= 0.5;
    }
    // A spread or winner bet on the team that is NOT our pick reads like a contradiction. Say why.
    const b = o.best;
    if (b && b.kind !== "total" && b.kind !== "prop" && b.team) {
      const t = String(b.team);
      const onFav = t === pred.fav || t === pred.favName;
      const onOther = t === (homeFav ? o.away : o.home) || t === pred.other;
      const backsOther = (onOther && b.side === "yes") || (onFav && b.side === "no");
      if (backsOther)
        pred.best =
          "The best Kalshi bet in this game (" + b.label + ") goes against our pick on price: Kalshi charges less than our chance for it. It is not a call that " + pred.other + " wins.";
    }
    return pred;
  }

  function fromNFL(x, data) {
    if (!x || !x.outlook) return null;
    const o = x.outlook,
      b = x.blend || {},
      c = ((data && data.calibration) || {}).nfl_team || {};
    // Kalshi's price for the winner when there is one: the number the pick is saved and graded with.
    const kalshi = (x.kalshi_win || {})[x.home];
    const homeWin = fin(kalshi) ? +kalshi : o.favourite === x.home ? o.favourite_win : 1 - o.favourite_win;
    const w = c.weights && fin(c.weights.margin) ? c.weights.margin : null;
    return build({
      home: x.home,
      away: x.away,
      homeWin,
      homeMargin: fin(b.home_margin) ? b.home_margin : o.line_home,
      total: fin(b.total) ? b.total : o.total_blend,
      basis:
        (w === 0
          ? "Follows the sportsbook line on the margin: the team model gets no weight there, because the line has been more accurate. The total blends in the model a little."
          : "Blend of the sportsbook line and the team model" + (w != null ? " (" + Math.round(w * 100) + "% team model)" : "") + ", weighted by which has been more accurate.") +
        (fin(kalshi) ? " Chance = Kalshi’s price." : " Chance = how often teams favoured by this line have won."),
      market: fin(x.line_spread_home) ? "Sportsbook " + lineText(x.line_spread_home, x.home, x.away) + (fin(x.line_total) ? ", total " + num(x.line_total) : "") : "",
      raw: x.model ? { homeMargin: x.model.home_margin, total: x.model.total, weight: w } : null,
      line: { spread_home: fin(x.line_spread_home) ? -x.line_spread_home : null, total: x.line_total },
      lean: x.model ? { home_margin: x.model.home_margin, total: x.model.total } : null,
      best: x.best_leg,
    });
  }

  // v0.21.22: one college football pick. With a sportsbook line it is the line moved toward our
  // model by the fitted weight. With no line it follows Kalshi's price. With neither there is no
  // pick: the team model on its own lost to the market in both seasons, so it is never shown alone.
  function fromCFB(x, data) {
    if (!x) return null;
    const m = x.model || {},
      w = (((data && data.calibration) || {}).weights || {}).margin;
    const ks = x.kalshi_spread && fin(x.kalshi_spread.points) ? (x.kalshi_spread.team === x.home ? 1 : -1) * x.kalshi_spread.points : null;
    const tm = x.team_model || {};
    const ownWin = tm.home_win;
    const lean = fin(tm.home_margin) ? { home_margin: tm.home_margin, total: tm.total } : null;
    if (x.line && x.outlook) {
      const o = x.outlook;
      const homeWin = fin(m.home_win) ? m.home_win : o.favourite === x.home_name ? o.favourite_win : 1 - o.favourite_win;
      return build({
        home: x.home,
        away: x.away,
        homeName: x.home_name,
        awayName: x.away_name,
        homeWin,
        homeMargin: fin(m.home_margin) ? m.home_margin : x.blend && x.blend.home_margin,
        total: fin(m.total) ? m.total : x.blend && x.blend.total,
        basis: "Sportsbook line adjusted by our model" + (fin(w) ? " (" + Math.round(w * 100) + "% weight on the model)" : "") + ", weighted by which has been more accurate.",
        market: fin(x.line.spread_home) ? "Sportsbook " + lineText(x.line.spread_home, x.home_name, x.away_name) + (fin(x.line.total) ? ", total " + num(x.line.total) : "") : "",
        best: x.best_leg,
        // Graded against Kalshi's line, so that one first. The file stores the sportsbook's as a home margin.
        line: { spread_home: ks != null ? -ks : fin(x.line.spread_home) ? -x.line.spread_home : null, total: fin(x.kalshi_total) ? x.kalshi_total : x.line.total },
        lean,
        ownWin,
        notes: x.flags_soft || [],
      });
    }
    if (!fin(x.kalshi_home_win)) return null;
    return build({
      home: x.home,
      away: x.away,
      homeName: x.home_name,
      awayName: x.away_name,
      homeWin: +x.kalshi_home_win,
      homeMargin: ks,
      total: fin(x.kalshi_total) ? +x.kalshi_total : null,
      basis: "No sportsbook line yet, so our pick follows Kalshi’s price (Kalshi has been the most accurate source in college football).",
      market: ks != null ? "Kalshi " + lineText(ks, x.home_name || x.home, x.away_name || x.away) + (fin(x.kalshi_total) ? ", total " + num(x.kalshi_total) : "") : "",
      best: x.best_leg,
      line: { spread_home: ks == null ? null : -ks, total: x.kalshi_total },
      lean,
      ownWin,
      notes: x.flags_soft || [],
    });
  }

  function fromNBA(x, data) {
    if (!x || !x.model) return null;
    const m = x.model,
      w = data && data.model && fin(data.model.w) ? +data.model.w : 0;
    const kSpread = x.kalshi_spread && fin(x.kalshi_spread.points) ? (x.kalshi_spread.team === x.home ? 1 : -1) * x.kalshi_spread.points : null;
    const homeWin = fin(x.blend_home_win) ? x.blend_home_win : fin(x.kalshi_home_win) ? w * m.home_win + (1 - w) * x.kalshi_home_win : m.home_win;
    const market = kSpread == null && !fin(x.kalshi_home_win);
    // v0.21.28: Kalshi often prices the winner a day before the spread and total. Until those post there
    // is no margin or total: the model's own next to Kalshi's chance read "to win by 5.1 · 51%".
    const homeMargin = kSpread != null ? w * m.home_margin + (1 - w) * kSpread : market ? m.home_margin : null;
    const total = fin(x.kalshi_total) ? w * m.total + (1 - w) * x.kalshi_total : market ? m.total : null;
    return build({
      home: x.home,
      away: x.away,
      homeWin,
      homeMargin,
      total,
      source: market ? "model" : "blend",
      basis: market
        ? "No Kalshi price for this game yet, so this is the NBA model alone (less reliable)."
        : w === 0
          ? "Follows Kalshi’s price: the NBA model gets no weight, because Kalshi has been more accurate this season. Margin and total are Kalshi’s main spread and total."
          : "Blend of Kalshi’s price and the NBA model (" + Math.round(w * 100) + "% model).",
      market: kSpread != null ? "Kalshi " + lineText(kSpread, x.home, x.away) + (fin(x.kalshi_total) ? ", total " + num(x.kalshi_total) : "") : "",
      raw: market ? null : { homeMargin: m.home_margin, total: m.total, homeWin: m.home_win, weight: w },
      best: x.best_even_leg || x.best_leg,
      line: { spread_home: kSpread == null ? null : -kSpread, total: x.kalshi_total },
      lean: { home_margin: m.home_margin, total: m.total },
      tieMargin: m.home_margin,
      ownWin: m.home_win,
      notes: [
        x.back_to_back && x.back_to_back.length ? "Second night of a back-to-back: " + x.back_to_back.join(", ") + "." : "",
        ...(x.flags_soft || []),
      ],
    });
  }

  function fromModel(g, f, sport) {
    if (!g || !f || !fin(f.home_score) || !fin(f.away_score)) return null;
    return build({
      source: "model",
      home: g.home.team.abbreviation,
      away: g.away.team.abbreviation,
      homeName: g.home.team.displayName,
      awayName: g.away.team.displayName,
      homeWin: f.home_win_probability,
      ownWin: f.home_win_probability,
      homeMargin: f.home_score - f.away_score,
      total: f.home_score + f.away_score,
      basis: "Team model alone: no market price is loaded for this game yet, so this is not blended with the line. The team model on its own has been less accurate than the market" + (sport ? " in " + (sport === "NCAAF" ? "college football" : sport) : "") + ".",
    });
  }

  // v0.21.29: a saved game has one source. The winner, chance, spread and total on the card all come
  // from the record that Hit or Miss will use, so a card can never show one side and be graded on
  // the other. file: the picks file's pred, for its names and notes only.
  function fromSaved(g, sport, file) {
    const R = window.JLResults,
      rec = R && R.saved ? R.saved(sport, g) : null;
    if (!rec) return null;
    const k = R.ourPick(rec),
      mk = rec.market || {},
      win = R.grade(rec, null).find((x) => x.market === "winner");
    if (!win && !fin(k.home_win)) return null;
    // As in fromNBA: a margin or total nobody has posted a line for is the model's own, so it isn't shown.
    const own = !fin(mk.kalshi_home_win);
    const sameWay = file && file.homeCode === rec.home;
    const name = (home) => (sameWay ? (file.homeFav === home ? file.favName : file.other) : (home ? g.home : g.away).team.displayName);
    return build({
      home: rec.home,
      away: rec.away,
      homeName: name(true),
      awayName: name(false),
      side: win ? win.side : "even",
      homeWin: k.home_win,
      ownWin: (rec.model || {}).home_win,
      homeMargin: fin(mk.spread_home) || own ? k.home_margin : null,
      total: fin(mk.total) || own ? k.total : null,
      basis: file && file.basis ? file.basis : "Our pick as saved at the last refresh.",
      market: file ? file.market : "",
      notes: file ? file.notes : [],
      line: mk,
      main: rec.main,
    });
  }

  // The best pred for an ESPN game on the Games tab: the blended pick from today's picks file if it
  // covers the game, otherwise the team model alone (clearly labelled).
  function forSlate(g, sport, f) {
    let p = null,
      swapped = false;
    try {
      if (sport === "NFL" && window.JLMarket && window.JLMarket.data) {
        const d = window.JLMarket.data();
        const code = (a) => ({ LAR: "LA", WSH: "WAS", JAC: "JAX", LVR: "LV" })[a] || a;
        const x = d && (d.games || []).find((y) => y.away === code(g.away.team.abbreviation) && y.home === code(g.home.team.abbreviation));
        p = fromNFL(x, d);
      } else if (sport === "NCAAF" && window.JLCfb && window.JLCfb.game) {
        const r = window.JLCfb.game(g);
        p = r && r.game ? fromCFB(r.game, window.JLCfb.data()) : null;
        if (p && r.game.home_name !== g.home.team.displayName && r.game.home_name === g.away.team.displayName) {
          // Neutral site listed the other way round: keep scores on the right rows.
          const t = p.homeScore;
          p.homeScore = p.awayScore;
          p.awayScore = t;
          if (fin(p.homeMargin)) p.homeMargin = -p.homeMargin;
          if (p.line && fin(p.line.spread_home)) p.line = { spread_home: -p.line.spread_home, total: p.line.total };
          if (p.lean) p.lean = { home_margin: -p.lean.home_margin, total: p.lean.total };
          swapped = p.swapped = true;
        }
      } else if (sport === "NBA" && window.JLKalshi && window.JLKalshi.get) {
        const kx = window.JLKalshi.get("NBA");
        const x = kx && kx.game(g);
        p = x ? fromNBA(x, kx.data()) : null;
      }
    } catch (e) {
      p = null;
    }
    // Saved for grading: that record is the pick.
    const kept = fromSaved(g, sport, p);
    if (kept) return kept;
    // v0.21.22: college football never falls back to the team model alone. No pick from the
    // picks file (no line and no Kalshi price, or the file is missing) means no pick on the card.
    if (sport === "NCAAF") return p;
    const m = fromModel(g, f, sport);
    if (!p) return m;
    if (m && p.own == null && fin(f.home_win_probability)) p.own = p.homeFav ? f.home_win_probability : 1 - f.home_win_probability;
    // On a game card the team model shown below the pick is the card's own forecast, so the
    // "team model alone" line in the pick box uses the same numbers.
    if (m && f) {
      const homeMargin = f.home_score - f.away_score;
      p.raw = {
        text: by(homeMargin, g.home.team.displayName, g.away.team.displayName),
        prob: m.prob,
        fav: m.favName,
        total: m.total,
        weight: p.raw ? p.raw.weight : null,
        homeFav: m.homeFav,
        homeMargin,
        margin: Math.abs(homeMargin),
      };
      if (sport === "NFL") p.lean = { home_margin: homeMargin, total: m.total }; // the numbers saved for grading
      p.rawDisagrees = (swapped ? !m.homeFav : m.homeFav) !== p.homeFav && Math.abs(homeMargin) >= 0.5;
    }
    return p;
  }

  // Who wins and how likely. No "by 5.1": the spread under it is the real posted line.
  function headline(p) {
    if (p.even) return "Too close to call" + (p.prob != null ? " · 50% each" : "");
    return p.favName + " to win" + (p.prob != null ? " · " + pct(p.prob) + " chance" : "");
  }

  // v0.21.28: our side of the real posted spread and total, for a game card or table row.
  // A saved game: exactly the sides it is graded on. Not saved yet: the picks file's line, then ESPN's.
  function lines(p, g, sport) {
    const R = window.JLResults;
    if (!p || !R || !R.lines) return {};
    return R.lines(sport, g, p.line, { home_margin: p.homeMargin, total: p.total, away: p.swapped ? p.homeCode : p.awayCode, home: p.swapped ? p.awayCode : p.homeCode }, p.lean);
  }

  // Fair American odds for a chance: 0.59 -> "−144", 0.41 -> "+144".
  function american(q) {
    if (!fin(q) || q <= 0 || q >= 1) return "—";
    return q >= 0.5 ? "−" + Math.round((100 * q) / (1 - q)) : "+" + Math.round((100 * (1 - q)) / q);
  }
  const shortName = (p, fav) => (fav ? p.fav : p.homeFav ? p.awayCode : p.homeCode) || (fav ? p.favName : p.other);

  // v0.21.19: one box, one prediction. The headline is the winner and chance; under it are the
  // moneyline, spread and total we think the game should have. Nothing about the team model on
  // its own: the box is the site's best prediction, period.
  // v0.21.27: the spread and total are the exact bets graded after the game, so a card can never
  // show KC −10.5 and then be graded on NE +10.5.
  // v0.21.28: only real posted lines. No line yet says so, never our own margin as a spread ("−1.8").
  // v0.21.32: main = JLConfidence.mainPick(): the bet to make leads, and the winner's chance goes under it.
  function banner(parent, p, posted, main) {
    if (!p) return null;
    const box = el("div", null, parent, "jl-pred");
    el("div", "OUR PICK", box, "jl-pred-label");
    el("div", main ? main.label : headline(p), box, "jl-pred-main");
    if (main) el("div", [main.price != null ? american(main.price) + " on Kalshi" : "", p.prob != null ? shortName(p, true) + " " + pct(p.prob) + " to win" : ""].filter(Boolean).join(" · "), box, "jl-pred-sub");
    const grid = el("div", null, box, "jl-pred-lines");
    const cell = (label, value, note) => {
      const c = el("div", null, grid, "jl-pred-cell");
      el("div", label, c, "jl-pred-k");
      el("div", value, c, "jl-pred-v");
      if (note) el("div", note, c, "jl-pred-n");
    };
    const fav = shortName(p, true),
      dog = shortName(p, false);
    cell("Moneyline", p.even ? "Even" : p.prob != null ? fav + " " + american(p.prob) : "—", p.prob != null && !p.even ? dog + " " + american(1 - p.prob) : "");
    for (const [k, v] of [["Spread", posted && posted.spread], ["Total", posted && posted.total]]) cell(k, v || "—", v ? "" : posted && (posted.even || []).includes(k.toLowerCase()) ? "No lean" : "Not posted yet");
    if (p.notes && p.notes.length) el("div", p.notes.join(" "), box, "jl-pred-sub jl-pred-early");
    if (p.source === "model") el("div", "Early read: this can still move.", box, "jl-pred-sub jl-pred-early");
    return box;
  }

  function summary(p) {
    if (!p) return "";
    return "Our pick: " +
      (p.margin != null && p.margin < 0.5 ? p.favName + " slight favourite" : p.favName + (p.margin != null ? " by " + num(p.margin) : "")) +
      (p.prob != null ? ", " + pct(p.prob) : "");
  }

  window.JLPrediction = { fromNFL, fromCFB, fromNBA, fromModel, forSlate, lines, banner, summary, headline, american };
})();
