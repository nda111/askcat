"""askcat's files in My files (1.0.0-dev.21: made.py), on a real corecat server with made-up files: a server as 1.0.0-dev.20 left it, then started with this askcat, so corecat moves the files as
it does on a person's own. Above all: no file of the person's, or that another app uses, is ever deleted, whatever a chat or the page says of it.
Run: uv run python tests/test_files.py"""
import _folder  # (first)
import io
import os
import pathlib
import secrets
import sys
import tempfile
import time

os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
from corecat import config as C
from corecat.server import create_app
from corecat.storage.store import Store, StoreError, Who
from starlette.testclient import TestClient

from askcat_server import attach, made, plugin, trash
from PIL import Image
from simple_pdf import pdf

DATA, PASSWORD = pathlib.Path(tempfile.mkdtemp(prefix='askcat-files-')), 'correct horse battery'
STEPS = list(plugin.app.steps)
checks = 0


def check(ok, what):
    global checks
    checks += 1
    if not ok:
        print('FAIL', what, flush=True)
        sys.exit(1)


def start(dev20=False):
    """The server on DATA; `dev20`: as that askcat had it (a space of its own, its tables)"""
    plugin.app.picks, plugin.app.steps[:] = not dev20, STEPS[:STEPS.index(made.before_the_move)] if dev20 else STEPS
    c = TestClient(create_app(C.load(str(DATA))), follow_redirects=False, client=('127.0.0.1', 50000))
    c.__enter__()
    return c


def stop(c):
    c.__exit__(None, None, None)  # (its database isn't closed under it: corecat's thread for small pictures may be at it. The next server opens it anew)


def until(ok, what, most=15):
    end = time.time() + most
    while not ok():
        if time.time() > end:
            check(False, f'in time: {what}')
        time.sleep(0.02)


def login(c, name):
    x = TestClient(c.app, follow_redirects=False, client=('127.0.0.1', 50001))
    x.post('/api/core/login', json={'username': name, 'password': PASSWORD}).raise_for_status()
    return x


core = lambda: plugin.app.core
db = lambda: core().db
store = lambda: core().store
uid_of = lambda name: db().one('select id from users where username = ?', name)['id']
user = lambda uid: db().one('select * from users where id = ?', uid)
askcat = lambda uid: Who(user(uid), 'askcat', picks=plugin.app.picks)
person = lambda uid: Who(user(uid), 'dbcat', drive=True)     # (the person's own hand, as dbcat has it)
bibcat = lambda uid: Who(user(uid), 'bibcat', picks=True)
row = lambda n: db().one('select * from store_nodes where id = ?', n)
there = lambda n: bool(row(n))
noted = lambda n: db().one('select * from askcat_files where node = ?', n)
merged_to = lambda n: store()._real(n)
content = lambda uid, n: b''.join(store().read(dict(store().object_of(person(uid), n))))
where = lambda n: '/'.join(p['name'] for p in store().path(store().node(n))[:-1][::-1])


def backdate():  # (each trash as if it came when it says: the trash goes by when a change came)
    db().run("update sync_ops set at = json_extract(body, '$.at') / 1000.0 where json_valid(body) and json_extract(body, '$.k') = 'trash' and json_extract(body, '$.at') > 0")


def ops(client, *bodies):
    client.post('/api/askcat/sync/ops', json={'device': 'x', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in bodies]}).raise_for_status()


def chat(client, cid, files, role='user', own=True, title=None):
    ops(client, {'k': 'chat', 'id': cid, 'title': title or f'Chat {cid}', 'named': True, 'model': 'm', 'at': 1},
        *({'k': 'turn', 'chat': cid, 'turn': {'id': f'{cid}-{i}', 'role': role, 'content': 'x', 'at': 2 + i, 'files': [{'node': n, 'name': f'{n}.txt', 'type': 'text/plain', 'size': 1, **({'own': True} if own else {})}]}} for i, n in enumerate(files)))


def theirs(uid, name, data=None):
    """A file the person put in My files themselves"""
    root = store().root(uid, 'files')['id']
    oid = store().ingest(uid, 'tabcat', data or f'theirs {name}'.encode(), name)['id']  # (made by way of an app's space, then moved and let go of, so only the person has it)
    store().move(person(uid), oid, root, 'rename')
    db().run("delete from store_grants where node = ?", oid)
    return oid


put = lambda uid, name, data=None, **k: store().ingest(uid, 'askcat', data if data is not None else f'askcat made {name}'.encode(), name, **k)['id']

# ---------- as 1.0.0-dev.20 left it ----------
c = start(dev20=True)
c.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}).raise_for_status()
for who in ('ann', 'cy'):
    c.post('/api/core/admin/users', json={'username': who, 'password': PASSWORD}).raise_for_status()
