"""askcat's plugin for the CSW Studio server: LLMs for the server's accounts.

- Providers: each account adds its own (OpenAI-compatible services, Anthropic), with its key (keys.py: the server can't read it at rest).
- The server's own LLMs: Ollama, at the installer's address (config.toml's [askcat] ollama_url; never bundled, never reached by an
  account), and other OpenAI-compatible servers the admin adds: every account may use the models the admin allows (all of them until
  the admin picks). Getting models (Ollama's pull) is the admin's, later.
- One way to ask, OpenAI's Chat Completions (/api/askcat/v1/chat/completions, streamed or not; /v1/models), for askcat-web and for
  agents (Goose, OpenCode, Codex CLI) with a token the account makes for them (/api/askcat/tokens); for agents that take only OpenAI's
  Responses API (Codex), /v1/responses, translated to it (responses.py). A model is `<source>/<model>`: the
  account's provider by its name, else the server's source by its.
- The admin: askcat on or off per account, how many requests a minute, the server's sources and which of their models.

It carries askcat's pages too (web/, put in the wheel by hatch_build.py), for a server's own site."""
import asyncio
import base64
import contextlib
import contextvars
import json
import sys
import os
import collections
import re
import secrets
import threading
import time
import tomllib
from collections import defaultdict, deque
from importlib.metadata import PackageNotFoundError, version as _dist_version
from pathlib import Path

import httpx
from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse

from corecat import App, auth

from . import accounts, agents, apppicks, apptools, attach, chatfile, chatgpt, edit, exporter, importer, gate, gpu, identity, keys, library, made, makefile, mcpbox, mcpout, memory, net, outside, own_settings, parts, perm, responses, searx, shown as shows, slash, suits, summary, toolchoice, tools, web, window, workspace
from .providers.anthropic import Anthropic
from .providers.base import ProviderError, chunk, collect, error_of, new_id, no_room
from .providers.ollama import Ollama, TooLong
from .providers.openai import OpenAI
from . import groups, pageview, question
from . import skill_import, skills
from . import terminal
from . import language, quiet

KINDS = {'openai': OpenAI, 'anthropic': Anthropic}
DEFAULT_BASE = {'openai': 'https://api.openai.com/v1', 'anthropic': 'https://api.anthropic.com'}
NAME = re.compile(r'^[a-z0-9][a-z0-9-]{0,23}\Z')
CLI = 'askcat-cli'  # (a token made for an agent: its client in the sessions, 'askcat-cli: <its name>')
OLLAMA = 'http://127.0.0.1:11434'  # (where Ollama is looked for, unless config.toml's [askcat] ollama_url or ASKCAT_OLLAMA_URL says)
RPM = 30  # (requests a minute an account may send, unless the admin says otherwise; 0: no limit)
MAX_BODY = 16 * 1024 * 1024


def _version():
    try:
        return _dist_version('askcat-server')
    except PackageNotFoundError:  # (not installed: run from the folder)
        return '0.0.0'


def _web():
    """askcat's build: in the wheel, askcat_server/web; installed editable, apps/web/dist beside it, once built; else none"""
    here = Path(__file__).resolve().parent
    for at in (here / 'web', here.parents[1] / 'web' / 'dist'):
        if (at / 'index.html').is_file():
            return at
    return None


class _App(App):
    """corecat's App, with askcat's door (door.py) put in as corecat gives it the server (plugins.mount sets `core`), before the server first
    answers: whatever else corecat has or doesn't"""

    @property
    def core(self):
        return self.__dict__.get('_core')

    @core.setter
    def core(self, c):
        self.__dict__['_core'] = c
        if c is not None and getattr(c, 'app', None) is not None:
            from . import door
            door.install(c, CLI)


app = _App(name='askcat', version=_version(), corecat='>=1.13.0,<2', web=_web(), repo='nda111/askcat', sync=True, picks=True,
          color=('#6495ed', '#8fb0f3'), caps=('embed',), site_framed=('/unlock/',), skills='skills', **apptools.provides())  # (/unlock/: framed by this site's apps' command windows, to open the ChatGPT plan for them)

if hasattr(App, 'undo'):  # (corecat 1.12.0's steps: a file make_file made, undone and redone from the answer: makefile.py)
    @app.undo
    def _undo(user, changes, direction):  # (and askcat's own settings changed by change_settings, and the page's by change_page_settings: own_settings.py)
        mine = [c for c in changes if isinstance(c, dict) and c.get('k') == 'setting']
        paged = [c for c in changes if isinstance(c, dict) and c.get('k') == 'page']
        rest = [c for c in changes if c not in mine and c not in paged]
        out = makefile.undo(app.core, user, rest, direction) if rest else {'done': 0, 'skipped': []}
        for got in ([own_settings.undo(app.core, user, mine, direction, sys.modules[__name__])] if mine else []) + ([own_settings.page_undo(app.core, user, paged, direction)] if paged else []):
            out = {'done': out['done'] + got['done'], 'skipped': [*out['skipped'], *got['skipped']]}
        return out

if hasattr(App, 'page_tool'):  # (corecat 1.13.0's page tools: what only askcat's page keeps, in this browser, read and changed from a chat: own_settings.py, web/src/pageTools.ts)
    own_settings.page_tools(app)

app.schema('''
create table if not exists askcat_providers (
  id integer primary key, user_id integer not null, name text not null, kind text not null, base text not null,
  sealed text, -- (the key, locked in the browser with the account's vault: the server can't open it)
  created_at real not null, unique (user_id, name));
create table if not exists askcat_keys (
  provider_id integer not null, holder text not null, wrapped text not null, made_at real not null,
  primary key (provider_id, holder));
create table if not exists askcat_sources (
  id integer primary key, name text not null unique, base text not null, models text, -- (null: all; else a JSON list the admin picked)
  created_at real not null);
create table if not exists askcat_access (user_id integer primary key, off integer not null default 0, rpm integer);
''')


def _seed(conn):
    # (Ollama, the server's own LLM: always a source, at the config's address (see ollama_url); the admin adds others)
    conn.execute("insert or ignore into askcat_sources (name, base, created_at) values ('ollama', '', ?)", (time.time(),))


app.schema(_seed)

# (1.0.0-dev.5: the person's own words for the model, and what each account has used)
app.schema('''
create table if not exists askcat_profile (user_id integer primary key, body text not null, changed_at real not null);
create table if not exists askcat_usage (
  user_id integer not null, day text not null, source text not null, model text not null,
  requests integer not null default 0, prompt integer not null default 0, completion integer not null default 0,
  seconds real not null default 0, cost real not null default 0,
  primary key (user_id, day, source, model));
''')

# (1.0.0-dev.20: askcat's note of each file it made)
app.schema(made.SCHEMA)
# (1.0.0-dev.21: its files are in My files, AppData/askcat, as the other apps' are (picks=True). Which of the older ones are its own: seen before corecat moves them)
app.schema(made.before_the_move)
app.schema(made.HELD)
app.schema(perm.SCHEMA)
# (1.0.0-dev.22: which model for which kind of prompt, where the person chose one)
app.schema(suits.SCHEMA)
# (1.0.0-dev.24: what's remembered of the person)
app.schema(memory.SCHEMA)
# (1.0.0-dev.24: what's kept of an account goes with it, and never to the next one of its number. A table named in accounts.py mustn't be dropped without its triggers: deleting any account would fail)
app.schema(accounts.step)
# (1.0.0-dev.25: wishes meant for one answer, kept as lasting ones)
app.schema(memory.tidy_wishes)
# (1.0.0-dev.26: a chat's workspace, code run in it, each chat as a file)
app.schema(workspace.SCHEMA)
app.schema(chatfile.SCHEMA)
# (1.0.0-dev.27: whether a temporary chat reads the memories. Every step after those a server may have had already)
app.schema(memory.IN_TEMP)
# (1.0.0-dev.28: chats imported from other services, to know them again)
app.schema(importer.SCHEMA)
# (1.0.0-dev.29: an account's own sign-in with ChatGPT, its tokens locked as its keys are)
app.schema(chatgpt.SCHEMA)
# (1.0.0-dev.30: groups of servers of the same model, and how each source of the server's is asked)
app.schema(groups.SCHEMA)
# (1.0.0-dev.32: where a memory brought by an import came from)
app.schema(memory.CAME)
# (1.0.0-dev.33: a long chat's older part, summarised for the server's own models, kept with the chat)
app.schema(summary.SCHEMA)
# (1.0.0-dev.33: what each agent's token may do)
app.schema(agents.SCHEMA)
# (step 2: which apps' tools each account may use, by the admin)
app.schema(apptools.SCHEMA)
# (task 40: the apps' tools each chat's last question had on, for the next to be told of a change)
app.schema(apptools.CHAT_TOOLS)
# (task 41: where each imported skill came from, and whether new chats have the skills on)
app.schema(skills.SCHEMA)
# (1.0.0-dev.36: each account's outside MCP servers, their headers wrapped as its keys are: after every step dev.34 and dev.35 had)
app.schema(mcpout.SCHEMA)
# (task 51: OpenCode's sessions as the terminal launcher sends them, read only in askcat web's list)
app.schema(terminal.SCHEMA)
# (task 52: the chats an agent's token made, which it may write over: door.py)
from . import door as _door  # noqa: E402
app.schema(_door.SCHEMA)
# (1.0.0-dev.45: a long file's notes, made as askcat read it whole in parts, kept by the file, the model and its context (parts.py). At the end, as every
# new step: a database at dev.44 has run 26 steps, and runs only those after them)
app.schema(parts.SCHEMA)
# (next-49: the person's "Apply small changes at once": a step of its own, after every step 1.0.0-dev.48 had)
app.schema(perm.LIGHT)
app.schema(slash.SCHEMA)  # (next-49: the skills' marks for "/": slash.py)
app.schema(perm.EFFORT)  # (next-49: the account's "Effort" for the command windows: perm.py)
# (next-49: an own provider's models by name, for the command windows while no key is held for it: _keep_names)
KEPT_MODELS = """
create table if not exists askcat_kept_models (
  provider_id integer primary key, models text not null, at real not null);
"""
app.schema(KEPT_MODELS)
mcpout.sandbox_of = lambda: (workspace.box(app.core), workspace.limits_of(_db()))  # (where MCP servers that are programs run: mcpbox.py)


# ---------- who asks, and with what ----------

def _db():
    return app.core.db


def _token_client(request) -> str:
    """The client of the token a request carries ('' with none)"""
    tok = app.core.bearer(request)
    if not tok:
        return ''
    row = _db().one('select client from sessions where token = ?', auth.token_hash(tok))
    return (row['client'] or '') if row else ''


def _holder(request) -> tuple[str, str] | tuple[None, None]:
    """(secret, holder) of the request: a browser's X-Askcat-Secret (through the hub: corecat 1.8 lets an app's own X-<app>- headers
    pass), else an agent's token (one made for it). Never from a body: a secret there would be one more place it could be kept or shown."""
    s = request.headers.get('x-askcat-secret')
    if s:
        if not keys.good_secret(s):
            raise HTTPException(400, 'not a usable X-Askcat-Secret')
        holder = keys.holder_of(s)
        _seen_with(request, holder)
        return s, holder
    tok = app.core.bearer(request)
    if tok and _token_client(request).startswith(CLI):
        return tok, keys.holder_of(tok, 't')
    return None, None


# ---------- a browser's keys: let go of as it disconnects, and after so long unseen ----------
# (a browser's wrapped copies ('b:' holders) are of no use without its secret, which it forgets as it's signed out; still, they aren't kept
# past that: forgotten as it disconnects (DELETE /keys/here, from the page just before; and as the sign-in it was seen with ends), and
# after HOLDER_DAYS unseen (tidy). Each copy's made_at is when it was made or its browser last seen with it, at most an hour off)
HOLDER_DAYS = 90
_holders_of: dict[str, set] = {}   # (a sign-in -> (its account, a browser's holder) seen with it, since the server started)
_holder_seen: dict[str, float] = {}


def _seen_with(request, holder: str):
    try:
        session = app.core.session_of(request)
    except Exception:
        session = ''
    if session:
        got = _holders_of.setdefault(session, set())
        if len(got) < 16 and not any(h == holder for _, h in got):
            try:
                row = _db().one('select user_id from sessions where substr(token, 1, 16) = ?', session)
            except Exception:
                row = None
            if row:
                got.add((row['user_id'], holder))
    now = time.time()
    if now - _holder_seen.get(holder, 0) > 3600:
        _holder_seen[holder] = now
        try:
            _touch_holder(holder, now)
        except Exception as e:
            print(f'askcat: a browser\'s keys could not be marked as seen: {type(e).__name__}')


def _key_tables() -> list[str]:
    return [t for t in ('askcat_keys', 'askcat_chatgpt_keys', 'askcat_mcp_keys') if _db().one("select 1 x from sqlite_master where type = 'table' and name = ?", t)]


def _touch_holder(holder: str, now: float):
    for t in _key_tables():
        _db().run(f'update {t} set made_at = ? where holder = ? and made_at < ?', now, holder, now - 3600)


def _bound(user_id, provider_id, holder) -> str:
    return f'{user_id}:{provider_id}:{holder}'


# ---------- an account that's deleted: what's under way for it, and kept in memory (accounts.py) ----------
# corecat doesn't say as one is, and gives its number again. So what's under way is looked at while it is, and an account that comes with a number known with another time of making is somebody else
WATCH = 1.0  # (seconds)
_live: dict = {}  # (what's under way, a task -> whose)
_watcher: dict = {'task': None}
_seen_made: dict[int, float] = {}


def _under_way(user, task):
    _live[task] = {'id': user['id'], 'created_at': user['created_at']}
    task.add_done_callback(lambda t: _live.pop(t, None))
    if not _watcher['task'] or _watcher['task'].done():
        _watcher['task'] = asyncio.get_running_loop().create_task(_watch())


async def _watch():
    while _live:
        await asyncio.sleep(WATCH)
        for task, user in list(_live.items()):
            if not accounts.same(_db(), user):
                task.cancel('off')
                _let_go(user['id'])


def _let_go(uid: int):
    """What's in memory under this number that isn't of the account that has it now (or of nobody's). From any thread"""
    from . import light
    for runs in (_runs, _image_runs):
        for k, r in list(runs.items()):
            if k[0] == uid and not accounts.same(_db(), r['user']):
                runs.pop(k, None)
                if r['task'] and not r['done']:
                    r['task'].get_loop().call_soon_threadsafe(r['task'].cancel, 'off')
    for d in (_offline, _known, _limits):
        for k in [k for k in list(d) if k[0] == uid]:
            d.pop(k, None)
    _recent.pop(uid, None)
    light.forget(uid)
    attach.forget(uid)  # (docs-light: its files' text, read once and kept a while)
    apptools.forget_temp(uid)
    memory.forget(_db(), uid)
    summary.forget(uid)
    parts.forget(uid)
    if getattr(app.core, 'store', None):
        threading.Thread(target=workspace.gone, args=(app.core,), daemon=True).start()  # (its installed packages)


def _access(user):
    if _seen_made.get(user['id'], user['created_at']) != user['created_at']:
        _let_go(user['id'])
    _seen_made[user['id']] = user['created_at']
    row = _db().one('select off, rpm from askcat_access where user_id = ?', user['id'])
    if row and row['off']:
        raise HTTPException(403, "askcat is turned off for this account by the server's admin")
    rpm = row['rpm'] if row and row['rpm'] is not None else int(_db().setting('askcat_rpm') or RPM)
    return rpm


_recent = defaultdict(deque)


def _pace(user, rpm: int):
    if rpm <= 0:
        return
    now = time.monotonic()
    q = _recent[user['id']]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= rpm:
        raise HTTPException(429, f'at most {rpm} requests a minute', headers={'Retry-After': str(int(61 - (now - q[0])))})
    q.append(now)


def _provider_row(user, pid):
    row = _db().one('select * from askcat_providers where id = ? and user_id = ?', pid, user['id'])
    if not row:
        raise HTTPException(404, 'no such provider')
    return row


def _key_of(user, row, secret, holder, windows: bool = False) -> str | None:
    """The provider's key, opened for this holder (a browser or an agent). With no holder: for a question from an app's command window
    (`windows`, or one under way: asking), the key as one of the account's own browsers or agents last opened it (next-49: _held); else None"""
    if not holder:
        return _held_key(user, row) if windows or asking.get() else None
    w = _db().one('select wrapped from askcat_keys where provider_id = ? and holder = ?', row['id'], holder)
    if not w:
        return None
    try:
        k = keys.unwrap(secret, w['wrapped'], _bound(user['id'], row['id'], holder))
    except keys.WrapError:
        return None
    _held[(user['id'], row['id'])] = (k, time.monotonic())
    return k


# (next-49: the account's own providers in the apps' command windows, as its ChatGPT plan is (chatgpt.for_windows): a key as one of the
# account's browsers or agents last opened it, held in the server's memory only, for that account alone, HELD_KEEP seconds; never written
# down. Dropped as the provider is changed or removed, or its key here is. Till one is held (and after the server starts again) its models
# are listed locked, by the names last seen (askcat_kept_models: ids and names only, nothing secret))
HELD_KEEP = chatgpt.WINDOW_KEEP
_held: dict[tuple[int, int], tuple[str, float]] = {}


def _held_key(user, row) -> str | None:
    got = _held.get((user['id'], row['id']))
    if not got or time.monotonic() - got[1] > HELD_KEEP:
        _held.pop((user['id'], row['id']), None)
        return None
    return got[0]


def _keep_names(row, models: list[dict]) -> None:
    """A provider's models as just listed, by id and name only, for the windows while no key is held for it (written only as they change)"""
    names = [{'id': m['id'], 'name': m.get('name') or m['id'], **({'caps': list(m['caps'])} if m.get('caps') else {})} for m in models[:200] if isinstance(m.get('id'), str)]
    if names == _kept_names(row):
        return
    try:
        _db().run('insert into askcat_kept_models (provider_id, models, at) values (?, ?, ?) on conflict(provider_id) do update set models = excluded.models, at = excluded.at',
                  row['id'], json.dumps(names), time.time())
    except Exception:  # (no table yet: a step not run; it's only names)
        pass


def _kept_names(row) -> list[dict]:
    try:
        r = _db().one('select models from askcat_kept_models where provider_id = ?', row['id'])
        got = json.loads(r['models']) if r else []
    except Exception:
        return []
    return [m for m in got if isinstance(m, dict) and isinstance(m.get('id'), str)]


def _drop_held(uid, pid) -> None:
    _held.pop((uid, pid), None)


def _keep_key(user, pid, secret, holder, key):
    if key is None:
        return
    if not isinstance(key, str) or len(key) > 4096:
        raise HTTPException(400, 'not a key')
    if not holder:
        raise HTTPException(400, 'a key is sent with X-Askcat-Secret (the browser that keeps it)')
    _drop_held(user['id'], pid)  # (next-49: the key held for the windows goes with it; the next opening holds the new one)
    if key == '':
        _db().run('delete from askcat_keys where provider_id = ? and holder = ?', pid, holder)
        return
    _db().run('insert into askcat_keys (provider_id, holder, wrapped, made_at) values (?, ?, ?, ?) '
              'on conflict(provider_id, holder) do update set wrapped = excluded.wrapped, made_at = excluded.made_at',
              pid, holder, keys.wrap(secret, key, _bound(user['id'], pid, holder)), time.time())


def _own(row, key):
    return KINDS[row['kind']](row['base'], key, net.public_client(), label=row['name'])


def ollama_url() -> str:
    """Ollama's address: ASKCAT_OLLAMA_URL, else config.toml's [askcat] ollama_url, else 127.0.0.1:11434. It's the installer's to say
    (in Docker, the host's: http://host.docker.internal:11434); never an account's."""
    url = os.environ.get('ASKCAT_OLLAMA_URL')
    if not url and app.core is not None:
        try:
            with open(Path(app.core.config.data_dir) / 'config.toml', 'rb') as f:
                url = (tomllib.load(f).get('askcat') or {}).get('ollama_url')
        except (OSError, tomllib.TOMLDecodeError, AttributeError):
            url = None
    return (url or OLLAMA).rstrip('/')


def search_url() -> str:
    """SearXNG's address, for searching the web (ASKCAT_SEARCH_URL, else [askcat] search_url): '' none, and none of that. The installer's to say, as Ollama's"""
    v = os.environ.get('ASKCAT_SEARCH_URL')
    return (v if v is not None else _image_setting('search_url')).strip().rstrip('/')


def _searx() -> searx.Searx:
    """The SearXNG askcat sets up and runs itself, where the admin has asked for it (searx.py)"""
    return searx.of(app.core.config.data_dir)


def web_on() -> bool:
    """Whether there's a search at all: the admin's own SearXNG, else askcat's"""
    return bool(search_url()) or _searx().on()


async def _search_at() -> str:
    return search_url() or await _searx().address()


def _base(src) -> str:
    if src['name'] == 'ollama':
        return ollama_url() + '/v1'
    return src['base'].rstrip('/').removesuffix('/v1') + '/v1' if _kind(src) == 'ollama' else src['base']


def _kind(src) -> str:
    """How a source of the server's is asked: 'ollama' (its own way, with how much it reads at once said each time) or 'openai'. The one named ollama always is
    Ollama; another, as the admin said (1.0.0-dev.30: another computer's Ollama, say); not said, OpenAI's way, as before"""
    k = src['kind'] if 'kind' in src.keys() else None
    return 'ollama' if src['name'] == 'ollama' else k if k in ('ollama', 'openai') else 'openai'


# How much a model of the server's Ollama reads at once (its context, in tokens): the same at every request for it, whatever it's for, or
# Ollama loads it again each time. `[askcat] context` (or ASKCAT_CONTEXT); not set: 32768 where there's a GPU of 8 GB or more, else 8192;
# 65536 where there's one of 11 GB or more and the model's cache for the tokens past 32768 takes no more than 1 GiB (kv_per_token: so
# gemma4:e4b, whose layers but a few look back 512 tokens only: measured on an RTX 3080 Ti (12 GB), Ollama 0.40.23, 5290 MiB at 32768 and
# 5864 at 65536; a 10-page paper with its tables is some 18k tokens of it); never more than the model's own most (Ollama says it:
# /api/show). More takes more of the GPU's memory.
CONTEXT, CONTEXT_SMALL, GPU_ROOMY = 32768, 8192, 8 * 10**9
CONTEXT_WIDE, GPU_WIDE, KV_WIDE = 65536, 11 * 10**9, 2**30
_most: dict[str, int] = {}
_kv: dict[str, int] = {}  # (bytes of a model's cache a token, past its layers' windows, by /api/show)


def kv_per_token(info: dict) -> int:
    """Bytes of the cache (f16) one more token takes in a model, from what /api/show says of it: only its layers that look back over all
    the context (not a sliding window's), and of those, not the ones that share another's cache. 0: not known"""
    arch = info.get('general.architecture')
    get = lambda k: info.get(f'{arch}.{k}')
    layers, heads = get('block_count'), get('attention.head_count')
    if not isinstance(layers, int) or not layers:
        return 0
    kv = get('attention.head_count_kv') or heads
    key = get('attention.key_length') or ((get('embedding_length') or 0) // heads if isinstance(heads, int) and heads else 0)
    value = get('attention.value_length') or key
    pattern = get('attention.sliding_window_pattern')  # (True: a layer that looks back over the window only)
    own = layers - (get('attention.shared_kv_layers') or 0)
    full = [i for i in range(own) if not (isinstance(pattern, list) and i < len(pattern) and pattern[i] is True)]
    per = lambda i: (kv[i] if isinstance(kv, list) and i < len(kv) else kv if isinstance(kv, int) else 0)
    return sum(per(i) * (key + value) * 2 for i in full) if key else 0
_gpu: list[int] = []


def _number(key: str) -> int:
    """A number of [askcat] (or of ASKCAT_<KEY>, before it); 0: not set"""
    v = os.environ.get(f'ASKCAT_{key.upper()}')
    if v is None and app.core is not None:
        try:
            with open(Path(app.core.config.data_dir) / 'config.toml', 'rb') as f:
                v = (tomllib.load(f).get('askcat') or {}).get(key)
        except (OSError, tomllib.TOMLDecodeError, AttributeError):
            v = None
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError):
        return 0


_kv_said: set = set()


async def context_of(name: str) -> int:
    n = _number('context')
    if not n:
        if not _gpu:
            _gpu.append((await asyncio.to_thread(library.memory))['vram'])
        n = CONTEXT if _gpu[0] >= GPU_ROOMY else CONTEXT_SMALL
        await _ollama_caps(name)
        if _gpu[0] >= GPU_WIDE and 0 < _kv.get(name, 0) * (CONTEXT_WIDE - CONTEXT) <= KV_WIDE:
            n = CONTEXT_WIDE
        elif _gpu[0] >= GPU_WIDE and not _kv.get(name) and name not in _kv_said:  # (said once a model: a roomy GPU left at the narrower context)
            _kv_said.add(name)
            print(f'askcat: the KV cache size per token of {name} is not known (Ollama did not say), so it reads {n} tokens at once, not {CONTEXT_WIDE}')
    await _ollama_caps(name)
    return min(n, _most.get(name) or n)


# ---------- whose turn it is at the server's own models (gate.py) ----------
QUIET = 300.0  # (seconds a model of the server's may say nothing, once it's its turn: a load, a long read. Then its place is another's)
PICTURES = 'pictures/local'
turns = gate.Gate(lambda lane: 1 if lane == PICTURES else min(16, _number('at_once') or 1) * _lane_width(lane))


def _lane(model) -> str | None:
    """The lane of a model of the server's own (None: another's, asked straight away)"""
    name = str(model or '').partition('/')[0]
    return model if name == LOCAL_IMAGES or _db().one('select 1 from askcat_sources where name = ?', name) or groups.find(_db(), None, name) else None


def _lane_width(lane: str) -> int:
    """How many of a lane's go at once, as many times over as a group of the server's has members (each answers its own)"""
    name = str(lane or '').partition('/')[0]
    g = groups.find(_db(), None, name) if name and name != LOCAL_IMAGES else None
    return max(1, len(groups.members_of(g))) if g else 1


def _session(request) -> str:
    tok = app.core.bearer(request)
    return auth.token_hash(tok)[:16] if tok else ''


def _room(user, lane):
    if lane and turns.held(user['id']) >= gate.MOST:
        raise HTTPException(429, f'{gate.MOST} answers of this account are waiting already: let one finish first')


def _hung():
    return ProviderError(504, 'the model stopped answering', 'timeout')


async def _in_turn(user, lane, start, moved=None, session='', begun=None, wanted=None):
    """What `start()` (an async generator: the model's answer) gives, once it's this account's turn in the lane (None: at once). `begun`: told as
    the turn comes, before the model's asked; `wanted`: still wanted by then? (an account turned off or deleted isn't, in any case)"""
    async with turns.turn(lane, user['id'], moved, session) if lane else contextlib.nullcontext():
        if begun:
            begun()
        if lane:
            off = _db().one('select off from askcat_access where user_id = ?', user['id'])
            if (off and off['off']) or not _db().one('select 1 from users where id = ?', user['id']) or (wanted and not wanted()):
                raise asyncio.CancelledError('off')
        it = gate.alive(start(), QUIET, _hung) if lane else start()
        async with contextlib.aclosing(it):
            async for c in it:
                yield c


def _local(src):
    if _kind(src) == 'ollama':
        return Ollama(_base(src), None, net.local_client(), label=src['name'], ctx=context_of)
    p = OpenAI(_base(src), None, net.local_client(), label=src['name'])
    p.inline_only = True  # (never an address for it to fetch from the server's network: openai.addressed)
    return p


def _allowed(src, models: list[dict]) -> list[dict]:
    pick = json.loads(src['models']) if src['models'] else None
    return models if pick is None else [m for m in models if m['id'] in pick]


async def _source_models(src, timeout=3.0) -> list[dict] | None:
    """A server source's models, all of them (None: not reached); Ollama's with what each can do (vision: it sees pictures)"""
    p = _local(src)
    try:
        got = await asyncio.wait_for(p.models(), timeout)
    except (ProviderError, asyncio.TimeoutError):
        return None
    finally:
        await p.client.aclose()
    if _kind(src) == 'ollama':
        caps = await asyncio.gather(*(_ollama_caps(m['id'], _base(src)) for m in got))
        sizes, mem = await _ollama_sizes(_base(src)), await _memory()
        got = [{**m, **({'vision': True} if 'vision' in c else {}), **({'caps': c} if c else {}), **({'no_tools': True} if c and 'tools' not in c else {}), **(modalities('ollama', m, c) if c else {}),
                **({'too_big': True} if library.fit(sizes.get(m['id'], 0), mem) == 'no' else {})} for m, c in zip(got, caps)]
    return [{**m, 'embedding': True} if embeds(m) else m for m in got]


# A model Ollama has that doesn't fit this server (library.fit, as Server settings' model search says of one before it's pulled: too big for the GPU and
# for memory) is marked `too_big`: in /v1/models, left out of the chat page's menu and the apps' command windows, and never a default
FIT_KEEP = 60.0
_sizes_seen: dict[str, tuple[float, dict]] = {}   # (an Ollama's address -> (when, {model: its size in bytes}))
_mem_seen: list = [0.0, None]                     # (when, library.memory())


async def _memory() -> dict:
    if _mem_seen[1] is None or time.monotonic() - _mem_seen[0] > FIT_KEEP:
        _mem_seen[:] = [time.monotonic(), await asyncio.to_thread(library.memory)]
    return _mem_seen[1]


async def _ollama_sizes(base: str) -> dict:
    """What each of an Ollama's models takes, as its /api/tags says (kept a minute; not reached: none known, so none left out)"""
    at = base.removesuffix('/v1')
    hit = _sizes_seen.get(at)
    if hit and time.monotonic() - hit[0] < FIT_KEEP:
        return hit[1]
    c = net.local_client()
    try:
        r = await c.get(at + '/api/tags', timeout=3.0)
        rows = (r.json().get('models') or []) if r.status_code == 200 else []
        got = {m['name']: m['size'] for m in rows if isinstance(m, dict) and isinstance(m.get('name'), str) and isinstance(m.get('size'), int)}
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        got = {}
    finally:
        await c.aclose()
    _sizes_seen[at] = (time.monotonic(), got)
    return got


# Models that embed (turn text into vectors: /v1/embeddings) rather than chat: what Ollama says of it (capabilities: embedding, no completion),
# or what the service says it makes (OpenRouter's output_modalities), else its name. Listed in /v1/models marked `embedding`, never a chat's
EMBEDS = re.compile(r'(?i)(embed|(^|[-_/:.])(bge|e5|gte|minilm|mxbai|arctic-embed|granite-embedding)([-_.:]|$))')


def embeds(m: dict) -> bool:
    caps = m.get('caps')
    if caps:
        return 'embedding' in caps and 'completion' not in caps
    if isinstance(m.get('output'), list) and 'embeddings' in m['output']:
        return True
    return bool(EMBEDS.search(str(m.get('id') or '')))


# A provider an account added that couldn't be reached (a network error, its name not found, no answer in time): its models as last
# seen, marked offline, not asked again for a while; a chat to it that fails so marks it too
_offline: dict[tuple[int, str], float] = {}
_known: dict[tuple[int, str], list] = {}
OFFLINE_RECHECK = 30.0

# What a model can do. Ollama says, for each of its models (/api/show: capabilities: completion, vision, thinking, tools); an external
# one is known by its name (VISION below: those that see pictures). Kept a while (a model's abilities don't change).
_caps: dict[str, tuple[float, list]] = {}
CAPS_KEEP = 600.0
VISION = re.compile(r'(gpt-4o|gpt-4\.1|gpt-4-turbo|gpt-5|^o[134](-|$)|chatgpt-4o|claude-(3|sonnet|opus|haiku)|claude-.*-[34]|gemini|pixtral|'
                    r'mistral-(medium|small)-(2503|2505|2506|latest)|grok-(2-vision|4)|llava|vision|[-_.]vl([-_.:]|$)|gemma-?3|qwen.*vl|llama-?4|minicpm-v|moondream)', re.I)


async def _ollama_caps(name: str, base: str | None = None) -> list:
    """`base`: another Ollama's (1.0.0-dev.30), else the server's own"""
    now = time.monotonic()
    at = (base or '').removesuffix('/v1') or ollama_url()
    key = name if at == ollama_url() else (at, name)
    hit = _caps.get(key)
    if hit and now - hit[0] < CAPS_KEEP:
        return hit[1]
    c = net.local_client()
    try:
        r = await c.post(at + '/api/show', json={'model': name}, timeout=3.0)
        said = r.json() if r.status_code == 200 else {}
        caps = said.get('capabilities') or []
        most = next((v for k, v in (said.get('model_info') or {}).items() if k.endswith('.context_length') and isinstance(v, int)), 0)
        if most:
            _most[name] = most
        if at == ollama_url() and isinstance(said.get('model_info'), dict):
            _kv[name] = kv_per_token(said['model_info'])
    except (httpx.HTTPError, ValueError, AttributeError):
        caps = []
    finally:
        await c.aclose()
    caps = [x for x in caps if isinstance(x, str)]
    _caps[key] = (now, caps)
    return caps


async def _caps_of(model: str) -> list:
    """What a model of the server's can do, asked of the Ollama it's on: a source of Ollama's, or a group of them (its first member's). Another's, as before:
    asked of the server's own Ollama by its name"""
    source, _, name = str(model or '/').partition('/')
    src = _db().one('select * from askcat_sources where name = ?', source)
    if not src and (g := groups.find(_db(), None, source)):
        src = next((r for m in groups.members_of(g) if (r := _db().one('select * from askcat_sources where name = ?', m))), None)
    return await _ollama_caps(name, _base(src) if src and _kind(src) == 'ollama' else None)


def _ollama_ish(provider) -> bool:
    """Asked Ollama's way: Ollama, or a group of them"""
    return isinstance(provider, Ollama) or (isinstance(provider, groups.Group) and provider.kind == 'ollama')


# What a model takes (text, image, audio, video, file: a PDF as it is) and makes (text, image). Ollama's from its capabilities (vision,
# audio); a provider's that says it (architecture's modalities), as it says; another's by its name; not known: text in, text out.
AUDIO = re.compile(r'(gpt-4o(-mini)?-audio|gpt-audio|gpt-realtime|gemini|voxtral|qwen2(\.5)?-omni|qwen.*-omni|phi-4-multimodal|gemma-?3n)', re.I)
VIDEO = re.compile(r'(gemini|qwen.*-vl|qwen.*-omni|video)', re.I)
FILES = re.compile(r'(claude|gemini|gpt-4o|gpt-4\.1|gpt-5|^o[134](-|$))', re.I)
ORDER = ('text', 'image', 'audio', 'video', 'file')


def modalities(source: str, m: dict, caps: list | None = None) -> dict:
    """{input: [...], output: [...]} of a model in a list"""
    if source == LOCAL_IMAGES:
        return {'input': ['text'], 'output': ['image']}
    name = m.get('id', '')
    if m.get('input') or m.get('output'):
        ins = [x for x in ORDER if x in (m.get('input') or ['text'])]
        return {'input': ins or ['text'], 'output': [x for x in ('text', 'image') if x in (m.get('output') or ['text'])] or ['text']}
    ins = {'text'}
    if caps is not None:
        if 'vision' in caps: ins.add('image')
        if 'audio' in caps: ins.add('audio')
        if 'video' in caps: ins.add('video')
    else:
        if VISION.search(name): ins.add('image')
        if AUDIO.search(name): ins.add('audio')
        if VIDEO.search(name) and VISION.search(name): ins.add('video')
        if FILES.search(name): ins.add('file')
    # (what it puts out: Ollama's answer in text if they say "completion" (one that only embeds doesn't); a picture model, pictures)
    out = ['image'] if IMAGE_MODELS.search(name) else (['text'] if caps is None or 'completion' in caps else [])
    return {'input': [x for x in ORDER if x in ins], 'output': out}


async def takes(model: str) -> set | None:
    """What `<source>/<model>` takes (None: not known, as for an external one not named in VISION/AUDIO)"""
    source, _, name = (model or '/').partition('/')
    if source == 'ollama' or (source and source != LOCAL_IMAGES and _server_kind(source) == 'ollama'):
        caps = await _caps_of(model)
        return set(modalities(source, {'id': name}, caps)['input']) if caps else None
    if source == LOCAL_IMAGES:
        return {'text'}
    if source == chatgpt.NAME:
        return {'text', 'image'}
    got = modalities(source, {'id': name})['input']
    return set(got) if len(got) > 1 else None


def _server_kind(name: str) -> str | None:
    """The kind of a source of the server's, or of a group of them; None: neither"""
    src = _db().one('select * from askcat_sources where name = ?', name)
    if src:
        return _kind(src)
    g = groups.find(_db(), None, name)
    return next((_kind(r) for m in groups.members_of(g) if (r := _db().one('select * from askcat_sources where name = ?', m))), None) if g else None


async def sees_pictures(model: str) -> bool | None:
    """Whether `<source>/<model>` sees pictures: True, False, or None (not known)"""
    t = await takes(model)
    return None if t is None else 'image' in t


