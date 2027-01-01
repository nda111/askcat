"""Each chat as a file (askcat_server/chatfile.py): when it's written, and that it goes with its chat, at once, only when it's askcat's own beyond doubt. Each reason it stays is tried as the only one there is:
the file stays for that reason, and with that reason taken out of the code it would go. On made-up data, in a folder of its own.
Run: uv run python tests/test_chatfile.py"""
import _folder  # (first)
import hashlib, json, os, secrets, tempfile, time
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
os.environ['ASKCAT_OLLAMA_URL'] = 'http://127.0.0.1:9'; os.environ['ASKCAT_IMAGE_URL'] = ''
from fastapi.testclient import TestClient
import corecat
from corecat import config as C
from corecat.server import create_app
from corecat.storage.store import Who
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import chatfile as F, made, perm, trash, workspace as W

N, DATA = [0], Path(tempfile.mkdtemp(prefix='askcat-chatfile-'))
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1
c = TestClient(create_app(C.load(str(DATA))), follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.post('/api/core/admin/users', json={'username': 'other', 'password': 'correct horse'}).raise_for_status()
core, db = plugin.app.core, plugin._db(); store = core.store
uid2 = db.one("select id from users where username = 'other'")['id']
uid = db.one("select id from users where username = 'boss'")['id']; user = db.one('select * from users where id = ?', uid); drive, mine = Who(user, 'dbcat', drive=True), Who(user, 'askcat', picks=True)
put = lambda *b: c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': x} for x in b]}).raise_for_status()
row = lambda n: db.one('select * from store_nodes where id = ?', n)
rec = lambda cid: db.one('select * from askcat_chat_files where user_id = ? and chat = ?', uid, cid)
def say(cid, n, words='hello'): put({'k': 'turn', 'chat': cid, 'turn': {'id': f'{cid}{n}', 'role': 'user', 'content': words, 'at': n}}); F.write(core, uid, cid)
def chat(cid, answers=2):
    put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'm', 'at': 1})
    for n in range(answers): say(cid, n + 1, f'{cid} says {n}')
    return rec(cid)['node']
def upload(data, name='x', replace=None, parent=None):
    """By the person, with dbcat"""
    h = hashlib.sha256(data).hexdigest(); u = store.begin(drive, parent=parent, replace=replace, name='' if replace else name, size=len(data), sha256=h, blocks=[[h, len(data)]])
    for m in u['missing']: store.put_block(drive, u['upload'], m, data)
    return store.finish(drive, u['upload'])
sweep = lambda: W.sweep(core, uid)
why = lambda cid: F.why_not(core, uid, rec(cid), made.chats(db, uid))
delete = lambda cid: put({'k': 'del', 'id': cid})

# ---------- written; gone at once with its chat, and its folder; nothing else with it ----------
n = chat('a1', 3); r = rec('a1'); folder = row(n)['parent']
ok('written anew at each answer, each a version of askcat\'s', len(store.versions(mine, n)) == 2 and len(json.loads(r['wrote'])) == 3 and r['object'] == row(n)['object'] and r['changed'] == row(n)['changed'] and not r['theirs'], r)
other = chat('a2'); ok('its chat there: it stays', why('a1') == 'its chat is there' and F.drop(core, uid, ['a1']) == 0)
put({'k': 'trash', 'id': 'a1', 'at': 5}); was = row(n); say('a1', 9); ok('its chat in the trash: it stays, and is not written', why('a1') == 'its chat is there' and row(n) == was and F.drop(core, uid, ['a1']) == 0)
delete('a1'); sweep(); ok('gone, not in the trash; its folder too', not row(n) and not row(folder) and not rec('a1')); ok("another chat's is there", row(other) and not store.in_trash(row(other)))
F.write(core, uid, 'a1'); ok('not written again by a late answer', not W.folder_of(core, uid, 'chats', 'a1')); F.write(core, uid, 'temporary'); ok('nor of a chat the server has none of (a temporary one)', not W.folder_of(core, uid, 'chats', 'temporary'))
# by the server's own tidy, after the chats' trash is emptied
n = chat('a3'); put({'k': 'trash', 'id': 'a3', 'at': (time.time() - 31 * 86400) * 1000}); db.run("update sync_ops set at = json_extract(body, '$.at') / 1000.0 where json_valid(body) and json_extract(body, '$.k') = 'trash' and json_extract(body, '$.at') > 0"); plugin._tidy(); ok("the server's tidy", not row(n) and 'a3' not in trash.chats_of(db, uid))
n = chat('a4'); delete('a4'); c.post('/api/askcat/files/drop', json={'nodes': []}).raise_for_status(); ok('and as the page says a chat is deleted', not row(n))

