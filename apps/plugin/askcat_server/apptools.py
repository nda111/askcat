"""The other apps' tools, askcat as the server's `ask` service, and the server's own changes to an account's chats: every use of corecat
1.10.0's new API (corecat's tools.py, routes/ask.py, core.sync_put; .claude/tasks/38_corecat_1_10_api.md) is in this module and nowhere
else. On an older corecat (1.8, 1.9: askcat's package still names the released 1.8.0) there are no apps' tools, no ask service and
no core.sync_put: what's here then does without (no tools, nothing provided, the same op written as corecat 1.10 writes it).

What's used of corecat 1.10:
- `tools.list(user)` -> Spec: .app, .name, .full ('bibcat_find'), .what, .schema, .kind, .touches ({en, ko}), .hints (MCP's);
- `tools.card(user, app, name, args, lang)` -> what the person is shown before it's done (ToolError('bad-args') for wrong arguments);
- `await tools.acall(user, app, name, args, by='askcat', lang=)` -> Result, held with `with` while its files are read
  (`result.open(file).read()`), `.text` | `.data`, `.files` [File(node, pages, name, type, size)], `.pictures` [Picture: .type, .label,
  .size, .base64()] (1.10.0-dev.2), `.cut`, `.for_model()`;
  or raises ToolError(.code, .message);
- `App(provides=['ask'])` and `@app.provide('ask')` on `(core) -> the provider` (ask.py);
- `core.sync_put(uid, app, body, id=, device=)`;
- (corecat 1.11.0) `core.mail_send(uid, app, to, body, note='', via='')`, which an app's tool calls: corecat marks it with the running Call's
  `by` itself (corecat.tools.current_call()), so mail sent by a tool askcat runs says "Sent with askcat" (by=ME).

A tool is kept by (app, name). The name a model is shown is `<app>_<name>` (Spec.full), and that is never split back: it's looked up in
`named`.

askcat's own part here: which apps' tools an account may use, by the admin (`askcat_app_tools`; none: all), and the words a model or an
outside program is told when a tool isn't for it."""
import asyncio
import base64
import inspect
import json
import re

ME = 'askcat'
MOST_TEXT = 24_000   # (characters of a tool's text or JSON given to a model: corecat cuts there too)
MOST_FILE = 30 * 1024 * 1024
MOST_PICTURE = 4 * 1024 * 1024   # (a picture given to an outside program, as base64)
PICTURES_MOST = 4    # (a result's pictures: corecat's tools.PICTURES_MOST)
ANSWER_PICTURES = 8  # (pictures from tools a model is shown in one answer; past that, said in words)
CODES = ('not-found', 'locked', 'not-allowed', 'bad-args', 'too-big', 'failed', 'timeout', 'busy', 'no-tool')
SCHEMA = """
create table if not exists askcat_app_tools (
  user_id integer primary key references users(id) on delete cascade,
  apps text not null); -- (JSON: the apps whose tools the account may use, by the admin. No row: all)
"""


try:
    from corecat.tools import ToolError  # (corecat 1.10.0)
except ImportError:
    class ToolError(Exception):
        """A tool's failure, as corecat's registry gives it: a code of CODES and a message for the model"""

        def __init__(self, code: str, message: str = ''):
            super().__init__(message or code)
            self.code, self.message = (code if code in CODES else 'failed'), message or code


def registry(core):
    return getattr(core, 'tools', None)


# ---------- which apps ----------
def apps_info(core) -> dict:
    """The apps running on the server, by name: {name, color: [light, dark] | None, logo}. askcat itself left out"""
    plugins = getattr(core, 'plugins', None)
    try:
        rows = plugins.info() if plugins else []
    except Exception:
        rows = []
    return {r['name']: {'name': r['name'], 'color': r.get('color'), 'logo': r.get('logo')} for r in rows if r.get('on') and r['name'] != ME}


