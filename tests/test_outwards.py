"""askcat outwards: what programs outside the browser read with an agent's token (askcat_server/outside.py), askcat-mcp (apps/mcp) over stdio
and streamable HTTP, and the terminal launcher `askcat` (apps/cli, Rust): signing in with a token, the models, chats searched and read (made as askcat-web makes
them), `askcat code`'s setup and its launch, plain `askcat` (OpenCode, `-c`, `-r` as OpenCode's own; a stand-in `opencode`), signing out.
A real server (corecat-server with askcat's plugin) on 127.0.0.1:8900, a made-up Ollama on 8901, a made-up SearXNG on 8902, askcat-mcp's
HTTP on 8903: no model, no GPU, no real key, nothing on the network. The CLI is built first (cargo; skipped, and said, if there's no cargo).
ASKCAT_TEST_OPENCODE=<an opencode executable> also checks a real OpenCode reads the setup (its models, askcat-mcp connected).
Run: uv run python tests/test_outwards.py"""
import _folder  # (first)
import asyncio, re, json, os, shutil, stat, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
from fake_ollama import Fake
PORT, OLLAMA_PORT, SEARCH_PORT, MCP_PORT = 8900, 8901, 8902, 8903
OLL = Fake('alpha', port=OLLAMA_PORT)
os.environ['ASKCAT_OLLAMA_URL'] = OLL.url
os.environ['ASKCAT_IMAGE_URL'] = ''
os.environ['ASKCAT_SEARCH_URL'] = f'http://127.0.0.1:{SEARCH_PORT}'
import httpx, uvicorn
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin

ROOT = Path(__file__).resolve().parents[1]
N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1
def till(what, yes, most=30):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.05)
    return got