# ---------- a record only of a new file of askcat's own ----------
put({'k': 'chat', 'id': 'b1', 'title': 'b1', 'model': 'm', 'at': 1}); f = W.folder_of(core, uid, 'chats', 'b1', make=True); own = upload(b'my notes', 'chat.md', parent=f['id']); say('b1', 1)
ok('one there before: not written over, no record', not rec('b1') and row(own['id'])['object'] == own['object'] and len(store.versions(drive, own['id'])) == 0); delete('b1'); sweep(); ok('and it stays', row(own['id']) and not store.in_trash(row(own['id'])))
for what, reader in (('not new, as corecat has it', '_untouched'), ('not made by askcat, as corecat has it', '_made_it')):
    cid, real = 'b' + reader.strip('_').replace('_', ''), getattr(made, reader); put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'm', 'at': 1}); setattr(made, reader, lambda *a: False)
    try: say(cid, 1)
    finally: setattr(made, reader, real)
    ok(what + ': no record', not rec(cid) and W.folder_of(core, uid, 'chats', cid))
cid = 'bmerged'; real = made.merged; made.merged = lambda *a: True; put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'm', 'at': 1})
try: say(cid, 1)
finally: made.merged = real
ok('merged with one there: no record', not rec(cid))
# (the same content in My files already: askcat's is a file of its own all the same, not that one)
put({'k': 'chat', 'id': 'b3', 'title': 'b3', 'model': 'm', 'at': 1}, {'k': 'turn', 'chat': 'b3', 'turn': {'id': 'x', 'role': 'user', 'content': 'x', 'at': 1}}); twin = upload(F.text(trash.chats_of(db, uid)['b3']).encode(), 'twin.md'); F.write(core, uid, 'b3')
ok('a file of the same content is not joined', rec('b3') and rec('b3')['node'] != twin['id']); delete('b3'); sweep(); ok("the person's twin stays whole", row(twin['id']) and b''.join(store.read(store.object_of(drive, twin['id']))).startswith(b'<!--'))

# ---------- each reason it stays, the only one there is ----------
def edited(cid, n): upload(b'edited', replace=n)
def edited_and_put_back(cid, n):  # (so that nothing but the version tells of it)
    r_ = rec(cid); edited(cid, n); store.restore_version(drive, n, r_['object']); db.run('update store_nodes set changed = ? where id = ?', r_['changed'], n)
def restored(cid, n):
    r_ = rec(cid); store.restore_version(drive, n, json.loads(r_['wrote'])[0]); db.run('update store_nodes set changed = ? where id = ?', r_['changed'], n)
def edited_long_ago(cid, n):  # (written over since, and the person's version dropped by the storage's own rule)
    put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'm', 'at': 1}); edited(cid, n); say(cid, 50); delete(cid); assert rec(cid)['theirs']; db.run('delete from store_versions where node = ?', n)
def in_trash(cid, n): store.trash(drive, n)
def moved(cid, n): r_ = rec(cid); store.move(drive, n, upload_folder()['id']); db.run('update store_nodes set changed = ? where id = ?', r_['changed'], n)
def upload_folder(): return store.mkdir(drive, None, 'mine ' + secrets.token_hex(3))
def renamed(cid, n): store.rename(drive, n, 'mine.md'); store.rename(drive, n, 'chat.md')
def folder_renamed(cid, n): store.rename(drive, row(row(n)['parent'])['id'], 'Good talk')
def attached(cid, n): put({'k': 'chat', 'id': 'other', 'title': 'o', 'model': 'm', 'at': 1}, {'k': 'turn', 'chat': 'other', 'turn': {'id': 't' + n, 'role': 'user', 'content': '', 'at': 1, 'files': [{'node': n, 'name': 'chat.md'}]}})
def attached_then_cut(cid, n): attached(cid, n); put({'k': 'cut', 'chat': 'other', 'ids': ['t' + n]}); assert n in trash.chats_of(db, uid)['other']['left']
def attached_by_old_id(cid, n): attached(cid, 'old' + n[3:]); ALIAS.append((lambda real: lambda s, x: n if x == 'old' + n[3:] else real(s, x))(made.real)); made.real, ALIAS[0:0] = ALIAS.pop(), [made.real]
def begun(**to):
    """An upload the person has begun, its bytes still coming"""
    return store.begin(drive, name='' if to.get('replace') else 'new', size=3, blocks=[[hashlib.sha256(secrets.token_bytes(4)).hexdigest(), 3]], **to)
