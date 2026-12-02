# Lab 7 — Queue deadline and reproducible capacity experiments

**Learning objective:** independently choose an admission policy based on an SLO, not simply on a successful HTTP status. Study the implementation, then attempt the coding exercises before reading the reference solutions. All commands are from the repository root and use a local mock; no model or GPU is necessary.

## 1. Understand: deadline vs capacity

A fixed-rate arrival process does not wait for previous requests to finish. A queue absorbs bursts, but every millisecond spent waiting consumes the latency budget. With 2 execution slots, 2 pending slots, and 6 synthetic fragments at 20 ms each, the nominal service time is 120 ms plus overhead. A rough idealized upper bound for completion throughput is 2/0.12 = 16.67 requests/s, not a measured capacity. For a first-content SLO of 100 ms, a request with 20 ms intrinsic first-fragment time has at most 80 ms for queueing and other overhead. A 150 ms queue deadline can admit more requests that already cannot meet this SLO. （排队越久，成功率可能上升，但达标率下降。）

## 2. Worked problem

At 24 requests/s, the recorded experiment submitted 48 requests per deadline. 25 ms: 33 HTTP successes, all 33 meet SLO. 150 ms: 39 successes, only 16 meet SLO. Calculate both success and SLO fractions.

**Solution:** 33/48 = 68.75% success and SLO; 39/48 = 81.25% success but 16/48 = 33.33% SLO. Among successful requests alone, 16/39 = 41.03% meet SLO; that conditional ratio is not the overall SLO fraction. For the 150 ms condition, 23 completed requests missed SLO and 9 failed. Goodput is SLO-met / entire trial duration; do not divide the pooled total by the median duration. Inspect per-trial goodput then aggregate the median and range.

## 3. Source tour

- `benchmarks/open_loop.py::run`: absolute scheduled arrivals, launch lag, per-request rows and drain time.
- `benchmarks/repeated_open_loop.py::experiment`: isolates settings, warmups, cyclic rate ordering, metric deltas and drain invariant.
- `summarize_cases`: groups by queue timeout and offered rate, sums numerators/denominators and summarizes goodput across repeated trials.
- `results/repeated_open_loop_cpu.json`: compact results. The `.json.gz` archive contains every raw request and metrics delta.

## 4. Independent coding task A — recompute the summary

On your own local branch, write a script to load the raw archive and reconstruct the summary. Do not copy the recorded values. Assert the reconstructed result matches the stored summary. Then deliberately replace the denominator of SLO fraction with successful requests and explain the error.

**Reference solution (runnable from repository root):**

```python
import gzip, json
from pathlib import Path
from benchmarks.repeated_open_loop import summarize_cases
raw = json.loads(gzip.decompress(Path('results/repeated_open_loop_cpu.json.gz').read_bytes()))
recomputed = summarize_cases(raw['cases'])
assert recomputed == raw['summary']
for r in recomputed:
    print(r['queue_timeout'], r['offered_rate'], r['slo_fraction'], r['goodput_median'])
```

This confirms the aggregator and raw-data integrity, not the underlying experiment's external validity. For an independent implementation, manually group with a dictionary and `statistics.median` rather than calling `summarize_cases`.

## 5. Independent coding task B — choose a policy

Design a test for a policy selector: for each rate, among policies with SLO fraction at least 0.5, choose the largest median goodput; if none qualifies, return None. Break ties by shorter deadline. Make the selection conditional on this workload and SLO, not a production recommendation.

**Reference solution:**

```python
def choose(rows, rate, target=.5):
    candidates = [r for r in rows if r['offered_rate'] == rate and r['slo_fraction'] >= target]
    return max(candidates, key=lambda r: (r['goodput_median'], -r['queue_timeout']), default=None)

import json
from pathlib import Path
rows = json.loads(Path('results/repeated_open_loop_cpu.json').read_text())['summary']
assert choose(rows, 24)['queue_timeout'] == .025
assert choose(rows, 40)['queue_timeout'] == .025
assert choose(rows, 40, .9) is None
```

Using the recorded results, both policies qualify at 8/s and selection depends on measured goodput (near tie); only 25 ms qualifies at 24/s and 40/s. A target of 0.9 makes both high-rate regimes infeasible. Do not interpret small differences at 8/s as statistically established.

## 6. Reproduce and extend

```sh
python -m pytest -q tests/test_repeated_open_loop.py
python -m benchmarks.repeated_open_loop --rates 8 24 40 --deadlines .025 .15 --requests 16 --repeats 3 --out artifacts/repeated_open_loop.json
```

Challenge (not pre-solved): add one intermediate deadline and change the first-content SLO, holding everything else fixed. Predeclare the question, preserve failures and run repeated trials; never compare only successful-request p99. For longer runs use more repeats and distinguish run-to-run uncertainty from within-run requests. This mock is not a GPU benchmark. Interview prompt: explain why 429 and 503 differ, and why increasing a queue deadline can degrade goodput despite improving HTTP success.
