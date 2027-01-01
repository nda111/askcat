"""askcat's chats taken out and brought back (askcat_server/exporter.py, importer.py's askcat part), and every import in a group of its own: all chats as one zip (manifest, groups, chats, files once by
their content, memories if asked); what's never in it (keys, settings, the trash, the server's folders, how to undo a step); one chat as Markdown, with its files as a zip; that zip read into another
account, as it was, in a new group, memories marked; the same export twice said, and brought again only when asked; ChatGPT's the same way. Large files written as they're read.
Everything here is made up. Nothing is sent to any model.
Run: uv run python tests/test_export.py"""
import _folder  # (first)
import hashlib, io, json, os, re, secrets, tempfile, time, tracemalloc, zipfile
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
from askcat_server import exporter as E, importer as I, made, memory, net, trash

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1
ASKED = []
def nobody(request):
    ASKED.append(str(request.url)); return httpx.Response(500)
net.local_transport = net.public_transport = httpx.MockTransport(nobody)

DATA = Path(tempfile.mkdtemp(prefix='askcat-export-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 32768\n')
app = create_app(C.load(str(DATA)))
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
PASSWORD = 'correct horse'
c.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}).raise_for_status()
core, db, store = plugin.app.core, plugin._db(), plugin.app.core.store
uid = db.one("select id from users where username = 'boss'")['id']
for i, name in enumerate(('other', 'third'), 1):
    db.run(f"insert into users (username, name, password, admin, created_at) select '{name}', '', password, 0, created_at + {i} from users where id = ?", uid)
uid2, uid3 = (db.one('select id from users where username = ?', n)['id'] for n in ('other', 'third'))
c2 = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50001)); c2.__enter__(); c2.post('/api/core/login', json={'username': 'other', 'password': PASSWORD})
c3 = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50002)); c3.__enter__(); c3.post('/api/core/login', json={'username': 'third', 'password': PASSWORD})

def send(cl, *bodies): cl.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in bodies]}).raise_for_status()
def chats(u): return trash.chats_of(db, u)
def node_bytes(nid): return b''.join(store.read(store.object_of(made._who(core, uid), nid)))
def wait_job(cl, path, busy):
    end = time.monotonic() + 30
    while (j := cl.get(path).json()['job'])['state'] in busy:
        assert time.monotonic() < end, f'{path} took too long'
        time.sleep(0.02)
    return j

