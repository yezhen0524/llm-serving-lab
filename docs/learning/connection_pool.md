# Connection pooling and admission control

## Understand

An HTTP connection is not a request. Keep-alive allows sequential requests to reuse a TCP connection. A pool limits concurrent connections and avoids repeated setup. The admission semaphore limits work before it enters the upstream; a pool alone is not a bounded waiting queue.

## Trace

Follow `Admission.acquire`, `create_app.lifespan`, `chat.finish`, and `ManagedStreamingResponse.__call__`. Why must the permit be held until stream termination? Why should the response close but not the pooled client? What changes if we launch four ASGI workers?

## Exercise

With max_active=2, max_pending=3, and five outstanding requests, request six gets 429. If a queued request times out it gets 503. If one running stream disconnects, its response must close and capacity must become available again. Verify with `python -m pytest -q`.

## Reproduce

Run `python benchmarks/pool_probe.py`: a real local HTTP/1.1 server counts accepted TCP connections. The synthetic upstream returns fixed JSON; 12 requests used one connection in our run. This demonstrates reuse, not an LLM throughput improvement. Next, vary concurrency and connection limits; record failure rates and latency distributions.

## Interview check

Explain connection pooling vs continuous batching, backpressure vs rate limiting, why partial SSE responses cannot be blindly retried, and why single-process limits do not provide global quotas.
