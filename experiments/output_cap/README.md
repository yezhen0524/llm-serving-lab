# Does short-prompt priority still help when generation budgets differ?

This paired, loopback HTTP experiment crosses output budget with gateway dispatch order. Every eight-arrival run uses two real inputs (6 and 70 tokens), each four times. In the control every arrival requests 8 new tokens. In the mixed condition each input has two requests capped at 2 and two capped at 14. Both regimes offer 64 requested output tokens per run. Each greedy generation reached its requested cap.

Four seeds shuffle each trace. Each of the four conditions occupies each crossover position once on the same warmed SmolLM2-135M CPU backend, with two model threads. Arrival rate was 6/s, one execution slot and four waiting places. FIFO uses arrival order; short-prompt priority ranks by actual input token count with FIFO ties. Both ignore the output cap. The client supplies input lengths in the controlled benchmark. Each hit requires correct output, first nonempty text within 600 ms and completion within 3 s of the planned arrival. All 128 arrivals enter the denominators.

| Caps | Dispatch | All hits / 32 | Short-input hits / 16 | Long-input hits / 16 | HTTP 200 | HTTP 429 |
|---|---|---:|---:|---:|---:|---:|
| 8 | FIFO | 8 | 5 | 3 | 28 | 4 |
| 8 | Short input first | 9 | 6 | 3 | 28 | 4 |
| 2 or 14 | FIFO | 8 | 5 | 3 | 28 | 4 |
| 2 or 14 | Short input first | 8 | 5 | 3 | 26 | 6 |

The short-priority minus FIFO hit counts in seed order were [0,0,0,1] with fixed budgets and [0,0,0,0] with mixed budgets. The earlier uniform-budget improvement did not recur at the same magnitude in this run's own control. The one-hit difference between the two policy effects provides little evidence of a budget interaction. Two texts, four shuffled orders, short traces and a single CPU server limit the interpretation. Keeping FIFO as the default remains reasonable. The data do not establish that the cap predicts natural response length or that either rule is generally superior. Actual completions and consumed output tokens may differ when a policy rejects different arrivals.

## Reproduce

From the repository root with the dependencies and pinned snapshot used in experiments/smollm2_http:

    python experiments/output_cap/run_caps.py --model-dir /path/to/verified/snapshot --out /tmp/caps-fresh.json
    python -I experiments/output_cap/analyze.py /tmp/caps-fresh.json

To check the archived run on any machine with Python 3, use:

    python -I experiments/output_cap/analyze.py

The raw trace includes the model digest manifest, no-cache full-prefix references, generated IDs and text, usage, finish reasons, arrival timestamps, gateway queue events and package versions. The validator reconstructs dispatch choices, single-slot conservation and scheduled-arrival attainment. All 110 completed responses matched their own prompt-and-cap reference. The other 18 requests were rejected by bounded admission.
