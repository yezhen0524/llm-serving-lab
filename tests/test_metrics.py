import asyncio
import httpx
from serving.gateway import Settings, create_app
from serving.metrics import Histogram


def test_histogram_cumulative_and_infinite_bucket():
    h = Histogram('test_seconds', (.1, .2))
    for value in (.05, .1, .15, .3):
        h.observe(value)
    assert h.render() == ['# TYPE test_seconds histogram', 'test_seconds_bucket{le="0.1"} 2', 'test_seconds_bucket{le="0.2"} 3', 'test_seconds_bucket{le="+Inf"} 4', 'test_seconds_sum 0.600000000', 'test_seconds_count 4']


def test_histograms_and_rejection_reconcile():
    async def case():
        app = create_app(Settings({}, max_active=1, max_pending=0, mock_delay=.02))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            request = {'model':'mock','messages':[{'role':'user','content':'test'}],'stream':True}
            replies = await asyncio.gather(*(client.post('/v1/chat/completions',json=request) for _ in range(5)))
            assert sorted(r.status_code for r in replies) == [200,429,429,429,429]
            metrics = (await client.get('/metrics')).text
            for line in ['serving_active 0','serving_pending 0','serving_admission_rejected_total{reason="full"} 4','serving_admission_rejected_total{reason="timeout"} 0','serving_admission_wait_seconds_count 1','serving_request_duration_seconds_count 1','serving_request_duration_seconds_bucket{le="+Inf"} 1']:
                assert line in metrics.splitlines()
    asyncio.run(case())