def _resolve(user, model: str, secret, holder):
    """(provider, its model's own name) for `<source>/<model>`."""
    if not isinstance(model, str) or '/' not in model:
        raise HTTPException(400, 'a model is <provider>/<model>')
    name, _, own_name = model.partition('/')
    if name == LOCAL_IMAGES:
        raise HTTPException(400, f'{model} makes pictures: ask it through /images')
    row = _db().one('select * from askcat_providers where user_id = ? and name = ?', user['id'], name)
    if row:
        key = _key_of(user, row, secret, holder)
        if key is None:
            raise HTTPException(424, f'no key for {name} here: open the vault in askcat to use it')
        return _own(row, key), own_name
    if name == chatgpt.NAME:
        return _plan(user, secret, holder), own_name
    src = _db().one('select * from askcat_sources where name = ?', name)
    if src:
        pick = json.loads(src['models']) if src['models'] else None
        if pick is not None and own_name not in pick:
            raise HTTPException(403, f"{model} is not among the server's models")
        return _local(src), own_name
    g = groups.find(_db(), user['id'], name)
    if g:
        return _group(user, g, secret, holder), own_name
    raise HTTPException(404, f'no provider {name!r}')


def _group(user, g, secret, holder, chat: str | None = None) -> groups.Group:
    """A group as a provider: its members there are (a person's own: those with their key here), in its order"""
    names, made_ = groups.members_of(g), {}
    if g['user_id'] is None:
        rows_ = {r['name']: r for r in _db().q('select * from askcat_sources')}
        for m in names:
            if m in rows_:
                made_[m] = lambda r=rows_[m]: _local(r)
        kinds = {_kind(rows_[m]) for m in made_}
        lanes = lambda m: sum(len(x.running) + len(x.waiting) for n, x in turns.lanes.items() if n.partition('/')[0] == m)  # (its own lane's: asked as itself)
        scope = groups.SERVER
    else:
        rows_ = {r['name']: r for r in _db().q('select * from askcat_providers where user_id = ?', user['id'])}
        for m in names:
            if m in rows_ and (key := _key_of(user, rows_[m], secret, holder)) is not None:
                made_[m] = lambda r=rows_[m], key=key: _own(r, key)
        if not made_ and any(m in rows_ for m in names):
            raise HTTPException(424, f'no key for {g["name"]} here: open the vault in askcat to use it')
        kinds = {rows_[m]['kind'] for m in made_}
        lanes, scope = (lambda m: 0), user['id']
    if not made_:
        raise HTTPException(404, f'{g["name"]} has none of its members any more')
    return groups.Group(g['name'], scope, kinds.pop() if len(kinds) == 1 else 'openai', made_, lanes, chat)


# ---------- the account's providers ----------

def _provider_out(row, holder):
    has = holder and _db().one('select 1 from askcat_keys where provider_id = ? and holder = ?', row['id'], holder)
    return {'id': row['id'], 'name': row['name'], 'kind': row['kind'], 'base': row['base'], 'sealed': row['sealed'], 'key_here': bool(has)}


@app.route.get('/providers')
def list_providers(user, request):
    _, holder = _holder(request)
    return _unsealed(request, _providers_of(user, holder))


def _unsealed(request, out):
    """What's sealed with the vault, left out for an agent's token: it has the keys it was given, and the sealed copies are only for the person's
    browsers to open (a token holding them, with the vault's salt, could guess the vault's password offline)"""
    if not _token_client(request).startswith(CLI):
        return out

    def bare(x):
        return {k: v for k, v in x.items() if k != 'sealed'} if isinstance(x, dict) else x
    return {k: ([bare(x) for x in v] if isinstance(v, list) else v) for k, v in bare(out).items()}


def _providers_of(user, holder):
    return {'providers': [_provider_out(r, holder) for r in _db().q('select * from askcat_providers where user_id = ? order by name', user['id'])]}


def _clean(body, row=None):
    name = body.get('name', row['name'] if row else None)
    kind = body.get('kind', row['kind'] if row else 'openai')
    if not isinstance(name, str) or not NAME.match(name):
        raise HTTPException(400, 'a name is a-z, 0-9 and -, up to 24')
    if kind not in KINDS:
        raise HTTPException(400, f'a kind is one of {", ".join(KINDS)}')
    base = body.get('base') or (row['base'] if row else DEFAULT_BASE.get(kind))
    try:
        base = net.check_base(base)
    except net.AddressError as e:
        raise HTTPException(400, str(e))
    sealed = body.get('sealed', row['sealed'] if row else None)
    if sealed is not None and (not isinstance(sealed, str) or len(sealed) > 16384):
        raise HTTPException(400, 'not a sealed key')
    if name in (LOCAL_IMAGES, chatgpt.NAME) or _db().one('select 1 from askcat_sources where name = ?', name):
        raise HTTPException(409, f"{name} is the name of one of the server's own")
    return name, kind, base, sealed


@app.route.post('/providers')
def add_provider(user, body, request):
    _need_browser(request)
    _access(user)
    secret, holder = _holder(request)
    name, kind, base, sealed = _clean(body)
    if _db().one('select 1 from askcat_providers where user_id = ? and name = ?', user['id'], name):
        raise HTTPException(409, f'there is a provider named {name} already')
    _not_a_group(user['id'], name)
    pid = _db().run('insert into askcat_providers (user_id, name, kind, base, sealed, created_at) values (?, ?, ?, ?, ?, ?)',
                    user['id'], name, kind, base, sealed, time.time())
    _keep_key(user, pid, secret, holder, body.get('key'))
    return _provider_out(_provider_row(user, pid), holder)


@app.route.patch('/providers/{pid}')
def change_provider(user, body, request, pid: int):
    _need_browser(request)
    secret, holder = _holder(request)
    row = _provider_row(user, pid)
    name, kind, base, sealed = _clean(body, row)
    if name != row['name'] and _db().one('select 1 from askcat_providers where user_id = ? and name = ?', user['id'], name):
        raise HTTPException(409, f'there is a provider named {name} already')
    if name != row['name']:
        _not_a_group(user['id'], name)
    if kind != row['kind']:
        _same_kind(user['id'], row['name'], kind)
    _drop_held(user['id'], pid)
    with _db().all_or_nothing():
        _db().run('update askcat_providers set name = ?, kind = ?, base = ?, sealed = ? where id = ?', name, kind, base, sealed, pid)
        if name != row['name']:  # (its groups know it by its new name)
            for g in groups.rows(_db(), user['id']):
                if row['name'] in (ms := groups.members_of(g)):
                    _db().run('update askcat_groups set members = ? where id = ?', json.dumps([name if m == row['name'] else m for m in ms]), g['id'])
        if 'sealed' in body or base != row['base']:  # (another key, or another place for it: the old copies go)
            _db().run('delete from askcat_keys where provider_id = ?', pid)
    _keep_key(user, pid, secret, holder, body.get('key'))
    return _provider_out(_provider_row(user, pid), holder)


@app.route.put('/providers/{pid}/key')
def key_here(user, body, request, pid: int):
    """The key, opened from the vault in this browser, kept for it (or forgotten here, with '')."""
    _need_browser(request)
    secret, holder = _holder(request)
    _provider_row(user, pid)
    _keep_key(user, pid, secret, holder, body.get('key'))
    return {'ok': True}


@app.route.delete('/providers/{pid}')
def delete_provider(user, request, pid: int):
    _need_browser(request)
    _provider_row(user, pid)
    with _db().all_or_nothing():
        _db().run('delete from askcat_keys where provider_id = ?', pid)
        _db().run('delete from askcat_providers where id = ?', pid)
    _drop_held(user['id'], pid)
    with contextlib.suppress(Exception):
        _db().run('delete from askcat_kept_models where provider_id = ?', pid)
    return {'ok': True}


@app.route.get('/providers/{pid}/models')
async def provider_models(user, request, pid: int):
    secret, holder = _holder(request)
    row = _provider_row(user, pid)
    key = _key_of(user, row, secret, holder)
    if key is None:
        raise HTTPException(424, 'no key for it here')
    p = _own(row, key)
    try:
        return {'models': await p.models()}
    except ProviderError as e:
        return JSONResponse(e.body(), e.status)
    finally:
        await p.client.aclose()


# ---------- the account's own ChatGPT plan (chatgpt.py) ----------

def _plan_policy() -> str:
    """Who may sign in with ChatGPT here ([askcat] chatgpt_signin, or ASKCAT_CHATGPT_SIGNIN): off, admin (the server's admins only:
    the default, till OpenAI has answered about servers run for others) or all"""
    v = (os.environ.get('ASKCAT_CHATGPT_SIGNIN') or _image_setting('chatgpt_signin') or chatgpt.DEFAULT_POLICY).strip().lower()
    return v if v in chatgpt.POLICIES else chatgpt.DEFAULT_POLICY


def _plan(user, secret, holder):
    """The account's ChatGPT plan as a provider, for this holder: never another account's, never anything else in its place"""
    e = None if chatgpt.allowed(_plan_policy(), user) else chatgpt.plan_error('off')
    k = None if e else chatgpt.key_of(_db(), user['id'], secret, holder)
    if not e and not k and not holder and asking.get():  # (a question from an app's command window: the key as the account's own browser last opened it)
        k = chatgpt.for_windows(_db(), user['id'])
    if not e:
        e = chatgpt.refuses(_db(), user['id']) or (None if k else chatgpt.plan_error('here'))
    if e:  # (said before a run begins, in the plan's own words)
        raise HTTPException(e.status, e.message)
    return chatgpt.ChatGPTPlan(_db(), user['id'], k)


def _plan_view(user, holder):
    return chatgpt.status(_db(), user, holder, _plan_policy())


def _plan_attempt(user, holder, body) -> chatgpt.Attempt:
    a = chatgpt.attempt_of(body.get('attempt'))
    if not a or not a.mine(user, holder):
        raise HTTPException(404, 'no such sign-in')
    return a


async def _plan_finish(a: chatgpt.Attempt, query: str) -> bool:
    """OpenAI's redirect, by the listener or pasted: checked, the code exchanged; kept in the attempt till its page claims it"""
    if a.result is not None:
        return 'tokens' in a.result
    try:
        a.result = await chatgpt.exchange(a, query, _db())
    except chatgpt.SignInError as e:
        if e.why == 'state':  # (not this attempt's: it goes on waiting for its own)
            return False
        a.result = {'error': e.why, 'detail': e.detail}
    except ProviderError:
        a.result = {'error': 'unreachable', 'detail': ''}
    chatgpt.stop(a)
    return 'tokens' in a.result


def _plan_end(a: chatgpt.Attempt, why: str = ''):
    """An attempt over: its listener gone; tokens nobody claimed, ended at OpenAI"""
    chatgpt.stop(a)
    chatgpt._attempts.pop(a.id, None)
    if a.task and not a.task.done() and a.task is not asyncio.current_task():
        a.task.cancel()
    if a.result and 'tokens' in a.result and not a.claimed:
        asyncio.get_running_loop().create_task(chatgpt.revoke(a.result['client_id'], a.result['tokens']['refresh']))


def _plan_out(user, a: chatgpt.Attempt, secret, holder) -> dict:
    if a.result is None:
        if a.gone():
            _plan_end(a)
            return {'step': 'failed', 'error': 'expired'}
        return {'step': 'waiting', 'redirect': a.redirect, 'listening': a.server is not None}
    if 'error' in a.result:
        _plan_end(a)
        return {'step': 'failed', 'error': a.result['error'], 'detail': a.result.get('detail', '')}
    if not accounts.same(_db(), user):
        _plan_end(a)
        raise HTTPException(404, 'no such sign-in')
    k = chatgpt.keep(_db(), a, secret, a.result)
    a.claimed = True
    _plan_end(a)
    _offline.pop((user['id'], chatgpt.NAME), None)
    _known.pop((user['id'], chatgpt.NAME), None)
    return {**_plan_view(user, holder), 'step': 'done', **({'seal': k} if k else {})}


@app.route.get('/chatgpt')
def plan_view(user, request):
    _access(user)
    _, holder = _holder(request)
    return _unsealed(request, _plan_view(user, holder))


@app.route.post('/chatgpt/start')
async def plan_start(user, body, request):
    """A sign-in begun from this browser: the address for it to open (OpenAI's sign-in), and the listener for its way back started"""
    _access(user)
    _need_browser(request)
    secret, holder = _holder(request)
    if not holder:
        raise HTTPException(400, 'a sign-in is begun with X-Askcat-Secret (the browser that keeps it)')
    if not chatgpt.allowed(_plan_policy(), user):
        raise HTTPException(403, chatgpt.plan_error('off').message)
    for old in [x for x in chatgpt._attempts.values() if x.uid == user['id'] or x.gone()]:  # (one at a time for an account)
        _plan_end(old)
    row = _db().one('select * from askcat_chatgpt where user_id = ?', user['id'])
    fresh = body.get('another') is True or not row or not row['client_id']
    a = chatgpt.Attempt(user, holder, None if fresh else row['client_id'], None if fresh else row['subject'])
    await chatgpt.listen(a, _plan_finish)
    chatgpt._attempts[a.id] = a

    async def ends():
        await asyncio.sleep(chatgpt.ATTEMPT + 1)
        _plan_end(a)
    a.task = asyncio.get_running_loop().create_task(ends())
    hint = row['email'] if row and not fresh and row['box'] and row['email'] else ''
    return {'attempt': a.id, 'url': chatgpt.authorize_url(a, chatgpt.host_id(_db()), hint), 'redirect': a.redirect, 'seconds': chatgpt.ATTEMPT}


@app.route.post('/chatgpt/check')
async def plan_check(user, body, request):
    """How the sign-in goes; once OpenAI's answer is in (by the listener), kept for the account and this browser"""
    _need_browser(request)
    secret, holder = _holder(request)
    return _plan_out(user, _plan_attempt(user, holder, body), secret, holder)


@app.route.post('/chatgpt/paste')
async def plan_paste(user, body, request):
    """The address the browser landed on (http://127.0.0.1:<port>/auth/callback?...), pasted: checked strictly, then as the listener does"""
    _need_browser(request)
    secret, holder = _holder(request)
    a = _plan_attempt(user, holder, body)
    if a.result is None:
        try:
            query = chatgpt.query_of_pasted(a, body.get('address'))
        except chatgpt.SignInError as e:
            return {'step': 'waiting', 'error': e.why, 'redirect': a.redirect}
        if not await _plan_finish(a, query) and a.result is None:
            return {'step': 'waiting', 'error': 'state', 'redirect': a.redirect}
    return _plan_out(user, a, secret, holder)


@app.route.delete('/chatgpt/start/{aid}')
async def plan_cancel(user, request, aid: str):
    _need_browser(request)
    _, holder = _holder(request)
    a = chatgpt.attempt_of(aid)
    if a and a.mine(user, holder):
        _plan_end(a)
    return {'ok': True}


@app.route.put('/chatgpt/sealed')
def plan_sealed(user, body, request):
    """The sign-in's key, locked with the vault in this browser, for the account's other browsers (the server can't open it)"""
    _need_browser(request)
    secret, holder = _holder(request)
    sealed = body.get('sealed')
    if not isinstance(sealed, str) or len(sealed) > 16384:
        raise HTTPException(400, 'not a sealed key')
    if not chatgpt.key_of(_db(), user['id'], secret, holder):
        raise HTTPException(409, 'not opened in this browser')
    _db().run('update askcat_chatgpt set sealed = ? where user_id = ?', sealed, user['id'])
    return {'ok': True}


@app.route.put('/chatgpt/here')
def plan_here(user, body, request):
    """The sign-in's key, opened from the vault in this browser: kept for it, if it opens the sign-in"""
    _need_browser(request)
    secret, holder = _holder(request)
    k = body.get('key')
    if not holder or not isinstance(k, str) or len(k) > 200:
        raise HTTPException(400, 'a key, from X-Askcat-Secret\'s browser')
    if chatgpt.opens(_db().one('select * from askcat_chatgpt where user_id = ?', user['id']), k) is None:
        raise HTTPException(409, 'that key doesn\'t open this sign-in: Continue with ChatGPT instead')
    chatgpt.keep_key(_db(), user['id'], secret, holder, k)
    return _plan_view(user, holder)


@app.route.post('/chatgpt/welcomed')
def plan_welcomed(user, request):
    _need_browser(request)
    _db().run('update askcat_chatgpt set welcomed = 1 where user_id = ?', user['id'])
    return {'ok': True}


@app.route.post('/chatgpt/resume')
def plan_resume(user, request):
    """Asked again after the usage limit: OpenAI's next answer says whether it's still reached (no time is guessed)"""
    _, holder = _holder(request)
    _db().run("update askcat_chatgpt set state = '' where user_id = ? and state = 'limit'", user['id'])
    return _plan_view(user, holder)


@app.route.delete('/chatgpt')
async def plan_disconnect(user, request):
    """Signed out: the renewable session ended at OpenAI, then the tokens and every copy of their key cleared here. revoked: true (OpenAI
    said so), false (it didn't: the person can disconnect askcat in ChatGPT's settings)"""
    _need_browser(request)
    secret, holder = _holder(request)
    row = _db().one('select * from askcat_chatgpt where user_id = ?', user['id'])
    revoked = False
    k = chatgpt.key_of(_db(), user['id'], secret, holder)
    t = chatgpt.opens(row, k) if k else None
    if t:
        async with chatgpt._locks.setdefault((id(asyncio.get_running_loop()), user['id']), asyncio.Lock()):
            t = chatgpt.opens(_db().one('select * from askcat_chatgpt where user_id = ?', user['id']), k) or t
            revoked = await chatgpt.revoke(row['client_id'], t['refresh'])
    chatgpt.clear(_db(), user['id'])
    _db().run("update askcat_chatgpt set email = '', name = '', welcomed = 0 where user_id = ?", user['id'])
    _known.pop((user['id'], chatgpt.NAME), None)
    return {'ok': True, 'revoked': revoked}


# ---------- the server's own ----------

def _run_of(uid: int) -> dict:
    """Whether the account's programs may run, and why not: 'container' (in Docker), 'server' (no sandbox here), 'account' (not allowed it), '' (they may)"""
    st = workspace.box(app.core).state
    why = 'container' if st.get('why') == 'container' else 'server' if not st.get('ok') else '' if workspace.of(_db(), uid)['run'] else 'account'
    return {'run': not why, 'run_why': why}


@app.route.get('/server')
async def server_models(user):
    """The server's own LLMs this account may use: each source, whether it answers, and its models allowed."""
    _access(user)
    out = []
    for src in _db().q('select * from askcat_sources order by name'):
        got = await _source_models(src)
        out.append({'name': src['name'], 'up': got is not None, 'models': _allowed(src, got or [])})
    seen = {x['name']: (x['models'] if x['up'] else None) for x in out}
    for g in groups.rows(_db(), None):  # (a group of them: one more, with the models its members have)
        got = await _server_group_models(g, seen)
        out.append({'name': g['name'], 'up': got is not None, 'models': got or [], 'group': groups.members_of(g)})
    st = await local_images()
    if st['url']:
        out.append({'name': LOCAL_IMAGES, 'up': st['up'], 'models': [{'id': 'local', 'name': st['model'] or 'Local pictures'}] if st['up'] else [], 'image': True})
    default = _default_model(out)
    return {'sources': out, 'default': default, 'suits': {'set': suits.set_of(_db(), user['id']), 'now': suits.now(_db(), user['id'], out, default)}, 'web': web_on(), **perm.of(_db(), user['id']), 'changes': True, **_run_of(user['id']),
            'others': _others(user)}  # (next-49: the known companies not connected, for the chat page's model menu: corecat's ModelMenu, as the windows')


def _default_model(sources) -> str | None:
    """The model a new chat starts with, for everyone who hasn't picked one: the admin's, if it's still there; else the first of the
    server's own that takes pictures and sound (gemma4:e4b, say); else the first that sees pictures; else the first. Never the light
    model by itself (it's for small jobs), unless there's no other"""
    mine = [(f"{src['name']}/{m['id']}", set(m.get('input') or (['image'] if m.get('vision') else [])))
            for src in sources if not src.get('image') for m in src['models'] if not embeds(m) and not m.get('too_big')]
    chosen = _db().setting('askcat_default_model')
    if chosen and any(x == chosen for x, _ in mine):
        return chosen
    light = light_model()
    for want in ({'image', 'audio'}, {'image'}, set()):
        for x, takes_ in mine:
            if want <= takes_ and x != light:
                return x
    return mine[0][0] if mine else None


async def _suited(user, kind: str) -> str | None:
    """The model a kind of prompt goes to, for an account (suits.py)"""
    mine = suits.set_of(_db(), user['id']).get(kind)
    if mine:
        return None if mine == 'off' else mine
    if kind == 'draw':
        return f'{LOCAL_IMAGES}/local' if (await local_images())['up'] else None
    src = [{'name': s['name'], 'models': [m for m in _allowed(s, await _source_models(s) or []) if not embeds(m) and not m.get('too_big')]} for s in _db().q('select * from askcat_sources order by name')]
    return suits.by_itself(src, _default_model(src), kind)


@app.route.put('/suits')
def put_suit(user, body, request):
    """{kind, model}: who draws, who sees pictures, who hears sound, for this account: 'auto' (one of the server's own), 'off', or a model"""
    _need_browser(request)
    kind, model = body.get('kind'), body.get('model')
    if kind not in suits.KINDS or not isinstance(model, str) or not (model in ('auto', 'off') or re.fullmatch(r'[a-z0-9][a-z0-9-]{0,23}/\S.{0,180}', model)):
        raise HTTPException(400, f'kind: one of {", ".join(suits.KINDS)}; model: auto, off or <source>/<model>')
    suits.keep(_db(), user['id'], kind, model)
    return {'ok': True}


# ---------- asking: OpenAI's Chat Completions ----------

async def _listed(user, secret, holder, wait: float = 10.0, windows: bool = False) -> tuple[list[tuple[str, list[dict]]], dict]:
    """Every model the account may ask, by its source, as /v1/models (the chat page's model menu) lists them: the server's own sources
    (the admin's pick of each; one not reached, none), their groups and the account's, the account's own providers and its ChatGPT plan
    (only with a key this holder opens), and the server's picture model. With {source: how it's asked} of the server's own. `wait`: seconds
    an outside provider is given to say its models; past a short one, its models as last seen (not marked offline for it). `windows`: for an
    app's command window, with no browser's key: the ChatGPT plan as the account's own browser last opened it (chatgpt.for_windows)"""
    jobs = []
    # (the server's own sources and groups of them, with how each is asked: for their models' context window and the server's default model)
    ours = {src['name']: _kind(src) for src in _db().q('select * from askcat_sources order by name')}
    for g_ in groups.rows(_db(), None):
        ours[g_['name']] = next((ours[m] for m in groups.members_of(g_) if m in ours), 'openai')
    for src in _db().q('select * from askcat_sources order by name'):
        async def one(src=src):
            return src['name'], _allowed(src, await _source_models(src) or [])
        jobs.append(one())
    for g_ in [*groups.rows(_db(), None), *groups.rows(_db(), user['id'])]:  # (the groups: each as one more source, after the server's own)
        async def grouped(g_=g_):
            return g_['name'], (await _server_group_models(g_, {}) if g_['user_id'] is None else await _own_group_models(user, g_, secret, holder)) or []
        jobs.append(grouped())
    for row in _db().q('select * from askcat_providers where user_id = ? order by name', user['id']):
        key = _key_of(user, row, secret, holder, windows=windows)
        if key is None:
            if windows and not holder:
                # (next-49: none held for the windows: its models as last seen (in memory, else as kept by name), else one for it, `locked`:
                # listed, with what to do, never asked)
                async def locked_own(row=row):
                    seen = _known.get((user['id'], row['name']), [])
                    return row['name'], ([{**m, 'locked': True} for m in seen if not m.get('offline')]
                                         or [{'id': m['id'], 'name': m.get('name') or m['id'], 'output': ['text'], **({'caps': m['caps']} if m.get('caps') else {}), 'locked': True} for m in _kept_names(row)]
                                         or [{'id': row['name'], 'name': _company_of(row)[1], 'output': ['text'], 'locked': True}])
                jobs.append(locked_own())
            continue

        async def own(row=row, key=key):
            k = (user['id'], row['name'])
            seen = _offline.get(k)
            if seen and time.monotonic() - seen < OFFLINE_RECHECK:  # (unreachable a moment ago: not asked again yet)
                return row['name'], [{**m, 'offline': True} for m in _known.get(k, [])]
            p = _own(row, key)
            try:
                got = [{**m, **modalities(row['name'], m), **({'edits': True} if EDITS.search(m['id']) else {}), **({'vision': True} if 'image' in modalities(row['name'], m)['input'] else {})} for m in await asyncio.wait_for(p.models(), wait)]
                _known[k] = got
                _offline.pop(k, None)
                _keep_names(row, got)  # (their names, for the windows while no key is held: _kept_names)
                return row['name'], got
            except (ProviderError, asyncio.TimeoutError) as e:
                if isinstance(e, asyncio.TimeoutError) and wait < 10:  # (only slow for a short wait: as last seen)
                    return row['name'], list(_known.get(k, []))
                if isinstance(e, asyncio.TimeoutError) or e.kind == 'unreachable':
                    _offline[k] = time.monotonic()
                    return row['name'], [{**m, 'offline': True} for m in _known.get(k, [])]
                return row['name'], []
            finally:
                await p.client.aclose()
        jobs.append(own())
    if chatgpt.allowed(_plan_policy(), user) and (k := chatgpt.key_of(_db(), user['id'], secret, holder) or (chatgpt.for_windows(_db(), user['id']) if windows and not holder and not chatgpt.refuses(_db(), user['id']) else None)):
        async def plan(k=k):
            p, key = chatgpt.ChatGPTPlan(_db(), user['id'], k), (user['id'], chatgpt.NAME)
            seen = _offline.get(key)
            if seen and time.monotonic() - seen < OFFLINE_RECHECK:
                return chatgpt.NAME, [{**m, 'offline': True} for m in _known.get(key, [])]
            try:
                got = await asyncio.wait_for(p.models(), wait)
                _known[key] = got
                _offline.pop(key, None)
                with contextlib.suppress(Exception):  # (their names, for the windows while no key is held: chatgpt.keep_models)
                    chatgpt.keep_models(_db(), user['id'], got)
                return chatgpt.NAME, got
            except (ProviderError, asyncio.TimeoutError) as e:
                if isinstance(e, asyncio.TimeoutError) and wait < 10:
                    return chatgpt.NAME, list(_known.get(key, []))
                if isinstance(e, asyncio.TimeoutError) or e.kind == 'unreachable':
                    _offline[key] = time.monotonic()
                    return chatgpt.NAME, [{**m, 'offline': True} for m in _known.get(key, [])]
                return chatgpt.NAME, []
            finally:
                await p.client.aclose()
        jobs.append(plan())
    elif windows and not holder and chatgpt.allowed(_plan_policy(), user) and not chatgpt.refuses(_db(), user['id']):
        # (next-49: connected, but no key held for the windows (the server started again since one of the account's browsers opened it):
        # its models as last seen (in memory, else as kept by name: chatgpt.kept_models), else one for the plan, `locked`: listed, with what to do, never asked)
        async def locked_plan():
            kept = chatgpt.kept_models(_db(), user['id'])
            return chatgpt.NAME, ([{**m, 'locked': True} for m in _known.get((user['id'], chatgpt.NAME), [])]
                                  or [{'id': m['id'], 'name': m.get('name') or m['id'], 'output': ['text'], 'plan': True, 'locked': True} for m in kept.get('models') or [] if isinstance(m, dict) and isinstance(m.get('id'), str)]
                                  or [{'id': PLAN_LOCKED, 'name': 'ChatGPT', 'output': ['text'], 'plan': True, 'locked': True}])
        jobs.append(locked_plan())

    async def pictures():
        st = await local_images()
        if not st['up']:
            return LOCAL_IMAGES, []
        return LOCAL_IMAGES, [{'id': 'local', 'name': st['model'] or 'Local pictures', 'image': True, 'input': ['text'], 'output': ['image'], **({'edits': True} if st['edits'] else {}), **({'picture_model': st['model']} if st['model'] else {})}]
    jobs.append(pictures())
    return list(await asyncio.gather(*jobs)), ours


@app.route.get('/v1/models')
async def v1_models(user, request):
    _access(user)
    secret, holder = _holder(request)
    now = int(time.time())
    got, ours = await _listed(user, secret, holder)
    data = []
    default = _default_model([{'name': name, 'models': models} for name, models in got if name in ours])  # (as /server says it, for askcat-web)
    ext_seen: dict = {}
    ext_of = lambda n: ext_seen[n] if n in ext_seen else ext_seen.setdefault(n, (False, n) if n == LOCAL_IMAGES else _external_of(user, n))
    for name, models in got:
        for m in models:
            window = await _window_of(name, m, ours)
            data.append({'id': f"{name}/{m['id']}", 'object': 'model', 'created': now, 'owned_by': name, 'name': m['name'],
                         **{k: m[k] for k in ('image', 'edits', 'picture_model', 'vision', 'caps', 'input', 'output', 'offline', 'no_tools', 'plan', 'too_big') if m.get(k)},
                         **({'context_window': window} if window else {}), **({'default': True} if f"{name}/{m['id']}" == default else {}),
                         **({'server': True} if _lane(f"{name}/{m['id']}") else {}),  # (`server`: one of the server's own: given the apps' tools picked for each question, apppicks.py)
                         **({'external': True, 'provider': ext_[1]} if (ext_ := ext_of(name))[0] else {}),  # (it runs outside the server: the page warns as it's picked)
                         **({'embedding': True} if embeds(m) else {})})  # (it embeds: for /v1/embeddings, not a chat)
    return {'object': 'list', 'data': data}


# ---------- the models an app's command window may pick (corecat 1.13's GET /api/<app>/_ask/models: ask.py's Asks.models) ----------
ASK_MODELS_MOST, ASK_WAIT, ASK_ID_MOST, ASK_LABEL_MOST = 50, 3.0, 200, 80
PLAN_LOCKED = 'chatgpt'  # (the one ChatGPT plan model listed, locked, while none of its models is known since the server started)
LOCKED_SAID = {'en': 'Open askcat once in the browser where you connected ChatGPT to use it here', 'ko': 'ChatGPT를 연결한 브라우저에서 askcat을 한 번 열면 쓸 수 있어요'}  # (only that browser holds the plan's key)
KEY_LOCKED_SAID = {'en': 'Open askcat once in the browser where you added your {name} key to use it here', 'ko': '{name} 키를 넣은 브라우저에서 askcat을 한 번 열면 쓸 수 있어요'}  # (next-49: an own provider's, likewise)


def answers(m: dict) -> bool:
    """A model in the chat page's menu that can answer a question now: one that writes (not one that embeds, nor a picture model), reached, and fitting
    this server"""
    return not embeds(m) and not m.get('image') and not m.get('offline') and not m.get('too_big') and 'text' in (m.get('output') or ['text'])


# (each model's `provider` in the command window: the heading the chat page's model menu gives its source (Composer.tsx's ModelPicker; i18n.ts
# serverModels, serversText.ts serverModelsOf and serverGroupOf, i18n.ts planGroup and myModels), in the page's language when corecat's GET
# _ask/models?lang= gives it (1.13.0), else the one the person's last question here came in (a command window's or a chat's), else English)
ASK_GROUPS = {'en': {'server': 'This server’s', 'on': 'This server’s, on {name}', 'group': 'This server’s, {name}: servers together', 'plan': 'ChatGPT', 'mine': 'Mine: {name}'},
              'ko': {'server': '이 서버의 모델', 'on': '이 서버의 모델, {name}', 'group': '이 서버의 모델, {name}: 서버 함께 쓰기', 'plan': 'ChatGPT 계정', 'mine': '내 키: {name}'}}
_lang_seen: dict[int, str] = {}  # (account -> 'en' or 'ko': the language of its last question, for ASK_GROUPS)


def saw_lang(uid, lang) -> None:
    if lang in ASK_GROUPS:
        _lang_seen[uid] = lang


def _outside(base: str) -> bool:
    """A model server's address is outside the server's own computer and network (a provider's API, not another computer of the
    person's): what's asked of it leaves the server. Empty (the server's Ollama): its own"""
    import ipaddress
    from urllib.parse import urlsplit
    if not base:
        return False
    try:
        host = (urlsplit(base if '//' in base else f'//{base}').hostname or '').lower().rstrip('.')
    except ValueError:
        return True
    if not host or host == 'localhost' or '.' not in host or host.endswith(('.local', '.lan', '.home', '.internal', '.localhost', '.ts.net')):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return not (ip.is_private or ip.is_loopback or ip.is_link_local)


# (next-49: the companies whose APIs askcat knows (api.ts's PRESETS, by the same ids): a connected one's models are headed by its name in the
# command windows' menu (`group` 'cloud'); one not connected is offered there (`others`), opening askcat's Settings at its step)
COMPANIES = [('openai', 'OpenAI', 'api.openai.com'), ('anthropic', 'Anthropic', 'api.anthropic.com'), ('gemini', 'Google', 'generativelanguage.googleapis.com'),
             ('mistral', 'Mistral', 'api.mistral.ai'), ('deepseek', 'DeepSeek', 'api.deepseek.com'), ('xai', 'xAI', 'api.x.ai'), ('groq', 'Groq', 'api.groq.com')]
OTHERS_MOST = 20


def _company_of(row) -> tuple[str | None, str]:
    """(a known company's id, or None; the name it's shown by) for one of the account's own providers, by its address"""
    from urllib.parse import urlsplit
    base = row['base'] or DEFAULT_BASE.get(row['kind'], '')
    try:
        host = (urlsplit(base if '//' in base else f'//{base}').hostname or '').lower()
    except ValueError:
        host = ''
    for cid, name, h in COMPANIES:
        if host == h or host.endswith('.' + h):
            return cid, name
    if row['kind'] == 'anthropic' and not host:
        return 'anthropic', 'Anthropic'
    return None, row['name']


def _others(user) -> list[dict]:
    """The known companies the account hasn't connected, each with how it's connected ('key': an API key; 'signin': ChatGPT's sign-in) and
    where in askcat (corecat's window opens askcat at #<connect>)"""
    have = {_company_of(r)[0] for r in _db().q('select * from askcat_providers where user_id = ?', user['id'])}
    out = []
    if chatgpt.allowed(_plan_policy(), user) and not _db().one('select 1 from askcat_chatgpt where user_id = ?', user['id']):
        out.append({'provider': 'chatgpt', 'name': 'ChatGPT', 'how': 'signin', 'connect': 'settings/providers/chatgpt'})
    out += [{'provider': cid, 'name': name, 'how': 'key', 'connect': f'settings/providers/{cid}'} for cid, name, _ in COMPANIES if cid not in have]
    return out[:OTHERS_MOST]


def _external_of(user, name: str) -> tuple[bool, str]:
    """(whether a source's models run outside the server, its provider's name to the person): the ChatGPT plan; the account's own
    providers (OpenAI, Anthropic, else as the person named it); a group (outside if any member is); the server's own sources"""
    if name == chatgpt.NAME:
        return True, 'ChatGPT'
    row = _db().one('select * from askcat_providers where user_id = ? and name = ?', user['id'], name)
    if row:
        return _outside(row['base'] or DEFAULT_BASE.get(row['kind'], '')), _company_of(row)[1]
    g = groups.find(_db(), user['id'], name) or groups.find(_db(), None, name)
    if g:
        return any(_external_of(user, m)[0] for m in groups.members_of(g) if m != name), name
    src = _db().one('select * from askcat_sources where name = ?', name)
    if src:
        return _outside(src['base']), 'Ollama' if name == 'ollama' else name
    return False, name


def _group_label(user, name: str, ours: dict, lang: str) -> str:
    w = ASK_GROUPS.get(lang) or ASK_GROUPS['en']
    if name == chatgpt.NAME:
        return w['plan']
    if groups.find(_db(), None, name) or groups.find(_db(), user['id'], name):
        return w['group'].format(name=name)
    if name in ours:
        return w['server'] if name == 'ollama' else w['on'].format(name=name)
    return w['mine'].format(name=name)


EFFORTS = perm.EFFORTS  # (next-49: how hard a model thinks, as the command window offers it: the chat page's own levels)


async def ask_models(user, secret=None, holder=None, lang=None) -> dict:
    """{models: [{id, name, provider, default}], default}: the chat page's own list (_listed), only those that can answer for this person now (`answers`),
    the default's heading first, ASK_MODELS_MOST at most. From an app's page no browser's key comes (ask._request), so the account's own providers
    and its ChatGPT plan are there as one of its browsers or agents last opened their keys (next-49: _held, chatgpt.for_windows), else listed
    locked. `group`: 'cloud' (a company's API or plan, headed by its name) or 'server'. `others`: known companies not connected (_others). `external`: it runs outside the server (corecat's window warns as it's picked). `default`: what the command window answers with today, the account's
    "Model for questions from the apps" (suits' `ask`) if it's in the list, else the server's default of those, else the first; none: ask is off, or
    nothing answers"""
    if suits.set_of(_db(), user['id']).get('ask') == 'off':
        return {'models': [], 'default': None, 'others': []}
    got, ours = await _listed(user, secret, holder, wait=ASK_WAIT, windows=True)
    lang = lang if lang in ASK_GROUPS else _lang_seen.get(user['id'], 'en')
    out, seen = [], set()
    ext_seen: dict = {}
    ext_of = lambda n: ext_seen[n] if n in ext_seen else ext_seen.setdefault(n, _external_of(user, n))
    for name, models in got:
        for m in models:
            mid = f"{name}/{m['id']}"
            if name == LOCAL_IMAGES or mid in seen or len(mid) > ASK_ID_MOST or not answers(m):
                continue
            seen.add(mid)
            ext, said = ext_of(name)
            # (next-49: `group`: 'cloud' for a company's API or plan, headed by the company's name (the plan as before); 'server' for the rest)
            heading = _group_label(user, name, ours, lang) if not ext or name == chatgpt.NAME else said
            out.append({'id': mid, 'name': (str(m.get('name') or m['id']).strip() or m['id'])[:ASK_LABEL_MOST], 'provider': heading[:ASK_LABEL_MOST],
                        'group': 'cloud' if ext else 'server',
                        'external': ext,  # (corecat's window: a mark, and a warning as it's picked; `provider` its heading)
                        # (next-49: the reasoning levels it takes: a model of Ollama's that says it thinks, the ChatGPT plan's; none: it's not asked to)
                        **({'effort': list(EFFORTS)} if 'thinking' in (m.get('caps') or ()) or m.get('plan') else {}),
                        # (the ChatGPT plan with no key held for the windows: shown, with why and where to open askcat, never picked)
                        **({'locked': True, 'reason': (LOCKED_SAID.get(lang, LOCKED_SAID['en']) if name == chatgpt.NAME else KEY_LOCKED_SAID.get(lang, KEY_LOCKED_SAID['en']).format(name=said)), 'open': agents.web_of(app.core.config) + '/'} if m.get('locked') else {})})
    mine = suits.set_of(_db(), user['id']).get('ask')
    server = _default_model([{'name': n, 'models': [m for m in ms if answers(m)]} for n, ms in got if n in ours])
    usable = {x['id'] for x in out if not x.get('locked')}
    default = next((x for x in (mine, server) if x in usable), next((x['id'] for x in out if not x.get('locked')), None))
    # (the default's heading first, the default first in it: corecat's window makes a heading of each run of one `provider`)
    first = next((x['provider'] for x in out if x['id'] == default), None)
    heads = list(dict.fromkeys(x['provider'] for x in out))
    out.sort(key=lambda x: (x['provider'] != first, heads.index(x['provider']), x['id'] != default))
    return {'models': [{**x, 'default': x['id'] == default} for x in out[:ASK_MODELS_MOST]], 'default': default, 'others': _others(user)}


