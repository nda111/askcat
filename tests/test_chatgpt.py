"""Sign in with ChatGPT (askcat_server/chatgpt.py) against a made-up OpenAI served on this computer (tests/fake_openai.py): never auth.openai.com
or api.openai.com, never a real sign-in. Signing in by the listener and by a pasted address; state, expiry, a code used twice, another
account's or browser's attempt, a pasted address that isn't the redirect, all refused; the ID token checked (its signature, audience, nonce);
the tokens never readable at rest nor sent to a page; refresh tokens rotated, two requests racing for one refresh; each error code of OpenAI's
as said in its docs; revocation; no answer from another model in the plan's place; one account's sign-in never another's; off / admin / all.
Run: uv run python tests/test_chatgpt.py"""
import _folder  # (first)
import asyncio, base64, json, os, pathlib, secrets, sys, tempfile, threading, time, http.server
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fake_openai import Fake, sign, free
fake = Fake().start()
os.environ['ASKCAT_CHATGPT_ISSUER'], os.environ['ASKCAT_CHATGPT_API'] = fake.url, fake.api

# (the server's own Ollama, counted: the plan's errors must never end up here)
OLLAMA = {'chats': 0}
class Ollama(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, b, st=200):
        raw = json.dumps(b).encode(); self.send_response(st); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'data': [{'id': 'small'}], 'models': [{'name': 'small'}], 'version': '1'})
    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length') or 0))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools']})
        OLLAMA['chats'] += 1; self._json({'error': 'not to be asked'}, 500)
ol = http.server.ThreadingHTTPServer(('127.0.0.1', free()), Ollama); threading.Thread(target=ol.serve_forever, daemon=True).start()
os.environ['ASKCAT_OLLAMA_URL'] = f'http://127.0.0.1:{ol.server_port}'

import httpx
from fastapi.testclient import TestClient
from corecat import config as C
from corecat.server import create_app
import askcat_server.plugin as plugin
from askcat_server import chatgpt, keys
import corecat.core as _K
_K.API_PER_MINUTE = 100_000

failed = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg, flush=True)
    if not cond: failed.append(msg)

PASSWORD = 'correct horse'
DATA = pathlib.Path(tempfile.mkdtemp())
(DATA / 'config.toml').write_text('[askcat]\nimage_url = ""\nsearch_url = ""\n')
c = TestClient(create_app(C.load(str(DATA))), follow_redirects=False, client=('127.0.0.1', 50000))
c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}).raise_for_status()
B1 = {'X-Askcat-Secret': secrets.token_urlsafe(32)}
B2 = {'X-Askcat-Secret': secrets.token_urlsafe(32)}
db = plugin.app.core.db

# ---------- the RS256 check alone ----------
n_, e_, d_ = fake.n, fake.e, fake.d
tok = sign(n_, d_, 'x', {'a': 1}); h_, p_, s_ = tok.split('.')
check(chatgpt.rs256_ok(n_, e_, f'{h_}.{p_}'.encode(), chatgpt._b64(s_)), 'a signature made with the key is good')
check(not chatgpt.rs256_ok(n_, e_, f'{h_}.{p_}x'.encode(), chatgpt._b64(s_)), 'changed words: not good')
check(not chatgpt.rs256_ok(n_, e_, f'{h_}.{p_}'.encode(), chatgpt._b64(s_)[:-1] + b'\0'), 'a changed signature: not good')

# ---------- who may: admin by default ----------
v = c.get('/api/askcat/chatgpt', headers=B1).json()
check(v['policy'] == 'admin' and v['allowed'] and not v['connected'], f'by default only admins: {v}')
c.post('/api/core/admin/users', json={'username': 'cat', 'password': PASSWORD}).raise_for_status()
cat = TestClient(c.app, follow_redirects=False, client=('127.0.0.1', 50001)); cat.post('/api/core/login', json={'username': 'cat', 'password': PASSWORD}).raise_for_status()
C1 = {'X-Askcat-Secret': secrets.token_urlsafe(32)}
check(not cat.get('/api/askcat/chatgpt', headers=C1).json()['allowed'], 'another account, not an admin: not allowed while admin')
check(cat.post('/api/askcat/chatgpt/start', json={}, headers=C1).status_code == 403, '…and it can\'t start a sign-in')
check(c.post('/api/askcat/chatgpt/start', json={}).status_code == 400, 'a sign-in needs the browser\'s secret')


