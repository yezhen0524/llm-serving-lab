"""Experimental, single-slot, nonpreemptive queue and server-side event recording."""
import asyncio
from contextvars import ContextVar
from dataclasses import dataclass
import time

from fastapi import HTTPException
from serving.gateway import Settings, create_app

metadata = ContextVar("benchmark_metadata")


@dataclass
class Pending:
    future: asyncio.Future
    order: int
    tokens: int
    key: str


class TraceGate:
    def __init__(self, config, policy):
        self.config = config
        self.policy = policy
        self.active = 0
        self.queue = []
        self.rows = {}
        self.sequence = 0

    @property
    def pending(self):
        return len(self.queue)

    async def acquire(self):
        key, tokens = metadata.get()
        if key in self.rows:
            raise RuntimeError("Duplicate benchmark request id")
        now = time.perf_counter()
        row = self.rows[key] = {"tokens":tokens, "enqueued":now, "order":self.sequence}
        self.sequence += 1
        if not self.active:
            self.active = 1
            row["dispatch"] = now
            return
        if self.pending >= self.config.max_pending:
            row["reject"] = now
            raise HTTPException(429, "admission queue full")
        ticket = Pending(asyncio.get_running_loop().create_future(), row["order"], tokens, key)
        self.queue.append(ticket)
        try:
            async with asyncio.timeout(self.config.queue_timeout):
                await asyncio.shield(ticket.future)
        except BaseException as exc:
            if ticket in self.queue:
                self.queue.remove(ticket)
            else:
                self.release()
            if isinstance(exc, TimeoutError):
                row["reject"] = time.perf_counter()
                raise HTTPException(503, "admission queue timeout") from exc
            raise

    def release(self):
        key, _ = metadata.get()
        self.rows[key]["release"] = time.perf_counter()
        if not self.queue:
            self.active = 0
            return
        chosen = min(self.queue, key=lambda x: (x.tokens, x.order)) if self.policy == "short" else self.queue[0]
        self.queue.remove(chosen)
        self.rows[chosen.key]["dispatch"] = time.perf_counter()
        chosen.future.set_result(None)


def build_app():
    import os
    config = Settings.from_env()
    gate = TraceGate(config, os.environ["BENCH_POLICY"])
    app = create_app(config, admission=gate)

    @app.get("/bench/events")
    def events():
        return gate.rows

    async def instrument(scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/v1/chat/completions":
            return await app(scope, receive, send)
        headers = dict(scope["headers"])
        key = headers[b"x-bench-id"].decode()
        token = metadata.set((key, int(headers[b"x-bench-input-tokens"])))
        try:
            await app(scope, receive, send)
        finally:
            metadata.reset(token)
    return instrument