ann, cy = login(c, 'ann'), login(c, 'cy')
B, A, C_ = uid_of('boss'), uid_of('ann'), uid_of('cy')
check(not plugin.app.picks and not db().q('pragma table_info(store_nodes)') == [], 'a server as dev.20 had it')
own, pic = put(B, 'own.txt'), put(B, 'pic.png', folder=('Images',))
space = store().root(B, 'apps/askcat')['id']
# hole B: the person's files brought into askcat's space with dbcat: moved, copied; a chat even says they're askcat's own
moved_in, photo = theirs(B, 'letter.txt'), theirs(B, 'photo.txt')
copied_in = store().copy(person(B), photo, space)['id']
store().move(person(B), moved_in, space)
silent, renamed, newer, binned, bib, starred = (put(B, f'{n}.txt') for n in ('silent', 'renamed', 'newer', 'binned', 'bib', 'starred'))
mine_too = theirs(B, 'report.txt', b'the same report')
same = put(B, 'report copy.txt', b'the same report')
locked = put(B, 'locked.bin', b'sealed bytes', locked=True, about='x')
store().rename(person(B), renamed, 'holiday.txt')
store().ingest(B, 'askcat', b'written anew', 'newer.txt', replace=newer)
store().trash(person(B), binned)
store().grant(person(B), bib, 'bibcat', 'read')
store().star(person(B), starred, True) if hasattr(store(), 'star') else db().run('insert into store_stars (account, node, at) values (?, ?, ?)', B, starred, time.time())
chat(c, 'old', [own, moved_in, copied_in, renamed, newer, binned, bib, starred, same, locked])
chat(c, 'drawn', [pic], role='assistant')
# (dev.20's own notes: one that's right, one whose file the person named since)
ok20, bad20 = put(B, 'noted.txt'), put(B, 'noted too.txt')
for n in (ok20, bad20):
    db().run("insert into askcat_files (user_id, node, sha256, why, chat, temp, seen, made) values (?, ?, (select sha256 from store_objects o join store_nodes n on n.object = o.id where n.id = ?), 'attachment', 'old20', 0, ?, ?)", B, n, n, time.time(), time.time())
store().rename(person(B), bad20, 'mine now.txt')
chat(c, 'old20', [ok20, bad20])
ann_own = put(A, 'anns.txt')
chat(ann, 'ac', [ann_own])
# an account whose chats can't all be read: what they have isn't known
half = put(C_, 'half.txt')
chat(cy, 'cc', [half])
spoil = lambda uid: db().run("insert into sync_ops (user_id, app, seq, op_id, device, at, body) values (?, 'askcat', ?, ?, 'x', 0, '{not json')", uid, core().sync_head(uid, 'askcat') + 1, secrets.token_hex(8))
spoil(C_)
before = {n: content(B, n) for n in (own, pic, moved_in, copied_in, silent, renamed, newer, bib, starred, same, mine_too, ok20, bad20)}
stop(c)

# ---------- started with this askcat: moved; but the move fails for one of the two accounts ----------
real_gather = Store._gather


def fails_for_ann(self, uid, apps, done):
    if uid == A:
        raise RuntimeError('the disk went away')
    return real_gather(self, uid, apps, done)


Store._gather = fails_for_ann
real_settle, settled = made.settle, []
made.settle = lambda core_, uid: (settled.append(uid), real_settle(core_, uid))[1]
c = start()
Store._gather = real_gather
ann = login(c, 'ann')
c.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD}).raise_for_status()
until(lambda: {A, B} <= set(settled), 'its start-up jobs')
check(row(own)['space'] == 'files' and where(own) == 'AppData/askcat/own.txt' and where(pic) == 'AppData/askcat/Images/pic.png', f'the files are in My files, under AppData/askcat ({where(own)}, {where(pic)})')
check(merged_to(same) == mine_too and not there(same) and content(B, same) == b'the same report', 'one the person had too is that one now, found by its old id')
check(all(content(B, n) == x for n, x in before.items()), 'each reads as before, by the id the chats have')
got = {n for n in before if noted(n)}
check(got == {own, pic, starred, ok20}, f"noted as askcat's own: only what is beyond doubt ({[next(k for k, v in globals().items() if v == n) for n in got]})")
check(noted(pic)['why'] == 'picture' and noted(own)['chat'] == 'old' and not noted(locked), 'with what it is and its chat; a locked one is not sure')
check(not noted(moved_in) and not noted(copied_in), "hole B: the person's files brought into askcat's old space are not askcat's")
check(not noted(half), "chats that can't be read: nothing is noted for that account")
# the other account: nothing moved, so nothing deleted nor settled
check(row(ann_own)['space'] == 'apps/askcat' and noted(ann_own) and made.moving(db(), A) and made.settle(core(), A) == ({}, []) and not db().q('select * from store_uses where account = ?', A), "the account whose move failed: as it was, nothing told of it")
ops(ann, {'k': 'del', 'id': 'ac'})
check(ann.post('/api/askcat/files/drop', json={'nodes': [ann_own], 'chats': ['ac']}).json() == {'gone': []} and there(ann_own), 'and nothing deleted on it')
made.tidy(core(), 0)
check(there(ann_own) and noted(ann_own), 'nor by the tidy')
chat(ann, 'ac2', [ann_own])
stop(c)
backups = len(list(DATA.glob('*.before-one-drive-*')))

# ---------- started again: the rest goes on; and once more: nothing happens ----------
settled.clear()
c = start()
until(lambda: {A, B} <= set(settled), 'its start-up jobs')
check(where(ann_own) == 'AppData/askcat/anns.txt' and not made.moving(db(), A) and noted(ann_own), 'started again, the one left is moved too')
check(row(half)['space'] == 'files' and not noted(half), 'and the one whose chats cannot be read: moved, still without a note')
snap = lambda: [db().q('select * from store_nodes order by id'), db().q('select * from store_alias'), db().q('select user_id, node, sha256, why, chat, temp from askcat_files order by node'), db().q('select node, app, ref, label from store_uses order by node, ref')]
was, backups = snap(), len(list(DATA.glob('*.before-one-drive-*')))
stop(c)
settled.clear()
c = start()
until(lambda: {A, B} <= set(settled), 'its start-up jobs')
check(snap() == was and len(list(DATA.glob('*.before-one-drive-*'))) == backups, 'started once more, nothing more happens')
made.settle = real_settle
c.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD}).raise_for_status()
ann = login(c, 'ann')

