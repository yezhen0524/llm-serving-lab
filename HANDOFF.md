# Handoff — Serving Lab v0.8.0

Date: 2026-12-02. Independent repository https://github.com/yezhen0524/llm-serving-lab (main). Parent remote: 20a60f3cc9b322f279eb252b00fb696948304489. Verify latest head and exact CI before editing.

- V0.1–0.7: gateway, SSE/admission/connection pool, overload metrics, usage-aware SLO, JDK21 proxy/read deadline, open-loop benchmarking and six-lesson workbook. Historical evidence in STATUS.md and results/.
- V0.8: `benchmarks/repeated_open_loop.py`, `tests/test_repeated_open_loop.py`, `results/repeated_open_loop_cpu.json`/`.gz`. Actual 288 formal mock HTTP requests, two queue deadlines (25/150 ms), rates 8/24/40, 3 repeats of 16. All trials drain, metric deltas reconcile. SLO counts at 24/s 33/16 and 40/s 24/12 out of 48 for short/long deadlines. Do not equate successes to SLO or finite workload to production capacity.
- Learning: [index](docs/learning/README.md), workbook and [Lab 7](docs/learning/practice_v080.md), includes worked example, two independent coding exercises, executed reference snippets and challenge.
- Resume `python -m pytest -q` with JDK21; `python -m benchmarks.repeated_open_loop --requests 16 --repeats 3`. Next: actual pretrained service integration when compatible local endpoint/weights become available; explicit resource limits, Docker validation, security boundaries, realistic loads. Linux environment lacks Docker/Transformers and Hugging Face DNS lookup failed. No actual pretrained endpoint or accelerator validation. No public deployment, no paid GPU or manual laptop operations before Dec 20. Maintain separate repositories; update status/handoff, exact CI, source ZIP, Git bundle and portable Chinese index every round.

Local full regression: 25/25 passed. Remote CI must be checked for the exact latest commit.

## v0.9.0 checkpoint (supersedes earlier next steps)

Parent remote: `750bad142d53399be62a8b278a2d1ce163effc22`. Verify current main and CI before editing. 28 local tests passed; run `python -m pytest -q`, `python -m benchmarks.contract_fixture`. Read `docs/backend_acceptance.md`, `docs/learning/practice_v090.md`, `results/backend_contract_fixture.json`. Fixture contract passes both actual HTTP paths; usage is synthetic, and API success does not prove weight identity. Actual pretrained model service, Docker, deployment/auth/TLS, GPU and production load remain pending. No Transformers, Docker or Hugging Face DNS in current container; do not claim real-model execution. Next: verify pinned pretrained weights and compatible engine when available; prepare reproducibility report and independent learning review; do not label v1.0 until relevant real-model gates pass. No laptop intervention before Dec 20 or paid GPU without approval. Keep separate repositories, save actual results, commit/CI, source archive and transfer index.

## Evidence review — 2026-12-02

Read `docs/technical_report.md` (engineering report, literature, audit and Lab 9) before resuming. Code freeze parent `159c4d9d86f6da3b79fcc58a7721695c07d390d9`; local 28/28 rerun and raw-data audit passed. Check exact latest remote CI; docs-only checkpoint, no v1.0 claim. Next: actual pretrained endpoint and deployment gate, or independently study/reproduce after Dec 20. Do not invent benchmark results or incur paid compute. Keep separate repo and save portable migration index.