def _off_for_server(core) -> set:
    plugins = getattr(core, 'plugins', None)
    try:
        return set(plugins.admin_off()) if plugins else set()
    except Exception:
        return set()


def allowed_apps(db, uid: int) -> list[str] | None:
    """The apps whose tools the account may use, by the admin; None: all"""
    r = db.one('select apps from askcat_app_tools where user_id = ?', uid)
    if not r:
        return None
    try:
        got = json.loads(r['apps'])
        return [x for x in got if isinstance(x, str)] if isinstance(got, list) else None
    except ValueError:
        return None


def keep_apps(db, uid: int, apps: list[str] | None):
    if apps is None:
        db.run('delete from askcat_app_tools where user_id = ?', uid)
    else:
        db.run('insert into askcat_app_tools (user_id, apps) values (?, ?) on conflict (user_id) do update set apps = excluded.apps', uid, json.dumps(sorted(set(apps))))


# ---------- the tools ----------
def _spec(s) -> dict | None:
    """A registry's Spec as askcat keeps it for an answer or a listing (app and name apart: never from `full`)"""
    if s.app == ME:
        return None
    schema = s.schema
    touches = s.touches if isinstance(s.touches, dict) else {'en': str(s.touches or '')}
    return {'app': s.app, 'name': s.name, 'full': s.full, 'description': s.what, 'parameters': schema, 'params': schema.get('properties') or {},
            'optional': tuple(p for p in (schema.get('properties') or {}) if p not in (schema.get('required') or [])), 'kind': s.kind if s.kind in ('read', 'change', 'lasting') else 'lasting',
            'touches': {k: v for k, v in touches.items() if v}, 'annotations': dict(s.hints)}


HINTS = {'read': {'readOnlyHint': True, 'destructiveHint': False}, 'change': {'readOnlyHint': False, 'destructiveHint': True},
         'lasting': {'readOnlyHint': False, 'destructiveHint': True}}


def every(core, user) -> list[dict]:
    """All the tools corecat gives this account (its own rules: apps on, admin tools), whatever askcat's admin allows"""
    r = registry(core)
    if not r:
        return []
    try:
        got = r.list(user)
    except Exception as e:
        print(f'askcat: the apps\' tools could not be listed: {type(e).__name__}')
        return []
    off = _off_for_server(core)
    return [s for s in (_spec(x) for x in got or []) if s and s['app'] not in off]


def usable(core, user) -> list[dict]:
    """Those the account may use in askcat: of the apps the admin allows it"""
    mine = allowed_apps(core.db, user['id'])
    return [s for s in every(core, user) if mine is None or s['app'] in mine]


def named(core, user, full: str) -> tuple[dict | None, str, str]:
    """A tool by the name a model or a program gave; if it can't be used, why: '' (it can), 'admin' (not for this account), 'off' (the
    app is off on the server), 'none' (no such tool); and its app's name, where known (an app turned off: the one whose name begins it)"""
    s = next((x for x in every(core, user) if x['full'] == full), None)
    if s:
        mine = allowed_apps(core.db, user['id'])
        return s, '' if mine is None or s['app'] in mine else 'admin', s['app']
    app = next((a for a in sorted(_off_for_server(core), key=len, reverse=True) if full.startswith(a + '_')), None)
    return (None, 'off', app) if app else (None, 'none', '')


def apps_with_tools(core, user) -> list[dict]:
    """For the page's Apps menu: each app with tools, {name, color, logo, tools, changes, admin: off for this account by the admin}"""
    info, mine, out = apps_info(core), allowed_apps(core.db, user['id']), {}
    for s in every(core, user):
        a = out.setdefault(s['app'], {**(info.get(s['app']) or {'name': s['app'], 'color': None, 'logo': None}), 'tools': 0, 'changes': False, 'reads': 0})
        a['tools'] += 1
        a['reads'] += s['kind'] == 'read'
        a['changes'] = a['changes'] or s['kind'] != 'read'
        if mine is not None and s['app'] not in mine:
            a['admin'] = True
    return sorted(out.values(), key=lambda a: a['name'])


