#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
printf 'Open http://127.0.0.1:8765 in your browser. Press Control-C to stop.\n'
python3 model/serve_site.py 8765