def start(cl=c, hd=B1, **body):
    r = cl.post('/api/askcat/chatgpt/start', json=body, headers=hd); r.raise_for_status(); return r.json()


def opened(url):
    """The authorize page as a browser would open it: the fake answers at once with its redirect to the loopback address"""
    r = httpx.get(url, follow_redirects=False); assert r.status_code == 302, (r.status_code, r.text); return r.headers['location']


def wait_done(aid, hd=B1, cl=c, most=10):
    end = time.monotonic() + most
    while True:
        r = cl.post('/api/askcat/chatgpt/check', json={'attempt': aid}, headers=hd).json()
        if r['step'] != 'waiting' or time.monotonic() > end: return r
        time.sleep(0.05)


# ---------- signing in by the listener (a browser on the server's own computer) ----------
s = start()
q = dict(x.split('=', 1) for x in s['url'].split('?', 1)[1].split('&'))
check(s['url'].startswith(fake.url + '/api/accounts/authorize?') and q['client_id'] == 'dynamic_agent_client' and q['agent_name_hint'] == 'askcat' and q['code_challenge_method'] == 'S256', 'the first sign-in registers a client (dynamic_agent_client, agent_name_hint)')
check(s['redirect'].startswith('http://127.0.0.1:') and s['redirect'].endswith('/auth/callback'), f"the redirect is a loopback address, never localhost: {s['redirect']}")
host = db.setting('askcat_chatgpt_host'); check(host and host.startswith('urn:uuid:') and 'ext_agent_host_id=' + host.replace(':', '%3A') in s['url'], 'the server\'s host id is made, kept and sent')
back = opened(s['url'])
page = httpx.get(back, timeout=10)  # (as the browser does: the listener answers, and finishes the sign-in itself)
check(page.status_code == 200 and 'Signed in with ChatGPT' in page.text and '로그인했어요' in page.text, 'the listener finishes it and says so, en + ko')
r = wait_done(s['attempt'])
check(r['step'] == 'done' and r['connected'] and r['here'] and r['email'] == fake.email and isinstance(r.get('seal'), str), f'signed in: kept for the account and this browser, its key given once to lock with the vault: { {k: v for k, v in r.items() if k != "seal"} }')
K = r['seal']
try:
    httpx.get(back, timeout=2); check(False, 'the listener is gone once it\'s answered')
except httpx.HTTPError:
    check(True, 'the listener is gone once it\'s answered')
check(c.post('/api/askcat/chatgpt/check', json={'attempt': s['attempt']}, headers=B1).status_code == 404, 'an attempt is claimed once')
row = db.one('select * from askcat_chatgpt where user_id = 1')
everything = json.dumps([dict(x) for x in db.q('select * from askcat_chatgpt')] + [dict(x) for x in db.q('select * from askcat_chatgpt_keys')] + [dict(x) for x in db.q('select * from settings')])
check(not any(t in everything for t in [*fake.access, *fake.refresh]) and 'eyJ' not in everything, 'no token readable in the database (the admin can\'t see them)')
check(row['client_id'].startswith('oaiapp_') and row['subject'] == fake.subject, 'OpenAI\'s client and the ChatGPT account kept')
check(c.put('/api/askcat/chatgpt/sealed', json={'sealed': 'vault-blob'}, headers=B1).status_code == 200 and c.get('/api/askcat/chatgpt', headers=B2).json()['sealed'] == 'vault-blob', 'the key, locked with the vault, kept for the other browsers')
check(c.put('/api/askcat/chatgpt/sealed', json={'sealed': 'x'}, headers=B2).status_code == 409, '…only from a browser that has it open')

