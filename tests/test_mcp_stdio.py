"""Outside MCP servers that are programs (stdio), run in askcat's sandbox (askcat_server/mcpbox.py, mcpout.py): off until the admin turns
them on; only a package with a pinned version; the package, version and command shown before adding; installed in an environment of its
own; one process an answer, ended with it; none of the server's files; no network unless the admin lets that package have it; its key an
environment variable kept as a header is, never logged.
The program is a made-up one (fake_stdio_mcp.py), installed from a local wheel (ASKCAT_PACKAGE_LINKS): nothing on the network. Needs the
sandbox (bubblewrap): said so and skipped where there's none.
Run: uv run python tests/test_mcp_stdio.py"""
import _folder  # (first)
import contextlib, io, json, os, secrets, socket, sys, tempfile, threading, time
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
os.environ['ASKCAT_OLLAMA_URL'] = 'http://127.0.0.1:9'
os.environ['ASKCAT_IMAGE_URL'] = ''
os.environ['ASKCAT_SEARCH_URL'] = ''
os.environ['ASKCAT_MCP_REGISTRY'] = 'https://registry.example.org'
LINKS = Path(tempfile.mkdtemp(prefix='askcat-links-'))
os.environ['ASKCAT_PACKAGE_LINKS'] = str(LINKS)
import httpx
from fastapi.testclient import TestClient
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import mcpbox, net, sandbox
import fake_stdio_mcp

N = [0]
def ok(what, yes, more=''):
    if not yes:
        _tee.close()
        sys.__stderr__.write(log.getvalue()[-3000:])
    assert yes, f'{what}: {more}'
    N[0] += 1
def till(what, yes, most=60):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.05)
    return got

if not sandbox.Box(Path(tempfile.mkdtemp())).look().get('ok'):
    print('test_mcp_stdio: no sandbox on this computer: skipped')
    sys.exit(0)
fake_stdio_mcp.wheel(LINKS)
_tee, log = contextlib.ExitStack(), io.StringIO()
KEY = 'fake-key-' + secrets.token_hex(8)
SPEC = {'type': 'pypi', 'package': 'askcat-fake-stdio', 'version': '0.1.0'}

# ---------- the registry, and a provider, made up ----------
def registry(request):
    return httpx.Response(200, json={'servers': [{'server': {'name': 'org.example/fake', 'description': 'A program', 'version': '0.1.0', 'remotes': [], 'packages': [
        {'registryType': 'pypi', 'identifier': 'askcat-fake-stdio', 'version': '0.1.0', 'transport': {'type': 'stdio'}, 'environmentVariables': [{'name': 'FAKE_KEY', 'isSecret': True, 'isRequired': True, 'description': 'its key'}]},
        {'registryType': 'npm', 'identifier': '@example/loose', 'version': '^1.0.0', 'transport': {'type': 'stdio'}},
        {'registryType': 'oci', 'identifier': 'docker.io/example/x', 'version': '1.0.0', 'transport': {'type': 'stdio'}}]},
        '_meta': {'io.modelcontextprotocol.registry/official': {'status': 'active'}}}], 'metadata': {'count': 1}})
ASKED, SCRIPT = [], {'calls': []}
def sse(events): return ''.join(f'data: {d if isinstance(d, str) else json.dumps(d)}\n\n' for d in events).encode()
def provider(request):
    if request.url.path.endswith('/models'):
        return httpx.Response(200, json={'object': 'list', 'data': [{'id': 'm1'}]})
    body = json.loads(request.content); ASKED.append(body)
    done = sum(m['role'] == 'tool' for m in body['messages'])
    calls = SCRIPT['calls'][done:done + 1]
    b_ = {'id': 'x', 'object': 'chat.completion.chunk', 'created': 1, 'model': body['model']}
    ev = [{**b_, 'choices': [{'index': 0, 'delta': {} if calls else {'content': 'Done.'}, 'finish_reason': None}]}]
    ev += [{**b_, 'choices': [{'index': 0, 'delta': {'tool_calls': [{'index': 0, 'id': f'c{len(ASKED)}', 'type': 'function', 'function': {'name': n, 'arguments': json.dumps(a)}}]}, 'finish_reason': None}]} for n, a in calls]
    ev += [{**b_, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'tool_calls' if calls else 'stop'}]}, '[DONE]']
    return httpx.Response(200, content=sse(ev), headers={'content-type': 'text/event-stream'})
class Routes(httpx.AsyncBaseTransport):
    def __init__(self): self.reg, self.llm = httpx.MockTransport(registry), httpx.MockTransport(provider)
    async def handle_async_request(self, r):
        if r.url.host == 'registry.example.org': return await self.reg.handle_async_request(r)
        if r.url.host == 'llm.example.org': return await self.llm.handle_async_request(r)
        raise httpx.ConnectError(f'{r.url.host} could not be found', request=r)
