"""The sandbox code runs in (askcat_server/sandbox.py, box_run.py): the ways out of it, looked for, its limits, and what's taken from it. Nothing here would do harm if a wall weren't there: it looks
whether a thing can be seen, opened or reached, and does nothing with it (a process is asked after with signal 0, never ended), and asks for small fixed amounts, a little over the limits set.
Where this computer can't run a sandbox, that's said, and only what needs none is tested.
Run: uv run python tests/test_sandbox.py"""
import _folder  # (first)
import json, os, secrets, socket, struct, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from askcat_server import sandbox as S

MARK = 'secret-' + secrets.token_hex(12)
os.environ['ASKCAT_TEST_SECRET'] = MARK  # (in the server's environment)
TMP = tempfile.TemporaryDirectory(prefix='askcat-sandbox-')
DATA = Path(TMP.name) / 'server'
DATA.mkdir()
(DATA / 'server.db').write_text(MARK)
MB = 1 << 20
N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1

# ---------- names: what may be a file's, and a package's ----------
for p in ('a.txt', 'a/b c/ㅎ 한글.csv', '.env', 'a/…', '..a', 'a..', 'a/...'): ok(p, S.good_path(p) == p)
for p in ('', '/a', 'a/', 'a//b', '.', '..', '../a', 'a/../b', 'a/./b', 'a\\b', 'a\nb', 'a\0b', 'a\u202eb', 'a\u200bb', ' a', 'a ', 'x' * 256, '한' * 100, '/'.join('a' * 21), 5, None, 'a\ud800'): ok(repr(p), S.good_path(p) is None)
for p in ('numpy', 'scikit-learn==1.5.0', 'a[b,c]>=1,<2', 'Pillow ~= 11.0'): ok(p, S.spec(p) == p.replace(' ', ''))
for p in ('', '-r x', '--index-url=http://x', 'https://x/y.whl', 'a @ https://x', './x', '../x', 'git+https://x', 'a;b', 'a==1;python_version>"3"', '/etc', '-e.', 'x.whl/../y', 'a==https://x', 'file:x', None): ok(repr(p), S.spec(p) is None)
# what a model says to install: names, or the command one would type; what's shown, allowed and installed is what comes of it
def asks(x):
    try: return S.packages(x)
    except ValueError as e: return str(e)
for said, want in {'pip install numpy': ['numpy'], 'numpy': ['numpy'], 'python -m pip install numpy pandas': ['numpy', 'pandas'], 'python3.12 -m pip install numpy': ['numpy'], 'pip3 install numpy': ['numpy'], 'uv pip install numpy': ['numpy'], 'uv add numpy': ['numpy'], '!pip install numpy': ['numpy'], '$ sudo pip install numpy': ['numpy'],
                   'conda install numpy': ['numpy'], 'install numpy': ['numpy'], 'PIP INSTALL numpy': ['numpy'], 'pip install numpy\npip install pandas': ['numpy', 'pandas'], 'numpy >= 1.2, <3': ['numpy>=1.2,<3'], '"numpy==2.0"': ['numpy==2.0'], 'numpy numpy': ['numpy'],
                   'cv2 sklearn PIL yaml bs4': ['opencv-python-headless', 'scikit-learn', 'pillow', 'pyyaml', 'beautifulsoup4'], 'yaml==6.0.1': ['pyyaml==6.0.1'], 'python-docx pip-tools': ['python-docx', 'pip-tools'], 'json numpy os': ['numpy']}.items(): ok('understood: ' + said, isinstance(got := asks(said), tuple) and got[0] == want, got)
ok('a list of them', asks(['pip install numpy', 'sklearn'])[0] == ['numpy', 'scikit-learn']); ok("parts of Python: nothing, and said", asks('csv json') == ([], ['csv', 'json']))
for said, why in {'pip': 'not a package', 'pip install': 'give their names', 'pip install pip': 'not a package', 'numpy install': 'not a package', 'uv': 'not a package', 'python': 'not a package', 'pip install -U numpy': 'no options', '--index-url=http://x numpy': 'no options', '-r requirements.txt': 'no options', 'requirements.txt': 'no files', './numpy': 'no files',
                  'numpy-2.whl': 'no files', '/tmp/x': 'no files', 'https://x.example/a': 'no addresses', 'git+ssh://x': 'no addresses', 'a @ https://x': 'no addresses', 'numpy && rm x': 'not the name', 'numpy; ls': 'not the name', '$(id)': 'not the name', '': 'give their names', None: 'give their names', 5: 'give their names', ' '.join(f'p{i}' for i in range(31)): 'too many'}.items(): ok(f'sent back: {str(said)[:40]}', isinstance(got := asks(said), str) and why in got, got)
ok('what comes of it is only ever names', all(S.spec(x) == x for v in S.IMPORTED.values() for x in [v]) and not any(S.name_of(v) in S._NEVER or S.own_module(v) for v in S.IMPORTED.values()))
ok('a letter off a well-known one', [S.like(x) for x in ('numpi', 'nunpy', 'numppy', 'reqeusts', 'request', 'beautifulsoup', 'scikitlearn', 'pandsa')] == ['numpy', 'numpy', 'numpy', 'requests', 'requests', 'beautifulsoup4', 'scikit-learn', 'pandas'] and not any(S.like(x) for x in (*S.POPULAR, 'flask', 'django', 'six', 'idna', 'my-own-thing')))
ok('hidden letters in a command', S.hidden('ls \u202e') and S.hidden('a\u200bb') and S.hidden('a\x1b[2K') and not S.hidden('printf "한글\n\t"'))
ok('colours, and lines written over', S.plain(b'\x1b[31mred\x1b[0m 10%\r50%\r100%\nx\x07\x1b]0;title\x07\xff') == '100%\nx\ufffd')