# ---------- a made-up SearXNG ----------
class Search(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        q = parse_qs(urlsplit(self.path).query).get('q', [''])[0]
        data = json.dumps({'results': [{'title': f'Found: {q}', 'url': 'https://found.example/cats', 'content': 'cats sleep a lot', 'engines': ['a', 'b']}], 'unresponsive_engines': [], 'infoboxes': []}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
search = ThreadingHTTPServer(('127.0.0.1', SEARCH_PORT), Search); search.daemon_threads = True
threading.Thread(target=search.serve_forever, daemon=True).start()

# ---------- the server, on a real port ----------
DATA = Path(tempfile.mkdtemp(prefix='askcat-outwards-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 8192\n')
# (with two made-up apps with tools, declared as their plugins do: corecat 1.10's own registry; turned off by the admin when not looked at)
from corecat.plugin import App as _App
TABCAT, DBCAT = _App('tabcat', '1.0.0'), _App('db-cat', '1.0.0'); CALLS = []
def _logged(fn): return lambda call: (CALLS.append((call.app, call.args, call.by, call.lang)), fn(call))[1]
TABCAT.tool('list', 'List the open tabs.', kind='read')(_logged(lambda call: [{'title': 'Cats', 'url': 'https://cats.example/'}]))
DBCAT.tool('move', 'Move a file.', {'to': {'type': 'string'}}, kind='change', touches={'en': 'your files'})(_logged(lambda call: f"moved to {call.args['to']}"))
DBCAT.tool('delete', 'Delete a file for good.', kind='lasting')(_logged(lambda call: 'gone'))
app = create_app(C.load(str(DATA)), apps=[plugin.app, TABCAT, DBCAT])
def apps_on(on): [app.state.plugins.turn(n, on) for n in ('tabcat', 'db-cat')]
apps_on(False)
srv = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=PORT, log_level='warning', lifespan='on'))
threading.Thread(target=srv.run, daemon=True).start()
till('the server', lambda: srv.started)
BASE = f'http://127.0.0.1:{PORT}'
web = httpx.Client(base_url=BASE, timeout=30)
web.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
SECRET = {'X-Askcat-Secret': 'S' * 43}
web.patch('/api/askcat/admin', json={'rpm': 0}).raise_for_status()
tok = web.post('/api/askcat/tokens', json={'name': 'terminal'}, headers=SECRET).json()['token']
db = plugin._db()
uid = db.one("select id from users where username = 'boss'")['id']
agent = httpx.Client(base_url=BASE, timeout=30, headers={'Authorization': f'Bearer {tok}'})

# ---------- the token: askcat's reading, not the browser's own ----------
ok('the token is the account', agent.get('/api/core/me').json()['username'] == 'boss')
ok("memory's page: the browser's only", agent.get('/api/askcat/memory').status_code == 403)
ok('tokens: the browser\'s only', agent.get('/api/askcat/tokens').status_code == 403)
ok('no token: nothing', httpx.get(f'{BASE}/api/askcat/chats').status_code == 401)
got = agent.get('/api/askcat/chats').json()
ok('no chats yet; a new one goes at the top', got['chats'] == [] and got['top'] == -1, got)
ok('the tools for outside clients: none without the apps\' (corecat 1.9: no registry)', agent.get('/api/askcat/tools').json() == {'tools': []})
db.run('insert into askcat_memories (id, user_id, text, own, made, changed) values (?, ?, ?, 1, ?, ?)', 'm1', uid, 'Likes cats', time.time(), time.time())
mem = agent.get('/api/askcat/memories').json()
ok('memories, read with the token', [m['text'] for m in mem['items']] == ['Likes cats'] and mem['use'] is True, mem)
s = agent.get('/api/askcat/web/search', params={'q': 'sleepy cats'}).json()
ok('the web searched through the server', s['results'][0]['title'] == 'Found: sleepy cats' and s['results'][0]['url'] == 'https://found.example/cats', s)
ok('searching nothing: refused', agent.get('/api/askcat/web/search').status_code == 400)
ok("a page at the server's own network: refused", agent.get('/api/askcat/web/page', params={'url': 'http://127.0.0.1:8080/'}).status_code == 400)

# ---------- scopes, chosen as a token is made ----------
from askcat_server import agents, perm
from types import SimpleNamespace as NS
listed = {x['name']: x for x in web.get('/api/askcat/tokens', headers=SECRET).json()['tokens']}
ok('a token made with no scopes: read only', listed['terminal']['scopes'] == ['read'], listed)
made = web.post('/api/askcat/tokens', json={'name': 'Claude Code', 'scopes': ['lasting', 'nonsense']}, headers=SECRET).json()
ok("'cannot be undone' without 'change': not given", made['scopes'] == ['read'], made)
made = web.post('/api/askcat/tokens', json={'name': 'Codex', 'scopes': ['change', 'lasting']}, headers=SECRET).json()
listed = {x['name']: x for x in web.get('/api/askcat/tokens', headers=SECRET).json()['tokens']}
ok('the list: each token with its scopes, name, last use', listed['Codex']['scopes'] == ['read', 'change', 'lasting'] and listed['Codex']['id'] == made['id']
   and {'last_seen', 'created_at', 'expires_at'} <= set(listed['Codex']), listed)
codex = httpx.Client(base_url=BASE, timeout=30, headers={'Authorization': f"Bearer {made['token']}"})
ok('a token knows its own scopes', codex.get('/api/askcat/tokens/this').json() == {'name': 'Codex', 'scopes': ['read', 'change', 'lasting'], 'user': 'boss'})
ok("a browser's own session isn't an agent's token", web.get('/api/askcat/tokens/this').status_code == 400)
ok('only read and change: the scopes a tool needs', [agents.blocks(['read'], k) for k in ('read', 'change', 'lasting', 'odd')] == [False, True, True, True]
   and [agents.blocks(['read', 'change'], k) for k in ('change', 'lasting')] == [False, True] and agents.blocks(None, 'lasting') is False)
ok('a tool the server has no record of: 404',
   agent.post('/api/askcat/tools/call', json={'name': 'nope', 'arguments': {}}).status_code == 404)
# (the apps' tools: the two made-up apps, turned on)
from askcat_server import apptools
apps_on(True)
lst = {t['name']: t for t in agent.get('/api/askcat/tools').json()['tools']}
lst2 = {t['name']: t for t in codex.get('/api/askcat/tools').json()['tools']}
ok("tools listed to a token: all the account may use, those beyond its scopes marked, how to get them said first; the registry's MCP hints as they are",
   set(lst) == set(lst2) == {'tabcat_list', 'db-cat_move', 'db-cat_delete'} and 'allowed' not in lst['tabcat_list'] and lst['db-cat_move']['allowed'] is False and lst['db-cat_move']['needs'] == 'change'
   and lst['db-cat_delete']['needs'] == 'lasting' and lst['db-cat_move']['description'].startswith('Not allowed with this token: needs the change scope') and lst['db-cat_move']['description'].endswith('Move a file.')
   and not any('allowed' in t for t in lst2.values()) and lst['tabcat_list']['annotations'] == {'readOnlyHint': True, 'destructiveHint': False, 'openWorldHint': False}
   and lst2['db-cat_move']['annotations']['destructiveHint'] is True and lst2['db-cat_move']['app'] == 'db-cat' and lst2['db-cat_move']['inputSchema']['properties'] == {'to': {'type': 'string'}}, (lst, lst2))
r = agent.post('/api/askcat/tools/call', json={'name': 'db-cat_move', 'arguments': {'to': 'x'}})
ok("one beyond the token's scopes: refused, never run, saying what it needs and how to get it", r.status_code == 403 and 'scope' in r.json()['detail'] and 'Tokens for agents' in r.json()['detail']
   and 'askcat login --token' in r.json()['detail'] and 'askcat login` again' in r.json()['detail'] and not CALLS, r.text)
r = codex.post('/api/askcat/tools/call', json={'name': 'db-cat_move', 'arguments': {'to': 'there'}}).json()
ok('within its scopes: run, as the account, by askcat', r == {'content': 'moved to there'} and CALLS[-1][:3] == ('db-cat', {'to': 'there'}, 'askcat'), (r, CALLS))
ok('its JSON as JSON; wrong arguments: said, not run', agent.post('/api/askcat/tools/call', json={'name': 'tabcat_list', 'arguments': {}}).json() == {'content': [{'title': 'Cats', 'url': 'https://cats.example/'}]}
   and codex.post('/api/askcat/tools/call', json={'name': 'db-cat_move', 'arguments': {'from': 'x'}}).json()['error']['code'] == 'bad-args' and len(CALLS) == 2)
web.put(f'/api/askcat/admin/accounts/{uid}/apps', json={'apps': ['tabcat']}).raise_for_status()
r = codex.post('/api/askcat/tools/call', json={'name': 'db-cat_move', 'arguments': {'to': 'x'}})
ok("the admin keeps the account from an app's tools: not listed, and a call says so, apart (a token can't change it)", set(t['name'] for t in codex.get('/api/askcat/tools').json()['tools']) == {'tabcat_list'}
   and r.status_code == 403 and "admin has turned off the tools of db-cat for this account" in r.json()['detail'] and 'ask the admin' in r.json()['detail'] and len(CALLS) == 2, r.text)
web.put(f'/api/askcat/admin/accounts/{uid}/apps', json={'apps': None}).raise_for_status()
ok('... and back', len(codex.get('/api/askcat/tools').json()['tools']) == 3 and web.put(f'/api/askcat/admin/accounts/{uid}/apps', json={'apps': ['Bad Name']}).status_code == 400)
apps_on(False)  # (till askcat-mcp's own, below)
async def tool_may(scopes, kind):
    p = perm.Permits(plugin.app.core, uid, 'all'); p.scopes = scopes; out = await p.may(NS(name='x_tool', kind=kind), 'x'); SAID[:] = p.said
    return out
SAID = []
said = asyncio.run(tool_may(['read'], 'change'))
ok('... kept with the answer, for the page to show where to get it', SAID == [{'tool': 'x_tool', 'what': 'x', 'said': 'scope', 'needs': 'change'}], SAID)
ok("a chat asked with a read token: a tool that changes something isn't run, and the model's told why and how to get it (the same words as /tools/call's)", said[0] == 'no' and 'doesn\'t have the "change" scope' in said[1]
   and 'Tokens for agents' in said[1] and said[1].startswith(apptools.refused_scope('change', 'x_tool')), said)
said = asyncio.run(tool_may(['read', 'change'], 'lasting'))
ok("... nor one that can't be undone without that scope", said[0] == 'no' and 'cannot be undone' in said[1] and '"lasting" scope' in said[1], said)
ok('... a tool that only reads, or one within the scopes: as the mode says', asyncio.run(tool_may(['read'], 'read'))[0] == 'go' and asyncio.run(tool_may(['read', 'change'], 'change'))[0] == 'go')
r = codex.delete(f"/api/askcat/tokens/{made['id']}")
ok("tokens are ended in the browser only", r.status_code == 403)
r = web.delete(f"/api/askcat/tokens/{made['id']}", headers=SECRET)
ok('a token ended: gone, its scopes too', r.status_code == 200 and codex.get('/api/core/me').status_code == 401 and agents.of(db, made['id']) == ['read']
   and not db.one('select 1 x from askcat_token_scopes where tid = ?', made['id']))

# ---------- device login ----------
ROBOT = httpx.Client(base_url=BASE, timeout=30)
d = ROBOT.post('/api/askcat/device', json={'name': '  my   laptop '}).json()
ok('a device code and a code to type', set(d) == {'device_code', 'user_code', 'expires_in', 'interval', 'verification_uri', 'verification_uri_complete'} and len(d['user_code']) == 9 and d['user_code'][4] == '-'
   and set(d['user_code'].replace('-', '')) <= set(agents.LETTERS), d)
ok('where to type it: askcat.ghyeok.com, as this server has no own site', d['verification_uri'] == 'https://askcat.ghyeok.com/#device'
   and d['verification_uri_complete'] == 'https://askcat.ghyeok.com/#device/' + d['user_code'].replace('-', ''), d)
from types import SimpleNamespace as _NS
ok("... the server's own site's askcat where it has one (its origin, as corecat checks it), else askcat.ghyeok.com",
   agents.web_of(_NS(site_apps=('tabcat=https://tabcat.example.org', 'askcat=https://AskCat.example.org:443/'))) == 'https://askcat.example.org'
   and agents.web_of(_NS(site_apps=('tabcat=https://tabcat.example.org',))) == agents.WEB and agents.web_of(_NS(site_apps=())) == agents.WEB
   and agents.web_of(_NS(site_apps=('askcat=not an address',))) == agents.WEB and agents.web_of(_NS(site_apps=('askcat=http://gh-desk:10010',))) == 'http://gh-desk:10010')
ok('the device code is kept only as its hash', d['device_code'] not in json.dumps(list(agents.devices.by_hash)) and agents._hash(d['device_code']) in agents.devices.by_hash
   and all(d['device_code'] not in json.dumps(r, default=str) for r in agents.devices.by_hash.values()))
ok('pending, then slow down if asked too often', [ROBOT.post('/api/askcat/device/token', json={'device_code': d['device_code']}).json()['detail'] for _ in range(2)] == ['authorization_pending', 'slow_down'])
ok('a made-up device code: expired', ROBOT.post('/api/askcat/device/token', json={'device_code': 'x'}).json()['detail'] == 'expired_token')
ok('looking needs a sign-in', ROBOT.post('/api/askcat/device/look', json={'code': d['user_code']}).status_code == 401)
ok("... and not an agent's token", agent.post('/api/askcat/device/look', json={'code': d['user_code']}).status_code == 403)
seen = web.post('/api/askcat/device/look', json={'code': d['user_code'].lower().replace('-', ' ')}, headers=SECRET).json()
ok('the page sees the name and the address that asked', seen['name'] == 'my laptop' and seen['ip'] == '127.0.0.1' and seen['at'] > 0, seen)
r = web.post('/api/askcat/device/approve', json={'code': d['user_code'], 'scopes': ['change']}, headers=SECRET).json()
ok('allowed, with the scopes chosen', r == {'name': 'my laptop', 'scopes': ['read', 'change']}, r)
got = ROBOT.post('/api/askcat/device/token', json={'device_code': d['device_code']})
dev_tok = got.json().get('token', '')
ok('the program takes its token', got.status_code == 200 and httpx.get(f'{BASE}/api/askcat/tokens/this', headers={'Authorization': f'Bearer {dev_tok}'}).json()['scopes'] == ['read', 'change'], got.text)
ok('... once', ROBOT.post('/api/askcat/device/token', json={'device_code': d['device_code']}).json()['detail'] == 'expired_token')
ok('a code used: not again', web.post('/api/askcat/device/approve', json={'code': d['user_code']}, headers=SECRET).status_code == 404)
d2 = ROBOT.post('/api/askcat/device', json={'name': 'x'}).json()
web.post('/api/askcat/device/deny', json={'code': d2['user_code']}, headers=SECRET).raise_for_status()
ok('not allowed: the program hears so', ROBOT.post('/api/askcat/device/token', json={'device_code': d2['device_code']}).json()['detail'] == 'access_denied')
d3 = ROBOT.post('/api/askcat/device', json={'name': 'late'}).json()
agents.devices.by_hash[agents._hash(d3['device_code'])]['until'] = time.time() - 1
ok('a code past its ten minutes: expired, on both sides', ROBOT.post('/api/askcat/device/token', json={'device_code': d3['device_code']}).json()['detail'] == 'expired_token'
   and web.post('/api/askcat/device/look', json={'code': d3['user_code']}, headers=SECRET).status_code == 404)
statuses = [ROBOT.post('/api/askcat/device', json={'name': f'n{i}'}).status_code for i in range(6)]
ok('so many open at once from one address, then refused', statuses[:5].count(200) >= 4 and statuses[-1] == 429, statuses)
ok('each wrong code counted: the used one and the expired one', len(agents.devices.wrong[uid]) == 2, agents.devices.wrong[uid])
agents.devices.wrong.clear()
wrong = [web.post('/api/askcat/device/look', json={'code': 'BBBB-BBBB'}, headers=SECRET).status_code for _ in range(5)]
ok('wrong codes: a few, then none for a while', wrong[:4] == [404] * 4 and web.post('/api/askcat/device/look', json={'code': 'BBBB-BBBB'}, headers=SECRET).status_code == 429, wrong)
agents.devices.__init__()  # (for the terminal app's own, below)

# ---------- the terminal app ----------
CARGO = shutil.which('cargo') or str(Path.home() / '.cargo/bin/cargo')
CLI = None
if Path(CARGO).exists():
    subprocess.run([CARGO, 'build', '--quiet'], cwd=ROOT / 'apps/cli', check=True, env={**os.environ, 'PATH': f"{Path(CARGO).parent}:{os.environ['PATH']}"})
    CLI = ROOT / 'apps/cli/target/debug/askcat'
else:
    print('(no cargo: the terminal app is not tried)')
HOME = Path(tempfile.mkdtemp(prefix='askcat-cli-'))
CONF = HOME / 'config.json'
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith('ASKCAT_')}, 'ASKCAT_CONFIG': str(CONF), 'NO_COLOR': '1'}


