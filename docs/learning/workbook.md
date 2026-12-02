# Model Serving Systems — guided workbook

This workbook follows the actual Serving Lab implementation. English terminology is intentional; Chinese annotations explain the reasoning. Finish one lesson before reading its answers. Code changes for exercises should be made on a separate local branch after the exams; do not modify the benchmark baseline. Prerequisites: HTTP, Python async/await and basic Java. All numeric teaching examples are illustrative unless linked to an experiment.

## Lesson 1 — Request lifecycle and streaming

**Concept.** A model-serving system accepts a request, validates it, controls admission, selects a backend and relays generated content. The engine executes model inference; the gateway manages service behavior. SSE (Server-Sent Events) sends text events over an HTTP response. A blank line terminates an event; an event may contain multiple `data:` lines. A network chunk is not an event and an event is not necessarily a token. HTTP 200 confirms response headers, not successful completion of the stream.

中文：网关负责接入和保护服务，引擎负责模型计算。流式输出不是“每个 TCP 包等于一个 token”。如果上游中途失败，已经发送的 200 状态码不能撤回，必须用协议完成标记判断。

**Worked example.** Client sends a streaming chat request at t=0. First nonempty content arrives at 80 ms, last content at 200 ms, `[DONE]` at 210 ms. First-content latency is 80 ms and E2E is 210 ms. If server reports 5 completion tokens, the request generated 5 tokens. Without usage, do not infer tokens from the count of text events. If DONE is missing, the current probe counts the request as failed even with HTTP 200.

**Source tour.** Open `ChatRequest`, `create_app.chat`, `mock_stream`, `relay` and `ManagedStreamingResponse` in `serving/gateway.py`. Follow the mock path and a configured upstream path; find how `stream_options` is forwarded. Then read `benchmarks/slo.py:probe` for parsing, usage and completion validation.

**Run.** Terminal 1: `python -m uvicorn serving.gateway:app --host 127.0.0.1 --port 8000`. Terminal 2: `python -m benchmarks.slo --model mock --requests 3 --concurrency 2`. Inspect `artifacts/slo.json`: successful streams, first-content time, `usage_coverage=0`, token throughput null. Use an HTTP client to inspect `/v1/models` and `/metrics`. Stop the local server afterward.

**Practice.** A stream sends `data: {"choices": []}` followed by a blank line, then a content event, then closes without DONE. Does the empty event count as first content? Is the request successful? Why is retrying a partially emitted response risky?

**Reference answer.** No; first content is the first nonempty `delta.content`. Missing DONE makes the stream unsuccessful. A retry can duplicate output, violate ordering and consume additional upstream work; a retry policy must know whether any content was emitted. See `tests/test_slo.py`.

## Lesson 2 — Admission, backpressure and connection pooling

**Concept.** Concurrency bounds simultaneous work, not arrivals per second. Admission Control checks whether active + pending fits the total capacity; a semaphore gates execution. A bounded queue prevents unlimited resource growth. Connection pooling reuses TCP connections; it does not replace admission control. Backpressure means downstream capacity constrains upstream work. The current gateway limits one process, not a distributed fleet.

中文：队列长度、并发上限、限流、连接数是四个不同指标。连接池只能解决连接复用，不能防止所有请求都堆在等待队列中。

**Worked example.** Two active slots, two waiting slots, queue deadline 40 ms. A/B occupy both slots at t=0. C/D arrive at t=10 and wait. E arrives at t=20 while all four places are occupied: 429. If no permit is released by t=50, C/D receive 503. If A completes at t=35, a waiting request may acquire the freed permit before its timeout. Under cancellation, pending must decrement and active must not become negative. With four independent workers, two active slots per process imply at most eight active slots if all are used, not a global cap of two.

**Source tour.** `Admission.acquire` checks outstanding work, increments pending, waits with AnyIO timeout, increments active, then decrements pending in finally. `chat.finish` is idempotent and releases after response close; `ManagedStreamingResponse` handles unfinished iteration. `lifespan` creates one pooled HTTPX client; responses close individually. Read `tests/test_gateway.py`, `tests/test_lifecycle.py`, then `benchmarks/pool_probe.py` (12 sequential requests reused one TCP connection in the recorded V0.2 experiment).

