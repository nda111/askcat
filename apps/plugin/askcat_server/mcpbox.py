"""Outside MCP servers that are programs (stdio), run only in askcat's sandbox (sandbox.py), as a workspace's commands are (task 43, the
user's answer 1). The admin turns them on (Server settings; off by default). Only a package of a registry, with its version pinned:
- PyPI (installed with uv, ready-made wheels only, as a chat's packages are: nothing of theirs runs while the network is on), or
- npm (only where the server has Node.js in /usr/bin: the sandbox has the system's programs and no others; installed with scripts off).
The package, its version and the command it's run with are shown before the server is added (mcpout.look, `stdio`).

Run: one process for each answer that uses the server's tools, started at its first call and ended as the answer ends (`Procs.close`);
in the sandbox's walls: the system's programs and the package's own environment, read-only; none of the server's files; a /tmp of its
own in memory; the workspace's limits (memory, processor, processes), only where systemd holds them (`limits` 'all'); and no network at
all, in this release, whatever the admin's old list of packages let on the network says (kept, not used: `NET`). Its keys, if it needs
any, are environment variables kept as an HTTP server's headers are (sealed, wrapped for each browser or token), given to the process
only: through a file descriptor bubblewrap reads (--args), never on a command line another user could read in /proc.
Only for an account that may run programs (the admin's Running code switch, workspace.of 'run'); so many running at once, an account's
and the server's (`MOST_RUNNING`, `MOST_EACH`).

The environments are kept by package and version (`place`: a folder named by the hash of both), the same for every account that adds
it, and never written to once made: installed into a folder of its own, then renamed into place, one install of it at a time (`_held`);
on reuse its record and the package's own metadata are checked to be that package at that version. What was installed (each package,
its version and a hash: `resolved`) is recorded at the first install and shown before the server is added. Those no saved server uses
are deleted after `LOOSE_DAYS` (`tidy`), and an account may have only so many of them (`MOST_LOOSE`).
npm: the dependencies are resolved first with nothing run (`npm install --package-lock-only --ignore-scripts`), the lock is checked
(`check_lock`: every package an https file of registry.npmjs.org, with its hash), then installed from that lock only (`npm ci
--ignore-scripts`, git turned off). PyPI: uv, ready-made wheels from the one index; uv itself refuses a dependency given by its URL."""
import asyncio
import contextlib
try:
    import fcntl
except ImportError:  # (Windows: no file locks between processes; this server's own thread locks still hold)
    fcntl = None
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import threading
import time
from collections import defaultdict, deque
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from . import sandbox

