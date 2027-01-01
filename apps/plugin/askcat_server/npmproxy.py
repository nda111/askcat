"""The only way out for npm as it installs an MCP server's package (sandbox.install_npm): a small proxy on this computer, for that install alone,
that opens a tunnel (HTTP CONNECT) to registry.npmjs.org:443 and to nothing else. npm is told to send everything through it (its proxy and
https-proxy, with nothing passed by); so a dependency at another address (a tarball's URL, a git host) is refused before anything is
fetched from it, as npm resolves the lock and as it installs, whatever the lock says (mcpbox.check_lock looks at it after). The registry's
own address is looked up here, and must be a public one (net._public); plain http, and any other host or port, gets a 403."""
import socket
import threading

from . import net

ALLOWED = {('registry.npmjs.org', 443)}
HEAD_MOST = 8192
SECONDS = 15.0   # (to say where to, and to reach it)
IDLE = 120.0     # (a tunnel with nothing on it this long is closed)


def _resolve(host: str, port: int) -> list[str]:
    return [i[4][0] for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


class Proxy:
    """`with Proxy() as url:` npm's proxy address (http://127.0.0.1:<port>), for as long as the install takes. `refused`: what was asked of
    it and refused, as host:port"""

    def __init__(self, allowed=None, resolve=None, public=None):
        self.allowed = set(allowed or ALLOWED)
        self.resolve, self.public = resolve or _resolve, public or net._public
        self.refused: list[str] = []
        self.sock = None
        self._stop = threading.Event()

    def __enter__(self) -> str:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(('127.0.0.1', 0))
        self.sock.listen(16)
        self.sock.settimeout(0.5)
        threading.Thread(target=self._serve, daemon=True).start()
        return f'http://127.0.0.1:{self.sock.getsockname()[1]}'

    def __exit__(self, *exc):
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass

    def _serve(self):
        while not self._stop.is_set():
            try:
                c, _ = self.sock.accept()
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                return
            threading.Thread(target=self._one, args=(c,), daemon=True).start()

    def _one(self, c: socket.socket):
        up = None
        try:
            c.settimeout(SECONDS)
            head = b''
            while b'\r\n\r\n' not in head:
                d = c.recv(1024)
                if not d:
                    return
                head += d
                if len(head) > HEAD_MOST:
                    return self._no(c, 'too long')
            first = head.split(b'\r\n', 1)[0].decode('latin-1').split()
            if len(first) != 3 or first[0] != 'CONNECT':
                return self._no(c, first[1] if len(first) > 1 else '?')
            host, _, port = first[1].rpartition(':')
            host = host.strip('[]').lower().rstrip('.')
            if not port.isdigit() or (host, int(port)) not in self.allowed:
                return self._no(c, first[1])
            try:
                ips = self.resolve(host, int(port))
            except OSError:
                return self._no(c, first[1], b'502 Bad Gateway')
            if not ips or not all(self.public(ip) for ip in ips):
                return self._no(c, first[1])
            up = socket.create_connection((ips[0], int(port)), timeout=SECONDS)
            c.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
            rest = head.split(b'\r\n\r\n', 1)[1]
            if rest:
                up.sendall(rest)
            c.settimeout(IDLE)
            up.settimeout(IDLE)
            t = threading.Thread(target=self._pipe, args=(up, c), daemon=True)
            t.start()
            self._pipe(c, up)
            t.join(IDLE)
        except OSError:
            pass
        finally:
            for s in (c, up):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass

    def _pipe(self, a: socket.socket, b: socket.socket):
        try:
            while not self._stop.is_set():
                d = a.recv(65536)
                if not d:
                    break
                b.sendall(d)
        except OSError:
            pass
        try:
            b.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def _no(self, c: socket.socket, what: str, status: bytes = b'403 Forbidden'):
        self.refused.append(what)
        try:
            c.sendall(b'HTTP/1.1 ' + status + b'\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
        except OSError:
            pass
