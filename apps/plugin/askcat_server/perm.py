"""How far a model may act by itself while it answers (the permission modes), and the person's word for what it may not.

Each tool is of a kind: `read` (it only looks), `change`, or `lasting` (it can't be undone; so is one that doesn't say). The chat's mode says what becomes of each kind: it goes by itself, the person is
asked first, or it isn't done. A `change` that says it touches only the chat's own workspace and can be undone (`stays`) goes by itself where reading does: an app's tool that says nothing
of it is asked about, as any change. Ruled here, on the server, as the tool is about to run, by the mode as it is then: the page only says what the person chose, and the model is only told what came of it.
Nothing in a page it reads, or in what it writes, has a way in here.

Asked, the answer waits (`may`), between two rounds with the model, so it holds no turn at it; for as long as a day. What's asked is a card with exactly what would be done, shown in every browser of the
account; the first word given settles it. Gone with the answer: stopped, its chat deleted, its question edited, the browser that asked signed out."""
import asyncio
import inspect
import secrets
import time

KINDS = ('read', 'change', 'lasting')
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

PLAN = ('The person has chosen "Plan only" for this chat: what you need to look up for the plan, look up now, before you write it: looking up is not a step of it. Change nothing, and do not say that anything was done. Answer with a plan: numbered steps, each saying exactly what '
        'you would do, then what you are not sure of. The person reads it and says whether to go ahead.')


def plan_told(asked: str) -> str:
    """Before a chat, in Plan only"""
    from .tools import tongue
    to = tongue(asked)
    return PLAN + f' Write it in {to}.' + (' 계획은 한국어로 쓰세요.' if to == 'Korean' else '')


def ruling(mode, kind, most=None, stays=False) -> str:
    """go, ask or no: the chat's mode or the admin's furthest, whichever is stricter. `stays`: of a change only, and only said as True"""
    kind = 'stays' if kind == 'change' and stays is True else kind if kind in KINDS else 'lasting'
    return max(((RULES.get(m) or RULES['ask'])[kind] for m in (mode, most or 'all')), key=STRICTER.index)


def of(db, uid: int) -> dict:
    """The account's: its new chats' mode, and the furthest it may go"""
    r = db.one('select mode, most from askcat_modes where user_id = ?', uid)
    return {'mode': (r and r['mode']) or DEFAULT, 'most': (r and r['most']) or 'all'}


def keep(db, uid: int, **what):
    for f, v in what.items():
        assert f in ('mode', 'most')
        db.run(f'insert into askcat_modes (user_id, {f}) values (?, ?) on conflict (user_id) do update set {f} = excluded.{f}', uid, v)