# ---------- old ids, as the page asks by them ----------
base = '/api/askcat/store'
for n, name in ((own, 'own.txt'), (same, 'report.txt')):
    got, url = c.get(f'{base}/{n}').json(), c.post(f'{base}/{n}/url', json={})
    check(got['name'] == name and url.status_code == 200 and c.get(url.json()['path']).content == before[n] and c.get(f'{base}/{n}/content').content == before[n], f'by the id in the chat: what it is, its signed address, its bytes ({name})')
got = c.post('/api/askcat/files/settle')
check(got.status_code == 200 and {k: v for k, v in got.json().items() if k != 'trashed'} == {'old': {same: mine_too, copied_in: photo}, 'gone': []} and isinstance(got.json().get('trashed'), list), f'the page is told which ids are old ones, and the file now ({got.status_code} {got.text[:200]})')
check(all(store().in_trash(store().node(x)) for x in got.json()['trashed']), '... and which of its files are in the trash (each one is)')
part = attach.part_of(store(), askcat(B), same)
check('the same report' in part['text'], 'sent again by its old id')

# ---------- where they're used ----------
uses = lambda n, uid=B: sorted((u['app'], u['ref'], u['label']) for u in db().q('select * from store_uses where node = ? and account = ? and gone is null', merged_to(n), uid))
check(uses(own) == [('askcat', 'chat/old', 'Chat old')] and uses(same) == [('askcat', 'chat/old', 'Chat old')] and uses(silent) == [], f'each chat that uses a file is told, by its name ({uses(own)})')
ops(c, {'k': 'chat', 'id': 'old', 'title': 'Letters', 'named': True, 'model': 'm', 'at': 1})
shelf = theirs(B, 'never picked.txt')
chat(c, 'named', [shelf], own=False)
made.settle(core(), B)
check(uses(own) == [('askcat', 'chat/old', 'Letters')] and uses(shelf) == [] and not store().may(askcat(B), row(shelf)), 'named anew: so there; a file a chat only names, that askcat was never given: not used, and not read')

# ---------- a chat deleted for good: what goes, and all that stays ----------
n_ = iter(range(1, 999))


def made_one(name=None, uid=B, why='attachment', temp=False, **k):
    name = name or f'new {next(n_)}.txt'
    node = put(uid, name, **k)
    check(made.note(core(), uid, node, why, temp=temp), f'a file just made is noted ({name})')
    return node


def deleted(files, cid=None, uid=B, client=None, say=None):
    """A chat with these files, deleted for good: which of them went"""
    cid, client = cid or f'd{next(n_)}', client or c
    chat(client, cid, files)
    made.settle(core(), uid)
    ops(client, {'k': 'del', 'id': cid})
    return client.post('/api/askcat/files/drop', json={'nodes': say or files, 'chats': [cid]}).json()['gone']


ours = made_one()
check(where(ours).startswith('AppData/askcat/') and deleted([ours]) == [ours] and not there(ours) and not noted(ours) and not db().q('select 1 from store_uses where node = ?', ours), "askcat's own, nobody else's: gone, with its note and its use")
check(deleted([own, pic], 'again') == [], 'one another chat still has: stays')
ops(c, {'k': 'del', 'id': 'again'}, {'k': 'del', 'id': 'drawn'})
check(c.post('/api/askcat/files/drop', json={'nodes': [pic], 'chats': ['drawn']}).json()['gone'] == [pic] and not there(pic), "an older one that's askcat's beyond doubt: goes with its chat too")
ops(c, {'k': 'del', 'id': 'old'}, {'k': 'del', 'id': 'old20'})
gone = c.post('/api/askcat/files/drop', json={'nodes': [own, moved_in, copied_in, renamed, newer, binned, bib, starred, same, mine_too, locked, ok20, bad20, silent], 'chats': ['old', 'old20']}).json()['gone']
check(sorted(gone) == sorted([own, ok20]), f'of all the older ones in it, only those ({len(gone)})')
check(all(there(merged_to(n)) for n in (moved_in, copied_in, renamed, newer, binned, bib, starred, same, mine_too, locked, bad20, silent)) and content(B, mine_too) == b'the same report', "every one of the person's, or not sure: still there")
check(row(binned)['trashed'] is not None and [n for n in (moved_in, photo, renamed, newer, bib, starred, mine_too, locked, bad20, silent) if store().in_trash(row(n))] == [], 'and none put in the trash')


def another(node, what):
    ops(c, {'k': 'chat', 'id': f'br-{node}', 'title': 'b', 'model': 'm', 'at': 1}, {'k': 'turn', 'chat': f'br-{node}', 'turn': {'id': f'q-{node}', 'role': 'user', 'content': 'x', 'at': 2, 'files': [{'node': node, 'name': 'x', 'type': 'text/plain', 'size': 1, **({'own': True} if what == 'cut' else {})}]}},
        *([{'k': 'cut', 'chat': f'br-{node}', 'ids': [f'q-{node}']}] if what.startswith('cut') else []))