async def _window_of(source: str, m: dict, ours: dict) -> int | None:
    """A model's context window, as /v1/models says it (for agents that size what they send by it: Codex): a model of the server's own
    Ollama (or another computer's, or a group of them), what askcat really has it read at once (context_of); another's, what its provider
    says (providers' `context`), else not known (None)"""
    if source == LOCAL_IMAGES or m.get('image'):
        return None
    if ours.get(source) == 'ollama':
        return await context_of(m['id'])
    n = m.get('context')
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else None


def _asked(user, body, request) -> tuple[str, asyncio.Queue, asyncio.Task]:
    """A Chat Completions request put under way, the one path every way of asking from outside takes (the keys, the account's pace, the
    model's lane and the GPU's turn, usage kept): (the model as named, the chunks as they come (then None, or a ProviderError), the task)"""
    rpm = _access(user)
    _pace(user, rpm)
    secret, holder = _holder(request)
    if not isinstance(body.get('messages'), list) or not body['messages']:
        raise HTTPException(400, 'messages: a list')
    model = body.get('model')
    provider, own_name = _resolve(user, model, secret, holder)
    req = {**body, 'model': own_name}
    lane, began, usage, got = _lane(model), time.monotonic(), None, asyncio.Queue()

    def begins():
        nonlocal began
        began = time.monotonic()

    async def feed():
        """The answer, piece by piece into `got`, its end (None) or what went wrong last"""
        nonlocal usage
        try:
            async with contextlib.aclosing(_in_turn(user, lane, lambda: provider.stream(req), None, _session(request), begins)) as it:
                async for c in it:
                    c['model'] = model  # (as the agent named it)
                    usage = c.get('usage') or usage
                    got.put_nowait(c)
            got.put_nowait(None)
        except ProviderError as e:
            got.put_nowait(e)
        except gate.Full:
            got.put_nowait(ProviderError(429, f'{gate.MOST} answers of this account are waiting already: let one finish first', 'rate_limit'))
        except asyncio.CancelledError:
            got.put_nowait(ProviderError(503, 'called off', 'stopped'))
            raise
        except Exception as e:
            got.put_nowait(ProviderError(500, f'askcat failed: {type(e).__name__}'))
        finally:
            await provider.client.aclose()
            _record_usage(user['id'], model, usage, time.monotonic() - began, user)

    fed = asyncio.create_task(feed())
    _under_way(user, fed)
    return model, got, fed


@app.route.post('/v1/chat/completions', max_body=MAX_BODY)
async def v1_chat(user, body, request):
    model, got, fed = _asked(user, body, request)
    streams = bool(body.get('stream'))

    async def whole():
        """The answer in one piece"""
        async def each():
            while (c := await got.get()) is not None:
                if isinstance(c, ProviderError):
                    raise c
                yield c
        return await collect(each())

    # (the first piece is awaited before answering: a refusal comes back as an error status, not as a stream. Not for long: an agent kept
    # waiting (its turn, a model being loaded) is told nothing has died, by a line that says nothing (blanks, before an answer in one piece))
    if streams:
        try:
            first = await asyncio.wait_for(got.get(), KEEP_ALIVE)
        except asyncio.TimeoutError:
            first = WAITS
        if isinstance(first, ProviderError):
            return JSONResponse(first.body(), first.status)

        async def events():
            c = first
            try:
                while c is not None:
                    if c is WAITS:
                        yield ': waiting\n\n'
                    else:
                        yield f'data: {json.dumps(c.body() if isinstance(c, ProviderError) else c)}\n\n'
                        if isinstance(c, ProviderError):
                            break
                    try:
                        c = await asyncio.wait_for(got.get(), KEEP_ALIVE)
                    except asyncio.TimeoutError:
                        c = WAITS
                yield 'data: [DONE]\n\n'
            finally:
                fed.cancel()  # (the agent gone: its place is another's)

        return StreamingResponse(events(), media_type='text/event-stream', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})

    answer = asyncio.create_task(whole())
    await asyncio.wait([answer], timeout=KEEP_ALIVE)
    if answer.done():
        try:
            return answer.result()
        except ProviderError as e:
            return JSONResponse(e.body(), e.status)

    async def blanks():
        try:
            while not answer.done():
                yield ' '
                await asyncio.wait([answer], timeout=KEEP_ALIVE)
            try:
                yield json.dumps(answer.result())
            except ProviderError as e:
                yield json.dumps(e.body())
        finally:
            fed.cancel()
            answer.cancel()

    return StreamingResponse(blanks(), media_type='application/json', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})


KEEP_ALIVE = 10.0  # (seconds)
WAITS = object()


# ---------- embeddings: OpenAI's /v1/embeddings, and the same for the server's other apps (the bus's `embed`) ----------
# Any embedding model a source of the server's or an account's own provider has (Ollama's /api/embed, OpenAI's /embeddings), named as
# chats name theirs (<source>/<model>); none named: the admin's default, else the first of the server's own. Never pulled. Limits a call:
EMBED_TEXTS = 256  # (texts)
EMBED_CHARS = 1_000_000  # (characters, all of them together)
EMBED_TIMEOUT = 120.0
EMBED_SETTING = 'askcat_embed_model'
EMBED_KEEP, EMBED_KEEP_MOST = 30, 600  # (seconds the server's Ollama keeps an embedding model loaded after a call: by default, and at most as asked)
_loop: dict = {'main': None}  # (the server's own event loop, known as it starts (_on_start): where the bus's `embed` takes the model's turn)
_tool_calls = {'n': 0}  # (the apps' tools being called now for outside programs, /tools/call)


def _busy() -> int:
    """The chat and tool runs going now: told with every `embed` answer, for an app indexing in batches to go slower"""
    return sum(1 for r in list(_runs.values()) if not r.get('done')) + _tool_calls['n']


def _keep_alive(x) -> str:
    """An embed call's keep_alive for the server's Ollama: the body's seconds (a number, or "45s", "2m"), within EMBED_KEEP_MOST; else EMBED_KEEP"""
    n = None
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        n = x
    elif isinstance(x, str) and (m := re.fullmatch(r'\s*(\d{1,6})\s*([sm]?)\s*', x)):
        n = int(m.group(1)) * (60 if m.group(2) == 'm' else 1)
    n = EMBED_KEEP if n is None or n < 0 else min(int(n), EMBED_KEEP_MOST)
    return f'{n}s'


def _on_start(core):
    """The server's event loop, known as it starts (its lifespan): the bus's `embed`, asked on a thread, always takes the model's turn there"""
    router = getattr(getattr(core, 'app', None), 'router', None)
    inner = getattr(router, 'lifespan_context', None)
    if inner is None:
        return

    @contextlib.asynccontextmanager
    async def life(a):
        _loop['main'] = asyncio.get_running_loop()
        async with inner(a) as st:
            yield st
    router.lifespan_context = life


def embed_limits() -> dict:
    return {'texts': EMBED_TEXTS, 'chars': EMBED_CHARS}


def _embed_texts(given) -> list[str]:
    """The texts asked: one, or a list of them, within the limits (ValueError: what's wrong, with the limits)"""
    texts = [given] if isinstance(given, str) else given
    says = f'a text or a list of 1 to {EMBED_TEXTS} texts, {EMBED_CHARS:,} characters in all'
    if not isinstance(texts, list) or not texts or not all(isinstance(t, str) for t in texts):
        raise ValueError(f'input: {says}')
    if len(texts) > EMBED_TEXTS:
        raise ValueError(f'{len(texts)} texts: at most {EMBED_TEXTS} a call ({says})')
    n = sum(len(t) for t in texts)
    if n > EMBED_CHARS:
        raise ValueError(f'{n:,} characters: at most {EMBED_CHARS:,} a call, all the texts together ({says})')
    if not all(t.strip() for t in texts):
        raise ValueError(f'an empty text has no embedding ({says})')
    return texts


async def _embed_model(model) -> str:
    """The model named, else the admin's default embedding model, else the first of the server's own that embeds"""
    if model is not None:
        if not isinstance(model, str) or '/' not in model or len(model) > 200:
            raise ValueError('model: <source>/<model>, one that embeds (/v1/models marks them `embedding`)')
        return model
    if chosen := _db().setting(EMBED_SETTING):
        return chosen
    for src in _db().q('select * from askcat_sources order by name'):
        for m in _allowed(src, await _source_models(src) or []):
            if m.get('embedding'):
                return f"{src['name']}/{m['id']}"
    raise ValueError("no model named, and the server has no embedding model: name one (/v1/models marks them `embedding`), or the admin sets one in Server settings")


async def _embed(user, given, model, secret, holder, session='', lanes=True, low=False, keep_alive=None) -> tuple[str, list[list[float]], int]:
    """The one path all ways take (/v1/embeddings, the bus's `embed`, the apps' tools picked for a question): (the model, the vectors in order,
    tokens read). `low`: a batch, after everybody's answers (gate.py); `keep_alive`: as the request says (_keep_alive). ValueError: the
    request's; HTTPException, ProviderError: as for chats"""
    texts = _embed_texts(given)
    model = await _embed_model(model)
    provider, own_name = _resolve(user, model, secret, holder)
    lane = _lane(model) if lanes else None
    began, tokens, done = time.monotonic(), 0, False
    try:
        if isinstance(provider, groups.Group) or not hasattr(provider, 'embed'):
            raise ProviderError(400, f'{model.partition("/")[0]} is a group of servers: name one of its servers for embeddings' if isinstance(provider, groups.Group) else f'{model} has no embeddings', 'no_embeddings')
        async with turns.turn(lane, user['id'], None, session, low=low) if lane else contextlib.nullcontext():
            try:
                kept = {'keep_alive': _keep_alive(keep_alive)} if isinstance(provider, Ollama) else {}
                vectors, tokens = await asyncio.wait_for(provider.embed(own_name, texts, **kept), EMBED_TIMEOUT)
            except asyncio.TimeoutError:
                raise ProviderError(504, f'{model} gave no embeddings in {int(EMBED_TIMEOUT)} s', 'timeout') from None
        done = True
        return model, vectors, tokens or sum(len(t) for t in texts) // 4
    finally:
        await provider.client.aclose()
        if done:
            _record_usage(user['id'], model, {'prompt_tokens': tokens}, time.monotonic() - began, user)


@app.route.post('/v1/embeddings', max_body=MAX_BODY)
async def v1_embeddings(user, body, request):
    """OpenAI's Embeddings: {input: a text or a list of them, model?, encoding_format?: float | base64}. The same tokens and scopes as
    /v1/chat/completions (reading is enough), the same pace"""
    _loop['main'] = asyncio.get_running_loop()
    _pace(user, _access(user))
    secret, holder = _holder(request)
    fmt = body.get('encoding_format') or 'float'
    if fmt not in ('float', 'base64'):
        raise HTTPException(400, "encoding_format: 'float' or 'base64'")
    try:
        model, vectors, tokens = await _embed(user, body.get('input'), body.get('model'), secret, holder, _session(request), low=True, keep_alive=body.get('keep_alive'))
    except ValueError as e:
        return JSONResponse({'error': {'message': str(e), 'type': 'invalid_request_error', 'limits': embed_limits()}}, 400)
    except ProviderError as e:
        return JSONResponse(e.body(), e.status)
    import struct
    packed = (lambda v: base64.b64encode(struct.pack(f'<{len(v)}f', *v)).decode()) if fmt == 'base64' else (lambda v: v)
    return {'object': 'list', 'data': [{'object': 'embedding', 'index': i, 'embedding': packed(v)} for i, v in enumerate(vectors)], 'model': model,
            'usage': {'prompt_tokens': tokens, 'total_tokens': tokens}}


@app.answer('embed')
def bus_embed(user, body, frm=None):
    """The server's other apps' embeddings (corecat's plugins.ask('askcat', 'embed', user, {texts, model?, keep_alive?})), the same path as
    /v1/embeddings: {model, dims, vectors, limits, busy}. `busy`: the chat and tool runs going now (an app indexing in batches goes slower
    then); `texts: []` answers just {busy, limits}. Always in the model's turn on the server's loop, after everybody's answers (a chat waiting
    goes before the next batch), with a short keep_alive. The server's models only (an app holds none of the person's keys). Wrong: an
    exception that says why and the limits. Logged: who asked, how many and how much, never the texts"""
    body = body if isinstance(body, dict) else {}
    texts, n = body.get('texts'), 0
    if texts == []:
        return {'busy': _busy(), 'limits': embed_limits()}
    try:
        if not isinstance(texts, list):
            raise ValueError(f'texts: a list of 1 to {EMBED_TEXTS} texts, {EMBED_CHARS:,} characters in all')
        n = sum(len(t) for t in texts if isinstance(t, str))
        _pace(user, _access(user))
        main = _loop['main'] or turns.loop
        try:
            here = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        asked = lambda lanes: _embed(user, texts, body.get('model'), None, None, lanes=lanes, low=True, keep_alive=body.get('keep_alive'))
        if main is not None and main.is_running() and here is not main:  # (a worker thread: asked on the server's loop, in the model's turn)
            import concurrent.futures
            fut = asyncio.run_coroutine_threadsafe(asked(True), main)
            try:
                model, vectors, _ = fut.result(EMBED_TIMEOUT + 30)
            except concurrent.futures.TimeoutError:
                fut.cancel()
                raise ProviderError(504, f'no turn at the model in {int(EMBED_TIMEOUT) + 30} s: the server is busy ({_busy()} runs going); try again later', 'busy') from None
        else:  # (on the server's loop itself, which can't wait for itself; or no loop known: on one of its own, without the turn)
            print(f'askcat: embed for {frm or "an app"}: asked on the server\'s own loop, so not in the model\'s turn')
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(1) as ex:
                model, vectors, _ = ex.submit(asyncio.run, asked(False)).result(EMBED_TIMEOUT + 30)
    except HTTPException as e:
        print(f'askcat: embed for {frm or "an app"}: {len(texts) if isinstance(texts, list) else 0} texts, {n} characters: refused ({e.status_code})')
        raise RuntimeError(f'askcat could not embed: {e.detail} (limits: {EMBED_TEXTS} texts, {EMBED_CHARS:,} characters a call)') from None
    except (ValueError, ProviderError) as e:
        print(f'askcat: embed for {frm or "an app"}: {len(texts) if isinstance(texts, list) else 0} texts, {n} characters: refused')
        raise (ValueError if isinstance(e, ValueError) else RuntimeError)(f'askcat could not embed: {getattr(e, "message", None) or e} (limits: {EMBED_TEXTS} texts, {EMBED_CHARS:,} characters a call)') from None
    print(f'askcat: embed for {frm or "an app"}: {len(texts)} texts, {n} characters, {model}')
    return {'model': model, 'dims': len(vectors[0]) if vectors else 0, 'vectors': vectors, 'limits': embed_limits(), 'busy': _busy()}


@app.route.post('/v1/responses', max_body=MAX_BODY)
async def v1_responses(user, body, request):
    """OpenAI's Responses API, as much as coding agents use (responses.py), asked through the same path as /v1/chat/completions"""
    model = body.get('model')
    try:
        req, custom, spaces = responses.to_chat(body, model)
    except ProviderError as e:
        return JSONResponse(e.body(), e.status)
    if not req['messages']:
        raise HTTPException(400, 'input: a string or a list of items')
    model, got, fed = _asked(user, req, request)
    out = responses.Answer(model, custom, body, spaces)
    try:
        first = await asyncio.wait_for(got.get(), KEEP_ALIVE) if body.get('stream') else await got.get()
    except asyncio.TimeoutError:
        first = WAITS
    if isinstance(first, ProviderError):  # (refused before anything: an error status, as /v1/chat/completions)
        return JSONResponse(first.body(), first.status)

    async def chunks():
        c = first
        while True:
            if c is None or isinstance(c, ProviderError):
                yield c
                return
            yield c
            try:
                c = await asyncio.wait_for(got.get(), KEEP_ALIVE)
            except asyncio.TimeoutError:
                c = WAITS

    if not body.get('stream'):
        try:
            async for c in chunks():
                if isinstance(c, ProviderError):
                    return JSONResponse(c.body(), c.status)
                if c is not None and c is not WAITS:
                    for _ in out.feed(c):
                        pass
            for _ in out.end():
                pass
            return out.response
        finally:
            fed.cancel()

    async def events():
        try:
            for e in out.begin():
                yield responses.event(*e)
            async for c in chunks():
                if c is WAITS:
                    yield ': waiting\n\n'
                elif isinstance(c, ProviderError):
                    for e in out.failed(c):
                        yield responses.event(*e)
                elif c is None:
                    for e in out.end():
                        yield responses.event(*e)
                else:
                    for e in out.feed(c):
                        yield responses.event(*e)
        finally:
            fed.cancel()

    return StreamingResponse(events(), media_type='text/event-stream', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})


# ---------- asking from askcat-web: a run, told over the bus ----------
# A page reaches the server through the hub, which answers each request whole (and gives up after 30 s): no stream. So the page starts
# a run (POST /chat), and its text comes as it's written over the bus (the account's hubs: 'chat' messages from core, a few a second),
# and, the bus away, by asking (GET /chat/{run}?after=n). A run is kept a while in memory once done; stopped by POST /chat/{run}/stop.
RUN_ID = re.compile(r'^[A-Za-z0-9-]{8,64}\Z')
RUN_KEEP = 600.0   # (seconds a run is kept after it ends)
TELL_EVERY = 0.25  # (seconds between the bus messages of a run)
_runs: dict[tuple[int, str], dict] = {}
# (set by ask.py around a question from another app's page: (its app, how its pages are told), for the answer that begins)
asking: contextvars.ContextVar = contextvars.ContextVar('asking', default=None)


def _tell(uid, run, body):
    if (r := _runs.get((uid, run))) and r.get('frm'):  # (a question from another app's page: that app's pages told too)
        with contextlib.suppress(Exception):
            r['frm'][1](run, window.units(r['text']))
    post = getattr(app.core, 'bus_post', None)
    if post:
        try:
            post(uid, {'from': 'core', 'to': 'askcat', 'type': 'chat', 'id': secrets.token_hex(8), 'body': {'run': run, **body}})
        except Exception:
            pass


def _sweep_runs():
    now = time.monotonic()
    for k, r in list(_runs.items()):
        if r['done'] and now - r['ended'] > RUN_KEEP:
            del _runs[k]


async def _pick_tools(user, specs: list[dict], words: list[str], used: set, session: str) -> tuple[list[dict], str]:
    """The apps' tools a question to one of the server's own models is given (apppicks.py), by the admin's default embedding model, in its
    turn as a chat's: within apppicks.WAIT, else (as with no embedding model) every tool that reads. (The tools, how: apppicks.pick)"""
    async def embed(model, texts):
        out = []
        for i in range(0, len(texts), EMBED_TEXTS):
            out += (await _embed(user, texts[i:i + EMBED_TEXTS], model, None, None, session))[1]
        return out
    try:
        got, how = await asyncio.wait_for(apppicks.pick(specs, words, used, lambda: _embed_model(None), embed), apppicks.WAIT)
    except asyncio.TimeoutError:
        print(f"askcat: the apps' tools for a question could not be chosen by meaning in {apppicks.WAIT:.0f} s: all their tools that read are given")
        got, how = apppicks.reads(specs), 'reads'
    return got, how


async def _tool_scores(user, specs: list[dict], words: list[str], session: str) -> dict | None:
    """How near the question each of the apps' tools is (apppicks.tool_scores), within apppicks.WAIT; None: not known"""
    async def embed(model, texts):
        out = []
        for i in range(0, len(texts), EMBED_TEXTS):
            out += (await _embed(user, texts[i:i + EMBED_TEXTS], model, None, None, session))[1]
        return out
    try:
        return await asyncio.wait_for(apppicks.tool_scores(specs, words, lambda: _embed_model(None), embed), apppicks.WAIT)
    except asyncio.TimeoutError:
        print(f"askcat: the apps' tools could not be ranked by meaning in {apppicks.WAIT:.0f} s: those that read are given")
        return None


async def _near_question(user, docs: attach.Docs, words: list[str], session: str, context: int | None = None) -> list[tuple]:
    """The passages of the chat's files nearest the newest question by meaning (the admin's default embedding model, bge-m3 on the dev
    server: it reads Korean and English alike), nearest first, for a file given in part (attach.Docs.block). Those embedded within
    apppicks.WAIT; the rest go on being embedded in the background, for the next question (attach.Near)"""
    asked = next((w for w in reversed(words) if isinstance(w, str) and w.strip()), '')
    if not asked:
        return []
    try:
        model = await _embed_model(None)

        async def embed(texts, low=False):
            return (await _embed(user, texts, model, None, None, session, low=low))[1]
        return await attach.NEAR.nearest(docs, asked, model, embed, apppicks.WAIT, docs.shown_guess(context) if context else None)
    except Exception as e:  # (none to be had: the file's first pages and the tool, as they are)
        print(f'askcat: the passages of a file nearest a question could not be found ({type(e).__name__})')
        return []


async def _pick_skills(user, got: list[dict], words: list[str], session: str, apps=(), seen: dict | None = None) -> tuple[list[dict], list[dict]]:
    """The apps' skills told with a question to one of the server's own models, and those past the gate, to be put inline
    (apppicks.pick_skills: `apps`, those the question's tools come from), within apppicks.WAIT; else all told, none inline"""
    async def embed(model, texts):
        out = []
        for i in range(0, len(texts), EMBED_TEXTS):
            out += (await _embed(user, texts[i:i + EMBED_TEXTS], model, None, None, session))[1]
        return out
    try:
        told_, _, gated = await asyncio.wait_for(apppicks.pick_skills(got, words, lambda: _embed_model(None), embed, apps, seen), apppicks.WAIT)
        return told_, gated
    except asyncio.TimeoutError:
        print(f"askcat: the apps' skills for a question could not be chosen by meaning in {apppicks.WAIT:.0f} s: all of them are told")
        return got, []


async def _question_fits(user, words: list[str], session: str) -> bool:
    """Whether a question to one of the server's own models is given ask_person (question.py): near what wants the person's choice first
    (apppicks.asks), by the admin's default embedding model in its turn, within apppicks.WAIT; else not"""
    async def embed(model, texts):
        out = []
        for i in range(0, len(texts), EMBED_TEXTS):
            out += (await _embed(user, texts[i:i + EMBED_TEXTS], model, None, None, session))[1]
        return out
    try:
        return await asyncio.wait_for(apppicks.asks(words, lambda: _embed_model(None), embed), apppicks.WAIT)
    except asyncio.TimeoutError:
        print(f'askcat: whether to give ask_person could not be told by meaning in {apppicks.WAIT:.0f} s: not given')
        return False