# ---------- its models, as the account's ----------
ids = [m['id'] for m in c.get('/api/askcat/v1/models', headers=B1).json()['data']]
check('chatgpt-plan/gpt-6-fake' in ids and 'chatgpt-plan/gpt-6-mini-fake' in ids and 'chatgpt-plan/hidden-one' not in ids, f'the account\'s models, those OpenAI lists: {ids}')
check(ids.index('chatgpt-plan/gpt-6-fake') < ids.index('chatgpt-plan/gpt-6-mini-fake'), '…in OpenAI\'s order')
check(not any(i.startswith('chatgpt-plan/') for i in [m['id'] for m in c.get('/api/askcat/v1/models', headers=B2).json()['data']]), 'not in a browser that hasn\'t opened it')
check(not any(i.startswith('chatgpt-plan/') for i in [m['id'] for m in cat.get('/api/askcat/v1/models', headers=C1).json()['data']]), 'never another account\'s')
check(c.post('/api/askcat/providers', json={'name': 'chatgpt-plan', 'kind': 'openai', 'key': 'x'}, headers=B1).status_code == 409, 'no provider may take its name')


def run(cl=c, hd=B1, model='chatgpt-plan/gpt-6-fake', words='hi', think=None, most=15):
    rid = 'run-' + secrets.token_hex(6)
    r = cl.post('/api/askcat/chat', json={'model': model, 'run': rid, 'messages': [{'role': 'user', 'content': words}], **({'think': think} if think else {})}, headers=hd)
    if r.status_code != 200: return {'refused': r.status_code, 'detail': r.json().get('detail')}
    end = time.monotonic() + most
    while True:
        st = cl.get(f'/api/askcat/chat/{rid}', headers=hd).json()
        if st.get('done') or time.monotonic() > end: return st
        time.sleep(0.05)


# ---------- an answer ----------
st = run(think='high')
check(st.get('text') == 'Hello from the plan.' and not st.get('error'), f"answered by the plan: {st.get('text')!r} {st.get('error')}")
b = fake.bodies[-1]
check(b['store'] is False and b['stream'] is True and isinstance(b['input'], list) and 'instructions' in b and not any(i.get('role') == 'system' for i in b['input']), 'store false, stream true, input a list, the system words as instructions')
check(not any(k in b for k in ('temperature', 'top_p', 'max_output_tokens', 'previous_response_id', 'user', 'metadata')), 'none of what the preview refuses')
check(all(t['type'] == 'namespace' for t in b.get('tools') or []) and b.get('reasoning', {}).get('effort') == 'high', 'functions in a namespace; reasoning at its level')
check(OLLAMA['chats'] == 0, 'the server\'s Ollama wasn\'t asked')
u = c.get('/api/askcat/usage', headers=B1).json()['rows']
check(any(x['source'] == 'chatgpt-plan' and x.get('plan') and x['cost'] == 0 and x['requests'] >= 1 for x in u), 'usage: counted as plan use, no cost')
lim = c.get('/api/askcat/limits', headers=B1).json()['providers']
check(any(p['name'] == 'chatgpt-plan' and p['dashboard'] == 'https://chatgpt.com/settings/usage' for p in lim), 'limits: Manage usage, never a guessed time')

# a function call and its result, back in the namespace
fake.mode = 'tool'
st = run(words='show me a chart of nothing')
b1, b2 = fake.bodies[-2], fake.bodies[-1]
fc = [i for i in b2['input'] if i.get('type') == 'function_call']
check(len(fc) == 1 and fc[0]['namespace'] == 'askcat' and any(i.get('type') == 'function_call_output' and i['call_id'] == fc[0]['call_id'] for i in b2['input']), 'askcat\'s own tools work through the plan: called, and the result sent back')
check(not st.get('error'), f"…and the answer ends well: {st.get('error')}")
fake.mode = 'ok'

# ---------- refreshing: rotated, never two at once ----------
async def race():
    row = db.one('select * from askcat_chatgpt where user_id = 1')
    t = chatgpt.opens(row, K); t['until'] = time.time() - 10
    db.run('update askcat_chatgpt set box = ? where user_id = 1', chatgpt._lock_box(1, K, t))
    before = sum(1 for x in fake.log if x[0] == 'refresh')
    fake.refresh_delay = 0.4
    got = await asyncio.gather(*(chatgpt.tokens(db, 1, K) for _ in range(4)))
    fake.refresh_delay = 0
    return got, sum(1 for x in fake.log if x[0] == 'refresh') - before
