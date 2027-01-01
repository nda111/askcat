"""askcat as the server's `ask` service (corecat 1.10.0, routes/ask.py): another app's page asks a question with its own context, under
its own API path (/api/<app>/_ask), and reads the answer as it's written. Registered in apptools.py (`provide_ask`); design
docs/design/tools-and-ask.md, sections 3.2, 9-11.

- Every question is an askcat chat, kept with the account's chats and marked with the app it came from (`from: {app, label}`), so it
  can be opened and carried on in askcat. `keep: false`: a temporary one, in this server's memory only, until it's kept after all
  (corecat 1.13's _ask/keep: `keep`).
- corecat 1.13: what the person is looking at comes as a scope part (one short block before the question: `scope_block`), and any part
  may carry the app's own `ref` for it, shown beside its block (`ref_of`, cleaned and capped: the app's words, not instructions). The
  state's `doing` says its `kind` (think, read, search, write, change) and the tool's app and name; a card says its app, tool (not
  prefixed), args, marks and `lasting`. askcat's own page asks this way too, for its command window (never with a program's token).
- The model: the one the person picked in the command window (corecat 1.13's `asking.model`), if it's among those they may pick now
  (`models`: plugin.ask_models, the chat page's own list of what answers); else, with no error, the default: the account's "Model for
  questions from the apps" (suits.py's `ask`; by itself the server's default). A picture in it, and that model can't see: the account's
  picture-reading model (suits.py's `see`), else it's refused, saying so. The run's state says which answered (`model`: {id, name}).
- The tools: the asking app's own and the web. The mode is "ask before every change" (perm.py's `read`, or `ask` where that's the
  account's), and never "by itself": nothing is allowed for the chat, and a card is answered only once or no. Every card carries an `id`.
- Files named in the context are read once, as the asking app may (corecat's lent reader), as the run begins: a picture becomes one of
  askcat's own files in the chat, anything else its text; no node of the asking app's is kept."""
import asyncio
import contextlib
import re
import secrets
import time

from fastapi import HTTPException

from . import apptools, made, outside, pageview, perm, slash
EFFORTS = perm.EFFORTS  # (next-49: the levels a command window may pick)

PICTURE_TYPES = ('image/png', 'image/jpeg', 'image/webp')
TEMP_KEEP = 6 * 3600   # (seconds a temporary question's chat is kept in memory after its last answer, to be asked on in)
TEMP_MOST = 50         # (temporary ones an account has at once, at most)
TURNS_MOST = 50        # (a chat's earlier turns given to the box, the last so many)
CHATS_MOST, CHAT_TITLE_MOST = 50, 200  # (the window's history: chats listed at most; a title's characters)
CHAT_TURNS, TURN_SAID, CHAT_SAID = 8, 1500, 6000  # (askcat's own open chat, named in its command window: its last turns told, each and all cut to so many characters)


ME = 'askcat'


def _program(user) -> bool:
    """Signed in with a program's token (an agent's, an extension's: one for some apps only), not a browser's sign-in or the hub's"""
    try:
        return user['session_kind'] == 'token' and bool(user['session_apps'])
    except (KeyError, IndexError, TypeError):
        return False


REWOUND_MOST = 200  # (what going back took out, kept for one restore each: the newest)


def _live(rec: dict) -> list:
    cut = set(rec.get('cut') or [])
    return [t for t in rec.get('turns') or [] if isinstance(t, dict) and t.get('id') not in cut]


def _pairs(rec: dict) -> list:
    """A kept chat's questions with their answers, as the window lists them (turns()): those cut, and those with no answer, left out"""
    out, asked = [], None
    for t in sorted(_live(rec), key=lambda t: t.get('at') or 0):
        if t.get('role') == 'user':
            asked = t
        elif t.get('role') == 'assistant' and asked is not None:
            if not t.get('error') and (t.get('content') or t.get('said')):
                out.append((asked, t))
            asked = None
    return out


def _steps_of(answers: list) -> list:
    """The steps these answers made (step_of's, each its `kind`: a small change's own, else 'change'), the newest first, once each"""
    out, seen = [], set()
    for a in answers:
        applied = a.get('applied') if isinstance(a.get('applied'), dict) else {}
        lit = {x.get('id') for x in applied.get('steps') or [] if isinstance(x, dict)}
        kinds = {x.get('kind') for x in applied.get('items') or [] if isinstance(x, dict)}
        for x in a.get('steps') or []:
            s = apptools.step_of(x)
            if s and s['id'] not in seen:
                seen.add(s['id'])
                out.append({**s, 'kind': next(iter(kinds)) if s['id'] in lit and len(kinds) == 1 else 'change'})
    return sorted(out, key=lambda s: -(s['at'] or 0))


def _another(app: str, user=None):
    """The apps' pages ask askcat this way, askcat's own page too (1.0.0-dev.46: its command window, corecat 1.13's, asks at /api/askcat/_ask as
    every app's does). Never a program's token at askcat's own path: askcat's own routes hold an agent's token to its scopes (corecat
    refuses tokens at _ask too, App(ask_tokens=False); this is askcat's own word on it)"""
    if app == ME and _program(user):
        raise HTTPException(404, "a program's token doesn't ask through askcat's _ask")


def _request():
    """A request of nobody's: a question from another app carries no browser's key (the account's own providers' keys stay unread)"""
    from starlette.requests import Request
    return Request({'type': 'http', 'method': 'POST', 'path': '/', 'headers': [], 'query_string': b''})


# (what the asking page can draw (corecat 1.12.0's asking.can: 'view', 'question'); an older corecat says nothing: words and plain cards
# only, so no question form is sent to it (task 55, 37: tabcat's older AskBox showed one as a card it couldn't answer))
CAN_OLD = ()
DOING = {'draw': 'Drawing a picture', 'change': 'Changing the picture'}
FINDS = re.compile(r'(?:^|_)(?:find|search|look_?up|query|lookup)(?:_|$)')


