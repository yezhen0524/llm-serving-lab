"""Fixed-rate arrivals independent of completion; report client lag and failures."""
import argparse
import asyncio
from collections import Counter
import json
from pathlib import Path
import time
import httpx
from benchmarks.slo import probe, summarize


async def run(url, model, requests, rate, max_tokens=6, first_slo=0.1, e2e_slo=0.3,
              transport=None):
    if not 1 <= requests <= 1000 or min(rate, max_tokens, first_slo, e2e_slo) <= 0:
        raise ValueError('positive limits required; requests must be 1..1000')
    async with httpx.AsyncClient(timeout=30, trust_env=False, transport=transport,
                                 limits=httpx.Limits(max_connections=requests)) as client:
        start = time.perf_counter()

        async def one(i):
            target = i / rate
            await asyncio.sleep(max(0., start + target - time.perf_counter()))
            launched = time.perf_counter() - start
            row = await probe(client, url, model, f'Explain cache locality. Request {i}.', max_tokens)
            row.update(request_id=i, scheduled_seconds=target, launch_seconds=launched,
                       launch_lag_seconds=max(0., launched-target),
                       completion_seconds=time.perf_counter()-start)
            return row

        rows = await asyncio.gather(*(one(i) for i in range(requests)))
        elapsed = time.perf_counter()-start
    # Arrival-to-content includes client launch lag; retain original client measurements.
    adjusted = [dict(r, first_content_seconds=(r['first_content_seconds']+r['launch_lag_seconds']
                        if r['first_content_seconds'] is not None else None),
                     elapsed_seconds=r['completion_seconds']-r['scheduled_seconds']) for r in rows]
    return dict(model=model, offered_rate=rate, max_tokens=max_tokens, first_slo=first_slo,
                e2e_slo=e2e_slo, elapsed_seconds=elapsed,
                max_launch_lag_seconds=max(r['launch_lag_seconds'] for r in rows),
                status_counts=dict(Counter(str(r['status']) for r in rows)),
                summary=summarize(adjusted,elapsed,first_slo,e2e_slo),rows=rows)


if __name__ == '__main__':
    p=argparse.ArgumentParser(); p.add_argument('--url',default='http://127.0.0.1:8000/v1')
    p.add_argument('--model',default='mock'); p.add_argument('--requests',type=int,default=24)
    p.add_argument('--rate',type=float,nargs='+',default=[8,16,40]); p.add_argument('--out',default='artifacts/open_loop.json')
    a=p.parse_args(); cases=[asyncio.run(run(a.url,a.model,a.requests,r)) for r in a.rate]
    result=dict(scope='fixed-rate finite arrivals; SLO includes launch lag; goodput includes drain',cases=cases)
    path=Path(a.out); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print([(c['offered_rate'],c['status_counts'],c['summary']['slo_fraction']) for c in cases])
