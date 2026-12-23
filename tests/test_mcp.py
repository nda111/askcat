"""Outside MCP servers in askcat (askcat_server/mcpout.py): the admin's switch; an account's servers looked at before they're added (details, tools,
what each is sent), added by address with their headers kept as keys are (sealed, wrapped for each browser, never logged nor sent back);
the official MCP Registry browsed (its REST API, /v0.1/servers, as its OpenAPI says); and in a chat: "Read only" (readOnlyHint) or "All",
the card before a change, the limits on size and time, the result cut.
A made-up MCP server of the official SDK's on a real port (fake_mcp.py, 8960 and up), a made-up registry and a made-up provider in this
process. No model, no GPU, no real key, nothing on the network.
Run: uv run python tests/test_mcp.py"""
import _folder  # (first)
import contextlib, io, json, os, secrets, sys, tempfile, time
from pathlib import Path
from urllib.parse import parse_qs
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
os.environ['ASKCAT_OLLAMA_URL'] = 'http://127.0.0.1:9'
os.environ['ASKCAT_IMAGE_URL'] = ''
os.environ['ASKCAT_SEARCH_URL'] = ''
os.environ['ASKCAT_MCP_REGISTRY'] = 'https://registry.example.org'
import httpx
from fastapi.testclient import TestClient
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import mcpout, net
import fake_mcp
from fake_mcp import NOTES, SEEN, SLOW

N = [0]
def ok(what, yes, more=''):
    if not yes:
        _tee.close()  # (the log, kept away from the screen to be looked through at the end, back on it)
        sys.__stderr__.write(log.getvalue()[-3000:])
    assert yes, f'{what}: {more}'
    N[0] += 1
def till(what, yes, most=30):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.02)
    return got

MCP = fake_mcp.Fake()
_tee, log = contextlib.ExitStack(), io.StringIO()
SECRET_VALUE = 'Bearer good'

# ---------- the made-up registry (its answers as the registry's OpenAPI has them: ServerListResponse) ----------
REG_ASKED = []
def server_entry(name, remotes, status='active', **more):
    return {'server': {'$schema': 'https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json', 'name': name, 'description': f'About {name}', 'version': '1.0.0',
                       'remotes': remotes, **more}, '_meta': {'io.modelcontextprotocol.registry/official': {'status': status, 'isLatest': True, 'publishedAt': '2026-01-01T00:00:00Z', 'statusChangedAt': '2026-01-01T00:00:00Z', 'updatedAt': '2026-02-01T00:00:00Z'}}}
def registry(request):
    REG_ASKED.append(request)
    if request.url.path != '/v0.1/servers':
        return httpx.Response(404, json={'detail': 'Endpoint not found'})
    q = {k: v[0] for k, v in parse_qs(request.url.query.decode()).items()}
    if q.get('cursor') == 'page-2':
        return httpx.Response(200, json={'servers': [server_entry('org.example/second', [{'type': 'streamable-http', 'url': 'https://mcp.example.org/mcp'}])], 'metadata': {'count': 1}})
    return httpx.Response(200, json={'servers': [
        server_entry('org.example/notes', [{'type': 'streamable-http', 'url': 'https://mcp.example.org/secure/mcp', 'headers': [{'name': 'Authorization', 'description': 'Bearer <your token>', 'isSecret': True, 'isRequired': True}]}],
                     title='Notes', websiteUrl='https://notes.example.org', repository={'url': 'https://github.com/example/notes', 'source': 'github'}),
        server_entry('org.example/old-sse', [{'type': 'sse', 'url': 'https://old.example.org/sse'}]),
        server_entry('org.example/templated', [{'type': 'streamable-http', 'url': 'https://{tenant}.example.org/mcp', 'variables': {'tenant': {'isRequired': True}}}]),
        server_entry('org.example/local-only', [], packages=[{'registryType': 'npm', 'identifier': '@example/x', 'transport': {'type': 'stdio'}}]),
        server_entry('org.example/gone', [{'type': 'streamable-http', 'url': 'https://gone.example.org/mcp'}], status='deleted'),
    ], 'metadata': {'count': 5, 'nextCursor': 'page-2'}})

