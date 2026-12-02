# Handoff — Serving Lab v0.8.0

Date: 2026-12-02. Independent repository https://github.com/yezhen0524/llm-serving-lab (main). Parent remote: 20a60f3cc9b322f279eb252b00fb696948304489. Verify latest head and exact CI before editing.

- V0.1–0.7: gateway, SSE/admission/connection pool, overload metrics, usage-aware SLO, JDK21 proxy/read deadline, open-loop benchmarking and six-lesson workbook. Historical evidence in STATUS.md and results/.
- V0.8: `benchmarks/repeated_open_loop.py`, `tests/test_repeated_open_loop.py`, `results/repeated_open_loop_cpu.json`/`.gz`. Actual 288 formal mock HTTP requests, two queue deadlines (25/150 ms), rates 8/24/40, 3 repeats of 16. All trials drain, metric deltas reconcile. SLO counts at 24/s 33/16 and 40/s 24/12 out of 48 for short/long deadlines. Do not equate successes to SLO or finite workload to production capacity.
- Learning: [index](docs/learning/README.md), workbook and [Lab 7](docs/learning/practice_v080.md), includes worked example, two independent coding exercises, executed reference snippets and challenge.
- Resume `python -m pytest -q` with JDK21; `python -m benchmarks.repeated_open_loop --requests 16 --repeats 3`. Next: actual pretrained service integration when compatible local endpoint/weights become available; explicit resource limits, Docker validation, security boundaries, realistic loads. Linux environment lacks Docker/Transformers and Hugging Face DNS lookup failed. No actual pretrained endpoint or accelerator validation. No public deployment, no paid GPU or manual laptop operations before Dec 20. Maintain separate repositories; update status/handoff, exact CI, source ZIP, Git bundle and portable Chinese index every round.

Local full regression: 25/25 passed. Remote CI must be checked for the exact latest commit.
