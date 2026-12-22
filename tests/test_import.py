"""Chats exported from ChatGPT and Claude, imported (askcat_server/importer.py): both shapes, as a zip and as the bare conversations.json; branches; pictures there and missing; what's left out;
imported again; zips that aren't to be read; stopped on the way; accounts apart. Every export here is made up, small, in the services' own shapes. Nothing is sent to any model.
Run: uv run python tests/test_import.py"""
import _folder  # (first)
import io, json, os, sys, tempfile, threading, time, zipfile
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
os.environ['ASKCAT_OLLAMA_URL'] = 'http://ollama.test:11434'
os.environ['ASKCAT_IMAGE_URL'] = ''
import httpx
from fastapi.testclient import TestClient
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import importer as I, made, net, trash

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1
ASKED = []
def nobody(request):  # (no model, no outside service: anything asked is a fault)
    ASKED.append(str(request.url)); return httpx.Response(500)
net.local_transport = net.public_transport = httpx.MockTransport(nobody)

DATA = Path(tempfile.mkdtemp(prefix='askcat-import-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 32768\n')
app = create_app(C.load(str(DATA)))
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
PASSWORD = 'correct horse'
c.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}).raise_for_status()
core, db = plugin.app.core, plugin._db()
uid = db.one("select id from users where username = 'boss'")['id']
db.run("insert into users (username, name, password, admin, created_at) select 'other', '', password, 0, created_at + 1 from users where id = ?", uid)
uid2 = db.one("select id from users where username = 'other'")['id']
c2 = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50001)); c2.__enter__()
c2.post('/api/core/login', json={'username': 'other', 'password': PASSWORD})

PNG = b'\x89PNG\r\n\x1a\n' + bytes(range(256)) * 4
def put(data: bytes, name: str, u=None) -> str:
    return core.store.ingest(u or uid, 'askcat', data, name, type='application/zip' if name.endswith('.zip') else 'application/json')['id']