def cli(*args, stdin='', env=None, code=0):
    r = subprocess.run([str(CLI), *args], input=stdin, capture_output=True, text=True, env={**ENV, **(env or {})}, timeout=120)
    assert r.returncode == code, f'askcat {" ".join(args)}: {r.returncode}\n{r.stdout}\n{r.stderr}'
    return r


def chat_of(cid):
    return agent.get(f'/api/askcat/chats/{cid}').json()


if CLI:
    ok('not signed in: said', 'askcat login' in cli('whoami', code=1).stderr)
    ok('a wrong token: refused, nothing kept', 'token' in cli('login', '--server', BASE, '--token', 'nope', code=1).stderr and not CONF.exists())
    out = cli('login', '--server', BASE + '/', '--token', tok).stdout
    ok('signed in', 'Signed in as boss' in out, out)
    ok('the sign-in kept for the owner only', stat.S_IMODE(CONF.stat().st_mode) == 0o600 and json.loads(CONF.read_text())['server'] == BASE)
    ok('whoami', cli('whoami').stdout.strip() == f'boss on {BASE}')
    ok('the models', '* ollama/gemma4:e4b' in cli('models').stdout)
    ok('a model not there: refused', cli('model', 'nope/x', code=1).returncode == 1)
    cli('model', 'ollama/gemma4:e4b')
    ok('the default model kept', json.loads(CONF.read_text())['model'] == 'ollama/gemma4:e4b')

    # (chats made as askcat-web makes them (its changes, by the token): askcat's own terminal chat went in task 51)
    def made(cid, title, turns, at):
        ops = [{'id': f'chat-{cid}', 'body': {'k': 'chat', 'id': cid, 'title': title, 'model': 'ollama/gemma4:e4b', 'at': at}},
               {'id': f'place-{cid}', 'body': {'k': 'place', 'id': cid, 'parent': None, 'rank': -1}}]
        ops += [{'id': f'turn-{cid}-{i}', 'body': {'k': 'turn', 'chat': cid, 'turn': {'id': f'{cid}-t{i}', 'role': role, 'content': text, 'at': at + i}}} for i, (role, text) in enumerate(turns)]
        agent.post('/api/askcat/sync/ops', json={'device': 'test', 'ops': ops}).raise_for_status()
    now_ms = time.time() * 1000
    cid = '0b8f6f2e-1111-4a6e-9c1e-000000000001'
    made(cid, 'hello there', [('user', 'hello there'), ('assistant', 'I am alpha.'), ('user', 'and one more thing'), ('assistant', 'I am alpha.')], now_ms)
    made('0b8f6f2e-1111-4a6e-9c1e-000000000002', 'first line', [('user', 'first line \nsecond line'), ('assistant', 'I am alpha.')], now_ms + 100)
    ok('four turns', len(till('the chat', lambda: (x := chat_of(cid)) and len(x['turns']) == 4 and x)['turns']) == 4)
    multi = agent.get('/api/askcat/chats', params={'q': 'second line'}).json()['chats']
    ok('kept as one question of two lines', multi and chat_of(multi[0]['id'])['turns'][0]['content'] == 'first line \nsecond line', multi)
    second = multi[0]

    # (searching)
    ok('chats searched by their words', [x['id'] for x in agent.get('/api/askcat/chats', params={'q': 'MORE thing'}).json()['chats']] == [cid])
    ok('the words found are shown', 'one more thing' in agent.get('/api/askcat/chats', params={'q': 'more thing'}).json()['chats'][0].get('snippet', ''))
    ok('newest first', agent.get('/api/askcat/chats').json()['chats'][0]['id'] == multi[0]['id'])
    ok('nothing with other words', agent.get('/api/askcat/chats', params={'q': 'zebra'}).json()['chats'] == [])
    ok('the CLI\'s own chat is gone, said plainly', all('askcat web' in cli(x, code=1).stderr for x in ('chats', 'open', 'chat')))

    # (a chat's menus, as the web set them, read with it)
    ok('the list says each chat\'s first line', next(x for x in agent.get('/api/askcat/chats').json()['chats'] if x['id'] == cid).get('first') == 'hello there')
    web.post('/api/askcat/sync/ops', json={'device': 'web', 'ops': [{'id': 'menus-1', 'body': {'k': 'chat', 'id': cid, 'title': 'hello there', 'model': 'ollama/gemma4:e4b', 'at': time.time() * 1000, 'mode': 'plan', 'reads': ['tabcat'], 'levels': {'tabcat': 'all', 'Bad Name': 'all'}, 'mcp': {'notes': 'read'}, 'skills': ['*']}}]}).raise_for_status()
    ok("a chat's menus read with it; the old Apps switch's (reads, levels) left out (task 47)", (lambda c: c['mode'] == 'plan' and c['skills'] == ['*'] and not {'apps', 'reads', 'levels'} & set(c) and c['mcp'] == {'notes': 'read'})(chat_of(cid)), chat_of(cid))
    ok("the skills' names for the terminal app's /skills (an agent's token)", agent.get('/api/askcat/skills/names').json() == {'skills': [], 'new_chats': 'all'})
    ok('a chat not there', agent.get('/api/askcat/chats/nope').status_code == 404)
    # (a chat in the trash isn't listed, nor opened)
    web.post('/api/askcat/sync/ops', json={'device': 'web', 'ops': [{'id': 'trash-1', 'body': {'k': 'trash', 'id': second['id'], 'at': time.time() * 1000}}]}).raise_for_status()
    ok('the trash not listed', second['id'] not in [x['id'] for x in agent.get('/api/askcat/chats').json()['chats']] and agent.get(f"/api/askcat/chats/{second['id']}").status_code == 404)

