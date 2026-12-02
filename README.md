# LLM Serving Lab

A local-first inference gateway for studying real model-serving systems: admission control, streaming, routing, observability and load testing. Independent from the inference-research repository. Status: v0.9.0 engineering baseline; not a production-ready platform.

## Architecture

```text
HTTP client / load generator
          |
OpenAI-compatible chat API subset (FastAPI)
          |
Bounded admission + queue timeout
          |
Model-name routing ----> local synthetic mock
          |-------------> configured OpenAI-compatible inference service
          |
Gateway metrics + benchmark JSON
```

## Run on Windows or Linux (CPU; no model download)

Use a separate Python environment if dependencies are missing; do not change the existing GPU environment solely for the gateway.

```powershell
python -m pip install -e ".[test]"
python -m pytest -q
python -m uvicorn serving.gateway:app --host 127.0.0.1 --port 8000
```

In another terminal:

```powershell
python benchmarks/load.py --requests 24 --concurrency 4 --out artifacts/load.json
Invoke-RestMethod http://127.0.0.1:8000/healthz
```

The `mock` model emits fixed synthetic text fragments. It is not a language model and its measured request rate cannot be interpreted as LLM token throughput. Tests and load measurements require no model downloads or credentials. See `results/mock_cpu_load.json` and `results/mock_cpu_metrics.txt` for an actual local HTTP run.

## Connect a real serving engine later

Provide a model ID matching the upstream model ID, and an API base URL ending in `/v1`. The gateway forwards a bounded subset of chat fields and raw upstream SSE. Example configuration (PowerShell):

```powershell
$env:SERVING_UPSTREAMS = '{"my-model":"http://127.0.0.1:9000/v1"}'
$env:SERVING_MAX_ACTIVE = '2'
$env:SERVING_MAX_PENDING = '8'
$env:SERVING_QUEUE_TIMEOUT = '2'
python -m uvicorn serving.gateway:app --host 127.0.0.1 --port 8000
```

Use `python benchmarks/load.py --model my-model` only after a real upstream is running. `SERVING_UPSTREAM_KEY` is optional and applies to configured upstreams; never commit secrets. No automatic external calls occur in mock mode. Do not expose this service publicly: it has no inbound authentication or TLS, no production security hardening, and no global distributed quota. Default is loopback-only.

vLLM's official GPU installation requires Linux and has XPU-specific requirements. For the Windows laptop, leave the gateway native and select a compatible backend after validating the XPU environment. Do not assume vLLM or SGLang works on native Windows. Use Linux/WSL or a remote supported GPU only after device/driver compatibility checks.

## Implemented and verified

- `/healthz`, `/v1/models`, `/v1/chat/completions`, `/metrics`.
- Streaming (SSE) and nonstreaming mock output, model routing, upstream HTTP/SSE relay, status/error mapping.
- Single-process bounded admission; 429 when full and 503 on admission timeout. Release capacity on completion, failure and cancellation paths.
- Ten automated CPU tests (including simultaneous admission) and 24 actual loopback HTTP streaming requests at concurrency four.
- Closed-loop benchmark recording request IDs, status, error, first content latency, total latency, p50/p99, success rate and request throughput. No synthetic tokens-per-second metric.

See [design notes](docs/design.md) for scope, risks, metric semantics and next milestones.

## v0.2.0 validation

- One HTTPX client per application lifespan; ASGI stream finalizer closes upstream responses and releases permits on disconnect or error.
- CPU regression: 10 tests; 48/48 mock HTTP requests; pool probe: 12 sequential HTTP requests over one upstream TCP connection. See `results/` and `docs/learning/connection_pool.md`.
- Run `python benchmarks/pool_probe.py` for an independent local synthetic upstream check. No real model used.

## Roadmap

1. Add structured logs, readiness and histogram metrics; extend disconnect tests to more real clients.
2. Add a real model-serving backend and controlled benchmark for input/output token lengths, TTFT/TPOT, throughput and GPU memory; use reference engine scheduler rather than duplicate it.
3. Add a Java/Spring Boot gateway or demonstrate equivalent production controls after the Python baseline is validated; compare measured overhead instead of assuming language choice determines throughput.
4. Add per-model admission, cost-aware routing, retries only where safe, circuit breaking, observability dashboards, Docker/K8s deployment and an explicit security model. Benchmark under overload and verify recovery.