got, n = asyncio.run(race())
chatgpt._locks.clear()
check(n == 1 and len({a for a, _ in got}) == 1 and fake.reused == 0, f'four at once: one refresh, the same new token for all, no refresh token used twice ({n} refreshes, {fake.reused} reused)')
t = chatgpt.opens(db.one('select * from askcat_chatgpt where user_id = 1'), K)
check(t['refresh'] in fake.refresh and not fake.refresh[t['refresh']]['used'], 'the newest refresh token kept')
# (and racing through the server: two answers at once with an expired token)
t['until'] = time.time() - 10; db.run('update askcat_chatgpt set box = ? where user_id = 1', chatgpt._lock_box(1, K, t))
fake.refresh_delay = 0.3
res = [None, None]
th = [threading.Thread(target=lambda i=i: res.__setitem__(i, run())) for i in range(2)]
[x.start() for x in th]; [x.join() for x in th]
fake.refresh_delay = 0
check(all(r_ and r_.get('text') == 'Hello from the plan.' for r_ in res) and fake.reused == 0, f'two answers racing through the server: both answered, no reuse ({fake.reused})')

# ---------- OpenAI's errors, each as its docs say ----------
def errs(mode):
    fake.mode = mode; st = run(); fake.mode = 'ok'; return st
before = OLLAMA['chats']
st = errs('limit')
check(st.get('error', {}).get('plan') == 'limit' and st['error']['message'].startswith('ChatGPT plan: usage limit reached'), f"429 usage limit: said, with the plan's kind: {st.get('error')}")
check(db.one('select state from askcat_chatgpt where user_id = 1')['state'] == 'limit', '…the plan paused')
n0 = len(fake.bodies); st = run()
check(st.get('refused') == 429 and 'usage limit' in st['detail'] and len(fake.bodies) == n0, 'paused: the next one isn\'t sent at all, said at once')
check([m['id'] for m in c.get('/api/askcat/v1/models', headers=B1).json()['data'] if m['id'].startswith('chatgpt-plan/')], '…its models stay in the picker')
check(c.post('/api/askcat/chatgpt/resume', headers=B1).json()['state'] == '' and run().get('text') == 'Hello from the plan.', 'asked again by the person: sent, and answered')
st = errs('failed_limit')
check(st.get('error', {}).get('plan') == 'limit' and 'Hello from' in (st.get('text') or ''), 'a usage limit mid-stream (response.failed): stopped and said')
c.post('/api/askcat/chatgpt/resume', headers=B1)
st = errs('cut')
check(st.get('error', {}).get('plan') == 'cut', f"a stream with no response.completed is no answer: {st.get('error')}")
st = errs('unavailable')
check(st.get('error', {}).get('plan') == 'unavailable' and db.one('select box from askcat_chatgpt where user_id = 1')['box'], '503: try later, the sign-in kept')
st = errs('unsupported')
check(st.get('error', {}).get('plan') == 'unsupported' and 'tools' in st['error']['message'], f"400 unsupported: says what (its param): {st.get('error')}")
st = errs('ineligible')
check(st.get('error', {}).get('plan') == 'ineligible' and db.one('select state from askcat_chatgpt where user_id = 1')['state'] == 'ineligible', '403 not eligible: said, no sign-in loop')
n0 = len([x for x in fake.log if x[0] == 'authorize']); st = run()
check(st.get('refused') == 424 and 'not available' in st['detail'] and len([x for x in fake.log if x[0] == 'authorize']) == n0, '…and nothing more is sent, no OAuth loop')
check(OLLAMA['chats'] == before, 'none of these went to another model')
db.run("update askcat_chatgpt set state = '' where user_id = 1")
# (401 without a code: renewed once and asked again; still refused: said, not a loop)
refreshes = sum(1 for x in fake.log if x[0] == 'refresh')
st = errs('detail401')
check(st.get('error') and sum(1 for x in fake.log if x[0] == 'refresh') == refreshes + 1, f"401 with a detail only: one renewal, then said: {st.get('error')}")

