"""The GPUs' gate for a workspace's programs (askcat_server/gpu.py): each GPU read by NVML or nvidia-smi, matched to its /dev/nvidiaN by the driver's folder (never by its
number), the admin's floor, wait and most, and one program on each GPU at a time, within the server and among servers on one data folder.
No real GPU is touched: nvidia-smi is a fake on PATH, NVML a fake, the driver's folder and /dev fakes, the gate only files' locks.
Run: uv run python tests/test_gpu.py"""
import _folder  # (first)
import os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'apps/plugin'))
from askcat_server import gpu as G

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1

MIB = G.MIB
home = Path(tempfile.mkdtemp(prefix='askcat-gpu-'))
# ---------- the admin's floor, wait and most ----------
ok('by themselves', G.rules(home) == (1024 * MIB, 120) and G.most(home) == 1)
(home / 'config.toml').write_text('[askcat]\ngpu_floor = 2048\ngpu_wait = 5\ngpu_most = 4\n'); ok('from the settings file', G.rules(home) == (2048 * MIB, 5) and G.most(home) == 4)
os.environ['ASKCAT_GPU_FLOOR'] = '300'; os.environ['ASKCAT_GPU_MOST'] = '2'; ok('the environment first', G.rules(home) == (300 * MIB, 5) and G.most(home) == 2); os.environ.pop('ASKCAT_GPU_FLOOR'); os.environ.pop('ASKCAT_GPU_MOST')
for bad in ('-1', '"x"', 'true', '99999999', '1.5'):
    (home / 'config.toml').write_text(f'[askcat]\ngpu_floor = {bad}\n'); ok(f'not a floor: {bad}', G.rules(home)[0] == 1024 * MIB)
for bad in ('0', '17', '"x"', 'true'):
    (home / 'config.toml').write_text(f'[askcat]\ngpu_most = {bad}\n'); ok(f'not a most: {bad}', G.most(home) == 1)
(home / 'config.toml').write_text('[askcat\n'); ok('a broken file: by themselves', G.rules(home) == (1024 * MIB, 120))
(home / 'config.toml').write_text('[askcat]\ngpu_floor = 0\n'); ok('0: no floor', G.rules(home)[0] == 0)

# ---------- the driver's folder and /dev, made up ----------
proc, dev = home / 'proc', home / 'dev'
def machine(gpus: dict, nodes=None, shared=('nvidiactl', 'nvidia-uvm', 'nvidia-uvm-tools', 'nvidia-modeset')):
    """gpus: {bus: (uuid, minor)}: the driver's folder for each, and /dev/nvidia<minor> (or `nodes`, as given)"""
    for d in (proc, dev):
        shutil.rmtree(d, ignore_errors=True); d.mkdir()
    for bus, (uuid, minor) in gpus.items():
        (proc / bus).mkdir()
        (proc / bus / 'information').write_text(f'Model: \t\t NVIDIA Made Up\nIRQ:   \t\t 97\nGPU UUID: \t {uuid}\nVideo BIOS: \t ??.??\nBus Type: \t PCIe\nBus Location: \t {bus}\nDevice Minor: \t {minor}\nGPU Excluded:\t No\n')
    for n in (nodes if nodes is not None else [m for _, m in gpus.values()]):
        (dev / f'nvidia{n}').write_text('')
    for s in shared:
        (dev / s).write_text('')
G.PROC, G.DEV = str(proc), str(dev)
ok('bus ids as the driver names them', G._bus('00000000:2B:00.0') == '0000:2b:00.0' and G._bus('0000:2b:00.0') == '0000:2b:00.0' and G._bus('2B:00.0') == '0000:2b:00.0')