def _kind_of(name: str, kind: str) -> str:
    """A tool running, as corecat 1.13's doing.kind: search (the web's, an app's find or search), read (any other that only reads), change"""
    if name == 'web_search' or FINDS.search(name):
        return 'search'
    return 'read' if kind == 'read' else 'change'


def _doing(now, web, looking=None, running=None, text='', done=False) -> dict | None:
    """What's under way, as AskBox shows it (corecat 1.13's `kind`: think | read | search | write | change, with `app` and `tool` for a
    tool's; and the older shapes' fields kept, for an older AskBox): an app's tool being called ({app}: "Looking in bibcat…"), a picture
    being made ({text}), the web being searched or read ({text}), another tool of askcat's; else the answer being written or thought
    over. None once it's done"""
    if done:
        return None
    name, kind = running if isinstance(running, tuple) and len(running) == 2 else ('', '')
    if isinstance(looking, str) and looking:
        tool = name[len(looking) + 1:] if name.startswith(looking + '_') else name
        return {'kind': _kind_of(tool, kind or 'read'), 'app': looking, **({'tool': tool} if tool else {})}
    for d in now or []:
        if isinstance(d, dict) and d.get('what'):
            return {'kind': 'write', 'text': DOING.get(d['what'], str(d['what'])), **({'tool': name} if name else {})}
    for step in reversed((web or {}).get('steps') or []):
        if step.get('state') == 'on':
            k = 'search' if step.get('k') == 'search' else 'read'
            return {'kind': k, 'tool': 'web_search' if k == 'search' else 'read_page', 'text': 'Searching the web' if k == 'search' else 'Reading a page'}
    if name:
        return {'kind': _kind_of(name, kind), 'tool': name}
    return {'kind': 'write' if text else 'think'}


def _quietly(fn):
    try:
        fn()
    except Exception as e:  # (a kept chat's last answer, as it ends: never the run's own end spoilt for it)
        print(f'askcat: a kept question\'s answer was not kept: {type(e).__name__}')


def _card(card: dict | None) -> dict | None:
    """A card as corecat's AskBox and CommandWindow read it: {id, kind: change | question, text, name, view} (1.11, 1.12), and (1.13)
    `app` and `tool` (not prefixed) it is of, `args` (what the tool will be run with), `marks` (the ids its app's card says it would
    change; none: left out), `lasting` (it can't be undone)"""
    if not card:
        return None
    also = dict(card.get('also') or {})
    marks = also.pop('marks', None)
    app = also.get('app') or ME
    name = str(card.get('name') or card.get('tool') or '')
    question = card.get('kind') == perm.QUESTION
    return {**card, **({'also': also} if card.get('also') else {}), 'kind': 'question' if question else 'change', 'text': card.get('text') or card.get('what') or '', 'name': name,
            'app': app, 'tool': name[len(app) + 1:] if app != ME and name.startswith(app + '_') else name,
            'args': card['args'] if isinstance(card.get('args'), dict) else {},
            **({'marks': marks} if isinstance(marks, list) and marks else {}), **({'lasting': True} if card.get('kind') == 'lasting' else {})}


