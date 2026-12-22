"""Each chat as a file to read: My files, AppData/askcat/chats/<chat>/chat.md, written by askcat anew once the chat has been quiet for a while (QUIET: each time keeps a whole copy as a version, for a month);
and the one way such a file goes, with its chat, at once.

made.py's `drop` can't be that way: it deletes only what hasn't changed since it was made and lies where pictures and attachments do, and a chat.md gets new versions, in a folder of its
chat's. So this is a second, narrower one, for this file alone. What it needs to know of corecat's tables it asks made.py's readers, unchanged; a corecat they don't know turns this off as well.

The file is the person's as soon as they've done anything with it, or anybody else has. askcat keeps a record of each it made: the node, the content it wrote last and when that was, and which of its versions
askcat wrote. `KEEPS` are the reasons it stays; any one is enough, and any doubt is one. Nothing but a file with such a record is ever looked at.

Only a chat the account has said is deleted takes its file along for good. One that's merely not there any more (`fate`: a copy of the chats that lost it, say, when the file may be the last of it) is given
a day to come back, and then its file goes to the trash, no further."""
import json
import time
from types import SimpleNamespace

from . import made

NAME, PLACE = 'chat.md', 'chats'
QUIET = 600.0        # (seconds with nothing new in a chat, before its file is written: once for each such quiet)
DAY = 86400.0
SCHEMA = """
create table if not exists askcat_chat_files (
  user_id integer not null references users(id) on delete cascade, chat text not null, node text not null,
  object text not null, changed real not null, -- (as askcat last wrote it: the content, and the time corecat gave that)
  wrote text not null,                         -- (JSON: the contents askcat has written to it, of those still kept as versions)
  theirs integer not null default 0,           -- (the person has had a hand in it: it's never askcat's to delete again)
  made real not null, primary key (user_id, chat));
create table if not exists askcat_chat_due ( -- (something new in a chat, not in its file yet)
  user_id integer not null references users(id) on delete cascade, chat text not null, at real not null, primary key (user_id, chat));
create table if not exists askcat_missing ( -- (a chat with files here that isn't among the account's chats, though none has said it's deleted: since when)
  user_id integer not null references users(id) on delete cascade, chat text not null, since real not null, primary key (user_id, chat));
"""
# (what's read of corecat's tables here, beside what made.py reads)
READS = {'store_versions': 'node object', 'store_uploads': 'replace parent expires', 'store_stars': 'node', 'store_shares': 'node', 'store_links': 'node', 'store_alias': 'old new',
         'store_nodes': 'id account space parent kind name name_locked object made changed trashed', 'store_objects': 'id size type sha256 locked', 'sync_ops': 'user_id app seq body'}


def knows(db) -> bool:
    """A corecat whose records made.py was gone through with, that has all that's read here: else nothing of this is done"""
    return made.knows(db) and all(set(cols.split()) <= {r['name'] for r in db.q(f'pragma table_info({t})')} for t, cols in READS.items())


# ---------- what has become of a chat ----------
def deleted(db, uid: int) -> set[str]:
    """The chats some browser (or the trash's own emptying) said are deleted for good, and that nothing has brought back since (a browser that was offline can): the word that was said of the one before isn't
    said of that"""
    last = {}
    for r in db.q("select seq, json_extract(body, '$.id') id from sync_ops where user_id = ? and app = 'askcat' and instr(body, '\"del\"') > 0 and json_valid(body) and json_extract(body, '$.k') = 'del'", uid):
        last[r['id']] = max(r['seq'], last.get(r['id'], 0))
    return {c for c, seq in last.items() if isinstance(c, str) and not db.one(
        "select 1 x from sync_ops where user_id = ? and app = 'askcat' and seq > ? and instr(body, ?) > 0 and json_valid(body) and json_extract(body, '$.k') in ('chat', 'group') and json_extract(body, '$.id') = ? limit 1", uid, seq, c, c)}