# ---------- reading them: nvidia-smi ----------
fake = home / 'bin'; fake.mkdir()
smi = fake / 'nvidia-smi'
def says(text, code=0): smi.write_text(f'#!/bin/sh\necho "$@" > {home}/smi-args\nprintf \'{text}\'\nexit {code}\n'); smi.chmod(0o755)
path_was, readers_was = os.environ['PATH'], G.READERS
os.environ['PATH'] = str(fake)  # (only the fake: the real nvidia-smi is never asked)
G.READERS = [('nvml', lambda: None), ('nvidia-smi', G._smi)]
machine({'0000:2b:00.0': ('GPU-aaaa', 0)})
says('0, GPU-aaaa, 00000000:2B:00.0, NVIDIA GeForce RTX 3080 Ti, 700, 12288\\n')
m = G.memory(); ok('one, by nvidia-smi', m == {'free': 700 * MIB, 'total': 12288 * MIB, 'how': 'nvidia-smi', 'gpus': 1, 'cards': [{'index': 0, 'name': 'NVIDIA GeForce RTX 3080 Ti', 'free': 700 * MIB, 'total': 12288 * MIB}]}, m)
ok('asked only for what it needs, in plain numbers', (home / 'smi-args').read_text().split() == ['--query-gpu=index,uuid,pci.bus_id,name,memory.free,memory.total', '--format=csv,noheader,nounits'])
how, cs = G.cards(); ok('its device found by its bus', how == 'nvidia-smi' and [(c.index, c.uuid, c.bus, c.minor) for c in cs] == [(0, 'GPU-aaaa', '0000:2b:00.0', 0)], cs)
says('0, GPU-aaaa, 00000000:2B:00.0, A, Name, With, Commas, 700, 12288\\n'); ok('a name with commas in it', G.cards()[1][0].name == 'A, Name, With, Commas')
# (four, numbered by nvidia-smi in another order than their device files: index 0 is /dev/nvidia3, and so on)
machine({'0000:01:00.0': ('GPU-b', 2), '0000:21:00.0': ('GPU-c', 0), '0000:41:00.0': ('GPU-d', 3), '0000:61:00.0': ('GPU-e', 1)})
says('0, GPU-d, 00000000:41:00.0, Four, 9000, 24576\\n1, GPU-b, 00000000:01:00.0, Four, 300, 24576\\n2, GPU-e, 00000000:61:00.0, Four, 20000, 24576\\n3, GPU-c, 00000000:21:00.0, Four, 5000, 24576\\n')
how, cs = G.cards(); ok('four, each with its own device, by bus and never by number', [(c.index, c.minor) for c in cs] == [(0, 3), (1, 2), (2, 1), (3, 0)], [(c.index, c.minor) for c in cs])
ok('the memory: the most free among them, and each', G.memory()['free'] == 20000 * MIB and G.memory()['gpus'] == 4 and [c['free'] for c in G.memory()['cards']] == [9000 * MIB, 300 * MIB, 20000 * MIB, 5000 * MIB])
# (the driver's folder spells the bus otherwise than nvidia-smi: matched by the UUID)
(proc / '0000:41:00.0' / 'information').write_text((proc / '0000:41:00.0' / 'information').read_text().replace('Bus Location: \t 0000:41:00.0', 'Bus Location: \t elsewhere'))
(proc / '0000:41:00.0').rename(proc / 'elsewhere'); ok('by its UUID when the bus is not found', next(c for c in G.cards()[1] if c.uuid == 'GPU-d').minor == 3)
# (a device that isn't there is no device: not given)
(dev / 'nvidia3').unlink(); ok('its device file gone: not known', next(c for c in G.cards()[1] if c.uuid == 'GPU-d').minor is None)
# (no driver folder: one GPU and one node are each other's; two and two aren't told apart)
machine({}, nodes=[0])
says('0, GPU-a, 00000000:2B:00.0, One, 700, 12288\\n'); ok('one and one', G.cards()[1][0].minor == 0)
machine({}, nodes=[0, 1])
says('0, GPU-a, 00000000:2B:00.0, One, 700, 12288\\n1, GPU-b, 00000000:2C:00.0, Two, 700, 12288\\n'); ok('two and two, not told apart: neither given', [c.minor for c in G.cards()[1]] == [None, None])
says('NVIDIA-SMI has failed\\n', 9); ok('it fails: not known', G.memory() is None)
says('[N/A], [N/A]\\n'); ok('it says nothing of it: not known', G.memory() is None)
says('0, GPU-a, x, One, [N/A], [N/A]\\n'); ok('no numbers: not known', G.memory() is None)
smi.unlink(); ok('none there: not known', G.memory() is None)
machine({}, nodes=[0, 1])
G.READERS = [('nvml', lambda: [G.Card(0, 'GPU-n', '0000:2b:00.0', 'N', 10 * MIB, 100 * MIB, 1), G.Card(1, 'GPU-m', '0000:2c:00.0', 'M', 5 * MIB, 100 * MIB, 0)]), ('nvidia-smi', lambda: [G.Card(0, 'x', '', 'x', 1, 1)])]
ok("NVML first, and its own minor numbers where the driver's folder says nothing", G.memory()['how'] == 'nvml' and G.memory()['free'] == 10 * MIB and [c.minor for c in G.cards()[1]] == [1, 0])
G.READERS, os.environ['PATH'] = readers_was, path_was