# ---------- askcat-mcp ----------
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters
MCP = ROOT / '.venv/bin/askcat-mcp'


async def mcp_session(server):
    async with Client(server) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        out = {'tools': tools}
        for name, args in (('search_chats', {'query': 'more thing'}), ('read_chat', {'chat_id': cid}), ('list_memories', {}), ('web_search', {'query': 'cats'}),
                           ('list_models', {}), ('ask', {'prompt': 'who are you?'}), ('read_chat', {'chat_id': 'nope'}), ('no_such', {})):
            r = await c.call_tool(name, args)
            out[name if name not in out else name + '!'] = (r.is_error, '\n'.join(x.text for x in r.content if x.type == 'text'))
        return out

from askcat_mcp.server import chat_text
said_ = chat_text({'id': 'c', 'title': 't', 'model': 'm', 'apps': ['dbcat', 'tabcat'], 'levels': {'dbcat': 'read'}, 'reads': ['bibcat'], 'mcp': {'notes': 'all'}, 'turns': []})
ok("mcp: a chat read says its MCP servers on; nothing of the old Apps switch (task 47)", "MCP servers on: notes (all)" in said_ and 'dbcat' not in said_ and 'bibcat' not in said_, said_)
env = {**ENV, 'ASKCAT_SERVER': BASE, 'ASKCAT_TOKEN': tok}
if not CLI:
    cid = 'none'
