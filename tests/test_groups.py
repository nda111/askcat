"""The same model on several servers, used together (askcat_server/groups.py): the admin's groups of the server's sources, a person's of their own providers;
requests spread to the member with fewest under way, the chat kept where it was, one that doesn't answer left out and the request sent to the next, never once its
answer has begun; which server answered, told and kept; each member's state; accounts kept apart.
The server's Ollamas are made-up ones on real ports, 8765 and up (fake_ollama.py); a person's providers are fakes in this process. No model, no GPU, no real key.
Run: uv run python tests/test_groups.py"""
import _folder  # (first)
import json, os, secrets, tempfile, threading, time
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
from fake_ollama import Fake
A, B, C3 = Fake('alpha'), Fake('beta', ('gemma4:e4b', 'qwen3.5:0.8b')), Fake('gamma')
os.environ['ASKCAT_OLLAMA_URL'] = A.url
os.environ['ASKCAT_IMAGE_URL'] = ''
os.environ['ASKCAT_SEARCH_URL'] = ''
import httpx
from fastapi.testclient import TestClient
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import groups, net, trash

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1
def till(what, yes, most=30):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.02)
    return got

# (a person's own providers: two OpenAI-compatible services, made up here, answering with their host's name)
SEEN = []
def public(request):
    host = request.url.host
    if request.url.path.endswith('/models'):
        return httpx.Response(200, json={'data': [{'id': 'small-1'}, *([{'id': 'only-' + host}])]})
    if request.url.path.endswith('/chat/completions'):
        SEEN.append(host)
        if host == 'down.example':
            raise httpx.ConnectError('refused', request=request)
        b = json.loads(request.content)
        rows = [{'id': 'x', 'object': 'chat.completion.chunk', 'created': 1, 'model': b['model'], 'choices': [{'index': 0, 'delta': {'role': 'assistant', 'content': f'from {host}'}, 'finish_reason': None}]},
                {'id': 'x', 'object': 'chat.completion.chunk', 'created': 1, 'model': b['model'], 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}]}]
        return httpx.Response(200, content=''.join(f'data: {json.dumps(r)}\n\n' for r in rows).encode() + b'data: [DONE]\n\n', headers={'content-type': 'text/event-stream'})
    return httpx.Response(404)
net.public_transport = httpx.MockTransport(public)
net.local_transport = None  # (the server's own: real ports)

DATA = Path(tempfile.mkdtemp(prefix='askcat-groups-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 8192\n')
app = create_app(C.load(str(DATA)))
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
PASSWORD = 'correct horse'
c.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}).raise_for_status()
db = plugin._db()
uid = db.one("select id from users where username = 'boss'")['id']
c.post('/api/core/admin/users', json={'username': 'other', 'password': PASSWORD})
if not db.one("select 1 from users where username = 'other'"):
    db.run("insert into users (username, name, password, admin, created_at) select 'other', '', password, 0, created_at from users where id = ?", uid)
uid2 = db.one("select id from users where username = 'other'")['id']
c2 = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50001)); c2.__enter__()
r = c2.post('/api/core/login', json={'username': 'other', 'password': PASSWORD})
if r.status_code >= 400:  # (an account made here by hand has the boss's password: signed in as itself through corecat's own session table)
    from corecat import auth
    tok = secrets.token_urlsafe(32); db.run('insert into sessions (token, user_id, created_at, expires_at, client) values (?, ?, ?, ?, ?)', auth.token_hash(tok), uid2, time.time(), time.time() + 3600, 'test')
    c2.headers['Authorization'] = f'Bearer {tok}'
S1, S2 = {'X-Askcat-Secret': secrets.token_urlsafe(32)}, {'X-Askcat-Secret': secrets.token_urlsafe(32)}
G = '/api/askcat'
c.patch(f'{G}/admin', json={'rpm': 0}).raise_for_status()  # (no limit a minute: many questions here)
groups.FIRST, groups.SKIP = 30.0, 3.0  # (held answers wait longer than a slow one is given: FIRST made short only for that)

# ---------- the admin's sources: another computer's Ollama, asked its own way ----------
for name, f in (('pc2', B), ('pc3', C3)):
    sid = c.post(f'{G}/admin/sources', json={'name': name, 'base': f.url}).json()['id']
    ok(f'{name}: OpenAI\'s way by itself, as before', plugin._kind(db.one('select * from askcat_sources where id = ?', sid)) == 'openai')
    ok(f'{name}: said to be Ollama', c.patch(f'{G}/admin/sources/{sid}', json={'kind': 'ollama'}).status_code == 200 and plugin._kind(db.one('select * from askcat_sources where id = ?', sid)) == 'ollama')
