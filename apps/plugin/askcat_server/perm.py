"""How far a model may act by itself while it answers (the permission modes), and the person's word for what it may not.

Each tool is of a kind: `read` (it only looks), `change`, or `lasting` (it can't be undone; so is one that doesn't say). The chat's mode says what becomes of each kind: it goes by itself, the person is
asked first, or it isn't done. A `change` that says it touches only the chat's own workspace and can be undone (`stays`) goes by itself where reading does: an app's tool that says nothing
of it is asked about, as any change. Ruled here, on the server, as the tool is about to run, by the mode as it is then: the page only says what the person chose, and the model is only told what came of it.
Nothing in a page it reads, or in what it writes, has a way in here.

Asked, the answer waits (`may`), between two rounds with the model, so it holds no turn at it; for as long as a day. What's asked is a card with exactly what would be done, shown in every browser of the
account; the first word given settles it. Gone with the answer: stopped, its chat deleted, its question edited, the browser that asked signed out."""
import asyncio
import contextlib
import inspect
import json
import secrets
import time

KINDS = ('read', 'change', 'lasting')
QUESTION = 'question'  # (a tool's kind that isn't a change: askcat's ask_person (question.py). Always asked, in every mode; answering it runs nothing)


class BadAnswer(ValueError):
    """An answer to a card's view that isn't one (an id not shown, a wrong type, what's needed left empty): the words say what. The card stays"""


def views():
    """corecat's views (1.12.0), or None on an older corecat"""
    try:
        from corecat import views as V
        return V
    except ImportError:
        return None
RULES = {
    'ask': {'read': 'ask', 'stays': 'ask', 'change': 'ask', 'lasting': 'ask'},
    'read': {'read': 'go', 'stays': 'go', 'change': 'ask', 'lasting': 'ask'},
    'plan': {'read': 'go', 'stays': 'no', 'change': 'no', 'lasting': 'no'},
    'all': {'read': 'go', 'stays': 'go', 'change': 'go', 'lasting': 'ask'},
}
DEFAULT = 'read'
CAPS = ('ask', 'read', 'all')  # (the furthest an admin lets an account go)
STRICTER = ('go', 'ask', 'no')
ASK_LEFT = 86400.0  # (seconds a card waits for an answer: then it's a no)
LOOK = 1.0          # (seconds between looks at whether it's still wanted, and the mode still the same)
SCHEMA = """
create table if not exists askcat_modes (
  user_id integer primary key,
  mode text, -- (a new chat's; none: DEFAULT)
  most text); -- (the furthest, by the admin; none: all)
"""
# (next-49: the person's "Apply small changes at once"; no row: on. A step of its own, at the end (plugin.py): a database that has run
# SCHEMA's step already never runs it again, so a table added to it would never be made there)
LIGHT = """
create table if not exists askcat_light (
  user_id integer primary key, off integer not null default 0);
"""

# (next-49: the account's "Effort" for the command windows; no row: medium. Its own step, at the end, as LIGHT)
EFFORT = """
create table if not exists askcat_effort (
  user_id integer primary key, effort text not null);
"""
EFFORTS = ('low', 'medium', 'high')

PLAN = ('The person has chosen "Plan only" for this chat: what you need to look up for the plan, look up now, before you write it: looking up is not a step of it. Change nothing, and do not say that anything was done. Answer with a plan: numbered steps, each saying exactly what '
        'you would do, then what you are not sure of. The person reads it and says whether to go ahead.')


def plan_told(asked: str) -> str:
    """Before a chat, in Plan only"""
    from .tools import tongue
    to = tongue(asked)
    return PLAN + f' Write it in {to}.' + (' 계획은 한국어로 쓰세요.' if to == 'Korean' else '')


LEFT_MOST = 40
# (said to the model when a box couldn't draw its question's form)
BOXLESS = {'en': "(From askcat) The person's window couldn't show your form, so there is no answer. Don't send it again: go on with sensible "
                 "choices, stated in one line, or ask in one short sentence.",
           'ko': '(askcat이 한 말) 사람의 화면이 이 질문 양식을 보여 줄 수 없어서 답이 없습니다. 다시 보내지 마세요. 알맞은 선택으로 이어 가고 그 선택을 한 줄로 밝히거나, '
                 '한 문장으로만 물어보세요.'}


def _items(b: dict) -> list[tuple]:
    """(id, words, the row or node itself) of a checks block's rows or a tree-with-checks' nodes, in order; [] for any other block"""
    if b.get('type') == 'checks':
        return [(r['id'], r.get('text') or r['id'], r) for r in b.get('rows') or [] if isinstance(r, dict) and 'id' in r]
    if b.get('type') == 'tree' and b.get('checks'):
        items, stack = [], list(b.get('nodes') or [])
        while stack:
            n = stack.pop(0)
            if isinstance(n, dict) and 'id' in n:
                items.append((n['id'], n.get('name') or n['id'], n))
                stack[:0] = list(n.get('children') or [])
        return items
    return []


