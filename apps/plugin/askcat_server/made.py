"""The files askcat's chats use, in the person's My files (corecat: App(picks=True)): which of them askcat made itself, where each is used, and the one way askcat deletes one.

Above all: a file of the person's, or one another app uses, is never deleted. askcat keeps its own note of each file it made: an attachment put on the server from its page, a picture it drew.
Written as the file is made, gone once the file is. A file picked from My files has none, nor one that turned out to be there already (corecat gives an app a file of the same content
instead of a second one, or merges the two). That a file lies in AppData/askcat, or that a chat uses it, says nothing of whose it is.

Beside the note, what corecat itself has of the file must say the same (`_made_it`, `_untouched`): the two are written by different hands at different times, and both must be wrong at once
for a file to be mistaken.

`drop` is the only way a file goes. Any doubt about whose it is, or whether it's wanted (`why_not`), and it isn't touched at all: not deleted, not put in the trash.

What the server can't see, a browser says: a file waiting in a message box, or in a chat not sent yet, is held by its page (`keep`), and stays while it is.

For a temporary chat's files the note says so as well (`temp`), and when its page last said it's there (`seen`): see plugin.py's /temp routes and the hourly tidy."""
import time

APP = 'askcat'
PLACE = ['appdata', APP]   # (the folder of My files corecat gives the app)
IMAGES = 'Images'          # (the folder in it for the pictures drawn)
FILES = 'Files'            # (and for the files make_file writes, maybe in folders of their own: makefile.py)
REF = 'chat/'              # (a use's place in the app: the chat)
SCHEMA = """
create table if not exists askcat_files (
  user_id integer not null, node text not null,
  sha256 text, -- (its content as it was made)
  why text not null, -- ('attachment', 'picture' or 'file')
  chat text, -- (the chat it was made for, once that's known; none for a temporary one)
  temp integer not null default 0, seen real not null, made real not null,
  primary key (user_id, node));
"""
HELD = """
create table if not exists askcat_held ( -- (a page has this file somewhere the server can't see: in its message box, in what it hasn't sent)
  user_id integer not null, node text not null, page text not null, seen real not null,
  primary key (user_id, node, page));
"""
HELD_LEFT = 3 * 86400.0  # (a page says it every ten minutes; a computer asleep over a weekend still holds)
FRESH = 15 * 60.0  # (seconds after a file was made in which its page may say so)
AT_ONCE = 5.0      # (seconds: what's written as a file is made, its maker's grant, has its time)


# ---------- what corecat knows: each read in one place (should it come to tell it another way) ----------
KNOWN = ('1.8.', '1.9.', '1.10.', '1.11.', '1.12.', '1.13.')  # (the corecats these reads, and what they're taken to mean, were gone through with: 13_dev21_corecat_answers.md. 1.9: its storage the same as 1.8.0's, file for file; its
#  database adds only that an account's number is never given again. 1.10.0-dev.1: storage/ and db.py the same as 1.9's, file for file; it adds
#  tools.py, routes/ask.py and core.sync_read/sync_put, which only read the store through Lent and write sync_ops. 1.11.0-dev.1: storage/ the same
#  as 1.10.0-dev.2's, file for file; db.py adds only the table mail_via (made beside the numbered versions), which askcat doesn't read. 1.12.0-dev.1:
#  storage/ and db.py the same as 1.11.0-dev.3's, file for file; it adds views.py, and tools.py/routes/ask.py take a card's view and its answer.
#  1.13.0-dev.1: storage/ adds only store.delete_versions (rows of store_versions deleted; a file that had them keeps its `changed` apart from
#  its `made` all the same, as askcat tells a changed one by); db.py adds only core_steps'
#  column `undone`, which askcat doesn't read. 1.13.0-dev.2 and dev.3: db.py as dev.1's; storage/ adds only store.put_file (begin, put_block and
#  finish in one call, as an upload's), which askcat doesn't call)
READS = {'store_nodes': 'id account space parent kind name name_locked object made changed trashed', 'store_objects': 'id sha256 locked', 'store_grants': 'node app mode picked at',
         'store_uses': 'node app ref gone', 'store_alias': 'old new', 'store_versions': 'node', 'store_stars': 'node', 'store_shares': 'node', 'store_links': 'node'}


def readable(db) -> bool:
    """The tables have all that's read of them here"""
    return all(set(cols.split()) <= {r['name'] for r in db.q(f'pragma table_info({t})')} for t, cols in READS.items())