def lock_it(node):  # (a file locked with the vault has no hash: its note can't say it's the same)
    db().run('update store_objects set sha256 = null, locked = 1 where id = ?', row(node)['object'])
    db().run('update askcat_files set sha256 = null where node = ?', node)


folder = lambda name: store().mkdir(person(B), name)['id'] if hasattr(store(), 'mkdir') else store()._folder(store().root(B, 'files'), name)['id']
run = lambda sql, *a: db().run(sql, *a)
CASES = {
    'a branch has it too': lambda n: another(n, 'branch'),
    'a turn cut from another chat, that can be undone': lambda n: another(n, 'cut'),
    'a turn cut where it was picked from AppData': lambda n: another(n, 'cut, picked'),
    'waiting in a message box': lambda n: c.post('/api/askcat/files/held', json={'page': 'p1', 'nodes': [n]}).raise_for_status(),
    'a temporary chat has it': lambda n: run('update askcat_files set temp = 1 where node = ?', n),
    'bibcat uses it': lambda n: store().use(bibcat(B), n, 'ref-1', 'A paper'),
    'bibcat only picked it': lambda n: store().pick(bibcat(B), n),
    'handed to pdfcat': lambda n: store().grant(person(B), n, 'pdfcat', 'write'),
    'named by the person': lambda n: store().rename(person(B), n, f'mine {n}.txt'),
    'moved within askcat\'s folder': lambda n: store().move(person(B), n, store()._folder(store().appdata(B, 'askcat'), 'Kept')['id']),
    'moved out of it': lambda n: store().move(person(B), n, store().root(B, 'files')['id']),
    'written anew': lambda n: store().ingest(B, 'askcat', f'anew {n}'.encode(), 'x', replace=n),
    'starred': lambda n: run('insert into store_stars (account, node, at) values (?, ?, ?)', B, n, time.time()),
    'shared': lambda n: run("insert into store_shares (node, user_id, role, at) values (?, ?, 'viewer', ?)", n, A, time.time()),
    'a link to it': lambda n: run('insert into store_links (id, token, node, account, at) values (?, ?, ?, ?, ?)', secrets.token_hex(4), secrets.token_hex(8), n, B, time.time()),
    'locked: what is in it is not known': lock_it,
    'no note of it': lambda n: run('delete from askcat_files where node = ?', n),
    'found there, not made (picked)': lambda n: run("update store_grants set picked = 1 where node = ? and app = 'askcat'", n),
    'given to askcat only later': lambda n: run("update store_grants set at = at + 3600 where node = ? and app = 'askcat'", n),
}
# (askcat's own reason for each, before corecat is asked, which has a say of its own)
WHY = {'a branch': 'another chat has it', 'a turn cut': 'another chat has it', 'waiting': 'a page has it', 'a temporary': 'a temporary chat has it', 'bibcat': 'used elsewhere', 'handed': 'used elsewhere', 'named': 'named, moved or written anew by the person', 'moved': 'named, moved or written anew by the person',
       'written': 'named, moved or written anew by the person', 'starred': 'starred, shared or linked', 'shared': 'starred, shared or linked', 'a link': 'starred, shared or linked', 'locked': 'its content is another, or not known', 'no note': 'no note of it',
       'found there': 'not made by askcat, as corecat has it', 'given to': 'not made by askcat, as corecat has it'}
reason = lambda n, temp=False: made.why_not(core(), B, n, made.chats(db(), B), temp)
check(reason(made_one()) is None, "askcat's own, in no chat any more: nothing against it")
for what, do in CASES.items():
    node = made_one()
    do(node)
    said = reason(node)
    # (a new version is told by its content first: both are said of it)
    check(said == next(v for k, v in WHY.items() if what.startswith(k)) or (what == 'written anew' and said == 'its content is another, or not known'), f'why it stays: {what} ({said})')
    data = content(B, node) if 'locked' not in what else None
    check(deleted([node]) == [] and there(node) and not store().in_trash(row(node)) and (data is None or content(B, node) == data), f'stays, untouched: {what}')
# a folder it's in, shared or handed over
apart = made_one(folder=('Images',))
run("insert into store_shares (node, user_id, role, at) values (?, ?, 'viewer', ?)", row(apart)['parent'], A, time.time())
check(reason(apart) == 'starred, shared or linked' and deleted([apart]) == [] and there(apart), "stays: its folder is shared")
run('delete from store_shares where node = ?', row(apart)['parent'])
check(deleted([apart]) == [apart], 'in Images as askcat made it: goes')

# a folder named or moved by the person: its files don't tell of that themselves
apps = store().appdata(B, 'askcat')
for what, do in (('named anew', lambda f: store().rename(person(B), f, f'Trip {f[:4]}')), ('moved into one of the person\'s', lambda f: store().move(person(B), f, store()._folder(apps, 'Mine')['id'])),
                 ('named, and named back', lambda f: (store().rename(person(B), f, 'x'), store().rename(person(B), f, 'Images')))):
    node = made_one(folder=('Images',))
    at = row(node)['parent']
    check(row(at)['name'] == 'Images', 'in Images')
    do(at)
    check(reason(node) == 'it lies somewhere else' and deleted([node]) == [] and there(node) and not store().in_trash(row(node)), f'stays: its folder was {what}')