# ---------- the account's chats, made up ----------
PNG = b'\x89PNG\r\n\x1a\n' + bytes(range(256)) * 8
pic = store.ingest(uid, 'askcat', PNG, 'cat.png', type='image/png', folder=('Images',))
made.note(core, uid, pic['id'], 'attachment', 'A')
csv = store.ingest(uid, 'askcat', b'a,b\n1,2\n', 'numbers.csv', type='text/csv')
G1, G2, A, B, T, BR, BG = 'g-top', 'g-in', 'chat-a', 'chat-b', 'chat-trash', 'chat-a-2', 'g-branches'
HOME = str(Path.home())
send(c,
     {'k': 'group', 'id': G1, 'title': 'Recipes', 'at': 1_000}, {'k': 'place', 'id': G1, 'parent': None, 'rank': -5},
     {'k': 'group', 'id': G2, 'title': 'Bread', 'at': 1_001}, {'k': 'place', 'id': G2, 'parent': G1, 'rank': -1},
     {'k': 'chat', 'id': A, 'title': 'Sourdough', 'model': 'ollama/m', 'at': 2_000, 'named': True, 'think': 'high', 'web': 'off', 'mode': 'all', 'work': True},
     {'k': 'turn', 'chat': A, 'turn': {'id': 'a1', 'role': 'user', 'content': 'Here is my starter', 'at': 2_001, 'files': [{'node': pic['id'], 'name': 'cat.png', 'type': 'image/png', 'size': len(PNG), 'own': True}]}},
     {'k': 'turn', 'chat': A, 'turn': {'id': 'a2', 'role': 'assistant', 'model': 'ollama/m', 'content': 'Looks **lively**.', 'at': 2_002, 'by': 'gpu-box-2', 'took_ms': 900,
                                      'work': {'steps': [{'k': 'run', 'what': 'python plot.py', 'state': 'done', 'back': [{'node': csv['id'], 'name': 'numbers.csv'}], 'gpu_why': {'why': 'room', 'free': 100, 'floor': 500}}],
                                               'files': [{'node': csv['id'], 'name': 'numbers.csv', 'type': 'text/csv', 'size': 8}]}}},
     {'k': 'turn', 'chat': A, 'turn': {'id': 'a3', 'role': 'user', 'content': 'Same picture again', 'at': 2_003, 'files': [{'node': pic['id'], 'name': 'again.png', 'type': 'image/png', 'size': len(PNG), 'own': True}]}},
     {'k': 'turn', 'chat': A, 'turn': {'id': 'a4', 'role': 'assistant', 'model': 'ollama/m', 'content': '', 'error': f'could not read {HOME}/secret-place/x and {DATA}/askcat.db', 'at': 2_004}},
     {'k': 'about', 'id': A, 'summary': 'Starter care'}, {'k': 'mark', 'chat': A, 'turn': 'a2', 'at': 2_002, 'line': 'It lives', 'own': True}, {'k': 'fav', 'id': A, 'fav': True},
     {'k': 'followups', 'chat': A, 'turn': 'a2', 'items': ['How often to feed it?']},
     {'k': 'group', 'id': BG, 'title': 'Sourdough', 'at': 2_000, 'branchOf': A}, {'k': 'place', 'id': BG, 'parent': G2, 'rank': 0}, {'k': 'place', 'id': A, 'parent': BG, 'rank': 0},
     {'k': 'chat', 'id': BR, 'title': 'Sourdough (2)', 'model': 'ollama/m', 'at': 2_010, 'named': True}, {'k': 'place', 'id': BR, 'parent': BG, 'rank': 1},
     {'k': 'turn', 'chat': BR, 'turn': {'id': 'b1', 'role': 'user', 'content': 'Rye instead?', 'at': 2_011}},
     {'k': 'chat', 'id': B, 'title': 'Plain one', 'model': 'ollama/m', 'at': 3_000},
     {'k': 'turn', 'chat': B, 'turn': {'id': 'p1', 'role': 'user', 'content': 'Hello', 'at': 3_001}}, {'k': 'autoname', 'id': B, 'title': 'Greeting'},
     {'k': 'chat', 'id': T, 'title': 'In the trash', 'model': 'ollama/m', 'at': 4_000}, {'k': 'turn', 'chat': T, 'turn': {'id': 't1', 'role': 'user', 'content': 'bin me', 'at': 4_001}},
     {'k': 'trash', 'id': T, 'at': 5_000})
memory.keep(db, uid, 'Likes green tea', True, at={'chat': A, 'id': 'a1'})
memory.keep(db, uid, 'Bakes on Sundays', False)
db.run("insert into askcat_providers (user_id, name, kind, base, sealed, created_at) values (?, 'mine', 'openai', 'https://example.test/v1', 'sealed-fake-key-material', 1)", uid) if 'askcat_providers' in {r['name'] for r in db.q("select name from sqlite_master where type = 'table'")} else None

