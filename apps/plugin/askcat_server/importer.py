"""Chats exported from other services, made askcat chats: ChatGPT's export (a zip with conversations.json and the files) and Claude's (a zip with conversations.json), or the bare conversations.json.

Read on the server alone: nothing of it goes to any model or outside service, and nothing is written to the memories. One reader for each service (`READERS`): another is one more.
- The export is read as it comes: the zip is checked first (no name out of its folder, none absolute, sizes as said and counted as read, nothing that unpacks to too much), and conversations.json
  one conversation at a time (`items`), never whole: hundreds of MB and thousands of chats are fine.
- Each conversation becomes a chat (`from`: the service and its id, so it's marked and found again), its messages turns, by their own times. ChatGPT's other branches (the tree in `mapping`;
  the one shown is the path to `current_node`) become askcat's branches: a group with the chat and each other path. System, tool and hidden messages are left out; code the model ran, what it printed,
  and what a page said are kept as text.
- Pictures and files in the zip become the chat's files (in My files, AppData/askcat and its Images, as an upload's and a drawing's are; noted as askcat's own as an upload is: made.py); those the export only names are said to be missing.
- Imported again: the same service and conversation is the same chat, its turns the same turns (their ids are made from theirs): unchanged, skipped; changed since, brought up to date; never twice.
  Those skipped are said to be in already, and the person may bring them again, as copies (`again`: ids of their own) in a group of their own.
- What an import brings (1.0.0-dev.32) is put in one new group of the chat list (`Job._group`: named by its source and day), never among the chats there already; a chat brought up to date stays where it is.
- askcat's own export (exporter.py; `_askcat`) comes back as it was: its groups inside that group, its chats, files and memories (marked with where they came from). The same export twice (its id in
  the manifest, kept in askcat_imported as the service 'askcat') is said to be in already, and brought again as another group only when the person says so."""
import hashlib
import io
import secrets
import tempfile
import uuid
import json
import mimetypes
import posixpath
import re
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

from . import exporter, made, memory

SCHEMA = '''
create table if not exists askcat_imported (
  user_id integer not null references users(id) on delete cascade, service text not null, conv text not null,
  chat text not null, updated real not null, at real not null,
  primary key (user_id, service, conv));
'''
MOST = 2048           # (MB: the largest export taken, [askcat] import_most)
RATIO = 200           # (what a member of the zip may unpack to, times its packed size, past 1 MB)
CHUNK = 1 << 20
ONE_MOST = 256 << 20  # (one conversation's JSON, at most)
FILE_MOST = 64 << 20  # (one picture or file of it)
TEXT_MOST = 200_000   # (letters of one turn: more is cut, and said)
BRANCHES = 20         # (a conversation's other paths kept, at most)
WHY_MOST = 50
KEPT_LEFT = 3600.0    # (seconds an export read is kept, for the person to say whether what's in already comes again)
ASKCAT_FILE_MOST = 1 << 30  # (one file of an askcat export)
LABEL = 'Imported from {name} {day}'


class Bad(Exception):
    """What can't be imported, in plain words (`code` for the page)"""

    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code = code


# ---------- the export, read as it comes ----------
def checked_zip(path: Path, most: int) -> zipfile.ZipFile | None:
    """The zip, if it is one and a sound one; None: not a zip (a bare conversations.json, perhaps)"""
    if not zipfile.is_zipfile(path):
        return None
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        raise Bad('zip', 'The zip file is broken.') from None
    total = 0
    for i in z.infolist():
        n = i.filename
        parts = n.replace('\\', '/').split('/')
        if n.startswith(('/', '\\')) or re.match(r'^[A-Za-z]:', n) or '..' in parts or '\0' in n:
            raise Bad('zip', f'The zip names a file out of its folder ({n[:80]}): not read.')
        if i.flag_bits & 0x1:
            raise Bad('zip', 'The zip is locked with a password.')
        total += i.file_size
        if i.file_size > (1 << 20) and i.file_size > RATIO * max(i.compress_size, 1):
            raise Bad('zip', 'The zip unpacks to far more than it is: not read.')
    if total > most * 4:
        raise Bad('zip', 'The zip unpacks to far more than it is: not read.')
    return z


def _limited(f, size: int, most: int):
    """A member's bytes as read, never more than it said it was (a zip that lies about it is stopped)"""
    left = min(size, most)
    while True:
        b = f.read(min(CHUNK, left + 1))
        if not b:
            return
        if len(b) > left:
            raise Bad('zip', 'A file in the zip is bigger than it says: not read.')
        left -= len(b)
        yield b


