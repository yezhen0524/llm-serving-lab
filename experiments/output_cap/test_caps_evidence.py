"""Regression check for the published paired budget experiment."""
import json
from pathlib import Path
import subprocess
import sys


def test_archived_caps_reproduce_summary():
    folder = Path(__file__).parent
    actual = subprocess.check_output([sys.executable, "-I", str(folder/"analyze.py")])
    assert json.loads(actual) == json.loads((folder/"summary.json").read_text())
