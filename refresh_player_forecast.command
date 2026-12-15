#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
 python3 -m venv .venv
 .venv/bin/python -m pip install -r model/requirements.txt
fi
.venv/bin/python model/nfl_player_forecast.py "$@"
