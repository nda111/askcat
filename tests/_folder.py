"""One folder for all a test run leaves in the temporary folder, removed at its end; and nothing it started goes on after it. Every test here imports this before anything else:

    import _folder  # (first)

The import starts the same test again, below a process that only waits, with TMPDIR set to a new folder of the run's own, so tempfile, npm, the browser and the servers all write there. When the test has ended, passed, failed or stopped by a signal, what it had started and left is ended first (by process id: only what descends from this run), then the folder is deleted (by its exact path), and the run ends as the test did.
Folders of other runs are never looked at. On Linux the process that was started at first is one more, above the one that waits, so when it's killed outright (SIGKILL) the rest is still ended and deleted.

ASKCAT_KEEP_TMP=1 keeps the folder, to look into a failure, and says where it is."""
import ctypes
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

LINUX = sys.platform == 'linux'  # (elsewhere: the folder goes, and the test, but what the test itself left running isn't found)
SIGNALS = [getattr(signal, x) for x in ('SIGINT', 'SIGTERM', 'SIGHUP') if hasattr(signal, x)]
PATIENCE, LIMIT = 5, 20  # seconds: asked to end, then killed; and when it's given up, and said


class Stopped(BaseException): pass


def _prctl(option, value): ctypes.CDLL(None, use_errno=True).prctl(option, value, 0, 0, 0)


def _children():
    """The processes whose parent this one is. They can't be mistaken: a child's number isn't given to another before it's waited for here"""
    out = []
    for p in os.listdir('/proc'):
        if p.isdigit():
            try:
                with open(f'/proc/{p}/stat', 'rb') as f: parent = int(f.read().rpartition(b')')[2].split()[1])
            except (OSError, IndexError, ValueError): continue
            if parent == os.getpid(): out.append(int(p))
    return out


def _wait(child):
    """How the test ended (as Popen.returncode has it). What it left without a parent comes to this process, and is waited for too, so none stays as a zombie"""
    if not LINUX: return child.wait()
    while True:
        pid, status = os.waitpid(-1, 0)
        if pid == child.pid: return os.waitstatus_to_exitcode(status)


def _end(child):
    """Ends all that descends from this process: its children, and as they go, theirs, which come to it then"""
    if not LINUX:
        if child and child.poll() is None:
            child.terminate()
            try: child.wait(PATIENCE)
            except subprocess.TimeoutExpired: child.kill(); child.wait()
        return True
    began, asked = time.monotonic(), set()
    while True:
        try:
            while os.waitpid(-1, os.WNOHANG)[0]: pass
        except ChildProcessError: return True
        late = time.monotonic() - began
        if late > LIMIT: return False
        for p in _children():
            if late > PATIENCE: os.kill(p, signal.SIGKILL)
            elif p not in asked: asked.add(p); os.kill(p, signal.SIGTERM)
        time.sleep(0.02)


def _remove(folder):
    def again(do, path, _):  # (what a test made read-only)
        for x in (os.path.dirname(path), path):
            if x.startswith(folder) and not os.path.islink(x) and os.path.exists(x): os.chmod(x, 0o700)
        if os.path.isdir(path) and not os.path.islink(path): shutil.rmtree(path)
        elif os.path.lexists(path): os.unlink(path)
    try: shutil.rmtree(folder, onerror=again)
    except OSError as e: print(f'The run\'s folder could not be removed: {folder} ({e})', file=sys.stderr, flush=True)


def _above():
    """Goes on in a process below this one. This one passes on what it's sent, and ends as that one does; when this one is gone, that one is sent SIGTERM"""
    me = os.getpid()
    signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)  # (till it's known where to pass them on to)
    if not (below := os.fork()):
        _prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
        if os.getppid() != me: os._exit(1)
        return
    for s in SIGNALS: signal.signal(s, lambda n, _: os.kill(below, n))
    signal.pthread_sigmask(signal.SIG_UNBLOCK, SIGNALS)
    _as(os.waitstatus_to_exitcode(os.waitpid(below, 0)[1]))


def _as(code):
    """Ends as something else did: with its exit code, or by its signal"""
    sys.stdout.flush(); sys.stderr.flush()
    if -code in SIGNALS:
        signal.signal(-code, signal.SIG_DFL)
        os.kill(os.getpid(), -code)
    os._exit(code if code >= 0 else 128 - code)


def _run():
    if LINUX: _above()
    stopped, ending = [], False
    def stop(n, _):
        stopped.append(n)
        if not ending and len(stopped) == 1: raise Stopped
    for s in SIGNALS: signal.signal(s, stop)
    folder, child, code = tempfile.mkdtemp(prefix='askcat-test-'), None, 1
    try:
        if LINUX:
            _prctl(36, 1)  # PR_SET_CHILD_SUBREAPER
            signal.pthread_sigmask(signal.SIG_UNBLOCK, SIGNALS)  # (blocked since _above, so none came before the folder's name was known)
        child = subprocess.Popen([sys.executable, *sys.orig_argv[1:]], env={**os.environ, 'TMPDIR': folder, 'TEMP': folder, 'TMP': folder, 'ASKCAT_TEST_RUN': f'{os.getpid()} {folder}'})
        code = _wait(child)
    except Stopped: pass
    finally:
        ending = True
        if not _end(child): print(f'Still running after the test, and not to be ended: {_children()}', file=sys.stderr, flush=True)
        if os.environ.get('ASKCAT_KEEP_TMP'): print(f'Kept: {folder}', file=sys.stderr, flush=True)
        else: _remove(folder)
    _as(-stopped[0] if stopped else code)


_of = os.environ.pop('ASKCAT_TEST_RUN', '').split(' ', 1)  # (not for what the test starts)
if len(_of) == 2 and _of[0] == str(os.getppid()) and _of[1] == tempfile.gettempdir():
    if LINUX:
        _prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
        if str(os.getppid()) != _of[0]: os._exit(1)
else: _run()
