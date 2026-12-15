#!/bin/bash
# v0.21.10: NBA games, Kalshi prices and today's NBA parlay (about 1 minute).
# Updates the NBA game logs first, then prices every NBA game, spread and total on Kalshi.
# Run it again close to tip-off: prices and injury news change.
set -euo pipefail
cd "$(dirname "$0")"
bash refresh_all.command --only nba-team "$@" || echo "NBA game logs did not update; using the last download."
exec bash refresh_all.command --only picks-nba "$@"
