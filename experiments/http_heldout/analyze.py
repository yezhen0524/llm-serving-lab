"""Reconcile saved paired trials from references, admission events and arrivals."""
from collections import Counter, defaultdict
import hashlib
from itertools import permutations
import json
from pathlib import Path
import random
from statistics import median
import sys

HERE = Path(__file__).resolve().parent


def summarize(raw, design, digest):
    assert digest == raw["design_sha256"]
    cases = raw["reference"]["workloads"]
    assert [c["prompt"] for c in cases] == design["prompts"]
    serial = []
    orders = list(permutations(design["policies"]))
    for idx, seed in enumerate(design["seeds"]):
        for rate in design["arrival_rates"][::1 if idx % 2 == 0 else -1]:
            for policy in orders[(idx + design["arrival_rates"].index(rate)) % len(orders)]:
                serial.append((seed, rate, policy))
    assert [(t["seed"], t["rate"], t["policy"]) for t in raw["trials"]] == serial
    grouped = defaultdict(list)
    by_seed = {}
    for trial in raw["trials"]:
        seed, rate, policy = (trial[k] for k in ("seed", "rate", "policy"))
        labels = list(range(len(cases))) * design["copies_per_prompt"]
        random.Random(seed).shuffle(labels)
        assert [r["case"] for r in trial["rows"]] == labels
        accepted = []
        hits = 0
        for i, row in enumerate(trial["rows"]):
            sv = row["server"]
            case = cases[row["case"]]
            assert row["id"] == f"{seed}/{rate}/{i}" and row["target"] == i / rate
            assert sv["tokens"] == len(case["input_ids"])
            assert row["finish"] >= row["launch"] >= row["target"]
            hit, wait = False, None
            if row["status"] == 200:
                assert row["ok"] and row["done"] and row["ids"] == case["output_ids"]
                assert row["text"] == case["text"] and row["finish_reasons"] == [case["reason"]]
                n, k = len(case["input_ids"]), len(row["ids"])
                assert row["usage_events"] == [dict(prompt_tokens=n, completion_tokens=k,total_tokens=n+k)]
                assert len(row["id_arrival_s"]) == k and sorted(row["id_arrival_s"]) == row["id_arrival_s"]
                assert sv["enqueued"] <= sv["dispatch"] <= sv["release"]
                assert 0 <= row["first_content_s"] <= row["e2e_s"]
                accepted.append(sv)
                wait = (sv["dispatch"] - sv["enqueued"]) * 1000
                hit = (row["launch"] - row["target"] + row["first_content_s"] <= design["first_slo_s"]
                       and row["finish"] - row["target"] <= design["end_slo_s"])
            else:
                assert row["status"] == 429 and "dispatch" not in sv and sv["reject"] >= sv["enqueued"]
            hits += hit
            group = "long" if row["case"] >= 2 else "short"
            grouped[rate, policy].append((group, hit, wait, sv.get("aged_dispatch", False)))
        by_seed[rate, policy, seed] = hits
        accepted.sort(key=lambda s:s["dispatch"])
        assert all(a["release"] <= b["dispatch"] for a,b in zip(accepted,accepted[1:]))
        for chosen in accepted:
            contenders = [s for s in accepted if s["enqueued"] <= chosen["dispatch"] <= s["dispatch"]]
            oldest = min(contenders, key=lambda s:s["order"])
            use_age = chosen.get("aged_dispatch", False)
            if policy == "aged" and chosen["dispatch"] != chosen["enqueued"]:
                age = chosen["dispatch"] - oldest["enqueued"]
                assert (age >= design["age_s"] - .002) if use_age else (age <= design["age_s"] + .002)
            expected = oldest if policy == "fifo" or use_age else min(contenders, key=lambda s:(s["tokens"],s["order"]))
            assert expected is chosen
    summary = []
    for (rate, policy), stats in sorted(grouped.items()):
        groups = {}
        for label in ("all","short","long"):
            entries = [e for e in stats if label == "all" or e[0] == label]
            waits = [e[2] for e in entries if e[2] is not None]
            groups[label] = dict(n=len(entries),hit=sum(e[1] for e in entries),completed=len(waits),
                                 median_wait_ms=round(median(waits),1),max_wait_ms=round(max(waits),1))
        summary.append(dict(rate=rate, policy=policy, groups=groups,
                            aged_selections=sum(e[3] for e in stats),
                            paired_hit_deltas=[by_seed[rate,policy,s] - by_seed[rate,"fifo",s] for s in design["seeds"]]))
    return summary


if __name__ == "__main__":
    design = (HERE / "design.json").read_bytes()
    raw = json.loads(Path(sys.argv[1]).read_text())
    print(json.dumps(summarize(raw, json.loads(design), hashlib.sha256(design).hexdigest()),indent=2))
