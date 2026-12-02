"""Closed-loop HTTP overload sweep against an isolated synthetic gateway."""
import argparse
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import time
import httpx
from benchmarks.load import benchmark


def run(concurrencies, requests):
    cases = []
    for concurrency in concurrencies:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0)); port = sock.getsockname()[1]
        env = {**os.environ,'SERVING_UPSTREAMS':'{}','SERVING_MAX_ACTIVE':'2','SERVING_MAX_PENDING':'2','SERVING_QUEUE_TIMEOUT':'.025','SERVING_MOCK_DELAY':'.02'}
        url = f'http://127.0.0.1:{port}'
        proc = subprocess.Popen([sys.executable,'-m','uvicorn','serving.gateway:app','--host','127.0.0.1','--port',str(port),'--log-level','error'],env=env)
        try:
            with httpx.Client(timeout=3,trust_env=False) as client:
                for _ in range(100):
                    if proc.poll() is not None: raise RuntimeError('gateway exited')
                    try:
                        if client.get(url+'/healthz').is_success: break
                    except httpx.HTTPError: pass
                    time.sleep(.05)
                else: raise RuntimeError('gateway did not start')
                result = asyncio.run(benchmark(url+'/v1','mock',requests,concurrency,6))
                # Wait for the stream finalizer before reading metrics.
                for _ in range(100):
                    metrics = client.get(url+'/metrics').text
                    if 'serving_active 0\n' in metrics and 'serving_pending 0\n' in metrics: break
                    time.sleep(.01)
                else: raise RuntimeError('gateway leaked capacity')
                result['status_counts'] = dict(Counter(str(row['status']) for row in result['rows']))
                result['metrics'] = metrics
                cases.append(result)
        finally:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
    return {'platform':platform.platform(),'python':platform.python_version(),'scope':'synthetic mock HTTP; closed-loop, not GPU throughput','settings':{'max_active':2,'max_pending':2,'queue_timeout_seconds':.025,'mock_fragment_delay_seconds':.02},'cases':cases}


if __name__ == '__main__':
    p=argparse.ArgumentParser(); p.add_argument('--concurrency',type=int,nargs='+',default=[1,2,4,8]); p.add_argument('--requests',type=int,default=24); p.add_argument('--out',default='artifacts/overload.json'); a=p.parse_args()
    if min(*a.concurrency,a.requests)<1: p.error('counts must be positive')
    result=run(a.concurrency,a.requests); path=Path(a.out); path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print([(r['concurrency'],r['status_counts'],round(r['successful_requests_per_second'],2)) for r in result['cases']])
