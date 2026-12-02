import asyncio
import json
import httpx
import pytest
from benchmarks.backend_contract import run,valid_usage,local_url
from benchmarks.contract_fixture import experiment


def test_actual_loopback_contract():
    r=experiment();assert r['passed'] and r['fixture']
    assert all(v['nonstream_completion_tokens']==v['stream_completion_tokens']==2 for v in r['routes'].values())


def test_usage_and_url_validation():
    assert valid_usage(dict(prompt_tokens=5,completion_tokens=2,total_tokens=7),2)
    assert not valid_usage(dict(prompt_tokens=5,completion_tokens=2,total_tokens=8),2)
    assert not valid_usage(dict(prompt_tokens=5,completion_tokens=True,total_tokens=6),2)
    for url in ('https://example.com/v1','http://localhost:8000/v1','http://127.0.0.1:8000/v1?x=1','http://user@127.0.0.1:8000/v1'):
        with pytest.raises(ValueError): local_url(url)


def test_contract_fails_on_missing_usage_or_model():
    def handler(req):
        if req.method=='GET':return httpx.Response(200,json={'data':[]})
        if json.loads(req.content)['stream']:
            return httpx.Response(200,headers={'content-type':'text/event-stream'},text='data: {"choices":[{"delta":{"content":"hello"}}]}\n\ndata: [DONE]\n\n')
        return httpx.Response(200,json={'choices':[{'message':{'content':'hello'},'finish_reason':'stop'}]})
    r=asyncio.run(run('http://127.0.0.1:8000/v1','http://127.0.0.1:8001/v1','demo','rev',transport=httpx.MockTransport(handler)))
    assert not r['passed'] and not any(v['passed'] for v in r['routes'].values())
