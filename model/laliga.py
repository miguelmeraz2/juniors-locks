"""Refresh job entry point for the laliga section; the model lives in soccer.py (v0.21.17)."""
import sys

import soccer

if __name__ == '__main__':
    sys.exit(soccer.main(['--league', 'laliga'] + sys.argv[1:]))
