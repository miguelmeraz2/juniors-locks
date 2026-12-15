#!/bin/bash
# v0.21.7 game-day morning refresh, one command (about 2-5 minutes):
#   NFL team model (nflverse), NFL player history and projections, then
#   Kalshi prices + injuries -> today's picks and Parlay of the day.
# Run it after you wake up, and again about an hour before the first kickoff.
set -euo pipefail
cd "$(dirname "$0")"
bash refresh_all.command --sport nfl "$@"
printf '\nDone. Reload http://127.0.0.1:8765 (Command-Shift-R) and open the NFL tab.\n'
