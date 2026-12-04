# Queue discipline and deadline attainment

Can a queue look better on average while long requests become less likely to meet their deadline? This is a deterministic discrete-event simulation for investigating that question. It is separate from the measured SmolLM2 HTTP observations in the sibling experiment.

## Reproduce

Run `python experiments/queue_replay/replay.py` from the repository root with Python 3 and the standard library. The script runs hand-checkable ordering and overflow cases, verifies conservation and non-overlap, regenerates paired_results.csv and prints paired comparisons. Each seed supplies 500 arrivals. Across three offered loads, two prediction settings, 20 seeds and four policies there are 480 rows. The noise-free and noisy conditions share the same arrivals and service times. The random-tie control is identical across those two settings.

## Model

One nonpreemptive server with eight waiting slots and tail drop. Arrival intervals are exponential. Each job requires 80 ms (75%) or 400 ms (25%). Rates use the expected 160 ms service demand. Deadline is 1.2 s from arrival to completion. The queue is drained after the last arrival. Missed deadlines do not cause cancellation. Both rejects and late completions count against success; short/long denominators contain all submitted jobs in that class. There is no batching, prefill/decode split or KV memory model.

Compare FIFO, shortest estimated time first with arrival-order tie breaks, and a variant that selects the oldest job once that job has waited 600 ms. A fourth diagnostic policy knows the actual class and randomly ranks jobs within the same class using a fixed draw. Noisy predictions multiply true service time by exp(Z), Z standard normal. The zero-noise shortest-first rule has perfect knowledge unavailable in a real deployment.

## Results

Median across seeds of within-seed percentage-point differences against FIFO. Each column has its own median.

| Offered load | Prediction and policy | All | Short | Long | Rejects |
|---:|---|---:|---:|---:|---:|
| 0.7 | Exact, short first | +0.6 | +4.37 | −8.94 | −0.6 |
| 1.0 | Exact, short first | +8.0 | +20.92 | −30.80 | −4.7 |
| 1.3 | Exact, short first | +12.7 | +26.79 | −30.96 | −2.9 |
| 1.3 | Exact, age threshold | −1.3 | −0.66 | −3.23 | −0.1 |
| 1.3 | Noisy, short first | +19.9 | +23.22 | +12.13 | −2.1 |
| 1.3 | Known class, random ties | +22.2 | +26.79 | +8.72 | −2.9 |

The exact short-first result at 1.3 was positive overall for every seed (+5.0 to +19.6 points). It came with a large long-class penalty. The 600 ms threshold reduced that penalty at the cost of the overall gain. Noisy priority also changes ordering among jobs of the same length. The random-tie control shows that this change alone can materially affect deadline attainment. More recent jobs can still meet the deadline when older jobs can no longer do so. The class-level hit rate does not describe the worst wait of individual jobs. This study does not establish that deliberately injecting noise improves real scheduling.

## Next empirical comparison

Replay identical timestamped arrivals through a live backend using only features observable before dispatch. Compare FIFO, estimated shortest-first and the age threshold. Persist every enqueue, rejection, dispatch, first token, completion and input length. Report all-arrival SLO hits, per-class hits, and wait tails. Freeze tuning on a separate trace before running paired held-out seeds. Retain the baseline if overall attainment rises at an unacceptable long-class cost.