store().rename(person(B), at, 'Old images')  # (askcat makes another, its own)
for inside in (('Other',), ('Images', 'Deep')):  # (folders askcat never puts anything in, whoever made them)
    node = put(B, f'in {inside[-1]}.txt', folder=inside)
    check(not made.note(core(), B, node, 'attachment'), f'not noted in {inside}')
    run("insert into askcat_files (user_id, node, sha256, why, temp, seen, made) values (?, ?, (select sha256 from store_objects where id = ?), 'attachment', 0, 0, 0)", B, node, row(node)['object'])
    check(reason(node) == 'it lies somewhere else' and deleted([node]) == [] and there(node), f'stays: in {inside}')

# a picked file, its turn cut: still used by the chat, so still askcat's to read when Undo brings the turn back
lent = theirs(B, 'lent.txt')
check(c.post(f'{base}/{lent}/pick', json={'mode': 'read'}).status_code == 200, 'picked')
another(lent, 'picked'); made.settle(core(), B)
ops(c, {'k': 'cut', 'chat': f'br-{lent}', 'ids': [f'q-{lent}']}); made.settle(core(), B)
check(uses(lent) == [('askcat', f'chat/br-{lent}', 'b')] and store().may(askcat(B), row(lent), 'read'), 'a picked file whose turn was cut: still used, still read')
turn = {'id': f'q-{lent}', 'role': 'user', 'content': 'x', 'at': 2, 'files': [{'node': lent, 'name': 'x', 'type': 'text/plain', 'size': 1}]}
ops(c, {'k': 'uncut', 'chat': f'br-{lent}', 'turns': [turn]})
rec = trash.chats_of(db(), B)[f'br-{lent}']
check(not rec['left'] and rec['turns'] == [turn] and made.settle(core(), B) and store().may(askcat(B), row(lent), 'read') and 'theirs lent.txt' in attach.part_of(store(), askcat(B), lent)['text'], 'undone: the turn back, its file read')
check(trash.nodes_of({'x': {'left': ['n1'], 'turns': []}}) == {'n1'} and trash.files_of({'x': {'left': ['n1'], 'turns': []}}, ['x']) == set(), 'as the page writes it in a whole copy: wanted, not to be deleted')

# held by a page: till it lets go; or says no more for days
node = made_one()
hold = lambda page, *n: c.post('/api/askcat/files/held', json={'page': page, 'nodes': list(n)}).raise_for_status()
hold('p1', node); hold('p2', node); hold('p1')
check(deleted([node]) == [] and reason(node) == 'a page has it', 'one page let go of it, another has it still')
ann.post('/api/askcat/files/held', json={'page': 'p2', 'nodes': []}).raise_for_status()
check(reason(node) == 'a page has it', "another account's page has no say")
run('update askcat_held set seen = seen - ?', made.HELD_LEFT + 1)
check(deleted([node]) == [node], 'a page that said nothing for days: no more')
for bad in ({'page': '', 'nodes': []}, {'nodes': []}, {'page': 'x', 'nodes': 'y'}):
    check(c.post('/api/askcat/files/held', json=bad).status_code == 400, f'refused: {bad}')

# a picked file in a deleted chat that a page has too: askcat's right to read it stays while it does
both = theirs(B, 'both places.txt')
c.post(f'{base}/{both}/pick', json={'mode': 'read'}).raise_for_status()
chat(c, 'bp', [both], own=False); made.settle(core(), B); hold('p3', both)
ops(c, {'k': 'del', 'id': 'bp'}); made.settle(core(), B)
check(store().may(askcat(B), row(both), 'read') and uses(both), 'its chat deleted while it waits in a message box: still read')
hold('p3'); made.settle(core(), B)
check(not uses(both) and there(both), 'let go of by the page: used no more, and still the person\'s')

# a message and a newer settle while one is under way: the older doesn't undo the newer's
import threading
late_ = theirs(B, 'late.txt')
c.post(f'{base}/{late_}/pick', json={'mode': 'read'}).raise_for_status()
chat(c, 'l1', [late_], own=False); made.settle(core(), B); ops(c, {'k': 'cut', 'chat': 'l1', 'ids': ['l1-0']}, {'k': 'del', 'id': 'l1'}); hold('p6', late_)  # (in a message being sent: its page has it till the server does)
real_nodes, newer_ = trash.nodes_of, []


def between(data):
    got = real_nodes(data)
    if not newer_ and threading.current_thread() is threading.main_thread() and 'l1' not in data and list(data) == ['reads_last']:
        newer_.append(threading.Thread(target=lambda: (chat(c, 'l1b', [late_], own=False), hold('p6'), made.settle(core(), B))))
        newer_[0].start(); newer_[0].join(1)
    return got


chat(c, 'reads_last', []); trash.nodes_of = between
made.settle(core(), B)
trash.nodes_of = real_nodes
check(len(newer_) == 1, 'a newer one came meanwhile'); newer_[0].join(10)
check(uses(late_) == [('askcat', 'chat/l1b', 'Chat l1b')] and store().may(askcat(B), row(late_), 'read'), 'an older settle undoes nothing of a newer one')

# settle, drop and the tidy at once, from threads of their own: none waits for another for good
many, errs = [made_one() for _ in range(6)], []
def at_once(what):
    try: what()
    except Exception as e: errs.append(repr(e))
