#!/bin/bash
# v0.21.16: download La Liga results (openfootball + Kalshi settled scores), refit the goals model,
# and pull Kalshi prices. Writes model/laliga_results.json.
# Equivalent coordinated form: bash refresh_all.command --sport laliga   (add --offline to reuse caches)
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
 python3 -m venv .venv
 .venv/bin/python -m pip install -r model/requirements.txt
fi
.venv/bin/python model/laliga.py "$@"
