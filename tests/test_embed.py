"""Embeddings (plugin.py: /v1/embeddings, and the bus's `embed` for the server's other apps): any embedding model, of the server's own
Ollama (/api/embed), another server of the admin's that speaks OpenAI's way (/v1/embeddings), or an account's own provider with its key;
marked in /v1/models and never a chat's; the admin's default for requests that name none; the limits; float and base64; an agent's token
as for chats; nothing pulled. Through the bus: {texts, model?} -> {model, dims, vectors, limits}, refusals that say the limits, the asking
app logged without the texts. (Task 47) the bus always in the model's turn on the server's loop (known from its start), after everybody's
answers; `busy` in every answer, `texts: []` for it alone; a short keep_alive to Ollama.
A made-up Ollama and a made-up OpenAI-compatible server on real ports (127.0.0.1, 8765 and up), a made-up provider in this process.
No model, no GPU, no real key, nothing on the network.
Run: uv run python tests/test_embed.py"""
import _folder  # (first)
import base64, contextlib, io, json, os, secrets, struct, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
from fake_ollama import free_port

N = [0]
def ok(what, yes, more=''):
    if not yes:
        _tee.close()
        sys.__stderr__.write(log.getvalue()[-3000:])
    assert yes, f'{what}: {more}'
    N[0] += 1

def vec(text: str, dims: int) -> list[float]:
    """A made-up embedding: the same text, the same vector"""
    h = sum(map(ord, text))
    return [((h * (i + 3)) % 97) / 97 for i in range(dims)]

