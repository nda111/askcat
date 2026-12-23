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

from . import accounts, agents, apptools, attach, chatfile, chatgpt, edit, exporter, importer, gate, gpu, identity, keys, library, made, mcpbox, mcpout, memory, net, outside, perm, responses, searx, shown as shows, suits, summary, tools, web, window, workspace
from .providers.anthropic import Anthropic
from .providers.base import ProviderError, chunk, collect, error_of, new_id, no_room
from .providers.ollama import Ollama, TooLong
from .providers.openai import OpenAI
from . import groups
from . import skill_import, skills

KINDS = {'openai': OpenAI, 'anthropic': Anthropic}
DEFAULT_BASE = {'openai': 'https://api.openai.com/v1', 'anthropic': 'https://api.anthropic.com'}
NAME = re.compile(r'^[a-z0-9][a-z0-9-]{0,23}$')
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


app = App(name='askcat', version=_version(), corecat='>=1.8,<2', web=_web(), repo='nda111/askcat', sync=True, picks=True,
          color=('#6495ed', '#8fb0f3'), caps=('embed',), **apptools.provides())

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
        return s, keys.holder_of(s)
    tok = app.core.bearer(request)
    if tok and _token_client(request).startswith(CLI):
        return tok, keys.holder_of(tok, 't')
    return None, None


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
    apptools.forget_temp(uid)
    memory.forget(_db(), uid)
    summary.forget(uid)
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


def _key_of(user, row, secret, holder) -> str | None:
    if not holder:
        return None
    w = _db().one('select wrapped from askcat_keys where provider_id = ? and holder = ?', row['id'], holder)
    if not w:
        return None
    try:
        return keys.unwrap(secret, w['wrapped'], _bound(user['id'], row['id'], holder))
    except keys.WrapError:
        return None


def _keep_key(user, pid, secret, holder, key):
    if key is None:
        return
    if not isinstance(key, str) or len(key) > 4096:
        raise HTTPException(400, 'not a key')
    if not holder:
        raise HTTPException(400, 'a key is sent with X-Askcat-Secret (the browser that keeps it)')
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
# never more than the model's own most (Ollama says it: /api/show). More takes more of the GPU's memory.
CONTEXT, CONTEXT_SMALL, GPU_ROOMY = 32768, 8192, 8 * 10**9
_most: dict[str, int] = {}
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


async def context_of(name: str) -> int:
    n = _number('context')
    if not n:
        if not _gpu:
            _gpu.append((await asyncio.to_thread(library.memory))['vram'])
        n = CONTEXT if _gpu[0] >= GPU_ROOMY else CONTEXT_SMALL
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
    return OpenAI(_base(src), None, net.local_client(), label=src['name'])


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
        got = [{**m, **({'vision': True} if 'vision' in c else {}), **({'caps': c} if c else {}), **({'no_tools': True} if c and 'tools' not in c else {}), **(modalities('ollama', m, c) if c else {})} for m, c in zip(got, caps)]
    return [{**m, 'embedding': True} if embeds(m) else m for m in got]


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
    return _providers_of(user, holder)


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
    secret, holder = _holder(request)
    row = _provider_row(user, pid)
    name, kind, base, sealed = _clean(body, row)
    if name != row['name'] and _db().one('select 1 from askcat_providers where user_id = ? and name = ?', user['id'], name):
        raise HTTPException(409, f'there is a provider named {name} already')
    if name != row['name']:
        _not_a_group(user['id'], name)
    if kind != row['kind']:
        _same_kind(user['id'], row['name'], kind)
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
    secret, holder = _holder(request)
    _provider_row(user, pid)
    _keep_key(user, pid, secret, holder, body.get('key'))
    return {'ok': True}


@app.route.delete('/providers/{pid}')
def delete_provider(user, pid: int):
    _provider_row(user, pid)
    with _db().all_or_nothing():
        _db().run('delete from askcat_keys where provider_id = ?', pid)
        _db().run('delete from askcat_providers where id = ?', pid)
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
    return _plan_view(user, holder)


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
    secret, holder = _holder(request)
    return _plan_out(user, _plan_attempt(user, holder, body), secret, holder)


@app.route.post('/chatgpt/paste')
async def plan_paste(user, body, request):
    """The address the browser landed on (http://127.0.0.1:<port>/auth/callback?...), pasted: checked strictly, then as the listener does"""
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
    _, holder = _holder(request)
    a = chatgpt.attempt_of(aid)
    if a and a.mine(user, holder):
        _plan_end(a)
    return {'ok': True}


@app.route.put('/chatgpt/sealed')
def plan_sealed(user, body, request):
    """The sign-in's key, locked with the vault in this browser, for the account's other browsers (the server can't open it)"""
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
    secret, holder = _holder(request)
    k = body.get('key')
    if not holder or not isinstance(k, str) or len(k) > 200:
        raise HTTPException(400, 'a key, from X-Askcat-Secret\'s browser')
    if chatgpt.opens(_db().one('select * from askcat_chatgpt where user_id = ?', user['id']), k) is None:
        raise HTTPException(409, 'that key doesn\'t open this sign-in: Continue with ChatGPT instead')
    chatgpt.keep_key(_db(), user['id'], secret, holder, k)
    return _plan_view(user, holder)


