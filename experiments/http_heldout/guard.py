"""Loopback-only instrumented gateway extension for the age-guard comparison."""
import os
import time

from serving.gateway import Settings, create_app
from trace_gate import TraceGate, metadata


class GuardGate(TraceGate):
    def release(self):
        if self.policy == "aged" and self.queue:
            now = time.perf_counter()
            oldest = min(self.queue, key=lambda ticket: ticket.order)
            use_age = now - self.rows[oldest.key]["enqueued"] >= float(os.environ["AGE_S"])
            chosen = oldest if use_age else min(self.queue, key=lambda t: (t.tokens, t.order))
            self.rows[chosen.key]["aged_dispatch"] = use_age
            self.queue.remove(chosen)
            self.queue.insert(0, chosen)
        super().release()


def build_app():
    config = Settings.from_env()
    gate = GuardGate(config, os.environ["BENCH_POLICY"])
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
