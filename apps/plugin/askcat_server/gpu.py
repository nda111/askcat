"""The GPUs, for a workspace's programs that ask for them (workspace.py, sandbox.py).
A GPU's memory can't be held to a limit as a program's memory is: what one takes is taken from the server's models (Ollama, the picture server), which may then
not load again, or go to the processor. So each GPU is a lane of its own: a program that wants one gets one GPU to itself (others' programs on other GPUs run at the
same time; on the same one they wait, for so long), chosen among those with enough memory free as it starts (read with NVML, else nvidia-smi; neither there: it isn't
run, and that's said), the one with the most free first. It may ask for several (`[askcat] gpu_most`, 1 by itself): all of them free, or it waits.

Only that GPU is given into the sandbox: its own /dev/nvidiaN (and the driver's shared nodes), and CUDA_VISIBLE_DEVICES set to its UUID. NVML's (and nvidia-smi's)
number for a GPU and the minor number of its /dev/nvidiaN can differ: they're matched by the GPU's PCI bus id (or its UUID) through the driver's own
/proc/driver/nvidia/gpus/<bus>/information, never by their order."""
import ctypes
import re
try:
    import fcntl
except ImportError:  # (Windows: no file locks between processes; this server's own thread locks still hold)
    fcntl = None
import os
import shutil
import subprocess
import threading
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

MIB = 1024 * 1024
FLOOR, WAIT, MOST = 1024, 120, 1  # (MiB free that a program needs to start on a GPU, on each; seconds it waits for another's to end; how many GPUs one program may ask for. [askcat] gpu_floor, gpu_wait, gpu_most)


def setting(data_dir, key: str, default: int, lo: int, hi: int) -> int:
    """[askcat] <key> (ASKCAT_<KEY> before it), as a whole number from lo to hi; else the default"""
    v = os.environ.get(f'ASKCAT_{key.upper()}')
    if v is None and data_dir:
        try:
            with open(Path(data_dir) / 'config.toml', 'rb') as f:
                v = (tomllib.load(f).get('askcat') or {}).get(key)
        except (OSError, tomllib.TOMLDecodeError):
            v = None
    try:
        n = int(v) if isinstance(v, (int, str)) and not isinstance(v, bool) else default
    except (TypeError, ValueError):
        return default
    return n if lo <= n <= hi else default


def rules(data_dir) -> tuple[int, int]:
    """(the floor in bytes, the wait in seconds), as the admin set them"""
    return setting(data_dir, 'gpu_floor', FLOOR, 0, 1 << 20) * MIB, setting(data_dir, 'gpu_wait', WAIT, 0, 3600)


def most(data_dir) -> int:
    """How many GPUs one program may ask for, as the admin set it (1 to 16)"""
    return setting(data_dir, 'gpu_most', MOST, 1, 16)


# ---------- the GPUs, and how much of each is free ----------
@dataclass
class Card:
    """A GPU: its number as NVML and nvidia-smi give it (`index`), its UUID, PCI bus id (0000:2b:00.0), name, memory in bytes, and the minor number of its
    /dev/nvidiaN (None: not known, so it can't be given alone)"""
    index: int
    uuid: str
    bus: str
    name: str
    free: int
    total: int
    minor: int | None = None

    def out(self) -> dict:
        return {'index': self.index, 'name': self.name, 'free': self.free, 'total': self.total}


def _bus(text) -> str:
    """A PCI bus id as the driver's folder names it: '00000000:2B:00.0' (nvidia-smi, NVML) is '0000:2b:00.0'"""
    t = str(text or '').strip().lower()
    parts = t.split(':')
    if len(parts) == 3:
        parts[0] = parts[0][-4:].rjust(4, '0')
    elif len(parts) == 2:
        parts.insert(0, '0000')
    return ':'.join(parts)


class _Memory(ctypes.Structure):
    _fields_ = [('total', ctypes.c_ulonglong), ('free', ctypes.c_ulonglong), ('used', ctypes.c_ulonglong)]


