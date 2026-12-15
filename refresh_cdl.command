#!/bin/bash
# v0.21.4: download Liquipedia CDL results (current season + five before) and rebuild model/cdl_results.json.
# Equivalent coordinated form: bash refresh_all.command --sport cdl   (add --offline to reuse caches)
# Manual data instead: bash refresh_cdl.command --csv /path/to/maps.csv
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
 python3 -m venv .venv
 .venv/bin/python -m pip install -r model/requirements.txt
fi
.venv/bin/python model/cdl.py "$@"
# v0.21.6: team logos (skipped with --offline or --csv; a failure here never undoes the refresh)
case " $* " in
 *" --offline "*|*" --csv "*) ;;
 *) .venv/bin/python model/cdl_logos.py || echo "CDL logos skipped; team badges are shown instead." ;;
esac
