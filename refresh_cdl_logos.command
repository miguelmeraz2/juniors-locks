#!/bin/bash
# v0.21.6: download CDL team logos from Liquipedia into model/cdl_logos/ (about 1-3 minutes the first time).
# Needs model/cdl_results.json and the Liquipedia contact from bash configure_cdl.command.
# Add --all for every team in the history, --refresh to download the files again.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
 python3 -m venv .venv
 .venv/bin/python -m pip install -r model/requirements.txt
fi
.venv/bin/python model/cdl_logos.py "$@"
