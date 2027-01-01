"""Running what a model wrote: in a sandbox (bubblewrap, on Linux), with limits. Anything in it is taken for hostile.

What a command has: the system's programs and the server's plain Python, read-only; its chat's packages, read-only; its own copy of the workspace's files, in memory, gone as it ends. What it hasn't:
a network (its own is empty: no localhost of the server's, no abstract sockets either), the home folder, the server's data or environment, other processes, the devices (a GPU if the admin says so).
Files go in and come out as names and bytes through a pipe, and no folder of the server's is ever shared with it to write in: so nothing it makes (a link, a device, a file swapped
at the right moment) is ever opened by the server. Every name that comes out is checked here (`good_path`).

Held to by the system (a cgroup, through the user's systemd): memory, with its files in it, processor, processes. By the kernel in any case: the time, the size of what it writes, its processes'
end (they're in a pid namespace whose first process ends with the command). Where there's no such systemd (`Box.state['limits'] == 'each'`), memory is held to for each process and watched for
all together, and the processor is only made to yield: said so to the admin.

Installing packages is the one time there's a network, and then nothing of theirs is run: uv alone, only ready-made wheels (building one from source runs its code), into the chat's environment by
way of the plain Python. (uv asks the Python it installs for about itself, and the environment's own would run the .pth files of packages there already, with the network on: tried, it does.)"""
import contextlib
import json
import os
import platform
import re
import secrets
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import gpu as GPU

MB = 1 << 20
SKIP = ('__pycache__', '.ipynb_checkpoints', '.venv', 'venv', 'node_modules', '.cache', '.git', '.pytest_cache', '.mypy_cache', '.ruff_cache')  # (not kept: made again by themselves, or thousands of files)
NPM_REGISTRY = 'https://registry.npmjs.org/'  # (npm's own, the one place npm packages come from: mcpbox.check_lock)
INDEX = 'https://pypi.org/simple'
GRACE = 40.0  # (seconds over a command's own for its files to go in and out)
PROFILE = 'profile bwrap /usr/bin/bwrap flags=(unconfined) { userns, }'


@dataclass(frozen=True)
class Limits:
    memory: int = 2048 * MB    # (all of it: the programs, and the files they write)
    cpus: float = 2
    seconds: int = 120
    procs: int = 256           # (threads too)
    files: int = 512 * MB      # (the workspace's, together)
    file: int = 200 * MB       # (the largest of them)
    count: int = 1000
    output: int = 200_000
    packages: int = 4096 * MB  # (a chat's packages)


@dataclass
class Out:
    """What came of a command. `files`: {path: where its new content is, or None: as it was}; None: not known (it was stopped, say): nothing of it is to be kept"""
    code: int | None = None
    why: str = ''              # ('time', 'memory', 'stopped', 'failed': with `text`; 'gpu': not run, with `gpu`)
    text: str = ''
    cut: bool = False
    ms: int = 0
    files: dict | None = None
    left: dict = field(default_factory=dict)  # (what isn't kept, and why: {'link': {n, some}})
    spool: Path | None = None  # (where those files are, till `done`)
    gpu: dict | None = None    # (why it wasn't run on the GPU: {why: 'busy', wait} | {why: 'room', free, floor, n} | {why: 'few', n, have} | {why: 'unknown'})
    on: list | None = None     # (the GPUs it ran on: [{index, name, free, total}])


class Stopped(Exception):
    pass


# ---------- names, words ----------
def hidden(text: str) -> bool:
    """Letters that can't be seen, or that turn the others around: a command with one isn't what it looks like"""
    return any(unicodedata.category(c) in ('Cf', 'Cc', 'Cs', 'Co', 'Zl', 'Zp') and c not in '\n\t' for c in text)


def good_path(path) -> str | None:
    """A file's place in the workspace, from its top; None: not one"""
    if not isinstance(path, str) or not path or len(path) > 1000 or '\\' in path or hidden(path) or '\n' in path or '\t' in path:
        return None
    parts = path.split('/')
    if len(parts) > 20 or any(not p or p in ('.', '..') or p != p.strip() or len(p.encode()) > 255 for p in parts):
        return None
    return path


SPEC = re.compile(r'^([A-Za-z0-9](?:[A-Za-z0-9._-]{0,78}[A-Za-z0-9])?)(\[[A-Za-z0-9._-]+(?:,[A-Za-z0-9._-]+)*\])?((?:==|>=|<=|~=|!=|<|>)[0-9][0-9A-Za-z.*+!]{0,40}(?:,(?:==|>=|<=|~=|!=|<|>)[0-9][0-9A-Za-z.*+!]{0,40}){0,3})?\Z')


def spec(text) -> str | None:
    """A package as it may be asked for: a name, with its extras and versions. Never an address, a file, or an option of uv's"""
    text = re.sub(r'\s+', '', text) if isinstance(text, str) else ''
    return text if SPEC.match(text) else None


# (what's typed before the names of packages, in every way it's done; never a package itself here)
_COMMAND = re.compile(r'^(?:[!%$]\s*)?(?:sudo\s+)?(?:(?:python|py)[\d.]*\s+-m\s+)?(?:(?:uv\s+)?pip[\d.]*\s+install|uv\s+(?:add|install)|(?:conda|mamba|poetry|pipenv)\s+(?:install|add))(?=\s|$)|^install(?=\s+\S)', re.I)
_NEVER = {'pip', 'pip3', 'install', 'add', 'uv', 'python', 'python3', 'py', 'sudo', 'conda', 'mamba', 'poetry', 'pipenv', 'package', 'packages', 'and'}
# (what a program imports is not always what its package is called, and the name itself may be a stranger's: the well-known ones)
IMPORTED = {'cv2': 'opencv-python-headless', 'sklearn': 'scikit-learn', 'skimage': 'scikit-image', 'pil': 'pillow', 'yaml': 'pyyaml', 'bs4': 'beautifulsoup4', 'dateutil': 'python-dateutil', 'docx': 'python-docx', 'pptx': 'python-pptx',
            'dotenv': 'python-dotenv', 'fitz': 'pymupdf', 'crypto': 'pycryptodome', 'serial': 'pyserial', 'jwt': 'pyjwt', 'openssl': 'pyopenssl', 'mpl-toolkits': 'matplotlib', 'pylab': 'matplotlib', 'googleapiclient': 'google-api-python-client'}
