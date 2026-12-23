"""v0.21.3: run the script-style suites under pytest (each must exit 0)."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


def run(cmd):
    p = subprocess.run(cmd, cwd=HERE.parent, capture_output=True, text=True, timeout=900)
    assert p.returncode == 0, p.stdout[-4000:] + p.stderr[-4000:]
    return p.stdout


def test_cdl_suite():
    assert 'All CDL tests passed.' in run([sys.executable, str(HERE / 'test_cdl.py')])


@pytest.mark.parametrize('name', ['test_evaluation.js', 'test_references.js', 'test_prediction.js', 'test_parlay_builder.js', 'test_soccer_lines.js', 'test_graded_lines.js', 'test_live_scores.js'])
def test_js_suite(name):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not installed')
    assert 'passed' in run([node, str(HERE / name)])
