"""askcat's chats taken out: one chat as Markdown (with its files, a zip), or all of them as one zip that askcat reads back (importer.py, `AskcatExport`).

The zip of all of them (FORMAT, VERSION in its manifest.json):
- manifest.json: the format and its version, the export's own id (an import knows it again by it), when it was made, how many of each.
- groups.json: the chat list's groups, each before what's in it. chats/<n>.json: one chat each, its turns in it. memories.json: what's remembered, if asked for.
- files/<sha256>: each file once, by its content, however many turns have it; a turn names it by that.
Never in it: keys, providers and their settings, the server's settings, usage, tokens (a ChatGPT sign-in's too), what's in the trash, temporary chats (the server has none), and the
server's own folders (`Scrub`: the server's paths are taken out of all its text). Only what's named below is taken of a chat or a turn: anything else isn't.

Written as it's read, piece by piece, to a file (never all of it in memory); then put in My files (AppData/askcat/Exports), where the page downloads it from."""
import io
import json
import mimetypes
import re
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

from . import made

FORMAT, VERSION = 'askcat-export', 1
FOLDER = 'Exports'
# (what's taken of each; anything else isn't)
CHAT_KEYS = ('id', 'title', 'model', 'at', 'named', 'auto', 'think', 'web', 'summary', 'notes', 'followups', 'milestones', 'unmarked', 'fav', 'parent', 'rank', 'from')
GROUP_KEYS = ('id', 'title', 'at', 'parent', 'rank', 'fav', 'branchOf')
TURN_KEYS = ('id', 'role', 'model', 'error', 'stopped', 'interrupted', 'cut_off', 'blank', 'lost', 'at', 'thought', 'thought_ms', 'content', 'quote', 'edit', 'figures', 'undrawn', 'took_ms',
             'missing', 'web', 'work', 'said', 'plan', 'instead', 'clipped')
STEP_KEYS = ('k', 'what', 'state', 'out', 'code', 'why', 'ms', 'files', 'undone', 'gpu')  # (a workspace's step: not how to take it back, nor the server's GPUs)
FILE_KEYS = ('name', 'type', 'size', 'own', 'tool', 'args')
PACKED = re.compile(r'^(image|video|audio)/|zip|gzip|compressed|pdf')  # (kept as they are in the zip: packing them again gains nothing)


class Stopped(Exception):
    pass


def _alive(data: dict) -> dict:
    """The chats and groups that are there: not in the trash, nor in a group that is"""
    gone = {cid for cid, c in data.items() if c.get('trashed')}
    more = True
    while more:
        more = False
        for cid, c in data.items():
            if cid not in gone and c.get('parent') in gone:
                gone.add(cid)
                more = True
    return {cid: c for cid, c in data.items() if cid not in gone}


def _groups_first(groups: list[dict]) -> list[dict]:
    """Each group after the one it's in"""
    ids, out, seen = {g['id'] for g in groups}, [], set()

    def put(g, depth=0):
        if g['id'] in seen or depth > 100:
            return
        p = g.get('parent')
        if p in ids and p not in seen:
            put(by[p], depth + 1)
        seen.add(g['id'])
        out.append(g)
    by = {g['id']: g for g in groups}
    for g in sorted(groups, key=lambda g: (g.get('at') or 0, g['id'])):
        put(g)
    return out


class Scrub:
    """The server's own folders, out of any text: its data folder, and the home folder it runs in"""

    def __init__(self, core):
        paths = []
        for p, said in ((getattr(getattr(core, 'config', None), 'data_dir', None), '<data>'), (str(Path.home()), '~')):
            if p:
                for q in {str(p), str(Path(p).resolve())}:
                    if len(q) > 1:
                        paths.append((q.rstrip('/'), said))
        self.paths = sorted(set(paths), key=lambda x: -len(x[0]))

    def __call__(self, text: str) -> str:
        for p, said in self.paths:
            text = text.replace(p, said)
        return text