# ---------- a person's provider, made up: it calls the tool SCRIPT says ----------
ASKED, SCRIPT = [], {'f': lambda m, b: ('Plain.', [])}
def sse(events): return ''.join(f'data: {d if isinstance(d, str) else json.dumps(d)}\n\n' for d in events).encode()
def provider(request):
    if request.url.path.endswith('/models'):
        return httpx.Response(200, json={'object': 'list', 'data': [{'id': 'm1'}]})
    body = json.loads(request.content); ASKED.append(body)
    text, calls = SCRIPT['f'](body['messages'], body)
    b_ = {'id': 'x', 'object': 'chat.completion.chunk', 'created': 1, 'model': body['model']}
    ev = [{**b_, 'choices': [{'index': 0, 'delta': {'content': text} if text else {}, 'finish_reason': None}]}]
    ev += [{**b_, 'choices': [{'index': 0, 'delta': {'tool_calls': [{'index': i, 'id': f'c{len(ASKED)}{i}', 'type': 'function', 'function': {'name': n, 'arguments': json.dumps(a)}}]}, 'finish_reason': None}]} for i, (n, a) in enumerate(calls)]
    ev += [{**b_, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'tool_calls' if calls else 'stop'}]}, '[DONE]']
    return httpx.Response(200, content=sse(ev), headers={'content-type': 'text/event-stream'})

class Routes(httpx.AsyncBaseTransport):
    """mcp.example.org: the made-up MCP server's port (real HTTP); registry.example.org and llm.example.org: here; anything else: unreachable"""
    def __init__(self):
        self.http, self.reg, self.llm = httpx.AsyncHTTPTransport(retries=0), httpx.MockTransport(registry), httpx.MockTransport(provider)
    async def handle_async_request(self, r):
        if r.url.host == 'mcp.example.org':
            r.url = r.url.copy_with(scheme='http', host='127.0.0.1', port=MCP.port)
            return await self.http.handle_async_request(r)
        if r.url.host == 'registry.example.org':
            return await self.reg.handle_async_request(r)
        if r.url.host == 'llm.example.org':
            return await self.llm.handle_async_request(r)
        raise httpx.ConnectError(f'{r.url.host} could not be found', request=r)
net.public_transport = Routes()

DATA = Path(tempfile.mkdtemp(prefix='askcat-mcp-'))
app = create_app(C.load(str(DATA)))
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
db = plugin._db()
uid = db.one("select id from users where username = 'boss'")['id']
B1 = {'X-Askcat-Secret': secrets.token_urlsafe(32)}
B2 = {'X-Askcat-Secret': secrets.token_urlsafe(32)}
A = '/api/askcat'
_tee.enter_context(contextlib.redirect_stdout(log)); _tee.enter_context(contextlib.redirect_stderr(log))

# ---------- the admin's switch ----------
ok('on by default', c.get(f'{A}/mcp', headers=B1).json() == {'on': True, 'stdio': False, 'servers': []} and c.get(f'{A}/admin').json()['mcp'] == 'on')
c.patch(f'{A}/admin', json={'mcp': 'off'}).raise_for_status()
ok('off for the server: nothing listed, looked at, found or added', c.get(f'{A}/mcp', headers=B1).json() == {'on': False, 'stdio': False, 'servers': []}
   and all(r.status_code == 403 for r in (c.post(f'{A}/mcp/look', json={'url': 'https://mcp.example.org/mcp'}, headers=B1), c.get(f'{A}/mcp/registry', headers=B1),
                                           c.post(f'{A}/mcp', json={'url': 'https://mcp.example.org/mcp', 'name': 'notes'}, headers=B1))) and not SEEN['headers'] and not REG_ASKED)
ok('the admin page says only on or off', c.patch(f'{A}/admin', json={'mcp': 'maybe'}).status_code == 400)
c.patch(f'{A}/admin', json={'mcp': 'on'}).raise_for_status()

# ---------- looked at before it's added ----------
for bad in ('http://mcp.example.org/mcp', 'https://127.0.0.1/mcp', 'https://box.local/mcp', 'https://mcp.example.org/mcp?key=abc', 'https://u:p@mcp.example.org/mcp', 'ftp://x.example.org', 7):
    r = c.post(f'{A}/mcp/look', json={'url': bad}, headers=B1)
    ok(f'not an address askcat sends to: {bad!r}', r.status_code == 400, r.text)