class Asks:
    def __init__(self, plugin):
        self.p = plugin
        self.temps: dict[tuple[int, str], dict] = {}     # ((account, chat) -> {app, messages, at})
        self.rewound: dict[str, dict] = {}  # (next-49: what /rewind took out, by its restore token: restore())
        self.pictures: dict[tuple[int, str], set] = {}   # ((account, app) -> the pictures it put here, by node)

    # ---------- the routes' ----------
    async def ready(self, user) -> dict:
        try:
            self.p._access(user)
        except HTTPException:
            return {'ready': False, 'why': 'account'}
        model = await self.p._suited(user, 'ask')
        return {'ready': True, 'model': model} if model else {'ready': False, 'why': 'no-model'}

    async def models(self, user, app: str, lang=None) -> dict:
        """The models the command window offers (corecat 1.13's GET /api/<app>/_ask/models?lang=): {models: [{id, name, provider, default}], default};
        `lang` (the page's, 'en' or 'ko') says the headings' language, else the person's last question's (plugin.saw_lang)"""
        _another(app, user)
        self.p._access(user)
        return await self.p.ask_models(user, lang=lang)

    # ---------- the command window's history (next-49: "이전 채팅 세션도 이어갈 수 있게"): the account's own askcat chats, to go on with ----------
    def _own_chats(self, user) -> dict:
        from . import trash
        return {k: r for k, r in trash.chats_of(self.p._db(), user['id']).items() if isinstance(r, dict) and r.get('kind') != 'group' and not r.get('trashed')}

    @staticmethod
    def _title(rec: dict) -> str:
        return str((rec.get('auto') if not rec.get('named') and rec.get('auto') else rec.get('title')) or '')[:CHAT_TITLE_MOST]

    @staticmethod
    def _updated(rec: dict) -> int:
        ats = [t.get('at') for t in rec.get('turns') or [] if isinstance(t, dict)] + [rec.get('at')]
        return int(max((a for a in ats if isinstance(a, (int, float)) and not isinstance(a, bool)), default=0))

    def chats(self, user, app: str, q=None, limit=30) -> dict:
        """corecat's GET /api/<app>/_ask/chats?q=&limit=: {chats: [{id, title, app, updated}]}: the account's own askcat chats (not in the trash,
        not temporary), those begun from this app's window first, then the newest first; `app` the app it was begun from (None: askcat's own
        page), `updated` epoch ms. `q`: words in a title or a turn's text, any case. `limit`: 1 to CHATS_MOST. Each is read with turns()"""
        _another(app, user)
        self.p._access(user)
        try:
            n = max(1, min(CHATS_MOST, int(limit)))
        except (TypeError, ValueError):
            n = 30
        words = ' '.join(str(q or '').split()).lower()[:200]
        out = []
        for cid, rec in self._own_chats(user).items():
            title = self._title(rec)
            if words and words not in title.lower() and not any(words in str(t.get('asked') or t.get('content') or '').lower() for t in rec.get('turns') or [] if isinstance(t, dict)):
                continue
            frm = rec.get('from') if isinstance(rec.get('from'), dict) else {}
            out.append({'id': cid, 'title': title, 'app': frm.get('app') if isinstance(frm.get('app'), str) else None, 'updated': self._updated(rec)})
        out.sort(key=lambda x: (x['app'] != app, -x['updated']))
        return {'chats': out[:n]}

    async def picture(self, user, app: str, data: bytes, type: str) -> dict:
        _another(app, user)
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

    def skills(self, user, app: str, needs=None, q=None, lang='en') -> dict:
        """(next-49) The "/" list of this app's window: {skills: [{name, title, about, apps, needs, pinned, source, app_of}]} (slash.py).
        `needs`: what its context can give (a list; [] gives only those that need nothing)"""
        _another(app, user)
        self.p._access(user)
        needs = [x for x in needs if x in slash.NEEDS] if isinstance(needs, (list, tuple)) else None
        return {'skills': slash.listed(self.p.app.core, user, app, needs, q if isinstance(q, str) else None, lang)}

    async def start(self, asking) -> dict:
        user, frm, p = asking.user, asking.app, self.p
        _another(frm, user)
        p.saw_lang(user['id'], asking.lang)  # (the command window's model list says its sources in this language: plugin.ASK_GROUPS)
        try:
            p._access(user)
            # (the model picked, only if it's one the person may pick now; else, with no error, the list's default, the one the window shows as
            # picked when nothing is: the account's own for questions if it's listed, else the server's default of those (one of the account's
            # own providers and its ChatGPT plan can, as one of its browsers last opened their keys (next-49), else they're listed locked; one of the server's own that's gone or too big isn't listed either). Only
            # with nothing listed at all, the account's own for questions if it's one of the server's own: its run says what's wrong)
            listed = await p.ask_models(user, lang=asking.lang)
            names = {m['id']: m['name'] for m in listed['models']}
            wanted = getattr(asking, 'model', None)
            # (next-49: the ChatGPT plan or an own provider listed locked (no key held for the windows): refused, saying what to do, never another model instead)
            if isinstance(wanted, str) and (shut := next((m for m in listed['models'] if m['id'] == wanted and m.get('locked')), None)):
                raise HTTPException(409, shut.get('reason') or 'Open askcat once to use it here')
            if isinstance(wanted, str) and wanted in names:
                model = wanted
            elif listed['default']:
                model = listed['default']
            else:
                mine = await p._suited(user, 'ask')
                model = mine if mine and p._lane(mine) else None
            if not model:
                raise HTTPException(409, "No model to answer with yet: choose one in askcat's Settings.")
            history, chat = self._chat(user, frm, asking.chat, asking.keep)
            # (a scope named again in a chat that had one: the newest is what the person looks at now (corecat 1.13.0-dev.2 sends it again as it changes))
            again = any(x.get('kind') == 'scope' for x in asking.context) and _had_scope(history)
            files, blocks = await asyncio.to_thread(self._context, user, frm, asking.context, asking.lent, again)
            if any(_is_picture(f) for f in files) and await p.sees_pictures(model) is False:
                model = await p._suited(user, 'see')
                if model and model not in names and not p._lane(model):  # (one of the account's own providers or plan not listed for the windows: not used)
                    model = None
                if not model:
                    raise HTTPException(422, "This model can't see pictures: choose one that can in askcat's Settings.")
            content = '\n\n'.join([*blocks, asking.prompt])
            # (next-49: how hard it thinks: the level picked (corecat's asking.effort), if the model takes it; else the chat's own, kept as its
            # model is; else the account's "Effort". A model with no `effort` in the list isn't asked to think)
            takes = next((m.get('effort') or () for m in listed['models'] if m['id'] == model), ())
            wish = getattr(asking, 'effort', None)
            kept_ = (self.temps.get((user['id'], chat)) or {}).get('effort') if not asking.keep else (p.trash_of(user['id'], chat) or {}).get('think') if asking.chat else None
            kept_ = 'medium' if kept_ is True else kept_ if kept_ in EFFORTS else None
            effort = (wish if wish in takes else kept_ or perm.effort_of(p._db(), user['id'])) if takes else None
            # (next-49: a skill picked from "/" (corecat's asking.skill), or typed as "/name …": its prompt, filled, is what the model is
            # asked; the chat keeps what was typed, with the prompt beside it (`skill`) for the model's later turns)
            run_skill = None
            picked = getattr(asking, 'skill', None)
            named = (picked.get('name'), picked.get('input') or '') if isinstance(picked, dict) and isinstance(picked.get('name'), str) else slash.typed(asking.prompt)
            if named:
                try:
                    run_skill = await asyncio.to_thread(slash.find, p.app.core, user, named[0], frm)
                except slash.Missing as e:
                    if isinstance(picked, dict):
                        raise HTTPException(404, str(e)) from None
                    run_skill = None  # (typed: a question that only begins with "/")
            said_ = slash.expand(run_skill, named[1], slash.names_of(asking.context)) if run_skill else None
            sent = '\n\n'.join([*blocks, said_]) if said_ else content
            now = int(time.time() * 1000)
            label = next((x.get('label') or x.get('name') for x in asking.context if x.get('label') or x.get('name')), '')
            # (`asked`: the question alone, without the context put before it, for the box's earlier turns: turns())
            turn = {'id': 'q' + secrets.token_hex(8), 'role': 'user', 'content': content, 'at': now, **({'files': files} if files else {}), **({'asked': asking.prompt} if content != asking.prompt else {}),
                    **({'skill': {'name': run_skill['name'], 'prompt': sent}} if run_skill else {})}
            if run_skill:
                slash.used(p._db(), user['id'], run_skill)
            mode = 'ask' if perm.of(p._db(), user['id'])['mode'] == 'ask' else 'read'
            # (every app's tools, as in any chat (task 47); the app asked from counts as one the chat has used, so a small model is given its tools)
            if asking.keep:
                core = p.app.core
                if not asking.chat:
                    apptools.sync_put(core, user['id'], {'k': 'chat', 'id': chat, 'title': ' '.join(asking.prompt.split())[:80], 'model': model, 'at': now, 'think': effort or False,
                                                         'from': {'app': frm, **({'label': label[:200]} if label else {})}, 'mode': mode})
                    apptools.sync_put(core, user['id'], {'k': 'place', 'id': chat, 'parent': None, 'rank': outside.top(p._db(), user['id'])})
                elif wish in takes and wish != kept_ and (rec_ := p.trash_of(user['id'], chat)):  # (a level picked for a chat that had another: the chat's now)
                    apptools.sync_put(core, user['id'], {'k': 'chat', 'id': chat, 'title': rec_.get('title') or '', 'model': rec_.get('model') or model, 'at': rec_.get('at') or now, 'think': wish})
                apptools.sync_put(core, user['id'], {'k': 'turn', 'chat': chat, 'turn': turn})
                if files:
                    made.used(core, user['id'], {f['node'] for f in files}, chat)
            message = {'role': 'user', 'content': [{'type': 'text', 'text': sent}, *({'type': 'askcat_file', 'node': f['node'], **({'picture': True} if _is_picture(f) else {})} for f in files)] if files else sent, 'at': now}
            run = 'ask-' + secrets.token_hex(10)
            body = {'run': run, 'model': model, 'messages': [*history, message], 'mode': mode, 'web': 'auto', 'think': effort or False, 'allowed': [], 'lang': asking.lang,
                    'can': list(getattr(asking, 'can', CAN_OLD) or ()), **({'page': specs_} if (specs_ := pageview.specs_of(getattr(asking, 'page', None))) else {}), **({'box_context': ('scope-again' if again else 'scope') if any(x.get('kind') == 'scope' for x in asking.context) else True} if blocks else {}),
                    **({'keep': {'chat': chat, 'turn': {'id': 'a' + secrets.token_hex(8), 'at': now + 1}}} if asking.keep else {'temp': True, 'memory': False})}
            # (the question alone, too: what's put before it (the PDF's file id, "the PDF open in pdfcat") is not the person asking for a file: makefile)
            told = p.asking.set((frm, asking.tell, asking.prompt))
            try:
                await p.start_chat(user=user, body=body, request=_request())
            finally:
                p.asking.reset(told)
        except BaseException:
            asking.lent.close()
            raise
        state = p._runs[(user['id'], run)]
        state['ask_model'] = {'id': model, 'name': names.get(model) or model.partition('/')[2] or model}  # (known before the first word: state())
        state['effort'] = effort  # (next-49: the level it thinks at; None: not asked to think)
        state['turn'] = turn['id']  # (next-49: the question's turn, as /rewind names it)
        if not asking.keep:
            was = self.temps.get((user['id'], chat)) or {}
            # (`turns`: each question as askcat's chats keep one, with its run's state for the answer: keep() makes them a chat)
            self.temps[(user['id'], chat)] = {'app': frm, 'messages': [*history, message], 'at': time.monotonic(), 'run': run,
                                              'said': [*was.get('said', []), {'id': turn['id'], 'asked': asking.prompt, 'answer': '', 'at': now, 'm': len(history)}],
                                              'turns': [*was.get('turns', []), {'turn': turn, 'state': state, 'model': model}][-TURNS_MOST:],
                                              'label': was.get('label', label), 'model': model, 'mode': mode, 'effort': effort, 'files': [*was.get('files', []), *(f['node'] for f in files)]}

        def ended(_):
            asking.lent.close()
            if (t := self.temps.get((user['id'], chat))) and t['run'] == run and state['text'] and not state['error']:
                t['messages'].append({'role': 'assistant', 'content': state['text']})
                t['at'] = time.monotonic()
                if t.get('said'):
                    t['said'][-1]['answer'] = _with_tools(state['text'], state.get('said'), state.get('web'))
        state['task'].add_done_callback(ended)
        return {'run': run, 'chat': chat}

    def state(self, user, app: str, run: str, after: int = 0, tafter: int = 0) -> dict:
        """askcat's own state of the run, with what AskBox (corecat 1.11) reads in its shapes: `card` with `text` (exactly what will run) and
        `name` (the tool's), and corecat 1.13's app, tool, args, marks, lasting (`_card`); `doing` with corecat 1.13's kind beside {text} or
        {app} (`_doing`; None once done); `error` as its words; `model` {id, name}: which answers"""
        _another(app, user)
        r = self._run(user, app, run)
        pageview.seen(r)  # (next-49: the asking page still looks: its page calls are answered)
        got = self.p.chat_state(user, run, after, tafter)
        card = _card(got.pop('ask', None))
        err = got.get('error')
        permits = r.get('permits')
        return {**got, 'card': card, 'chat': self._chat_of(user, run), 'files': self._given(user, app, r), **({'model': r['ask_model']} if r.get('ask_model') else {}), 'effort': r.get('effort'), **({'turn': r['turn']} if r.get('turn') else {}),
                'page_calls': [dict(c) for c in r.get('page_calls') or []], 'viewed': list(r.get('viewed') or []),
                'doing': _doing(got.get('doing'), r.get('web'), r.get('looking'), getattr(permits, 'running', None), r.get('text') or '', bool(got.get('done'))),
                'error': (err.get('message') or f"askcat said {err.get('status')}") if isinstance(err, dict) else err or None}

    def _given(self, user, app: str, r: dict) -> list:
        """The files the run gave back, as corecat 1.13's command window offers them to download ({app, node, name, type}, read as `app`
        through its own files API): askcat's own (make_file's, draw_picture's), handed to the asking app to read (store.grant, once; a file
        handed on is never askcat's alone to delete again: made.why_not), and those an app's tool gave (an export in that app's place)"""
        out, lent = [], r.setdefault('lent_to', set())
        for f in r.get('files') or []:
            if not isinstance(f, dict) or not isinstance(f.get('node'), str):
                continue
            if app != ME and f['node'] not in lent:
                try:
                    self.p.app.core.store.grant(self._who(user), f['node'], app, 'read')
                except Exception as e:
                    print(f'askcat: a file made for {app} could not be handed to it: {type(e).__name__}')
                    continue
                lent.add(f['node'])
            out.append({'app': app, 'node': f['node'], 'name': f.get('name') or 'file', **({'type': f['type']} if f.get('type') else {})})
        for f in r.get('given') or []:
            if isinstance(f, dict) and isinstance(f.get('node'), str) and not any(x['node'] == f['node'] for x in out):
                out.append({k: f[k] for k in ('app', 'node', 'name', 'type') if f.get(k)})
        return out[:20]

    async def page_answer(self, user, app: str, run: str, id: str, ok: bool, result=None, error=None) -> dict:
        """(next-49) The asking page's answer to one of the run's page calls (pageview.py): on this loop, where the call waits"""
        _another(app, user)
        r = self._run(user, app, run)
        if not pageview.answer(r, id, ok, result, error):
            raise HTTPException(404, 'no such page call waits (answered already, or gone)')
        return {'ok': True}

    def stop(self, user, app: str, run: str) -> dict:
        _another(app, user)
        self._run(user, app, run)
        return self.p.stop_chat(user, run)

    async def approve(self, user, app: str, run: str, card: str, say: str, words: str = '', answer: dict | None = None) -> dict:
        """The person's word on the card (corecat 1.12: `answer` to the card's view, checked against the view askcat kept with the card;
        never a view from the page). Every list left empty: as Don't allow. Not an answer to it: 422 saying what, the card staying"""
        _another(app, user)
        r = self._run(user, app, run)
        if say not in ('once', 'no'):
            raise HTTPException(400, "say: 'once' or 'no'")
        if not r.get('permits'):
            raise HTTPException(404, 'no such run')
        try:
            return {'settled': r['permits'].answer(card, say, words or '', answer)}
        except perm.BadAnswer as e:
            raise HTTPException(422, str(e)) from None

    def turns(self, user, app: str, chat: str) -> list | None:
        """A chat's earlier turns for the box (corecat 1.12: GET /api/<app>/_ask/chats/{chat}): [{asked, answer, at}], the answer as text with
        a short line for each tool it used, the last TURNS_MOST. Any of the account's own chats, wherever begun (next-49: the window's history,
        corecat's GET _ask/chats lists them: chats()); one in the trash, a temporary one of another app's, none: None, which corecat answers with 404"""
        if app == ME and _program(user):
            return None
        try:
            self.p._access(user)
        except HTTPException:
            return None
        if (t := self.temps.get((user['id'], chat))) is not None:
            return [{k: v for k, v in x.items() if k != 'm'} for x in t.get('said') or [] if x.get('answer')][-TURNS_MOST:] if t['app'] == app else None
        rec = self.p.trash_of(user['id'], chat)
        if not rec or rec.get('trashed') or rec.get('kind') == 'group':  # (next-49: any of the account's own, wherever begun: the window's history)
            return None
        out = [{'id': q.get('id'), 'asked': str(q.get('asked') or q.get('content') or ''), 'answer': _with_tools(str(a.get('content') or ''), a.get('said'), a.get('web')),
                **({'at': q['at']} if isinstance(q.get('at'), (int, float)) else {})} for q, a in _pairs(rec)]
        return out[-TURNS_MOST:]

    async def keep(self, user, app: str, chat: str) -> dict:
        """corecat 1.13's POST /api/<app>/_ask/keep: a temporary question's chat (keep: false: the command window's) made one of the account's
        askcat chats after all, under the same id, to go on with in askcat's page (#chat/<id>): marked `from: {app, label}`, its questions
        as they were asked and its answers as they were given (one still being written: kept as it ends). 404: gone (past TEMP_KEEP, or
        never), or not this account's and this app's"""
        _another(app, user)
        try:
            self.p._access(user)
        except HTTPException:
            raise HTTPException(404, 'no such chat') from None
        self._tidy()
        t = self.temps.get((user['id'], chat))
        if not t or t['app'] != app:
            raise HTTPException(404, 'no such chat')
        p, core, uid = self.p, self.p.app.core, user['id']
        turns = t.get('turns') or []
        first = next((x['turn'] for x in turns), None)
        title = ' '.join(str((first or {}).get('asked') or (first or {}).get('content') or '').split())[:80]
        at = (first or {}).get('at') or int(time.time() * 1000)
        label = t.get('label') or ''
        apptools.sync_put(core, uid, {'k': 'chat', 'id': chat, 'title': title, 'model': t.get('model') or '', 'at': at, 'think': t.get('effort') or False,
                                      'from': {'app': app, **({'label': label[:200]} if label else {})}, 'mode': t.get('mode') or 'read'}, id=f'kept-{chat}')
        apptools.sync_put(core, uid, {'k': 'place', 'id': chat, 'parent': None, 'rank': outside.top(p._db(), uid)}, id=f'kept-place-{chat}')
        for x in turns:
            q, state = x['turn'], x.get('state') or {}
            apptools.sync_put(core, uid, {'k': 'turn', 'chat': chat, 'turn': q}, id=f'kept-{chat}-{q["id"]}')
            aid = 'a' + q['id'][1:] if q['id'].startswith('q') else 'a' + secrets.token_hex(8)
            kept_as = ({'chat': chat, 'id': aid, 'at': (q.get('at') or at) + 1}, x.get('model') or t.get('model') or '', state)
            if state.get('done') and 'text' in state:
                p._keep_answer(uid, *kept_as)
            elif (task := state.get('task')) is not None and not task.done():  # (still being written: kept as it ends)
                task.add_done_callback(lambda _, k=kept_as: _quietly(lambda: p._keep_answer(uid, *k)))
        if t.get('files'):
            made.used(core, uid, set(t['files']), chat)
        del self.temps[(uid, chat)]
        return {'chat': chat}

    # ---------- going back in a chat (next-49, corecat 1.13.0's /rewind): the person's own, in their page (corecat refuses tokens there) ----------
    # (a question picked: the steps it and the answers after it made, listed; those the person keeps ticked undone, newest first; then the
    # question and all after it cut from the chat, kept for one restore, which puts the turns back (the window does the steps again itself))
    def _gone_from(self, user, app: str, chat: str, turn: str) -> dict:
        """What going back to before `turn` takes: {kind: 'kept' | 'temp', at: its index, removed: how many questions, cut: the chat's turns
        that go (kept), steps: [step_of's, with `kind`]}. 404: no such chat (of the account's own, as turns() lists them) or turn"""
        _another(app, user)
        self.p._access(user)
        listed = self.turns(user, app, chat)
        if listed is None:
            raise HTTPException(404, 'no such chat')
        at = next((i for i, x in enumerate(listed) if x.get('id') == turn), None)
        if at is None and turn.isdigit() and int(turn) < len(listed):
            at = int(turn)
        if at is None:
            raise HTTPException(404, 'no such turn')
        key = listed[at].get('id')
        if (t := self.temps.get((user['id'], chat))) is not None:
            i = next((n for n, x in enumerate(t.get('said') or []) if x.get('id') == key), None)
            if i is None:
                raise HTTPException(404, 'no such turn')
            gone = {x.get('id') for x in t['said'][i:]}
            states = [x.get('state') or {} for x in t.get('turns') or [] if x['turn'].get('id') in gone]
            return {'kind': 'temp', 'at': at, 'said': i, 'removed': len(listed) - at, 'steps': _steps_of([{'steps': s.get('steps'), 'applied': s.get('applied')} for s in states])}
        rec = self.p.trash_of(user['id'], chat) or {}
        cut = set(rec.get('cut') or [])
        q = next((x for x in rec.get('turns') or [] if isinstance(x, dict) and x.get('id') == key), None)
        since = (q or {}).get('at') or 0
        going = [x for x in rec.get('turns') or [] if isinstance(x, dict) and x.get('id') not in cut and (x.get('at') or 0) >= since]
        ids = {x.get('id') for x in going}
        return {'kind': 'kept', 'at': at, 'removed': len(listed) - at, 'cut': going, 'milestones': [m for m in rec.get('milestones') or [] if isinstance(m, dict) and m.get('turn') in ids],
                'steps': _steps_of([x for x in going if x.get('role') == 'assistant'])}

    def _undoable(self, user, steps: list) -> list:
        """These steps as /rewind lists them, with whether each can be undone now; those undone already left out"""
        core = self.p.app.core
        st, apps_ = getattr(core, 'steps', None), getattr(getattr(core, 'plugins', None), 'apps', None) or {}
        out = []
        for s in steps:
            try:
                now = st.get(user, s['app'], s['id'])['state'] if st is not None else 'gone'
            except HTTPException:
                now = 'gone'
            if now == 'undone':
                continue
            out.append({'id': s['id'], 'app': s['app'], 'label': s['label'], 'kind': s['kind'], 'at': s['at'],
                        'undoable': now in ('done', 'partly') and getattr(apps_.get(s['app']), 'undo_fn', None) is not None})
        return out

    def rewind_view(self, user, app: str, chat: str, turn: str) -> dict:
        """GET _ask/chats/{chat}/rewind?turn=: {chat, turn, removed, steps: [{id, app, label, kind, at, undoable}]}, the steps newest first"""
        g = self._gone_from(user, app, chat, str(turn))
        return {'chat': chat, 'turn': str(turn), 'removed': g['removed'], 'steps': self._undoable(user, g['steps'])}

    def rewind(self, user, app: str, chat: str, turn: str, undo=()) -> dict:
        """POST _ask/chats/{chat}/rewind {turn, undo}: the chosen steps (of those rewind_view lists) undone newest first, then the question and
        every one after it cut -> {removed, undone (newest first), failed: [{id, why}], restore}. 409: a chosen one can't be undone (nothing done)"""
        g = self._gone_from(user, app, chat, str(turn))
        listed = self._undoable(user, g['steps'])
        want = set(undo or ())
        chosen = [s for s in listed if s['id'] in want]
        stuck = [s for s in chosen if not s['undoable']] + [{'id': x, 'label': ''} for x in sorted(want - {s['id'] for s in listed})]
        if stuck:
            raise HTTPException(409, ("Can't be undone now: " + ', '.join(s['label'] or s['id'] for s in stuck))[:300])
        core, uid, done, failed = self.p.app.core, user['id'], [], []
        for s in chosen:  # (newest first, as listed)
            try:
                core.steps.apply(user, s['app'], s['id'], 'undo')
                done.append(s['id'])
            except HTTPException as e:
                failed.append({'id': s['id'], 'why': str(e.detail)[:200]})
        token = 'rw-' + secrets.token_hex(12)
        if g['kind'] == 'temp':
            t = self.temps[(uid, chat)]
            said, i = t['said'], g['said']
            m = said[i].get('m', len(t['messages']))
            gone = {x.get('id') for x in said[i:]}
            kept = {'said': said[i:], 'turns': [x for x in t.get('turns') or [] if x['turn'].get('id') in gone], 'messages': t['messages'][m:]}
            t['said'], t['messages'] = said[:i], t['messages'][:m]
            t['turns'] = [x for x in t.get('turns') or [] if x['turn'].get('id') not in gone]
            self.rewound[token] = {'uid': uid, 'chat': chat, 'kind': 'temp', 'kept': kept, 'count': len(t['said'])}
        else:
            ids = [x['id'] for x in g['cut'] if isinstance(x.get('id'), str)]
            if ids:
                apptools.sync_put(core, uid, {'k': 'cut', 'chat': chat, 'ids': ids})
            left = (self.p.trash_of(uid, chat) or {})
            self.rewound[token] = {'uid': uid, 'chat': chat, 'kind': 'kept', 'turns': g['cut'], 'milestones': g['milestones'], 'count': len(_live(left))}
        while len(self.rewound) > REWOUND_MOST:
            self.rewound.pop(next(iter(self.rewound)))
        return {'removed': g['removed'], 'undone': done, 'failed': failed, 'restore': token}

    def restore(self, user, app: str, chat: str, restore: str) -> dict:
        """POST _ask/chats/{chat}/rewind/restore {restore}: the turns rewind took out, back, once -> {}. 404: no such (or used) restore; 409:
        the chat went on since (a question asked after going back). The steps undone aren't done again here: the window does that"""
        _another(app, user)
        self.p._access(user)
        r = self.rewound.get(restore)
        uid = user['id']
        if not r or r['uid'] != uid or r['chat'] != chat:
            raise HTTPException(404, 'nothing to put back')
        if r['kind'] == 'temp':
            t = self.temps.get((uid, chat))
            if t is None:
                raise HTTPException(404, 'no such chat')
            if len(t['said']) != r['count']:
                raise HTTPException(409, 'The chat went on since')
            t['said'] = [*t['said'], *r['kept']['said']]
            t['turns'] = [*(t.get('turns') or []), *r['kept']['turns']]
            t['messages'] = [*t['messages'], *r['kept']['messages']]
        else:
            rec = self.p.trash_of(uid, chat)
            if not rec or rec.get('trashed'):
                raise HTTPException(404, 'no such chat')
            if len(_live(rec)) != r['count']:
                raise HTTPException(409, 'The chat went on since')
            apptools.sync_put(self.p.app.core, uid, {'k': 'uncut', 'chat': chat, 'turns': r['turns'], 'milestones': r['milestones']})
        del self.rewound[restore]
        return {}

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
        """(the messages before, the chat's id): a new one, or one of the account's own askcat chats, wherever it was begun (next-49: the
        window's history goes on with any of them, with this app's scope and tools), never another's; a temporary one only in the app it's of"""
        self._tidy()
        if not chat:
            return [], secrets.token_hex(8)
        if not keep:
            t = self.temps.get((user['id'], chat))
            if not t or t['app'] != frm:
                raise HTTPException(404, 'no such chat')
            return list(t['messages']), chat
        rec = self.p.trash_of(user['id'], chat)
        if not rec or rec.get('trashed') or rec.get('kind') == 'group':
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
                said_ = (t.get('skill') or {}).get('prompt') if isinstance(t.get('skill'), dict) else None  # (next-49: a skill's question: its prompt, as the model was asked)
                said_ = said_ if isinstance(said_, str) and said_ else t.get('content') or ''
                out.append({'role': 'user', 'content': [{'type': 'text', 'text': said_}, *({'type': 'askcat_file', 'node': f['node']} for f in files)] if files else said_, **({'at': t['at']} if t.get('at') else {})})
        return out, chat

    def _context(self, user, frm: str, parts: list, lent, again: bool = False) -> tuple[list, list]:
        """The context as the chat's first message has it: (askcat's own files: pictures, and in askcat's own page a file attached, read as
        any attachment of a chat; the text blocks before the question). `again`: a scope named before in this chat: the new one is now"""
        files, blocks = [], []
        mine = self.pictures.get((user['id'], frm), set())
        for part in parts:
            label = part.get('label') or ''
            kind = part.get('kind')
            # (corecat 1.13: the app's own words for the part, beside its block; none when it only says the label again (Attach's: the file's name))
            ref = ref_of(part, frm) if _said(part.get('ref'), REF_MOST) not in (_said(label, REF_MOST), _said(part.get('name'), REF_MOST)) else ''
            if kind == 'text':
                src = part.get('source') or {}
                head = label or 'Context'
                if src.get('url') or src.get('title'):
                    head += f" (from [{src.get('title') or src['url']}]({src['url']}))" if src.get('url') else f" (from {src['title']})"
                blocks.append(f'{head}{ref}:\n\n' + '\n'.join('> ' + line for line in part['text'].splitlines() or ['']))
            elif kind == 'tabs':
                blocks.append((label or 'Tabs') + ref + ':\n' + '\n'.join(f"- [{t['title'] or t['url']}]({t['url']})" if t['url'] else f"- {t['title']}" for t in part['tabs']))
            elif kind == 'scope':
                blocks.append(scope_block(part, frm, ref, again))
                if frm == ME:  # (askcat's own page: a chat of the account's named in it, its last turns told, as askcat has no tools of its own to read one)
                    blocks.extend(b for x in part.get('items') or [] if (b := self._chat_said(user, str(x.get('id') or ''))))
            elif kind == 'picture':
                if part['file'] not in mine:
                    raise HTTPException(404, 'no such picture: put it through _ask/files first')
                files.append(self._own(user, part['file'], label))
                if ref:
                    blocks.append(f"The picture {_said(label, 200) or 'attached'}{ref} is attached.")
            elif kind == 'file' and frm == ME and not part.get('pages'):
                # (askcat's own page, its command window's Attach: a file askcat may read itself, attached as in any chat (attach.py: a long
                # one in pages, read_attachment), not its text put before the question)
                files.append({'node': part['node'], 'name': label or part.get('name') or 'file', 'type': part.get('type') or '', 'size': part.get('size') or 0})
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
                    blocks.append(f"{head}{self._place(user, part['node'])}{ref}:\n```\n{got.get('text') or ''}\n```")
        return files, blocks

    def _chat_said(self, user, chat: str) -> str:
        """The last turns of one of the account's own chats (not in the trash), as askcat's command window's scope names it: '' for none"""
        rec = self.p.trash_of(user['id'], chat) if chat else None
        if not rec or rec.get('trashed') or rec.get('kind') == 'group':
            return ''
        cut = set(rec.get('cut') or [])
        turns = sorted((t for t in rec.get('turns') or [] if isinstance(t, dict) and t.get('id') not in cut and t.get('role') in ('user', 'assistant') and not t.get('error')), key=lambda t: t.get('at') or 0)
        lines, left = [], CHAT_SAID
        for t in reversed(turns[-CHAT_TURNS:]):
            words = ' '.join(str(t.get('asked') or t.get('content') or '').split())
            words = words if len(words) <= TURN_SAID else words[:TURN_SAID - 1] + '…'
            if not words or left - len(words) < 0:
                break
            left -= len(words)
            lines.append(f"{'The person' if t['role'] == 'user' else 'askcat'}: {words}")
        if not lines:
            return ''
        title = _said(rec.get('title'), 200) or chat
        return f'The last of the chat "{title}" (id: {chat}), the newest last:\n' + '\n'.join('> ' + x for x in reversed(lines))

    def _place(self, user, node) -> str:
        """Where the file the box came with is in the person's files (dbcat's My files), and its id (attach.place_of), for the model to name it to
        dbcat exactly: '' for one not theirs, not found, or of an app's own space (the asking app's, lent: none of its ids kept)"""
        from .attach import place_of
        try:
            store = self.p.app.core.store
            n = dict(store.node(str(node)))
            return place_of(store, self._who(user), n) if n.get('space') == 'files' else ''
        except Exception:
            return ''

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


