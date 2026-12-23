"""askcat as the server's `ask` service (corecat 1.10.0, routes/ask.py): another app's page asks a question with its own context, under
its own API path (/api/<app>/_ask), and reads the answer as it's written. Registered in apptools.py (`provide_ask`); design
docs/design/tools-and-ask.md, sections 3.2, 9-11.

- Every question is an askcat chat, kept with the account's chats and marked with the app it came from (`from: {app, label}`), so it
  can be opened and carried on in askcat. `keep: false`: a temporary one, in this server's memory only.
- The model: the account's "Model for questions from the apps" (suits.py's `ask`; by itself the server's default). A picture in it, and
  that model can't see: the account's picture-reading model (suits.py's `see`), else it's refused, saying so.
- The tools: the asking app's own and the web. The mode is "ask before every change" (perm.py's `read`, or `ask` where that's the
  account's), and never "by itself": nothing is allowed for the chat, and a card is answered only once or no. Every card carries an `id`.
- Files named in the context are read once, as the asking app may (corecat's lent reader), as the run begins: a picture becomes one of
  askcat's own files in the chat, anything else its text; no node of the asking app's is kept."""
import asyncio
import contextlib
import secrets
import time

from fastapi import HTTPException

from . import apptools, made, outside, perm

PICTURE_TYPES = ('image/png', 'image/jpeg', 'image/webp')
TEMP_KEEP = 6 * 3600   # (seconds a temporary question's chat is kept in memory after its last answer, to be asked on in)
TEMP_MOST = 50         # (temporary ones an account has at once, at most)


def _request():
    """A request of nobody's: a question from another app carries no browser's key (the account's own providers' keys stay unread)"""
    from starlette.requests import Request
    return Request({'type': 'http', 'method': 'POST', 'path': '/', 'headers': [], 'query_string': b''})


DOING = {'draw': 'Drawing a picture', 'change': 'Changing the picture'}


def _doing(now, web) -> dict | None:
    """What's under way, as AskBox shows it: a picture being made ({text}), else the web being searched or read ({text}); else None"""
    for d in now or []:
        if isinstance(d, dict) and d.get('what'):
            return {'text': DOING.get(d['what'], str(d['what']))}
    for step in reversed((web or {}).get('steps') or []):
        if step.get('state') == 'on':
            return {'text': 'Searching the web' if step.get('k') == 'search' else 'Reading a page'}
    return None


