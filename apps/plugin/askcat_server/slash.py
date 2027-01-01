"""Skills as "/" commands (05_skills.md, next-49): the same Agent Skills as skills.py's, in the same places, listed for the "/" menus of
the command windows (corecat's GET _ask/skills) and of askcat's own chat box, and run as the person's question.

A skill is one folder with its SKILL.md (the spec's name and description, and under `metadata:` what people are shown):

    ---
    name: odd-pages                       (what follows "/": English, a-z, 0-9 and -)
    description: Extract the odd pages into a new document.
    metadata:
      title: Odd pages only
      title-ko: 홀수 쪽만
      description-ko: 홀수 쪽만 새 문서로 뽑아요.
      needs: document                     (optional: document | page | selection | items; none: it fits anywhere)
      apps: everywhere                    (optional: shown in every app; else only its own app's (a built-in), or everywhere (the person's))
    ---
    Extract the odd pages of {document} into a new document, opened here. {input}

Its body is the prompt: {document}, {page}, {selection} and {items} name what the window has open (given with the question as its
context), {input} is what was typed after "/name" ('' for nothing).

Where they come from: `builtin`, each running app's own (corecat's core.tools.skills, App(skills='skills'): askcat's too, in
askcat_server/skills); `mine`, the person's (skills.py's, in My files, AppData/askcat/skills/<name>/); `received`, one shared with the
person's account by another (corecat's sharing), listed to be installed, never run before it is. Each one's on/off, pin, last use, and for
a copy of a built-in the built-in's version it was copied from, are kept in askcat_skill_marks (a schema step of its own, at the end: a
reader takes it missing as nothing set)."""
import contextlib
import hashlib
import re
import time

from . import skills as S

ME = 'askcat'
NEEDS = ('document', 'page', 'selection', 'items')
SOURCES = ('builtin', 'mine', 'received')
MOST_LISTED = 50
MOST_INPUT = 20_000
MOST_TITLE, MOST_ABOUT = 80, 200
SCHEMA = """
create table if not exists askcat_skill_marks ( -- (next-49: a skill's on/off, pin, last use, and a copy's built-in version: by its key)
  user_id integer not null, key text not null, off integer not null default 0, pinned integer not null default 0, used real,
  base text, primary key (user_id, key));
"""
PLACEHOLDER = re.compile(r'\{(document|page|selection|items|input)\}')
REFERS = {'document': 'the document open here', 'page': 'the page open here', 'selection': 'the selected text (given above)',
          'items': 'the selected items (given above)'}


class Missing(Exception):
    """No such skill here (said to the person: a 404)"""


# ---------- names ----------
def slug(title: str, taken=()) -> str:
    """An English name for "/" from a title: its ASCII letters and digits, lowercased, hyphens between; else (Korean only, say)
    skill-<n>, the first one not taken"""
    s = re.sub(r'[^a-z0-9]+', '-', str(title or '').lower()).strip('-')
    s = re.sub(r'-{2,}', '-', s)[:S.MOST_NAME].strip('-')
    if s and S.NAME.match(s) and s not in taken:
        return s
    if s and S.NAME.match(s):
        for n in range(2, 1000):
            if (x := f'{s[:S.MOST_NAME - 4]}-{n}') not in taken:
                return x
    for n in range(1, 10_000):
        if (x := f'skill-{n}') not in taken:
            return x
    return 'skill-' + hashlib.sha256(str(title).encode()).hexdigest()[:8]


def good_name(name) -> bool:
    return isinstance(name, str) and len(name) <= S.MOST_NAME and bool(S.NAME.match(name))


# ---------- the marks ----------
def _marks(db, uid: int) -> dict:
    try:
        return {r['key']: dict(r) for r in db.q('select key, off, pinned, used, base from askcat_skill_marks where user_id = ?', uid)}
    except Exception:  # (the table not there yet: nothing set)
        return {}


def mark(db, uid: int, key: str, **what):
    for f in what:
        assert f in ('off', 'pinned', 'used', 'base')
    db.run('insert or ignore into askcat_skill_marks (user_id, key) values (?, ?)', uid, key)
    for f, v in what.items():
        db.run(f'update askcat_skill_marks set {f} = ? where user_id = ? and key = ?', v, uid, key)