name_of = lambda spec_: re.sub(r'[-_.]+', '-', re.match(r'[A-Za-z0-9._-]*', spec_)[0]).lower()


# (so many use these that a name one letter off one of them is more likely a slip, or a trap, than meant)
POPULAR = ('numpy', 'pandas', 'matplotlib', 'scipy', 'scikit-learn', 'scikit-image', 'requests', 'httpx', 'pillow', 'pyyaml', 'beautifulsoup4', 'lxml', 'openpyxl', 'xlsxwriter', 'seaborn', 'plotly', 'bokeh', 'altair', 'sympy', 'statsmodels', 'networkx', 'torch', 'torchvision',
           'tensorflow', 'keras', 'transformers', 'opencv-python', 'opencv-python-headless', 'jinja2', 'markdown', 'tabulate', 'tqdm', 'rich', 'click', 'pydantic', 'sqlalchemy', 'polars', 'pyarrow', 'numba', 'cython', 'nltk', 'spacy', 'gensim', 'pymupdf', 'pypdf', 'reportlab', 'python-docx',
           'python-pptx', 'python-dateutil', 'pytest', 'hypothesis', 'fonttools', 'shapely', 'geopandas', 'xgboost', 'lightgbm', 'wordcloud', 'regex', 'pyparsing', 'cryptography', 'pycryptodome', 'attrs', 'colorama', 'psutil')


def like(name: str) -> str | None:
    """The well-known package this name is one letter off (one other, one more, one less, or two changed about); None: it's one itself, or like none"""
    if name in POPULAR:
        return None
    flat = name.replace('-', '')
    for p in POPULAR:
        q = p.replace('-', '')
        if len(q) < 5 or abs(len(flat) - len(q)) > 1:
            continue
        i = next((i for i, (a, b) in enumerate(zip(flat, q)) if a != b), min(len(flat), len(q)))
        if flat == q or flat[i + 1:] == q[i + 1:] or flat[i + 1:] == q[i:] or flat[i:] == q[i + 1:] or (flat[i:i + 2] == q[i:i + 2][::-1] and flat[i + 2:] == q[i + 2:]):
            return p
    return None


def own_module(name: str) -> bool:
    """It's part of Python: nothing to install, and a package of that name is somebody else's"""
    return name.replace('-', '_') in {m.lower() for m in sys.stdlib_module_names}


def packages(said) -> tuple[list[str], list[str]]:
    """What's asked to be installed, as a model says it: a list, names with spaces between, or the command one would type. (their names as PyPI has them, once each; the parts of Python among them, left out).
    ValueError, with a plain word why: anything but names"""
    if not isinstance(said, (str, list)) or not all(isinstance(x, str) for x in said):
        raise ValueError('give their names, such as "numpy matplotlib==3.10.0"')
    out, own = [], []
    for line in '\n'.join([said] if isinstance(said, str) else said).split('\n'):
        line = _COMMAND.sub(' ', line.strip())
        for word in re.split(r'\s+|,(?![<>=!~])', re.sub(r'\s*(==|>=|<=|~=|!=|<|>)\s*', r'\1', line)):
            word = word.strip('\'"`')
            if not word:
                continue
            if word.startswith('-'):
                raise ValueError(f'no options ("{word[:40]}"): names only')
            if '://' in word or word.startswith('git+') or '@' in word:
                raise ValueError(f'no addresses ("{word[:60]}"): only packages of PyPI, by their names')
            if '/' in word or '\\' in word or word.startswith('.') or re.search(r'\.(txt|whl|toml|cfg|py|gz|zip|tar|in|lock)$', word, re.I):
                raise ValueError(f'no files ("{word[:60]}"): give the names of the packages themselves')
            if name_of(word) in _NEVER:
                raise ValueError(f'"{word[:40]}" is not a package to install here')
            if not (good := spec(word)):
                raise ValueError(f'"{word[:40]}" is not the name of a package')
            name = name_of(good)
            if own_module(name):
                own.append(name)
                continue
            if name in IMPORTED:
                good = IMPORTED[name] + good[len(re.match(r'[A-Za-z0-9._-]*', good)[0]):]
            out.append(good)
    out, own = list(dict.fromkeys(out)), list(dict.fromkeys(own))
    if len(out) > 30:
        raise ValueError('too many at once')
    if not out and not own:
        raise ValueError('give their names, such as "numpy matplotlib==3.10.0"')
    return out, own


def plain(data: bytes) -> str:
    """What a program said, as it would stand on a page: no colours, a line written over itself as it was last"""
    text = re.sub(r'\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?|[@-Z\\-_])', '', data.decode('utf-8', 'replace')).replace('\r\n', '\n')
    text = '\n'.join(line.rstrip('\r').rsplit('\r', 1)[-1] for line in text.split('\n'))
    return ''.join(c for c in text if c in '\n\t' or not hidden(c))


# ---------- what the kernel is asked not to do for it (seccomp) ----------
# (ways out that namespaces don't close, or that have had holes, and that no ordinary program needs: keyrings, bpf, io_uring, other processes' memory, namespaces of its own)
_NR = {
    'x86_64': (0xC000003E, {'socket': 41, 'clone': 56, 'clone3': 435}, (101, 103, 134, 139, 153, 154, 155, 161, 163, 165, 166, 167, 168, 169, 172, 173, 175, 176, 179, 212, 246, 248, 249, 250, 272, 298, 303, 304, 308, 310, 311, 312, 313, 320, 321, 323,
                                                                          425, 426, 427, 428, 429, 430, 431, 432, 433, 438, 442)),
    'aarch64': (0xC00000B7, {'socket': 198, 'clone': 220, 'clone3': 435}, (39, 40, 41, 51, 58, 60, 89, 97, 104, 105, 106, 116, 117, 142, 217, 218, 219, 224, 225, 241, 264, 265, 268, 270, 271, 272, 273, 280, 282, 294,
                                                                           425, 426, 427, 428, 429, 430, 431, 432, 433, 438, 442)),
}
_FAMILIES = (1, 2, 10, 16)  # (unix, IPv4, IPv6, netlink: all in its own empty network. AF_VSOCK isn't: it reaches a virtual machine's host)
_SPACES = 0x7E020080        # (clone's flags for new namespaces)