class Asks:
    def __init__(self, plugin):
        self.p = plugin
        self.temps: dict[tuple[int, str], dict] = {}     # ((account, chat) -> {app, messages, at})
        self.pictures: dict[tuple[int, str], set] = {}   # ((account, app) -> the pictures it put here, by node)

    # ---------- the routes' ----------
    async def ready(self, user) -> dict:
        try:
            self.p._access(user)
        except HTTPException:
            return {'ready': False, 'why': 'account'}
        model = await self.p._suited(user, 'ask')
        return {'ready': True, 'model': model} if model else {'ready': False, 'why': 'no-model'}

    async def picture(self, user, app: str, data: bytes, type: str) -> dict:
        self.p._access(user)
        if type not in PICTURE_TYPES:
            raise HTTPException(415, 'a picture: PNG, JPEG or WebP')
        name = f"{time.strftime('%Y-%m-%d %H.%M.%S')} from {app}.{type.split('/')[1].replace('jpeg', 'jpg')}"
        put_at = time.time()
        core = self.p.app.core
        n = await asyncio.to_thread(lambda: core.store.ingest(user['id'], apptools.ME, data, name, type=type, folder=(made.IMAGES,)))
        made.note(core, user['id'], n['id'], 'attachment', since=put_at)
        self.pictures.setdefault((user['id'], app), set()).add(n['id'])
        return {'file': n['id']}

    async def start(self, asking) -> dict:
        user, frm, p = asking.user, asking.app, self.p
        try:
            p._access(user)
            model = await p._suited(user, 'ask')
            if not model:
                raise HTTPException(409, "No model to answer with yet: choose one in askcat's Settings.")
            files, blocks = await asyncio.to_thread(self._context, user, frm, asking.context, asking.lent)
            if files and await p.sees_pictures(model) is False:
                model = await p._suited(user, 'see')
                if not model:
                    raise HTTPException(422, "This model can't see pictures: choose one that can in askcat's Settings.")
            content = '\n\n'.join([*blocks, asking.prompt])
            now = int(time.time() * 1000)
            label = next((x.get('label') or x.get('name') for x in asking.context if x.get('label') or x.get('name')), '')
            history, chat = self._chat(user, frm, asking.chat, asking.keep)
            turn = {'id': 'q' + secrets.token_hex(8), 'role': 'user', 'content': content, 'at': now, **({'files': files} if files else {})}
            mode = 'ask' if perm.of(p._db(), user['id'])['mode'] == 'ask' else 'read'
            # (the app asked from is set to All, whatever the model: what's asked from its page is for it to do there, each change asked first)
            if asking.keep:
                core = p.app.core
                if not asking.chat:
                    apptools.sync_put(core, user['id'], {'k': 'chat', 'id': chat, 'title': ' '.join(asking.prompt.split())[:80], 'model': model, 'at': now, 'think': False,
                                                         'from': {'app': frm, **({'label': label[:200]} if label else {})}, 'mode': mode, 'apps': [frm], 'levels': {frm: 'all'}})
                    apptools.sync_put(core, user['id'], {'k': 'place', 'id': chat, 'parent': None, 'rank': outside.top(p._db(), user['id'])})
                apptools.sync_put(core, user['id'], {'k': 'turn', 'chat': chat, 'turn': turn})
                if files:
                    made.used(core, user['id'], {f['node'] for f in files}, chat)
            message = {'role': 'user', 'content': [{'type': 'text', 'text': content}, *({'type': 'askcat_file', 'node': f['node'], 'picture': True} for f in files)] if files else content, 'at': now}
            run = 'ask-' + secrets.token_hex(10)
            body = {'run': run, 'model': model, 'messages': [*history, message], 'mode': mode, 'apps': [frm], 'app_levels': {frm: 'all'}, 'web': 'auto', 'think': False, 'allowed': [],
                    **({'keep': {'chat': chat, 'turn': {'id': 'a' + secrets.token_hex(8), 'at': now + 1}}} if asking.keep else {'temp': True, 'memory': False})}
            told = p.asking.set((frm, asking.tell))
            try:
                await p.start_chat(user=user, body=body, request=_request())
            finally:
                p.asking.reset(told)
        except BaseException:
            asking.lent.close()
            raise
        state = p._runs[(user['id'], run)]
        if not asking.keep:
            self.temps[(user['id'], chat)] = {'app': frm, 'messages': [*history, message], 'at': time.monotonic(), 'run': run}

        def ended(_):
            asking.lent.close()
            if (t := self.temps.get((user['id'], chat))) and t['run'] == run and state['text'] and not state['error']:
                t['messages'].append({'role': 'assistant', 'content': state['text']})
                t['at'] = time.monotonic()
        state['task'].add_done_callback(ended)
        return {'run': run, 'chat': chat}

    def state(self, user, app: str, run: str, after: int = 0, tafter: int = 0) -> dict:
        """askcat's own state of the run, with what AskBox (corecat 1.11) reads in its shapes: `card` with `text` (exactly what will run) and
        `name` (the tool's); `doing` as {text} or {app} (None: nothing under way); `error` as its words"""
        r = self._run(user, app, run)
        got = self.p.chat_state(user, run, after, tafter)
        card = got.pop('ask', None)
        if card:
            card = {**card, 'text': card.get('what') or '', 'name': card.get('tool') or ''}
        err = got.get('error')
        return {**got, 'card': card, 'chat': self._chat_of(user, run), 'doing': _doing(got.get('doing'), r.get('web')),
                'error': (err.get('message') or f"askcat said {err.get('status')}") if isinstance(err, dict) else err or None}

    def stop(self, user, app: str, run: str) -> dict:
        self._run(user, app, run)
        return self.p.stop_chat(user, run)

    async def approve(self, user, app: str, run: str, card: str, say: str, words: str = '') -> dict:
        r = self._run(user, app, run)
        if say not in ('once', 'no'):
            raise HTTPException(400, "say: 'once' or 'no'")
        if not r.get('permits'):
            raise HTTPException(404, 'no such run')
        return {'settled': r['permits'].answer(card, say, words or '')}

    # ---------- its own ----------
    def _run(self, user, app: str, run: str) -> dict:
        r = self.p._runs.get((user['id'], run))
        if not r or not r.get('frm') or r['frm'][0] != app:
            raise HTTPException(404, 'no such run')
        return r

    def _chat_of(self, user, run: str) -> str | None:
        r = self.p._runs.get((user['id'], run)) or {}
        if (k := (r.get('permits') and r['permits'].chat())):
            return k
        return next((c for (uid, c), t in self.temps.items() if uid == user['id'] and t['run'] == run), None)

    def _chat(self, user, frm: str, chat: str | None, keep: bool) -> tuple[list, str]:
        """(the messages before, the chat's id): a new one, or one this app asked in before (never another's)"""
        self._tidy()
        if not chat:
            return [], secrets.token_hex(8)
        if not keep:
            t = self.temps.get((user['id'], chat))
            if not t or t['app'] != frm:
                raise HTTPException(404, 'no such chat')
            return list(t['messages']), chat
        rec = self.p.trash_of(user['id'], chat)
        if not rec or rec.get('trashed') or (rec.get('from') or {}).get('app') != frm:
            raise HTTPException(404, 'no such chat')
        cut = set(rec.get('cut') or [])
        out = []
        for t in sorted((t for t in rec.get('turns') or [] if isinstance(t, dict) and t.get('id') not in cut), key=lambda t: t.get('at') or 0):
            if t.get('error') or not (t.get('content') or t.get('files')):
                continue
            if t.get('role') == 'assistant':
                out.append({'role': 'assistant', 'content': t.get('content') or ''})
            elif t.get('role') == 'user':
                files = [f for f in t.get('files') or [] if isinstance(f, dict) and f.get('node')]
                out.append({'role': 'user', 'content': [{'type': 'text', 'text': t.get('content') or ''}, *({'type': 'askcat_file', 'node': f['node']} for f in files)] if files else t.get('content') or '', **({'at': t['at']} if t.get('at') else {})})
        return out, chat

    def _context(self, user, frm: str, parts: list, lent) -> tuple[list, list]:
        """The context as the chat's first message has it: (askcat's own files, for pictures; the text blocks before the question)"""
        files, blocks = [], []
        mine = self.pictures.get((user['id'], frm), set())
        for part in parts:
            label = part.get('label') or ''
            kind = part.get('kind')
            if kind == 'text':
                src = part.get('source') or {}
                head = label or 'Context'
                if src.get('url') or src.get('title'):
                    head += f" (from [{src.get('title') or src['url']}]({src['url']}))" if src.get('url') else f" (from {src['title']})"
                blocks.append(f'{head}:\n\n' + '\n'.join('> ' + line for line in part['text'].splitlines() or ['']))
            elif kind == 'tabs':
                blocks.append((label or 'Tabs') + ':\n' + '\n'.join(f"- [{t['title'] or t['url']}]({t['url']})" if t['url'] else f"- {t['title']}" for t in part['tabs']))
            elif kind == 'picture':
                if part['file'] not in mine:
                    raise HTTPException(404, 'no such picture: put it through _ask/files first')
                files.append(self._own(user, part['file'], label))
            elif kind == 'file':
                got = apptools.read_file(lambda: lent.open(part['node']).read(), part.get('name') or 'file', part.get('type') or '', part.get('size') or 0, part.get('pages'))
                if got.get('picture'):
                    files.append(self._copied(user, got, label))
                else:
                    head = label or got['name']
                    if got.get('of') and got.get('given') is not None and len(got['given']) < got['of']:
                        # (some pages of it: which, of how many, and that the asking app's own tools read the rest)
                        some = f"{_pages_said(got['given'])} of {got['of']} of {got['name']}; use {frm}'s tools for the others"
                        head = some if head == got['name'] else f'{head} ({some})'
                    blocks.append(f"{head}:\n```\n{got.get('text') or ''}\n```")
        return files, blocks

    def _own(self, user, node: str, label: str) -> dict:
        n = self.p.app.core.store.node(node)
        o = dict(self.p.app.core.store.object_of(self._who(user), node))
        return {'node': node, 'name': label or n['name'], 'type': o.get('type') or 'image/png', 'size': o['size'], 'own': True}

    def _copied(self, user, got: dict, label: str) -> dict:
        """A picture of the asking app's, as one of askcat's own files (no node of the other app's kept)"""
        import base64
        data = base64.b64decode(got['picture'].split(',', 1)[1])
        core, put_at = self.p.app.core, time.time()
        n = core.store.ingest(user['id'], apptools.ME, data, got['name'] or 'picture', type=got['type'], folder=(made.IMAGES,))
        made.note(core, user['id'], n['id'], 'attachment', since=put_at)
        return {'node': n['id'], 'name': label or got['name'], 'type': got['type'], 'size': len(data), 'own': True}

    def _who(self, user):
        from corecat.storage.store import Who
        return Who(user, apptools.ME, picks=True)

    def _tidy(self):
        now = time.monotonic()
        for k, t in list(self.temps.items()):
            if now - t['at'] > TEMP_KEEP:
                del self.temps[k]
        by = {}
        for (uid, c), t in sorted(self.temps.items(), key=lambda x: x[1]['at'], reverse=True):
            by[uid] = by.get(uid, 0) + 1
            if by[uid] > TEMP_MOST:
                with contextlib.suppress(KeyError):
                    del self.temps[(uid, c)]


def _pages_said(given: list) -> str:
    """'Page 3', 'Pages 1, 2, 5', 'No pages'"""
    if not given:
        return 'No pages'
    return ('Page ' if len(given) == 1 else 'Pages ') + ', '.join(map(str, given))