class Files:
    """The files a chat's turns name, each read from the storage once (by its content), into the zip"""

    def __init__(self, core, uid: int, zf: zipfile.ZipFile | None, stop: threading.Event | None = None):
        self.core, self.uid, self.zf, self.stop = core, uid, zf, stop
        self.who = made._who(core, uid)
        self.by_node: dict[str, dict | None] = {}
        self.written: set[str] = set()
        self.bytes = 0

    def ref(self, f: dict) -> dict:
        """A turn's file as the export names it: by its content ('file'), or said missing ('missing': it couldn't be read, or is locked with the vault)"""
        out = {k: f[k] for k in FILE_KEYS if k in f}
        node = f.get('node')
        if not isinstance(node, str):
            return {**out, 'missing': True}
        if node not in self.by_node:
            self.by_node[node] = self._put(node)
        got = self.by_node[node]
        return {**out, 'file': got['sha256'], 'size': got['size']} if got else {**out, 'missing': True}

    def _put(self, node: str) -> dict | None:
        from corecat.storage.store import StoreError
        store = self.core.store
        try:
            o = dict(store.object_of(self.who, node))
        except (StoreError, TypeError, KeyError):
            return None
        sha = o.get('sha256')
        if o.get('locked') or not sha or not re.fullmatch(r'[0-9a-f]{64}', sha):
            return None
        if self.zf is not None and sha not in self.written:
            info = zipfile.ZipInfo(f'files/{sha}', time.localtime()[:6])
            info.compress_type = zipfile.ZIP_STORED if PACKED.search(o.get('type') or '') else zipfile.ZIP_DEFLATED
            with self.zf.open(info, 'w', force_zip64=True) as w:
                for b in store.read(o):
                    if self.stop is not None and self.stop.is_set():
                        raise Stopped
                    w.write(b)
                    self.bytes += len(b)
            self.written.add(sha)
        return {'sha256': sha, 'size': o.get('size') or 0}


def _turn(t: dict, files: Files) -> dict:
    out = {k: t[k] for k in TURN_KEYS if k in t and t[k] is not None}
    if isinstance(t.get('files'), list):
        out['files'] = [files.ref(f) for f in t['files'] if isinstance(f, dict)]
    if isinstance(out.get('work'), dict):
        w = out['work']
        out['work'] = {'steps': [{k: s[k] for k in STEP_KEYS if k in s} for s in w.get('steps') or [] if isinstance(s, dict)],
                       'files': [files.ref(f) for f in w.get('files') or [] if isinstance(f, dict)]}
    if isinstance(out.get('edit'), dict):  # (a change to a picture: which picture, by its content too)
        e = out['edit']
        out['edit'] = {**{k: e[k] for k in ('prompt', 'notes', 'marks') if k in e}, **({'file': r['file']} if isinstance(e.get('node'), str) and 'file' in (r := files.ref({'node': e['node']})) else {})}
    return out


def chat_of(c: dict, files: Files) -> dict:
    out = {k: c[k] for k in CHAT_KEYS if k in c and c[k] is not None}
    out['turns'] = [_turn(t, files) for t in sorted(c.get('turns') or [], key=lambda t: (t.get('at') or 0, t.get('role') != 'user')) if isinstance(t, dict)]
    return out