# ---------- another browser, by the vault's copy ----------
check(run(hd=B2).get('refused') == 424, 'a browser that hasn\'t opened it can\'t use it')
check(c.put('/api/askcat/chatgpt/here', json={'key': secrets.token_urlsafe(32)}, headers=B2).status_code == 409, 'a key that doesn\'t open it is refused')
# (sign in again first: the 401 above cleared it)
r = c.get('/api/askcat/chatgpt', headers=B1).json()
check(not r['connected'] and r['state'] == 'signin', f'after a refused sign-in: cleared, asked to sign in again: {r}')
s = start(); q = dict(x.split('=', 1) for x in s['url'].split('?', 1)[1].split('&'))
check(q['client_id'] == row['client_id'] and 'agent_name_hint' not in q, 'signing in again: the saved client, no agent_name_hint')
httpx.get(opened(s['url']), timeout=10); r = wait_done(s['attempt'])
check(r['step'] == 'done' and isinstance(r.get('seal'), str), 'signed in again')
K = r['seal']
check(c.put('/api/askcat/chatgpt/here', json={'key': K}, headers=B2).json()['here'] and run(hd=B2).get('text') == 'Hello from the plan.', 'opened from the vault in another browser: used there too')
# (an agent's token made in this browser carries it too: the account's own)
tk = c.post('/api/askcat/tokens', json={'name': 'goose'}, headers=B1).json()
agent = TestClient(c.app, follow_redirects=False, client=('127.0.0.1', 50002)); AG = {'Authorization': f"Bearer {tk['token']}"}
a_ = agent.post('/api/askcat/v1/chat/completions', json={'model': 'chatgpt-plan/gpt-6-fake', 'messages': [{'role': 'user', 'content': 'hi'}]}, headers=AG).json()
check(a_.get('choices', [{}])[0].get('message', {}).get('content') == 'Hello from the plan.', f'an agent\'s token of the account: answered by its plan: {str(a_)[:200]}')
check(agent.post('/api/askcat/chatgpt/start', json={}, headers=AG).status_code == 403, '…but an agent can\'t start a sign-in')

# ---------- one account's sign-in is never another's ----------
v = cat.post('/api/askcat/chat', json={'model': 'chatgpt-plan/gpt-6-fake', 'run': 'run-cat-1', 'messages': [{'role': 'user', 'content': 'hi'}]}, headers={**C1, 'X-Askcat-Secret': B1['X-Askcat-Secret']})
check(v.status_code == 403, f'another account, even with this browser\'s secret: refused ({v.status_code})')
(DATA / 'config.toml').write_text('[askcat]\nimage_url = ""\nsearch_url = ""\nchatgpt_signin = "all"\n')
v = cat.post('/api/askcat/chat', json={'model': 'chatgpt-plan/gpt-6-fake', 'run': 'run-cat-2', 'messages': [{'role': 'user', 'content': 'hi'}]}, headers={'X-Askcat-Secret': B1['X-Askcat-Secret']})
check(v.status_code == 424 and 'not signed in' in v.json()['detail'], f'with all allowed, another account still has none of it: {v.json()}')
check(cat.get('/api/askcat/chatgpt', headers=C1).json()['allowed'] and not cat.get('/api/askcat/chatgpt', headers=C1).json()['connected'], '"all": any account may sign in; nothing of the admin\'s is shown to it')
sc = start(cat, C1)
check(c.post('/api/askcat/chatgpt/check', json={'attempt': sc['attempt']}, headers=B1).status_code == 404, 'an attempt is only its own account\'s')
check(cat.post('/api/askcat/chatgpt/check', json={'attempt': sc['attempt']}, headers=C1).json()['step'] == 'waiting', '…and its own browser\'s')
cat.delete(f"/api/askcat/chatgpt/start/{sc['attempt']}", headers=C1)
adm = c.get('/api/askcat/admin').json()['chatgpt']
check(adm['policy'] == 'all' and adm['signed_in'] == 1 and fake.email not in json.dumps(c.get('/api/askcat/admin').json()), f'the admin sees how many, never who: {adm}')
check(c.patch('/api/askcat/admin', json={'chatgpt_signin': 'nobody'}).status_code == 400 and c.patch('/api/askcat/admin', json={'chatgpt_signin': 'off'}).status_code == 200, 'the admin sets it (checked)')
check('chatgpt_signin = "off"' in (DATA / 'config.toml').read_text() and 'image_url = ""' in (DATA / 'config.toml').read_text(), '…in config.toml, the rest kept')
check(run().get('refused') == 403 and c.get('/api/askcat/chatgpt', headers=B1).json()['allowed'] is False, '"off": not used, even by a sign-in already there')
check(cat.patch('/api/askcat/admin', json={'chatgpt_signin': 'all'}).status_code == 403, 'only an admin sets it')
c.patch('/api/askcat/admin', json={'chatgpt_signin': 'admin'})

