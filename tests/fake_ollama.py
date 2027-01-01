"""A made-up Ollama on a real port (127.0.0.1, 8765 and up), for the tests of several servers of one model (test_groups.py). It answers as Ollama does
(/api/version, /api/tags, /api/show, /v1/models, /api/chat streamed as lines of JSON), and can be told to be slow, to wait, to break off, or to be gone.
No model, no GPU: its answer is "I am <its name>." in pieces."""
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def free_port(start: int = 8765) -> int:
    for p in range(start, start + 200):
        with socket.socket() as s:
            try:
                s.bind(('127.0.0.1', p))
                return p
            except OSError:
                continue
    raise RuntimeError('no free port from 8765')


class Fake:
    """`how`: 'ok'; 'slow' (says nothing for `slow` seconds, then answers); 'dies' (one piece of the answer, then the connection's cut); 'dies_first'
    (the answer's head, then cut, before a word); 'refuses' (Ollama's error, with a 500). `hold`: an event each answer waits for before its first word"""

    def __init__(self, name: str, models=('gemma4:e4b',), port: int | None = None, sizes=None, caps=None):
        """`sizes`: {model: bytes} as /api/tags says them (else 1); `caps`: {model: capabilities} as /api/show says them (else completion, tools)"""
        self.name, self.models, self.how, self.slow, self.hold = name, list(models), 'ok', 5.0, None
        self.sizes, self.caps = dict(sizes or {}), dict(caps or {})
        self.asked, self.now, self.most, self.bodies = 0, 0, 0, []
        self._mx = threading.Lock()
        self.port = port or free_port()
        self.url = f'http://127.0.0.1:{self.port}'
        self.server = None
        self.start()

    def start(self):
        fake = self

        class H(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def _json(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == '/api/version':
                    return self._json(200, {'version': '0.0.0-fake'})
                if self.path == '/api/tags':
                    return self._json(200, {'models': [{'name': m, 'size': fake.sizes.get(m, 1)} for m in fake.models]})
                if self.path == '/v1/models':
                    return self._json(200, {'object': 'list', 'data': [{'id': m, 'object': 'model', 'owned_by': 'library'} for m in fake.models]})
                self._json(404, {'error': 'not found'})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                if self.path == '/api/show':
                    return self._json(200, {'capabilities': fake.caps.get(body.get('model'), ['completion', 'tools']), 'model_info': {'fake.context_length': 32768}} if body.get('model') in fake.models else {})
                if self.path != '/api/chat':
                    return self._json(404, {'error': 'not found'})
                with fake._mx:
                    fake.asked += 1
                    fake.now += 1
                    fake.most = max(fake.most, fake.now)
                    fake.bodies.append(body)
                try:
                    self._chat(body)
                except (BrokenPipeError, ConnectionResetError):  # (askcat gave up on it: a slow one, left out)
                    pass
                finally:
                    with fake._mx:
                        fake.now -= 1

            def _chat(self, body):
                if body.get('model') not in fake.models:
                    return self._json(404, {'error': f"model '{body.get('model')}' not found"})
                if fake.how == 'refuses':
                    return self._json(500, {'error': 'llama runner process has terminated'})
                if fake.how == 'slow':
                    time.sleep(fake.slow)
                if fake.hold is not None:
                    fake.hold.wait(30)
                self.send_response(200)
                self.send_header('Content-Type', 'application/x-ndjson')
                self.end_headers()
                if fake.how == 'dies_first':
                    self.wfile.flush()
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                line = lambda d: self.wfile.write((json.dumps({'model': body['model'], **d}) + '\n').encode())
                for piece in ('I am ', fake.name, '.'):
                    line({'message': {'role': 'assistant', 'content': piece}, 'done': False})
                    self.wfile.flush()
                    if fake.how == 'dies':
                        self.connection.shutdown(socket.SHUT_RDWR)
                        return
                line({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'prompt_eval_count': 5, 'eval_count': 3})
                self.wfile.flush()
                self.close_connection = True

        self.server = ThreadingHTTPServer(('127.0.0.1', self.port), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        """Gone: nothing listens on its port"""
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
