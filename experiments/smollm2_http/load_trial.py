"""Fixed arrivals against a bounded single-execution-slot CPU gateway."""
import argparse
import asyncio
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import time
import httpx
from run import MODEL, PIN, local_env, request, start
from workload import END_SLO, FIRST_SLO


def counters(client, url):
    rows=client.get(url[:-3]+"/metrics").text.splitlines()
    return {s.split()[0]:int(s.split()[1]) for s in rows
            if s.startswith(("serving_requests_", "serving_active ", "serving_pending "))}


async def trial(client,url,case,rate):
    start_time=time.perf_counter()
    def send(i):
        sent=time.perf_counter()
        lag=sent-start_time-i/rate
        try:
            row=request(client,url,case)
            row.update(status=200, scheduled_slo=bool(row["ok"] and row["first_content_s"]+lag<=FIRST_SLO
                                                      and row["e2e_s"]+lag<=END_SLO))
        except httpx.HTTPStatusError as err:
            row=dict(ok=False,scheduled_slo=False,status=err.response.status_code)
        except Exception as exc:
            row=dict(ok=False,scheduled_slo=False,status=None,error=repr(exc))
        return dict(i=i,lag_s=lag,completed_at_s=time.perf_counter()-start_time,**row)
    async def launch(i):
        await asyncio.sleep(max(0,start_time+i/rate-time.perf_counter()))
        return await asyncio.to_thread(send,i)
    rows=await asyncio.gather(*(launch(i) for i in range(10)))
    elapsed=time.perf_counter()-start_time
    met=sum(r["scheduled_slo"] for r in rows)
    return dict(rate=rate,rows=rows,elapsed_s=elapsed,slo_met=met,goodput=met/elapsed,
                status_counts=dict(Counter(r["status"] for r in rows)))


def main():
    parser=argparse.ArgumentParser()
    for arg in ("model-dir","reference-report","out"):
        parser.add_argument("--"+arg,type=Path,required=True)
    a=parser.parse_args()
    if a.out.exists():
        parser.error("Choose a new output file")
    ref=json.loads(a.reference_report.read_text())["reference"]
    if ref["pin"]!=PIN:
        raise ValueError("Reference snapshot mismatch")
    case=ref["workloads"][0]
    env=local_env(a.model_dir)
    report=dict(case=case,active_limit=1,pending_limit=1,queue_timeout_s=.20,trials=[])
    with ExitStack() as stack:
        client=stack.enter_context(httpx.Client(trust_env=False,timeout=60))
        direct=start(stack,client,"backend:app",env)
        url=start(stack,client,"serving.gateway:app",dict(env,SERVING_UPSTREAMS=json.dumps({MODEL:direct}),
            SERVING_MAX_ACTIVE="1",SERVING_MAX_PENDING="1",SERVING_QUEUE_TIMEOUT=".20"))
        assert request(client,url,case)["ok"]
        for rate in (1,8,8,1,1,8):
            before=counters(client,url)
            t=asyncio.run(trial(client,url,case,rate))
            after=counters(client,url)
            t.update(before=before,after=after)
            report["trials"].append(t)
            a.out.write_text(json.dumps(report,indent=2))
            counts=t["status_counts"]
            assert set(counts)<={200,429,503} and sum(counts.values())==10
            assert all(r["ok"] for r in t["rows"] if r["status"]==200)
            assert after["serving_active"]==after["serving_pending"]==0
            assert after["serving_requests_completed_total"]-before["serving_requests_completed_total"]==counts.get(200,0)
            assert after["serving_requests_rejected_total"]-before["serving_requests_rejected_total"]==10-counts.get(200,0)
            print(rate,counts,t["slo_met"],flush=True)

if __name__=="__main__":
    main()