def items(chunks, said=lambda n: None):
    """The elements of a JSON array, one by one, from its text in pieces (bytes): what's held is one element and a piece. `said`: bytes read so far"""
    dec, buf, at, read, more = json.JSONDecoder(), '', 0, 0, iter(chunks)
    tail = b''

    def grow(n=1) -> bool:
        nonlocal buf, at, read, tail
        got = False
        for _ in range(n):
            b = next(more, None)
            if b is None:
                break
            read += len(b)
            said(read)
            b, tail = tail + b, b''
            # (a letter cut between two pieces waits for its other half)
            try:
                s = b.decode('utf-8')
            except UnicodeDecodeError as e:
                if e.start >= len(b) - 3:
                    s, tail = b[:e.start].decode('utf-8'), b[e.start:]
                else:
                    raise Bad('json', 'conversations.json is not text.') from None
            buf, at, got = buf[at:] + s, 0, True
        return got

    def skip():
        nonlocal at
        while True:
            while at < len(buf) and buf[at] in ' \t\r\n':
                at += 1
            if at < len(buf) or not grow():
                return
    skip()
    if buf[at:at + 1] == '\ufeff':
        at += 1
        skip()
    if buf[at:at + 1] != '[':
        raise Bad('json', 'conversations.json is not a list of conversations.')
    at += 1
    first = True
    while True:
        skip()
        if at >= len(buf):
            raise Bad('json', 'conversations.json ends too soon.')
        if buf[at] == ']':
            return
        if not first:
            if buf[at] != ',':
                raise Bad('json', 'conversations.json is broken.')
            at += 1
            skip()
        first, tries = False, 1
        while True:
            try:
                x, end = dec.raw_decode(buf, at)
                break
            except ValueError:
                if len(buf) - at > ONE_MOST:
                    raise Bad('json', 'A conversation in conversations.json is too big.') from None
                # (more of it: as much again each time, so that a long one isn't read over and over)
                if not grow(tries):
                    raise Bad('json', 'conversations.json is broken, or ends too soon.') from None
                tries *= 2
        at = end
        yield x


# ---------- what a conversation comes to ----------
class Msg:
    __slots__ = ('id', 'role', 'text', 'at', 'model', 'files', 'missing')

    def __init__(self, id, role, at, model=''):
        self.id, self.role, self.at, self.model, self.text, self.files, self.missing = id, role, at, model, [], [], []


class Conv:
    def __init__(self, service, id, title, created, updated):
        self.service, self.id, self.title, self.created, self.updated = service, id, title, created, updated
        self.main: list[Msg] = []
        self.branches: list[tuple[str, list[Msg]]] = []  # ((its leaf, its turns))


def _ms(x) -> int:
    """A time as ms: seconds (ChatGPT) or ISO text (Claude); 0 not known"""
    if isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0:
        return int(x * 1000)
    if isinstance(x, str) and x:
        try:
            return int(datetime.fromisoformat(x.replace('Z', '+00:00')).timestamp() * 1000)
        except ValueError:
            return 0
    return 0


def _s(x) -> str:
    return x if isinstance(x, str) else ''


def _fence(text: str, lang: str = '') -> str:
    ticks = '```'
    while ticks in text:
        ticks += '`'
    return f'{ticks}{lang}\n{text.rstrip()}\n{ticks}'


# ChatGPT: conversations.json is a list of {id | conversation_id, title, create_time, update_time, mapping: {node: {message, parent, children}}, current_node}
def _gpt_parts(m: dict, turn: Msg):
    c = m.get('content') if isinstance(m.get('content'), dict) else {}
    kind, role = c.get('content_type'), (m.get('author') or {}).get('role')
    if kind in ('text', 'multimodal_text'):
        for p in c.get('parts') or []:
            if isinstance(p, str):
                if p.strip():
                    turn.text.append(p)
            elif isinstance(p, dict) and p.get('content_type') == 'image_asset_pointer':
                turn.files.append(('', _s(p.get('asset_pointer'))))
            elif isinstance(p, dict) and isinstance(p.get('text'), str) and p['text'].strip():
                turn.text.append(p['text'])
    elif kind == 'code' and role == 'assistant' and _s(c.get('text')).strip():  # (code it ran)
        turn.text.append(_fence(c['text'], 'python' if (c.get('language') in (None, 'unknown', 'python')) else _s(c.get('language'))))
    elif kind == 'execution_output' and _s(c.get('text')).strip():  # (what that printed)
        turn.text.append(_fence(c['text'][:20_000]))
    elif kind in ('tether_browsing_display', 'tether_quote'):  # (a page it read, as plainly as it's there)
        said = _s(c.get('result')) or _s(c.get('text'))
        head = ' '.join(x for x in (_s(c.get('title')), _s(c.get('url'))) if x)
        if said.strip() or head:
            turn.text.append('> ' + '\n> '.join((head + '\n' + said[:4000]).strip().splitlines()))
    for a in (m.get('metadata') or {}).get('attachments') or []:
        if isinstance(a, dict) and (a.get('id') or a.get('name')):
            turn.files.append((_s(a.get('name')), _s(a.get('id'))))