# ---------- all of them ----------
class Job:
    """One account's export, on a thread: how far, what came of it, stopped when asked"""

    def __init__(self, core, uid: int, created_at: float, memories: bool, name: str, notify=lambda: None):
        self.core, self.uid, self.created_at, self.memories, self.name, self.notify = core, uid, created_at, memories, name, notify
        self.stop = threading.Event()
        self.state = {'state': 'writing', 'chats': 0, 'done': 0, 'files': 0, 'bytes': 0, 'memories': None, 'missing': 0, 'node': None, 'name': None, 'error': None, 'at': time.time()}

    def view(self) -> dict:
        return dict(self.state)

    def run(self):
        at = Path(self.core.config.data_dir) / 'askcat-export'
        path = None
        try:
            at.mkdir(mode=0o700, exist_ok=True)
            fd, p = tempfile.mkstemp(prefix=f'{self.uid}-', suffix='.part', dir=at)
            path = Path(p)
            with open(fd, 'wb') as f:
                write_all(self.core, self.uid, f, self.memories, self.state, self.stop)
            if self.stop.is_set():
                raise Stopped
            self.state['state'] = 'saving'
            if not made.readable(self.core.db) or not self._here():
                raise Stopped
            n = self.core.store.ingest(self.uid, made.APP, path, self.name, type='application/zip', folder=(FOLDER,))
            self.state.update(state='done', node=n['id'], name=n.get('name') or self.name)
        except Stopped:
            self.state['state'] = 'stopped'
        except Exception as e:  # (no room, a broken file: said, and nothing left behind)
            from corecat.storage.store import StoreError
            said = 'There is no room on the server for the export.' if isinstance(e, (OSError, StoreError)) else f'The export could not be made ({type(e).__name__}).'
            if not isinstance(e, (OSError, StoreError)):
                print(f'askcat: an export failed: {type(e).__name__}: {e}')
            self.state.update(state='failed', error=said)
        finally:
            if path:
                path.unlink(missing_ok=True)
            self.state['at'] = time.time()
            self.notify()

    def _here(self) -> bool:
        r = self.core.db.one('select created_at from users where id = ?', self.uid)
        return bool(r) and r['created_at'] == self.created_at


def write_all(core, uid: int, out, memories: bool, state: dict | None = None, stop: threading.Event | None = None) -> dict:
    """The account's chats (and its memories, if `memories`) as an askcat export, into `out` (a file open to write). The manifest"""
    from . import memory
    state = {} if state is None else state
    stop = stop or threading.Event()
    data = made.chats(core.db, uid)
    if data is None:
        raise ValueError('the chats could not be read')
    data = _alive(data)
    scrub = Scrub(core)
    groups = _groups_first([{k: c[k] for k in GROUP_KEYS if k in c and c[k] is not None} for c in data.values() if c.get('kind') == 'group'])
    chats = sorted((c for c in data.values() if c.get('kind') != 'group'), key=lambda c: (c.get('at') or 0, c.get('id')))
    state.update(chats=len(chats), done=0)
    dump = lambda x: scrub(json.dumps(x, ensure_ascii=False, separators=(',', ':'))).encode()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        files = Files(core, uid, zf, stop)
        zf.writestr('groups.json', dump(groups))
        missing = 0
        for n, c in enumerate(chats, 1):
            if stop.is_set():
                raise Stopped
            one = chat_of(c, files)
            missing += sum(1 for t in one['turns'] for f in [*(t.get('files') or []), *((t.get('work') or {}).get('files') or [])] if f.get('missing'))
            zf.writestr(f'chats/{n:06d}.json', dump(one))
            state.update(done=n, files=len(files.written), bytes=files.bytes, missing=missing)
        mems = None
        if memories:
            mems = [{k: m[k] for k in ('text', 'own', 'chat', 'turn', 'made', 'changed', 'came') if m.get(k) is not None} for m in memory.all_of(core.db, uid)]
            for m in mems:
                m['own'] = bool(m.get('own'))
            zf.writestr('memories.json', dump(mems))
            state['memories'] = len(mems)
        manifest = {'format': FORMAT, 'version': VERSION, 'id': str(uuid.uuid4()), 'made': int(time.time() * 1000), 'app': 'askcat', 'app_version': _version(),
                    'chats': len(chats), 'groups': len(groups), 'files': len(files.written), 'missing': missing, 'memories': None if mems is None else len(mems)}
        zf.writestr('manifest.json', json.dumps(manifest, indent=1))
    return manifest


def _version() -> str:
    from importlib.metadata import PackageNotFoundError, version
    try:
        return version('askcat-server')
    except PackageNotFoundError:
        return ''