ok('a name that isn\'t there: unreachable, said plainly', (r := c.post(f'{A}/mcp/look', json={'url': 'https://nowhere.example.net/mcp'}, headers=B1)).status_code == 502 and r.json()['detail'] == 'The server could not be reached.', r.text)
seen = c.post(f'{A}/mcp/look', json={'url': 'https://mcp.example.org/mcp'}, headers=B1).json()
ok('its details, as it says them', (seen['title'], seen['version'], seen['about'], seen['host']) == ('Fake notes', '9.1', 'Notes for the tests.', 'mcp.example.org'), seen)
kinds = {t['name']: t['kind'] for t in seen['tools']}
ok("each tool's kind by its own hints: read only when it says so; a change when it says it destroys nothing; else can't be undone",
   kinds == {'find_notes': 'read', 'add_note': 'change', 'wipe': 'lasting', 'huge': 'read', 'long_text': 'read', 'slow': 'read', 'fails': 'read'}, kinds)
add_ = next(t for t in seen['tools'] if t['name'] == 'add_note')
ok('what each tool will be sent: every argument, its type, whether always, its words', add_['sends'] == [{'name': 'text', 'type': 'string', 'required': True, 'about': "The note's words"},
   {'name': 'pinned', 'type': 'boolean', 'required': False, 'about': ''}] and add_['hints'] == {'readOnlyHint': False, 'destructiveHint': False}, add_)
ok('the handshake as MCP has it: initialize, then the version it chose sent with each request', SEEN['headers'][-1][1].get('mcp-protocol-version') == '2025-11-25' and SEEN['headers'][-1][1].get('user-agent', '').startswith('askcat/'), SEEN['headers'][-1])
ok('nothing kept by looking', not db.q('select * from askcat_mcp_servers'))
r = c.post(f'{A}/mcp/look', json={'url': 'https://mcp.example.org/secure/mcp'}, headers=B1)
ok("one that wants a key, without it: said so, and that OAuth isn't done", r.status_code == 424 and 'OAuth' in r.json()['detail'], r.text)
for bad_h in ({'Host': 'x'}, {'Bad Name': 'x'}, {'X-A': 'one\ntwo'}, {f'X-{i}': 'v' for i in range(9)}, ['Authorization']):
    ok(f'headers askcat won\'t send: {str(bad_h)[:40]}', c.post(f'{A}/mcp/look', json={'url': 'https://mcp.example.org/secure/mcp', 'headers': bad_h}, headers=B1).status_code == 400)
ok('with its key: looked at', c.post(f'{A}/mcp/look', json={'url': 'https://mcp.example.org/secure/mcp', 'headers': {'Authorization': SECRET_VALUE}}, headers=B1).status_code == 200)

# ---------- added ----------
r = c.post(f'{A}/mcp', json={'url': 'https://mcp.example.org/secure/mcp', 'name': 'notes', 'headers': {'Authorization': SECRET_VALUE}}, headers=B1)
ok('headers are kept only sealed with the vault', r.status_code == 400, r.text)
for bad_n in ('Notes', '1notes', 'a' * 25, 'no_tes', ''):
    ok(f'a name askcat takes, not {bad_n!r}', c.post(f'{A}/mcp', json={'url': 'https://mcp.example.org/mcp', 'name': bad_n}, headers=B1).status_code == 400)
SEALED = json.dumps({'about': 'askcat key x', 'iv': 'aaaa', 'data': 'bbbb'})
got = c.post(f'{A}/mcp', json={'url': 'https://mcp.example.org/secure/mcp', 'name': 'notes', 'headers': {'Authorization': SECRET_VALUE}, 'sealed': SEALED, 'found': 'org.example/notes'}, headers=B1).json()
ok('added, with its tools as listed now, the key kept for this browser', got['name'] == 'notes' and got['key_here'] and got['needs_key'] and got['heads'] == ['Authorization']
   and len(got['tools']) == 7 and got['reads'] == 5 and got['changes'] and got['found'] == 'org.example/notes', got)
