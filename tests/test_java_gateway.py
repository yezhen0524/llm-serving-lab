"""Real loopback contract tests for the independent Java proxy (JDK 21)."""
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import socket
import subprocess
import threading
import time
import httpx
import pytest


@pytest.fixture(scope='module')
def proxy(tmp_path_factory):
    if not shutil.which('java') or not shutil.which('javac'):
        pytest.skip('JDK 21 required')
    target=tmp_path_factory.mktemp('classes')
    subprocess.run(['javac','--release','21','-d',str(target),'java/Gateway.java'],check=True)
    started=threading.Event(); release=threading.Event()
    class Handler(BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def do_POST(self):
            body=self.rfile.read(int(self.headers['Content-Length']))
            if body==b'hold':
                started.set(); release.wait(5)
            status=429 if body==b'error' else 200
            payload=b'data: {"choices":[]}\n\ndata: [DONE]\n\n'
            self.send_response(status); self.send_header('Content-Type','text/event-stream')
            self.send_header('Content-Length',str(len(payload))); self.end_headers(); self.wfile.write(payload)
        def log_message(self,*args): pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    url=f'http://127.0.0.1:{port}'
    proc=subprocess.Popen(['java','-cp',str(target),'Gateway',str(port),f'http://127.0.0.1:{server.server_port}/v1/chat/completions','1','1','200'])
    try:
        for _ in range(100):
            if proc.poll() is not None: raise RuntimeError('Java proxy exited')
            try:
                if httpx.get(url+'/healthz',timeout=.5,trust_env=False).is_success: break
            except httpx.HTTPError: pass
            time.sleep(.05)
        else: raise RuntimeError('Java proxy failed to start')
        yield url+'/v1/chat/completions',started,release
    finally:
        release.set(); proc.terminate(); proc.wait(timeout=10)
        server.shutdown(); server.server_close(); thread.join(timeout=3)


def test_java_stream_and_status(proxy):
    url,_,_=proxy
    with httpx.Client(trust_env=False) as c:
        r=c.post(url,content=b'hello')
        assert r.status_code==200 and r.headers['content-type']=='text/event-stream'
        assert r.content.endswith(b'data: [DONE]\n\n')
        assert c.post(url,content=b'error').status_code==429
        assert c.get(url).status_code==405
        assert c.post(url,content=b'x'*(1024*1024+1)).status_code==413
        assert c.post(url,content=b'hello').status_code==200


def test_java_queue_timeout_and_recovery(proxy):
    url,started,release=proxy
    with ThreadPoolExecutor(2) as pool, httpx.Client(trust_env=False,timeout=5) as c:
        first=pool.submit(c.post,url,content=b'hold')
        try:
            assert started.wait(3)
            assert c.post(url,content=b'hello').status_code==503
        finally:
            release.set()
        assert first.result().status_code==200
        assert c.post(url,content=b'hello').status_code==200
