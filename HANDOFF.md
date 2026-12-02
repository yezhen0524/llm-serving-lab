# Handoff — Serving Lab v0.4.0

Date: 2026-12-02. Independent repository: https://github.com/yezhen0524/llm-serving-lab (main). Previous verified remote head: 04374fc025e870f40b1f41a861c76a0c71382370. Read the latest remote head, README and STATUS before continuing; never overwrite unrelated user changes. This document does not embed its own commit hash.

## Evidence and scope
- V0.1–0.3: gateway, bounded admission, connection pool, cancellation, histograms and synthetic overload data in results/; V0.3 CI passed.
- V0.4: gateway forwards optional stream_options; benchmarks/slo.py parses SSE, uses server-reported usage only, reports goodput/SLO fraction over all requests. tests/test_slo.py adds three tests; local Linux CPU suite 15 passed. results/slo_mock_cpu.json is a real 3-request loopback mock smoke, not an LLM benchmark.
- No real LLM server or GPU verification; no inbound auth/TLS, multi-worker global quotas or production guarantees. Never claim mock fragments are tokens. CI status must be checked for the exact latest commit.

## Resume
1. Check main head, Actions and existing tests: python -m pytest -q. Use separate environments, no dependency changes on the user's laptop before 2026-12-20.
2. Start local gateway: python -m uvicorn serving.gateway:app --host 127.0.0.1 --port 8000. In another terminal: python -m benchmarks.slo --model mock --requests 3 --concurrency 2.
3. V0.5: Java gateway baseline, Docker/local deployment, contract tests; compare behavior and overhead, not assumed speed. Real pretrained service experiment remains pending; verify compatible engine and actual token counts first. Do not incur paid GPU usage without user approval.
4. Keep this repo separate from llm-inference-lab. Every version: record tests, raw data, limitations, commit and CI status, update HANDOFF.md/STATUS.md, and export a portable cross-repo checkpoint. Keep the two Git histories separate. No background execution between chats.