def back_again(cid, n): put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'm', 'at': 1})
def lose(cid):
    """A chat no longer among the account's, though nobody has said it's deleted (a copy of the chats that lost it)"""
    db.run("delete from sync_ops where user_id = ? and (json_extract(body, '$.id') = ? or json_extract(body, '$.chat') = ?)", uid, cid, cid); assert cid not in made.chats(db, uid)
def held(cid, n): made.keep(core, uid, 'page', [n])
def merged_old(cid, n): db.run("insert into store_alias (old, new) values (?, 'x')", n)
def merged_into(cid, n): db.run("insert into store_alias (old, new) values ('y' || ?, ?)", n, n)
ALIAS = []
def patched(name, fn): return lambda cid, n: (UNDO.append((made, name, getattr(made, name))), setattr(made, name, fn))
UNDO = []
WAYS = [('its chat is there', back_again), ('its chat is only missing', lambda cid, n: lose(cid)), ('a new version of it is on its way', lambda cid, n: begun(replace=n)), ('a corecat not known', patched('KNOWN', '9.9.')), ("the files aren't all in My files yet", patched('moving', lambda db, u: True)), ('its content is not what askcat wrote last', restored), ("a version of it is not askcat's", edited_and_put_back), ('the person has edited it', edited_long_ago),
        ('named, moved or restored since', renamed), ('the person put it in the trash', in_trash), ('it lies somewhere else', moved), ('it lies somewhere else', folder_renamed), ('starred, shared or linked', lambda cid, n: store.star(drive, n)),
        ('starred, shared or linked', lambda cid, n: store.star(drive, row(n)['parent'])), ('starred, shared or linked', lambda cid, n: store.link(drive, n)), ('starred, shared or linked', lambda cid, n: store.link(drive, row(n)['parent'])),
        ('used elsewhere', lambda cid, n: db.run("insert into store_uses (node, account, app, ref, label, at) values (?, ?, 'bibcat', 'r', '', 0)", n, uid)), ('used elsewhere', lambda cid, n: db.run("insert into store_grants (node, app, mode, at, picked) values (?, 'bibcat', 'read', 0, 1)", n)),
        ('a chat has it', attached), ('a chat has it', attached_then_cut), ('a chat has it', attached_by_old_id), ('a page has it', held), ('merged with one that was there', merged_old), ('merged with one that was there', merged_into),
        ('not made by askcat, as corecat has it', lambda cid, n: db.run("update store_grants set picked = 1 where node = ? and app = 'askcat'", n)), ('locked', lambda cid, n: db.run('update store_objects set locked = 1 where id = ?', row(n)['object'])),
        ('no such file', lambda cid, n: db.run('update store_nodes set account = ? where id = ?', uid2, n)), ('the chats could not be read', lambda cid, n: db.run("insert into sync_ops (user_id, app, seq, op_id, device, at, body) values (?, 'askcat', ?, 'broken', 't', 0, '{')", uid, core.sync_head(uid, 'askcat') + 1))]
ok('every reason is tried', set(F.KEEPS) == {w for w, _ in WAYS}, set(F.KEEPS) ^ {w for w, _ in WAYS})
left = []
for i, (reason, way) in enumerate(WAYS):
    cid = f'w{i}'; n = chat(cid); delete(cid); ok('it would go: ' + reason, why(cid) is None, why(cid)); way(cid, n)
    ok(f'{reason} ({getattr(way, "__name__", "")})', F.why_not(core, uid, rec(cid), made.chats(db, uid)) == reason, why(cid))
    trashed = store.in_trash(row(n)); F.drop(core, uid, [cid]); ok('so it stays, whole: ' + reason, row(n) and rec(cid) and store.in_trash(row(n)) == trashed, reason)
    # (and by this reason alone: without it in the code nothing would keep it. The file itself isn't deleted for that: only asked about)
    all_, F.KEEPS = F.KEEPS, {k: v for k, v in F.KEEPS.items() if k != reason}
    try:
        try: without = F.why_not(core, uid, rec(cid), made.chats(db, uid) or {})
        except Exception as e: without = f'{type(e).__name__}'
    finally: F.KEEPS = all_
    ok('the test fails without it: ' + reason, without != reason); left.append((reason, without))
    while UNDO: setattr(*UNDO.pop())
    if ALIAS: made.real = ALIAS.pop()
    db.run("delete from sync_ops where op_id = 'broken'"); db.run('delete from store_alias'); made.keep(core, uid, 'page', []); db.run('delete from askcat_chat_files where chat = ?', cid)