def row_key(row: dict, words) -> str:
    """A row's words as matched across cards: its text (a node's name) and its aside (bibcat's year), case and spaces aside"""
    return ' '.join(f"{words} {row.get('aside') or ''}".casefold().split())


def left_out(view: dict, values: dict, rows: bool = False) -> list:
    """What the person unticked on a change's view (rows of checks, nodes of a tree with checks), by their words. `rows`: as
    (id, words, row_key) instead"""
    out = []
    for b in (view or {}).get('blocks') or []:
        if not (items := _items(b)):
            continue
        kept = set((values or {}).get(b.get('id')) or [])
        out += [(i, ' '.join(str(t).split())[:120], row_key(r, t)) if rows else ' '.join(str(t).split())[:120] for i, t, r in items if i not in kept]
    return out


# (said to the model, as the tool's result, when every row of a card was unticked on an earlier card of the same app in this answer: no card
# shown (hubcat's check 1229, A2: LoRA unticked on bibcat_file, gemma4:e4b at once called bibcat_file for LoRA alone). Not a refusal: final)
UNTICKED_ALL = ("Not done: the person unticked these on the card before, by choice: {rows}. This is settled for this answer: don't call it "
                "again for them. Leave them; say so in one line if needed.")


def left_note(left: list[str]) -> str:
    """Said with the result of a change the person allowed with some of it unticked (task 55, 36: the next card put one back)"""
    if not left:
        return ''
    more = f' and {len(left) - LEFT_MOST} more' if len(left) > LEFT_MOST else ''
    return (f"[askcat: the person unticked these, by choice, and they were left as they were: {'; '.join(left[:LEFT_MOST])}{more}. Leave them; "
            "don't propose them again unless they ask. Never quote this note.]")


def ruling(mode, kind, most=None, stays=False) -> str:
    """go, ask or no: the chat's mode or the admin's furthest, whichever is stricter. `stays`: of a change only, and only said as True"""
    kind = 'stays' if kind == 'change' and stays is True else kind if kind in KINDS else 'lasting'
    return max(((RULES.get(m) or RULES['ask'])[kind] for m in (mode, most or 'all')), key=STRICTER.index)


def no_looser(mode: str, than: str) -> bool:
    """Does `mode` let nothing go by itself that `than` doesn't (each kind at least as strict)?"""
    if mode not in RULES or than not in RULES:
        return False
    return all(STRICTER.index(RULES[mode][k]) >= STRICTER.index(RULES[than][k]) for k in RULES[mode])


def strictest(modes) -> str:
    """Of these modes, the one that lets nothing go by itself that any of the others doesn't; where none does (Ask each time, which asks even
    to read, beside Plan only, which does no change at all): Ask each time, as every card then goes to the person"""
    modes = [m for m in modes if m in RULES] or [DEFAULT]
    return next((m for m in modes if all(no_looser(m, x) for x in modes)), 'ask')


def of(db, uid: int) -> dict:
    """The account's: its new chats' mode, and the furthest it may go"""
    r = db.one('select mode, most from askcat_modes where user_id = ?', uid)
    return {'mode': (r and r['mode']) or DEFAULT, 'most': (r and r['most']) or 'all', 'light': light_on(db, uid), 'effort': effort_of(db, uid)}


def light_on(db, uid: int) -> bool:
    """Small changes (a tool's `light`) done at once in the person's own window or page: their setting, on unless turned off"""
    try:
        r = db.one('select off from askcat_light where user_id = ?', uid)
    except Exception:  # (no such table: a step not run yet, never a reason for anything else to fail; on, as with no row)
        return True
    return not (r and r['off'])


def effort_of(db, uid: int) -> str:
    """The account's "Effort": medium unless set (and with no table yet)"""
    try:
        r = db.one('select effort from askcat_effort where user_id = ?', uid)
    except Exception:
        return 'medium'
    return r['effort'] if r and r['effort'] in EFFORTS else 'medium'


def keep_effort(db, uid: int, effort: str):
    db.run(EFFORT)
    db.run('insert into askcat_effort (user_id, effort) values (?, ?) on conflict (user_id) do update set effort = excluded.effort', uid, effort)


def keep_light(db, uid: int, on: bool):
    db.run(LIGHT)
    db.run('insert into askcat_light (user_id, off) values (?, ?) on conflict (user_id) do update set off = excluded.off', uid, 0 if on else 1)


def keep(db, uid: int, **what):
    for f, v in what.items():
        assert f in ('mode', 'most')
        db.run(f'insert into askcat_modes (user_id, {f}) values (?, ?) on conflict (user_id) do update set {f} = excluded.{f}', uid, v)