# ---------- all of them ----------
r = c.post('/api/askcat/export', json={})
ok('started', r.status_code == 200 and r.json()['state'] == 'writing', r.text)
j = wait_job(c, '/api/askcat/export', ('writing', 'saving'))
ok('done, put in My files', j['state'] == 'done' and j['node'] and j['name'].startswith('askcat-') and j['name'].endswith('.zip'), j)
n = db.one('select * from store_nodes where id = ?', j['node'])
ok('in AppData/askcat/Exports', [p['name'] for p in store.path(n)][1:3] == ['Exports', 'askcat'], [p['name'] for p in store.path(n)])
ok('nothing of it left on the server\'s disk', not list((DATA / 'askcat-export').iterdir()))
raw = node_bytes(j['node']); z = zipfile.ZipFile(io.BytesIO(raw))
names = set(z.namelist())
man = json.loads(z.read('manifest.json'))
ok('a manifest: format, version, its own id, counts', man['format'] == 'askcat-export' and man['version'] == 1 and len(man['id']) == 36 and (man['chats'], man['groups'], man['memories']) == (3, 3, 2), man)
ok('only these in it', names == {'manifest.json', 'groups.json', 'memories.json', 'chats/000001.json', 'chats/000002.json', 'chats/000003.json', f'files/{hashlib.sha256(PNG).hexdigest()}', f"files/{hashlib.sha256(b'a,b\n1,2\n').hexdigest()}"}, names)
ok('each file once, by its content (the picture is in two turns)', z.read(f'files/{hashlib.sha256(PNG).hexdigest()}') == PNG)
groups = json.loads(z.read('groups.json'))
ok('groups, each after the one it is in', [g['id'] for g in groups] == [G1, G2, BG] and groups[2]['branchOf'] == A, groups)
got = {x['id']: x for x in (json.loads(z.read(f'chats/{i:06d}.json')) for i in (1, 2, 3))}
ok('the trash is not in it', T not in got and set(got) == {A, BR, B}, list(got))
a = got[A]
ok('a chat: its own fields, not its mode, workspace or what is only this server\'s', a['title'] == 'Sourdough' and a['think'] == 'high' and a['fav'] is True and a['summary'] == 'Starter care' and a['parent'] == BG and 'mode' not in a and 'work' not in a and a['followups']['items'] == ['How often to feed it?'], a)
ok('turns: files named by their content', a['turns'][0]['files'] == [{'name': 'cat.png', 'type': 'image/png', 'size': len(PNG), 'own': True, 'file': hashlib.sha256(PNG).hexdigest()}], a['turns'][0])
t2 = a['turns'][1]
ok('not which server answered, nor how to undo a step, nor the GPU\'s state', 'by' not in t2 and 'back' not in t2['work']['steps'][0] and 'gpu_why' not in t2['work']['steps'][0] and t2['work']['files'][0]['file'], t2)
whole = b''.join(z.read(n) for n in z.namelist() if not n.startswith('files/')).decode()
ok('no path of the server\'s in it', HOME not in whole and str(DATA) not in whole and '~/secret-place/x' in whole and '<data>/askcat.db' in whole, a['turns'][3])
ok('no key, provider or setting', 'sealed-fake-key-material' not in whole and 'example.test' not in whole and 'askcat_' not in whole)
mems = json.loads(z.read('memories.json'))
ok('memories, with the chat they came from', sorted(m['text'] for m in mems) == ['Bakes on Sundays', 'Likes green tea'] and next(m for m in mems if m['text'] == 'Likes green tea')['chat'] == A, mems)
r = c.post('/api/askcat/export', json={'memories': False, 'name': 'mine.zip'}); j2 = wait_job(c, '/api/askcat/export', ('writing', 'saving'))
z2 = zipfile.ZipFile(io.BytesIO(node_bytes(j2['node'])))
ok('memories left out when asked', 'memories.json' not in z2.namelist() and json.loads(z2.read('manifest.json'))['memories'] is None and j2['name'] == 'mine.zip', z2.namelist())
ok('another account: its own export only', (lambda j: j['state'] == 'done' and json.loads(zipfile.ZipFile(io.BytesIO(b''.join(store.read(store.object_of(made._who(core, uid3), j['node']))))).read('manifest.json'))['chats'] == 0)(
    (c3.post('/api/askcat/export', json={}), wait_job(c3, '/api/askcat/export', ('writing', 'saving')))[1]))

