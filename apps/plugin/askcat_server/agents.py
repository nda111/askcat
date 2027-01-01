"""Tokens for agents: what each may do (its scopes), and signing a program in by a code shown on its screen (device login, RFC 8628's shape).

A token for an agent is a corecat token for askcat only (plugin.py's `_new_agent_token`), its client 'askcat-cli: <name>'. Its scopes are chosen
when it's made, as other services do:
- `read` (always): ask the models, read chats and memories, search the web, and tools that only look;
- `change`: tools that change something (a model in a chat it asks for, or a tool called from outside);
- `lasting`: what can't be undone; apart from `change`, off unless chosen.
A chat the program writes itself (its questions, by the account's sync) is the person's own doing, not a tool's: any token may.
A token with no record here (made before scopes were kept) is `read` only.

Device login: the program asks for a code (no sign-in; so many from an address at once, and so many a while), shows it with where to type it; the
person types it on askcat-web's Settings, signed in, and sees the name the program gave and the address it asked from, chooses the scopes, and says
yes or no; the program asks now and then till it has its token (once). The device code is kept only as its hash; it all lasts ten minutes, in memory."""
import hashlib
import json
import re
import secrets
import threading
import time
from collections import defaultdict, deque

SCOPES = ('read', 'change', 'lasting')
WEB = 'https://askcat.ghyeok.com'   # (askcat's pages, where a server has no own site with askcat in it)
SCHEMA = """
create table if not exists askcat_token_scopes (
  tid text primary key,  -- (the token's short id: the first 16 of its hash, as corecat lists sessions)
  user_id integer not null references users(id) on delete cascade,
  scopes text not null); -- (JSON: of SCOPES)
"""


def scopes_given(x) -> list[str]:
    """What the page asked for, made sense of: `read` always, `lasting` only beside `change`"""
    got = {s for s in (x if isinstance(x, list) else []) if s in SCOPES} | {'read'}
    if 'change' not in got:
        got.discard('lasting')
    return [s for s in SCOPES if s in got]


def keep(db, uid: int, tid: str, scopes: list[str]):
    db.run('insert into askcat_token_scopes (tid, user_id, scopes) values (?, ?, ?) on conflict (tid) do update set scopes = excluded.scopes', tid, uid, json.dumps(scopes))


def of(db, tid: str) -> list[str]:
    r = db.one('select scopes from askcat_token_scopes where tid = ?', tid)
    try:
        return scopes_given(json.loads(r['scopes'])) if r else ['read']
    except ValueError:
        return ['read']


def forget(db, tid: str):
    db.run('delete from askcat_token_scopes where tid = ?', tid)


def tidy(db):
    """Scopes of tokens that are no more (none kept yet: a database from before the table, put back while running)"""
    if db.one("select 1 x from sqlite_master where type = 'table' and name = 'askcat_token_scopes'"):
        db.run('delete from askcat_token_scopes where tid not in (select substr(token, 1, 16) from sessions)')


def blocks(scopes, kind: str) -> bool:
    """Whether a token of these scopes (None: not a token) may not have a tool of this kind run"""
    if scopes is None:
        return False
    kind = kind if kind in SCOPES else 'lasting'
    return kind != 'read' and kind not in scopes


# ---------- device login ----------
LETTERS = 'BCDFGHJKLMNPQRSTVWXZ'  # (RFC 8628 §6.1: no vowels, nothing that looks like another)
LIFE = 600          # (seconds a code lasts)
INTERVAL = 3        # (seconds the program waits between asks)
OPEN_PER_ADDRESS = 5
ASKED_PER_ADDRESS = (20, 600)   # (codes asked for from an address, in so many seconds)
ASKED_ALL = (200, 600)          # (codes asked for from anywhere, in so many seconds: behind a proxy that doesn't say who's asking, all are one address)
OPEN_ALL = 100                  # (codes waiting at once, from anywhere)
WRONG_PER_ACCOUNT = (5, 3600)   # (codes typed wrong by an account, in so many seconds: then none for that while)