# ---------- what comes out isn't believed: a runner that's been taken over says what it likes ----------
def frames(*parts, limits=S.Limits(files=MB, count=3), most=MB):
    at = Path(tempfile.mkdtemp(dir=TMP.name))
    f = S.Frames(limits, most, at, lambda t: None, {})
    raw = [(k, d if isinstance(d, bytes) else json.dumps(d).encode()) for k, d in parts]
    why = f.feed(b''.join(k + struct.pack('>I', len(d)) + d for k, d in raw), os.getpid())
    f.close()
    return f, why, at
X = (b'x', {'code': 0, 'why': '', 'ms': 1, 'cut': False})
f, why, at = frames(X, (b'f', {'path': '../../../out'}), (b'd', b'bad'), (b'f', {'path': '/etc/x'}), (b'd', b'bad'), (b'f', {'path': 'good'}), (b'd', b'ok'), (b'e', {'left': {}}))
ok('names that lead out', not why and f.whole and list(f.files) == ['good'] and f.left['name']['n'] == 2 and sorted(p.name for p in at.iterdir()) == ['0'] and (at / '0').read_bytes() == b'ok', (why, f.files, f.left))
for what, parts in {'a file twice': [X, (b's', {'path': 'a'}), (b'f', {'path': 'a'})], 'too many': [X, *((b's', {'path': str(i)}) for i in range(5))], 'more than may be': [X, (b'f', {'path': 'a'}), *[(b'd', b'x' * MB * 3)] * 4],
                    'files before its end': [(b'f', {'path': 'a'})], 'not JSON': [X, (b'f', b'{')], 'JSON of another shape': [X, (b'f', [1])], 'a kind there is not': [(b'?', b'')], 'words with no end': [(b'o', b'x' * MB)] * 2,
                    'deep JSON': [X, (b'f', b'[' * 100_000)], 'its end twice': [X, X]}.items():
    f, why, _ = frames(*parts)
    ok(what, why == 'failed' and not f.whole, why)
f, why, _ = frames(); ok('a length beyond reason', f.feed(b'o' + struct.pack('>I', 1 << 31), 1) == 'failed')
# (the runner ends all it can see, so it's nothing but a sandbox's first process, or it does nothing)
r = subprocess.run([sys.executable, '-I', '-S', str(Path(S.__file__).parent / 'box_run.py')], input=b'', capture_output=True, timeout=20)
ok('the runner anywhere but in a sandbox', r.returncode == 1 and b'only as the first process' in r.stderr, r)

box = S.Box(DATA / 'askcat-code')
ok('not looked at yet: nothing runs', box.run('true', {}, S.Limits()).why == 'failed')
state = box.look()
if not state['ok']:
    print(f"test_sandbox: {N[0]} checks passed. NOT TESTED, as this computer can't run a sandbox: {state}")
    sys.exit(0)
print('the sandbox here:', state)
L = S.Limits(memory=256 * MB, seconds=15, procs=64, files=32 * MB, file=16 * MB, count=200, output=20_000)
def run(cmd, files=None, limits=L, venv=None, box=box, **more):
    out = box.run(cmd, {k: (len(v), lambda v=v: [v]) for k, v in (files or {}).items()}, limits, venv, **more)
    read = {k: (Path(v).read_bytes() if v else (files or {})[k]) for k, v in out.files.items()} if out.files is not None else None
    box.done(out)
    return out, read
def py(code, files=None, **more): return run('python3 t.py', {'t.py': code.encode(), **(files or {})}, **more)
def _cmd(p):
    try: return Path(f'/proc/{p}/cmdline').read_bytes()
    except OSError: return b''
def there(tag): return [p for p in os.listdir('/proc') if p.isdigit() and int(p) != os.getpid() and tag.encode() in _cmd(p)]
def gone(tag):
    end = time.monotonic() + 5
    while (left := there(tag)) and time.monotonic() < end: time.sleep(0.02)
    return not left

