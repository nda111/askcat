"""What askcat keeps of an account goes with it (askcat_server/accounts.py): every table there is, found by reading the database, so that one made later and left out fails here; what had passed to a newer account of the
same number; what's in memory and under way. On made-up data in a folder of its own.
Run: uv run python tests/test_accounts.py"""
import _folder  # (first)
import asyncio, json, os, secrets, sqlite3, tempfile, time
from pathlib import Path
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ['ASKCAT_OLLAMA_URL'], os.environ['ASKCAT_IMAGE_URL'] = 'http://ollama.test:11434', 'http://images.test:11436'
import httpx
from corecat import config as C
from corecat.server import create_app
from corecat.storage.store import Who
from starlette.testclient import TestClient
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
from askcat_server import accounts, light, made, net, plugin

PASSWORD, DATA, N = 'correct horse battery', Path(tempfile.mkdtemp(prefix='askcat-accounts-')), [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1
def till(what, yes, most=20):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.01)
    return got

class Slow(httpx.AsyncByteStream):
    """A model that begins, and goes on for as long as it's let"""
    async def __aiter__(self):
        ASKED.append(1)
        try:
            while GO:
                yield (json.dumps({'model': 'm', 'message': {'role': 'assistant', 'content': 'word '}, 'done': False}) + '\n').encode(); await asyncio.sleep(0.02)
            yield (json.dumps({'model': 'm', 'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 5, 'prompt_eval_count': 5}) + '\n').encode()
        finally: ENDED.append(1)
GO, ASKED, ENDED = [1], [], []
async def native(r):
    if r.url.path == '/api/show': return httpx.Response(200, json={'capabilities': ['completion']})
    if r.url.path == '/api/chat': return httpx.Response(200, stream=Slow())
    if r.url.path == '/v1/images/generations':
        ASKED.append(1)
        try:
            while GO: await asyncio.sleep(0.02)
        finally: ENDED.append(1)
        return httpx.Response(200, json={'data': [{'b64_json': 'iVBORw0KGgo='}]})
    return httpx.Response(200, json={'data': [{'id': 'm'}], 'models': []})
net.local_transport = httpx.MockTransport(native)

def serve(steps=None):
    plugin.app.steps[:] = STEPS if steps is None else steps
    c = TestClient(create_app(C.load(str(DATA))), follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__(); return c
STEPS = list(plugin.app.steps); BEFORE = STEPS[:STEPS.index(accounts.step)]
db = lambda: plugin.app.core.db
def person(c, name, again=True):
    """An account made. `again`: as a corecat before 1.8.1 numbers it (a deleted one's number, if it was the highest, is given again), so that askcat's own part is seen to work by itself"""
    if again: db().run("delete from settings where key = 'users_highest'")
    c.post('/api/core/admin/users', json={'username': name, 'password': PASSWORD}).raise_for_status(); return db().one('select id from users where username = ?', name)['id']
def signed(c, name): x = TestClient(c.app, follow_redirects=False, client=('127.0.0.1', 50001)); x.portal = c.portal; x.post('/api/core/login', json={'username': name, 'password': PASSWORD}).raise_for_status(); return x
def gone(c, uid): c.delete(f'/api/core/admin/users/{uid}').raise_for_status()

# ---------- every table of askcat's there is ----------
def tables(): return [r['name'] for r in db().q("select name from sqlite_master where type = 'table' and name like 'askcat%' order by name")]
def cols(t): return [dict(r) for r in db().q(f'pragma table_info({t})')]
def fill(uid, at=None):
    """A row of the account's in each table that has one, made up from its columns; and of what hangs on those. Which tables"""
    at, out, c_ = time.time() + 5 if at is None else at, {}, db().conn
    kind = lambda c: (int(at) if 'INT' in c['type'].upper() else at if 'REAL' in c['type'].upper() else time.strftime('%Y-%m-%d', time.localtime(at)) if c['name'] == 'day' else f"{c['name']}-{uid}")
    c_.execute('pragma foreign_keys = off')
    for t in tables():
        names = [c['name'] for c in cols(t)]
        if 'user_id' in names:
            row = {c['name']: uid if c['name'] == 'user_id' else 7000 + uid if c['pk'] and 'INT' in c['type'].upper() else kind(c) for c in cols(t)}
            c_.execute(f"insert or replace into {t} ({', '.join(row)}) values ({', '.join('?' * len(row))})", list(row.values())); out[t] = 'user_id'
    for t, (by, of, key) in accounts.THROUGH.items():
        if t in tables(): row = {c['name']: 7000 + uid if c['name'] == by else kind(c) for c in cols(t)}; c_.execute(f"insert or replace into {t} ({', '.join(row)}) values ({', '.join('?' * len(row))})", list(row.values())); out[t] = by
    c_.execute('pragma foreign_keys = on'); return out
def left(uid, where): return [t for t, by in where.items() if db().one(f'select 1 x from {t} where {by} = ?', uid if by == 'user_id' else 7000 + uid)]

# a server as it was before this, with what a deletion left, and a number given again
start_, accounts.at_start = accounts.at_start, lambda db: None  # (not there then, either)
c = serve(BEFORE); c.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}).raise_for_status(); boss = db().one('select id from users')['id']
stays = person(c, 'stays'); old = person(c, 'old'); where = fill(old); gone(c, old); loose = {*accounts.TABLES, *accounts.THROUGH} & set(where); ok('it was so: left behind, all but what hangs on the account by a foreign key', set(left(old, where)) == loose, left(old, where))
again = person(c, 'again'); ok('and the number given again', again == old); born = db().one('select created_at from users where id = ?', again)['created_at']
db().run('update askcat_files set made = ?', born - 9e4); db().run('update askcat_held set seen = ?', born - 9e4); db().run('update askcat_providers set created_at = ?', born - 9e4); db().run('update askcat_profile set changed_at = ?', born - 9e4); db().run("update askcat_usage set day = '2020-01-01'")
fill(stays); fill(boss); db().conn.execute('pragma foreign_keys = off'); db().run("insert into askcat_profile (user_id, body, changed_at) values (4242, 'nobody', 1)"); db().conn.execute('pragma foreign_keys = on')
# (the step by itself, on a copy: a server's start tidies notes of files that aren't there, too)
alone = DATA / 'alone.db'; db().backup_to(alone); m = sqlite3.connect(alone, isolation_level=None); accounts.step(m); has = lambda uid: {t for t, by in where.items() if m.execute(f'select 1 from {t} where {by} = ?', (uid if by == 'user_id' else 7000 + uid,)).fetchone()}
ok('the step: older than the account, gone, where a row says when', has(again) == loose - set(accounts.OLDER) - set(accounts.THROUGH), has(again)); ok("the others', whole", has(stays) == has(boss) == set(where)); ok("nobody's", not m.execute('select 1 from askcat_profile where user_id = 4242').fetchone()); ok('again: nothing', not accounts.ensure(m) and not accounts.clean(m)); m.close()
c.__exit__(None, None, None); accounts.at_start = start_

# the step: nobody's rows go, and those older than the account that has the number now; the others stay
c = serve(); c.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD}).raise_for_status(); ok('rows older than their account, or of none: gone', set(left(again, where)) == loose - set(accounts.OLDER) - set(accounts.THROUGH), left(again, where)); ok("where a row doesn't say when: known, and no more than these", set(left(again, where)) == {'askcat_access', 'askcat_modes', 'askcat_suits'})
ok('nobody’s', not db().one('select 1 x from askcat_profile where user_id = 4242')); real_ = [t for t in where if t != 'askcat_files']; ok("the others' stay", left(stays, where) == real_ and left(boss, where) == real_, (left(stays, where), left(boss, where))); fill(stays)
dump = lambda: [tuple(r) for r in db().q('select type, name, sql from sqlite_master order by name')] + [(t, [tuple(r) for r in db().q(f'select * from {t}')]) for t in tables()]
was = dump(); accounts.at_start(db()); ok('a second time changes nothing', dump() == was and not accounts.clean(db().conn) and dump() == was)