def _hash(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def plain_code(s) -> str:
    """A code as typed: its letters, capitals"""
    return re.sub(r'[^A-Z]', '', str(s or '').upper())[:8]


class Refused(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class Devices:
    def __init__(self):
        self.mx = threading.Lock()
        self.by_hash: dict[str, dict] = {}   # (the device code's hash -> its record)
        self.by_code: dict[str, str] = {}    # (the code shown -> the device code's hash)
        self.asked: dict[str, deque] = defaultdict(deque)
        self.all: deque = deque()
        self.wrong: dict[int, deque] = defaultdict(deque)

    def _sweep(self, now: float):
        for h, r in list(self.by_hash.items()):
            if r['until'] < now - 60:  # (a minute more, so a program asking late hears it's expired, not nothing)
                self.by_hash.pop(h, None)
                self.by_code.pop(r['code'], None)

    def begin(self, name: str, ip: str, agent: str) -> dict:
        now = time.time()
        with self.mx:
            self._sweep(now)
            for a in [a for a, x in self.asked.items() if not x or now - x[-1] > ASKED_PER_ADDRESS[1]]:
                self.asked.pop(a, None)
            while self.all and now - self.all[0] > ASKED_ALL[1]:
                self.all.popleft()
            if len(self.all) >= ASKED_ALL[0] or sum(1 for r in self.by_hash.values() if r['state'] == 'pending' and r['until'] > now) >= OPEN_ALL:
                raise Refused(429, 'too many sign-ins begun on this server: wait a few minutes')
            q = self.asked[ip]
            while q and now - q[0] > ASKED_PER_ADDRESS[1]:
                q.popleft()
            if len(q) >= ASKED_PER_ADDRESS[0] or sum(1 for r in self.by_hash.values() if r['ip'] == ip and r['state'] == 'pending' and r['until'] > now) >= OPEN_PER_ADDRESS:
                raise Refused(429, 'too many sign-ins begun from here: wait a few minutes')
            q.append(now)
            self.all.append(now)
            while True:
                code = ''.join(secrets.choice(LETTERS) for _ in range(8))
                if code not in self.by_code:
                    break
            device = secrets.token_urlsafe(32)
            h = _hash(device)
            self.by_hash[h] = {'code': code, 'name': name, 'ip': ip, 'agent': agent[:200], 'at': now, 'until': now + LIFE, 'state': 'pending', 'token': None, 'polled': 0.0, 'user': None}
            self.by_code[code] = h
        return {'device_code': device, 'user_code': f'{code[:4]}-{code[4:]}', 'expires_in': LIFE, 'interval': INTERVAL}

    def _found(self, uid: int, typed) -> tuple[str, dict]:
        now = time.time()
        q = self.wrong[uid]
        while q and now - q[0] > WRONG_PER_ACCOUNT[1]:
            q.popleft()
        if len(q) >= WRONG_PER_ACCOUNT[0]:
            raise Refused(429, 'too many wrong codes: try again in an hour')
        h = self.by_code.get(plain_code(typed))
        r = self.by_hash.get(h) if h else None
        if not r or r['until'] < now or r['state'] != 'pending':
            q.append(now)
            raise Refused(404, 'no such code, or it has expired: start again in the program')
        return h, r

    def look(self, uid: int, typed) -> dict:
        """What the page shows before the yes: who asked, from where, when"""
        with self.mx:
            _, r = self._found(uid, typed)
            return {'name': r['name'], 'ip': r['ip'], 'agent': r['agent'], 'at': r['at'], 'until': r['until']}

    def settle(self, uid: int, typed, make=None) -> dict:
        """The person's yes (`make()`: the token, made then) or no (none)"""
        with self.mx:
            h, r = self._found(uid, typed)
            r['state'], r['user'] = 'pending-made', uid  # (held: not settled twice)
        try:
            tok = make(r['name']) if make else None
        except Exception:
            with self.mx:
                r['state'] = 'pending'
            raise
        with self.mx:
            r['state'], r['token'] = ('approved', tok) if tok else ('denied', None)
        return {'name': r['name']}

    def poll(self, device_code) -> dict:
        """RFC 8628 §3.5: authorization_pending, slow_down, expired_token, access_denied; or the token, once"""
        now = time.time()
        with self.mx:
            r = self.by_hash.get(_hash(str(device_code or '')))
            if not r:
                raise Refused(400, 'expired_token')
            if r['until'] < now and r['state'] != 'approved':
                raise Refused(400, 'expired_token')
            if r['state'] == 'denied':
                self._drop(r)
                raise Refused(400, 'access_denied')
            if r['state'] == 'approved':
                self._drop(r)
                return {'token': r['token']}
            slow = now - r['polled'] < INTERVAL - 0.5
            r['polled'] = now
            raise Refused(400, 'slow_down' if slow else 'authorization_pending')

    def _drop(self, r):
        self.by_code.pop(r['code'], None)
        for h, x in list(self.by_hash.items()):
            if x is r:
                self.by_hash.pop(h, None)


devices = Devices()


def web_of(config) -> str:
    """Where this server's people open askcat: its own site's askcat address (corecat's site_apps, "askcat=https://..."), else askcat.ghyeok.com"""
    for entry in getattr(config, 'site_apps', ()) or ():
        name, eq, at = str(entry).partition('=')
        if eq and name.strip() == 'askcat':
            try:
                from corecat.site import origin_of
                return origin_of(at, 'askcat')
            except Exception:
                return WEB
    return WEB


def with_where(begun: dict, web: str) -> dict:
    """RFC 8628's verification_uri and verification_uri_complete: askcat's Settings, there, and with the code in it"""
    return {**begun, 'verification_uri': f'{web}/#device', 'verification_uri_complete': f"{web}/#device/{begun['user_code'].replace('-', '')}"}