def card(core, user, s: dict, args: dict, lang: str) -> str:
    """Exactly what will be done, as the person is shown it. ToolError: arguments it wouldn't take (said to the model, no card made)"""
    return str(registry(core).card(user, s['app'], s['name'], args, lang))


async def call(core, user, s: dict, args: dict, lang: str = 'en') -> dict:
    """One call, as the account and as the tool's app: {text, files: [{name, type, size, text? | picture? (a data: address)}], cut}, the
    files read now through the result while it's held (askcat keeps no node id). Raises ToolError"""
    r = registry(core)
    if not r:
        raise ToolError('no-tool', 'There is no such tool.')
    try:
        res = await r.acall(user, s['app'], s['name'], args, by=ME, lang=lang)
    except ToolError:
        raise
    except Exception as e:
        if isinstance(getattr(e, 'code', None), str) and isinstance(getattr(e, 'message', None), str):  # (corecat's, by another import)
            raise ToolError(e.code, e.message) from None
        print(f"askcat: an app's tool failed: {type(e).__name__}")
        raise ToolError('failed', 'The tool failed.') from None
    return await asyncio.to_thread(_taken, res)


def _cut(text: str) -> str:
    return text if len(text) <= MOST_TEXT else text[:MOST_TEXT] + '\n[Cut here: the rest was too long. Ask for less (fewer pages, a narrower search).]'


def _taken(res) -> dict:
    """A result as askcat keeps it for the moment of the call: its files read while it's held, then let go"""
    with res:
        out = {'text': res.for_model(), 'files': [], 'cut': bool(getattr(res, 'cut', False))}
        if res.data is not None and res.text is None:
            out['data'] = res.data
        for f in list(res.files)[:8]:
            out['files'].append(_file(res, f))
        # (corecat 1.10.0's Picture: made for this call, its bytes only ever here, in memory, for this answer's model)
        if pics := [{'type': p.type, 'label': p.label, 'size': p.size, 'data': p.base64()} for p in list(getattr(res, 'pictures', None) or [])[:PICTURES_MOST]]:
            out['pictures'] = pics
    return out


def _file(res, f) -> dict:
    return read_file(lambda: res.open(f, MOST_FILE).read(), f.name or 'file', f.type, f.size, f.pages)


def read_file(read, name: str, kind: str, size: int, pages=None) -> dict:
    """A file lent for a while, as askcat gives it on: {name, type, size, text? | picture?}. `read()`: its bytes. A PDF's chosen pages
    (`pages`) also say which were given and of how many the PDF has: {given: [..], of: n}"""
    from .attach import PICTURES, TEXTISH, _pdf_text
    kind = (kind or '').split(';')[0]
    head = {'name': name, 'type': kind, 'size': size}
    try:
        data = read()
    except Exception as e:
        return {**head, 'text': f'[It could not be read: {getattr(e, "message", None) or "not allowed"}]'}
    if kind in PICTURES:
        return {**head, 'picture': f'data:{kind};base64,{base64.b64encode(data).decode()}'} if len(data) <= MOST_PICTURE else {**head, 'text': '[A picture too big to give here]'}
    if kind == 'application/pdf' or name.lower().endswith('.pdf'):
        try:
            if pages:
                text, given, of = _pdf_pages(data, pages)
                return {**head, 'text': _cut(text), 'given': given, 'of': of}
            return {**head, 'text': _cut(_pdf_text(data))}
        except Exception:
            return {**head, 'text': '[The PDF could not be read]'}
    if kind.startswith('text/') or kind in TEXTISH or not kind:
        try:
            return {**head, 'text': _cut(data.decode('utf-8'))}
        except UnicodeDecodeError:
            pass
    return {**head, 'text': f'[A file of a kind askcat can\'t read ({kind or "unknown"})]'}