class Permits:
    """One answer's: what its tools may do, and what the person has been asked. On the loop the answer is on"""

    def __init__(self, core, uid: int, mode: str, allowed=(), chat=lambda: None, wanted=lambda: True, changed=lambda: None, session: str = '', asked: str = ''):
        self.core, self.uid, self.mode, self.chat, self.wanted, self.changed, self.session, self.asked = core, uid, mode, chat, wanted, changed, session, asked
        self.allowed = set(allowed)   # (tools allowed for the whole chat: of one the server has no record of)
        self.running: tuple | None = None  # ((name, kind) of the tool running now, once allowed: what the asking page's `doing` says (ask.py))
        self.ui: str | None = None    # (the page's language, 'ko' or 'en' (language.py): cards' and views' words. None: by the question's letters)
        self.reply: str | None = None  # (the answer's language, by name ('Korean'): what askcat's words after a no ask for. None: by the question's letters)
        self.since = core.sync_head(uid, 'askcat')
        self.card, self._answer, self.waited = None, None, 0.0
        self._values = None           # (the person's answer to the card's view, checked against it)
        self._boxless = False         # (a question allowed with no answer from a box that can't draw its form)
        self.said: list[dict] = []    # (what was asked and answered, in short: kept with the answer)
        self.refused: set = set()
        self.not_these: set = set()   # (of what must be asked about each time, what the person said no to: not asked again in this answer)
        self.unticked: dict = {}      # (by app: {'ids': {row id: words}, 'keys': {row_key: words}}, the rows unticked on its cards allowed in this answer)
        self._one = asyncio.Lock()    # (a card at a time)
        self.scopes = None            # (asked for with an agent's token: what it may do (agents.py); None: a browser)
        self.each = False             # (asked each time, whatever is allowed for the chat: a question from another app (ask.py), never by itself)
        self.gather = None            # (next-49: an app's window's: the answer's changes gathered for one card (Gather); None: each its own card)
        self.light = False            # (next-49: a light change goes at once (the person's own window or page, in a browser, with the setting on); False: asked as any change)
        self.lit: list[dict] = []     # (the light changes done at once in this answer: {tool, what}, for `applied`)
        self.batch = None             # (next-49: the answer's core.tools.batch, where light changes and a card's approved ones are one step per app; None: none yet)
        self.batch_of = None          # (what opens it, at the first light change: None where light changes aren't done at once)

    def run_batch(self):
        if self.batch is None and self.batch_of is not None:
            self.batch = self.batch_of()
        return self.batch

    # ---------- as it stands now ----------
    def _record(self) -> dict | None:
        from . import trash
        return trash.chats_of(self.core.db, self.uid).get(self.chat()) if self.chat() else None

    def mode_now(self) -> str:
        """As this answer was asked for with, or as the person has set it since, in any browser"""
        db, chat = self.core.db, self.chat()
        if chat:
            snap = db.one("select seq from sync_snapshots where user_id = ? and app = 'askcat'", self.uid)
            if snap and snap['seq'] > self.since:  # (the changes since are folded into a whole copy)
                return (self._record() or {}).get('mode') or self.mode
            r = db.one("select json_extract(body, '$.mode') m from sync_ops where user_id = ? and app = 'askcat' and seq > ? and json_valid(body) and json_extract(body, '$.k') = 'chat' "
                       "and json_extract(body, '$.id') = ? and json_extract(body, '$.mode') is not null order by seq desc limit 1", self.uid, self.since, chat)
            if r:
                return r['m']
        return self.mode

    def how(self, tool) -> str:
        kind = tool.kind if tool.kind in KINDS else 'lasting'
        now = self.mode_now()
        said = ruling(now, kind, of(self.core.db, self.uid)['most'], getattr(tool, 'stays', False))
        if said == 'ask' and kind == 'change' and getattr(tool, 'light', False) and self.light and self.scopes is None and now != 'ask' and light_on(self.core.db, self.uid):
            return 'go'  # (next-49: done at once, undone in one step; "Ask about everything" still asks)
        if said == 'ask' and kind != 'lasting' and not self.each:
            rec = self._record()
            if tool.name in (set(rec.get('allowed') or []) if rec else self.allowed):
                return 'go'
        return said

    def _on(self) -> bool:
        off = self.core.db.one('select off from askcat_access where user_id = ?', self.uid)
        return not (off and off['off']) and bool(self.core.db.one('select 1 x from users where id = ?', self.uid)) and self.wanted()

    # ---------- asked ----------
    def lang(self) -> str:
        from .tools import tongue
        if self.ui == 'en' and tongue(self.asked or '') == 'Korean':  # (next-49: a page that said 'en' while the person wrote Korean (pdfcat's viewer once): the question's)
            return 'ko'
        if self.ui in ('ko', 'en'):
            return self.ui
        return 'ko' if tongue(self.asked) == 'Korean' else 'en'

    def tongue(self) -> str:
        from .tools import tongue
        return self.reply or tongue(self.asked)

    async def may(self, tool, what: str, also=lambda: None, new=(), view=None, got=None, args=None) -> tuple[str, str]:
        """('go', ''): it runs; ('once', ''): by the person's word, for exactly this; ('no', what the model is told). `new`: what's in it that the person has never allowed, and must, whatever the mode lets go by
        itself and whatever is allowed for the chat (a mode that says no still says no). `view`: the card's view (corecat's views.py), kept with the card here; answered on it,
        `got` is given {view, answer} (the answer checked against that view, never one from the page). A question (kind QUESTION): always asked, whatever the mode.
        `args`: what the tool will be run with, kept with its card (corecat 1.13's card.args, for the asking page's preview)"""
        async with self._one:
            if tool.kind == QUESTION:
                if (tool.name, what) in self.refused:
                    return 'no', 'The person skipped exactly this question already. Do not ask it again: go on with what you have.'
                return await self._ask(tool, what, None, (), view, got, args=args)
            if (tool.name, what) in self.refused:
                return 'no', 'The person said no to exactly this already. Do not try it again: answer from what you have, and say what you could not do.'
            from .agents import blocks
            if blocks(self.scopes, tool.kind):
                # (the same words as /tools/call's and askcat-mcp's: what it needs, and where the person gets it. Kept with the answer, for the page to show)
                from .apptools import needs_scope, refused_scope
                if not any(x['tool'] == tool.name and x['said'] == 'scope' for x in self.said):
                    self.said = [*self.said, {'tool': tool.name, 'what': what[:300], 'said': 'scope', 'needs': needs_scope(tool.kind)}][-30:]
                    self.changed()
                return 'no', refused_scope(tool.kind, tool.name) + ' Say what you would have done.'
            said = self.how(tool)
            if said == 'no':
                return 'no', 'Not done: the person has chosen "Plan only". Put this in the plan instead, as a step.'
            if again := [x for x in new if x in self.not_these]:
                return 'no', f"The person said no to {', '.join(again)} in this answer already. Do not ask for it again: go on without it, or say what you could not do."
            if said == 'go' and not new:
                return 'go', ''
            if inspect.isawaitable(more := also()):
                more = await more
            if isinstance(more, str):
                return 'no', more
            app = (more or {}).get('app') or tool.name
            if view is not None:
                view, again = self.untick_again(app, view)
                if again is not None:
                    return 'no', UNTICKED_ALL.format(rows='; '.join(again[:LEFT_MOST]) + (f' and {len(again) - LEFT_MOST} more' if len(again) > LEFT_MOST else ''))
            return await self._ask(tool, what, more, new, view, got, app, args=args)

    def untick_again(self, app: str, view: dict) -> tuple[dict, list | None]:
        """A change card's view, against the rows unticked earlier in this answer on the same app's cards (matched by row id, then by
        row_key): (the view, None) when none match; (a copy with those rows unticked, None) when some do; (the view, their words) when
        every row does (no card is shown)"""
        was = self.unticked.get(app)
        if not was:
            return view, None
        hit = lambda i, r, t: i in was['ids'] or row_key(r, t) in was['keys']
        items = [(i, t, r) for b in view.get('blocks') or [] for i, t, r in _items(b)]
        matched = [(i, t) for i, t, r in items if hit(i, r, t)]
        if not matched:
            return view, None
        if len(matched) == len(items):
            return view, [' '.join(str(t).split())[:120] for _, t in matched]
        import copy
        view = copy.deepcopy(view)
        for b in view.get('blocks') or []:
            for i, t, r in _items(b):
                if hit(i, r, t) and not r.get('locked'):
                    r['on'] = False  # (corecat's views: a row or node shown unticked; the person can still tick it)
        return view, None

    def _untick(self, app: str, rows: list):
        if rows:
            was = self.unticked.setdefault(app, {'ids': {}, 'keys': {}})
            for i, words, key in rows:
                was['ids'][i], was['keys'][key] = words, words

    async def _ask(self, tool, what: str, also: dict | None = None, new=(), view=None, got=None, app: str = '', args=None, extra=None) -> tuple[str, str]:
        if self.scopes is not None and not self.chat():
            # (asked for with an agent's token, in a temporary chat: only the person, in a browser, settles a card, and no browser has this
            # one (it isn't among the account's chats). Refused at once, rather than waiting a day for nobody)
            self.refused.add((tool.name, what))
            self.said = [*self.said, {'tool': tool.name, 'what': what[:300], 'said': 'no'}][-30:]
            self.changed()
            return 'no', ('(From askcat) This needs the person\'s approval, which is given only in askcat web, and this temporary chat is not there. It was not run. '
                          'Say what you would have done; the person can ask again in a chat that is kept, and approve it in askcat web.')
        began = time.monotonic()
        self._answer = asyncio.get_running_loop().create_future()
        question = tool.kind == QUESTION
        # (`text` and `name`: as corecat's AskBox reads a card; `view`: drawn under the text's first line, and kept here, with the card, for the answer)
        self.card = {'id': secrets.token_hex(8), 'tool': tool.name, 'kind': QUESTION if question else tool.kind if tool.kind in KINDS else 'lasting', 'what': what, 'text': what, 'name': tool.name,
                     'at': int(time.time() * 1000), **({'also': also} if also else {}), **({'view': view} if view is not None else {}), **({'args': args} if _args_fit(args) else {}), **(extra or {})}
        self._values = None
        self.changed()
        seen = None
        try:
            while not self._answer.done():
                left = ASK_LEFT - (time.monotonic() - began)
                if left <= 0:
                    self._answer.set_result(('late', ''))
                    break
                await asyncio.wait([self._answer], timeout=min(LOOK, left))
                now = (self.core.sync_head(self.uid, 'askcat'), self.mode, frozenset(self.allowed), tuple(of(self.core.db, self.uid).values()), self._flag())
                if self._answer.done() or now == seen:
                    continue
                seen = now
                if not self._on():
                    raise asyncio.CancelledError('off')
                if question:  # (no mode answers a question)
                    continue
                if (how := self.how(tool)) == 'no' or (how == 'go' and not new):  # (the mode set to another meanwhile: it has its answer; but for what must be asked about in any)
                    return (how, '') if how == 'go' else ('no', 'Not done: the person has chosen "Plan only". Put this in the plan instead, as a step.')
            say, words = self._answer.result()
            values, self._values = self._values, None  # (the answer goes to the call alone: none of it kept here after (a secret field's, corecat 1.13.0-dev.3))
            left = left_out(view, values) if view is not None and values is not None and not question and say in ('once', 'chat') else []
            self.said = [*self.said, {'tool': tool.name, 'what': ((view or {}).get('summary') or what.split('\n')[0] if question else what)[:300], 'said': say, **({'kind': QUESTION} if question else {}),
                                      **({'left': left[:LEFT_MOST]} if left else {}), **({'boxless': True} if question and self._boxless else {})}][-30:]
        finally:
            self.waited += time.monotonic() - began
            self.card = self._answer = None
            self.changed()
        q, to = ' '.join(self.asked.split()), self.tongue()
        q = q[:300] + ('…' if len(q) > 300 else '')
        if question:
            if say == 'once' and self._on():
                if got is not None:
                    got.update(view=view, answer=values)
                return 'once', ''
            self.refused.add((tool.name, what))
            if self._boxless:  # (the box couldn't draw the form: its Allow came with nothing (task 55, 37))
                self._boxless = False
                return 'no', BOXLESS.get(self.lang(), BOXLESS['en'])
            if to == 'Korean':
                return 'no', ('(askcat이 한 말) 사람이 제때 답하지 않았습니다.' if say == 'late' else '(askcat이 한 말) 사람이 이 질문을 건너뛰었습니다.') + ' 답은 없습니다.' + f'\n\n질문: "{q}"\n가진 것으로 이어 가세요. 꼭 알아야 하면 한 문장으로 물어보세요. 같은 질문을 다시 보내지 마세요.'
            return 'no', (('(From askcat) The person did not answer in time.' if say == 'late' else '(From askcat) The person skipped this question.') + ' There is no answer.'
                          + f'\n\nThe question: "{q}"\nGo on with what you have, in {to}. If you must know, ask in one sentence. Do not send the same question again.')
        if say in ('once', 'chat') and self.how(tool) != 'no' and self._on():
            if view is not None and values is not None:
                self._untick(app or tool.name, left_out(view, values, rows=True))
            if got is not None and view is not None:
                got.update(view=view, answer=values)
            return ('go' if say == 'chat' else 'once'), ''
        self.refused.add((tool.name, what))
        self.not_these.update(new)
        # (the question again, in its own language, and plainly that nothing was run: tried on gemma4:e4b, told otherwise it answered in English, or said that a search had found nothing)
        if to == 'Korean':
            return 'no', (('(askcat이 한 말) 사람이 제때 답하지 않았습니다.' if say == 'late' else '(askcat이 한 말) 사람이 이것을 허용하지 않았습니다.') + ' 실행되지 않았습니다.' + (f' 사람이 한 말: "{words}"' if words else '')
                          + f'\n\n질문: "{q}"\n이제 이 질문에 한국어로 답하세요. 허용하지 않으셔서 하지 않았다고 먼저 밝히고, 위에 있는 것과 이미 아는 것만 말하세요. 이것을 다시 시도하지 마세요.')
        return 'no', (('(From askcat) The person did not answer in time.' if say == 'late' else '(From askcat) The person said no to this.') + ' It was not run.' + (f' They said: "{words}"' if words else '')
                      + f'\n\nThe question: "{q}"\nNow answer it in {to}. Say first that you did not do this, as they did not allow it, then tell only what is above and what you already know. Do not try this again.')

    def failed(self, tool: str, what: str, why: str):
        """A change that ran and failed: its card's entry says so (one allowed for the chat, with no card, gets one), for the page to show the
        tool's error, and the record of what was done (plugin.py's outcome_line) to tell it"""
        why = ' '.join(str(why or '').split())[:300] or 'failed'
        for i in range(len(self.said) - 1, -1, -1):
            x = self.said[i]
            if x.get('tool') == tool and x.get('what') == what[:300] and x.get('said') in ('once', 'chat') and not x.get('failed'):
                self.said = [*self.said[:i], {**x, 'failed': why}, *self.said[i + 1:]]
                break
        else:
            self.said = [*self.said, {'tool': tool, 'what': what[:300], 'said': 'go', 'failed': why}][-30:]
        self.changed()

    def shut(self, tool: str, why: str, app: str):
        """A tool of an app the admin keeps from the account ('admin'), or turned off ('off'): kept with the answer, once, for the page to say"""
        if not any(x['tool'] == tool and x['said'] == why for x in self.said):
            self.said = [*self.said, {'tool': tool, 'what': '', 'said': why, 'app': app}][-30:]
            self.changed()

    def _flag(self):
        r = self.core.db.one('select off from askcat_access where user_id = ?', self.uid)
        return bool(r and r['off'])

    def answer(self, card: str, say: str, words: str = '', answer=None, typed=None) -> bool:
        """The person's word. False: settled already, or no such card. `answer`: {block id: value} to the card's view, checked against the
        view kept with the card (never one the page sends); `typed`: the same in plain text (as_text's numbers: corecat's parse_text), from a
        client that can't draw it. BadAnswer: not one (the card stays). Every list left empty on a change's view: as Don't allow"""
        if not self.card or self.card['id'] != card or self._answer.done() or (say == 'chat' and (self.card['kind'] in ('lasting', QUESTION) or self.each)):
            return False
        view = self.card.get('view')
        if say == 'once' and self.card['kind'] == QUESTION and self.each and answer is None and typed is None and view is not None:
            # (an app's box that can't draw a question's form allows it with nothing: taken as skipped, and the model told why)
            self._boxless, say = True, 'no'
        if say != 'no' and view is not None and (V := views()):
            try:
                values = V.parse_text(view, typed, self.lang()) if isinstance(typed, str) and answer is None else V.answer(view, answer)
            except V.ViewError as e:
                raise BadAnswer(str(e)) from None
            if self.card['kind'] != QUESTION and V.says(view, values) == 'no':
                say = 'no'
            self._values = values
        elif say != 'no' and (answer is not None or typed is not None):
            raise BadAnswer('This card has nothing to fill in: allow it or not.')
        if say == 'chat':
            self.allowed.add(self.card['tool'])
            if self.chat():
                _put(self.core, self.uid, {'k': 'allow', 'id': self.chat(), 'tool': self.card['tool'], 'on': True})
        self._answer.set_result((say, ' '.join(str(words or '').split())[:1000]))
        return True

    def call_off(self):
        """(who asked has signed out: a no)"""
        if self._answer and not self._answer.done():
            self._answer.set_result(('no', ''))


