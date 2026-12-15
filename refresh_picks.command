#!/bin/bash
# v0.21.6: download Kalshi's current prices, nflverse schedule, lines and injuries,
# and rebuild today's picks and Parlay of the day (about 30 seconds).
# Run it again close to kickoff: prices and injury news change.
set -euo pipefail
cd "$(dirname "$0")"
exec bash refresh_all.command --only picks-daily "$@"