def forget(db, uid: int, key: str):
    with contextlib.suppress(Exception):
        db.run('delete from askcat_skill_marks where user_id = ? and key = ?', uid, key)


# ---------- reading a skill's head ----------
def _metadata(m) -> dict:
    """metadata's keys, lowercased: a map (skills.parse's) or its lines (corecat's meta text)"""
    out = {}
    if isinstance(m, dict):
        items = m.items()
    elif isinstance(m, str):
        items = [line.partition(':')[::2] for line in m.replace('\r\n', '\n').split('\n') if ':' in line]
    else:
        items = []
    for k, v in items:
        if isinstance(v, str):
            v = ' '.join(v.split())
            if len(v) >= 2 and v[0] == v[-1] and v[0] in '"\'':
                v = v[1:-1].strip()
            out[str(k).strip().lower()] = v
    return out


def _cut(v, most) -> str:
    return ' '.join(str(v or '').split())[:most]


def entry(name: str, description: str, metadata, body: str, source: str, app_of: str | None, shown: dict | None = None) -> dict:
    """A skill as askcat lists it: {key, name, title: {en, ko}, about: {en, ko}, apps, needs, source, app_of, body, sha}"""
    m, shown = _metadata(metadata), shown or {}
    title_en = _cut(m.get('title') or m.get('title-en') or (shown.get('title') or {}).get('en') or name.replace('-', ' ').capitalize(), MOST_TITLE)
    title_ko = _cut(m.get('title-ko') or (shown.get('title') or {}).get('ko') or title_en, MOST_TITLE)
    about_en = _cut(description or (shown.get('description') or {}).get('en'), MOST_ABOUT)
    about_ko = _cut(m.get('description-ko') or (shown.get('description') or {}).get('ko') or about_en, MOST_ABOUT)
    needs = shown.get('needs') if shown.get('needs') in NEEDS else m.get('needs') if m.get('needs') in NEEDS else None
    where = str(m.get('apps') or '').strip().lower()
    everywhere = shown.get('everywhere') is True or where in ('everywhere', '*', 'all')
    if everywhere or (not where and not app_of):
        apps = ['*']
    elif where:
        apps = [a for a in re.split(r'[\s,\[\]]+', where) if re.match(r'^[a-z0-9][a-z0-9-]{0,39}$', a)][:20] or ([app_of] if app_of else ['*'])
    else:
        apps = [app_of]
    key = f'{app_of}:{name}' if source == 'builtin' else name
    return {'key': key, 'name': name, 'title': {'en': title_en, 'ko': title_ko}, 'about': {'en': about_en, 'ko': about_ko}, 'apps': apps, 'needs': needs,
            'source': source, 'app_of': app_of if source == 'builtin' else None, 'body': body,
            'sha': hashlib.sha256(f'{description}\n{body}'.encode()).hexdigest()[:16]}


def skill_md(e: dict, name: str | None = None) -> str:
    """A listed skill back as a SKILL.md (a built-in copied to the person's own, an editor's fields)"""
    def q(v):
        v = ' '.join(str(v or '').split())
        return v if v and not re.search(r'[:#\'"{}\[\],&*?|<>=!%@`]', v[:1] + v) else '"' + v.replace('\\', '\\\\').replace('"', '\\"') + '"'
    lines = ['---', f'name: {name or e["name"]}', f'description: {q(e["about"]["en"] or e["title"]["en"])}', 'metadata:', f'  title: {q(e["title"]["en"])}']
    if e['title'].get('ko') and e['title']['ko'] != e['title']['en']:
        lines.append(f'  title-ko: {q(e["title"]["ko"])}')
    if e['about'].get('ko') and e['about']['ko'] != e['about']['en']:
        lines.append(f'  description-ko: {q(e["about"]["ko"])}')
    if e.get('needs') in NEEDS:
        lines.append(f'  needs: {e["needs"]}')
    apps = [a for a in e.get('apps') or [] if a != '*']
    lines.append(f'  apps: {", ".join(apps)}' if apps else '  apps: everywhere')
    return '\n'.join([*lines, '---', '', str(e.get('body') or '').strip(), ''])


