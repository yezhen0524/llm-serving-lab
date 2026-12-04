"""A clean CPU checkout must verify the live-run evidence without model weights."""
import json
from pathlib import Path

from experiments.http_policy.analyze import summarize


def test_archived_streaming_policy_experiment():
    experiments = Path(__file__).resolve().parents[1] / "experiments"
    raw = json.loads((experiments / "http_policy/results.json").read_text())
    reference = json.loads((experiments / "smollm2_http/experiment.json").read_text())
    trials = summarize(raw, reference)
    for policy, expected_hits in (("fifo", 8), ("short", 21)):
        group = [trial for trial in trials if trial["policy"] == policy]
        assert sum(t["met"] for t in group) == expected_hits
