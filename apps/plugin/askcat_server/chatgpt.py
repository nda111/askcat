"""Sign in with ChatGPT: an account's own ChatGPT plan answers its chats (OpenAI's "ChatGPT plan usage" for open-source apps,
developers.openai.com/siwc/token-sharing-open-source, read 2026-12-22).

- **Each person their own.** A sign-in belongs to one askcat account and is used only for that account's own requests: never for the
  server's models, another account, or anyone's background job. Its model is `chatgpt-plan/<slug>`.
- **Where the tokens are.** Only on the server, kept as the account's keys are (keys.py): the tokens are locked with a key of the sign-in's
  own (made at random as it's made), and that key is kept wrapped for each browser (its X-Askcat-Secret) or agent's token that may use it,
  and, locked in the browser with the person's vault, for other browsers of theirs. So the server can open the tokens only while it answers
  one of those, and nobody reading its database (the admin included) can. They're never sent to a page, put in an address, or logged.
- **In the apps' command windows** (next-49: the person asked for it). A question from another app's page brings no browser's key, so the
  sign-in's key, as one of the account's browsers or agents last opened it, is held in the server's memory only (`for_windows`), for that
  account alone, WINDOW_KEEP seconds from when one of them last opened it; never written down. Till then (and after the server starts again) the plan is
  not among the windows' models.
- **Signing in from another device.** The page asks the server to start: the server makes the state, nonce and PKCE, holds them for
  ATTEMPT seconds, starts a listener at 127.0.0.1 on a free port (OpenAI takes only a loopback address, only its port varying), and gives
  the page the address to open. A browser on the server's own computer comes back to that listener, which finishes it by itself; a browser
  elsewhere lands on a page that can't be reached, whose address the person pastes into askcat (checked strictly: `finish`).
- **Errors stop the answer**, said as they are (OpenAI's codes); none is ever answered by another model or a key instead.

Only what OpenAI's preview takes is sent: `store: false`, `stream: true`, the input as a list, instructions instead of system messages, the
functions in one namespace; never temperature, top_p, max_output_tokens, previous_response_id, user or metadata, nor OpenAI's own tools.

For tests, ASKCAT_CHATGPT_ISSUER and ASKCAT_CHATGPT_API point it at a fake served on this computer (never set on a real server)."""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from . import keys, net
from .providers.base import Provider, ProviderError, chunk, new_id, sse

NAME = 'chatgpt-plan'   # (its models' source: `chatgpt-plan/<slug>`; no provider or server source may take the name)
LABEL = 'ChatGPT plan'
AGENT = 'askcat'        # (agent_name_hint: the app's own name, the same on every server)
SCOPES = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
PLAN_SCOPE = 'chatgpt.tokens.use.direct'
DYNAMIC = 'dynamic_agent_client'
ATTEMPT = 600.0         # (seconds a sign-in may take: OpenAI suggests at least 10 minutes)
EARLY = 120.0           # (an access token this close to its end is refreshed first)
SKEW = 5                # (seconds of clock difference allowed in the ID token's times)
USAGE = 'https://chatgpt.com/settings/usage'
POLICIES = ('off', 'admin', 'all')
DEFAULT_POLICY = 'admin'  # (until OpenAI has answered about hosted use: see the admin's page)
TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=60.0, pool=10.0)

SCHEMA = '''
create table if not exists askcat_chatgpt (
  user_id integer primary key references users(id) on delete cascade,
  client_id text,              -- (the client OpenAI registered for this account's sign-in: kept for the next one, as OpenAI asks)
  subject text,                -- (the ChatGPT account's own id, from its checked ID token: a later sign-in must be the same one)
  email text, name text,       -- (shown to the person only; gone with the sign-in)
  box text,                    -- (the tokens, locked with the sign-in's own key: see askcat_chatgpt_keys)
  sealed text,                 -- (that key, locked in the browser with the person's vault: the server can't open it)
  state text not null default '',  -- ('' fine, 'limit' paused at OpenAI's usage limit, 'ineligible', 'signin' (sign in again), 'noplan' (plan use not allowed))
  welcomed integer not null default 0,
  made_at real not null, changed_at real not null);
create table if not exists askcat_chatgpt_keys (
  user_id integer not null references users(id) on delete cascade,
  holder text not null, wrapped text not null, made_at real not null,
  primary key (user_id, holder));
'''


# ---------- where OpenAI is ----------

def issuer() -> str:
    return (os.environ.get('ASKCAT_CHATGPT_ISSUER') or 'https://auth.openai.com').rstrip('/')


def api() -> str:
    return (os.environ.get('ASKCAT_CHATGPT_API') or 'https://api.openai.com/v1').rstrip('/')


def _client() -> httpx.AsyncClient:
    """OpenAI's, at public addresses (net.py's checks); a fake on this computer only when the tests named one"""
    faked = any(os.environ.get(k) for k in ('ASKCAT_CHATGPT_ISSUER', 'ASKCAT_CHATGPT_API'))
    return net.local_client() if faked else net.public_client()


