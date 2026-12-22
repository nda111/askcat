"""SearXNG, set up and run by askcat itself, for servers whose admin turns web search on and has none of their own (`[askcat] search_url`: then nothing here
is used, installed or run).

Not a dependency of askcat's: it names exact versions of what it needs, which would clash with the server's, and a fault in it mustn't be the server's. So it's a
program apart (searx_run.py), in a folder of its own in the server's data, with its own packages and none of the server's keys, settings or surroundings.

- What's installed is said to the byte by searxng.json (made by tools/searxng_lock.py): one commit of SearXNG, the one this askcat was tried with, and its packages as PyPI's
  ready-made wheels. Each is checked against its SHA-256 before anything in it is looked at, then unpacked by askcat: no pip, no compiler, and nothing from them run
  while installing. Into a new folder, that's put to use only once the program in it has answered; the one before stays till then.
- It runs as a child of the server: ends with it (searx_run.py), is started again if it ends by itself, after longer and longer.
- Nothing is downloaded, nor run, till an admin asks."""
import asyncio
import atexit
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from pathlib import Path, PurePosixPath

import httpx

from . import net

LOCK = json.loads(Path(__file__).with_name('searxng.json').read_text())
RUN = Path(__file__).with_name('searx_run.py')
NAME = 'askcat-searxng'
MOST, ROOM = 500_000_000, 400_000_000   # (bytes unpacked, at most; free on the disk, at least)
WAITS = (1, 2, 5, 15, 60, 300)          # (seconds before it's started again, longer each time it ends soon)
START = 60.0                            # (seconds it may take to answer)
# (the engines that answered when this was made, and others an admin may try. SearXNG's own names)
# (Wikipedia's engine won't register without a contact address: askcat's public page, never anyone's own)
CONTACT = 'https://github.com/nda111/askcat'
ENGINES = {'google cse': True, 'bing': True, 'naver': True, 'duckduckgo': True, 'wikipedia': True, 'qwant': False, 'yahoo': False, 'mojeek': False, 'brave': False, 'startpage': False}


class SetupError(Exception):
    """Why it can't be installed, in words for the admin; and `say`: the same by a code, and what's named in it, for the page to say in the admin's language"""

    def __init__(self, text: str, code: str = 'archive', **named):
        super().__init__(text)
        self.say = {'code': code, **{k: str(v) for k, v in named.items()}}


# ---------- what there is to install ----------
def wheels(lock: dict = LOCK) -> list[dict]:
    """The wheel of each package for this computer and this Python"""
    from packaging.markers import Marker
    from packaging.tags import sys_tags
    from packaging.utils import parse_wheel_filename
    rank, out, missing = {t: i for i, t in enumerate(sys_tags())}, [], []
    for p in lock['packages']:
        if p.get('marker') and not Marker(p['marker']).evaluate():
            continue
        fits = [(min(rank[t] for t in tags if t in rank), w) for w in p['wheels'] if (tags := parse_wheel_filename(w['url'].rsplit('/', 1)[-1])[3]) & rank.keys()]
        if fits:
            out.append({**min(fits, key=lambda x: x[0])[1], 'name': p['name'], 'version': p['version']})
        else:
            missing.append(p['name'])
    if missing:
        raise SetupError(f"SearXNG has no ready-made {', '.join(missing[:3])} for this computer (Python {sys.version_info[0]}.{sys.version_info[1]}, {sys.platform}): run SearXNG yourself, and give its address as search_url",
                         'computer', names=', '.join(missing[:3]), python=f'{sys.version_info[0]}.{sys.version_info[1]}', system=sys.platform)
    return out


def unfit(folder: Path) -> SetupError | None:
    """Why it can't be kept in that folder, known before anything is downloaded (a container's volume: someone's own folder mounted, or one nothing may be run from)"""
    at = Path(folder)
    while not at.exists() and at != at.parent:
        at = at.parent
    if not os.access(at, os.W_OK | os.X_OK):
        return SetupError(f"askcat can't write in the server's data folder ({at}), so SearXNG can't be installed there: let the server's user write in it, or run SearXNG yourself and give its address as search_url", 'unwritable', folder=at)
    if hasattr(os, 'statvfs') and os.statvfs(at).f_flag & getattr(os, 'ST_NOEXEC', 0):
        return SetupError(f"nothing may be run from the server's data folder ({at} is mounted noexec), so SearXNG can't run there: run it yourself, and give its address as search_url", 'noexec', folder=at)
    return None