got = asyncio.run(mcp_session(StdioServerParameters(command=str(MCP), args=[], env=env)))
ok('the tools, read only', set(got['tools']) == {'ask', 'list_models', 'search_chats', 'read_chat', 'list_memories', 'web_search', 'read_web_page'}
   and all(t.annotations.read_only_hint and t.annotations.destructive_hint is False for t in got['tools'].values()), got['tools'])
if CLI:
    ok('mcp: chats searched', not got['search_chats'][0] and cid in got['search_chats'][1], got['search_chats'])
    ok('mcp: a chat read', 'hello there' in got['read_chat'][1] and 'I am alpha.' in got['read_chat'][1], got['read_chat'])
ok('mcp: memories', got['list_memories'] == (False, '- Likes cats'), got['list_memories'])
ok('mcp: the web', 'Found: cats' in got['web_search'][1] and 'https://found.example/cats' in got['web_search'][1], got['web_search'])
ok('mcp: models', got['list_models'] == (False, 'ollama/gemma4:e4b'), got['list_models'])
ok("mcp: a model asked, through the server's endpoint", got['ask'] == (False, 'I am alpha.\n\n[ollama/gemma4:e4b]'), got['ask'])
ok('mcp: a chat not there, an error said', got['read_chat!'][0] and 'no such chat' in got['read_chat!'][1], got['read_chat!'])
ok('mcp: a tool not there', got['no_such'][0] and 'no such tool' in got['no_such'][1], got['no_such'])
if CLI:  # (and the sign-in the CLI keeps, with no environment of its own)
    got2 = asyncio.run(mcp_session(StdioServerParameters(command=str(MCP), args=[], env=ENV)))
    ok("mcp: the CLI's sign-in used", got2['list_models'] == (False, 'ollama/gemma4:e4b'), got2['list_models'])
bare = asyncio.run(mcp_session(StdioServerParameters(command=str(MCP), args=[], env={**ENV, 'ASKCAT_CONFIG': str(HOME / 'none.json')})))
ok('mcp: not signed in, said by each tool', bare['list_models'][0] and 'askcat login' in bare['list_models'][1] and len(bare['tools']) == 7)

# (a tool the server lists: loaded with it, called at the server)
import askcat_mcp.server as M
class Listed(M.Askcat):
    async def get(self, path, **params):
        return {'tools': [{'name': 'bibcat_find', 'description': 'Find a reference', 'inputSchema': {'type': 'object', 'properties': {'q': {'type': 'string'}}}, 'annotations': {'readOnlyHint': True}}]} if path == '/tools' else await super().get(path, **params)
    async def post(self, path, body):
        if path == '/tools/call' and body['name'] == 'pdfcat_page':  # (askcat's shape, with a result's picture: task 43)
            return {'content': 'One page.', 'pictures': [{'type': 'image/png', 'label': 'Page 3', 'size': 4, 'data': 'iVBORw=='}, {'type': 'image/gif', 'label': 'x', 'data': 'R0lG'}]}
        return {'content': [{'type': 'text', 'text': f"found {body['arguments']['q']}"}]} if path == '/tools/call' and body['name'] == 'bibcat_find' else await super().post(path, body)
async def listed():
    async with Client(M.make(Listed(BASE, tok))) as c:
        names = [t.name for t in (await c.list_tools()).tools]
        r = await c.call_tool('bibcat_find', {'q': 'cats'})
        return names, r, await c.call_tool('pdfcat_page', {'n': 3})
names, r, rp = asyncio.run(listed())
ok("a server's tool loaded and called", 'bibcat_find' in names and r.content[0].text == 'found cats' and not r.is_error, (names, r))
pics_ = [x.model_dump(by_alias=True, exclude_none=True) for x in rp.content]
ok("mcp: a result's picture as MCP image content, its label beside it (only the types a picture may be)", pics_ == [{'type': 'text', 'text': 'One page.'}, {'type': 'text', 'text': 'Picture: Page 3'},
   {'type': 'image', 'data': 'iVBORw==', 'mimeType': 'image/png'}] and not rp.is_error, pics_)
async def beyond():
    async with Client(M.make(M.Askcat(BASE, tok))) as c:
        tools_ = {t.name: t for t in (await c.list_tools()).tools}
        return tools_, await c.call_tool('db-cat_move', {'to': 'x'}), await c.call_tool('tabcat_list', {})
apps_on(True); web.put(f'/api/askcat/admin/accounts/{uid}/apps', json={'apps': ['db-cat']}).raise_for_status()
tools_, r, r2 = asyncio.run(beyond())
web.put(f'/api/askcat/admin/accounts/{uid}/apps', json={'apps': None}).raise_for_status()
ok("mcp: a tool beyond the token's scopes listed, marked, its hints kept; called, the server's own words (what it needs, how to get it)", 'db-cat_move' in tools_ and tools_['db-cat_move'].description.startswith('Not allowed with this token')
   and tools_['db-cat_move'].annotations.destructive_hint is True and r.is_error and r.content[0].text == apptools.refused_scope('change', 'db-cat_move') and len(CALLS) == 2, (tools_.keys(), r))
ok("mcp: one the admin keeps from the account: not listed, and called by name the server says why", 'tabcat_list' not in tools_ and r2.is_error and "admin has turned off the tools of tabcat" in r2.content[0].text, r2)
apps_on(False)
hinted = {t.name: t.annotations for t in [M._listed(x) for x in (
    {'name': 'a', 'inputSchema': {'type': 'object'}, 'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': True}},
    {'name': 'b', 'parameters': {'type': 'object'}, 'kind': 'read'}, {'name': 'c', 'inputSchema': {'type': 'object'}, 'kind': 'lasting'}, {'name': 'd', 'inputSchema': {'type': 'object'}})]}
ok("a tool's own hints passed on unchanged; else from its kind (none: as a change)", hinted['a'].read_only_hint is False and hinted['a'].idempotent_hint is True and hinted['a'].destructive_hint is False
   and (hinted['b'].read_only_hint, hinted['b'].destructive_hint) == (True, False) and (hinted['c'].read_only_hint, hinted['c'].destructive_hint) == (False, True)
   and (hinted['d'].read_only_hint, hinted['d'].destructive_hint) == (False, True), hinted)