def chatgpt(x: dict) -> Conv:
    mapping = x.get('mapping')
    if not isinstance(mapping, dict):
        raise Bad('shape', 'no messages')
    cid = _s(x.get('conversation_id')) or _s(x.get('id'))
    if not cid:
        raise Bad('shape', 'no id')
    conv = Conv('chatgpt', cid, _s(x.get('title')).strip(), _ms(x.get('create_time')), _ms(x.get('update_time')))

    def path_to(leaf: str) -> list[str]:
        out, seen = [], set()
        while leaf in mapping and leaf not in seen and len(out) < 100_000:
            seen.add(leaf)
            out.append(leaf)
            leaf = (mapping[leaf] or {}).get('parent')
        return out[::-1]

    def turns_of(path: list[str]) -> list[Msg]:
        out: list[Msg] = []
        for nid in path:
            m = (mapping.get(nid) or {}).get('message')
            if not isinstance(m, dict):
                continue
            role, meta = (m.get('author') or {}).get('role'), m.get('metadata') or {}
            if role == 'system' or meta.get('is_visually_hidden_from_conversation') or (m.get('content') or {}).get('content_type') in ('thoughts', 'reasoning_recap', 'user_editable_context', 'model_editable_context'):
                continue
            if role == 'user':
                t = Msg(_s(m.get('id')) or nid, 'user', _ms(m.get('create_time')))
                _gpt_parts(m, t)
                if t.text or t.files:
                    out.append(t)
            elif role in ('assistant', 'tool'):
                # (the model's words, the code it ran, what that printed, a picture it drew: one answer till the person speaks again)
                if not out or out[-1].role != 'assistant':
                    out.append(Msg(_s(m.get('id')) or nid, 'assistant', _ms(m.get('create_time'))))
                t = out[-1]
                t.model = t.model or _s(meta.get('model_slug'))
                _gpt_parts(m, t)
        return [t for t in out if t.text or t.files or t.role == 'user']

    current = _s(x.get('current_node'))
    leaves = [k for k, v in mapping.items() if isinstance(v, dict) and not v.get('children')]
    if current not in mapping:
        current = max(leaves, key=lambda k: ((mapping[k].get('message') or {}).get('create_time') or 0), default='')
    conv.main = turns_of(path_to(current))
    main_ids = [t.id for t in conv.main]
    for leaf in leaves:
        if leaf == current or len(conv.branches) >= BRANCHES:
            continue
        turns = turns_of(path_to(leaf))
        if turns and [t.id for t in turns] != main_ids[:len(turns)]:
            conv.branches.append((leaf, turns))
    if not conv.title:
        conv.title = next((' '.join(t.text)[:60] for t in conv.main if t.role == 'user' and t.text), '') or 'ChatGPT'
    return conv


# Claude: conversations.json is a list of {uuid, name, created_at, updated_at, chat_messages: [{uuid, sender, text, content: [...], created_at, attachments, files}]}
def claude(x: dict) -> Conv:
    msgs = x.get('chat_messages')
    if not isinstance(msgs, list) or not _s(x.get('uuid')):
        raise Bad('shape', 'no messages')
    conv = Conv('claude', x['uuid'], _s(x.get('name')).strip(), _ms(x.get('created_at')), _ms(x.get('updated_at')))
    for m in msgs:
        if not isinstance(m, dict) or m.get('sender') not in ('human', 'assistant'):
            continue
        t = Msg(_s(m.get('uuid')) or str(len(conv.main)), 'user' if m['sender'] == 'human' else 'assistant', _ms(m.get('created_at')))
        blocks = m.get('content') if isinstance(m.get('content'), list) else []
        for b in blocks:
            if not isinstance(b, dict):
                continue
            if b.get('type') == 'text' and _s(b.get('text')).strip():
                t.text.append(b['text'])
            elif b.get('type') == 'tool_result':  # (what a tool gave: as plain text, when it's that)
                said = '\n'.join(_s(c.get('text')) for c in b.get('content') or [] if isinstance(c, dict) and c.get('type') == 'text')
                if said.strip():
                    t.text.append('> ' + '\n> '.join(said[:4000].splitlines()))
        if not t.text and _s(m.get('text')).strip():
            t.text.append(m['text'])
        for a in m.get('attachments') or []:
            if isinstance(a, dict) and _s(a.get('extracted_content')).strip():
                t.text.append(f"{_s(a.get('file_name')) or 'Attachment'}:\n" + _fence(a['extracted_content'][:100_000]))
            elif isinstance(a, dict) and a.get('file_name'):
                t.missing.append(_s(a['file_name']))
        for f in m.get('files') or []:
            if isinstance(f, dict) and (f.get('file_name') or f.get('file_uuid')):
                t.missing.append(_s(f.get('file_name')) or _s(f.get('file_uuid')))
        if t.text or t.missing:
            conv.main.append(t)
    if not conv.title:
        conv.title = next((' '.join(t.text)[:60] for t in conv.main if t.role == 'user' and t.text), '') or 'Claude'
    return conv


READERS = {'chatgpt': (lambda x: 'mapping' in x, chatgpt), 'claude': (lambda x: 'chat_messages' in x, claude)}
NAMES = {'chatgpt': 'ChatGPT', 'claude': 'Claude', 'askcat': 'askcat'}


def service_of(x) -> str | None:
    return next((k for k, (sees, _) in READERS.items() if isinstance(x, dict) and sees(x)), None)


# ---------- into askcat's chats ----------
def _id(*parts) -> str:
    """An id made from the export's own: the same each time it's imported"""
    h = hashlib.sha256('\0'.join(map(str, parts)).encode()).hexdigest()
    return f'{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}'


class Files:
    """The zip's files, found by the names a conversation gives them (ChatGPT: file-service://file-ABC, sediment://file_00…: the file's name begins with it)"""

    def __init__(self, z: zipfile.ZipFile | None):
        self.z = z
        self.names = sorted((posixpath.basename(i.filename), i) for i in z.infolist() if not i.is_dir() and posixpath.basename(i.filename) != 'conversations.json') if z else []

    def find(self, ref: str, name: str = ''):
        key = ref.rsplit('/', 1)[-1] if ref else ''
        for want in (key, name):
            if not want:
                continue
            import bisect
            i = bisect.bisect_left(self.names, (want,))
            while i < len(self.names) and self.names[i][0].startswith(want):
                rest = self.names[i][0][len(want):]
                if not rest or rest[0] in '-._ ':
                    return self.names[i][1]
                i += 1
        return None

    def read(self, info) -> bytes:
        with self.z.open(info) as f:
            return b''.join(_limited(f, info.file_size, FILE_MOST))