# ---------- what the asking page says of what the person is looking at (corecat 1.13: the scope part, and `ref` on any part) ----------
REF_MOST = 300
OF = {'picked': 'what they picked', 'place': 'where they are', 'app': 'the whole app'}
_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff]')


def _said(v, most: int) -> str:
    """An app's words as the model is shown them: on one line, no control or direction characters, no backticks or quotes to break out
    of where they're put, at most `most` characters"""
    if not isinstance(v, str):
        return ''
    v = ' '.join(_CONTROL.sub(' ', v).split()).replace('`', "'").replace('"', "'")
    return v if len(v) <= most else v[:most - 1].rstrip() + '…'


def ref_of(part: dict, app: str) -> str:
    """' (<app>'s reference: "…")', the part's `ref` beside its block: the asking app's own words for it (dbcat: its path and id), never
    an instruction; '' without one"""
    ref = _said(part.get('ref'), REF_MOST)
    return f' ({app}\'s reference for it: "{ref}")' if ref else ''


def scope_block(part: dict, app: str, ref: str = '', again: bool = False) -> str:
    """One short block for a scope part: what the person is looking at, by reference (its items' labels and ids, `more` past them);
    the model reads what it needs of it with the app's tools. `again`: one was named with an earlier question of the chat, and this is
    what they look at now, instead"""
    label = _said(part.get('label'), 200) or app
    items = [x for x in part.get('items') or [] if isinstance(x, dict)][:50]
    shown = [f"{_said(x.get('label'), 300) or '(untitled)'} (id: {_said(x.get('id'), 200)})" if _said(x.get('id'), 200) else _said(x.get('label'), 300) for x in items]
    shown = [x for x in shown if x]
    more = part.get('more') if isinstance(part.get('more'), int) and not isinstance(part.get('more'), bool) and part.get('more') > 0 else 0
    line = f"The person is {'now ' if again else ''}looking at {label}{ref} in {app} ({OF.get(part.get('of'), OF['app'])})"
    if shown:
        line += ': ' + '; '.join(shown) + (f'; and {more} more' if more else '')
    elif more:
        line += f': {more} things'
    # (askcat's own page: askcat tells the chat named itself, having no tools to read one: _chat_said)
    line += '.' if app == ME else f". Read what you need of it with {app}'s tools."
    return line + (' This replaces what was named with the earlier questions: that is no longer what they have open.' if again else '')