def knows(db) -> bool:
    """This is a corecat whose records askcat knows how to read. Another one, and nothing is deleted till askcat has been gone through with it: a file left over is better than one lost"""
    import corecat
    return corecat.__version__.startswith(KNOWN) and readable(db)


def real(store, node: str) -> str:
    """The id a file has now: its own, or the one's it was merged into (chats keep the old one, and it goes on working)"""
    return store._real(node)


def merged(db, node: str) -> bool:
    """This id's file was merged into another, there already"""
    return bool(db.one('select 1 x from store_alias where old = ?', node))


def _made_it(db, n: dict) -> bool:
    """corecat has it that askcat has this file by making it: not picked, not handed over, not found there already (those are `picked`), and not a person's that was moved into askcat's old space
    and given to it only as that was moved (its grant is younger than the file)"""
    g = db.one('select mode, picked, at from store_grants where node = ? and app = ?', n['id'], APP)
    return bool(g and g['mode'] == 'write' and not g['picked'] and abs(g['at'] - n['made']) < AT_ONCE)


def _untouched(db, n: dict) -> bool:
    """Not named, moved, locked or written anew since it was made: each changes its time (corecat's own move into My files doesn't), and the two are written as one and the same"""
    return n['changed'] == n['made'] and not n['name_locked'] and not db.one('select 1 x from store_versions where node = ?', n['id'])


def _others(db, up: list[str]) -> bool:
    """Any app but askcat uses the file or was given it, or a folder it's in; or askcat itself uses it anywhere but in a chat (its chats are asked themselves: what the storage was told of them may be
    old)"""
    q = ','.join('?' * len(up))
    return (any(r['app'] != APP or not r['ref'].startswith(REF) for r in db.q(f'select app, ref from store_uses where node in ({q}) and gone is null', *up))
            or bool(db.one(f'select 1 x from store_grants where node in ({q}) and app != ?', *up, APP)))


def _held(db, uid: int, nid: str) -> bool:
    """A page has this file where the server can't see it"""
    return bool(db.one('select 1 x from askcat_held where user_id = ? and node = ? and seen > ?', uid, nid, time.time() - HELD_LEFT))


def moving(db, uid: int) -> bool:
    """The account's files aren't all in My files yet (corecat's move failed, or hasn't been: it's tried at each start): nothing is deleted or settled till they are"""
    return bool(db.one("select 1 x from store_nodes where account = ? and space = 'apps/askcat' and kind = 'file' limit 1", uid))


def _in_place(store, n: dict) -> bool:
    """It lies where askcat puts its files: in AppData/askcat itself, in the folder Images right in it, or in Files (and up to three folders in that), folders that nobody has named or moved
    (a folder's name and place aren't told by its files)"""
    up = store.path(n)[1:-1][::-1]  # (from My files' top down, neither itself nor the top)
    if n['space'] != 'files' or [p['name'].lower() for p in up[:2]] != PLACE or any(p['name_locked'] for p in up):
        return False
    untouched = all(p['changed'] == p['made'] for p in up[2:])
    return len(up) == 2 or (len(up) == 3 and up[2]['name'] == IMAGES and untouched) or (3 <= len(up) <= 6 and up[2]['name'] == FILES and untouched)


def _who(core, uid: int):
    from corecat.storage.store import Who
    user = core.db.one('select * from users where id = ?', uid)
    return Who(user, APP, picks=True) if user else None


def chats(db, uid: int) -> dict | None:
    """The account's chats. None: they can't all be read, so what they have isn't known (not the same as none)"""
    from . import trash
    try:
        data = trash.chats_of(db, uid, sure=True)
        trash.nodes_of(data), trash.files_of(data, data)
        return data
    except (trash.Unreadable, AttributeError, TypeError, KeyError, ValueError):
        return None


_NODE = 'select n.*, o.sha256, o.locked from store_nodes n left join store_objects o on o.id = n.object where n.id = ?'


# ---------- the note ----------
def note(core, uid: int, node: str, why: str, chat: str | None = None, temp: bool = False, since: float | None = None) -> bool:
    """This file was made by askcat, just now (after `since`). Not believed of a file that's another's, that was there before (corecat may answer with the person's own of the same content),
    or that lies anywhere else"""
    db = core.db
    if not readable(db):
        return False
    n = db.one(_NODE, node)
    if (not n or n['account'] != uid or n['kind'] != 'file' or not n['sha256'] or n['made'] < (time.time() - FRESH if since is None else since)
            or not _made_it(db, n) or not _untouched(db, n) or not _in_place(core.store, n)):
        return False
    now = time.time()
    db.run('insert into askcat_files (user_id, node, sha256, why, chat, temp, seen, made) values (?, ?, ?, ?, ?, ?, ?, ?) on conflict (user_id, node) do nothing',
           uid, node, n['sha256'], why, None if temp else chat, int(temp), now, now)
    return True