_discovery: dict = {}


async def discovery() -> dict:
    """OpenAI's OpenID configuration (issuer, JWKS, revocation), kept an hour"""
    now = time.monotonic()
    if _discovery.get('at') and now - _discovery['at'] < 3600 and _discovery.get('for') == issuer():
        return _discovery['doc']
    async with _client() as c:
        try:
            r = await c.get(issuer() + '/.well-known/openid-configuration', timeout=10.0)
            doc = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            doc = None
    if not isinstance(doc, dict) or doc.get('issuer') != issuer():
        raise ProviderError(502, f'{LABEL}: OpenAI\'s sign-in could not be reached', 'unreachable')
    _discovery.update(at=now, doc=doc, keys={}, **{'for': issuer()})
    return doc


# ---------- the ID token: RS256, checked with the standard library alone ----------

def _b64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def _int(s: str) -> int:
    return int.from_bytes(_b64(s), 'big')


SHA256_INFO = bytes.fromhex('3031300d060960864801650304020105000420')  # (DigestInfo for SHA-256, RFC 8017 9.2)


def rs256_ok(n: int, e: int, signed: bytes, sig: bytes) -> bool:
    """RSASSA-PKCS1-v1_5 with SHA-256: the whole encoded block compared, never parsed"""
    k = (n.bit_length() + 7) // 8
    if len(sig) != k or n.bit_length() < 2048:
        return False
    s = int.from_bytes(sig, 'big')
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, 'big')
    t = SHA256_INFO + hashlib.sha256(signed).digest()
    want = b'\x00\x01' + b'\xff' * (k - len(t) - 3) + b'\x00' + t
    return hmac.compare_digest(em, want)


async def _jwk(kid: str) -> dict | None:
    doc = await discovery()
    have = _discovery.setdefault('keys', {})
    if kid not in have:  # (an unknown key: OpenAI's keys read again, once)
        async with _client() as c:
            try:
                r = await c.get(doc['jwks_uri'], timeout=10.0)
                for k in (r.json().get('keys') or []) if r.status_code == 200 else []:
                    if isinstance(k, dict) and k.get('kty') == 'RSA' and isinstance(k.get('kid'), str):
                        have[k['kid']] = k
            except (httpx.HTTPError, ValueError, KeyError, AttributeError):
                pass
    return have.get(kid)


class SignInError(Exception):
    """A sign-in that didn't come off: `why`, a word the page says in the person's language, and the details"""

    def __init__(self, why: str, detail: str = ''):
        super().__init__(detail or why)
        self.why, self.detail = why, detail


async def check_id_token(token: str, client_id: str, nonce: str) -> dict:
    """The ID token's claims, once its signature (OpenAI's published keys), issuer, audience, times and nonce are right"""
    try:
        h64, p64, s64 = token.split('.')
        head, claims, sig = json.loads(_b64(h64)), json.loads(_b64(p64)), _b64(s64)
    except (ValueError, TypeError):
        raise SignInError('identity', 'the ID token is not a JWT') from None
    if not isinstance(head, dict) or head.get('alg') != 'RS256' or not isinstance(head.get('kid'), str) or not head['kid']:
        raise SignInError('identity', 'the ID token is not signed as OpenAI signs it')
    key = await _jwk(head['kid'])
    try:
        good = bool(key) and rs256_ok(_int(key['n']), _int(key['e']), f'{h64}.{p64}'.encode(), sig)
    except (KeyError, ValueError, TypeError):
        good = False
    if not good:
        raise SignInError('identity', 'the ID token\'s signature is not OpenAI\'s')
    doc, now = await discovery(), time.time()
    aud = claims.get('aud')
    auds = aud if isinstance(aud, list) else [aud]
    if claims.get('iss') != doc['issuer'] or client_id not in auds:
        raise SignInError('identity', 'the ID token is for someone else')
    for k in ('exp', 'iat'):
        if not isinstance(claims.get(k), (int, float)) or isinstance(claims.get(k), bool):
            raise SignInError('identity', f'the ID token has no {k}')
    if claims['exp'] < now - SKEW or claims['iat'] > now + SKEW:
        raise SignInError('identity', 'the ID token is out of date')
    if not isinstance(claims.get('nonce'), str) or not hmac.compare_digest(claims['nonce'].encode(), nonce.encode()):
        raise SignInError('identity', 'the ID token is not of this sign-in')
    if not isinstance(claims.get('sub'), str) or not claims['sub'].strip():
        raise SignInError('identity', 'the ID token names nobody')
    return claims


# ---------- the server's host id (one for each server, kept) ----------

def host_id(db) -> str:
    """ext_agent_host_id: made once for this server, a random UUID (not anyone's id), kept in its settings"""
    v = db.setting('askcat_chatgpt_host')
    if not v:
        v = f'urn:uuid:{uuid.uuid4()}'
        db.set_setting('askcat_chatgpt_host', v)
    return v


# ---------- the tokens, locked ----------

def _bound(uid: int, holder: str = '') -> str:
    return f'chatgpt:{uid}:{holder}' if holder else f'chatgpt:{uid}'