def _pdf_pages(data: bytes, pages) -> tuple[str, list, int]:
    """(the pages' text, the pages given, how many pages the PDF has)"""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    try:
        out, given = [], []
        for p in pages:
            if isinstance(p, int) and 1 <= p <= len(doc) and p not in given:
                given.append(p)
                out.append(f'[Page {p}]\n' + doc[p - 1].get_textpage().get_text_range())
        return '\n\n'.join(out), given, len(doc)
    finally:
        doc.close()


def for_model(got: dict) -> str:
    """What a model is given of a result: its text or JSON (Result.for_model), then its files' text (a picture file is named, not shown: a
    tool's answer is words), and a line for each picture of the result's own (Picture: given as an image after the results, `Shown`); a list,
    with how many came back (`counted`: small models count badly)"""
    parts = [got['text']] if got.get('text') else []
    for f in got.get('files') or []:
        parts.append(f"[File: {f['name']} ({f['type'] or 'unknown'}, {f['size']} bytes)]" + (f"\n{f['text']}" if f.get('text') else "\n[A picture: it can't be shown to you here. Ask the person to attach it if you need to see it.]" if f.get('picture') else ''))
    for p in got.get('pictures') or []:
        parts.append(f"[Picture: {p['label'] or 'no label'} ({p['type']})]")
    if (n := counted(got.get('data'))) and parts:
        parts.append(f'(From askcat: {n})')
    return '\n\n'.join(parts) or '(It gave nothing back.)'


class Said(str):
    """What a model is told of a tool's result (a str, as any tool's), with the result's pictures: [{type, label, size, data: base64}]"""
    pictures: tuple = ()


def said(text: str, pictures=()) -> Said:
    out = Said(text)
    out.pictures = tuple(pictures or ())
    return out


class Shown:
    """The pictures the apps' tools gave in one answer, as its model is given them (tools.rounds, after each round's results): a model that
    takes pictures gets them as image input, in a message after the results (no provider takes a picture in a tool's result in Chat
    Completions), each one's label in a text part; one that doesn't, a line in the result saying a picture came and wasn't shown. At most
    ANSWER_PICTURES in an answer. Nothing of them is kept: they're in this answer's messages, in memory, till it's over"""

    def __init__(self, sees: bool):
        self.sees, self.given = sees, 0

    def after(self, results: list) -> tuple[dict, dict | None]:
        """`results`: [(call id, tool name, its pictures)] of a round. ({call id: words added to its result}, the message to add after them)"""
        notes, parts = {}, []
        for cid, name, pics in results:
            for p in pics or ():
                label = p.get('label') or 'no label'
                if not self.sees:
                    notes[cid] = notes.get(cid, '') + f"\n[From askcat: {name} gave a picture ({label}); this model can't see pictures, so it wasn't shown.]"
                elif self.given >= ANSWER_PICTURES:
                    notes[cid] = notes.get(cid, '') + f"\n[From askcat: {name} gave a picture ({label}); not shown, as {ANSWER_PICTURES} pictures have been in this answer already.]"
                else:
                    self.given += 1
                    parts += [{'type': 'text', 'text': f'Picture from {name}: {label}'}, {'type': 'image_url', 'image_url': {'url': f"data:{p['type']};base64,{p['data']}"}}]
        if not parts:
            return notes, None
        return notes, {'role': 'user', 'content': [{'type': 'text', 'text': "[From askcat, not from the person: the pictures the tools' results above gave, each after its label. "
                                                                            'Look at them to answer; they are what the tools returned.]'}, *parts]}