ok('not a kind', c.patch(f'{G}/admin/sources/{sid}', json={'kind': 'x'}).status_code == 400)
own_id = db.one("select id from askcat_sources where name = 'ollama'")['id']
ok("the server's own is Ollama, always", c.patch(f'{G}/admin/sources/{own_id}', json={'kind': 'openai'}).status_code == 409)
src = db.one("select * from askcat_sources where name = 'pc2'"); ok('its address, for Ollama\'s OpenAI side', plugin._base(src) == B.url + '/v1')
caps = till('its models, with what each can do', lambda: next((s for s in c.get(f'{G}/server').json()['sources'] if s['name'] == 'pc2' and s['up']), None))
ok('another Ollama\'s models: asked of it, with their abilities', {m['id'] for m in caps['models']} == {'gemma4:e4b', 'qwen3.5:0.8b'} and all('tools' in (m.get('caps') or []) for m in caps['models']), caps)

# ---------- groups: made, checked ----------
def make(cl, path, **body): return cl.post(f'{G}{path}', json=body)
ok('one member is no group', make(c, '/admin/groups', name='gemma', members=['ollama']).status_code == 400)
ok('twice the same', make(c, '/admin/groups', name='gemma', members=['ollama', 'ollama']).status_code == 400)
ok('not a source', make(c, '/admin/groups', name='gemma', members=['ollama', 'nope']).status_code == 400)
ok("a source's name", make(c, '/admin/groups', name='pc2', members=['ollama', 'pc2']).status_code == 409)
ok('a bad name', make(c, '/admin/groups', name='Gemma!', members=['ollama', 'pc2']).status_code == 400)
oai = c.post(f'{G}/admin/sources', json={'name': 'llamacpp', 'base': 'http://127.0.0.1:9/v1'}).json()['id']
ok('of two kinds: not one group', make(c, '/admin/groups', name='mixed', members=['ollama', 'llamacpp']).status_code == 400)
c.delete(f'{G}/admin/sources/{oai}')
g = make(c, '/admin/groups', name='gemma', members=['ollama', 'pc2', 'pc3']).json()
ok('made', g['name'] == 'gemma' and g['members'] == ['ollama', 'pc2', 'pc3'] and g['kind'] == 'ollama' and [s['state'] for s in g['state']] == ['answering'] * 3, g)
pc2_id = next(x['id'] for x in c.get(f'{G}/admin').json()['sources'] if x['name'] == 'pc2')
r = c.patch(f'{G}/admin/sources/{pc2_id}', json={'kind': 'openai'})
ok('a member may not change its kind away from the others: no mixed group, said why', r.status_code == 409 and 'gemma' in r.text and 'one kind' in r.text
   and next(x['kind'] for x in c.get(f'{G}/admin').json()['sources'] if x['name'] == 'pc2') == 'ollama', r.text)
ok('its own kind again: fine', c.patch(f'{G}/admin/sources/{pc2_id}', json={'kind': 'ollama'}).status_code == 200)
ok('only the admin', c2.get(f'{G}/admin/groups').status_code in (401, 403) and make(c2, '/admin/groups', name='x', members=['ollama', 'pc2']).status_code in (401, 403))
ok('a source may not take its name now', c.post(f'{G}/admin/sources', json={'name': 'gemma', 'base': 'http://127.0.0.1:9'}).status_code == 409)
ok('nor a provider of anyone\'s', c2.post(f'{G}/providers', json={'name': 'gemma', 'kind': 'openai', 'key': 'k'}, headers=S2).status_code == 409)
sv = c.get(f'{G}/server').json()['sources']; gs = next(s for s in sv if s['name'] == 'gemma')
ok('among the server\'s models, with what all its members have', gs['up'] and gs['group'] == ['ollama', 'pc2', 'pc3'] and [m['id'] for m in gs['models']] == ['gemma4:e4b'], gs)
v1 = c.get(f'{G}/v1/models', headers=S1).json()['data']; ok('and for agents', 'gemma/gemma4:e4b' in [m['id'] for m in v1] and 'gemma/qwen3.5:0.8b' not in [m['id'] for m in v1], [m['id'] for m in v1])
ok('everyone has it', 'gemma/gemma4:e4b' in [m['id'] for m in c2.get(f'{G}/v1/models', headers=S2).json()['data']] and c2.get(f'{G}/groups').json()['server'] == ['gemma'])