SETTING = 'askcat_mcp_stdio'          # (the server's: 'on' lets accounts add them; anything else, off)
NET = 'askcat_mcp_stdio_net'          # (the server's: JSON, the packages ("pypi:name", "npm:name") the admin once let reach the network; kept, but no package has the network in this release)
TYPES = ('pypi', 'npm')
PYPI_NAME = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,78}[A-Za-z0-9])?\Z')
NPM_NAME = re.compile(r'^(?:@[a-z0-9][a-z0-9._-]{0,60}/)?[a-z0-9][a-z0-9._-]{0,100}\Z')
PYPI_PIN = re.compile(r'^[0-9]+(?:\.[0-9]+){0,5}(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?\Z')
NPM_PIN = re.compile(r'^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]{1,40})?\Z')
ENV_NAME = re.compile(r'^[A-Z][A-Z0-9_]{0,63}\Z')
NOT_ENV = {'PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'USER', 'VIRTUAL_ENV', 'PYTHONPATH', 'PYTHONHOME', 'LD_PRELOAD', 'LD_LIBRARY_PATH', 'NODE_OPTIONS', 'NODE_PATH'}
LONGEST = 30 * 60      # (seconds a process may live: an answer's longest)
MOST_LINE = 2 * 1024 * 1024
MOST_RUNNING = 8       # (programs running at once on the server, whoever's)
MOST_EACH = 3          # (an account's, at once)
SLOT_WAIT = 20.0       # (seconds a program waits for room to start before it's refused)
MOST_LOOKS = 20        # (an account's looks at programs (each may install one) in an hour)
MOST_LOOSE = 5         # (environments an account installed that no saved server uses, at most)
LOOSE_DAYS = 2         # (days an environment no saved server uses is kept after it was last used)
NPM_REGISTRY = 'https://registry.npmjs.org/'


def _error(code: str, message: str):
    from .mcpout import McpError
    return McpError(code, message)


def on(db) -> bool:
    return db.setting(SETTING) == 'on'


def nets(db) -> list[str]:
    try:
        got = json.loads(db.setting(NET) or '[]')
    except ValueError:
        return []
    return [x for x in got if isinstance(x, str)] if isinstance(got, list) else []


def check_nets(x) -> list[str]:
    """The admin's list of packages that may reach the network: "pypi:<name>" or "npm:<name>" each"""
    if not isinstance(x, list) or len(x) > 100:
        raise _error('bad', 'net: a list of packages, "pypi:<name>" or "npm:<name>"')
    out = []
    for p in x:
        kind, _, name = str(p).strip().partition(':')
        if kind not in TYPES or not (PYPI_NAME if kind == 'pypi' else NPM_NAME).match(name):
            raise _error('bad', f'net: not a package: {str(p)[:80]}')
        out.append(f'{kind}:{name.lower() if kind == "pypi" else name}')
    return sorted(set(out))


def key(spec: dict) -> str:
    return f"{spec['type']}:{spec['package'].lower() if spec['type'] == 'pypi' else spec['package']}"


def net_for(db, spec: dict) -> bool:
    """Whether the package's program may reach the network: never, in this release (the user's decision, 2026-12-28: a network of its
    own that lets only the internet through comes later). The admin's list is kept, and ignored"""
    return False


def check(x) -> dict:
    """{type, package, version}: a registry's package with its version pinned (never a range, a tag or "latest")"""
    if not isinstance(x, dict):
        raise _error('bad', 'stdio: {type, package, version}')
    kind, name, version = x.get('type'), x.get('package'), x.get('version')
    if kind not in TYPES:
        raise _error('bad', 'only packages of PyPI or npm are run')
    if not isinstance(name, str) or not (PYPI_NAME if kind == 'pypi' else NPM_NAME).match(name):
        raise _error('bad', "not a package's name")
    if not isinstance(version, str) or not (PYPI_PIN if kind == 'pypi' else NPM_PIN).match(version):
        raise _error('bad', 'give the exact version to run (as 1.2.3): never a range or "latest"')
    return {'type': kind, 'package': name, 'version': version}


def check_env(env) -> dict:
    """The environment variables a server is given (its keys): NAME=value each, as an HTTP server's headers are"""
    if env is None:
        return {}
    if not isinstance(env, dict) or len(env) > 8:
        raise _error('bad', 'env: up to 8 variables')
    out = {}
    for k, v in env.items():
        if not isinstance(k, str) or not ENV_NAME.match(k) or k in NOT_ENV:
            raise _error('bad', f'not a variable askcat gives: {str(k)[:64]}')
        if not isinstance(v, str) or not v or len(v) > 4096 or '\0' in v:
            raise _error('bad', f'{k}: a value of up to 4096 characters')
        out[k] = v
    return out


def node() -> bool:
    """Whether npm packages can run: Node.js among the system's programs (/usr/bin), which the sandbox has"""
    return os.access('/usr/bin/node', os.X_OK) and os.access('/usr/bin/npm', os.X_OK)


def _home(box, spec: dict) -> Path:
    """The folder of a package at a version: named by the hash of both (two packages' names never meet in one, as `@a_b/c` and `@a/b_c`
    did when the name was written into it)"""
    h = hashlib.sha256(f"{key(spec)}@{spec['version']}".encode()).hexdigest()[:32]
    return box.folder / 'mcp' / spec['type'] / h


def place(box, spec: dict) -> Path:
    return _home(box, spec) / (sandbox.python_version() if spec['type'] == 'pypi' else 'node')


def _links() -> str | None:
    """(tests only) a folder of wheels installed from instead of PyPI, with no network: ASKCAT_PACKAGE_LINKS"""
    at = os.environ.get('ASKCAT_PACKAGE_LINKS')
    return at if at and os.path.isdir(at) else None


def commands(venv: Path, spec: dict) -> list[str]:
    """The programs the package puts in its environment: its console scripts (PyPI) or its bins (npm)"""
    if spec['type'] == 'npm':
        at = venv / 'node_modules' / '.bin'
        return sorted(p.name for p in at.iterdir()) if at.is_dir() else []
    want = re.sub(r'[-_.]+', '_', spec['package']).lower()
    out = []
    for info in venv.glob('lib/python*/site-packages/*.dist-info'):
        if re.sub(r'[-_.]+', '_', info.name.split('-', 1)[0]).lower() != want:  # (a dist-info's name: <name with _>-<version>.dist-info)
            continue
        with contextlib.suppress(OSError):
            block = ''
            for line in (info / 'entry_points.txt').read_text().splitlines():
                line = line.strip()
                if line.startswith('['):
                    block = line
                elif block == '[console_scripts]' and '=' in line:
                    out.append(line.split('=', 1)[0].strip())
    return [c for c in out if re.fullmatch(r'[A-Za-z0-9._-]{1,80}', c) and (venv / 'bin' / c).is_file()]


def command_of(venv: Path, spec: dict) -> str | None:
    """The one it's run with: the program named as the package, else its only one"""
    got = commands(venv, spec)
    plain = spec['package'].rsplit('/', 1)[-1].lower()
    return next((c for c in got if c.lower() == plain), None) or (got[0] if len(got) == 1 else None)


def usable(box):
    """Refused (McpError) where programs can't be held to their limits: no sandbox, or one without systemd's scopes (`limits` 'each'),
    where a program's memory and processes would have no limit of the whole"""
    if not box.state.get('ok'):
        raise _error('bad', 'there is no sandbox on this server, so no MCP server can be run here')
    if box.state.get('limits') != 'all':
        raise _error('bad', "MCP servers that are programs run only where the sandbox can hold their memory and processes (systemd's user scopes), which this server's can't")


def check_lock(lock, package: str, version: str) -> str:
    """'' if npm's lock (package-lock.json, as `npm install --package-lock-only` resolved it) has only packages of the npm registry: each
    an https file of registry.npmjs.org with its hash, and the package itself at that version; else what's wrong, naming the dependency"""
    if not isinstance(lock, dict) or not isinstance(lock.get('packages'), dict) or not isinstance(lock.get('lockfileVersion'), int) or lock['lockfileVersion'] < 2:
        return 'npm gave no lock that can be checked'
    top = lock['packages'].get(f'node_modules/{package}')
    if not isinstance(top, dict) or top.get('version') != version:
        return f'npm did not resolve {package} to {version}'
    for path, e in lock['packages'].items():
        if path == '':
            continue
        name = str(path).rpartition('node_modules/')[2] or str(path)
        if not isinstance(e, dict) or not str(path).startswith('node_modules/'):
            return f'the dependency {name[:120]} is not a package of the npm registry: refused'
        if e.get('link'):
            return f'the dependency {name[:120]} is a link to a folder, not a package of the npm registry: refused'
        if e.get('inBundle') is True and 'resolved' not in e:
            continue  # (bundled: inside the file of the package that bundles it, which is checked)
        r = e.get('resolved')
        try:
            u = urlsplit(r) if isinstance(r, str) else None
        except ValueError:
            u = None
        if not u or u.scheme != 'https' or u.netloc != 'registry.npmjs.org' or not u.path.endswith('.tgz') or u.query or u.fragment:
            return f"the dependency {name[:120]} would come from {str(r)[:200] if r else 'somewhere other than the npm registry'}, not the npm registry: refused"
        if not isinstance(e.get('integrity'), str) or not e['integrity'].startswith('sha512-'):
            return f'the dependency {name[:120]} has no hash to check it by: refused'
    return ''


def _metadata_ok(venv: Path, spec: dict) -> bool:
    """The environment's own record of the package: npm's package.json, PyPI's dist-info, say it is that package at that version"""
    if spec['type'] == 'npm':
        try:
            meta = json.loads((venv / 'node_modules' / spec['package'] / 'package.json').read_text())
        except (OSError, ValueError):
            return False
        return isinstance(meta, dict) and meta.get('name') == spec['package'] and meta.get('version') == spec['version']
    want = re.sub(r'[-_.]+', '_', spec['package']).lower()
    for info in venv.glob('lib/python*/site-packages/*.dist-info'):
        n, _, v = info.name[:-len('.dist-info')].partition('-')
        if re.sub(r'[-_.]+', '_', n).lower() == want:
            return v == spec['version']
    return False


def resolved(venv: Path, spec: dict) -> list[dict]:
    """What's installed: [{name, version, hash}], each package of the environment. npm: the lock's sha512 of its file (which npm checked
    as it installed); PyPI: the sha256 of the wheel's RECORD (which holds the hash of each of its files)"""
    out = []
    if spec['type'] == 'npm':
        with contextlib.suppress(OSError, ValueError, AttributeError):
            for path, e in json.loads((venv / 'package-lock.json').read_text()).get('packages', {}).items():
                if path and isinstance(e, dict):
                    out.append({'name': path.rpartition('node_modules/')[2], 'version': str(e.get('version') or ''), 'hash': str(e.get('integrity') or ('bundled' if e.get('inBundle') else ''))})
    else:
        for info in venv.glob('lib/python*/site-packages/*.dist-info'):
            n, _, v = info.name[:-len('.dist-info')].partition('-')
            with contextlib.suppress(OSError):
                out.append({'name': n, 'version': v, 'hash': 'sha256-' + hashlib.sha256((info / 'RECORD').read_bytes()).hexdigest()})
    return sorted(out, key=lambda x: (x['name'].lower(), x['version']))[:2000]


def digest(listed: list[dict]) -> str:
    return hashlib.sha256(json.dumps(listed, sort_keys=True).encode()).hexdigest()


# ---------- one install of an environment at a time; and an account's ----------
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
_accounts: dict = defaultdict(threading.Lock)  # (an account's installs, one at a time: never both of the sandbox's places)
_looks: dict = defaultdict(deque)
_guard = threading.Lock()


@contextlib.contextmanager
def _held(home: Path):
    """The environment's own lock: this server's threads (a lock), and any other process of it (a file lock beside it)"""
    with _guard:
        lock = _locks[str(home)]
    with lock:
        home.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(home.parent / f'{home.name}.lock', 'a') as f:
            if fcntl:
                fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl:
                    fcntl.flock(f, fcntl.LOCK_UN)


def looked(uid) -> None:
    """An account's look at a program, counted: refused past MOST_LOOKS an hour"""
    with _guard:
        q, now = _looks[uid], time.monotonic()
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= MOST_LOOKS:
            raise _error('busy', f'at most {MOST_LOOKS} looks at programs an hour: try again later')
        q.append(now)


def saved(db, box) -> set:
    """The environments (their folders) the saved servers of every account use"""
    out = set()
    if db is None or not db.one("select 1 x from sqlite_master where type = 'table' and name = 'askcat_mcp_servers'"):
        return out
    for r in db.q('select stdio from askcat_mcp_servers where stdio is not null'):
        with contextlib.suppress(ValueError, KeyError, TypeError):
            st = json.loads(r['stdio'])
            out.add(str(_home(box, st)))
    return out


def _record(venv: Path) -> dict:
    try:
        got = json.loads((venv / 'askcat-ready').read_text())
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _used(home: Path):
    with contextlib.suppress(OSError):
        (home / 'used').write_text(str(time.time()))


def _loose_of(box, uid, kept: set) -> int:
    n = 0
    for kind in TYPES:
        at = box.folder / 'mcp' / kind
        if not at.is_dir():
            continue
        for home in at.iterdir():
            if home.is_dir() and re.fullmatch(r'[0-9a-f]{32}', home.name) and str(home) not in kept:
                if any(_record(v).get('by') == uid for v in home.iterdir() if v.is_dir() and not v.name.startswith('.')):
                    n += 1
    return n


def install(box, spec: dict, limits: sandbox.Limits, uid=None, db=None) -> tuple[str, list[dict]]:
    """The package put in its own environment (once: kept for the next), and (the command it's run with, what's installed). Blocks: on a thread"""
    usable(box)
    home, venv = _home(box, spec), place(box, spec)
    with _held(home):
        rec = _record(venv)
        if rec:
            if {k: rec.get(k) for k in ('type', 'package', 'version')} == spec and _metadata_ok(venv, spec) and (cmd := command_of(venv, spec)) and rec.get('command') == cmd:
                _used(home)
                return cmd, rec.get('resolved') or resolved(venv, spec)
            shutil.rmtree(venv, ignore_errors=True)  # (not what it says it is: made again)
    with _guard:
        mine = _accounts[uid]
    with mine:
        with _held(home):
            rec = _record(venv)
            if rec and {k: rec.get(k) for k in ('type', 'package', 'version')} == spec and (cmd := command_of(venv, spec)):
                _used(home)
                return cmd, rec.get('resolved') or resolved(venv, spec)
            if uid is not None and db is not None and _loose_of(box, uid, saved(db, box)) >= MOST_LOOSE:
                raise _error('busy', f'You have looked at {MOST_LOOSE} programs that no MCP server of yours uses: add one of them, or wait {LOOSE_DAYS} days, when they are cleared away.')
            tmp = home / f'.new-{secrets.token_hex(6)}'
            shutil.rmtree(venv, ignore_errors=True)
            try:
                if spec['type'] == 'npm':
                    if not node():
                        raise _error('bad', 'npm packages need Node.js (/usr/bin/node and npm) on the server, which it has not')
                    out = box.install_npm(f"{spec['package']}@{spec['version']}", tmp, limits, check=lambda f: check_lock(_lock_of(f), spec['package'], spec['version']))
                else:
                    out = box.install([f"{spec['package']}=={spec['version']}"], tmp, limits, links=_links())
                if out.why == 'refused':
                    raise _error('bad', f'It was not installed: {out.text}')
                if out.code != 0 or out.why:
                    said = ' '.join(out.text.split())[-300:]
                    raise _error('failed', 'It could not be installed' + (' (more than the packages may take)' if out.why == 'room' else '') + (f': {said}' if said else '.'))
                if not _metadata_ok(tmp, spec):
                    raise _error('failed', f"What was installed does not say it is {spec['package']} {spec['version']}.")
                cmd = command_of(tmp, spec)
                if not cmd:
                    raise _error('failed', 'The package has no program to run as an MCP server (none named as the package, and not just one).')
                listed = resolved(tmp, spec)
                (tmp / 'askcat-ready').write_text(json.dumps({**spec, 'command': cmd, 'at': time.time(), 'by': uid, 'resolved': listed, 'digest': digest(listed)}))
                os.rename(tmp, venv)  # (whole, or not there at all)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            _used(home)
            return cmd, listed


def _lock_of(folder: Path):
    try:
        return json.loads((folder / 'package-lock.json').read_text())
    except (OSError, ValueError):
        return None


def tidy(box, db, now: float | None = None) -> int:
    """Environments no saved server uses, unused for LOOSE_DAYS, deleted; and those of the older layout (named by the package). How many"""
    now, kept, n = now or time.time(), saved(db, box), 0
    for kind in TYPES:
        at = box.folder / 'mcp' / kind
        if not at.is_dir():
            continue
        for home in list(at.iterdir()):
            if not home.is_dir():
                continue
            if not re.fullmatch(r'[0-9a-f]{32}', home.name):
                shutil.rmtree(home, ignore_errors=True)  # (made before environments were named by a hash: never used again)
                n += 1
                continue
            if str(home) in kept:
                continue
            try:
                last = float((home / 'used').read_text())
            except (OSError, ValueError):
                last = home.stat().st_mtime
            if now - last > LOOSE_DAYS * 86400:
                with _held(home):
                    shutil.rmtree(home, ignore_errors=True)
                with contextlib.suppress(OSError):
                    (home.parent / f'{home.name}.lock').unlink()
                n += 1
    return n


# ---------- programs running at once ----------
_running: dict = defaultdict(int)


def _take(uid) -> bool:
    with _guard:
        if sum(_running.values()) >= MOST_RUNNING or _running[uid] >= MOST_EACH:
            return False
        _running[uid] += 1
        return True


def _give(uid):
    with _guard:
        _running[uid] -= 1
        if _running[uid] <= 0:
            _running.pop(uid, None)


class Proc:
    """The server's program, running in the sandbox for one answer: MCP over its stdin and stdout (a JSON message a line). Its tools
    are asked as an HTTP server's are (mcpout.Conn's `tools`, `call`)"""

    def __init__(self, box, spec: dict, command: str, env: dict, limits: sandbox.Limits, net: bool, seconds: float, uid=None, digest_: str | None = None, db=None):
        # (`net`: kept for the callers, never given: no program has the network in this release (net_for))
        self.box, self.spec, self.command, self.env, self.limits, self.net, self.seconds = box, spec, command, dict(env), limits, False, seconds
        self.uid, self.digest, self.db = uid, digest_, db
        self.p = None
        self.n = 0
        self.said: dict = {}
        self.lock = asyncio.Lock()
        self.slot = False

    def _argv(self, filter_fd: int, args_fd: int) -> list[str]:
        """bubblewrap's command line: the environment (its keys among it) is not on it, but read by bubblewrap from `args_fd` (--args)"""
        venv = str(place(self.box, self.spec))
        b = self.box
        argv = [*b._scope(self.limits, LONGEST), *b._walls(filter_fd, self.limits, venv, net=False), '--remount-ro', '/dev', '--remount-ro', '/', '--chdir', '/tmp', '--args', str(args_fd)]
        program = f'/venv/bin/{self.command}' if self.spec['type'] == 'pypi' else f'/venv/node_modules/.bin/{self.command}'
        return [*argv, '--', program]

    def _env_args(self) -> bytes:
        out = []
        for k, v in {**self.box.ENV, 'NO_COLOR': '1', **self.env}.items():
            out += ['--setenv', k, v]
        return b''.join(x.encode() + b'\0' for x in out)

    async def start(self):
        from .mcpout import PROTOCOL, _version
        usable(self.box)
        cmd, listed = await asyncio.to_thread(install, self.box, self.spec, self.limits, self.uid, self.db)  # (there already, as a rule: made again if it was cleared away)
        if self.digest and digest(listed) != self.digest:
            raise _error('changed', 'What this program installs is not what it was when it was added: look at it again in Settings (MCP servers) before using it.')
        if cmd != self.command:
            raise _error('changed', 'This program is not run as it was when it was added: look at it again in Settings (MCP servers).')
        end = time.monotonic() + SLOT_WAIT
        while not _take(self.uid):
            if time.monotonic() > end:
                raise _error('busy', 'Too many MCP servers that are programs are running now: try again when an answer has finished.')
            await asyncio.sleep(0.2)
        self.slot = True
        try:
            fd = self.box._fd(sandbox.seccomp(), 'filter')
            args = self.box._fd(self._env_args(), 'args')
            try:
                self.p = await asyncio.create_subprocess_exec(*self._argv(fd, args), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                                              env=self.box._env(), cwd='/', pass_fds=[fd, args], start_new_session=True, limit=MOST_LINE)
            finally:
                os.close(fd)
                os.close(args)
        except BaseException:
            self._let_go()
            raise
        got = await self.rpc('initialize', {'protocolVersion': PROTOCOL, 'capabilities': {}, 'clientInfo': {'name': 'askcat', 'title': 'askcat', 'version': _version()}})
        if not isinstance(got, dict):
            raise _error('failed', 'The server did not begin a session.')
        self.said = got
        await self._send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        return self

    def _let_go(self):
        if self.slot:
            self.slot = False
            _give(self.uid)

    async def _send(self, msg: dict):
        if not self.p or self.p.returncode is not None:
            raise _error('failed', 'The server\'s program has ended.')
        self.p.stdin.write(json.dumps(msg, ensure_ascii=False).encode() + b'\n')
        await self.p.stdin.drain()

    async def rpc(self, method: str, params: dict):
        from .mcpout import _result
        async with self.lock:
            self.n += 1
            want = self.n
            try:
                await self._send({'jsonrpc': '2.0', 'id': want, 'method': method, 'params': params})

                async def answer():
                    while True:
                        try:
                            line = await self.p.stdout.readline()
                        except (ValueError, asyncio.LimitOverrunError):
                            raise _error('too-big', 'The server gave more than askcat takes.') from None
                        if not line:
                            raise _error('failed', 'The server\'s program ended without an answer.')
                        try:
                            m = json.loads(line)
                        except ValueError:
                            continue  # (a line of its own words: not MCP's)
                        if not isinstance(m, dict):
                            continue
                        if m.get('id') == want and ('result' in m or 'error' in m):
                            return _result(m)
                        if 'method' in m and 'id' in m:  # (it asks something of askcat: ping answered, the rest told no)
                            await self._send({'jsonrpc': '2.0', 'id': m['id'], **({'result': {}} if m.get('method') == 'ping' else {'error': {'code': -32601, 'message': 'askcat does not do this'}})})
                return await asyncio.wait_for(answer(), self.seconds)
            except asyncio.TimeoutError:
                raise _error('timeout', 'The server took too long.') from None
            except (BrokenPipeError, ConnectionResetError):
                raise _error('failed', 'The server\'s program has ended.') from None

    async def tools(self) -> list[dict]:
        from .mcpout import Conn
        return await Conn.tools(self)

    async def call(self, name: str, args: dict) -> dict:
        from .mcpout import Conn
        return await Conn.call(self, name, args)

    async def close(self):
        p = self.p
        try:
            if not p or p.returncode is not None:
                return
            if self.box.scoped and (at := sandbox._cgroup(p.pid)):
                with contextlib.suppress(OSError):
                    (at / 'cgroup.kill').write_text('1')
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            with contextlib.suppress(ProcessLookupError):
                p.kill()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(p.wait(), 5.0)
        finally:
            self._let_go()


class Procs:
    """The programs of one answer's stdio servers: each started at its tools' first call, all ended as the answer ends"""

    def __init__(self):
        self.on: dict = {}
        self.lock = asyncio.Lock()

    async def of(self, name: str, make) -> Proc:
        async with self.lock:
            if name not in self.on:
                p = make()
                self.on[name] = p
                await p.start()
            return self.on[name]

    async def close(self):
        ps, self.on = list(self.on.values()), {}
        for p in ps:
            await p.close()


async def look(box, spec: dict, env: dict, limits: sandbox.Limits, net: bool, seconds: float, uid=None, db=None) -> tuple[str, dict, list, list]:
    """Installed (if it isn't), started once, its tools listed, ended: (the command, what it said of itself, its tools, what's installed)"""
    usable(box)
    looked(uid)
    cmd, listed = await asyncio.to_thread(install, box, spec, limits, uid, db)
    p = Proc(box, spec, cmd, env, replace(limits), False, seconds, uid, None, db)
    try:
        await asyncio.wait_for(p.start(), seconds * 2)
        return cmd, p.said, await asyncio.wait_for(p.tools(), seconds * 2), listed
    except asyncio.TimeoutError:
        raise _error('timeout', 'The server took too long.') from None
    finally:
        await p.close()
