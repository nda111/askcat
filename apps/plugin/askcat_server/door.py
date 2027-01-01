"""What an agent's token may do at askcat's part of the server (/api/askcat/...), looked at before anything of the server's answers it: its
own questions and answers, its own chats, the apps' tools its scopes allow; never what a chat may do by itself (its mode, the tools allowed
in it), nor deleting for good, nor corecat's own per-app routes for files, shares and links, nor the other apps' pages' /_ask.

corecat keeps each change of the sync as the client sent it, without who sent it (a change's `device` is the client's own word), so perm.py
can't tell a token's change from a browser's once it's kept. So it's looked at here, at the door:
- a token's request other than reading goes only to the routes it needs (ALLOWED: what askcat's terminal launcher, askcat-mcp and the
  harnesses' OpenAI-compatible endpoint use, and the chat flow's own); reading (GET) anywhere but /_ask;
- its sync changes, only of the kinds it needs (KINDS: chat, place, turn, trash), read as strict JSON, none saying what a chat may do
  (mode, allowed); a trash only as of now (TRASH_SKEW); in a chat of the person's only a turn of its own added; in one a token made
  (askcat_agent_chats), as it will, but placed only at the top or in a group a token made;
- read as corecat reads the request (the first Authorization, the first Content-Encoding); a request with a token and two of either refused;
- when the door can't tell (the database not answering), a request with a token is refused, never let by.
A browser's requests pass untouched. (Wrapped around the server as Starlette puts it together, as corecat's site.py does: never replacing
anything of corecat's. Put in as corecat gives askcat the server, before it first answers: plugin.py's App)"""
import asyncio
import json
import math
import re
import time
import zlib

from corecat import auth
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

try:
    from corecat.limits import MAX_SYNC_OPS as MOST  # (corecat's own most for a POST /sync/ops)
except ImportError:
    MOST = 16 * 1024 * 1024

PREFIX = '/api/askcat'
OPS = '/api/askcat/sync/ops'
REFUSED = "an agent's token can't change what a chat may do by itself (its mode, the tools allowed in it): the person sets that in askcat web"
GONE = "an agent's token can't delete a chat or its turns for good: put it in the trash instead, or delete it in askcat web"
NOT_HERE = "not with an agent's token: this is for the person's browser"
LATE = "an agent's token puts a chat in the trash as of now: `at` is the time it's sent, in milliseconds"
KIND = "an agent's token sends only chat, place, turn and trash changes, each as {id, body: {k, ...}}"
THEIRS = "an agent's token can't change a chat or group of the person's (rename, move, trash, its workspace, MCP servers, skills or model), nor put its own chat in one: it may add a turn"
KINDS = ('chat', 'place', 'turn', 'trash')
OVER = "an agent's token can't write over a turn of a chat it didn't make: add a turn of its own instead"
READ_SECONDS = 30.0  # (a token's changes, read whole within this)
AT_ONCE = 8          # (tokens' changes being read at once, on the whole server; one at a time for each account)
WAIT = 10.0          # (seconds a token's changes wait for their turn to be read)
TRASH_SKEW = 600.0   # (seconds a token's trash may be from the server's time)
SCHEMA = """
create table if not exists askcat_agent_chats ( -- (chats an agent's token made: it may write over their turns, as askcat ask does)
  user_id integer not null references users(id) on delete cascade,
  chat text not null, at real not null,
  primary key (user_id, chat));
"""
# (what a token may send, other than reading: by method, the path after /api/askcat)
ALLOWED = [
    ('POST', r'/sync/ops'),
    ('POST', r'/chat'), ('POST', r'/chat/[^/]+/(stop|keep|forget)'),
    ('POST', r'/v1/(chat/completions|responses|embeddings)'),
    ('POST', r'/tools/call'),
    ('PUT', r'/terminal/[^/]+'), ('DELETE', r'/terminal/[^/]+'),
    ('POST', r'/images'), ('POST', r'/images/[^/]+/stop'),
    ('POST', r'/files/(made|drop|held|settle)'),
    ('POST', r'/temp/(hold|release|end)'),
    ('POST', r'/kept'), ('POST', r'/milestone'),
    ('POST', r'/chatgpt/resume'),
    ('POST', r'/device'), ('POST', r'/device/token'),
]
ALLOWED_RE = [(m, re.compile(p + r'\Z')) for m, p in ALLOWED]
READING = ('GET', 'HEAD', 'OPTIONS')
_reading: dict = {'sem': None, 'of': {}}  # (the whole server's; each account's: [its own, how many use it])


def loosens(body) -> bool:
    """Would this change say what a chat may do by itself (perm.py's, read from the chats: trash.chats_of)?"""
    return isinstance(body, dict) and (body.get('k') == 'allow' or 'mode' in body or 'allowed' in body)


def destroys(body) -> bool:
    """Would this change delete for good (a chat, a chat's turns)? The trash (k: trash) can be undone, and is let by"""
    return isinstance(body, dict) and body.get('k') in ('del', 'cut')