def watch(db, uid: int, data: dict, chats) -> dict[str, str]:
    """What has become of each of these that isn't there (see `fate`); and since when one is missing, put down, or let go of as it's there again"""
    gone = [c for c in chats if c not in data]
    for r in db.q('select chat from askcat_missing where user_id = ?', uid):
        if r['chat'] in data:
            db.run('delete from askcat_missing where user_id = ? and chat = ?', uid, r['chat'])
    said = deleted(db, uid) if gone else set()
    for c in gone:
        if c not in said:
            db.run('insert or ignore into askcat_missing (user_id, chat, since) values (?, ?, ?)', uid, c, time.time())
    return {c: fate(db, uid, c, data, said) for c in gone}


def fate(db, uid: int, chat: str, data: dict, said: set | None = None) -> str:
    """'there'; 'deleted', as was said; 'missing', only not there; 'lost': missing for a day"""
    if chat in data:
        return 'there'
    if chat in (deleted(db, uid) if said is None else said):
        return 'deleted'
    r = db.one('select since from askcat_missing where user_id = ? and chat = ?', uid, chat)
    return 'lost' if r and time.time() - r['since'] > DAY else 'missing'


def head(now: float) -> str:
    return f"<!-- Written by askcat at {time.strftime('%Y-%m-%d %H:%M', time.localtime(now))}, once the chat had been quiet for {int(QUIET // 60)} minutes; what was said since is not in it yet. What is changed here is written over. The chat itself is in askcat. -->"


def text(c: dict, now: float | None = None) -> str:
    day = lambda at: time.strftime('%Y-%m-%d %H:%M', time.localtime(at / 1000)) if isinstance(at, (int, float)) and 0 < at < 4e12 else ''
    out = [head(time.time() if now is None else now), f"# {' '.join(str(c.get('title') or 'Chat').split())}", f"{day(c.get('at'))} · {c.get('model') or ''}".strip(' ·')]
    if c.get('summary'):
        out.append(f"**Summary.** {c['summary']}")
    if c.get('notes'):
        out.append('**Notes**\n\n' + '\n'.join(f"- {day(n.get('at'))}: {n.get('text')}" for n in c['notes'] if isinstance(n, dict)))
    for t in sorted(c.get('turns') or [], key=lambda t: (t.get('at') or 0, t.get('role') != 'user')):
        mine = t.get('role') == 'user'
        out.append(f"---\n\n**{'You' if mine else 'askcat'}** · {day(t.get('at'))}" + ('' if mine or not t.get('model') else f" · {t['model']}"))
        if t.get('quote'):
            out.append('\n'.join('> ' + x for x in str(t['quote']).split('\n')))
        did = []
        for s in ((t.get('web') or {}).get('steps') or []):
            did.append(f"searched the web: {s.get('q')}" if s.get('k') == 'search' else f"read {s.get('url')}")
        for s in ((t.get('work') or {}).get('steps') or []):
            did.append(f"{str(s.get('k')).replace('_', ' ')}" + (f": `{' '.join(str(s['what']).split())[:200]}`" if s.get('what') else '') + (' (failed)' if s.get('state') == 'failed' else ' (taken back)' if s.get('undone') else ''))
        if did:
            out.append('\n'.join(f'- {x}' for x in did))
        if t.get('content'):
            out.append(str(t['content']).strip())
        files = [f.get('name') for f in [*(t.get('files') or []), *((t.get('work') or {}).get('files') or [])] if isinstance(f, dict)]
        if files:
            out.append('Files: ' + ', '.join(map(str, files)))
        if t.get('error'):
            out.append(f"(It failed: {t['error']})")
        elif t.get('stopped'):
            out.append('(Stopped.)')
    return '\n\n'.join(out) + '\n'


_ROW = 'select n.*, o.size, o.type, o.sha256, o.locked from store_nodes n left join store_objects o on o.id = n.object where n.id = ?'


def _versions(db, node: str) -> list[str]:
    return [r['object'] for r in db.q('select object from store_versions where node = ?', node)]


# ---------- written ----------
def due(core, uid: int, chat: str):
    """There's something new in this chat"""
    from .workspace import CHAT_ID
    if CHAT_ID.match(chat):
        core.db.run('insert or replace into askcat_chat_due (user_id, chat, at) values (?, ?, ?)', uid, chat, time.time())