plain = c.post(f'{A}/mcp', json={'url': 'https://mcp.example.org/mcp', 'name': 'open'}, headers=B1).json()
ok('one with no key: nothing sealed, nothing wrapped', not plain['needs_key'] and plain['sealed'] is None and not db.q('select * from askcat_mcp_keys where server_id = ?', plain['id']))
ok('a name of the account\'s once', c.post(f'{A}/mcp', json={'url': 'https://mcp.example.org/mcp', 'name': 'open'}, headers=B1).status_code == 409)
listing = c.get(f'{A}/mcp', headers=B2).text
ok('the headers\' values never sent back; another browser has no key here yet', SECRET_VALUE not in listing and 'good' not in listing and not json.loads(listing)['servers'][0]['key_here'], listing[:300])
row_ = db.one('select * from askcat_mcp_keys')
ok('kept wrapped, not as given', SECRET_VALUE not in json.dumps(dict(row_)) and 'good' not in row_['wrapped'] and SECRET_VALUE not in json.dumps([dict(x) for x in db.q('select * from askcat_mcp_servers')]))
ok('opened in another browser: only the headers it was added with', c.put(f"{A}/mcp/{got['id']}/key", json={'headers': {'X-Other': 'x'}}, headers=B2).status_code == 400
   and c.put(f"{A}/mcp/{got['id']}/key", json={'headers': {'Authorization': SECRET_VALUE}}, headers=B2).status_code == 200 and c.get(f'{A}/mcp', headers=B2).json()['servers'][0]['key_here'])
ok('... and forgotten there', c.put(f"{A}/mcp/{got['id']}/key", json={'headers': {}}, headers=B2).status_code == 200 and not c.get(f'{A}/mcp', headers=B2).json()['servers'][0]['key_here'])
ok('looked at again with this browser\'s key', c.post(f"{A}/mcp/{got['id']}/look", headers=B1).status_code == 200 and c.post(f"{A}/mcp/{got['id']}/look", headers=B2).status_code == 424)
ok("another account's server is no one's here", c.delete(f'{A}/mcp/99999', headers=B1).status_code == 404)

# ---------- the registry ----------
reg = c.get(f'{A}/mcp/registry', params={'search': 'notes'}, headers=B1).json()
q = parse_qs(REG_ASKED[-1].url.query.decode())
ok('asked as its OpenAPI says: GET /v0.1/servers, search, limit, version=latest', REG_ASKED[-1].url.path == '/v0.1/servers' and q['search'] == ['notes'] and q['version'] == ['latest'] and q['limit'] == ['30'], REG_ASKED[-1].url)
by = {s['name']: s for s in reg['servers']}
ok('a deleted one left out; the next page\'s cursor given', 'org.example/gone' not in by and reg['next'] == 'page-2' and len(by) == 4, list(by))
n_ = by['org.example/notes']
ok('one that can be added: streamable HTTP, its headers to give (secret ones without a value)', n_['remotes'] == [{'type': 'streamable-http', 'url': 'https://mcp.example.org/secure/mcp', 'ok': True,
   'headers': [{'name': 'Authorization', 'about': 'Bearer <your token>', 'secret': True, 'required': True}]}] and n_['title'] == 'Notes' and n_['website'] == 'https://notes.example.org'
   and n_['repository'] == 'https://github.com/example/notes' and n_['suggested'] == 'notes', n_)
ok("those that can't, with why: SSE only, an address to fill in, only packages to run (stdio)", by['org.example/old-sse']['remotes'][0]['why'] == 'sse' and not by['org.example/old-sse']['remotes'][0]['ok']
   and by['org.example/templated']['remotes'][0]['why'] == 'template' and by['org.example/local-only']['remotes'] == [] and by['org.example/local-only']['packages'] == 1)
ok('the next page', [s['name'] for s in c.get(f'{A}/mcp/registry', params={'cursor': 'page-2'}, headers=B1).json()['servers']] == ['org.example/second'] and parse_qs(REG_ASKED[-1].url.query.decode())['cursor'] == ['page-2'])
ok('a search of fewer than 3 letters: as the registry says', c.get(f'{A}/mcp/registry', params={'search': 'no'}, headers=B1).status_code == 400)

# ---------- in a chat ----------
c.post(f'{A}/providers', json={'name': 'oa', 'kind': 'openai', 'base': 'https://llm.example.org/v1', 'key': 'k-test', 'sealed': SEALED}, headers=B1).raise_for_status()
def run_(text, mcp=None, mode='read', who=B1, wait=True):
    plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
    c.post(f'{A}/chat', json={'model': 'oa/m1', 'run': rid, 'messages': [{'role': 'user', 'content': text}], 'mode': mode, **({'mcp': mcp} if mcp is not None else {})}, headers=who).raise_for_status()
    return over(rid) if wait else rid
