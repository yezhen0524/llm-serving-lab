"""Reconcile saved open-loop trials against request traces and gateway counters."""
from collections import Counter
import json
import math
from pathlib import Path
import sys
from workload import END_SLO,FIRST_SLO


def summarize(report):
    trials=report["trials"]
    case=report["case"]
    assert [t["rate"] for t in trials]==[1,8,8,1,1,8]
    aggregate={}
    for rate in (1,8):
        counts=Counter()
        met=0
        elapsed=0.0
        for t in (t for t in trials if t["rate"]==rate):
            rows=t["rows"]
            assert [r["i"] for r in rows]==list(range(10))
            statuses=Counter(r["status"] for r in rows)
            assert set(statuses)<={200,429,503} and statuses=={int(k):v for k,v in t["status_counts"].items()}
            local_met=0
            for r in rows:
                assert r["completed_at_s"]<=t["elapsed_s"] and r["lag_s"]>=-0.001
                if r["status"]==200:
                    assert r["done"] and r["finish_reasons"]==[case["reason"]] and r["text"]==case["text"]
                    assert r["ids"]==case["output_ids"]
                    n,m=len(case["input_ids"]),len(r["ids"])
                    assert r["usage_events"]==[dict(prompt_tokens=n,completion_tokens=m,total_tokens=n+m)]
                    ok=r["first_content_s"]+r["lag_s"]<=FIRST_SLO and r["e2e_s"]+r["lag_s"]<=END_SLO
                    assert r["scheduled_slo"]==ok
                    local_met+=int(ok)
                else:
                    assert not r["scheduled_slo"]
            assert local_met==t["slo_met"] and math.isclose(local_met/t["elapsed_s"],t["goodput"])
            assert t["after"]["serving_active"]==t["after"]["serving_pending"]==0
            for key,expected in [("completed",statuses[200]),("accepted",statuses[200]),("rejected",10-statuses[200])]:
                metric="serving_requests_"+key+"_total"
                assert t["after"][metric]-t["before"][metric]==expected
            counts.update(statuses)
            met+=local_met
            elapsed+=t["elapsed_s"]
        aggregate[rate]=dict(submitted=sum(counts.values()),statuses=dict(counts),slo_met=met,goodput=met/elapsed)
    return aggregate


if __name__=="__main__":
    print(json.dumps(summarize(json.loads(Path(sys.argv[1]).read_text())),indent=2))
