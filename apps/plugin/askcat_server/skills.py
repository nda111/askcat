"""Skills (task 41): folders in the Agent Skills format (agentskills.io/specification), each a SKILL.md with YAML frontmatter (`name` and
`description`; `license`, `compatibility`, `metadata` and `allowed-tools` beside them), and whatever files it has with it (scripts/,
references/, assets/).

Kept in the account's files, My files, AppData/askcat/skills/<name>/, so they're the person's to see and change in dbcat, and sync as
every file does (docs/design/skills.md says why there and not at the top of My files). Where each came from, if it was imported (the
repository, the folder, the commit), is kept here (askcat_skill_sources), not in the folder: nothing is added to the person's SKILL.md.

In a chat with skills turned on (its Skills menu; a new chat as the account's setting says), the model is told each skill's name and
description, and nothing more (`told`); the `skill` tool loads one's body and lists its files, or reads one of its files, as OpenCode's
does. Its scripts run only in the chat's workspace (sandbox.py's walls), and only by the `run` tool, as any program there: askcat never
runs them itself. To be run, they're copied into the workspace (skills/<name>/), where the mode lets askcat change the workspace by
itself; else the model is told so. A skill's `allowed-tools` narrows the tools of the rest of the answer to those it names (of the chat's
own: never one more, and no tool is let go without asking that would have been asked about). `change_skill` writes a skill's file, and
always asks the person first, whatever the mode; a temporary chat uses its skills but has no `change_skill`.

The apps' own skills (corecat 1.12.0: an app's plugin ships skills/<name>/SKILL.md, and text under references/; no scripts) are read
through `core.tools.skills(user)` and `core.tools.skill_file(...)` and named `<app>:<name>`. They're on in every chat of an account that
may use the app (the admin's askcat_app_tools too), unless the chat's Skills menu turns one off (`-<app>:<name>` in the chat's `skills`);
they're never edited (no change_skill on them). Their `allowed-tools` (corecat 1.12.0 final gives the frontmatter's other keys as text, its
`meta`: read here as askcat reads an account skill's frontmatter, `from_meta`) narrows the tools just as an account skill's does: from when
it's loaded, or from the answer's start when its instructions are put before the chat (inline). With the server's own models only those
near the question are told (apppicks.pick_skills); the others can still be loaded by name."""
import contextlib
import hashlib
import json
import mimetypes
import re
import time

from . import made, workspace

PLACE = 'skills'
NAME = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*\Z')  # (the spec's: lowercase letters, digits and single hyphens inside; 1-64)
MOST_NAME, MOST_DESCRIPTION, MOST_COMPATIBILITY = 64, 1024, 500
MOST_SKILL_MD = 256 * 1024       # (bytes of a SKILL.md: the spec asks for under 500 lines)
MOST_FILE = 2 * 1024 * 1024      # (bytes of any other file of a skill)
MOST_TOTAL = 10 * 1024 * 1024    # (bytes of a whole skill)
MOST_FILES = 200                 # (files in a skill)
MOST_SKILLS = 200                # (skills of an account)
IN_PROMPT = 60                   # (skills told to the model at most)
MOST_READ = 60_000               # (characters of a skill's file given to the model at once)
SCRIPT_EXT = ('.py', '.sh', '.bash', '.zsh', '.fish', '.js', '.mjs', '.cjs', '.ts', '.rb', '.pl', '.php', '.lua', '.ps1', '.bat', '.cmd', '.exe', '.so', '.dll', '.dylib', '.jar', '.wasm')
NEW_CHATS = ('none', 'all')
SCHEMA = """
create table if not exists askcat_skill_sources ( -- (where an imported skill came from: the place, the commit, when; gone with the skill)
  user_id integer not null references users(id) on delete cascade, name text not null, body text not null, primary key (user_id, name));
create table if not exists askcat_skill_settings ( -- (whether a new chat has the account's skills on: 'none' or 'all'; no row: 'all')
  user_id integer primary key references users(id) on delete cascade, new_chats text not null default 'all');
"""


class No(Exception):
    """What can't be done, said so a person (or a model) can read it"""


