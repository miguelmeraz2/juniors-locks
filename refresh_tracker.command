#!/bin/bash
# v0.21.10: update the Pick tracker. Records any new picks from the latest picks files,
# grades finished ones from Kalshi's settlements, and checks line movement (under a minute).
# refresh_picks.command and refresh_all.command already run it after the picks jobs.
set -euo pipefail
cd "$(dirname "$0")"
exec bash refresh_all.command --only picks-tracker "$@"
