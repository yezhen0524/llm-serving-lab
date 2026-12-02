# Design and evaluation notes

## Scope and invariants

A single ASGI process admits at most `max_active + max_pending` outstanding admitted/waiting requests. `max_active` is enforced by a semaphore; queued requests time out independently. Pending includes tasks waiting for the permit (even a task about to acquire). The request gate remains held until stream termination rather than being released after returning the response object. Admission is not a token-aware batching scheduler or a requests-per-second rate limiter. Multiple workers would have independent limits. No global limit, distributed scheduler or GPU engine is implemented.

The client sends a model name. Only static administrator-configured upstream URLs are allowed; arbitrary request-provided URLs are not used. All upstream requests use a per-request HTTP client for the first baseline; connection pooling is a planned improvement. Streaming response errors after headers are sent cannot be translated into a different HTTP status. Relay completion counts successful iterator termination, not confirmed semantic completion; the load client separately checks for `[DONE]` and content. Real upstream cancellation and network disconnect behavior require integration testing. No inbound auth, quotas per user, TLS or request body size limiter; local development only.

## Metrics

- `serving_active`, `serving_pending`: local process gauges.
- Request counters by outcome. Rejections cover admission errors, not every HTTP error.
- Request duration sum/count includes admission wait for accepted requests. It is not a latency histogram.
- Client first-content latency is elapsed time until first nonempty SSE content delta; mock fragments are not tokens. For a real model this may approximate client-visible TTFT, depending on chunking.
- End-to-end latency includes HTTP streaming and queue delays. p99 uses nearest-rank empirical percentile; a 24-request smoke test is not a statistically reliable tail estimate.
- Throughput is successful requests / wall-clock duration. Benchmark is closed-loop, so it does not estimate open-loop arrival behavior.

## Acceptance tests and future evaluation

Current tests verify mock response, SSE, routing against a mocked upstream, queue rejection, queue timeout, simultaneous submissions and capacity recovery. The loopback load smoke uses actual Uvicorn/HTTP and synthetic responses. Neither is evidence of GPU inference throughput or production readiness.

Next: test disconnect while streaming, upstream mid-stream failure, deadline/cancellation propagation, reuse connections; add overload sweep with explicit failure rates; integrate an actual model server and tokenize with the matching tokenizer. Measure TTFT, TPOT and total throughput only with validated generation metadata. Use fixed request distributions, seeded prompts, warmups, multiple runs, raw results, hardware/software metadata and independent latency vs throughput analyses.