def late(body, now_ms: float) -> bool:
    """A trash said to be from another time than now (the hourly emptying goes by the server's own time, trash.py; the pages by this)"""
    if not isinstance(body, dict) or body.get('k') != 'trash' or not body.get('at'):
        return False
    at = body['at']
    return not isinstance(at, (int, float)) or isinstance(at, bool) or abs(at - now_ms) > TRASH_SKEW * 1000


def _bodies(data) -> list | None:
    """The changes' bodies; None: not changes as a browser sends them (each {id, body: {k, ...}})"""
    ops = data.get('ops') if isinstance(data, dict) else None
    if not isinstance(ops, list) or not all(isinstance(o, dict) and isinstance(o.get('body'), dict) for o in ops):
        return None
    return [o['body'] for o in ops]


def strict(text):
    """JSON as a browser's JSON.parse reads it: NaN and Infinity aren't, nor a number too big to be one but infinity, as 1e400 (corecat
    would hand them on as NaN and Infinity, which no browser reads)"""
    def no(c):
        raise ValueError(f'{c} is not JSON')

    def number(x):
        if not math.isfinite(f := float(x)):
            raise ValueError(f'{x[:20]} is too big')
        return f
    return json.loads(text, parse_constant=no, parse_float=number)


def refused(data, now_ms: float | None = None) -> str | None:
    """Why a token's POST /sync/ops is refused, or None: it may pass as far as the changes tell by themselves (`overwrites` for the rest).
    Only the kinds a token needs (KINDS), never saying what a chat may do, a trash only as of now"""
    now_ms = time.time() * 1000 if now_ms is None else now_ms
    bodies = _bodies(data)
    if bodies is None:
        return KIND
    for b in bodies:
        if loosens(b):
            return REFUSED
        if destroys(b):
            return GONE
        if b.get('k') not in KINDS:
            return KIND
        if late(b, now_ms):
            return LATE
    return None


def overwrites(db, uid: int, data) -> str | None:
    """Why a token's changes are refused, by the account's chats as they are. In a chat a token made (askcat_agent_chats; as askcat ask
    does): chat, turn and trash as it will, and placed at the top or in a group a token made. In the person's: a turn of its own added;
    nothing else (not renamed, moved, put in the trash, given a workspace, MCP servers, skills or a model, nor a turn written over). None: they may pass, and the chats they
    make are noted as a token's. (In a thread: it reads the account's chats)"""
    bodies = [b for b in _bodies(data) or [] if b.get('k') in ('chat', 'place', 'turn', 'trash')]
    if not bodies:
        return None
    from . import trash
    chats = trash.chats_of(db, uid)
    made = {r['chat'] for r in db.q('select chat from askcat_agent_chats where user_id = ?', uid)}
    new = set()
    for b in bodies:
        k = b['k']
        cid = b.get('chat') if k == 'turn' else b.get('id')
        if not isinstance(cid, str):
            return KIND
        mine = cid in made or cid in new
        if k == 'place' and b.get('parent') is not None and not (isinstance(b['parent'], str) and (b['parent'] in made or b['parent'] in new)):
            return THEIRS  # (its own chat at the top, or in a group of its own: never into the person's)
        if mine or cid not in chats:
            if k == 'chat' and not mine:
                if len(cid) > 200:
                    return KIND
                new.add(cid)
            continue
        if k != 'turn':  # (the person's chat, or group: not the token's to change, nor to put in the trash)
            return THEIRS
        turn = b.get('turn')
        if not isinstance(turn, dict) or any(t.get('id') == turn.get('id') for t in chats[cid].get('turns') or []):
            return OVER
    for cid in new:
        db.run('insert or ignore into askcat_agent_chats (user_id, chat, at) values (?, ?, ?)', uid, cid, time.time())
    return None


def tidy(db):
    """Notes of chats a token made that aren't there any more (deleted: one made again under its id is the person's)"""
    from . import trash
    for u in db.q('select distinct user_id from askcat_agent_chats'):
        try:
            have = trash.chats_of(db, u['user_id'], sure=True)
        except trash.Unreadable:
            continue
        for r in db.q('select chat from askcat_agent_chats where user_id = ? and at < ?', u['user_id'], time.time() - 3600):
            if r['chat'] not in have:
                db.run('delete from askcat_agent_chats where user_id = ? and chat = ?', u['user_id'], r['chat'])


def plain_path(path: str) -> str:
    """The path as the routes are matched (several / as one, none at the end)"""
    return re.sub(r'/{2,}', '/', path or '').rstrip('/') or '/'


def ours(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + '/')


def may(method: str, path: str) -> bool:
    """May an agent's token send this, by its method and its (plain) path?"""
    if not ours(path):
        return True
    rest = path[len(PREFIX):]
    if rest == '/_ask' or rest.startswith('/_ask/'):  # (the other apps' pages asking askcat: never a token's)
        return False
    if method in READING:
        return True
    return any(m == method and p.match(rest) for m, p in ALLOWED_RE)


