"""Inside the sandbox (sandbox.py), the first process there: it puts the workspace's files in place as they come down its stdin, runs the one command, ends all that's left of it, and
sends back what the command said and the files as they then are. Run by the Python the packages can't touch, with Python's own library alone (python -I -S).

Nothing it says is believed outside: the command runs beside it as the same user. What it gives is a list of names and bytes, and sandbox.py takes no more of it than that."""
import ctypes
import json
import os
import resource
import select
import signal
import stat
import struct
import sys
import time

WORK = '/work'


def need(f, n: int) -> bytes:
    out = b''
    while len(out) < n:
        more = f.read(min(1 << 20, n - len(out)))
        if not more:
            os._exit(9)  # (the server is gone)
        out += more
    return out


def say(kind: bytes, data=b''):
    if not isinstance(data, (bytes, memoryview)):
        data = json.dumps(data).encode()
    sys.stdout.buffer.write(kind + struct.pack('>I', len(data)))
    sys.stdout.buffer.write(data)


def limit(what, most: int):
    try:
        hard = resource.getrlimit(what)[1]
        most = most if hard == resource.RLIM_INFINITY else min(most, hard)
        resource.setrlimit(what, (most, most))
    except (ValueError, OSError):
        pass


def started(ask: dict):
    """The command, as a child of its own session, with nothing open but what it says. (its process, where what it says is read)"""
    r, w = os.pipe()
    pid = os.fork()
    if pid:
        os.close(w)
        return pid, r
    try:
        os.setsid()
        null = os.open('/dev/null', os.O_RDONLY)
        os.dup2(null, 0), os.dup2(w, 1), os.dup2(w, 2)
        os.closerange(3, 4096)
        try:
            with open('/proc/self/oom_score_adj', 'w') as f:  # (out of memory: this goes first)
                f.write('1000')
        except OSError:
            pass
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        shell = '/bin/bash' if os.path.exists('/bin/bash') else '/bin/sh'
        os.chdir(WORK)
        os.execve(shell, [shell, '-c', ask['command']], dict(os.environ))
    except BaseException as e:
        os.write(2, f'could not be started: {e}'.encode())
    os._exit(127)


