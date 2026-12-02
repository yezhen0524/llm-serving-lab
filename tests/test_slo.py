import asyncio
import json
import httpx
from benchmarks.slo import probe, summarize
from serving.gateway import Settings, create_app


def test_usage_through_gateway():
    def upstream(req):
        assert json.loads(req.content)['stream_options']=={'include_usage':True}
        return httpx.Response(200,headers={'content-type':'text/event-stream'},text='data: {"choices":[{"delta":{"content":"hello"}}]}\n\ndata: {"choices":[],\n'+'data: "usage":{"completion_tokens":3}}\n\ndata: [DONE]\n\n')
    async def case():
        app=create_app(Settings({'demo':'http://fake/v1'}),httpx.MockTransport(upstream))
        async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            r=await probe(client,'http://test/v1','demo','hi',8)
            assert r['success'] and r['completion_tokens']==3
            assert app.state.gate.active==0
    asyncio.run(case())


def test_missing_usage_and_failures_count_against_slo():
    rows=[dict(success=True,first_content_seconds=.1,elapsed_seconds=.2,completion_tokens=None),dict(success=False,first_content_seconds=None,elapsed_seconds=.1,completion_tokens=None)]
    result=summarize(rows,1,.5,1)
    assert result['slo_fraction']==.5 and result['successful_output_tokens_per_second'] is None


def test_truncated_sse_fails():
    async def case():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,headers={'content-type':'text/event-stream'},text='data: {"choices":[{"delta":{"content":"hello"}}]}\n\n'))) as client:
            row=await probe(client,'http://test/v1','demo','hi',8)
            assert not row['success'] and row['first_content_seconds'] is not None
    asyncio.run(case())
