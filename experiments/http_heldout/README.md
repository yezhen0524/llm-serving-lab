# Held-out CPU HTTP scheduling trial

Four new prompts and six new order seeds test whether observations from the earlier two-prompt trial carry to a different workload. A local SmolLM2-135M serves real greedy replies through the same HTTP gateway. Three queue rules share one warmed model process, a single nonpreemptive slot and four waiting places. The schedule, outcome criteria, age threshold and decision rule were set before this run in design.json. Its digest is recorded with the measurements.

## Design

- 6 and 8 input tokens for the two short prompts, 70 and 69 for the two long prompts. All four generated exactly eight tokens. Ranking uses observable input length, with arrival order for ties.
- FIFO admits the oldest queued request. Short prioritizes the smallest input. Aged makes the same choice except when the oldest queued request has waited at least 600 ms at a dispatch decision; that request then goes next. Occupied slots run to completion. The age threshold does not guarantee a maximum wait.
- Each eight-request open-loop trace contains two copies of each prompt. The identical label order and scheduled arrival offsets go to each policy at the same rate. Six shuffled traces per rate cover all six policy orders. The order of the two rates alternates across seeds. The backend and clients are local, with one warmed proxy per policy, two model CPU threads, ten-second queue timeout and tail drop.
- A hit requires both first nonempty text chunk within 600 ms and completion within 3 s of the **intended arrival**. All arrivals count, including 429 responses. Queue waits below use successful requests and measure gateway enqueue to dispatch in the server clock. Failed arrivals remain in the hit-rate denominator. A server slot stays occupied while streaming. Neither its occupancy nor the client end-to-end span isolates model compute.
- Validation reconstructs the contender set at every handoff, checks ordering and the age switch, and verifies non-overlapping slot occupation. Every served response must agree on token IDs, decoded text, termination, usage and SSE completion with an independent, full-prefix, no-cache generation for that prompt.

## Reproducibility

Use the repository CPU backend environment from ../smollm2_http with Python 3.11+, PyTorch, Transformers and the pinned model snapshot. Launch from repository root:

    python experiments/http_heldout/run_heldout.py --model-dir /path/to/verified/snapshot --out /tmp/heldout-local.json

To verify the saved run with the Python standard library:

    python experiments/http_heldout/analyze.py experiments/http_heldout/measurements.json
    python -m pytest -q experiments/http_heldout/test_guard_evidence.py

See measurements.json for all arrivals, server timestamps, reference outputs and environment details. The companion summary.json is a deterministic reduction of the trace.

## Observed outcomes

Across the 288 scheduled arrivals, 270 finished HTTP 200, with all four output references checked; 18 were rejected HTTP 429. At 2/s every policy returned 48/48 on time. At 6/s each policy returned HTTP 200 for 42/48, including some late responses.

| Rate | Policy | Both targets / all | Short hits / 24 | Long hits / 24 | Completed long median wait (ms) | Maximum completed long wait (ms) |
|---:|---|---:|---:|---:|---:|---:|
| 2 | FIFO | 48/48 | 24 | 24 | 0.0 | 100.3 |
| 2 | Short | 48/48 | 24 | 24 | 0.0 | 122.9 |
| 2 | Aged | 48/48 | 24 | 24 | 0.0 | 141.6 |
| 6 | FIFO | 12/48 | 6 | 6 | 892.1 | 2003.0 |
| 6 | Short | 22/48 | 18 | 4 | 1610.7 | 2598.6 |
| 6 | Aged | 15/48 | 11 | 4 | 1008.5 | 1983.7 |

At 6/s the six paired hit differences versus FIFO were [+2,+2,+2,+2,+1,+1] for Short and [+1,+1,0,+1,0,0] for Aged. The age threshold was applied on 27 queued dispatches at 6/s and on zero at 2/s. It reduced the observed median and maximum long wait relative to Short, but both policies met the deadline for only four long requests. In each overloaded policy, six rejected arrivals account for part of its missed deadlines.

**Decision:** retain FIFO as the default. Neither candidate improved hits at both rates; low load was already at ceiling. Both candidates lost two of 24 long-class hits at 6/s (8.33 percentage points). One long miss represents 4.17 points with this sample size, so the two-point acceptance guard permits zero net extra long misses. Even if tying at low load were acceptable, the high-load long-class loss independently fails the guard. These counts do not demonstrate a population noninferiority margin. Six order seeds, four fixed prompts, a single local CPU host, fixed output cap and two offered rates limit generalization. Prompt-length ranks do not directly measure remaining model work. Per-class wait summaries include only completions, and admission can select a different subset in each policy.
