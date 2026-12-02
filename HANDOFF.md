# Handoff — Serving Lab v0.5.0

Date: 2026-12-02. Independent repository https://github.com/yezhen0524/llm-serving-lab (main). Previous verified remote head: ad82e669bf2867286d87568235d3a3544626dbb8. Verify current head and CI before editing.

- V0.1–0.4: Python gateway, bounded admission, SSE, pooling, histograms, overload and usage-aware SLO probe; V0.4 CI passed.
- V0.5: `java/Gateway.java` JDK 21 loopback proxy, virtual threads, semaphores, body size limit, HTTP/1.1, response streaming. `tests/test_java_gateway.py` compiles and exercises real HTTP; total 17 local pytest passed. `benchmarks/java_probe.py` compares direct mock vs extra proxy hop, 36 successful requests each, median 0.140166336/0.161147472 s for 12-request runs. Raw gzip and summary in results/. First default negotiation produced 422, fixed with HTTP/1.1. Not a language comparison or real LLM throughput.
- `java/Dockerfile` is unbuilt (no Docker); no Maven/Spring Boot, real model, GPU, auth/TLS, global quota or idle stream timeout. Fixed loopback endpoint only. No public deployment. Read learning notes.
- Resume: `python -m pytest -q` with JDK 21 (CI installs JDK); `python -m benchmarks.java_probe`. Next: stronger streaming/disconnect contracts and real-model service smoke when backend available; actual Docker validation and security before deployment; consider Spring Boot only with dependency access. No paid GPU or laptop changes before Dec 20. Update STATUS/HANDOFF, exact commit and CI, source ZIP and Chinese cross-dialog index each round. Keep repositories independent.
