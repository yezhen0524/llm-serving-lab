# Checkpoint — 2026-12-02

- Verified: 6 CPU tests, 24/24 real loopback HTTP mock requests, zero active/pending after test.
- Real upstream integration tested with HTTPX mock transport only; no GPU or pretrained model was used.
- Not implemented: actual continuous batching, KV cache management, Java gateway, auth/TLS, K8s, distributed routing, production observability. These are milestones, not current features.
- Next: verify on Windows, then use a real compatible model-serving backend and compare load; no manual action required before exams.

## v0.2.0 — verified on Linux CPU

- 10/10 tests; 48/48 mock HTTP requests; 12 sequential upstream requests over one TCP connection.
- Added lifespan-scoped connection pooling, cancellation-safe admission and stream cleanup; no retries on partial streams.
- Real-model upstream, GPU and production load testing remain pending.