jobs = [threading.Thread(target=at_once, args=(w,), daemon=True) for w in (*[lambda: made.settle(core(), B)] * 4, *[lambda n=n: made.drop(core(), B, [n]) for n in many], lambda: made.tidy(core(), 3600), lambda: trash.empty(core()), lambda: chat(c, 'busy', []))]
[j.start() for j in jobs]; [j.join(20) for j in jobs]
check(not errs and not any(j.is_alive() for j in jobs) and not any(there(n) for n in many), f'all at once: each done ({errs})')

# a file gone by another way: the page is told
chat(c, 'lostfile', [node])
check(c.post('/api/askcat/files/settle').json()['gone'].count(node) == 1, 'a chat whose file is gone is told of it')

# chats that can't be read: what they have isn't known, so nothing is deleted, and no use let go of
node = made_one()
chat(c, 'reads', [own_one := made_one()]); made.settle(core(), B)
chat(c, 'due', [made_one()]); ops(c, {'k': 'trash', 'id': 'due', 'at': int((time.time() - 86400) * 1000)})
for how in ('an op', 'the whole copy', 'a turn'):
    mark, copy = db().one("select max(rowid) m from sync_ops")['m'], db().q("select * from sync_snapshots where user_id = ? and app = 'askcat'", B)
    if how == 'an op': spoil(B)
    elif how == 'a turn': run("insert into sync_ops (user_id, app, seq, op_id, device, at, body) values (?, 'askcat', ?, 'badturn', 'x', 0, ?)", B, core().sync_head(B, 'askcat') + 1, '{"k":"turn","chat":"reads","turn":{"id":"z","files":7}}')
    else:
        cols = {'user_id': B, 'app': 'askcat', 'seq': 0, 'body': '{"reads": {"turns": [', 'at': 0, 'updated_at': 0, 'changed_at': 0, 'made': 0}
        names = [r for r in db().q('pragma table_info(sync_snapshots)') if r['name'] in cols]
        run(f"insert or replace into sync_snapshots ({', '.join(r['name'] for r in names)}) values ({', '.join('?' * len(names))})", *(cols[r['name']] for r in names))
    check(reason(node) == 'the chats could not be read' and made.drop(core(), B, [node]) == [] and there(node), f'{how} unreadable: nothing is deleted')
    check(made.settle(core(), B) == ({}, []) and uses(own_one) == [('askcat', 'chat/reads', 'Chat reads')], f'{how} unreadable: no use is let go of')
    run('update askcat_files set temp = 1, chat = null where node = ?', own_one)
    real_drop, asked = made.drop, []
    made.drop = lambda *a, **k: asked.append(a)
    made.end(core(), B, [own_one])
    made.drop = real_drop
    made.end(core(), B, [own_one])
    check(not asked and there(own_one) and noted(own_one)['temp'] == 1, f'{how} unreadable: nor by the end of a temporary chat')
    run("update askcat_files set temp = 0, chat = 'reads' where node = ?", own_one)
    n_del = lambda: db().one("select count(*) n from sync_ops where user_id = ? and device = 'askcat-server'", B)['n']
    had = n_del(); trash.empty(core(), time.time() + 400 * 86400)
    check(n_del() == had, f'{how} unreadable: no chat is deleted')
    run('delete from sync_ops where rowid > ?', mark); run("delete from sync_snapshots where user_id = ? and app = 'askcat'", B)
    for r in copy: run(f"insert into sync_snapshots ({', '.join(r)}) values ({', '.join('?' * len(r))})", *r.values())
check(reason(node) is None, 'read again: as before')

# a corecat whose records askcat hasn't been gone through with: nothing is deleted
import corecat
was_v, was_reads = corecat.__version__, dict(made.READS)
corecat.__version__ = '2.0.0'
check(reason(node) == 'a corecat not known' and made.drop(core(), B, [node]) == [] and there(node), 'a later corecat: nothing is deleted')
check(made.settle(core(), B)[0] is not None and uses(own_one), 'but where files are used is told')
corecat.__version__ = was_v
made.READS['store_grants'] += ' given'
check(reason(node) == 'a corecat not known' and deleted([node]) == [] and made.settle(core(), B) == ({}, []) and not made.note(core(), B, put(B, 'odd.txt'), 'attachment'), 'a table without what is read of it: nothing is deleted, told or noted')
made.READS.clear(); made.READS.update(was_reads)
check(made.drop(core(), B, [node]) == [node], 'as it was: goes')

# hole A: in the trash already, by the person's hand: still theirs to bring back. By an old id too
node = made_one()
store().trash(person(B), node)
check(reason(node) == 'the person put it in the trash', f'why: {reason(node)}')
check(deleted([node]) == [] and store().in_trash(row(node)) and store().restore(person(B), node) and not store().in_trash(row(node)), 'hole A: what the person put in the trash stays there, and can be brought back')
store().trash(person(B), mine_too)
check(deleted([same], say=[same]) == [] and there(mine_too) and store().restore(person(B), mine_too), "hole A: the person's own in the trash, by an old id of askcat's")
# (a failure between the trash and the end: as it was)
node, real_purge = made_one(), store().purge


def breaks(*a):
    raise StoreError(500, 'the disk')