# ---------- every skill of the account ----------
def builtins(core, user) -> list[dict]:
    """The running apps' own (askcat's too), as corecat lists them"""
    from . import apptools
    r = apptools.registry(core)
    if not r or not hasattr(r, 'skills'):
        return []
    try:
        got = r.skills(user) or []
    except Exception as e:
        print(f"askcat: the apps' skills could not be listed: {type(e).__name__}")
        return []
    mine_apps, off = apptools.allowed_apps(core.db, user['id']), apptools._off_for_server(core)
    out = []
    for x in got:
        if not isinstance(x, dict) or not x.get('app') or x['app'] in off or (x['app'] != ME and mine_apps is not None and x['app'] not in mine_apps):
            continue
        meta = x.get('meta') if isinstance(x.get('meta'), dict) else {}
        out.append(entry(str(x.get('name') or ''), str(x.get('description') or ''), meta.get('metadata'), str(x.get('body') or ''), 'builtin', x['app'],
                         x.get('shown') if isinstance(x.get('shown'), dict) else None))
    return [e for e in out if good_name(e['name'])]


def own(core, uid: int) -> list[dict]:
    """The person's own skills (skills.py's folders) that read as the spec has them"""
    out = []
    for f in S._folders(core.db, S._root(core, uid))[:S.MOST_SKILLS]:
        with contextlib.suppress(S.No, Exception):
            files = S.workspace.files_in(core.db, f, 50)
            md = files.get('SKILL.md')
            if not md:
                continue
            meta, body, problems = S.parse(S._text(S._bytes(core, uid, md, S.MOST_SKILL_MD)))
            if problems or S.check(meta, f['name']):
                continue
            e = entry(f['name'], str(meta.get('description') or ''), meta.get('metadata'), body, 'mine', None)
            e['changed'] = f['changed']
            out.append(e)
    return out


def received(core, user) -> list[dict]:
    """Skills others shared with this account (a folder with a SKILL.md), to install: never run as they are"""
    from . import made
    out = []
    try:
        who = made._who(core, user['id'])
        rows = core.store.shared_with(who)
    except Exception:
        return []
    for r in rows[:100]:
        if r.get('kind') != 'folder' or not good_name(r.get('name')):
            continue
        with contextlib.suppress(Exception):
            n = core.db.one('select * from store_nodes where id = ?', r['id'])
            md = S.workspace.files_in(core.db, n, 50).get('SKILL.md')
            if not md:
                continue
            data = b''.join(core.store.read(core.store.object_of(who, md['id'])))
            meta, body, problems = S.parse(S._text(data))
            if problems or S.check(meta, r['name']):
                continue
            e = entry(r['name'], str(meta.get('description') or ''), meta.get('metadata'), body, 'received', None)
            e.update(key=f'received:{r["id"]}', node=r['id'], **{'from': r.get('from') or ''})
            out.append(e)
    return out


def everything(core, user, with_received: bool = True) -> list[dict]:
    """Every skill of the account, each with on, pinned, used; a copy of a built-in (its mark's base) hides that built-in, and says
    `newer` when the built-in has changed since"""
    db, uid = core.db, user['id']
    marks, mine, built = _marks(db, uid), own(core, uid), builtins(core, user)
    by_key = {b['key']: b for b in built}
    hidden = set()
    for e in mine:
        base = (marks.get(e['key']) or {}).get('base') or ''
        k, _, sha = base.partition('@')
        if k in by_key:
            hidden.add(k)
            e['copy_of'] = k
            if by_key[k]['sha'] != sha:
                e['newer'] = True
    names = {e['name'] for e in mine}
    out = [*mine, *(b for b in built if b['key'] not in hidden and b['name'] not in names), *(received(core, user) if with_received else [])]
    for e in out:
        m = marks.get(e['key']) or {}
        e['on'] = not m.get('off') if e['source'] != 'received' else False
        e['pinned'] = bool(m.get('pinned')) and e['source'] != 'received'
        e['used'] = m.get('used') or 0
    return out


