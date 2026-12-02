"""Real loopback streaming and deadline contracts (JDK 21)."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import shutil
import socket
import subprocess
import threading
import time
import httpx
import pytest
from benchmarks.slo import probe
import asyncio


@pytest.fixture(scope='module')
def stream_proxy(tmp_path_factory):
    if not shutil.which('java') or not shutil.which('javac'):
        pytest.skip('JDK 21 required')
    target=tmp_path_factory.mktemp('stream_classes')
    subprocess.run(['javac','--release','21','-d',str(target),'java/Gateway.java'],check=True)
    release=threading.Event()
    first=b'data: {"choices":[{"delta":{"content":"hello"}}]}\n\n'
    done=b'data: [DONE]\n\n'
    class Handler(BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def do_POST(self):
            body=self.rfile.read(int(self.headers['Content-Length']))
            self.send_response(200); self.send_header('Content-Type','text/event-stream')
            self.send_header('Content-Length',str(len(first)+len(done))); self.end_headers()
            try:
                self.wfile.write(first); self.wfile.flush()
                if body==b'early': release.wait(5)
                if body==b'stall' or b'"content":"stall"' in body: time.sleep(2)
                self.wfile.write(done); self.wfile.flush()
            except OSError: pass
        def log_message(self,*args): pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    url=f'http://127.0.0.1:{port}'
    proc=subprocess.Popen(['java','-cp',str(target),'Gateway',str(port),f'http://127.0.0.1:{server.server_port}/v1/chat/completions','1','0','200','1000'])
    try:
        for _ in range(100):
            if proc.poll() is not None: raise RuntimeError('Java proxy exited')
            try:
                if httpx.get(url+'/healthz',timeout=.5,trust_env=False).is_success: break
            except httpx.HTTPError: pass
            time.sleep(.05)
        else: raise RuntimeError('Java proxy failed to start')
        yield url,release
    finally:
        release.set(); proc.terminate(); proc.wait(timeout=10)
        server.shutdown(); server.server_close(); thread.join(timeout=3)


def test_first_event_before_upstream_finishes_and_overload(stream_proxy):
    url,release=stream_proxy
    with httpx.Client(trust_env=False,timeout=3) as c:
        try:
            with c.stream('POST',url+'/v1/chat/completions',content=b'early') as r:
                lines=r.iter_lines()
                assert 'hello' in next(lines)
                assert not release.is_set()
                assert c.post(url+'/v1/chat/completions',content=b'normal').status_code==429
                release.set()
                assert 'data: [DONE]' in list(lines)
        finally: release.set()
        assert c.post(url+'/v1/chat/completions',content=b'normal').status_code==200


def test_stalled_stream_deadline_and_recovery(stream_proxy):
    url,_=stream_proxy
    async def case():
        async with httpx.AsyncClient(trust_env=False,timeout=4) as c:
            r=await probe(c,url+'/v1','mock','stall',8)
            assert not r['success'] and r['first_content_seconds'] is not None
            assert r['elapsed_seconds']<1.9
            good=await probe(c,url+'/v1','mock','normal',8)
            assert good['success']
    asyncio.run(case())


def test_downstream_disconnect_recovers_by_idle_deadline(stream_proxy):
    url,_=stream_proxy
    with httpx.Client(trust_env=False,timeout=3) as c:
        start=time.monotonic()
        with c.stream('POST',url+'/v1/chat/completions',content=b'stall') as r:
            assert 'hello' in next(r.iter_lines())
        # The proxy may not notice the disconnect while blocked reading upstream.
        # The idle deadline must nevertheless free its sole active slot.
        while time.monotonic()-start < 1.9:
            status=c.post(url+'/v1/chat/completions',content=b'normal').status_code
            if status==200: break
            assert status==429
            time.sleep(.05)
        else: pytest.fail('active slot did not recover by deadline')
