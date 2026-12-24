#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [ "${1:-}" = '--dry-run' ]; then exec python3 model/refresh_all.py "$@"; fi
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
if ! .venv/bin/python -c 'import pandas,numpy,sklearn,lightgbm' >/dev/null 2>&1; then .venv/bin/python -m pip install -r model/requirements.txt; fi
exec .venv/bin/python model/refresh_all.py "$@"
