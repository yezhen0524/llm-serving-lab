"""Local-first OpenAI-compatible inference gateway (limited chat API subset)."""
import asyncio
import json
import os
import time
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal

import anyio
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
from serving.metrics import Histogram


class Message(BaseModel):
    role: Literal['system', 'user', 'assistant']
    content: str = Field(max_length=32000)


class StreamOptions(BaseModel):
    include_usage: bool = True


class ChatRequest(BaseModel):
    model: str = Field(min_length=1, max_length=128)
    messages: list[Message] = Field(min_length=1, max_length=128)
    max_tokens: int = Field(default=32, ge=1, le=2048)
    stream: bool = False
    temperature: float = Field(default=0.0, ge=0, le=2)
    stream_options: StreamOptions | None = None


@dataclass(frozen=True)
class Settings:
    upstreams: dict[str, str]
    max_active: int = 2
    max_pending: int = 8
    queue_timeout: float = 2.0
    upstream_timeout: float = 120.0
    mock_delay: float = 0.01
    upstream_key: str = ''

    @classmethod
    def from_env(cls):
        upstreams = json.loads(os.getenv('SERVING_UPSTREAMS', '{}'))
        if not isinstance(upstreams, dict) or not all(isinstance(k, str) and isinstance(v, str) and v.startswith(('http://', 'https://')) for k, v in upstreams.items()):
            raise ValueError('SERVING_UPSTREAMS must map model names to HTTP(S) base URLs')
        if 'mock' in upstreams:
            raise ValueError('mock is reserved')
        return cls(upstreams, int(os.getenv('SERVING_MAX_ACTIVE', '2')),
                   int(os.getenv('SERVING_MAX_PENDING', '8')),
                   float(os.getenv('SERVING_QUEUE_TIMEOUT', '2')),
                   float(os.getenv('SERVING_UPSTREAM_TIMEOUT', '120')),
                   float(os.getenv('SERVING_MOCK_DELAY', '.01')),
                   os.getenv('SERVING_UPSTREAM_KEY', ''))


class Admission:
    """Single-event-loop bounded admission. Not distributed, not a rate limiter."""
    def __init__(self, config):
        if config.max_active < 1 or config.max_pending < 0 or config.queue_timeout <= 0 or config.upstream_timeout <= 0 or config.mock_delay < 0:
            raise ValueError('invalid serving limits')
        self.config = config
        self.sem = asyncio.Semaphore(config.max_active)
        self.active = self.pending = 0

    async def acquire(self):
        if self.active + self.pending >= self.config.max_active + self.config.max_pending:
            raise HTTPException(429, 'admission queue full', headers={'Retry-After': '1'})
        self.pending += 1
        try:
            with anyio.fail_after(self.config.queue_timeout):
                await self.sem.acquire()
            self.active += 1
        except TimeoutError as exc:
            raise HTTPException(503, 'admission queue timeout', headers={'Retry-After': '1'}) from exc
        finally:
            self.pending -= 1

    def release(self):
        self.active -= 1
        self.sem.release()


def mock_fragments(req):
    # Deliberately synthetic: never presented as model output or tokenizer counts.
    return ['Mock', ' response', ' for', ' gateway', ' testing', '.'][:req.max_tokens]


class ManagedStreamingResponse(StreamingResponse):
    """Finalize even if ASGI disconnects before the iterator is exhausted."""
    def __init__(self, content, finish):
        super().__init__(content, media_type='text/event-stream')
        self.finish = finish

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                try:
                    await self.body_iterator.aclose()
                finally:
                    await self.finish('cancelled')


