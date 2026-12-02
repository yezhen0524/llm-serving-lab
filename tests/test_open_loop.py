import asyncio
import time
import httpx
import pytest
from benchmarks.open_loop import run


def test_open_loop_arrivals_do_not_wait_for_completion():
    async def case():
        active=peak=0
        async def backend(req):
            nonlocal active,peak
            active+=1; peak=max(peak,active)
            await asyncio.sleep(.05)
            active-=1
            return httpx.Response(200,headers={'content-type':'text/event-stream'},
                text='data: {"choices":[{"delta":{"content":"x"}}]}\n\ndata: [DONE]\n\n')
        r=await run('http://test/v1','mock',4,200,transport=httpx.MockTransport(backend))
        assert peak>1 and r['summary']['successful']==4
        assert [x['scheduled_seconds'] for x in r['rows']]==[0,.005,.01,.015]
        assert r['summary']['successful_output_tokens_per_second'] is None
        assert all(x['completion_seconds']>=x['launch_seconds'] for x in r['rows'])
    asyncio.run(case())


def test_rejections_count_against_slo():
    async def case():
        r=await run('http://test/v1','mock',3,100,transport=httpx.MockTransport(lambda req:httpx.Response(429)))
        assert r['status_counts']=={'429':3} and r['summary']['slo_fraction']==0
    asyncio.run(case())
    with pytest.raises(ValueError): asyncio.run(run('http://test/v1','mock',0,10))