def plan(lock: dict = LOCK, folder: Path | None = None) -> dict:
    """What turning it on downloads, for the admin to see first; `why`: it can't be, here"""
    out = {'commit': lock['commit'][:7], 'date': lock['date'], 'license': lock['license'], 'source': lock['source'], 'why': None, 'say': None}
    why = None
    try:
        ws = wheels(lock)
        out.update(size=lock['archive']['size'] + sum(w['size'] for w in ws), packages=len(ws), hosts=sorted({httpx.URL(x).host for x in [lock['archive']['url'], *(w['url'] for w in ws)]}))
    except SetupError as e:
        out.update(size=0, packages=0, hosts=[])
        why = e
    if folder is not None:
        why = why or unfit(folder)
    if why:
        out.update(why=str(why), say=why.say)
    return out


def _put(dest: Path, name: str, data: bytes, left: list[int]):
    """A file of an archive, in its place under `dest`: nowhere else, whatever its name says"""
    p = PurePosixPath(name)
    if p.is_absolute() or not p.parts or any(x in ('..', '') or re.search(r'[\\:\x00]', x) for x in p.parts):
        raise SetupError(f'an archive has a file out of its place: {name[:80]!r}')
    left[0] -= len(data)
    if left[0] < 0:
        raise SetupError('an archive is bigger than it should be')
    to = dest.joinpath(*p.parts)
    to.parent.mkdir(parents=True, exist_ok=True)
    with open(to, 'xb') as f:
        f.write(data)


def unpack_wheel(data: bytes, dest: Path, left: list[int]):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > left[0]:
            raise SetupError('an archive is bigger than it should be')
        for i in z.infolist():
            if i.is_dir():
                continue
            if stat.S_ISLNK(i.external_attr >> 16):
                raise SetupError('an archive has a link in it')
            name = i.filename
            # (name-1.0.data/purelib/x, platlib/x: where the rest goes; its scripts and headers aren't wanted)
            if m := re.match(r'[^/]+\.data/([^/]+)/(.+)$', name):
                if m.group(1) not in ('purelib', 'platlib'):
                    continue
                name = m.group(2)
            _put(dest, name, z.read(i), left)


def tree_files(data: bytes, most: int) -> dict[str, bytes]:
    """What SearXNG runs from, out of its archive: searx/… and its licence. Read into memory, nothing written"""
    out = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode='r|gz') as t:
        for m in t:
            name = m.name.split('/', 1)[-1]
            if not (name.startswith('searx/') or name == 'LICENSE') or m.isdir():
                continue
            if not m.isreg():
                raise SetupError('an archive has a link in it')
            most -= m.size
            if most < 0:
                raise SetupError('an archive is bigger than it should be')
            out[name] = t.extractfile(m).read()
    return out