def write_due(core, now: float | None = None) -> int:
    """The files of the chats that have been quiet long enough. A moment after each one's last answer (plugin.py), and every hour, for what a restart came between. How many were looked at"""
    db, now, n = core.db, time.time() if now is None else now, 0
    for r in db.q('select * from askcat_chat_due where at <= ?', now - QUIET):
        try:
            write(core, r['user_id'], r['chat'])
        except Exception as e:  # (no room, say: tried again with the next)
            print(f'askcat: a chat could not be written as a file: {type(e).__name__}')
            continue
        db.run('delete from askcat_chat_due where user_id = ? and chat = ? and at = ?', r['user_id'], r['chat'], r['at'])
        n += 1
    return n


def write(core, uid: int, chat: str):
    """The chat's file, as the chat is now; not of one that's in the trash or gone, nor (the caller sees to it) of a temporary one. On a thread"""
    from .workspace import CHAT_ID, Space, folder_of
    if not CHAT_ID.match(chat) or not getattr(core, 'store', None):
        return
    db, store = core.db, core.store
    with db.all_or_nothing():  # (the chat read and the file written as one: a chat deleted meanwhile gets no file again, and what's recorded is what was written)
        if not knows(db) or made.moving(db, uid) or not (c := (made.chats(db, uid) or {}).get(chat)) or c.get('trashed') or not c.get('turns'):
            return
        rec, at = db.one('select * from askcat_chat_files where user_id = ? and chat = ?', uid, chat), folder_of(core, uid, PLACE, chat, make=True)
        was = db.one('select id from store_nodes where parent = ? and name = ? collate nocase and trashed is null', at['id'], NAME)
        was = was and db.one(_ROW, was['id'])
        if was and (not rec or rec['node'] != was['id'] or was['kind'] != 'file' or was['locked']):
            return  # (one that's there and isn't askcat's: left as it is)
        wrote = json.loads(rec['wrote']) if was else []
        theirs = bool(was) and bool(rec['theirs'] or was['object'] != rec['object'] or was['changed'] != rec['changed'] or not set(_versions(db, was['id'])) <= set(wrote))
        new, body = text(c).encode('utf-8', 'replace'), lambda b: b.partition(b'\n')[2]
        if was and was['size'] < 50 << 20 and body(b''.join(store.read(store.object_of(made._who(core, uid), was['id'])))) == body(new):
            return  # (nothing new but the time)
        space = Space(core, uid, chat)
        space.folder = lambda make=False: at
        node = space.put(NAME, new, was)['id']
        n = db.one(_ROW, node)
        if not was and (made.merged(db, node) or not made._made_it(db, n) or not made._untouched(db, n)):
            return  # (not a new one of askcat's own, as corecat has it: no record)
        wrote = [*(x for x in wrote if x in _versions(db, node)), n['object']]
        db.run('insert or replace into askcat_chat_files (user_id, chat, node, object, changed, wrote, theirs, made) values (?, ?, ?, ?, ?, ?, ?, ?)',
               uid, chat, node, n['object'], n['changed'], json.dumps(list(dict.fromkeys(wrote))), int(theirs), rec['made'] if was else time.time())


# ---------- why it stays ----------
def _marked(db, up: list[str]) -> bool:
    """A star on the file or its chat's folder; a share or a link on it or any folder it's in"""
    q = ','.join('?' * len(up))
    return bool(db.one('select 1 x from store_stars where node in (?, ?)', *(up + up)[:2]) or any(db.one(f'select 1 x from {t} where node in ({q})', *up) for t in ('store_shares', 'store_links')))


def _placed(x) -> bool:
    up = x.store.path(x.n)
    return (x.n['name'] == NAME and x.n['space'] == 'files' and [p['name'].lower() for p in up[1:-1]] == [x.rec['chat'].lower(), PLACE, *made.PLACE[::-1]] and not any(p['name_locked'] for p in up))


def _named(x) -> bool:
    from . import trash
    return any(made.real(x.store, i) == x.n['id'] for i in trash.nodes_of(x.data))