# ---------- one chat (or a group's), to read ----------
# (the words of it in the page's language: who said what, and the export's own notes)
# (a workspace step's kind, and an app's call, as the page says them (Work.tsx's KIND, AppCalls.tsx): never a tool's raw name)
STEPS = {'en': {'list_files': 'Looked at its files', 'read_file': 'Read', 'write_file': 'Wrote', 'edit_file': 'Changed', 'delete_file': 'Deleted', 'run': 'Ran',
                'install_packages': 'Installed', 'rename_chat': 'Named the chat', 'set_summary': 'Kept a summary', 'add_note': 'Kept a note'},
         'ko': {'list_files': '파일 목록을 봄', 'read_file': '읽음', 'write_file': '씀', 'edit_file': '고침', 'delete_file': '삭제함', 'run': '실행',
                'install_packages': '설치', 'rename_chat': '채팅 이름을 바꿈', 'set_summary': '요약을 남김', 'add_note': '메모를 남김'}}
KINDS = {'en': {'read': 'read', 'change': 'change', 'failed': 'failed', 'undone': 'taken back', 'step': 'a step'}, 'ko': {'read': '읽기', 'change': '변경', 'failed': '실패', 'undone': '되돌림', 'step': '단계'}}


def step_words(s: dict, lang: str = 'en') -> str:
    """A workspace step, for a person: its kind in words, what it was, how it ended"""
    lang = lang_of(lang)
    k = str(s.get('k') or '')
    out = STEPS[lang].get(k) or KINDS[lang]['step']
    if s.get('what'):
        out += f": `{' '.join(str(s['what']).split())[:200]}`"
    if s.get('state') == 'failed':
        out += f" ({KINDS[lang]['failed']})"
    elif s.get('undone'):
        out += f" ({KINDS[lang]['undone']})"
    return out


def call_words(c: dict, lang: str = 'en') -> str | None:
    """An app's tool called, for a person: "pdfcat · 변경 · 실패", or its own name for people where it has one in that language. None: not a call"""
    lang = lang_of(lang)
    if not isinstance(c, dict) or not isinstance(c.get('app'), str) or not c['app'].strip():
        return None
    label = c.get('label') if isinstance(c.get('label'), dict) else {}
    kind = KINDS[lang]['read' if c.get('kind') == 'read' else 'change']
    what = label.get(lang) if isinstance(label.get(lang), str) and label[lang].strip() else None
    return ' · '.join([c['app'].strip(), f'{what} ({kind})' if what else kind, *([KINDS[lang]['failed']] if c.get('ok') is False else [])])


WORDS = {
    'en': {'you': 'You', 'summary': 'Summary.', 'searched': 'searched the web: {q}', 'read': 'read {url}', 'absent': '{name} (not in this export)', 'missing': '{name} (missing)',
           'failed': '(It failed: {error})', 'stopped': '(Stopped.)', 'chat': 'Chat'},
    'ko': {'you': '나', 'summary': '요약.', 'searched': '웹 검색: {q}', 'read': '읽음: {url}', 'absent': '{name} (이 파일에 없음)', 'missing': '{name} (찾을 수 없음)',
           'failed': '(실패했어요: {error})', 'stopped': '(멈췄어요.)', 'chat': '채팅'},
}
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def lang_of(lang) -> str:
    """The page's language, as the export is written in it: Korean, else English"""
    return 'ko' if isinstance(lang, str) and lang.lower().startswith('ko') else 'en'


def _day(at, lang: str = 'en') -> str:
    if not (isinstance(at, (int, float)) and 0 < at < 4e12):
        return ''
    d = time.localtime(at / 1000)
    if lang == 'ko':
        return f'{d.tm_year}년 {d.tm_mon}월 {d.tm_mday}일 {d.tm_hour:02d}:{d.tm_min:02d}'
    return f'{MONTHS[d.tm_mon - 1]} {d.tm_mday}, {d.tm_year} {d.tm_hour:02d}:{d.tm_min:02d}'


def _link(name: str) -> str:
    return 'files/' + re.sub(r'[ ()<>\[\]]', lambda m: f'%{ord(m.group()):02X}', name)


