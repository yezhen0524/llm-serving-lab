import asyncio
import json
import httpx
from serving.gateway import Admission, Settings, create_app


PAYLOAD = {'model':'demo','messages':[{'role':'user','content':'hello'}],'stream':True}


class SlowStream(httpx.AsyncByteStream):
    def __init__(self):
        self.closed = False

    async def __aiter__(self):
        yield b'data: {"choices": []}\n\n'
        await asyncio.sleep(10)
        yield b'data: [DONE]\n\n'

    async def aclose(self):
        self.closed = True


def test_pool_lifecycle_and_reuse():
    async def case():
        app = create_app(Settings({'demo':'http://fake/v1'}), httpx.MockTransport(lambda r: httpx.Response(200,json={'ok':True})))
        async with app.router.lifespan_context(app):
            pool = app.state.upstream_client
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
                for _ in range(3):
                    r = await c.post('/v1/chat/completions',json={**PAYLOAD,'stream':False})
                    assert r.status_code == 200 and not pool.is_closed
                    assert app.state.upstream_client is pool
            assert app.state.gate.active == 0
        assert pool.is_closed
    asyncio.run(case())


def test_disconnect_closes_upstream_and_releases_capacity():
    async def case():
        stream = SlowStream()
        app = create_app(Settings({'demo':'http://fake/v1'},max_active=1,max_pending=0),httpx.MockTransport(lambda r:httpx.Response(200,headers={'content-type':'text/event-stream'},stream=stream)))
        sent = asyncio.Event()
        request_read = False
        async def receive():
            nonlocal request_read
            if not request_read:
                request_read = True
                return {'type':'http.request','body':json.dumps(PAYLOAD).encode(),'more_body':False}
            await sent.wait()
            return {'type':'http.disconnect'}
        async def send(message):
            if message['type']=='http.response.body' and message.get('body'):
                sent.set()
        scope = {'type':'http','asgi':{'version':'3.0','spec_version':'2.3'},'http_version':'1.1','method':'POST','scheme':'http','path':'/v1/chat/completions','raw_path':b'/v1/chat/completions','query_string':b'','headers':[(b'content-type',b'application/json')],'server':('test',80),'client':('test',12345),'root_path':''}
        async with app.router.lifespan_context(app):
            await asyncio.wait_for(app(scope,receive,send),timeout=2)
            assert stream.closed
            assert app.state.gate.active == app.state.gate.pending == 0
            assert app.state.counts['cancelled'] == 1
    asyncio.run(case())


def test_cancelled_waiter_does_not_consume_permit():
    async def case():
        gate = Admission(Settings({},max_active=1,max_pending=1))
        await gate.acquire()
        waiter = asyncio.create_task(gate.acquire())
        await asyncio.sleep(0)
        assert gate.pending == 1
        waiter.cancel()
        try:
            await waiter
        except asyncio.CancelledError:
            pass
        assert gate.pending == 0 and gate.active == 1
        gate.release()
        await gate.acquire()
        gate.release()
        assert gate.active == 0
    asyncio.run(case())


def test_midstream_error_closes_upstream():
    class BrokenStream(SlowStream):
        async def __aiter__(self):
            yield b'data: {}\n\n'
            raise httpx.ReadError('simulated upstream disconnect')
    async def case():
        stream = BrokenStream()
        app = create_app(Settings({'demo':'http://fake/v1'}),httpx.MockTransport(lambda r:httpx.Response(200,headers={'content-type':'text/event-stream'},stream=stream)))
        async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
            try:
                await c.post('/v1/chat/completions',json=PAYLOAD)
            except Exception:
                pass
            else:
                raise AssertionError('midstream failure was hidden')
            assert stream.closed and app.state.gate.active == 0
            assert app.state.counts['failed'] == 1
    asyncio.run(case())