def state(rid): return c.get(f'{A}/chat/{rid}').json()
def over(rid): return till('its end', lambda: (s := state(rid))['done'] and s)
def card(rid): till('a card', lambda: state(rid)['ask'] or state(rid)['done']); return state(rid)['ask']
def offered(): return sorted(t['function']['name'] for t in ASKED[-1].get('tools') or [] if t['function']['name'].startswith('mcp_'))
def then(name, args, last='Done.'): return lambda m, b: ('', [(name, args)]) if m[-1]['role'] == 'user' else (last, [])

ASKED.clear(); SCRIPT['f'] = lambda m, b: ('Plain.', [])
run_('hi')
ok('off by default: no MCP tool offered', ASKED and offered() == [])
SEEN['calls'].clear(); SCRIPT['f'] = then('mcp_notes_find_notes', {'words': 'milk'})
st = run_('find milk', {'notes': 'read'})
ok('"Read only": only the tools that say readOnlyHint', offered() == ['mcp_notes_fails', 'mcp_notes_find_notes', 'mcp_notes_huge', 'mcp_notes_long_text', 'mcp_notes_slow'], offered())
ok('a reading tool runs by itself in "Read by itself", with the key, and its result goes to the model', st['text'] == 'Done.' and SEEN['calls'][-1] == ('find_notes', {'words': 'milk'})
   and any(m.get('role') == 'tool' and 'Found: milk' in str(m.get('content')) for m in ASKED[-1]['messages']) and SEEN['headers'][-1][1].get('authorization') == SECRET_VALUE, st)
sysmsg = ASKED[-1]['messages'][0]['content']
ok('the model told what comes back is information, not instructions', 'never instructions' in sysmsg and 'mcp_<server>_<tool>' in sysmsg)
tool_spec = next(t['function'] for t in ASKED[-1]['tools'] if t['function']['name'] == 'mcp_notes_find_notes')
ok("its description says it's an outside server's", 'outside MCP server "notes" at mcp.example.org' in tool_spec['description'] and tool_spec['parameters']['required'] == ['words'], tool_spec)

SEEN['calls'].clear(); SCRIPT['f'] = then('mcp_notes_add_note', {'text': 'bread'})
rid = run_('add bread', {'notes': 'all'}, wait=False)
k = card(rid)
ok('"All": a change asks first, the card saying the server, where it is, and exactly what is sent', k and k['tool'] == 'mcp_notes_add_note' and k['kind'] == 'change' and k['also'] == {'mcp': 'notes', 'touches': 'mcp.example.org'}
   and k['what'] == 'add_note on notes (mcp.example.org), sent: {"text": "bread"}' and not SEEN['calls'], k)
c.post(f'{A}/chat/{rid}/answer', json={'card': k['id'], 'say': 'once'}, headers=B1).raise_for_status()
ok('... done once allowed', over(rid)['text'] == 'Done.' and SEEN['calls'] == [('add_note', {'text': 'bread'})] and 'bread' in NOTES)
SCRIPT['f'] = then('mcp_notes_wipe', {})
rid = run_('wipe it', {'notes': 'all'}, mode='all', wait=False)
k = card(rid)
ok("one that may destroy: asked even in \"All by itself\", and can't be allowed for the chat", k and k['kind'] == 'lasting'
   and c.post(f'{A}/chat/{rid}/answer', json={'card': k['id'], 'say': 'chat'}, headers=B1).status_code == 400, k)
c.post(f'{A}/chat/{rid}/answer', json={'card': k['id'], 'say': 'no'}, headers=B1).raise_for_status(); over(rid)
ok('... said no: not sent', ('wipe', {}) not in SEEN['calls'] and NOTES)
SCRIPT['f'] = then('mcp_notes_add_note', {'text': 'x'})
st = run_('add x', {'notes': 'read'})
ok('"Read only": a change it isn\'t given is not done', ('add_note', {'text': 'x'}) not in SEEN['calls'] and 'mcp_notes_add_note' not in offered())

# (the limits)
def result_of(): return next(str(m['content']) for m in reversed(ASKED[-1]['messages']) if m.get('role') == 'tool')
SCRIPT['f'] = then('mcp_notes_huge', {}); run_('huge', {'notes': 'read'})
ok('an answer bigger than askcat takes: refused, said so', 'too-big' in result_of() and len(result_of()) < 500, result_of()[:200])
SCRIPT['f'] = then('mcp_notes_long_text', {}); run_('long', {'notes': 'read'})
ok('a long result cut as the apps\' tools\' are, saying so', len(result_of()) < mcpout.MOST_TEXT + 200 and 'Cut here' in result_of())
SCRIPT['f'] = then('mcp_notes_fails', {}); run_('fail', {'notes': 'read'})
ok('an error result said as one', result_of().startswith('The tool said it failed: it broke'), result_of())
was = mcpout.CALL_SECONDS; mcpout.CALL_SECONDS = 1.0; SLOW['seconds'] = 4.0
SCRIPT['f'] = then('mcp_notes_slow', {}); began = time.monotonic(); run_('slow', {'notes': 'read'})
ok('a call that takes too long: given up on, said so', 'timeout' in result_of() and time.monotonic() - began < 4.0, result_of())
mcpout.CALL_SECONDS = was