# ---------- the made-up servers: an Ollama (one model that chats, one that embeds) and an OpenAI-compatible one ----------
SEEN = {'ollama': [], 'vllm': [], 'pull': []}
class Fake(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    kind = 'ollama'
    def log_message(self, *a): pass
    def _json(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.kind == 'ollama' and self.path == '/api/tags':
            return self._json(200, {'models': [{'name': 'gemma4:e4b', 'size': 1}, {'name': 'bge-m3:latest', 'size': 1}]})
        if self.kind == 'ollama' and self.path == '/api/version':
            return self._json(200, {'version': '0.0.0-fake'})
        if self.path == '/v1/models':
            ids = ['gemma4:e4b', 'bge-m3:latest'] if self.kind == 'ollama' else ['chat-1', 'my-encoder']
            return self._json(200, {'object': 'list', 'data': [{'id': m, 'object': 'model'} for m in ids]})
        self._json(404, {'error': 'not found'})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        if self.path == '/api/pull':
            SEEN['pull'].append(body); return self._json(200, {'status': 'success'})
        if self.kind == 'ollama' and self.path == '/api/show':
            caps = {'gemma4:e4b': ['completion', 'tools'], 'bge-m3:latest': ['embedding']}.get(body.get('model'))
            return self._json(200, {'capabilities': caps} if caps else {})
        if self.kind == 'ollama' and self.path == '/api/embed':
            SEEN['ollama'].append(body)
            if body.get('model') != 'bge-m3:latest':
                return self._json(404, {'error': f"model \"{body.get('model')}\" not found, try pulling it first"})
            texts = body['input'] if isinstance(body['input'], list) else [body['input']]
            return self._json(200, {'model': body['model'], 'embeddings': [vec(t, 4) for t in texts], 'prompt_eval_count': 7})
        if self.kind == 'vllm' and self.path == '/v1/embeddings':
            SEEN['vllm'].append(body)
            # (in another order than asked, as a service may: put back in order by index)
            return self._json(200, {'object': 'list', 'data': list(reversed([{'object': 'embedding', 'index': i, 'embedding': vec(t, 3)} for i, t in enumerate(body['input'])])), 'model': body['model'], 'usage': {'prompt_tokens': 11, 'total_tokens': 11}})
        self._json(404, {'error': 'not found'})
def serve(kind):
    port = free_port(8771)
    s = ThreadingHTTPServer(('127.0.0.1', port), type('H', (Fake,), {'kind': kind})); s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, port
OLL, OLL_PORT = serve('ollama')
VLLM, VLLM_PORT = serve('vllm')
os.environ['ASKCAT_OLLAMA_URL'] = f'http://127.0.0.1:{OLL_PORT}'
os.environ['ASKCAT_IMAGE_URL'] = ''
os.environ['ASKCAT_SEARCH_URL'] = ''

import httpx
from fastapi.testclient import TestClient
from corecat import App, config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import net

# ---------- a person's provider, made up (llm.example.org): OpenAI's /embeddings, with its key ----------
KEYS_SEEN = []
def provider(request):
    KEYS_SEEN.append(request.headers.get('authorization'))
    if request.url.path.endswith('/models'):
        return httpx.Response(200, json={'object': 'list', 'data': [{'id': 'gpt-x'}, {'id': 'text-embedding-3-small'}]})
    if request.url.path.endswith('/embeddings'):
        b = json.loads(request.content)
        return httpx.Response(200, json={'object': 'list', 'data': [{'object': 'embedding', 'index': i, 'embedding': vec(t, 5)} for i, t in enumerate(b['input'])], 'usage': {'prompt_tokens': 3}})
    return httpx.Response(404)
class Routes(httpx.AsyncBaseTransport):
    def __init__(self): self.llm = httpx.MockTransport(provider)
    async def handle_async_request(self, r):
        if r.url.host == 'llm.example.org':
            return await self.llm.handle_async_request(r)
        raise httpx.ConnectError(f'{r.url.host} could not be found', request=r)
net.public_transport = Routes()

# ---------- another app of the server's, asking askcat through the bus (as pdfcat's server would) ----------
FINDER = App('finder', '1.0.0')
@FINDER.route.post('/vectors')
def finder_vectors(user, body, core):
    try:
        return {'got': core.plugins.ask('askcat', 'embed', user, body, frm='finder')}
    except Exception as e:
        return {'error': f'{type(e).__name__}: {e}'}
@FINDER.route.post('/vectors-async')
async def finder_vectors_async(user, body, core):  # (asked from the loop itself: askcat answers on a loop of its own)
    try:
        return {'got': core.plugins.ask('askcat', 'embed', user, body, frm='finder')}
    except Exception as e:
        return {'error': f'{type(e).__name__}: {e}'}

_tee, log = contextlib.ExitStack(), io.StringIO()
DATA = Path(tempfile.mkdtemp(prefix='askcat-embed-'))
c = TestClient(create_app(C.load(str(DATA)), apps=[plugin.app, FINDER]), follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
ok("the server's loop known as it starts, before any embedding is asked (the bus's `embed` takes the model's turn there)", plugin._loop['main'] is not None and plugin._loop['main'].is_running())
_tee.enter_context(contextlib.redirect_stdout(log)); _tee.enter_context(contextlib.redirect_stderr(log))
A = '/api/askcat'
B1 = {'X-Askcat-Secret': secrets.token_urlsafe(32)}
E = lambda **b: c.post(f'{A}/v1/embeddings', json=b, headers=B1)

# ---------- listed, marked, never a chat's ----------
c.post(f'{A}/admin/sources', json={'name': 'vllm', 'base': f'http://127.0.0.1:{VLLM_PORT}/v1'}).raise_for_status()
c.post(f'{A}/providers', json={'name': 'oa', 'kind': 'openai', 'base': 'https://llm.example.org/v1', 'key': 'k-test', 'sealed': 'vault-sealed-blob'}, headers=B1).raise_for_status()
c.post(f'{A}/providers', json={'name': 'claude', 'kind': 'anthropic', 'base': 'https://llm.example.org', 'key': 'k-test', 'sealed': 'vault-sealed-blob'}, headers=B1).raise_for_status()
listed = {m['id']: m for m in c.get(f'{A}/v1/models', headers=B1).json()['data']}
ok('/v1/models marks the models that embed: by what Ollama says, else by the name', listed['ollama/bge-m3:latest'].get('embedding') and listed['vllm/my-encoder'].get('embedding') is None
   and listed['oa/text-embedding-3-small'].get('embedding') and not listed['ollama/gemma4:e4b'].get('embedding') and not listed['vllm/chat-1'].get('embedding'), {k: v.get('embedding') for k, v in listed.items()})
ok("a new chat never starts with one", c.get(f'{A}/server').json()['default'] == 'ollama/gemma4:e4b')

# ---------- asked ----------
r = E(input=['cats nap', 'at noon'], model='ollama/bge-m3:latest')
got = r.json()
ok("the server's Ollama, by its /api/embed: OpenAI's answer, in order, with the tokens it read", r.status_code == 200 and got['object'] == 'list' and got['model'] == 'ollama/bge-m3:latest'
   and [d['index'] for d in got['data']] == [0, 1] and got['data'][1]['embedding'] == vec('at noon', 4) and got['data'][0]['object'] == 'embedding' and got['usage'] == {'prompt_tokens': 7, 'total_tokens': 7}
   and SEEN['ollama'][-1] == {'model': 'bge-m3:latest', 'input': ['cats nap', 'at noon'], 'truncate': True, 'keep_alive': '30s'}, got)
got = E(input='one text', model='vllm/my-encoder').json()
ok("another server of the admin's, OpenAI's way: one text as a list of one; its answer put back in order", got['data'] == [{'object': 'embedding', 'index': 0, 'embedding': vec('one text', 3)}] and SEEN['vllm'][-1] == {'model': 'my-encoder', 'input': ['one text'], 'encoding_format': 'float'}, got)
got = E(input=['a', 'b'], model='vllm/my-encoder').json()
ok('... several, in the order asked', [d['embedding'] for d in got['data']] == [vec('a', 3), vec('b', 3)], got)
got = E(input=['hello'], model='oa/text-embedding-3-small').json()
ok("an account's own provider, with the key this browser holds", got['data'][0]['embedding'] == vec('hello', 5) and KEYS_SEEN[-1] == 'Bearer k-test', got)
ok('... and without it (another browser): said, as for chats', c.post(f'{A}/v1/embeddings', json={'input': 'x', 'model': 'oa/text-embedding-3-small'}, headers={'X-Askcat-Secret': secrets.token_urlsafe(32)}).status_code == 424)
b64 = E(input=['cats nap'], model='ollama/bge-m3:latest', encoding_format='base64').json()['data'][0]['embedding']
ok('base64: little-endian float32s, as OpenAI gives them', list(struct.unpack('<4f', base64.b64decode(b64))) == [struct.unpack('<f', struct.pack('<f', x))[0] for x in vec('cats nap', 4)], b64)
ok('encoding_format: float or base64 only', E(input='x', model='ollama/bge-m3:latest', encoding_format='int8').status_code == 400)

# ---------- the default, the limits, what can't ----------
got = E(input='no model named').json()
ok("no model named: the first of the server's own that embeds", got['model'] == 'ollama/bge-m3:latest', got)
c.patch(f'{A}/admin', json={'embed_model': 'vllm/my-encoder'}).raise_for_status()
ok("... the admin's default, once set, and shown in Server settings", E(input='x').json()['model'] == 'vllm/my-encoder' and c.get(f'{A}/admin').json()['embed_model'] == 'vllm/my-encoder')
ok('... the admin\'s default is <source>/<model>', c.patch(f'{A}/admin', json={'embed_model': 'nothing'}).status_code == 400)
c.patch(f'{A}/admin', json={'embed_model': None}).raise_for_status()
n_ollama = len(SEEN['ollama'])
for what, inp in (('too many texts', ['x'] * (plugin.EMBED_TEXTS + 1)), ('too much in all', ['y' * 600_000, 'z' * 500_000]), ('not texts', [1, 2]), ('nothing', []), ('an empty text', ['a', '  '])):
    r = E(input=inp, model='ollama/bge-m3:latest')
    ok(f'refused before anything is sent: {what}, with the limits', r.status_code == 400 and r.json()['error']['limits'] == {'texts': plugin.EMBED_TEXTS, 'chars': plugin.EMBED_CHARS} and str(plugin.EMBED_TEXTS) in r.json()['error']['message'], r.text[:200])
ok('... none of them sent', len(SEEN['ollama']) == n_ollama)
r = E(input='x', model='ollama/not-here')
ok("a model the server's Ollama hasn't: Ollama's own word, and nothing pulled", r.status_code == 404 and 'not found' in r.text and not SEEN['pull'], r.text)
r = E(input='x', model='claude/some-model')
ok('a provider that has no embeddings: said so', r.status_code == 400 and 'no embeddings' in r.text, r.text)

# ---------- an agent's token: as for chats ----------
tok = c.post(f'{A}/tokens', json={'name': 'agent'}, headers=B1).json()
AG = {'Authorization': f"Bearer {tok['token']}"}
r = c.post(f'{A}/v1/embeddings', json={'input': 'by an agent', 'model': 'oa/text-embedding-3-small'}, headers=AG)
ok("an agent's token (reading is enough), with the keys it was given", r.status_code == 200 and r.json()['data'][0]['embedding'] == vec('by an agent', 5), r.text[:200])
ok('... and none: refused', c.post(f'{A}/v1/embeddings', json={'input': 'x'}, headers={'Authorization': 'Bearer nothing'}).status_code in (401, 403))
use = plugin._db().one("select sum(requests) n, sum(prompt) p from askcat_usage where model = 'bge-m3:latest'")
ok('kept in the usage, as chats are: each call, the tokens read', (use['n'], use['p']) == (3, 21), dict(use))

# ---------- the bus: the server's other apps ----------
got = c.post('/api/finder/vectors', json={'texts': ['page one', 'page two']}).json()['got']
ok("another app's `embed`: {model, dims, vectors, limits, busy}, the same path and default", got == {'model': 'ollama/bge-m3:latest', 'dims': 4, 'vectors': [vec('page one', 4), vec('page two', 4)], 'busy': 0, 'limits': {'texts': plugin.EMBED_TEXTS, 'chars': plugin.EMBED_CHARS}}, got)
ok('... given back after 30 s by default (not left in VRAM beside the chat model)', SEEN['ollama'][-1]['keep_alive'] == '30s')
for asked_, sent_ in ((5, '5s'), ('2m', '120s'), (99999, f'{plugin.EMBED_KEEP_MOST}s'), ('forever', '30s'), (-1, '30s')):
    c.post('/api/finder/vectors', json={'texts': ['k'], 'keep_alive': asked_}).raise_for_status()
    ok(f'... keep_alive as the body says, within its cap: {asked_!r}', SEEN['ollama'][-1]['keep_alive'] == sent_, SEEN['ollama'][-1])
ok('... nothing for an OpenAI-compatible server', E(input='x', model='vllm/my-encoder', keep_alive=5).status_code == 200 and 'keep_alive' not in json.dumps(SEEN['vllm'][-1]), SEEN['vllm'][-1])
ok('... texts: []: how busy the server is, and the limits, nothing embedded', c.post('/api/finder/vectors', json={'texts': []}).json()['got'] == {'busy': 0, 'limits': {'texts': plugin.EMBED_TEXTS, 'chars': plugin.EMBED_CHARS}})
plugin._runs[(0, 'run-busy-a')] = {'done': False}; plugin._runs[(0, 'run-busy-b')] = {'done': True}; plugin._tool_calls['n'] += 1
ok('... busy: the chat and tool runs going now', c.post('/api/finder/vectors', json={'texts': []}).json()['got']['busy'] == 2 and c.post('/api/finder/vectors', json={'texts': ['b']}).json()['got']['busy'] == 2)
plugin._runs.pop((0, 'run-busy-a')); plugin._runs.pop((0, 'run-busy-b')); plugin._tool_calls['n'] -= 1
# (a chat waiting goes before the next batch: a turn held by somebody's answer, of the chat model's lane; the bus's batch waits, then goes)
import asyncio, threading as _th
held_, go_ = asyncio.Event(), _th.Event()
async def chat_turn():
    async with plugin.turns.turn('ollama/gemma4:e4b', 1, None, ''):
        go_.set(); await held_.wait()
loop_ = plugin._loop['main']; asyncio.run_coroutine_threadsafe(chat_turn(), loop_); go_.wait(5)
out_ = {}
th_ = _th.Thread(target=lambda: out_.update(c.post('/api/finder/vectors', json={'texts': ['while a chat']}).json())); n_ = len(SEEN['ollama']); th_.start(); th_.join(0.6)
ok("... not while somebody's answer goes on (another model's lane): it waits its turn", th_.is_alive() and len(SEEN['ollama']) == n_ and plugin.turns.lanes.get('ollama/bge-m3:latest') and plugin.turns.lanes['ollama/bge-m3:latest'].waiting)
loop_.call_soon_threadsafe(held_.set); th_.join(10)
ok('... then it goes', out_.get('got', {}).get('vectors') == [vec('while a chat', 4)] and len(SEEN['ollama']) == n_ + 1, out_)
got = c.post('/api/finder/vectors', json={'texts': ['x'], 'model': 'vllm/my-encoder'}).json()['got']
ok('... a model named', got['model'] == 'vllm/my-encoder' and got['dims'] == 3)
got = c.post('/api/finder/vectors-async', json={'texts': ['from the loop']}).json()
ok('... asked from an async handler too', got.get('got', {}).get('vectors') == [vec('from the loop', 4)], got)
err = c.post('/api/finder/vectors', json={'texts': ['x'] * (plugin.EMBED_TEXTS + 1)}).json()['error']
ok('... too many: an exception that says the limits', err.startswith('ValueError') and f'{plugin.EMBED_TEXTS} texts' in err and '1,000,000 characters' in err, err)
err = c.post('/api/finder/vectors', json={'texts': 'one'}).json()['error']
ok('... not a list: said, with the limits', 'texts: a list' in err, err)
err = c.post('/api/finder/vectors', json={'texts': ['x'], 'model': 'oa/text-embedding-3-small'}).json()['error']
ok("... an account's own provider: no key held by an app, said plainly", 'RuntimeError' in err and 'no key' in err, err)
said = log.getvalue()
ok('logged: the asking app, how many and how much, never the texts', 'embed for finder: 2 texts, 16 characters, ollama/bge-m3:latest' in said and 'page one' not in said and 'by an agent' not in said and 'cats nap' not in said, [l for l in said.splitlines() if 'embed' in l][:5])
ok('nothing pulled, ever', not SEEN['pull'])
ok('no key in the log', 'k-test' not in said)

_tee.close()
print(f'test_embed: {N[0]} checks passed')
c.__exit__(None, None, None)
OLL.shutdown(); VLLM.shutdown()
