# Lab 8 — Backend acceptance and system-design interview

**Learning objective.** Separate API compatibility (接口兼容性), model identity (模型身份), performance evidence and deployment readiness. A response with HTTP 200 is not enough: inspect the body, finish reason, SSE `[DONE]`, and server-reported usage. A compatible endpoint can still be a synthetic fixture. Passing this lab is not proof of pretrained weights or model quality.

## Worked example

A non-streaming response declares prompt_tokens=12, completion_tokens=8, total_tokens=20 and finish_reason=length; the requested maximum is 8. The usage arithmetic is consistent. If the total were 19, or completion_tokens were 9, fail the contract. In streaming mode, a first-content event and HTTP 200 without `[DONE]` must not count as a successful completed response. A gateway's `/v1/models` may just advertise configured model names; inspect the direct backend too.

## Source tour

Read `benchmarks/backend_contract.py`: `local_url` restricts the probe to explicit loopback HTTP `/v1` endpoints; `valid_usage` validates nonstream usage arithmetic; `inspect` checks model listing, a nonstream reply and the existing SSE probe. Stream usage currently checks a positive completion-token count within the limit, not full arithmetic or semantic correctness. Read `benchmarks/contract_fixture.py` and trace the real HTTP connection through `serving/gateway.py`. The fixture reports fabricated token counts; never report them as measured inference throughput.

## Independent coding task

Implement an acceptance gate from a saved contract report. Return true only if both routes passed, fixture is false, and a separate model-identity check is confirmed. Do not equate equal completion token counts with equal generated text. Try the included fixture report: expected result false even though its API contract passed.

### Reference answer (run from repository root)

```python
import json
from pathlib import Path

def acceptance(report, identity_verified):
    return (identity_verified is True and report.get('fixture') is False
            and report.get('passed') is True
            and all(report.get('routes', {}).get(route, {}).get('passed') is True
                    for route in ('direct', 'gateway')))

report = json.loads(Path('results/backend_contract_fixture.json').read_text())
assert report['passed'] and not acceptance(report, True)
```

Run `python -m benchmarks.contract_fixture`, then `python -m pytest -q tests/test_backend_contract.py`. On a separate branch, change the fixture to omit usage and verify the contract rejects it. Restore the original and rerun. Do not change the stored baseline results.

## Capstone: design a controlled real-model trial

Before running: record backend version, pinned model revision or local weight hash, tokenizer revision, dtype, device, model max context, generation arguments, gateway commit, admission parameters, workload seed, offered rates and SLO. On a loopback-only backend, run the direct/gateway contract; check actual model identity separately. Use the same backend/model and prompt/output constraints for both routes. Compare at least three repeats after warmup, with identical workload and explicitly reported rejected/failed requests. Report first-content latency, success/SLO, goodput and usage coverage; token throughput requires complete server usage. Do not mix direct and gateway experiments with changing model sizes or concurrent workloads. If model authentication is required, use a supported local protected test setup; the current probe has no inbound credential option. No downloads or paid GPU without approval; no public demo deployment.

## Interview practice and reference answers

**Why can HTTP 200 be a failed request?** SSE headers are sent before completion; later disconnect or timeout can truncate the stream. Require an application completion signal and validate usage where necessary.

**Why compare direct and gateway paths?** This isolates the additional service layer's compatibility and overhead under controlled conditions; it does not compare languages or inference engines.

**What would you measure first under overload?** Offered requests/s, completion rate and SLO goodput over all submitted requests, then latency quantiles for successful requests, rejection reasons and queue/active gauges. Success-only latency may hide failures.

**What remains before production?** Auth/TLS, quotas across workers, size/timeout limits, reliability and observability at scale, deployment checks, load/availability and security review. A passing local contract does not certify these.
