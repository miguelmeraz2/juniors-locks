#!/bin/bash
# v0.21.10: college football game day. Updates the CFB team model with the latest
# results (1 CollegeFootballData request), then downloads the schedule, sportsbook
# lines and Kalshi prices and rebuilds the CFB picks and parlay (about 1 minute).
# Run it again close to kickoff: prices, lines and opt-out news change.
set -euo pipefail
cd "$(dirname "$0")"
bash refresh_all.command --only cfb-team "$@" || echo "CFB team model refresh failed; building picks from the last model file."
exec bash refresh_all.command --only picks-cfb "$@"