def end_all():
    """Every other process here, however it was started: none is left to change a file while they're sent. (`here`: the sandbox, whose first process this is. Anywhere else it would be the
    person's own programs: never)"""
    if os.getpid() != 1:
        os._exit(9)
    while True:
        try:
            os.kill(-1, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            while True:
                if os.waitpid(-1, os.WNOHANG)[0] == 0:
                    time.sleep(0.005)
                    break
        except ChildProcessError:
            return


def mark(s):
    return s.st_ino, s.st_size, s.st_ctime_ns, s.st_mode


def main():
    if os.getpid() != 1:
        sys.exit('only as the first process of a sandbox')
    inp = sys.stdin.buffer
    ask = json.loads(need(inp, struct.unpack('>I', need(inp, 4))[0]))
    try:
        ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)  # (PR_SET_DUMPABLE: the command can't look into this process, nor write to what it has open)
    except Exception:
        pass
    limit(resource.RLIMIT_CORE, 0)
    limit(resource.RLIMIT_NOFILE, 1024)
    limit(resource.RLIMIT_FSIZE, ask['most_file'])
    if ask.get('each'):  # (no cgroup: what can be held to of each process by itself)
        limit(resource.RLIMIT_NPROC, ask['procs'])
        limit(resource.RLIMIT_AS, ask['memory'])
    was = {}
    for path, size in ask['files']:
        at = os.path.join(WORK, path)
        os.makedirs(os.path.dirname(at), exist_ok=True)
        with open(at, 'xb') as f:
            left = size
            while left:
                b = need(inp, min(left, 1 << 20))
                f.write(b)
                left -= len(b)
        was[path] = mark(os.lstat(at))
    say(b'b')
    sys.stdout.buffer.flush()

    began, why, code, sent, cut = time.monotonic(), '', None, 0, False
    pid, r = started(ask)
    os.set_blocking(r, False)

    def drain():
        nonlocal sent, cut
        for _ in range(64):
            try:
                b = os.read(r, 65536)
            except OSError:
                return
            if not b:
                return
            room = ask['output'] - sent
            if len(b) > room:
                cut = True
            if room > 0:
                say(b'o', b[:room])
                sent += min(len(b), room)
        sys.stdout.buffer.flush()

    while code is None:
        select.select([r], [], [], 0.05)
        drain()
        sys.stdout.buffer.flush()
        try:
            while True:
                gone, how = os.waitpid(-1, os.WNOHANG)
                if not gone:
                    break
                if gone == pid:
                    code = os.waitstatus_to_exitcode(how)
        except ChildProcessError:
            code = 127 if code is None else code
        if code is None and time.monotonic() - began > ask['seconds']:
            why, code = 'time', -9
    ms = int((time.monotonic() - began) * 1000)
    end_all()
    drain()
    say(b'x', {'code': code, 'why': why, 'ms': ms, 'cut': cut})
    sys.stdout.buffer.flush()

    # what there is now: plain files only (no link is followed, no device or pipe opened), and of those that weren't touched, only that
    left, total, count = {}, 0, 0

    def out(reason, path):
        left.setdefault(reason, []).append(path)

    def walk(folder):
        nonlocal total, count
        try:
            with os.scandir(folder or b'.') as it:
                rows = sorted(it, key=lambda e: e.name)
        except OSError:
            return
        for e in rows:
            path = os.path.join(folder, e.name) if folder else e.name
            try:
                name = path.decode('utf-8')
                s = e.stat(follow_symlinks=False)
            except UnicodeDecodeError:
                out('name', path.decode('utf-8', 'replace'))
                continue
            except OSError:
                continue
            if stat.S_ISDIR(s.st_mode):
                if e.name.decode('utf-8') in ask['skip']:
                    out('skipped', name)
                elif name.count('/') < 20:
                    walk(path)
                else:
                    out('name', name)
            elif stat.S_ISLNK(s.st_mode):
                out('link', name)
            elif not stat.S_ISREG(s.st_mode):
                out('special', name)
            elif count >= ask['count'] or total + s.st_size > ask['most']:
                out('many', name)
            elif was.get(name) == mark(s):
                count, total = count + 1, total + s.st_size
                say(b's', {'path': name})
            else:
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                except OSError:
                    os.chmod(path, 0o600, follow_symlinks=True)
                    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with open(fd, 'rb') as f:
                    count, total = count + 1, total + s.st_size
                    say(b'f', {'path': name})
                    while b := f.read(1 << 20):
                        say(b'd', b)
    sys.setrecursionlimit(5000)
    os.chdir(WORK)
    walk(b'')
    say(b'e', {'left': {k: {'n': len(v), 'some': v[:20]} for k, v in left.items()}})
    sys.stdout.buffer.flush()


def ready(venv: str, python: str):
    """The environment made, or after an install its programs pointed at it (uv, which never runs the environment's own Python, writes that Python's path in them)"""
    os.makedirs(f'{venv}/bin', exist_ok=True)
    with open(f'{venv}/pyvenv.cfg', 'w') as f:
        f.write(f'home = {os.path.dirname(python)}\ninclude-system-site-packages = false\nversion = {sys.version.split()[0]}\n')
    for n in ('python', 'python3'):
        if os.path.lexists(f'{venv}/bin/{n}'):
            os.unlink(f'{venv}/bin/{n}')
        os.symlink(python, f'{venv}/bin/{n}')
    for e in os.scandir(f'{venv}/bin'):
        if e.is_file(follow_symlinks=False) and e.stat().st_size < 1 << 20:
            with open(e.path, 'rb') as f:
                text = f.read()
            if text.startswith(b'#!' + python.encode()):
                with open(e.path, 'wb') as f:
                    f.write(b'#!' + venv.encode() + b'/bin/python' + text[2 + len(python):])


if __name__ == '__main__':
    ready(*sys.argv[2:4]) if sys.argv[1:2] == ['ready'] else main()
