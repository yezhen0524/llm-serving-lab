"""Re-run the artifact invariants using only Python's standard library."""
import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("heldout_analyzer", HERE / "analyze.py")
analyzer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyzer)


def test_trace_reconciles_with_saved_summary():
    design = (HERE / "design.json").read_bytes()
    raw = json.loads((HERE / "measurements.json").read_text())
    actual = analyzer.summarize(raw, json.loads(design), hashlib.sha256(design).hexdigest())
    assert actual == json.loads((HERE / "summary.json").read_text())