net.public_transport = Routes()

DATA = Path(tempfile.mkdtemp(prefix='askcat-stdio-'))
app = create_app(C.load(str(DATA)))
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
db = plugin._db()
B1 = {'X-Askcat-Secret': secrets.token_urlsafe(32)}
A = '/api/askcat'
SEALED = json.dumps({'about': 'askcat key x', 'iv': 'aaaa', 'data': 'bbbb'})
_tee.enter_context(contextlib.redirect_stdout(log)); _tee.enter_context(contextlib.redirect_stderr(log))
till('the sandbox looked at', lambda: plugin.workspace.box(plugin.app.core).state.get('ok'))

# ---------- the admin's ----------
v = c.get(f'{A}/admin').json()
ok('programs are off by default, with no package let on the network', v['mcp_stdio'] == 'off' and v['mcp_stdio_net'] == [] and c.get(f'{A}/mcp', headers=B1).json()['stdio'] is False, v)
r = c.post(f'{A}/mcp/look', json={'stdio': SPEC}, headers=B1)
ok('off: not looked at (nothing installed)', r.status_code == 403 and not (plugin.workspace.box(plugin.app.core).folder / 'mcp').exists(), r.text)
ok("the admin's switch takes only on or off; the list only packages", c.patch(f'{A}/admin', json={'mcp_stdio': 'yes'}).status_code == 400
   and c.patch(f'{A}/admin', json={'mcp_stdio_net': ['cargo:x']}).status_code == 400 and c.patch(f'{A}/admin', json={'mcp_stdio_net': 'pypi:x'}).status_code == 400)
c.patch(f'{A}/admin', json={'mcp_stdio': 'on'}).raise_for_status()
for bad in ({**SPEC, 'version': 'latest'}, {**SPEC, 'version': '>=0.1'}, {**SPEC, 'version': ''}, {**SPEC, 'type': 'cargo'}, {**SPEC, 'package': '../x'}, {'type': 'npm', 'package': 'x', 'version': '^1.0.0'}):
    ok(f'only a package with its version pinned: not {bad}', c.post(f'{A}/mcp/look', json={'stdio': bad}, headers=B1).status_code == 400)
if not mcpbox.node():
    r = c.post(f'{A}/mcp/look', json={'stdio': {'type': 'npm', 'package': '@example/x', 'version': '1.0.0'}}, headers=B1)
    ok('npm without Node.js on the server: said so', r.status_code == 400 and 'Node.js' in r.text, r.text)

# ---------- shown before it's added ----------
seen = c.post(f'{A}/mcp/look', json={'stdio': SPEC, 'headers': {'FAKE_KEY': KEY}}, headers=B1).json()
ok('looked at: the package, its version and the command it runs, and its tools', seen.get('stdio') == {**SPEC, 'command': 'askcat-fake-stdio'} and seen['url'] == 'pypi:askcat-fake-stdio@0.1.0'
   and seen['host'] == 'sandbox' and seen['net'] is False and seen['title'] == 'Fake stdio' and sorted(t['name'] for t in seen['tools']) == ['count', 'env', 'files', 'note', 'reach']
   and {t['name']: t['kind'] for t in seen['tools']}['note'] == 'change', seen)
ok('a variable askcat never gives a program', c.post(f'{A}/mcp/look', json={'stdio': SPEC, 'headers': {'PATH': '/x'}}, headers=B1).status_code == 400
   and c.post(f'{A}/mcp/look', json={'stdio': SPEC, 'headers': {'LD_PRELOAD': '/x'}}, headers=B1).status_code == 400)
reg = c.get(f'{A}/mcp/registry', headers=B1).json()['servers'][0]
ok("the registry's packages askcat can run: pinned PyPI or npm, with the variables they want", reg['programs'] == [{**SPEC, 'env': [{'name': 'FAKE_KEY', 'about': 'its key', 'secret': True, 'required': True}], 'args': False}], reg)

# ---------- added ----------
got = c.post(f'{A}/mcp', json={'stdio': SPEC, 'name': 'fake', 'headers': {'FAKE_KEY': KEY}, 'sealed': SEALED}, headers=B1).json()
ok('added: the program kept, its key as a header is', got.get('stdio') == {**SPEC, 'command': 'askcat-fake-stdio'} and got['key_here'] and got['heads'] == ['FAKE_KEY'] and len(got['tools']) == 5, got)
ok('its key kept wrapped, never as given', KEY not in json.dumps([dict(x) for x in db.q('select * from askcat_mcp_servers')] + [dict(x) for x in db.q('select * from askcat_mcp_keys')]))

