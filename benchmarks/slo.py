"""SSE probe: count only server-reported usage; failures count against SLO."""
import argparse
import asyncio
import json
import time
from pathlib import Path
import httpx
from benchmarks.load import percentile


async def probe(client, url, model, prompt, max_tokens):
    start = time.perf_counter()
    row = dict(status=None, success=False, first_content_seconds=None,
               last_content_seconds=None, completion_tokens=None, error=None)
    done = False
    try:
        async with client.stream('POST', url.rstrip('/')+'/chat/completions', json={
            'model': model, 'messages': [{'role':'user','content':prompt}],
            'max_tokens':max_tokens, 'temperature':0, 'stream':True,
            'stream_options':{'include_usage':True}}) as response:
            row['status'] = response.status_code
            response.raise_for_status()
            if 'text/event-stream' not in response.headers.get('content-type','').lower():
                raise ValueError('expected SSE')
            lines = []
            async for line in response.aiter_lines():
                if line.startswith('data:'):
                    lines.append(line[5:].lstrip())
                elif not line and lines:
                    event = '\n'.join(lines); lines.clear()
                    if event == '[DONE]':
                        done = True; break
                    data = json.loads(event)
                    if data.get('error'): raise ValueError('upstream error event')
                    if any(c.get('delta',{}).get('content') for c in data.get('choices',[])):
                        elapsed = time.perf_counter()-start
                        if row['first_content_seconds'] is None: row['first_content_seconds'] = elapsed
                        row['last_content_seconds'] = elapsed
                    usage = data.get('usage') or {}
                    n = usage.get('completion_tokens')
                    if type(n) is int and n >= 0: row['completion_tokens'] = n
            row['success'] = done and row['first_content_seconds'] is not None
            if not row['success']: row['error'] = 'incomplete or empty content stream'
    except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
        row['error'] = type(exc).__name__
    row['elapsed_seconds'] = time.perf_counter()-start
    return row


def summarize(rows, elapsed, ttft_slo, e2e_slo):
    ok = [r for r in rows if r['success']]
    good = [r for r in ok if r['first_content_seconds'] <= ttft_slo and r['elapsed_seconds'] <= e2e_slo]
    usage = [r['completion_tokens'] for r in ok if r['completion_tokens'] is not None]
    return dict(requests=len(rows), successful=len(ok), slo_met=len(good),
                slo_fraction=len(good)/len(rows), slo_goodput_requests_per_second=len(good)/elapsed,
                p99_first_content_seconds=percentile([r['first_content_seconds'] for r in ok],.99),
                p99_e2e_seconds=percentile([r['elapsed_seconds'] for r in ok],.99),
                usage_coverage=len(usage), successful_output_tokens_per_second=sum(usage)/elapsed if ok and len(usage)==len(ok) else None)


async def run(url, model, requests, concurrency, max_tokens, ttft_slo, e2e_slo):
    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(timeout=180,trust_env=False) as client:
        async def one(i):
            async with sem:
                return await probe(client,url,model,f'Explain cache locality briefly. Request {i}.',max_tokens)
        start=time.perf_counter()
        rows=await asyncio.gather(*(one(i) for i in range(requests)))
        elapsed=time.perf_counter()-start
    return dict(model=model, concurrency=concurrency, max_tokens=max_tokens,
                elapsed_seconds=elapsed, ttft_slo_seconds=ttft_slo,e2e_slo_seconds=e2e_slo,
                summary=summarize(rows,elapsed,ttft_slo,e2e_slo),rows=rows)


if __name__ == '__main__':
    p=argparse.ArgumentParser(); p.add_argument('--url',default='http://127.0.0.1:8000/v1'); p.add_argument('--model',required=True)
    p.add_argument('--requests',type=int,default=12); p.add_argument('--concurrency',type=int,default=2); p.add_argument('--max-tokens',type=int,default=32)
    p.add_argument('--ttft-slo',type=float,default=1); p.add_argument('--e2e-slo',type=float,default=10); p.add_argument('--out',default='artifacts/slo.json'); a=p.parse_args()
    if min(a.requests,a.concurrency,a.max_tokens,a.ttft_slo,a.e2e_slo)<=0: p.error('positive limits required')
    result=asyncio.run(run(a.url,a.model,a.requests,a.concurrency,a.max_tokens,a.ttft_slo,a.e2e_slo))
    path=Path(a.out); path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8'); print(result['summary'])