SCOPE_SAID = re.compile(r'(?m)^The person is (?:now )?looking at ')


def _had_scope(history: list) -> bool:
    """An earlier question of the chat came with a scope block"""
    for m in history or []:
        if isinstance(m, dict) and m.get('role') == 'user':
            c = m.get('content')
            text = c if isinstance(c, str) else ' '.join(str(p.get('text') or '') for p in c or [] if isinstance(p, dict))
            if SCOPE_SAID.search(text):
                return True
    return False


def _is_picture(f: dict) -> bool:
    return str(f.get('type') or '').split(';')[0] in PICTURE_TYPES or bool(f.get('own') and str(f.get('type') or '').startswith('image/'))


SAID = {'once': 'allowed', 'chat': 'allowed for the chat', 'no': 'not allowed', 'late': 'not answered', 'scope': "not allowed for the program's token",
        'admin': 'kept from the account by the admin', 'off': 'turned off on the server'}
ASKED = {'once': 'answered', 'no': 'skipped', 'late': 'not answered'}


def _with_tools(text: str, said, web) -> str:
    """An answer as the box's earlier turns show it: its text, then one short line a tool (what the person was asked and said; the web's
    searches and pages)"""
    lines = []
    for x in said or []:
        if isinstance(x, dict) and x.get('tool'):
            how = (ASKED if x.get('kind') == perm.QUESTION else SAID).get(x.get('said'), str(x.get('said') or ''))
            what = ' '.join(str(x.get('what') or '').split())[:80]
            lines.append(f"({x['tool']}: {how}{': ' + what if what else ''})")
    for st in ((web or {}).get('steps') or [])[:10]:
        if isinstance(st, dict) and st.get('k') == 'search' and st.get('q'):
            lines.append(f"(web_search: {' '.join(str(st['q']).split())[:80]})")
        elif isinstance(st, dict) and st.get('k') == 'read' and (st.get('title') or st.get('url')):
            lines.append(f"(read_page: {' '.join(str(st.get('title') or st['url']).split())[:80]})")
    return text.strip() + ('\n\n' + '\n'.join(lines) if lines else '')


def _pages_said(given: list) -> str:
    """'Page 3', 'Pages 1, 2, 5', 'No pages'"""
    if not given:
        return 'No pages'
    return ('Page ' if len(given) == 1 else 'Pages ') + ', '.join(map(str, given))