# every table: an account's, through another, or the server's; and nothing left of one that's deleted
for t in tables():
    names = [x['name'] for x in cols(t)]; ok(f"{t}: whose it is is said (a user_id; or by way of another table, or nobody's, in accounts.py)", 'user_id' in names or t in accounts.THROUGH or t in accounts.NOBODYS, names)
    if 'user_id' in names: ok(f'{t}: tied to its account (references users(id) on delete cascade; or, for those from before, accounts.TABLES)', t in accounts.TABLES or any(f['table'] == 'users' and f['from'] == 'user_id' and f['on_delete'] == 'CASCADE' for f in db().q(f'pragma foreign_key_list({t})')))
one = person(c, 'one'); where = fill(one); ok('each has a row', left(one, where) == list(where)); gone(c, one); ok('deleted by the admin: nothing of it in any', not left(one, where), left(one, where)); ok("the others' are there", left(stays, where) == list(where))
two = person(c, 'two'); fill(two); x = signed(c, 'two'); x.request('DELETE', '/api/core/me', json={'password': PASSWORD, 'confirm': True}).raise_for_status(); ok('by the person', two == one and not left(two, where), left(two, where))
# what came late, for an account gone already, isn't the next one's
fill(two); three = person(c, 'three'); ok('written late: not the next one’s', three == two and not left(three, {t: b for t, b in where.items() if t in accounts.TABLES}), left(three, where)); gone(c, three); db().run('delete from askcat_keys where provider_id = ?', 7000 + three)
pid = 7000 + stays; db().run('delete from askcat_providers where id = ?', pid); ok("a provider's keys go with it", not db().one('select 1 x from askcat_keys where provider_id = ?', pid))