class _Pci(ctypes.Structure):  # (nvmlPciInfo_t, as nvmlDeviceGetPciInfo_v3 fills it)
    _fields_ = [('busIdLegacy', ctypes.c_char * 16), ('domain', ctypes.c_uint), ('bus', ctypes.c_uint), ('device', ctypes.c_uint), ('pciDeviceId', ctypes.c_uint),
                ('pciSubSystemId', ctypes.c_uint), ('busId', ctypes.c_char * 32)]


def _nvml() -> list[Card] | None:
    """Each GPU, by the driver's own library; None: it isn't there or didn't answer"""
    try:
        lib = ctypes.CDLL('libnvidia-ml.so.1')
    except OSError:
        return None
    try:
        if lib.nvmlInit_v2() != 0:
            return None
    except AttributeError:
        return None
    try:
        n = ctypes.c_uint(0)
        if lib.nvmlDeviceGetCount_v2(ctypes.byref(n)) != 0:
            return None
        out = []
        for i in range(min(n.value, 16)):
            h, m = ctypes.c_void_p(), _Memory()
            if lib.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) != 0 or lib.nvmlDeviceGetMemoryInfo(h, ctypes.byref(m)) != 0:
                return None
            uuid, name, pci, minor = ctypes.create_string_buffer(96), ctypes.create_string_buffer(96), _Pci(), ctypes.c_uint(0)
            said = lambda call, *a: getattr(lib, call, None) is not None and getattr(lib, call)(h, *a) == 0
            out.append(Card(i, uuid.value.decode(errors='replace') if said('nvmlDeviceGetUUID', uuid, 96) else '', _bus(pci.busId.decode(errors='replace')) if said('nvmlDeviceGetPciInfo_v3', ctypes.byref(pci)) else '',
                            name.value.decode(errors='replace') if said('nvmlDeviceGetName', name, 96) else 'GPU', int(m.free), int(m.total),
                            int(minor.value) if said('nvmlDeviceGetMinorNumber', ctypes.byref(minor)) else None))
        return out or None
    except AttributeError:
        return None
    finally:
        try:
            lib.nvmlShutdown()
        except AttributeError:
            pass


