"""Where askcat may send a request.

A provider an account adds is somewhere on the internet: https, at an address that is public. Its name is looked up as each request is
sent, every address it gives checked, and the request sent to the address checked (the TLS name still the host's, so its certificate is
checked as ever): so no account reaches, through askcat, the server's own computer, its network or its tailnet (the other apps'
servers, the admin's local LLM, a router), not even by a name that changes what it points to between a check and the request.
Redirects aren't followed.

The server's own LLMs are the admin's: at whatever address the admin gives (127.0.0.1, the network), sent to as they are."""
import asyncio
import ipaddress
import os
import re
import unicodedata
import socket
from urllib.parse import urlsplit

import httpx


class AddressError(ValueError):
    pass


INSIDE = ('.local', '.internal', '.lan', '.home.arpa', '.ts.net', '.localhost', '.home', '.corp', '.intranet', '.test', '.invalid', '.onion')
# (what a program of its own needs of the system to start at all: Windows's; nothing else of the server's surroundings is given)
SYSTEM = {k: os.environ[k] for k in ('SYSTEMROOT', 'SystemRoot') if k in os.environ}


def check_base(url: str) -> str:
    """An account's provider address: https, a host, no user or password in it; as kept (no / at the end)."""
    u = urlsplit((url or '').strip())
    if u.scheme != 'https' or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise AddressError('a provider is at an https:// address')
    host = unicodedata.normalize('NFKC', u.hostname).lower().rstrip('.')  # (a name with its root's dot is the same name; letters that stand for others, as them)
    if not host.isascii():  # (a name in other letters is sent as its xn-- form: given so, it's checked as it is)
        raise AddressError('a provider\'s address in plain letters (an international name in its xn-- form)')
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and not _public(str(literal)):
        raise AddressError('not a public address')
    # (an address in another form than four numbers (127.1, 0x7f.0.0.1, 2130706433) is a number to the system, which it reads as one: never
    # a name. A name's last part is never a number)
    labels = host.split('.')
    if literal is None and (not host or '.' not in host or ('.' + host).endswith(INSIDE) or NUMERIC.match(labels[-1]) or all(NUMERIC.match(x) for x in labels)):
        raise AddressError('not a public address')
    return url.strip().rstrip('/')


NUMERIC = re.compile(r'^(?:0x[0-9a-f]*|[0-9]+)\Z')


def check_local(url: str) -> str:
    """The admin's: http or https, a host."""
    u = urlsplit((url or '').strip())
    if u.scheme not in ('http', 'https') or not u.hostname or u.username or u.password:
        raise AddressError('an http:// or https:// address')
    return url.strip().rstrip('/')


def _public(ip: str) -> bool:
    """An address of the internet's own: not this computer's, a network's, or one kept for something else; nor one that carries such an IPv4 address in an IPv6
    one (mapped, 6to4, Teredo, NAT64, the old compatible kind)"""
    a = ipaddress.ip_address(ip.split('%')[0])
    if isinstance(a, ipaddress.IPv6Address):
        n = int(a)
        inner = [a.ipv4_mapped, a.sixtofour, *(a.teredo or ()), ipaddress.IPv4Address(n & 0xffffffff) if n >> 32 == 0x64ff9b << 64 or 0 < n >> 16 < 1 << 16 or n >> 32 == 0 else None]
        if any(x is not None and not _public(str(x)) for x in inner):
            return False
        if a.ipv4_mapped or n >> 32 == 0x64ff9b << 64:  # (NAT64: how a server with IPv6 only reaches the rest)
            return True
        if a in ipaddress.ip_network('64:ff9b:1::/48') or a.is_site_local:
            return False
    return a.is_global and not (a.is_multicast or a.is_reserved or a.is_unspecified or a.is_loopback or a.is_link_local or a.is_private)


class PublicOnly(httpx.AsyncBaseTransport):
    """A transport that sends to public addresses only, each request to an address it has just checked."""

    def __init__(self):
        self.inner = httpx.AsyncHTTPTransport(retries=0)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if request.url.scheme != 'https':
            raise httpx.ConnectError('askcat sends to https only', request=request)
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, request.url.port or 443, type=socket.SOCK_STREAM)
        except OSError as e:
            raise httpx.ConnectError(f'{host} could not be found', request=request) from e
        ips = [i[4][0] for i in infos]
        if not ips or not all(_public(ip) for ip in ips):
            raise httpx.ConnectError(f'{host} is not at a public address', request=request)
        ip = ips[0]
        request.url = request.url.copy_with(host=ip)
        request.headers['Host'] = host if not request.url.port else f'{host}:{request.url.port}'
        request.extensions = {**request.extensions, 'sni_hostname': host}
        return await self.inner.handle_async_request(request)

    async def aclose(self):
        await self.inner.aclose()


# (the tests put a transport of their own here: a fake provider, served in the process)
public_transport: httpx.AsyncBaseTransport | None = None
local_transport: httpx.AsyncBaseTransport | None = None


def public_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=public_transport or PublicOnly(), follow_redirects=False)


def local_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=local_transport or httpx.AsyncHTTPTransport(retries=0), follow_redirects=False)