# ---------- one chat ----------
r = c.get(f'/api/askcat/export/chat/{A}')
ok('one with files: a zip', r.status_code == 200 and r.headers['content-type'] == 'application/zip' and 'Sourdough.zip' in r.headers['content-disposition'], r.headers)
one = zipfile.ZipFile(io.BytesIO(r.content)); md = one.read('Sourdough.md').decode()
ok('its Markdown, and the files beside it (named apart)', sorted(one.namelist()) == ['Sourdough.md', 'files/cat.png', 'files/numbers.csv'] and one.read('files/cat.png') == PNG, one.namelist())
ok('pictures shown, turns in order, words kept', '![cat.png](files/cat.png)' in md and '![again.png](files/cat.png)' in md and '[numbers.csv](files/numbers.csv)' in md and md.index('Here is my starter') < md.index('Looks **lively**.') and '# Sourdough' in md, md)
ok('no server path in it', HOME not in md and str(DATA) not in md)
r = c.get(f'/api/askcat/export/chat/{B}')
ok('one with none: Markdown', r.status_code == 200 and r.headers['content-type'].startswith('text/markdown') and '# Greeting' in r.text or '# Plain one' in r.text, (r.headers, r.text))
ok('one in the trash, a group, another\'s, none: not there', [c.get(f'/api/askcat/export/chat/{x}').status_code for x in (T, G1, 'nope')] == [404] * 3 and c2.get(f'/api/askcat/export/chat/{A}').status_code == 404)
ok('in English by default: "You", the date in words', '**You** · ' in md and '**나**' not in md and re.search(r'\*\*You\*\* · [A-Z][a-z]{2} \d{1,2}, \d{4} \d\d:\d\d', md), md[:300])
ko = zipfile.ZipFile(io.BytesIO(c.get(f'/api/askcat/export/chat/{A}?lang=ko').content)).read('Sourdough.md').decode()
ok('?lang=ko: "나", the date in Korean, its notes too', '**나** · ' in ko and '**You**' not in ko and re.search(r'\d{4}년 \d{1,2}월 \d{1,2}일', ko) and '(실패했어요: ' in ko, ko[:300])
r = c.get(f'/api/askcat/export/group/{G1}?lang=en')
gz = zipfile.ZipFile(io.BytesIO(r.content)); gmd = gz.read('Bread/Sourdough/Sourdough.md').decode()
ok('a group: its chats as Markdown in a zip, the groups in it as folders, each file once at the top', r.status_code == 200 and 'Recipes.zip' in r.headers['content-disposition']
   and sorted(gz.namelist()) == ['Bread/Sourdough/Sourdough (2).md', 'Bread/Sourdough/Sourdough.md', 'files/cat.png', 'files/numbers.csv'] and '![cat.png](../../files/cat.png)' in gmd, gz.namelist())
ok('a group in the trash, a chat, another\'s, none: not there as a group', [c.get(f'/api/askcat/export/group/{x}').status_code for x in (A, 'nope')] == [404] * 2 and c2.get(f'/api/askcat/export/group/{G1}').status_code == 404)

# ---------- back, into another account (as on another server) ----------
def run(cl, data: bytes, u, name='askcat.zip', label='{name}에서 가져온 대화 {day}', path='/api/askcat/import', **more):
    nid = store.ingest(u, 'askcat', data, name, type='application/zip')['id']
    r = cl.post(path, json={'node': nid, 'label': label, 'day': '2026-12-22', **more})
    if r.status_code >= 400: return r
    return wait_job(cl, '/api/askcat/import', ('reading',))
j = run(c2, raw, uid2)
ok('read: three chats, the files, the memories', j['state'] == 'done' and j['service'] == 'askcat' and (j['added'], j['failed'], j['files'], j['memories']) == (3, 0, 2, 2), j)
ok('nothing asked of any model or service', ASKED == [], ASKED)
mine = chats(uid2); grp = j['group']
ok('one new group, at the top, named in the person\'s words', mine[grp]['kind'] == 'group' and mine[grp]['title'] == 'askcat에서 가져온 대화 2026-12-22' and mine[grp].get('parent') is None, mine[grp])
by_title = lambda t, kind=None: next(x for x in mine.values() if x.get('title') == t and (kind is None or (x.get('kind') == 'group') == (kind == 'group')))
g1, g2, bg = by_title('Recipes'), by_title('Bread'), next(x for x in mine.values() if x.get('kind') == 'group' and x.get('title') == 'Sourdough')
a2 = next(x for x in mine.values() if x.get('kind') != 'group' and x.get('title') == 'Sourdough')
ok('its own groups inside it, as they were', g1['parent'] == grp and g2['parent'] == g1['id'] and bg['parent'] == g2['id'] and a2['parent'] == bg['id'] and bg.get('branchOf') == a2['id'], (g1, g2, bg))
ok('new ids, not the old ones', not {G1, G2, A, B, BR} & set(mine))
ok('the chat as it was', [t['content'] for t in a2['turns']][:3] == ['Here is my starter', 'Looks **lively**.', 'Same picture again'] and a2.get('fav') is True and a2.get('summary') == 'Starter care' and a2['from'] == {'service': 'askcat', 'id': A} and a2.get('think') == 'high', a2)
f0, f2 = a2['turns'][0]['files'][0], a2['turns'][2]['files'][0]
ok('the picture: one file of its own here, in both turns, the bytes the same', f0['node'] == f2['node'] and f2['name'] == 'again.png' and b''.join(store.read(store.object_of(made._who(core, uid2), f0['node']))) == PNG and f0.get('own') is True, (f0, f2))
ok('the workspace\'s file too', a2['turns'][1]['work']['files'][0]['name'] == 'numbers.csv')
b2 = by_title('Plain one')
ok('a name the light model gave: kept', b2['parent'] == grp and b2.get('auto') == 'Greeting', b2)
ms = memory.all_of(db, uid2)
ok('memories: back, marked with where they came from, their chat the new one', sorted(m['text'] for m in ms) == ['Bakes on Sundays', 'Likes green tea'] and all(m['came']['service'] == 'askcat' and m['came']['group'] == grp for m in ms)
   and next(m for m in ms if m['text'] == 'Likes green tea')['chat'] == a2['id'], ms)
