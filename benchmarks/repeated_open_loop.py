"""Repeated, fixed-rate loopback HTTP experiment; compare queue deadlines."""
import argparse
import asyncio
from collections import Counter
import json
import math
import os
from pathlib import Path
import platform
import socket
import statistics
import subprocess
import sys
import time

import httpx
from benchmarks.open_loop import run


def summarize_cases(cases):
    groups = {}
    for case in cases:
        key = (case['queue_timeout'], case['offered_rate'])
        groups.setdefault(key, []).append(case)
    results = []
    for (deadline, rate), rows in sorted(groups.items()):
        statuses = Counter()
        for row in rows:
            statuses.update(row['status_counts'])
        counts = [r['summary']['slo_met'] for r in rows]
        success = [r['summary']['successful'] for r in rows]
        goodput = [r['summary']['slo_goodput_requests_per_second'] for r in rows]
        total = sum(r['summary']['requests'] for r in rows)
        results.append(dict(queue_timeout=deadline, offered_rate=rate, repeats=len(rows),
            submitted=total, successful=sum(success), slo_met=sum(counts),
            slo_fraction=sum(counts)/total, status_counts=dict(statuses),
            goodput_median=statistics.median(goodput), goodput_min=min(goodput),
            goodput_max=max(goodput), max_launch_lag_seconds=max(r['max_launch_lag_seconds'] for r in rows)))
    return results


def parse_metrics(text):
    return {line.split()[0]: float(line.split()[1]) for line in text.splitlines()
            if line and not line.startswith('#') and len(line.split())==2}


def experiment(rates=(8,24,40), deadlines=(.025,.15), requests=16, repeats=3):
    if not rates or not deadlines or not 1<=requests<=1000 or repeats<1 or any(not math.isfinite(x) or x<=0 for x in (*rates,*deadlines)):
        raise ValueError('invalid workload')
    cases=[]
    for deadline in deadlines:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
        env={**os.environ,'SERVING_UPSTREAMS':'{}','SERVING_MAX_ACTIVE':'2','SERVING_MAX_PENDING':'2','SERVING_QUEUE_TIMEOUT':str(deadline),'SERVING_MOCK_DELAY':'.02'}
        url=f'http://127.0.0.1:{port}'
        proc=subprocess.Popen([sys.executable,'-m','uvicorn','serving.gateway:app','--host','127.0.0.1','--port',str(port),'--log-level','error'],env=env)
        try:
            with httpx.Client(timeout=3,trust_env=False) as client:
                for _ in range(100):
                    if proc.poll() is not None: raise RuntimeError('gateway exited')
                    try:
                        if client.get(url+'/healthz').is_success: break
                    except httpx.HTTPError: pass
                    time.sleep(.05)
                else: raise RuntimeError('gateway not ready')
                def drain():
                    for _ in range(100):
                        m=parse_metrics(client.get(url+'/metrics').text)
                        if m['serving_active']==m['serving_pending']==0: return m
                        time.sleep(.01)
                    raise RuntimeError('gateway did not drain')
                for rate in rates:
                    asyncio.run(run(url+'/v1','mock',min(4,requests),rate)); drain()
                for rep in range(repeats):
                    for rate in rates[rep%len(rates):]+rates[:rep%len(rates)]:
                        before=drain(); result=asyncio.run(run(url+'/v1','mock',requests,rate)); after=drain()
                        delta={k:int(after[k]-before[k]) for k in ('serving_requests_accepted_total','serving_requests_rejected_total','serving_requests_completed_total','serving_requests_failed_total','serving_requests_cancelled_total')}
                        if delta['serving_requests_accepted_total']+delta['serving_requests_rejected_total']!=requests or delta['serving_requests_accepted_total']!=sum(delta[k] for k in ('serving_requests_completed_total','serving_requests_failed_total','serving_requests_cancelled_total')):
                            raise RuntimeError(f'metric reconciliation failed: {delta}')
                        cases.append(dict(queue_timeout=deadline,repeat=rep,metric_delta=delta,drained=True,**result))
        finally:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill();proc.wait()
    return dict(scope='finite synthetic HTTP arrivals, not steady-state capacity or LLM throughput',platform=platform.platform(),python=platform.python_version(),settings=dict(max_active=2,max_pending=2,mock_delay=.02,first_slo=.1,e2e_slo=.3,requests=requests,repeats=repeats,warmup_requests_per_rate=min(4,requests)),summary=summarize_cases(cases),cases=cases)


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--rates',type=float,nargs='+',default=[8,24,40]); p.add_argument('--deadlines',type=float,nargs='+',default=[.025,.15]); p.add_argument('--requests',type=int,default=16);p.add_argument('--repeats',type=int,default=3);p.add_argument('--out',default='artifacts/repeated_open_loop.json');a=p.parse_args()
    r=experiment(a.rates,a.deadlines,a.requests,a.repeats); path=Path(a.out);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(r,separators=(',',':'))+'\n',encoding='utf-8');print(json.dumps(r['summary'],indent=2))