**Practice.** Predict what happens if a developer releases the permit when returning the StreamingResponse rather than when streaming ends. Write a test plan for one active slot, zero waiting slots and two simultaneous requests. Which status is expected for the second request?

**Reference answer.** The permit would be released while upstream work still runs, breaking the concurrency limit. Hold the first stream open, issue a second request, expect 429, close or finish first, then verify third succeeds and active/pending return to zero. Run `python -m pytest -q tests/test_gateway.py tests/test_lifecycle.py`.

## Lesson 3 — Latency, throughput, goodput and metrics

**Concept.** Request throughput = successful requests / elapsed seconds. SLO (Service-Level Objective) attainment = all requests meeting the chosen success and latency criteria / all submitted requests. Goodput = SLO-compliant requests / elapsed seconds. P99 is a tail percentile, not maximum in general; this repo uses nearest rank for raw samples. Histogram buckets are cumulative and do not reconstruct individual latencies. Server duration and client-perceived latency have different boundaries.

**Worked example.** Over ten seconds, 100 requests are submitted, 90 succeed, 70 meet SLO. Successful throughput = 9 req/s; goodput = 7 req/s; SLO fraction = 70%; success rate = 90%. If four latencies are 10,20,30,100 ms, nearest-rank p99 is 100 ms. If two buckets are le=0.1 count 4 and le=0.2 count 7, there are three samples in (0.1,0.2].

**Source tour.** `serving/metrics.py:Histogram` records cumulative bucket counts; `serving/gateway.py:metrics` exports active/pending and outcomes; `benchmarks/slo.py:summarize` counts failures against the SLO. The gateway's duration histogram counts finalized accepted requests, not admission rejections; first-content latency is not guaranteed token-level TTFT. `/healthz` is liveness, not model readiness.

**Practice.** Compare A: 20 requests, 20 success, 16 SLO passes in 2 s, and B: 20 requests, 8 success, 8 SLO passes in 1 s. Which has higher success fraction? Which has higher goodput? Why is reporting only success-only p99 misleading?

**Reference answer.** A success 100% vs B 40%; both goodput 8 req/s. A has 80% SLO vs B 40%. B may rapidly reject long requests; its successful subset is biased. Run `python -m pytest -q tests/test_metrics.py tests/test_slo.py` and inspect `results/overload_cpu.json`.

## Lesson 4 — Java relay, deadlines and recovery

**Concept.** JDK virtual threads make blocking code easier to scale in thread count but do not make GPU work unlimited. The Java baseline is an additional loopback proxy to a fixed Python endpoint, not a replacement of the Python router. Separate outstanding and active semaphores bound admitted work. The idle read deadline bounds each upstream body read, not total response time, downstream writes or inbound body reads.

**Worked example.** A proxy receives one content event then the upstream sends no bytes for 2 s. With idle deadline 1 s, the next blocked read times out, the proxy cancels its read future and closes the upstream stream. If headers were already sent, the client can see 200 without DONE. A fresh request should be able to acquire the released permit. If the upstream keeps sending bytes every 0.9 s, the 1 s per-read deadline need not terminate the whole stream.

**Source tour.** `java/Gateway.java`: constructor, `handle`, `readWithDeadline`, `finally`. Trace `outstanding` and `active` separately, including the 413 request-size path. `tests/test_java_stream.py` checks early streaming, 429, stalled-read and client-disconnect recovery. Explicit HTTP/1.1 fixed the observed Java-to-Uvicorn 422; do not infer a general HTTP/2 defect. Dockerfile remains unbuilt in this environment.

**Practice.** Why can a downstream disconnect fail to be detected immediately? What if a new virtual thread is created per blocked read? Can a 200 status safely be translated to 502 after content is sent?

