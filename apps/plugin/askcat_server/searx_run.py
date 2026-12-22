"""SearXNG, run: a program of its own, started by searx.py with Python's own library and nothing of the server's (python -I -S).

    python -I -S searx_run.py <its program folder> <its state folder>

It listens on this computer only, at a port the system gives it, and writes its address to the state folder. One at a time for a state folder (a lock: another says
so and ends, with 3). It ends as soon as the server that started it does, however that was: the server holds the other end of its stdin."""
import json
import os
import sys
import threading
from pathlib import Path

ANOTHER = 3


def locked(path: Path):
    f = open(path, 'a+b')
    try:
        if os.name == 'nt':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit(ANOTHER)
    return f


def till_the_server_ends():
    try:
        while os.read(0, 1):
            pass
    except OSError:
        pass
    os._exit(0)


def main():
    program, state = Path(sys.argv[1]), Path(sys.argv[2])
    threading.Thread(target=till_the_server_ends, daemon=True).start()
    held = locked(state / 'lock')
    at = state / 'address'
    at.unlink(missing_ok=True)
    if hasattr(os, 'nice'):
        os.nice(10)
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_DATA, (1 << 30, 1 << 30))  # (it takes about 100 MB)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ImportError, ValueError, OSError):
        pass
    sys.path[:0] = [str(program / 'src'), str(program / 'lib')]
    from searx.webapp import app
    from werkzeug.serving import WSGIRequestHandler, make_server
    WSGIRequestHandler.log_request = lambda *a, **k: None  # (what's searched for is written nowhere)
    server = make_server('127.0.0.1', 0, app, threaded=True)
    new = state / 'address.new'
    new.write_text(json.dumps({'port': server.server_port, 'pid': os.getpid()}))
    os.replace(new, at)
    server.serve_forever()
    held.close()


if __name__ == '__main__':
    main()
