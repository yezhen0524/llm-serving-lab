# Checkpoint — 2026-12-02

- Verified: 6 CPU tests, 24/24 real loopback HTTP mock requests, zero active/pending after test.
- Real upstream integration tested with HTTPX mock transport only; no GPU or pretrained model was used.
- Not implemented: actual continuous batching, KV cache management, Java gateway, auth/TLS, K8s, distributed routing, production observability. These are milestones, not current features.
- Next: verify on Windows, then use a real compatible model-serving backend and compare load; no manual action required before exams.

## v0.2.0 — verified on Linux CPU

- 10/10 tests; 48/48 mock HTTP requests; 12 sequential upstream requests over one TCP connection.
- Added lifespan-scoped connection pooling, cancellation-safe admission and stream cleanup; no retries on partial streams.
- Real-model upstream, GPU and production load testing remain pending.

## v0.3.0 — Linux CPU

- 12/12 tests. Real closed-loop synthetic HTTP sweep: 24 requests per case at concurrency 1/2/4/8; success counts 24/24/6/2 respectively. 429 indicates queue full; 503 indicates admission timeout. All cases drained; no production or GPU throughput claim.
- Prometheus histogram exposition and rejection reason counters added. Real upstream, open-loop workloads, multi-worker quotas, XPU/CUDA and Java implementation remain pending.

## v0.4.0 — Linux CPU

- 15/15 pytest tests passed; mock loopback HTTP smoke 3/3 success and 3/3 within configured SLO, no token usage reported. MockTransport verifies usage forwarding, multi-line SSE, missing usage and truncation.
- Real pretrained endpoint and GPU measurements not yet verified. No changes to user hardware or paid resources.

## v0.5.0 — Linux CPU / JDK 21

- 17/17 pytest cases (including 2 Java loopback contract tests). Direct versus Java hop: 36/36 successes per path; median 12-request elapsed 0.140166336 s direct, 0.161147472 s via Java. Three measured repeats plus two warmups per path, concurrency two, synthetic backend only.
- First Java-to-Uvicorn run returned 422 with default HTTP negotiation; explicit HTTP/1.1 resolved it. Docker template unbuilt; no Maven/Spring Boot or production readiness claim.

## v0.6.0 — Linux CPU / JDK 21

- 20/20 tests (three new real Java HTTP tests). Upstream first event arrives before completion; full admission rejects with 429; stalled body read and downstream disconnect recover the sole slot by idle deadline. Java-to-Uvicorn one-repeat smoke: 12/12 successes on each path.
- Read timeout is not total response deadline; no guarantee of immediate disconnect detection during read, downstream writes or body reads. No retry of partial response; client must check SSE DONE. No Docker CLI, real model, GPU or public deployment.

## v0.7.0 — Linux CPU / JDK 21

- 22/22 local pytest tests passed; fixed-rate open-loop HTTP experiment with 24 requests per offered rate 8/16/40, success 24/24/11, SLO fraction 100%/100%/45.83%, goodput 8.00/15.34/15.03 requests/s. 13 queue timeouts at 40; drained active/pending=0. Synthetic backend only, no token throughput. Raw gzip and summary in results/.
- Six-lesson learning workbook and roadmap added. No Docker CLI, Transformers/pretrained endpoint or GPU; deployment remains unverified. No laptop or paid compute used.

## v0.8.0 — Linux CPU / JDK21

- Added repeated fixed-rate benchmark, metric reconciliation, aggregate goodput/range and three tests. Formal 288 local HTTP requests; every trial drained and metrics reconciled. SLO fraction for 25 ms deadline at 8/24/40/s: 100%/68.75%/50%; for 150 ms: 100%/33.33%/25%. Success and goodput are distinct. Three short repeats per cell; not a production capacity estimate.
- Learning lab 7: hand calculation, raw-data recomputation, policy selection, independent extension. Reference Python blocks executed.
- Transformers absent; no pretrained model verified, Hugging Face DNS lookup failed. Docker not present. No paid resources or user hardware changes.

Local full regression: 25/25 passed. Remote CI must be checked for the exact latest commit.

## v0.9.0 — Linux CPU / JDK21

- 28/28 pytest. Actual direct/gateway loopback fixture contract passed both routes; negative tests reject missing usage/model and invalid counts/URLs. Fixture token counts are fabricated; no pretrained model run.
- Added real-backend acceptance protocol and Lab 8. No Transformers/Docker, HF DNS unavailable; real-model/GPU/deployment gates pending.

## Evidence review — 2026-12-02 (v0.9.0 code freeze)

- Reran 28/28 local tests. Independently reconciled 18 trials and 288 saved HTTP requests with raw status, SLO, goodput, counters and drain evidence. Engineering report and Lab 9 added in docs/technical_report.md. No runtime code changed; pretrained/Docker/GPU gates pending.