# ---------- files: the note goes, the file is corecat's to deal with ----------
file_ = plugin.app.core.store.ingest(stays, 'askcat', b'a file', 'f.txt'); made.note(plugin.app.core, stays, file_['id'], 'attachment'); db().run('delete from askcat_files where user_id = ?', stays); ok('no note: askcat deletes no file', made.drop(plugin.app.core, stays, [file_['id']]) == [] and db().one('select trashed from store_nodes where id = ?', file_['id'])['trashed'] is None)

# ---------- the triggers last: a backup, one from before, `users` made anew, a table gone ----------
trig = lambda conn: {r[0] for r in conn.execute("select name from sqlite_master where type = 'trigger' and name like 'askcat%'")}
full = trig(db().conn); ok('one for each, both ways', full == {f'{t}_{w}' for t in accounts.TABLES for w in ('gone', 'new')} | {'askcat_keys_gone'}); b = DATA / 'copy.db'; db().backup_to(b); bc = sqlite3.connect(b); ok('in a backup too', trig(bc) == full); bc.close()
older = next(DATA.glob('*.askcat.v*.bak')); p = DATA / 'older.db'; p.write_bytes(older.read_bytes()); keep_ = DATA / 'now.db'; db().backup_to(keep_); db().restore_from(p); ok('put back from before the step: run again', trig(db().conn) == full and not left(4242, {'askcat_profile': 'user_id'})); db().restore_from(keep_)
for how in (('create table users_new as select * from users', 'drop table users', 'alter table users_new rename to users'), ('alter table users rename to users_old', 'create table users as select * from users_old', 'drop table users_old')):
    t_ = DATA / f'{secrets.token_hex(4)}.db'; db().backup_to(t_); m = sqlite3.connect(t_, isolation_level=None); n_ = m.execute('select count(*) from askcat_profile').fetchone()[0]
    for q in how: m.execute(q)
    ok('users made anew: nothing of askcat lost by it', m.execute('select count(*) from askcat_profile').fetchone()[0] == n_); accounts.ensure(m); ok('and at the next start the triggers are there again', trig(m) == full); m.execute('delete from users where id = ?', (stays,)); ok('and do their work', not m.execute('select 1 from askcat_profile where user_id = ?', (stays,)).fetchone()); m.close()
m = sqlite3.connect(keep_, isolation_level=None); m.execute('drop table askcat_suits'); accounts.ensure(m); m.execute('delete from users where id = ?', (stays,)); ok('a table gone with its triggers left: put right at the start, or no account could be deleted', trig(m) == full - {'askcat_suits_gone', 'askcat_suits_new'}); m.close()

# ---------- what's under way, and in memory ----------
usage = lambda uid: db().q('select * from askcat_usage where user_id = ? and requests = 1', uid)
def begin(x, what):
    ASKED.clear(); ENDED.clear(); rid = 'run-' + secrets.token_hex(6)
    if what == 'chat': x.post('/api/askcat/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': 'hi'}], 'keep': {'chat': 'c1', 'turn': {'id': 'a1', 'at': 2}}}).raise_for_status()
    elif what == 'temporary': x.post('/api/askcat/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': 'hi'}], 'temp': True}).raise_for_status()
    elif what == 'picture': x.post('/api/askcat/images', json={'model': 'pictures/local', 'run': rid, 'prompt': 'a cat'}).raise_for_status()
    till(f'{what} to begin ({[(r.get("error"), r.get("finish"), r["done"]) for d in (plugin._runs, plugin._image_runs) for r in d.values()]})', lambda: ASKED or any(r['done'] for d in (plugin._runs, plugin._image_runs) for r in d.values())); ok(what + ' begun', ASKED, [(r.get('error'), r['done']) for d in (plugin._runs, plugin._image_runs) for r in d.values()]); return rid