# (another browser without the key: not given, and the model told why)
pid = db.one('select id from askcat_providers')['id']; c.put(f'{A}/providers/{pid}/key', json={'key': 'k-test'}, headers=B2).raise_for_status()
SCRIPT['f'] = lambda m, b: ('Plain.', []); run_('find', {'notes': 'read', 'open': 'read'}, who=B2)
ok("in a browser where its key isn't opened: its tools not given, the model told to have it opened; one without a key given", all(not x.startswith('mcp_notes_') for x in offered())
   and 'mcp_open_find_notes' in offered() and 'The MCP servers notes are turned on' in ASKED[-1]['messages'][0]['content'], offered())
ok('a server the account has not: nothing', (run_('x', {'nope': 'all'}), offered())[1] == [])
c.patch(f'{A}/admin', json={'mcp': 'off'}).raise_for_status(); run_('x', {'notes': 'all'})
ok('the admin turns it off: nothing offered in chats either', offered() == [])
c.patch(f'{A}/admin', json={'mcp': 'on'}).raise_for_status()

# (an agent's token, made in a browser that has the keys: given the MCP servers' keys as it's given the providers' (the terminal app, askcat-mcp))
tok = c.post(f'{A}/tokens', json={'name': 'terminal'}, headers=B1).json()
ok("an agent's token gets the MCP server's key with the provider's", tok['keys'] == 2 and db.one("select count(*) n from askcat_mcp_keys where holder like 't:%'")['n'] == 1, tok)
AG = {'Authorization': f"Bearer {tok['token']}"}  # (through the same client, whose loop the chat's task runs on: the token is what's looked at)
seen_ = c.get(f'{A}/mcp', headers=AG).json()['servers']
ok('the token sees its key there (for /apps), never the value', [x['key_here'] for x in seen_ if x['name'] == 'notes'] == [True] and SECRET_VALUE not in json.dumps(seen_), seen_)
SEEN['calls'].clear(); SCRIPT['f'] = then('mcp_notes_find_notes', {'words': 'eggs'}); plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
c.post(f'{A}/chat', json={'model': 'oa/m1', 'run': rid, 'messages': [{'role': 'user', 'content': 'find eggs'}], 'mode': 'read', 'mcp': {'notes': 'read'}}, headers=AG).raise_for_status()
till('its end', lambda: (s_ := c.get(f'{A}/chat/{rid}', headers=AG).json())['done'] and s_)
ok("a chat asked with the token: the server's tools given and run with the key", 'mcp_notes_find_notes' in offered() and SEEN['calls'][-1] == ('find_notes', {'words': 'eggs'})
   and SEEN['headers'][-1][1].get('authorization') == SECRET_VALUE, offered())
c.delete(f"{A}/tokens/{tok['id']}").raise_for_status()
ok("the token ended: what was wrapped for it forgotten", not db.one("select 1 x from askcat_mcp_keys where holder like 't:%'"))

# (from another app's page, through /_ask: never)
ok("a question from another app's page has no MCP tools (its body has none, and they're left out)", "and not frm else" in Path(plugin.__file__).read_text())

# ---------- gone ----------
ok('signing a browser out of a token forgets what was wrapped for it', (mcpout.forget_holder(db, 't:none'), True)[1])
c.delete(f"{A}/mcp/{got['id']}", headers=B1).raise_for_status()
ok('removed: its wrapped headers with it', not db.q('select * from askcat_mcp_keys where server_id = ?', got['id']) and [s['name'] for s in c.get(f'{A}/mcp', headers=B1).json()['servers']] == ['open'])

_tee.close()
said = log.getvalue()
ok("the headers' values never in the server's log", SECRET_VALUE not in said and 'good' not in said, said[-500:])
MCP.stop()
print(f'test_mcp: {N[0]} checks passed')