def used(core, uid: int, nodes, chat: str):
    """Files sent in a chat: those noted with none yet are that one's"""
    for n in nodes:
        core.db.run('update askcat_files set chat = ? where user_id = ? and node = ? and chat is null and temp = 0', chat, uid, n)


def hold(core, uid: int, nodes):
    """A temporary chat's page is there, and these are its files (those askcat made, and no ordinary chat has: others it has no say over)"""
    for n in nodes:
        core.db.run('update askcat_files set temp = 1, seen = ? where user_id = ? and node = ? and chat is null', time.time(), uid, n)


def keep(core, uid: int, page: str, nodes):
    """All the files this page has where the server can't see them (none: it lets go)"""
    db, now = core.db, time.time()
    with db.all_or_nothing():
        db.run('delete from askcat_held where (user_id = ? and page = ?) or seen < ?', uid, page, now - HELD_LEFT)
        for n in {real(core.store, x) for x in nodes}:
            db.run('insert into askcat_held (user_id, node, page, seen) values (?, ?, ?, ?)', uid, n, page, now)


def release(core, uid: int, nodes, chat: str | None):
    """The temporary chat was kept: they are that chat's"""
    for n in nodes:
        core.db.run('update askcat_files set temp = 0, chat = ? where user_id = ? and node = ? and temp = 1', chat, uid, n)


def forget(core):
    """The notes of files that are gone, however they went, and of those merged into one that was there already: askcat didn't make that one. (Housekeeping only: `drop` looks for itself)"""
    for r in core.db.q('select user_id, node from askcat_files'):
        if merged(core.db, r['node']) or not core.db.one('select 1 x from store_nodes where id = ?', r['node']):
            core.db.run('delete from askcat_files where user_id = ? and node = ?', r['user_id'], r['node'])


def sha_of(db, node: str) -> str | None:
    r = db.one(_NODE, node)
    return r['sha256'] if r else None


def still_made(core, uid: int, node: str, sha256: str | None) -> str | None:
    """Why this file isn't as askcat made it any more (for its step's undo and redo); None: it is, and askcat's own still"""
    db = core.db
    if not knows(db):
        return 'a corecat not known'
    n, r = db.one(_NODE, node), db.one('select * from askcat_files where user_id = ? and node = ?', uid, node)
    if not n or n['account'] != uid or n['kind'] != 'file' or merged(db, node):
        return 'no such file'
    if not r or not _made_it(db, n):
        return 'not made by askcat'
    if n['locked'] or not n['sha256'] or n['sha256'] != r['sha256'] or (sha256 and n['sha256'] != sha256):
        return 'changed since'
    if n['name_locked'] or db.one('select 1 x from store_versions where node = ?', node):
        return 'named or written anew since'
    if not _in_place(core.store, n) and not n['trashed']:
        return 'moved since'
    # (another app's use or grant of the file itself, or of a folder of askcat's it's in; not of My files or AppData above them: an app given
    # all of My files (a folder picked for it) doesn't use this one, and the file goes only to the trash, where it can be brought back)
    path = core.store.path(n)
    up = [p['id'] for p in path[:-2]] if len(path) > 2 else [n['id']]
    if _others(db, up):
        return 'used elsewhere'
    return None


# ---------- the one way a file goes ----------
def why_not(core, uid: int, node: str, data: dict | None, temp: bool) -> str | None:
    """Why this file isn't askcat's to delete; None: it's askcat's, and nothing wants it. `data`: the account's chats, as the server has them now (one deleted isn't there any more: no need to be told
    which went, nor to believe it)"""
    from . import trash
    db, store = core.db, core.store
    if not knows(db):
        return 'a corecat not known'
    if data is None:
        return 'the chats could not be read'
    nid = real(store, node)
    n, r = db.one(_NODE, nid), db.one('select * from askcat_files where user_id = ? and node = ?', uid, nid)
    if not n or n['account'] != uid or n['kind'] != 'file':
        return 'no such file'
    if nid != node:
        return 'merged into one that was there'
    if not r:
        return 'no note of it'
    if not _made_it(db, n):
        return 'not made by askcat, as corecat has it'
    if bool(r['temp']) != temp:
        return 'a temporary chat has it' if r['temp'] else 'an ordinary chat has it'
    # (a file locked with the vault has no hash: what's in it can't be told)
    if n['locked'] or not r['sha256'] or not n['sha256'] or r['sha256'] != n['sha256']:
        return 'its content is another, or not known'
    if not _untouched(db, n):
        return 'named, moved or written anew by the person'
    if store.in_trash(n):
        return 'the person put it in the trash'
    if not _in_place(store, n):
        return 'it lies somewhere else'
    up = [p['id'] for p in store.path(n)]
    q = ','.join('?' * len(up))
    if db.one('select 1 x from store_stars where node = ?', nid) or any(db.one(f'select 1 x from {t} where node in ({q})', *up) for t in ('store_shares', 'store_links')):
        return 'starred, shared or linked'
    if _others(db, up):
        return 'used elsewhere'
    if any(real(store, x) == nid for x in trash.nodes_of(data)):
        return 'another chat has it'
    if _held(db, uid, nid):
        return 'a page has it'
    return None


