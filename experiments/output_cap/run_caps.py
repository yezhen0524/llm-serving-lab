"""Cross output budget and admission order on identical planned HTTP arrivals."""
import argparse
import asyncio
from contextlib import ExitStack
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import httpx

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "smollm2_http"
HELD = HERE.parent / "http_heldout"
POLICY = HERE.parent / "http_policy"
sys.path[:0] = [str(BASE), str(HELD), str(POLICY), str(HERE.parents[1])]
from run import MODEL, local_env, request, start
from measure import TaggedClient
from run_heldout import trial

# Two copies per cell per seed in the shared trial() function.
# In each budget regime: two real texts crossed with two budget assignments.
SEEDS = [81, 82, 83, 84]
RATE = 6
ARMS = [("uniform", "fifo"), ("uniform", "short"), ("mixed", "fifo"), ("mixed", "short")]
PROMPTS = json.loads((HELD / "design.json").read_text())["prompts"][::2]


def reference():
    import torch
    from backend import PIN, model, tok
    cases = {}
    with torch.inference_mode():
        for regime, caps in [("uniform", [8, 8]), ("mixed", [2, 14])]:
            cases[regime] = []
            for prompt in PROMPTS:
                for cap in caps:
                    ids = tok.encode(prompt, add_special_tokens=False, return_tensors="pt")
                    generated = model.generate(input_ids=ids, attention_mask=torch.ones_like(ids),
                        max_new_tokens=cap, use_cache=False, do_sample=False,
                        pad_token_id=tok.eos_token_id)[0, ids.shape[1]:].tolist()
                    cases[regime].append(dict(prompt=prompt, input_ids=ids[0].tolist(),
                        max_tokens=cap, output_ids=generated,
                        reason="stop" if generated[-1]==tok.eos_token_id else "length",
                        text=tok.decode(generated, skip_special_tokens=True, clean_up_tokenization_spaces=False)))
    print(json.dumps({"pin":PIN,"cases":cases}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a fresh output path.")
    env = local_env(args.model_dir)
    env["PYTHONPATH"] += os.pathsep + os.pathsep.join(map(str,[HELD, POLICY]))
    ref = json.loads(subprocess.check_output([sys.executable,__file__,"reference"],env=env))
    from importlib.metadata import version
    report = dict(reference=ref, trials=[], rate=RATE, seeds=SEEDS, first_slo=.6, end_slo=3,
                  versions={p:version(p) for p in ("torch","transformers","httpx","uvicorn")},
                  platform=platform.platform(),threads=2)
    with ExitStack() as stack:
        client = stack.enter_context(httpx.Client(trust_env=False,timeout=60))
        direct = start(stack,client,"backend:app",env)
        proxies = {}
        for regime, policy in ARMS:
            cfg = dict(env,BENCH_POLICY=policy,SERVING_UPSTREAMS=json.dumps({MODEL:direct}),
                       SERVING_MAX_PENDING="4",SERVING_MAX_ACTIVE="1",SERVING_QUEUE_TIMEOUT="10")
            url = proxies[regime,policy] = start(stack,client,"trace_gate:build_app",cfg)
            for i,case in enumerate(ref["cases"][regime]):
                tag = TaggedClient(client,{"x-bench-id":f"warm/{i}","x-bench-input-tokens":str(len(case["input_ids"]))})
                assert request(tag,url,case)["ok"]
        # Balanced first-order crossover, each arm occupies each position once.
        for seed, order in zip(SEEDS, [(0,1,3,2),(1,2,0,3),(2,3,1,0),(3,0,2,1)]):
            for idx in order:
                regime, policy = ARMS[idx]
                t = asyncio.run(trial(client,proxies[regime,policy],ref["cases"][regime],seed,RATE))
                report["trials"].append(dict(regime=regime,policy=policy,**t))
                args.out.write_text(json.dumps(report,separators=(",",":"))+"\n")
                print(seed,regime,policy,flush=True)

if __name__ == "__main__":
    if sys.argv[1:] == ["reference"]:
        reference()
    else:
        main()
