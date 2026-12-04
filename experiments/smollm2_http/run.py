"""Run from the Serving repo root with Python 3.11+ and --model-dir."""
import argparse
import asyncio
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import time
from contextlib import ExitStack
from importlib.metadata import version
from pathlib import Path
import httpx
from benchmarks.backend_contract import run as contract
from workload import END_SLO, FIRST_SLO, REPEATS, STEPS

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PIN = json.loads((HERE/"pin.json").read_text())
MODEL = PIN["model"]


def start(stack, client, app, env):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/v1"
    proc = subprocess.Popen([sys.executable,"-m","uvicorn",app,"--port",str(port),
        "--host","127.0.0.1","--log-level","warning"],env=env,cwd=REPO)
    def stop():
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    stack.callback(stop)
    deadline=time.monotonic()+120
    while time.monotonic()<deadline and proc.poll() is None:
        try:
            if client.get(url+"/models",timeout=1).is_success:
                return url
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"Startup failed: {app}, exit={proc.poll()}")


def request(client,url,case,stream=True):
    payload=dict(model=MODEL,messages=[dict(role="user",content=case["prompt"])],
                 temperature=0,max_tokens=case.get("max_tokens", STEPS),stream=stream)
    expected_usage=dict(prompt_tokens=len(case["input_ids"]),completion_tokens=len(case["output_ids"]),
                        total_tokens=len(case["input_ids"])+len(case["output_ids"]))
    start_time=time.perf_counter()
    if not stream:
        r=client.post(url+"/chat/completions",json=payload)
        r.raise_for_status()
        d=r.json()
        choice=d["choices"][0]
        return dict(ok=d["lab_token_ids"]==case["output_ids"] and d["usage"]==expected_usage
                    and choice["message"]["content"]==case["text"] and choice["finish_reason"]==case["reason"],
                    response=d)
    ids, fragments, usage_events, reasons, stamps = [],[],[],[],[]
    first=None
    done=False
    payload["stream_options"]={"include_usage":True}
    with client.stream("POST",url+"/chat/completions",json=payload) as r:
        r.raise_for_status()
        if "text/event-stream" not in r.headers["content-type"]:
            raise ValueError("Missing SSE content type")
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            if done:
                raise ValueError("Data after terminal event")
            event=line[5:].strip()
            if event=="[DONE]":
                done=True
                continue
            d=json.loads(event)
            elapsed=time.perf_counter()-start_time
            if "lab_token_id" in d:
                ids.append(d["lab_token_id"])
                stamps.append(elapsed)
            if "usage" in d:
                usage_events.append(d["usage"])
            for c in d["choices"]:
                delta=c["delta"].get("content","")
                fragments.append(delta)
                if delta and first is None:
                    first=elapsed
                if c.get("finish_reason"):
                    reasons.append(c["finish_reason"])
    elapsed=time.perf_counter()-start_time
    ok=(done and first is not None and reasons==[case["reason"]] and ids==case["output_ids"]
        and "".join(fragments)==case["text"] and usage_events==[expected_usage])
    return dict(ok=ok,first_content_s=first,e2e_s=elapsed,id_arrival_s=stamps,ids=ids,
                text="".join(fragments),usage_events=usage_events,finish_reasons=reasons,done=done,
                slo_met=bool(ok and first<=FIRST_SLO and elapsed<=END_SLO))


def attempt(*args):
    try:
        return request(*args)
    except Exception as exc:
        return dict(ok=False,slo_met=False,error=repr(exc))


def local_env(model_dir):
    env=dict(os.environ,MODEL_DIR=str(model_dir.resolve()),PYTHONPATH=os.pathsep.join(map(str,[HERE,REPO])),
             OMP_NUM_THREADS="2",MKL_NUM_THREADS="2",HF_HUB_OFFLINE="1",
             NO_PROXY="127.0.0.1,localhost",no_proxy="127.0.0.1,localhost")
    # Child processes use only local, offline resources.
    for key in list(env):
        if key.lower() in {"http_proxy","https_proxy","all_proxy"}:
            del env[key]
    return env


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--model-dir",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    a=parser.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    env = local_env(a.model_dir)
    ref=json.loads(subprocess.check_output([sys.executable,str(HERE/"reference.py")],env=env,cwd=REPO))
    cases=ref["workloads"]
    data=dict(reference=ref,rows=[],checks=[],warmups=[],first_slo_s=FIRST_SLO,end_slo_s=END_SLO,
        repeats=REPEATS,threads=2,python=sys.version,platform=platform.platform(),
        packages={n:version(n) for n in ("torch","transformers","tokenizers","fastapi","httpx","uvicorn","safetensors")})
    output=a.out/"experiment.json"
    try:
        with ExitStack() as stack:
            client=stack.enter_context(httpx.Client(trust_env=False,timeout=60))
            direct=start(stack,client,"backend:app",env)
            gateway=start(stack,client,"serving.gateway:app",dict(env,SERVING_UPSTREAMS=json.dumps({MODEL:direct})))
            urls=dict(direct=direct,gateway=gateway)
            data["contract"]=asyncio.run(contract(direct,gateway,MODEL,PIN["revision"],max_tokens=8))
            for i,case in enumerate(cases):
                for name,url in urls.items():
                    data["checks"].append(dict(route=name,case=i,**attempt(client,url,case,False)))
                    data["warmups"].append(dict(route=name,case=i,**attempt(client,url,case)))
            for rep in range(REPEATS):
                for j in range(len(cases)):
                    i=(j+rep)%len(cases)
                    order=list(urls) if (rep+i)%2==0 else list(reversed(urls))
                    for route in order:
                        data["rows"].append(dict(repeat=rep,case=i,route=route,**attempt(client,urls[route],cases[i])))
            data["gateway_metrics"]=client.get(gateway[:-3]+"/metrics").text
    finally:
        output.write_text(json.dumps(data,indent=2),encoding="utf-8")
    drain=set(data["gateway_metrics"].splitlines())
    complete=(data["contract"]["passed"] and {"serving_active 0","serving_pending 0"}<=drain
              and all(r["ok"] for group in ("checks","warmups","rows") for r in data[group]))
    if not complete:
        raise SystemExit("One or more validation checks failed. Inspect experiment.json.")
    for i,c in enumerate(cases):
        pairs=[{x["route"]:x for x in data["rows"] if x["case"]==i and x["repeat"]==r} for r in range(REPEATS)]
        print(len(c["input_ids"]),*[round(1000*statistics.median(p[k]["e2e_s"] for p in pairs),2) for k in urls],
              round(1000*statistics.median(p["gateway"]["e2e_s"]-p["direct"]["e2e_s"] for p in pairs),2),flush=True)

if __name__=="__main__":
    main()