**Reference answer.** While waiting on upstream data the proxy may not write and observe the closed downstream socket. Each read task introduces overhead and relies on correct cancellation/close behavior; virtual threads are not unlimited work capacity. Once headers are sent, the status cannot be changed; client must check completion. Run `python -m pytest -q tests/test_java_gateway.py tests/test_java_stream.py` with JDK 21, then `python -m benchmarks.java_probe --repeats 1`. A skipped Java test is not a pass.

## Lesson 5 — Open-loop vs closed-loop load

**Concept.** Closed-loop clients issue new work after completing earlier requests; this can reduce offered load when latency rises. Open-loop arrivals are scheduled independently of completion; fixed-rate arrivals use target time i/rate. The load generator can be late, so record launch lag. V0.7 includes that lag in SLO calculations and uses elapsed time through drain for goodput. This finite workload is not a steady-state capacity estimate.

**Worked example.** Rate 40/s gives targets 0,25,50,75 ms. A request scheduled at 50 ms actually launches at 56 ms and sees first content 20 ms later. Its arrival-to-content latency is 26 ms. If it completes at 190 ms, arrival-to-completion is 140 ms. With 11 SLO passes among 24, attainment=45.83%; elapsed 0.732 s gives approximately 15.0 good requests/s.

**Source tour.** `benchmarks/open_loop.py:run` schedules each request, preserves client timing, records planned/launch/completion timestamps, then builds adjusted rows for `summarize`. `tests/test_open_loop.py` checks independent arrivals and rejection handling. Use `results/open_loop_cpu.json` and the full gzip rows. In the recorded synthetic run, offered rates 8/16/40 gave 24/24/11 successes; at 40, 13 timed out in queue. This is not a measured LLM capacity.

**Practice.** Set an SLO of 25 ms for first content in the worked example. Does it pass? Is 40/s the measured goodput? Why do we include drain time? Design a fair comparison of two admission policies.

**Reference answer.** It fails (26 ms). Offered rate is not achieved goodput. Drain includes work outstanding after last arrival. Use identical arrival schedule, prompts, token counts, hardware, duration and warmups; repeat, report all failures, launch lag, raw latencies and goodput. For a real model also record tokenizer usage, TTFT/TPOT, model revision and GPU resources. Run `python -m pytest -q tests/test_open_loop.py` and reproduce the loopback experiment using the command in the root README.

## Lesson 6 — Interview and independent project extension

Explain the design in two minutes: request enters validated API, bounded admission limits outstanding work, shared HTTP client routes to a fixed configured backend, SSE relays without buffering whole output, cleanup releases resources, metrics support SLO analysis. Java is a measured extra proxy hop. This project has no verified real LLM throughput, no global distributed quota, no inbound authentication/TLS, no production security guarantee; it is local-only.

**Design exercise.** Propose per-model capacity and circuit breaker support. Define invariants before coding: each model has a distinct limit, total capacity remains bounded, failure policy does not retry partial streams, model names are bounded-cardinality labels. Include tests for cancellation, overload isolation, upstream failure and recovery. Do not claim completion until implemented and tested.

**Self-check (answer aloud).** (1) Why is an async HTTP client useful? (2) Difference between queue wait and upstream idle timeout? (3) Why are mock text fragments not tokens? (4) Why might p99 fall during overload? (5) How would you test a real model? Answers: (1) reuse connections and allow concurrent IO; (2) before admission versus stalled response read; (3) only a matching tokenizer or server usage defines token counts; (4) rejection changes sample composition; (5) pin model and workload, exercise real endpoint, verify output/usage, report raw results and hardware metadata.

**Exit checklist.** Reproduce the CPU test suite, explain every failure status with an example, trace one SSE request in source, independently write one test on a new branch, interpret the actual open-loop data and state three limits. Only then add the project to a resume using verified achievements rather than untested production claims.

## Next practical lab (V0.8)

Continue with [the independent coding lab](practice_v080.md): work through the example, write your solution before reading the reference, run its tests, then try the extension.