class Job:
    """One account's import, on a thread: how far, what came of it, stopped when asked.
    `again`: the person said to bring again what's in already: all of an askcat export ({'all': True}), or these conversations of another service's ({'convs': [...]}); copies with ids of their own"""

    def __init__(self, core, uid: int, created_at: float, path: Path, node: str | None, own: bool, notify, label: str = LABEL, day: str = '', again: dict | None = None, memories: bool = True):
        self.core, self.uid, self.created_at, self.path, self.node, self.own, self.notify = core, uid, created_at, path, node, own, notify
        self.label, self.day, self.again, self.memories = label or LABEL, day or time.strftime('%Y-%m-%d'), again, memories
        self.salt = '' if again is None else secrets.token_hex(8)
        self.stop = threading.Event()
        self.state = {'state': 'reading', 'service': None, 'size': 0, 'read': 0, 'added': 0, 'updated': 0, 'skipped': 0, 'failed': 0, 'files': 0, 'missing': 0, 'why': [], 'error': None, 'code': None, 'at': time.time(),
                      'group': None, 'title': None, 'known': 0, 'again': again is not None, 'kept': False, 'memories': 0, 'memories_left': 0, 'export': None}
        self.head_told, self.chats, self.group = 0.0, None, None
        self.known: list[str] = []      # (conversations skipped as in already: what `again` would bring)
        self.lock, self.ended, self.timer = threading.Lock(), False, None

    def view(self) -> dict:
        return dict(self.state, why=list(self.state['why']))

    def _fail(self, title, why):
        self.state['failed'] += 1
        if len(self.state['why']) < WHY_MOST:
            self.state['why'].append({'title': (title or '')[:120], 'why': why})

    def run(self):
        keep = False
        try:
            z = checked_zip(self.path, MOST << 20)
            if z and (man := _manifest(z)) is not None:
                keep = self._askcat(z, man)
                return
            if z:
                info = min((i for i in z.infolist() if posixpath.basename(i.filename) == 'conversations.json'), key=lambda i: i.filename.count('/'), default=None)
                if not info:
                    raise Bad('none', 'There is no conversations.json in the zip: is it an export of ChatGPT, Claude or askcat?')
                self.state['size'] = info.file_size
                f = z.open(info)
                chunks = _limited(f, info.file_size, MOST << 22)
            else:
                f = open(self.path, 'rb')
                self.state['size'] = self.path.stat().st_size
                chunks = iter(lambda: f.read(CHUNK), b'')
            files = Files(z)
            wanted = set((self.again or {}).get('convs') or [])
            with f:
                for x in items(chunks, lambda n: self.state.__setitem__('read', n)):
                    if self.stop.is_set():
                        self.state['state'] = 'stopped'
                        break
                    if not made.readable(self.core.db) or not self._here():
                        self.state['state'] = 'stopped'
                        break
                    service = service_of(x)
                    title = _s(x.get('title') or x.get('name')) if isinstance(x, dict) else ''
                    if not service:
                        self._fail(title, 'not a conversation of ChatGPT or Claude')
                        continue
                    if self.state['service'] not in (None, service):
                        self._fail(title, 'another service in the same file')
                        continue
                    self.state['service'] = service
                    try:
                        conv = READERS[service][1](x)
                    except Bad as e:
                        self._fail(title, str(e))
                        continue
                    if self.again is not None and conv.id not in wanted:
                        continue
                    self._keep(conv, files)
            if self.state['state'] == 'reading':
                if self.state['service'] or not self.state['failed']:
                    self.state['state'] = 'done'
                    # (some in already: the file is kept a while, for them to be brought again if the person says so)
                    keep = bool(self.known) and self.again is None
                else:
                    self.state.update(state='failed', error='Nothing in it is a conversation of ChatGPT or Claude.', code='none')
        except Bad as e:
            self.state.update(state='failed', error=str(e), code=e.code)
        except (OSError, zipfile.BadZipFile, EOFError) as e:
            self.state.update(state='failed', error=f'The export could not be read ({type(e).__name__}).', code='read')
        finally:
            self.state['at'] = time.time()
            self.state['kept'] = keep
            self._head(True)
            if keep:
                self.timer = threading.Timer(KEPT_LEFT, self.end)
                self.timer.daemon = True
                self.timer.start()
            else:
                self.end()
            made.settle(self.core, self.uid)

    def end(self, handed: bool = False):
        """The export read is let go of (`handed`: to another job, which ends it in turn): gone from the server's disk, and the copy the page put in My files for it"""
        with self.lock:
            if self.ended:
                return
            self.ended = True
            if self.timer:
                self.timer.cancel()
        self.state['kept'] = False
        if handed:
            return
        self.path.unlink(missing_ok=True)
        # (an export uploaded for this, from this computer: askcat's own, gone once it's read; one picked from My files stays)
        if self.node and self.own:
            made.drop(self.core, self.uid, [self.node])

    def _here(self) -> bool:
        r = self.core.db.one('select created_at from users where id = ?', self.uid)
        return bool(r) and r['created_at'] == self.created_at

    def _live(self) -> dict:
        if self.chats is None:
            from . import trash
            self.chats = dict(trash.chats_of(self.core.db, self.uid))  # (those in the trash too: one there is there, and isn't made again under its id)
        return self.chats

    # ---------- the import's own group ----------
    def _group(self, service: str) -> str:
        """The new group what this import brings goes in, at the top of the list: made with the first thing put in it"""
        if self.group:
            return self.group
        name = NAMES.get(service, service)
        try:
            title = self.label.format(name=name, day=self.day)
        except (KeyError, IndexError, ValueError):
            title = LABEL.format(name=name, day=self.day)
        top = [c.get('rank') for c in self._live().values() if c.get('parent') is None and not c.get('trashed') and isinstance(c.get('rank'), (int, float))]
        self.group = str(uuid.uuid4())
        self._write([{'k': 'group', 'id': self.group, 'title': title[:300], 'at': int(time.time() * 1000)}, {'k': 'place', 'id': self.group, 'parent': None, 'rank': min([0, *top]) - 1}])
        self.chats[self.group] = {'id': self.group, 'kind': 'group', 'title': title}
        self.state.update(group=self.group, title=title[:300])
        return self.group

    # ---------- one conversation ----------
    def _keep(self, conv: Conv, files: Files):
        db, uid = self.core.db, self.uid
        copy = self.again is not None
        was = None if copy else db.one('select chat, updated from askcat_imported where user_id = ? and service = ? and conv = ?', uid, conv.service, conv.id)
        there = bool(was) and was['chat'] in self._live()
        if there and was['updated'] >= conv.updated:
            self.state['skipped'] += 1
            self.state['known'] += 1
            self.known.append(conv.id)
            return
        if not conv.main:
            self._fail(conv.title, 'no messages to keep')
            return
        salt = (self.salt,) if copy else ()
        chat = _id(conv.service, conv.id, *salt)
        ops = []
        at = max(conv.updated, conv.created, max((t.at for t in conv.main), default=0)) or int(time.time() * 1000)
        name = NAMES[conv.service]
        made_ = {}

        def turns(cid: str, msgs: list[Msg], branch: str = ''):
            last = conv.created or at
            for t in msgs:
                last = t.at = max(t.at or last, last)  # (a turn with no time: just after the one before)
                kept, missing = [], list(t.missing)
                for fname, ref in t.files:
                    info = files.find(ref, fname)
                    if not info:
                        missing.append(fname or ref.rsplit('/', 1)[-1] or 'file')
                        continue
                    node = made_.get(info.filename) or self._file(files, info, cid, conv)
                    if node:
                        made_[info.filename] = node
                        kept.append(node)
                    else:
                        missing.append(fname or posixpath.basename(info.filename))
                text = '\n\n'.join(t.text)
                if len(text) > TEXT_MOST:
                    text = text[:TEXT_MOST] + '\n\n[…]'
                turn = {'id': _id(conv.service, conv.id, branch, t.id, *salt), 'role': t.role, 'content': text, 'at': t.at,
                        **({'model': f"{conv.service}/{t.model or name}"} if t.role == 'assistant' else {}), **({'files': kept} if kept else {}), **({'missing': missing[:50]} if missing else {})}
                self.state['missing'] += len(missing)
                ops.append({'k': 'turn', 'chat': cid, 'turn': turn})
        frm = {'service': conv.service, 'id': conv.id}
        ops.append({'k': 'chat', 'id': chat, 'title': conv.title[:300], 'model': '', 'at': at, 'named': True, 'from': frm})
        turns(chat, conv.main)
        top = chat
        if conv.branches:
            group = top = _id(conv.service, conv.id, 'group', *salt)
            ops.append({'k': 'group', 'id': group, 'title': conv.title[:300], 'at': at, 'branchOf': chat})
            ops.append({'k': 'place', 'id': chat, 'parent': group, 'rank': 0})
            for n, (leaf, msgs) in enumerate(conv.branches, 1):
                bid = _id(conv.service, conv.id, leaf, *salt)
                ops.append({'k': 'chat', 'id': bid, 'title': f'{conv.title[:280]} ({n + 1})', 'model': '', 'at': max((t.at for t in msgs), default=at) or at, 'named': True, 'from': {**frm, 'branch': leaf}})
                ops.append({'k': 'place', 'id': bid, 'parent': group, 'rank': n})
                turns(bid, msgs, leaf)
        if not there:  # (a new one, in the import's group; one brought up to date stays where it is)
            ops.append({'k': 'place', 'id': top, 'parent': self._group(conv.service), 'rank': -at})
        self._write(ops, again=bool(was) and not there)
        self._live()[chat] = {'id': chat}
        if not copy:
            with db.lock:
                db.run('insert into askcat_imported (user_id, service, conv, chat, updated, at) values (?, ?, ?, ?, ?, ?) on conflict (user_id, service, conv) do update set chat = excluded.chat, updated = excluded.updated, at = excluded.at',
                       uid, conv.service, conv.id, chat, conv.updated, time.time())
        self.state['updated' if there else 'added'] += 1

    def _file(self, files: Files, info, chat: str, conv: Conv) -> dict | None:
        try:
            data = files.read(info)
        except (Bad, OSError, zipfile.BadZipFile):
            return None
        return self._put(data, posixpath.basename(info.filename)[:200], chat)

    def _put(self, data, name: str, chat: str, kind: str = '') -> dict | None:
        """A file of the export, made one of the chat's (bytes, or where they are on the disk)"""
        from corecat.storage.store import StoreError
        head = data[:16] if isinstance(data, bytes) else Path(data).open('rb').read(16)
        kind = kind or mimetypes.guess_type(name)[0] or ('image/png' if head[:8] == b'\x89PNG\r\n\x1a\n' else 'image/jpeg' if head[:3] == b'\xff\xd8\xff' else 'image/webp' if head[8:12] == b'WEBP' else 'application/octet-stream')
        try:
            put_at = time.time()
            n = self.core.store.ingest(self.uid, 'askcat', data, name, type=kind, folder=(made.IMAGES,) if kind.startswith('image/') else ())  # (where askcat's own files are: made._in_place)
        except StoreError:
            return None
        own = made.note(self.core, self.uid, n['id'], 'attachment', chat, since=put_at)
        self.state['files'] += 1
        size = len(data) if isinstance(data, bytes) else Path(data).stat().st_size
        return {'node': n['id'], 'name': n.get('name') or name, 'type': kind, 'size': size, **({'own': True} if own else {})}

    # ---------- askcat's own export ----------
    def _askcat(self, z: zipfile.ZipFile, man: dict) -> bool:
        """An askcat export, back as it was, in a group of its own. Whether the file is kept (it's in already, and the person is asked)"""
        db, uid = self.core.db, self.uid
        eid = man['id']
        self.state['service'] = 'askcat'
        was = db.one("select chat, at from askcat_imported where user_id = ? and service = 'askcat' and conv = ?", uid, eid)
        if was and self.again is None and was['chat'] in self._live() and not self._live()[was['chat']].get('trashed'):
            self.state.update(state='known', export={'at': was['at'], 'group': was['chat'], 'title': str(self._live()[was['chat']].get('title') or '')[:300], 'made': man.get('made')})
            return True
        names = {i.filename: i for i in z.infolist() if not i.is_dir()}
        members = sorted(n for n in names if re.fullmatch(r'chats/[^/]{1,64}\.json', n))
        self.state['size'] = sum(names[n].file_size for n in members) or 1
        salt = (eid, self.salt) if self.salt else (eid,)
        nid = lambda old: _id('askcat', *salt, old)
        group = self._group('askcat')
        made_: dict[str, dict | None] = {}

        def file(ref, cid) -> dict | None:
            sha = ref.get('file') if isinstance(ref, dict) else None
            if not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{64}', sha):
                return None
            if sha not in made_:
                made_[sha] = self._member(z, names.get(f'files/{sha}'), sha, str(ref.get('name') or 'file')[:200], _s(ref.get('type')), cid)
            got = made_[sha]
            return got and {**got, 'name': _s(ref.get('name'))[:200] or got['name'], **{k: ref[k] for k in ('tool',) if isinstance(ref.get(k), str)}, **({'args': ref['args']} if isinstance(ref.get('args'), dict) else {})}

        # (the groups, each after the one it's in)
        try:
            groups = json.loads(b''.join(_limited(z.open(names['groups.json']), names['groups.json'].file_size, ONE_MOST))) if 'groups.json' in names else []
        except ValueError:
            raise Bad('json', 'The export\'s list of groups is broken.') from None
        groups = [g for g in groups if isinstance(g, dict) and isinstance(g.get('id'), str)] if isinstance(groups, list) else []
        ids = {g['id'] for g in groups}
        ops = []
        for g in groups:
            new = nid(g['id'])
            ops.append({'k': 'group', 'id': new, 'title': _s(g.get('title'))[:300] or 'Group', 'at': _num(g.get('at')) or int(time.time() * 1000), **({'branchOf': nid(g['branchOf'])} if isinstance(g.get('branchOf'), str) else {})})
            ops.append({'k': 'place', 'id': new, 'parent': nid(g['parent']) if g.get('parent') in ids else group, 'rank': _num(g.get('rank'), -(_num(g.get('at')) or 0))})
            if g.get('fav') is True:
                ops.append({'k': 'fav', 'id': new, 'fav': True})
        if ops:
            self._write(ops)
        # (the chats, one by one)
        chats: dict[str, str] = {}
        for n in members:
            if self.stop.is_set() or not made.readable(db) or not self._here():
                self.state['state'] = 'stopped'
                break
            info = names[n]
            try:
                c = json.loads(b''.join(_limited(z.open(info), info.file_size, ONE_MOST)))
            except (ValueError, Bad):
                self._fail(n, 'not a chat askcat can read')
                continue
            finally:
                self.state['read'] += info.file_size
            if not isinstance(c, dict) or not isinstance(c.get('id'), str) or not isinstance(c.get('turns'), list):
                self._fail(n, 'not a chat askcat can read')
                continue
            cid = nid(c['id'])
            ops = _chat_ops(c, cid, nid(c['parent']) if c.get('parent') in ids else group, lambda ref: file(ref, cid), self.state)
            self._write(ops)
            chats[c['id']] = cid
            self._live()[cid] = {'id': cid}
            self.state['added'] += 1
        # (what was remembered, marked with where it came from)
        if self.state['state'] == 'reading' and self.memories and 'memories.json' in names:
            try:
                mems = json.loads(b''.join(_limited(z.open(names['memories.json']), names['memories.json'].file_size, ONE_MOST)))
            except (ValueError, Bad):
                mems = []
            came = {'service': 'askcat', 'at': int(time.time() * 1000), 'group': group}
            for m in mems if isinstance(mems, list) else []:
                if not isinstance(m, dict):
                    continue
                said = memory.bring(db, uid, {**m, 'chat': chats.get(m.get('chat')), 'turn': m.get('turn') if m.get('chat') in chats else None}, came)
                self.state['memories' if said == 'added' else 'memories_left'] += 1
        if self.state['state'] == 'reading':
            self.state['state'] = 'done'
        with db.lock:
            db.run("insert into askcat_imported (user_id, service, conv, chat, updated, at) values (?, 'askcat', ?, ?, ?, ?) on conflict (user_id, service, conv) do update set chat = excluded.chat, updated = excluded.updated, at = excluded.at",
                   uid, eid, group, _num(man.get('made')) or 0, time.time())
        return False

    def _member(self, z: zipfile.ZipFile, info, sha: str, name: str, kind: str, chat: str) -> dict | None:
        """A file of an askcat export, by its content: copied out of the zip to the disk as it's read (never all of it in memory), checked to be what it's named, then made the chat's"""
        if info is None or info.file_size > ASKCAT_FILE_MOST:
            return None
        fd, tmp = tempfile.mkstemp(prefix=f'{self.uid}-', suffix='.file', dir=self.path.parent)
        try:
            h = hashlib.sha256()
            with open(fd, 'wb') as out, z.open(info) as f:
                for b in _limited(f, info.file_size, ASKCAT_FILE_MOST):
                    if self.stop.is_set():
                        return None
                    h.update(b)
                    out.write(b)
            if h.hexdigest() != sha:
                return None
            return self._put(tmp, name, chat, kind if re.fullmatch(r'[\w.+-]+/[\w.+-]+', kind or '') else '')
        except (Bad, OSError, zipfile.BadZipFile):
            return None
        finally:
            Path(tmp).unlink(missing_ok=True)

    def _write(self, ops: list, again: bool = False):
        """As changes to the account's chats, as the page's own, each once (written again only if it's another)"""
        db, core, uid = self.core.db, self.core, self.uid
        with db.lock:
            for op in ops:
                body = json.dumps(op, separators=(',', ':'), ensure_ascii=False)
                # (the same change once; a chat deleted since and imported again: all of it anew)
                oid = 'import-' + hashlib.sha256(body.encode() + (str(time.time_ns()).encode() if again else b'')).hexdigest()[:40]
                if db.one('select 1 from sync_ops where user_id = ? and app = ? and op_id = ?', uid, 'askcat', oid):
                    continue
                db.run('insert into sync_ops (user_id, app, seq, op_id, device, at, body) values (?, ?, ?, ?, ?, ?, ?)',
                       uid, 'askcat', core.sync_head(uid, 'askcat') + 1, oid, 'askcat-import', time.time(), body)
        self._head()

    def _head(self, now=False):
        if now or time.monotonic() - self.head_told > 0.5:
            self.head_told = time.monotonic()
            self.notify()


