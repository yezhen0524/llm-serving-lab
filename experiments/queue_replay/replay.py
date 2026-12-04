"""Nonpreemptive single-server replay with a bounded waiting room. Time in seconds."""
import csv
import math
import random
from collections import deque
from pathlib import Path
from statistics import median

POLICIES = ("fifo", "short_first", "aged_short_first", "class_random_ties")
SEEDS = range(20)
N = 500
CAPACITY = 8
AGE_LIMIT = 0.60
DEADLINE = 1.20


def workload(seed, utilization, noise):
    timing = random.Random(seed)
    classes = random.Random(seed + 1000)
    estimates = random.Random(seed + 2000)
    now = 0.0
    trace = []
    for idx in range(N):
        now += timing.expovariate(utilization / 0.16)
        service = 0.4 if classes.random() < 0.25 else 0.08
        draw = estimates.gauss(0, 1)
        prediction = service * math.exp(draw * noise)
        trace.append((now, idx, service, prediction, draw))
    return trace


def replay(trace, policy):
    waiting = deque()
    completed = []
    rejected = []
    free = 0.0

    def dispatch():
        nonlocal free
        chosen = waiting[0]
        if policy == "class_random_ties":
            chosen = min(waiting, key=lambda x: (x[2], x[4], x[1]))
        elif policy != "fifo" and (policy != "aged_short_first" or free - chosen[0] < AGE_LIMIT):
            chosen = min(waiting, key=lambda x: (x[3], x[1]))
        waiting.remove(chosen)
        arrival, idx, service = chosen[:3]
        start = max(free, arrival)
        free = start + service
        completed.append((idx, start, free))

    for job in trace:
        arrival = job[0]
        while waiting and free <= arrival:
            dispatch()
        if free <= arrival:
            waiting.append(job)
            dispatch()
        elif len(waiting) < CAPACITY:
            waiting.append(job)
        else:
            rejected.append(job[1])
    while waiting:
        dispatch()
    return completed, rejected


def metrics(trace, completed, rejected):
    assert set(x[0] for x in completed).isdisjoint(rejected)
    assert sorted([x[0] for x in completed] + rejected) == list(range(len(trace)))
    assert all(x[2] <= y[1] for x, y in zip(completed, completed[1:]))
    hits = {False: 0, True: 0}
    totals = {False: 0, True: 0}
    for job in trace:
        service = job[2]
        totals[service > 0.1] += 1
    for idx, start, finish in completed:
        arrival, _, service = trace[idx][:3]
        assert start >= arrival and math.isclose(finish - start, service)
        hits[service > 0.1] += int(finish <= arrival + DEADLINE + 1e-12)
    return dict(hit=sum(hits.values())/len(trace), short=hits[False]/totals[False],
                long=hits[True]/totals[True], rejected=len(rejected)/len(trace))


def check():
    trace = [(0.0, 0, .4, .4), (.01, 1, .4, .4), (.02, 2, .08, .08)]
    assert [r[0] for r in replay(trace, "fifo")[0]] == [0, 1, 2]
    assert [r[0] for r in replay(trace, "short_first")[0]] == [0, 2, 1]
    trace = [(0.0, 0, 1.0, 1.0), (.01, 1, .4, .4), (.9, 2, .08, .08)]
    assert [r[0] for r in replay(trace, "aged_short_first")[0]] == [0, 1, 2]
    trace = [(0.0, i, 1., 1.) for i in range(12)]
    assert replay(trace, "fifo")[1] == [9, 10, 11]


def main():
    check()
    rows = []
    for utilization in (.7, 1.0, 1.3):
        for noise in (0., 1.0):
            for seed in SEEDS:
                trace = workload(seed, utilization, noise)
                for policy in POLICIES:
                    rows.append(dict(utilization=utilization, noise=noise, seed=seed, policy=policy,
                                     **metrics(trace, *replay(trace, policy))))
    path = Path(__file__).with_name("paired_results.csv")
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    for util in (.7, 1., 1.3):
        for noise in (0., 1.):
            for policy in POLICIES[1:]:
                filt = [r for r in rows if r["utilization"] == util and r["noise"] == noise]
                base = {r["seed"]:r for r in filt if r["policy"] == "fifo"}
                diffs = [[100*(r[k]-base[r["seed"]][k]) for r in filt if r["policy"] == policy]
                         for k in ("hit", "short", "long", "rejected")]
                print(util, noise, policy, *(round(median(d),2) for d in diffs),
                      "overall-range", round(min(diffs[0]),2), round(max(diffs[0]),2))


if __name__ == "__main__":
    main()