# ---------- one card per answer (next-49, corecat 1.13.0's views.batch): the changes a question from an app's window makes, gathered ----------
# (the person, of the command window: "여러 도구 쓸 때 매번 허락받는 거 불편 … 하이라이트도 하나하나". Each change or lasting call that would be
# asked about is kept with its own card, and the model told it's proposed; as the round ends with no more calls, they're shown as one card,
# and those approved run in order as one batch (one step to undo per app); the model is given what came of each and goes on)
BATCH_MOST = 30   # (changes gathered at most before they're shown)
BATCH_RESULT_MOST = 8000  # (characters of each result the model is given back)
BATCH_SUMMARY = {'en': ('Apply {n} changes', 'Apply this change'), 'ko': ('변경 {n}개 적용', '이 변경 적용')}
BATCH_LABEL = {'en': 'Apply {n} changes', 'ko': '변경 {n}개 적용'}
DECIDED_NOTE = ('\n\nThe card has been answered: nothing is pending any more. Now answer in one or two short sentences, in the person\'s language: '
                'what was done and what was not, from these results only (not that anything waits for approval).')
BATCH_DONE = {'en': 'Applied {k} of {n} changes.', 'ko': '변경 {n}개 중 {k}개를 적용했어요.'}
LIT_LINE = {'en': ('Made 1 change.', 'Made {n} changes.'), 'ko': ('1가지를 바꿨어요.', '{n}가지를 바꿨어요.')}
ANSWER_BATCH = {'en': 'Changes in this answer', 'ko': '이 답의 변경'}