def _num(x, default=None):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e16 else default


def _manifest(z: zipfile.ZipFile) -> dict | None:
    """An askcat export's manifest (None: the zip isn't one)"""
    try:
        info = z.getinfo('manifest.json')
    except KeyError:
        return None
    try:
        man = json.loads(b''.join(_limited(z.open(info), info.file_size, 1 << 20)))
    except (ValueError, Bad):
        return None
    if not isinstance(man, dict) or man.get('format') != exporter.FORMAT:
        return None
    if not isinstance(man.get('version'), int) or man['version'] > exporter.VERSION:
        raise Bad('version', 'This export was made by a newer askcat: update askcat on this server first.')
    if not isinstance(man.get('id'), str) or not 0 < len(man['id']) <= 64:
        raise Bad('shape', 'The export has no id.')
    return man


_ROLES = ('user', 'assistant')


def _chat_ops(c: dict, cid: str, parent: str, file, state: dict) -> list:
    """A chat of an askcat export, as changes to the account's chats (only what an export has, of the kinds it has: anything else is left out)"""
    title, at = _s(c.get('title'))[:300] or 'Chat', _num(c.get('at')) or int(time.time() * 1000)
    frm = c.get('from') if isinstance(c.get('from'), dict) and isinstance(c['from'].get('service'), str) and isinstance(c['from'].get('id'), str) else {'service': 'askcat', 'id': c['id']}
    ops = [{'k': 'chat', 'id': cid, 'title': title, 'model': _s(c.get('model'))[:200], 'at': at, **({'named': True} if c.get('named') else {}),
            **({'think': c['think']} if isinstance(c.get('think'), (str, bool)) else {}), **({'web': c['web']} if isinstance(c.get('web'), str) else {}),
            'from': {k: _s(frm.get(k))[:200] for k in ('service', 'id', 'branch') if frm.get(k)}}]
    if isinstance(c.get('auto'), str) and c['auto'] and not c.get('named'):
        ops.append({'k': 'autoname', 'id': cid, 'title': c['auto'][:300]})
    ops.append({'k': 'place', 'id': cid, 'parent': parent, 'rank': _num(c.get('rank'), -at)})
    if c.get('fav') is True:
        ops.append({'k': 'fav', 'id': cid, 'fav': True})
    if isinstance(c.get('summary'), str) and c['summary']:
        ops.append({'k': 'about', 'id': cid, 'summary': c['summary'][:4000]})
    for note in (c.get('notes') or [])[-50:] if isinstance(c.get('notes'), list) else []:
        if isinstance(note, dict) and isinstance(note.get('text'), str):
            ops.append({'k': 'about', 'id': cid, 'note': {'at': _num(note.get('at')) or at, 'text': note['text'][:4000]}})
    turns = set()
    for t in c['turns']:
        if not isinstance(t, dict) or t.get('role') not in _ROLES or not isinstance(t.get('id'), str) or not 0 < len(t['id']) <= 100 or t['id'] in turns:
            continue
        turns.add(t['id'])
        turn = {k: t[k] for k in exporter.TURN_KEYS if k in t and t[k] is not None}
        turn['content'] = _s(t.get('content'))[:TEXT_MOST * 5]
        turn['at'] = _num(t.get('at')) or at
        for k, kind in (('model', str), ('error', str), ('thought', str), ('quote', str), ('undrawn', str), ('web', dict), ('work', dict), ('said', list), ('instead', dict), ('figures', list), ('missing', list), ('edit', dict)):
            if k in turn and not isinstance(turn[k], kind):
                del turn[k]
        missing = [x for x in turn.get('missing') or [] if isinstance(x, str)]
        kept = []
        for f in t.get('files') or [] if isinstance(t.get('files'), list) else []:
            got = file(f) if isinstance(f, dict) else None
            if got:
                kept.append(got)
            elif isinstance(f, dict):
                missing.append(_s(f.get('name'))[:200] or 'file')
        if isinstance(turn.get('work'), dict):
            w = turn['work']
            turn['work'] = {'steps': [s for s in w.get('steps') or [] if isinstance(s, dict)] if isinstance(w.get('steps'), list) else [],
                            'files': [g for f in (w.get('files') or [] if isinstance(w.get('files'), list) else []) if isinstance(f, dict) and (g := file(f))]}
        if isinstance(turn.get('edit'), dict):  # (a change to a picture: the picture by its file here, else not a change any more)
            e = turn.pop('edit')
            got = file({'file': e.get('file')}) if isinstance(e.get('file'), str) else None
            if got:
                turn['edit'] = {'node': got['node'], 'prompt': _s(e.get('prompt')), 'notes': e.get('notes') if isinstance(e.get('notes'), list) else [], 'marks': e.get('marks') if isinstance(e.get('marks'), list) else []}
        if kept:
            turn['files'] = kept
        else:
            turn.pop('files', None)
        if missing:
            turn['missing'] = missing[:50]
            state['missing'] += len(missing)
        else:
            turn.pop('missing', None)
        ops.append({'k': 'turn', 'chat': cid, 'turn': turn})
    for m in (c.get('milestones') or []) if isinstance(c.get('milestones'), list) else []:
        if isinstance(m, dict) and m.get('turn') in turns and isinstance(m.get('line'), str):
            ops.append({'k': 'mark', 'chat': cid, 'turn': m['turn'], 'at': _num(m.get('at')) or at, 'line': m['line'][:300], **({'own': True} if m.get('own') else {})})
    for x in (c.get('unmarked') or []) if isinstance(c.get('unmarked'), list) else []:
        if x in turns:
            ops.append({'k': 'unmark', 'chat': cid, 'turn': x})
    fu = c.get('followups')
    if isinstance(fu, dict) and fu.get('turn') in turns and isinstance(fu.get('items'), list):
        ops.append({'k': 'followups', 'chat': cid, 'turn': fu['turn'], 'items': [x[:300] for x in fu['items'] if isinstance(x, str)][:10]})
    return ops