store().purge = breaks
check(deleted([node]) == [] and there(node) and not store().in_trash(row(node)) and noted(node), 'stopped halfway: as it was, not left in the trash')
store().purge = real_purge

# hole C: the same content as a file the person has just put there
fresh = theirs(B, 'sunset.png', b'a picture of a sunset')
since = time.time()
back = store().ingest(B, 'askcat', b'a picture of a sunset', 'drawn.png', type='image/png', folder=('Images',))['id']
check(back == fresh and not made.note(core(), B, back, 'picture', 'x', since=since) and not made.note(core(), B, back, 'attachment') and not c.post('/api/askcat/files/made', json={'node': back}).json()['noted'], "hole C: the person's file of the same content, minutes old, isn't noted")
check(deleted([back]) == [] and there(fresh) and not store().in_trash(row(fresh)), 'and stays as the chat goes')
twice = made_one('twice.txt', data=b'made twice')
check(put(B, 'again.txt', b'made twice') == twice and noted(twice), "askcat's own of the same content: one file, still noted")
chat(c, 'tw1', [twice]); chat(c, 'tw2', [twice])
check(deleted([twice], 'tw1') == [] and deleted([twice], 'tw2') == [twice], 'in two chats: goes with the last')
for why, do in (('another account\'s', lambda: put(A, 'anns new.txt')), ('picked from My files', lambda: store().pick(askcat(B), theirs(B, 'picked.txt'))['id']), ('a folder', lambda: store().appdata(B, 'askcat')['id']), ('another app\'s', lambda: theirs(B, 'tab.txt')), ('nothing', lambda: 'nowhere')):
    check(not c.post('/api/askcat/files/made', json={'node': do()}).json()['noted'], f'not noted: {why}')
old_one = put(B, 'an hour ago.txt')
run('update store_nodes set made = made - 3600, changed = changed - 3600 where id = ?', old_one); run('update store_grants set at = at - 3600 where node = ?', old_one)
check(not c.post('/api/askcat/files/made', json={'node': old_one}).json()['noted'], 'not noted: said only an hour later')

# hole D: the notes aren't seen to yet (the tidy came before store_ready): a note whose file was merged into the person's
lost = made_one('merged.txt', data=b'both have this')
keep = db().one('select * from askcat_files where node = ?', lost)
hers = theirs(B, 'both.txt', b'both have this too')
run('update store_nodes set object = (select object from store_nodes where id = ?) where id = ?', lost, hers)
store().merge(row(lost), row(hers))
check(reason(lost) == 'merged into one that was there', 'why: it was merged')
check(noted(lost) and not there(lost) and deleted([lost]) == [] and there(hers) and not store().in_trash(row(hers)), "hole D: merged into the person's, its note still there: the person's stays")
run('update askcat_files set temp = 1, seen = 0, chat = null where node = ?', lost)
made.tidy(core(), 60)
check(there(hers) and not store().in_trash(row(hers)) and not noted(lost), 'by the tidy too, which lets go of the note')
check(made.drop(type('NoStore', (), {'db': db()})(), B, ['x']) == [], 'no storage yet: nothing is deleted')

# what the page says isn't enough
node = made_one()
chat(c, 'alive', [node])
check(c.post('/api/askcat/files/drop', json={'nodes': [node, shelf, mine_too], 'chats': ['alive', 'nochat']}).json()['gone'] == [] and there(node), 'a chat the server still has: nothing of it goes')
check(ann.post('/api/askcat/files/drop', json={'nodes': [node], 'chats': ['alive']}).json()['gone'] == [] and there(node), "another account's: nothing")
for bad in ({'nodes': 'x', 'chats': []}, {'chats': []}, {'nodes': [1], 'chats': []}):
    check(c.post('/api/askcat/files/drop', json=bad).status_code == 400, f'refused: {bad}')

# ---------- the server's own: the chats' trash after 30 days; temporary chats ----------
goes, stays = made_one(), theirs(B, 'kept for good.txt')
store().pick(askcat(B), stays)
chat(c, 'binned', [goes], title='Old')
ops(c, {'k': 'turn', 'chat': 'binned', 'turn': {'id': 'bb', 'role': 'user', 'content': 'x', 'at': 9, 'files': [{'node': stays, 'name': 'x', 'type': 'text/plain', 'size': 1, 'own': True}]}}, {'k': 'trash', 'id': 'binned', 'at': int((time.time() - 31 * 86400) * 1000)})
backdate(); trash.empty(core())
check(not there(goes) and there(stays) and not store().in_trash(row(stays)), "past its time in the chats' trash: askcat's own file goes, the person's stays, though the chat calls it its own")
# deleted once before (its op kept), and there again: it goes, as any other; its files only if it does
back_, its = made_one(), 'again-there'
run("insert into sync_ops (user_id, app, seq, op_id, device, at, body) values (?, 'askcat', ?, ?, 'askcat-server', 0, '{}')", B, core().sync_head(B, 'askcat') + 1, f'purge-{its}')
chat(c, its, [back_]); ops(c, {'k': 'trash', 'id': its, 'at': int((time.time() - 31 * 86400) * 1000)})
backdate(); trash.empty(core())
check((its in trash.chats_of(db(), B)) == there(back_) == False, 'a chat deleted before and there again: deleted, and its file with it')
# taken out of the trash at the very moment it's emptied
import threading
saved, real_overdue = made_one(), trash.overdue
chat(c, 'saved', [saved]); ops(c, {'k': 'trash', 'id': 'saved', 'at': int((time.time() - 31 * 86400) * 1000)})
restoring = []


