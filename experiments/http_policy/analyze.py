"""Reconcile live policy trials and the original SmolLM2 saturation measurement."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median


def summarize(raw, reference):
    cases = {len(c["input_ids"]): c for c in reference["reference"]["workloads"]}
    result = []
    ordered = {}
    trial_keys = [(t["seed"], t["policy"]) for t in raw["trials"]]
    expected = [(s,p) for s in range(6) for p in (("fifo","short") if s%2==0 else ("short","fifo"))]
    assert trial_keys == expected
    for trial in raw["trials"]:
        rows = trial["rows"]
        assert Counter(r["tokens"] for r in rows) == {9:6, 133:6}
        assert [r["id"] for r in rows] == [f"{trial['seed']}/{i}" for i in range(12)]
        assert all(abs(r["target"]-i/raw["rate"])<1e-8 for i,r in enumerate(rows))
        fingerprint = [(r["tokens"],r["target"]) for r in rows]
        assert ordered.setdefault(trial["seed"],fingerprint) == fingerprint
        accepted = []
        allmet = []
        by_class = []
        for r in rows:
            sv = r["server"]
            assert sv["tokens"] == r["tokens"] and r["status"] in (200,429,503)
            if r["status"] != 200:
                assert "reject" in sv and sv["reject"]>=sv["enqueued"] and "dispatch" not in sv
                allmet.append(False)
                continue
            assert sv["enqueued"] <= sv["dispatch"] <= sv["release"]
            case = cases[r["tokens"]]
            assert r["ids"] == case["output_ids"] and r["text"] == case["text"]
            assert r["done"] and r["ok"] and r["finish_reasons"] == [case["reason"]]
            usage = {"prompt_tokens": r["tokens"], "completion_tokens":len(r["ids"]),
                     "total_tokens":r["tokens"]+len(r["ids"])}
            assert r["usage_events"] == [usage]
            assert r["first_content_s"] <= r["e2e_s"] and sorted(r["id_arrival_s"]) == r["id_arrival_s"]
            lag = r["launch"]-r["target"]
            # Client finish timestamps also include creation/dispatch of the request call.
            allmet.append(lag+r["first_content_s"]<=raw["first_slo"] and r["finish"]-r["target"]<=raw["end_slo"])
            accepted.append(sv)
        accepted.sort(key=lambda r:r["dispatch"])
        assert all(a["release"]<=b["dispatch"] for a,b in zip(accepted,accepted[1:]))
        # At each handoff, the observed choice is first by arrival or by token count then arrival.
        for chosen in accepted:
            contenders = [s for s in accepted if s["enqueued"] <= chosen["dispatch"] <= s["dispatch"]]
            key = (lambda r: (r["tokens"],r["order"])) if trial["policy"]=="short" else (lambda r:r["order"])
            assert chosen == min(contenders,key=key)
        for n in (9,133):
            group = [(r,m) for r,m in zip(rows,allmet) if r["tokens"]==n]
            successes = [r for r,m in group if r["status"]==200]
            wait = [1000*(r["server"]["dispatch"]-r["server"]["enqueued"]) for r in successes]
            hold = [1000*(r["server"]["release"]-r["server"]["dispatch"]) for r in successes]
            by_class.append(dict(tokens=n, submitted=len(group), completed=len(successes), met=sum(m for _,m in group),
                                 wait_ms=wait, hold_ms=hold))
        result.append(dict(seed=trial["seed"],policy=trial["policy"],counts=dict(Counter(r["status"] for r in rows)),
                    met=sum(allmet),elapsed=trial["elapsed"],by_class=by_class))
    return result


def aggregate(trials):
    for policy in ("fifo","short"):
        subset = [t for t in trials if t["policy"]==policy]
        share = {n: [t["by_class"][i] for t in subset] for i,n in enumerate((9,133))}
        print(policy, "SLO all",sum(t["met"] for t in subset),"/ 72; goodput",
              round(sum(t["met"] for t in subset)/sum(t["elapsed"] for t in subset),3))
        for n,grp in share.items():
            w = [v for g in grp for v in g["wait_ms"]]
            h = [v for g in grp for v in g["hold_ms"]]
            print(n, "submitted/completed/met", *(sum(x[k] for x in grp) for k in ("submitted","completed","met")),
                "conditional median wait/hold(ms)",round(median(w),1),round(median(h),1))
    by_key={(t["seed"],t["policy"]):t for t in trials}
    print("Paired changes in SLO hits out of 12 by seed (short minus FIFO):",
          [by_key[s,"short"]["met"]-by_key[s,"fifo"]["met"] for s in range(6)])


def original(report):
    for rate in (1,8):
        durations = {}
        for trial in report["trials"]:
            if trial["rate"] != rate:
                continue
            for r in trial["rows"]:
                elapsed_ms = 1000*(r["completed_at_s"]-r["i"]/rate-r["lag_s"])
                durations.setdefault(r["status"],[]).append(elapsed_ms)
        for status,v in sorted(durations.items()):
            print(rate,status,"N",len(v),"client elapsed min/median/max(ms)",
                    *(round(x,1) for x in (min(v),median(v),max(v))))


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument("result",type=Path,default=here/"results.json",nargs="?")
    args = parser.parse_args()
    base = here.parent / "smollm2_http"
    raw = json.loads(args.result.read_text())
    reference = json.loads((base/"experiment.json").read_text())
    assert raw["revision"]==reference["reference"]["pin"]["revision"]
    aggregate(summarize(raw,reference))
    original(json.loads((base/"load.json").read_text()))


if __name__ == "__main__":
    main()