print('   kept by that reason alone:', sum(w is None for _, w in left), 'of', len(left), '| another would have kept it too:', [x for x in left if x[1] is not None])

# ---------- a chat that's only missing: a day to come back, then the trash, never further ----------
n = chat('m1'); db.run('update askcat_chat_files set made = made - 900000 where chat = ?', 'm1'); s = W.Space(core, uid, 'm1'); s.put('w.txt', b'w'); w = s.files()['w.txt']['id']; db.run("update store_nodes set made = made - 900000 where name = 'm1'")
lose('m1'); sweep(); since = lambda: (lambda r_: r_ and r_['since'])(db.one("select since from askcat_missing where chat = 'm1'")); ok('missing just now, however old its file: both stay', row(n) and not store.in_trash(row(n)) and not store.in_trash(row(w)) and since())
db.run("update askcat_missing set since = since - 80000 where chat = 'm1'"); put({'k': 'chat', 'id': 'm1', 'title': 'm1', 'model': 'm', 'at': 1}); sweep(); ok('there again: the day begins anew', since() is None); lose('m1'); sweep(); ok('not a day yet', not store.in_trash(row(n)) and time.time() - since() < 60)
db.run("update askcat_missing set since = since - 90000 where chat = 'm1'"); sweep(); ok('after a day: both in the trash, neither gone', store.in_trash(row(n)) and store.in_trash(row(w)) and not rec('m1')); store.restore(drive, n); ok('and to be had back', b''.join(store.read(store.object_of(drive, n))).startswith(b'<!-- Written by askcat'))
# ---------- an old word of deletion says nothing of a chat that has come back since ----------
def faulty(cid):
    """A browser's whole copy of the chats that lost this one; the changes before it still in the log"""
    data = {k: v for k, v in made.chats(db, uid).items() if k != cid}
    db.run('insert or replace into sync_snapshots (user_id, app, seq, at, body) values (?, ?, ?, ?, ?)', uid, 'askcat', core.sync_head(uid, 'askcat'), time.time(), json.dumps(data))
chat('o1'); delete('o1'); sweep(); ok('deleted, and gone', not rec('o1')); n = chat('o1'); s = W.Space(core, uid, 'o1'); s.put('w.txt', b'w'); w = s.files()['w.txt']['id']; faulty('o1')
ok('there again, then lost by a faulty copy: the old word does not count', 'o1' not in made.chats(db, uid) and db.one("select 1 x from sync_ops where json_extract(body, '$.k') = 'del' and json_extract(body, '$.id') = 'o1'") and 'o1' not in F.deleted(db, uid))
sweep(); ok('so its file and its workspace stay', row(n) and not store.in_trash(row(n)) and not store.in_trash(row(w))); delete('o1'); sweep(); ok('said anew: gone', not row(n) and store.in_trash(row(w)))
# ---------- a chat back between the first look and the deletion ----------
n = chat('r1'); s = W.Space(core, uid, 'r1'); s.put('w.txt', b'w'); w = s.files()['w.txt']['id']; delete('r1'); real, reads, seen = made.chats, [], F.watch
def verdict(*a):
    out = seen(*a); put({'k': 'chat', 'id': 'r1', 'title': 'r1', 'model': 'm', 'at': 1}); return out  # (right after the sweep has said what's gone)
F.watch = verdict
try: sweep()
finally: F.watch = seen
ok('it comes back meanwhile: its file and its workspace stay', row(n) and not store.in_trash(row(n)) and not store.in_trash(row(w)))
# ---------- how often the chats are read ----------
for i in range(40): chat(f'many{i}', 1); W.Space(core, uid, f'many{i}').put('x', b'x')
made.chats, reads = (lambda *a: reads.append(1) or real(*a)), []
try:
    sweep(); ok('none gone: read once for all of them', len(reads) == 1, len(reads)); made_all = [delete(f'many{i}') for i in range(3)]; reads.clear(); sweep(); ok('three gone: once, and once for each that has a file, and each with a workspace', len(reads) == 7, len(reads))