def create_app(config=None, transport=None, admission=None):
    config = config or Settings.from_env()
    gate = Admission(config) if admission is None else admission
    counts = Counter()
    queue_hist = Histogram("serving_admission_wait_seconds")
    duration_hist = Histogram("serving_request_duration_seconds")
    @asynccontextmanager
    async def lifespan(app):
        headers = {'Authorization': f'Bearer {config.upstream_key}'} if config.upstream_key else {}
        limits = httpx.Limits(max_connections=config.max_active, max_keepalive_connections=config.max_active)
        async with httpx.AsyncClient(timeout=config.upstream_timeout, headers=headers,
                                     limits=limits, transport=transport) as client:
            app.state.upstream_client = client
            yield

    app = FastAPI(title='LLM Serving Lab', version='0.9.0', lifespan=lifespan)
    app.state.gate = gate
    app.state.counts = counts

    @app.get('/healthz')
    async def health():
        return {'status': 'ok', 'scope': 'gateway liveness, not model readiness'}

    @app.get('/v1/models')
    async def models():
        return {'object': 'list', 'data': [{'id': m, 'object': 'model'} for m in ['mock', *config.upstreams]]}

    @app.get('/metrics', response_class=PlainTextResponse)
    async def metrics():
        rows = [f'serving_active {gate.active}', f'serving_pending {gate.pending}']
        for name in ['accepted', 'rejected', 'completed', 'failed', 'cancelled']:
            rows.append(f'serving_requests_{name}_total {counts[name]}')
        rows.extend(f'serving_admission_rejected_total{{reason="{reason}"}} {counts[reason]}' for reason in ('full', 'timeout'))
        rows.extend(queue_hist.render())
        rows.extend(duration_hist.render())
        return '\n'.join(rows) + '\n'

    @app.post('/v1/chat/completions')
    async def chat(req: ChatRequest):
        if req.model != 'mock' and req.model not in config.upstreams:
            raise HTTPException(404, 'unknown model')
        started = time.perf_counter()
        try:
            await gate.acquire()
        except HTTPException as exc:
            counts['rejected'] += 1
            counts['full' if exc.status_code == 429 else 'timeout'] += 1
            raise
        counts['accepted'] += 1
        queue_hist.observe(time.perf_counter() - started)
        response = None
        finished = False

        async def finish(status):
            nonlocal finished
            if finished:
                return
            finished = True
            counts[status] += 1
            duration_hist.observe(time.perf_counter() - started)
            try:
                if response is not None:
                    with anyio.CancelScope(shield=True):
                        await response.aclose()
            finally:
                gate.release()

        try:
            if req.model == 'mock':
                rid = 'chatcmpl-' + uuid.uuid4().hex
                created = int(time.time())
                parts = mock_fragments(req)
                base = {'id': rid, 'created': created, 'model': 'mock'}
                if not req.stream:
                    await asyncio.sleep(config.mock_delay * len(parts))
                    result = {**base, 'object': 'chat.completion', 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': ''.join(parts)}, 'finish_reason': 'stop'}]}
                    await finish('completed')
                    return result

                async def mock_stream():
                    status = 'cancelled'
                    try:
                        for part in parts:
                            await asyncio.sleep(config.mock_delay)
                            yield 'data: ' + json.dumps({**base, 'object': 'chat.completion.chunk', 'choices': [{'index': 0, 'delta': {'content': part}, 'finish_reason': None}]}) + '\n\n'
                        yield 'data: ' + json.dumps({**base, 'object': 'chat.completion.chunk', 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}]}) + '\n\n'
                        yield 'data: [DONE]\n\n'
                        status = 'completed'
                    except Exception:
                        status = 'failed'
                        raise
                    finally:
                        await finish(status)

                return ManagedStreamingResponse(mock_stream(), finish)

            client = app.state.upstream_client
            upstream = config.upstreams[req.model].rstrip('/') + '/chat/completions'
            request = client.build_request('POST', upstream, json=req.model_dump(exclude_none=True))
            response = await client.send(request, stream=True)
            if not response.is_success:
                raise HTTPException(502, f'upstream HTTP {response.status_code}')
            if not req.stream:
                await response.aread()
                result = response.json()
                await finish('completed')
                return result
            if 'text/event-stream' not in response.headers.get('content-type', '').lower():
                raise HTTPException(502, 'upstream did not return SSE')

            async def relay():
                status = 'cancelled'
                try:
                    async for chunk in response.aiter_bytes():
                        yield chunk
                    status = 'completed'
                except Exception:
                    status = 'failed'
                    raise
                finally:
                    await finish(status)

            return ManagedStreamingResponse(relay(), finish)
        except asyncio.CancelledError:
            await finish('cancelled')
            raise
        except HTTPException:
            await finish('failed')
            raise
        except (httpx.HTTPError, ValueError) as exc:
            await finish('failed')
            raise HTTPException(502, 'upstream unavailable or malformed response') from exc
        except Exception:
            await finish('failed')
            raise

    return app


app = create_app()