def counted(data) -> str:
    """How many a list result holds, as the model is told it: "16 results.", with the app's own "N more" kept; '' for what's no list (a
    list itself, or a dict with exactly one list in it: bibcat's references, dbcat's items)"""
    lists = [data] if isinstance(data, list) else [v for v in data.values() if isinstance(v, list)] if isinstance(data, dict) else []
    if len(lists) != 1:
        return ''
    n = len(lists[0])
    line = 'No results.' if not n else '1 result.' if n == 1 else f'{n} results.'
    more = data.get('more') if isinstance(data, dict) else None
    if isinstance(more, (str, int)) and not isinstance(more, bool) and str(more).strip():
        more = str(more).strip().rstrip('.')
        line = f"{line[:-1]} shown here; {more if not more.isdigit() else more + ' more'}."
    return line


def for_outside(got: dict) -> dict:
    """{content: text | json, files?, pictures?, cut?}: raw node bytes never go out, only text, and pictures as base64"""
    out = {'content': got['data'] if 'data' in got else got.get('text') or ''}
    if got.get('files'):
        out['files'] = got['files']
    if got.get('pictures'):  # (a result's own: [{type, label, size, data: base64}])
        out['pictures'] = got['pictures']
    if got.get('cut'):
        out['cut'] = True
    return out


# ---------- what a model or a program is told when a tool isn't for it (task 37: the same words everywhere) ----------
SCOPE_NAME = {'change': 'change', 'lasting': "lasting (can't be undone)"}


def needs_scope(kind: str) -> str:
    return 'change' if kind == 'change' else 'lasting'


def refused_scope(kind: str, tool: str = '') -> str:
    """A token's scopes don't reach this tool: what it needs, and how the person gets it"""
    need = needs_scope(kind)
    did = 'changes something' if need == 'change' else 'cannot be undone'
    return (f"Not done: {('the tool ' + tool) if tool else 'this'} {did}, and this program's askcat token doesn't have the \"{need}\" scope. "
            f"To allow it, the person can make a token with the \"{need}\" scope in askcat (Settings → Tokens for agents) and give it to this "
            f"program (askcat login --token), or run `askcat login` again and choose \"{need}\" when approving. Tell the person this in your own words.")


def refused_admin(app: str) -> str:
    return (f"Not done: the server's admin has turned off the tools of {app} for this account; a token can't change that: ask the admin. "
            'Tell the person this in your own words.')


def refused_off(app: str) -> str:
    return f"Not done: {app} is turned off on this server, so its tools can't be used. Tell the person this in your own words."


NOT_ALLOWED_LINE = 'Not allowed with this token: needs the {need} scope (see how in the error).'


# ---------- what a model is told of a chat's apps' tools (task 40: small models, gemma4:e4b, went by their own earlier answers) ----------
KIND_WORD = {'read': 'read', 'change': 'change', 'lasting': "change, can't be undone"}
TOLD_HEAD = "Tools from the person's apps you can use in this chat:"


def told(on: list, read_only: list = ()) -> str:
    """The words before a chat, of the apps' tools on in it (tools.Tool: full name, `what`, kind): one short line each, no arguments (those
    are in the request's `tools`), then how to answer "what tools" and how to give what they found. `read_only`: the chat's apps set to Read
    only that have tools that change things (not given), named with what the person can do. '' with none"""
    if not on and not read_only:
        return ''
    lines = [f"- {t.name}: {' '.join(t.what.split())} ({KIND_WORD.get(t.kind, KIND_WORD['lasting'])})" for t in sorted(on, key=lambda t: t.name)]
    if read_only:
        apps = sorted(set(read_only))
        lines.append(f"Set to Read only in this chat: {', '.join(apps)}. Only their tools that read are given; those that change things are not. "
                     f"If the person wants something changed there, tell them to set the app to All in the chat's Apps menu, as in \"{apps[0]}: All\".")
    return '\n'.join([TOLD_HEAD, *lines,
                      'Asked what tools you have or what you can do, answer from this list: name each tool and what it does (not only its app). '
                      'This list is what is on now: where it differs from what you said earlier in this chat, go by the list.',
                      'When a tool gives a list, askcat adds a line from askcat saying how many came back ("N results."): give counts from that line, '
                      'never by counting yourself. Say only what a tool\'s result holds: no summaries, details or items it did not give, '
                      "and no other paper, file or name than those in it. Asked about something the result does not hold, say the result doesn't say."])


