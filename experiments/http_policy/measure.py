"""Live, alternating paired arrivals against the existing SmolLM2 HTTP stack."""
import argparse
import asyncio
from contextlib import ExitStack
from dataclasses import dataclass
import json
import os
from pathlib import Path
import platform
import random
import sys
import time

import httpx
import torch

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "smollm2_http"
sys.path.insert(0, str(BASE))
from run import MODEL, local_env, request, start


@dataclass
class TaggedClient:
    client: httpx.Client
    headers: dict

    def stream(self, *args, **kwargs):
        return self.client.stream(*args, **kwargs, headers=self.headers)


async def run_trial(client, base_url, cases, seed):
    # Exactly six short (9-token) and six long (133-token) prompts every seed.
    labels = [0, 2] * 6
    random.Random(seed).shuffle(labels)
    t0 = time.perf_counter()
    def submit(i, which, target):
        case = cases[which]
        key = f"{seed}/{i}"
        tagged = TaggedClient(client, {"x-bench-id":key, "x-bench-input-tokens":str(len(case["input_ids"]))})
        launch = time.perf_counter()-t0
        try:
            reply = request(tagged, base_url, case)
            if not reply["ok"]:
                raise RuntimeError("Generation does not match archived reference")
            reply["status"] = 200
        except httpx.HTTPStatusError as err:
            reply = {"status":err.response.status_code}
        return dict(id=key, target=target, launch=launch, finish=time.perf_counter()-t0,
                    tokens=len(case["input_ids"]), **reply)
    async def launch(i, which):
        target = i / 6
        await asyncio.sleep(max(0, t0+target-time.perf_counter()))
        return await asyncio.to_thread(submit, i, which, target)
    rows = await asyncio.gather(*(launch(i, which) for i, which in enumerate(labels)))
    elapsed = time.perf_counter()-t0
    events = client.get(base_url[:-3]+"/bench/events").raise_for_status().json()
    for r in rows:
        r["server"] = events[r["id"]]
    return {"seed":seed, "elapsed":elapsed, "rows":rows}


def cpu_model():
    proc = Path("/proc/cpuinfo")
    if proc.is_file():
        for line in proc.read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output file")
    archived = json.loads((BASE/"experiment.json").read_text())
    cases = archived["reference"]["workloads"]
    env = local_env(args.model_dir)
    env["PYTHONPATH"] += os.pathsep + str(HERE)
    report = {"python":platform.python_version(), "torch":str(torch.__version__),
              "revision":archived["reference"]["pin"]["revision"], "hardware":cpu_model(),
              "rate":6, "max_pending":4, "queue_timeout_s":10, "first_slo":0.6, "end_slo":3.,
              "trials":[]}
    with ExitStack() as stack:
        client = stack.enter_context(httpx.Client(trust_env=False, timeout=60))
        direct = start(stack, client, "backend:app", env)
        for which in (0, 2):
            assert request(client, direct, cases[which])["ok"]
        proxies = {}
        for policy in ("fifo", "short"):
            env_proxy = dict(env, BENCH_POLICY=policy, SERVING_UPSTREAMS=json.dumps({MODEL:direct}),
                             SERVING_MAX_PENDING="4", SERVING_MAX_ACTIVE="1", SERVING_QUEUE_TIMEOUT="10")
            proxies[policy] = start(stack, client, "trace_gate:build_app", env_proxy)
            for which in (0,2):
                warm = TaggedClient(client, {"x-bench-id":f"warm/{which}",
                    "x-bench-input-tokens":str(len(cases[which]["input_ids"]))})
                assert request(warm, proxies[policy], cases[which])["ok"]
        for seed in range(6):
            order = ("fifo", "short") if seed % 2 == 0 else ("short", "fifo")
            for policy in order:
                trial = asyncio.run(run_trial(client, proxies[policy], cases, seed))
                trial["policy"] = policy
                report["trials"].append(trial)
                args.out.write_text(json.dumps(report, separators=(",",":"))+"\n")
                print(seed, policy, round(trial["elapsed"],2), flush=True)


if __name__ == "__main__":
    main()