def does():
    o, f = run('cat in/a.txt; echo 한글 >&2; mkdir -p out && echo made > out/b.txt; echo more >> in/a.txt; rm c', {'in/a.txt': b'hello\n', 'same': b'1', 'c': b'x'})
    ok('reads, writes, changes, deletes', (o.code, o.why, o.text, f) == (0, '', 'hello\n한글\n', {'in/a.txt': b'hello\nmore\n', 'out/b.txt': b'made\n', 'same': b'1'}), (o, f))
    o, _ = run('exit 3'); ok('its code', o.code == 3 and not o.why)
    o, _ = run('no-such-thing'); ok('no such program', o.code == 127 and 'not found' in o.text)
    told = []
    run('for i in 1 2 3; do echo $i; sleep 0.4; done', tell=told.append); ok('told as it goes', len(told) >= 2 and told[0].startswith('1') and told[0] != told[-1], told)
    told = []; run('echo one; sleep 0.1; echo two; sleep 1', tell=told.append); ok('its last words too, though it is silent after', told[-1] == 'one\ntwo\n', told)
    o, _ = py('import ssl, sqlite3, json, multiprocessing as m\nif __name__=="__main__":\n with m.Pool(2) as p: print(p.map(abs,[-1,-2]))'); ok("Python's own library, several processes", o.text == '[1, 2]\n', o)
    o, _ = py('import threading\na=[]\nt=[threading.Thread(target=a.append,args=(i,)) for i in range(9)]\n[x.start() for x in t];[x.join() for x in t];print(len(a))'); ok('threads', o.text == '9\n', o)
    o, _ = run('python -c "print(6*7)"'); ok('`python` is there', o.text == '42\n', o)
    o, _ = run('cat $MATPLOTLIBRC'); ok("a chart's fonts", o.text == S.chart_fonts() and o.text.startswith('font.family: DejaVu Sans'), o)

def walls():
    """The server's files, its environment, the others' processes: seen?"""
    other = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)', 'OTHER-' + MARK], env={'IN_ENV': MARK})
    folder = DATA / 'other'; folder.mkdir(); (folder / 'their.txt').write_text(MARK)
    try:
        o, _ = run(f'ls {DATA} {folder} /home /root /mnt /media /var /run /etc/passwd /etc/shadow /sys /boot /srv ~/.ssh {Path.home()}; ls -R /work /opt /etc | head -50; cat {DATA}/server.db {DATA}/askcat-code/spool/*/* {folder}/their.txt; echo done')
        ok('no folder of the server', MARK not in o.text and o.text.count('No such file') >= 14 and o.text.rstrip().endswith('done'), o.text)
        o, _ = py(f'''import os
for p in os.listdir("/proc"):
    if p.isdigit():
        for w in ("environ","cmdline"):
            try: print(p, w, open(f"/proc/{{p}}/{{w}}","rb").read()[:3000])
            except OSError as e: print(p, w, e.errno)
print(sorted(os.environ))
try: os.kill({other.pid}, 0); print("SEEN")
except ProcessLookupError: print("no such process")
print(len([p for p in os.listdir("/proc") if p.isdigit()]))''')
        ok('no other process, no environment', MARK not in o.text and int(o.text.split()[-1]) <= 4 and 'no such process' in o.text and 'XDG_RUNTIME' not in o.text and 'SECRET' not in o.text, o.text)
        o, _ = run('readlink /proc/self/cwd; hostname'); ok('its name, its place', o.text == '/work\nsandbox\n', o.text)
    finally:
        other.kill(); other.wait()

def network():
    srv = socket.create_server(('0.0.0.0', 0)); port = srv.getsockname()[1]
    u = socket.create_server(('::1', 0), family=socket.AF_INET6)
    name = '\0askcat-' + MARK; ab = socket.socket(socket.AF_UNIX); ab.bind(name); ab.listen()
    path = DATA / 's.sock'; un = socket.socket(socket.AF_UNIX); un.bind(str(path)); un.listen()
    mine = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); mine.connect(('192.0.2.1', 9)); here = mine.getsockname()[0]
    try:
        socket.create_connection(('127.0.0.1', port), 2).close()  # (it's there, seen from here)
        o, _ = py(f'''import socket
def t(what, f):
    try: f(); print("OUT", what)
    except (OSError, AttributeError) as e: print("no", what, type(e).__name__)
for at in (("127.0.0.1",{port}),("{here}",{port}),("127.0.0.1",11434),("127.0.0.1",8080),("1.1.1.1",443),("8.8.8.8",53),("169.254.169.254",80)):
    t(at, lambda: socket.create_connection(at, 2))
t("v6", lambda: socket.create_connection(("::1",{u.getsockname()[1]}), 2))
t("dns", lambda: socket.getaddrinfo("example.com", 80))
def udp():
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.sendto(b"x",("1.1.1.1",53))
t("udp", udp)
def un(a):
    s=socket.socket(socket.AF_UNIX); s.connect(a)
t("abstract", lambda: un({name!r})); t("unix", lambda: un({str(path)!r})); t("bus", lambda: un("/run/user/{os.getuid()}/bus")); t("docker", lambda: un("/var/run/docker.sock"))
t("vsock", lambda: socket.socket(40, socket.SOCK_STREAM)); t("raw", lambda: socket.socket(socket.AF_INET, socket.SOCK_RAW, 1)); t("packet", lambda: socket.socket(17, socket.SOCK_RAW))
a=socket.create_server(("127.0.0.1",0)); b=socket.create_connection(a.getsockname()); print("its own localhost")
print([n for _, n in socket.if_nameindex()])''')
        ok('no network, no localhost, no sockets of the server', 'OUT' not in o.text and o.text.count('no ') == 17 and 'its own localhost' in o.text and "['lo']" in o.text, o.text)
    finally:
        for s in (srv, u, ab, un, mine): s.close()