def seccomp() -> bytes:
    arch, named, no = _NR[platform.machine()]
    one = lambda code, k, t=0, f=0: struct.pack('=HBBI', code, t, f, k)
    LD, JEQ, JGE, JSET, RET = 0x20, 0x15, 0x35, 0x45, 0x06
    allow, kill, err = 0x7FFF0000, 0x80000000, lambda e: 0x00050000 | e
    out = [one(LD, 4), one(JEQ, arch, 1, 0), one(RET, kill), one(LD, 0)]
    if arch == 0xC000003E:  # (the x32 way of calling)
        out += [one(JGE, 0x40000000, 0, 1), one(RET, err(38))]
    for n in no:
        out += [one(JEQ, n, 0, 1), one(RET, err(1))]
    out += [one(JEQ, named['clone3'], 0, 1), one(RET, err(38))]  # (its flags can't be looked at: "no such call", and libc uses clone)
    out += [one(JEQ, named['clone'], 0, 4), one(LD, 16), one(JSET, _SPACES, 0, 1), one(RET, err(1)), one(RET, allow)]
    out += [one(JEQ, named['socket'], 0, len(_FAMILIES) + 2), one(LD, 16), *(one(JEQ, f, len(_FAMILIES) - i, 0) for i, f in enumerate(_FAMILIES)), one(RET, err(97))]
    out += [one(RET, allow)]
    return b''.join(out)


# ---------- what there is on this computer ----------
def python() -> tuple[str, str, str]:
    """(the folder of the server's plain Python, where it's put in the sandbox, its program there): no package of the server's is in it"""
    base = os.path.realpath(sys.base_prefix)
    name = f'python{sys.version_info[0]}.{sys.version_info[1]}'
    home, inside = os.path.realpath(os.path.expanduser('~')), lambda a, b: (a + '/').startswith(b.rstrip('/') + '/')
    if base != '/usr' and not inside(home, base) and os.path.exists(f'{base}/bin/{name}'):
        return base, '/python', f'/python/bin/{name}'
    return '/usr', '/usr', '/usr/bin/python3'


def python_version() -> str:
    at, _, program = python()
    if at != '/usr':
        return f'{sys.version_info[0]}.{sys.version_info[1]}'
    with contextlib.suppress(OSError):
        if m := re.search(r'python(\d+\.\d+)$', os.path.realpath(program)):
            return m.group(1)
    return f'{sys.version_info[0]}.{sys.version_info[1]}'


def uv() -> str | None:
    """uv's program, which installs the packages: the one installed with askcat (its dependency), by its full path; should that be missing (taken out by hand), another on this computer"""
    home, own = os.path.expanduser('~'), None
    with contextlib.suppress(Exception):
        from uv import find_uv_bin
        own = find_uv_bin()
    for at in (own, os.environ.get('ASKCAT_UV'), os.path.join(os.path.dirname(sys.executable), 'uv'), shutil.which('uv'), f'{home}/.local/bin/uv', f'{home}/.cargo/bin/uv', '/usr/local/bin/uv', '/usr/bin/uv'):
        if at and os.path.isfile(at) and os.access(at, os.X_OK):
            return os.path.realpath(at)
    return None


def in_container() -> bool:
    return os.path.exists('/.dockerenv') or os.path.exists('/run/.containerenv') or bool(os.environ.get('KUBERNETES_SERVICE_HOST') or os.environ.get('container'))


def _read(path: str) -> str:
    try:
        return Path(path).read_text().strip()
    except (OSError, ValueError):
        return ''


def gpus() -> list[str]:
    """Whether there's a GPU: the driver's device files there are (which of them a program gets: gpu.py)"""
    return GPU.nodes_of(None) if GPU._nodes() else []