@app.route.post('/chatgpt/welcomed')
def plan_welcomed(user):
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
    return {'sources': out, 'default': default, 'suits': {'set': suits.set_of(_db(), user['id']), 'now': suits.now(_db(), user['id'], out, default)}, 'web': web_on(), **perm.of(_db(), user['id']), 'changes': True, **_run_of(user['id'])}


def _default_model(sources) -> str | None:
    """The model a new chat starts with, for everyone who hasn't picked one: the admin's, if it's still there; else the first of the
    server's own that takes pictures and sound (gemma4:e4b, say); else the first that sees pictures; else the first. Never the light
    model by itself (it's for small jobs), unless there's no other"""
    mine = [(f"{src['name']}/{m['id']}", set(m.get('input') or (['image'] if m.get('vision') else [])))
            for src in sources if not src.get('image') for m in src['models'] if not embeds(m)]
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
    src = [{'name': s['name'], 'models': [m for m in _allowed(s, await _source_models(s) or []) if not embeds(m)]} for s in _db().q('select * from askcat_sources order by name')]
    return suits.by_itself(src, _default_model(src), kind)


@app.route.put('/suits')
def put_suit(user, body):
    """{kind, model}: who draws, who sees pictures, who hears sound, for this account: 'auto' (one of the server's own), 'off', or a model"""
    kind, model = body.get('kind'), body.get('model')
    if kind not in suits.KINDS or not isinstance(model, str) or not (model in ('auto', 'off') or re.fullmatch(r'[a-z0-9][a-z0-9-]{0,23}/\S.{0,180}', model)):
        raise HTTPException(400, f'kind: one of {", ".join(suits.KINDS)}; model: auto, off or <source>/<model>')
    suits.keep(_db(), user['id'], kind, model)
    return {'ok': True}


# ---------- asking: OpenAI's Chat Completions ----------

@app.route.get('/v1/models')
async def v1_models(user, request):
    _access(user)
    secret, holder = _holder(request)
    now = int(time.time())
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
        key = _key_of(user, row, secret, holder)
        if key is None:
            continue

        async def own(row=row, key=key):
            k = (user['id'], row['name'])
            seen = _offline.get(k)
            if seen and time.monotonic() - seen < OFFLINE_RECHECK:  # (unreachable a moment ago: not asked again yet)
                return row['name'], [{**m, 'offline': True} for m in _known.get(k, [])]
            p = _own(row, key)
            try:
                got = [{**m, **modalities(row['name'], m), **({'edits': True} if EDITS.search(m['id']) else {}), **({'vision': True} if 'image' in modalities(row['name'], m)['input'] else {})} for m in await asyncio.wait_for(p.models(), 10)]
                _known[k] = got
                _offline.pop(k, None)
                return row['name'], got
            except (ProviderError, asyncio.TimeoutError) as e:
                if isinstance(e, asyncio.TimeoutError) or e.kind == 'unreachable':
                    _offline[k] = time.monotonic()
                    return row['name'], [{**m, 'offline': True} for m in _known.get(k, [])]
                return row['name'], []
            finally:
                await p.client.aclose()
        jobs.append(own())
    if chatgpt.allowed(_plan_policy(), user) and (k := chatgpt.key_of(_db(), user['id'], secret, holder)):
        async def plan(k=k):
            p, key = chatgpt.ChatGPTPlan(_db(), user['id'], k), (user['id'], chatgpt.NAME)
            seen = _offline.get(key)
            if seen and time.monotonic() - seen < OFFLINE_RECHECK:
                return chatgpt.NAME, [{**m, 'offline': True} for m in _known.get(key, [])]
            try:
                got = await asyncio.wait_for(p.models(), 10)
                _known[key] = got
                _offline.pop(key, None)
                return chatgpt.NAME, got
            except (ProviderError, asyncio.TimeoutError) as e:
                if isinstance(e, asyncio.TimeoutError) or e.kind == 'unreachable':
                    _offline[key] = time.monotonic()
                    return chatgpt.NAME, [{**m, 'offline': True} for m in _known.get(key, [])]
                return chatgpt.NAME, []
            finally:
                await p.client.aclose()
        jobs.append(plan())

    async def pictures():
        st = await local_images()
        if not st['up']:
            return LOCAL_IMAGES, []
        return LOCAL_IMAGES, [{'id': 'local', 'name': st['model'] or 'Local pictures', 'image': True, 'input': ['text'], 'output': ['image'], **({'edits': True} if st['edits'] else {}), **({'picture_model': st['model']} if st['model'] else {})}]
    jobs.append(pictures())
    data, got = [], await asyncio.gather(*jobs)
    default = _default_model([{'name': name, 'models': models} for name, models in got if name in ours])  # (as /server says it, for askcat-web)
    for name, models in got:
        for m in models:
            window = await _window_of(name, m, ours)
            data.append({'id': f"{name}/{m['id']}", 'object': 'model', 'created': now, 'owned_by': name, 'name': m['name'],
                         **{k: m[k] for k in ('image', 'edits', 'picture_model', 'vision', 'caps', 'input', 'output', 'offline', 'no_tools', 'plan') if m.get(k)},
                         **({'context_window': window} if window else {}), **({'default': True} if f"{name}/{m['id']}" == default else {}),
                         **({'server': True} if _lane(f"{name}/{m['id']}") else {}),  # (`server`: one of the server's own, whose apps start as Read only: the terminal app's /apps)
                         **({'embedding': True} if embeds(m) else {})})  # (it embeds: for /v1/embeddings, not a chat)
    return {'object': 'list', 'data': data}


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
_loop: dict = {'main': None}  # (the server's own event loop, as last seen: where the bus's `embed` takes the model's turn)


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