# ---------- signing in by a pasted address (a browser on another device) ----------
c.delete('/api/askcat/chatgpt', headers=B1)
s = start(another=True)
back = opened(s['url'])
port = int(s['redirect'].split(':')[2].split('/')[0])
bad = [back.replace('127.0.0.1', 'localhost'), back.replace('http://', 'https://'), back.replace('/auth/callback', '/callback'), back.replace(f':{port}/', f':{port + 1}/'),
       back.replace('state=', 'state=x'), 'http://127.0.0.1/auth/callback?code=x', 'not an address', back + '#x']
said = [c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': x}, headers=B1).json() for x in bad]
check(all(x['step'] in ('waiting', 'failed') and x.get('error') for x in said[:-1]), f"wrong addresses refused: {[x.get('error') for x in said]}")
# (a wrong state is refused without using the attempt up? It's a state mismatch: refused, and the attempt ends)
s = start(another=True); back = opened(s['url'])
check(c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': back}, headers=B2).status_code == 404, 'pasted in another browser: not its attempt')
r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': back}, headers=B1).json()
check(r['step'] == 'done' and r['connected'], f'pasted: signed in: {r.get("step")} {r.get("error")}')
codes = sum(1 for x in fake.log if x[0] == 'code')
check(c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': back}, headers=B1).status_code == 404 and sum(1 for x in fake.log if x[0] == 'code') == codes, 'the same address again: refused, its code not sent twice')
try:
    httpx.get(back, timeout=2); check(False, 'the listener is gone after a pasted sign-in')
except httpx.HTTPError:
    check(True, 'the listener is gone after a pasted sign-in')
# (the same code through the listener and by pasting: one use)
s = start(another=True); back = opened(s['url'])
httpx.get(back, timeout=10); time.sleep(0.2)
r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': back}, headers=B1).json()
check(r['step'] == 'done' and sum(1 for x in fake.log if x[0] == 'code') == codes + 1, 'the listener first, then pasted: one exchange')

# expiry
s = start(another=True); back = opened(s['url'])
chatgpt.attempt_of(s['attempt']).ends = time.monotonic() - 1
r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': back}, headers=B1).json()
check(r['step'] == 'failed' and r['error'] == 'expired', f'an attempt past its time: refused ({r})')
# denied, no plan, no client, another client, another ChatGPT account
for mode, want in (('denied', 'denied'), ('noclient', 'incomplete'), ('otherclient', 'client')):
    fake.authorize_mode = mode
    s = start(**({} if mode == 'otherclient' else {'another': True})); back = opened(s['url'])
    r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': back}, headers=B1).json()
    check(r['step'] == 'failed' and r['error'] == want, f'{mode}: {r}')
fake.authorize_mode = 'noplan'
s = start(another=True); r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': opened(s['url'])}, headers=B1).json()
check(r['step'] == 'done' and c.get('/api/askcat/chatgpt', headers=B1).json()['state'] == 'noplan', 'signed in without the plan\'s permission: kept, marked')
check(run().get('refused') == 424 and 'wasn\'t allowed' in run()['detail'], '…and nothing is sent with it')
fake.authorize_mode = 'ok'
s = start(another=True); r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': opened(s['url'])}, headers=B1).json()
old = fake.subject; fake.subject = 'user-other'
s = start(); r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': opened(s['url'])}, headers=B1).json()
check(r['step'] == 'failed' and r['error'] == 'other', 'signing in again as another ChatGPT account (without "another account"): refused')
fake.subject = old
# an ID token signed by someone else
import fake_openai
n2, _, d2 = fake_openai.rsa()
saved = fake_openai.sign
fake_openai.sign = lambda n, d, kid, claims, alg='RS256': saved(n2, d2, kid, claims, alg)
s = start(another=True); r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': opened(s['url'])}, headers=B1).json()
check(r['step'] == 'failed' and r['error'] == 'identity', f'an ID token not signed with OpenAI\'s key: refused ({r.get("detail")})')
fake_openai.sign = saved
# (a sign-in nobody claims: its tokens are ended at OpenAI)
s = start(another=True); httpx.get(opened(s['url']), timeout=10); time.sleep(0.2)
revoked = len(fake.revoked)
c.delete(f"/api/askcat/chatgpt/start/{s['attempt']}", headers=B1); time.sleep(0.5)
check(len(fake.revoked) == revoked + 1, 'an attempt called off after OpenAI answered: its tokens revoked')

# ---------- refresh errors: cleared, sign in again ----------
s = start(another=True); r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': opened(s['url'])}, headers=B1).json(); K = r.get('seal') or K
for code in ('invalid_grant', 'refresh_token_reused'):
    s = start(); r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': opened(s['url'])}, headers=B1).json(); K = r.get('seal') or K
    t = chatgpt.opens(db.one('select * from askcat_chatgpt where user_id = 1'), K); t['until'] = 0; db.run('update askcat_chatgpt set box = ? where user_id = 1', chatgpt._lock_box(1, K, t))
    fake.refresh_fails = code
    st = run()
    v = c.get('/api/askcat/chatgpt', headers=B1).json()
    check(st.get('error', {}).get('plan') == 'signin' and not v['connected'] and v['state'] == 'signin', f'refresh {code}: cleared, asked to sign in again')
check(OLLAMA['chats'] == 0, 'still nothing to another model')

# ---------- disconnecting: revoked at OpenAI, cleared here ----------
s = start(); r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': opened(s['url'])}, headers=B1).json(); K = r.get('seal') or K
rt = chatgpt.opens(db.one('select * from askcat_chatgpt where user_id = 1'), K)['refresh']
d = c.delete('/api/askcat/chatgpt', headers=B1).json()
check(d['revoked'] and rt in fake.revoked and not db.one('select box from askcat_chatgpt where user_id = 1')['box'] and not db.q('select 1 from askcat_chatgpt_keys where user_id = 1'), 'disconnected: revoked, then the tokens and every copy of their key cleared')
check(not c.get('/api/askcat/chatgpt', headers=B1).json()['email'], '…who it was, too')
s = start(); r = c.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': opened(s['url'])}, headers=B1).json()
d = c.delete('/api/askcat/chatgpt', headers=B2).json()
check(d['revoked'] is False and not db.one('select box from askcat_chatgpt where user_id = 1')['box'], 'from a browser that can\'t open it: cleared, and revocation said unconfirmed')

# ---------- an account deleted: its sign-in goes with it ----------
check(cat.post('/api/askcat/chatgpt/start', json={}, headers=C1).status_code == 403, 'back to admin: the other account can\'t sign in')
(DATA / 'config.toml').write_text('[askcat]\nimage_url = ""\nsearch_url = ""\nchatgpt_signin = "all"\n')
s = start(cat, C1); r = cat.post('/api/askcat/chatgpt/paste', json={'attempt': s['attempt'], 'address': opened(s['url'])}, headers=C1).json()
check(r['step'] == 'done' and cat.post('/api/askcat/chat', json={'model': 'chatgpt-plan/gpt-6-fake', 'run': 'run-cat-3', 'messages': [{'role': 'user', 'content': 'hi'}]}, headers=C1).status_code == 200, '"all": another account signs in with its own and uses it')
uid = db.one("select id from users where username = 'cat'")['id']
c.delete(f'/api/core/admin/users/{uid}').raise_for_status()
check(not db.q('select 1 from askcat_chatgpt where user_id = ?', uid) and not db.q('select 1 from askcat_chatgpt_keys where user_id = ?', uid), 'the account deleted: its sign-in and key copies gone with it')

c.__exit__(None, None, None)
fake.stop(); ol.shutdown()
print(f'\n{len(failed)} failed' if failed else '\nall passed')
sys.exit(1 if failed else 0)