def applied(permits, lang: str) -> dict | None:
    """(next-49) The light changes done at once in this answer, as the page and window show them done, with one Undo:
    {count, steps: the answer's batch's steps (step_of's), text: [each change's words], line: askcat's own line}; None for none"""
    if not permits.lit:
        return None
    from .apptools import step_of
    steps = []
    if permits.batch is not None:
        steps = [x for st in permits.batch.steps(lang) if (x := step_of(st)) is not None]
    n = len(permits.lit)
    one, many = LIT_LINE.get(lang, LIT_LINE['en'])
    items = [{'label': (x.get('label') or {}).get(lang) or (x.get('label') or {}).get('en') or x['tool'],
              'labels': {k: v for k, v in (x.get('label') or {}).items() if k in ('en', 'ko') and isinstance(v, str)} or {lang: x['tool']}, 'kind': x.get('kind') or 'change',
              'summary': x['what'].split('\n')[0][:300], 'count': x.get('count') or 1} for x in permits.lit][:30]
    return {'count': n, 'steps': steps, 'items': items, 'text': [x['summary'] for x in items], 'line': one if n == 1 else many.format(n=n)}


class _BatchTool:
    """What a gathered card is asked as (perm.Permits._ask): a change, of no one tool"""
    name, kind, stays = 'batch', 'change', False