def zipped(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, d in files.items(): z.writestr(n, d)
    return b.getvalue()
def run(data: bytes, name='export.zip', cl=None, own=False, u=None, wait=True):
    cl = cl or c
    n = put(data, name, u)
    if own: cl.post('/api/askcat/files/made', json={'node': n}).raise_for_status()  # (as the page says of what it has just put there)
    r = cl.post('/api/askcat/import', json={'node': n, 'own': own})
    if r.status_code >= 400 or not wait: return r
    end = time.monotonic() + 30
    while (j := cl.get('/api/askcat/import').json()['job'])['state'] == 'reading':
        assert time.monotonic() < end, 'the import took too long'
        time.sleep(0.02)
    return j
def chats(u=None): return trash.chats_of(db, u or uid)
def ops(u=None): return [json.loads(r['body']) for r in db.q("select body from sync_ops where user_id = ? and app = 'askcat' order by seq", u or uid)]
def chat_op(cid, u=None): return [o for o in ops(u) if o.get('k') == 'chat' and o.get('id') == cid][-1]

# ---------- ChatGPT: a tree of messages, the path to current_node shown; the rest branches ----------
def node(nid, parent, children, role=None, parts=None, t=0.0, kind='text', hidden=False, model=None, **more):
    msg = None if role is None else {'id': nid, 'author': {'role': role, **({'name': more.pop('name')} if 'name' in more else {})}, 'create_time': t, 'content': {'content_type': kind, **({'parts': parts} if parts is not None else {}), **more},
                                     'metadata': {**({'is_visually_hidden_from_conversation': True} if hidden else {}), **({'model_slug': model} if model else {})}, 'recipient': 'all'}
    return nid, {'id': nid, 'message': msg, 'parent': parent, 'children': children}
def gpt_conv(cid='g1', title='Sourdough', update=1_700_000_100.0, current='a2'):
    m = dict([
        node('root', None, ['sys']),
        node('sys', 'root', ['u1'], 'system', [''], 1_700_000_000.0, hidden=True),
        node('u1', 'sys', ['a1'], 'user', ['How do I start a sourdough starter?'], 1_700_000_001.0),
        node('a1', 'u1', ['u2', 'u2b'], 'assistant', ['Mix flour and water **equally**.'], 1_700_000_002.0, model='gpt-4o'),
        node('u2', 'a1', ['c1'], 'user', ['Plot the rise', {'content_type': 'image_asset_pointer', 'asset_pointer': 'file-service://file-Pic111', 'width': 4, 'height': 4}], 1_700_000_003.0),
        node('c1', 'u2', ['o1'], 'assistant', None, 1_700_000_004.0, kind='code', text='print(1 + 1)', language='unknown', model='gpt-4o'),
        node('o1', 'c1', ['h1'], 'tool', None, 1_700_000_005.0, kind='execution_output', text='2'),
        node('h1', 'o1', ['a2'], 'assistant', [''], 1_700_000_005.5, kind='thoughts'),
        node('a2', 'h1', [], 'assistant', ['It rose 2x.', {'content_type': 'image_asset_pointer', 'asset_pointer': 'sediment://file_0000Gone'}], 1_700_000_006.0, model='gpt-4o'),
        node('u2b', 'a1', ['a2b'], 'user', ['And rye flour?'], 1_700_000_010.0),
        node('a2b', 'u2b', [], 'assistant', ['Rye works too.'], 1_700_000_011.0, model='o3'),
    ])
    return {'title': title, 'create_time': 1_700_000_000.0, 'update_time': update, 'mapping': m, 'current_node': current, 'conversation_id': cid, 'id': cid}
def gpt_plain(cid, title, words, at=1_600_000_000.0):
    m = dict([node('r', None, ['u']), node('u', 'r', ['a'], 'user', [words], at), node('a', 'u', [], 'assistant', ['Sure.'], at + 1)])
    return {'title': title, 'create_time': at, 'update_time': at + 1, 'mapping': m, 'current_node': 'a', 'conversation_id': cid}
gpt = zipped({'conversations.json': json.dumps([gpt_conv(), gpt_plain('g2', 'Older one', 'hello')]), 'file-Pic111-rise.png': PNG, 'chat.html': '<html></html>', 'user.json': '{}'})

j = run(gpt, own=True)
ok('read: both, nothing failed', j['state'] == 'done' and j['service'] == 'chatgpt' and (j['added'], j['updated'], j['skipped'], j['failed']) == (2, 0, 0, 0) and j['files'] == 1 and j['missing'] == 1, j)
ok('nothing asked of any model or service', ASKED == [], ASKED)
all_ = chats(); main = I._id('chatgpt', 'g1'); g = all_[main]
ok('the chat, named as it was, at its own time', g['title'] == 'Sourdough' and chat_op(main)['from'] == {'service': 'chatgpt', 'id': 'g1'} and chat_op(main)['model'] == '' and chat_op(main)['named'] is True and chat_op(main)['at'] == 1_700_000_100_000, chat_op(main))
ts = g['turns']; roles = [(t['role'], t['content']) for t in ts]
ok('the shown path: system and hidden left out, code and its output kept as text in the answer', [r for r, _ in roles] == ['user', 'assistant', 'user', 'assistant'] and roles[1][1] == 'Mix flour and water **equally**.' and '```python\nprint(1 + 1)\n```' in roles[3][1] and '```\n2\n```' in roles[3][1] and 'It rose 2x.' in roles[3][1], roles)
ok('the model as it was, not one of the server\'s', ts[1]['model'] == 'chatgpt/gpt-4o' and 'model' not in ts[0], ts[1])
ok('times kept, in order', [t['at'] for t in ts] == [1_700_000_001_000, 1_700_000_002_000, 1_700_000_003_000, 1_700_000_004_000], [t['at'] for t in ts])
pic = ts[2].get('files') or []
ok('the picture in the zip: one of the chat\'s files, askcat\'s own', len(pic) == 1 and pic[0]['own'] is True and pic[0]['type'] == 'image/png' and db.one('select chat from askcat_files where user_id = ? and node = ?', uid, pic[0]['node'])['chat'] == main, pic)
ok('in My files, AppData/askcat/Images, as a drawing', [p['name'] for p in core.store.path(db.one('select * from store_nodes where id = ?', pic[0]['node']))][1:3] == ['Images', 'askcat'])
ok('one only named: said to be missing', ts[3].get('missing') == ['file_0000Gone'], ts[3])
grp = I._id('chatgpt', 'g1', 'group'); br = I._id('chatgpt', 'g1', 'a2b')
ok('the other path: a branch in a group with the chat', all_[grp].get('kind') == 'group' and all_[main].get('parent') == grp and all_[br].get('parent') == grp and [t['content'] for t in all_[br]['turns']] == ['How do I start a sourdough starter?', 'Mix flour and water **equally**.', 'And rye flour?', 'Rye works too.'] and all_[br]['turns'][-1]['model'] == 'chatgpt/o3', all_[br])
ok('its turns are its own', not {t['id'] for t in all_[br]['turns']} & {t['id'] for t in ts})
ok('all of it in one new group of the import\'s own, named by its source and day', all_[j['group']]['kind'] == 'group' and all_[j['group']]['title'].startswith('Imported from ChatGPT ') and all_[grp]['parent'] == j['group']
   and all_[I._id('chatgpt', 'g2')]['parent'] == j['group'] and all_[j['group']].get('parent') is None, all_[j['group']])
ok('the uploaded export goes once read', not db.one("select 1 from store_nodes where name = 'export.zip'"))
ok('nothing of it left on the server\'s disk', not list((DATA / 'askcat-import').iterdir()))
ok('nothing in the memories', not db.one('select 1 from askcat_memories'))

# imported again: unchanged, skipped; changed since, brought up to date; never twice
n_ops = len(ops()); j = run(gpt)
ok('again: skipped, nothing written, no group made', (j['added'], j['updated'], j['skipped'], j['known']) == (0, 0, 2, 2) and len(ops()) == n_ops and j['group'] is None, j)
ok('the export picked from My files stays', db.one("select 1 from store_nodes where name = 'export.zip'"))
later = gpt_conv(update=1_700_000_500.0); later['mapping']['a2']['children'] = ['u3']; later['mapping'].update(dict([node('u3', 'a2', ['a3'], 'user', ['Thanks!'], 1_700_000_400.0), node('a3', 'u3', [], 'assistant', ['Happy baking.'], 1_700_000_401.0, model='gpt-4o')])); later['current_node'] = 'a3'; later['title'] = 'Sourdough notes'
j = run(json.dumps([later]).encode(), 'conversations.json')
g = chats()[main]
ok('changed since: up to date where it is, no new group', g['parent'] == grp and j['group'] is None, (g.get('parent'), j))
ok('changed since: up to date, the same chat, no turn twice', (j['added'], j['updated']) == (0, 1) and g['title'] == 'Sourdough notes' and [t['content'] for t in g['turns']][-2:] == ['Thanks!', 'Happy baking.'] and len(g['turns']) == 6 and len({t['id'] for t in g['turns']}) == 6, (j, [t['content'][:20] for t in g['turns']]))
ok('the bare conversations.json: read too', j['service'] == 'chatgpt' and j['state'] == 'done')
c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': 'del-g2', 'body': {'k': 'del', 'id': I._id('chatgpt', 'g2')}}]}).raise_for_status()
j = run(gpt); ok('one deleted since: brought back once, in a new group', (j['added'], j['skipped']) == (1, 1) and chats()[I._id('chatgpt', 'g2')]['parent'] == j['group'] and [t['content'] for t in chats()[I._id('chatgpt', 'g2')]['turns']] == ['hello', 'Sure.'], j)

# ---------- Claude ----------
cl_conv = {'uuid': 'c-1', 'name': 'Haiku', 'created_at': '2025-03-01T10:00:00.000000Z', 'updated_at': '2025-03-01T10:05:00.000000Z', 'account': {'uuid': 'x'}, 'chat_messages': [
    {'uuid': 'm1', 'sender': 'human', 'text': 'Write a haiku', 'content': [{'type': 'text', 'text': 'Write a haiku about frost'}], 'created_at': '2025-03-01T10:00:01Z',
     'attachments': [{'file_name': 'notes.txt', 'file_size': 5, 'file_type': 'txt', 'extracted_content': 'cold morning'}], 'files': [{'file_name': 'photo.jpg'}]},
    {'uuid': 'm2', 'sender': 'assistant', 'text': '', 'content': [{'type': 'text', 'text': 'Frost on the window'}, {'type': 'tool_use', 'name': 'x', 'input': {}}, {'type': 'tool_result', 'content': [{'type': 'text', 'text': 'a result'}]}], 'created_at': '2025-03-01T10:00:05Z', 'attachments': [], 'files': []},
    {'uuid': 'm3', 'sender': 'system', 'text': 'hidden', 'content': [], 'created_at': '2025-03-01T10:00:06Z'}]}
j = run(zipped({'conversations.json': json.dumps([cl_conv, {'uuid': 'c-2', 'name': '', 'chat_messages': []}]), 'users.json': '[]'}))
cc = chats()[I._id('claude', 'c-1')]
ok('Claude: read, the empty one said why', j['service'] == 'claude' and j['added'] == 1 and j['failed'] == 1 and j['why'][0]['why'] == 'no messages to keep', j)
ok('Claude: its turns, an attachment\'s text kept, a file only named said missing, others left out', [t['role'] for t in cc['turns']] == ['user', 'assistant'] and 'Write a haiku about frost' in cc['turns'][0]['content'] and 'cold morning' in cc['turns'][0]['content'] and cc['turns'][0]['missing'] == ['photo.jpg']
   and 'Frost on the window' in cc['turns'][1]['content'] and 'a result' in cc['turns'][1]['content'] and cc['turns'][1]['model'] == 'claude/Claude' and cc['turns'][0]['at'] == 1_740_823_201_000, cc['turns'])

# ---------- what isn't read ----------
def bad(data, name, word, code=None):
    j = run(data, name)
    if isinstance(j, httpx.Response): ok(word, word in j.text, j.text); return
    ok(word, j['state'] == 'failed' and word in (j['error'] or '') and (code is None or j['code'] == code), j)
before = len(chats())
bad(zipped({'../evil.json': '[]', 'conversations.json': '[]'}), 'a.zip', 'out of its folder')
bad(zipped({'/abs.json': '[]', 'conversations.json': '[]'}), 'a.zip', 'out of its folder')
bomb = io.BytesIO()
with zipfile.ZipFile(bomb, 'w', zipfile.ZIP_DEFLATED) as z: z.writestr('conversations.json', b'[' + b' ' * (30 << 20) + b']')
bad(bomb.getvalue(), 'bomb.zip', 'far more than it is')
bad(zipped({'readme.txt': 'hi'}), 'a.zip', 'no conversations.json')
bad(b'PK\x03\x04 not really a zip at all', 'a.zip', 'not a list')
bad(b'[{"mapping": {}, "id": "x"', 'conversations.json', 'ends too soon')
bad(b'{"not": "a list"}', 'conversations.json', 'not a list')
bad(json.dumps([{'some': 'thing'}]).encode(), 'conversations.json', 'Nothing in it is a conversation')
ok('none of those made a chat', len(chats()) == before)
os.environ['ASKCAT_IMPORT_MOST'] = '1'; r = run(b'[' + b' ' * (2 << 20) + b']', 'big.json'); os.environ.pop('ASKCAT_IMPORT_MOST')
ok('bigger than the server takes: said, before it\'s read', r.status_code == 413 and 'import_most' in r.text, r.text)
ok('another\'s file: not to be read', c2.post('/api/askcat/import', json={'node': put(b'[]', 'x.json')}).status_code in (403, 404))

# ---------- stopped on the way; one at a time ----------
many = json.dumps([gpt_plain(f'm{i}', f'Many {i}', 'x' * 2000, 1_500_000_000.0 + i) for i in range(600)]).encode()
slow, I.Job._keep = I.Job._keep, lambda self, *a: (time.sleep(0.01), slow(self, *a))
r = run(many, 'conversations.json', wait=False); ok('started', r.status_code == 200, r.text)
ok('one at a time', c.post('/api/askcat/import', json={'node': put(b'[]', 'y.json')}).status_code == 409)
time.sleep(0.3); ok('stopped', c.delete('/api/askcat/import').json()['stopped'] is True)
end = time.monotonic() + 10
while (j := c.get('/api/askcat/import').json()['job'])['state'] == 'reading': assert time.monotonic() < end; time.sleep(0.02)
I.Job._keep = slow
ok('stopped on the way: what was done stays, the rest not', j['state'] == 'stopped' and 0 < j['added'] < 600 and 0 < j['read'] < j['size'], j)
j = run(many, 'conversations.json'); ok('then again: the rest added, the first skipped', j['added'] + j['skipped'] == 600 and j['skipped'] > 0, j)

# ---------- accounts apart ----------
ok("another account sees none of it", not chats(uid2) and c2.get('/api/askcat/import').json()['job'] is None)
j = run(gpt, cl=c2, u=uid2); ok('its own import is its own', j['added'] == 2 and len(chats(uid2)) == 5 and db.one('select count(*) n from askcat_imported where user_id = ?', uid2)['n'] == 2, j)
db.run('delete from users where id = ?', uid2); ok('an account deleted: its rows go', not db.one('select 1 from askcat_imported where user_id = ?', uid2))

# ---------- the reader alone: pieces cut anywhere, letters cut in two ----------
text = json.dumps([{'a': '한글 ' * 50}, {'b': [1, 2]}, 'x'], ensure_ascii=False).encode()
for size in (1, 2, 3, 7, 64):
    got = list(I.items(text[i:i + size] for i in range(0, len(text), size)))
    ok(f'pieces of {size} bytes', got == json.loads(text))
ok('an empty list', list(I.items([b' [ ] '])) == [])
print(f'test_import: {N[0]} checks passed')
