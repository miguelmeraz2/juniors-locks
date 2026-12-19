"""Refresh job entry point for the epl section; the model lives in soccer.py (v0.21.17)."""
import sys

import soccer

if __name__ == '__main__':
    sys.exit(soccer.main(['--league', 'epl'] + sys.argv[1:]))