def _fits(e: dict, app: str | None, needs) -> bool:
    app = app or ME
    if '*' not in e['apps'] and app not in e['apps']:
        return False
    if needs is None or not e.get('needs'):
        return True
    return e['needs'] in needs


def _score(e: dict, q: str) -> int:
    """How well a search fits (0: not at all): the name's start, then words' starts, then anywhere, then its letters in order"""
    if not q:
        return 1
    q = q.casefold().lstrip('/')
    hay = [e['name'], e['title']['en'], e['title']['ko'], e['about']['en'], e['about']['ko']]
    hay = [h.casefold() for h in hay if h]
    if any(h.startswith(q) for h in hay[:3]):
        return 4
    if any(re.search(r'(^|[\s-])' + re.escape(q), h) for h in hay):
        return 3
    if any(q in h for h in hay):
        return 2
    if any(_inorder(q, h) for h in hay[:3]):
        return 1
    return 0


def _inorder(q: str, h: str) -> bool:
    it = iter(h)
    return all(c in it for c in q if not c.isspace())


def listed(core, user, app: str | None = None, needs=None, q: str | None = None, lang: str = 'en') -> list[dict]:
    """The "/" list: on, fitting this app and what its context gives (`needs`: a list; None: not said), found by `q`; pinned first, then
    the latest used, then by title. Each {name, title, about, apps, needs, pinned, source, app_of} in `lang`"""
    lang = lang if lang in ('en', 'ko') else 'en'
    got = [(e, _score(e, q or '')) for e in everything(core, user, with_received=False) if e['on'] and _fits(e, app, needs)]
    got = [x for x in got if x[1]]
    got.sort(key=lambda x: (not x[0]['pinned'], -x[1], -(x[0]['used'] or 0), x[0]['title'][lang].casefold()))
    return [{'name': e['name'], 'title': e['title'][lang], 'about': e['about'][lang], 'apps': e['apps'], 'needs': e['needs'], 'pinned': e['pinned'],
             'source': e['source'], 'app_of': e['app_of']} for e, _ in got[:MOST_LISTED]]


def find(core, user, name: str, app: str | None = None) -> dict:
    """The one skill "/name" runs here: on, and fitting this app. Missing else"""
    for e in everything(core, user, with_received=False):
        if e['name'] == name and e['on'] and _fits(e, app, None):
            return e
    raise Missing(f'There is no skill "/{name}" here.')


# ---------- running one ----------
def expand(e: dict, given: str = '', names: dict | None = None) -> str:
    """Its prompt, filled: what the window has open named (as it's given with the question), {input} what was typed after it; a placeholder
    the context doesn't give, ''"""
    names, given = names or {}, str(given or '')[:MOST_INPUT].strip()
    body = str(e.get('body') or '').strip()
    out = PLACEHOLDER.sub(lambda m: given if m.group(1) == 'input' else names.get(m.group(1)) or '', body)  # (what the context doesn't give: nothing, never braces)
    if given and '{input}' not in body:
        out = f'{out}\n\n{given}'
    return out.strip()


def names_of(context) -> dict:
    """What a window's context says is open, for a prompt's placeholders"""
    out = {}
    for x in context or []:
        if not isinstance(x, dict):
            continue
        src = x.get('source') if isinstance(x.get('source'), dict) else {}
        k, label = x.get('kind'), _cut(x.get('title') or src.get('title') or x.get('name') or x.get('label'), 120)
        if k == 'text':
            out.setdefault('selection', 'the selected text (given above)')
        elif k in ('tabs', 'items', 'list'):
            out.setdefault('items', 'the items given above')
        elif k in ('file', 'pdf', 'document', 'scope'):
            out.setdefault('document', f'the document open here ("{label}")' if label else REFERS['document'])
        elif k in ('page', 'url'):
            out.setdefault('page', f'the page open here ("{label}")' if label else REFERS['page'])
    return out


TYPED = re.compile(r'^/([a-z0-9]+(?:-[a-z0-9]+)*)(?:\s+([\s\S]*))?$')