WINDOW_KEEP = 24 * 3600.0
_windows: dict[int, tuple[str, float]] = {}  # (account -> (the sign-in's key as last opened by one of its browsers or agents, when): memory only)


def key_of(db, uid: int, secret, holder) -> str | None:
    """The sign-in's own key, opened for this holder (None: not kept for it)"""
    if not holder:
        return None
    w = db.one('select wrapped from askcat_chatgpt_keys where user_id = ? and holder = ?', uid, holder)
    if not w:
        return None
    try:
        k = keys.unwrap(secret, w['wrapped'], _bound(uid, holder))
    except keys.WrapError:
        return None
    _windows[uid] = (k, time.monotonic())
    return k


def for_windows(db, uid: int) -> str | None:
    """The key for a question from an app's command window, of this account only: as one of its own browsers or agents opened it last,
    WINDOW_KEEP at most, and only while it still opens the account's sign-in"""
    got = _windows.get(uid)
    if not got or time.monotonic() - got[1] > WINDOW_KEEP:
        _windows.pop(uid, None)
        return None
    if not opens(db.one('select * from askcat_chatgpt where user_id = ?', uid), got[0]):
        _windows.pop(uid, None)
        return None
    return got[0]


# (next-49: the plan's models as last listed with its key: their ids and names only, nothing secret, for the command windows to show
# them by name while no key is held for them (after the server starts again). Kept among the sign-in's rows under a holder no browser
# or token has ('b:…', 't:…'), so it goes with the sign-in: as it's disconnected (clear), signed into another account, or the account is deleted)
MODELS_HOLDER = 'models'


def keep_models(db, uid: int, models: list[dict]):
    got = [{'id': str(m['id'])[:200], 'name': str(m.get('name') or m['id'])[:200]} for m in models[:50] if isinstance(m, dict) and m.get('id')]
    if got and db.one('select 1 x from askcat_chatgpt where user_id = ? and box is not null', uid):
        db.run('insert into askcat_chatgpt_keys (user_id, holder, wrapped, made_at) values (?, ?, ?, ?) on conflict(user_id, holder) do update set wrapped = excluded.wrapped, made_at = excluded.made_at',
               uid, MODELS_HOLDER, json.dumps({'models': got, 'default': got[0]['id']}), time.time())


def kept_models(db, uid: int) -> dict:
    """{models: [{id, name}], default}: as keep_models kept them last; empty: none"""
    row = db.one('select wrapped from askcat_chatgpt_keys where user_id = ? and holder = ?', uid, MODELS_HOLDER)
    try:
        got = json.loads(row['wrapped']) if row else {}
    except ValueError:
        return {}
    return got if isinstance(got, dict) and isinstance(got.get('models'), list) else {}


def keep_key(db, uid: int, secret: str, holder: str, k: str):
    db.run('insert into askcat_chatgpt_keys (user_id, holder, wrapped, made_at) values (?, ?, ?, ?) on conflict(user_id, holder) do update set wrapped = excluded.wrapped, made_at = excluded.made_at',
           uid, holder, keys.wrap(secret, k, _bound(uid, holder)), time.time())


def opens(row, k: str) -> dict | None:
    """The tokens, if `k` opens this row's box"""
    if not row or not row['box']:
        return None
    try:
        return json.loads(keys.unwrap(k, row['box'], _bound(row['user_id'])))
    except (keys.WrapError, ValueError):
        return None


def _lock_box(uid: int, k: str, tokens: dict) -> str:
    return keys.wrap(k, json.dumps(tokens), _bound(uid))


def forget_holder(db, holder: str):
    if db.one("select 1 x from sqlite_master where type = 'table' and name = 'askcat_chatgpt_keys'"):
        db.run('delete from askcat_chatgpt_keys where holder = ?', holder)


def clear(db, uid: int, state: str = ''):
    """The tokens gone, and every copy of their key; who it was and OpenAI's client kept for the next sign-in"""
    _windows.pop(uid, None)
    with db.all_or_nothing():
        db.run("update askcat_chatgpt set box = null, sealed = null, state = ?, changed_at = ? where user_id = ?", state, time.time(), uid)
        db.run('delete from askcat_chatgpt_keys where user_id = ?', uid)


# ---------- who may ----------

def allowed(policy: str, user) -> bool:
    return policy == 'all' or (policy == 'admin' and bool(user['admin']))


def status(db, user, holder, policy: str) -> dict:
    row = db.one('select * from askcat_chatgpt where user_id = ?', user['id'])
    connected = bool(row and row['box'])
    here = bool(connected and holder and db.one('select 1 from askcat_chatgpt_keys where user_id = ? and holder = ?', user['id'], holder))
    return {'allowed': allowed(policy, user), 'policy': policy, 'connected': connected, 'here': here, 'sealed': row['sealed'] if connected else None,
            'email': (row['email'] or '') if connected else '', 'name': (row['name'] or '') if connected else '',
            'state': (row['state'] or '') if row else '', 'welcomed': bool(row and row['welcomed']), 'usage': USAGE}


