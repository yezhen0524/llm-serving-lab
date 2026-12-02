"""Paired direct vs Java-proxied HTTP benchmark against the same synthetic gateway."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import httpx
from benchmarks.slo import run


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); return sock.getsockname()[1]


def experiment(repeats=3):
    if repeats<1: raise ValueError('repeats must be positive')
    with tempfile.TemporaryDirectory() as classes:
        subprocess.run(['javac','--release','21','-d',classes,'java/Gateway.java'],check=True)
        up,proxy=port(),port()
        while proxy==up: proxy=port()
        urls={'direct':f'http://127.0.0.1:{up}/v1','java':f'http://127.0.0.1:{proxy}/v1'}
        env={**os.environ,'SERVING_UPSTREAMS':'{}','SERVING_MAX_ACTIVE':'2','SERVING_MAX_PENDING':'2','SERVING_MOCK_DELAY':'.003'}
        processes=[]
        try:
            processes.append(subprocess.Popen([sys.executable,'-m','uvicorn','serving.gateway:app','--host','127.0.0.1','--port',str(up),'--log-level','error'],env=env))
            processes.append(subprocess.Popen(['java','-cp',classes,'Gateway',str(proxy),urls['direct']+'/chat/completions','2','2','2000']))
            for url in urls.values():
                for _ in range(100):
                    if any(p.poll() is not None for p in processes): raise RuntimeError('server exited')
                    try:
                        if httpx.get(url[:-3]+'/healthz',timeout=.5,trust_env=False).is_success: break
                    except httpx.HTTPError: pass
                    time.sleep(.05)
                else: raise RuntimeError('startup timeout')
            rows=[]
            for repeat in range(-2,repeats):
                for route in (('direct','java') if repeat%2==0 else ('java','direct')):
                    r=asyncio.run(run(urls[route],'mock',12,2,6,1,10))
                    if r['summary']['successful']!=12: raise RuntimeError(f'request failure {route}: {r}')
                    if repeat>=0: rows.append(dict(route=route,repeat=repeat,**r))
            summary=[dict(route=route,median_elapsed_seconds=statistics.median(r['elapsed_seconds'] for r in rows if r['route']==route),successful=sum(r['summary']['successful'] for r in rows if r['route']==route)) for route in urls]
            return dict(scope='closed-loop synthetic HTTP; extra Java hop versus direct Python, not language or LLM throughput comparison',summary=summary,rows=rows)
        finally:
            for proc in reversed(processes):
                proc.terminate()
                try: proc.wait(timeout=5)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--repeats',type=int,default=3); p.add_argument('--out',default='artifacts/java.json'); a=p.parse_args()
    r=experiment(a.repeats); path=Path(a.out); path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(r,separators=(',',':'))+'\n',encoding='utf-8'); print(r['summary'])
