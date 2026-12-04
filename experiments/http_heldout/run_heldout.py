"""Run predeclared matched open-loop arrivals for three dispatch rules."""
import argparse
import asyncio
from contextlib import ExitStack
from importlib.metadata import version
from itertools import permutations
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import subprocess
import sys
import time

import httpx

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "smollm2_http"
POLICY = HERE.parent / "http_policy"
sys.path[:0] = [str(BASE), str(POLICY), str(HERE.parents[1])]
from run import MODEL, local_env, request, start
from measure import TaggedClient

DESIGN_BYTES = (HERE / "design.json").read_bytes()
D = json.loads(DESIGN_BYTES)


async def trial(client, url, cases, seed, rate):
    label = list(range(len(cases))) * D["copies_per_prompt"]
    random.Random(seed).shuffle(label)
    origin = time.perf_counter()

    def submit(i):
        case_id = label[i]
        case = cases[case_id]
        key = f"{seed}/{rate}/{i}"
        tag = TaggedClient(client, {"x-bench-id":key, "x-bench-input-tokens":str(len(case["input_ids"]))})
        launch = time.perf_counter() - origin
        try:
            result = request(tag, url, case)
            if not result["ok"]:
                raise RuntimeError(f"Mismatch for {key}")
            result["status"] = 200
        except httpx.HTTPStatusError as err:
            result = {"status":err.response.status_code}
        return dict(id=key, case=case_id, target=i / rate, launch=launch,
                    finish=time.perf_counter() - origin, **result)

    async def dispatch(i):
        await asyncio.sleep(max(0, origin + i / rate - time.perf_counter()))
        return await asyncio.to_thread(submit, i)

    rows = await asyncio.gather(*(dispatch(i) for i in range(len(label))))
    elapsed = time.perf_counter() - origin
    events = client.get(url[:-3] + "/bench/events").raise_for_status().json()
    for row in rows:
        row["server"] = events[row["id"]]
    return {"seed":seed, "rate":rate, "elapsed_s":elapsed, "rows":rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new output file.")
    env = local_env(args.model_dir)
    env["PYTHONPATH"] += os.pathsep + os.pathsep.join(map(str, [POLICY, HERE]))
    env["AGE_S"] = str(D["age_s"])
    references = json.loads(subprocess.check_output([sys.executable, str(HERE / "refs.py")], env=env))
    cases = references["workloads"]
    lens = [len(c["input_ids"]) for c in cases]
    assert max(lens[:2]) <= D["short_max_tokens"] and min(lens[2:]) >= D["long_min_tokens"]
    d = {"design_sha256":hashlib.sha256(DESIGN_BYTES).hexdigest(),
         "reference":references, "python":platform.python_version(), "platform":platform.platform(),
         "packages":{name:version(name) for name in ("torch", "transformers", "httpx", "uvicorn")},
         "threads":2, "trials":[]}
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        d["cpu"] = next((v.split(":",1)[1].strip() for v in cpuinfo.read_text().splitlines()
                         if v.startswith("model name")), None)
    with ExitStack() as stack:
        client = stack.enter_context(httpx.Client(trust_env=False, timeout=60))
        direct = start(stack, client, "backend:app", env)
        for case in cases:
            assert request(client, direct, case)["ok"]
        proxies = {}
        for policy in D["policies"]:
            local = dict(env, BENCH_POLICY=policy, SERVING_UPSTREAMS=json.dumps({MODEL:direct}),
                         SERVING_MAX_PENDING=str(D["max_pending"]), SERVING_MAX_ACTIVE="1",
                         SERVING_QUEUE_TIMEOUT=str(D["queue_timeout_s"]))
            proxies[policy] = start(stack, client, "guard:build_app", local)
            for i, case in enumerate(cases):
                tag = TaggedClient(client, {"x-bench-id":f"warm/{i}", "x-bench-input-tokens":str(lens[i])})
                assert request(tag, proxies[policy], case)["ok"]
        orders = list(permutations(D["policies"]))
        for idx, seed in enumerate(D["seeds"]):
            rates = D["arrival_rates"][::1 if idx % 2 == 0 else -1]
            for rate in rates:
                for pol in orders[(idx + D["arrival_rates"].index(rate)) % len(orders)]:
                    result = asyncio.run(trial(client, proxies[pol], cases, seed, rate))
                    d["trials"].append(dict(policy=pol, **result))
                    args.out.write_text(json.dumps(d, separators=(",",":")) + "\n")
                    print(len(d["trials"]), seed, rate, pol, flush=True)


if __name__ == "__main__":
    main()