def markdown(c: dict, names: dict[str, str], lang: str = 'en', up: str = '') -> str:
    """The chat to read: its title, then each turn, who said it and when; its files linked (`names`: a file's content -> its name in files/), pictures shown.
    In the page's language (`lang`); `up`: the way from where it is in the zip to its files/ folder (a group's chat in a folder: '../')"""
    w = WORDS[lang_of(lang)]
    out = [f"# {' '.join(str(c.get('title') or w['chat']).split())}", f"{_day(c.get('at'), lang_of(lang))} · {c.get('model') or ''}".strip(' ·')]
    if c.get('summary'):
        out.append(f"**{w['summary']}** {c['summary']}")
    for t in c.get('turns') or []:
        mine = t.get('role') == 'user'
        out.append(f"---\n\n**{w['you'] if mine else 'askcat'}** · {_day(t.get('at'), lang_of(lang))}" + ('' if mine or not t.get('model') else f" · {t['model']}"))
        if t.get('quote'):
            out.append('\n'.join('> ' + x for x in str(t['quote']).split('\n')))
        did = [w['searched'].format(q=s.get('q')) if s.get('k') == 'search' else w['read'].format(url=s.get('url')) for s in ((t.get('web') or {}).get('steps') or []) if isinstance(s, dict)]
        did += [step_words(s, lang) for s in ((t.get('work') or {}).get('steps') or []) if isinstance(s, dict)]
        did += [x for c in (t.get('calls') or []) if (x := call_words(c, lang))]
        if did:
            out.append('\n'.join(f'- {x}' for x in did))
        if t.get('content'):
            out.append(str(t['content']).strip())
        shown = []
        for f in [*(t.get('files') or []), *((t.get('work') or {}).get('files') or [])]:
            name = names.get(f.get('file') or '')
            label = str(f.get('name') or 'file').replace(']', '').replace('[', '')
            if not name:
                shown.append(w['absent'].format(name=label))
            elif str(f.get('type') or '').startswith('image/'):
                shown.append(f'![{label}]({up}{_link(name)})')
            else:
                shown.append(f'[{label}]({up}{_link(name)})')
        if t.get('missing'):
            shown += [w['missing'].format(name=x) for x in t['missing'] if isinstance(x, str)]
        if shown:
            out.append('\n\n'.join(shown))
        if t.get('error'):
            out.append(w['failed'].format(error=t['error']))
        elif t.get('stopped'):
            out.append(w['stopped'])
    return '\n\n'.join(out) + '\n'


def file_name(title: str, end: str) -> str:
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', str(title or 'Chat')).strip(' .')[:80].strip() or 'Chat'
    return stem + end


def _names(refs: list[dict], used: set[str]) -> dict[str, str]:
    """Each file's name in files/, by its content: its own name, kept apart from the others ("name (2).pdf")"""
    names = {}
    for f in refs:
        if f['file'] in names:
            continue
        base = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '_', str(f.get('name') or 'file')).strip(' .')[:120] or 'file'
        if '.' not in base and (ext := mimetypes.guess_extension(str(f.get('type') or ''))):
            base += ext
        name, n = base, 1
        while name.lower() in used:
            n += 1
            stem, dot, end = base.rpartition('.')
            name = f'{stem} ({n}).{end}' if dot and stem else f'{base} ({n})'
        used.add(name.lower())
        names[f['file']] = name
    return names


def _refs(one: dict) -> list[dict]:
    return [f for t in one['turns'] for f in [*(t.get('files') or []), *((t.get('work') or {}).get('files') or [])] if f.get('file')]


