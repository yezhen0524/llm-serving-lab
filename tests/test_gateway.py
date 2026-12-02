import asyncio
import json
import httpx
from serving.gateway import Settings, create_app


def req(stream=False, model='mock'):
    return {'model': model, 'messages': [{'role': 'user', 'content': 'hello'}], 'stream': stream}


def run(coro):
    return asyncio.run(coro)


def test_mock_and_metrics():
    async def case():
        app = create_app(Settings({}, mock_delay=0))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as c:
            assert (await c.get('/healthz')).status_code == 200
            assert (await c.get('/v1/models')).json()['data'][0]['id'] == 'mock'
            r = await c.post('/v1/chat/completions', json=req())
            assert r.json()['choices'][0]['message']['content'] == 'Mock response for gateway testing.'
            r = await c.post('/v1/chat/completions', json=req(True))
            events = [line[6:] for line in r.text.splitlines() if line.startswith('data: ')]
            assert events[-1] == '[DONE]'
            assert ''.join(json.loads(e)['choices'][0]['delta'].get('content', '') for e in events[:-1]) == 'Mock response for gateway testing.'
            assert (await c.post('/v1/chat/completions', json=req(model='bad'))).status_code == 404
            assert (await c.post('/v1/chat/completions', json={'model': 'mock', 'messages': []})).status_code == 422
            m = (await c.get('/metrics')).text
            assert 'serving_active 0' in m and 'serving_requests_completed_total 2' in m
    run(case())


def test_bounded_admission_and_recovery():
    async def case():
        app = create_app(Settings({}, max_active=1, max_pending=0, mock_delay=.04))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as c:
            first = asyncio.create_task(c.post('/v1/chat/completions', json=req()))
            for _ in range(100):
                if app.state.gate.active: break
                await asyncio.sleep(.001)
            assert app.state.gate.active == 1
            assert (await c.post('/v1/chat/completions', json=req())).status_code == 429
            assert (await first).status_code == 200
            assert (await c.post('/v1/chat/completions', json=req())).status_code == 200
            assert app.state.gate.active == app.state.gate.pending == 0
    run(case())


def test_queue_timeout():
    async def case():
        app = create_app(Settings({}, max_active=1, max_pending=1, mock_delay=.05, queue_timeout=.01))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as c:
            task = asyncio.create_task(c.post('/v1/chat/completions', json=req()))
            for _ in range(100):
                if app.state.gate.active: break
                await asyncio.sleep(.001)
            assert (await c.post('/v1/chat/completions', json=req())).status_code == 503
            assert (await task).status_code == 200
            assert app.state.gate.active == app.state.gate.pending == 0
    run(case())


def test_upstream_routing_and_sse():
    def upstream(r):
        assert r.url.path == '/v1/chat/completions'
        data = json.loads(r.content)
        if data['stream']:
            return httpx.Response(200, headers={'content-type': 'text/event-stream'}, text='data: [DONE]\n\n')
        return httpx.Response(200, json={'model': data['model']})
    async def case():
        app = create_app(Settings({'demo': 'http://fake/v1'}), httpx.MockTransport(upstream))
        async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as c:
            assert (await c.post('/v1/chat/completions', json=req(model='demo'))).json()['model'] == 'demo'
            assert (await c.post('/v1/chat/completions', json=req(True, 'demo'))).text == 'data: [DONE]\n\n'
            assert app.state.gate.active == 0
    run(case())


def test_upstream_error_releases_capacity():
    async def case():
        app = create_app(Settings({'demo': 'http://fake/v1'}), httpx.MockTransport(lambda r: httpx.Response(503)))
        async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as c:
            assert (await c.post('/v1/chat/completions', json=req(model='demo'))).status_code == 502
            assert app.state.gate.active == 0 and app.state.counts['failed'] == 1
    run(case())


def test_simultaneous_admission_is_bounded():
    async def case():
        app = create_app(Settings({}, max_active=1, max_pending=0, mock_delay=.02))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as c:
            responses = await asyncio.gather(*(c.post('/v1/chat/completions', json=req()) for _ in range(10)))
            assert sorted(r.status_code for r in responses) == [200] + [429]*9
            assert app.state.gate.active == app.state.gate.pending == 0
    run(case())