class Permits:
    """One answer's: what its tools may do, and what the person has been asked. On the loop the answer is on"""

    def __init__(self, core, uid: int, mode: str, allowed=(), chat=lambda: None, wanted=lambda: True, changed=lambda: None, session: str = '', asked: str = ''):
        self.core, self.uid, self.mode, self.chat, self.wanted, self.changed, self.session, self.asked = core, uid, mode, chat, wanted, changed, session, asked
        self.allowed = set(allowed)   # (tools allowed for the whole chat: of one the server has no record of)
        self.since = core.sync_head(uid, 'askcat')
        self.card, self._answer, self.waited = None, None, 0.0
        self.said: list[dict] = []    # (what was asked and answered, in short: kept with the answer)
        self.refused: set = set()
        self.not_these: set = set()   # (of what must be asked about each time, what the person said no to: not asked again in this answer)
        self._one = asyncio.Lock()    # (a card at a time)
        self.scopes = None            # (asked for with an agent's token: what it may do (agents.py); None: a browser)
        self.each = False             # (asked each time, whatever is allowed for the chat: a question from another app (ask.py), never by itself)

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
        said = ruling(self.mode_now(), kind, of(self.core.db, self.uid)['most'], getattr(tool, 'stays', False))
        if said == 'ask' and kind != 'lasting' and not self.each:
            rec = self._record()
            if tool.name in (set(rec.get('allowed') or []) if rec else self.allowed):
                return 'go'
        return said

    def _on(self) -> bool:
        off = self.core.db.one('select off from askcat_access where user_id = ?', self.uid)
        return not (off and off['off']) and bool(self.core.db.one('select 1 x from users where id = ?', self.uid)) and self.wanted()

    # ---------- asked ----------
    async def may(self, tool, what: str, also=lambda: None, new=()) -> tuple[str, str]:
        """('go', ''): it runs; ('once', ''): by the person's word, for exactly this; ('no', what the model is told). `new`: what's in it that the person has never allowed, and must, whatever the mode lets go by
        itself and whatever is allowed for the chat (a mode that says no still says no)"""
        async with self._one:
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
            return await self._ask(tool, what, more, new)

    async def _ask(self, tool, what: str, also: dict | None = None, new=()) -> tuple[str, str]:
        began = time.monotonic()
        self._answer = asyncio.get_running_loop().create_future()
        self.card = {'id': secrets.token_hex(8), 'tool': tool.name, 'kind': tool.kind if tool.kind in KINDS else 'lasting', 'what': what, 'at': int(time.time() * 1000), **({'also': also} if also else {})}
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
                if (how := self.how(tool)) == 'no' or (how == 'go' and not new):  # (the mode set to another meanwhile: it has its answer; but for what must be asked about in any)
                    return (how, '') if how == 'go' else ('no', 'Not done: the person has chosen "Plan only". Put this in the plan instead, as a step.')
            say, words = self._answer.result()
            self.said = [*self.said, {'tool': tool.name, 'what': what[:300], 'said': say}][-30:]
        finally:
            self.waited += time.monotonic() - began
            self.card = self._answer = None
            self.changed()
        if say in ('once', 'chat') and self.how(tool) != 'no' and self._on():
            return ('go' if say == 'chat' else 'once'), ''
        self.refused.add((tool.name, what))
        self.not_these.update(new)
        # (the question again, in its own language, and plainly that nothing was run: tried on gemma4:e4b, told otherwise it answered in English, or said that a search had found nothing)
        from .tools import tongue
        q, to = ' '.join(self.asked.split()), tongue(self.asked)
        q = q[:300] + ('…' if len(q) > 300 else '')
        if to == 'Korean':
            return 'no', (('(askcat이 한 말) 사람이 제때 답하지 않았습니다.' if say == 'late' else '(askcat이 한 말) 사람이 이것을 허용하지 않았습니다.') + ' 실행되지 않았습니다.' + (f' 사람이 한 말: "{words}"' if words else '')
                          + f'\n\n질문: "{q}"\n이제 이 질문에 한국어로 답하세요. 허용하지 않으셔서 하지 않았다고 먼저 밝히고, 위에 있는 것과 이미 아는 것만 말하세요. 이것을 다시 시도하지 마세요.')
        return 'no', (('(From askcat) The person did not answer in time.' if say == 'late' else '(From askcat) The person said no to this.') + ' It was not run.' + (f' They said: "{words}"' if words else '')
                      + f'\n\nThe question: "{q}"\nNow answer it in {to}. Say first that you did not do this, as they did not allow it, then tell only what is above and what you already know. Do not try this again.')

    def shut(self, tool: str, why: str, app: str):
        """A tool of an app the admin keeps from the account ('admin'), or turned off ('off'): kept with the answer, once, for the page to say"""
        if not any(x['tool'] == tool and x['said'] == why for x in self.said):
            self.said = [*self.said, {'tool': tool, 'what': '', 'said': why, 'app': app}][-30:]
            self.changed()

    def _flag(self):
        r = self.core.db.one('select off from askcat_access where user_id = ?', self.uid)
        return bool(r and r['off'])

    def answer(self, card: str, say: str, words: str = '') -> bool:
        """The person's word. False: settled already, or no such card"""
        if not self.card or self.card['id'] != card or self._answer.done() or (say == 'chat' and (self.card['kind'] == 'lasting' or self.each)):
            return False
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


def _put(core, uid: int, body: dict):
    """A change to the account's chats, by the server, as any browser's (corecat's sync_put: apptools.py)"""
    from .apptools import sync_put
    sync_put(core, uid, body)
