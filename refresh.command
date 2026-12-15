#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r model/requirements.txt
fi
.venv/bin/python model/ensemble.py
printf '\nRefresh complete. Open the dashboard or reload your existing browser tab.\n'
