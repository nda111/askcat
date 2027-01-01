"""OpenCode's sessions in the terminal, as the launcher sends them after each run (apps/cli's sync.rs; task 51, way b): a read-only copy per
account, for askcat web's list ("In the terminal"). Each is its id, title, times, the last name of its folder (never a path: anything with a
'/' or a '\\' is refused) and its turns as text, capped here as the launcher caps them. Deleting one deletes askcat's copy only (the session
stays in OpenCode, and is sent again only once it changes). At most `MOST` per account: the ones changed longest ago go first."""
import json
import re
import time

MOST = 500
MAX_TURNS = 200
MAX_TEXT = 256 * 1024  # (the turns' text, all of it, in UTF-8: the launcher sends at most 200 KB)
MAX_BODY = 1024 * 1024
MOST_BYTES = 32 * 1024 * 1024  # (all of an account's, turns and search words, in UTF-8: past it, the ones changed longest ago go, as past MOST)
ID = re.compile(r'^[A-Za-z0-9_-]{1,100}\Z')
ROLES = ('person', 'answer')

SCHEMA = '''
create table if not exists askcat_terminal (
  user_id integer not null references users(id) on delete cascade,
  id text not null, title text not null, folder text not null,
  created real not null, updated real not null,
  turns text not null, -- (JSON: [{role, text, at}])
  cut integer not null default 0, -- (the earlier turns the launcher left out)
  words text not null, -- (title, folder and turns, lower case: what the list's search looks in)
  sent_at real not null,
  primary key (user_id, id));
create index if not exists askcat_terminal_by_time on askcat_terminal (user_id, updated);
'''


class No(Exception):
    def __init__(self, status: int, why: str):
        super().__init__(why)
        self.status = status


def _num(x, what) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not (0 <= x < 1e11):
        raise No(400, f'{what}: a time, in seconds')
    return float(x)


def _text(x, what, most) -> str:
    if not isinstance(x, str):
        raise No(400, f'{what}: text')
    return ''.join(c for c in x if c >= ' ' or c in '\n\t')[:most]


def checked(sid: str, body: dict) -> dict:
    """The session as it's kept, from what was sent; No for anything not as the launcher sends it"""
    if not isinstance(sid, str) or not ID.fullmatch(sid):
        raise No(400, 'not a session id')
    folder = body.get('folder', '')
    if not isinstance(folder, str) or '/' in folder or '\\' in folder:
        raise No(400, "folder: the last name of the folder only, never a path")
    turns = body.get('turns')
    if not isinstance(turns, list) or len(turns) > MAX_TURNS:
        raise No(400, f'turns: a list of at most {MAX_TURNS}')
    kept, size = [], 0
    for t in turns:
        if not isinstance(t, dict) or t.get('role') not in ROLES:
            raise No(400, 'a turn: {role: person or answer, text, at}')
        text = _text(t.get('text'), 'a turn', MAX_TEXT)
        size += len(text.encode())
        kept.append({'role': t['role'], 'text': text, 'at': _num(t.get('at', 0), 'at')})
    if size > MAX_TEXT:
        raise No(413, 'the turns are too long')
    cut = body.get('cut', 0)
    if isinstance(cut, bool) or not isinstance(cut, int) or cut < 0:
        raise No(400, 'cut: how many earlier turns were left out')
    title = _text(body.get('title', ''), 'title', 300).strip()
    created = _num(body.get('created', 0), 'created')
    folder = _text(folder, 'folder', 120).strip()
    return {'id': sid, 'title': title, 'folder': folder, 'created': created, 'updated': _num(body.get('updated', created), 'updated'),
            'turns': kept, 'cut': min(cut, 10**9)}


def put(db, uid: int, s: dict):
    words = ' '.join([s['title'], s['folder'], *(t['text'] for t in s['turns'])]).lower()
    with db.all_or_nothing():
        db.run('insert into askcat_terminal (user_id, id, title, folder, created, updated, turns, cut, words, sent_at) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) '
               'on conflict (user_id, id) do update set title = excluded.title, folder = excluded.folder, created = excluded.created, updated = excluded.updated, '
               'turns = excluded.turns, cut = excluded.cut, words = excluded.words, sent_at = excluded.sent_at',
               uid, s['id'], s['title'], s['folder'], s['created'], s['updated'], json.dumps(s['turns'], ensure_ascii=False), s['cut'], words, time.time())
        # (past the cap: the ones changed longest ago go, never the one just sent)
        db.run('delete from askcat_terminal where user_id = ? and id in (select id from askcat_terminal where user_id = ? and id != ? order by updated desc, id limit -1 offset ?)',
               uid, uid, s['id'], MOST - 1)
        # (and past so many bytes, all of them: the one just sent counted first, so it stays)
        db.run('delete from askcat_terminal where user_id = ? and id in (select id from (select id, sum(length(cast(turns as blob)) + length(cast(words as blob))) '
               'over (order by id = ? desc, updated desc, id rows unbounded preceding) total from askcat_terminal where user_id = ?) where total > ? and id != ?)',
               uid, s['id'], uid, MOST_BYTES, s['id'])


def _line(turns: list, q: str) -> str:
    """Where in the turns `q` is, as they're written: a few words around it"""
    for t in turns:
        text = re.sub(r'\s+', ' ', t['text'])
        at = text.lower().find(q)
        if at >= 0:
            start = max(0, at - 24)
            return ('…' if start else '') + text[start:at + len(q) + 40]
    return ''


def listing(db, uid: int, q: str = '') -> list[dict]:
    """The account's, the newest first, without their turns; `q`: those with all of its words, each with a line of where"""
    words = [w for w in q.lower().split() if w][:8]
    where, args = '', []
    for w in words:
        where += " and instr(words, ?) > 0"
        args.append(w)
    # (how many turns: counted by SQLite, so the turns are read only where a line is wanted from them)
    rows = db.q(f'select id, title, folder, created, updated, json_array_length(turns) n, cut from askcat_terminal where user_id = ?{where} order by updated desc, id limit ?', uid, *args, MOST)
    out = []
    for r in rows:
        one = {'id': r['id'], 'title': r['title'], 'folder': r['folder'], 'created': r['created'], 'updated': r['updated'], 'turns': (r['n'] or 0) + r['cut']}
        if words:
            title_has = all(w in (r['title'] or '').lower() for w in words)
            if title_has:
                one['line'] = ''
            else:
                t = db.one('select turns from askcat_terminal where user_id = ? and id = ?', uid, r['id'])
                one['line'] = _line(json.loads(t['turns']), words[0]) if t else ''
        out.append(one)
    return out


def one(db, uid: int, sid: str) -> dict | None:
    r = db.one('select id, title, folder, created, updated, turns, cut from askcat_terminal where user_id = ? and id = ?', uid, sid)
    if not r:
        return None
    return {'id': r['id'], 'title': r['title'], 'folder': r['folder'], 'created': r['created'], 'updated': r['updated'], 'turns': json.loads(r['turns']), 'cut': r['cut']}


def delete(db, uid: int, sid: str) -> bool:
    with db.all_or_nothing():
        there = db.one('select 1 x from askcat_terminal where user_id = ? and id = ?', uid, sid)
        db.run('delete from askcat_terminal where user_id = ? and id = ?', uid, sid)
    return bool(there)