def typed(text) -> tuple[str, str] | None:
    """(name, input) of a question typed as "/name input"; None else"""
    m = TYPED.match(str(text or '').strip()) if isinstance(text, str) else None
    return (m.group(1), (m.group(2) or '').strip()) if m else None


def used(db, uid: int, e: dict):
    with contextlib.suppress(Exception):
        mark(db, uid, e['key'], used=time.time())


# ---------- the person's own: made, changed, copied, installed ----------
def taken(core, uid: int) -> set:
    return {f['name'] for f in S._folders(core.db, S._root(core, uid))}


def from_fields(f: dict) -> dict:
    """An editor's fields (or a tool's arguments) as a listed skill: name, title, about, needs, apps, body. S.No for what can't be"""
    title_en = _cut(f.get('title') or f.get('title_en'), MOST_TITLE)
    if not title_en:
        raise S.No('title: what the "/" menu shows')
    body = str(f.get('prompt') or f.get('body') or '').strip()
    if not body:
        raise S.No('prompt: what the skill asks')
    if len(body) > MOST_INPUT:
        raise S.No(f'prompt: at most {MOST_INPUT} characters')
    needs = f.get('needs') if f.get('needs') in NEEDS else None
    apps = [a for a in f.get('apps') or [] if isinstance(a, str) and re.match(r'^[a-z0-9][a-z0-9-]{0,39}$', a)][:20] if isinstance(f.get('apps'), list) else []
    return {'title': {'en': title_en, 'ko': _cut(f.get('title_ko') or title_en, MOST_TITLE)},
            'about': {'en': _cut(f.get('about') or f.get('about_en') or title_en, MOST_ABOUT), 'ko': _cut(f.get('about_ko') or f.get('about') or f.get('about_en') or title_en, MOST_ABOUT)},
            'needs': needs, 'apps': apps or ['*'], 'body': body}


def name_for(core, uid: int, name, title: str, was: str | None = None) -> tuple[str, bool]:
    """(the name it's saved as, whether it was changed): one asked for if it's good and free, else an English slug of the title"""
    have = taken(core, uid) - ({was} if was else set())
    if good_name(name) and name not in have:
        return name, False
    return slug(title if not good_name(name) else name, have), True


def save(core, uid: int, f: dict, was: str | None = None) -> dict:
    """An editor's skill written (a new one, or `was` changed, renamed if its name changed): {name, renamed}"""
    e = from_fields(f)
    name, renamed = name_for(core, uid, f.get('name'), e['title']['en'], was)
    if was and not S._folder(core, uid, was):
        raise S.No(f'there is no skill "{was}"')
    S.write(core, uid, name, {'SKILL.md': skill_md({**e, 'name': name}).encode()}, new=not was or name != was, source=None if not was else False)
    if was and name != was:
        marks = _marks(core.db, uid).get(was)
        S.remove(core, uid, was)
        forget(core.db, uid, was)
        if marks:
            mark(core.db, uid, name, off=marks['off'], pinned=marks['pinned'], used=marks['used'], base=marks['base'])
    return {'name': name, 'renamed': renamed}


def copy(core, user, key: str, name: str | None = None) -> dict:
    """A built-in (or one of the person's own) copied to theirs, to change: {name}. A built-in's copy hides it, and knows its version"""
    e = next((x for x in everything(core, user, with_received=False) if x['key'] == key), None)
    if not e:
        raise Missing(f'There is no skill {key}.')
    uid = user['id']
    new, _ = name_for(core, uid, name or e['name'], e['title']['en'])
    S.write(core, uid, new, {'SKILL.md': skill_md(e, new).encode()}, new=True, source=None)
    if e['source'] == 'builtin':
        mark(core.db, uid, new, base=f'{e["key"]}@{e["sha"]}')
    return {'name': new}


def reset(core, user, name: str) -> dict:
    """A copy of a built-in back to the built-in: the copy to the trash"""
    uid = user['id']
    base = ((_marks(core.db, uid).get(name) or {}).get('base') or '').partition('@')[0]
    if not base:
        raise S.No(f'"{name}" is not a copy of a built-in skill')
    S.remove(core, uid, name)
    forget(core.db, uid, name)
    return {'builtin': base}


