"""The same model on several servers, used together: a group (1.0.0-dev.30).

Two or more providers of the same kind that serve the same models (gemma4:e4b on two computers' Ollama, say) can be put in a group: the admin's of the server's own
sources, for everyone; a person's of their own providers, for them alone. A group is named as a provider is, and its models are `<group>/<model>`: those all its
members have. Each request goes to the member with the fewest requests under way; for the same chat, the one that answered it last, when it's no busier than the
others (Ollama then has the model and the chat's start loaded already). A member that doesn't answer (it can't be reached, it refuses, or it doesn't begin its answer
in time) is left out for a while, and the request goes to the next. Once a member has begun to answer, the request is never sent again: an answer that breaks off
ends with its error, never doubled. Which member answered is told (`Group.by`), and kept with the answer.

Nothing of it is kept but the groups themselves: what's under way and who is left out is in memory, and a server started again begins with everyone."""
import asyncio
import collections
import json
import random
import time
from typing import Callable

from .providers.base import ProviderError

SCHEMA = '''
alter table askcat_sources add column kind text; -- (how it's asked: ollama, or openai (an OpenAI-compatible server). null: as before, Ollama only for the one named ollama)
create table if not exists askcat_groups (
  id integer primary key, user_id integer references users(id) on delete cascade, -- (null: the server's own, for everyone)
  name text not null, members text not null, -- (a JSON list of the providers', or the sources', names)
  created_at real not null);
'''

SKIP = 60.0     # (seconds a member that didn't answer is left out)
FIRST = 120.0   # (seconds a member has to begin its answer, once asked: a model loaded from the disk, a long prompt read)
SERVER = 0      # (the scope of the server's own groups; a person's are their account's number)
NOT_AGAIN = {400, 413, 422}  # (the request's own fault: another member would refuse it too)

_flight: collections.Counter = collections.Counter()   # ((scope, member): requests under way through a group)
_skip: dict[tuple, tuple[float, float, str]] = {}      # ((scope, member): (until, as monotonic; until, as time; why))
_picked: dict[tuple, float] = {}                       # ((scope, member): when it was last given a request)
_answered: dict[tuple, float] = {}                     # ((scope, member): when it last began an answer)
_last: collections.OrderedDict = collections.OrderedDict()  # ((scope, group, chat): the member that answered it last)
LAST_MOST = 5000


def rows(db, uid: int | None) -> list:
    """The groups of an account (None: the server's own)"""
    return db.q('select * from askcat_groups where user_id is ? order by name', uid)


def find(db, uid: int | None, name: str):
    """A group by name: the account's own (when `uid`), else the server's"""
    if uid is not None:
        r = db.one('select * from askcat_groups where user_id = ? and name = ?', uid, name)
        if r:
            return r
    return db.one('select * from askcat_groups where user_id is null and name = ?', name)


def members_of(row) -> list[str]:
    try:
        got = json.loads(row['members'])
    except (TypeError, ValueError):
        return []
    return [x for x in got if isinstance(x, str)] if isinstance(got, list) else []


def skipped(scope: int, member: str) -> tuple[float, str] | None:
    """(until, as time, why) while a member is left out"""
    s = _skip.get((scope, member))
    if s and s[0] > time.monotonic():
        return s[1], s[2]
    return None


def skip(scope: int, member: str, why: str):
    _skip[(scope, member)] = (time.monotonic() + SKIP, time.time() + SKIP, why)


def state(scope: int, members: list[str], load: Callable[[str], int] = lambda m: 0) -> list[dict]:
    """Each member as it is now: answering (or left out till when, and why), its requests under way, when it last answered"""
    out = []
    for m in members:
        s = skipped(scope, m)
        out.append({'name': m, 'state': 'skipped' if s else 'answering', **({'until': round(s[0]), 'why': s[1]} if s else {}),
                    'busy': _flight[(scope, m)] + load(m), **({'answered': round(_answered[(scope, m)])} if (scope, m) in _answered else {})})
    return out


def forget(scope: int, members: list[str] | None = None):
    """A group changed or gone: its members' marks, as far as they're only its own (what's under way ends by itself)"""
    for k in [k for k in _skip if k[0] == scope and (members is None or k[1] in members)]:
        _skip.pop(k, None)


class _Clients:
    """The members' clients, closed together (as a provider's one is)"""

    def __init__(self):
        self.all = []

    async def aclose(self):
        for c in self.all:
            try:
                await c.aclose()
            except Exception:
                pass
        self.all = []