ok('the page sees where they came from', all(m['came'] for m in c2.get('/api/askcat/memory').json()['items']))
ok('the uploaded export: kept? no, it was picked from My files: it stays', db.one("select 1 from store_nodes where account = ? and name = 'askcat.zip'", uid2))

# the same export again: said, nothing done; then brought again only when asked
before = len(chats(uid2))
j = run(c2, raw, uid2)
ok('the same export again: said to be in already, nothing done', j['state'] == 'known' and j['kept'] is True and j['export']['group'] == grp and j['export']['title'] == 'askcat에서 가져온 대화 2026-12-22' and len(chats(uid2)) == before, j)
r = c2.post('/api/askcat/import/again', json={'label': 'Imported from {name} {day}', 'day': '2026-12-23'})
ok('again, when asked', r.status_code == 200, r.text)
j = wait_job(c2, '/api/askcat/import', ('reading',))
mine = chats(uid2)
ok('a second group, the same chats in it with ids of their own', j['state'] == 'done' and j['added'] == 3 and j['group'] != grp and mine[j['group']]['title'] == 'Imported from askcat 2026-12-23' and len(mine) == 2 * before, j)
ok('memories the same as those there: not twice', j['memories'] == 0 and j['memories_left'] == 2 and len(memory.all_of(db, uid2)) == 2, j)
ok('nothing kept for a question any more', c2.post('/api/askcat/import/again', json={}).status_code == 410)
j = run(c2, raw, uid2); ok('asked again', j['state'] == 'known')
ok('not again: the file let go of', c2.delete('/api/askcat/import/kept').json()['dismissed'] is True and not list((DATA / 'askcat-import').iterdir()) and c2.post('/api/askcat/import/again', json={}).status_code == 410)
# its group deleted: then it is not in, and comes in without a question
send(c2, {'k': 'trash', 'id': grp, 'at': int(time.time() * 1000)})
latest = db.one("select chat from askcat_imported where user_id = ? and service = 'askcat'", uid2)['chat']
send(c2, {'k': 'trash', 'id': latest, 'at': int(time.time() * 1000)})
j = run(c2, raw, uid2); ok('its group in the trash: brought in, no question', j['state'] == 'done' and j['added'] == 3, j)

