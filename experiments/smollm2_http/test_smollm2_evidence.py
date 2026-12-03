import json
from pathlib import Path
from analyze import validate
from load_analysis import summarize

HERE=Path(__file__).parent

def test_paired_route_evidence():
    assert len(validate(json.loads((HERE/"experiment.json").read_text())))==3

def test_bounded_admission_evidence():
    result=summarize(json.loads((HERE/"load.json").read_text()))
    assert sum(row["submitted"] for row in result.values())==60
