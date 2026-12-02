"""Actual loopback upstream/gateway contract; fixture token counts are fabricated by design."""
import asyncio
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import httpx
from benchmarks.backend_contract import run


class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def respond(self,body,media='application/json'):
        self.send_response(200);self.send_header('Content-Type',media);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def do_GET(self):
        self.respond(json.dumps({'data':[{'id':'fixture-model'}]}).encode())
    def do_POST(self):
        req=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert req['model']=='fixture-model'
        usage={'prompt_tokens':5,'completion_tokens':2,'total_tokens':7}
        if req.get('stream'):
            assert req['stream_options']['include_usage']
            events=[{'choices':[{'delta':{'content':'Hello!'}}]}, {'choices':[], 'usage':usage}]
            self.respond((''.join('data: '+json.dumps(x)+'\n\n' for x in events)+'data: [DONE]\n\n').encode(),'text/event-stream')
        else: self.respond(json.dumps({'choices':[{'message':{'content':'Hello!'},'finish_reason':'stop'}],'usage':usage}).encode())
    def log_message(self,*args): pass


def experiment():
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    direct=f'http://127.0.0.1:{server.server_port}/v1'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    gateway=f'http://127.0.0.1:{port}/v1'
    env={**os.environ,'SERVING_UPSTREAMS':json.dumps({'fixture-model':direct}),'SERVING_UPSTREAM_KEY':''}
    proc=subprocess.Popen([sys.executable,'-m','uvicorn','serving.gateway:app','--host','127.0.0.1','--port',str(port),'--log-level','error'],env=env)
    try:
        for _ in range(100):
            if proc.poll() is not None: raise RuntimeError('gateway exited')
            try:
                if httpx.get(gateway[:-3]+'/healthz',timeout=.5,trust_env=False).is_success: break
            except httpx.HTTPError: pass
            time.sleep(.05)
        else: raise RuntimeError('gateway not ready')
        result=asyncio.run(run(direct,gateway,'fixture-model','synthetic-fixture-v1',fixture=True))
        if not result['passed']: raise RuntimeError(result)
        return result
    finally:
        proc.terminate()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: proc.kill();proc.wait()
        server.shutdown();server.server_close();thread.join(timeout=3)


if __name__=='__main__':
    r=experiment();p=Path('artifacts/backend_contract_fixture.json');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(r,indent=2)+'\n',encoding='utf-8');print(json.dumps(r,indent=2))
