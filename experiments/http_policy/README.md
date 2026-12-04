# Does short-prompt priority help a real streaming endpoint?

This loopback CPU experiment compares two queue disciplines at a single gateway execution slot. Both serve a fixed-revision, pretrained SmolLM2-135M backend with cached greedy decoding. Each of six seeds chooses the order of six 9-token requests and six 133-token requests (one text per length). Open-loop arrivals are spaced 1/6 s apart. Paired runs reuse the same planned times and messages and alternate which policy goes first. The backend is shared and warmed. Four requests can wait; the queue timeout is 10 s. Requests are drained at the end of each run. Both texts produce exactly eight tokens. Raw client SSE records and gateway queue events are in results.json.

## What changed

The two gateways share the original production relay code. An optional admission dependency defaults to the existing implementation. The experiment injects the same instrumented single-slot queue for both policies, changing only the choice of the next waiting request. FIFO uses enqueue order; short-prompt priority uses the known input token count with FIFO ties. It never uses future output length or measured completion time. The experimental proxy trusts two headers from the local load generator. The generator supplies the known token counts and the validator checks them against the response where available. This harness is intended for loopback evaluation.

## Measured outcomes

Success requires correct output, first nonempty text by 600 ms and completion by 3 s, measured from the planned arrival. All 144 arrivals count, including 48 rejections. E2E uses the client response-finish timestamp. The 96 completions all matched the archived independent full-prefix reference (token IDs, text, usage, termination reason and SSE end marker). Effective goodput uses total drain-inclusive elapsed time for each policy.

| Policy | Input | Submitted | Completed | Both SLOs met | Median admission wait among completions | Median gateway slot occupancy among completions |
|---|---:|---:|---:|---:|---:|---:|
| FIFO | 9 | 36 | 22 | 3 | 1415.2 ms | 412.1 ms |
| FIFO | 133 | 36 | 25 | 5 | 1122.2 ms | 618.8 ms |
| Short-prompt first | 9 | 36 | 24 | 16 | 391.7 ms | 411.7 ms |
| Short-prompt first | 133 | 36 | 25 | 5 | 2085.1 ms | 614.8 ms |

Overall successes were 8/72 (11.1%) and 21/72 (29.2%), respectively. The difference is +18.1 percentage points. Drain-inclusive goodput was 0.324 and 0.829 successful requests/s. Paired differences in number of successes out of 12 were +3, +3, +4, +2, 0, +1. All of the extra successes came from short requests. Among long requests, the number meeting both thresholds stayed at five while the median wait of completed requests increased by about 963 ms. Completion sets differ between policies; the conditional medians are descriptive rather than per-request treatment effects.

Admission wait is measured on the server from enqueue to allocation of the slot. Slot occupancy runs from allocation to release after response cleanup and includes backend communication and the streaming relay. First-content is measured at the client. The two processes' absolute clock readings are never subtracted from each other.

## What the earlier trial measured

The earlier load.json contains only nine-token inputs, one waiting slot, and a 200 ms timeout. Reconstructing elapsed client times from the recorded schedule, launch lag, and finish stamps gives the following split at 8 requests/s. The twelve 429s took a median 2.0 ms (range 1.8–2.4); the nine 503s took a median 202.8 ms (202.2–204.7). The nine 200s took a median 684.3 ms. This differentiates queue-full responses from admission timeouts at the client. Successful per-request server queue times were never recorded there. The newer study adds explicit queue events and changes the workload and queue settings; cross-study differences cannot isolate a policy effect.

## Reproduce

The measured environment used AMD EPYC 9V74, Python 3.12.16, CPU PyTorch 2.8.0 and Transformers 4.55.4, one model process and two math threads. The existing smollm2_http/pin.json and backend verify snapshot digests on startup. Running from the repository root:

    python experiments/http_policy/analyze.py
    PYTHONPATH=. python experiments/http_policy/measure.py --model-dir /path/to/verified/snapshot --out /tmp/paired-new.json
    python experiments/http_policy/analyze.py /tmp/paired-new.json

The first command requires only Python's standard library. The second requires the dependencies for the sibling pretrained HTTP experiment. The validator checks identical planned traces, request identities and output correctness, rejects and event ordering, single-slot conservation and dispatch order among accepted contenders.

## Interpretation

This is evidence that input-length priority can improve overall attainment on these two texts at this service rate while materially extending long-request waits. There are only six paired arrival orders, one machine, two prompt texts, one output cap and no continuous model batching. Individual rows within a run share queue and backend state. The results do not establish an operating recommendation for different length distributions, multi-GPU servers or production traffic.