# what isn't to be read
def bad_zip(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as zz:
        for k, v in files.items(): zz.writestr(k, v)
    return b.getvalue()
j = run(c3, bad_zip({'manifest.json': json.dumps({**man, 'version': 99}), 'groups.json': '[]'}), uid3)
ok('made by a newer askcat: said, nothing read', j['state'] == 'failed' and 'newer askcat' in j['error'] and not chats(uid3), j)
forged = {'manifest.json': json.dumps({**man, 'id': 'forged-1'}), 'groups.json': '[{"id": "g", "title": "G", "parent": "nowhere"}]',
          'chats/000001.json': json.dumps({'id': 'x', 'title': 'Odd', 'turns': [{'id': 't', 'role': 'system', 'content': 'not kept'}, {'id': 'u', 'role': 'user', 'content': 'hi', 'at': 5, 'web': 'not a dict', 'mode': 'all',
                                                                                     'files': [{'file': '0' * 64, 'name': 'liar.png'}, {'file': '../../etc/passwd', 'name': 'p'}]}], 'mode': 'all', 'work': True}),
          'chats/000002.json': '{"broken', f"files/{'0' * 64}": b'not what it says', 'memories.json': json.dumps([{'text': 'my api key is sk-abcdefghijklmnopqrstuvwx'}, {'text': 'Plays the cello', 'chat': 'x', 'turn': 'u'}])}
j = run(c3, bad_zip(forged), uid3)
mine3 = chats(uid3); odd = next(x for x in mine3.values() if x.get('title') == 'Odd')
ok('a forged export: what it can be is read, the rest said', j['state'] == 'done' and j['added'] == 1 and j['failed'] == 1 and j['files'] == 0 and j['missing'] == 2, j)
ok('only a person\'s and an answer\'s turns; no field of the wrong kind; no mode', [t['role'] for t in odd['turns']] == ['user'] and 'web' not in odd['turns'][0] and odd['turns'][0]['missing'] == ['liar.png', 'p'] and 'mode' not in odd, odd)
ok('a group in a group not there: in the import\'s', next(x for x in mine3.values() if x.get('title') == 'G')['parent'] == j['group'])
ok('a secret is never remembered; the rest is', [m['text'] for m in memory.all_of(db, uid3)] == ['Plays the cello'] and j['memories_left'] == 1, memory.all_of(db, uid3))

# ---------- ChatGPT's the same way: a group of its own; the same file again said, brought again when asked ----------
def gpt_plain(cid, title, words, at=1_600_000_000.0):
    m = {'r': {'id': 'r', 'message': None, 'parent': None, 'children': ['u']},
         'u': {'id': 'u', 'message': {'id': 'u', 'author': {'role': 'user'}, 'create_time': at, 'content': {'content_type': 'text', 'parts': [words]}, 'metadata': {}}, 'parent': 'r', 'children': ['a']},
         'a': {'id': 'a', 'message': {'id': 'a', 'author': {'role': 'assistant'}, 'create_time': at + 1, 'content': {'content_type': 'text', 'parts': ['Sure.']}, 'metadata': {}}, 'parent': 'u', 'children': []}}
    return {'title': title, 'create_time': at, 'update_time': at + 1, 'mapping': m, 'current_node': 'a', 'conversation_id': cid}
gpt = bad_zip({'conversations.json': json.dumps([gpt_plain('g1', 'One', 'hi'), gpt_plain('g2', 'Two', 'yo', 1_600_000_100.0)])})
j = run(c3, gpt, uid3, 'gpt.zip', label='Imported from {name} {day}')
m3 = chats(uid3)
ok('ChatGPT: in a group of its own', j['added'] == 2 and m3[j['group']]['title'] == 'Imported from ChatGPT 2026-12-22' and m3[I._id('chatgpt', 'g1')]['parent'] == j['group'] and m3[I._id('chatgpt', 'g2')]['parent'] == j['group'], j)
first_group = j['group']
j = run(c3, gpt, uid3, 'gpt.zip')
ok('the same again: in already, said, kept for a question; no empty group made', j['state'] == 'done' and (j['added'], j['skipped'], j['known']) == (0, 2, 2) and j['kept'] is True and j['group'] is None and len(chats(uid3)) == len(m3), j)
r = c3.post('/api/askcat/import/again', json={'label': 'Imported from {name} {day}', 'day': '2026-12-24'}); j = wait_job(c3, '/api/askcat/import', ('reading',))
m3b = chats(uid3)
ok('brought again: copies, in another group; the first stay as they were', j['added'] == 2 and j['group'] != first_group and sum(1 for x in m3b.values() if x.get('parent') == j['group']) == 2 and m3b[I._id('chatgpt', 'g1')]['parent'] == first_group, j)
ok('the record still names the first', db.one("select chat from askcat_imported where user_id = ? and service = 'chatgpt' and conv = 'g1'", uid3)['chat'] == I._id('chatgpt', 'g1'))
partly = bad_zip({'conversations.json': json.dumps([gpt_plain('g1', 'One', 'hi'), gpt_plain('g3', 'Three', 'new', 1_600_000_200.0)])})
j = run(c3, partly, uid3, 'gpt2.zip')
ok('partly in: the new one in a new group, the other said', (j['added'], j['known']) == (1, 1) and chats(uid3)[I._id('chatgpt', 'g3')]['parent'] == j['group'], j)
r = c3.post('/api/askcat/import/again', json={}); j = wait_job(c3, '/api/askcat/import', ('reading',))
ok('again: only the one that was in already', j['added'] == 1, j)
send(c3, {'k': 'trash', 'id': I._id('chatgpt', 'g3'), 'at': int(time.time() * 1000)})
j = run(c3, partly, uid3, 'gpt3.zip')
ok('one of them in the trash: in already, not made again under its id', (j['added'], j['known']) == (0, 2) and chats(uid3)[I._id('chatgpt', 'g3')].get('trashed'), j)
c3.delete('/api/askcat/import/kept')

# ---------- large: written as it's read, not held in memory ----------
big = secrets.token_bytes(int(os.environ.get("BIG_MB", "48")) << 20)
bn = store.ingest(uid, 'askcat', big, 'big.bin', type='application/octet-stream')
send(c, {'k': 'turn', 'chat': B, 'turn': {'id': 'p2', 'role': 'user', 'content': 'a big one', 'at': 3_002, 'files': [{'node': bn['id'], 'name': 'big.bin', 'type': 'application/octet-stream', 'size': len(big)}]}})
len_big = len(big); del big
tracemalloc.start()
with tempfile.TemporaryFile() as f:
    m = E.write_all(core, uid, f, True)
    size = f.tell()
peak = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
ok('48 MB of files: written piece by piece (at most a few MB held)', m['files'] == 3 and size > len_big and peak < 32 << 20, (size, peak))

# ---------- what a stopped server left ----------
left = DATA / 'askcat-import' / '9-left.part'; left.write_bytes(b'x'); os.utime(left, (time.time() - 3 * 3600,) * 2)
fresh = DATA / 'askcat-import' / '9-fresh.part'; fresh.write_bytes(b'x')
ok('left over from before: off the disk in the tidy; a fresh one stays', I.tidy(DATA) == 1 and not left.exists() and fresh.exists())
fresh.unlink()

# ---------- task 57: tools named for people, in the export's language: never a raw tool name ----------
ok('an app call: the app and the kind ("pdfcat · 변경 · 실패"); its own Korean name where it has one', E.call_words({'app': 'pdfcat', 'tool': 'pdfcat_annotate', 'kind': 'change', 'ok': False}, 'ko') == 'pdfcat · 변경 · 실패'
   and E.call_words({'app': 'pdfcat', 'tool': 'pdfcat_annotate', 'kind': 'change', 'ok': True, 'label': {'ko': '형광펜'}}, 'ko') == 'pdfcat · 형광펜 (변경)'
   and E.call_words({'app': 'bibcat', 'tool': 'bibcat_find', 'kind': 'read'}, 'en') == 'bibcat · read' and E.call_words({'tool': 'x'}, 'en') is None)
ok('a workspace step in words: no "list_files"', E.step_words({'k': 'list_files', 'what': ''}, 'ko') == '파일 목록을 봄' and E.step_words({'k': 'run', 'what': 'ls', 'state': 'failed'}, 'en') == 'Ran: `ls` (failed)')
md_ = E.markdown({'title': 'T', 'turns': [{'role': 'assistant', 'content': '답', 'at': 1, 'calls': [{'app': 'pdfcat', 'tool': 'pdfcat_list_files', 'kind': 'read', 'ok': True}],
                                           'work': {'steps': [{'k': 'list_files', 'what': ''}]}}]}, {}, 'ko')
ok('... in the chat\'s Markdown', '- pdfcat · 읽기' in md_ and '- 파일 목록을 봄' in md_ and 'list_files' not in md_ and 'list files' not in md_, md_)

# (next-40-context: a call's arguments' shape kept with the answer, never in an export)
shaped = {'role': 'assistant', 'content': '답', 'at': 1, 'calls': [{'app': 'bibcat', 'tool': 'bibcat_find', 'kind': 'read', 'ok': True, 'n': 0, 'alen': 17, 'ahash': 'abcdef012345'}]}
out_ = json.dumps(E._turn(shaped, None)) + E.markdown({'title': 'T', 'turns': [shaped]}, {}, 'en')
ok("a call's alen and ahash: not in the export's chat, nor its Markdown", 'alen' not in out_ and 'ahash' not in out_ and 'abcdef012345' not in out_ and 'bibcat · ' in out_, out_)

print(f'test_export: {N[0]} checks passed')