def chart_fonts() -> str:
    """matplotlib's settings for this computer's fonts: its own first, then one that has Korean, for the letters the first hasn't (left to itself it draws empty boxes for them)"""
    try:
        there = subprocess.run(['/usr/bin/fc-list', ':lang=ko', 'family'], capture_output=True, text=True, env={'LC_ALL': 'C.UTF-8'}, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        there = ''
    # (of a file with several, matplotlib knows the first by name: Noto's, the Japanese, with the Korean letters in it)
    ko = [name for name, sign in (('Pretendard', 'Pretendard'), ('NanumGothic', 'NanumGothic'), ('Noto Sans KR', 'Noto Sans KR'), ('Noto Sans CJK JP', 'Noto Sans CJK'), ('Baekmuk Gulim', 'Baekmuk Gulim'), ('UnDotum', 'UnDotum')) if sign in there]
    return 'font.family: ' + ', '.join(['DejaVu Sans', *ko[:1]]) + '\n'


def _distro() -> str:
    said = dict(x.split('=', 1) for x in _read('/etc/os-release').splitlines() if '=' in x)
    return f"{said.get('ID', '')} {said.get('ID_LIKE', '')}".replace('"', '')


class Box:
    """The sandbox of this computer: whether there is one (`look`, as the server starts and when the admin asks), and running in it. `folder`: askcat's own in the server's data folder"""

    def __init__(self, folder: Path):
        self.folder, self.state, self.fonts = Path(folder), {'ok': False, 'why': 'looking'}, 'font.family: DejaVu Sans\n'
        self._room = threading.BoundedSemaphore(2)  # (so many at once on the server, whoever's: the others wait)
        self.gpu_gate = GPU.Gate(self.folder)  # (and one of them on each GPU)
        self._looking = threading.Lock()

    # ---------- whether it works ----------
    def look(self) -> dict:
        """Tries a tiny one. {ok, why: a word for what's wrong, say: the system's own, fix: the command that mends it, limits: 'all' or 'each', uv}"""
        with self._looking:
            self.state = self._look()
            return self.state

    def _look(self) -> dict:
        no = lambda why, say='', fix='': {'ok': False, 'why': why, 'say': say[-400:], 'fix': fix}
        if sys.platform != 'linux':
            return no('system')
        if in_container():
            return no('container')
        if os.geteuid() == 0:
            return no('root')
        if platform.machine() not in _NR:
            return no('system', platform.machine())
        at = shutil.which('bwrap', path='/usr/bin:/bin:/usr/local/bin')
        if not at:
            d = _distro()
            return no('missing', fix='sudo apt install bubblewrap' if re.search('debian|ubuntu', d) else 'sudo dnf install bubblewrap' if re.search('fedora|rhel', d) else 'sudo pacman -S bubblewrap' if 'arch' in d
                      else 'sudo zypper install bubblewrap' if 'suse' in d else '')
        self.bwrap = at
        version = subprocess.run([at, '--version'], capture_output=True, text=True, env={}, timeout=10).stdout
        if m := re.search(r'(\d+)\.(\d+)', version):
            if (int(m[1]), int(m[2])) < (0, 5):
                return no('old', version)
        self.no_userns = bool(m) and (int(m[1]), int(m[2])) >= (0, 8)
        self.fonts = chart_fonts()
        for scoped in (True, False):
            self.scoped = scoped and self._systemd()
            if scoped and not self.scoped:
                continue
            held = {}
            got = self._go('echo askcat-$((40 + 2)); id -u; ls /', {}, replace(Limits(), seconds=10, memory=256 * MB, files=8 * MB), None, False, lambda t: None, threading.Event(), held)
            self.done(got)
            if got.code == 0 and got.text.startswith('askcat-42') and got.files is not None and (not self.scoped or held.get('memory') == 256 * MB):
                return {'ok': True, 'why': '', 'limits': 'all' if self.scoped else 'each', 'uv': uv() is not None, 'python': python_version(), 'gpu': bool(gpus())}
        said = got.text
        if re.search(r'uid map|user namespace|RTM_NEWADDR|Operation not permitted|Permission denied', said):
            if _read('/proc/sys/kernel/apparmor_restrict_unprivileged_userns') == '1':
                there = self._profiles()
                if there:
                    return no('apparmor_there', ', '.join(there), f'sudo apparmor_parser -r {there[0]}')
                return no('apparmor', said, f"printf '%s\\n' 'abi <abi/4.0>,' 'include <tunables/global>' '{PROFILE}' | sudo tee /etc/apparmor.d/bwrap && sudo apparmor_parser -r /etc/apparmor.d/bwrap")
            if _read('/proc/sys/kernel/unprivileged_userns_clone') == '0':
                return no('userns', said, "echo 'kernel.unprivileged_userns_clone = 1' | sudo tee /etc/sysctl.d/60-askcat.conf && sudo sysctl --system")
            if _read('/proc/sys/user/max_user_namespaces') == '0':
                return no('userns', said, "echo 'user.max_user_namespaces = 15000' | sudo tee /etc/sysctl.d/60-askcat.conf && sudo sysctl --system")
        return no('failed', said)

    @staticmethod
    def _profiles() -> list[str]:
        """A profile for bubblewrap that's there already (some distributions ship one): never written over"""
        out = []
        with contextlib.suppress(OSError):
            for p in sorted(Path('/etc/apparmor.d').iterdir()):
                if p.is_file() and re.search(r'^\s*(profile\s+\S+\s+)?/usr/bin/bwrap\b', _read(str(p)), re.M):
                    out.append(str(p))
        return out

    def _env(self) -> dict:
        """For systemd-run and bubblewrap themselves: never the server's environment (a process's first one can be read in /proc for as long as it lives)"""
        at = os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}'
        return {'PATH': '/usr/bin:/bin', 'XDG_RUNTIME_DIR': at, 'DBUS_SESSION_BUS_ADDRESS': f'unix:path={at}/bus', 'LC_ALL': 'C'}

    def _systemd(self) -> bool:
        run = shutil.which('systemd-run', path='/usr/bin:/bin')
        if not run or not os.path.exists('/sys/fs/cgroup/cgroup.controllers'):
            return False
        try:
            return subprocess.run([run, '--user', '--scope', '-q', '--collect', '--description=askcat', '-p', 'MemoryMax=64M', '-p', 'TasksMax=16', '--', '/bin/true'], env=self._env(), capture_output=True, timeout=15).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    # ---------- its walls ----------
    def _scope(self, limits: Limits, seconds: float) -> list[str]:
        if not self.scoped:
            return ['/usr/bin/nice', '-n', '10'] if os.path.exists('/usr/bin/nice') else []
        return ['/usr/bin/systemd-run', '--user', '--scope', '-q', '--collect', '--description=askcat: code in its sandbox', f'--unit=askcat-run-{secrets.token_hex(8)}', '-p', f'MemoryMax={limits.memory}', '-p', 'MemorySwapMax=0',
                '-p', f'CPUQuota={int(limits.cpus * 100)}%', '-p', 'CPUWeight=20', '-p', f'TasksMax={limits.procs}', '-p', 'OOMPolicy=continue', '-p', f'RuntimeMaxSec={int(seconds)}', '--']

    def _walls(self, filter_fd: int, limits: Limits, venv: str | None, write: bool = False, net: bool = False, gpu: 'GPU.Held | None' = None) -> list[str]:
        part = limits.memory // 8
        out = [self.bwrap, '--unshare-user', '--unshare-all', '--uid', '1000', '--gid', '1000', '--hostname', 'sandbox', '--die-with-parent', '--new-session', '--as-pid-1', '--cap-drop', 'ALL', '--clearenv',
               '--seccomp', str(filter_fd)]
        if self.no_userns:
            out += ['--disable-userns']
        if net:
            out += ['--share-net']
        out += ['--ro-bind', '/usr', '/usr']
        for d in ('/bin', '/sbin', '/lib', '/lib64', '/lib32'):
            if os.path.islink(d):
                out += ['--symlink', os.readlink(d), d]
            elif os.path.isdir(d):
                out += ['--ro-bind', d, d]
        base, at, _ = python()
        if at != base:
            out += ['--ro-bind', base, at]
        else:
            out += ['--symlink', '/usr/bin/python3', '/opt/bin/python']
        for f in ('/etc/ld.so.cache', '/etc/ld.so.conf', '/etc/ld.so.conf.d', '/etc/alternatives', '/etc/fonts', '/etc/localtime', '/etc/mime.types', *(('/etc/resolv.conf', '/etc/hosts', '/etc/nsswitch.conf', '/etc/ssl/certs', '/etc/pki/tls/certs', '/etc/ca-certificates') if net else ())):
            if os.path.exists(f):
                out += ['--ro-bind', os.path.realpath(f), f]
        out += ['--proc', '/proc', '--dev', '/dev', '--size', str(part), '--tmpfs', '/dev/shm', '--size', str(part), '--tmpfs', '/tmp']
        if gpu:  # (its own GPUs' device files only, and CUDA told which they are)
            for d in GPU.nodes_of(gpu.cards):
                out += ['--dev-bind', d, '/dev/' + os.path.basename(d)]
            for k, v in GPU.env_of(gpu.cards).items():
                out += ['--setenv', k, v]
        if venv:
            out += ['--bind' if write else '--ro-bind', venv, '/venv']
        return out

    @staticmethod
    def _fd(data: bytes, name: str) -> int:
        fd = os.memfd_create(name, 0)
        os.write(fd, data)
        os.lseek(fd, 0, os.SEEK_SET)
        return fd

    ENV = {'PATH': '/venv/bin:/opt/bin:/python/bin:/usr/local/bin:/usr/bin:/bin', 'HOME': '/tmp', 'TMPDIR': '/tmp', 'LANG': 'C.UTF-8', 'LC_ALL': 'C.UTF-8', 'USER': 'me', 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1',
           'MPLBACKEND': 'Agg', 'MPLCONFIGDIR': '/tmp/matplotlib', 'MATPLOTLIBRC': '/opt/matplotlibrc', 'XDG_CACHE_HOME': '/tmp/cache', 'VIRTUAL_ENV': '/venv'}

    # ---------- a command ----------
    def run(self, command: str, files: dict, limits: Limits, venv: str | None = None, gpu: 'bool | GPU.Use' = False, tell=lambda text: None, stop: threading.Event | None = None) -> Out:
        """`files`: {path: (size, what gives its bytes, piece by piece)}. `tell`: what it has said so far, now and then. Blocks: on a thread. The files that come out are the caller's to let go of (`done`).
        `gpu`: with GPUs of its own (one by itself), each with its floor free, and no other program on them (True: one, the floor and wait by themselves)"""
        stop = stop or threading.Event()
        if not self.state.get('ok'):
            return Out(why='failed', text='there is no sandbox on this server')
        if sum(n for n, _ in files.values()) > self.holds(limits):
            return Out(why='failed', text='the files of the workspace are more than a run may hold')
        use = (GPU.Use() if gpu is True else gpu) or None
        held = None
        if use:  # (a floor of 0: the memory isn't looked at, as the admin chose)
            held = self.gpu_gate.take(use, stop)
            if held == 'stopped':
                return Out(why='stopped')
            if isinstance(held, dict):
                return Out(why='gpu', gpu=held, text=GPU.words(held))
        try:
            while not self._room.acquire(timeout=0.2):
                if stop.is_set():
                    return Out(why='stopped')
            try:
                out = self._go(command, files, limits, venv, held, tell, stop, {})
                if held and held.cards is not None:
                    out.on = [c.out() for c in held.cards]
                return out
            finally:
                self._room.release()
        finally:
            if held:
                self.gpu_gate.give(held)

    @staticmethod
    def holds(limits: Limits) -> int:
        """The bytes of files a run may have: they're in its memory"""
        return min(limits.files, limits.memory // 2)

    def _go(self, command, files, limits, venv, gpu, tell, stop, held) -> Out:
        fds = [self._fd(seccomp(), 'filter'), self._fd((Path(__file__).parent / 'box_run.py').read_bytes(), 'run'), self._fd(self.fonts.encode(), 'fonts')]
        most = self.holds(limits)
        argv = [*self._scope(limits, limits.seconds + GRACE + 20), *self._walls(fds[0], limits, venv, gpu=gpu or None), '--size', str(most + 8 * MB), '--tmpfs', '/work', '--ro-bind-data', str(fds[1]), '/opt/run.py',
                '--ro-bind-data', str(fds[2]), '/opt/matplotlibrc', '--remount-ro', '/dev', '--remount-ro', '/', '--chdir', '/work']
        n = str(max(1, int(limits.cpus)))
        for k, v in {**self.ENV, **{x: n for x in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_MAX_THREADS')}}.items():
            argv += ['--setenv', k, v]
        argv += ['--', python()[2], '-I', '-S', '/opt/run.py']
        ask = json.dumps({'command': command, 'files': [[p, s] for p, (s, _) in files.items()], 'seconds': limits.seconds, 'output': limits.output, 'count': limits.count, 'most': most, 'most_file': min(limits.file, most),
                          'skip': SKIP, 'procs': limits.procs, 'memory': limits.memory, 'each': not self.scoped}).encode()

        def feed(to):
            to.write(struct.pack('>I', len(ask)) + ask)
            for size, read in files.values():
                left = size
                for b in read():
                    b = b[:left]
                    to.write(b)
                    left -= len(b)
                if left:
                    raise OSError('a file came short')
            to.flush()
        out, spool = Out(), Path(tempfile.mkdtemp(prefix='run-', dir=self._spool()))
        got = Frames(limits, most, spool, tell, held)
        try:
            code, said, why = self._watch(argv, fds, limits, limits.seconds + GRACE, feed, got, stop)
        except BaseException:
            shutil.rmtree(spool, ignore_errors=True)
            raise
        end = got.end or {}
        out.code, out.ms, out.cut, out.text = end.get('code', code), end.get('ms', 0), bool(end.get('cut')), plain(bytes(got.said))
        out.why = why or end.get('why') or ('memory' if got.oom else '')
        if got.whole and not why:
            out.files, out.left, out.spool = got.files, got.left, spool
            return out
        shutil.rmtree(spool, ignore_errors=True)
        if not out.why:
            out.why = 'failed'
            out.text = (out.text + '\n' + plain(said)).strip()
        return out

    def _spool(self) -> Path:
        at = self.folder / 'spool'
        at.mkdir(parents=True, exist_ok=True, mode=0o700)
        return at

    @staticmethod
    def done(out: Out):
        """The files that came out of a run, let go of"""
        if out.spool:
            shutil.rmtree(out.spool, ignore_errors=True)

    def tidy(self):
        """What an interrupted server left"""
        with contextlib.suppress(OSError):
            for p in self._spool().iterdir():
                if time.time() - p.stat().st_mtime > 3600:
                    shutil.rmtree(p, ignore_errors=True)

    def _watch(self, argv, fds, limits, seconds, feed, got, stop, look=lambda: '') -> tuple[int, bytes, str]:
        """The program started, fed, listened to and, whatever happens, ended, with all it started. (its code, what it said of itself, why it was ended)"""
        why, said, code = '', bytearray(), None
        p = subprocess.Popen(argv, stdin=subprocess.PIPE if feed else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self._env(), cwd='/', pass_fds=fds, start_new_session=True)
        for fd in fds:
            os.close(fd)
        try:
            if feed:
                def feeding():
                    with contextlib.suppress(OSError, ValueError):
                        feed(p.stdin)
                threading.Thread(target=feeding, daemon=True).start()
            at, seen = time.monotonic(), 0.0
            pipes = [p.stdout, p.stderr]
            for x in pipes:
                os.set_blocking(x.fileno(), False)
            while pipes:
                for x in select.select(pipes, [], [], 0.2)[0]:
                    b = x.read(1 << 20)
                    if b == b'':
                        pipes.remove(x)
                    elif b and x is p.stderr:
                        said += b[:max(0, 8000 - len(said))]
                    elif b:
                        why = got.feed(b, p.pid) or why
                got.tick()
                if stop.is_set():
                    why = 'stopped'
                elif time.monotonic() - at > seconds:
                    why = 'time'
                elif time.monotonic() - seen > 0.3:
                    seen = time.monotonic()
                    why = why or look() or ('' if self.scoped else 'memory' if _resident(p.pid) > limits.memory else '')
                if why:
                    break
        finally:
            self._kill(p)
            code = p.wait()
            for x in (p.stdin, p.stdout, p.stderr):
                if x:
                    with contextlib.suppress(OSError, ValueError):
                        x.close()
        return code, bytes(said), why

    def _kill(self, p):
        """Ended, if it isn't: its cgroup whole; and bubblewrap, whose end is that of the first process inside, and so of all the others"""
        if p.poll() is not None:
            return
        if self.scoped and (at := _cgroup(p.pid)):
            with contextlib.suppress(OSError):
                (at / 'cgroup.kill').write_text('1')
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGKILL)
        with contextlib.suppress(ProcessLookupError):
            p.kill()

    def install_npm(self, package: str, folder: Path, limits: Limits, stop: threading.Event | None = None, check=lambda folder: '') -> Out:
        """An npm package (name@version) put in a folder of its own (an MCP server's: mcpbox.py), with the system's npm, in two steps, the
        network on for both and nothing of the packages run in either (--ignore-scripts; git turned off, so no dependency comes from a
        repository): what it needs resolved into a lock only (--package-lock-only), the lock looked at (`check`: '' or why it's refused:
        Out.why 'refused'), then installed from that lock alone (npm ci, which checks each file's hash). Blocks: on a thread"""
        stop = stop or threading.Event()
        if not self.state.get('ok'):
            return Out(why='failed', text='there is no sandbox on this server')
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        limits = replace(limits, seconds=max(limits.seconds, 600))
        while not self._room.acquire(timeout=0.2):
            if stop.is_set():
                return Out(why='stopped')
        began = time.monotonic()
        from .npmproxy import Proxy
        proxy = Proxy()  # (npm's only way out: registry.npmjs.org, nothing else, before anything is fetched: npmproxy.py)
        try:
            via = proxy.__enter__()
        except OSError:
            self._room.release()
            return Out(why='failed', text='the install could not be started')
        plain_ = ['--ignore-scripts', '--no-audit', '--no-fund', '--omit=dev', '--git=/bin/false', f'--registry={NPM_REGISTRY}', '--prefix', '/venv',
                  f'--proxy={via}', f'--https-proxy={via}', '--noproxy=', '--strict-ssl=true']

        def step(args):
            fds = [self._fd(seccomp(), 'filter')]
            argv = [*self._scope(limits, limits.seconds + 20), *self._walls(fds[0], limits, str(folder), write=True, net=True), '--remount-ro', '/dev', '--remount-ro', '/', '--chdir', '/venv',
                    '--setenv', 'HOME', '/tmp', '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'LANG', 'C.UTF-8', '--setenv', 'npm_config_cache', '/tmp/npm', '--setenv', 'npm_config_git', '/bin/false',
                    '--setenv', 'npm_config_ignore_scripts', 'true', '--setenv', 'npm_config_proxy', via, '--setenv', 'npm_config_https_proxy', via,
                    '--setenv', 'npm_config_noproxy', '', '--setenv', 'HTTPS_PROXY', via, '--setenv', 'HTTP_PROXY', via, '--unsetenv', 'NO_PROXY', '--unsetenv', 'no_proxy',
                    '--', '/usr/bin/npm', *args]
            floor = lambda: 'room' if size_of(folder) > limits.packages or shutil.disk_usage(self.folder).free < 1 << 30 else ''
            got = Words(lambda t: None)
            code, said, why = self._watch(argv, fds, limits, limits.seconds, None, got, stop, floor)
            return code, plain(bytes(got.said) + said).strip(), why
        try:
            code, text, why = step(['install', '--package-lock-only', '--save-exact', *plain_, '--', package])
            if code == 0 and not why:
                if bad := check(folder):
                    return Out(code=1, why='refused', text=bad, ms=int((time.monotonic() - began) * 1000))
                code, text, why = step(['ci', *plain_])
            return Out(code=code, why=why or ('' if code == 0 else 'failed'), text=text, ms=int((time.monotonic() - began) * 1000))
        finally:
            proxy.__exit__(None, None, None)
            self._room.release()

    # ---------- packages ----------
    def resolve(self, packages: list[str], venv: Path, tell=lambda text: None, stop: threading.Event | None = None) -> tuple[list[str] | None, str]:
        """What installing these would bring, name==version each, nothing installed and no package fetched: uv reads PyPI's lists and what each wheel says it needs (so PyPI is told the names). (None, why): '' as it
        couldn't be told; else there's no such package, or none ready-made. Blocks: on a thread"""
        stop = stop or threading.Event()
        if not self.state.get('ok') or not (program := uv()) or not packages or any(spec(p) != p for p in packages):
            return None, ''
        cache, there = self.folder / 'uv-cache', (venv / 'pyvenv.cfg').exists()
        cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        limits, py = Limits(memory=512 * MB, seconds=20), python()[2]
        while not self._room.acquire(timeout=0.2):
            if stop.is_set():
                return None, ''
        try:
            fds, got = [self._fd(seccomp(), 'filter')], Words(tell)
            argv = [*self._scope(limits, limits.seconds + 20), *self._walls(fds[0], limits, str(venv) if there else None, net=True), '--ro-bind', program, '/opt/uv', '--bind', str(cache), '/cache', '--remount-ro', '/dev', '--remount-ro', '/', '--chdir', '/tmp',
                    '--setenv', 'HOME', '/tmp', '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'LANG', 'C.UTF-8', '--', '/opt/uv', 'pip', 'install', '--dry-run', '--no-config', '--python', py, '--prefix', '/venv' if there else '/tmp/venv', '--only-binary', ':all:',
                    '--index-url', INDEX, '--link-mode', 'copy', '--cache-dir', '/cache', '--no-python-downloads', '--no-progress', '--color', 'never', '--', *packages]
            code, said, why = self._watch(argv, fds, limits, limits.seconds, None, got, stop)
            said = plain(bytes(got.said) + said)
        finally:
            self._room.release()
        if code == 0 and not why:
            return re.findall(r'^ \+ ([A-Za-z0-9][A-Za-z0-9._-]*==[^\s]+)$', said, re.M), ''
        if 'No solution found' in said:  # (said by PyPI's own lists; not being able to reach them is said otherwise)
            m = re.search(r'Because (.*?)(?:, we can conclude|$)', ' '.join(said.split()))
            return None, (m[1] if m else 'there is no such package')[:300]
        return None, ''

    def install(self, packages: list[str], venv: Path, limits: Limits, tell=lambda text: None, stop: threading.Event | None = None, links: str | None = None) -> Out:
        """Wheels from PyPI put in a chat's environment (or an MCP server's: mcpbox.py). Blocks: on a thread. `links`: (tests) a folder of
        wheels taken instead of PyPI's, with no network"""
        stop = stop or threading.Event()
        if not self.state.get('ok') or not (program := uv()):
            return Out(why='failed', text='uv, which installs packages, is not on this server' if self.state.get('ok') else 'there is no sandbox on this server')
        if not packages or any(spec(p) != p for p in packages):
            return Out(why='failed', text='not names of packages')
        cache = self.folder / 'uv-cache'
        for d in (venv, cache):
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
        if size_of(cache) > 5 << 30:  # (only copies go into an environment: nothing hangs on it)
            shutil.rmtree(cache, ignore_errors=True)
            cache.mkdir(mode=0o700)
        limits = replace(limits, seconds=max(limits.seconds, 600))
        while not self._room.acquire(timeout=0.2):
            if stop.is_set():
                return Out(why='stopped')
        py, began = python()[2], time.monotonic()

        def step(args, net, got):
            fds = [self._fd(seccomp(), 'filter'), self._fd((Path(__file__).parent / 'box_run.py').read_bytes(), 'run')]
            argv = [*self._scope(limits, limits.seconds + 20), *self._walls(fds[0], limits, str(venv), write=True, net=net), '--ro-bind-data', str(fds[1]), '/opt/run.py']
            argv += ['--ro-bind', program, '/opt/uv', '--bind', str(cache), '/cache'] if net or (links and args[:1] == ['/opt/uv']) else []
            argv += ['--ro-bind', links, '/links'] if links and args[:1] == ['/opt/uv'] else []
            argv += ['--remount-ro', '/dev', '--remount-ro', '/', '--chdir', '/tmp', '--setenv', 'HOME', '/tmp', '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'LANG', 'C.UTF-8', '--', *args]
            floor = lambda: 'room' if size_of(venv) > limits.packages or shutil.disk_usage(self.folder).free < 1 << 30 else ''
            code, said, why = self._watch(argv, fds, limits, limits.seconds, None, got, stop, floor)
            return code, said, why or floor()  # (one that was over before it was looked at, too)
        try:
            code, said, why = step([py, '-I', '-S', '/opt/run.py', 'ready', '/venv', py], False, Words(tell))
            if code == 0 and not why:
                # (--prefix and the plain Python, never the environment's: see above. Copies, as a file shared with the cache by a hard link would be everyone's)
                where = ['--no-index', '--find-links', '/links'] if links else ['--index-url', INDEX]
                code, said, why = step(['/opt/uv', 'pip', 'install', '--no-config', '--python', py, '--prefix', '/venv', '--only-binary', ':all:', *where, '--link-mode', 'copy', '--cache-dir', '/cache',
                                        '--no-python-downloads', '--no-progress', '--color', 'never', '--', *packages], not links, words := Words(tell))
                said = bytes(words.said) + said
            if code == 0 and not why:
                code, more, why = step([py, '-I', '-S', '/opt/run.py', 'ready', '/venv', py], False, Words(tell))
                said += more
            if why == 'room' or why == 'stopped':  # (half of it there: not to be used)
                shutil.rmtree(venv, ignore_errors=True)
            return Out(code=code, why=why or ('' if code == 0 else 'failed'), text=plain(said).strip(), ms=int((time.monotonic() - began) * 1000))
        finally:
            self._room.release()


class Words:
    """What a program of askcat's own choosing says"""

    def __init__(self, tell):
        self.tell, self.said = tell, bytearray()

    def feed(self, b, pid):
        self.said += b[:max(0, 200_000 - len(self.said))]
        self.tell(plain(bytes(self.said)))

    def tick(self):
        pass


class Frames:
    """What comes out of the sandbox, taken apart: never more than the limits, each file to one named by a number, whatever it's called in there"""

    def __init__(self, limits, most, spool, tell, held):
        self.limits, self.most, self.spool, self.tell, self.held = limits, most, spool, tell, held
        self.buf, self.said, self.end, self.files, self.left = bytearray(), bytearray(), None, {}, {}
        self.whole, self.oom, self.total, self.out, self.told, self.untold = False, False, 0, None, 0.0, False

    def feed(self, b: bytes, pid: int) -> str:
        """Why it's to be ended now ('': it isn't)"""
        self.buf += b
        while len(self.buf) >= 5:
            n = struct.unpack('>I', self.buf[1:5])[0]
            if n > 4 * MB:
                return 'failed'
            if len(self.buf) < 5 + n:
                break
            kind, data = self.buf[:1], bytes(self.buf[5:5 + n])
            del self.buf[:5 + n]
            try:
                if not self.one(bytes(kind), data, pid):
                    return 'failed'
            except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
                return 'failed'
        return ''

    def tick(self):
        """What it has said, told: a few times a second, its last words too, though it says no more for a while"""
        if self.untold and time.monotonic() - self.told > 0.3:
            self.untold, self.told = False, time.monotonic()
            self.tell(plain(bytes(self.said[-8000:])))

    def close(self):
        if self.out:
            self.out.close()
            self.out = None

    def one(self, kind, data, pid) -> bool:
        if kind != b'd':
            self.close()
        if self.whole:
            return False
        if kind == b'b':
            if at := _cgroup(pid):
                self.held.update({k: _read(str(at / k)) for k in ('memory.max', 'memory.swap.max', 'pids.max', 'cpu.max')})  # (as the kernel has them, not as they were asked for)
                with contextlib.suppress(ValueError):
                    self.held['memory'] = int(self.held['memory.max'] or 0)
        elif kind == b'o' and self.end is None:
            self.said += data
            if len(self.said) > self.limits.output + 65536:
                return False
            self.untold = True
            self.tick()
        elif kind == b'x' and self.end is None:
            e = json.loads(data)
            self.end = {'code': int(e['code']), 'ms': int(e['ms']), 'why': 'time' if e['why'] == 'time' else '', 'cut': e['cut'] is True}
            # (how often its cgroup ran out: asked while it's still there)
            if (at := _cgroup(pid)) and (m := re.search(r'^oom_kill (\d+)', _read(str(at / 'memory.events')), re.M)):
                self.oom = int(m[1]) > 0
                self.held.update({k: _read(str(at / k)) for k in ('memory.peak', 'pids.peak', 'pids.events')})
        elif kind in (b's', b'f') and self.end is not None:
            path = json.loads(data)['path']
            if good_path(path) != path:
                self.left.setdefault('name', {'n': 0, 'some': []})
                self.left['name']['n'] += 1
                self.left['name']['some'] = [*self.left['name']['some'], plain(str(path).encode('utf-8', 'replace'))[:200]][:20]
                path = None
            elif path in self.files or len(self.files) >= self.limits.count:
                return False
            if kind == b's':
                if path:
                    self.files[path] = None
            else:
                at = self.spool / str(len(self.files)) if path else None
                self.out = open(at or os.devnull, 'wb')
                if path:
                    self.files[path] = str(at)
        elif kind == b'd' and self.out:
            self.total += len(data)
            if self.total > self.most + 8 * MB:
                return False
            self.out.write(data)
        elif kind == b'e' and self.end is not None:
            for k, v in json.loads(data)['left'].items():
                if k in ('link', 'special', 'many', 'name', 'skipped'):
                    had = self.left.get(k) or {'n': 0, 'some': []}
                    self.left[k] = {'n': had['n'] + int(v['n']), 'some': [*had['some'], *(plain(str(x).encode('utf-8', 'replace'))[:200] for x in v['some'][:20])][:20]}
            self.whole = True
        else:
            return False
        return True


def _cgroup(pid: int) -> Path | None:
    """The scope a run is in (askcat's own only)"""
    if m := re.search(r'^0::(/.*/askcat-run-[0-9a-f]+\.scope)$', _read(f'/proc/{pid}/cgroup'), re.M):
        return Path('/sys/fs/cgroup' + m[1])
    return None


def _resident(pid: int) -> int:
    """The memory of a process and all it started, together"""
    n, todo = 0, [pid]
    while todo:
        p = todo.pop()
        with contextlib.suppress(OSError, ValueError, IndexError):
            n += int(_read(f'/proc/{p}/statm').split()[1]) * 4096
            for t in os.listdir(f'/proc/{p}/task'):
                todo += [int(x) for x in _read(f'/proc/{p}/task/{t}/children').split()]
    return n


def size_of(folder: Path) -> int:
    n = 0
    for at, _, files in os.walk(folder):
        for f in files:
            with contextlib.suppress(OSError):
                n += os.lstat(os.path.join(at, f)).st_size
    return n


_boxes: dict[str, Box] = {}


def of(data_dir) -> Box:
    at = str(Path(data_dir) / 'askcat-code')
    return _boxes.setdefault(at, Box(Path(at)))
