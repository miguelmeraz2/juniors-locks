#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
.venv/bin/python -m pip install -r model/requirements.txt
for arg in "$@"; do
  if [ "$arg" = "--direct" ]; then .venv/bin/python -m pip install 'nba_api>=1.4'; fi
done
.venv/bin/python model/nba.py "$@"