def _write_files(core, zf: zipfile.ZipFile, probe: Files, names: dict[str, str]):
    by_sha = {}
    for node, got in probe.by_node.items():
        if got:
            by_sha.setdefault(got['sha256'], node)
    store = core.store
    for sha, name in names.items():
        o = dict(store.object_of(probe.who, by_sha[sha]))
        info = zipfile.ZipInfo(f'files/{name}', time.localtime()[:6])
        info.compress_type = zipfile.ZIP_STORED if PACKED.search(o.get('type') or '') else zipfile.ZIP_DEFLATED
        with zf.open(info, 'w', force_zip64=True) as w:
            for b in store.read(o):
                w.write(b)


def one_chat(core, uid: int, cid: str, out, lang: str = 'en') -> tuple[str, str] | None:
    """A chat as Markdown into `out` (a file open to write): with files, a zip of it and them. (its name, its type); None: no such chat"""
    data = made.chats(core.db, uid)
    c = (data or {}).get(cid)
    if not c or c.get('kind') == 'group' or c.get('trashed') or cid not in _alive(data):
        return None
    scrub = Scrub(core)
    probe = Files(core, uid, None)
    one = chat_of(c, probe)
    refs = _refs(one)
    if not refs:
        out.write(scrub(markdown(one, {}, lang)).encode())
        return file_name(c.get('title'), '.md'), 'text/markdown; charset=utf-8'
    names = _names(refs, set())
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        md = file_name(c.get('title'), '.md')
        zf.writestr(md, scrub(markdown(one, names, lang)))
        _write_files(core, zf, probe, names)
    return file_name(c.get('title'), '.zip'), 'application/zip'


def group_chats(core, uid: int, gid: str, out, lang: str = 'en') -> tuple[str, str] | None:
    """A group's chats (and those of the groups in it, each in a folder of its own) as Markdown, one file each, in a zip with their files
    (each once, in files/ at the top). (its name, its type); None: no such group"""
    data = made.chats(core.db, uid) or {}
    alive = _alive(data)
    g = alive.get(gid)
    if not g or g.get('kind') != 'group':
        return None
    scrub, probe = Scrub(core), Files(core, uid, None)
    rank = lambda x: (x[1].get('rank') if isinstance(x[1].get('rank'), (int, float)) else 1e18, x[1].get('at') or 0, x[0])
    chats, seen = [], set()

    def walk(at: str, folder: str, depth: int):
        if at in seen or depth > 50:
            return
        seen.add(at)
        taken = set()
        for cid, c in sorted(((k, v) for k, v in alive.items() if v.get('parent') == at), key=rank):
            if c.get('kind') == 'group':
                sub = file_name(c.get('title'), '')
                n, name = 1, sub
                while name.lower() in taken:
                    n += 1
                    name = f'{sub} ({n})'
                taken.add(name.lower())
                walk(cid, f'{folder}{name}/', depth + 1)
                continue
            stem = file_name(c.get('title'), '')
            n, name = 1, stem
            while (name + '.md').lower() in taken:
                n += 1
                name = f'{stem} ({n})'
            taken.add((name + '.md').lower())
            chats.append((f'{folder}{name}.md', folder.count('/'), chat_of(c, probe)))
    walk(gid, '', 0)
    used: set[str] = set()
    names = _names([f for _, _, one in chats for f in _refs(one)], used)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        for path, depth, one in chats:
            zf.writestr(path, scrub(markdown(one, names, lang, '../' * depth)))
        _write_files(core, zf, probe, names)
    return file_name(g.get('title'), '.zip'), 'application/zip'


# ---------- the account's export, one at a time ----------
_jobs: dict[int, Job] = {}


def job_of(uid: int) -> Job | None:
    return _jobs.get(uid)


def start(core, user: dict, memories: bool, name: str) -> Job:
    j = _jobs.get(user['id'])
    if j and j.state['state'] in ('writing', 'saving'):
        raise RuntimeError('An export is being made already.')
    j = _jobs[user['id']] = Job(core, user['id'], user['created_at'], memories, name)
    threading.Thread(target=j.run, daemon=True, name='askcat-export').start()
    return j


def stop(uid: int) -> bool:
    j = _jobs.get(uid)
    if not j or j.state['state'] != 'writing':
        return False
    j.stop.set()
    return True