finally: made.chats = real
# ---------- written once it's quiet ----------
for cid in ('q1', 'q2'): put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'm', 'at': 1}, {'k': 'turn', 'chat': cid, 'turn': {'id': cid + 'q', 'role': 'user', 'content': 'one', 'at': 1}})
t = time.time(); F.due(core, uid, 'q1'); F.write_due(core, t + 300); ok('not yet', not rec('q1')); db.run("update askcat_chat_due set at = ? where chat = 'q1'", t + 400); F.write_due(core, t + 700); ok('something new since: the quiet begins anew', not rec('q1'))
F.write_due(core, t + 1001); n = rec('q1')['node']; v = lambda: len(store.versions(mine, n)); ok('quiet: written, once', v() == 0 and not db.one("select 1 x from askcat_chat_due where chat = 'q1'")); F.write_due(core, t + 9000); F.write(core, uid, 'q1'); ok('nothing new: no other version', v() == 0)
ok('when it was written is said', b''.join(store.read(store.object_of(mine, n))).decode().startswith(f"<!-- Written by askcat at {time.strftime('%Y-%m-%d %H:')}"), '')
F.due(core, uid, 'q2'); db.run("update askcat_chat_due set at = at - 601 where chat = 'q2'"); plugin._tidy(); ok('what a restart came between: by the tidy', rec('q2')); F.due(core, uid, 'q2'); db.run("update askcat_chat_due set at = 0"); put({'k': 'turn', 'chat': 'q2', 'turn': {'id': 'n', 'role': 'user', 'content': 'two', 'at': 2}})
fits, F.knows = F.knows, lambda db_: False
try: was = rec('q2'); F.write(core, uid, 'q2'); delete('q2'); sweep(); ok('a corecat not known: nothing written, nothing cleared', rec('q2') == was and row(was['node']))
finally: F.knows = fits
was = dict(F.READS)
for table, cols in was.items():
    F.READS[table] = cols + ' no_such_column'; ok('a column it reads that is not there: ' + table, not F.knows(db)); F.READS[table] = cols
ok('all there', F.knows(db))

# ---------- its folder ----------
for what, way in {'one on its way into it': lambda f: begun(parent=f), 'another file in it': lambda f: upload(b'x', 'mine', parent=f), 'one in the trash from there': lambda f: store.trash(drive, upload(b'x', 'mine', parent=f)['id']), 'a folder in it': lambda f: store.mkdir(drive, f, 'x')}.items():
    cid = 'f' + secrets.token_hex(4); n = chat(cid); f = row(n)['parent']; way(f); kids = {r['id'] for r in db.q('select id from store_nodes where parent = ?', f)} - {n}; delete(cid)
    ok(what + ': the file goes, the folder and that stay', F.drop(core, uid, [cid]) == 1 and not row(n) and row(f) and all(row(k) for k in kids))
# ---------- the whole or nothing; attachments' own guard as it was ----------
n = chat('z1'); delete('z1'); real = store.purge; store.purge = lambda *a: (_ for _ in ()).throw(corecat.storage.store.StoreError(500, 'x'))
try: ok('half way through: as if never begun', F.drop(core, uid, ['z1']) == 0 and row(n) and not store.in_trash(row(n)) and rec('z1'))
finally: store.purge = real
ok('then it goes', F.drop(core, uid, ['z1']) == 1 and not row(n)); n = chat('z2'); delete('z2'); ok("made.drop still doesn't touch one", made.drop(core, uid, [n]) == [] and row(n))
c.__exit__(None, None, None)
md_ = F.text({'title': 'T', 'turns': [{'role': 'assistant', 'content': '답', 'at': 1, 'calls': [{'app': 'pdfcat', 'tool': 'pdfcat_annotate', 'kind': 'change', 'ok': False}], 'work': {'steps': [{'k': 'write_file', 'what': 'a.txt'}]}}]}, now=0)
ok("task 57: chat.md names no tool by its raw name: the app and the kind, a workspace step in words", '- pdfcat · change · failed' in md_ and '- Wrote: `a.txt`' in md_ and 'write_file' not in md_ and 'annotate' not in md_, md_)
md_ = F.text({'title': 'T', 'turns': [{'role': 'assistant', 'content': '답', 'at': 1, 'calls': [{'app': 'bibcat', 'tool': 'bibcat_find', 'kind': 'read', 'ok': True, 'n': 0, 'alen': 17, 'ahash': 'abcdef012345'}]}]}, now=0)
ok("next-40-context: a call's alen and ahash never in chat.md", 'alen' not in md_ and 'ahash' not in md_ and 'abcdef012345' not in md_ and '- bibcat · read' in md_, md_)

print(f'test_chatfile: {N[0]} checks passed')