# ---------- the account's import, one at a time ----------
_jobs: dict[int, Job] = {}


def job_of(uid: int) -> Job | None:
    return _jobs.get(uid)


def _notify(core, user):
    return lambda: core.notify([user['id']], 'head', {'app': 'askcat', 'head': core.sync_head(user['id'], 'askcat')})


def start(core, user: dict, path: Path, node: str | None, own: bool, most_mb: int, label: str = LABEL, day: str = '', memories: bool = True) -> Job:
    global MOST
    MOST = most_mb
    j = _jobs.get(user['id'])
    if j and j.state['state'] == 'reading':
        raise Bad('busy', 'An import is going on already.')
    if j:
        j.end()  # (one read before and kept for a question: the question is gone with a new import)
    j = _jobs[user['id']] = Job(core, user['id'], user['created_at'], path, node, own, _notify(core, user), label, day, memories=memories)
    threading.Thread(target=j.run, daemon=True, name='askcat-import').start()
    return j


def again(core, user: dict, label: str = LABEL, day: str = '') -> Job:
    """What the last import found in already, brought again as copies in a group of their own: the file it kept for that"""
    j = _jobs.get(user['id'])
    if not j or not j.state['kept'] or j.ended or not j.path.exists():
        raise Bad('gone', 'That export is no longer on the server: import it again.')
    what = {'all': True} if j.state['service'] == 'askcat' else {'convs': list(j.known)}
    j.end(handed=True)
    k = _jobs[user['id']] = Job(core, user['id'], user['created_at'], j.path, j.node, j.own, _notify(core, user), label or j.label, day or j.day, again=what, memories=j.memories)
    threading.Thread(target=k.run, daemon=True, name='askcat-import').start()
    return k


def dismiss(uid: int) -> bool:
    """The file kept for a question, let go of: the person doesn't want what's in already again"""
    j = _jobs.get(uid)
    if not j or not j.state['kept']:
        return False
    j.end()
    return True


def stop(uid: int) -> bool:
    j = _jobs.get(uid)
    if not j or j.state['state'] != 'reading':
        return False
    j.stop.set()
    return True


def tidy(data_dir) -> int:
    """What a stopped server left of exports read or made (its jobs are gone with it): off the disk, once it's older than any job keeps it. How many files"""
    from . import exporter
    busy = {str(j.path) for j in _jobs.values() if not j.ended}
    n, old = 0, time.time() - KEPT_LEFT - 3600
    for d in ('askcat-import', 'askcat-export'):
        for f in (Path(data_dir) / d).glob('*') if (Path(data_dir) / d).is_dir() else ():
            try:
                if f.is_file() and str(f) not in busy and f.stat().st_mtime < old and not any(j.state['state'] in ('writing', 'saving') for j in exporter._jobs.values()):
                    f.unlink()
                    n += 1
            except OSError:
                continue
    return n
