"""Closed-loop SSE load test. TTFT uses first nonempty content delta, not first byte."""
import argparse
import asyncio
import json
import math
import time
from pathlib import Path
import httpx


def percentile(values, p):
    values = sorted(values)
    return values[max(0, math.ceil(len(values)*p)-1)] if values else None


async def benchmark(url, model, total, concurrency, max_tokens):
    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(timeout=180, limits=httpx.Limits(max_connections=concurrency)) as client:
        async def one(i):
            async with sem:
                start = time.perf_counter()
                ttft = None
                done = False
                status = None
                try:
                    payload = {'model': model, 'messages': [{'role': 'user', 'content': f'Explain cache locality briefly. Request {i}.'}], 'stream': True, 'max_tokens': max_tokens}
                    async with client.stream('POST', url.rstrip('/')+'/chat/completions', json=payload) as resp:
                        status = resp.status_code
                        if resp.is_success:
                            async for line in resp.aiter_lines():
                                if not line.startswith('data:'): continue
                                event = line[5:].strip()
                                if event == '[DONE]':
                                    done = True
                                    break
                                data = json.loads(event)
                                if any(c.get('delta', {}).get('content') for c in data.get('choices', [])) and ttft is None:
                                    ttft = time.perf_counter() - start
                    error = None if status == 200 and done and ttft is not None else 'HTTP error or incomplete content stream'
                except (httpx.HTTPError, ValueError) as exc:
                    error = type(exc).__name__
                return {'request_id': i, 'status': status, 'success': error is None, 'error': error, 'first_content_seconds': ttft, 'elapsed_seconds': time.perf_counter()-start}
        begin = time.perf_counter()
        rows = await asyncio.gather(*(one(i) for i in range(total)))
        elapsed = time.perf_counter() - begin
    ok = [r for r in rows if r['success']]
    return {'model': model, 'synthetic_backend': model == 'mock', 'requests': total, 'concurrency': concurrency, 'successful': len(ok), 'failed': total-len(ok), 'elapsed_seconds': elapsed, 'successful_requests_per_second': len(ok)/elapsed, 'p50_first_content_seconds': percentile([r['first_content_seconds'] for r in ok], .5), 'p99_first_content_seconds': percentile([r['first_content_seconds'] for r in ok], .99), 'p99_end_to_end_seconds': percentile([r['elapsed_seconds'] for r in ok], .99), 'rows': rows}


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--url', default='http://127.0.0.1:8000/v1')
    p.add_argument('--model', default='mock')
    p.add_argument('--requests', type=int, default=20)
    p.add_argument('--concurrency', type=int, default=4)
    p.add_argument('--max-tokens', type=int, default=32)
    p.add_argument('--out', default='artifacts/load.json')
    a = p.parse_args()
    if min(a.requests, a.concurrency, a.max_tokens) < 1: p.error('counts must be positive')
    result = asyncio.run(benchmark(a.url, a.model, a.requests, a.concurrency, a.max_tokens))
    path = Path(a.out); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k != 'rows'}, indent=2))
