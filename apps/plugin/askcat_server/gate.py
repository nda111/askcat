"""Whose turn it is at the server's own models, when several ask at once: one place all of it goes through, a lane for each model (Ollama
runs one request of a model at a time and keeps the rest waiting, unseen; sd-server draws one picture at a time). Others' models (a
person's keys) aren't in it.

- People take turns, an answer each: a lane goes in rounds. A request is in the round after its account's last one there, and never in one
  that's over, so whoever asks for the first time waits for one answer of each account at most, however many any of them asked for.
  Within a round, in the order they came; within an account, in the order it asked.
- The small jobs (names, suggestions, milestones) come after all of that: they begin only with nobody answered or waiting, and one on its
  way is told to give way as soon as somebody asks (GaveWay: light.py does it again after). Nobody waits for a job.
- Embeddings asked in batches (another app's index, through the bus's `embed`; /v1/embeddings) go `low`: one begins only with nobody's
  answer waiting or being given, in any lane (a batch begun is let finish), so a chat that comes goes before the next batch.
- A place is always given back: it's held by an `async with`, so an answer that ends, fails, hangs past its time, or is stopped lets go.

All of it on the server's one event loop; nothing here is kept: a server started again has nobody waiting."""
import asyncio
import contextlib

MOST = 10  # (waiting or being answered, for one account, over all the lanes: past that, refused)


class GaveWay(Exception):
    """A small job stopped, or not begun, as somebody's being answered"""


class Full(Exception):
    pass


class _Ticket:
    def __init__(self, uid, session, moved, low=False):
        self.uid, self.session, self.moved, self.low = uid, session, moved, low
        self.round, self.begun, self.told = 0, False, None
        self.task, self.ready = asyncio.current_task(), asyncio.get_running_loop().create_future()


class _Lane:
    def __init__(self):
        self.running: list[_Ticket] = []
        self.waiting: list[_Ticket] = []  # (as they came)
        self.round = 0  # (of the last one begun)
        self.had: dict = {}  # (account -> the round of its last one begun)

    def order(self) -> list[_Ticket]:
        """Those waiting, as they'll be answered if nobody else comes. (An account's rounds are counted anew each time: one of its own that
        went away lets its next ones up)"""
        n: dict = {}
        for t in self.waiting:
            n[t.uid] = max(self.round, n.get(t.uid, self.had.get(t.uid, -1)) + 1) if t.uid not in n else n[t.uid] + 1
            t.round = n[t.uid]
        return sorted(self.waiting, key=lambda t: t.round)  # (a stable sort: the order they came)


class Gate:
    def __init__(self, at_once=lambda lane: 1):
        self.at_once = at_once  # (how many a lane answers at the same time)
        self.lanes: dict[str, _Lane] = {}
        self.loop = None
        self._jobs: set[asyncio.Event] = set()

    # ---------- people ----------
    def held(self, uid) -> int:
        return sum(t.uid == uid for lane in self.lanes.values() for t in [*lane.running, *lane.waiting])

    def people(self) -> int:
        """Those not `low` being answered or waiting to be, in all the lanes"""
        return sum(not t.low for lane in self.lanes.values() for t in [*lane.running, *lane.waiting])

    def busy(self) -> bool:
        """Somebody's being answered, or waits to be"""
        return any(lane.running or lane.waiting for lane in self.lanes.values())

    @contextlib.asynccontextmanager
    async def turn(self, name: str, uid, moved=None, session: str = '', low: bool = False):
        """Held while a model answers. `moved`: told what's ahead each time it changes, {'people': accounts, 'mine': the account's own}, and
        None once it's this one's turn. `low`: a batch of embeddings, after everybody's answers (above)"""
        if self.held(uid) >= MOST:
            raise Full
        self.loop = asyncio.get_running_loop()
        lane, t = self.lanes.setdefault(name, _Lane()), _Ticket(uid, session, moved, low)
        lane.waiting.append(t)
        for j in self._jobs:
            j.set()
        try:
            self._go(lane)
            await t.ready
            yield
        finally:
            for where in (lane.running, lane.waiting):
                if t in where:
                    where.remove(t)
            if not lane.running and not lane.waiting:  # (nobody: everyone's turns are even again)
                self.lanes.pop(name, None)
            for other in list(self.lanes.values()):  # (this one gone: a low one elsewhere may begin now)
                self._go(other)

    def _go(self, lane: _Lane):
        most = max(1, self.at_once(next((n for n, x in self.lanes.items() if x is lane), '')))
        while lane.waiting and len(lane.running) < most:
            people = self.people()
            t = next((x for x in lane.order() if not x.low or not people), None)
            if t is None:  # (only low ones wait here, and somebody's answer goes on or waits)
                break
            lane.waiting.remove(t)
            lane.running.append(t)
            lane.round = lane.had[t.uid] = t.round
            if t.moved and t.told is not None:
                t.told = None
                t.moved(None)
            if not t.ready.done():
                t.ready.set_result(None)
        before = list(lane.running)
        for t in lane.order():
            ahead = {'people': len({x.uid for x in before} - {t.uid}), 'mine': sum(x.uid == t.uid for x in before)}
            before.append(t)
            if t.moved and ahead != t.told:
                t.told = ahead
                t.moved(ahead)

    def drop(self, uid=None, session: str = '', running: bool = False):
        """Those of an account, or of a sign-in, that wait (`running`: those being answered too), called off. From any thread"""
        def go():
            for lane in list(self.lanes.values()):
                for t in [*lane.waiting, *(lane.running if running else [])]:
                    if (uid is not None and t.uid == uid) or (session and t.session == session):
                        t.task.cancel('off')
        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(go)

    # ---------- the small jobs ----------
    async def job(self, work):
        """What a small job asks a model (a coroutine), with nobody being answered: else, or as soon as somebody is, GaveWay"""
        if self.busy():
            work.close()
            raise GaveWay
        stop, asked = asyncio.Event(), asyncio.ensure_future(work)
        self._jobs.add(stop)
        told = asyncio.ensure_future(stop.wait())
        try:
            await asyncio.wait([asked, told], return_when=asyncio.FIRST_COMPLETED)
            if not asked.done():
                raise GaveWay
            return asked.result()
        finally:
            self._jobs.discard(stop)
            for x in (asked, told):
                if not x.done():
                    x.cancel()
            await asyncio.gather(asked, told, return_exceptions=True)


async def alive(it, quiet: float, late):
    """What comes of `it`, and an end to it if nothing comes for `quiet` seconds (`late()`: the error then): a place is never held for good"""
    try:
        while True:
            try:
                x = await asyncio.wait_for(it.__anext__(), quiet)
            except StopAsyncIteration:
                return
            except asyncio.TimeoutError:
                raise late() from None
            yield x
    finally:
        await it.aclose()