# (task 51: a change whose card has a view, from a program that can't draw it: its plan in plain words first, nothing done; the person's
# typed reply read back (corecat's parse_text) against the view made again from the same arguments; ask_person never given to a token's chat)
from corecat import views as V
SORTED = []
def _sort_card(u, a, lang):
    return V.Card(text=f"Sort 3 files into {a['into']}:", view=V.view(V.checks('files', [('f1', 'a.pdf'), ('f2', 'b.pdf'), ('f3', 'c.pdf')], label='Files')))
DBCAT.tool('sort', 'Sort files into a folder.', {'into': {'type': 'string'}}, kind='change', card=_sort_card)(lambda call: (SORTED.append(sorted(call.answer.ticked('files')) if call.answer else None), 'sorted')[1])
async def plain():
    async with Client(M.make(M.Askcat(BASE, codex_token))) as c:
        tools_ = {t.name: t for t in (await c.list_tools()).tools}
        return tools_, [await c.call_tool('db-cat_sort', a) for a in ({'into': 'Papers'}, {'into': 'Papers', 'askcat_answer': 'seven'}, {'into': 'Papers', 'askcat_answer': '1,3'})]
codex_token = web.post('/api/askcat/tokens', json={'name': 'Plain', 'scopes': ['change']}, headers=SECRET).json()['token']
apps_on(True); tools_, (first_, bad_, done_) = asyncio.run(plain()); apps_on(False)
ok('mcp: a carded change lists askcat_answer beside its own arguments; one with no card as it was', 'askcat_answer' in tools_['db-cat_sort'].input_schema['properties']
   and set(tools_['db-cat_move'].input_schema['properties']) == {'to'}, tools_['db-cat_sort'].input_schema)
ok('mcp: first its plan in words, numbered, nothing done; a reply that can\'t be read: said what to type, nothing done', not first_.is_error and first_.content[0].text.startswith('Not done yet')
   and '[x] 1. a.pdf' in first_.content[0].text and first_.content[0].text.count('Answer with the numbers') == 1 and bad_.is_error and 'numbers' in bad_.content[0].text and len(SORTED) == 1, (first_, bad_))
ok('mcp: the reply read back: only what was kept is done', not done_.is_error and done_.content[0].text == 'sorted' and SORTED == [['f1', 'f3']], (done_, SORTED))

async def _fits_all(user, words, session): return True
fits_was, plugin._question_fits = plugin._question_fits, _fits_all
def offered_in(client, **head):
    rid = 'run-' + os.urandom(6).hex(); n_ = len(OLL.bodies)
    client.post('/api/askcat/chat', json={'run': rid, 'model': 'ollama/gemma4:e4b', 'messages': [{'role': 'user', 'content': 'plan a trip'}]}, headers=head).raise_for_status()
    till('its end', lambda: client.get(f'/api/askcat/chat/{rid}').json()['done'])
    return {t['function']['name'] for b in OLL.bodies[n_:] for t in b.get('tools') or []}
ok("ask_person: in a browser's chat (it draws the form), never in a chat asked with an agent's token (its program can't)", 'ask_person' in offered_in(web, **SECRET) and 'ask_person' not in offered_in(agent))
plugin._question_fits = fits_was