def _agent(core, token: str, cli: str) -> int | bool | None:
    """An agent's token: its account's number; another, or none: False. None: it can't be told"""
    try:
        row = core.db.one('select client, user_id from sessions where token = ?', auth.token_hash(token))
    except Exception:
        return None
    return row['user_id'] if row and (row['client'] or '').startswith(cli) and row['user_id'] is not None else False


async def _turn(uid: int):
    """Waits for this account's turn to have its changes read (one at a time for each, AT_ONCE on the whole server). Its way out, or None: none came in time"""
    if _reading['sem'] is None:
        _reading['sem'] = asyncio.Semaphore(AT_ONCE)
    mine = _reading['of'].setdefault(uid, [asyncio.Semaphore(1), 0])
    mine[1] += 1
    held = []

    def out():
        for s in reversed(held):
            s.release()
        held.clear()
        mine[1] -= 1
        if mine[1] <= 0 and _reading['of'].get(uid) is mine:
            del _reading['of'][uid]
    try:
        until = time.monotonic() + WAIT
        for s in (mine[0], _reading['sem']):
            await asyncio.wait_for(s.acquire(), max(0.0, until - time.monotonic()))
            held.append(s)
    except (TimeoutError, asyncio.CancelledError) as e:
        out()
        if isinstance(e, asyncio.CancelledError):
            raise
        return None
    return out


async def _answer(send, status: int, detail: str):
    data = json.dumps({'detail': detail}).encode()
    await send({'type': 'http.response.start', 'status': status, 'headers': [(b'content-type', b'application/json'), (b'content-length', str(len(data)).encode())]})
    await send({'type': 'http.response.body', 'body': data})


def install(core, cli: str):
    """Once, as corecat gives askcat the server (before the server first answers)"""
    app = getattr(core, 'app', None)
    if app is None or getattr(app.state, 'askcat_door', False):
        return
    app.state.askcat_door = True
    inner = app.build_middleware_stack

    def stack():
        server = inner()

        async def door(scope, receive, send):
            if scope.get('type') != 'http' or not ours(plain_path(scope.get('path', ''))):
                return await server(scope, receive, send)
            raw = scope.get('headers') or []
            auths = [v for k, v in raw if k.lower() == b'authorization']
            codings = [v for k, v in raw if k.lower() == b'content-encoding']
            request = Request(scope)
            token = core.bearer(request)  # (as corecat reads it: the first)
            if not token and not any(v[:7].lower() == b'bearer ' for v in auths):
                return await server(scope, receive, send)
            if len(auths) > 1 or len(codings) > 1:
                return await _answer(send, 400, 'one Authorization and at most one Content-Encoding, please')
            who = _agent(core, token or '', cli)
            if who is None:
                return await _answer(send, 503, "the server can't tell what this token may do just now: try again")
            if who is False:
                return await server(scope, receive, send)
            method, path = scope.get('method', ''), plain_path(scope.get('path', ''))
            if not may(method, path):
                return await _answer(send, 403, NOT_HERE)
            if method != 'POST' or path != OPS:
                return await server(scope, receive, send)
            # (the changes read whole, looked at, and given on as they came: corecat reads them as ever)
            if not (done := await _turn(who)):
                return await _answer(send, 429, 'too many changes being sent at once: try again')
            got, body = [], bytearray()

            async def read():
                while True:
                    m = await receive()
                    got.append(m)
                    if m['type'] != 'http.request':
                        return
                    body.extend(m.get('body', b''))
                    if len(body) > MOST:
                        raise OverflowError
                    if not m.get('more_body'):
                        return
            try:
                await asyncio.wait_for(read(), READ_SECONDS)
            except OverflowError:
                return await _answer(send, 413, 'too large')
            except TimeoutError:
                return await _answer(send, 408, 'the changes took too long to come')
            finally:
                done()
            if any(m['type'] != 'http.request' for m in got):
                return  # (gone on the way)
            coding = (request.headers.get('content-encoding') or '').strip().lower()
            try:
                text = bytes(body)
                if coding == 'gzip':
                    unzip = zlib.decompressobj(16 + zlib.MAX_WBITS)
                    text = unzip.decompress(text, MOST + 1)
                    if len(text) > MOST or unzip.unconsumed_tail:
                        return await _answer(send, 413, 'too large')
                elif coding not in ('', 'identity'):
                    return await _answer(send, 415, 'changes are sent as JSON, gzipped or not')
                data = strict(text or b'{}')
            except (ValueError, zlib.error):
                return await _answer(send, 400, 'bad JSON')
            if (why := refused(data)):
                return await _answer(send, 403, why)
            try:
                why = await run_in_threadpool(overwrites, core.db, who, data)
            except Exception:
                return await _answer(send, 503, "the server can't tell what these changes would write over just now: try again")
            if why:
                return await _answer(send, 403, why)
            left = list(got)

            async def again():
                return left.pop(0) if left else await receive()
            return await server(scope, again, send)
        return door
    app.build_middleware_stack = stack