for what in ('chat', 'temporary', 'picture'):
    uid = person(c, 'brief'); x = signed(c, 'brief'); x.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': 'o1', 'body': {'k': 'chat', 'id': 'c1', 'title': 'c', 'model': 'ollama/m', 'at': 1}}]}); rid = begin(x, what); GO_ = list(GO)
    ok(what + ': under way', any(k[0] == uid for d in (plugin._runs, plugin._image_runs) for k in d) and plugin.turns.busy()); gone(c, uid); till(what + ': ended as the account is deleted', lambda: ENDED, 5)
    till(what + ': its turn given back, nothing of it in memory', lambda: not plugin.turns.busy() and not plugin._live and not any(k[0] == uid for d in (plugin._runs, plugin._image_runs, plugin._known) for k in d) and uid not in plugin._recent, 5); ok(what + ': nothing written for it after', not usage(uid) and not db().one('select 1 x from store_nodes where account = ?', uid))
# the number given again while an answer is on its way, sooner than the watch looks: that answer is nobody's
plugin.WATCH, w_ = 3600, plugin.WATCH; uid = person(c, 'first'); x = signed(c, 'first'); rid = begin(x, 'temporary'); plugin._offline[(uid, 'p')] = plugin._limits[(uid, 'p')] = 1; plugin._known[(uid, 'p')] = []; light._named.add((uid, 'c')); gone(c, uid); uid2 = person(c, 'second'); ok('the same number', uid2 == uid)
y = signed(c, 'second'); ok("it can't be asked for by the new one", y.get('/api/askcat/server').status_code == 200 and y.get(f'/api/askcat/chat/{rid}').status_code == 404); till('the old one’s is ended', lambda: ENDED, 5); ok('what was known of the old one isn’t of the new', not any(k[0] == uid for d in (plugin._offline, plugin._known, plugin._limits, plugin._runs) for k in d) and (uid, 'c') not in light._named)
till('its turn back', lambda: not plugin.turns.busy()); ok("and nothing of it is counted as the new one's", not usage(uid2) and not db().one("select 1 x from askcat_usage where user_id = ?", uid2))
# ended by itself right after: neither kept nor counted; a picture isn't put in the new one's files
gone(c, uid2); uid = person(c, 'third'); x = signed(c, 'third'); begin(x, 'picture'); gone(c, uid); uid2 = person(c, 'fourth'); GO.clear(); till('it ends', lambda: ENDED); till('and is over', lambda: not plugin._live); ok("the picture isn't the next one's", uid2 == uid and not usage(uid2) and not db().one("select 1 x from store_nodes where account = ? and kind = 'file'", uid2)); GO.append(1); plugin.WATCH = w_
# one that's there isn't touched: its answer comes, and is counted
db().run('delete from askcat_access where user_id = ?', stays); rid = begin(y_ := signed(c, 'stays'), 'chat'); gone(c, uid2); GO.clear(); till('done', lambda: y_.get(f'/api/askcat/chat/{rid}').json()['done']); ok("another's answer goes on", 'word' in y_.get(f'/api/askcat/chat/{rid}').json()['text'] and usage(stays)); GO.append(1)
# (corecat 1.8.1 and on: the number isn't given again at all, nor after a start; and what askcat has in its tables counts for that)
if hasattr(type(db()), 'add_user'):
    one = person(c, 'new-one', again=False); where = fill(one); gone(c, one); two = person(c, 'new-two', again=False); ok("a deleted account's number isn't given again", two > one and not left(one, where), (one, two)); gone(c, two)
    c.__exit__(None, None, None); c = serve(); c.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD}).raise_for_status(); three = person(c, 'new-three', again=False); ok('nor after the server starts again', three > two, (two, three))
    ok("the triggers are as they were, after corecat's look at the tables", trig(db().conn) == full); gone(c, three)
# (and at the very end: with every table as it is, an account can be deleted)
last = person(c, 'last'); where = fill(last); gone(c, last); ok('an account can be deleted', not db().one('select 1 x from users where id = ?', last) and not left(last, where))
c.__exit__(None, None, None)
print(f'test_accounts: {N[0]} checks passed')