class Gather:
    """One answer's gathered changes. `labels`: {a tool's full name: {lang: its label}}; `named(args)`: the name of what a call's arguments
    touch, if known (quiet's ids); `stepped(step)`: the run told of each step the batch made"""

    def __init__(self, core, user, permits, labels=None, named=lambda a: None, stepped=lambda s: None):
        self.core, self.user, self.permits, self.labels, self.named, self.stepped = core, user, permits, labels or {}, named, stepped
        self.items: list[dict] = []
        self.told: list[str] = []  # (what came of a card shown early (too many for one), for the model with the next note)
        self.line = ''  # (the last card's outcome in the person's words: "Applied 2 of 3 changes.", for an answer with no round left)

    def takes(self, tool, also) -> bool:
        """Gathered: an app's change or lasting tool (not its undo: an asked undo goes to its own card at once)"""
        app = (also or {}).get('app') if isinstance(also, dict) else None
        return tool.kind in ('change', 'lasting') and bool(app) and tool.name.startswith(f'{app}_') and not tool.name.endswith('_undo')

    def _group(self, it) -> str:
        lang = self.permits.lang()
        lab = self.labels.get(it['tool'].name) or {}
        words = lab.get(lang) or lab.get('en') or it['tool'].name
        thing = None
        try:
            thing = self.named(it['args'])
        except Exception:
            thing = None
        return f'{words} · {thing}' if thing else words

    def _view(self, items):
        V = views()
        lang = self.permits.lang()
        many, one = BATCH_SUMMARY.get(lang, BATCH_SUMMARY['en'])
        return V.batch(self._items(items), summary=many.format(n=len(items)) if len(items) > 1 else one)

    def _items(self, items) -> list:
        return [{'text': it['what'], 'view': it['view'], 'group': self._group(it), 'kind': getattr(it['tool'], 'step_kind', None) or ('lasting' if it['tool'].kind == 'lasting' else 'change')} for it in items]

    async def add(self, tool, what: str, args: dict, view, also, key=None) -> str:
        """Kept, and what the model is told now. Past what one card holds: the card so far shown first (its outcome told with this).
        `key`: the call as tools.py knows it, for a failure to be counted against it (tools.failed_calls)"""
        same = next((n for n, x in enumerate(self.items, 1) if x['tool'].name == tool.name and x['what'] == what and x['args'] == args), None)
        if same is not None:  # (next-49: the very same change proposed again (a model retrying): once on the card)
            return f'That is change #{same}, proposed already: it is on the card once. Do not propose it again; go on with the rest of what was asked.'
        it = {'tool': tool, 'what': what, 'args': args, 'view': view, 'also': also if isinstance(also, dict) else {}, 'key': key}
        V = views()
        if self.items:
            try:
                if len(self.items) >= BATCH_MOST:
                    raise V.ViewError('too many')
                self._view([*self.items, it])
            except V.ViewError:
                self.told.append(await self.flush())
        self.items.append(it)
        if tool.kind == 'lasting':  # (pdfcat's look_up_bibtex, check_references: what they find is what the model goes on with: their card now, with what's gathered)
            return await self.flush()
        n = len(self.items)
        earlier = ('\n\n' + '\n\n'.join(self.told)) if self.told else ''
        self.told = []
        return (f'Proposed (#{n}): it goes on one card for all of this answer\'s changes, shown to the person as your calls end; you will be told '
                'what they decided and what came of it before you answer. Go on with the rest of what was asked (more changes too). Write nothing about '
                'the card or approval now (not "proposed", "pending" or "not yet done"): once told the outcome, say it in one or two short sentences.' + earlier)

    async def flush(self) -> str:
        """The card for what's gathered: shown, answered, the approved run in order as one batch. What came of each, for the model"""
        items, self.items = self.items, []
        if not items:
            return ''
        V, lang, p = views(), self.permits.lang(), self.permits
        try:
            view = self._view(items) if len(items) > 1 else None
        except Exception:
            view = None
        if view is None:  # (one change: its own card, as before; not one view even alone: each on its own card)
            out = []
            for n, it in enumerate(items, 1):
                say, why = await p.may(it['tool'], it['what'], lambda it=it: it['also'], view=it['view'], got=(g := {}), args=it['args'])
                p.said = [x for x in p.said if not (x.get('tool') == it['tool'].name and x.get('what') == it['what'][:300] and x.get('said') in ('once', 'chat'))] if say != 'no' else p.said
                out.append(await self._run(n, it, say, g, None) if say != 'no' else f'#{n} {it["tool"].name}: not done. {why}')
            done = len([x for x in out if ': not done.' not in x.split('\n')[0]])
            self.line = BATCH_DONE.get(lang, BATCH_DONE['en']).format(k=done, n=len(items))
            return '\n\n'.join(out) + DECIDED_NOTE
        marks = list(dict.fromkeys(m for it in items for m in (it['also'].get('marks') or [])))
        lasting = any(it['tool'].kind == 'lasting' for it in items)
        apps_ = list(dict.fromkeys(it['also'].get('app') for it in items if it['also'].get('app')))
        also = {'app': apps_[0] if len(apps_) == 1 else 'askcat', **({'marks': marks} if marks else {})}
        got = {}
        what = '\n'.join(f'- {it["what"].splitlines()[0]}' for it in items)
        steps_ = []
        if hasattr(V, 'batch_steps'):  # (corecat 1.13.0's timeline of the card: a step per group or per change with rows of its own)
            with contextlib.suppress(Exception):
                steps_ = V.batch_steps(self._items(items), view)
        async with p._one:
            say, why = await p._ask(_BatchTool, what, also, ('batch',), view, got, also['app'], extra={'batch': True, 'count': len(items), **({'lasting': True} if lasting else {}),
                                                                                                   **({'steps': steps_} if steps_ else {}), **({'applied': a_} if (a_ := applied(p, lang)) else {})})
        p.said = [x for x in p.said if x.get('tool') != _BatchTool.name]  # (each change's own entry instead, below)
        if say == 'no':
            self.line = BATCH_DONE.get(lang, BATCH_DONE['en']).format(k=0, n=len(items))
            p.said = [*p.said, *({'tool': it['tool'].name, 'what': it['what'][:300], 'said': 'no'} for it in items)][-30:]
            p.changed()
            return 'The person approved none of the proposed changes: nothing of them was done. ' + why
        per = V.batch_split(items, got.get('view') or view, got.get('answer') or {}) if got.get('answer') is not None else [None] * len(items)
        out, done = [], 0
        from .apptools import BATCH, step_of
        with (contextlib.nullcontext(p.batch) if p.batch is not None else self.core.tools.batch(self.user, {k: v.format(n=sum(x is not False for x in per)) for k, v in BATCH_LABEL.items()})) as b:
            token = BATCH.set(b)
            try:
                for n, (it, x) in enumerate(zip(items, per), 1):
                    if x is False:
                        out.append(f'#{n} {it["tool"].name}: skipped (the person did not approve it). Not done.')
                        p.said = [*p.said, {'tool': it['tool'].name, 'what': it['what'][:300], 'said': 'no'}][-30:]
                        continue
                    out.append(await self._run(n, it, 'once', {'view': it['view'], 'answer': x} if isinstance(x, dict) else {}, x))
                    done += 1
            finally:
                BATCH.reset(token)
        for st in b.steps(lang):
            if (step := step_of(st)) is not None:
                self.stepped(step)
        p.changed()
        self.line = BATCH_DONE.get(lang, BATCH_DONE['en']).format(k=done, n=len(items))
        return (f'The person answered the card of the proposed changes: {done} of {len(items)} approved and run. What came of each, in order:\n\n'
                + '\n\n'.join(out) + DECIDED_NOTE)

    async def _run(self, n: int, it: dict, say: str, got: dict, x) -> str:
        t, p = it['tool'], self.permits
        p.running = (t.name, t.kind)
        try:
            done = await t.run(None, it['args'], True, got['view'], got['answer']) if got.get('view') is not None and got.get('answer') is not None else await t.run(None, it['args'], True)
        except Exception as e:
            done = f'{t.name} failed: {type(e).__name__}'
        finally:
            p.running = None
        text = str(done)
        from .tools import Failed
        if isinstance(done, Failed):
            p.failed(t.name, it['what'], done.why)
            if it.get('key') is not None and isinstance(getattr(p, 'failed_calls', None), dict):  # (next-49: counted as tools.py counts its own: not run a third time)
                p.failed_calls[it['key']] = (done.why, 2)
        else:
            p.said = [*p.said, {'tool': t.name, 'what': it['what'][:300], 'said': 'once'}][-30:]
        return f'#{n} {t.name}: ' + (text[:BATCH_RESULT_MOST] + ('…' if len(text) > BATCH_RESULT_MOST else ''))


def _put(core, uid: int, body: dict):
    """A change to the account's chats, by the server, as any browser's (corecat's sync_put: apptools.py)"""
    from .apptools import sync_put
    sync_put(core, uid, body)


ARGS_MOST = 64 * 1024  # (a card's `args`, as JSON, at most: a file's whole content (make_file) is not sent with every look at the run)


def _args_fit(args) -> bool:
    if not isinstance(args, dict):
        return False
    try:
        return len(json.dumps(args, ensure_ascii=False, default=str)) <= ARGS_MOST
    except (TypeError, ValueError):
        return False