# ---------- what a program is given ----------
machine({'0000:01:00.0': ('GPU-b', 2), '0000:21:00.0': ('GPU-c', 0)})
c2 = G.Card(1, 'GPU-b', '0000:01:00.0', 'B', 1, 1, 2)
ok('its own device, and the shared ones', sorted(G.nodes_of([c2])) == sorted(str(dev / x) for x in ('nvidia2', 'nvidiactl', 'nvidia-uvm', 'nvidia-uvm-tools', 'nvidia-modeset')), G.nodes_of([c2]))
ok("not the other GPU's", str(dev / 'nvidia0') not in G.nodes_of([c2]))
ok('CUDA told it by its UUID', G.env_of([c2]) == {'CUDA_VISIBLE_DEVICES': 'GPU-b', 'NVIDIA_VISIBLE_DEVICES': 'GPU-b', 'CUDA_DEVICE_ORDER': 'PCI_BUS_ID'})
ok('two of them', G.env_of([c2, G.Card(0, 'GPU-c', '', 'C', 1, 1, 0)])['CUDA_VISIBLE_DEVICES'] == 'GPU-b,GPU-c')
ok('the whole lane: every device, nothing said to CUDA', sorted(G.nodes_of(None)) == sorted(str(dev / x) for x in ('nvidia0', 'nvidia2', 'nvidiactl', 'nvidia-uvm', 'nvidia-uvm-tools', 'nvidia-modeset')) and G.env_of(None) == {})


# ---------- the gate: one program on each GPU ----------
def read_of(free_minor):
    """A made-up machine: (free MiB, minor) for each GPU, numbered in order; read as cards() reads it, matched by bus through the made-up driver's folder"""
    machine({f'0000:{i + 1:02x}:00.0': (f'GPU-{i}', m) for i, (_, m) in enumerate(free_minor)})
    def read():
        bb, _ = G._minors()
        return 'fake', [G.Card(i, f'GPU-{i}', f'0000:{i + 1:02x}:00.0', f'Card {i}', f * MIB, 24576 * MIB, bb.get(f'0000:{i + 1:02x}:00.0')) for i, (f, _) in enumerate(free_minor)]
    return read
U = lambda n=1, floor=1024, wait=5, waiting=lambda on: None: G.Use(n=n, floor=floor * MIB, wait=wait, waiting=waiting)
go = threading.Event()