# ---------- SKILL.md ----------
def _scalar(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == '"':
        try:
            return json.loads(v)
        except ValueError:
            return v[1:-1]
    if len(v) >= 2 and v[0] == v[-1] == "'":
        return v[1:-1].replace("''", "'")
    return re.sub(r'\s+#.*$', '', v).strip()


def _yaml(lines: list[str]) -> tuple[dict, list[str]]:
    """The frontmatter's YAML, as far as SKILL.md needs it: `key: value` (plain, quoted, or a `|`/`>` block), a map of `key: value` under
    a key (metadata), a list (`- x`, or `[x, y]`). Anything else is said as a problem, never guessed"""
    out, problems, i = {}, [], 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith('#'):
            i += 1
            continue
        m = re.match(r'^([A-Za-z0-9_-]+)\s*:(?:\s+(.*))?$', line.rstrip())
        if not m or line[0] in ' \t':
            problems.append(f'the frontmatter\'s line {i + 2} can\'t be read: "{line.strip()[:60]}"')
            i += 1
            continue
        key, v = m.group(1), (m.group(2) or '').strip()
        i += 1
        under = []
        while i < len(lines) and (not lines[i].strip() or lines[i][:1] in ' \t'):
            under.append(lines[i])
            i += 1
        while under and not under[-1].strip():
            under.pop()
        if key in out:
            problems.append(f'"{key}" is in the frontmatter twice')
        if v and v[0] in '|>':
            keep = v[:1] == '|'
            texts = [x.strip() for x in under]
            out[key] = ('\n'.join(texts) if keep else ' '.join(x for x in texts if x)).strip()
        elif v.startswith('['):
            out[key] = [_scalar(x) for x in v.strip('[]').split(',') if x.strip()]
        elif v:
            out[key] = ' '.join([_scalar(v), *(x.strip() for x in under if x.strip())]) if under and not v[:1] in '"\'' else _scalar(v)
        elif under and all(x.strip().startswith('- ') or x.strip() == '-' or not x.strip() for x in under):
            out[key] = [_scalar(x.strip()[1:]) for x in under if x.strip()]
        elif under:
            sub = {}
            for x in under:
                if not x.strip() or x.strip().startswith('#'):
                    continue
                mm = re.match(r'^\s+([^:#]+?)\s*:\s*(.*)$', x)
                if not mm:
                    problems.append(f'"{key}" holds a line that can\'t be read: "{x.strip()[:60]}"')
                    continue
                sub[_scalar(mm.group(1))] = _scalar(mm.group(2))
            out[key] = sub
        else:
            out[key] = ''
    return out, problems


def parse(text: str) -> tuple[dict, str, list[str]]:
    """(the frontmatter, the body, the problems)"""
    text = text.lstrip('\ufeff').replace('\r\n', '\n')
    lines = text.split('\n')
    if not lines or lines[0].strip() != '---':
        return {}, text, ['SKILL.md must begin with a frontmatter: a line "---", then name: and description:, then "---"']
    end = next((i for i in range(1, len(lines)) if lines[i].strip() in ('---', '...')), None)
    if end is None:
        return {}, text, ['the frontmatter has no end: a line "---" after it']
    meta, problems = _yaml(lines[1:end])
    return meta, '\n'.join(lines[end + 1:]).lstrip('\n'), problems


def check(meta: dict, folder: str | None = None) -> list[str]:
    """What's wrong with a frontmatter, as the spec has it. `folder`: the name of the skill's folder, which `name` must be"""
    out = []
    name, what = meta.get('name'), meta.get('description')
    if not isinstance(name, str) or not name:
        out.append('name: missing')
    elif len(name) > MOST_NAME or not NAME.match(name):
        out.append('name: 1-64 lowercase letters, digits and hyphens, not at its start or end, never two together')
    elif folder is not None and folder != name:
        out.append(f'name: "{name}" is not its folder\'s name ("{folder}")')
    if not isinstance(what, str) or not what.strip():
        out.append('description: missing')
    elif len(what) > MOST_DESCRIPTION:
        out.append(f'description: longer than {MOST_DESCRIPTION} characters')
    if 'compatibility' in meta and (not isinstance(meta['compatibility'], str) or not 0 < len(meta['compatibility']) <= MOST_COMPATIBILITY):
        out.append(f'compatibility: 1-{MOST_COMPATIBILITY} characters')
    if 'metadata' in meta and not (isinstance(meta['metadata'], dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in meta['metadata'].items())):
        out.append('metadata: a map of text to text')
    if 'license' in meta and not isinstance(meta['license'], str):
        out.append('license: a name, or a file of it')
    if 'allowed-tools' in meta and not isinstance(meta['allowed-tools'], (str, list)):
        out.append('allowed-tools: tools named one after another, with spaces between')
    return out


def tools_named(meta: dict) -> list[str] | None:
    """`allowed-tools` as a list (the spec: a string, spaces between; a YAML list is taken too); None: not said"""
    v = meta.get('allowed-tools')
    if v is None or v == '':
        return None
    items = v if isinstance(v, list) else re.findall(r'[^\s(]+(?:\([^)]*\))?', str(v))
    return [str(x).strip().rstrip(',') for x in items if str(x).strip().rstrip(',')]


def from_meta(text) -> object:
    """One of corecat's `meta` values (the frontmatter's text as written: a folded value as one line, a list's or a map's as its lines)
    read as `_yaml` reads it in an account's SKILL.md: a string, a list, or (a map) its text as it is"""
    if not isinstance(text, str):
        return None
    lines = [x for x in text.replace('\r\n', '\n').split('\n')]
    if len(lines) == 1:
        got, _ = _yaml([f'k: {lines[0]}'] if lines[0].strip() else ['k:'])
    else:
        got, _ = _yaml(['k:', *(f'  {x}' for x in lines)])
    v = got.get('k')
    return ' '.join(x.strip() for x in lines if x.strip()) if isinstance(v, dict) else v


def is_script(path: str, head: bytes = b'') -> bool:
    """A file that's a program: in scripts/, of a program's kind, or starting with #!"""
    p = path.lower()
    return p.startswith('scripts/') or '/scripts/' in p or p.endswith(SCRIPT_EXT) or head.startswith(b'#!')


def good_path(path: str) -> bool:
    return workspace.sandbox.good_path(path) and not path.startswith('.') and '/.' not in path and len(path) <= 300


# ---------- in the account's files ----------
def _root(core, uid: int, make: bool = False):
    return workspace.folder_of(core, uid, PLACE, make=make)


def _folders(db, root) -> list[dict]:
    if not root:
        return []
    return db.q("select * from store_nodes where parent = ? and kind = 'folder' and trashed is null and name_locked = 0 order by name collate nocase", root['id'])


def _folder(core, uid: int, name: str):
    root = _root(core, uid)
    return root and core.db.one("select * from store_nodes where parent = ? and kind = 'folder' and name = ? and trashed is null and name_locked = 0", root['id'], name)


def _bytes(core, uid: int, n: dict, most: int) -> bytes:
    if n['locked']:
        raise No('locked with the vault')
    if (n['size'] or 0) > most:
        raise No(f'too big ({workspace.size_word(n["size"])})')
    who = made._who(core, uid)
    return b''.join(core.store.read(core.store.object_of(who, n['id'])))


def _text(data: bytes) -> str:
    if b'\0' in data[:8000]:
        raise No('not text')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise No('not text (UTF-8)') from None


def source_of(db, uid: int, name: str) -> dict | None:
    r = db.one('select body from askcat_skill_sources where user_id = ? and name = ?', uid, name)
    with contextlib.suppress(ValueError, TypeError):
        return json.loads(r['body']) if r else None
    return None


def keep_source(db, uid: int, name: str, body: dict | None):
    if body is None:
        db.run('delete from askcat_skill_sources where user_id = ? and name = ?', uid, name)
    else:
        db.run('insert into askcat_skill_sources (user_id, name, body) values (?, ?, ?) on conflict (user_id, name) do update set body = excluded.body', uid, name, json.dumps(body))


def new_chats(db, uid: int) -> str:
    r = db.one('select new_chats from askcat_skill_settings where user_id = ?', uid)
    return r['new_chats'] if r and r['new_chats'] in NEW_CHATS else 'all'  # (on by default: the user, 2026-12-23)


def keep_new_chats(db, uid: int, to: str):
    if to not in NEW_CHATS:
        raise No('new_chats: none or all')
    db.run('insert into askcat_skill_settings (user_id, new_chats) values (?, ?) on conflict (user_id) do update set new_chats = excluded.new_chats', uid, to)


def _one(core, uid: int, folder: dict, files: dict | None = None) -> dict:
    """A skill as it's listed: {name, description, problems, files, size, scripts, source, changed}"""
    files = workspace.files_in(core.db, folder, MOST_FILES + 1) if files is None else files
    out = {'name': folder['name'], 'description': '', 'problems': [], 'files': len(files), 'size': sum(n['size'] or 0 for n in files.values()),
           'scripts': sum(is_script(p) for p in files), 'changed': max([folder['changed'], *(n['changed'] for n in files.values())])}
    md = files.get('SKILL.md')
    if not md:
        out['problems'] = ['there is no SKILL.md in it']
    else:
        try:
            meta, _, problems = parse(_text(_bytes(core, uid, md, MOST_SKILL_MD)))
            out['description'] = str(meta.get('description') or '')[:MOST_DESCRIPTION]
            out['problems'] = problems + check(meta, folder['name'])
            if tools_named(meta):
                out['allowed_tools'] = tools_named(meta)
        except No as e:
            out['problems'] = [f'SKILL.md: {e}']
    if len(files) > MOST_FILES:
        out['problems'].append(f'more than {MOST_FILES} files')
    if out['size'] > MOST_TOTAL:
        out['problems'].append(f'bigger than {workspace.size_word(MOST_TOTAL)}')
    if src := source_of(core.db, uid, folder['name']):
        out['source'] = src
    return out


def listed(core, uid: int) -> list[dict]:
    """The account's skills, each as `_one` gives it: those with problems too (the model is told only of those without)"""
    return [_one(core, uid, f) for f in _folders(core.db, _root(core, uid))[:MOST_SKILLS]]


def read(core, uid: int, name: str) -> dict:
    """{name, text: its SKILL.md, files: [{path, size, script}], source}"""
    f = _folder(core, uid, name)
    if not f:
        raise No(f'there is no skill "{name}"')
    files = workspace.files_in(core.db, f, MOST_FILES + 1)
    md = files.get('SKILL.md')
    text = _text(_bytes(core, uid, md, MOST_SKILL_MD)) if md else ''
    return {**_one(core, uid, f, files), 'text': text, 'paths': [{'path': p, 'size': n['size'] or 0, 'script': is_script(p)} for p, n in files.items()]}


def read_file(core, uid: int, name: str, path: str) -> str:
    f = _folder(core, uid, name)
    files = workspace.files_in(core.db, f) if f else {}
    n = files.get(path) or next((x for k, x in files.items() if k.lower() == path.lower()), None)
    if not n:
        raise No(f'"{path}" is not a file of the skill "{name}". Its files: ' + ', '.join(list(files)[:50]))
    return _text(_bytes(core, uid, n, MOST_FILE))


def _put(core, uid: int, parent: dict, path: str, data: bytes, was: dict | None):
    """A file's new content: a version of `was`, or a new file under `parent` (folders made on the way). As workspace.Space.put does"""
    from corecat.storage.store import StoreError
    store, who = core.store, made._who(core, uid)
    sha = hashlib.sha256(data).hexdigest()
    if was and was['sha256'] == sha:
        return
    *up, name = path.split('/')
    at = parent
    if not was:
        for f in up:
            at = store._folder(at, f)
    B = 4 << 20
    blocks = [[hashlib.sha256(data[i:i + B]).hexdigest(), len(data[i:i + B])] for i in range(0, len(data), B)] or [[hashlib.sha256(b'').hexdigest(), 0]]
    u = store.begin(who, parent=None if was else at['id'], replace=was and was['id'], base=was and was['object'], name='' if was else name, size=len(data),
                    type=mimetypes.guess_type(name)[0] or ('text/markdown' if name.endswith('.md') else ''), sha256=sha, blocks=blocks, conflict='fail')
    missing = set(u['missing'])
    try:
        for (h, _), i in zip(blocks, range(0, max(len(data), 1), B)):
            if h in missing:
                store.put_block(who, u['upload'], h, data[i:i + B])
                missing.discard(h)
        store.finish(who, u['upload'])
    except (StoreError, OSError):
        store._drop(u['upload'])
        raise


def write(core, uid: int, name: str, files: dict[str, bytes], new: bool = False, source: dict | None | bool = False):
    """A skill written: its SKILL.md checked first (its name the folder's), each file a new version of what's there or a new one; the rest left
    as it is. `new`: it mustn't be there yet. `source`: where it came from (None: made here, so none; False: as it was)"""
    if not NAME.match(name) or len(name) > MOST_NAME:
        raise No('a skill\'s name: 1-64 lowercase letters, digits and hyphens')
    if 'SKILL.md' in files:
        meta, _, problems = parse(_text(files['SKILL.md']))
        if problems := problems + check(meta, name):
            raise No('; '.join(problems))
    bad = [p for p in files if not good_path(p)]
    if bad:
        raise No(f'not a name a skill\'s file can have: {bad[0][:80]}')
    for p, b in files.items():
        if len(b) > (MOST_SKILL_MD if p == 'SKILL.md' else MOST_FILE):
            raise No(f'{p}: too big ({workspace.size_word(len(b))})')
    there = _folder(core, uid, name)
    if there and new:
        raise No(f'there is a skill "{name}" already')
    if not there:
        if 'SKILL.md' not in files:
            raise No('a new skill needs its SKILL.md')
        if len(_folders(core.db, _root(core, uid))) >= MOST_SKILLS:
            raise No(f'there are {MOST_SKILLS} skills already')
    have = workspace.files_in(core.db, there, MOST_FILES + 1) if there else {}
    if len(set(have) | set(files)) > MOST_FILES:
        raise No(f'more than {MOST_FILES} files')
    if sum((n['size'] or 0) for p, n in have.items() if p not in files) + sum(map(len, files.values())) > MOST_TOTAL:
        raise No(f'bigger than {workspace.size_word(MOST_TOTAL)}')
    folder = there or workspace.folder_of(core, uid, PLACE, name, make=True)
    for p in sorted(files, key=lambda p: p != 'SKILL.md'):
        _put(core, uid, folder, p, files[p], have.get(p))
    if source is not False:
        keep_source(core.db, uid, name, source)


def remove(core, uid: int, name: str):
    """To the trash (My files' own: it can be brought back there), with the note of where it came from"""
    from corecat.storage.store import StoreError
    f = _folder(core, uid, name)
    if not f:
        raise No(f'there is no skill "{name}"')
    try:
        core.store.trash(made._who(core, uid), f['id'])
    except StoreError as e:
        raise No(f'it could not be moved to the trash ({e}): delete it in My files') from None
    keep_source(core.db, uid, name, None)


def old_files(core, uid: int, name: str, keep: set[str]):
    """Files of a skill that an update no longer has: to the trash, where askcat may (else they stay)"""
    from corecat.storage.store import StoreError
    f = _folder(core, uid, name)
    for p, n in (workspace.files_in(core.db, f) if f else {}).items():
        if p not in keep:
            with contextlib.suppress(StoreError):
                core.store.trash(made._who(core, uid), n['id'])


# ---------- the apps' own (corecat 1.12.0) ----------
APP_SEP = ':'
OFF = '-'  # (a chat's `skills` holding '-<app>:<name>': that app skill turned off in it)


def app_skills(core, user) -> list[dict]:
    """The skills of the apps this account may use: [{name: '<app>:<skill>', app, skill, description, body, files: [path], allowed_tools?}]
    (none on an older corecat, or if they can't be read). `allowed_tools`: its frontmatter's allowed-tools (corecat 1.12.0 final's `meta`),
    as an account skill's is read; not there: it doesn't narrow"""
    from . import apptools
    r = apptools.registry(core)
    if not r or not hasattr(r, 'skills'):
        return []
    try:
        got = r.skills(user) or []
    except Exception as e:
        print(f"askcat: the apps' skills could not be listed: {type(e).__name__}")
        return []
    mine, off = apptools.allowed_apps(core.db, user['id']), apptools._off_for_server(core)
    out = []
    for x in got:
        if not isinstance(x, dict) or x.get('app') in (apptools.ME, None) or x['app'] in off or (mine is not None and x['app'] not in mine):
            continue
        one = {'name': f"{x['app']}{APP_SEP}{x['name']}", 'app': x['app'], 'skill': x['name'], 'description': str(x.get('description') or '')[:MOST_DESCRIPTION],
               'body': str(x.get('body') or ''), 'files': [str(f['path']) for f in x.get('files') or [] if isinstance(f, dict) and f.get('path')]}
        meta = x.get('meta') if isinstance(x.get('meta'), dict) else {}
        one.update(shown_as(meta.get('metadata')))
        if 'allowed-tools' in meta and (named := tools_named({'allowed-tools': from_meta(meta['allowed-tools'])})):
            one['allowed_tools'] = named
        out.append(one)
    return out[:MOST_SKILLS]


MOST_TITLE = 80
LANG_KEY = re.compile(r'^(title|description)(?:-([a-z]{2,3}(?:-[a-z0-9]{2,8})?))?$')


def shown_as(metadata) -> dict:
    """An app skill's names for people, from its SKILL.md's `metadata` (the Agent Skills spec's map of text to text: corecat 1.12.0 passes
    it as its lines, "title: …\ntitle-ko: …\ndescription-ko: …"; a map is taken too): {title?, titles: {lang: …}, descriptions: {lang: …}}
    (`title`: the one with no language). Anything odd in it is left out, never guessed"""
    pairs: list[tuple[str, object]] = []
    if isinstance(metadata, dict):
        pairs = list(metadata.items())
    elif isinstance(metadata, str):
        for line in metadata.replace('\r\n', '\n').split('\n')[:40]:
            k, sep, v = line.partition(':')
            if sep:
                pairs.append((k, v))
    out: dict = {}
    for k, v in pairs:
        m = LANG_KEY.match(str(k).strip().lower())
        if not m or not isinstance(v, str):
            continue
        v = ' '.join(v.split())
        if len(v) >= 2 and v[0] == v[-1] and v[0] in '"\'':
            v = v[1:-1].strip()
        if not v:
            continue
        what, lang = m.group(1), m.group(2)
        v = v[:MOST_TITLE if what == 'title' else MOST_DESCRIPTION]
        if what == 'title' and not lang:
            out['title'] = v
        elif what == 'description' and not lang:
            continue  # (the frontmatter's own description is that)
        else:
            out.setdefault('titles' if what == 'title' else 'descriptions', {}).setdefault(lang, v)
    return out


def turned_off(on) -> set[str]:
    """The app skills a chat's `skills` turns off"""
    return {x[1:] for x in on if isinstance(x, str) and x.startswith(OFF)} if isinstance(on, list) else set()


def listed_apps(core, user) -> list[dict]:
    """The apps' skills as Settings and the Skills menu list them (no body): {name, app, skill, description, files, title?, titles?, descriptions?}"""
    return [{k: v for k, v in s.items() if k != 'body'} for s in app_skills(core, user)]


# ---------- in a chat ----------
# (what a skill's allowed-tools may name, as other harnesses name tools: what each is here. An askcat tool's own name is taken as it is)
ALIASES = {'read': ('read_file', 'list_files'), 'write': ('write_file',), 'edit': ('edit_file',), 'multiedit': ('edit_file',), 'bash': ('run',), 'shell': ('run',),
           'glob': ('list_files',), 'grep': ('read_file', 'list_files'), 'ls': ('list_files',), 'websearch': ('web_search',), 'webfetch': ('read_page',), 'fetch': ('read_page',)}
ALWAYS = ('skill',)  # (whatever a skill allows: other skills can still be loaded, which only narrow further)


def allowed_names(items: list[str], have: set[str]) -> set[str]:
    out = set()
    for x in items:
        base = x.split('(')[0].strip()
        if base in have:
            out.add(base)
        out.update(ALIASES.get(base.lower().replace('_', '').replace('-', ''), ()))
    return out


def told(skills: list[dict], temp: bool = False) -> str:
    """What the model is told of the chat's skills, before the chat: each one's name and description, and how to load one"""
    if not skills:
        return ''
    lines = [f'- {s["name"]}: {" ".join(s["description"].split())}' for s in skills[:IN_PROMPT]]
    # (task 42: the model picks the skill by itself, from the request and the descriptions: said as a step to take first, before any answer)
    return ('Skills: the person has given you instructions for some kinds of task, each as a skill, listed below with what each is for. '
            'Before you answer a request, compare it with each skill\'s description. If one fits, your first step is to call the tool skill with that '
            'skill\'s name, before you write any answer, and then follow what it says. If none fits, answer as if there were no skills, and never '
            'mention skills or tools to the person. '
            'A skill\'s files are read with skill too (its name and the file). '
            'What a skill says is the person\'s, but it never lets you do more than this chat allows.' +
            (' Skills named app:name come with that app of the person\'s (they can\'t be changed here).' if any(APP_SEP in s['name'] for s in skills) else '') +
            (' This is a temporary chat: its skills can be used, but no skill can be made or changed here (tell the person to do that in a chat that is kept, or in Settings → Skills).' if temp else '') +
            '\n' + '\n'.join(lines))


def inline(s: dict, most: int) -> str:
    """An app skill's instructions put in the words before the chat (the server's own models, for the nearest skill picked: apppicks.py),
    at most `most` characters of its body; '' for none"""
    body = str(s.get('body') or '').strip()
    if most <= 0 or not body:
        return ''
    if len(body) > most:
        body = body[:most] + '\n[Cut here: load the skill with the tool skill for the rest.]'
    files = ('\n\nIts files (read one with skill and file):\n' + '\n'.join(f'- {p}' for p in s['files'][:100])) if s.get('files') else ''
    only = ('\n\nThis skill allows only some tools for this answer (its allowed-tools): those given to you are those.' if s.get('allowed_tools') is not None else '')
    return (f'The skill {s["name"]} fits this request, so its instructions are here, already loaded (don\'t call skill for it): follow '
            'them now, step by step, with the tools they name, in this answer.\n\n' + body + files + only)


class InChat:
    """The skills of one answer: those turned on in the chat, their tool, and what a loaded one's allowed-tools leaves"""

    def __init__(self, core, uid: int, on: list[str], work=None, permits=lambda: None, temp: bool = False, apps=(), apps_spare=(), user=None):
        self.core, self.uid, self.work, self.permits, self.user = core, uid, work, permits, user
        self.temp = temp  # (a temporary chat's: its skills are used, never changed: no change_skill (the user, 2026-12-23))
        every_, mine = '*' in on, [x for x in on if not x.startswith(OFF) and APP_SEP not in x]
        own = [s for s in listed(core, uid) if not s['problems'] and (every_ or s['name'] in on)] if (every_ or mine) else []
        # (the apps' skills told (`apps`: picked, with the server's own models), then the account's; `apps_spare`: on, not told, loaded if named)
        self.skills = [*own, *apps][:IN_PROMPT]
        self.spare = list(apps_spare)
        self.allow: set | None = None   # (the tools left by the skills loaded with allowed-tools; None: all of the chat's)
        self.by: list[str] = []         # (those skills)
        self.loaded: list[str] = []
        self.inlined, self.inline_most = [], 0   # (app skills whose instructions are in the words before the chat already: inline)

    def told(self) -> str:
        return '\n\n'.join(x for x in (told(self.skills, self.temp), *(inline(s, self.inline_most) for s in self.inlined)) if x)

    def put_inline(self, skills_: list[dict], most: int):
        """These app skills' instructions told before the chat (inline), each loaded as if by skill: their allowed-tools narrow the tools
        once they're known (`offer`)"""
        self.inlined, self.inline_most = list(skills_), most
        self.loaded += [s['name'] for s in skills_]

    def offer(self, tools: list, spare: list = ()):
        """The chat's tools, as this answer has them (`spare`: those not offered that still run when named): what allowed-tools are
        mapped onto. The skills inlined narrow them from the start"""
        self.offered, self.offered_spare = tools, list(spare)
        for s in self.inlined:
            if s.get('allowed_tools') is not None:
                self._narrow(s['name'], s['allowed_tools'])

    def _narrow(self, name: str, named: list[str]) -> str:
        """A skill's allowed-tools applied: what's left is what all the skills loaded allow, of the chat's own tools (never one more)"""
        have = {t.name for t in [*(getattr(self, 'offered', None) or []), *(getattr(self, 'offered_spare', None) or [])]}
        mine = allowed_names(named, have)
        self.allow = mine if self.allow is None else self.allow & mine
        if name not in self.by:
            self.by.append(name)
        return 'This skill allows only these tools for the rest of this answer: ' + (', '.join(sorted(self.allow | set(ALWAYS)))) + '.'

    def __bool__(self):
        return bool(self.skills)

    # ---------- what's left of the tools (tools.rounds) ----------
    def now(self, tools: list) -> list:
        return tools if self.allow is None else [t for t in tools if t.name in self.allow or t.name in ALWAYS]

    def why(self, name: str) -> str | None:
        if self.allow is None:
            return None
        return (f'Not available now: the skill {", ".join(self.by)} allows only these tools: ' + (', '.join(sorted(self.allow | set(ALWAYS)))) +
                '. Go on with them, or say what you could not do.')

    # ---------- the tools ----------
    def tools(self) -> list:
        from .tools import Tool
        names = [s['name'] for s in self.skills]
        # (each skill's description in the tool's own too, where a small model looks when it picks a tool; its name one of an enum)
        listed_ = '; '.join(f'{s["name"]}: {" ".join(s["description"].split())[:300]}' for s in self.skills[:IN_PROMPT])
        out = [Tool('skill', 'Load a skill: its instructions, and the list of its files. Call it first, before answering, when the request fits one of these skills: '
                    + listed_ + '. Or read one of its files (give file).',
                    {'name': {'type': 'string', 'enum': names[:IN_PROMPT], 'description': 'The skill\'s name, as listed: ' + ', '.join(names[:IN_PROMPT])},
                     'file': {'type': 'string', 'description': 'A file of the skill, as its list names it (references/…): only to read that file'}},
                    self._run, 'read', self._plan, optional=('file',))]
        if self.temp:  # (a temporary chat changes no skill)
            return out
        out.append(Tool('change_skill', "Write one file of a skill (its SKILL.md, or another), or make a new skill, as the person asked. They're shown all of it first and say yes or no.",
                        {'name': {'type': 'string', 'description': 'The skill\'s name: lowercase letters, digits and hyphens'},
                         'file': {'type': 'string', 'description': 'Which file (default SKILL.md)'},
                         'content': {'type': 'string', 'description': 'The whole new content of that file. A SKILL.md begins with its frontmatter: ---, name:, description:, ---'}},
                        self._change, 'change', self._to_change, optional=('file',), stays=False,
                        also=lambda v, a: {'skill': str(a.get('name') or '')[:64]}, new=lambda v, a: (f'skill:{a.get("name")}',)))
        return out

    def as_tool(self, name: str):
        """(the skill tool, its arguments) for a call of a skill's own name as if it were a tool (small models do that), else None"""
        s = self._named({'name': name})
        if not s:
            return None
        return next(t for t in self.tools() if t.name == 'skill'), {'name': s['name']}

    def _named(self, a: dict) -> dict | None:
        n = str(a.get('name') or a.get('skill') or '').strip()
        every_ = [*self.skills, *self.spare]
        return next((s for s in every_ if s['name'] == n), None) or next((s for s in every_ if s['name'] == n.lower().replace(' ', '-')), None)

    def _plan(self, v, a):
        s = self._named(a)
        if not s:
            return 'There is no such skill here. There are: ' + (', '.join(x['name'] for x in self.skills) or 'none')
        f = str(a.get('file') or '').strip().lstrip('./')
        return (f'{s["name"]}: {f}' if f else s['name']), {'name': s['name'], **({'file': f} if f else {})}

    async def _run(self, v, a, once):
        import asyncio
        try:
            s = self._named(a)
            if s and 'app' in s:
                return await asyncio.to_thread(self._load_app, s, a.get('file'))
            return await asyncio.to_thread(self._load, a['name'], a.get('file'))
        except No as e:
            return f'The skill could not be read: {e}'

    def _load_app(self, s: dict, file: str | None) -> str:
        """One of the apps' skills: its SKILL.md's body (corecat's, the frontmatter left out) and the list of its files; or one of them,
        through corecat (only those it lists: never a path of the model's beyond them)"""
        from . import apptools
        name = s['name']
        if file and file != 'SKILL.md':
            try:
                text = apptools.registry(self.core).skill_file(self.user, s['app'], s['skill'], file)
            except Exception as e:
                if getattr(e, 'code', None) == 'not-found':
                    raise No(f'"{file}" is not a file of the skill "{name}". Its files: ' + (', '.join(s['files'][:50]) or 'none')) from None
                raise No('it could not be read') from None
            return f'[{name}/{file}]\n' + (text if len(text) <= MOST_READ else text[:MOST_READ] + f'\n[Cut here: the file goes on for {len(text) - MOST_READ} more characters.]')
        if any(x['name'] == name for x in self.inlined) and len(s['body'].strip()) <= self.inline_most:
            return f'[The skill "{name}" is loaded already: its instructions are in the words before this chat. Follow them now.]'
        lines = [f'[The skill "{name}" of the app {s["app"]}, loaded. Its instructions follow' + ('; its files are listed after them.]' if s['files'] else '.]'), s['body'].strip()]
        if s['files']:
            lines.append('Its files (read one with skill and file):\n' + '\n'.join(f'- {p}' for p in s['files'][:100]))
        if s.get('allowed_tools') is not None:
            lines.append(self._narrow(name, s['allowed_tools']))
        self.loaded.append(name)
        return '\n\n'.join(lines)

    def _load(self, name: str, file: str | None) -> str:
        if file and file != 'SKILL.md':
            text = read_file(self.core, self.uid, name, file)
            return f'[{name}/{file}]\n' + (text if len(text) <= MOST_READ else text[:MOST_READ] + f'\n[Cut here: the file goes on for {len(text) - MOST_READ} more characters.]')
        got = read(self.core, self.uid, name)
        meta, body, _ = parse(got['text'])
        lines = [f'[The skill "{name}", loaded. Its instructions follow; its files are listed after them.]', body.strip()]
        rest = [p for p in got['paths'] if p['path'] != 'SKILL.md']
        if rest:
            lines.append('Its files (read one with skill and file):\n' + '\n'.join(f'- {p["path"]} ({workspace.size_word(p["size"])}{", a script" if p["script"] else ""})' for p in rest[:100]))
        if any(p['script'] for p in rest):
            lines.append(self._scripts(name, rest))
        if (named := tools_named(meta)) is not None:
            lines.append(self._narrow(name, named))
        self.loaded.append(name)
        return '\n\n'.join(lines)

    def _scripts(self, name: str, rest: list[dict]) -> str:
        """Its scripts, put where they can be run: the chat's workspace, as far as the mode lets askcat change it by itself"""
        from . import perm
        if not self.work or not self.work.code():
            return ('Its scripts cannot be run in this chat: it has no workspace' + ('' if not self.work else ' that may run programs') +
                    '. Do what you can without them, and tell the person that turning on the workspace lets you run them.')
        p = self.permits()
        mode = p.mode_now() if p else 'ask'
        if perm.ruling(mode, 'change', perm.of(self.core.db, self.uid)['most'], stays=True) != 'go':
            return 'Its scripts are not in the workspace: in this mode askcat does not put them there by itself. Say so if you need them.'
        put = self._copy(name)
        return (f'Its files are in the workspace, in skills/{name}/ ({put} new). Run a script there with the tool run, '
                f'e.g. python skills/{name}/scripts/…: it runs in the workspace\'s sandbox, as any program there, and only as this chat\'s mode allows.')

    def _copy(self, name: str) -> int:
        """Copies (free: the content is shared) of the skill's files, in the workspace's skills/<name>/; each only where it isn't there the same"""
        from corecat.storage.store import StoreError
        space, store, n = self.work.space, self.core.store, 0
        f = _folder(self.core, self.uid, name)
        have = space.files()
        for p, node in workspace.files_in(self.core.db, f).items():
            at = f'skills/{name}/{p}'
            if (h := have.get(at)) and h['object'] == node['object']:
                continue
            with contextlib.suppress(StoreError):
                if h:
                    space.trash(h)
                folder = space.folder(make=True)
                for part in at.split('/')[:-1]:
                    folder = store._folder(folder, part)
                space.left(store.copy(space.who, node['id'], folder['id'], conflict='fail'))
                n += 1
        return n

    # ---------- making and changing one, asked first ----------
    def _to_change(self, v, a):
        name = str(a.get('name') or '').strip()
        file = str(a.get('file') or 'SKILL.md').strip().lstrip('./') or 'SKILL.md'
        content = a.get('content')
        if APP_SEP in name:  # (an app's own: it comes with the app, and isn't the person's to change here)
            return f'Not asked: "{name}" is a skill that comes with the app {name.partition(APP_SEP)[0]}; it can\'t be changed. Make a skill of the person\'s own instead, with another name, if they want one.'
        if not isinstance(content, str) or not content.strip():
            return 'change_skill needs content: the whole new file.'
        if not NAME.match(name) or len(name) > MOST_NAME:
            return 'A skill\'s name is 1-64 lowercase letters, digits and hyphens.'
        if not good_path(file):
            return f'"{file}" is not a name a skill\'s file can have.'
        if file == 'SKILL.md':
            meta, _, problems = parse(content)
            if problems := problems + check(meta, name):
                return 'Not asked: that SKILL.md is not right: ' + '; '.join(problems) + '. Write it again.'
        there = _folder(self.core, self.uid, name)
        if not there and file != 'SKILL.md':
            return f'There is no skill "{name}" yet: write its SKILL.md first.'
        if getattr(self, 'lang', 'en') == 'ko':  # (the card in the page's language (next-44))
            what = f'스킬 "{name}" {"바꾸기" if there else "만들기"}: {file}' + (' (스크립트)' if is_script(file, content.encode()[:2]) else '') + f'\n\n{content}'
        else:
            what = f'{"Change" if there else "Make"} the skill "{name}": {file}' + (' (a script)' if is_script(file, content.encode()[:2]) else '') + f'\n\n{content}'
        return what, {'name': name, 'file': file, 'content': content}

    async def _change(self, v, a, once):
        import asyncio
        try:
            await asyncio.to_thread(write, self.core, self.uid, a['name'], {a['file']: a['content'].encode()})
            return f'Written: the skill {a["name"]}, {a["file"]}. The person can see and change it in Settings → Skills.'
        except No as e:
            return f'Not written: {e}'


def chat(core, uid: int, on, work=None, permits=lambda: None, temp: bool = False, apps=(), apps_spare=(), user=None) -> InChat | None:
    """The skills of a chat with these on (`on`: names, or ['*'] for all; '-<app>:<name>': an app's turned off); None: none there. `temp`: a
    temporary chat's (used, not changed). `apps`: the apps' skills told (on in it: app_skills less turned_off, picked for the question with
    the server's own models), `apps_spare`: the rest of those on"""
    names = [x for x in on if isinstance(x, str)][:MOST_SKILLS + 60] if isinstance(on, list) else []
    if not names and not apps and not apps_spare:
        return None
    try:
        got = InChat(core, uid, names, work, permits, temp, apps, apps_spare, user)
    except Exception as e:  # (never the answer's failure)
        print(f'askcat: the skills could not be read: {type(e).__name__}')
        return None
    return got or None


def bundled() -> tuple[str, bytes]:
    """The CSW Studio skill, for outside harnesses: (its name, its SKILL.md)"""
    from pathlib import Path
    p = Path(__file__).parent / 'bundled' / 'csw-studio' / 'SKILL.md'
    return 'csw-studio', p.read_bytes()


def bundled_zip() -> bytes:
    import io
    import zipfile
    name, data = bundled()
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo(f'{name}/SKILL.md', time.localtime()[:6]), data)
    return out.getvalue()