KEEPS = {
    'a corecat not known': lambda x: not knows(x.db),
    "the files aren't all in My files yet": lambda x: made.moving(x.db, x.uid),
    'the chats could not be read': lambda x: x.data is None,
    'its chat is there': lambda x: x.rec['chat'] in x.data,
    'its chat is only missing': lambda x: fate(x.db, x.uid, x.rec['chat'], x.data) == 'missing',
    'no such file': lambda x: not x.n or x.n['account'] != x.uid or x.n['kind'] != 'file',
    'merged with one that was there': lambda x: bool(x.db.one('select 1 x from store_alias where old = ? or new = ?', x.rec['node'], x.rec['node'])),
    'not made by askcat, as corecat has it': lambda x: not made._made_it(x.db, x.n),
    'locked': lambda x: bool(x.n['locked'] or x.n['name_locked'] or not x.n['sha256']),
    'its content is not what askcat wrote last': lambda x: x.n['object'] != x.rec['object'],
    'named, moved or restored since': lambda x: x.n['changed'] != x.rec['changed'],
    'the person has edited it': lambda x: bool(x.rec['theirs']),
    'a version of it is not askcat\'s': lambda x: not set(_versions(x.db, x.n['id'])) <= set(json.loads(x.rec['wrote'])),
    'the person put it in the trash': lambda x: x.store.in_trash(x.n),
    'a new version of it is on its way': lambda x: bool(x.db.one('select 1 x from store_uploads where replace = ? and expires > ?', x.n['id'], time.time())),
    'it lies somewhere else': lambda x: not _placed(x),
    'starred, shared or linked': lambda x: _marked(x.db, [p['id'] for p in x.store.path(x.n)]),
    'used elsewhere': lambda x: made._others(x.db, [p['id'] for p in x.store.path(x.n)]),
    'a chat has it': _named,
    'a page has it': lambda x: made._held(x.db, x.uid, x.n['id']),
}


def why_not(core, uid: int, rec: dict, data: dict | None) -> str | None:
    """Why this chat's file isn't askcat's to delete; None: it is. `data`: the chats as they are now (`made.chats`, in the same transaction)"""
    x = SimpleNamespace(core=core, db=core.db, store=core.store, uid=uid, rec=rec, data=data, n=core.db.one(_ROW, rec['node']))
    return next((why for why, keeps in KEEPS.items() if keeps(x)), None)


# ---------- gone ----------
class _Stays(Exception):
    pass


def drop(core, uid: int, chats) -> int:
    """The files of these chats (said deleted, or lost: `watch`; asked again here of each), where nothing above keeps them: a deleted one's for good, with the chat's folder, if nothing at all is left in it;
    a lost one's to the trash. How many files"""
    from corecat.storage.store import StoreError
    store, db, went = getattr(core, 'store', None), core.db, 0
    if not store or not (who := made._who(core, uid)):
        return 0
    for chat in chats:
        try:
            # (looked at and deleted as one, as made.drop: only what this very call put in the trash is deleted from there, as `purge` asks nothing)
            with db.all_or_nothing():
                rec = db.one('select * from askcat_chat_files where user_id = ? and chat = ?', uid, chat)
                data = made.chats(db, uid) if rec else None
                if not rec or why_not(core, uid, rec, data):
                    raise _Stays
                folder = store.path(db.one(_ROW, rec['node']))[1]
                store.trash(who, rec['node'])
                db.run('delete from askcat_chat_files where user_id = ? and chat = ?', uid, rec['chat'])
                if fate(db, uid, chat, data) != 'deleted':
                    went += 1
                    continue
                store.purge(uid, rec['node'])
                # (nothing in it, what's in the trash from there included, nor on its way into it: deleting the folder would take it along)
                if (folder['changed'] == folder['made'] and not db.one('select 1 x from store_nodes where parent = ? or trashed_from = ?', folder['id'], folder['id'])
                        and not db.one('select 1 x from store_uploads where parent = ? and expires > ?', folder['id'], time.time()) and not _marked(db, [p['id'] for p in store.path(folder)]) and not made._others(db, [p['id'] for p in store.path(folder)])):
                    store.trash(who, folder['id'])
                    store.purge(uid, folder['id'])
            went += 1
        except (_Stays, StoreError):
            continue
    return went