def meanwhile(data, now_ms):
    if 'saved' in data and not restoring:
        restoring.append(threading.Thread(target=lambda: ops(c, {'k': 'trash', 'id': 'saved', 'at': None})))
        restoring[0].start(); restoring[0].join(1)
    return real_overdue(data, now_ms)


trash.overdue = meanwhile
backdate(); trash.empty(core())
trash.overdue = real_overdue
restoring[0].join(10)
import json
order = [json.loads(r['body'])['k'] for r in db().q("select body from sync_ops where user_id = ? and body like '%\"saved\"%' order by seq", B)]
check(order[-2:] == ['del', 'trash'], f'taken out of the trash while it is emptied: never deleted after that ({order})')
t1, t2, t3 = made_one(temp=True), made_one(temp=True), made_one(temp=True)
store().use(bibcat(B), t2, 'r', 'x')
chat(c, 'was-temp', [t3])
check(c.post('/api/askcat/temp/end', json={'nodes': [t1, t2, t3, stays]}).status_code == 200 and [there(x) for x in (t1, t2, t3, stays)] == [False, True, True, True] and (noted(t3)['temp'], noted(t3)['chat']) == (0, 'was-temp'), 'a temporary chat ended: its own file goes; one bibcat uses, one a kept chat has, the person\'s: stay')
# a temporary chat's picture just like one that was there is that one: changed in it all the same, once its page says it has it; not by another account
from fastapi import HTTPException
shot_ = io.BytesIO(); Image.new('RGB', (64, 48), (9, 99, 199)).save(shot_, 'PNG'); was_there = theirs(B, 'seaside.png', shot_.getvalue())
run("update store_objects set type = 'image/png' where id = ?", row(was_there)['object'])
drawn = store().ingest(B, 'askcat', shot_.getvalue(), 'drawn again.png', type='image/png', folder=('Images',))['id']


def edits(who, temp=True, chat_=None):
    try: return plugin._chats_picture(user(who), drawn, chat_, temp)
    except HTTPException as e: return e.status_code


check(drawn == was_there and not made.note(core(), B, drawn, 'picture', None, True) and edits(B) == 404, 'a picture no temporary chat says it has: not changed')
hold('p7', drawn)
check(edits(B) == shot_.getvalue() and edits(A) == 404 and edits(B, False, 'nochat') == 404, "held by a temporary chat's page: changed there, not by another account nor as another chat's")
hold('p7')
check(edits(B) == 404, 'let go of: no more')

# a temporary chat's own files, held by its page: a computer asleep longer than the hours of silence finds them still there; the chat ended, they go at once
asleep = made_one(temp=True)
hold('p4', asleep); run('update askcat_files set seen = 0 where node = ?', asleep); made.tidy(core(), 60)
check(there(asleep), "a temporary chat's page asleep: its file is there still")
c.post('/api/askcat/temp/end', json={'nodes': [asleep], 'page': 'p5'}).raise_for_status()
check(there(asleep), 'another page has no say over it')
c.post('/api/askcat/temp/end', json={'nodes': [asleep], 'page': 'p4'}).raise_for_status()
check(not there(asleep), 'ended by its own page: gone at once')
asleep = made_one(temp=True)
hold('p4', asleep); run('update askcat_files set seen = 0 where node = ?', asleep); run('update askcat_held set seen = seen - ?', made.HELD_LEFT + 1); made.tidy(core(), 60)
check(not there(asleep), 'and one that said nothing for days: gone by the tidy')
made.hold(core(), B, [node])
check(noted(node)['temp'] == 0 or noted(node)['chat'] is None, "an ordinary chat's file isn't made a temporary one's by asking")

# ---------- files of My files, read for a model once picked ----------
png = io.BytesIO(); Image.new('RGB', (40, 30), (10, 120, 200)).save(png, 'PNG')
root = store().root(B, 'files')['id']
for name, data, kind, want in (('map.png', png.getvalue(), 'image/png', lambda p: p['image_url']['url'].startswith('data:image/png;base64,')), ('paper.pdf', pdf('Cats like boxes'), 'application/pdf', lambda p: 'Cats like boxes' in p['text']), ('notes.txt', b'milk, bread', 'text/plain', lambda p: 'milk, bread' in p['text'])):
    n = theirs(B, name, data)
    run('update store_objects set type = ? where id = ?', kind, row(n)['object'])
    check('could not be read' in attach.part_of(store(), askcat(B), n)['text'], f'{name}: not read before it is picked')
    check(any(x['id'] == n for x in c.get(base, params={'folder': root}).json()['nodes']) and any(x['id'] == n for x in c.get(f'{base}/find', params={'q': name[:4]}).json()['nodes']) and c.post(f'{base}/{n}/pick', json={'mode': 'read'}).status_code == 200, f'{name}: listed, found and picked')
    check(want(attach.part_of(store(), askcat(B), n)), f'{name}: read for the model')
check(next(s for s in c.get(f'{base}/spaces').json()['spaces'] if s['space'] == 'files')['root']['id'] == root, 'My files is there for the window to open (dev.20 had no such space)')
stop(c)
print(f'all passed ({checks} checks)')