# ---------- signing in ----------

def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    return verifier, challenge


class Attempt:
    """One sign-in under way: its state, nonce and PKCE, held for ATTEMPT seconds; whose it is (the account, as made, and the holder that
    began it: only that one gets it); the listener at 127.0.0.1; and, once OpenAI has answered, the checked tokens till they're claimed"""

    def __init__(self, user, holder: str, client_id: str | None, subject: str | None):
        self.id = secrets.token_urlsafe(16)
        self.uid, self.made, self.holder = user['id'], user['created_at'], holder
        self.state, self.nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.verifier, self.challenge = _pkce()
        self.client_id, self.subject = client_id, subject   # (an earlier sign-in's client and ChatGPT account: the next one must be the same)
        self.ends = time.monotonic() + ATTEMPT
        self.port = 0
        self.server: asyncio.base_events.Server | None = None
        self.used = False      # (a code taken: never twice)
        self.result: dict | None = None   # ({'tokens', 'identity', 'client_id'} or {'error': why})
        self.claimed = False
        self.task: asyncio.Task | None = None

    @property
    def redirect(self) -> str:
        return f'http://127.0.0.1:{self.port}/auth/callback'

    def gone(self) -> bool:
        return time.monotonic() > self.ends

    def mine(self, user, holder) -> bool:
        return user['id'] == self.uid and user['created_at'] == self.made and bool(holder) and hmac.compare_digest(holder, self.holder)


_attempts: dict[str, Attempt] = {}


def attempt_of(aid) -> Attempt | None:
    return _attempts.get(aid) if isinstance(aid, str) else None


def authorize_url(a: Attempt, host: str, login_hint: str = '') -> str:
    q = {'response_type': 'code', 'client_id': a.client_id or DYNAMIC, 'redirect_uri': a.redirect, 'scope': SCOPES, 'resource': api(),
         'state': a.state, 'nonce': a.nonce, 'code_challenge': a.challenge, 'code_challenge_method': 'S256', 'ext_agent_host_id': host}
    if not a.client_id:
        q['agent_name_hint'] = AGENT
    elif login_hint:
        q['login_hint'] = login_hint
    return f'{issuer()}/api/accounts/authorize?{urlencode(q)}'


PAGE = '''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>askcat</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:32rem;margin:15vh auto;padding:0 1.5rem;color:#1f2937}}@media(prefers-color-scheme:dark){{body{{background:#111827;color:#e5e7eb}}}}h1{{font-size:1.2rem;color:#4a72d8}}</style>
</head><body><h1>askcat</h1><p>{en}</p><p lang="ko">{ko}</p></body></html>'''
SAID = {'done': ('Signed in with ChatGPT. You can close this tab and go back to askcat.', 'ChatGPT로 로그인했어요. 이 탭을 닫고 askcat으로 돌아가세요.'),
        'failed': ('The sign-in didn\'t finish. Go back to askcat to see why, and try again there.', '로그인을 마치지 못했어요. askcat으로 돌아가 이유를 보고 다시 해 주세요.')}


