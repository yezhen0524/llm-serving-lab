"""Recompute token parity, protocol, gateway accounting and paired latency."""
import json
import statistics
import sys
from pathlib import Path
from workload import END_SLO, FIRST_SLO, PROMPTS, REPEATS, STEPS


def validate(data):
    cases = data["reference"]["workloads"]
    assert [c["prompt"] for c in cases] == PROMPTS
    assert data["contract"]["passed"] and all(r["passed"] for r in data["contract"]["routes"].values())
    rows = data["rows"]
    keys = [(r["case"],r["repeat"],r["route"]) for r in rows]
    required = {(i,j,k) for i in range(len(cases)) for j in range(REPEATS) for k in ("direct","gateway")}
    assert len(keys)==len(required) and set(keys)==required
    for group in ("checks","warmups"):
        assert len(data[group])==2*len(cases)
        assert {(r["case"],r["route"]) for r in data[group]}=={(i,k) for i in range(len(cases)) for k in ("direct","gateway")}
    for group in ("checks","warmups","rows"):
        for r in data[group]:
            c=cases[r["case"]]
            n=len(c["output_ids"])
            assert 0<n<=STEPS and r["ok"]
            usage=dict(prompt_tokens=len(c["input_ids"]),completion_tokens=n,total_tokens=n+len(c["input_ids"]))
            if group=="checks":
                body=r["response"]
                choice=body["choices"][0]
                assert body["usage"]==usage and body["lab_token_ids"]==c["output_ids"]
                assert choice["message"]["content"]==c["text"] and choice["finish_reason"]==c["reason"]
            else:
                assert r["ids"]==c["output_ids"] and r["usage_events"]==[usage] and r["done"]
                assert r["text"]==c["text"] and r["finish_reasons"]==[c["reason"]]
                stamps=r["id_arrival_s"]
                assert len(stamps)==n and stamps==sorted(stamps)
                assert 0<stamps[0]<=r["first_content_s"]<=stamps[-1]<=r["e2e_s"]
                assert r["slo_met"]==(r["first_content_s"]<=FIRST_SLO and r["e2e_s"]<=END_SLO)
    metrics=set(data["gateway_metrics"].splitlines())
    expected=2+2*len(cases)+len(cases)*REPEATS
    for label,value in [("serving_active",0),("serving_pending",0),("serving_requests_accepted_total",expected),
                        ("serving_requests_completed_total",expected),("serving_requests_failed_total",0)]:
        assert f"{label} {value}" in metrics
    summary=[]
    for i,c in enumerate(cases):
        index={(r["repeat"],r["route"]):r for r in rows if r["case"]==i}
        pair=[1000*(index[j,"gateway"]["e2e_s"]-index[j,"direct"]["e2e_s"]) for j in range(REPEATS)]
        summary.append(dict(input_tokens=len(c["input_ids"]),output_tokens=len(c["output_ids"]),
            routes={k:dict(first_content_ms=1000*statistics.median(index[j,k]["first_content_s"] for j in range(REPEATS)),
                e2e_ms=1000*statistics.median(index[j,k]["e2e_s"] for j in range(REPEATS)),
                slo=sum(index[j,k]["slo_met"] for j in range(REPEATS))) for k in ["direct","gateway"]},
            paired_e2e_delta_ms={"median":statistics.median(pair),"min":min(pair),"max":max(pair)}))
    return summary


if __name__=="__main__":
    print(json.dumps(validate(json.loads(Path(sys.argv[1]).read_text())),indent=2))