def tree_hash(files: dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for name in sorted(files):
        h.update(f'{name}\0{hashlib.sha256(files[name]).hexdigest()}\n'.encode())
    return h.hexdigest()


# ---------- its folder ----------
def _write(path: Path, text: str):
    """A file only the server's own user reads, whole or not at all"""
    new = path.with_name(f'{path.name}.{secrets.token_hex(4)}')
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as f:
        f.write(text)
    os.replace(new, path)


def _tag() -> str:
    return f'{sys.implementation.cache_tag}-{sys.platform}'


class Searx:
    def __init__(self, folder: Path, lock: dict = LOCK):
        self.folder, self.lock = Path(folder), lock
        self.job: dict | None = None       # (an install: state, what, done, total, error)
        self.task: asyncio.Task | None = None
        self.child: subprocess.Popen | None = None
        self.thread: threading.Thread | None = None
        self.asleep = threading.Event()
        self.wanted, self.state, self.port, self.why = False, 'off', 0, ''
        self.say: dict | None = None       # (`why`, by a code, as SetupError's)
        self.guard = threading.RLock()

    # ---------- what's there ----------
    def about(self) -> dict:
        try:
            x = json.loads((self.folder / 'state.json').read_text())
            return x if isinstance(x, dict) else {}
        except (OSError, ValueError):
            return {}

    def keep(self, **now):
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        _write(self.folder / 'state.json', json.dumps({**self.about(), **now}))

    def program(self) -> Path | None:
        x = self.about()
        at = self.folder / str(x.get('program') or '')
        return at if re.fullmatch(r'v-[0-9a-f]{7}-[0-9a-f]{8}', str(x.get('program') or '')) and (at / 'src/searx/webapp.py').is_file() else None

    def fits(self) -> bool:
        """Made for the Python the server runs on now (a newer one needs its packages anew)"""
        return self.about().get('python') == _tag()

    def on(self) -> bool:
        return bool(self.about().get('on')) and self.program() is not None and self.fits()

    def engines(self) -> dict[str, bool]:
        said = self.about().get('engines')
        return {k: bool(said.get(k, v)) if isinstance(said, dict) else v for k, v in ENGINES.items()}

    def settings(self):
        """What SearXNG is told (its YAML takes JSON): this computer only, JSON, the engines that are on, a secret of its own"""
        at, chosen = self.folder / 'settings.yml', [k for k, v in self.engines().items() if v]
        try:
            secret = json.loads(at.read_text())['server']['secret_key']
        except (OSError, ValueError, KeyError, TypeError):
            secret = secrets.token_hex(32)
        _write(at, json.dumps({'use_default_settings': {'engines': {'keep_only': chosen}}, 'general': {'instance_name': 'askcat', 'enable_metrics': False, 'contact_url': CONTACT}, 'search': {'formats': ['html', 'json'], 'autocomplete': '', 'safe_search': 1},
                               'server': {'bind_address': '127.0.0.1', 'port': 8888, 'secret_key': secret, 'limiter': False, 'image_proxy': False, 'public_instance': False}, 'engines': [{'name': k, 'disabled': False} for k in chosen]}))

    # ---------- running ----------
    def _spawn(self, program: Path, state: Path) -> subprocess.Popen:
        (state / 'tmp').mkdir(parents=True, exist_ok=True, mode=0o700)
        (state / 'address').unlink(missing_ok=True) if state != self.folder else None
        log = os.open(state / 'log', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            return subprocess.Popen([sys.executable, '-I', '-S', str(RUN), str(program), str(state)], stdin=subprocess.PIPE, stdout=log, stderr=log, cwd=str(state), close_fds=True, start_new_session=True,
                                    env={'SEARXNG_SETTINGS_PATH': str(self.folder / 'settings.yml'), 'SEARXNG_DISABLE_ETC_SETTINGS': '1', 'TMPDIR': str(state / 'tmp'), 'TEMP': str(state / 'tmp'), 'TMP': str(state / 'tmp'),
                                         'HOME': str(state), 'LANG': 'C.UTF-8', 'PATH': os.defpath, **net.SYSTEM})
        finally:
            os.close(log)

    @staticmethod
    def _answers(state: Path) -> int:
        """The port it answers at (0: it doesn't)"""
        try:
            port = int(json.loads((state / 'address').read_text())['port'])
            with httpx.Client(trust_env=False, timeout=3.0) as c:
                return port if 0 < port < 65536 and c.get(f'http://127.0.0.1:{port}/healthz').status_code == 200 else 0
        except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError):
            return 0

    @staticmethod
    def _end(child: subprocess.Popen | None):
        if child is None:
            return
        try:
            child.stdin.close()  # (its sign to end)
        except OSError:
            pass
        try:
            child.wait(3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(5)

    def start(self):
        """Run, and kept running, from now on (installed and on, else nothing)"""
        with self.guard:
            if not self.on() or (self.thread and self.thread.is_alive() and self.wanted):
                return
            self.wanted, self.state, self.port, self.why = True, 'starting', 0, ''
            self.asleep = threading.Event()
            self.thread = threading.Thread(target=self._keep_running, args=(self.asleep,), daemon=True, name='askcat-searxng')
            self.thread.start()

    def stop(self):
        with self.guard:
            self.wanted = False
            self.asleep.set()
            child, self.child, thread = self.child, None, self.thread
            self.state, self.port = 'off', 0
        self._end(child)
        if thread and thread is not threading.current_thread():
            thread.join(10)

    def restart(self):
        self.stop()
        self.start()

    def _keep_running(self, asleep: threading.Event):
        soon = 0
        while not asleep.is_set():
            program = self.program()
            if not program:
                break
            began = time.monotonic()
            try:
                self.settings()
                child = self._spawn(program, self.folder)
            except OSError as e:
                child, self.why, self.say = None, f'{type(e).__name__}', {'code': 'nostart', 'kind': type(e).__name__}
            with self.guard:
                if asleep.is_set():
                    self._end(child)
                    return
                self.child = child
            # (till it answers; then till it ends. Another server's on this same folder: that one is used, and looked at now and then)
            while child and child.poll() is None and not asleep.is_set():
                if not self.port and time.monotonic() - began < START * 2:
                    if port := self._answers(self.folder):
                        with self.guard:
                            if not asleep.is_set():
                                self.state, self.port, self.why = 'on', port, ''
                    asleep.wait(0.25)
                elif not self.port:
                    self._end(child)
                else:
                    asleep.wait(1)
            if asleep.is_set():
                return
            from .searx_run import ANOTHER
            if child and child.returncode == ANOTHER:
                while not asleep.is_set() and (port := self._answers(self.folder)):
                    self.state, self.port = 'on', port
                    asleep.wait(10)
            lived, code = time.monotonic() - began, child.returncode if child else None
            with self.guard:
                if asleep.is_set():
                    return
                self.child, self.state, self.port = None, 'starting' if soon < 3 else 'failing', 0
                if not self.why:
                    self.why, self.say = (f'it ended by itself ({code})', {'code': 'ended', 'kind': str(code)}) if code is not None else ('it could not be started', {'code': 'nostart', 'kind': ''})
            soon = 0 if lived > 600 else soon + 1
            asleep.wait(WAITS[min(max(soon - 1, 0), len(WAITS) - 1)])

    async def address(self, wait: float = 8.0) -> str:
        """Where it answers; just starting: waited for, a little ('': it doesn't)"""
        until = time.monotonic() + wait
        while not self.port and self.wanted and time.monotonic() < until:
            await asyncio.sleep(0.1)
        return f'http://127.0.0.1:{self.port}' if self.port else ''

    # ---------- installing ----------
    def install(self):
        """Begun, and left to go on (`job` says how far); one at a time"""
        if self.task and not self.task.done():
            return
        self.job = {'state': 'going', 'what': 'download', 'done': 0, 'total': 0, 'error': None, 'say': None}
        self.task = asyncio.get_running_loop().create_task(self._install())

    def cancel(self):
        if self.task and not self.task.done():
            self.task.cancel('off')

    async def _install(self):
        job, new = self.job, None
        try:
            ws = wheels(self.lock)
            if why := unfit(self.folder):
                raise why
            job['total'] = self.lock['archive']['size'] + sum(w['size'] for w in ws)
            self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            if shutil.disk_usage(self.folder).free < ROOM:
                raise SetupError('there is too little room on the disk (400 MB are needed)', 'room', size=ROOM)
            new = self.folder / f"v-{self.lock['commit'][:7]}-{secrets.token_hex(4)}"
            new.mkdir(mode=0o700)
            left = [MOST]
            async with net.public_client() as c:
                data = await self._get(c, self.lock['archive'], job, check=False)
                files = await asyncio.to_thread(self._checked, data)
                await asyncio.to_thread(lambda: [_put(new / 'src', n, b, left) for n, b in files.items()])
                (new / 'src/searx/version_frozen.py').write_text(''.join(f'{k} = {v!r}\n' for k, v in (
                    ('VERSION_STRING', f"{self.lock['date'].replace('-', '.')}+{self.lock['commit'][:9]}"), ('VERSION_TAG', self.lock['date']), ('DOCKER_TAG', ''), ('GIT_URL', 'https://github.com/searxng/searxng'), ('GIT_BRANCH', self.lock['commit']))))
                for w in ws:
                    data = await self._get(c, w, job)
                    await asyncio.to_thread(unpack_wheel, data, new / 'lib', left)
            # (tried before it's put to use)
            job['what'] = 'try'
            if not (self.folder / 'settings.yml').exists():
                self.settings()
            await self._try(new)
            job['what'] = 'use'
            await asyncio.to_thread(self._use, new)
            job['state'] = 'done'
        except asyncio.CancelledError:
            job['state'] = 'cancelled'
        except SetupError as e:
            job.update(state='failed', error=str(e), say=e.say)
        except httpx.HTTPError:
            job.update(state='failed', error='the download stopped: the server could not reach github.com or pypi.org', say={'code': 'offline'})
        except (OSError, zipfile.BadZipFile, tarfile.TarError, EOFError, ValueError) as e:
            job.update(state='failed', error=f'it could not be installed ({type(e).__name__})', say={'code': 'other', 'kind': type(e).__name__})
        finally:
            if new and job['state'] != 'done':
                await asyncio.to_thread(shutil.rmtree, new, True)

    async def _get(self, client, what: dict, job: dict, check: bool = True) -> bytes:
        out = bytearray()
        async with client.stream('GET', what['url'], timeout=httpx.Timeout(30.0), headers={'User-Agent': 'askcat', 'Accept-Encoding': 'identity'}) as r:
            if r.status_code != 200:
                raise SetupError(f"{httpx.URL(what['url']).host} said {r.status_code}", 'refused', host=httpx.URL(what['url']).host, status=r.status_code)
            async for piece in r.aiter_raw():
                out += piece
                job['done'] += len(piece)
                if len(out) > what['size'] * (1 if check else 2):
                    raise SetupError('what came is not what was expected: nothing of it was used')
        if check and hashlib.sha256(out).hexdigest() != what['sha256']:
            raise SetupError('what came is not what was expected: nothing of it was used')
        return bytes(out)

    def _checked(self, data: bytes) -> dict[str, bytes]:
        """SearXNG's files, if they're the very ones (GitHub may pack them another way one day: then told by what's in it)"""
        files = None
        if hashlib.sha256(data).hexdigest() != self.lock['archive']['sha256']:
            files = tree_files(data, MOST)
            if tree_hash(files) != self.lock['archive']['tree']:
                raise SetupError('what came is not what was expected: nothing of it was used')
        return files or tree_files(data, MOST)

    async def _try(self, program: Path):
        state = program / 'try'
        child = await asyncio.to_thread(self._spawn, program, state)
        try:
            until = time.monotonic() + START
            while time.monotonic() < until:
                if child.poll() is not None:
                    raise SetupError('SearXNG was installed, but did not start', 'start')
                if await asyncio.to_thread(self._answers, state):
                    return
                await asyncio.sleep(0.2)
            raise SetupError('SearXNG was installed, but did not answer', 'answer')
        finally:
            await asyncio.shield(asyncio.to_thread(self._end, child))
            shutil.rmtree(state, ignore_errors=True)

    def _use(self, new: Path):
        self.stop()
        self.keep(program=new.name, python=_tag(), commit=self.lock['commit'], date=self.lock['date'], on=True)
        for old in self.folder.glob('v-*'):
            if old != new and old.is_dir() and not old.is_symlink():
                shutil.rmtree(old, ignore_errors=True)
        self.start()

    def turn(self, on: bool):
        self.keep(on=on)
        self.start() if on else self.stop()

    def choose(self, engines: dict[str, bool]):
        self.keep(engines={k: bool(v) for k, v in engines.items() if k in ENGINES})
        self.settings()
        if self.wanted:
            self.restart()

    def remove(self):
        self.cancel()
        self.stop()
        if self.folder.name == NAME and self.folder.is_dir() and not self.folder.is_symlink():
            shutil.rmtree(self.folder, ignore_errors=True)
        self.job = None


_ones: dict[str, Searx] = {}


def of(data_dir) -> Searx:
    """The one for a server's data folder"""
    at = str(Path(data_dir).absolute() / NAME)
    if at not in _ones:
        _ones[at] = Searx(Path(at))
        atexit.register(_ones[at].stop)
    return _ones[at]