References: [vLLM installation](https://docs.vllm.ai/en/stable/getting_started/installation/gpu/), [FastAPI streaming responses](https://fastapi.tiangolo.com/advanced/custom-response/).

## v0.3.0: overload and observability

`python -m benchmarks.overload --out artifacts/overload.json` runs a real local HTTP sweep against the synthetic backend with two active and two waiting slots. The gateway now exports cumulative admission-wait and finalized-request-duration histograms plus bounded rejection-reason counters. CPU tests: 12. See `results/overload_cpu.json` and `docs/learning/overload.md`. A successful-request percentile excludes failures and is not an end-to-end availability measure.

The committed `results/overload_cpu.json` is a readable summary; `results/overload_cpu.json.gz` preserves every original row/trace losslessly. Reproduction commands write uncompressed full JSON.

## v0.4.0: usage-aware SLO probe

`python -m benchmarks.slo --model mock --requests 3 --concurrency 2` against the running gateway verifies the probe. For a compatible real model endpoint, set `SERVING_UPSTREAMS` and use its model name instead. The probe requests `stream_options.include_usage`, parses complete SSE events, and counts all submitted requests in SLO attainment. Token throughput is null unless every successful stream reports completion-token usage. Client first-content latency is not necessarily token-level TTFT. This release adds the integration/measurement path, not a verified pretrained model deployment. See [handoff](HANDOFF.md).

## v0.5.0: independent Java gateway baseline

JDK 21 (no Maven dependencies): `javac -d artifacts/java java/Gateway.java`, then `java -cp artifacts/java Gateway 8001 http://127.0.0.1:8000/v1/chat/completions 2 2 2000` with the Python gateway running. The proxy uses explicit HTTP/1.1, bounded admission, streamed bytes, and fixed loopback upstream. `python -m benchmarks.java_probe` compares direct versus extra Java hop against the same mock; see `results/java_cpu.json` and lossless `results/java_cpu.json.gz`. Local 17 tests passed, including two real Java HTTP contract tests. Dockerfile not built; no Spring Boot, real model or GPU verification. See `docs/learning/java_gateway.md` and `HANDOFF.md`.

## v0.6.0: Java stream read deadline

Optional sixth Java CLI argument `read-idle-ms` (default 30000) bounds each upstream body read after headers. Timeout cancels the read and closes the stream; the client may see HTTP 200 with incomplete SSE, so check DONE. No retry after partial content. Actual loopback tests verify early streaming, 429, stalled-read recovery and downstream disconnect recovery by deadline. 20 tests passed; Java-to-Uvicorn smoke 12/12 per path. Raw data in `results/java_v06_smoke.json.gz`. This is not a total stream, downstream write or request body deadline. Immediate disconnect detection while blocked is not guaranteed. Docker remains unbuilt; no real model/GPU or production verification.

## v0.7.0: fixed-rate load and learning workbook

Open-loop benchmark: start the gateway with `SERVING_UPSTREAMS='{}' SERVING_MAX_ACTIVE=2 SERVING_MAX_PENDING=2 SERVING_QUEUE_TIMEOUT=.04 SERVING_MOCK_DELAY=.02 python -m uvicorn serving.gateway:app --host 127.0.0.1 --port 8000` (Linux shell; set equivalent env vars in PowerShell). Then run `python -m benchmarks.open_loop --rate 8 16 40 --requests 24`. Scheduled arrivals are independent of completion; launch lag contributes to SLO. Recorded mock success counts 24/24/11; at 40/s, 13 admission timeouts. Goodput includes drain. See `results/open_loop_cpu.json` and the gzip archive. 22 local tests passed. No real LLM throughput or production capacity claim.

Study [Learning roadmap](docs/learning/README.md) and [six-lesson workbook](docs/learning/workbook.md): concepts, worked examples, source tours, exercises, reference answers and reproducible commands.

## v0.8.0: repeated open-loop deadline experiment

`python -m benchmarks.repeated_open_loop` runs isolated 25/150 ms queue deadlines, rates 8/24/40 requests/s, three repeats of 16 requests per cell (288 formal requests). All admitted/rejected/finalized counters reconcile and each trial drains. At 24/s, HTTP successes are 33/39 but SLO successes 33/16 per 48 requests (short/long deadline). At 40/s SLO successes 24/12. First-content SLO 100 ms and end-to-end SLO 300 ms; goodput includes drain. See `results/repeated_open_loop_cpu.json` and lossless raw archive, plus [independent practice](docs/learning/practice_v080.md). Synthetic loopback HTTP, finite workload, not real LLM throughput. Transformer dependencies/model weights unavailable in the Linux container; DNS resolution to Hugging Face failed. Docker CLI absent; real-model and deployment validation remain pending.

## v0.9.0: backend contract

`python -m benchmarks.contract_fixture` verifies direct and gateway model listing, nonstream and SSE usage/termination against a real loopback synthetic fixture. The opt-in `benchmarks.backend_contract` checks a user-configured local backend; passing does not prove model identity. 28 CPU/JDK tests passed. See [acceptance protocol](docs/backend_acceptance.md) and [Lab 8](docs/learning/practice_v090.md). Actual pretrained backend, Docker and GPU still pending.

## Evidence review (v0.9.0 code freeze)

Read [the engineering report and independent Lab 9](docs/technical_report.md): audited raw data, literature alignment, acceptance gates, and portfolio claims. No new runtime release or real-model claim.