class _Stays(Exception):
    pass


def drop(core, uid: int, nodes, temp: bool = False) -> list[str]:
    """askcat's own files among these, deleted for good, once the chats that had them are, or as a temporary one ends. All the others are left as they are. Which went. (Not to be called inside another
    transaction: each file's is its own, undone by itself)"""
    from corecat.storage.store import StoreError
    store, db, went = getattr(core, 'store', None), core.db, []
    if not store or not nodes or not (w := _who(core, uid)):
        return []
    for node in dict.fromkeys(nodes):
        try:
            # (looked at and deleted as one: nothing comes to use it in between, and nothing is left half done)
            with db.all_or_nothing():
                if moving(db, uid) or why_not(core, uid, node, chats(db, uid), temp):
                    raise _Stays
                # (corecat's own say too: refused, if another app has it or askcat only uses it. And only what this very call put in the trash is deleted from there: `purge` asks nothing)
                store.trash(w, node)
                store.purge(uid, node)
                for r in db.q('select ref from store_uses where node = ? and app = ?', node, APP):
                    store.unuse(w, node, r['ref'])
                db.run('delete from askcat_files where user_id = ? and node = ?', uid, node)
            went.append(node)
        except (_Stays, StoreError):
            continue
    return went


def end(core, uid: int, nodes, page: str | None = None):
    """A temporary chat's files. Those an ordinary chat has (it was kept, and that not said in time) are that one's from now on. `page`: the one it was in says it's over, and holds them no more"""
    from . import trash
    for n in {real(core.store, x) for x in nodes} if page else ():
        core.db.run('delete from askcat_held where user_id = ? and page = ? and node = ?', uid, page, n)
    if (data := chats(core.db, uid)) is None:
        return
    of = {real(core.store, x): cid for cid, c in data.items() for x in trash.nodes_of({cid: c})}
    kept = {n: of[r] for n in nodes if (r := real(core.store, n)) in of}
    for n, chat in kept.items():
        release(core, uid, [n], chat)
    drop(core, uid, [n for n in nodes if n not in kept], temp=True)


# ---------- where they're used ----------
def settle(core, uid: int) -> tuple[dict, list]:
    """Where the account's chats use files, told to the storage as they are now: one use a chat and file, by the chat's name (dbcat says it before such a file is trashed). Not of a file askcat may
    not read. Never deletes one. The files whose ids in the chats are old ones: {old: the one now};
    and those that aren't there any more (the page says so in the chat)"""
    from corecat.storage.store import StoreError
    from . import trash
    store, db = core.store, core.db
    # (as one, from the chats read to the last use let go of: a message and another settle between them, and this one would undo the newer's, and the right to read the file with it)
    with db.all_or_nothing():
        w = _who(core, uid)
        if not w or not readable(db) or moving(db, uid) or (data := chats(db, uid)) is None:
            return {}, []
        want, old, gone = {}, {}, set()
        for cid, c in data.items():
            for node in trash.nodes_of({cid: c}):
                nid = real(store, node)
                n = db.one('select * from store_nodes where id = ?', nid)
                if not n:
                    gone.add(node)
                elif nid != node:
                    old[node] = nid
                if n and n['kind'] == 'file' and n['account'] == uid and store.may(w, n, 'read'):
                    want[(nid, REF + cid)] = str(c.get('title') or '')[:300]
        now = {(u['node'], u['ref']): u for u in store.uses(w)}
        for (nid, ref), label in want.items():
            if (nid, ref) not in now or now[(nid, ref)]['label'] != label:
                try:
                    store.use(w, nid, ref, label)
                except StoreError:
                    pass  # (in the trash: said once it's back)
        for nid, ref in now:
            # (one a page has where no chat does yet stays used: with its last use goes the right to read it. A later settle lets go of it)
            if (nid, ref) not in want and ref.startswith(REF) and not _held(db, uid, nid):
                store.unuse(w, nid, ref)
    return old, sorted(gone)