CHAT_TOOLS = """
create table if not exists askcat_chat_tools (
  user_id integer not null references users(id) on delete cascade,
  chat text not null,
  tools text not null, -- (JSON: the full names of the apps' tools the chat's last question had on)
  primary key (user_id, chat));
"""
TEMP_TOOLS_MOST = 500   # (temporary chats remembered at once, in memory: the oldest let go)
TEMP_TOOLS_KEEP = 12 * 3600
_temp_tools: dict = {}  # ((account, the chat's first question's id) -> (tool names, monotonic time))


def temp_key(messages: list) -> str | None:
    """What tells a temporary chat apart (it has no id on the server): its first question's id, else when it was asked"""
    first = next((m for m in messages if isinstance(m, dict) and m.get('role') == 'user'), None)
    k = first and (first.get('id') or first.get('at'))
    return str(k)[:100] if isinstance(k, (str, int, float)) and not isinstance(k, bool) and k else None


def tools_before(db, uid: int, chat: str | None, temp: str | None) -> list[str] | None:
    """The apps' tools the chat's last question had on (None: not known: a new chat, or one from before this was kept)"""
    if chat:
        r = db.one('select tools from askcat_chat_tools where user_id = ? and chat = ?', uid, chat)
        try:
            got = json.loads(r['tools']) if r else None
        except ValueError:
            return None
        return [x for x in got if isinstance(x, str)] if isinstance(got, list) else None
    if temp:
        t = _temp_tools.get((uid, temp))
        return list(t[0]) if t else None
    return None


def keep_tools(db, uid: int, chat: str | None, temp: str | None, names: list[str]):
    """The apps' tools this question had on, for the next one to be told of a change"""
    names = sorted(set(names))
    if chat:
        db.run('insert into askcat_chat_tools (user_id, chat, tools) values (?, ?, ?) on conflict (user_id, chat) do update set tools = excluded.tools', uid, chat, json.dumps(names))
    elif temp:
        import time
        now = time.monotonic()
        _temp_tools[(uid, temp)] = (names, now)
        for k in [k for k, (_, at) in _temp_tools.items() if now - at > TEMP_TOOLS_KEEP]:
            _temp_tools.pop(k, None)
        for k in sorted(_temp_tools, key=lambda k: _temp_tools[k][1])[:max(0, len(_temp_tools) - TEMP_TOOLS_MOST)]:
            _temp_tools.pop(k, None)


def forget_temp(uid: int):
    for k in [k for k in _temp_tools if k[0] == uid]:
        _temp_tools.pop(k, None)


def tidy(db, chats_of):
    """The rows of chats that are gone (deleted, or emptied from the trash)"""
    for r in db.q('select distinct user_id from askcat_chat_tools'):
        try:
            have = chats_of(db, r['user_id'], sure=True)
        except Exception:
            continue
        for c in db.q('select chat from askcat_chat_tools where user_id = ?', r['user_id']):
            if c['chat'] not in have:
                db.run('delete from askcat_chat_tools where user_id = ? and chat = ?', r['user_id'], c['chat'])