# ---------- asking: spread, each to the one with fewest under way ----------
def put(cl, *bodies): cl.post(f'{G}/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in bodies]}).raise_for_status()
def ask(cid, cl=None, model='gemma/gemma4:e4b', words='hi'):
    cl = cl or c
    put(cl, {'k': 'chat', 'id': cid, 'title': cid, 'model': model, 'at': 1})
    rid, n = 'run-' + secrets.token_hex(6), int(time.time() * 1000)
    cl.post(f'{G}/chat', json={'model': model, 'run': rid, 'messages': [{'role': 'user', 'content': words}], 'keep': {'chat': cid, 'turn': {'id': f'a{n}', 'at': n}}}, headers=S1 if cl is c else S2).raise_for_status()
    return rid
def run_of(rid, cl=None): return (cl or c).get(f'{G}/chat/{rid}').json()
def over(rid, cl=None): till('its end', lambda: run_of(rid, cl)['done'], 60); return run_of(rid, cl)
asked = lambda: (A.asked, B.asked, C3.asked)

for f in (A, B, C3): f.hold = threading.Event()
runs = [ask(f'c{i}') for i in range(3)]
till('three under way', lambda: A.now + B.now + C3.now == 3)
ok('three at once: one on each', (A.now, B.now, C3.now) == (1, 1, 1), (A.now, B.now, C3.now))
st = {s['name']: s for s in c.get(f'{G}/admin/groups').json()['groups'][0]['state']}; ok('each is busy with one', [st[m]['busy'] for m in ('ollama', 'pc2', 'pc3')] == [1, 1, 1], st)
four = ask('c3'); till('a fourth told it waits', lambda: run_of(four)['waiting'])
ok('a fourth waits its turn: as many at once as its members answer (at_once 1 on each)', A.now + B.now + C3.now == 3 and run_of(four)['waiting'] == {'people': 0, 'mine': 3}, run_of(four))
for f in (A, B, C3): f.hold.set()
outs = [over(r) for r in [*runs, four]]
ok('every answer whole, each from one server', all(o['text'] in ('I am alpha.', 'I am beta.', 'I am gamma.') and not o['error'] for o in outs), outs)
ok('which answered, told', sorted(o['by'] for o in outs[:3]) == ['ollama', 'pc2', 'pc3'], [o.get('by') for o in outs])
till('kept', lambda: all(t.get('by') for cid in ('c0', 'c1', 'c2') for t in trash.chats_of(db, uid)[cid]['turns'] if t['role'] == 'assistant'))
k = trash.chats_of(db, uid)['c0']['turns'][-1]; ok('and kept with the answer', k['by'] in ('ollama', 'pc2', 'pc3') and k['content'] == f"I am {dict(ollama='alpha', pc2='beta', pc3='gamma')[k['by']]}.", k)
ok("asked Ollama's way, with how much it reads", all(b['options']['num_ctx'] == 8192 for f in (A, B, C3) for b in f.bodies), [b['options'] for f in (A, B, C3) for b in f.bodies])
for f in (A, B, C3): f.hold = None

# (one after another: spread too, each the least used of late)
was = asked(); [over(ask(f'd{i}')) for i in range(3)]
ok('one after another: each in turn', tuple(x - y for x, y in zip(asked(), was)) == (1, 1, 1), (asked(), was))
# (the same chat: where it was answered last)
first = over(ask('same'))['by']; again = [over(ask('same'))['by'] for _ in range(3)]
ok('a chat stays where it was answered, while that one is no busier', again == [first] * 3, (first, again))

# ---------- one is gone: left out a while, its requests to the others ----------
B.stop()
was = asked(); o = over(ask('e0')); o2 = over(ask('e1')); o3 = over(ask('e2'))
ok('one gone: every answer still comes, from the others', all(x['text'] in ('I am alpha.', 'I am gamma.') and not x['error'] for x in (o, o2, o3)), (o, o2, o3))
st = {s['name']: s for s in c.get(f'{G}/admin/groups').json()['groups'][0]['state']}
ok('and it is left out, till when and why, for the admin to see', st['pc2']['state'] == 'skipped' and st['pc2']['why'] == 'unreachable' and st['pc2']['until'] > time.time() and st['ollama']['state'] == 'answering' and 'answered' in st['ollama'], st)
ok('not asked again meanwhile', B.asked == was[1])
B.start()
time.sleep(groups.SKIP + 0.2)
over(ask('e3')); over(ask('e4')); over(ask('e5'))
ok('back after a while: asked again', B.asked > was[1])
ok('and answering again', {s['name']: s['state'] for s in c.get(f'{G}/admin/groups').json()['groups'][0]['state']}['pc2'] == 'answering')

# ---------- one is slow to begin: left out, the request to the next ----------
C3.how, C3.slow, groups.FIRST = 'slow', 4.0, 2.0
was = asked(); t0 = time.monotonic(); outs = [over(ask(f's{i}')) for i in range(3)]
ok('slow to begin: the answers come from the others', all(x['text'] in ('I am alpha.', 'I am beta.') and not x['error'] for x in outs), outs)
ok('asked once, then left out', C3.asked - was[2] == 1 and {s['name']: s for s in c.get(f'{G}/admin/groups').json()['groups'][0]['state']}['pc3']['why'] == 'timeout')
C3.how, groups.FIRST = 'ok', 30.0; time.sleep(groups.SKIP + 0.2)

# ---------- one breaks off before a word: the request to the next; after a word: ended, never sent again ----------
C3.how = 'dies_first'; was = asked(); outs = [over(ask(f'x{i}')) for i in range(3)]
ok('cut before its first word: answered by another, whole', all(o['text'] in ('I am alpha.', 'I am beta.') and not o['error'] and o['by'] in ('ollama', 'pc2') for o in outs), outs)
ok('it was asked once, then left out', C3.asked - was[2] == 1 and sum(asked()) - sum(was) == 4, (asked(), was))
C3.how = 'ok'; time.sleep(groups.SKIP + 0.2)
C3.how = 'dies'; was = asked(); outs = [over(ask(f'y{i}')) for i in range(3)]
cut = [o for o in outs if o['by'] == 'pc3']
ok('cut in the middle: that answer ends with an error, its words kept', len(cut) == 1 and cut[0]['error'] and cut[0]['text'] == 'I am ', outs)
ok('the others whole', all(o['text'] in ('I am alpha.', 'I am beta.') and not o['error'] for o in outs if o['by'] != 'pc3'), outs)
time.sleep(0.3); ok('and it was never sent again: one request for each answer', sum(asked()) - sum(was) == 3 and C3.asked - was[2] == 1, (asked(), was))
y = next(f'y{i}' for i, o in enumerate(outs) if o['by'] == 'pc3')
till('kept', lambda: trash.chats_of(db, uid)[y]['turns'][-1].get('by'))
k = trash.chats_of(db, uid)[y]['turns'][-1]; ok('kept as it was: the server that answered, and its error', k['by'] == 'pc3' and k.get('error') and k['content'] == 'I am ', k)
ok('and it is left out after', {s['name']: s for s in c.get(f'{G}/admin/groups').json()['groups'][0]['state']}['pc3']['why'] == 'broke')
C3.how = 'ok'; time.sleep(groups.SKIP + 0.2)

# ---------- all of them gone: said so ----------
for f in (A, B, C3): f.how = 'refuses'
o = over(ask('z0')); ok('none answers: an error that says so', o['error'] and 'none of gemma answered' in o['error']['message'], o)
for f in (A, B, C3): f.how = 'ok'
groups._skip.clear()

# ---------- agents: the same, through /v1 ----------
r = c.post(f'{G}/v1/chat/completions', json={'model': 'gemma/gemma4:e4b', 'messages': [{'role': 'user', 'content': 'hi'}]}, headers=S1)
ok('an agent asks the group', r.status_code == 200 and r.json()['choices'][0]['message']['content'] in ('I am alpha.', 'I am beta.', 'I am gamma.') and r.json()['model'] == 'gemma/gemma4:e4b', r.text)

# ---------- a person's own: their providers, kept apart from others' ----------
for name, host in (('one', 'a.example'), ('two', 'b.example'), ('gone', 'down.example')):
    ok(f'provider {name}', c.post(f'{G}/providers', json={'name': name, 'kind': 'openai', 'base': f'https://{host}/v1', 'key': 'fake-' + secrets.token_hex(4)}, headers=S1).status_code == 200)
ok('not a provider of theirs: a source of the server', make(c, '/groups', name='mine', members=['one', 'ollama']).status_code == 400)
ok('kinds apart', c.post(f'{G}/providers', json={'name': 'cl', 'kind': 'anthropic', 'key': 'fake-x'}, headers=S1).status_code == 200 and make(c, '/groups', name='mine', members=['one', 'cl']).status_code == 400)
ok("the server's group's name", make(c, '/groups', name='gemma', members=['one', 'two']).status_code == 409)
mine = make(c, '/groups', name='mine', members=['gone', 'one', 'two']).json(); ok('made', mine['members'] == ['gone', 'one', 'two'] and mine['kind'] == 'openai', mine)
ok('a provider may not take its name', c.post(f'{G}/providers', json={'name': 'mine', 'kind': 'openai', 'key': 'k'}, headers=S1).status_code == 409)
v1 = [m['id'] for m in c.get(f'{G}/v1/models', headers=S1).json()['data']]; ok('its models: those all its members that answer have', 'mine/small-1' in v1 and not any(x.startswith('mine/only-') for x in v1), v1)
SEEN.clear(); outs = [over(ask(f'm{i}', model='mine/small-1')) for i in range(4)]
ok('a member that can\'t be reached: left out, the rest answer', all(o['text'] in ('from a.example', 'from b.example') and not o['error'] for o in outs) and SEEN.count('down.example') == 1, (outs, SEEN))
ok('spread over the others', {o['by'] for o in outs} == {'one', 'two'}, [o['by'] for o in outs])
own = c.get(f'{G}/groups').json(); ok('its state, for its owner', own['groups'][0]['name'] == 'mine' and {s['name']: s['state'] for s in own['groups'][0]['state']}['gone'] == 'skipped', own)
# (another account: none of it)
ok("another account doesn't see it", c2.get(f'{G}/groups').json()['groups'] == [] and not any(m['id'].startswith('mine/') for m in c2.get(f'{G}/v1/models', headers=S2).json()['data']))
r = c2.post(f'{G}/chat', json={'model': 'mine/small-1', 'run': 'run-' + secrets.token_hex(6), 'messages': [{'role': 'user', 'content': 'hi'}]}, headers=S2); ok('nor asks it', r.status_code == 404, r.text)
ok('nor changes or deletes it', c2.patch(f"{G}/groups/{mine['id']}", json={'name': 'x'}).status_code == 404 and c2.delete(f"{G}/groups/{mine['id']}").status_code == 404)
ok('its own of the same name, apart', c2.post(f'{G}/providers', json={'name': 'one', 'kind': 'openai', 'base': 'https://b.example/v1', 'key': 'k'}, headers=S2).status_code == 200
   and c2.post(f'{G}/providers', json={'name': 'two', 'kind': 'openai', 'base': 'https://b.example/v1', 'key': 'k'}, headers=S2).status_code == 200 and make(c2, '/groups', name='mine', members=['one', 'two']).status_code == 200)
SEEN.clear(); o = over(ask('o0', cl=c2, model='mine/small-1'), c2); ok('each asks its own', o['text'] == 'from b.example' and SEEN == ['b.example'], (o, SEEN))
ok("the other's members' state isn't its", {s['name']: s['state'] for s in c2.get(f'{G}/groups').json()['groups'][0]['state']} == {'one': 'answering', 'two': 'answering'})
# (a member renamed: the group follows; no key here: not usable, said so)
pid = next(p['id'] for p in c.get(f'{G}/providers', headers=S1).json()['providers'] if p['name'] == 'two')
c.patch(f'{G}/providers/{pid}', json={'name': 'deux'}, headers=S1); ok('renamed: its group knows it so', c.get(f'{G}/groups').json()['groups'][0]['members'] == ['gone', 'one', 'deux'])
r = c.post(f'{G}/chat', json={'model': 'mine/small-1', 'run': 'run-' + secrets.token_hex(6), 'messages': [{'role': 'user', 'content': 'hi'}]}, headers={'X-Askcat-Secret': secrets.token_urlsafe(32)})
ok('in a browser without its keys: said so', r.status_code == 424, r.text)
r = c.patch(f'{G}/providers/{pid}', json={'kind': 'anthropic'}, headers=S1)
ok("a person's member may not change its kind either", r.status_code == 409 and 'mine' in r.text
   and next(p['kind'] for p in c.get(f'{G}/providers', headers=S1).json()['providers'] if p['name'] == 'deux') == 'openai', r.text)
cl_id = next(p['id'] for p in c.get(f'{G}/providers', headers=S1).json()['providers'] if p['name'] == 'cl')
ok('one in no group: its kind changes', c.patch(f'{G}/providers/{cl_id}', json={'kind': 'openai'}, headers=S1).status_code == 200)
ok('changed', c.patch(f"{G}/groups/{mine['id']}", json={'members': ['one', 'deux']}).json()['members'] == ['one', 'deux'])
ok('deleted', c.delete(f"{G}/groups/{mine['id']}").status_code == 200 and c.get(f'{G}/groups').json()['groups'] == [])
# (the account gone: its groups too)
db.run('delete from users where id = ?', uid2); ok('an account deleted: its groups with it', not db.one('select 1 from askcat_groups where user_id = ?', uid2))
ok('the admin deletes the server\'s', c.delete(f"{G}/admin/groups/{g['id']}").status_code == 200 and not any(s['name'] == 'gemma' for s in c.get(f'{G}/server').json()['sources']))
for f in (A, B, C3): f.stop()
print(f'test_groups: {N[0]} checks passed')
