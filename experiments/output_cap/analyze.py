"""Reconcile all submitted requests, queue choices, token IDs and latency targets."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
import sys


def analyze(report):
    totals = defaultdict(Counter)
    paired = defaultdict(dict)
    group_keys = set()
    for trial in report["trials"]:
        regime, policy, seed = (trial[k] for k in ("regime","policy","seed"))
        assert (regime,policy,seed) not in group_keys
        group_keys.add((regime,policy,seed))
        cases = report["reference"]["cases"][regime]
        caps = [c["max_tokens"] for c in cases]
        assert caps == ([8,8,8,8] if regime=="uniform" else [2,14,2,14])
        assert len({c["prompt"] for c in cases})==2
        order = list(range(4))*2
        random.Random(seed).shuffle(order)
        rows = trial["rows"]
        assert [r["case"] for r in rows]==order
        accepted = []
        hits = 0
        for i,r in enumerate(rows):
            c=cases[r["case"]]
            sv=r["server"]
            assert r["id"]==f"{seed}/6/{i}" and r["target"]==i/6
            assert sv["tokens"]==len(c["input_ids"])
            group="short" if r["case"]<2 else "long"
            counters=totals[regime,policy]
            counters["submitted"]+=1
            if r["status"]==429:
                assert "dispatch" not in sv and sv["reject"]>=sv["enqueued"]
                counters["429"]+=1
                continue
            assert r["status"]==200 and r["ok"] and r["done"]
            n,k=len(c["input_ids"]),len(r["ids"])
            assert r["ids"]==c["output_ids"] and 0<k<=c["max_tokens"]
            assert r["text"]==c["text"] and r["finish_reasons"]==[c["reason"]]
            assert r["usage_events"]==[dict(prompt_tokens=n,completion_tokens=k,total_tokens=n+k)]
            assert sv["enqueued"]<=sv["dispatch"]<=sv["release"]
            accepted.append(sv)
            hit=(r["launch"]-r["target"]+r["first_content_s"]<=0.6 and r["finish"]-r["target"]<=3)
            counters["hits"]+=hit
            counters[group+"_hits"]+=hit
            counters["200"]+=1
            hits+=hit
        paired[regime,seed][policy]=hits
        accepted.sort(key=lambda s:s["dispatch"])
        assert all(a["release"]<=b["dispatch"] for a,b in zip(accepted,accepted[1:]))
        for req in accepted:
            contenders=[s for s in accepted if s["enqueued"]<=req["dispatch"]<=s["dispatch"]]
            rank=lambda s: ((s["tokens"] if policy=="short" else 0),s["order"])
            assert min(contenders,key=rank) is req
    assert group_keys=={(r,p,s) for r in ("mixed","uniform") for p in ("short","fifo") for s in [81,82,83,84]}
    return {"totals":{f"{r}/{p}":dict(c) for (r,p),c in sorted(totals.items())},
            "paired_short_minus_fifo_hits":{r:[paired[r,s]["short"]-paired[r,s]["fifo"] for s in range(81,85)]
                                             for r in ("mixed","uniform")},
            "reference_output_lengths":{r:[len(c["output_ids"]) for c in cases]
                                        for r,cases in report["reference"]["cases"].items()}}


if __name__=="__main__":
    path=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name("trace.json")
    print(json.dumps(analyze(json.loads(path.read_text())),indent=2,sort_keys=True))
