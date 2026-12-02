# Serving Lab — guided learning / 学习路线

Goal: explain, implement, test and defend a model-serving gateway, not merely run an API. Study in English first; Chinese notes clarify difficult points. Work through each lesson in the order: concept → worked example → source → exercise → reference answer → run. Before Dec 20, no manual setup is required.

## Recommended sequence (about 12–16 focused hours, flexible)

| Lesson | Topic | Source and companion notes | Evidence of mastery |
|---|---|---|---|
| 1 | Model serving, HTTP and SSE | `serving/gateway.py`, `benchmarks/slo.py` | explain a request end to end |
| 2 | Admission and connection pooling | [connection pool](connection_pool.md) | predict 429/503 and prove release |
| 3 | Overload, metrics and SLO | [overload](overload.md) | compute goodput and interpret p99 |
| 4 | Java proxy and failure recovery | [Java gateway](java_gateway.md), [stream deadline](stream_deadline.md) | trace a disconnect and test it |
| 5 | Open-loop benchmarking | `benchmarks/open_loop.py`, `results/open_loop_cpu.json` | compare offered rate and goodput |
| 6 | Production boundaries and interview | `HANDOFF.md` | defend tradeoffs without overclaiming |

Read [the workbook](workbook.md) for all six lessons with worked examples, exercises, reference answers and reproducible commands. The earlier companion notes preserve each version's original findings. Run commands from the repository root in an isolated compatible environment. No external service, GPU or model download is needed for lessons 1–5. Do not expose the demo server to a public network.

## V0.8 independent coding lab

Read [the new practice lab](practice_v080.md) after the core workbook. It includes a worked hand calculation, two independent coding tasks, runnable reference solutions and an open challenge.

## V0.9 capstone and interview lab

Read [the new capstone](practice_v090.md) after the previous practical lab. It includes a worked calculation, independent coding task, verified reference snippet, controlled research/design exercise and interview questions with answers.

## Lab 9 — evidence review and portfolio defense

Read [the engineering report, section 8](../technical_report.md#8-independent-learning-lab-9--evidence-review). Recompute SLO from raw data, defend the design and propose one controlled extension before making a resume claim.
