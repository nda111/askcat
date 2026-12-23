"""Outside MCP servers that are programs (stdio), run only in askcat's sandbox (sandbox.py), as a workspace's commands are (task 43, the
user's answer 1). The admin turns them on (Server settings; off by default). Only a package of a registry, with its version pinned:
- PyPI (installed with uv, ready-made wheels only, as a chat's packages are: nothing of theirs runs while the network is on), or
- npm (only where the server has Node.js in /usr/bin: the sandbox has the system's programs and no others; installed with scripts off).
The package, its version and the command it's run with are shown before the server is added (mcpout.look, `stdio`).

Run: one process for each answer that uses the server's tools, started at its first call and ended as the answer ends (`Procs.close`);
in the sandbox's walls: the system's programs and the package's own environment, read-only; none of the server's files; a /tmp of its
own in memory; the workspace's limits (memory, processor, processes); and no network, unless the admin lets that package have it
(Server settings, by its name). Its keys, if it needs any, are environment variables kept as an HTTP server's headers are (sealed,
wrapped for each browser or token), given to the process only.

The environments are kept by package and version (`place`), the same for every account that adds it, and never written to once made."""
import asyncio
import contextlib
import json
import os
import re
import shutil
import signal
import time
from dataclasses import replace
from pathlib import Path

from . import sandbox

SETTING = 'askcat_mcp_stdio'          # (the server's: 'on' lets accounts add them; anything else, off)
NET = 'askcat_mcp_stdio_net'          # (the server's: JSON, the packages ("pypi:name", "npm:name") the admin lets reach the network)
TYPES = ('pypi', 'npm')
PYPI_NAME = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,78}[A-Za-z0-9])?$')
NPM_NAME = re.compile(r'^(?:@[a-z0-9][a-z0-9._-]{0,60}/)?[a-z0-9][a-z0-9._-]{0,100}$')
PYPI_PIN = re.compile(r'^[0-9]+(?:\.[0-9]+){0,5}(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?$')
NPM_PIN = re.compile(r'^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]{1,40})?$')
ENV_NAME = re.compile(r'^[A-Z][A-Z0-9_]{0,63}$')
NOT_ENV = {'PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'USER', 'VIRTUAL_ENV', 'PYTHONPATH', 'PYTHONHOME', 'LD_PRELOAD', 'LD_LIBRARY_PATH', 'NODE_OPTIONS', 'NODE_PATH'}
LONGEST = 30 * 60      # (seconds a process may live: an answer's longest)
MOST_LINE = 2 * 1024 * 1024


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
    return key(spec) in nets(db)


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


def place(box, spec: dict) -> Path:
    name = re.sub(r'[^A-Za-z0-9._-]', '_', spec['package'])
    return box.folder / 'mcp' / spec['type'] / f"{name}-{spec['version']}" / (sandbox.python_version() if spec['type'] == 'pypi' else 'node')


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


def install(box, spec: dict, limits: sandbox.Limits) -> str:
    """The package put in its own environment (once: kept for the next), and the command it's run with. Blocks: on a thread"""
    venv = place(box, spec)
    if (venv / 'askcat-ready').is_file() and (cmd := command_of(venv, spec)):
        return cmd
    if not box.state.get('ok'):
        raise _error('bad', 'there is no sandbox on this server, so no MCP server can be run here')
    shutil.rmtree(venv, ignore_errors=True)
    venv.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if spec['type'] == 'npm':
        if not node():
            raise _error('bad', 'npm packages need Node.js (/usr/bin/node and npm) on the server, which it has not')
        out = box.install_npm(f"{spec['package']}@{spec['version']}", venv, limits)
    else:
        out = box.install([f"{spec['package']}=={spec['version']}"], venv, limits, links=_links())
    if out.code != 0 or out.why:
        shutil.rmtree(venv, ignore_errors=True)
        said = ' '.join(out.text.split())[-300:]
        raise _error('failed', 'It could not be installed' + (' (more than the packages may take)' if out.why == 'room' else '') + (f': {said}' if said else '.'))
    cmd = command_of(venv, spec)
    if not cmd:
        shutil.rmtree(venv, ignore_errors=True)
        raise _error('failed', 'The package has no program to run as an MCP server (none named as the package, and not just one).')
    (venv / 'askcat-ready').write_text(json.dumps({**spec, 'command': cmd, 'at': time.time()}))
    return cmd


class Proc:
    """The server's program, running in the sandbox for one answer: MCP over its stdin and stdout (a JSON message a line). Its tools
    are asked as an HTTP server's are (mcpout.Conn's `tools`, `call`)"""

    def __init__(self, box, spec: dict, command: str, env: dict, limits: sandbox.Limits, net: bool, seconds: float):
        self.box, self.spec, self.command, self.env, self.limits, self.net, self.seconds = box, spec, command, dict(env), limits, net, seconds
        self.p = None
        self.n = 0
        self.said: dict = {}
        self.lock = asyncio.Lock()

    def _argv(self, filter_fd: int) -> list[str]:
        venv = str(place(self.box, self.spec))
        b = self.box
        argv = [*b._scope(self.limits, LONGEST), *b._walls(filter_fd, self.limits, venv, net=self.net), '--remount-ro', '/dev', '--remount-ro', '/', '--chdir', '/tmp']
        for k, v in {**b.ENV, 'NO_COLOR': '1', **self.env}.items():
            argv += ['--setenv', k, v]
        program = f'/venv/bin/{self.command}' if self.spec['type'] == 'pypi' else f'/venv/node_modules/.bin/{self.command}'
        return [*argv, '--', program]

    async def start(self):
        from .mcpout import PROTOCOL, _version
        fd = self.box._fd(sandbox.seccomp(), 'filter')
        try:
            self.p = await asyncio.create_subprocess_exec(*self._argv(fd), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                                          env=self.box._env(), cwd='/', pass_fds=[fd], start_new_session=True, limit=MOST_LINE)
        finally:
            os.close(fd)
        got = await self.rpc('initialize', {'protocolVersion': PROTOCOL, 'capabilities': {}, 'clientInfo': {'name': 'askcat', 'title': 'askcat', 'version': _version()}})
        if not isinstance(got, dict):
            raise _error('failed', 'The server did not begin a session.')
        self.said = got
        await self._send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        return self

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


async def look(box, spec: dict, env: dict, limits: sandbox.Limits, net: bool, seconds: float) -> tuple[str, dict, list]:
    """Installed (if it isn't), started once, its tools listed, ended: (the command, what it said of itself, its tools)"""
    cmd = await asyncio.to_thread(install, box, spec, limits)
    p = Proc(box, spec, cmd, env, replace(limits), net, seconds)
    try:
        await asyncio.wait_for(p.start(), seconds * 2)
        return cmd, p.said, await asyncio.wait_for(p.tools(), seconds * 2)
    except asyncio.TimeoutError:
        raise _error('timeout', 'The server took too long.') from None
    finally:
        await p.close()