gate = G.Gate(home / 'box1')
r1 = read_of([(8000, 0)])
a = gate.take(U(), go, r1); ok('one GPU: taken at once', isinstance(a, G.Held) and [c.minor for c in a.cards] == [0])
told = []; t0 = time.monotonic(); b = gate.take(U(wait=0.6, waiting=told.append), go, r1)
ok('one GPU, held: waits, says so, and gives up after its time', b == {'why': 'busy', 'wait': 0} and told == [True, False] and 0.55 < time.monotonic() - t0 < 3, (b, told))
got = []; th = threading.Thread(target=lambda: got.append(gate.take(U(wait=10), go, r1))); th.start(); time.sleep(0.5); gate.give(a); th.join(5)
ok('the other ends: the next takes it', isinstance(got[0], G.Held)); gate.give(got[0])
ok('too little free on the one: said at once', gate.take(U(floor=9000), go, r1) == {'why': 'room', 'free': 8000 * MIB, 'floor': 9000 * MIB, 'n': 1})
x = gate.take(U(floor=0), go, read_of([(0, 0)])); ok('a floor of 0: not looked at', isinstance(x, G.Held)); gate.give(x)
ok('nothing reads them: not known', gate.take(U(), go, lambda: None) == {'why': 'unknown'})
machine({}, nodes=[0, 1]); x = gate.take(U(floor=0), go, lambda: None)
ok("nothing reads them, floor 0: the whole server's one lane, as before", isinstance(x, G.Held) and x.cards is None and gate.take(U(floor=0, wait=0.3), go, lambda: None) == {'why': 'busy', 'wait': 0}); gate.give(x)
ok('read, but none matched to its device: not known', gate.take(U(), go, lambda: ('fake', [G.Card(0, 'GPU-x', 'zz', 'X', 9000 * MIB, 1, None)])) == {'why': 'unknown'})
r1 = read_of([(8000, 0)])
stop = threading.Event(); a = gate.take(U(), go, r1); threading.Timer(0.3, stop.set).start(); ok('stopped while it waits', gate.take(U(wait=30), stop, r1) == 'stopped'); gate.give(a)

# (two GPUs, uneven: the most free first; a second program gets the other, at the same time)
gate = G.Gate(home / 'box2')
r2 = read_of([(3000, 1), (9000, 0)])
a = gate.take(U(), go, r2); ok('two: the one with most free', a.cards[0].index == 1 and a.cards[0].minor == 0, a)
b = gate.take(U(wait=0.3), go, r2); ok('a second program: the other GPU, at once', isinstance(b, G.Held) and b.cards[0].index == 0 and b.cards[0].minor == 1, b)
ok('a third: waits for one of them', gate.take(U(wait=0.3), go, r2) == {'why': 'busy', 'wait': 0})
gate.give(a); c = gate.take(U(wait=0.3), go, r2); ok('one ends: the third has its GPU', isinstance(c, G.Held) and c.cards[0].index == 1); gate.give(b); gate.give(c)
x = gate.take(U(floor=5000), go, r2); ok('room on one only: that one', x.cards[0].index == 1)
ok('and the next waits for it, not for the one without room', gate.take(U(floor=5000, wait=0.3), go, r2) == {'why': 'busy', 'wait': 0}); gate.give(x)
ok('room on neither: said at once, with the most free', gate.take(U(floor=10000), go, r2) == {'why': 'room', 'free': 9000 * MIB, 'floor': 10000 * MIB, 'n': 1})
# (asking for two)
both = gate.take(U(n=2), go, r2); ok('two asked: both, most free first', isinstance(both, G.Held) and [c.index for c in both.cards] == [1, 0])
ok('another wants one: waits for them', gate.take(U(wait=0.3), go, r2) == {'why': 'busy', 'wait': 0}); gate.give(both)
one = gate.take(U(), go, r2)
ok('two asked, one held by another: waits, and holds none meanwhile', gate.take(U(n=2, wait=0.4), go, r2) == {'why': 'busy', 'wait': 0} and isinstance(x := gate.take(U(wait=0.2), go, r2), G.Held)); gate.give(x)
got = []; th = threading.Thread(target=lambda: got.append(gate.take(U(n=2, wait=10), go, r2))); th.start(); time.sleep(0.4); gate.give(one); th.join(5)
ok('the other ends: it has both', isinstance(got[0], G.Held) and len(got[0].cards) == 2); gate.give(got[0])
ok('three asked of two: said at once', gate.take(U(n=3), go, r2) == {'why': 'few', 'n': 3, 'have': 2})
ok('two asked, room on one only: said at once', gate.take(U(n=2, floor=5000), go, r2) == {'why': 'room', 'free': 9000 * MIB, 'floor': 5000 * MIB, 'n': 2})