async def listen(a: Attempt, finish):
    """The listener for OpenAI's redirect, at 127.0.0.1 on a free port: started before the address is given; gone once it's answered or
    the attempt has ended. `finish(a, query)` does the rest (the same as a pasted address)"""
    async def one(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            line = (await asyncio.wait_for(reader.readline(), 10)).decode('latin-1')
            while (await asyncio.wait_for(reader.readline(), 10)) not in (b'\r\n', b'\n', b''):
                pass
            method, target, _ = (line.split(' ') + ['', '', ''])[:3]
            u = urlsplit(target)
            if method != 'GET' or u.path != '/auth/callback':
                writer.write(b'HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
                return
            ok = await finish(a, u.query)
            en, ko = SAID['done' if ok else 'failed']
            body = PAGE.format(en=en, ko=ko).encode()
            writer.write(b'HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nReferrer-Policy: no-referrer\r\n'
                         + f'Content-Length: {len(body)}\r\nConnection: close\r\n\r\n'.encode() + body)
        except (asyncio.TimeoutError, ConnectionError, ValueError):
            pass
        finally:
            with _quiet():
                await writer.drain()
                writer.close()
    a.server = await asyncio.start_server(one, '127.0.0.1', 0)
    a.port = a.server.sockets[0].getsockname()[1]


class _quiet:
    def __enter__(self):
        return self

    def __exit__(self, *e):
        return e[0] is not None and issubclass(e[0], (ConnectionError, OSError, RuntimeError))


def stop(a: Attempt):
    if a.server:
        a.server.close()
        a.server = None


def query_of_pasted(a: Attempt, text) -> str:
    """The query of a pasted address, if it's exactly this attempt's redirect (http, 127.0.0.1, its port, /auth/callback), else SignInError"""
    if not isinstance(text, str) or len(text) > 8192:
        raise SignInError('pasted')
    u = urlsplit(text.strip())
    try:
        port = u.port
    except ValueError:
        port = None
    if u.scheme != 'http' or u.hostname != '127.0.0.1' or u.username or u.password or port != a.port or u.path != '/auth/callback' or u.fragment or not u.query:
        raise SignInError('pasted')
    return u.query


async def exchange(a: Attempt, query: str, db) -> dict:
    """The redirect's query checked (state, error, client) and its code exchanged; the tokens and who they're for, checked. SignInError"""
    q = parse_qs(query, keep_blank_values=True)
    one = lambda k: (q.get(k) or [''])[0] if len(q.get(k) or []) <= 1 else None
    state = one('state')
    if not state or not hmac.compare_digest(state.encode(), a.state.encode()):
        raise SignInError('state')
    if a.gone():
        raise SignInError('expired')
    if a.used:
        raise SignInError('used')
    a.used = True  # (whatever comes of it: a code is tried once)
    if one('error'):
        raise SignInError('denied' if one('error') == 'access_denied' else 'refused', (one('error_description') or one('error') or '')[:300])
    code, given = one('code'), one('client_id')
    if not code or given is None:
        raise SignInError('incomplete')
    if a.client_id:
        if given and given != a.client_id:  # (another client than this account's: not taken for it)
            raise SignInError('client')
        cid = a.client_id
    else:
        if not given or given == DYNAMIC:
            raise SignInError('incomplete', 'no client was registered')
        cid = given
    async with _client() as c:
        try:
            r = await c.post(issuer() + '/api/accounts/oauth/token', timeout=30.0, headers={'Accept': 'application/json'},
                             data={'grant_type': 'authorization_code', 'client_id': cid, 'code': code, 'code_verifier': a.verifier, 'redirect_uri': a.redirect, 'resource': api()})
        except httpx.HTTPError as e:
            raise SignInError('unreachable', type(e).__name__) from None
    try:
        got = r.json()
    except ValueError:
        got = {}
    if r.status_code != 200 or not isinstance(got, dict):
        err = got.get('error') if isinstance(got, dict) else None
        raise SignInError('refused', f'{r.status_code} {err if isinstance(err, str) else ""}'.strip())
    if not all(isinstance(got.get(k), str) and got[k] for k in ('access_token', 'refresh_token', 'id_token')):
        raise SignInError('incomplete', 'no refresh token or ID token')
    claims = await check_id_token(got['id_token'], cid, a.nonce)
    if a.subject and claims['sub'] != a.subject:
        raise SignInError('other')
    scopes = str(got.get('scope') or '').split()
    expires = got.get('expires_in') if isinstance(got.get('expires_in'), (int, float)) else 3600
    return {'client_id': cid, 'tokens': {'access': got['access_token'], 'refresh': got['refresh_token'], 'id': got['id_token'], 'until': time.time() + float(expires), 'scopes': scopes},
            'identity': {'sub': claims['sub'], 'email': claims.get('email') if isinstance(claims.get('email'), str) else '', 'name': claims.get('name') if isinstance(claims.get('name'), str) else ''}}


def keep(db, a: Attempt, secret: str, done: dict) -> str | None:
    """The sign-in kept for the account, its key wrapped for the holder that began it. The key, when it's a new one (for the page to lock with
    the vault for other browsers); None when this holder's key was kept (the others' still open it)"""
    uid, now = a.uid, time.time()
    row = db.one('select * from askcat_chatgpt where user_id = ?', uid)
    k = key_of(db, uid, secret, a.holder)
    same = bool(row and row['subject'] == done['identity']['sub'] and row['client_id'] == done['client_id'] and k and opens(row, k) is not None)
    if not same:
        k = secrets.token_urlsafe(32)
    state = '' if PLAN_SCOPE in done['tokens']['scopes'] else 'noplan'
    with db.all_or_nothing():
        if not same:
            db.run('delete from askcat_chatgpt_keys where user_id = ?', uid)
        db.run('''insert into askcat_chatgpt (user_id, client_id, subject, email, name, box, sealed, state, welcomed, made_at, changed_at) values (?, ?, ?, ?, ?, ?, null, ?, 0, ?, ?)
                  on conflict(user_id) do update set client_id = excluded.client_id, subject = excluded.subject, email = excluded.email, name = excluded.name, box = excluded.box,
                  sealed = case when ? then sealed else null end, state = excluded.state, changed_at = excluded.changed_at''',
               uid, done['client_id'], done['identity']['sub'], done['identity']['email'][:320], done['identity']['name'][:200], _lock_box(uid, k, done['tokens']), state, now, now, same)
        keep_key(db, uid, secret, a.holder, k)
    return None if same else k


# ---------- using it ----------

_locks: dict[tuple[int, int], asyncio.Lock] = {}
TERMINAL = {'invalid_grant', 'invalid_refresh_token', 'token_expired', 'refresh_token_expired', 'refresh_token_invalidated', 'refresh_token_reused', 'invalid_client'}


def plan_error(kind: str, detail: str = '') -> ProviderError:
    """The plan's errors, each with words of its own (the page knows them by these first words)"""
    said = {'limit': (429, 'ChatGPT plan: usage limit reached'),
            'ineligible': (424, 'ChatGPT plan: not available for this ChatGPT account (its plan, workspace or region isn\'t eligible)'),
            'signin': (424, 'ChatGPT plan: sign in with ChatGPT again'),
            'noplan': (424, 'ChatGPT plan: plan use wasn\'t allowed at the sign-in: Continue with ChatGPT again to allow it'),
            'here': (424, 'ChatGPT plan: not opened in this browser: open it here in Settings, or Continue with ChatGPT'),
            'off': (403, 'ChatGPT plan: not offered on this server'),
            'none': (424, 'ChatGPT plan: not signed in'),
            'unavailable': (503, 'ChatGPT plan: OpenAI couldn\'t check the plan just now: try again in a while'),
            'unsupported': (400, 'ChatGPT plan: OpenAI doesn\'t take this with the plan'),
            'refused': (424, 'ChatGPT plan: OpenAI refused it'),
            'cut': (502, 'ChatGPT plan: the answer stopped before OpenAI finished it')}[kind]
    return ProviderError(said[0], said[1] + (f': {detail}' if detail else ''), f'plan_{kind}')


async def revoke(client_id: str, refresh: str) -> bool:
    """The renewable session ended at OpenAI (its revocation endpoint): True once it says so; tried again a little on a network error or 5xx"""
    for wait in (0, 0.5, 1.5):
        await asyncio.sleep(wait)
        try:
            url = (await discovery()).get('revocation_endpoint')
            if not isinstance(url, str) or not url:
                return False
            async with _client() as c:
                r = await c.post(url, timeout=15.0, data={'token': refresh, 'token_type_hint': 'refresh_token', 'client_id': client_id})
            if r.status_code == 200:
                return True
            if r.status_code < 500:
                return False
        except (httpx.HTTPError, ProviderError):
            continue
    return False


async def tokens(db, uid: int, k: str, force: bool = False) -> tuple[str, str]:
    """(access token, client id), refreshed first when it's near its end (or `force`): one refresh at a time for an account, the newest
    refresh token kept (OpenAI's rotate, and one used twice ends the session)"""
    lock = _locks.setdefault((id(asyncio.get_running_loop()), uid), asyncio.Lock())  # (an asyncio lock is its loop's)
    async with lock:
        row = db.one('select * from askcat_chatgpt where user_id = ?', uid)
        t = opens(row, k)
        if t is None:
            raise plan_error('signin' if row and not row['box'] else 'here')
        if not force and t['until'] - time.time() > EARLY:
            return t['access'], row['client_id']
        async with _client() as c:
            try:
                r = await c.post(issuer() + '/api/accounts/oauth/token', timeout=30.0, headers={'Accept': 'application/json'},
                                 data={'grant_type': 'refresh_token', 'client_id': row['client_id'], 'refresh_token': t['refresh'], 'resource': api()})
            except httpx.HTTPError as e:
                raise ProviderError(502, f'{LABEL}: OpenAI could not be reached ({type(e).__name__})', 'unreachable') from None
        try:
            got = r.json()
        except ValueError:
            got = {}
        got = got if isinstance(got, dict) else {}
        if r.status_code == 200 and isinstance(got.get('access_token'), str) and got['access_token']:
            expires = got.get('expires_in') if isinstance(got.get('expires_in'), (int, float)) else 3600
            t = {**t, 'access': got['access_token'], 'until': time.time() + float(expires), **({'refresh': got['refresh_token']} if isinstance(got.get('refresh_token'), str) and got['refresh_token'] else {}),
                 **({'id': got['id_token']} if isinstance(got.get('id_token'), str) and got['id_token'] else {}), **({'scopes': got['scope'].split()} if isinstance(got.get('scope'), str) else {})}
            db.run('update askcat_chatgpt set box = ?, changed_at = ? where user_id = ?', _lock_box(uid, k, t), time.time(), uid)
            return t['access'], row['client_id']
        code = got.get('error') if isinstance(got.get('error'), str) else (got.get('error') or {}).get('code') if isinstance(got.get('error'), dict) else ''
        if code in TERMINAL or r.status_code in (400, 401) and not code:
            clear(db, uid, 'signin')  # (unusable: gone, and a new sign-in asked for)
            raise plan_error('signin')
        raise ProviderError(502, f'{LABEL}: OpenAI could not renew the sign-in ({r.status_code})', 'unreachable')


def _error_of(status: int, text: str) -> tuple[str, ProviderError]:
    """(what it means for the sign-in, the error) of OpenAI's answer: its code where there's one (errors-and-recovery), else its status"""
    code, param, msg = '', '', ''
    try:
        data = json.loads(text)
        err = data.get('error') if isinstance(data, dict) else None
        if isinstance(err, dict):
            code, param, msg = str(err.get('code') or ''), str(err.get('param') or ''), str(err.get('message') or '')
        elif isinstance(data, dict) and isinstance(data.get('detail'), str):
            msg = data['detail']
    except ValueError:
        msg = text
    msg = msg.strip()[:300]
    if code == 'subscription_sharing_usage_limit_exceeded':
        return 'limit', plan_error('limit')
    if code == 'subscription_sharing_user_not_eligible':
        return 'ineligible', plan_error('ineligible')
    if code == 'subscription_sharing_invalid_user':
        return 'signin', plan_error('signin')
    if code in ('subscription_sharing_usage_unavailable', 'subscription_sharing_user_unavailable') or status == 503:
        return '', plan_error('unavailable')
    if code == 'subscription_sharing_unsupported_capability':
        return '', plan_error('unsupported', param or msg)
    if status == 401:
        return 'retry', plan_error('refused', msg or 'not signed in')
    if status in (403, 429) or code:
        return '', plan_error('refused', f'{code or status}{": " + msg if msg else ""}')
    if 400 <= status < 500:
        return '', ProviderError(status, f'{LABEL}: {msg or status}', 'invalid_request')
    return '', ProviderError(502, f'{LABEL} failed: {msg or status}', 'provider')


def note(db, uid: int, what: str):
    """What an answer of OpenAI's means for the sign-in: paused at the usage limit, not eligible, to be signed in again"""
    if what == 'signin':
        clear(db, uid, 'signin')
    elif what in ('limit', 'ineligible'):
        db.run('update askcat_chatgpt set state = ?, changed_at = ? where user_id = ?', what, time.time(), uid)


def refuses(db, uid: int):
    """Why nothing is to be sent now (paused, not eligible, gone), or None"""
    row = db.one('select state, box from askcat_chatgpt where user_id = ?', uid)
    if not row or not row['box']:
        return plan_error('signin' if row and row['state'] == 'signin' else 'none')
    if row['state']:
        return plan_error(row['state'])
    return None


# ---------- the Responses API, as askcat's Chat Completions ----------
NAMESPACE = 'askcat'  # (the preview takes functions in a namespace)


def _parts(content, role: str) -> list | str:
    if isinstance(content, str) or content is None:
        return content or ''
    out = []
    for p in content:
        if not isinstance(p, dict):
            continue
        if p.get('type') == 'text' and isinstance(p.get('text'), str):
            out.append({'type': 'output_text' if role == 'assistant' else 'input_text', 'text': p['text']})
        elif p.get('type') == 'image_url' and role == 'user':
            url = (p.get('image_url') or {}).get('url') if isinstance(p.get('image_url'), dict) else p.get('image_url')
            if isinstance(url, str) and url.startswith('data:image/'):
                out.append({'type': 'input_image', 'image_url': url, 'detail': 'auto'})
    return out


def _text(content) -> str:
    if isinstance(content, str) or content is None:
        return content or ''
    return ''.join(p.get('text', '') for p in content if isinstance(p, dict) and isinstance(p.get('text'), str))


def to_responses(req: dict) -> dict:
    """A Chat Completions request as the preview takes it: system and developer words as instructions, never as messages"""
    items, instructions = [], []
    for m in req.get('messages') or []:
        if not isinstance(m, dict):
            continue
        role = m.get('role')
        if role in ('system', 'developer'):
            instructions.append(_text(m.get('content')))
        elif role == 'tool':
            items.append({'type': 'function_call_output', 'call_id': str(m.get('tool_call_id', '')), 'output': _text(m.get('content'))})
        elif role == 'assistant':
            if _text(m.get('content')):
                items.append({'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': _text(m.get('content'))}]})
            for tc in m.get('tool_calls') or []:
                f = tc.get('function') or {}
                items.append({'type': 'function_call', 'call_id': str(tc.get('id', '')), 'namespace': NAMESPACE, 'name': f.get('name', ''), 'arguments': f.get('arguments') or '{}'})
        elif role == 'user':
            c = _parts(m.get('content'), 'user')
            items.append({'type': 'message', 'role': 'user', 'content': c if isinstance(c, list) and c else [{'type': 'input_text', 'text': c if isinstance(c, str) else ''}]})
    out = {'model': req['model'], 'input': items, 'stream': True, 'store': False}
    if instructions:
        out['instructions'] = '\n\n'.join(x for x in instructions if x)
    fns = [t['function'] for t in req.get('tools') or [] if isinstance(t, dict) and t.get('type') == 'function' and isinstance(t.get('function'), dict)]
    if fns:
        out['tools'] = [{'type': 'namespace', 'name': NAMESPACE, 'description': 'askcat\'s tools, run by askcat for this chat.',
                         'tools': [{'type': 'function', 'name': f['name'], 'description': f.get('description', ''), 'parameters': f.get('parameters') or {'type': 'object', 'properties': {}}} for f in fns]}]
        if req.get('tool_choice') in ('auto', 'none', 'required'):
            out['tool_choice'] = req['tool_choice']
    if req.get('think') in ('low', 'medium', 'high'):
        out['reasoning'] = {'effort': req['think'], 'summary': 'auto'}
    else:  # (off: the least it takes (said nothing, a plan's model reasons at its default, unseen). "low": "minimal" is refused by the
        # gpt-5.1 models and later, and by the codex ones; "none" by gpt-5 and the codex ones)
        out['reasoning'] = {'effort': 'low'}
    return out