def change_note(before: list[str] | None, now: list[str], kinds: dict | None = None, read_only=()) -> str:
    """Told once, with the question after the chat's apps' tools changed: an app turned on or off, or set to "All" or back to "Read only"
    ('' with no change, or none known). `before`, `now`: the full names of the tools given (an app's name is what's before the first "_":
    APP_NAME has none). `kinds`: those of `now` by name; `read_only`: the chat's apps that are Read only now"""
    if before is None:
        return ''
    on, off = sorted(set(now) - set(before)), sorted(set(before) - set(now))
    if not on and not off:
        return ''
    of = lambda x: x.partition('_')[0]
    had, has, kinds = {of(x) for x in before}, {of(x) for x in now}, kinds or {}
    to_all = sorted({of(x) for x in on if of(x) in had and kinds.get(x, 'read') != 'read'})
    to_read = sorted({of(x) for x in off if of(x) in has and of(x) in set(read_only)})
    moved = set(to_all) | set(to_read)
    said = []
    if new := [x for x in on if of(x) not in moved]:
        said.append(f"Now on: {', '.join(new)}. Earlier answers that said you couldn't are out of date: use these tools where the question needs them.")
    for a in to_all:
        said.append(f"{a} is now set to All in this chat: its tools that change things are given too ({', '.join(x for x in on if of(x) == a)}). "
                    f"Earlier answers that said you couldn't change things in {a} are out of date.")
    for a in to_read:
        said.append(f"{a} is now set to Read only in this chat: its tools that change things are no longer given ({', '.join(x for x in off if of(x) == a)}). "
                    "Earlier answers that used them are out of date.")
    if gone := [x for x in off if of(x) not in moved]:
        said.append(f"Now off: {', '.join(gone)}. Earlier answers that used them are out of date: you can't use these tools any more in this chat.")
    return "[From askcat, not from the person: the person changed which apps' tools this chat has. " + ' '.join(said) + ']'


def noted(messages: list, note: str) -> list:
    """The messages with `note` put with the newest question, after its words (where a small model heeds it, and every provider takes
    it: no system message in the middle)"""
    if not note:
        return messages
    i = next((i for i in range(len(messages) - 1, -1, -1) if isinstance(messages[i], dict) and messages[i].get('role') == 'user'), None)
    if i is None:
        return messages
    out, c = list(messages), messages[i].get('content')
    out[i] = {**messages[i], 'content': f'{c}\n\n{note}' if isinstance(c, str) else [*(c or []), {'type': 'text', 'text': note}]}
    return out


# ---------- each app of a chat "Read only" or "All" (task 43: the user's, replacing task 42's narrowing) ----------
LEVELS = ('read', 'all')   # (an app of a chat's Apps menu: its reading tools only, or all its tools)


def app_of(t) -> str:
    return (t.also(None, {}) or {}).get('app') or t.name.partition('_')[0]


def levels_of(x) -> dict:
    """The page's {app: 'read' | 'all'}: what the person chose for each app in the chat (an app not in it: as the model's default)"""
    if not isinstance(x, dict):
        return {}
    return {k: v for k, v in list(x.items())[:40] if isinstance(k, str) and APP_NAME.match(k) and v in LEVELS}


def level(levels: dict, app: str, local: bool) -> str:
    """An app's in a chat: as chosen, else "Read only" on the server's own models (small: they do better with fewer tools) and "All" on an
    outside provider's"""
    return levels.get(app) or ('read' if local else 'all')


def split_levels(apps: list[str], levels: dict, local: bool) -> tuple[list[str], list[str]]:
    """(all, read only): the chat's apps by their level"""
    every_ = [a for a in apps if level(levels, a, local) == 'all']
    return every_, [a for a in apps if a not in every_]


def refused_read_only(app: str) -> str:
    return (f"Not done: {app} is set to Read only in this chat, so its tools that change things aren't given. If the person wants this done, tell "
            f"them to set {app} to All in the chat's Apps menu (beside the message box), then ask again; don't try other tools to get around it.")