async def _embed(user, given, model, secret, holder, session='', lanes=True) -> tuple[str, list[list[float]], int]:
    """The one path both ways take: (the model, the vectors in order, tokens read). ValueError: the request's; HTTPException, ProviderError: as for chats"""
    texts = _embed_texts(given)
    model = await _embed_model(model)
    provider, own_name = _resolve(user, model, secret, holder)
    lane = _lane(model) if lanes else None
    began, tokens, done = time.monotonic(), 0, False
    try:
        if isinstance(provider, groups.Group) or not hasattr(provider, 'embed'):
            raise ProviderError(400, f'{model.partition("/")[0]} is a group of servers: name one of its servers for embeddings' if isinstance(provider, groups.Group) else f'{model} has no embeddings', 'no_embeddings')
        async with turns.turn(lane, user['id'], None, session) if lane else contextlib.nullcontext():
            try:
                vectors, tokens = await asyncio.wait_for(provider.embed(own_name, texts), EMBED_TIMEOUT)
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
        model, vectors, tokens = await _embed(user, body.get('input'), body.get('model'), secret, holder, _session(request))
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
    """The server's other apps' embeddings (corecat's plugins.ask('askcat', 'embed', user, {texts, model?})), the same path as /v1/embeddings:
    {model, dims, vectors, limits}. The server's models only (an app holds none of the person's keys). Wrong: an exception that says why and the
    limits. Logged: who asked, how many and how much, never the texts"""
    body = body if isinstance(body, dict) else {}
    texts, n = body.get('texts'), 0
    try:
        if not isinstance(texts, list):
            raise ValueError(f'texts: a list of 1 to {EMBED_TEXTS} texts, {EMBED_CHARS:,} characters in all')
        n = sum(len(t) for t in texts if isinstance(t, str))
        _pace(user, _access(user))
        main = _loop['main']
        try:
            asyncio.get_running_loop()
            here = True
        except RuntimeError:
            here = False
        if main is not None and main.is_running() and not here:  # (a worker thread: asked on the server's loop, in the model's turn)
            model, vectors, _ = asyncio.run_coroutine_threadsafe(_embed(user, texts, body.get('model'), None, None), main).result(EMBED_TIMEOUT + 30)
        else:  # (on a loop already, or none seen yet: on one of its own, without the turn)
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(1) as ex:
                model, vectors, _ = ex.submit(asyncio.run, _embed(user, texts, body.get('model'), None, None, lanes=False)).result(EMBED_TIMEOUT + 30)
    except HTTPException as e:
        print(f'askcat: embed for {frm or "an app"}: {len(texts) if isinstance(texts, list) else 0} texts, {n} characters: refused ({e.status_code})')
        raise RuntimeError(f'askcat could not embed: {e.detail} (limits: {EMBED_TEXTS} texts, {EMBED_CHARS:,} characters a call)') from None
    except (ValueError, ProviderError) as e:
        print(f'askcat: embed for {frm or "an app"}: {len(texts) if isinstance(texts, list) else 0} texts, {n} characters: refused')
        raise (ValueError if isinstance(e, ValueError) else RuntimeError)(f'askcat could not embed: {getattr(e, "message", None) or e} (limits: {EMBED_TEXTS} texts, {EMBED_CHARS:,} characters a call)') from None
    print(f'askcat: embed for {frm or "an app"}: {len(texts)} texts, {n} characters, {model}')
    return {'model': model, 'dims': len(vectors[0]) if vectors else 0, 'vectors': vectors, 'limits': embed_limits()}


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
RUN_ID = re.compile(r'^[A-Za-z0-9-]{8,64}$')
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
    provider, own_name = _resolve(user, body.get('model'), secret, holder)
    keep = _keep_of(body.get('keep'))
    if isinstance(provider, groups.Group) and keep:  # (a group: the chat stays where it was answered last, when it can)
        provider.chat = keep['chat']
    temp = body.get('temp') is True and not keep  # (of a temporary chat: nothing of it is kept, unless the person keeps the chat meanwhile)
    before = body.get('continues')  # (an answer that was cut off, to be carried on: what there is of it)
    if before is not None and (not isinstance(before, str) or not before.strip() or len(before) > 2_000_000):
        raise HTTPException(400, 'continues: the answer so far')
    req = {k: v for k, v in body.items() if k not in ('run', 'keep', 'continues', 'web', 'web_kept', 'tools', 'tool_choice', 'tz', 'temp', 'memory', 'mode', 'allowed', 'instead', 'work', 'apps', 'reads', 'app_levels', 'skills', 'mcp')}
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
    here = memory.Here(app.core, user, None if temp else keep, words, ats[-1] if ats else None, able, lambda: state['permits'].mode_now() if state.get('permits') else mode,
                       # (a temporary chat's page says whether they're used; one that says nothing, as a small job's or an older page, has none)
                       body.get('memory') is True if temp else None)
    draws = None if before else await _suited(user, 'draw')
    put = shows.Shown(lambda: showing())  # (what the answer shows among its words)
    tongue = tools.tongue(words[-1]) if words else 'the language of the person'
    drawn_by = draws if able and mode != 'plan' else None
    names = ['draw_picture'] * bool(drawn_by) + ['show_chart', 'show_function', 'show_3d', 'show_figure'] * bool(able)
    # (a workspace, if the chat has one: its tools are this answer's own. Never a temporary chat's: nothing of one is kept)
    work = None
    if able and body.get('work') is True and keep and workspace.CHAT_ID.match(keep['chat']) and made.readable(_db()):
        work = workspace.Work(app.core, user['id'], keep['chat'], place=put)
        sent = [[p['node'] for p in m['content'] if isinstance(p, dict) and isinstance(p.get('node'), str)] if isinstance(m.get('content'), list) else [] for m in body['messages'] if isinstance(m, dict) and m.get('role') == 'user']
        await asyncio.to_thread(work.space.take, (sent[-1] if work.space.folder() else [n for x in sent for n in x]) if sent else [])
    takes_ = await takes(body.get('model'))
    # (the other apps' tools turned on in this chat (its Apps menu; `reads`: an app something was attached from, its reading tools only): apptools.py.
    # Each app of the chat "Read only" (its reading tools) or "All", as the person set it (`app_levels`); not set: Read only on the server's own
    # models (small, as gemma4:e4b), All on an outside provider's (task 43))
    lang = 'ko' if tongue == 'Korean' else 'en'
    _, read_only = apptools.split_levels(_names(body.get('apps')), apptools.levels_of(body.get('app_levels')), bool(lane))
    apps_all, closed, apps_ro = apptools.chat_tools(app.core, user, _names(body.get('apps')), _names(body.get('reads')), lang, read_only) if able and (body.get('apps') or body.get('reads')) else ([], lambda name: None, [])
    # (the outside MCP servers turned on in this chat (the Apps menu's own list; never in a question from another app's page): mcpout.py)
    mcp_procs = mcpbox.Procs()  # (the programs among them, each run in the sandbox for this answer only: ended with it)
    mcp_on, mcp_missing = mcpout.chat_tools(_db(), user, mcpout.chosen(body.get('mcp')), secret, holder, lang, mcp_procs) if able and body.get('mcp') and not frm else ([], [])
    mcp_keyless, mcp_off = [n for n, why in mcp_missing if why == 'key'], [n for n, why in mcp_missing if why == 'off']
    can = ['In this chat you can ' + ('see pictures the person attaches, and ' if takes_ is None or 'image' in takes_ else '') + 'read the text of files they attach.'
           + ('' if takes_ is None or 'image' in takes_ else ' You cannot see pictures.') + (' You can search the web.' if looks else ' You cannot search the web or open links here.') + (' You can do nothing outside this chat and its workspace.' if work else ' You cannot run programs, or do anything outside this chat.' if names else ' You cannot make pictures, run programs, or do anything outside this chat.')
           + (f" You can also use the tools of the person's apps on this server ({', '.join(sorted({apptools.app_of(t) for t in apps_all}))}): they are listed below." if apps_all else '')
           + (' ' + mcpout.TOLD if mcp_on else '') + (f" The MCP servers {', '.join(mcp_keyless)} are turned on in this chat, but their keys are not opened in the person's browser, so their tools are not given to you: if they are needed, tell the person to open them in askcat's Settings (MCP servers)." if mcp_keyless else '')
           + (f" The MCP servers {', '.join(mcp_off)} are programs, and the admin has not turned those on on this server, so their tools are not given to you." if mcp_off else '')]
    # (the account's skills turned on in this chat (its Skills menu): each one's name and description told, the `skill` tool to load one: skills.py)
    skills_on = await asyncio.to_thread(skills.chat, app.core, user['id'], body.get('skills'), work, lambda: state.get('permits'), temp) if able and body.get('skills') else None
    if apps_all or mcp_on:  # (with the apps' tools, what's outside the chat is theirs to reach)
        can[0] = can[0].replace(' do anything outside this chat', ' do anything outside this chat but through the apps\' tools named next')
    system = identity.told(_profile_of(user['id']), own_name, "run on the person's server by Ollama" if lane else f'through the provider the person named "{provider.label}"', can, '\n\n'.join(x for x in (apptools.told(apps_all, apps_ro), skills_on.told() if skills_on else '', tools.told(how == 'always') if looks else '', shows.says(names), work.told(words[-1] if words else '') if work else '', perm.plan_told(words[-1] if words else '') if mode == 'plan' else '', here.said(await context_of(own_name) if lane else 64_000)) if x))
    body_messages, pictures = shows.history(body['messages'], able, bool(drawn_by), {*names, *(t.name for t in (work.tools() if work else ()))})
    req['messages'] = here.beside(body_messages)
    req['messages'] = [{'role': 'system', 'content': system}, *({k: v for k, v in m.items() if k not in ('at', 'id')} if isinstance(m, dict) else m for m in req['messages'])]
    # (the apps' tools turned on or off since the chat's last question: told once, with this one; what it has now kept for the next)
    tools_at = None if before or not able else (keep['chat'] if keep else None, None if keep else apptools.temp_key(body['messages']))
    tools_now = sorted(t.name for t in apps_all)  # (those given: the chat's apps, at their levels)
    if tools_at and any(tools_at):
        req['messages'] = apptools.noted(req['messages'], apptools.change_note(apptools.tools_before(_db(), user['id'], *tools_at), tools_now, {t.name: t.kind for t in apps_all}, read_only))
    if any(isinstance(m.get('content'), list) for m in req['messages'] if isinstance(m, dict)):
        from corecat.storage.store import Who
        from fastapi.concurrency import run_in_threadpool
        req['messages'] = await run_in_threadpool(attach.resolve, app.core.store, Who(user, 'askcat', picks=True), req['messages'])
        took = await takes(body.get('model'))
        req['messages'] = attach.fit(req['messages'], took)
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
             'files': [], 'figures': [], 'doing': [], 'undrawn': '', 'instead': _instead(body.get('instead')), 'summed': 0, 'summary': None, 'summarising': False, 'frm': frm}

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
        unstamped = identity.Unstamped()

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
            return _in_turn(user, lane, lambda: _fitting(provider, timed(r), own_name, state, 2 if before else 1, sums, summarising), moved, _session(request), begins, lambda: not keep or _wanted(user['id'], keep))

        chat_of = lambda: (keep or state['keep'] or {}).get('chat')

        def summarising(on):  # (the chat's older part being summarised, before the answer: told, as it's waited for)
            state['summarising'] = on
            _tell(user['id'], run, {'summarising': on})

        def asked():  # (the person's word is asked for, or has come: told to each of the account's browsers)
            state['ask'], state['said'] = permits.card, permits.said
            _tell(user['id'], run, {'ask': state['ask'], 'chat': chat_of(), 'turn': (keep or state['keep'] or {}).get('id')})

        permits = state['permits'] = perm.Permits(app.core, user['id'], mode, [x for x in body.get('allowed') or [] if isinstance(x, str)][:50] if temp else (), chat_of,
                                                  lambda: not (k := keep or state['keep']) or _wanted(user['id'], k), asked, state['session'], words[-1] if words else '')
        permits.scopes = _scopes(request)
        permits.each = bool(frm)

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
        if work:
            mine += work.tools()
        mine += here.tools  # (remember, forget: only where the person's newest message asks for it)
        mine += apps_all
        mine += mcp_on
        if skills_on:
            mine += skills_on.tools()
            skills_on.offered = mine
        visit = web.Visit(_search_at, words[-1] if words else '', '\n'.join(words), (await context_of(own_name)) if _ollama_ish(provider) else 64_000, looked)
        visit.parted = bool(work)
        if before:
            visit.carried(body.get('web_kept'))
            state['web'] = visit.kept()
        cites = web.Cites(visit)
        # (with a workspace: more rounds, and what's sent made to fit and told apart from what askcat says of it)
        more = {'most': workspace.ROUNDS, 'sent': lambda ms, words_: work.sent(ms, int((visit.room - min(window.ROOM, visit.room // 4)) * 0.85), visit.asked, 'user' if isinstance(provider, Anthropic) or getattr(provider, 'kind', '') == 'anthropic' else 'system', words_)} if work else {}
        chunks = tools.rounds(ask, req, visit, looks and how == 'always', permits, mine, again, put.placed, lambda: bool(put.undrawn), **more, closed=closed, narrow=skills_on, pictures=apptools.Shown(takes_ is None or 'image' in takes_) if apps_all else None) if mine else _drawing_first(user, ask, req, put, None if able or mode == 'plan' else draws, words[-1] if words else '', permits, secret, holder, chat_of, temp, moved, _session(request))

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
            more = cites.feed(unstamped.feed(more, last), last)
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
                        repeats.seen = len(state['text'])
                        unstamped = identity.Unstamped()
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
            state['error'] = {'status': e.status, 'message': e.message, **({'offline': True} if e.kind == 'unreachable' else {}), **({'plan': e.kind[5:]} if e.kind.startswith('plan_') else {})}
            if e.kind == 'unreachable':
                _offline[(user['id'], provider.label)] = time.monotonic()
        except asyncio.CancelledError as e:
            # (called off by somebody, told so: else it's the server shutting down, and the answer is lost)
            state['finish'] = 'stopped' if state.get('why') or e.args else 'lost'
        except Exception as e:  # (never left unfinished: the page would wait for good)
            state['error'] = {'status': 500, 'message': f'askcat failed: {type(e).__name__}'}
        finally:
            state['waiting'] = state['ask'] = None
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
            if kept_in and (state['finish'] != 'lost' or state['text']):
                try:
                    state['kept'] = _keep_in_order(user['id'], kept_in['chat'], lambda: _keep_answer(user['id'], kept_in, body.get('model'), state, run, before or ''))
                    chatfile.due(app.core, user['id'], kept_in['chat'])
                    asyncio.get_running_loop().call_later(chatfile.QUIET + 1, _chat_files)
                except Exception as e:
                    print(f'askcat: the answer could not be kept: {type(e).__name__}')
            if tools_at and any(tools_at) and not state['error'] and (state['text'] or state['finish'] not in ('stopped', 'lost')):
                with contextlib.suppress(Exception):  # (the change was told: not again)
                    apptools.keep_tools(_db(), user['id'], *tools_at, tools_now)
            if kept_in and (state['finish'] != 'stopped' or here.done or state.get('interrupted')) and not state['error']:
                with contextlib.suppress(Exception):  # (the answer's end never waits for it, nor fails with it)
                    here.over(sys.modules[__name__], body.get('model') or '', permits)
            # (done only now, with `kept` said: the page reads its state on another thread, and an answer seen done but not yet
            # kept was sent again by the page as its own)
            state['done'], state['ended'] = True, ended
            tell_more()
            _tell(user['id'], run, {'done': True, 'usage': state['usage'], **_ended(state)})
            if sums and state['text'] and not state['error'] and state['finish'] not in ('stopped', 'lost'):
                # (near the limit: the part the next question would leave out, summarised now, in the background)
                sums.ahead(state['text'], lambda *a: _summary_ahead(user, body.get('model') or '', secret, holder, sums, *a), (state['usage'] or {}).get('prompt_tokens'))
            if light_model() and state['text'] and not state['error']:
                # (the small jobs for it, in the background: nothing waits for them)
                if kept_in:
                    light.later(sys.modules[__name__], user['id'], kept_in['chat'], kept_in['id'])
                elif temp and words and state['finish'] != 'stopped':
                    light.next_of(sys.modules[__name__], user['id'], run, body.get('model') or '', words[-1], shows.words(web.uncited(state['text']) if state['web'] else state['text']))
            if state['temp']:
                _gone_soon(_runs, (user['id'], run))

    state['task'] = asyncio.create_task(go())
    _under_way(user, state['task'])
    state['task'].add_done_callback(lambda _: state.update(done=True, ended=state['ended'] or time.monotonic()))  # (stopped before it began, too)
    return {'run': run}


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


def _ended(state) -> dict:
    """How an answer ended, as the page is told"""
    return {'finish': state['finish'], 'error': state['error'], 'length': window.units(state['text']), 'tlength': window.units(state['thought']), 'repeating': state['repeating'],
            'took_ms': state.get('took_ms'), 'thought_ms': state['thought_ms'], 'unread': state['unread'], 'clipped': state['clipped'], 'kept': state['kept'], 'web': state['web'], 'work': state['work'], 'said': state['said'], 'plan': state['plan'],
            'files': state['files'], 'figures': state['figures'], 'undrawn': state['undrawn'], 'blank': state.get('blank', False), **({'by': state['by']} if state.get('by') else {}),
            **({'summed': state['summed'], 'summary': state['summary']} if state.get('summed') else {})}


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


async def _fitting(provider, req: dict, name: str, state: dict, last: int, sums: summary.Chat | None = None, told=lambda on: None):
    """The answer's chunks, the chat made to fit in what a model of the server's Ollama reads at once, room for the answer left: its oldest
    exchanges summarised (summary.py: `summed`, how many exchanges the summary covers), or, with none to be had, left out, whole (`unread`:
    how many messages); the newest question too long by itself, cut short (`clipped`). Others' models say what they say"""
    if not _ollama_ish(provider):
        async with contextlib.aclosing(provider.stream(req)) as it:
            async for c in it:
                yield c
        return
    most = await context_of(name)
    most -= min(window.ROOM, most // 4)
    all_, measured = req['messages'], None
    ask = None
    if sums:
        ask = summary.asker(provider, name, 'thinking' in await _caps_of(sums.model))
    for n in range(6):
        req['messages'], out = window.trim(all_, most, last, measured)
        state['unread'], state['summed'], state['summary'] = out, 0, None
        if out and sums:
            put = await sums.fit(all_, most, last, measured, ask, told)
            if put is not None:
                u = sums.used
                req['messages'], state['unread'], state['summed'] = put, 0, u['upto']
                state['summary'] = {'upto': u['upto'], 'text': u['text'], 'made': u['made']}
        if sums:
            sums.seen, sums.sent = (all_, most, measured), req['messages']
        try:
            async with contextlib.aclosing(provider.stream(req)) as it:
                async for c in it:
                    yield c
            return
        except TooLong as e:  # (refused before a word of it)
            if n == 5:
                raise ProviderError(413, 'this is longer than the model can read at once', 'too_long') from None
            had = sum(map(window.tokens, req['messages']))
            real = e.tokens or int(had * 1.3) + most
            shorter = window.trim(req['messages'], most, last, real)[0]
            if len(shorter) < len(req['messages']):
                measured = int(real * sum(map(window.tokens, all_)) / max(1, had))
                continue
            cut = window.clip(req['messages'], min(0.95, 1 - most / real + 0.03))
            if not cut:
                raise ProviderError(413, 'this is longer than the model can read at once', 'too_long') from None
            all_, measured, state['clipped'] = cut, None, True


SUMMARY_PATIENCE = 900.0  # (seconds one made after an answer waits for the server's models to be free, at most)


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
    for f in ('unread', 'clipped', 'summed'):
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
    return {'at': after, 'text': text, 'tat': tafter, 'thought': thought, 'done': r['done'], 'usage': r['usage'], 'waiting': r['waiting'], 'ask': r['ask'], 'doing': r['doing'], 'summarising': r.get('summarising', False), **_ended(r)}


class Repeats:
    """An answer going round in circles: the same line (numbers at its start and in brackets left out: "[72] 빌리 퀸, …" and
    "[73] 빌리 퀸, …" are one) three times in a row, or the same long stretch of text three times over. Fed the whole answer so far"""
    TIMES, LONG = 3, 120
    NUMBERS = re.compile(r'^\s*(?:[\[(]?\d+[\])]?[.)]?\s*|[-*•]\s*)+|\[\d+\]|\d+')

    def __init__(self):
        self.seen = 0

    def norm(self, line: str) -> str:
        return re.sub(r'\s+', ' ', self.NUMBERS.sub('', line)).strip().lower()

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
async def keep_chat(user, run: str, body):
    """{keep: {chat, turn: {id, at}}}: a temporary chat kept while this answer of it is written: the server puts the answer among the account's chats as it ends. `kept` false: it has
    ended, and the page, which has it, sends it. (On the loop the run is on: never half way through its end)"""
    _access(user)
    keep, r = _keep_of(body.get('keep')), _runs.get((user['id'], run))
    if not r or not keep or r['done']:
        return {'kept': False}
    r['keep'], r['temp'] = keep, False
    return {'kept': True}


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
async def import_start(user, body):
    """{node, own?}: an export of ChatGPT's or Claude's in My files (a zip, or conversations.json), read into the account's chats on a thread. `own`: the page put it there for this (then it goes once read)"""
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
def import_again(user, body):
    """What the last import found in already, brought again as copies, in another group (the export is kept a while for this)"""
    _access(user)
    try:
        return importer.again(app.core, user, *_import_label(body)).view()
    except importer.Bad as e:
        raise HTTPException(409 if e.code == 'busy' else 410, str(e)) from None


@app.route.delete('/import/kept')
def import_dismiss(user):
    """Not again: the export kept for that is let go of"""
    return {'dismissed': importer.dismiss(user['id'])}


@app.route.get('/import')
def import_view(user):
    """The account's latest import: how far, what came of it (null: none since the server started)"""
    j = importer.job_of(user['id'])
    return {'job': j.view() if j else None}


@app.route.delete('/import')
def import_stop(user):
    return {'stopped': importer.stop(user['id'])}


# ---------- askcat's chats taken out (exporter.py): one to read; all of them, to bring into another askcat ----------
@app.route.post('/export')
def export_start(user, body):
    """{memories?, name?}: all the account's chats (and memories, unless `memories` is false) as one zip, made on a thread and put in My files (AppData/askcat/Exports)"""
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
def export_stop(user):
    return {'stopped': exporter.stop(user['id'])}


@app.route.get('/export/chat/{cid}')
def export_chat(user, cid: str):
    """One chat to read: Markdown, or a zip of it with its files (pictures shown in it)"""
    import tempfile
    _access(user)
    if not 0 < len(cid) <= 64:
        raise HTTPException(404, 'no such chat')
    f = tempfile.SpooledTemporaryFile(8 << 20, dir=app.core.config.data_dir)
    try:
        got = exporter.one_chat(app.core, user['id'], cid, f)
    except Exception:
        f.close()
        raise
    if not got:
        f.close()
        raise HTTPException(404, 'no such chat')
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
    """Where the chats use files, told to the storage as they are now. {old: {an old id in the chats: the file's now}, gone: [ids of files that aren't there any more]}"""
    _access(user)
    old, gone = made.settle(app.core, user['id'])
    return {'old': old, 'gone': gone}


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


# ---------- what a model may do by itself (perm.py) ----------
@app.route.post('/chat/{run}/answer')
async def answer_card(user, run: str, body):
    """{card, say: once, chat or no, words?}: the person's word on what the model would do. The first settles it, from whichever browser. (On the loop the run is on)"""
    _access(user)
    r, say = _runs.get((user['id'], run)), body.get('say')
    if say not in ('once', 'chat', 'no') or not isinstance(body.get('card'), str) or not isinstance(body.get('words') or '', str):
        raise HTTPException(400, 'card: its id; say: once, chat or no')
    if not r or not r.get('permits'):
        raise HTTPException(404, 'no such run')
    card = r['permits'].card
    if say == 'chat' and card and card['id'] == body['card'] and (card['kind'] == 'lasting' or r['permits'].each):
        raise HTTPException(400, "what can't be undone is asked each time" if card['kind'] == 'lasting' else 'a question from another app asks each time')
    return {'settled': r['permits'].answer(body['card'], say, body.get('words') or '')}


@app.route.post('/chat/{run}/mode')
async def run_mode(user, run: str, body):
    """{mode, allowed}: a temporary chat's, changed while it's answered (any other's comes with the account's chats)"""
    _access(user)
    r, allowed = _runs.get((user['id'], run)), body.get('allowed') or []
    if body.get('mode') not in perm.RULES or not isinstance(allowed, list) or not all(isinstance(x, str) for x in allowed):
        raise HTTPException(400, 'mode: ask, read, plan or all')
    if r and r.get('permits') and r['temp']:
        r['permits'].mode, r['permits'].allowed = body['mode'], set(allowed[:50])
    return {'ok': True}


@app.route.get('/asks')
def asks(user):
    """What the account's answers wait for the person's word on, in any browser (a temporary chat's: only its own page has it)"""
    _access(user)
    out = []
    for (uid, run), r in list(_runs.items()):
        if uid == user['id'] and not r['done'] and r['ask'] and (p := r.get('permits')) and p.chat():
            out.append({'run': run, 'chat': p.chat(), 'ask': r['ask']})
    return {'asks': out}


@app.route.put('/mode')
def mode_for_new(user, body):
    """{mode}: what a new chat of the account starts with"""
    _access(user)
    if body.get('mode') not in perm.RULES:
        raise HTTPException(400, 'mode: ask, read, plan or all')
    perm.keep(_db(), user['id'], mode=body['mode'])
    return {'ok': True}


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
    """{skills: [{name, description, problems, files, size, scripts, source?}], new_chats: 'none' | 'all'}"""
    _need_browser(request)
    _access(user)
    return {'skills': await run_in_threadpool(skills.listed, app.core, user['id']), 'new_chats': skills.new_chats(_db(), user['id'])}


@app.route.get('/skills/names')
async def skill_names(user):
    """{skills: [{name, description}], new_chats}: the account's skills a chat can turn on (those without problems), for the terminal app's
    /skills, with an agent's token too: their names and descriptions only, never their files"""
    _access(user)
    got = await run_in_threadpool(skills.listed, app.core, user['id'])
    return {'skills': [{'name': s['name'], 'description': s['description']} for s in got if not s['problems']], 'new_chats': skills.new_chats(_db(), user['id'])}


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
def forget_look(user, lid: str):
    skill_import.forget(user['id'], lid)
    return {'forgotten': True}


@app.route.get('/skills/csw-studio.zip')
def csw_studio_skill(user):
    """The CSW Studio skill for outside harnesses (Claude Code, Codex, OpenCode), as a folder to put among theirs"""
    from fastapi.responses import Response
    return Response(skills.bundled_zip(), media_type='application/zip', headers={'Content-Disposition': 'attachment; filename="csw-studio-skill.zip"', 'Cache-Control': 'no-store'})


# ---------- a step in a chat's workspace, taken back (workspace.py) ----------
@app.route.post('/work/undo')
def work_undo(user, body):
    """{chat, turn, step}: what that step of the answer did to the files, undone, as far as nobody has changed them since. What's undone is read from the account's own chats, not from the page"""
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
_MCP_STATUS = {'address': 400, 'bad': 400, 'taken': 409, 'none': 404, 'auth': 424, 'key': 424, 'timeout': 504, 'unreachable': 502, 'too-big': 502, 'failed': 502, 'off': 403}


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
    return {'on': mcpout.on(_db()), 'stdio': mcpout.stdio_on(_db()), 'servers': mcpout.listed(_db(), user['id'], holder) if mcpout.on(_db()) else []}


@app.route.post('/mcp/look')
async def mcp_look(user, body, request):
    """{url, headers?} or {stdio: {type, package, version}, headers?: its environment}: what a server says of itself and its tools, before
    it's added (a program's: the package, its version and command too). Nothing kept but a program's environment"""
    _mcp_may(user, pace=True)
    try:
        return await mcpout.look(body.get('url'), body.get('headers'), body.get('stdio'), _db())
    except mcpout.McpError as e:
        raise _mcp_refused(e) from None


@app.route.post('/mcp')
async def mcp_add(user, body, request):
    """{url, name, headers?, sealed?, found?}: kept, with the tools it lists now; its headers sealed (by the page, with the vault) and kept for this browser"""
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
def mcp_drop(user, sid: int):
    try:
        mcpout.drop(_db(), user['id'], sid)
    except mcpout.McpError as e:
        raise _mcp_refused(e) from None
    return {'ok': True}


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
    ip = request.client.host if request.client else ''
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
    """{apps: [{name, color, logo, tools, reads, changes, admin?}]}: the other apps whose tools a chat may turn on (its Apps menu). `admin`: kept from this account by the admin"""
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
    try:
        got = await apptools.call(app.core, user, t, args, 'en')
    except apptools.ToolError as e:
        return {'error': {'code': e.code, 'message': e.message}}
    return apptools.for_outside(got)


def _forget_holder(holder):
    _db().run('delete from askcat_keys where holder = ?', holder)
    mcpout.forget_holder(_db(), holder)
    chatgpt.forget_holder(_db(), holder)


@app.on('signout')
def _signed_out(session):
    _forget_holder('t:' + session)
    turns.drop(session=session)  # (what it asked for, and waits: called off)
    for r in list(_runs.values()):  # (and what's asked of the person there: a no)
        if session and r.get('session') == session and not r['done'] and r['task'] and r.get('permits'):
            r['task'].get_loop().call_soon_threadsafe(r['permits'].call_off)


@app.on('tidy')
def _tidy():
    """Keys wrapped for tokens that have ended (expired, or ended from the account page); their scopes"""
    agents.tidy(_db())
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
def add_my_group(user, body):
    _access(user)
    return _group_add(user['id'], body)


@app.route.patch('/groups/{gid}')
def change_my_group(user, body, gid: int):
    return _group_change(user['id'], body, gid)


@app.route.delete('/groups/{gid}')
def drop_my_group(user, gid: int):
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
PULL_NAME = re.compile(r'^(?:[a-z0-9][a-z0-9._-]{0,80}(?::[a-z0-9._-]{1,60})?|hf\.co/[A-Za-z0-9._-]{1,96}/[A-Za-z0-9._-]{1,96}(?::[A-Za-z0-9._-]{1,40})?)$')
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
def put_profile(user, body):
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
    from . import ask
    return ask.Asks(sys.modules[__name__])


apptools.provide_ask(app, _asks)