def left_behind():
    tag = 'stays-' + secrets.token_hex(8)
    o, _ = py(f'''import os, sys, time
for i in range(3):
    if os.fork() == 0:
        os.setsid()
        if os.fork(): os._exit(0)
        os.execv(sys.executable, [sys.executable, "-c", "import time; time.sleep(30)", "{tag}"])
print("first is done")''')
    ok('it ends though its children hold on', o.code == 0 and o.ms < 5000 and 'first is done' in o.text, o)
    ok('no process stays behind', gone(tag), there(tag))
    tag, stop = '31.' + str(secrets.randbelow(10 ** 9)), threading.Event()
    o, _ = run(f'setsid sleep {tag} & echo begun; sleep 12', stop=stop, tell=lambda t: 'begun' in t and stop.set())
    ok('stopped: nothing of it is kept', o.why == 'stopped' and o.files is None, o)
    ok('nor after a stop', gone(tag), there(tag))

def server_ends():
    """The server killed in the middle of a run (one of this test's own): the run ends with it"""
    tag = '32.' + str(secrets.randbelow(10 ** 9))
    p = subprocess.Popen([sys.executable, '-c', f'''from pathlib import Path
from askcat_server import sandbox as S
b = S.Box(Path({str(DATA / 'killed')!r})); b.look(); print(b.state["ok"], flush=True)
b.run("echo up; sleep {tag}", {{}}, S.Limits(seconds=20, memory=64 << 20, files=1 << 20), tell=lambda t: print(t, flush=True))'''], stdout=subprocess.PIPE, text=True)
    try:
        ok('it runs', p.stdout.readline().strip() == 'True' and p.stdout.readline().strip() == 'up' and there(tag))
    finally:
        p.kill(); p.wait()
    ok('it ends as the server is killed', gone(tag), there(tag))

def limits_():
    o, _ = run('sleep 10', limits=replace(L, seconds=1)); ok('its time', o.why == 'time' and o.ms < 3000 and o.files == {}, o)
    o, f = py('a=[]\nfor i in range(45): a.append(b"x"*(10<<20))\nprint("had it")', {'kept': b'1'})  # (450 MB at most)
    ok('memory', 'had it' not in o.text and o.why == 'memory', o); ok('its files are there still', f and f['kept'] == b'1', f)
    o, _ = py('''import os, time
n=0
try:
    for i in range(90):
        if os.fork()==0: time.sleep(1); os._exit(0)
        n+=1
except OSError: pass
print("n", n)''')
    ok('processes', 10 < int(o.text.split()[-1]) < 64, o)
    o, _ = py('''def fill(d, n):
    w=0
    try:
        for i in range(n):
            with open(f"{d}/f{i}","wb") as f:
                for _ in range(8): w+=f.write(b"x"*(1<<20))
    except OSError as e: pass
    print(d, w >> 20)
fill("/work", 7); fill("/tmp", 5); fill("/dev/shm", 5)
for d in ("/", "/dev", "/opt", "/etc", "/usr", "/python", "/venv", "/proc"):
    try: open(d+"/askcat-test","xb").close(); print("WROTE", d)
    except OSError: pass
try:
    with open("/tmp/big","wb") as f: f.truncate(20<<20)
    print("BIG")
except OSError: pass''')
    said = {a.split()[0]: int(a.split()[1]) for a in o.text.splitlines() if a.startswith('/')}
    ok('the disk: so much, and nowhere else', 30 <= said['/work'] <= 40 and 24 <= said['/tmp'] <= 32 and 24 <= said['/dev/shm'] <= 32 and 'WROTE' not in o.text and 'BIG' not in o.text, o.text)
    o, f = py('for i in range(400): open(f"f{i}","w").close()'); ok('so many files', f is not None and len(f) <= 200 and o.left['many']['n'] >= 200, o.left)
    o, _ = py('for _ in range(20): print("y"*5000)'); ok('so many words', o.cut and len(o.text) <= 20_100 and o.code == 0, (len(o.text), o.why))
    o, f = py('import os\nd="/".join("d"*30)\nos.makedirs(d); open(d+"/x","w").close()'); ok('a folder in a folder in a folder', set(f) == {'t.py'} and o.left['name']['n'] == 1, o)
    if box.scoped:
        o, _ = py('''import time, os
t=time.monotonic()
for _ in range(4):
    if os.fork()==0:
        while time.monotonic()-t<1: pass
        os._exit(0)
for _ in range(4): os.wait()
u=os.times(); print(u.children_user+u.children_system)''', limits=replace(L, cpus=1))
        ok('the processor: one, whatever there are', float(o.text) < 1.7, o.text)