def preview(core, uid: int, text: str) -> dict:
    """A SKILL.md to install, read as it would be: {skill (as listed, its body whole), name, renamed, problems}"""
    meta, body, problems = S.parse(str(text or ''))
    asked = meta.get('name') if isinstance(meta.get('name'), str) else ''
    shown_ = entry(asked or 'skill', str(meta.get('description') or ''), meta.get('metadata'), body, 'received', None)
    problems = [p for p in problems + S.check({**meta, 'name': 'x'}) if not p.startswith('name')]
    if not body.strip():
        problems.append('it has no prompt (the text after its head)')
    name, renamed = name_for(core, uid, asked, shown_['title']['en'])
    return {'skill': {**shown_, 'name': name}, 'name': name, 'renamed': renamed or asked != name, 'asked': asked, 'problems': problems}


def install(core, user, text: str | None = None, node: str | None = None, name: str | None = None) -> dict:
    """A skill installed from a SKILL.md's text (a file dropped or picked) or a folder shared with the account: {name}"""
    from . import made
    uid = user['id']
    files: dict[str, bytes] = {}
    if node:
        r = next((x for x in received(core, user) if x['node'] == node), None)
        if not r:
            raise Missing('That shared skill is not there any more.')
        who = made._who(core, uid)
        folder = core.db.one('select * from store_nodes where id = ?', node)
        for p, n in S.workspace.files_in(core.db, folder, S.MOST_FILES).items():
            if p == 'SKILL.md' or p.startswith('references/'):
                files[p] = b''.join(core.store.read(core.store.object_of(who, n['id'])))
        text = files.get('SKILL.md', b'').decode('utf-8', 'replace')
    got = preview(core, uid, text or '')
    if got['problems']:
        raise S.No('; '.join(got['problems']))
    new, _ = name_for(core, uid, name or got['name'], got['skill']['title']['en'])
    meta, body, _ = S.parse(text or '')
    files['SKILL.md'] = skill_md({**got['skill'], 'body': body}, new).encode()
    S.write(core, uid, new, files, new=True, source=None)
    return {'name': new}


def share(core, user, name: str, username: str) -> dict:
    from . import made
    f = S._folder(core, user['id'], name)
    if not f:
        raise S.No(f'there is no skill "{name}"')
    to = core.db.one('select id from users where username = ? and disabled = 0', str(username or ''))
    if not to:
        raise Missing('There is no such account on this server.')
    core.store.share(made._who(core, user['id']), f['id'], to['id'], 'viewer', app=ME)
    return {'shared': True}


def restore(core, uid: int, name: str) -> dict:
    """A skill deleted (to the trash) brought back"""
    from . import made
    root = S._root(core, uid)
    n = root and core.db.one("select * from store_nodes where parent = ? and kind = 'folder' and name = ? and trashed is not null order by trashed desc", root['id'], name)
    if not n:
        raise Missing(f'"{name}" is not in the trash.')
    if S._folder(core, uid, name):
        raise S.No(f'there is a skill "{name}" again: rename it first')
    core.store.restore(made._who(core, uid), n['id'])
    return {'name': name}