def _begun(c: dict) -> bool:
    """A piece of the answer itself: words, reasoning, a tool's call, its end or its use. (The first piece, with the role only, isn't)"""
    if c.get('usage'):
        return True
    for ch in c.get('choices') or []:
        d = ch.get('delta') or {}
        if d.get('content') or d.get('reasoning_content') or d.get('tool_calls') or ch.get('finish_reason') or d.get('askcat_placed'):
            return True
    return False


class Group:
    """A group as a provider: `members` {name: what makes its provider}, in the group's order. `load(member)`: requests to it that didn't come through the group
    (the server's own lanes). `chat`: the chat it's for, to keep it where it was"""

    def __init__(self, name: str, scope: int, kind: str, members: dict[str, Callable], load: Callable[[str], int] = lambda m: 0, chat: str | None = None):
        self.label, self.scope, self.kind, self.members, self.load, self.chat = name, scope, kind, members, load, chat
        self.client, self.limits, self.by = _Clients(), {}, None

    def busy(self, m: str) -> int:
        return _flight[(self.scope, m)] + self.load(m)

    def order(self) -> list[str]:
        """Who's asked first: those answering, fewest under way first (the chat's last one first among the fewest; else the one given a request longest ago);
        then those left out, soonest back first, only if nobody else answers"""
        names = list(self.members)
        on = [m for m in names if not skipped(self.scope, m)]
        off = sorted((m for m in names if skipped(self.scope, m)), key=lambda m: _skip[(self.scope, m)][0])
        last = _last.get((self.scope, self.label, self.chat)) if self.chat else None
        least = min((self.busy(m) for m in on), default=0)
        jitter = {m: random.random() for m in on}
        on.sort(key=lambda m: (self.busy(m), 0 if m == last and self.busy(m) <= least else 1, _picked.get((self.scope, m), 0), jitter[m]))
        return on + off

    async def models(self) -> list[dict]:
        """What all of its members that answer have"""
        got = []
        for make in self.members.values():
            p = make()
            self.client.all.append(p.client)
            try:
                got.append(await p.models())
            except ProviderError:
                continue
        if not got:
            raise ProviderError(502, f'none of {self.label} answered', 'unreachable')
        common = set.intersection(*({m['id'] for m in x} for x in got))
        return [m for m in got[0] if m['id'] in common]

    async def stream(self, req: dict):
        last_error = None
        for m in self.order():
            key = (self.scope, m)
            p = self.members[m]()
            self.client.all.append(p.client)
            _flight[key] += 1
            _picked[key] = time.monotonic()
            it, begun, held = p.stream(dict(req)), False, []
            try:
                try:
                    while not begun:
                        try:
                            c = await asyncio.wait_for(it.__anext__(), FIRST)
                        except StopAsyncIteration:
                            raise ProviderError(502, f'{m} ended without an answer') from None
                        except asyncio.TimeoutError:
                            raise ProviderError(504, f'{m} did not begin to answer in {int(FIRST)} s', 'timeout') from None
                        held.append(c)
                        begun = _begun(c)
                except ProviderError as e:
                    if e.status in NOT_AGAIN or e.kind == 'context_length_exceeded':
                        raise
                    skip(self.scope, m, e.kind if e.kind in ('unreachable', 'timeout', 'no_room', 'key', 'rate_limit') else 'failed')
                    last_error = e
                    continue
                # (begun: from here on it's this member's answer, whatever comes)
                self.by, self.limits = m, p.limits
                _answered[key] = time.time()
                _skip.pop(key, None)
                if self.chat:
                    _last[(self.scope, self.label, self.chat)] = m
                    _last.move_to_end((self.scope, self.label, self.chat))
                    while len(_last) > LAST_MOST:
                        _last.popitem(last=False)
                for c in held:
                    yield c
                try:
                    async for c in it:
                        yield c
                except ProviderError as e:
                    if e.kind == 'unreachable' or e.status == 502:
                        skip(self.scope, m, 'broke')
                    raise
                return
            finally:
                _flight[key] -= 1
                if _flight[key] <= 0:
                    del _flight[key]
                await it.aclose()
        if last_error is None:
            raise ProviderError(502, f'{self.label} has no member to ask', 'unreachable')
        raise ProviderError(last_error.status if last_error.status != 504 else 502, f'none of {self.label} answered: {last_error.message}', 'unreachable')
