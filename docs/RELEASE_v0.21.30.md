# v0.21.30 — Today page

- **Today tab:** the first tab lists every sport's games for the day: start time or live score, our pick to win, spread and total, and a ✓ or ✗ once a game is final. Sports with no game today show when they play next.
- **Same picks as the cards:** the page calls the same functions as each sport's page. The CDL pick moved unchanged from `cdl.js` to `cdl_pick.js`, and the soccer crest table to `soccer_lines.js`, so both pages share them.
- Soccer and CDL picks on started matches come from the Pick tracker, which locked them before the start. A match the tracker didn't save shows "No pick was saved".
- First-time visitors land on Today. Returning visitors still open on the tab they used last.

Files: `today.html`, `today.js`, `today.css`, `cdl_pick.js`, `cdl.js`, `soccer.js`, `soccer_lines.js`, `slate.js`, `shell.js`, tests, version stamps 0.21.30.