def _smi() -> list[Card] | None:
    """The same, by nvidia-smi"""
    at = shutil.which('nvidia-smi')
    if not at:
        return None
    try:
        said = subprocess.run([at, '--query-gpu=index,uuid,pci.bus_id,name,memory.free,memory.total', '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=10,
                              env={'PATH': os.defpath, 'LC_ALL': 'C'})
    except (OSError, subprocess.SubprocessError):
        return None
    out = []
    for row in said.stdout.splitlines() if said.returncode == 0 else []:
        x = [p.strip() for p in row.split(',')]
        try:
            if len(x) < 6:
                raise ValueError
            out.append(Card(int(x[0]), x[1], _bus(x[2]), ', '.join(x[3:-2]), int(x[-2]) * MIB, int(x[-1]) * MIB))
        except ValueError:
            return None
    return out or None


READERS: list[tuple[str, Callable[[], list | None]]] = [('nvml', _nvml), ('nvidia-smi', _smi)]
PROC = '/proc/driver/nvidia/gpus'  # (the driver's word for each GPU: its folder named by bus id, with "Device Minor" and "GPU UUID" in `information`)
DEV = '/dev'
SHARED = ('nvidiactl', 'nvidia-uvm', 'nvidia-uvm-tools', 'nvidia-modeset')  # (the driver's nodes every program on a GPU needs, whichever GPU)


def _minors() -> tuple[dict, dict]:
    """({bus: minor}, {uuid: minor}), as the driver says"""
    by_bus, by_uuid = {}, {}
    try:
        folders = sorted(Path(PROC).iterdir())
    except OSError:
        return by_bus, by_uuid
    for f in folders:
        try:
            said = dict((k.strip(), v.strip()) for k, _, v in (line.partition(':') for line in (f / 'information').read_text(errors='replace').splitlines()) if _)
            minor = int(said['Device Minor'])
        except (OSError, KeyError, ValueError):
            continue
        by_bus[_bus(said.get('Bus Location') or f.name)] = minor
        if said.get('GPU UUID'):
            by_uuid[said['GPU UUID']] = minor
    return by_bus, by_uuid


def _nodes() -> list[int]:
    """The minor numbers of the /dev/nvidiaN there are"""
    try:
        return sorted(int(m[1]) for p in os.listdir(DEV) if (m := re.fullmatch(r'nvidia(\d+)', p)))
    except OSError:
        return []


def cards() -> tuple[str, list[Card]] | None:
    """(what read them, every GPU with its /dev/nvidiaN where it's known); None: nothing here can read them"""
    for how, read in READERS:
        if got := read():
            by_bus, by_uuid = _minors()
            nodes = _nodes()
            for c in got:
                c.minor = by_bus.get(c.bus, by_uuid.get(c.uuid, c.minor))  # (NVML's own minor number last: the driver's folder is what /dev is made from)
                if c.minor is not None and c.minor not in nodes:
                    c.minor = None
            if len(got) == 1 and got[0].minor is None and len(nodes) == 1:  # (one GPU and one node: they're each other's)
                got[0].minor = nodes[0]
            return how, got
    return None


_seen: list = []  # ([when, what cards() said], for `known`)


def known(keep: float = 10.0) -> list[Card]:
    """The GPUs a program can be given, as read lately (for what the model is told: the gate reads them afresh)"""
    if not _seen or time.monotonic() - _seen[0] > keep:
        got = cards()
        _seen[:] = [time.monotonic(), [c for c in got[1] if c.minor is not None] if got else []]
    return _seen[1]


def memory() -> dict | None:
    """{free, total: of the GPU with the most free, in bytes; how: what read it; gpus: how many; cards: each}; None: nothing here can read it"""
    got = cards()
    if not got:
        return None
    how, cs = got
    best = max(cs, key=lambda c: (c.free, c.total))
    return {'free': best.free, 'total': best.total, 'how': how, 'gpus': len(cs), 'cards': [c.out() for c in cs]}


def nodes_of(given: list[Card] | None) -> list[str]:
    """The device files a program on these GPUs is given: theirs and the shared ones. None: every one there is (where they couldn't be told apart, and the admin
    said not to look at the memory: as before, the whole server's one GPU lane)"""
    shared = [str(Path(DEV) / d) for d in SHARED if os.path.exists(Path(DEV) / d)]
    if given is None:
        return shared + [str(Path(DEV) / f'nvidia{n}') for n in _nodes()]
    return shared + [str(Path(DEV) / f'nvidia{c.minor}') for c in given]


def env_of(given: list[Card] | None) -> dict:
    """What tells CUDA (and NVIDIA's container tools) which GPUs are the program's: by UUID, never by a number that may mean another"""
    if given is None:
        return {}
    ids = ','.join(c.uuid or str(c.index) for c in given)
    return {'CUDA_VISIBLE_DEVICES': ids, 'NVIDIA_VISIBLE_DEVICES': ids, 'CUDA_DEVICE_ORDER': 'PCI_BUS_ID'}


# ---------- one program on each GPU at a time ----------
@dataclass
class Use:
    """A run on the GPU: how many GPUs, the floor (bytes free it needs on each), how long it waits for others' to end, and what's told while it does"""
    n: int = 1
    floor: int = FLOOR * MIB
    wait: float = WAIT
    waiting: Callable[[bool], None] = field(default=lambda on: None)


@dataclass
class Held:
    """The GPUs a program has (None: every one, as one lane), till `Gate.give`"""
    cards: list[Card] | None
    fds: list[tuple[str, int]]


ALL = '_all'  # (the lane of the whole server, where the GPUs can't be told apart)


class Gate:
    """One program on each GPU at a time: within this server (a lock for each), and among servers on the same data folder (a file's lock for each)"""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self._locks: dict[str, threading.Lock] = {}
        self._mx = threading.Lock()
        self.lock = self._lock(ALL)  # (kept for what looks at it: the whole server's lane)

    def _lock(self, key: str) -> threading.Lock:
        with self._mx:
            return self._locks.setdefault(key, threading.Lock())

    def _try(self, key: str) -> int | None:
        """The lane's file descriptor, held; None: another has it"""
        lk = self._lock(key)
        if not lk.acquire(blocking=False):
            return None
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            fd = os.open(self.folder / f"gpu-{re.sub(r'[^A-Za-z0-9_-]', '_', key)[:80]}.lock", os.O_RDWR | os.O_CREAT | getattr(os, 'O_CLOEXEC', 0), 0o600)
        except OSError:
            lk.release()
            raise
        try:
            if fcntl:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            os.close(fd)
            lk.release()
            return None

    def _let(self, key: str, fd: int):
        try:
            if fcntl:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
            self._lock(key).release()

    def take(self, use: Use, stop: threading.Event, read: Callable[[], 'tuple[str, list[Card]] | None'] = lambda: cards()) -> 'Held | dict | str':
        """Held; or why not, at once ({why: 'room' | 'few' | 'unknown', ...}) or after `use.wait` seconds ({why: 'busy', wait}); or 'stopped'"""
        end, told = time.monotonic() + use.wait, False
        try:
            while True:
                got = read()
                if got is None:
                    if use.floor > 0 or not _nodes():
                        return {'why': 'unknown'}
                    fd = self._try(ALL)  # (not read, and not to be looked at: all of them, as one lane)
                    if fd is not None:
                        return Held(None, [(ALL, fd)])
                else:
                    here = [c for c in got[1] if c.minor is not None]
                    if not here:
                        return {'why': 'unknown'}
                    if use.n > len(here):
                        return {'why': 'few', 'n': use.n, 'have': len(here)}
                    held = [(c, fd) for c in sorted(here, key=lambda c: -c.free) if (fd := self._try(c.uuid or c.bus)) is not None]
                    roomy = [(c, fd) for c, fd in held if use.floor <= 0 or c.free >= use.floor]
                    if len(roomy) >= use.n:
                        mine = roomy[:use.n]
                        for c, fd in held:
                            if (c, fd) not in mine:
                                self._let(c.uuid or c.bus, fd)
                        return Held([c for c, _ in mine], [(c.uuid or c.bus, fd) for c, fd in mine])
                    for c, fd in held:
                        self._let(c.uuid or c.bus, fd)
                    if len(roomy) + len(here) - len(held) < use.n:  # (even with the others' ended, too little room: said now)
                        best = max(held, key=lambda x: x[0].free)[0].free if held else 0
                        return {'why': 'room', 'free': best, 'floor': use.floor, 'n': use.n}
                if stop.is_set():
                    return 'stopped'
                if time.monotonic() >= end:
                    return {'why': 'busy', 'wait': int(use.wait)}
                if not told:
                    told = True
                    use.waiting(True)
                if stop.wait(0.25):
                    return 'stopped'
        finally:
            if told:
                use.waiting(False)

    def give(self, held: Held):
        for key, fd in held.fds:
            self._let(key, fd)


def words(why: dict) -> str:
    """Why a program wasn't run on the GPU, for the model"""
    if why['why'] == 'busy':
        return f"It was not run: other programs have been using the GPUs it could have for over {why['wait']} seconds, and only one may use a GPU at a time. Run it again later, or without gpu, on the processor."
    if why['why'] == 'room':
        n = why.get('n', 1)
        return (f"It was not run: {'no GPU has' if n == 1 else f'fewer than {n} GPUs have'} enough memory free now (at most {why['free'] // MIB} MB), and a program needs at least {why['floor'] // MIB} MB free on each GPU it uses, so that the server's models keep theirs. "
                'Run it without gpu, on the processor, or later' + (', or on fewer GPUs.' if n > 1 else '.'))
    if why['why'] == 'few':
        return f"It was not run: it asked for {why['n']} GPUs, and there {'is' if why['have'] == 1 else 'are'} only {why['have']} here. Run it on {why['have']}."
    return "It was not run: this server can't read how much of the GPU's memory is free, or which device is which GPU (it has neither NVIDIA's library nor nvidia-smi), so programs may not use the GPU. Run it without gpu, on the processor."