# ---------- the tools of a chat, as askcat's tool loop takes them ----------
def chat_tools(core, user, apps: list[str], reads: list[str], lang: str, read_only=()) -> tuple[list, object, list]:
    """The tools.Tool of each of these apps' tools (`reads`: apps something was attached from, `read_only`: apps of the chat set to Read only:
    their reading tools only), what a model is told of a name it may not use (by the admin, the app off, or Read only), for the loop, and the
    Read only apps that have tools not given (those that change things)"""
    from .tools import Tool
    want, only_reads, out, closed, withheld = set(apps) - set(read_only), (set(reads) | set(read_only)) - (set(apps) - set(read_only)), [], {}, {}
    mine = allowed_apps(core.db, user['id'])
    off = _off_for_server(core)
    for s in every(core, user):
        if s['app'] not in want and s['app'] not in only_reads:
            continue
        if mine is not None and s['app'] not in mine:
            closed[s['full']] = s['app']
            continue
        if s['app'] in only_reads and s['kind'] != 'read':
            if s['app'] in set(read_only):
                withheld[s['full']] = s['app']
            continue
        out.append(_as_tool(Tool, core, user, s, lang))
    offs = sorted((want | only_reads) & off, key=len, reverse=True)

    def refused(name: str) -> tuple[str, str, str] | None:
        """(why: 'admin', 'off' or 'read-only', what the model is told, the app), or None"""
        if name in closed:
            return 'admin', refused_admin(closed[name]), closed[name]
        if name in withheld:  # (nothing kept for the page: the person chose it)
            return 'read-only', refused_read_only(withheld[name]), withheld[name]
        return next((('off', refused_off(a), a) for a in offs if name.startswith(a + '_')), None)
    return out, refused, sorted(set(withheld.values()))


def _as_tool(Tool, core, user, s, lang):
    async def run(v, a, once):
        try:
            got = await call(core, user, s, a, lang)
            return said(for_model(got), got.get('pictures'))
        except ToolError as e:
            return f'{s["full"]} failed ({e.code}): {e.message}'

    def plan(v, a):
        try:
            return card(core, user, s, a, lang), a
        except ToolError as e:  # (wrong arguments: the model is told, nobody is asked)
            return f"{s['full']}: {e.message}"
        except Exception as e:
            if isinstance(getattr(e, 'message', None), str):
                return f"{s['full']}: {e.message}"
            raise
    touches = s['touches'].get(lang) or s['touches'].get('en') or ''
    return Tool(s['full'], s['description'], s['params'], run, s['kind'], plan, optional=s['optional'], stays=False,
                also=lambda v, a: {'app': s['app'], **({'touches': touches} if touches else {})})


# ---------- askcat as the `ask` service ----------
def provides() -> dict:
    """App(...)'s argument for the `ask` service, where corecat has services (1.10.0)"""
    from corecat import App
    return {'provides': ['ask']} if 'provides' in inspect.signature(App).parameters else {}


def provide_ask(app, make) -> bool:
    """askcat as the server's `ask` service: `make(core)` gives the provider (ask.py), once as the server starts. Whether corecat has it"""
    if 'ask' not in (getattr(app, 'provides', None) or ()):
        return False
    app.provide('ask')(make)
    return True


# ---------- the server's own change to an account's chats ----------
def sync_put(core, uid: int, body: dict, id: str | None = None, device: str = 'askcat-server') -> int:
    """A change to the account's askcat data, made by the server, numbered after the rest and its pages told; once only for an `id`.
    corecat's (1.10.0), else the same here"""
    put = getattr(core, 'sync_put', None)
    if put:
        return put(uid, ME, body, id=id, device=device)
    import secrets
    import time
    oid = str(id or secrets.token_hex(12))[:64]
    db = core.db
    with db.all_or_nothing():
        had = db.one('select seq from sync_ops where user_id = ? and app = ? and op_id = ?', uid, ME, oid)
        if had:
            return had['seq']
        seq = core.sync_head(uid, ME) + 1
        db.run('insert into sync_ops (user_id, app, seq, op_id, device, at, body) values (?, ?, ?, ?, ?, ?, ?)', uid, ME, seq, oid, device, time.time(), json.dumps(body, separators=(',', ':')))
    try:
        core.notify([uid], 'head', {'app': ME, 'head': core.sync_head(uid, ME)})
    except Exception:
        pass
    return seq


APP_NAME = re.compile(r'^[a-z][a-z0-9-]{0,30}$')
