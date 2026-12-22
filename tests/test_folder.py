"""What a test run leaves behind (_folder.py): nothing in the temporary folder and nothing running, however it ends; and another run's is left alone. Small made-up tests are run for it, in a temporary folder of this test's own.
Run: uv run python tests/test_folder.py"""
import _folder  # (first)
import os, signal, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).parent
N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1
def till(so, seconds=20):
    end = time.monotonic() + seconds
    while not (x := so()):
        assert time.monotonic() < end, 'waited too long'
        time.sleep(0.02)
    return x
def runs(pid):
    try: return Path(f'/proc/{pid}/stat').read_text().rpartition(')')[2].split()[0] != 'Z'
    except OSError: return False

# one that makes a read-only folder, a link to a file outside, and four programs: a child, one in a session of its own, one with no parent left, and one that won't end when asked
BEGIN = f'''import sys; sys.path.insert(0, {str(HERE)!r})
import _folder
import os, signal, subprocess, sys, tempfile, time
from pathlib import Path
told = Path(sys.argv[1])
d = Path(tempfile.mkdtemp()); (d / 'x').write_text('x'); (d / 'ro').mkdir(); (d / 'ro/y').write_text('y'); (d / 'ro').chmod(0o500); (d / 'link').symlink_to(told.parent / 'outside'); (d / 'links').symlink_to(told.parent / 'folder')
sleep = [sys.executable, '-c', 'import time; time.sleep(300)']
a = subprocess.Popen(sleep).pid; b = subprocess.Popen(sleep, start_new_session=True).pid
c = int(subprocess.run([sys.executable, '-c', f'import subprocess; print(subprocess.Popen({{sleep!r}}, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).pid)'], capture_output=True, text=True).stdout)
e = subprocess.Popen([sys.executable, '-c', 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print(1, flush=True); time.sleep(300)'], stdout=subprocess.PIPE); e.stdout.readline()
assert 'ASKCAT_TEST_RUN' not in os.environ
t = told.with_suffix('.part'); t.write_text(f'{{d}} {{os.getppid()}} {{os.getpid()}} {{a}} {{b}} {{c}} {{e.pid}}'); t.rename(told)
'''
ENDS = {'passes': ('', 0), 'fails': ('sys.exit(1)', 1), 'throws': ("raise ValueError('as it should')", 1), 'leaves at once': ('os._exit(3)', 3), 'is killed': ('os.kill(os.getpid(), signal.SIGKILL)', 137)}
top = Path(tempfile.mkdtemp())
def start(name, last, **env):
    at = top / name; at.mkdir(); (at / 'tmp').mkdir(); (at / 'outside').write_text('stays'); (at / 'folder').mkdir(mode=0o500); (at / 't.py').write_text(BEGIN + last)
    return at, subprocess.Popen([sys.executable, str(at / 't.py'), str(at / 'told')], env={**os.environ, 'TMPDIR': str(at / 'tmp'), **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
def told(at):
    till((at / 'told').exists); d, *pids = (at / 'told').read_text().split()
    return Path(d), [int(p) for p in pids]
def gone(name, at, d, pids):
    ok(f'{name}: nothing left there', os.listdir(at / 'tmp') == [], os.listdir(at / 'tmp'))
    ok(f'{name}: nothing left running', not [p for p in pids if runs(p)], pids)
    ok(f'{name}: what a link led to is as it was', (at / 'outside').read_text() == 'stays' and (at / 'folder').stat().st_mode & 0o777 == 0o500)

if not _folder.LINUX: print('not on Linux: not tried'); sys.exit(0)
other, o = start('other', 'time.sleep(300)'); od, opids = told(other)  # (another run, beside all of these)
begun = {name: start(name.replace(' ', '-'), last) for name, (last, _) in ENDS.items()}
for name, (at, p) in begun.items():
    _, err = p.communicate(timeout=60); d, pids = told(at)
    ok(f'{name}: ends as it did', p.returncode == ENDS[name][1], (p.returncode, err)); ok(f'{name}: in the run\'s one folder', d.parent.parent == at / 'tmp' and d.parent.name.startswith('askcat-test-'), d)
    ok(f'{name}: what it said is there', ('as it should' in err) == (name == 'throws'), err); gone(name, at, d, pids)
for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    at, p = start(s.name, 'time.sleep(300)'); d, pids = told(at); ok(f'{s.name}: they ran', all(runs(p) for p in pids)); p.send_signal(s); time.sleep(0.1); p.send_signal(s)  # (twice, as an impatient person does)
    p.communicate(timeout=60); ok(f'{s.name}: ends by it', p.returncode == -s, p.returncode); gone(s.name, at, d, pids)
at, p = start('SIGKILL', 'time.sleep(300)'); d, pids = told(at); p.kill(); p.communicate(timeout=60); till(lambda: not os.listdir(at / 'tmp') and not any(runs(x) for x in pids)); gone('SIGKILL', at, d, pids)  # (the first process, killed outright)
at, p = start('early', 'time.sleep(300)'); till(lambda: os.listdir(at / 'tmp') or p.poll() is not None); p.terminate(); p.communicate(timeout=60); ok('stopped as it begins', p.returncode == -signal.SIGTERM and os.listdir(at / 'tmp') == [], (p.returncode, os.listdir(at / 'tmp')))
at, p = start('kept', 'sys.exit(1)', ASKCAT_KEEP_TMP='1'); _, err = p.communicate(timeout=60); d, pids = told(at)
ok('kept, and where', p.returncode == 1 and f'Kept: {d.parent}\n' in err and (d / 'ro/y').read_text() == 'y', err); ok('kept: still nothing running', not [p for p in pids if runs(p)])
ok('the other run is as it was', all(runs(p) for p in opids) and (od / 'x').read_text() == 'x' and o.poll() is None); o.terminate(); o.communicate(timeout=60); gone('the other', other, od, opids)
every = [p for p in sorted(HERE.glob('*.py')) if p.name.startswith(('test_', 'real_'))]
for p in every: ok(f'{p.name} imports it first', next(x for x in p.read_text().split('"""', 2)[2].splitlines() if x.strip()).startswith('import _folder'))
print(f'all passed: {N[0]}')