# ---------- in a chat ----------
c.post(f'{A}/providers', json={'name': 'oa', 'kind': 'openai', 'base': 'https://llm.example.org/v1', 'key': 'k-test', 'sealed': SEALED}, headers=B1).raise_for_status()
def run_(calls, mcp, mode='read'):
    SCRIPT['calls'] = calls; plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
    c.post(f'{A}/chat', json={'model': 'oa/m1', 'run': rid, 'messages': [{'role': 'user', 'content': 'go'}], 'mode': mode, 'mcp': mcp}, headers=B1).raise_for_status()
    return till('its end', lambda: (s := c.get(f'{A}/chat/{rid}').json())['done'] and s)
def results(): return [str(m['content']) for m in ASKED[-1]['messages'] if m.get('role') == 'tool']
def offered(): return sorted(t['function']['name'] for t in ASKED[-1].get('tools') or [] if t['function']['name'].startswith('mcp_'))
def running(): return [p for p in os.listdir('/proc') if p.isdigit() and b'askcat-fake-stdio' in (lambda f: (f.read() if f else b''))(_open(p))]
def _open(p):
    try: return open(f'/proc/{p}/cmdline', 'rb')
    except OSError: return None

there = socket.socket(); there.bind(('127.0.0.1', 0)); there.listen(5); PORT = there.getsockname()[1]
threading.Thread(target=lambda: [there.accept()[0].close() for _ in range(10)], daemon=True).start()
st = run_([('mcp_fake_count', {}), ('mcp_fake_count', {}), ('mcp_fake_env', {}), ('mcp_fake_files', {'paths': [str(Path.home()), str(DATA), '/etc/passwd', '/tmp']}), ('mcp_fake_reach', {'port': PORT})], {'fake': 'read'})
res = results()
ok('"Read only": its reading tools only', offered() == ['mcp_fake_count', 'mcp_fake_env', 'mcp_fake_files', 'mcp_fake_reach'], offered())
ok('one process for the answer: its calls counted on', st['text'] == 'Done.' and res[0].startswith('call 1') and res[1].startswith('call 2'), res)
ok('its key given as an environment variable', res[2] == f'key set, {len(KEY)} characters', res)
files = json.loads(res[3])
ok("none of the server's files: not its home, not its data", files[str(Path.home())] is False and files[str(DATA)] is False and files['/tmp'] is True, files)
ok('no network: not even the server\'s own 127.0.0.1', res[4].startswith('not reached'), res)
ok('ended with the answer', till('its process gone', lambda: not running(), 10) is True)
run_([('mcp_fake_count', {})], {'fake': 'read'})
ok('the next answer: a process of its own', results()[0].startswith('call 1'), results())

c.patch(f'{A}/admin', json={'mcp_stdio_net': ['pypi:askcat-fake-stdio']}).raise_for_status()
ok('the admin lets the package have the network: said where it is listed', c.get(f'{A}/mcp', headers=B1).json()['servers'][0]['net'] is True)
run_([('mcp_fake_reach', {'port': PORT})], {'fake': 'read'})
ok('... and then it reaches it', results() == ['reached'], results())
c.patch(f'{A}/admin', json={'mcp_stdio_net': []}).raise_for_status()

SCRIPT['calls'] = [('mcp_fake_note', {'text': 'milk'})]; plugin._recent.clear(); rid_ = 'run-' + secrets.token_hex(6)
c.post(f'{A}/chat', json={'model': 'oa/m1', 'run': rid_, 'messages': [{'role': 'user', 'content': 'note milk'}], 'mode': 'read', 'mcp': {'fake': 'all'}}, headers=B1).raise_for_status()
k = till('a card', lambda: c.get(f'{A}/chat/{rid_}').json()['ask'])
ok('"All": a change asked first, saying it runs in the sandbox and what is sent', k['tool'] == 'mcp_fake_note' and k['also'] == {'mcp': 'fake', 'touches': "askcat's sandbox"} and '"text": "milk"' in k['what'], k)
c.post(f'{A}/chat/{rid_}/answer', json={'card': k['id'], 'say': 'once'}, headers=B1).raise_for_status()
till('its end', lambda: c.get(f'{A}/chat/{rid_}').json()['done'])
ok('... done once allowed', results() == ['noted: milk'], results())

c.patch(f'{A}/admin', json={'mcp_stdio': 'off'}).raise_for_status()
run_([], {'fake': 'read'})
ok('the admin turns programs off: their tools not given, the model told why', offered() == [] and 'are programs, and the admin has not turned those on' in ASKED[-1]['messages'][0]['content'])
ok('nothing left running', not running())

_tee.close()
said = log.getvalue()
ok("its key never in the server's log", KEY not in said, said[-500:])
there.close()
print(f'test_mcp_stdio: {N[0]} checks passed')