# (four, one of them with too little free, numbered otherwise than their devices)
gate = G.Gate(home / 'box4')
r4 = read_of([(9000, 3), (300, 2), (20000, 1), (5000, 0)])
held = [gate.take(U(wait=0.2), go, r4) for _ in range(3)]
ok('four: three programs at once, on the three with room, most free first, each its own device', [h.cards[0].index for h in held] == [2, 0, 3] and [h.cards[0].minor for h in held] == [1, 3, 0], held)
ok('a fourth: waits (the one left has too little room)', gate.take(U(wait=0.3), go, r4) == {'why': 'busy', 'wait': 0})
for h in held: gate.give(h)
x = gate.take(U(n=3), go, r4); ok('three asked of four: the three with room', sorted(c.index for c in x.cards) == [0, 2, 3]); gate.give(x)
ok('four asked of four, one without room: said at once', gate.take(U(n=4), go, r4)['why'] == 'room')
x = gate.take(U(n=4, floor=0), go, r4); ok('four asked, floor 0: all four', len(x.cards) == 4); gate.give(x)

# (another server on the same data folder holds one GPU's lane)
gate = G.Gate(home / 'box5')
r2b = read_of([(9000, 0), (8000, 1)])
lockfile = home / 'box5' / 'gpu-GPU-0.lock'; (home / 'box5').mkdir()
child = subprocess.Popen([sys.executable, '-c', f"import fcntl, os, sys; fd = os.open({str(lockfile)!r}, os.O_RDWR | os.O_CREAT); fcntl.flock(fd, fcntl.LOCK_EX); print('held', flush=True); sys.stdin.read()"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
ok('another process holds GPU 0', child.stdout.readline().strip() == 'held')
x = gate.take(U(wait=0.3), go, r2b); ok('so this one is given GPU 1', isinstance(x, G.Held) and x.cards[0].uuid == 'GPU-1', x)
ok('and a second waits', gate.take(U(wait=0.3), go, r2b) == {'why': 'busy', 'wait': 0})
got = []; th = threading.Thread(target=lambda: got.append(gate.take(U(wait=10), go, r2b))); th.start(); time.sleep(0.3); child.stdin.close(); child.wait(5); th.join(5)
ok('and takes GPU 0 once that one ends', isinstance(got[0], G.Held) and got[0].cards[0].uuid == 'GPU-0'); gate.give(got[0]); gate.give(x)
ok('within this one, every lane is free after', all(lk.acquire(blocking=False) for lk in gate._locks.values())); [lk.release() for lk in gate._locks.values()]

# ---------- what the model is told ----------
ok('the words: busy', 'over 120 seconds' in G.words({'why': 'busy', 'wait': 120}))
w = G.words({'why': 'room', 'free': 500 * MIB, 'floor': 1024 * MIB}); ok('the words: room', 'no GPU has enough memory free' in w and 'at most 500 MB' in w and '1024 MB' in w, w)
w = G.words({'why': 'room', 'free': 500 * MIB, 'floor': 1024 * MIB, 'n': 2}); ok('the words: room for two', 'fewer than 2 GPUs' in w and 'fewer GPUs' in w, w)
ok('the words: few', 'asked for 3 GPUs' in G.words({'why': 'few', 'n': 3, 'have': 2}) and 'only 2' in G.words({'why': 'few', 'n': 3, 'have': 2}))
ok('the words: unknown', "can't read" in G.words({'why': 'unknown'}))
shutil.rmtree(home, ignore_errors=True)
print(f'test_gpu: {N[0]} checks passed')
