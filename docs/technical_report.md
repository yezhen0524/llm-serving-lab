# Engineering report — SLO-aware model serving gateway

**Evidence freeze:** v0.9.0, commit `159c4d9d86f6da3b79fcc58a7721695c07d390d9`, 2026-12-02. Local regression rerun: 28 passed. [CI for the evidence freeze](https://github.com/yezhen0524/llm-serving-lab/actions/runs/46820994573). This is an engineering report, not a production or pretrained LLM benchmark.

## 1. Problem and design

A serving gateway must protect a finite execution resource while exposing useful latency and reliability metrics. The gateway is deliberately separated from the model engine: the engine owns GPU execution and token scheduling, the gateway owns HTTP admission, routing and response lifecycle.

```text
client / open-loop driver
        |
optional JDK 21 proxy (bounded outstanding/active permits)
        |
FastAPI gateway (model routing, bounded admission, SSE relay)
        |
configured engine or synthetic loopback backend
        |
client-side SLO metrics + server-side counters
```

The Python gateway uses an application-lifetime HTTP connection pool and releases admission capacity when a stream terminates. A full queue returns 429; expiry while waiting for admission returns 503. These are local design choices, not universal status conventions. SSE is byte-relayed; the benchmark parses complete events and requires a terminating DONE marker plus content. A 200 response may still be incomplete. The optional Java proxy uses virtual threads, explicit HTTP/1.1 and separate permits for active and outstanding requests. Its per-read deadline does not bound inbound reads, downstream writes or total stream duration. No retries after partial content.

## 2. Experiment and metric definitions

The main experiment uses a synthetic HTTP backend (six fragments, 20 ms per fragment), two active and two pending slots, queue deadlines 25 and 150 ms, rates 8/24/40 requests/s, three repetitions of 16 requests for each cell. The first-content SLO is 100 ms; end-to-end SLO is 300 ms. The finite driver schedules requests independently of completion. Client launch lag is included in arrival-relative latency; wall time includes drain. Warmups are separate. The experiment is single-process loopback HTTP, not steady-state GPU serving.

For submitted requests N, successful complete streams C, SLO-qualified requests G, elapsed time T:
- success rate = C/N;
- SLO attainment = G/N (failed requests remain in the denominator);
- goodput = G/T, in requests/s. Token throughput remains null when valid usage is missing.

## 3. Results and interpretation

| Offered requests/s | 25 ms: complete / SLO / submitted | 150 ms: complete / SLO / submitted | 25 ms median goodput | 150 ms median goodput |
|---:|---:|---:|---:|---:|
| 8 | 48 / 48 / 48 | 48 / 48 / 48 | 7.99 | 8.00 |
| 24 | 33 / 33 / 48 | 39 / 16 / 48 | 14.67 | 5.88 |
| 40 | 24 / 24 / 48 | 27 / 12 / 48 | 15.32 | 6.55 |

At 24/s, longer waiting admits more complete streams but leaves 23 of 39 completed streams outside the SLO. At 40/s, the short deadline records 24 timeouts, whereas the long deadline records 21 queue-full rejections. Neither configuration is universally optimal; a longer SLO or different service time could reverse the policy choice. This small, deterministic, finite experiment illustrates a tradeoff; it is not evidence that short queues are always best. Three repetitions do not establish statistical significance. Deadline order is not fully randomized: rate order rotates within each deadline; the deadline conditions use separate gateway lifetimes.

Additional evidence:
- [Pool probe](../results/pool_probe.json): 12 sequential synthetic HTTP requests used one upstream TCP connection.
- [Java probe](../results/java_cpu.json): 36/36 complete requests on each path. Median elapsed per 12-request run: 140.17 ms direct and 161.15 ms with an additional Java hop (~15.0% extra time); this is not a language comparison.
- [Backend fixture contract](../results/backend_contract_fixture.json): direct and gateway model discovery, nonstreaming and SSE usage pass; fixture usage is synthetic and cannot prove weight identity.

## 4. Audit and reproducibility

Evidence is in [summary](../results/repeated_open_loop_cpu.json) and [lossless raw data](../results/repeated_open_loop_cpu.json.gz). On 2026-12-02 an independent recomputation checked all 18 trials and 288 requests: status counts, successful streams, arrival-adjusted SLO counts, goodput, accepted + rejected = submitted, accepted = completed + failed + cancelled, drained flag, and equality of compressed and readable summary. No discrepancy was found in these checks. This is a consistency audit, not a rerun of the performance experiment; it does not independently prove server behavior beyond the recorded evidence.

From repository root, with compatible Python dependencies and JDK 21:
```sh
python -m pytest -q
python -m benchmarks.repeated_open_loop --requests 16 --repeats 3 --out artifacts/repeated.json
python -m benchmarks.java_probe --repeats 3 --out artifacts/java.json
python -m benchmarks.contract_fixture
```

For the real-backend gate, follow [acceptance protocol](backend_acceptance.md). Record the exact model revision and weight hash, engine version, device, dtype, token lengths, generation settings and workload before comparing direct and proxied paths. Record every failure and usage coverage. Keep different engine workloads separate; do not compare synthetic request rates with real token rates.

## 5. Literature alignment (selected foundational work)

- [DistServe, Zhong et al., OSDI 2024](https://www.usenix.org/conference/osdi24/presentation/zhong-yinmin) separates prefill and decode resources and evaluates capacity under both TTFT and TPOT SLOs. This lab shares the SLO-centered motivation, but measures first content and end-to-end latency over HTTP; it does not disaggregate GPUs or implement DistServe's metric.
- [Orca, Yu et al., OSDI 2022](https://www.usenix.org/conference/osdi22/presentation/yu) schedules at the model iteration level. The gateway here controls outstanding HTTP requests, not individual engine iterations.
- [PagedAttention/vLLM, Kwon et al., SOSP 2023](https://doi.org/10.1145/3600006.3613165) manages KV memory at the engine. A gateway connection pool is independent of KV-cache paging.

These are comparison points, not claimed implementations or reproduced paper results.

## 6. Acceptance gates and limitations

Local gateway and fixture, bounded admission and recovery: verified by CPU/JDK tests. Actual pretrained model, token-throughput comparison, XPU/CUDA, Docker build/run, TLS/auth, global quotas, real traffic and security review: pending. No public deployment. Current environment lacks Transformers and Docker, and DNS lookup to Hugging Face failed again. No additional paid resources or user hardware changes. Before production-like evaluation, add deadline/cancellation coverage, realistic arrival and prompt/output distributions, repeat longer runs and examine tails with sufficient observations.

## 7. Portfolio use

After independently reproducing and explaining the work, a defensible resume bullet is: "Built and tested a local model-serving gateway prototype with bounded admission, SSE streaming, connection pooling and Java proxy; evaluated queue-deadline tradeoffs across 288 synthetic HTTP requests with SLO-aware goodput." Say which code was AI-assisted and which parts you personally reproduced, changed or designed. Do not claim production traffic, real GPU throughput, Spring Boot deployment or independent authorship of unreviewed code.

## 8. Independent learning lab 9 — evidence review

Read `benchmarks/open_loop.py`, `benchmarks/slo.py` and `benchmarks/repeated_open_loop.py` before answering.

**Worked example.** At 24 requests/s and the 150 ms queue deadline, 39/48 complete and 16/48 meet SLO. Success rate = 81.25%; SLO attainment = 33.33%; 23 successful streams miss SLO. The shorter deadline improves SLO attainment by 17/48 = 35.42 percentage points, not by 17% (达标率的分母是所有请求).

**Independent coding task.** Read the gzip archive without using its summary field. For each trial recompute C, G and goodput, including launch lag. Verify counter conservation and group totals. Inject a copy of a row with an increased launch lag and check that SLO qualification changes if the first-content threshold is crossed. Never edit the committed evidence.

**Reference core** (run at repo root):
```python
import gzip, json
from collections import Counter
with gzip.open("results/repeated_open_loop_cpu.json.gz", "rt") as f:
    data = json.load(f)
counts = Counter()
for c in data["cases"]:
    good = sum(r["success"] and
               r["first_content_seconds"] + r["launch_lag_seconds"] <= c["first_slo"] and
               r["completion_seconds"] - r["scheduled_seconds"] <= c["e2e_slo"]
               for r in c["rows"])
    assert good == c["summary"]["slo_met"]
    counts[c["queue_timeout"], c["offered_rate"]] += good
assert sum(len(c["rows"]) for c in data["cases"]) == 288
assert counts[.025, 24] == 33 and counts[.15, 24] == 16
```
The corresponding calculation was executed as part of the evidence audit.

**Interview prompts with answers.** Why is 200 not enough? SSE can truncate after headers. Why not increase the queue indefinitely? Delay can violate SLO and hide overload. Why isn't 15 req/s a capacity claim? It came from finite synthetic traffic and includes client/loopback behavior. What would change with distributed workers? Local semaphores would not enforce a global quota.

**Research extension.** Pre-register a workload with random interarrival times, varied service lengths and two SLOs. Compare deadlines using the same seeds and report all requests, goodput and uncertainty. This is an independent task, not a completed experiment.