class ChatGPTPlan(Provider):
    """An account's own ChatGPT plan: its models, and its answers by the Responses API, with the account's sign-in's tokens"""
    kind = 'chatgpt'

    def __init__(self, db, uid: int, k: str):
        super().__init__(api(), None, _client(), label=NAME)
        self.db, self.uid, self.k = db, uid, k

    async def _go(self, method: str, path: str, gate: bool = True, **kw) -> httpx.Response:
        """A request with the access token; once more with a renewed one if OpenAI says it isn't signed in (and nothing else). `gate`: not
        sent while the plan is paused or refused (an answer is; the list of models isn't: they stay in the picker, the reason said as one's asked)"""
        why = refuses(self.db, self.uid) if gate else None
        if why:
            raise why
        for again in (False, True):
            access, _ = await tokens(self.db, self.uid, self.k, force=again)
            try:
                req = self.client.build_request(method, self.base + path, timeout=TIMEOUT, headers={'Authorization': f'Bearer {access}', **kw.pop('headers', {})}, **kw)
                r = await self.client.send(req, stream=True)
            except httpx.HTTPError as e:
                raise ProviderError(502, f'{LABEL} could not be reached: {type(e).__name__}', 'unreachable') from None
            if r.status_code < 400:
                return r
            text = (await r.aread()).decode('utf-8', 'replace')
            await r.aclose()
            what, err = _error_of(r.status_code, text)
            if what == 'retry' and not again:
                continue
            note(self.db, self.uid, 'signin' if what == 'retry' else what)
            raise err
        raise plan_error('signin')

    async def models(self) -> list[dict]:
        r = await self._go('GET', '/models', gate=False)
        try:
            data = json.loads(await r.aread())
        except ValueError:
            data = {}
        finally:
            await r.aclose()
        out = []
        for m in (data.get('models') if isinstance(data, dict) else None) or []:
            if isinstance(m, dict) and m.get('visibility') == 'list' and isinstance(m.get('slug'), str) and m['slug'] and '/' not in m['slug']:
                out.append({'id': m['slug'], 'name': m.get('display_name') if isinstance(m.get('display_name'), str) and m['display_name'] else m['slug'],
                            'input': ['text', 'image'], 'output': ['text'], 'plan': True,
                            **({'context': m['context_window']} if isinstance(m.get('context_window'), int) and not isinstance(m['context_window'], bool) and m['context_window'] > 0 else {})})
        return out  # (in OpenAI's own order)

    async def stream(self, req: dict):
        r = await self._go('POST', '/responses', json=to_responses(req), headers={'Accept': 'text/event-stream'})
        id, model, calls, finish, done = new_id(), req['model'], {}, 'stop', False
        try:
            yield chunk(id, model, {'role': 'assistant', 'content': ''})
            async for event, data in sse(r):
                try:
                    e = json.loads(data)
                except ValueError:
                    continue
                if not isinstance(e, dict):
                    continue
                kind = e.get('type') or event
                if kind == 'response.output_text.delta' and isinstance(e.get('delta'), str):
                    yield chunk(id, model, {'content': e['delta']})
                elif kind == 'response.reasoning_summary_text.delta' and isinstance(e.get('delta'), str):
                    yield chunk(id, model, {'reasoning_content': e['delta']})
                elif kind == 'response.output_item.added' and (e.get('item') or {}).get('type') == 'function_call':
                    it = e['item']
                    n = calls[it.get('id')] = len(calls)
                    finish = 'tool_calls'
                    yield chunk(id, model, {'tool_calls': [{'index': n, 'id': it.get('call_id', ''), 'type': 'function', 'function': {'name': it.get('name', ''), 'arguments': ''}}]})
                elif kind == 'response.function_call_arguments.delta' and e.get('item_id') in calls:
                    yield chunk(id, model, {'tool_calls': [{'index': calls[e['item_id']], 'function': {'arguments': e.get('delta', '')}}]})
                elif kind in ('response.completed', 'response.incomplete'):
                    resp = e.get('response') or {}
                    if kind == 'response.incomplete':
                        finish = 'length'
                    u = resp.get('usage') or {}
                    done = True
                    yield chunk(id, model, finish=finish)
                    yield chunk(id, model, usage={'prompt_tokens': u.get('input_tokens', 0), 'completion_tokens': u.get('output_tokens', 0), 'total_tokens': u.get('total_tokens', 0)})
                    break
                elif kind in ('response.failed', 'error'):
                    err = (e.get('response') or {}).get('error') or e.get('error') or e
                    err = err if isinstance(err, dict) else {'message': str(err)}
                    what, pe = _error_of(int(err.get('status') or 400), json.dumps({'error': err}))
                    note(self.db, self.uid, '' if what == 'retry' else what)
                    raise pe
            if not done:  # (a stream that ended without response.completed is no answer)
                raise plan_error('cut')
        finally:
            await r.aclose()