@app.route.post('/chat', max_body=MAX_BODY)
async def start_chat(user, body, request):
    """{run, model, messages, ..., keep?}: the answer comes over the bus, and from GET /chat/{run}. `keep` {chat, turn: {id, at}}: the
    chat's record (corecat's sync, askcat's chats) gets the answer once it's finished, from the server itself: kept even if the page that
    asked has gone meanwhile (closed, reloaded). The page sends the same change too: kept once (by its id), whichever comes first."""
    rpm = _access(user)
    frm = asking.get()  # (a question from another app's page: ask.py)
    run = body.get('run')
    if not isinstance(run, str) or not RUN_ID.match(run):
        raise HTTPException(400, 'run: an id of the page\'s')
    if (user['id'], run) in _runs:
        raise HTTPException(409, 'that run is there already')
    lane = _lane(body.get('model'))
    _room(user, lane)
    _pace(user, rpm)
    secret, holder = _holder(request)
    if not isinstance(body.get('messages'), list) or not body['messages']:
        raise HTTPException(400, 'messages: a list')
    if not frm:  # (next-49: askcat's own chat box: a question typed "/name …" asks the skill's prompt, filled (slash.py); a window's is filled in ask.py)
        body['messages'] = await asyncio.to_thread(_skills_asked, user, body['messages'])
    provider, own_name = _resolve(user, body.get('model'), secret, holder)
    keep = _keep_of(body.get('keep'))
    if isinstance(provider, groups.Group) and keep:  # (a group: the chat stays where it was answered last, when it can)
        provider.chat = keep['chat']
    temp = body.get('temp') is True and not keep  # (of a temporary chat: nothing of it is kept, unless the person keeps the chat meanwhile)
    before = body.get('continues')  # (an answer that was cut off, to be carried on: what there is of it)
    if before is not None and (not isinstance(before, str) or not before.strip() or len(before) > 2_000_000):
        raise HTTPException(400, 'continues: the answer so far')
    req = {k: v for k, v in body.items() if k not in ('run', 'keep', 'continues', 'web', 'web_kept', 'tools', 'tool_choice', 'tz', 'temp', 'memory', 'mode', 'allowed', 'instead', 'work', 'apps', 'reads', 'app_levels', 'skills', 'mcp', 'lang', 'can', 'box_context', 'page')}  # ('apps', 'reads', 'app_levels': the Apps switch's, before task 47: ignored)
    state: dict = {}  # (filled further down: the memory's tools look at the mode through it)
    how = body.get('web') if body.get('web') in ('always', 'off') else 'auto'
    words = [_words(m) for m in body['messages'] if isinstance(m, dict) and m.get('role') == 'user']  # (the person's own, with no file's)
    req['model'] = own_name
    # (when each question was sent, for the model to know: not a field of a message's that a provider knows)
    asks = [m for m in body['messages'] if isinstance(m, dict) and m.get('role') == 'user']
    ats = [m['at'] if isinstance(m.get('at'), (int, float)) and not isinstance(m.get('at'), bool) and 0 < m['at'] < 4e12 else None for m in asks]
    tz = identity.zone(body.get('tz'))
    able = not before and not (lane and 'tools' not in await _caps_of(body.get('model')))
    looks = able and web_on() and how != 'off'
    mode = body['mode'] if body.get('mode') in perm.RULES else perm.of(_db(), user['id'])['mode']
    agent = _token_client(request).startswith(CLI)
    if agent:  # (an agent's token asks for no more than the person set: the strictest of its own, the chat's and the account's)
        rec = trash_of(user['id'], keep['chat']) if keep else None
        mode = perm.strictest([mode, perm.of(_db(), user['id'])['mode'], *([rec['mode']] if rec and rec.get('mode') in perm.RULES else [])])
    here = memory.Here(app.core, user, None if temp else keep, words, ats[-1] if ats else None, able, lambda: state['permits'].mode_now() if state.get('permits') else mode,
                       # (a temporary chat's page says whether they're used; one that says nothing, as a small job's or an older page, has none)
                       body.get('memory') is True if temp else None)
    draws = None if before else await _suited(user, 'draw')
    put = shows.Shown(lambda: showing())  # (what the answer shows among its words)
    # (the languages (language.py): the page's own for cards and tools' words, decision 3; the answer's from what the person writes)
    ui = language.ui_lang(body.get('lang'))
    saw_lang(user['id'], ui)
    to = language.reply(words, ui)
    tongue = tools.tongue(words[-1]) if words else 'the language of the person'
    tongue = tongue if tongue in ('Japanese', 'Chinese') else language.NAMES[to]
    drawn_by = draws if able and mode != 'plan' else None
    names = ['draw_picture'] * bool(drawn_by) + ['show_chart', 'show_function', 'show_3d', 'show_figure'] * bool(able)
    # (make_file (makefile.py): an outside model always, but in an app's page; the server's own (small), and any in an app's page, when the newest question speaks of a file, a PDF, saving (makefile.wanted))
    # (asked in an app's page: the file request read in the person's own question only, never in what the page put before it (the pdfcat
    # panel's "its file id is …", "The PDF open in pdfcat": a csv asked for was offered as a pdf))
    own = frm[2] if frm and len(frm) > 2 and isinstance(frm[2], str) else (words[-1] if words else '')
    makes = able and (not lane and not frm or makefile.wanted([*words[:-1], own], bool(frm)))
    # (next-47: the person asked for a change now, or agreed to one the answer before proposed ("제안대로 하자"): a promise, or a "shall I go
    # on?" in words, with no call is sent back once, then said honestly (apppicks.promised). Agreed: the tools and skills are chosen by the
    # request it agrees to, as for that one (a bare "yes" is near no tool: bibcat_organize wasn't given, and the skill wasn't put inline))
    before_ = next((m.get('content') for m in reversed(body['messages'][:-1]) if isinstance(m, dict) and m.get('role') == 'assistant'), '')
    before_ = before_ if isinstance(before_, str) else ' '.join(p.get('text') or '' for p in before_ if isinstance(p, dict)) if isinstance(before_, list) else ''
    agreed_ = bool(lane) and len(words) > 1 and apppicks.agreed(own, before_)
    pressed = bool(lane) and (agreed_ or apppicks.change_asked(own))
    pick_words = [*words[:-1], f'{words[-2]}\n{own}'] if agreed_ else words
    # (a workspace, if the chat has one: its tools are this answer's own. Never a temporary chat's: nothing of one is kept)
    work = None
    if able and body.get('work') is True and keep and workspace.CHAT_ID.match(keep['chat']) and made.readable(_db()):
        work = workspace.Work(app.core, user['id'], keep['chat'], place=put)
        sent = [[p['node'] for p in m['content'] if isinstance(p, dict) and isinstance(p.get('node'), str)] if isinstance(m.get('content'), list) else [] for m in body['messages'] if isinstance(m, dict) and m.get('role') == 'user']
        await asyncio.to_thread(work.space.take, (sent[-1] if work.space.folder() else [n for x in sent for n in x]) if sent else [])
    takes_ = await takes(body.get('model'))
    # (the other apps' tools (apptools.py): every app the account may use, in every chat (task 47: no switch). An outside model is given them
    # all; the server's own (small) are given those chosen for this question by meaning (apppicks.py), with the apps the chat has used; the
    # rest still run if the model names one (`spare`)
    # (next-49: no page said it (an agent's or MCP client's request): the account's last page language, then the question's letters)
    lang = ui or _lang_seen.get(user['id']) or ('ko' if tongue == 'Korean' else 'en')
    tools_at = None if before or not able else (keep['chat'] if keep else None, None if keep else apptools.temp_key(body['messages']))
    had, used_before = apptools.tools_before(_db(), user['id'], *tools_at) if tools_at and any(tools_at) else (None, [])
    specs, closed = apptools.chat_specs(app.core, user) if able else ([], lambda name: None)
    used_now = set(used_before) | ({frm[0]} if frm else set())
    picked, how_picked = specs, 'all'
    apps_here = sorted({s_['app'] for s_ in specs})
    named = apppicks.named_apps(words[-1] if words else '', apps_here)  # (the apps the person names by name (task 55 A))
    # (the account's skills turned on in this chat (its Skills menu): each one's name and description told, the `skill` tool to load one: skills.py.
    # The apps' own skills (corecat 1.12.0) are on unless the menu turns one off; with the server's own models, only those near the question are told)
    app_sk = await asyncio.to_thread(skills.app_skills, app.core, user) if able else []
    if app_sk:
        off_ = skills.turned_off(body.get('skills'))
        app_sk = [x for x in app_sk if x['name'] not in off_]
    # (which tools, and why (toolchoice.py): the asking app's, the apps used, the apps the question names by name or item word, then by meaning)
    said_of = toolchoice.mentioned(words[-1] if words else '', toolchoice.item_words(specs, app_sk)) if specs else {}
    extra_ = []
    if specs and lane:
        picked, how_picked = await _pick_tools(user, specs, pick_words, used_now, _session(request))
        if named or said_of:
            how_picked = how_picked if how_picked in ('one', 'two') else 'named'
        # (an app whose tool made a step in this chat (corecat 1.12.0): its <app>_undo stays given, whatever the question's words)
        stepped_apps = apptools.stepped_before(_db(), user['id'], *tools_at) if tools_at and any(tools_at) else []
        extra_ += [(s_, 'undo') for s_ in apptools.undo_specs(specs, stepped_apps)]
        # (an undo asked for in a chat that used an app: its undo, and its tools that take things back, given (task 55, 17))
        # (next-49: the app asked from too, and the person's own words only: what an app's page put before them is no request)
        if apppicks.wants_undo(own):
            extra_ += [(s_, 'undo') for s_ in apptools.undoing_specs(specs, {*stepped_apps, *used_now})]
    gate_seen: dict = {}  # (the skill gate's scores for this question (apppicks.gate_scores): names and numbers, kept with the run and in the log)
    app_told, gated = (await _pick_skills(user, app_sk, pick_words, _session(request), {*(s_['app'] for s_ in picked if how_picked != 'reads'), *named, *said_of}, gate_seen)) if app_sk and lane else (app_sk, [])
    if gate_seen.get('scores'):
        state['skill_gate'] = gate_seen['scores'][:8]
        print('askcat: skill gate: ' + '; '.join(f"{r['skill']} {r['score']:.3f} (contrast {r['contrast']:.3f}{', app given' if r['app_in'] else ''}{', told' if r['told'] else ''}{', inline' if r['inline'] else ''})" for r in gate_seen['scores'][:4]))
    # (the server's own models: the nearest app skill past the gate (apppicks.gate_skills: a clear request of that app's) has its instructions
    # told before the chat, and the tools they name given with it, ask_person too (apppicks.py, measured with gemma4:e4b:
    # tests/real_small_plans.py). One under it is only listed, a line, as any skill)
    inlined = gated[:1] if lane else []
    if inlined and specs and apppicks.SKILL_TOOLS:
        extra_ += [(s_, 'skill') for s_ in apppicks.named_in(inlined, specs)]
    scores_ = None
    ctx_tools = (await context_of(own_name)) if lane else toolchoice.OUTSIDE_CONTEXT
    if specs and toolchoice.over(specs, ctx_tools, bool(lane)) and (not lane or how_picked != 'reads'):  # (not all fit: each tool by meaning too, where it can be had (a small model's: its vectors kept from the pick))
        scores_ = await _tool_scores(user, specs, pick_words, _session(request))
    choice = toolchoice.choose(specs, ctx_tools, asking=frm[0] if frm else None, used=used_before, had=had,
                               named=said_of, picked=(None if how_picked == 'reads' else picked) if lane else None, scores=scores_ if not lane else None, order=scores_, extra=extra_, small=bool(lane)) if specs else None
    picked = choice.given if choice else []
    # (works from outside the person's library, not asked for, when they speak of theirs ("bibcat에서", "내 서재"): kept back (task 57, N1))
    if lane and (named or said_of or apppicks.MINE.search(words[-1] if words else '')):
        for s_ in [s_ for s_ in picked if apptools.outside_unasked(s_, words[-1] if words else '')]:
            picked.remove(s_)
            choice.why.pop(s_['full'], None)
    state['choice'] = choice

    def stepped(step):  # (a step an app's tool made (corecat 1.12.0): kept with the run, for the answer's Undo and AskBox's)
        steps_ = state.setdefault('steps', [])
        if any(x['id'] == step['id'] for x in steps_) or len(steps_) >= STEPS_MOST:
            return
        steps_.append(step)
        _stepped_of(user['id'])[step['id']] = step['app']
        if run_ := state.get('run'):
            _tell(user['id'], run_, {'steps': list(steps_)})
    def called(app_name, name, kind, ok, n=None, label=None, args=None):  # (an app's tool called: each call kept with the answer, as AppCalls.tsx draws it (task 55, 21))
        state['looking'] = app_name if ok is None else None
        if ok is None:
            return
        calls_ = state.setdefault('calls', [])
        if len(calls_) < 40:
            calls_.append({'app': app_name, 'tool': f'{app_name}_{name}', 'kind': 'read' if kind == 'read' else 'change', 'ok': bool(ok), **({'n': n} if isinstance(n, int) else {}),
                           **({'label': label} if isinstance(label, dict) and label else {}), **args_shape(args)})
        if ok and kind != 'read':
            state['changed'] = True
        if run_ := state.get('run'):
            _tell(user['id'], run_, {'calls': list(calls_)})
    # (a PDF read through pdfcat's tools that's too long to be read at once: read whole, in parts, as an attached file is (parts.py))
    pdf_read = _pdf_reader(user, provider, own_name, body.get('model') or '', lane, temp, state, specs, lang, _session(request)) if lane and _ollama_ish(provider) else None
    def gave(files):  # (files an app's tool gave back (corecat 1.13: an export in My files): the run's alone, for the asking page's command window)
        given_ = state.setdefault('given', [])
        for f in files:
            if len(given_) < 20 and not any(x['node'] == f['node'] for x in given_):
                given_.append(f)
    # (next-49: the ids the answer's tools give, and those of what the person is looking at, with their names: said by those names (quiet.py))
    known_ids: dict = {}
    for w_ in reversed(words if frm else []):  # (the newest first: what the person looks at now; the chat's earlier ones too)
        quiet.scoped(known_ids, w_)
    seen_ = lambda d: quiet.learn(known_ids, d)
    apps_all = apptools.as_tools(app.core, user, picked, lang, used_now, stepped, specs, called, put.verbatim, pdf_read, gave, seen_)
    apps_spare = apptools.as_tools(app.core, user, [s_ for s_ in specs if s_ not in picked], lang, used_now, stepped, specs, called, put.verbatim, pdf_read, gave, seen_)
    more_ = toolchoice.More([], apps_spare, specs, choice.why, choice.room) if apps_spare and choice else None  # (more_tools: the model asks for more of them)
    # (ask_person (question.py): only where the page that asked draws its form (a browser's: askcat-web, an app's AskBox; never an agent's
    # token, whose program has the plain words of cards only); an outside model always, the server's own when it's near the question)
    box_can = [x for x in body.get('can') or [] if isinstance(x, str)] if isinstance(body.get('can'), list) else []
    left = lane and apppicks.left_to_you(words[-1] if words else '')  # (the choice left to the model: not asked back (task 57, N7))
    asks_person = not left and able and question.available() and _scopes(request) is None and (not frm or 'question' in box_can) and (not lane or (apppicks.SKILL_TOOLS and apppicks.names_ask(inlined)) or await _question_fits(user, words, _session(request)))
    # (the outside MCP servers turned on in this chat (the message box's MCP servers menu; never in a question from another app's page): mcpout.py)
    mcp_procs = mcpbox.Procs()  # (the programs among them, each run in the sandbox for this answer only: ended with it)
    mcp_on, mcp_missing = mcpout.chat_tools(_db(), user, mcpout.chosen(body.get('mcp')), secret, holder, lang, mcp_procs) if able and body.get('mcp') and not frm else ([], [])
    mcp_keyless, mcp_off, mcp_unrun = [n for n, why in mcp_missing if why == 'key'], [n for n, why in mcp_missing if why == 'off'], [n for n, why in mcp_missing if why == 'run']
    can = ['In this chat you can ' + ('see pictures the person attaches, and ' if takes_ is None or 'image' in takes_ else '') + 'read the text of files they attach.'
           + ('' if takes_ is None or 'image' in takes_ else ' You cannot see pictures.') + (' You can search the web.' if looks else ' You cannot search the web or open links here.' + tools.no_web(able and ('off' if web_on() else 'none'), bool(user['admin']), lang, words[-1] if words else '')) + (' You can do nothing outside this chat and its workspace.' if work else ' You cannot run programs, or do anything outside this chat.' if names else ' You cannot make pictures, run programs, or do anything outside this chat.')
           + (f" You can also use the tools of the person's apps on this server ({', '.join(apps_here)}): {'those for this question are' if lane else 'they are'} listed below." if specs else '')
           + (' ' + makefile.TOLD if makes and makefile.wanted([*words[:-1], own], bool(frm)) else '') + (' ' + mcpout.TOLD if mcp_on else '') + (f" The MCP servers {', '.join(mcp_keyless)} are turned on in this chat, but their keys are not opened in the person's browser, so their tools are not given to you: if they are needed, tell the person to open them in askcat's Settings (MCP servers)." if mcp_keyless else '')
           + (f" The MCP servers {', '.join(mcp_off)} are programs, and the admin has not turned those on on this server, so their tools are not given to you." if mcp_off else '')
           + (f" The MCP servers {', '.join(mcp_unrun)} are programs, and this account may not run programs on this server, so their tools are not given to you." if mcp_unrun else ''),
           *([language.line(to)] if tongue in language.NAMES.values() and (not lane or (not language.hint(to) and bool(words) and language.letters(words[-1]) != to)) else []),
           *([language.KO_LINE] if lane and to == 'ko' and tongue == 'Korean' else [])]  # (the server's own model: only where the question's own words don't say it, and Korean by the hint at the end alone: a line before the chat cost ask_person and the apps' tools (task 55))
    skills_on = await asyncio.to_thread(skills.chat, app.core, user['id'], body.get('skills') if isinstance(body.get('skills'), list) else [], work, lambda: state.get('permits'), temp,
                                        app_told, [x for x in app_sk if x not in app_told], user) if able and (body.get('skills') or app_sk) else None
    if skills_on:
        skills_on.lang = lang  # (change_skill's card in the page's language)
    if skills_on and inlined and apppicks.SKILL_INLINE:
        skills_on.put_inline(inlined, apppicks.SKILL_INLINE)
    if specs or mcp_on:  # (with the apps' tools, what's outside the chat is theirs to reach)
        can[0] = can[0].replace(' do anything outside this chat', ' do anything outside this chat but through the apps\' tools named next')
    system = identity.told(_profile_of(user['id']), own_name, "run on the person's server by Ollama" if lane else f'through the provider the person named "{provider.label}"', can, '\n\n'.join(x for x in (apptools.told(apps_all, apps_here, bool(lane) or bool(choice and 'all' not in choice.by_why()), named, words[-1] if words else '', toolchoice.more_line(choice.left) if more_ else ''), skills_on.told() if skills_on else '', tools.told(how == 'always') if looks else '', shows.says(names), work.told(words[-1] if words else '') if work else '', perm.plan_told(words[-1] if words else '') if mode == 'plan' else '', here.said(await context_of(own_name) if lane else 64_000)) if x))
    body_messages, pictures = shows.history(body['messages'], able, bool(drawn_by), {*names, *(t.name for t in (work.tools() if work else ())), *([makefile.NAME] if makes else [])})
    # (a picture attached with the newest question: its number among the chat's, for suits.follow (next-44))
    last_user = next((m for m in reversed(body['messages']) if isinstance(m, dict) and m.get('role') == 'user'), {})
    new_pics = [str(p_.get('node')) for p_ in last_user.get('content') or [] if isinstance(p_, dict) and p_.get('type') == 'askcat_file' and p_.get('picture') is True] if isinstance(last_user.get('content'), list) else []
    attached_pic = (pictures.index(new_pics[-1]) + 1) if new_pics and new_pics[-1] in pictures else None
    req['messages'] = summary.unheaded_all(here.beside(body_messages))  # (before askcat's notes go with them: a card's words of a "summary" read as a lead-in, the note with it taken out)
    # (the one system message, first: a summary of the chat's early part, if one is read, goes at its end (summary.py). Answers kept before
    # task 48 that wrote out the summary's old lead-in: read without it, so the model isn't shown it as its own words)
    # (what came of the chat's earlier answers' cards and steps, from the chat's record, with each of them (task 55, 35 and 17: a small model
    # took an allowed plan for not confirmed, and proposed it again))
    if keep and able:
        with contextlib.suppress(Exception):
            req['messages'] = await asyncio.to_thread(_with_outcomes, user, keep['chat'], req['messages'])
        if makes or any(REPORTS.search(w) for w in words[-1:]):
            with contextlib.suppress(Exception):
                if record := await asyncio.to_thread(_work_record_of, user, keep['chat']):
                    system = f'{system}\n\n{record}'
    req['messages'] = [{'role': 'system', 'content': system}, *({k: v for k, v in m.items() if k not in ('at', 'id')} if isinstance(m, dict) else m for m in req['messages'])]
    # (attached files read in: pictures and sounds where they were attached; the text of documents once, at the chat's start (attach.Docs),
    # placed as the chat is made to fit (_fitting), so it's never summarised away nor counted twice)
    docs = attach.Docs(whole=attach.asks_whole(words[-1] if words else ''))
    if any(isinstance(m.get('content'), list) for m in req['messages'] if isinstance(m, dict)):
        from corecat.storage.store import Who
        from fastapi.concurrency import run_in_threadpool
        req['messages'] = await run_in_threadpool(attach.resolve, app.core.store, Who(user, 'askcat', picks=True), req['messages'], docs)
        took = await takes(body.get('model'))
        req['messages'] = attach.fit(req['messages'], took)
    # (the apps' tools given now that weren't, or gone for good, since the chat's last question: told once, with this one; what it has now kept for the next)
    tools_now = sorted(t.name for t in apps_all)
    if tools_at and any(tools_at):
        req['messages'] = apptools.noted(req['messages'], apptools.change_note(had, tools_now, [s_['full'] for s_ in specs]))
    # (ask_person given to one of the server's own: said with the question, where a small model heeds it, in place of look_first's (which
    # says not to ask: no question task 47 measured for it is near enough to be given ask_person: tests/real_small_plans.py))
    ask_note = asks_person and lane and apppicks.ASK_NOTE
    if ask_note:
        # (next-44: the softer NOTE also where the choices can be answered on a change card: a change tool given of an app the question names,
        # the scope or asking app points at, or whose skill fits; NOTE_FIRST, ask first, in chats with no such app)
        card_apps = {*named, *said_of, *([frm[0]] if frm else []), *(x['app'] for x in app_told if gate_seen.get('how') == 'near')}
        cardable = bool(inlined) or any(s_['kind'] != 'read' and s_['app'] in card_apps for s_ in picked)
        req['messages'] = apptools.noted(req['messages'], question.NOTE if cardable else question.NOTE_FIRST)
    # (next-47: a yes to a change proposed: said with it to do it now; the ids read then aren't in the chat any more)
    if agreed_ and any(s_['kind'] != 'read' for s_ in picked):
        req['messages'] = apptools.noted(req['messages'], apptools.AGREED_NOTE)
    docs.asked_whole = bool(docs.all) and attach.asks_read_whole(words[-1] if words else '')
    # (the files askcat made in this chat: read with read_attachment, never given whole (next-40-context); and whether the newest question is
    # about the attached files: else no "answer from the pages" with it, and fewer of their pages, once askcat's notes of them are there)
    with contextlib.suppress(Exception):
        for f_ in await asyncio.to_thread(_made_in_chat, user, body['messages']):
            docs.add_made(f_['name'], f_['node'], f_['format'])
    docs.made_load = lambda node: _made_read(user, node)
    docs.about = attach.about_files(docs, words[-1] if words else '', {s_['app'] for s_ in specs}, words[:-1])
    if docs.all and (note_ := attach.grading(words[-1] if words else '')):  # (docs-light: a quiz to be checked against the files, task 55's 29)
        req['messages'] = apptools.noted(req['messages'], note_)
    # (not in a chat with files attached: a question about them is answered from them, and told to look in an app, gemma4:e4b went to bibcat
    # for "this paper" (tests/real_long_docs.py))
    # (the person named an app: told to look in it first, whatever else (task 55 A, 18). A question for the newest on the web, not of their
    # own things, isn't told to look in an app first (task 55 A))
    newest = words[-1] if words else ''
    # (the choice left to the model, of the apps this chat used or that were picked for it: as if named (task 57, N7))
    looked_in = named or (sorted({*(a_ for a_ in used_before if a_ in apps_here), *(s_['app'] for s_ in picked if how_picked in ('one', 'two'))}) if left else [])
    if lane and looked_in and specs:
        req['messages'] = apptools.noted(req['messages'], apptools.look_first(looked_in, named=True, listers=[x for x in (apptools.lister_of(specs, a_) for a_ in looked_in) if x], left=bool(left and not named)))
    elif how_picked in ('one', 'two') and not ask_note and not docs.all and not (looks and apppicks.wants_web(newest)):  # (a small model asked of something of the person's asks which one before looking: told to look, with the question)
        req['messages'] = apptools.noted(req['messages'], apptools.look_first(sorted({s_['app'] for s_ in picked}), web_next=looks))
    # (BibTeX asked for: found, then exported once, of the papers meant only (task 57, N5))
    if specs:
        req['messages'] = apptools.noted(req['messages'], apptools.verbatim_note(newest, apps_all))
    # (a change asked of what a search finds: only what fits (task 57, s6 7))
    if lane and specs and apppicks.wants_change(newest) and any(s_['kind'] != 'read' for s_ in picked) and any(s_['name'] in ('find', 'search') for s_ in picked):
        req['messages'] = apptools.noted(req['messages'], apptools.FOUND_NOTE)
    # (a change asked of an app whose tools for changes weren't given with this question: said so, rather than "I have no tool")
    if lane and specs and apppicks.wants_change(newest):
        for a_ in (named or ([picked[0]['app']] if how_picked == 'one' and picked else [])):
            if any(s_['app'] == a_ and s_['kind'] != 'read' for s_ in specs) and not any(s_['app'] == a_ and s_['kind'] != 'read' for s_ in picked):
                req['messages'] = apptools.noted(req['messages'], apptools.no_changes(a_))
    # (no workspace, and a result asked of code ("파이썬으로 1부터 100까지 더해줘"): no code runs here, so the result itself is given (next-44))
    if able and not work and workspace.asks_run(newest) and workspace.CODE_WORDS.search(newest):
        req['messages'] = apptools.noted(req['messages'], workspace.NO_RUN_NOTE)
    # ("짧게", "briefly": said again with the question, in the answer's language (task 55 D: two versions and tips came of it))
    if language.brief(newest):
        req['messages'] = apptools.noted(req['messages'], language.BRIEF.get(to, language.BRIEF['en']))
    # (no web here, and a question of things that change (places to eat, prices): answered from what it knows, a line that it may have changed (task 57, 1))
    if not looks and tools.dated(newest):
        req['messages'] = apptools.noted(req['messages'], tools.DATED_NOTE.get(to, tools.DATED_NOTE['en']))
    if note_ := language.back_note(words, to):  # ("다 나열해봐": of the question before (task 57, 2))
        req['messages'] = apptools.noted(req['messages'], note_)
    if language.about_languages(newest):  # ("너 할 줄 아는 언어 뭐야?": the languages, by name; never the tools (task 57, 2))
        req['messages'] = apptools.noted(req['messages'], language.LANGUAGES.get(to, language.LANGUAGES['en']))
    if language.chooses(newest):  # ("네가 골라서 해 줘": it chooses, and goes on (hubcat's s6, 5))
        req['messages'] = apptools.noted(req['messages'], language.CHOSEN.get(to, language.CHOSEN['en']))
    if language.fixes(newest):  # (a text to correct: the one text back; one to add a sentence to: whole, each sentence once (task 57))
        req['messages'] = apptools.noted(req['messages'], language.FIX.get(to, language.FIX['en']))
    elif language.adds(newest) and len(words) > 1:
        req['messages'] = apptools.noted(req['messages'], language.ADD.get(to, language.ADD['en']))
    # (an app's box sent what the person has open there with the question: "these tabs" are those (task 55, tabcat's s6))
    if frm and body.get('box_context') in (True, 'scope', 'scope-again'):  # ('scope': what the person is looking at came by reference (corecat 1.13's scope part); '-again': a new one, mid-chat)
        req['messages'] = apptools.noted(req['messages'], apptools.box_context(frm[0], scope=body['box_context'] != True, again=body['box_context'] == 'scope-again'))
    # (the server's own models: a little against repeating themselves, unless the page says otherwise)
    if _ollama_ish(provider):
        req.setdefault('frequency_penalty', 0.3)
        req.setdefault('presence_penalty', 0.2)
    if before:
        req['messages'] = [*req['messages'], {'role': 'user', 'content': window.go_on(before)}]
    # (a long chat's older part, summarised: for the server's own models, which read so much at once)
    sums = summary.Chat(_db(), user['id'], keep['chat'] if keep else None, body['messages'], body.get('model') or '') if _ollama_ish(provider) else None
    if keep:
        made.used(app.core, user['id'], {p['node'] for m in body['messages'] if isinstance(m, dict) and isinstance(m.get('content'), list) for p in m['content'] if isinstance(p, dict) and isinstance(p.get('node'), str)}, keep['chat'])
    _sweep_runs()
    state |= {'user': {'id': user['id'], 'created_at': user['created_at']}, 'text': '', 'unread': 0, 'clipped': False, 'kept': False, 'thought': '', 'thought_ms': None, 'done': False, 'error': None, 'finish': None, 'usage': None,
             'ended': 0.0, 'task': None, 'repeating': False, 'waiting': None, 'web': None, 'work': None, 'keep': None, 'temp': temp, 'ask': None, 'said': [], 'plan': mode == 'plan', 'session': _session(request),
             'files': [], 'figures': [], 'doing': [], 'undrawn': '', 'instead': _instead(body.get('instead')), 'summed': 0, 'summary': None, 'summarising': False, 'frm': frm,
             'steps': state.get('steps') or [], 'calls': state.get('calls') or [], 'looking': None, 'run': run, 'docs': docs, 'cut_files': None, 'reading': None,
             'tongue': tongue, 'asked': words[-1] if words else '', 'whole': docs.whole, 'model': body.get('model') or '',
             'hint': language.hint(to) if tongue in language.NAMES.values() else '', 'hint_now': bool(words) and language.letters(words[-1]) != to}

    # (a request of the whole of a PDF on the pdfcat bookshelf, too long to be read at once, with no file attached: read whole in steps
    # before the answer, as an attached one is (_pdf_whole); one the model reads by itself is seen to as it does (_pdf_reader))
    if pdf_read and not docs.all and docs.whole and ('pdfcat' in (named or []) or (frm and frm[0] == 'pdfcat')):
        by_ = {(s_['app'], s_['name']): s_ for s_ in specs}
        if ('pdfcat', 'info') in by_ and ('pdfcat', 'read_page') in by_ and (fid_ := await _pdf_named(user, specs, lang, newest)):
            state['pdf_first'] = lambda ask_, ctx_: _pdf_whole(user, body.get('model') or '', temp, state, by_, lang, fid_, ask_, ctx_)

    def showing():  # (something put in the answer, or under way: told as it is)
        state.update(put.told())
        _tell(user['id'], run, put.told())
    from . import light
    light.leave(user['id'])  # (what might be said next, for a temporary chat: no longer, as something is said)
    # (reasoning, at a level: as each provider takes it (providers/). Ollama: reasoning_effort, only to a model that says it thinks (it
    # refuses the others).)
    # (off: said so, or a model that thinks does it all the same, unseen, and uses up what it can write)
    level = body.get('think')
    level = 'medium' if level is True else level if level in ('low', 'medium', 'high') else None
    think = level is not None
    req['think'] = level
    if _ollama_ish(provider):
        req['think'] = None
        if 'thinking' in await _caps_of(body.get('model')):
            req['reasoning_effort'] = level or 'none'

    if (user['id'], run) in _runs:
        raise HTTPException(409, 'that run is there already')
    _runs[(user['id'], run)] = state

    async def go():
        told, told_t, last, began = 0, 0, time.monotonic(), time.monotonic()
        waited = asked_at = None
        split, repeats, joined = ThinkSplit(), Repeats(), window.Joined(before) if before else None
        unstamped, unheaded = identity.Unstamped(), summary.Unheaded()  # (the summary's lead-in, should the model write it out: never shown, nor kept)
        unretyped = shows.Unretyped()  # (BibTeX of the model's own after bibcat's shown: left out (task 57, N5))

        def moved(ahead):  # (others' before it, or its own others': told as it changes)
            state['waiting'] = ahead
            _tell(user['id'], run, {'waiting': ahead})

        def begins():  # (the time counts from here, not the wait; nor the waits of an answer's later rounds)
            nonlocal began, waited
            now = time.monotonic()
            if waited is None:
                began, waited = now, 0.0
            else:
                waited += now - asked_at

        took = lambda: int((time.monotonic() - began - (waited or 0) - permits.waited) * 1000)

        started = None

        def timed(r):  # (the time as the answer begins: not before its turn, and the same in its later rounds)
            nonlocal started
            started = started or time.time()
            return {**r, 'messages': identity.timed(r['messages'], ats, tz, started)}

        def ask(r):  # (the model asked once, in its turn)
            nonlocal asked_at
            asked_at = time.monotonic()
            return _in_turn(user, lane, lambda: _fitting(provider, timed(r), own_name, state, 2 if before else 1, sums, summarising, reading), moved, _session(request), begins, lambda: not keep or _wanted(user['id'], keep))

        chat_of = lambda: (keep or state['keep'] or {}).get('chat')

        def summarising(on):  # (the chat's older part being summarised, before the answer: told, as it's waited for)
            state['summarising'] = on
            _tell(user['id'], run, {'summarising': on})

        def reading(a=None, b=None, of=None, unit='page'):  # (a long file being read in parts (parts.py): which pages, as they're read)
            state['reading'] = {'a': a, 'b': b, 'of': of, 'unit': unit} if a else None
            _tell(user['id'], run, {'reading': state['reading']})
        state['read_told'] = reading

        def asked():  # (the person's word is asked for, or has come: told to each of the account's browsers)
            state['ask'], state['said'] = permits.card, permits.said
            _tell(user['id'], run, {'ask': state['ask'], 'chat': chat_of(), 'turn': (keep or state['keep'] or {}).get('id')})

        permits = state['permits'] = perm.Permits(app.core, user['id'], mode, [x for x in body.get('allowed') or [] if isinstance(x, str)][:50] if temp and not agent else (), chat_of,
                                                  lambda: not (k := keep or state['keep']) or _wanted(user['id'], k), asked, state['session'], words[-1] if words else '')
        permits.scopes = _scopes(request)
        permits.ui, permits.reply = lang, tongue
        permits.each = bool(frm)
        # (next-49: the person's own window or page, in a browser: a light change goes at once, in the answer's one step (perm.Permits.how))
        permits.light = permits.scopes is None and not agent
        if permits.light and hasattr(getattr(app.core, 'tools', None), 'batch'):
            permits.batch_of = lambda: app.core.tools.batch(user, dict(perm.ANSWER_BATCH)).__enter__()
        # (next-49: an app's window: one card for the answer's changes (perm.Gather). Not for an undo asked: its card goes straight to the person)
        if frm and permits.scopes is None and not apppicks.UNDO_ASKED.search(own or ''):
            def thing_of(a_, d_=0):
                if isinstance(a_, str):
                    return known_ids.get(a_)
                if d_ < 3 and isinstance(a_, dict):
                    return next((x for v_ in a_.values() if (x := thing_of(v_, d_ + 1))), None)
                if d_ < 3 and isinstance(a_, list) and len(a_) == 1:
                    return thing_of(a_[0], d_ + 1)
                return None
            permits.gather = perm.Gather(app.core, user, permits, {s_['full']: s_.get('label') or {} for s_ in specs}, thing_of, stepped)
        if temp and state.get('keep'):
            _kept_strictly(user['id'], state)

        def looked():  # (a step on the web: told as it's taken)
            if not looks and not visit.steps:
                return
            state['web'] = visit.shown()
            _tell(user['id'], run, {'web': state['web']})

        def worked():  # (a step in the workspace, as it goes)
            state['work'] = work.shown()
            _tell(user['id'], run, {'work': work.shown(whole=False)})

        if work:
            work.changed = worked

        def again():
            nonlocal split
            split = ThinkSplit()
            if state['thought']:
                reasoned('\n\n')

        mine = [*tools.offered(looks), *shows.tools(put, tongue)] if able else []
        if drawn_by:
            mine.append(suits.tool(sys.modules[__name__], user, put, pictures, drawn_by, secret, holder, chat_of, temp, moved, _session(request), permits, tongue))
        if makes:
            mine.append(makefile.tool(app.core, user, put, body['messages'], lambda: state['text'], chat_of, temp, permits, stepped, tongue, own, lang))
        if work:
            mine += work.tools()
        mine += here.tools  # (remember, forget: only where the person's newest message asks for it)
        # (askcat's own settings, read and changed by card (own_settings.py): an outside model always; the server's own when asked of them, or in askcat's own command window.
        # Changed only from a browser's page: never with an agent's token)
        own_set = own_settings.tools(sys.modules[__name__], user, chat_of, ui, lang, stepped, change=_scopes(request) is None and not agent) if able else []
        if not lane or (frm and frm[0] == apptools.ME) or own_settings.asked(words[-1] if words else ''):
            mine += own_set  # (else they still run if named: `spare`)
            own_set = []
        if docs.all and _ollama_ish(provider) and docs.tokens() > (await context_of(own_name)) * 0.4:  # (a file that may not fit whole)
            ctx_ = await context_of(own_name)
            for d_ in docs.all:  # (each read whole in parts, its notes kept by its text (parts.py): a model that takes no tools too)
                docs.readers[d_.n] = parts.Reader(None if temp else _db(), user['id'], d_, f'text:{d_.key}', body.get('model') or '', ctx_)
        if docs.all and able and _ollama_ish(provider) and docs.tokens() > (await context_of(own_name)) * 0.4:  # (... and what isn't given can be read)
            docs.can_read = True
            if docs.about:  # (the passages nearest a question about them, said with it)
                docs.near = await _near_question(user, docs, words, _session(request), await context_of(own_name))  # (docs-light: the pages given guessed, those past them embedded first)
        if able and (docs.can_read or docs.made):
            mine.append(docs.tool())
        mine += apps_all
        # (next-49: the asking page's own view tools (corecat 1.13's `page`): a person's own page only, never an agent's token, MCP, /v1 or the CLI (pageview.py))
        if frm and body.get('page') and _scopes(request) is None and not agent:
            if page_ := pageview.tools(state, pageview.specs_of(body['page']), p_.lang() if (p_ := state.get('permits')) else lang):
                mine += page_
                req['messages'] = apptools.noted(req['messages'], pageview.TOLD)
        if more_:
            more_.given = mine
            mine.append(more_.tool())
        mine += mcp_on
        if asks_person:
            mine.append(question.tool(lang))
        # (next-49: the "/" skills' tools (slash.py): given when the question speaks of skills, else run only if named. Changes from a browser only)
        sk_tools = slash.tools(app.core, user, lang, change=_scopes(request) is None and not agent) if able else []
        if sk_tools and SKILLS_ASKED.search(own or ''):
            mine += sk_tools
            sk_tools = []
        spare = [*apps_spare, *own_set, *sk_tools] if mine else []
        # (askcat's own words kept out of the answer's prose: tools' names, counts, files' markers, its notes (quiet.py))
        hushed = lambda: quiet.Quiet(quiet.names_of([*mine, *spare], 'ko' if tongue == 'Korean' else 'en', {s_['full']: s_.get('label') or {} for s_ in specs}), quiet.asks_of_tools(own), apps_here, '\n'.join([*(quiet.unscoped(w_) for w_ in words[:-1]), own]), known_ids)  # (`own`: the question alone, without the context an app's page put before it (its scope block names "bibcat's tools", and its ids))
        hush = hushed()
        if skills_on:
            mine += skills_on.tools()
            skills_on.offer(mine, spare)
        visit = web.Visit(_search_at, words[-1] if words else '', '\n'.join(words), (await context_of(own_name)) if _ollama_ish(provider) else 64_000, looked)
        visit.parted = bool(work)
        if before:
            visit.carried(body.get('web_kept'))
            state['web'] = visit.kept()
        cites = web.Cites(visit)
        # (with a workspace: more rounds, and what's sent made to fit and told apart from what askcat says of it)
        more = {'most': workspace.ROUNDS, 'sent': lambda ms, words_: work.sent(ms, int((visit.room - min(window.ROOM, visit.room // 4)) * 0.85), visit.asked, 'user' if isinstance(provider, Anthropic) or getattr(provider, 'kind', '') == 'anthropic' else 'system', words_)} if work else {}
        chunks = tools.rounds(ask, req, visit, looks and how == 'always', permits, mine, again, put.placed, lambda: bool(put.undrawn), **more, closed=closed, narrow=skills_on, pictures=apptools.Shown(takes_ is None or 'image' in takes_) if specs else None, spare=spare,
                              apps=apps_here, hold_claims=bool(lane) and mode != 'plan' and any(s_['kind'] != 'read' for s_ in picked), holds=apppicks.holds(pressed),
                              follow=attach.first_of(apppicks.follow_up(inlined, [s_ for s_ in specs if s_ in picked], asks_person) if inlined and apppicks.SKILL_FOLLOW and mode != 'plan' else None,
                                                     apppicks.follow_loaded(lambda: [x for x in app_sk if x['name'] in skills_on.loaded and x not in inlined], specs, asks_person) if skills_on and lane and apppicks.SKILL_FOLLOW and mode != 'plan' else None,
                                                     docs.follow(),
                                                     makefile.follow(own, lambda: makefile.earlier(body['messages'], 'last_answer'), lambda: makefile.last_file(app.core, user, body['messages'], newest=True), makes) if able and mode != 'plan' else None,
                                                     here.follow() if mode != 'plan' else None,
                                                     suits.follow(newest, attached_pic) if drawn_by else None,
                                                     workspace.run_follow(newest) if work and mode != 'plan' and any(t.name == 'run' for t in mine) else None,
                                                     apppicks.named_uncalled([t.name for t in [*mine, *spare] if t.name not in quiet.OWN], quiet.asks_of_tools(own)) if lane else None,
                                                     apppicks.promised([s_ for s_ in specs if s_ in picked], pressed, tongue == 'Korean') if lane and mode != 'plan' else None)) if mine else _drawing_first(user, ask, req, put, None if able or mode == 'plan' else draws, words[-1] if words else '', permits, secret, holder, chat_of, temp, moved, _session(request))

        def tell_more() -> bool:
            # (counted as the page counts. Half a letter at the end waits for its other half)
            nonlocal told, told_t
            text, thought = ((t[:-1] if t and '\ud800' <= t[-1] <= '\udbff' else t) for t in (state['text'], state['thought']))
            (at, more), (tat, more_t) = window.after(text, told), window.after(thought, told_t)
            if not more and not more_t:
                return False
            _tell(user['id'], run, {'at': at, 'text': more, 'tat': tat, 'thought': more_t})
            told, told_t = window.units(text), window.units(thought)
            return True

        def reasoned(more):
            if think and more:
                state['thought'] = window.whole(state['thought'] + more)

        def wrote(more, last=False):
            if joined:
                more = joined.feed(more) + (joined.end() if last else '')
            more = unretyped.feed(cites.feed(hush.feed(unheaded.feed(unstamped.feed(more, last), last), last), last), last)
            if more and state['thought'] and state['thought_ms'] is None:
                state['thought_ms'] = took()
            state['text'] = window.whole(state['text'] + more)

        try:
            async for c in chunks:
                for ch in c.get('choices') or []:
                    d = ch.get('delta') or {}
                    reasoned(d.get('reasoning_content'))
                    if d.get('askcat_placed'):  # (shown.py's, whole: not the model's words, so not looked through as they are)
                        wrote('\n\n')
                        state['text'] = re.sub(r'[ \t]*\n[ \t\n]*$', '\n\n', state['text']).lstrip('\n') + d['askcat_placed']
                        unretyped.placed(d['askcat_placed'])
                        repeats.seen = len(state['text'])
                        unstamped, unheaded, hush = identity.Unstamped(), summary.Unheaded(), hushed()
                    if d.get('content'):
                        thought, text = split.feed(d['content'])
                        reasoned(thought)
                        wrote(text)
                    state['finish'] = ch.get('finish_reason') or state['finish']
                state['usage'] = c.get('usage') or state['usage']
                if repeats.feed(state['text']):  # (going round in circles: stopped, and said so)
                    state['finish'], state['repeating'] = 'repeating', True
                    break
                if time.monotonic() - last >= TELL_EVERY and tell_more():
                    last = time.monotonic()
        except gate.Full:
            state['error'] = {'status': 429, 'message': f'{gate.MOST} answers of this account are waiting already: let one finish first'}
        except ProviderError as e:
            state['error'] = {'status': e.status, 'message': language.too_long(lang) if e.kind == 'too_long' else e.message, **({'offline': True} if e.kind == 'unreachable' else {}), **({'plan': e.kind[5:]} if e.kind.startswith('plan_') else {})}
            if e.kind == 'unreachable':
                _offline[(user['id'], provider.label)] = time.monotonic()
        except asyncio.CancelledError as e:
            # (called off by somebody, told so: else it's the server shutting down, and the answer is lost)
            state['finish'] = 'stopped' if state.get('why') or e.args else 'lost'
        except Exception as e:  # (never left unfinished: the page would wait for good)
            state['error'] = {'status': 500, 'message': f'askcat failed: {type(e).__name__}'}
        finally:
            state['waiting'] = state['ask'] = None
            if (b_ := getattr(state.get('permits'), 'batch', None)) is not None:  # (the answer's step saved: its light and approved changes, one Undo per app)
                with contextlib.suppress(Exception):
                    b_.__exit__(None, None, None)
                with contextlib.suppress(Exception):
                    if a_ := perm.applied(state['permits'], lang):
                        state['applied'] = a_
            await chunks.aclose()  # (its place given back, however it ended)
            await provider.client.aclose()
            await mcp_procs.close()  # (the MCP servers' programs this answer started)
            state['by'] = getattr(provider, 'by', None)  # (of a group: the member that answered)
            if provider.limits:
                _limits[(user['id'], provider.label)] = (time.time(), provider.limits)
            if state['thought'] and state['thought_ms'] is None:
                state['thought_ms'] = took()
            wrote('', last=True)
            state['took_ms'] = took()
            # (it says something was done, and no app's change was made in it: the page says so, muted (task 55, 33))
            state['unverified'] = (bool(specs) and not state.get('changed') and not state.get('steps') and not work and not here.done and quiet.claims_done(state['text'])) or (
                # (an earlier file's line, `![…](askcat:<old id>)`, written as if one was made now (task 57))
                not work and not any(f.get('tool') == makefile.NAME for f in state['files']) and any(i not in {f['node'] for f in state['files']} for i in quiet.chips(state['text'])) and quiet.claims_done(state['text']))
            # (no answer came of it, though it was asked for twice: said so, with what was found)
            state['blank'] = visit.wordless and not put.undrawn and not state['error'] and state['finish'] not in ('stopped', 'lost', 'length')
            if state['blank'] and not visit.order:
                visit.order = ([n for n, p in visit.pages.items() if p['read']] or list(visit.pages))[:5]
            state['web'] = visit.kept() if looks or visit.steps else None
            state['text'] = state['text'].rstrip('\n') if put.files or put.figures else state['text']
            put.now.clear(); state['doing'] = []
            state['work'] = work.kept() if work else None
            ended = time.monotonic()
            still = accounts.same(_db(), user)  # (deleted meanwhile: nothing more of it is kept or told, least of all to another of its number)
            _record_usage(user['id'], body.get('model'), state['usage'], time.monotonic() - began, user)
            # (half a letter that never got its other half isn't one)
            state['text'], state['thought'] = (t.encode('utf-8', 'ignore').decode() for t in (state['text'], state['thought']))
            if not still:
                state['done'], state['ended'] = True, ended
                return _let_go(user['id'])
            kept_in = keep or state['keep']  # (a temporary chat kept as it was answered: its answer goes there too)
            if kept_in and (state['finish'] != 'lost' or state['text'] or state.get('steps')):  # (a step made in it: kept, though the answer was cut, for its Undo)
                try:
                    state['kept'] = _keep_in_order(user['id'], kept_in['chat'], lambda: _keep_answer(user['id'], kept_in, body.get('model'), state, run, before or ''))
                    chatfile.due(app.core, user['id'], kept_in['chat'])
                    asyncio.get_running_loop().call_later(chatfile.QUIET + 1, _chat_files)
                except Exception as e:
                    print(f'askcat: the answer could not be kept: {type(e).__name__}')
            if tools_at and any(tools_at) and not state['error'] and (state['text'] or state['finish'] not in ('stopped', 'lost')):
                with contextlib.suppress(Exception):  # (the change was told: not again)
                    apptools.keep_tools(_db(), user['id'], *tools_at, sorted({*tools_now, *(more_.added if more_ else ())}), used_now, {x['app'] for x in state.get('steps') or []})
            if kept_in and (state['finish'] != 'stopped' or here.done or state.get('interrupted')) and not state['error']:
                with contextlib.suppress(Exception):  # (the answer's end never waits for it, nor fails with it)
                    here.over(sys.modules[__name__], body.get('model') or '', permits)
            # (done only now, with `kept` said: the page reads its state on another thread, and an answer seen done but not yet
            # kept was sent again by the page as its own)
            state['done'], state['ended'] = True, ended
            tell_more()
            _tell(user['id'], run, {'done': True, 'usage': state['usage'], **_ended(state)})
            if docs.readers and docs.cut and not state['error'] and state['finish'] not in ('stopped', 'lost'):
                # (a file given in part whose notes aren't all made: made now, in the background, for the next question (parts.py))
                for c_ in docs.cut:
                    if (r_ := docs.readers.get(c_['file'])) and r_.missing():
                        _notes_ahead(user, body.get('model') or '', secret, holder, r_)
            if sums and state['text'] and not state['error'] and state['finish'] not in ('stopped', 'lost'):
                # (near the limit: the part the next question would leave out, summarised now, in the background)
                sums.ahead(state['text'], lambda *a: _summary_ahead(user, body.get('model') or '', secret, holder, sums, *a), (state['usage'] or {}).get('prompt_tokens'))
            if light_model() and (state['text'] or kept_in) and not state['error']:  # (docs-light: an answer of cards only is named too)
                # (the small jobs for it, in the background: nothing waits for them. `can`: what the follow-ups may ask of it)
                can_ = {'web': bool(looks), 'draw': bool(drawn_by), 'apps': apps_here}
                if kept_in:
                    light.later(sys.modules[__name__], user['id'], kept_in['chat'], kept_in['id'], can=can_)
                elif temp and words and state['text'] and state['finish'] != 'stopped':
                    light.next_of(sys.modules[__name__], user['id'], run, body.get('model') or '', words[-1], shows.words(web.uncited(state['text']) if state['web'] else state['text']), can=can_)
            if state['temp']:
                _gone_soon(_runs, (user['id'], run))

    state['task'] = asyncio.create_task(go())
    _under_way(user, state['task'])
    state['task'].add_done_callback(lambda _: state.update(done=True, ended=state['ended'] or time.monotonic()))  # (stopped before it began, too)
    return {'run': run}


def args_shape(args) -> dict:
    """A call's arguments as it is kept with the answer: their shape only, never their text (next-40-context: whether the same find was
    tried 3 times with the same words): `alen`, the length of their JSON, and `ahash`, the first 12 hex digits of its sha256, both of the
    canonical JSON (keys sorted, no spaces). Never shown by the page, nor in an export or a chat's file"""
    if not isinstance(args, dict):
        return {}
    try:
        j = json.dumps(args, sort_keys=True, separators=(',', ':'), ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return {}
    import hashlib
    return {'alen': len(j), 'ahash': hashlib.sha256(j.encode()).hexdigest()[:12]}


MADE_MOST = 12  # (files askcat made in a chat that read_attachment reads, the newest)


def _made_in_chat(user, messages: list) -> list[dict]:
    """The files askcat made in this chat (make_file), as the page's answers say they were made ({node, tool, args}), those the account can
    still read and not in the trash: [{node, name, format}], the newest last"""
    from corecat.storage.store import StoreError, Who
    nodes = []
    for m in messages:
        files = (m.get('made') or {}).get('files') if isinstance(m, dict) and m.get('role') == 'assistant' and isinstance(m.get('made'), dict) else None
        for f in files or []:
            if isinstance(f, dict) and f.get('tool') == makefile.NAME and isinstance(f.get('node'), str) and f['node'] not in [x for x, _ in nodes]:
                nodes.append((f['node'], f.get('args') if isinstance(f.get('args'), dict) else {}))
    out, who = [], Who(user, made.APP, picks=True)
    for node, args in nodes[-MADE_MOST:]:
        try:
            n = dict(app.core.store.need(who, node, 'read'))
            if app.core.store.in_trash(app.core.store.node(node)):
                continue
        except (StoreError, KeyError, TypeError):
            continue
        name = str(n.get('name') or args.get('name') or 'file')
        fmt = str(args.get('format') or '').lower() or (name.rsplit('.', 1)[-1].lower() if '.' in name else '')
        out.append({'node': node, 'name': name, 'format': fmt})
    return out


def _made_read(user, node: str):
    """A file askcat made, read as an attached one is (attach.read_doc): None where it can't be (gone, locked, too big)"""
    from corecat.storage.store import StoreError, Who
    who = Who(user, made.APP, picks=True)
    try:
        n = dict(app.core.store.need(who, node, 'read'))
        o = dict(app.core.store.object_of(who, node))
    except StoreError:
        return None
    if o.get('locked') or (o.get('size') or 0) > attach.MAX_FILE:
        return None
    data = b''.join(app.core.store.read(o))
    pdf = (o.get('type') or '').startswith('application/pdf') or str(n['name']).lower().endswith('.pdf')
    return attach.read_doc(data, n['name'], pdf, user['id'])


OUTCOMES_MOST = 8  # (earlier answers told of, the newest)
SAID_WORD = {'once': 'allowed', 'chat': 'allowed for the chat', 'go': 'allowed', 'no': 'not allowed', 'late': 'not answered in time'}


def outcome_line(turn: dict, state_of=lambda step: None, most: int = 100) -> str:
    """One earlier answer's cards and steps, as the model is told them with it ('' for none). `state_of(step)`: 'done' or 'undone', or None"""
    parts = []
    for x in turn.get('said') or []:
        if not isinstance(x, dict) or x.get('said') in ('scope', 'admin', 'off'):
            continue
        what = ' '.join(str(x.get('what') or '').split())[:most]
        if x.get('kind') == perm.QUESTION:
            parts.append(f"a question ({what}): {'answered' if x.get('said') == 'once' else 'skipped'}")
            continue
        one = f"{x.get('tool')} ({what}): {SAID_WORD.get(x.get('said'), str(x.get('said')))}"
        if x.get('left'):
            one += f"; unticked by the person, left as they were: {'; '.join(map(str, x['left'][:20]))}"
        if x.get('failed'):
            one += f"; but it failed, so nothing was done: {' '.join(str(x['failed']).split())[:150]}"
        parts.append(one)
    for st in turn.get('steps') or []:
        if not isinstance(st, dict) or not st.get('id'):
            continue
        now = state_of(st)
        parts.append(f"done as one step {st['id']} in {st.get('app')} ({' '.join(str(st.get('label') or '').split())[:80]})"
                     + ('; since undone' if now == 'undone' else '; not undone' if now == 'done' else '') + f"; to undo it: {st.get('app')}_undo")
    for f in turn.get('files') or []:  # (a file make_file made: named, and how it's read again (next-40-context))
        if isinstance(f, dict) and f.get('tool') == makefile.NAME and isinstance(f.get('name'), str):
            args = f.get('args') if isinstance(f.get('args'), dict) else {}
            fmt = str(args.get('format') or '').lower() or (f['name'].rsplit('.', 1)[-1].lower() if '.' in f['name'] else 'file')
            size = f", {f['chars']} chars" if isinstance(f.get('chars'), int) and not isinstance(f.get('chars'), bool) else ''
            parts.append(f'made "{" ".join(f["name"].split())[:120]}" ({fmt}{size}); read it with read_attachment')
    return '[askcat, not the person, of this answer: ' + '. '.join(parts) + '. Never quote this note.]' if parts else ''


# (a report of the work done (a summary of it, a file of it): from askcat's own record, not from what the answers said (s6: a report PDF that
# repeated an answer's false "removed", a made-up highlight, ids and a placeholder))
REPORTS = re.compile(r'보고|요약|한 일|했던|해 온|지금까지|진행 상황|결과를? 정리|\breport|\bsummar|what (?:you|we) (?:have )?(?:did|done)|done so far|recap', re.I)
RECORD_MOST = 12  # (earlier answers in the record, the newest)


def work_record(turns: list, state_of=lambda step: None) -> str:
    """What the chat's earlier answers did, as askcat recorded it (each card and what the person said, whether the tool failed, each step and
    whether it's undone since, and how many changes each tool made and failed), for the model to report on ('' for nothing done)"""
    lines = []
    done = [t for t in turns if isinstance(t, dict) and t.get('role') == 'assistant' and (t.get('said') or t.get('steps') or t.get('calls'))][-RECORD_MOST:]
    for i, t in enumerate(done, 1):
        parts = []
        if line := outcome_line({'said': t.get('said'), 'steps': t.get('steps')}, state_of, 300):
            parts.append(line.removeprefix('[askcat, not the person, of this answer: ').removesuffix(' Never quote this note.]'))
        counts = {}
        for c in t.get('calls') or []:
            if isinstance(c, dict) and c.get('kind') == 'change' and isinstance(c.get('tool'), str):
                counts.setdefault(c['tool'], [0, 0])[0 if c.get('ok') else 1] += 1
        if counts:
            parts.append('changes called: ' + ', '.join(f'{k} {v[0]} done' + (f', {v[1]} failed' if v[1] else '') for k, v in counts.items()))
        if parts:
            lines.append(f'{i}. ' + ' '.join(parts))
    if not lines:
        return ''
    return ("askcat's record of what was done in this chat so far (from the apps themselves; where an earlier answer says otherwise, this record is "
            'right). For any report or summary of the work, use only this: what was done, with the names it gives; say plainly what failed, '
            'what was not allowed and what was undone since; leave out what is not in it, and never write ids or placeholders. Never quote it as it is:\n'
            + '\n'.join(lines))


def _work_record_of(user, chat: str) -> str:
    steps_ = getattr(app.core, 'steps', None)

    def state_of(st):
        try:
            return steps_.get(user, st['app'], st['id'])['state'] if steps_ is not None else None
        except Exception:
            return None
    return work_record(trash_of(user['id'], chat).get('turns') or [], state_of)


def _with_outcomes(user, chat: str, messages: list) -> list:
    """The messages, each earlier answer with its outcome_line after its words (by its id, from the chat's record)"""
    turns = {t['id']: t for t in (trash_of(user['id'], chat).get('turns') or []) if isinstance(t, dict) and t.get('role') == 'assistant' and isinstance(t.get('id'), str)}
    steps_ = getattr(app.core, 'steps', None)

    def state_of(st):
        try:
            return steps_.get(user, st['app'], st['id'])['state'] if steps_ is not None else None
        except Exception:
            return None
    ids = [m.get('id') for m in messages if isinstance(m, dict) and m.get('role') == 'assistant' and m.get('id') in turns]
    told_ = set(i for i in ids if turns[i].get('said') or turns[i].get('steps') or any(isinstance(f, dict) and f.get('tool') == makefile.NAME for f in turns[i].get('files') or []))
    told_ = set([i for i in ids if i in told_][-OUTCOMES_MOST:])
    out = []
    for m in messages:
        if isinstance(m, dict) and m.get('id') in told_ and isinstance(m.get('content'), str) and (line := outcome_line(turns[m['id']], state_of)):
            m = {**m, 'content': f"{m['content']}\n\n{line}"}
        out.append(m)
    # (the answer just before was undone since, by the page's Undo: "what's left?" was answered from what it had read before (task 57 D))
    if ids and (undone := [st for st in turns[ids[-1]].get('steps') or [] if isinstance(st, dict) and st.get('id') and state_of(st) == 'undone']):
        out = apptools.noted(out, undone_note(undone))
    return out


def undone_note(steps: list) -> str:
    """What the model is told with the newest question, when the person has undone the changes of the answer before it"""
    apps_ = sorted({str(st.get('app')) for st in steps})
    what = '; '.join(f"{' '.join(str(st.get('label') or '').split())[:80]} in {st.get('app')}" for st in steps[:5])
    return (f"[askcat, not the person: since your last answer, the person has undone its changes ({what}): those are back as they were before. "
            f"What you read or said of them before is out of date. Before you tell what is there now, read it again with {' and '.join(apps_)}'s tools. Never quote this note.]")


def _chat_files():
    """The chats that have been quiet for a while, as files to read (chatfile.py): on a thread, the loop not held"""
    asyncio.get_running_loop().run_in_executor(None, lambda: chatfile.write_due(app.core) if app.core else 0)


def _words(m: dict) -> str:
    c = m.get('content')
    return c if isinstance(c, str) else '\n'.join(p['text'] for p in c or [] if isinstance(p, dict) and p.get('type') == 'text' and isinstance(p.get('text'), str))


@app.route.get('/web/icon')
async def web_icon(user, host: str):
    """A site's icon, for the pages an answer read: got by the server, so the site never sees the person's browser"""
    _access(user)
    if not web_on() or len(host) > 253:
        raise HTTPException(404, 'no such icon')
    return {'icon': await web.icon(host)}


def _wanted(uid, keep) -> bool:
    """Whether an answer's chat is still there for it (deleted, in the trash, or its question edited while it waited: no)"""
    db = _db()
    if db.one("select 1 from sync_ops where user_id = ? and app = 'askcat' and json_extract(body, '$.k') = 'del' and json_extract(body, '$.id') = ? limit 1", uid, keep['chat']):
        return False
    from . import trash
    chat = trash.chats_of(db, uid).get(keep['chat'])
    return not chat or not (chat.get('trashed') or keep['id'] in chat.get('cut', []))


SKILLS_ASKED = re.compile(r'스킬|skill|슬래시|slash|명령어|(?:^|\s)/[a-z]', re.I)  # ("/name" as typed, never a path in an address)


def _skills_asked(user, messages: list) -> list:
    """The person's questions typed as "/name input", each as its skill's prompt (the newest one's use kept, for the "/" list's order)"""
    asked = [i for i, m in enumerate(messages) if isinstance(m, dict) and m.get('role') == 'user' and isinstance(m.get('content'), str) and slash.typed(m['content'])]
    if not asked:
        return messages
    out = list(messages)
    for i in asked:
        name, given = slash.typed(out[i]['content'])
        try:
            e = slash.find(app.core, user, name, apptools.ME)
        except slash.Missing:
            continue
        out[i] = {**out[i], 'content': slash.expand(e, given)}
        if i == asked[-1] and i == max(j for j, m in enumerate(out) if isinstance(m, dict) and m.get('role') == 'user'):
            slash.used(_db(), user['id'], e)
    return out


def _ended(state) -> dict:
    """How an answer ended, as the page is told"""
    return {'finish': state['finish'], 'error': state['error'], 'length': window.units(state['text']), 'tlength': window.units(state['thought']), 'repeating': state['repeating'],
            'took_ms': state.get('took_ms'), 'thought_ms': state['thought_ms'], 'unread': state['unread'], 'clipped': state['clipped'], 'cut_files': state.get('cut_files'), 'kept': state['kept'], 'web': state['web'], 'work': state['work'], 'said': state['said'], 'plan': state['plan'],
            'files': state['files'], 'figures': state['figures'], 'undrawn': state['undrawn'], 'blank': state.get('blank', False), **({'by': state['by']} if state.get('by') else {}),
            **({'summed': state['summed'], 'summary': state['summary']} if state.get('summed') else {}), **({'steps': list(state['steps'])} if state.get('steps') else {}),
            **({'calls': list(state['calls'])} if state.get('calls') else {}), **({'unverified': True} if state.get('unverified') else {}), **({'applied': state['applied']} if state.get('applied') else {}),
            **({'tools_given': state['choice'].by_why()} if state.get('choice') else {})}


def _instead(x) -> dict | None:
    """Answered by another model than the chat's, as that one can't take what's attached: what, and whose place (the page's words, kept with the answer)"""
    return {'kind': x['kind'], 'of': x['of'][:200]} if isinstance(x, dict) and x.get('kind') in ('see', 'hear') and isinstance(x.get('of'), str) else None


async def _drawing_first(user, ask, req, put, model, words, permits, secret, holder, chat, temp, moved, session):
    """The answer of a model that takes no tools: the picture, if its prompt asks for one (the light model sees to it: suits.py); else the model's"""
    en = await suits.asks_for_one(sys.modules[__name__], words) if model else None
    if en:
        t = suits.tool(sys.modules[__name__], user, put, [], model, secret, holder, chat, temp, moved, session, permits)
        if (await permits.may(t, en))[0] != 'no':
            _, why = await suits.draw(sys.modules[__name__], user, put, model, en, None, secret, holder, chat(), temp, moved, session)
            if why:
                raise ProviderError(502, why)
            yield chunk(new_id(), req['model'], {'askcat_placed': put.placed()}, 'stop')
            return
    async with contextlib.aclosing(ask(req)) as it:
        async for c in it:
            yield c


def _after_tools(messages: list) -> bool:
    """A tool's result came after the newest message of the person's"""
    for m in reversed(messages):
        if isinstance(m, dict) and m.get('role') == 'tool':
            return True
        if isinstance(m, dict) and m.get('role') == 'user':
            return False
    return False


async def _fitting(provider, req: dict, name: str, state: dict, last: int, sums: summary.Chat | None = None, told=lambda on: None, reading=lambda *a: None):
    """The answer's chunks, the chat made to fit in what a model of the server's Ollama reads at once, room for the answer left: its oldest
    exchanges summarised (summary.py: `summed`, how many exchanges the summary covers), or, with none to be had, left out, whole (`unread`:
    how many messages); the newest question too long by itself, cut short (`clipped`). The files attached in the chat (attach.Docs,
    `state['docs']`) go ahead of the oldest message kept, whole, or as much of each as fits beside the chat's newest exchange (`cut_files`),
    with askcat's notes of the rest (parts.py: made now, `reading` told of each part, where the file wasn't attached just now; a request of
    the whole file done in steps over every part first). Others' models are given every file whole, and say what they say"""
    docs = state.get('docs') or attach.Docs()
    if not _ollama_ish(provider):
        req['messages'] = apptools.noted(docs.place(req['messages'], None), state.get('hint') or '')
        async with contextlib.aclosing(provider.stream(req)) as it:
            async for c in it:
                yield c
        return
    most = await context_of(name)
    base = most - min(window.ROOM, most // 4)  # (what's read at once, the answer's room left out: the files' share is of this, the same each turn)
    most = base - window.of_tools(req.get('tools'))  # (the tools are read with the prompt too)
    all_, by = req['messages'], 1.0  # (by: how many more tokens the model's server counted than askcat does, once it said)
    ask = None
    if sums:
        ask = summary.asker(provider, name, 'thinking' in await _caps_of(sums.model))
    if docs.readers and not state.get('read_once'):  # (once an answer, not again in its later rounds)
        state['read_once'] = True
        await _read_whole(provider, name, docs, state, await context_of(name), reading)
    if state.get('pdf_first') and not state.get('pdf_read'):  # (a pdfcat PDF asked of whole: read in steps, in this turn)
        state['pdf_read'] = True
        try:
            docs.told = await state['pdf_first'](summary.asker(provider, name, 'thinking' in await _caps_of(state.get('model') or '')), await context_of(name))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f'askcat: a PDF on the pdfcat bookshelf could not be read whole: {type(e).__name__}')
    told_t = window.tokens({'content': docs.told}) if docs.told else 0  # (what the steps made, said with the question: counted beside it)
    part_ = docs.part()  # (fewer pages for a question not about the files, once askcat's notes stand for the rest (next-40-context))

    def told_room(by_):  # (what the steps made may have: what's left beside the system's words, the newest exchange and a little of the chat)
        return max(TOLD_LEAST, int(most / by_) - sum(map(window.tokens, lead)) - newest - 200 - min(earlier, attach.DOC_KEEP))
    for n in range(6):
        # (the files: what's left beside the system's words, the newest exchange and a little of the chat before it)
        lead, segs = summary.segments(all_)
        newest = sum(window.tokens(m) for s_ in segs[-last:] for m in s_)
        earlier = sum(window.tokens(m) for s_ in segs[:-last] for m in s_)  # (of the chat before it, some kept beside the files: the rest summarised)
        if docs.told and told_t > (fit := told_room(by)):  # (more than fits, a long file at a small context (check-1229 C2): cut short, never stopped)
            docs.told = parts.shorter(docs.told, fit)
            told_t = window.tokens({'content': docs.told})
        room = attach.doc_room(int(base / by), int(most / by) - sum(map(window.tokens, lead)) - newest - told_t - 200, earlier, docs.whole and docs.can_read and not docs.told, part_)
        block = window.tokens({'content': docs.block(room)}) if docs.all else 0
        conv, measured = int(most - (block + told_t) * by), int(by * sum(map(window.tokens, all_))) if by > 1 else None
        kept, out = window.trim(all_, conv, last, measured)
        state['unread'], state['summed'], state['summary'] = out, 0, None
        if out and sums:
            put = await sums.fit(all_, conv, last, measured, ask, told)
            if put is not None:
                u = sums.used
                kept, state['unread'], state['summed'] = put, 0, u['upto']
                state['summary'] = {'upto': u['upto'], 'text': u['text'], 'made': u['made']}
        req['messages'] = docs.place(kept, room)
        state['cut_files'] = list(docs.cut) or None
        if docs.asked_whole:  # (asked whether they were read to the end: what was given, as it is (task 57, s1 5))
            req['messages'] = apptools.noted(req['messages'], docs.read_note())
        elif docs.cut and docs.about:  # (and said with a question about them: what isn't given, and how it's read. Not with any other
            # (next-40-context: "read the file you just made" was answered about the PDF, a bibcat question pulled back to it))
            req['messages'] = apptools.noted(req['messages'], docs.reminder())
        elif docs.told:  # (a pdfcat PDF read whole in steps: what they made)
            req['messages'] = apptools.noted(req['messages'], docs.told)
        # (the answer's language, as the very last words of the newest message: after every note of askcat's (language.py). To the server's
        # own model only where the question's own words don't already say it, or where other words come in (files, tools' results), or with
        # no tools to choose from: told before it chose a tool, gemma4:e4b looked with one for 0-3 of 15 Korean questions of
        # tests/real_app_picks.py, against 8 of 15 untold)
        # (after a tool's result: at its end, the very last words: put with the question before it, gemma4:e4b answered a Korean question
        # in English after bibcat's English result 4/5, once the search-off sentence (Korean) wasn't before the chat (task 57))
        if _after_tools(req['messages']) and state.get('hint') and req['messages'][-1].get('role') == 'tool' and isinstance(req['messages'][-1].get('content'), str) and state['hint'] not in req['messages'][-1]['content']:
            req['messages'] = tools.as_sent(req['messages'], '\n\n' + state['hint'])
        elif _after_tools(req['messages']) and state.get('hint') and state['hint'] not in str(req['messages'][-1].get('content')):
            # (next-44: after every tool's result, errors too, whatever came last: a result with pictures, askcat's note after a refused
            # or wrong call. Answered in English after an English error before)
            req['messages'] = [*req['messages'], {'role': 'system', 'content': state['hint']}]
        elif state.get('hint_now') or docs.all or not req.get('tools') or _after_tools(req['messages']):
            req['messages'] = apptools.noted(req['messages'], state.get('hint') or '')
        if sums:  # (what the model's server counts of what's sent next is the files' and the tools' too)
            sums.seen, sums.sent = (all_, conv, measured), [*req['messages'], *([{'content': json.dumps(req['tools'])}] if req.get('tools') else [])]
        try:
            async with contextlib.aclosing(provider.stream(req)) as it:
                async for c in it:
                    yield c
            return
        except TooLong as e:  # (refused before a word of it)
            if n == 5:
                raise ProviderError(413, 'this is longer than the model can read at once', 'too_long') from None
            had = sum(map(window.tokens, req['messages'])) + window.of_tools(req.get('tools'))
            real = e.tokens or int(had * 1.3) + most
            was, by = by, max(by * 1.05, real / max(1, had))
            if docs.all and room > 0 or docs.told and told_room(by) < told_t or len(window.trim(kept, most, last, int(real * sum(map(window.tokens, kept)) / max(1, had)))[0]) < len(kept):
                continue  # (counted as the server counts: the files or what the steps made cut shorter, or more of the chat left out)
            by = was
            cut = window.clip(all_, min(0.95, 1 - most / real + 0.03))
            if not cut:
                raise ProviderError(413, 'this is longer than the model can read at once', 'too_long') from None
            all_, state['clipped'] = cut, True


TOLD_LEAST = 1000  # (tokens what the steps over a long file made keep, however little room is left)
SUMMARY_PATIENCE = 900.0  # (seconds one made after an answer waits for the server's models to be free, at most)


async def _read_whole(provider, name: str, docs: attach.Docs, state: dict, ctx: int, reading):
    """Before an answer, in its turn: the files given in part read whole (parts.py). A request of the whole file: done in steps over every
    part, what they made said with the question (`docs.told`); else the notes missing of a file attached before this question, made now (one
    attached just now: after this answer, in the background, so its first answer doesn't wait)"""
    guess = docs.shown_guess(ctx)
    cut = [d for d in docs.all if d.n in docs.readers and guess.get(d.n, len(d.pages)) < len(d.pages)]
    if not cut:
        return
    r0 = docs.readers[cut[0].n]
    ask = summary.asker(provider, name, 'thinking' in await _caps_of(r0.model))
    if docs.whole:
        count = parts.asked_count(state.get('asked') or '')
        said = []
        for d in cut:
            r = docs.readers[d.n]
            made = await r.steps(ask, state.get('asked') or '', state.get('tongue') or 'the language of the person', reading, count if len(cut) == 1 else None)
            if made:
                said.append(parts.together(r, made, state.get('tongue') or 'the language of the person', count if len(cut) == 1 else None))
        docs.told = '\n\n'.join(said)
        return
    for d in cut:
        r = docs.readers[d.n]
        if not d.fresh and r.missing():
            await r.make(ask, reading)


def _notes_ahead(user, model: str, secret, holder, r: parts.Reader):
    """After an answer: the notes of a file given in part, made in the background, one part at a time as a small job is (people's answers
    first), for the next question"""
    key = (user['id'], r.source)
    if (t := parts.ahead.get(key)) and not t.done():
        return

    async def go():
        began = time.monotonic()
        for _ in range(parts.TRIES):
            missing = r.missing()
            if not missing or not accounts.same(_db(), user):
                return
            while turns.busy():
                if time.monotonic() - began > SUMMARY_PATIENCE:
                    return
                await asyncio.sleep(0.5)
            try:
                provider, name = _resolve(user, model, secret, holder)
            except HTTPException:
                return
            try:
                ask = summary.asker(provider, name, 'thinking' in await _caps_of(model))
                for s_ in missing:
                    if not await turns.job(r.note(ask, s_)):
                        return
            except gate.GaveWay:
                continue
            except Exception as e:
                return print(f'askcat: the notes of a file could not be made: {type(e).__name__}')
            finally:
                await provider.client.aclose()
    task = asyncio.get_running_loop().create_task(go())
    parts.ahead[key] = task
    task.add_done_callback(lambda _: parts.ahead.get(key) is task and parts.ahead.pop(key, None))


PDF_AT_ONCE = 3  # (pages of a pdfcat PDF askcat reads in one call of its read_page, for itself: within what a tool's result gives (apptools.MOST_TEXT))
PDF_READS = ('read_page', 'search', 'find_passages')  # (pdfcat's tools that read a PDF's text: one of them on a long PDF, and askcat reads it whole)
_pdf_text: 'collections.OrderedDict[tuple, list[str]]' = collections.OrderedDict()  # ((account, source): its pages' text, the latest read)


async def _pdf_doc(user, by_name: dict, lang: str, file: str):
    """A PDF on the pdfcat bookshelf as attach.Doc, every page read through pdfcat's own read_page as the person (kept a while by its file
    and when it changed), and its source for parts.py; None: not one there, or not read"""
    info = await apptools.call(app.core, user, by_name[('pdfcat', 'info')], {'file': file}, lang)
    data = info.get('data') if isinstance(info.get('data'), dict) else {}
    fid, n = data.get('file'), data.get('pages')
    if not isinstance(fid, str) or not isinstance(n, int) or n < 2:
        return None
    source = f"pdfcat:{fid}:{data.get('changed') or ''}"
    pages = _pdf_text.get((user['id'], source))
    if pages is None:
        pages = [''] * n
        for i in range(1, n + 1, PDF_AT_ONCE):
            want = list(range(i, min(n, i + PDF_AT_ONCE - 1) + 1))
            for ask_ in ([want] if len(want) == 1 else [want, *([k] for k in want)]):
                r_ = await apptools.call(app.core, user, by_name[('pdfcat', 'read_page')], {'file': fid, 'pages': ','.join(map(str, ask_))}, lang)
                text = next((f.get('text') or '' for f in r_.get('files') or [] if f.get('text')), '')
                if '[Cut here' in text and len(ask_) > 1:
                    continue  # (too long at once: page by page)
                for m in re.finditer(r'\[Page (\d+)\]\n(.*?)(?=\n\n\[Page \d+\]\n|\Z)', text, re.S):
                    if 1 <= int(m.group(1)) <= n:
                        pages[int(m.group(1)) - 1] = m.group(2)
                break
        _pdf_text[(user['id'], source)] = pages
        while len(_pdf_text) > attach.READ_KEPT:
            _pdf_text.popitem(last=False)
    meta = data.get('metadata') if isinstance(data.get('metadata'), dict) else {}
    title = attach._meta_title(str(meta.get('Title') or meta.get('title') or ''), data.get('name') or '') or data.get('name') or 'the PDF'
    return attach.Doc(0, data.get('name') or 'file.pdf', pages, True, source, n, title), fid


async def _pdf_whole(user, model: str, temp: bool, state: dict, by_name: dict, lang: str, file: str, ask, ctx: int) -> str:
    """A pdfcat PDF too long for the model to read at once, read whole in parts (parts.py, as an attached file is): a request of the whole
    file done in steps over every part, or the notes of every part (made once, kept by its file); what's said of it to the model ('' for one
    that fits)"""
    got = await _pdf_doc(user, by_name, lang, file)
    if not got:
        return ''
    d, _ = got
    if sum(window.tokens({'content': p}) for p in d.pages) <= ctx * 0.4:  # (it fits: read as it is, nothing added)
        return ''
    r = parts.Reader(None if temp else _db(), user['id'], d, d.key, model, ctx)
    progress = state.get('read_told') or (lambda *x: None)
    tongue = state.get('tongue') or 'the language of the person'
    if state.get('whole'):
        count = parts.asked_count(state.get('asked') or '')
        return parts.together(r, await r.steps(ask, state.get('asked') or '', tongue, progress, count), tongue, count)
    await r.make(ask, progress)
    return parts.notes_note(r, '', parts.room_of(ctx))


def _pdf_reader(user, provider, own_name: str, model: str, lane, temp: bool, state: dict, specs: list[dict], lang: str, session: str):
    """apptools.as_tools' `after` for pdfcat's tools that read text: the PDF read (its `file`, or the one most of the passages found are of),
    if too long for the model to read at once, read whole by askcat in parts through pdfcat's own read_page, as the person (_pdf_whole):
    what that makes added to the result, once an answer. Each part asked in the account's turn, as an answer's round is"""
    by_name = {(s_['app'], s_['name']): s_ for s_ in specs}

    async def after(s, a, got):
        if s['app'] != 'pdfcat' or s['name'] not in PDF_READS or ('pdfcat', 'info') not in by_name or ('pdfcat', 'read_page') not in by_name or state.get('pdf_read'):
            return ''
        file = str(a.get('file') or '').strip()
        if not file and isinstance(got.get('data'), dict):  # (found passages: the file most of them are of)
            hits = [h.get('file') for h in (got['data'].get('hits') or got['data'].get('passages') or []) if isinstance(h, dict) and isinstance(h.get('file'), str)]
            file = max(set(hits), key=hits.count) if hits else ''
        if not file:
            return ''
        state['pdf_read'] = True
        inner = summary.asker(provider, own_name, 'thinking' in await _caps_of(model))

        async def ask(messages, most):
            async with turns.turn(lane, user['id'], None, session):
                return await inner(messages, most)
        return await _pdf_whole(user, model, temp, state, by_name, lang, file, ask, await context_of(own_name))
    return after


async def _pdf_named(user, specs: list[dict], lang: str, words: str) -> str | None:
    """The pdfcat PDF a request of a whole file names ("pdfcat에 있는 1512.03385.pdf 논문 전체로 퀴즈"): its id, by its id (pdfcat's panel
    says it), its name or title in the words, or the bookshelf's only one; None for none (the model may still read one, and _pdf_reader sees to it then)"""
    by_name = {(s_['app'], s_['name']): s_ for s_ in specs}
    if ('pdfcat', 'list_files') not in by_name:
        return None
    try:
        got = await apptools.call(app.core, user, by_name[('pdfcat', 'list_files')], {}, lang)
    except Exception:
        return None
    files = [f for f in ((got.get('data') or {}).get('files') or []) if isinstance(f, dict) and isinstance(f.get('file'), str) and not f.get('locked')]
    low = (words or '').lower()
    if by_id := [f for f in files if len(f['file']) >= 8 and f['file'] in (words or '')]:  # (its id, as pdfcat's panel says it: "its file id is …")
        return by_id[0]['file']
    named = [f for f in files if (n := re.sub(r'\.pdf$', '', str(f.get('name') or ''), flags=re.I).lower()) and len(n) >= 3 and n in low]
    pick = named[0] if named else files[0] if len(files) == 1 else None
    return pick['file'] if pick else None


async def _summary_ahead(user, model: str, secret, holder, sums: summary.Chat, upto: int, before, segs, room: int, cap: int):
    """A summary made after an answer, for the next question: as a small job is (people's answers first), and kept with the chat"""
    began = time.monotonic()
    for _ in range(summary.TRIES):
        while turns.busy():
            if time.monotonic() - began > SUMMARY_PATIENCE:
                return
            await asyncio.sleep(0.5)
        if (h := sums.best(upto)) and h['upto'] >= upto or not accounts.same(_db(), user):
            return
        try:
            provider, name = _resolve(user, model, secret, holder)
        except HTTPException:
            return
        try:
            thinks = 'thinking' in await _caps_of(model)
            text = await turns.job(summary.write(summary.asker(provider, name, thinks), before, segs, room, cap))
        except gate.GaveWay:
            continue
        except Exception as e:
            return print(f'askcat: a summary could not be made: {type(e).__name__}')
        finally:
            await provider.client.aclose()
        if text and accounts.same(_db(), user):
            sums.keep(upto, text)
        return


@app.route.get('/summary')
def read_summary(user, chat: str, upto: int):
    """The summary of a chat's first `upto` exchanges an answer read in place of them"""
    _access(user)
    got = summary.read(_db(), user['id'], chat, upto) if 0 < len(chat) <= 64 else None
    if not got:
        raise HTTPException(404, 'no such summary')
    return got


def _names(x) -> list[str]:
    """A list of apps' names the page sent"""
    return [a for a in x if isinstance(a, str) and apptools.APP_NAME.match(a)][:20] if isinstance(x, list) else []


def _keep_of(k):
    if k is None:
        return None
    t = k.get('turn') if isinstance(k, dict) else None
    ok = (isinstance(k, dict) and isinstance(k.get('chat'), str) and 0 < len(k['chat']) <= 64 and isinstance(t, dict)
          and isinstance(t.get('id'), str) and 0 < len(t['id']) <= 56 and isinstance(t.get('at'), (int, float)))
    if not ok:
        raise HTTPException(400, 'keep: {chat, turn: {id, at}}')
    return {'chat': k['chat'], 'id': t['id'], 'at': t['at']}


def trash_of(uid, chat: str) -> dict:
    from . import trash
    return trash.chats_of(_db(), uid).get(chat) or {}


CHAT_LATE = 60.0  # (seconds the page's own change, the chat a first answer is in, may come after the answer)


def _keep_in_order(uid, chat: str, put) -> bool:
    """An answer put among the account's chats (`put`), once its chat is there: a quick one may be done before the page has sent the chat, and a browser reading the changes as they're numbered has nowhere to
    put an answer that comes before its chat. False: not yet. The page is told so, and sends its own, after the chat; it's put here all the same once the chat has come, should that page have gone"""
    if trash_of(uid, chat):
        put()
        return True

    async def later():
        end = time.monotonic() + CHAT_LATE
        while time.monotonic() < end:
            await asyncio.sleep(0.5)
            if trash_of(uid, chat):
                return put()
    task = asyncio.get_running_loop().create_task(later())
    _late.add(task)
    task.add_done_callback(_late.discard)
    return False


_late: set = set()


def _keep_answer(uid, keep, model, state, run='', before=''):
    """The finished answer as a change to the account's chats (as askcat-web's own: chats.ts), numbered after the rest"""
    turn = {'id': keep['id'], 'role': 'assistant', 'content': before + state['text'], 'model': model, 'at': keep['at'], **({'took_ms': state['took_ms']} if state.get('took_ms') else {})}
    if state['thought']:
        turn['thought'], turn['thought_ms'] = state['thought'], state['thought_ms']
    if state['error']:
        turn['error'] = state['error']['message']
    if state['finish'] == 'stopped':
        turn['stopped'] = True
        if state.get('interrupted'):  # (by the person's next message)
            turn['interrupted'] = True
    if state['finish'] == 'lost':
        turn['lost'] = True
    if state.get('web'):
        turn['web'] = state['web']
    # (carried on: what was shown in it before goes on being its own)
    was = next((t for t in (trash_of(uid, keep['chat']).get('turns') or []) if t.get('id') == keep['id']), {}) if before else {}
    for f in ('files', 'figures', 'undrawn', 'instead'):
        if got := state.get(f) or was.get(f):
            turn[f] = got
    if state.get('work'):
        turn['work'] = state['work']
    if state.get('said'):  # (what the person was asked, and said)
        turn['said'] = state['said']
    if steps_ := state.get('steps') or was.get('steps'):  # (what the apps' tools did as steps, each to undo at once: corecat 1.12.0)
        turn['steps'] = steps_
    if applied_ := state.get('applied') or was.get('applied'):  # (next-49: the light changes done at once: shown done, undone with the steps)
        turn['applied'] = applied_
    if calls_ := state.get('calls') or was.get('calls'):  # (the apps whose tools it called: [{app, tool, kind, ok, n}], as AppCalls.tsx reads them (task 55, 21))
        turn['calls'] = calls_
    if state.get('choice'):  # (which of the apps' tools it was given, and why, by name alone (toolchoice.py); not shown in the page)
        turn['tools_given'] = state['choice'].by_why()
    if state.get('unverified'):  # (it says something was done, and no change was made in it (task 55, 33): the page says so, muted)
        turn['unverified'] = True
    if state.get('plan') and turn['content']:
        turn['plan'] = True
    if state.get('repeating'):
        turn['repeating'] = True
    if state.get('by'):  # (of a group: which of its servers answered)
        turn['by'] = state['by']
    if state['finish'] == 'length':  # (the model's limit reached: it can be carried on)
        turn['cut_off'] = True
    elif state.get('blank') or not turn['content'] and not turn.get('undrawn') and not state['error'] and state['finish'] not in ('stopped', 'lost'):
        turn['blank'] = True
    for f in ('unread', 'clipped', 'summed', 'cut_files'):
        if state.get(f):
            turn[f] = state[f]
    oid = f"answer-{keep['id']}" if not before else f"more-{keep['id'][:40]}-{run[-12:]}"  # (an answer is kept once; each time it's carried on, once more)
    apptools.sync_put(app.core, uid, {'k': 'turn', 'chat': keep['chat'], 'turn': turn}, id=oid)


@app.route.get('/chat/{run}')
def chat_state(user, run: str, after: int = 0, tafter: int = 0):
    r = _runs.get((user['id'], run))
    if not r:
        raise HTTPException(404, 'no such run')
    (after, text), (tafter, thought) = window.after(r['text'], after), window.after(r['thought'], tafter)
    return {'at': after, 'text': text, 'tat': tafter, 'thought': thought, 'done': r['done'], 'usage': r['usage'], 'waiting': r['waiting'], 'ask': r['ask'], 'doing': r['doing'], 'summarising': r.get('summarising', False), 'reading': None if r['done'] else r.get('reading'), **_ended(r)}


class Repeats:
    """An answer going round in circles: the same line (numbers at its start and in brackets left out: "[72] 빌리 퀸, …" and
    "[73] 빌리 퀸, …" are one) three times in a row, or the same long stretch of text three times over. Fed the whole answer so far.
    A table's row, and a list's line, keep the numbers in them: "| ResNet-34 | 34 | 24.5 % |" and "| ResNet-50 | 50 | 22.9 % |", or
    "1. ResNet-34: 24.5 %" and "2. ResNet-50: 22.9 %", are rows of a table, not a loop (only the list's own number at the start is left out)"""
    TIMES, LONG = 3, 120
    LEAD = re.compile(r'^\s*(?:[\[(]?\d+[\])]?[.)]?\s*|[-*•]\s*)+')
    NUMBERS = re.compile(r'\[\d+\]|\d+')

    def __init__(self):
        self.seen = 0

    def norm(self, line: str) -> str:
        if line.lstrip().startswith('|'):
            out = line  # (a table's row: alike only if the very same)
        else:
            lead = self.LEAD.match(line)
            out = line[lead.end():] if lead else self.NUMBERS.sub('', line)
        return re.sub(r'\s+', ' ', out).strip().lower()

    def feed(self, text: str) -> bool:
        if len(text) - self.seen < 40:
            return False
        self.seen = len(text)
        lines = [self.norm(x) for x in text.split('\n')[:-1] if x.strip()]  # (whole lines only: the last may be on its way)
        tail = lines[-self.TIMES:]
        if len(tail) == self.TIMES and len(tail[0]) >= 8 and all(x == tail[0] for x in tail):
            return True
        n = self.LONG
        return len(text) >= n * self.TIMES and text[-n:] == text[-2 * n:-n] == text[-3 * n:-2 * n]


class ThinkSplit:
    """A local reasoning model's <think>…</think> at the start of its answer, taken out of the text as it streams (qwen3, deepseek-r1 on
    servers that don't split it themselves): (thought, text) for each piece"""

    def __init__(self):
        self.state, self.held = 'start', ''

    def feed(self, piece: str) -> tuple[str, str]:
        if self.state == 'text':
            return '', piece
        self.held += piece
        if self.state == 'start':
            lead = self.held.lstrip()
            if '<think>'.startswith(lead) and len(lead) < len('<think>'):
                return '', ''  # (not known yet)
            if not lead.startswith('<think>'):
                self.state = 'text'
                out, self.held = self.held, ''
                return '', out
            self.state, self.held = 'think', lead[len('<think>'):]
        at = self.held.find('</think>')
        if at < 0:
            keep = next((n for n in range(len('</think>') - 1, 0, -1) if self.held.endswith('</think>'[:n])), 0)
            out = self.held[:len(self.held) - keep]
            self.held = self.held[len(self.held) - keep:]
            return out, ''
        thought, rest = self.held[:at], self.held[at + len('</think>'):].lstrip('\n')
        self.state, self.held = 'text', ''
        return thought, rest


TEMP_RUN = 60.0  # (seconds a temporary chat's run is kept after it ends, if its page doesn't say it has it)


def _gone_soon(runs: dict, key):
    asyncio.get_running_loop().call_later(TEMP_RUN, lambda: runs.pop(key, None) if (runs.get(key) or {}).get('temp') else None)


@app.route.post('/chat/{run}/keep')
async def keep_chat(user, request, run: str, body):
    """{keep: {chat, turn: {id, at}}}: a temporary chat kept while this answer of it is written: the server puts the answer among the account's chats as it ends. `kept` false: it has
    ended, and the page, which has it, sends it. (On the loop the run is on: never half way through its end)"""
    _access(user)
    keep, r = _keep_of(body.get('keep')), _runs.get((user['id'], run))
    if not r or not keep or r['done']:
        return {'kept': False}
    r['keep'], r['temp'] = keep, False
    if _token_client(request).startswith(CLI):
        r['agent_kept'] = True
    _kept_strictly(user['id'], r)
    return {'kept': True}


def _kept_strictly(uid: int, r: dict):
    """An agent's temporary chat kept in a chat of the person's: its answer goes on in no looser a mode than that chat's, as start_chat's
    (the run's or the keep's by a token; looked at again as the run's permits are made, if the keep came first)"""
    permits, keep = r.get('permits'), r.get('keep')
    if permits is None or not keep or not (permits.scopes is not None or r.get('agent_kept')):
        return
    rec = trash_of(uid, keep['chat'])
    permits.mode = perm.strictest([permits.mode, perm.of(_db(), uid)['mode'], *([rec['mode']] if rec.get('mode') in perm.RULES else [])])


@app.route.post('/chat/{run}/forget')
async def forget_chat(user, run: str):
    """A temporary chat's answer (or picture) its page has, or wants no more: ended, if it isn't, and nothing of it left here"""
    for runs in (_runs, _image_runs):
        r = runs.get((user['id'], run))
        if r and r.get('temp'):
            if not r['done'] and r['task']:
                r['why'] = 'stop'
                r['task'].cancel()
            runs.pop((user['id'], run), None)
    return {'ok': True}


@app.route.post('/kept')
async def kept_chat(user, body):
    """{chat, turns: [answers' ids]}: a temporary chat the person has kept: the small jobs (its name, where it turns to something new), as for any other"""
    _access(user)
    chat, turns = body.get('chat'), body.get('turns')
    if not isinstance(chat, str) or not 0 < len(chat) <= 64 or not isinstance(turns, list) or not all(isinstance(x, str) and 0 < len(x) <= 64 for x in turns):
        raise HTTPException(400, 'chat, turns: ids')
    if light_model():
        from . import light
        for x in turns[-20:]:
            light.later(sys.modules[__name__], user['id'], chat, x)
    return {'ok': True}


# ---------- the files askcat makes (made.py) ----------
# A temporary chat's: its page says now and then that it's there, and holds them as any other it has (made.py: HELD_LEFT, 3 days); one that vanished (the tab closed, the computer off) says no more,
# and the hourly tidy deletes them once both are over
TEMP_LEFT = 12 * 3600.0


def _nodes_of(body) -> list[str]:
    nodes = body.get('nodes')
    if not isinstance(nodes, list) or len(nodes) > 500 or not all(isinstance(x, str) and 0 < len(x) <= 64 for x in nodes):
        raise HTTPException(400, 'nodes: ids')
    return nodes


@app.route.post('/files/made')
def file_made(user, body):
    """{node, temp?}: a file the page has just put on the server for a message (not one that was there before: the page says nothing of that)"""
    _access(user)
    node = body.get('node')
    if not isinstance(node, str) or not 0 < len(node) <= 64:
        raise HTTPException(400, 'node: an id')
    return {'noted': made.note(app.core, user['id'], node, 'attachment', temp=body.get('temp') is True)}


# ---------- chats exported from other services (importer.py): read here, sent nowhere ----------
@app.route.post('/import')
async def import_start(user, body, request):
    """{node, own?}: an export of ChatGPT's or Claude's in My files (a zip, or conversations.json), read into the account's chats on a thread. `own`: the page put it there for this (then it goes once read)"""
    _need_browser(request)
    from corecat.storage.store import StoreError, Who
    _access(user)
    node = body.get('node')
    if not isinstance(node, str) or not 0 < len(node) <= 64:
        raise HTTPException(400, 'node: an id')
    j = importer.job_of(user['id'])
    if j and j.state['state'] == 'reading':
        raise HTTPException(409, 'An import is going on already.')
    most = _number('import_most') or importer.MOST
    store = app.core.store
    try:
        o = await run_in_threadpool(store.object_of, Who(user, 'askcat', picks=True), node)
    except StoreError as e:
        raise HTTPException(e.status, e.detail) from None
    if o['size'] > most << 20:
        raise HTTPException(413, f'The export is bigger than this server takes ({most} MB; import_most in the settings file).')
    at = Path(app.core.config.data_dir) / 'askcat-import'
    at.mkdir(mode=0o700, exist_ok=True)
    path = at / f"{user['id']}-{secrets.token_hex(8)}.part"

    def copy():  # (block by block: never all of it in memory)
        with open(path, 'wb') as f:
            for b in store.read(o):
                f.write(b)
    try:
        await run_in_threadpool(copy)
    except OSError:
        path.unlink(missing_ok=True)
        raise HTTPException(507, 'There is no room on the server to read the export.') from None
    try:
        j = importer.start(app.core, user, path, node, body.get('own') is True, most, *_import_label(body), memories=body.get('memories') is not False)
    except importer.Bad as e:
        path.unlink(missing_ok=True)
        raise HTTPException(409, str(e)) from None
    return j.view()


def _import_label(body) -> tuple[str, str]:
    """The name of the group an import goes in, in the person's language ({name}: the service, {day}), and their day"""
    label, day = body.get('label'), body.get('day')
    label = label if isinstance(label, str) and 0 < len(label) <= 120 and '{name}' in label and set(re.findall(r'\{([^{}]*)\}', label)) <= {'name', 'day'} and label.count('{') == label.count('}') else importer.LABEL
    return label, day if isinstance(day, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', day) else ''


@app.route.post('/import/again')
def import_again(user, body, request):
    """What the last import found in already, brought again as copies, in another group (the export is kept a while for this)"""
    _need_browser(request)
    _access(user)
    try:
        return importer.again(app.core, user, *_import_label(body)).view()
    except importer.Bad as e:
        raise HTTPException(409 if e.code == 'busy' else 410, str(e)) from None


@app.route.delete('/import/kept')
def import_dismiss(user, request):
    """Not again: the export kept for that is let go of"""
    _need_browser(request)
    return {'dismissed': importer.dismiss(user['id'])}


@app.route.get('/import')
def import_view(user):
    """The account's latest import: how far, what came of it (null: none since the server started)"""
    j = importer.job_of(user['id'])
    return {'job': j.view() if j else None}


@app.route.delete('/import')
def import_stop(user, request):
    _need_browser(request)
    return {'stopped': importer.stop(user['id'])}


# ---------- askcat's chats taken out (exporter.py): one to read; all of them, to bring into another askcat ----------
@app.route.post('/export')
def export_start(user, body, request):
    """{memories?, name?}: all the account's chats (and memories, unless `memories` is false) as one zip, made on a thread and put in My files (AppData/askcat/Exports)"""
    _need_browser(request)
    _access(user)
    name = body.get('name')
    name = exporter.file_name(name[:-4] if isinstance(name, str) and name.endswith('.zip') else name or f"askcat-{time.strftime('%Y-%m-%d')}", '.zip')
    try:
        j = exporter.start(app.core, user, body.get('memories') is not False, name)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None
    return j.view()


@app.route.get('/export')
def export_view(user):
    """The account's latest export: how far, and the file it made (null: none since the server started)"""
    j = exporter.job_of(user['id'])
    return {'job': j.view() if j else None}


@app.route.delete('/export')
def export_stop(user, request):
    _need_browser(request)
    return {'stopped': exporter.stop(user['id'])}


@app.route.get('/export/chat/{cid}')
def export_chat(user, request, cid: str):
    """One chat to read: Markdown, or a zip of it with its files (pictures shown in it). ?lang=: the page's language, the words of it in that (who said what)"""
    return _export_read(user, request, cid, exporter.one_chat, 'no such chat')


@app.route.get('/export/group/{gid}')
def export_group(user, request, gid: str):
    """A group's chats to read, each as Markdown, in a zip with their files (the groups in it as folders). ?lang= as for one chat"""
    return _export_read(user, request, gid, exporter.group_chats, 'no such group')


def _export_read(user, request, cid: str, write, none: str):
    import tempfile
    _access(user)
    if not 0 < len(cid) <= 64:
        raise HTTPException(404, none)
    f = tempfile.SpooledTemporaryFile(8 << 20, dir=app.core.config.data_dir)
    try:
        got = write(app.core, user['id'], cid, f, exporter.lang_of(request.query_params.get('lang')))
    except Exception:
        f.close()
        raise
    if not got:
        f.close()
        raise HTTPException(404, none)
    name, kind = got
    size = f.tell()
    f.seek(0)

    def pieces():
        with f:
            while b := f.read(1 << 20):
                yield b
    from urllib.parse import quote
    plain = re.sub(r'[^\x20-\x7e]|["\\]', '_', name)
    return StreamingResponse(pieces(), media_type=kind, headers={'Content-Disposition': f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}", 'Content-Length': str(size), 'Cache-Control': 'no-store'})


@app.route.post('/files/drop')
def files_drop(user, body):
    """{nodes}: chats deleted for good had these files: askcat's own among them go too, if no chat the server still has wants them (made.py says which: the page's word isn't enough)"""
    _access(user)
    gone = made.drop(app.core, user['id'], _nodes_of(body))
    workspace.sweep(app.core, user['id'])
    return {'gone': gone}


@app.route.post('/files/held')
def files_held(user, body):
    """{page, nodes}: the files this page has where the server can't see them (in its message box, in what it hasn't sent): not deleted while it says so"""
    _access(user)
    page = body.get('page')
    if not isinstance(page, str) or not 0 < len(page) <= 64:
        raise HTTPException(400, 'page: an id')
    made.keep(app.core, user['id'], page, _nodes_of(body))
    return {'ok': True}


@app.route.post('/files/settle')
def files_settle(user):
    """Where the chats use files, told to the storage as they are now. {old: {an old id in the chats: the file's now}, gone: [ids of files that aren't there any more],
    trashed: [ids of those in the trash]}"""
    _access(user)
    old, gone = made.settle(app.core, user['id'])
    return {'old': old, 'gone': gone, 'trashed': made.trashed(app.core, user['id'])}


@app.on('store_ready')
def _accounts_ready(store):
    try:
        accounts.at_start(_db())
    except Exception as e:
        print(f"askcat: what's kept of accounts could not be tied to them: {type(e).__name__}")


@app.on('store_ready')
def _files_ready(store):
    """(after corecat's move, if there was one) where each chat's files are, told; the notes of files merged into one there already, let go of"""
    try:
        made.tidy(app.core, TEMP_LEFT)
    except Exception as e:
        print(f'askcat: where its files are used could not be told: {type(e).__name__}')


@app.route.post('/temp/hold')
def temp_hold(user, body):
    _access(user)
    made.hold(app.core, user['id'], _nodes_of(body))
    return {'ok': True}


@app.route.post('/temp/release')
def temp_release(user, body):
    """{nodes, chat?}: the chat was kept: its files are as any other's"""
    _access(user)
    chat = body.get('chat')
    made.release(app.core, user['id'], _nodes_of(body), chat if isinstance(chat, str) and 0 < len(chat) <= 64 else None)
    return {'ok': True}


@app.route.post('/temp/end')
def temp_end(user, body):
    """{nodes, page?}: the temporary chat this page had is over"""
    _access(user)
    page = body.get('page')
    made.end(app.core, user['id'], _nodes_of(body), page if isinstance(page, str) and 0 < len(page) <= 64 else None)
    summary.forget(user['id'], temp_only=True)  # (its summaries: kept no longer than it)
    apptools.forget_temp(user['id'])  # (and the apps' tools it had on)
    return {'ok': True}


@app.route.post('/milestone')
async def milestone_line(user, body):
    """{chat, turn}: a message just made a milestone by hand: the light model writes its line, in the background (unset: nothing)"""
    _access(user)
    chat, turn = body.get('chat'), body.get('turn')
    if not all(isinstance(x, str) and 0 < len(x) <= 64 for x in (chat, turn)):
        raise HTTPException(400, 'chat, turn: ids')
    if light_model():
        from . import light
        light.later(sys.modules[__name__], user['id'], chat, line=turn)
    return {'line': bool(light_model())}


@app.route.post('/chat/{run}/stop')
def stop_chat(user, run: str, interrupted: bool = False):
    """The answer ended where it is. `interrupted`: by the person's next message, which its record says then"""
    r = _runs.get((user['id'], run))
    if not r:
        raise HTTPException(404, 'no such run')
    if not r['done'] and r['task']:
        r['interrupted'], r['why'] = interrupted, 'stop'
        r['task'].get_loop().call_soon_threadsafe(r['task'].cancel)
    return {'ok': True}


# ---------- a step an app's tool did, undone and redone from the answer (corecat 1.12.0: core.steps) ----------
STEPS_MOST = 20          # (steps one answer keeps)
STEPPED_MOST = 2000      # (steps of an account's answers remembered in memory, for the route below; the oldest let go)
_stepped: dict[int, dict] = {}   # (account -> {step id: its app}, made by its answers since the server started)


def _stepped_of(uid: int) -> dict:
    got = _stepped.setdefault(uid, {})
    while len(got) > STEPPED_MOST:
        got.pop(next(iter(got)))
    return got


def _step_of_mine(uid: int, app_: str, step: str, chat: str | None) -> bool:
    """Whether this step was made by one of the account's own answers: one since the server started, or one kept with the named chat"""
    if _stepped.get(uid, {}).get(step) == app_:
        return True
    if not isinstance(chat, str) or not workspace.CHAT_ID.match(chat):
        return False
    rec = trash_of(uid, chat)
    return not rec.get('trashed') and any(isinstance(x, dict) and x.get('id') == step and x.get('app') == app_
                                          for t in rec.get('turns') or [] if isinstance(t, dict) for x in t.get('steps') or [])


@app.route.post('/steps/states')
async def step_states(user, body, request):
    """{chat, steps: [{app, id}]}: where each of these steps of the chat's answers is now, {states: {id: 'done' | 'undone' | 'gone'}}, for the
    answer's Undo to start as it is (after a reload, or an undo from AskBox or another tab: the page keeps no copy). Only the account's own
    steps of that chat (one not of it: left out)"""
    _need_browser(request)
    _access(user)
    chat, asked = (body or {}).get('chat'), (body or {}).get('steps')
    if not isinstance(chat, str) or not isinstance(asked, list) or len(asked) > STEPS_MOST * 4:
        raise HTTPException(400, '{chat, steps: [{app, id}]}')
    steps_ = getattr(app.core, 'steps', None)

    def look() -> dict:
        out = {}
        for x in asked:
            a, i = (x.get('app'), x.get('id')) if isinstance(x, dict) else (None, None)
            if not isinstance(a, str) or not isinstance(i, str) or not apptools.APP_NAME.match(a) or not apptools.STEP_ID.match(i) or not _step_of_mine(user['id'], a, i, chat):
                continue
            try:
                st = steps_.get(user, a, i)['state'] if steps_ is not None else 'gone'
            except HTTPException:
                st = 'gone'
            out[i] = st if st in ('done', 'undone') else 'busy' if str(st).startswith('busy:') else 'gone'
        return out
    return {'states': await run_in_threadpool(look)}


@app.route.post('/steps/{app_name}/{step}/{direction}')
async def step_again(user, body, request, app_name: str, step: str, direction: str):
    """{chat?}: one step an app's tool made in one of the account's answers, undone ('undo') or done again ('redo'), through corecat's
    core.steps (which holds it to the account's own steps of that app). 404: no such step of the account's answers; 409 'already-undone',
    'already-done' or 'busy', as corecat says"""
    _need_browser(request)
    _access(user)
    if direction not in ('undo', 'redo') or not apptools.APP_NAME.match(app_name) or not apptools.STEP_ID.match(step):
        raise HTTPException(400, 'POST /steps/<app>/<step>/undo or /redo')
    steps_ = getattr(app.core, 'steps', None)
    if steps_ is None:
        raise HTTPException(404, 'no steps on this server')
    if not await run_in_threadpool(_step_of_mine, user['id'], app_name, step, (body or {}).get('chat')):
        raise HTTPException(404, 'no such step')
    out = await run_in_threadpool(steps_.apply, user, app_name, step, direction)
    for x in (out.get('skipped') or [])[:10] if isinstance(out, dict) else []:
        print(f"askcat: {direction} of step {step} ({app_name}) left {str(x.get('id'))[:40]}: {str(x.get('why'))[:120]}", flush=True)
    return out


# ---------- what a model may do by itself (perm.py) ----------
@app.route.post('/chat/{run}/answer')
async def answer_card(user, run: str, body, request):
    """{card, say: once, chat or no, words?, answer?, typed?}: the person's word on what the model would do, or on its question (a card of kind
    `question`: once = Send, no = Skip). The first settles it, from whichever browser. (On the loop the run is on)
    `answer` {block id: value}: to the card's view, checked against the view askcat kept with the card (a view is never taken from here);
    `typed`: the same as plain text, as the card's view reads in words (corecat's as_text / parse_text). Not one: 422, saying what, and the
    card stays"""
    _need_browser(request)
    _access(user)
    r, say = _runs.get((user['id'], run)), body.get('say')
    if say not in ('once', 'chat', 'no') or not isinstance(body.get('card'), str) or not isinstance(body.get('words') or '', str):
        raise HTTPException(400, 'card: its id; say: once, chat or no')
    answer, typed = body.get('answer'), body.get('typed')
    if (answer is not None and not isinstance(answer, dict)) or (typed is not None and (not isinstance(typed, str) or len(typed) > 4000)):
        raise HTTPException(400, 'answer: {id: value}; typed: text')
    if answer is not None and len(json.dumps(answer, ensure_ascii=False).encode()) > 64 * 1024:
        raise HTTPException(413, 'answer: 64 KB at most')
    if not r or not r.get('permits'):
        raise HTTPException(404, 'no such run')
    card = r['permits'].card
    if say == 'chat' and card and card['id'] == body['card'] and (card['kind'] in ('lasting', perm.QUESTION) or r['permits'].each):
        raise HTTPException(400, "what can't be undone is asked each time" if card['kind'] == 'lasting' else 'a question is answered once' if card['kind'] == perm.QUESTION else 'a question from another app asks each time')
    try:
        return {'settled': r['permits'].answer(body['card'], say, body.get('words') or '', answer, typed)}
    except perm.BadAnswer as e:
        raise HTTPException(422, str(e)) from None


@app.route.post('/chat/{run}/mode')
async def run_mode(user, run: str, body, request):
    """{mode, allowed}: a temporary chat's, changed while it's answered (any other's comes with the account's chats)"""
    _need_browser(request)
    _access(user)
    r, allowed = _runs.get((user['id'], run)), body.get('allowed') or []
    if body.get('mode') not in perm.RULES or not isinstance(allowed, list) or not all(isinstance(x, str) for x in allowed):
        raise HTTPException(400, 'mode: ask, read, plan or all')
    if r and r.get('permits') and r['temp']:
        r['permits'].mode, r['permits'].allowed = body['mode'], set(allowed[:50])
    return {'ok': True}


@app.route.get('/asks')
def asks(user, request):
    """What the account's answers wait for the person's word on, in any browser (a temporary chat's: only its own page has it)"""
    _need_browser(request)
    _access(user)
    out = []
    for (uid, run), r in list(_runs.items()):
        if uid == user['id'] and not r['done'] and r['ask'] and (p := r.get('permits')) and p.chat():
            out.append({'run': run, 'chat': p.chat(), 'ask': r['ask']})
    return {'asks': out}


@app.route.put('/mode')
def mode_for_new(user, body, request):
    """{mode}: what a new chat of the account starts with"""
    _need_browser(request)
    _access(user)
    if body.get('mode') not in perm.RULES:
        raise HTTPException(400, 'mode: ask, read, plan or all')
    perm.keep(_db(), user['id'], mode=body['mode'])
    return {'ok': True}


@app.route.put('/effort')
def effort_for_account(user, body, request):
    """{effort}: how hard a model that thinks does, asked from an app's command window with none picked (low, medium, high)"""
    _need_browser(request)
    _access(user)
    if body.get('effort') not in EFFORTS:
        raise HTTPException(400, 'effort: low, medium or high')
    perm.keep_effort(_db(), user['id'], body['effort'])
    return {'effort': body['effort']}


@app.route.put('/light')
def light_for_account(user, body, request):
    """{on}: small changes (a tool's `light`) done at once in the person's own window or page, undone in one step; off: asked as any change"""
    _need_browser(request)
    _access(user)
    if not isinstance(body.get('on'), bool):
        raise HTTPException(400, 'on: true or false')
    perm.keep_light(_db(), user['id'], body['on'])
    return {'on': body['on']}


# ---------- the packages the person has allowed (workspace.py) ----------
# The person's own say, from a browser of theirs: not an agent's
@app.route.get('/packages')
def list_packages(user, request):
    _need_browser(request)
    return {'packages': workspace.packages_of(_db(), user['id'])}


@app.route.delete('/packages')
def forget_packages(user, request, name: str | None = None):
    """One, or (no `name`) all: asked about again before they're installed another time. What's installed stays"""
    _need_browser(request)
    workspace.packages_forget(_db(), user['id'], name)
    return {'packages': workspace.packages_of(_db(), user['id'])}


# ---------- skills (skills.py, skill_import.py): the person's own, from a browser of theirs ----------
def _skill_no(e: skills.No):
    raise HTTPException(400, str(e))


@app.route.get('/skills')
async def list_skills(user, request):
    """{skills: [{name, description, problems, files, size, scripts, source?}], new_chats: 'none' | 'all', apps: [the apps' skills]}"""
    _need_browser(request)
    _access(user)
    return {'skills': await run_in_threadpool(skills.listed, app.core, user['id']), 'new_chats': skills.new_chats(_db(), user['id']),
            'apps': await run_in_threadpool(skills.listed_apps, app.core, user)}  # (the apps' own (corecat 1.12.0): {name: '<app>:<skill>', app, skill, description, files})


@app.route.get('/skills/names')
async def skill_names(user):
    """{skills: [{name, description}], new_chats}: the account's skills a chat can turn on (those without problems), for the terminal app's
    /skills, with an agent's token too: their names and descriptions only, never their files"""
    _access(user)
    got = await run_in_threadpool(skills.listed, app.core, user['id'])
    return {'skills': [{'name': s['name'], 'description': s['description']} for s in got if not s['problems']], 'new_chats': skills.new_chats(_db(), user['id'])}


# ---------- the "/" skills (slash.py): the skills page's, from a browser of the person's; the "/" list of askcat's own chat box ----------
def _slash(do):
    try:
        return do()
    except slash.Missing as e:
        raise HTTPException(404, str(e)) from None
    except skills.No as e:
        _skill_no(e)


@app.route.get('/slash')
async def slash_all(user, request):
    """{skills: [...]}: every skill of the account for the skills page: {key, name, title: {en, ko}, about: {en, ko}, apps, needs, source,
    app_of, body, on, pinned, used, copy_of?, newer?, node? and from? (received)}"""
    _need_browser(request)
    _access(user)
    return {'skills': await run_in_threadpool(slash.everything, app.core, user)}


@app.route.get('/slash/menu')
async def slash_menu(user, q: str = '', lang: str = 'en'):
    """{skills: [...]}: askcat's own chat box's "/" list (as a window's GET _ask/skills)"""
    _access(user)
    return {'skills': await run_in_threadpool(slash.listed, app.core, user, apptools.ME, None, q[:200], lang)}


@app.route.put('/slash/marks')
def slash_marks(user, body, request):
    """{key, on?, pinned?}"""
    _need_browser(request)
    _access(user)
    if not isinstance(body.get('key'), str) or not 0 < len(body['key']) <= 200 or not (isinstance(body.get('on'), bool) or isinstance(body.get('pinned'), bool)):
        raise HTTPException(400, 'key, and on or pinned (true or false)')
    slash.mark(_db(), user['id'], body['key'], **({'off': 0 if body['on'] else 1} if isinstance(body.get('on'), bool) else {}),
               **({'pinned': 1 if body['pinned'] else 0} if isinstance(body.get('pinned'), bool) else {}))
    return {'ok': True}


@app.route.post('/slash/{what}')
async def slash_do(user, what: str, body, request):
    """save {name?, was?, title, title_ko, about, about_ko, needs, apps, prompt} -> {name, renamed}; copy {key, name?} -> {name};
    reset {name} -> {builtin}; preview {text} -> {skill, name, renamed, problems}; install {text | node, name?} -> {name};
    share {name, username}; restore {name}; slug {title} -> {name}"""
    _need_browser(request)
    _access(user)
    c, uid = app.core, user['id']
    s_ = lambda k: body.get(k) if isinstance(body.get(k), str) else None
    jobs = {'save': lambda: slash.save(c, uid, body, s_('was')), 'copy': lambda: slash.copy(c, user, s_('key') or '', s_('name')), 'reset': lambda: slash.reset(c, user, s_('name') or ''),
            'preview': lambda: slash.preview(c, uid, (s_('text') or '')[:skills.MOST_SKILL_MD]), 'install': lambda: slash.install(c, user, (s_('text') or '')[:skills.MOST_SKILL_MD] or None, s_('node'), s_('name')),
            'share': lambda: slash.share(c, user, s_('name') or '', s_('username') or ''), 'restore': lambda: slash.restore(c, uid, s_('name') or ''),
            'slug': lambda: {'name': slash.slug(s_('title') or '', slash.taken(c, uid))}}
    if what not in jobs:
        raise HTTPException(404, 'no such thing to do')
    return await run_in_threadpool(_slash, jobs[what])


@app.route.put('/skills/settings')
def skills_settings(user, body, request):
    """{new_chats: 'none' | 'all'}: whether a new chat has the account's skills on"""
    _need_browser(request)
    try:
        skills.keep_new_chats(_db(), user['id'], body.get('new_chats'))
    except skills.No as e:
        _skill_no(e)
    return {'new_chats': skills.new_chats(_db(), user['id'])}


@app.route.get('/skills/one/{name}')
async def read_skill(user, request, name: str):
    """One skill: its SKILL.md (`text`), its files (`paths`), where it came from"""
    _need_browser(request)
    try:
        return await run_in_threadpool(skills.read, app.core, user['id'], name)
    except skills.No as e:
        raise HTTPException(404, str(e))


@app.route.put('/skills/one/{name}', max_body=4 * skills.MOST_SKILL_MD)
async def save_skill(user, body, request, name: str):
    """{text, new?}: its SKILL.md, written as the person wrote it in Settings (`new`: a skill that mustn't be there yet)"""
    _need_browser(request)
    _access(user)
    text = body.get('text')
    if not isinstance(text, str) or len(text.encode()) > skills.MOST_SKILL_MD:
        raise HTTPException(400, 'text: the SKILL.md')
    try:
        await run_in_threadpool(skills.write, app.core, user['id'], name, {'SKILL.md': text.encode()}, body.get('new') is True, None if body.get('new') is True else False)
        return await run_in_threadpool(skills.read, app.core, user['id'], name)
    except skills.No as e:
        _skill_no(e)


@app.route.delete('/skills/one/{name}')
async def delete_skill(user, request, name: str):
    _need_browser(request)
    try:
        await run_in_threadpool(skills.remove, app.core, user['id'], name)
    except skills.No as e:
        _skill_no(e)
    return {'deleted': name}


@app.route.post('/skills/look')
async def look_skill(user, body, request):
    """{url} (a GitHub repository or folder, owner/repo, a skills.sh page), or {again: name} (an update of an imported one): fetched and
    shown, nothing kept: {look, name, skill_md, files, problems, warnings, source, there, was?}, or {choices} to pick from"""
    _need_browser(request)
    _pace(user, _access(user))
    try:
        if isinstance(body.get('again'), str):
            return await skill_import.look_again(app.core, user['id'], body['again'])
        return await skill_import.look(app.core, user['id'], body.get('url') if isinstance(body.get('url'), str) else '')
    except skills.No as e:
        _skill_no(e)


@app.route.post('/skills/keep')
async def keep_skill(user, body, request):
    """{look, replace?}: what was shown, kept, as the person said. `replace`: over the skill of that name, which they were told is there"""
    _need_browser(request)
    _access(user)
    if not isinstance(body.get('look'), str):
        raise HTTPException(400, 'look: the one shown')
    try:
        return await run_in_threadpool(skill_import.keep, app.core, user['id'], body['look'], body.get('replace') is True)
    except skills.No as e:
        _skill_no(e)


@app.route.delete('/skills/look/{lid}')
def forget_look(user, request, lid: str):
    _need_browser(request)
    skill_import.forget(user['id'], lid)
    return {'forgotten': True}


@app.route.get('/skills/csw-studio.zip')
def csw_studio_skill(user):
    """The CSW Studio skill for outside harnesses (Claude Code, Codex, OpenCode), as a folder to put among theirs"""
    from fastapi.responses import Response
    return Response(skills.bundled_zip(), media_type='application/zip', headers={'Content-Disposition': 'attachment; filename="csw-studio-skill.zip"', 'Cache-Control': 'no-store'})


# ---------- a step in a chat's workspace, taken back (workspace.py) ----------
@app.route.post('/work/undo')
def work_undo(user, body, request):
    """{chat, turn, step}: what that step of the answer did to the files, undone, as far as nobody has changed them since. What's undone is read from the account's own chats, not from the page"""
    _need_browser(request)
    _access(user)
    chat, turn, step = body.get('chat'), body.get('turn'), body.get('step')
    if not isinstance(chat, str) or not workspace.CHAT_ID.match(chat) or not isinstance(turn, str) or not isinstance(step, int) or isinstance(step, bool):
        raise HTTPException(400, 'chat, turn: ids; step: a number')
    if any(uid == user['id'] and not r['done'] and (p := r.get('permits')) and p.chat() == chat for (uid, _), r in list(_runs.items())):
        raise HTTPException(409, 'this chat is being answered: stop it first')
    return workspace.undo(app.core, user['id'], chat, turn, step)


# ---------- tokens for agents ----------

def _need_browser(request):
    if _token_client(request).startswith(CLI):
        raise HTTPException(403, "not with an agent's token")


def _scopes(request) -> list[str] | None:
    """The scopes of the agent's token a request carries (agents.py); None: not an agent's (a browser's own)"""
    if not _token_client(request).startswith(CLI):
        return None
    return agents.of(_db(), _session(request))


@app.route.get('/tokens')
def list_tokens(user, request):
    _need_browser(request)
    rows = _db().q("select token, client, created_at, last_seen, expires_at, ip from sessions where user_id = ? and kind = 'token' and client like ? and expires_at > ? order by created_at",
                   user['id'], CLI + '%', time.time())
    return {'tokens': [{'id': r['token'][:16], 'name': r['client'][len(CLI) + 2:], 'scopes': agents.of(_db(), r['token'][:16]), 'created_at': r['created_at'],
                        'last_seen': r['last_seen'], 'expires_at': r['expires_at'], 'ip': r['ip'] or ''} for r in rows]}


def _new_agent_token(user, request, name: str, scopes: list[str]) -> dict:
    """A token for an agent, given every key this browser holds (so it reaches the account's own providers and MCP servers), with its scopes"""
    secret, holder = _holder(request)
    name = ' '.join(str(name or '').split())[:60] or 'agent'
    tok = auth.new_token(_db(), user['id'], f'{CLI}: {name}', ['askcat'], request.headers.get('user-agent', ''), request.client.host if request.client else '')
    t_holder = keys.holder_of(tok, 't')
    agents.keep(_db(), user['id'], t_holder[2:], scopes)
    n = 0
    for row in _db().q('select * from askcat_providers where user_id = ?', user['id']):
        key = _key_of(user, row, secret, holder)
        if key is not None:
            _keep_key(user, row['id'], tok, t_holder, key)
            n += 1
    if (k := chatgpt.key_of(_db(), user['id'], secret, holder)):  # (the account's ChatGPT plan too: the agent is the account's own)
        chatgpt.keep_key(_db(), user['id'], tok, t_holder, k)
        n += 1
    for r in _db().q('select * from askcat_mcp_servers where user_id = ? and sealed is not null', user['id']):  # (its outside MCP servers' keys too, as the providers': mcpout.py)
        if (h := mcpout.key_of(_db(), user['id'], r, secret, holder)):
            mcpout.keep_key(_db(), user['id'], r['id'], tok, t_holder, h)
            n += 1
    return {'token': tok, 'id': t_holder[2:], 'name': name, 'keys': n, 'scopes': scopes}


@app.route.post('/tokens')
def make_token(user, body, request):
    """{name, scopes?}: a token for an agent, given every key this browser holds. Shown once. Scopes: read (always), change, lasting (with change only)"""
    _need_browser(request)
    _access(user)
    return _new_agent_token(user, request, body.get('name') or 'agent', agents.scopes_given(body.get('scopes')))


@app.route.get('/tokens/this')
def this_token(user, request):
    """The agent's own token: its name and scopes (for the program to say what it may do)"""
    if not _token_client(request).startswith(CLI):
        raise HTTPException(400, "not an agent's token")
    return {'name': _token_client(request)[len(CLI) + 2:], 'scopes': _scopes(request), 'user': user['username']}


@app.route.delete('/tokens/{tid}')
def end_token(user, request, tid: str):
    _need_browser(request)
    row = _db().one("select token from sessions where user_id = ? and kind = 'token' and client like ? and substr(token, 1, 16) = ?", user['id'], CLI + '%', tid)
    if not row:
        raise HTTPException(404, 'no such token')
    _db().run('delete from sessions where token = ?', row['token'])
    _forget_holder('t:' + tid)
    agents.forget(_db(), tid)
    app.core.fire('signout', tid)
    return {'ok': True}


# ---------- outside MCP servers (mcpout.py): each account's, added by address or found in the MCP Registry ----------
_MCP_STATUS = {'address': 400, 'bad': 400, 'taken': 409, 'none': 404, 'auth': 424, 'key': 424, 'timeout': 504, 'unreachable': 502, 'too-big': 502, 'failed': 502, 'off': 403, 'busy': 429, 'changed': 409}


def _mcp_refused(e: mcpout.McpError):
    return HTTPException(_MCP_STATUS.get(e.code, 502), e.message)


def _mcp_may(user, pace: bool = False):
    rpm = _access(user)
    if not mcpout.on(_db()):
        raise HTTPException(403, "outside MCP servers are turned off on this server by its admin")
    if pace:
        _pace(user, rpm)


@app.route.get('/mcp')
def mcp_servers(user, request):
    """{on, servers}: the account's MCP servers, each with its tools as last listed and what each is sent"""
    _access(user)
    _, holder = _holder(request)
    return _unsealed(request, {'on': mcpout.on(_db()), 'stdio': mcpout.stdio_on(_db()), 'servers': mcpout.listed(_db(), user['id'], holder) if mcpout.on(_db()) else []})


@app.route.post('/mcp/look')
async def mcp_look(user, body, request):
    """{url, headers?} or {stdio: {type, package, version}, headers?: its environment}: what a server says of itself and its tools, before
    it's added (a program's: the package, its version and command too). Nothing kept but a program's environment"""
    _need_browser(request)
    _mcp_may(user, pace=True)
    try:
        return await mcpout.look(body.get('url'), body.get('headers'), body.get('stdio'), _db(), user['id'])
    except mcpout.McpError as e:
        raise _mcp_refused(e) from None


@app.route.post('/mcp')
async def mcp_add(user, body, request):
    """{url, name, headers?, sealed?, found?}: kept, with the tools it lists now; its headers sealed (by the page, with the vault) and kept for this browser"""
    _need_browser(request)
    _mcp_may(user, pace=True)
    secret, holder = _holder(request)
    try:
        sid = await mcpout.add(_db(), user['id'], body, secret, holder)
        return mcpout.one(_db(), user['id'], sid, holder)
    except mcpout.McpError as e:
        raise _mcp_refused(e) from None


@app.route.post('/mcp/{sid}/look')
async def mcp_look_again(user, request, sid: int):
    """Its tools listed again, and kept as they are now"""
    _need_browser(request)
    _mcp_may(user, pace=True)
    secret, holder = _holder(request)
    try:
        await mcpout.look_again(_db(), user['id'], sid, secret, holder)
        return mcpout.one(_db(), user['id'], sid, holder)
    except mcpout.McpError as e:
        raise _mcp_refused(e) from None


@app.route.put('/mcp/{sid}/key')
def mcp_key_here(user, body, request, sid: int):
    """{headers}: opened from the vault in this browser, kept for it ({}: forgotten here)"""
    _need_browser(request)
    _mcp_may(user)
    secret, holder = _holder(request)
    try:
        r = mcpout.row(_db(), user['id'], sid)
        headers = (mcpbox.check_env if r['stdio'] else mcpout.check_headers)(body.get('headers'))
        if headers and sorted(headers) != json.loads(r['heads']):
            raise mcpout.McpError('bad', 'not the headers this server was added with')
        mcpout.keep_key(_db(), user['id'], sid, secret, holder, headers)
    except mcpout.McpError as e:
        raise _mcp_refused(e) from None
    return {'ok': True}


@app.route.delete('/mcp/{sid}')
def mcp_drop(user, request, sid: int):
    _need_browser(request)
    try:
        mcpout.drop(_db(), user['id'], sid)
    except mcpout.McpError as e:
        raise _mcp_refused(e) from None
    return {'ok': True}


@app.on('tidy')
def _mcp_tidy():
    """Programs' environments no saved MCP server uses, unused for some days, deleted (mcpbox.tidy)"""
    try:
        mcpbox.tidy(workspace.box(app.core), _db())
    except Exception as e:
        print(f'askcat: the MCP programs\' environments could not be tidied: {type(e).__name__}')


@app.route.get('/mcp/registry')
async def mcp_registry(user, search: str = '', cursor: str = ''):
    """The official MCP Registry's servers, by name (search: 3 letters or more), a page at a time (cursor)"""
    _mcp_may(user, pace=True)
    try:
        got = await mcpout.registry(search, cursor)
    except mcpout.McpError as e:
        raise _mcp_refused(e) from None
    return {**got, 'servers': [{**x, 'suggested': mcpout.suggested_name(x['name'])} for x in got['servers']]}


# ---------- device login (agents.py): a program shows a code, the person types it here ----------
def _refused(e: agents.Refused):
    return HTTPException(e.status, e.detail)


@app.route.post('/device')
def device_begin(body, request):
    """{name}: (no sign-in) a code for the person to type, the device code to ask with, and where to type it (the server's own site's askcat, else
    askcat.ghyeok.com)"""
    ip = app.core.client(request)  # (corecat's: the connection's address, or the one a trusted proxy passes on (its trusted_proxies))
    try:
        begun = agents.devices.begin(' '.join(str(body.get('name') or 'a program').split())[:60], ip, request.headers.get('user-agent', ''))
        return agents.with_where(begun, agents.web_of(app.core.config))
    except agents.Refused as e:
        raise _refused(e) from None


@app.route.post('/device/token')
def device_token(body):
    """{device_code}: (no sign-in) the token once the person has said yes; else what RFC 8628 says (400: {detail})"""
    try:
        return agents.devices.poll(body.get('device_code'))
    except agents.Refused as e:
        raise _refused(e) from None


@app.route.post('/device/look')
def device_look(user, body, request):
    """{code}: who asked, from where, before the person says yes"""
    _need_browser(request)
    _access(user)
    try:
        return agents.devices.look(user['id'], body.get('code'))
    except agents.Refused as e:
        raise _refused(e) from None


@app.route.post('/device/approve')
def device_approve(user, body, request):
    """{code, scopes}: yes: a token made as /tokens makes one, for the program to take"""
    _need_browser(request)
    _access(user)
    scopes = agents.scopes_given(body.get('scopes'))
    try:
        return {**agents.devices.settle(user['id'], body.get('code'), lambda name: _new_agent_token(user, request, name, scopes)['token']), 'scopes': scopes}
    except agents.Refused as e:
        raise _refused(e) from None


@app.route.post('/device/deny')
def device_deny(user, body, request):
    _need_browser(request)
    try:
        return agents.devices.settle(user['id'], body.get('code'))
    except agents.Refused as e:
        raise _refused(e) from None


# ---------- for programs outside the browser: askcat-mcp, the terminal app (outside.py). Read only; an agent's token or the page's own ----------
@app.route.get('/chats')
def outside_chats(user, q: str = '', limit: int = 50, offset: int = 0):
    """{chats: [{id, title, model, at, turns, first?, snippet?}], more}: the account's chats, the newest first; `q`: words they all have"""
    _access(user)
    return outside.listing(_db(), user['id'], q[:200], limit, offset)


@app.route.get('/chats/{cid}')
def outside_chat(user, cid: str):
    _access(user)
    c = outside.one(_db(), user['id'], cid)
    if not c:
        raise HTTPException(404, 'no such chat')
    return c


# ---------- OpenCode's sessions, sent by the launcher after each run (terminal.py) ----------

def _terminal_no(e: terminal.No):
    raise HTTPException(e.status, str(e)) from None


@app.route.put('/terminal/{sid}', max_body=terminal.MAX_BODY)
def terminal_put(user, body, sid: str):
    """One session, as `askcat` sends it after an OpenCode run (an agent's token; a browser may too): kept for the account, over what was"""
    _access(user)
    try:
        s = terminal.checked(sid, body)
    except terminal.No as e:
        _terminal_no(e)
    terminal.put(_db(), user['id'], s)
    return {'id': s['id'], 'turns': len(s['turns'])}


@app.route.get('/terminal')
def terminal_list(user, q: str = ''):
    """{sessions: [{id, title, folder, created, updated, turns, line?}]}: the account's, the newest first; `q`: those with its words"""
    _access(user)
    return {'sessions': terminal.listing(_db(), user['id'], q[:200])}


@app.route.get('/terminal/{sid}')
def terminal_one(user, sid: str):
    _access(user)
    s = terminal.one(_db(), user['id'], sid)
    if not s:
        raise HTTPException(404, 'no such session')
    return s


@app.route.delete('/terminal/{sid}')
def terminal_delete(user, sid: str):
    """askcat's copy only: the session stays in OpenCode (sent again once it changes)"""
    _access(user)
    if not terminal.delete(_db(), user['id'], sid):
        raise HTTPException(404, 'no such session')
    return {'ok': True}


@app.route.get('/memories')
def outside_memories(user):
    """What askcat remembers of the account (its words, read only): changed only on askcat-web's page"""
    _access(user)
    now = memory.settings(_db(), user['id'])
    return {'use': now['use'], 'items': [{'id': m['id'], 'text': m['text'], 'own': bool(m['own']), 'made': m['made'], 'changed': m['changed']} for m in memory.all_of(_db(), user['id'])]}


@app.route.get('/web/search')
async def outside_search(user, q: str = ''):
    """{results: [{title, url, text, date}], …}: the web searched by the server's SearXNG (as askcat's answers do)"""
    _pace(user, _access(user))
    words = web.plain_query(q)
    if not words:
        raise HTTPException(400, 'q: what to search for')
    if not web_on():
        raise HTTPException(503, 'there is no web search on this server')
    try:
        got = await web.search(await _search_at(), words)
    except web.WebError as e:
        raise HTTPException(502, str(e)) from None
    return {'query': words, 'results': got['results'], 'few': got['few']}


@app.route.get('/web/page')
async def outside_page(user, url: str = ''):
    """{url, title, text}: a public page's text, read by the server (as askcat's answers do; never an address of the server's own network)"""
    _pace(user, _access(user))
    at = web.address(url)
    if not at or not web_on():
        raise HTTPException(400 if web_on() else 503, 'url: a public http(s) address' if web_on() else 'reading the web is off on this server')
    try:
        got = await web.page(at)
    except web.WebError as e:
        raise HTTPException(502, str(e)) from None
    return {'url': got['url'], 'title': got.get('title') or '', 'text': (got.get('text') or '')[:200_000]}


@app.route.get('/apps')
def apps_with_tools(user):
    """{apps: [{name, color, logo, tools: [{name, full, what, kind}], admin?}]}: the other apps with tools, all of them in every chat (Settings'
    What askcat can reach; task 47). `admin`: kept from this account by the admin"""
    _access(user)
    return {'apps': apptools.apps_with_tools(app.core, user)}


@app.route.get('/tools')
def outside_tools(user, request):
    """The apps' tools for outside clients (MCP's shape): those of apps the account may use; those beyond the token's scopes marked `allowed: false`"""
    _access(user)
    return {'tools': outside.tools(app.core, user, _scopes(request))}


@app.route.post('/tools/call')
async def outside_tool_call(user, body, request):
    """{name, arguments}: one of the apps' tools, called for the account: {content: text | json, data?, files?}, or {error: {code, message}}.
    Refused (403, with what to do) past the token's scopes, or where the admin keeps the account from the app; never run then"""
    _pace(user, _access(user))
    name, args = body.get('name'), body.get('arguments')
    if not isinstance(name, str) or not 0 < len(name) <= 100:
        raise HTTPException(400, 'name: a tool\'s name')
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise HTTPException(400, 'arguments: an object')
    t, why, of_app = apptools.named(app.core, user, name)
    if why == 'none':
        raise HTTPException(404, 'no such tool')
    if why == 'off':
        raise HTTPException(403, apptools.refused_off(of_app))
    if why == 'admin':
        raise HTTPException(403, apptools.refused_admin(t['app']))
    if agents.blocks(_scopes(request), t['kind']):
        raise HTTPException(403, apptools.refused_scope(t['kind'], t['full']))
    _tool_calls['n'] += 1
    try:
        # (a card with a view: in plain words, the person's typed reply read back against the view made from these arguments: apptools.outside_plan)
        # (next-49: the card's and the tool's words in the language the client says, else the account's last page language, never English by default)
        lang = language.ui_lang(body.get('lang')) or _lang_seen.get(user['id'], 'en')
        how, args, view, answer = await asyncio.to_thread(apptools.outside_plan, app.core, user, t, args, lang)
        if how == 'ask':
            return {'content': view}
        got = await apptools.call(app.core, user, t, args, lang, view, answer)
    except apptools.ToolError as e:
        return {'error': {'code': e.code, 'message': e.message}}
    finally:
        _tool_calls['n'] -= 1
    return apptools.for_outside(got)


def _forget_holder(holder, uid: int | None = None):
    """Every key kept for a holder; `uid`: of that account's only (a browser's secret is the account's: askcat:secret:<account>)"""
    if uid is None:
        _db().run('delete from askcat_keys where holder = ?', holder)
        mcpout.forget_holder(_db(), holder)
        chatgpt.forget_holder(_db(), holder)
        return
    _db().run('delete from askcat_keys where holder = ? and provider_id in (select id from askcat_providers where user_id = ?)', holder, uid)
    # (next-49: and the keys held for the windows of that account at once, its providers' and its ChatGPT plan's: a key forgotten here
    # isn't usable from a window any more; the next opening by a browser that still keeps one holds it again)
    for k in [k for k in _held if k[0] == uid]:
        _held.pop(k, None)
    chatgpt._windows.pop(uid, None)
    for t in ('askcat_mcp_keys', 'askcat_chatgpt_keys'):
        if t in _key_tables():
            _db().run(f'delete from {t} where holder = ? and user_id = ?', holder, uid)


@app.route.delete('/keys/here')
def forget_keys_here(user, request):
    """Every key kept for this browser (its X-Askcat-Secret), forgotten here: the page asks as the person disconnects it"""
    _need_browser(request)
    _, holder = _holder(request)
    if not holder or not holder.startswith('b:'):
        raise HTTPException(400, "a browser's keys are forgotten with its X-Askcat-Secret")
    _forget_holder(holder, user['id'])
    return {'ok': True}


@app.on('signout')
def _signed_out(session):
    _forget_holder('t:' + session)
    # (the browsers' keys seen with that sign-in, and with no other that's still there: a browser's secret goes with its sign-in)
    gone = _holders_of.pop(session, set())
    for other, hs in list(_holders_of.items()):
        if gone & hs:
            if _db().one('select 1 x from sessions where substr(token, 1, 16) = ?', other):
                gone -= hs
            else:
                _holders_of.pop(other, None)
    for uid, h in gone:
        _forget_holder(h, uid)
    turns.drop(session=session)  # (what it asked for, and waits: called off)
    for r in list(_runs.values()):  # (and what's asked of the person there: a no)
        if session and r.get('session') == session and not r['done'] and r['task'] and r.get('permits'):
            r['task'].get_loop().call_soon_threadsafe(r['permits'].call_off)


@app.on('tidy')
def _tidy():
    """Keys wrapped for tokens that have ended (expired, or ended from the account page); their scopes"""
    agents.tidy(_db())
    for s_ in [s_ for s_ in list(_holders_of) if not _db().one('select 1 x from sessions where substr(token, 1, 16) = ?', s_)]:
        _holders_of.pop(s_, None)  # (sign-ins that ended without saying so: expired, purged)
    try:  # (a browser's copies, unseen for so long)
        for t in _key_tables():
            _db().run(f"delete from {t} where holder like 'b:%' and made_at < ?", time.time() - HOLDER_DAYS * 86400)
    except Exception as e:
        print(f"askcat: a browser's old keys could not be tidied: {type(e).__name__}")
    plan_too = _db().one("select 1 x from sqlite_master where type = 'table' and name = 'askcat_chatgpt_keys'")
    for r in _db().q("select distinct holder from askcat_keys where holder like 't:%'" + (" union select distinct holder from askcat_chatgpt_keys where holder like 't:%'" if plan_too else '')):
        if not _db().one('select 1 from sessions where substr(token, 1, 16) = ?', r['holder'][2:]):
            _forget_holder(r['holder'])
    # (what's in memory of accounts that are gone)
    memory.forget(_db())
    for uid in {k[0] for d in (_runs, _image_runs, _offline, _known, _limits) for k in list(d)} | set(_recent):
        if not _db().one('select 1 from users where id = ?', uid):
            _let_go(uid)
    # (the chats' trash: what's been there longer than it's kept, deleted by the server itself, with askcat's own files for it)
    from . import trash
    try:
        trash.empty(app.core)
    except Exception as e:
        print(f'askcat: the trash could not be emptied: {type(e).__name__}')
    memory.tidy(_db())
    try:  # (the summaries of chats that are gone)
        summary.tidy(_db(), trash.chats_of)
    except Exception as e:
        print(f'askcat: the summaries could not be tidied: {type(e).__name__}')
    try:  # (and which apps' tools they had on)
        apptools.tidy(_db(), trash.chats_of)
    except Exception as e:
        print(f"askcat: the chats' apps' tools could not be tidied: {type(e).__name__}")
    try:  # (and which a token made)
        _door.tidy(_db())
    except Exception as e:
        print(f"askcat: the notes of chats tokens made could not be tidied: {type(e).__name__}")
    # (the files of temporary chats whose page is gone; the notes of files that are)
    try:
        made.tidy(app.core, TEMP_LEFT)
    except Exception as e:
        print(f"askcat: a temporary chat's files could not be deleted: {type(e).__name__}")
    # (what a stopped server left of exports read or made)
    try:
        importer.tidy(app.core.config.data_dir)
    except Exception as e:
        print(f'askcat: what was left of imports could not be tidied: {type(e).__name__}')
    # (the workspaces and files of chats that are gone, packages long unused)
    try:
        workspace.tidy(app.core)
    except Exception as e:
        print(f'askcat: the workspaces could not be tidied: {type(e).__name__}')


# ---------- the admin ----------

def _admin(request):
    _need_browser(request)
    return app.core.need_admin(request)


@app.route.get('/admin')
async def admin_view(request):
    me_ = _admin(request)
    sources = []
    for src in _db().q('select * from askcat_sources order by name'):
        got = await _source_models(src)
        sources.append({'id': src['id'], 'name': src['name'], 'base': _base(src), 'config': src['name'] == 'ollama', 'kind': _kind(src), 'up': got is not None, 'models': got or [],
                        'picked': json.loads(src['models']) if src['models'] else None})
    version, installed = None, []
    c = net.local_client()
    try:
        r = await c.get(ollama_url() + '/api/version', timeout=3.0)
        version = r.json().get('version') if r.status_code == 200 else None
        r = await c.get(ollama_url() + '/api/tags', timeout=3.0)
        installed = [{'name': m['name'], 'size': m.get('size') or 0} for m in (r.json().get('models') or [])] if r.status_code == 200 else []
    except Exception:
        pass
    finally:
        await c.aclose()
    access = {r['user_id']: {'off': bool(r['off']), 'rpm': r['rpm']} for r in _db().q('select * from askcat_access')}
    accounts = [{'id': u['id'], 'username': u['username'], 'name': u['name'] or '', **access.get(u['id'], {'off': False, 'rpm': None}), 'most': perm.of(_db(), u['id'])['most'], 'apps': apptools.allowed_apps(_db(), u['id']), **workspace.of(_db(), u['id'])}
                for u in _db().q('select id, username, name from users where disabled = 0 order by username')]
    return {'rpm': int(_db().setting('askcat_rpm') or RPM), 'default_model': _db().setting('askcat_default_model') or None, 'embed_model': _db().setting(EMBED_SETTING) or None, 'mcp': 'on' if mcpout.on(_db()) else 'off', 'mcp_stdio': 'on' if mcpbox.on(_db()) else 'off', 'mcp_stdio_net': mcpbox.nets(_db()), 'node': mcpbox.node(), 'sources': sources, 'accounts': accounts,
            'chatgpt': {'policy': _plan_policy(), 'from_env': bool(os.environ.get('ASKCAT_CHATGPT_SIGNIN')), 'signed_in': _db().one('select count(*) n from askcat_chatgpt where box is not null')['n']},
            'ollama': {'url': ollama_url(), 'version': version, 'models': installed}, 'images': await local_images(), 'memory': await asyncio.to_thread(library.memory),
            'pulls': [_pull_out(x) for x in _pulls], 'tool_apps': [{k: a[k] for k in ('name', 'color', 'logo')} for a in apptools.apps_with_tools(app.core, me_)]}


@app.route.patch('/admin')
def admin_settings(request, body):
    _admin(request)
    if 'rpm' in body:
        if not isinstance(body['rpm'], int) or not 0 <= body['rpm'] <= 10000:
            raise HTTPException(400, 'rpm: 0 to 10000')
        _db().set_setting('askcat_rpm', body['rpm'])
    if 'default_model' in body:  # (the model a new chat starts with, for everyone: one of the server's own; null: as askcat picks)
        m = body['default_model']
        if m is not None and (not isinstance(m, str) or '/' not in m or len(m) > 200):
            raise HTTPException(400, 'default_model: <source>/<model>, or null')
        _db().set_setting('askcat_default_model', m or '')
    if 'embed_model' in body:  # (the embedding model for requests that name none: /v1/embeddings and the apps' `embed`; null: the first of the server's own)
        m = body['embed_model']
        if m is not None and (not isinstance(m, str) or '/' not in m or len(m) > 200):
            raise HTTPException(400, 'embed_model: <source>/<model>, or null')
        _db().set_setting(EMBED_SETTING, m or '')
    if 'mcp' in body:  # (outside MCP servers in askcat, for every account: 'on' (the default) or 'off')
        if body['mcp'] not in ('on', 'off'):
            raise HTTPException(400, "mcp: 'on' or 'off'")
        _db().set_setting(mcpout.SETTING, body['mcp'])
    if 'mcp_stdio' in body:  # (MCP servers that are programs, run in the sandbox (mcpbox.py): 'off' (the default) or 'on')
        if body['mcp_stdio'] not in ('on', 'off'):
            raise HTTPException(400, "mcp_stdio: 'on' or 'off'")
        _db().set_setting(mcpbox.SETTING, body['mcp_stdio'])
    if 'mcp_stdio_net' in body:  # (the packages among them that may reach the network: none by default)
        try:
            _db().set_setting(mcpbox.NET, json.dumps(mcpbox.check_nets(body['mcp_stdio_net'])))
        except mcpout.McpError as e:
            raise HTTPException(400, e.message) from None
    if 'chatgpt_signin' in body:  # (who may sign in with ChatGPT: written to config.toml's [askcat], as the settings file is)
        if body['chatgpt_signin'] not in chatgpt.POLICIES:
            raise HTTPException(400, f'chatgpt_signin: one of {", ".join(chatgpt.POLICIES)}')
        from . import settings_file
        try:
            settings_file.set_key(app.core.config.data_dir, 'chatgpt_signin', body['chatgpt_signin'])
        except settings_file.SettingsError as e:
            raise HTTPException(400, str(e))
    return {'ok': True}


@app.route.post('/admin/sources')
def add_source(request, body):
    _admin(request)
    name = body.get('name')
    if not isinstance(name, str) or not NAME.match(name):
        raise HTTPException(400, 'a name is a-z, 0-9 and -, up to 24')
    _not_a_group(None, name)
    try:
        base = net.check_local(body.get('base'))
    except net.AddressError as e:
        raise HTTPException(400, str(e))
    if name in (LOCAL_IMAGES, chatgpt.NAME) or _db().one('select 1 from askcat_sources where name = ?', name):
        raise HTTPException(409, f'there is a source named {name} already')
    return {'id': _db().run('insert into askcat_sources (name, base, created_at) values (?, ?, ?)', name, base, time.time())}


@app.route.patch('/admin/sources/{sid}')
def change_source(request, body, sid: int):
    """models: the list allowed, or null for all"""
    _admin(request)
    if not _db().one('select 1 from askcat_sources where id = ?', sid):
        raise HTTPException(404, 'no such source')
    if 'models' in body:
        m = body['models']
        if m is not None and not (isinstance(m, list) and all(isinstance(x, str) for x in m)):
            raise HTTPException(400, 'models: a list of names, or null for all')
        _db().run('update askcat_sources set models = ? where id = ?', None if m is None else json.dumps(m), sid)
    if 'kind' in body:  # (how it's asked: another computer's Ollama its own way, or an OpenAI-compatible server)
        if body['kind'] not in ('ollama', 'openai'):
            raise HTTPException(400, 'kind: ollama or openai')
        if _db().one("select 1 from askcat_sources where id = ? and name = 'ollama'", sid):
            raise HTTPException(409, 'the server\'s own Ollama is always asked as Ollama')
        src = _db().one('select * from askcat_sources where id = ?', sid)
        if body['kind'] != _kind(src):
            _same_kind(None, src['name'], body['kind'])
        _db().run('update askcat_sources set kind = ? where id = ?', body['kind'], sid)
    if 'base' in body:
        if _db().one("select 1 from askcat_sources where id = ? and name = 'ollama'", sid):
            raise HTTPException(409, "Ollama's address is config.toml's ([askcat] ollama_url)")
        try:
            _db().run('update askcat_sources set base = ? where id = ?', net.check_local(body['base']), sid)
        except net.AddressError as e:
            raise HTTPException(400, str(e))
    return {'ok': True}


@app.route.delete('/admin/sources/{sid}')
def delete_source(request, sid: int):
    _admin(request)
    if _db().one("select 1 from askcat_sources where id = ? and name = 'ollama'", sid):
        raise HTTPException(409, 'Ollama stays (no Ollama there: it is shown as not found)')
    _db().run('delete from askcat_sources where id = ?', sid)
    return {'ok': True}


# ---------- groups: the same model on several servers (groups.py) ----------

def _same_kind(uid: int | None, name: str, kind: str):
    """A member of a group may not change its kind away from the others' (uid None: the server's sources): no group is ever of mixed kinds"""
    for g in groups.rows(_db(), uid):
        if name in groups.members_of(g):
            raise HTTPException(409, f"{name} is in the group {g['name']}, whose members are all of one kind: take it out of the group first, or delete the group")


def _not_a_group(uid: int | None, name: str):
    """A provider's or a source's name mustn't be a group's it would hide, or be hidden by"""
    if (uid is not None and _db().one('select 1 from askcat_groups where user_id = ? and name = ?', uid, name)) or _db().one('select 1 from askcat_groups where user_id is null and name = ?', name):
        raise HTTPException(409, f'{name} is the name of a group')


def _group_clean(uid: int | None, body: dict, row=None) -> tuple[str, list[str]]:
    """(name, members) of a group being made or changed: two or more, of the same kind, each there"""
    name = body.get('name', row['name'] if row else None)
    members = body.get('members', groups.members_of(row) if row else None)
    if not isinstance(name, str) or not NAME.match(name):
        raise HTTPException(400, 'a name is a-z, 0-9 and -, up to 24')
    if not isinstance(members, list) or not all(isinstance(m, str) for m in members) or len(set(members)) != len(members) or not 2 <= len(members) <= 16:
        raise HTTPException(400, 'members: two to 16 names, each once')
    if uid is None:
        there = {r['name']: _kind(r) for r in _db().q('select * from askcat_sources')}
    else:
        there = {r['name']: r['kind'] for r in _db().q('select name, kind from askcat_providers where user_id = ?', uid)}
    missing = [m for m in members if m not in there]
    if missing:
        raise HTTPException(400, f'not {"a source of the server" if uid is None else "a provider of yours"}: {", ".join(missing)}')
    if len({there[m] for m in members}) > 1:
        raise HTTPException(400, 'the members of a group are all of one kind')
    if name != (row['name'] if row else None):
        taken = name in (LOCAL_IMAGES, chatgpt.NAME) or name in there or _db().one('select 1 from askcat_sources where name = ?', name) or _db().one('select 1 from askcat_groups where user_id is null and name = ?', name)
        if uid is None:
            taken = taken or _db().one('select 1 from askcat_providers where name = ?', name) or _db().one('select 1 from askcat_groups where name = ?', name)
        else:
            taken = taken or _db().one('select 1 from askcat_groups where user_id = ? and name = ?', uid, name)
        if taken:
            raise HTTPException(409, f'{name} is taken: by a provider, a source or another group')
    return name, members


def _group_out(g, scope: int) -> dict:
    ms = groups.members_of(g)
    load = (lambda m: sum(len(x.running) + len(x.waiting) for n, x in turns.lanes.items() if n.partition('/')[0] == m)) if scope == groups.SERVER else (lambda m: 0)
    if g['user_id'] is None:
        kinds = {r['name']: _kind(r) for r in _db().q('select * from askcat_sources')}
    else:
        kinds = {r['name']: r['kind'] for r in _db().q('select name, kind from askcat_providers where user_id = ?', g['user_id'])}
    return {'id': g['id'], 'name': g['name'], 'members': ms, 'kind': next((kinds[m] for m in ms if m in kinds), None), 'missing': [m for m in ms if m not in kinds], 'state': groups.state(scope, ms, load)}


def _group_row(uid: int | None, gid: int):
    g = _db().one('select * from askcat_groups where id = ? and user_id is ?', gid, uid)
    if not g:
        raise HTTPException(404, 'no such group')
    return g


def _group_add(uid: int | None, body) -> dict:
    name, members = _group_clean(uid, body)
    gid = _db().run('insert into askcat_groups (user_id, name, members, created_at) values (?, ?, ?, ?)', uid, name, json.dumps(members), time.time())
    return _group_out(_group_row(uid, gid), groups.SERVER if uid is None else uid)


def _group_change(uid: int | None, body, gid: int) -> dict:
    row = _group_row(uid, gid)
    name, members = _group_clean(uid, body, row)
    _db().run('update askcat_groups set name = ?, members = ? where id = ?', name, json.dumps(members), gid)
    groups.forget(groups.SERVER if uid is None else uid, [m for m in groups.members_of(row) if m not in members])
    return _group_out(_group_row(uid, gid), groups.SERVER if uid is None else uid)


def _group_drop(uid: int | None, gid: int) -> dict:
    row = _group_row(uid, gid)
    _db().run('delete from askcat_groups where id = ?', gid)
    groups.forget(groups.SERVER if uid is None else uid, groups.members_of(row))
    return {'ok': True}


@app.route.get('/groups')
def my_groups(user):
    """The account's own groups, each member's state; and the server's, by name (what they are is the admin's)"""
    _access(user)
    return {'groups': [_group_out(g, user['id']) for g in groups.rows(_db(), user['id'])], 'server': [g['name'] for g in groups.rows(_db(), None)]}


@app.route.post('/groups')
def add_my_group(user, body, request):
    _need_browser(request)
    _access(user)
    return _group_add(user['id'], body)


@app.route.patch('/groups/{gid}')
def change_my_group(user, body, request, gid: int):
    _need_browser(request)
    return _group_change(user['id'], body, gid)


@app.route.delete('/groups/{gid}')
def drop_my_group(user, request, gid: int):
    _need_browser(request)
    return _group_drop(user['id'], gid)


@app.route.get('/admin/groups')
def admin_groups(request):
    """The server's groups, each member's state: answering, or left out till when and why"""
    _admin(request)
    return {'groups': [_group_out(g, groups.SERVER) for g in groups.rows(_db(), None)], 'skip': groups.SKIP, 'first': groups.FIRST}


@app.route.post('/admin/groups')
def admin_add_group(request, body):
    _admin(request)
    return _group_add(None, body)


@app.route.patch('/admin/groups/{gid}')
def admin_change_group(request, body, gid: int):
    _admin(request)
    return _group_change(None, body, gid)


@app.route.delete('/admin/groups/{gid}')
def admin_drop_group(request, gid: int):
    _admin(request)
    return _group_drop(None, gid)


def _common(lists: list[list[dict] | None]) -> list[dict] | None:
    """A group's models: those all of its members that answer have (None: none answers)"""
    up = [x for x in lists if x is not None]
    if not up:
        return None
    ids = set.intersection(*({m['id'] for m in x} for x in up))
    return [m for m in up[0] if m['id'] in ids]


async def _server_group_models(g, by_source: dict) -> list[dict] | None:
    """`by_source`: {name: its models allowed, or None}, as far as they've been asked already"""
    rows_ = {r['name']: r for r in _db().q('select * from askcat_sources')}
    lists = []
    for m in groups.members_of(g):
        if m not in rows_:
            continue
        if m not in by_source:
            got = await _source_models(rows_[m])
            by_source[m] = None if got is None else _allowed(rows_[m], got)
        lists.append(by_source[m])
    return _common(lists)


async def _own_group_models(user, g, secret, holder) -> list[dict]:
    rows_ = {r['name']: r for r in _db().q('select * from askcat_providers where user_id = ?', user['id'])}
    async def one(r):
        key = _key_of(user, r, secret, holder)
        if key is None:
            return None
        p = _own(r, key)
        try:
            return await asyncio.wait_for(p.models(), 10)
        except (ProviderError, asyncio.TimeoutError):
            return None
        finally:
            await p.client.aclose()
    got = await asyncio.gather(*(one(rows_[m]) for m in groups.members_of(g) if m in rows_))
    return [{**m, **modalities(g['name'], m), **({'vision': True} if 'image' in modalities(g['name'], m)['input'] else {})} for m in _common(list(got)) or []]



@app.route.put('/admin/accounts/{uid}')
def account_access(request, body, uid: int):
    _admin(request)
    if not _db().one('select 1 from users where id = ?', uid):
        raise HTTPException(404, 'no such account')
    rpm = body.get('rpm')
    if rpm is not None and (not isinstance(rpm, int) or not 0 <= rpm <= 10000):
        raise HTTPException(400, 'rpm: 0 to 10000, or null for the server\'s')
    _db().run('insert into askcat_access (user_id, off, rpm) values (?, ?, ?) on conflict(user_id) do update set off = excluded.off, rpm = excluded.rpm',
              uid, 1 if body.get('off') else 0, rpm)
    if body.get('off'):
        turns.drop(uid=uid, running=True)
    return {'ok': True}


@app.route.put('/admin/accounts/{uid}/most')
def account_most(request, body, uid: int):
    """{most}: the furthest mode the account may use: ask, read, or all. Also of the chats it has, and the answers on their way"""
    _admin(request)
    if not _db().one('select 1 from users where id = ?', uid):
        raise HTTPException(404, 'no such account')
    if body.get('most') not in perm.CAPS:
        raise HTTPException(400, 'most: ask, read or all')
    perm.keep(_db(), uid, most=body['most'])
    return {'ok': True}


@app.route.put('/admin/accounts/{uid}/apps')
def account_apps(request, body, uid: int):
    """{apps}: the apps whose tools the account may use (a list of names), or null: all of them (as a new app's are). Also of the answers on their way"""
    _admin(request)
    if not _db().one('select 1 from users where id = ?', uid):
        raise HTTPException(404, 'no such account')
    apps = body.get('apps')
    if apps is not None and (not isinstance(apps, list) or len(apps) > 100 or not all(isinstance(a, str) and apptools.APP_NAME.match(a) for a in apps)):
        raise HTTPException(400, "apps: the apps' names, or null for all")
    apptools.keep_apps(_db(), uid, apps)
    return {'ok': True}


# ---------- running code (the admin's: workspace.py, sandbox.py) ----------
@app.on('store_ready')
def _tries_the_sandbox(store):
    try:
        workspace.box(app.core).look()
    except Exception as e:
        print(f'askcat: the sandbox could not be tried: {type(e).__name__}')


def _code_view() -> dict:
    """The sandbox, the limits; and the GPU: its memory as it is now (None: can't be read), and the rules for programs on it (MB, seconds)"""
    box = workspace.box(app.core)
    floor, wait = gpu.rules(app.core.config.data_dir)
    return {'sandbox': box.state, 'limits': workspace.limits_out(_db()), **({'gpu': {'memory': gpu.memory(), 'floor': floor // gpu.MIB, 'wait': wait, 'most': gpu.most(app.core.config.data_dir)}} if box.state.get('gpu') else {})}


@app.route.get('/admin/code')
def code_view(request):
    """Whether there's a sandbox here, or why not and what to do; the limits"""
    _admin(request)
    return _code_view()


@app.route.post('/admin/code/look')
def code_look(request):
    """Tried again (its admin has changed something): no restart"""
    _admin(request)
    workspace.box(app.core).look()
    return _code_view()


@app.route.patch('/admin/code')
def code_change(request, body):
    """{limits: {memory (MB), cpus, seconds, files (MB)}}"""
    _admin(request)
    try:
        workspace.keep_limits(_db(), body.get('limits'))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _code_view()


@app.route.put('/admin/accounts/{uid}/code')
def account_code(request, body, uid: int):
    """{run?, gpu?}: whether the account's chats may run code, and use the GPU for it"""
    _admin(request)
    if not _db().one('select 1 from users where id = ?', uid):
        raise HTTPException(404, 'no such account')
    said = {k: body[k] for k in ('run', 'gpu') if k in body}
    if not said or not all(isinstance(v, bool) for v in said.values()):
        raise HTTPException(400, 'run, gpu: true or false')
    workspace.keep(_db(), uid, **said)
    return workspace.of(_db(), uid)


# ---------- web search (the admin's) ----------
@app.on('store_ready')
def _searx_starts(store):
    if not search_url():
        _searx().start()


@app.route.get('/admin/web')
def web_view(request):
    """The search as it stands: the admin's own address, or askcat's SearXNG: what it would download, how far it has got, whether it runs"""
    _admin(request)
    s, mine = _searx(), search_url()
    at, plan = s.about(), searx.plan(folder=s.folder)
    return {'own': mine or None, 'plan': plan, 'job': s.job, 'installed': s.program() is not None, 'on': bool(at.get('on')) and s.program() is not None, 'state': 'off' if mine else s.state, 'why': s.why or None, 'say': s.say if s.why else None,
            'version': {'commit': str(at.get('commit') or '')[:7], 'date': at.get('date')} if s.program() else None,
            'update': s.program() is not None and (at.get('commit') != searx.LOCK['commit'] or not s.fits()), 'fits': s.fits(),
            'engines': [{'name': k, 'on': v, 'said': web.engines_said.get(k)} for k, v in s.engines().items()]}


def _not_own():
    if search_url():
        raise HTTPException(409, 'search_url is set: the SearXNG at that address is used')


@app.route.post('/admin/web/install')
async def web_install(request):
    """Download and put to use the SearXNG this askcat names (the first time, or in place of an older one)"""
    _admin(request)
    _not_own()
    _searx().install()
    return {'job': _searx().job}


@app.route.delete('/admin/web/install')
async def web_install_off(request):
    _admin(request)
    _searx().cancel()
    return {'ok': True}


@app.route.patch('/admin/web')
def web_change(request, body):
    """{on?, engines? {name: on}}"""
    _admin(request)
    _not_own()
    s = _searx()
    if not s.program():
        raise HTTPException(409, 'SearXNG is not installed')
    if isinstance(body.get('engines'), dict):
        now = {**s.engines(), **{k: bool(v) for k, v in body['engines'].items() if k in searx.ENGINES}}
        if not any(now.values()):
            raise HTTPException(400, 'one engine at least')
    try:
        if isinstance(body.get('engines'), dict):
            s.choose(now)
        if isinstance(body.get('on'), bool):
            s.turn(body['on'])
    except OSError:
        raise HTTPException(409, str(searx.unfit(s.folder) or "the server's data folder could not be written"))
    return {'ok': True}


@app.route.delete('/admin/web')
def web_remove(request):
    _admin(request)
    _searx().remove()
    return {'ok': True}


@app.route.post('/admin/web/try')
async def web_try(request, body):
    """{q}: one search, as a model's, for the admin to see"""
    _admin(request)
    q = web.plain_query(body.get('q'))
    at = await _search_at()
    if not q or not at:
        raise HTTPException(409 if q else 400, 'the search is not running' if q else 'q: what to search for')
    try:
        return await web.search(at, q)
    except web.WebError as e:
        raise HTTPException(502, str(e))


# ---------- getting models for the server's Ollama (the admin's) ----------
# Found on Ollama's library or Hugging Face (library.py), pulled by Ollama (its /api/pull), one at a time: the rest wait their turn, in
# order. Each shows how far it's got; one may be called off (waiting, or on its way: Ollama stops as askcat lets go of it). Kept in
# memory while the server runs (a pull cut off by a restart is asked again: Ollama goes on from what it has).
PULL_NAME = re.compile(r'^(?:[a-z0-9][a-z0-9._-]{0,80}(?::[a-z0-9._-]{1,60})?|hf\.co/[A-Za-z0-9._-]{1,96}/[A-Za-z0-9._-]{1,96}(?::[A-Za-z0-9._-]{1,40})?)\Z')
_pulls: list[dict] = []
_pulling: dict = {'task': None}


def _pull_out(x):
    return {k: x[k] for k in ('id', 'model', 'state', 'status', 'completed', 'total', 'error')}


async def _pull_one(x):
    c = net.local_client()
    try:
        async with c.stream('POST', ollama_url() + '/api/pull', json={'model': x['model'], 'stream': True}, timeout=httpx.Timeout(30.0, read=None)) as r:
            if r.status_code >= 400:
                raise ProviderError(502, f'Ollama said {r.status_code}: {(await r.aread()).decode("utf-8", "replace")[:200]}')
            async for line in r.aiter_lines():
                if not line.strip():
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get('error'):
                    raise ProviderError(502, str(d['error'])[:300])
                x['status'] = str(d.get('status', ''))[:120]
                if d.get('total'):
                    x['total'], x['completed'] = d['total'], d.get('completed') or 0
        x['state'] = 'done'
    except asyncio.CancelledError:
        x['state'] = 'cancelled'
    except ProviderError as e:
        x['state'], x['error'] = 'failed', e.message
    except httpx.HTTPError as e:
        x['state'], x['error'] = 'failed', f'Ollama could not be reached: {type(e).__name__}'
    finally:
        await c.aclose()


async def _pull_all():
    while True:
        x = next((p for p in _pulls if p['state'] == 'waiting'), None)
        if not x:
            _pulling['task'] = None
            return
        x['state'] = 'pulling'
        x['inner'] = asyncio.create_task(_pull_one(x))
        await asyncio.wait([x['inner']])


@app.route.get('/admin/library')
async def library_search(request, source: str = 'ollama', q: str = ''):
    _admin(request)
    if source not in library.SOURCES or not q.strip() or len(q) > 100:
        raise HTTPException(400, 'source: ollama or hf; q: what to look for')
    try:
        return {'models': await library.search(source, q.strip())}
    except library.LibraryError as e:
        raise HTTPException(502, str(e))


@app.route.get('/admin/library/popular')
async def library_popular(request):
    _admin(request)
    return {'models': await library.popular()}


@app.route.get('/admin/library/variants')
async def library_variants(request, source: str, id: str):
    _admin(request)
    if source not in library.SOURCES:
        raise HTTPException(400, 'source: ollama or hf')
    try:
        return {'variants': await library.variants(source, id)}
    except library.LibraryError as e:
        raise HTTPException(502, str(e))


@app.route.get('/admin/library/best')
async def library_best(request, source: str, ids: str = ''):
    """Found models' best fits here, before they're opened (ids: comma-separated, those of one search)"""
    _admin(request)
    got = [x.strip() for x in ids.split(',') if x.strip()]
    if source not in library.SOURCES or not got or len(got) > library.BESTS_MOST or any(len(x) > 200 for x in got):
        raise HTTPException(400, f'source: ollama or hf; ids: 1 to {library.BESTS_MOST}, comma-separated')
    return {'best': await library.bests(source, got)}


@app.route.get('/admin/pulls')
def list_pulls(request):
    _admin(request)
    return {'pulls': [_pull_out(x) for x in _pulls]}


@app.route.post('/admin/pulls')
async def start_pull(request, body):
    _admin(request)
    model = body.get('model')
    if not isinstance(model, str) or not PULL_NAME.match(model):
        raise HTTPException(400, 'model: as Ollama pulls it (qwen2.5:3b, hf.co/<user>/<repo>:<quant>)')
    if any(x['model'] == model and x['state'] in ('waiting', 'pulling') for x in _pulls):
        raise HTTPException(409, 'that one is being got already')
    going = [x for x in _pulls if x['state'] in ('waiting', 'pulling')]
    _pulls[:] = going + [x for x in _pulls if x not in going][-10:]
    x = {'id': secrets.token_hex(6), 'model': model, 'state': 'waiting', 'status': '', 'completed': 0, 'total': 0, 'error': None}
    _pulls.append(x)
    if not _pulling['task']:
        _pulling['task'] = asyncio.create_task(_pull_all())
    return _pull_out(x)


@app.route.delete('/admin/pulls/{pid}')
def cancel_pull(request, pid: str):
    _admin(request)
    x = next((p for p in _pulls if p['id'] == pid), None)
    if not x:
        raise HTTPException(404, 'no such pull')
    if x['state'] == 'waiting':
        x['state'] = 'cancelled'
    elif x['state'] == 'pulling' and x.get('inner'):
        x['inner'].get_loop().call_soon_threadsafe(x['inner'].cancel)
    return {'ok': True}


@app.route.delete('/admin/models')
async def delete_model(request, name: str):
    """A model the server's Ollama has, deleted from it (its disk)"""
    _admin(request)
    if not PULL_NAME.match(name):
        raise HTTPException(400, 'not a model name')
    c = net.local_client()
    try:
        r = await c.request('DELETE', ollama_url() + '/api/delete', json={'model': name}, timeout=30.0)
    except httpx.HTTPError as e:
        raise HTTPException(502, f'Ollama could not be reached: {type(e).__name__}')
    finally:
        await c.aclose()
    if r.status_code == 404:
        raise HTTPException(404, 'Ollama has no such model')
    if r.status_code >= 400:
        raise HTTPException(502, f'Ollama said {r.status_code}')
    return {'ok': True}


# ---------- askcat's table of the server's config.toml (the admin's) ----------
# Shown and written by itself (settings_file.py: the rest of the file as it was; a .bak first). What takes effect at once does
# (ollama_url is read each time it's used); what waits for the server to start again says so, and the admin may restart it from here
# (corecat's own restart: the same process started again, as the admin page's "Update and restart").
_restart = {'wanted': False}


@app.route.get('/admin/settings-file')
def settings_file_view(request):
    _admin(request)
    from . import settings_file
    data_dir = app.core.config.data_dir
    return {'text': settings_file.read(data_dir), 'path': str(settings_file.path_of(data_dir)), 'keys': sorted(settings_file.KEYS),
            'overridden': [k for k, env in (('ollama_url', 'ASKCAT_OLLAMA_URL'), ('image_url', 'ASKCAT_IMAGE_URL')) if os.environ.get(env) is not None],
            'restart': _restart['wanted']}


@app.route.put('/admin/settings-file')
def settings_file_save(request, body):
    me = _admin(request)
    from . import settings_file
    text = body.get('text')
    if not isinstance(text, str):
        raise HTTPException(400, 'text: the [askcat] table')
    try:
        done = settings_file.write(app.core.config.data_dir, text)
    except settings_file.SettingsError as e:
        raise HTTPException(400, str(e))
    if done['restart']:
        _restart['wanted'] = True
    app.core.log('askcat_settings', request, actor=me, detail=', '.join(done['changed'])[:200])
    return {**done, 'restart': _restart['wanted']}


@app.route.post('/admin/restart')
def restart_server(request):
    me = _admin(request)
    from corecat import updates
    app.core.log('askcat_restart', request, actor=me)
    updates.restart()
    return {'ok': True}



# ---------- the person's own words for the model (Personal settings) ----------
# Who they are and how they'd like answers, kept for the account; put before every chat askcat-web asks (as the system's words), never
# to an agent's endpoint (an agent sends its own).
PROFILE_KEYS = {'name': 60, 'job': 80, 'about': 1500, 'assistant': 40, 'style': 1500}


def _profile_of(uid) -> dict:
    row = _db().one('select body from askcat_profile where user_id = ?', uid)
    try:
        return json.loads(row['body']) if row else {}
    except ValueError:
        return {}


@app.route.get('/profile')
def get_profile(user):
    return {'profile': _profile_of(user['id'])}


@app.route.put('/profile')
def put_profile(user, body, request):
    _need_browser(request)
    p = body.get('profile')
    if not isinstance(p, dict) or any(k not in PROFILE_KEYS or not isinstance(v, str) or len(v) > PROFILE_KEYS[k] for k, v in p.items()):
        raise HTTPException(400, f'profile: {", ".join(f"{k} (up to {n})" for k, n in PROFILE_KEYS.items())}, as text')
    clean = {k: v.strip() for k, v in p.items() if v.strip()}
    _db().run('insert into askcat_profile (user_id, body, changed_at) values (?, ?, ?) on conflict(user_id) do update set body = excluded.body, changed_at = excluded.changed_at',
              user['id'], json.dumps(clean), time.time())
    return {'profile': clean}


# ---------- what's remembered of the person (memory.py) ----------
# The person's alone, from a browser of theirs: not with an agent's token, and nothing of the admin's shows them.
def _kept_or_why(do):
    try:
        return do()
    except memory.Refused as e:
        raise HTTPException(409 if e.code == 'full' else 400, f'memory: {e.code}')


@app.route.get('/memory')
def get_memory(user, request):
    _need_browser(request)
    now = memory.settings(_db(), user['id'])
    return {'use': now['use'], 'auto': now['auto'], 'temp': now['temp'], 'items': [{**m, 'own': bool(m['own'])} for m in memory.all_of(_db(), user['id'])], 'most': memory.MOST, 'undo': memory.undoable(_db(), user['id'])}


@app.route.put('/memory')
def set_memory(user, body, request):
    """{use?, auto?, temp?}: whether it's used at all; whether memories are made by themselves; whether a temporary chat reads them"""
    _need_browser(request)
    if any(k in body and not isinstance(body[k], bool) for k in ('use', 'auto', 'temp')):
        raise HTTPException(400, 'use, auto, temp: true or false')
    memory.choose(_db(), user['id'], body.get('use'), body.get('auto'), body.get('temp'))
    memory.moved(app.core, user['id'])
    return {'ok': True}


@app.route.delete('/memory')
def clear_memory(user, request):
    _need_browser(request)
    n = memory.clear(_db(), user['id'])
    memory.moved(app.core, user['id'])
    return {'gone': n}


@app.route.post('/memory')
def memory_back(user, body, request):
    """One just deleted, as it was (its Undo)"""
    _need_browser(request)
    mid = _kept_or_why(lambda: memory.back(_db(), user['id'], body))
    memory.moved(app.core, user['id'])
    return {'id': mid}


@app.route.post('/memory/undo')
def memory_undo(user, body, request):
    """{turn}: what this answer's memories changed, as it was (for a day)"""
    _need_browser(request)
    if not isinstance(body.get('turn'), str):
        raise HTTPException(400, 'turn: an id')
    n, chat = memory.undo(_db(), user['id'], body['turn'])
    if chat:
        memory.note(app.core, user['id'], {'chat': chat, 'id': body['turn']})
    return {'undone': n}


@app.route.post('/memory/chats')
def memory_chats(user, body, request):
    """{chats}: those that came from these chats, deleted (the chats are, and the person said so)"""
    _need_browser(request)
    chats = body.get('chats')
    if not isinstance(chats, list) or len(chats) > 5000 or not all(isinstance(x, str) and 0 < len(x) <= 64 for x in chats):
        raise HTTPException(400, 'chats: ids')
    n = memory.clear_chats(_db(), user['id'], chats)
    memory.moved(app.core, user['id'])
    return {'gone': n}


@app.route.patch('/memory/{mid}')
def memory_write(user, body, request, mid: str):
    _need_browser(request)
    if not _kept_or_why(lambda: memory.write(_db(), user['id'], mid, body.get('text'))):
        raise HTTPException(404, 'no such memory')
    memory.moved(app.core, user['id'])
    return {'ok': True}


@app.route.delete('/memory/{mid}')
def memory_drop(user, request, mid: str):
    _need_browser(request)
    if not memory.drop(_db(), user['id'], mid):
        raise HTTPException(404, 'no such memory')
    memory.moved(app.core, user['id'])
    return {'ok': True}


# ---------- what each account has used ----------
# By day (the server's), source (a provider's name, or the server's own) and model: requests, tokens in and out as the provider says,
# seconds (how long the answer took: what a local model costs), and cost where the provider says it (usage.cost).

def _record_usage(uid, model: str, usage: dict | None, seconds: float, user=None):
    """`user`: who asked, as they asked: not counted to another account of that number"""
    if user and not accounts.same(_db(), user):
        return
    source, _, name = (model or '/').partition('/')
    u = usage or {}
    cost = u.get('cost') if isinstance(u.get('cost'), (int, float)) else 0
    day = time.strftime('%Y-%m-%d')
    try:
        _db().run('''insert into askcat_usage (user_id, day, source, model, requests, prompt, completion, seconds, cost) values (?, ?, ?, ?, 1, ?, ?, ?, ?)
                     on conflict(user_id, day, source, model) do update set requests = requests + 1, prompt = prompt + excluded.prompt,
                     completion = completion + excluded.completion, seconds = seconds + excluded.seconds, cost = cost + excluded.cost''',
                  uid, day, source[:40], name[:120], int(u.get('prompt_tokens') or 0), int(u.get('completion_tokens') or 0), round(seconds, 2), cost)
    except Exception as e:
        print(f'askcat: usage not recorded: {type(e).__name__}')


@app.route.get('/usage')
def get_usage(user, days: int = 30):
    days = max(1, min(days, 366))
    since = time.strftime('%Y-%m-%d', time.localtime(time.time() - (days - 1) * 86400))
    rows = _db().q('select day, source, model, requests, prompt, completion, seconds, cost from askcat_usage where user_id = ? and day >= ? order by day, source, model',
                   user['id'], since)
    server = {r['name'] for r in _db().q('select name from askcat_sources')} | {g['name'] for g in groups.rows(_db(), None)} | {LOCAL_IMAGES}
    return {'days': days, 'rows': [{**dict(r), 'local': r['source'] in server, **({'plan': True} if r['source'] == chatgpt.NAME else {})} for r in rows]}



# ---------- pictures made by a model (OpenAI's images, Gemini's Imagen through its OpenAI-compatible endpoint) ----------
# Asked of the provider, and kept in the account's storage (askcat's space, Images: dbcat shows it), the node given back.
EDITS = re.compile(r'gpt-image', re.I)  # (of the providers': those whose /images/edits takes a picture and words)
IMAGE_MODELS = re.compile(r'(gpt-image|dall-e|imagen|image-generation|flux|stable-diffusion|sdxl)', re.I)
SIZES = {'1024x1024', '1024x1536', '1536x1024', '1792x1024', '1024x1792', 'auto'}


# A picture takes a while (a provider: seconds to a minute; the server's own image server: tens of seconds on a GPU, minutes on a CPU,
# more for its first, as it loads the model), and the hub gives up on a request after 30 s: so it's a run, as an answer is. POST
# /images starts it; what it made comes over the bus ('image' messages from core) and from GET /images/{run}; POST /images/{run}/stop.
_image_runs: dict[tuple[int, str], dict] = {}
LOCAL_IMAGES = 'pictures'   # (the server's own image server: its one model is `pictures/local`)
LOCAL_IMAGE_TIMEOUT = httpx.Timeout(connect=10.0, read=600.0, write=60.0, pool=10.0)


def _image_setting(key: str) -> str:
    try:
        with open(Path(app.core.config.data_dir) / 'config.toml', 'rb') as f:
            v = (tomllib.load(f).get('askcat') or {}).get(key)
        return v.strip() if isinstance(v, str) else ''
    except (OSError, tomllib.TOMLDecodeError, AttributeError):
        return ''


MODEL_FILE = re.compile(r'[^/\\]+\.(gguf|safetensors|ckpt|sft)$', re.I)
NOT_DIFFUSION = re.compile(r'(vae|taesd|qwen|t5xxl|clip|llm|text_encoder|umt5|mmproj)', re.I)


def picture_name_of(file: str) -> str:
    """A model's file as a person names it: flux-2-klein-4b-Q8_0.gguf → FLUX.2 klein 4B"""
    stem = re.sub(r'\.(gguf|safetensors|ckpt|sft)$', '', Path(file).name, flags=re.I)
    stem = re.sub(r'[-_.](i?q\d(_[a-z0-9]+)*|f16|bf16|f32|fp16|fp8[a-z0-9_]*)$', '', stem, flags=re.I)
    words = re.split(r'[-_ ]+', stem)
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if lw in ('flux', 'sd', 'sdxl', 'sd3') and i + 1 < len(words) and re.fullmatch(r'\d+(\.\d+)?', words[i + 1]):
            out.append(f'{w.upper()}.{words[i + 1]}'); words[i + 1] = ''
        elif not w:
            continue
        elif lw in ('flux', 'sdxl', 'sd') or re.fullmatch(r'sd\d(\.\d)?', lw):
            out.append(w.upper())
        elif re.fullmatch(r'\d+(\.\d+)?[bm]', lw):
            out.append(lw.upper())
        else:
            out.append(w)
    return ' '.join(x for x in out if x)


def picture_model_name(status) -> str | None:
    """sd-server's model, from its status: a recipe's name, else its diffusion model's file (anywhere in the status), else none"""
    if not isinstance(status, dict):
        return None
    if isinstance(status.get('recipe'), str) and status['recipe']:
        return status['recipe']
    files = []

    def walk(x, key=''):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, key)
        elif isinstance(x, str) and MODEL_FILE.search(x):
            files.append((key, x))
    walk(status)
    main = next((f for k, f in files if 'diffusion' in k.lower()), None) or next((f for k, f in files if not NOT_DIFFUSION.search(f)), None)
    return picture_name_of(main) if main else None


def light_model() -> str:
    """The small model of the server's own for a chat's name, follow-ups and milestones (`[askcat] light_model`): '' none, and none of that"""
    m = os.environ.get('ASKCAT_LIGHT_MODEL')
    m = m if m is not None else _image_setting('light_model')
    m = (m or '').strip()
    return m if not m or m.split('/')[0] in {r['name'] for r in _db().q('select name from askcat_sources')} else f'ollama/{m}'  # (a bare name: Ollama's)


def image_url() -> str:
    """The server's own image server (stable-diffusion.cpp's sd-server, which speaks OpenAI's images API): ASKCAT_IMAGE_URL, else
    config.toml's [askcat] image_url, else none. The installer's to say; never an account's."""
    url = os.environ.get('ASKCAT_IMAGE_URL')
    if url is None and app.core is not None:
        try:
            with open(Path(app.core.config.data_dir) / 'config.toml', 'rb') as f:
                url = (tomllib.load(f).get('askcat') or {}).get('image_url')
        except (OSError, tomllib.TOMLDecodeError, AttributeError):
            url = None
    return (url or '').strip().rstrip('/')


_edits: dict[str, tuple[float, bool]] = {}
_picture_model: list[str] = []


def picture_model() -> str:
    """The image server's model, as it was last heard to be"""
    return _picture_model[0] if _picture_model else 'the image server'




async def local_images(timeout=3.0) -> dict:
    """The image server's state: {url, up, model (what it has loaded, if it says), loaded}"""
    url = image_url()
    if not url:
        return {'url': '', 'up': False, 'model': None, 'loaded': False, 'edits': False}
    c = net.local_client()
    try:
        r = await c.get(url + '/v1/models', timeout=timeout)
        up = r.status_code == 200
        model, loaded = None, up
        try:
            st = await c.get(url + '/sdcpp/v1/models/status', timeout=timeout)
            if st.status_code == 200:
                d = st.json()
                model = picture_model_name(d)
                loaded = d.get('loaded', True) is not False and d.get('state') not in ('error', 'unloaded_error')
        except (httpx.HTTPError, ValueError, AttributeError):
            pass
        model = model or _image_setting('image_model_name') or None
        _picture_model[:] = [model] if isinstance(model, str) else []
        # (whether it edits pictures too: asked with nothing, a route that's there says what's missing. Seldom: it doesn't change while it runs)
        seen = _edits.get(url)
        if up and (not seen or time.monotonic() - seen[0] > 300):
            try:
                seen = _edits[url] = (time.monotonic(), (await c.post(url + '/v1/images/edits', timeout=3)).status_code not in (404, 405, 501))
            except httpx.HTTPError:
                seen = None
        return {'url': url, 'up': up, 'edits': bool(up and seen and seen[1]), 'model': model if isinstance(model, str) else None, 'loaded': loaded}
    except httpx.HTTPError:
        return {'url': url, 'up': False, 'model': None, 'loaded': False, 'edits': False}
    finally:
        await c.aclose()


def _image_tell(uid, run, body):
    post = getattr(app.core, 'bus_post', None)
    if post:
        try:
            post(uid, {'from': 'core', 'to': 'askcat', 'type': 'image', 'id': secrets.token_hex(8), 'body': {'run': run, **body}})
        except Exception:
            pass


async def _draw(user, model: str, prompt: str, size: str, secret, holder, on: bytes | None = None) -> tuple[bytes, str | None]:
    """The picture's bytes, and the prompt as the provider rewrote it (if it did). `on`: a picture to be edited (PNG), else one is made"""
    if model == f'{LOCAL_IMAGES}/local':
        url = image_url()
        if not url:
            raise ProviderError(404, 'this server has no image server')
        c = net.local_client()
        try:
            if on is not None:
                r = await c.post(url + '/v1/images/edits', data={'prompt': prompt, 'n': '1', 'size': size, 'output_format': 'png'}, files=[('image[]', ('picture.png', on, 'image/png'))], timeout=LOCAL_IMAGE_TIMEOUT)
            else:
                r = await c.post(url + '/v1/images/generations', json={'prompt': prompt, 'n': 1, 'size': size if size != 'auto' else '1024x1024', 'output_format': 'png'},
                                 timeout=LOCAL_IMAGE_TIMEOUT)
        except httpx.HTTPError as e:
            raise ProviderError(502, f'the image server could not be reached: {type(e).__name__}') from None
        finally:
            await c.aclose()
        if r.status_code == 503 and 'model_not_loaded' in r.text:
            raise ProviderError(503, 'the image server has no model yet')
        if r.status_code >= 400:
            raise no_room(r.text) or error_of(r.status_code, r.text, 'the image server')
        got = (r.json().get('data') or [{}])[0]
    else:
        provider, own_name = _resolve(user, model, secret, holder)
        if not isinstance(provider, OpenAI):
            await provider.client.aclose()
            raise ProviderError(400, f'{model} makes no pictures here')
        ask = {'model': own_name, 'prompt': prompt, 'n': 1, 'size': size}
        if not own_name.startswith('gpt-image'):
            ask['response_format'] = 'b64_json'
        try:
            if on is not None:
                # (OpenAI's: three sizes; the one shaped most like the picture)
                w, h = (int(x) for x in size.split('x'))
                form = {'model': own_name, 'prompt': prompt, 'n': '1', 'size': '1024x1024' if 0.8 < w / h < 1.25 else '1536x1024' if w > h else '1024x1536'}
                r = await provider._send('POST', '/images/edits', data=form, files=[('image[]', ('picture.png', on, 'image/png'))], headers=provider.headers())
            else:
                r = await provider._send('POST', '/images/generations', json=ask, headers=provider.headers())
            got = (r.json().get('data') or [{}])[0]
        finally:
            await provider.client.aclose()
    if not isinstance(got, dict) or not got.get('b64_json'):
        raise ProviderError(502, 'no picture came back')
    try:
        return base64.b64decode(got['b64_json']), got.get('revised_prompt')
    except (ValueError, TypeError):
        raise ProviderError(502, 'no picture came back') from None


def _chats_picture(user, node, chat, temp: bool) -> bytes:
    """A picture this chat of the account's has, read: the one thing that's edited. (A temporary chat is known to the server by its files alone: those noted as its
    own, and those its page says it holds, as one drawn just like a picture that was there is that one)"""
    from corecat.storage.store import StoreError, Who
    if not isinstance(node, str) or not 0 < len(node) <= 64:
        raise HTTPException(400, 'edit: {node, notes, marks}')
    store, who = app.core.store, Who(user, 'askcat', picks=True)
    try:
        n, o = dict(store.need(who, node, 'read')), dict(store.object_of(who, node))
    except StoreError:
        raise HTTPException(404, 'no such picture') from None
    row = _db().one('select chat, temp from askcat_files where user_id = ? and node = ?', user['id'], n['id'])
    here = bool(row and (row['temp'] if temp else chat and row['chat'] == chat)) or (temp and made._held(_db(), user['id'], n['id']))
    if not here and not temp and chat:
        from . import trash
        mine = trash.chats_of(_db(), user['id']).get(chat)
        here = bool(mine) and node in trash.nodes_of({chat: mine})
    if not here or n['account'] != user['id']:
        raise HTTPException(404, 'no such picture in this chat')
    if o.get('locked') or (o.get('type') or '').split(';')[0] not in attach.PICTURES or o['size'] > edit.MOST_BYTES:
        raise HTTPException(400, 'not a picture that can be edited')
    return attach._bytes(store, o)


def _keep_picture(uid, keep, model, state):
    """A picture done, put among the account's chats by the server itself, as a written answer is (_keep_answer): there even if its page has gone"""
    n = state['node']
    turn = {'id': keep['id'], 'role': 'assistant', 'content': state['revised'] or '', 'model': model, 'at': keep['at'], 'took_ms': state['took_ms'],
            **({'files': [{'node': n['id'], 'name': n['name'], 'type': n.get('type') or 'image/png', 'size': n.get('size') or 0, 'own': True}]} if n else {'error': state['error']['message']})}
    apptools.sync_put(app.core, uid, {'k': 'turn', 'chat': keep['chat'], 'turn': turn}, id=f"answer-{keep['id']}")


@app.route.post('/images')
async def make_image(user, body, request):
    """{run, model, prompt, size?, keep?, edit? {node, notes, marks}}: a picture made, or one of the chat's edited (edit.py; the one it's made of stays as it is), kept in the account's storage (askcat/Images); told
    over the bus as it's done"""
    rpm = _access(user)
    run = body.get('run')
    if not isinstance(run, str) or not RUN_ID.match(run):
        raise HTTPException(400, 'run: an id of the page\'s')
    if (user['id'], run) in _image_runs:
        raise HTTPException(409, 'that run is there already')
    lane = _lane(body.get('model'))
    _room(user, lane)
    _pace(user, rpm)
    secret, holder = _holder(request)
    prompt, size = body.get('prompt'), body.get('size') or '1024x1024'
    change = body.get('edit')
    if change is None and (not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 4000):
        raise HTTPException(400, 'prompt: what to draw')
    if size not in SIZES:
        raise HTTPException(400, f'size: one of {", ".join(sorted(SIZES))}')
    model = body.get('model')
    if model != f'{LOCAL_IMAGES}/local':
        provider, _ = _resolve(user, model, secret, holder)  # (refused now, not in the run: no such model, no key here)
        ok = isinstance(provider, OpenAI) and (change is None or bool(EDITS.search(model)))
        await provider.client.aclose()
        if not ok:
            raise HTTPException(400, f'{model} makes no pictures here' if change is None else f'{model} can\'t edit a picture')
    elif not image_url():
        raise HTTPException(404, 'this server has no image server')
    temp = body.get('temp') is True  # (of a temporary chat: not named by its words, and deleted with it)
    chat = body.get('chat') if isinstance(body.get('chat'), str) and 0 < len(body['chat']) <= 64 else None
    keep, picture = None if temp else _keep_of(body.get('keep')), None
    if change is not None:
        if not isinstance(change, dict):
            raise HTTPException(400, 'edit: {node, notes, marks}')
        if model == f'{LOCAL_IMAGES}/local' and not (await local_images())['edits']:
            raise HTTPException(400, "the image server can't edit a picture")
        data = await asyncio.to_thread(_chats_picture, user, change.get('node'), chat, temp)
        try:
            picture = await asyncio.to_thread(edit.opened, data)
            change = edit.checked(change, prompt or '', *picture.size)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        if (user['id'], run) in _image_runs:  # (asked twice while that was read)
            raise HTTPException(409, 'that run is there already')
    state = _image_runs[(user['id'], run)] = {'user': {'id': user['id'], 'created_at': user['created_at']}, 'temp': temp, 'done': False, 'node': None, 'revised': None, 'error': None, 'stopped': False, 'ended': 0.0, 'task': None, 'waiting': None, 'took_ms': None, 'kept': False}

    async def go():
        began = time.monotonic()

        def begins():
            nonlocal began
            began = time.monotonic()

        def moved(ahead):
            state['waiting'] = ahead
            _image_tell(user['id'], run, {'done': False, 'waiting': ahead})

        asked, on, wide = (prompt or '').strip(), None, size

        async def drawn():
            yield await _draw(user, model, asked, wide, secret, holder, on)

        chunks = _in_turn(user, lane, drawn, moved, _session(request), begins)
        try:
            if change is not None:
                # (put into English before its turn: the model that does it is the chats' own, and has its own order)
                asked = edit.words(await edit.english(sys.modules[__name__], change))
                on, (w, h) = await asyncio.to_thread(edit.sent, picture, change)
                wide = f'{w}x{h}'
            data, revised = await anext(chunks)
            await chunks.aclose()  # (drawn: the next one's turn, while this is put away)
            state['took_ms'] = int((time.monotonic() - began) * 1000)
            kind = 'image/jpeg' if data[:3] == b'\xff\xd8\xff' else 'image/webp' if data[8:12] == b'WEBP' else 'image/png'
            name = f"{time.strftime('%Y-%m-%d %H.%M.%S')} {'picture' if temp else re.sub(r'[^\w -]+', '', prompt or (change['notes'][0]['text'] if change else ''))[:40].strip() or 'picture'}.{kind.split('/')[1].replace('jpeg', 'jpg')}"
            # (cut and hashed on a thread: a plain one, as this is a task of its own, not a request's)
            if not accounts.same(_db(), user):
                raise asyncio.CancelledError('off')
            put_at = time.time()
            state['node'] = await asyncio.to_thread(lambda: app.core.store.ingest(user['id'], 'askcat', data, name, type=kind, folder=('Images',)))
            # (one of the same content there already is that one: not askcat's, so not noted)
            made.note(app.core, user['id'], state['node']['id'], 'picture', chat, temp, since=put_at)
            state['revised'] = revised if change is None else None  # (an edit's words are the page's: what was asked is in the question)
        except gate.Full:
            state['error'] = {'status': 429, 'message': f'{gate.MOST} answers of this account are waiting already: let one finish first'}
        except ProviderError as e:
            state['error'] = {'status': e.status, 'message': e.message}
        except asyncio.CancelledError:
            state['stopped'] = True
        except Exception as e:
            state['error'] = {'status': 500, 'message': f'askcat failed: {type(e).__name__}'}
        finally:
            await chunks.aclose()
            state['waiting'] = None
            state['ended'] = time.monotonic()
            _record_usage(user['id'], model, {}, time.monotonic() - began, user)
            if not accounts.same(_db(), user):
                state['done'] = True
                return _let_go(user['id'])
            if keep and (state['node'] or state['error']):
                try:
                    state['kept'] = _keep_in_order(user['id'], keep['chat'], lambda: _keep_picture(user['id'], keep, model, state))
                except Exception as e:
                    print(f'askcat: the picture could not be kept: {type(e).__name__}')
            state['done'] = True  # (with all there is to say of it)
            _image_tell(user['id'], run, _image_out(state))
            if temp:
                _gone_soon(_image_runs, (user['id'], run))

    for k, r in list(_image_runs.items()):
        if r['done'] and time.monotonic() - r['ended'] > RUN_KEEP:
            del _image_runs[k]
    state['task'] = asyncio.create_task(go())
    _under_way(user, state['task'])
    state['task'].add_done_callback(lambda _: state.update(done=True, ended=state['ended'] or time.monotonic()))
    return {'run': run}


def _image_out(r):
    return {'done': r['done'], 'kept': r['kept'], 'node': r['node'], 'revised': r['revised'], 'error': r['error'], 'stopped': r['stopped'], 'waiting': r['waiting'], 'took_ms': r['took_ms']}


@app.route.get('/images/{run}')
def image_state(user, run: str):
    r = _image_runs.get((user['id'], run))
    if not r:
        raise HTTPException(404, 'no such run')
    return _image_out(r)


@app.route.post('/images/{run}/stop')
def stop_image(user, run: str):
    r = _image_runs.get((user['id'], run))
    if not r:
        raise HTTPException(404, 'no such run')
    if not r['done'] and r['task']:
        r['task'].get_loop().call_soon_threadsafe(r['task'].cancel)
    return {'ok': True}



# ---------- what's left (Usage) ----------
# Where a provider tells it: Anthropic's and OpenAI's rate limits,
# as their last answer's headers said (what's left this minute, not money: their APIs don't tell a key's money); the server's own: no
# limit. And the server's own limit for the account (requests a minute), as it stands.
_limits: dict[tuple[int, str], tuple[float, dict]] = {}
DASHBOARDS = {'openai': 'https://platform.openai.com/usage', 'anthropic': 'https://console.anthropic.com/settings/usage',
              'gemini': 'https://aistudio.google.com/usage', 'mistral': 'https://console.mistral.ai/usage', 'deepseek': 'https://platform.deepseek.com/usage',
              'xai': 'https://console.x.ai', 'groq': 'https://console.groq.com/settings/usage'}


def _dashboard(row) -> str | None:
    host = row['base'].split('/')[2] if '//' in row['base'] else ''
    for key, url in DASHBOARDS.items():
        if key in host or (key == 'anthropic' and row['kind'] == 'anthropic') or (key == 'gemini' and 'googleapis' in host):
            return url
    return None


def _rate(headers: dict) -> dict:
    """The rate-limit headers, as {requests: {left, of, resets}, tokens: {...}, input: …, output: …}"""
    out = {}
    for h, v in headers.items():
        m = re.match(r'^(?:anthropic-ratelimit|x-ratelimit)-(?:(requests|tokens|input-tokens|output-tokens)-(remaining|limit|reset)|(remaining|limit|reset)-(requests|tokens))$', h)
        if not m:
            continue
        what, field = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        out.setdefault(what, {})[{'remaining': 'left', 'limit': 'of', 'reset': 'resets'}[field]] = v
    return out


@app.route.get('/limits')
def limits(user):
    rpm = _access(user)
    now = time.monotonic()
    out = {'server': {'rpm': rpm, 'left': max(0, rpm - sum(1 for t in _recent[user['id']] if now - t <= 60)) if rpm > 0 else None}, 'providers': []}
    for row in _db().q('select * from askcat_providers where user_id = ? order by name', user['id']):
        one = {'name': row['name'], 'dashboard': _dashboard(row)}
        seen = _limits.get((user['id'], row['name']))
        if seen:
            one['rate'], one['seen_at'] = _rate(seen[1]), seen[0]
        out['providers'].append(one)
    row = _db().one('select box from askcat_chatgpt where user_id = ?', user['id'])
    if row and row['box']:  # (the plan's limits are OpenAI's to show: never guessed here)
        out['providers'].append({'name': chatgpt.NAME, 'dashboard': chatgpt.USAGE, 'plan': True})
    return out


# ---------- askcat as the server's `ask` service: the other apps' pages asking (ask.py; corecat 1.10.0) ----------
def _asks(core):
    _on_start(core)  # (made as corecat mounts the apps: the one moment askcat has the server's app before it starts)
    from . import ask
    return ask.Asks(sys.modules[__name__])


apptools.provide_ask(app, _asks)