def trashed(core, uid: int) -> list[str]:
    """The files the account's chats have that are in the trash now (a made file's step undone; put there by hand): their ids as the chats
    have them, for the page to show them so"""
    from . import trash
    db, store = core.db, core.store
    if not readable(db) or (data := chats(db, uid)) is None:
        return []
    out = []
    for node in sorted(trash.nodes_of(data)):
        n = db.one('select account, kind, trashed from store_nodes where id = ?', real(store, node))
        if n and n['account'] == uid and n['kind'] == 'file' and n['trashed']:
            out.append(node)
    return out


def tidy(core, left: float):
    """The temporary chats whose page is gone (silent so long); where every account's files are used; the notes of files that are gone. (May run before corecat's move is done, or after it
    failed: `drop` and `settle` look for themselves)"""
    if not getattr(core, 'store', None):
        return
    db, before = core.db, time.time() - left
    for u in db.q('select distinct user_id from askcat_files where temp = 1 and seen < ?', before):
        end(core, u['user_id'], [r['node'] for r in db.q('select node from askcat_files where user_id = ? and temp = 1 and seen < ?', u['user_id'], before)])
    forget(core)
    for u in db.q('select distinct user_id from sync_ops where app = ? union select user_id from sync_snapshots where app = ?', APP, APP):
        settle(core, u['user_id'])


# ---------- once, as 1.0.0-dev.21 first starts ----------
class _Read:
    """The database as the rest reads it (`one`, `q`: rows by name), over the connection a schema step is given"""

    def __init__(self, conn):
        self.conn = conn

    def q(self, sql, *args):
        cur = self.conn.execute(sql, args)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, tuple(r))) for r in cur.fetchall()]

    def one(self, sql, *args):
        return next(iter(self.q(sql, *args)), None)


def before_the_move(conn):
    """A schema step: run as the server starts, before corecat moves askcat's own space (apps/askcat) into My files, once, all of it or none. Files from before dev.20 have no note. Those that
    are askcat's beyond doubt get one: askcat's own by corecat's record (the person can move one of theirs into that space with dbcat: that one isn't), not touched since, no other app's,
    nothing of the same content in My files, and a chat says of it that it's `own`. The others stay without one, so askcat never deletes them. And dev.20's own notes are held to the same:
    none can be wrong (without `picks` corecat answers with no file that was there), but one that isn't sure is worth nothing"""
    from . import trash
    db = _Read(conn)
    if not knows(db):
        return
    for u in db.q("select account id from store_nodes where space = 'apps/askcat' and kind = 'file' union select user_id from askcat_files"):
        uid, own = u['id'], {}
        if (data := chats(db, uid)) is None:
            continue  # (what its chats have isn't known: nothing is noted for it, and while they can't be read nothing is deleted)
        for cid, c in data.items():
            for t in c.get('turns', []):
                for f in trash.own_files(t):
                    own.setdefault(f['node'], (cid, t.get('role')))
        noted = {r['node']: r for r in db.q('select * from askcat_files where user_id = ?', uid)}
        for n in db.q("select n.*, o.sha256, o.locked from store_nodes n left join store_objects o on o.id = n.object where n.account = ? and n.space = 'apps/askcat' and n.kind = 'file'", uid):
            sure = (n['sha256'] and not n['locked'] and n['trashed'] is None and _made_it(db, n) and _untouched(db, n) and not _others(db, [n['id']])
                    and not db.one("select 1 x from store_nodes where account = ? and space != 'apps/askcat' and object = ?", uid, n['object']))
            was = noted.pop(n['id'], None)
            if was and (not sure or was['sha256'] != n['sha256']):
                conn.execute('delete from askcat_files where user_id = ? and node = ?', (uid, n['id']))
            elif sure and not was and n['id'] in own:
                chat, role = own[n['id']]
                conn.execute('insert into askcat_files (user_id, node, sha256, why, chat, temp, seen, made) values (?, ?, ?, ?, ?, 0, ?, ?)',
                             (uid, n['id'], n['sha256'], 'picture' if role == 'assistant' else 'attachment', chat, n['made'], n['made']))
        for node in noted:  # (of a file that isn't there any more, or that the person moved out)
            conn.execute('delete from askcat_files where user_id = ? and node = ?', (uid, node))
