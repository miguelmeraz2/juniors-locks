#!/bin/bash
# v0.21.1: rebuild NBA player projections from model/nba_players_results.json (no downloads).
# Equivalent coordinated form: bash refresh_all.command --only nba-player-forecast --offline
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
 python3 -m venv .venv
 .venv/bin/python -m pip install -r model/requirements.txt
fi
.venv/bin/python model/nba_player_forecast.py "$@"