# (streamable HTTP, on this computer)
p = subprocess.Popen([str(MCP), '--http', '--port', str(MCP_PORT)], env=env, stderr=subprocess.PIPE, text=True)
try:
    def up():
        assert p.poll() is None, p.stderr.read()
        try:
            return httpx.get(f'http://127.0.0.1:{MCP_PORT}/mcp', timeout=1).status_code > 0
        except httpx.HTTPError:
            return False
    till('askcat-mcp over HTTP', up)
    async def over_http():
        async with Client(f'http://127.0.0.1:{MCP_PORT}/mcp') as c:
            return [t.name for t in (await c.list_tools()).tools], await c.call_tool('list_memories', {})
    names, r = asyncio.run(over_http())
    ok('mcp over HTTP', 'search_chats' in names and r.content[0].text == '- Likes cats', (names, r))
    ok('mcp over HTTP: another site refused (its Host)', httpx.post(f'http://127.0.0.1:{MCP_PORT}/mcp', headers={'Host': 'evil.example', 'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}, json={}).status_code in (400, 403, 421))
finally:
    p.terminate(); p.wait(10)

# ---------- askcat code ----------
if CLI:
    printed = json.loads(cli('code', '--print-setup', env={'PATH': '/usr/bin:/bin', 'ASKCAT_MCP': f'{MCP}'}).stdout)
    ok('code: OpenCode to begin with', printed['with'] == 'opencode', printed)
    setup = printed['setup']
    ok('code: the provider, its models, the model', setup['providers']['askcat']['settings']['baseURL'] == f'{BASE}/api/askcat/v1' and 'ollama/gemma4:e4b' in setup['providers']['askcat']['models']
       and setup['model'] == 'askcat/ollama/gemma4:e4b', setup)
    ok('code: askcat-mcp in it, the token not', setup['mcp']['servers']['askcat']['command'] == [str(MCP)] and tok not in json.dumps(setup), setup)
    r = cli('code', env={'PATH': '/usr/bin:/bin'}, code=127)
    ok('code: no OpenCode, how to get it said', 'https://opencode.ai' in r.stderr and 'npm install -g @opencode/cli' in r.stderr, r.stderr)
    bin_ = HOME / 'bin'; bin_.mkdir()
    seen = HOME / 'seen.json'
    # ((after a run askcat asks it for its sessions, to send them: the stand-in has none, and keeps what the run itself was given))
    (bin_ / 'opencode').write_text(f'#!/bin/sh\n[ "$1 $2" = "--standalone session" ] && echo [] && exit 0\n{sys.executable} -c "import json, os, sys; json.dump({{\'args\': sys.argv[1:], \'conf\': os.environ.get(\'OPENCODE_CONFIG_CONTENT\'), \'tok\': os.environ.get(\'ASKCAT_TOKEN\')}}, open(\'{seen}\', \'w\'))" "$@"\nexit 3\n')
    (bin_ / 'opencode').chmod(0o755)
    (bin_ / 'askcat-mcp').symlink_to(MCP)
    r = cli('code', 'some/project', env={'PATH': f'{bin_}:/usr/bin:/bin'}, code=3)
    s = json.loads(seen.read_text())
    ok("code: OpenCode started with its own server, the setup, the token in its environment; its exit code passed on",
       s['args'] == ['--standalone', 'some/project'] and json.loads(s['conf'])['mcp']['servers']['askcat']['command'] == [str(bin_ / 'askcat-mcp')] and s['tok'] == tok, s)
    cli(env={'PATH': f'{bin_}:/usr/bin:/bin'}, code=3)
    ok('plain askcat: OpenCode, as askcat code --with opencode', json.loads(seen.read_text())['args'] == ['--standalone'])
    cli('-c', env={'PATH': f'{bin_}:/usr/bin:/bin'}, code=3)
    ok("-c: OpenCode's own --continue", json.loads(seen.read_text())['args'] == ['--standalone', '-c'])
    cli('-r', 'ses_1', 'run', 'hi', env={'PATH': f'{bin_}:/usr/bin:/bin'}, code=3)
    ok("-r SESSION: OpenCode's --session", json.loads(seen.read_text())['args'] == ['--standalone', '--session', 'ses_1', 'run', 'hi'])
    r = cli('-r', env={'PATH': f'{bin_}:/usr/bin:/bin'}, code=2)
    ok('-r without a session: OpenCode has no picker flag, said plainly', 'askcat session list' in r.stderr, r.stderr)
    oc = os.environ.get('ASKCAT_TEST_OPENCODE')
    if oc:  # (a real OpenCode, in a folder of its own: its models from the setup, askcat-mcp connected)
        och = HOME / 'oc'; och.mkdir()
        ocenv = {'ASKCAT_OPENCODE': oc, 'HOME': str(och), 'XDG_CONFIG_HOME': str(och / '.config'), 'XDG_DATA_HOME': str(och / '.local/share'), 'XDG_CACHE_HOME': str(och / '.cache'),
                 'XDG_STATE_HOME': str(och / '.local/state'), 'OPENCODE_DISABLE_AUTOUPDATE': '1', 'OPENCODE_DISABLE_MODELS_FETCH': '1', 'ASKCAT_MCP': str(MCP)}
        r = cli('code', 'models', env=ocenv)
        ok('a real OpenCode: the models', 'askcat/ollama/gemma4:e4b' in r.stdout, r)
        started = HOME / 'mcp-started'
        wrap = HOME / 'mcp-wrap'
        wrap.write_text(f'#!/bin/sh\ntouch {started}\nexec {MCP} "$@"\n'); wrap.chmod(0o755)
        r = cli('code', 'run', 'Say who you are.', env={**ocenv, 'ASKCAT_MCP': str(wrap)})
        ok("a real OpenCode: answered by the askcat server's model", 'I am alpha.' in r.stdout, r)
        ok('a real OpenCode: askcat-mcp started', started.exists(), r)
    else:
        print('(ASKCAT_TEST_OPENCODE not set: a real OpenCode is not tried)')

    # (signing in with the password, as the server's own page does: a token made, the sign-in itself not kept)
    cookies = lambda: db.one("select count(*) n from sessions where user_id = ? and kind = 'cookie'", uid)['n']
    had = cookies()
    r = cli('login', '--server', BASE, '--user', 'boss', '--password-stdin', stdin='wrong\n', code=1)
    ok('a wrong password: said', 'wrong username or password' in r.stderr, r)
    r = cli('login', '--server', BASE, '--user', 'boss', '--password-stdin', stdin='correct horse\n')
    new_tok = json.loads(CONF.read_text())['token']
    row = db.one('select client, apps from sessions where token = ?', __import__('corecat.auth', fromlist=['x']).token_hash(new_tok))
    ok('signed in with the password: a token for askcat only', 'Signed in as boss' in r.stdout and row['client'].startswith('askcat-cli: askcat-cli') and json.loads(row['apps']) == ['askcat'], (r, dict(row)))
    ok("the password's own sign-in not kept", cookies() == had, (had, cookies()))
    ok('the new token works', cli('whoami').stdout.strip() == f'boss on {BASE}')
    from corecat import totp
    db.run('update users set totp_secret = ? where id = ?', (sec := totp.new_secret()), uid)
    code_now = totp._code(sec, int(time.time() // 30))
    r = cli('login', '--server', BASE, '--user', 'boss', '--password-stdin', stdin=f'correct horse\n{code_now}\n')
    ok('two-step sign-in: the code asked for', 'Signed in as boss' in r.stdout, r)
    db.run('update users set totp_secret = null where id = ?', uid)

    # (device login, the default: a code shown, typed and allowed in the browser, the token taken)
    def device_login(say_yes, scopes=('change',)):
        pr = subprocess.Popen([str(CLI), 'login', '--server', BASE], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                              env={**ENV, 'ASKCAT_WEB': 'https://askcat.example', 'HOSTNAME': 'testbox'})
        lines = []
        while not any(re.fullmatch(r'\s+[A-Z]{4}-[A-Z]{4}', x.rstrip('\n')) for x in lines):
            line = pr.stdout.readline()
            assert line, (lines, pr.stderr.read())
            lines.append(line)
        code = next(x.strip() for x in lines if re.fullmatch(r'\s+[A-Z]{4}-[A-Z]{4}', x.rstrip('\n')))
        seen = web.post('/api/askcat/device/look', json={'code': code}, headers=SECRET).json()
        web.post(f"/api/askcat/device/{'approve' if say_yes else 'deny'}", json={'code': code, 'scopes': list(scopes)}, headers=SECRET).raise_for_status()
        out, err = pr.stdout.read(), pr.stderr.read(); pr.wait(60)  # (not communicate(): what readline() had taken in would be lost)
        return pr.returncode, ''.join(lines) + out, err, seen, code
    rc, out, err, seen, code = device_login(True)
    ok('device login: the code and where to type it shown, the name the program gave seen in the browser',
       'Connect a device' in out and f"https://askcat.example/#device/{code.replace('-', '')}" in out and seen['name'] == 'askcat-cli on testbox', (out, seen))
    ok('device login: signed in, with the scopes chosen there said', rc == 0 and 'Signed in as boss' in out and 'allowed to: read, change' in out, (rc, out, err))
    ok('device login: the token works', '* ollama/gemma4:e4b' in cli('models').stdout)
    rc, out, err, seen, code = device_login(False)
    ok('device login: not allowed, said; the sign-in before kept', rc == 1 and 'not allowed' in err and cli('whoami').returncode == 0, (rc, err))

    # (askcat code with Claude Code or Codex: askcat-mcp given for this run only, their own sign-in left alone)
    for name in ('claude', 'codex'):
        seen_h = HOME / f'seen-{name}.json'
        (bin_ / name).write_text(f'#!/bin/sh\n{sys.executable} -c "import json, os, sys; json.dump({{\'args\': sys.argv[1:], \'tok\': os.environ.get(\'ASKCAT_TOKEN\'), \'oc\': os.environ.get(\'OPENCODE_CONFIG_CONTENT\')}}, open(\'{seen_h}\', \'w\'))" "$@"\nexit 4\n')
        (bin_ / name).chmod(0o755)
    tok_now = json.loads(CONF.read_text())['token']
    cli('code', '--with', 'claude', '-p', 'hello', env={'PATH': f'{bin_}:/usr/bin:/bin'}, code=4)
    s = json.loads((HOME / 'seen-claude.json').read_text())
    conf = json.loads(s['args'][0].removeprefix('--mcp-config='))
    ok('code --with claude: askcat-mcp by --mcp-config (one argument), the token only in the environment, their arguments after',
       s['args'][0].startswith('--mcp-config={') and s['args'][1:] == ['-p', 'hello'] and conf['mcpServers']['askcat']['command'] == str(bin_ / 'askcat-mcp')
       and conf['mcpServers']['askcat']['env'] == {'ASKCAT_SERVER': BASE, 'ASKCAT_TOKEN': '${ASKCAT_TOKEN}'} and s['tok'] == tok_now and tok_now not in json.dumps(s['args']) and s['oc'] is None, s)
    cli('code', '--with', 'codex', 'exec', 'hi', env={'PATH': f'{bin_}:/usr/bin:/bin'}, code=4)
    s = json.loads((HOME / 'seen-codex.json').read_text())
    ok('code --with codex: askcat-mcp by -c, the token passed through by name only',
       s['args'][-2:] == ['exec', 'hi'] and f'mcp_servers.askcat.command="{bin_ / "askcat-mcp"}"' in s['args'] and 'mcp_servers.askcat.env_vars=["ASKCAT_TOKEN"]' in s['args']
       and s['tok'] == tok_now and tok_now not in json.dumps(s['args']), s)
    r = cli('code', '--default', 'codex')
    ok('a remembered default', 'Codex' in r.stdout and json.loads(CONF.read_text())['harness'] == 'codex' and json.loads(CONF.read_text())['token'] == tok_now)
    cli('code', 'resume', env={'PATH': f'{bin_}:/usr/bin:/bin'}, code=4)
    ok('... used when --with is not given', json.loads((HOME / 'seen-codex.json').read_text())['args'][-1] == 'resume')
    for name, line in (('claude', 'https://claude.ai/install.sh'), ('codex', 'npm install -g @openai/codex')):
        r = cli('code', '--with', name, env={'PATH': '/usr/bin:/bin'}, code=127)
        ok(f'code --with {name}: not installed, its own install line said', line in r.stderr, r.stderr)
    ok('code: a harness not known', 'opencode, claude or codex' in cli('code', '--with', 'vim', code=2).stderr)
    cli('code', '--default', 'opencode')
    real = {'claude': os.environ.get('ASKCAT_TEST_CLAUDE'), 'codex': os.environ.get('ASKCAT_TEST_CODEX')}
    for name, exe in real.items():  # (a real one, in a home of its own, never signed in: it reads the askcat-mcp it's given)
        if not exe:
            print(f'(ASKCAT_TEST_{name.upper()} not set: a real one is not tried)'); continue
        hh = HOME / f'home-{name}'; (hh / '.codex').mkdir(parents=True)
        renv = {'PATH': f"{ROOT / '.venv/bin'}:/usr/bin:/bin", 'HOME': str(hh), 'CLAUDE_CONFIG_DIR': str(hh / '.claude'), 'CODEX_HOME': str(hh / '.codex'), 'DISABLE_AUTOUPDATER': '1',
                f'ASKCAT_{name.upper()}': exe, 'ASKCAT_MCP': str(MCP)}
        if name == 'codex':
            r = cli('code', '--with', 'codex', 'mcp', 'list', env=renv)
            ok('a real Codex: askcat-mcp in its list, the token passed by name', 'askcat' in r.stdout and str(MCP) in r.stdout and 'ASKCAT_TOKEN' in r.stdout and tok_now not in r.stdout, r.stdout)
        else:  # (not signed in, it says so and ends; askcat-mcp has been started by then, with the token in its environment)
            wrap, seen_env = HOME / 'mcp-wrap-claude', HOME / 'mcp-env-claude'
            wrap.write_text(f'#!/bin/sh\nenv | grep ^ASKCAT_ > {seen_env}\nexec {MCP} "$@"\n'); wrap.chmod(0o755)
            (hh / 'proj').mkdir()
            r = subprocess.run([str(CLI), 'code', '--with', 'claude', 'Say hello.', '-p'], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120, cwd=hh / 'proj',
                               env={**ENV, **renv, 'ASKCAT_MCP': str(wrap)})
            got_env = seen_env.read_text() if seen_env.exists() else ''
            ok('a real Claude Code, not signed in: askcat-mcp started with the server and the token; its own sign-in left to it',
               f'ASKCAT_TOKEN={tok_now}' in got_env and f'ASKCAT_SERVER={BASE}' in got_env and 'Not logged in' in r.stdout + r.stderr, (r.returncode, r.stdout, r.stderr, got_env))

    # (askcat ask: one question, the answer printed as it's written, the chat kept in askcat web's list; --temp: nothing kept)
    r = cli('ask', 'Say who you are, from the terminal.')
    ok('ask: the answer printed', r.stdout == 'I am alpha.\n', r)
    asked = till('the chat', lambda: agent.get('/api/askcat/chats', params={'q': 'from the terminal'}).json()['chats'])
    ok('ask: kept among the chats, the question and its answer', [t['content'] for t in chat_of(asked[0]['id'])['turns']] == ['Say who you are, from the terminal.', 'I am alpha.'] and len(asked) == 1, asked)
    r = cli('ask', '--temp', '-', stdin='A temporary question from the terminal')
    ok('ask --temp, from stdin: answered, nothing kept', r.stdout == 'I am alpha.\n' and agent.get('/api/askcat/chats', params={'q': 'temporary question'}).json()['chats'] == [], r)

    # (signing out: the token ended on the server)
    last = json.loads(CONF.read_text())['token']
    cli('logout')
    ok('signed out: the token ended there', httpx.get(f'{BASE}/api/core/me', headers={'Authorization': f'Bearer {last}'}).status_code == 401 and json.loads(CONF.read_text())['token'] == '')
    ok('signed out: said again', 'askcat login' in cli('whoami', code=1).stderr)

srv.should_exit = True
OLL.stop(); search.shutdown()
print(f'test_outwards: {N[0]} checks passed')
