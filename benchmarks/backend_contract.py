"""Local-only readiness contract. Passing is API evidence, not proof of pretrained weights."""
import argparse
import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from benchmarks.slo import probe


def local_url(url):
    p=urlsplit(url)
    if p.scheme!='http' or p.hostname not in ('127.0.0.1','::1') or p.username or p.password or not p.port or p.path.rstrip('/')!='/v1' or p.query or p.fragment:
        raise ValueError('explicit loopback HTTP /v1 endpoint required; use a local tunnel if appropriate')
    return url.rstrip('/')


def valid_usage(value,max_tokens):
    if not isinstance(value,dict): return False
    p,c,t=(value.get(k) for k in ('prompt_tokens','completion_tokens','total_tokens'))
    return all(type(x) is int for x in (p,c,t)) and p>0 and 0<c<=max_tokens and t==p+c


async def inspect(client,url,model,prompt,max_tokens):
    result={'advertised':False,'nonstream_ok':False,'stream_ok':False,'nonstream_completion_tokens':None,'stream_completion_tokens':None,'errors':[]}
    try:
        response=await client.get(url+'/models');response.raise_for_status()
        result['advertised']=any(isinstance(x,dict) and x.get('id')==model for x in response.json()['data'])
        if not result['advertised']: result['errors'].append('model_not_advertised')
    except (httpx.HTTPError,ValueError,TypeError,KeyError): result['errors'].append('model_list_invalid')
    try:
        response=await client.post(url+'/chat/completions',json={'model':model,'messages':[{'role':'user','content':prompt}], 'temperature':0,'max_tokens':max_tokens,'stream':False});response.raise_for_status()
        body=response.json();choice=body['choices'][0];content=choice['message']['content'];usage=body.get('usage')
        result['nonstream_ok']=isinstance(content,str) and bool(content.strip()) and choice.get('finish_reason') in ('stop','length') and valid_usage(usage,max_tokens)
        if valid_usage(usage,max_tokens): result['nonstream_completion_tokens']=usage['completion_tokens']
        if not result['nonstream_ok']: result['errors'].append('nonstream_contract_failed')
    except (httpx.HTTPError,ValueError,TypeError,KeyError,IndexError,AttributeError): result['errors'].append('nonstream_invalid')
    row=await probe(client,url,model,prompt,max_tokens)
    result['stream_completion_tokens']=row['completion_tokens']
    result['stream_ok']=row['success'] and type(row['completion_tokens']) is int and 0<row['completion_tokens']<=max_tokens
    if not result['stream_ok']: result['errors'].append('stream_contract_failed')
    result['passed']=result['advertised'] and result['nonstream_ok'] and result['stream_ok']
    return result


async def run(direct,gateway,model,revision,*,fixture=False,max_tokens=16,transport=None):
    direct,gateway=local_url(direct),local_url(gateway)
    if direct==gateway or not model.strip() or model=='mock' or not revision.strip() or not 1<=max_tokens<=128:
        raise ValueError('distinct endpoints, non-mock model, revision label and 1..128 tokens required')
    async with httpx.AsyncClient(timeout=30,trust_env=False,transport=transport) as client:
        reports={}
        for name,url in [('direct',direct),('gateway',gateway)]:
            reports[name]=await inspect(client,url,model,'Reply with a short greeting.',max_tokens)
    return dict(model=model,revision_label=revision,scope='synthetic HTTP fixture; no model computation' if fixture else 'operator-declared model identity; API contract only; verify weights separately',fixture=fixture,max_tokens=max_tokens,passed=all(r['passed'] for r in reports.values()),routes=reports)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--direct',required=True);p.add_argument('--gateway',required=True);p.add_argument('--model',required=True);p.add_argument('--revision',required=True);p.add_argument('--max-tokens',type=int,default=16);p.add_argument('--out',default='artifacts/backend_contract.json');a=p.parse_args()
    r=asyncio.run(run(a.direct,a.gateway,a.model,a.revision,max_tokens=a.max_tokens))
    path=Path(a.out);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(r,indent=2)+'\n',encoding='utf-8');print(json.dumps(r,indent=2));raise SystemExit(0 if r['passed'] else 1)