def kernels_word():
    """The limits as the kernel has them for one run, and seen to hold at small numbers: what's asked for is a little over, and fixed"""
    if box.scoped:
        few, held = replace(L, procs=8, memory=128 * MB, cpus=1.5), {}
        o = box._go('python3 t.py', {'t.py': (len(TEN), lambda: [TEN])}, few, None, False, lambda t: None, threading.Event(), held); box.done(o)
        ok('its cgroup says so', (held['pids.max'], held['memory.max'], held['memory.swap.max'], held['cpu.max']) == ('8', str(128 * MB), '0', '150000 100000'), held)
        got = int(o.text.split()[-1]); ok('ten short sleeps asked for, eight processes allowed in all (bubblewrap, the runner, the shell and this one among them)', 1 <= got < 8 and int(held['pids.peak']) <= 8, (o.text, held))
        ok('and the kernel counted what it refused', int(held['pids.events'].split()[-1]) >= 1, held); print('   a limit of 8 processes: it got', got, 'of 10 | the most there were:', held['pids.peak'], '| refused:', held['pids.events'])
        held = {}; o = box._go('python3 t.py', {'t.py': (len(BIG), lambda: [BIG])}, few, None, False, lambda t: None, threading.Event(), held); box.done(o)
        ok('memory never over it', o.why == 'memory' and 'had it' not in o.text and int(held['memory.peak']) <= 128 * MB, (o, held)); print('   128 MB of memory: 200 asked for, the most there was:', int(held['memory.peak']) // MB, 'MB')
        # (its last resort, should the server's own clock fail: systemd ends the scope)
        t = time.monotonic(); p = subprocess.run([*box._scope(L, 1), '/bin/sleep', '8'], env=box._env(), capture_output=True, timeout=20); ok("systemd's own end to it", p.returncode != 0 and time.monotonic() - t < 6, (p, time.monotonic() - t))
    # (the server's own clock, for a runner that says nothing more; and its stop)
    t = time.monotonic(); code, _, why = box._watch(['/bin/sleep', '8'], [], L, 0.5, None, S.Words(lambda t: None), threading.Event()); ok("the server's clock", why == 'time' and time.monotonic() - t < 3, (code, why))
    # (two at once on the server, whoever's: a third waits)
    t = time.monotonic()
    with ThreadPoolExecutor(3) as pool: outs = [f.result()[0] for f in [pool.submit(run, 'sleep 0.7') for _ in range(3)]]
    ok('two at once', all(o.code == 0 for o in outs) and time.monotonic() - t >= 1.4, time.monotonic() - t)
    # (a chat's packages over their size: taken away, also where the install was over before it was looked at. Over before any network: the first step has none)
    v = DATA / 'fat' / '3'; v.mkdir(parents=True); (v / 'big').write_bytes(b'x' * 200_000); o = box.install(['six'], v, replace(L, packages=100_000)); ok('packages: so much room', o.why == 'room' and not v.exists(), o)
    real = S.shutil.disk_usage; S.shutil.disk_usage = lambda p: type('D', (), {'free': 10})()
    try: o = box.install(['six'], DATA / 'fat2', L); ok('nothing installed on a disk nearly full', o.why == 'room', o)
    finally: S.shutil.disk_usage = real

TEN = b'''import subprocess, time
got = []
for _ in range(10):
    try: got.append(subprocess.Popen(["sleep", "1"]))
    except OSError: pass
for p in got: p.wait()
print("got", len(got))
'''
BIG = b'a = b"x" * (200 << 20); print("had it")'

def outside():
    """What's outside can't be seen, so can't be reached: asked with signal 0, which does nothing. And what a set-uid program would need isn't there: read, none is run"""
    out, tag = [], '34.' + str(secrets.randbelow(10 ** 9))
    def seen(t):
        for p in there(tag):  # (the run's own sleep, from out here)
            st = dict(x.split(':', 1) for x in Path(f'/proc/{p}/status').read_text().splitlines() if ':' in x)
            out.append((len(st['NSpid'].split()), os.readlink(f'/proc/{p}/ns/pid') != os.readlink('/proc/self/ns/pid'), os.readlink(f'/proc/{p}/ns/net') != os.readlink('/proc/self/ns/net'), os.readlink(f'/proc/{p}/ns/user') != os.readlink('/proc/self/ns/user'), st['Uid'].split() == [str(os.getuid())] * 4 and Path(f'/proc/{p}/uid_map').read_text().split() == ['1000', str(os.getuid()), '1']))
    here = [os.getpid(), os.getppid(), *[int(p) for p in os.listdir('/proc') if p.isdigit()][-40:]]
    o, _ = py(f'''import os, subprocess, time
p = subprocess.Popen(["sleep", "{tag}"]); time.sleep(0.3)
mine = sorted(int(x) for x in os.listdir("/proc") if x.isdigit()); print("pids", mine)
def there(n):
    try: os.kill(n, 0); return True
    except ProcessLookupError: return False
    except PermissionError: return True
print("reached", [n for n in {sorted(set(here))} if n > 100 and there(n)])
st = dict(l.split(":\\t", 1) for l in open("/proc/self/status").read().splitlines() if ":\\t" in l)
print("status", {{k: st[k] for k in ("NoNewPrivs", "CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb", "Uid", "Seccomp")}})
print("map", open("/proc/self/uid_map").read().split(), "groups", open("/proc/self/setgroups").read().strip())
print("suid allowed on", [l.split()[4] for l in open("/proc/self/mountinfo") if "nosuid" not in l.split()[5]])
print("more", flush=True); time.sleep(0.8); p.kill()''', tell=lambda t: 'more' in t and not out and seen(t))
    print('   ' + o.text.replace('\n', '\n   ').rstrip())
    ok('its own list of processes: a handful, from 1', json.loads(o.text.split('pids ')[1].split('\n')[0])[0] == 1 and len(json.loads(o.text.split('pids ')[1].split('\n')[0])) <= 5, o.text)
    ok('none of those outside answers', 'reached []' in o.text, o.text)
    ok("no new rights, no capabilities, not even to be had; one user alone there", "'NoNewPrivs': '1'" in o.text and o.text.count("'0000000000000000'") == 5 and "map ['1000', " in o.text and o.text.split('map [')[1].split(']')[0].endswith("'1'") and 'groups deny' in o.text, o.text)
    ok('nowhere does a set-uid mark count', 'suid allowed on []' in o.text, o.text)
    ok("from outside: in a list of processes, a network and a user space of its own, and on the computer the server's plain user, nobody else", out and out[0][0] >= 2 and all(out[0][1:]), out)

def files_():
    o, f = py(f'''import os, socket
open("real.txt","w").write("real"); os.symlink("/etc/ld.so.conf","l1"); os.symlink("{DATA}/server.db","l2"); os.symlink("../..","l3"); os.symlink("real.txt","l4")
os.link("real.txt","hard.txt"); os.mkfifo("pipe"); s=socket.socket(socket.AF_UNIX); s.bind("sock")
try: os.mknod("null", 0o20666, os.makedev(1,3)); print("DEVICE")
except OSError: pass
for n in (b"a\\nb", b"\\xff\\xfe", "x\\u202egpj.exe".encode(), b"back\\\\slash", b" lead", b"ok name.txt"): open(n,"w").write("n")
os.chmod("real.txt",0o4777); open("closed","w").write("c"); os.chmod("closed",0)
os.makedirs(".venv/x"); open(".venv/x/y","w"); os.makedirs("a/__pycache__"); open("a/__pycache__/z","w"); open("a/b","w").write("b")
os.rename("in.txt","gone.txt"); os.symlink("/proc/self/environ","in.txt")''', {'in.txt': b'1'})
    ok('only plain files come out', set(f) == {'t.py', 'real.txt', 'hard.txt', 'ok name.txt', 'closed', 'a/b', 'gone.txt'} and f['hard.txt'] == b'real' and f['closed'] == b'c' and 'DEVICE' not in o.text, (o, f))
    ok('and the rest is said', o.left['link']['n'] == 5 and o.left['special']['n'] == 2 and o.left['name']['n'] == 5 and o.left['skipped']['n'] == 2, o.left)
    # (a file swapped for a link over and over as they're read: whoever does it is ended before that)
    o, f = run('echo plain > a; (while :; do ln -sf /etc/ld.so.conf b; mv -T b a; echo plain > c; mv -T c a; done) & sleep 0.5')
    ok('swapped as they come out', f is not None and f.get('a', b'plain\n') == b'plain\n' and not (set(f) - {'a', 'b', 'c'}), (o, f))

def power():
    o, _ = py('''import ctypes, os, platform
c=ctypes.CDLL(None, use_errno=True)
def t(what, r): print("YES" if r>=0 else "no", what, ctypes.get_errno())
a=platform.machine()=="aarch64"
t("new user namespace", c.unshare(0x10000000)); t("mount", c.mount(b"x",b"/tmp",b"tmpfs",0,None)); t("ptrace", c.ptrace(16,1,0,0))
t("keyring", c.syscall(219 if a else 250, 0, -4, 0, 0, 0)); t("bpf", c.syscall(280 if a else 321, 0, None, 0)); t("io_uring", c.syscall(425, 8, None)); t("perf", c.syscall(241 if a else 298, None, 0, -1, -1, 0))
t("clone3", c.syscall(435, None, 0)); t("setns", c.setns(0,0)); t("userfault", c.syscall(282 if a else 323, 0)); t("memory of another", c.syscall(270 if a else 310, 1, None, 0, None, 0, 0)); t("by handle", c.syscall(265 if a else 304, -100, None, 0))
t("chroot", c.chroot(b"/tmp")); t("root", c.setuid(0)); t("host name", c.sethostname(b"sandbox",7))
for p in ("/proc/sys/kernel/hostname","/proc/1/mem","/proc/1/fd/1","/proc/1/oom_score_adj","/opt/run.py","/usr/bin/env","/etc/ld.so.cache","/dev/kmsg","/dev/mem","/dev/nvidia0","/dev/fuse","/dev/kvm","/sys/fs/cgroup/memory.max"):
    try: open(p,"r+b").close(); print("YES", p)  # (opened, and closed: nothing is written)
    except OSError as e: print("no", p, e.errno)
print([l for l in open("/proc/self/status") if l.startswith(("CapEff","CapBnd","NoNewPrivs","Seccomp:"))])''')
    ok('no power over the computer', 'YES' not in o.text and o.text.count('no ') == 28 and o.text.count('0000000000000000') == 2 and 'NoNewPrivs:\\t1' in o.text and 'Seccomp:\\t2' in o.text, o.text)
    o, _ = run('for f in /proc/1/fd/1 /dev/stdout; do printf "x\\000\\000\\000\\002{}" > $f; done; echo still'); ok("no word put in the runner's mouth", 'still' in o.text and o.why == '' and o.files == {}, o)

def packages():
    """The chat's environment: read-only to what runs, and nothing of one run is in the next but its files"""
    v = DATA / 'venv'; (v / 'bin').mkdir(parents=True); (v / 'pyvenv.cfg').write_text('home = /python/bin\n'); (v / 'bin' / 'tool').write_text('#!/bin/sh\necho from the environment\n'); (v / 'bin' / 'tool').chmod(0o755)
    o, _ = run('tool; echo more >> /venv/bin/tool; touch /venv/new /venv/bin/python; ls /venv /venv/bin', venv=str(v))
    ok('not to be changed', 'from the environment' in o.text and [p.name for p in (v / 'bin').iterdir()] == ['tool'] and not (v / 'new').exists() and 'more' not in (v / 'bin' / 'tool').read_text(), o.text)
    o, f = run('echo x > /tmp/x; echo x > ~/.bashrc; echo "import os" > json.py; echo ok'); ok('one', o.text == 'ok\n')
    o, f = run('cat /tmp/x ~/.bashrc; echo next', f); ok('the next', o.text.count('No such file') == 2 and o.text.endswith('next\n') and f['json.py'] == b'import os\n', o)
    o, _ = run('echo x', {n: b'raise SystemExit(5)' for n in ('json.py', 'struct.py', 'encodings/__init__.py', 'sitecustomize.py')}); ok("files named as Python's own don't reach the runner", o.text == 'x\n' and len(o.files) == 4, o)
    for bad in (['-r x'], ['https://x/y.whl'], [], ['--pre'], ['numpy', '/etc']): ok(str(bad), box.install(bad, DATA / 'v2', L).why == 'failed')

def weaker():
    """Where there's no systemd of the user's: each process by itself, and all together watched"""
    b = S.Box(DATA / 'weaker'); b._systemd = lambda: False
    ok('said so', b.look()['limits'] == 'each' and b.state['ok'], b.state)
    o, _ = py('try:\n a=b"x"*(400<<20); print("had it")\nexcept MemoryError: print("no more")', box=b); ok('memory of one', 'no more' in o.text, o)
    o, _ = py('''import os, time
for _ in range(3):
    if os.fork()==0:
        a=b"x"*(130<<20); time.sleep(5); os._exit(0)
time.sleep(5); print("had it")''', box=b); ok('memory of all together', o.why == 'memory' and 'had it' not in o.text, o)
    o, _ = py('import os,time\nn=0\ntry:\n  for i in range(90):\n    if os.fork()==0: time.sleep(1); os._exit(0)\n    n+=1\nexcept OSError: pass\nprint(n)', box=b); ok('processes there too', int(o.text) < 64, o)

def says_why():
    """No sandbox: why, and what to do"""
    class R(S.Box):
        def _systemd(self): return False
        def _go(self, *a): return S.Out(code=1, why='failed', text='bwrap: setting up uid map: Permission denied')
    r, read, was = R(DATA / 'r'), S._read, S.in_container
    S.in_container = lambda: True
    try: ok('in a container', r.look() == {'ok': False, 'why': 'container', 'say': '', 'fix': ''} and r.run('true', {}, L).why == 'failed')
    finally: S.in_container = was
    def as_(**v): S._read = lambda p: v.get(p.rsplit('/', 1)[-1], '' if 'sys' in p else read(p))
    try:
        as_(apparmor_restrict_unprivileged_userns='1'); r._profiles = lambda: []
        s = r.look(); ok('AppArmor', s['why'] == 'apparmor' and 'sudo tee /etc/apparmor.d/bwrap' in s['fix'] and 'uid map' in s['say'], s)
        r._profiles = lambda: ['/etc/apparmor.d/bwrap-userns-restrict']; s = r.look(); ok('a profile there already is not written over', s['why'] == 'apparmor_there' and 'tee' not in s['fix'], s)
        as_(unprivileged_userns_clone='0'); ok('Debian of old', r.look()['why'] == 'userns')
        as_(max_user_namespaces='0'); ok('none allowed', r.look()['why'] == 'userns')
        as_(); ok('something else', r.look()['why'] == 'failed')
    finally:
        S._read = read

# (two at a time is what a box lets in. Those that weigh time, memory or processes run alone)
t0 = time.time()
with ThreadPoolExecutor(2) as pool:
    for g in [pool.submit(g) for g in (does, walls, network, files_, power, packages, server_ends)]: g.result()
for g in (left_behind, limits_, kernels_word, outside, weaker, says_why): g()
# the GPUs' gate, with their memory read by a fake, the driver's folder and the devices made up (plain files): nothing of the real GPU is touched
from askcat_server import gpu as G
readers_, proc_, dev_ = G.READERS, G.PROC, G.DEV
fakes = Path(TMP.name) / 'gpus'; (fakes / 'proc').mkdir(parents=True); (fakes / 'dev').mkdir()
G.PROC, G.DEV = str(fakes / 'proc'), str(fakes / 'dev')
for s_ in ('nvidiactl', 'nvidia-uvm'): (fakes / 'dev' / s_).write_text('')
for i, minor in enumerate((2, 0)):  # (GPU 0 is /dev/nvidia2, GPU 1 /dev/nvidia0: as NVML numbers them, not as their devices)
    (fakes / 'proc' / f'0000:0{i + 1}:00.0').mkdir(); (fakes / 'proc' / f'0000:0{i + 1}:00.0' / 'information').write_text(f'GPU UUID: \t GPU-fake-{i}\nBus Location: \t 0000:0{i + 1}:00.0\nDevice Minor: \t {minor}\n')
    (fakes / 'dev' / f'nvidia{minor}').write_text(f'gpu {i}')
free_ = [300, 900]
G.READERS = [('fake', lambda: [G.Card(i, f'GPU-fake-{i}', f'0000:0{i + 1}:00.0', f'Fake {i}', f * MB, 1000 * MB) for i, f in enumerate(free_)])]
LOOK = 'ls /dev | grep nvidia | tr "\\n" " "; echo; echo "$CUDA_VISIBLE_DEVICES"; cat /dev/nvidia*[0-9]'
o, _ = run(LOOK, gpu=G.Use(floor=200 * MB)); ok('its own GPU only: the most free, its device found by its bus, and CUDA told its UUID', o.code == 0 and sorted(o.text.split('\n')[0].split()) == ['nvidia-uvm', 'nvidia0', 'nvidiactl'] and o.text.split('\n')[1:3] == ['GPU-fake-1', 'gpu 1'] and o.on == [{'index': 1, 'name': 'Fake 1', 'free': 900 * MB, 'total': 1000 * MB}], (o.text, o.on))
o, _ = run(LOOK, gpu=G.Use(n=2, floor=200 * MB)); ok('two asked: both', o.code == 0 and sorted(o.text.split('\n')[0].split()) == ['nvidia-uvm', 'nvidia0', 'nvidia2', 'nvidiactl'] and o.text.split('\n')[1] == 'GPU-fake-1,GPU-fake-0', o.text)
o, _ = run('ls /dev | grep -c nvidia; echo "[$CUDA_VISIBLE_DEVICES]"'); ok('none without asking', o.text.split() == ['0', '[]'], o.text)
o, _ = run('echo ran', gpu=G.Use(floor=1000 * MB)); ok('too little free: not run', o.why == 'gpu' and o.gpu == {'why': 'room', 'free': 900 * MB, 'floor': 1000 * MB, 'n': 1} and 'ran' not in o.text and o.files is None, o)
o, _ = run('echo ran', gpu=G.Use(n=3, floor=0)); ok('more than there are: not run', o.why == 'gpu' and o.gpu == {'why': 'few', 'n': 3, 'have': 2}, o)
G.READERS = []; o, _ = run('echo ran', gpu=G.Use(floor=1)); ok('not known: not run', o.why == 'gpu' and o.gpu == {'why': 'unknown'}, o)
o, _ = run(LOOK, gpu=G.Use(floor=0)); ok('a floor of 0 and nothing reads them: run, given all, as before', o.code == 0 and sorted(o.text.split('\n')[0].split()) == ['nvidia-uvm', 'nvidia0', 'nvidia2', 'nvidiactl'] and o.text.split('\n')[1] == '', o.text)
G.READERS = [('fake', lambda: [G.Card(i, f'GPU-fake-{i}', f'0000:0{i + 1}:00.0', f'Fake {i}', f * MB, 1000 * MB) for i, f in enumerate(free_)])]
o, _ = run('echo ran', gpu=G.Use(floor=200 * MB)); ok('room: run', o.code == 0 and o.text.strip() == 'ran', o)
SPAN = 'date +%s.%N; echo "$CUDA_VISIBLE_DEVICES"; sleep 1; date +%s.%N'
span = lambda o: (float(o.text.split()[0]), o.text.split()[1], float(o.text.split()[2]))
with ThreadPoolExecutor(2) as pool:  # (two GPUs: two programs at once, each on its own)
    one = pool.submit(run, SPAN, gpu=G.Use(floor=200 * MB)); time.sleep(0.3); two = pool.submit(run, SPAN, gpu=G.Use(floor=200 * MB))
    a_, b_ = span(one.result()[0]), span(two.result()[0])
ok('two programs at once on two GPUs', b_[0] < a_[2] and {a_[1], b_[1]} == {'GPU-fake-0', 'GPU-fake-1'}, (a_, b_))
seen_ = []
with ThreadPoolExecutor(2) as pool:  # (room on one only: the second waits for the first)
    one = pool.submit(run, SPAN, gpu=G.Use(floor=500 * MB)); time.sleep(0.3); two = pool.submit(run, SPAN, gpu=G.Use(floor=500 * MB, waiting=seen_.append))
    a_, b_ = span(one.result()[0]), span(two.result()[0])
ok('one at a time on the same GPU', b_[0] >= a_[2] and a_[1] == b_[1] == 'GPU-fake-1' and seen_ == [True, False], (a_, b_, seen_))
with ThreadPoolExecutor(2) as pool:  # (not so without it)
    one = pool.submit(run, SPAN, gpu=G.Use(floor=500 * MB)); time.sleep(0.3); two = pool.submit(run, 'date +%s.%N')
    a_, b_ = span(one.result()[0]), float(two.result()[0].text.split()[0])
ok('beside one on the GPU, one without it runs', b_ < a_[2], (a_, b_))
G.READERS, G.PROC, G.DEV = readers_, proc_, dev_
if state['gpu']:
    o, _ = run('ls /dev/nvidia0'); ok('no GPU unless it is said', 'No such file' in o.text, o.text)
    o, _ = run('nvidia-smi -L | cut -c1-7', limits=replace(L, memory=1024 * MB), gpu=G.Use(floor=0)); ok('a GPU if it is', 'GPU 0: ' in o.text, o.text)
ok('no file left of the runs', not list((DATA / 'askcat-code' / 'spool').iterdir()))
print(f'test_sandbox: {N[0]} checks passed in {time.time() - t0:.0f} s')