# ---------- askcat's own tools for them ----------
def tools(core, user, lang: str, change: bool) -> list:
    """list_skills, read_skill (reads), run_skill (gives the prompt to do now); and, from a browser only (`change`: never an outside
    program's token), make_skill, edit_skill, set_skill (on/off, pin: light) and delete_skill (to the trash: brought back from the
    skills page), each a change on its card"""
    from .tools import Tool, Wrong
    uid, ko = user['id'], lang == 'ko'
    one = lambda name: next((e for e in everything(core, user, with_received=False) if e['name'] == name), None)
    shown_ = lambda e: {'name': e['name'], 'title': e['title'][lang if lang in ('en', 'ko') else 'en'], 'about': e['about'][lang if lang in ('en', 'ko') else 'en'],
                        'source': e['source'], 'app_of': e['app_of'], 'apps': e['apps'], 'needs': e['needs'], 'on': e['on'], 'pinned': e['pinned']}

    async def list_run(v, a, once):
        import json
        q = str(a.get('q') or '')
        return json.dumps({'skills': [shown_(e) for e in everything(core, user, with_received=False) if _score(e, q)][:MOST_LISTED]}, ensure_ascii=False)

    async def read_run(v, a, once):
        import json
        e = one(str(a.get('name') or ''))
        if not e:
            return Wrong(f'There is no skill "{a.get("name")}". Call list_skills to see them.')
        return json.dumps({**shown_(e), 'prompt': e['body'], 'copy_of': e.get('copy_of')}, ensure_ascii=False)

    async def run_run(v, a, once):
        e = one(str(a.get('name') or ''))
        if not e or not e['on']:
            return Wrong(f'There is no skill "{a.get("name")}" that is on. Call list_skills to see them.')
        used(core.db, uid, e)
        return f'(The skill /{e["name"]}: do this now, as the person asked it.)\n\n' + expand(e, str(a.get('input') or ''))

    out = [Tool('list_skills', 'List the "/" skills (saved prompts) the person has: built-in, their own; on or off, pinned. Give q to search.',
                {'q': {'type': 'string', 'description': 'Words to find a skill by'}}, list_run, 'read', optional=('q',)),
           Tool('read_skill', 'Read one "/" skill: its prompt and where it shows.', {'name': {'type': 'string'}}, read_run, 'read'),
           Tool('run_skill', 'Run one "/" skill now, as if the person typed /name: gives its prompt to follow.', {'name': {'type': 'string'}, 'input': {'type': 'string', 'description': 'What would follow /name'}},
                run_run, 'read', optional=('input',))]
    if not change:
        return out
    F = {'name': {'type': 'string', 'description': 'What follows "/": English, lowercase letters, digits and hyphens (made from the title if not)'},
         'title': {'type': 'string', 'description': 'Its title in English'}, 'title_ko': {'type': 'string', 'description': 'Its title in Korean'},
         'about': {'type': 'string', 'description': 'One line on what it does, in English'}, 'about_ko': {'type': 'string', 'description': 'The same, in Korean'},
         'needs': {'type': 'string', 'enum': list(NEEDS), 'description': 'What must be open for it to show (none: anywhere)'},
         'apps': {'type': 'array', 'items': {'type': 'string'}, 'description': 'The apps whose "/" menus show it; none: every app'},
         'prompt': {'type': 'string', 'description': 'What it asks, in English, with {document}, {page}, {selection}, {items} for what is open and {input} for what is typed after it'}}

    def card_of(what: str, f: dict, name: str) -> str:
        e = from_fields(f)
        return (f'{what}: /{name}\n' + (f'{e["title"]["ko"]} · {e["about"]["ko"]}' if ko else f'{e["title"]["en"]} · {e["about"]["en"]}')
                + f'\n\n{e["body"]}')

    def make_plan(v, a):
        try:
            name, _ = name_for(core, uid, a.get('name'), from_fields(a)['title']['en'])
            return card_of('스킬 만들기' if ko else 'Make the skill', a, name), {**a, 'name': name}
        except S.No as e:
            return Wrong(f'make_skill: {e}. Nothing was done.')

    async def make_run(v, a, once):
        try:
            got = save(core, uid, a)
        except S.No as e:
            return f'make_skill failed: {e}. Nothing was done.'
        return f'Made the skill /{got["name"]}' + (' (its name made English from its title)' if got['renamed'] else '') + '. It shows in the "/" menus now.'

    def edit_plan(v, a):
        e = one(str(a.get('name') or ''))
        if not e or e['source'] != 'mine':
            return Wrong(f'edit_skill: "{a.get("name")}" is not one of the person\'s own skills (a built-in is copied first: make_skill with its prompt). Nothing was done.')
        f = {'name': a.get('new_name') or e['name'], 'title': a.get('title') or e['title']['en'], 'title_ko': a.get('title_ko') or e['title']['ko'],
             'about': a.get('about') or e['about']['en'], 'about_ko': a.get('about_ko') or e['about']['ko'], 'needs': a.get('needs', e['needs']),
             'apps': a.get('apps') if isinstance(a.get('apps'), list) else [x for x in e['apps'] if x != '*'], 'prompt': a.get('prompt') or e['body']}
        try:
            return card_of('스킬 고치기' if ko else 'Change the skill', f, f['name']), {**f, 'was': e['name']}
        except S.No as x:
            return Wrong(f'edit_skill: {x}. Nothing was done.')

    async def edit_run(v, a, once):
        try:
            got = save(core, uid, a, a.get('was'))
        except S.No as e:
            return f'edit_skill failed: {e}. Nothing was done.'
        return f'Changed the skill /{got["name"]}.'

    def set_plan(v, a):
        e = one(str(a.get('name') or ''))
        if not e:
            return Wrong(f'set_skill: there is no skill "{a.get("name")}". Nothing was done.')
        if not isinstance(a.get('on'), bool) and not isinstance(a.get('pinned'), bool):
            return Wrong('set_skill: give on, pinned or both (true or false). Nothing was done.')
        what = [x for x in ((('켜기' if a['on'] else '끄기') if ko else ('On' if a['on'] else 'Off')) if isinstance(a.get('on'), bool) else None,
                            (('고정' if a['pinned'] else '고정 풀기') if ko else ('Pin' if a['pinned'] else 'Unpin')) if isinstance(a.get('pinned'), bool) else None) if x]
        return f'/{e["name"]} · {e["title"][lang if lang in ("en", "ko") else "en"]}: {", ".join(what)}', {**a, 'key': e['key']}

    async def set_run(v, a, once):
        mark(core.db, uid, a['key'], **({'off': 0 if a['on'] else 1} if isinstance(a.get('on'), bool) else {}), **({'pinned': 1 if a['pinned'] else 0} if isinstance(a.get('pinned'), bool) else {}))
        return f'Done: /{a["name"]}' + (f' is {"on" if a["on"] else "off"}' if isinstance(a.get('on'), bool) else '') + (f', {"pinned" if a["pinned"] else "unpinned"}' if isinstance(a.get('pinned'), bool) else '') + '.'

    def delete_plan(v, a):
        e = one(str(a.get('name') or ''))
        if not e or e['source'] != 'mine':
            return Wrong(f'delete_skill: "{a.get("name")}" is not one of the person\'s own skills (a built-in is turned off with set_skill instead). Nothing was done.')
        return (f'스킬 지우기: /{e["name"]} · {e["title"]["ko"]} (휴지통으로: 스킬 화면에서 되돌릴 수 있어요)' if ko else
                f'Delete the skill: /{e["name"]} · {e["title"]["en"]} (to the trash: it can be brought back from the skills page)'), a

    async def delete_run(v, a, once):
        try:
            S.remove(core, uid, str(a['name']))
        except S.No as e:
            return f'delete_skill failed: {e}. Nothing was done.'
        return f'Deleted /{a["name"]} (to the trash: the person can bring it back from the skills page).'

    edit_f = {**F, 'new_name': {'type': 'string', 'description': 'A new name, if it should change'}}
    out += [Tool('make_skill', 'Make a new "/" skill: a saved prompt the person runs by typing /name. Shown to the person first.', F, make_run, 'change', make_plan,
                 optional=('name', 'title_ko', 'about', 'about_ko', 'needs', 'apps')),
            Tool('edit_skill', 'Change one of the person\'s own "/" skills (give only what changes). Shown first.', edit_f, edit_run, 'change', edit_plan,
                 optional=tuple(k for k in edit_f if k != 'name')),
            Tool('set_skill', 'Turn a "/" skill on or off, or pin it (pinned ones come first).', {'name': {'type': 'string'}, 'on': {'type': 'boolean'}, 'pinned': {'type': 'boolean'}},
                 set_run, 'change', set_plan, optional=('on', 'pinned'), light=True),
            Tool('delete_skill', 'Delete one of the person\'s own "/" skills (to the trash; it can be brought back). Asked first.', {'name': {'type': 'string'}}, delete_run, 'change', delete_plan)]
    return out
