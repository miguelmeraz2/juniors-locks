# v0.21.50: NBA projections learn from games with the same teammates missing

- **Usage shifts:** each player's projection now looks at his minutes, shots, assists, rebounds and points in past games where a similar group of teammates was available.
- **On/off impact:** it also uses how the team does with him on and off the court, and how much tonight's absences weaken each side.
- **Likely starters:** how often he starts when those teammates are available.

The rules for going live were written before the test: a smaller average miss on points and on points + rebounds + assists, clearly below zero for both seasons together, and no worse in either one. On 1,545 past games:

| Average miss | Before | Now |
|---|---|---|
| Minutes | 4.42 | 4.38 |
| Points | 4.37 | 4.36 |
| Rebounds | 1.82 | 1.81 |
| Assists | 1.30 | 1.29 |
| Threes | 0.87 | 0.87 |
| Points + rebounds + assists | 5.65 | 5.63 |

The gains are small (0.1% to 0.8%) but consistent. On their own, usage shifts passed; likely starters and on/off impact did not, and they help only alongside it.

- **Still no edge at tip-off:** 3¢ edges lost about 1% after fees, the same as before. Nothing here feeds a pick, a lean or a parlay.
- **Real starting fives would help more:** knowing the actual starters cuts the miss on minutes by about 3%. They come out about 30 minutes before tip-off, and the site does not collect them yet.

The first refresh after this release downloads the box scores again (they now include plus/minus) and retrains.

Files: `model/nba_next_features.py`, `model/nba_next_forecast.py`, `player_forecast.js`, tests, docs, page stamps.
