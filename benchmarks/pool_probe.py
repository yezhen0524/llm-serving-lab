"""Local HTTP/1.1 upstream probe: count TCP connections vs sequential requests."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import threading
import time
import socket
import os
import httpx


class Upstream(ThreadingHTTPServer):
    daemon_threads = True
    connections = 0
    requests = 0

    def get_request(self):
        sock, addr = super().get_request()
        self.connections += 1
        return sock, addr


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        self.server.requests += 1
        body = b'{"choices":[{"message":{"content":"synthetic upstream"}}]}'
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def run(n=12):
    upstream = Upstream(('127.0.0.1',0),Handler)
    thread = threading.Thread(target=upstream.serve_forever,daemon=True)
    thread.start()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    env = {**os.environ,'SERVING_UPSTREAMS':json.dumps({'demo':f'http://127.0.0.1:{upstream.server_port}/v1'}),'SERVING_MAX_ACTIVE':'1'}
    proc = subprocess.Popen([sys.executable,'-m','uvicorn','serving.gateway:app','--host','127.0.0.1','--port',str(port),'--log-level','error'],env=env)
    try:
        with httpx.Client(timeout=3,trust_env=False) as client:
            for _ in range(100):
                if proc.poll() is not None: raise RuntimeError('gateway exited')
                try:
                    if client.get(url+'/healthz').is_success: break
                except httpx.HTTPError: pass
                time.sleep(.05)
            else: raise RuntimeError('gateway did not start')
            for _ in range(n):
                r = client.post(url+'/v1/chat/completions',json={'model':'demo','messages':[{'role':'user','content':'hello'}]})
                r.raise_for_status()
                assert r.json()['choices'][0]['message']['content']=='synthetic upstream'
            metrics = client.get(url+'/metrics').text
        return dict(requests=upstream.requests,tcp_connections=upstream.connections,all_responses_valid=True,no_active='serving_active 0' in metrics,synthetic_upstream=True)
    finally:
        proc.terminate()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait()
        upstream.shutdown(); upstream.server_close(); thread.join(timeout=2)


if __name__ == '__main__':
    p=argparse.ArgumentParser(); p.add_argument('--requests',type=int,default=12); p.add_argument('--out',default='artifacts/pool_probe.json'); a=p.parse_args()
    if a.requests<1: p.error('requests must be positive')
    result=run(a.requests); path=Path(a.out); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8'); print(result)
