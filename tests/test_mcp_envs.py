"""MCP servers that are programs, the parts that need no sandbox (askcat_server/mcpbox.py, sandbox.install_npm): npm's lock checked before
anything is installed from it (only files of registry.npmjs.org, each with its hash; a tarball's address, git, file: or a link refused,
naming the dependency); npm's two steps (resolved with nothing run, then installed from that lock alone, scripts and git off); the
environments' folders by a hash of package and version; one install of a folder at a time, made aside and renamed into place; a record
that isn't the package's made again; an account's environments no saved server uses, at most so many; the programs running at once.
And askcat's own web search and page reading still work (through net.local_client and net.PublicOnly). No network, no npm, no sandbox.
Run: uv run python tests/test_mcp_envs.py"""
import _folder  # (first)
import asyncio, json, os, socket, tempfile, threading, time
from pathlib import Path

import httpx

from askcat_server import mcpbox, net, sandbox, web

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1

GOOD = 'https://registry.npmjs.org/left-pad/-/left-pad-1.3.0.tgz'
SHA = 'sha512-' + 'A' * 86 + '=='
def lock(**more):
    pk = {'': {'name': 'x', 'dependencies': {'@ex/srv': '1.0.0'}},
          'node_modules/@ex/srv': {'version': '1.0.0', 'resolved': 'https://registry.npmjs.org/@ex/srv/-/srv-1.0.0.tgz', 'integrity': SHA},
          'node_modules/left-pad': {'version': '1.3.0', 'resolved': GOOD, 'integrity': SHA}}
    pk.update(more)
    return {'lockfileVersion': 3, 'packages': pk}

# ---------- a7: the lock ----------
ok('a lock of registry packages only, each with its hash: let through', mcpbox.check_lock(lock(), '@ex/srv', '1.0.0') == '')
ok('a bundled dependency (in its parent\'s file): let through', mcpbox.check_lock(lock(**{'node_modules/@ex/srv/node_modules/b': {'version': '1.0.0', 'inBundle': True}}), '@ex/srv', '1.0.0') == '')
for name, entry, says in (
        ('evil', {'version': '1.0.0', 'resolved': 'https://evil.example/evil-1.0.0.tgz', 'integrity': SHA}, 'evil.example'),
        ('tarball', {'version': '1.0.0', 'resolved': 'http://registry.npmjs.org/t/-/t-1.0.0.tgz', 'integrity': SHA}, 'not the npm registry'),
        ('lookalike', {'version': '1.0.0', 'resolved': 'https://registry.npmjs.org.evil.example/l/-/l-1.0.0.tgz', 'integrity': SHA}, 'not the npm registry'),
        ('withuser', {'version': '1.0.0', 'resolved': 'https://me@registry.npmjs.org/w/-/w-1.0.0.tgz', 'integrity': SHA}, 'not the npm registry'),
        ('internal', {'version': '1.0.0', 'resolved': 'https://10.0.0.5/i-1.0.0.tgz', 'integrity': SHA}, 'not the npm registry'),
        ('fromgit', {'version': '1.0.0', 'resolved': 'git+ssh://git@github.com/ex/g.git#abc', 'integrity': SHA}, 'git+ssh'),
        ('fromgithub', {'version': '1.0.0', 'resolved': 'github:ex/g'}, 'github:ex/g'),
        ('fromfile', {'version': '1.0.0', 'resolved': 'file:../f'}, 'file:../f'),
        ('linked', {'resolved': '../l', 'link': True}, 'a link'),
        ('nohash', {'version': '1.0.0', 'resolved': 'https://registry.npmjs.org/n/-/n-1.0.0.tgz'}, 'no hash'),
        ('noresolved', {'version': '1.0.0'}, 'not the npm registry')):
    said = mcpbox.check_lock(lock(**{f'node_modules/{name}': entry}), '@ex/srv', '1.0.0')
    ok(f'a dependency {name}: refused, named', said.startswith(f'the dependency {name} ') and says in said, said)
ok('the package itself at another version: refused', 'did not resolve' in mcpbox.check_lock(lock(), '@ex/srv', '1.0.1'))
ok('an old lock, or none: refused', mcpbox.check_lock({'lockfileVersion': 1, 'dependencies': {}}, '@ex/srv', '1.0.0') != '' and mcpbox.check_lock(None, 'x', '1.0.0') != '')
ok('a lock entry outside node_modules (a workspace folder): refused', 'refused' in mcpbox.check_lock(lock(**{'packages/w': {'version': '1.0.0'}}), '@ex/srv', '1.0.0'))

# ---------- a7: npm's two steps, with npm itself made up ----------
class Box(sandbox.Box):
    def __init__(self, folder):
        super().__init__(folder)
        self.state, self.bwrap, self.no_userns, self.scoped = {'ok': True, 'limits': 'all'}, '/usr/bin/bwrap', False, False
calls = []
def watching(the_lock):
    def _watch(argv, fds, limits, seconds, feed, got, stop, look=lambda: ''):
        npm = argv[argv.index('/usr/bin/npm') + 1:]
        calls.append({'npm': npm, 'net': '--share-net' in argv, 'env': {argv[i + 1]: argv[i + 2] for i, x in enumerate(argv) if x == '--setenv'}})
        folder = Path(argv[argv.index('/venv') - 1])
        if npm[0] == 'install':
            (folder / 'package-lock.json').write_text(json.dumps(the_lock))
        return 0, b'', ''
    return _watch
b = Box(Path(tempfile.mkdtemp()))
b._fd = lambda data, name: os.open(os.devnull, os.O_RDONLY)
b._watch = watching(lock(**{'node_modules/evil': {'version': '1.0.0', 'resolved': 'https://evil.example/evil-1.0.0.tgz', 'integrity': SHA}}))
f1 = Path(tempfile.mkdtemp())
out = b.install_npm('@ex/srv@1.0.0', f1, sandbox.Limits(), check=lambda f: mcpbox.check_lock(json.loads((f / 'package-lock.json').read_text()), '@ex/srv', '1.0.0'))
ok('npm: resolved into a lock only first, with nothing run and git off', calls[0]['npm'][:2] == ['install', '--package-lock-only'] and '--ignore-scripts' in calls[0]['npm'] and '--git=/bin/false' in calls[0]['npm']
   and calls[0]['env'].get('npm_config_git') == '/bin/false' and f'--registry={sandbox.NPM_REGISTRY}' in calls[0]['npm'], calls)
ok('... a lock with a dependency from elsewhere: refused, nothing installed from it', out.why == 'refused' and 'evil' in out.text and len(calls) == 1, (out, calls))
calls.clear()
b._watch = watching(lock())
out = b.install_npm('@ex/srv@1.0.0', Path(tempfile.mkdtemp()), sandbox.Limits(), check=lambda f: mcpbox.check_lock(json.loads((f / 'package-lock.json').read_text()), '@ex/srv', '1.0.0'))
ok('... a good lock: then installed from that lock alone (npm ci), scripts and git off', out.code == 0 and not out.why and len(calls) == 2 and calls[1]['npm'][0] == 'ci' and '--ignore-scripts' in calls[1]['npm']
   and '--git=/bin/false' in calls[1]['npm'] and calls[1]['env'].get('npm_config_ignore_scripts') == 'true', calls)

# ---------- a3: folders by a hash ----------
fb = Box(Path(tempfile.mkdtemp()))
a_, b_ = {'type': 'npm', 'package': '@a_b/c', 'version': '1.0.0'}, {'type': 'npm', 'package': '@a/b_c', 'version': '1.0.0'}
ok('two packages whose names once met in one folder now have their own', mcpbox._home(fb, a_) != mcpbox._home(fb, b_) and mcpbox._home(fb, {**a_, 'version': '1.0.0-1'}) != mcpbox._home(fb, a_))
ok('npm: an environment whose package.json says another package or version is not that package', not mcpbox._metadata_ok(Path(tempfile.mkdtemp()), a_))
d = Path(tempfile.mkdtemp()); (d / 'node_modules' / '@a_b' / 'c').mkdir(parents=True)
(d / 'node_modules' / '@a_b' / 'c' / 'package.json').write_text(json.dumps({'name': '@a_b/c', 'version': '1.0.0'}))
ok('... and one that says it is: is', mcpbox._metadata_ok(d, a_) and not mcpbox._metadata_ok(d, {**a_, 'version': '1.0.1'}))

# ---------- a9: one install of a folder at a time, made aside, renamed into place ----------
SPEC = {'type': 'pypi', 'package': 'askcat-fake-stdio', 'version': '0.1.0'}
installs, seen_inside = [], []
def fake_install(packages, venv, limits, tell=None, stop=None, links=None):
    installs.append(venv)
    seen_inside.append(mcpbox.place(fb, SPEC).exists())
    time.sleep(0.3)
    site = venv / 'lib' / 'python3.13' / 'site-packages' / f"askcat_fake_stdio-{packages[0].split('==')[1]}.dist-info"
    site.mkdir(parents=True)
    (site / 'entry_points.txt').write_text('[console_scripts]\naskcat-fake-stdio = x:main\n')
    (site / 'RECORD').write_text('x\n')
    (venv / 'bin').mkdir()
    (venv / 'bin' / 'askcat-fake-stdio').write_text('#!/bin/sh\n')
    return sandbox.Out(code=0)
fb.install = fake_install
got = []
ts = [threading.Thread(target=lambda u=u: got.append(mcpbox.install(fb, SPEC, sandbox.Limits(), u))) for u in (1, 2, 1)]
[t.start() for t in ts]; [t.join() for t in ts]
ok('three asking at once: installed once, the others given it', len(installs) == 1 and len(got) == 3 and all(g[0] == 'askcat-fake-stdio' for g in got), (installs, got))
ok('... made in a folder of its own, beside, and renamed into place (none there while it was made)', installs[0].name.startswith('.new-') and seen_inside == [False]
   and mcpbox.place(fb, SPEC).is_dir() and not list(mcpbox._home(fb, SPEC).glob('.new-*')), installs)
rec = json.loads((mcpbox.place(fb, SPEC) / 'askcat-ready').read_text())
ok('... with what it installed recorded: each package, its version, a hash (a8)', rec['resolved'] == [{'name': 'askcat_fake_stdio', 'version': '0.1.0', 'hash': rec['resolved'][0]['hash']}] and rec['resolved'][0]['hash'].startswith('sha256-') and rec['by'] == 1 and len(rec['digest']) == 64, rec)
(mcpbox.place(fb, SPEC) / 'askcat-ready').write_text(json.dumps({**rec, 'version': '0.2.0'}))
mcpbox.install(fb, SPEC, sandbox.Limits(), 1)
ok("a record that isn't the package's: made again (a3)", len(installs) == 2, installs)
def failing(packages, venv, limits, tell=None, stop=None, links=None):
    (venv / 'half').mkdir(parents=True)
    return sandbox.Out(code=1, why='failed', text='no')
fb.install = failing
other = {**SPEC, 'version': '0.3.0'}
try: mcpbox.install(fb, other, sandbox.Limits(), 1); raise AssertionError('installed')
except Exception as e: said = str(e)
ok('a failed install: nothing left half made, nothing in place', not mcpbox.place(fb, other).exists() and not list(mcpbox._home(fb, other).glob('.new-*')), said)

# ---------- a6: an account's environments no saved server uses ----------
class DB:
    def __init__(self, rows): self.rows = rows
    def one(self, q, *a): return {'x': 1}
    def q(self, q, *a): return [{'stdio': json.dumps(r)} for r in self.rows]
fb.install = fake_install
for i in range(mcpbox.MOST_LOOSE - 1):
    mcpbox.install(fb, {**SPEC, 'version': f'1.{i}.0'}, sandbox.Limits(), 7, DB([]))
ok("an account's environments counted", mcpbox._loose_of(fb, 7, set()) == mcpbox.MOST_LOOSE - 1)
try: mcpbox.install(fb, {**SPEC, 'version': '2.0.0'}, sandbox.Limits(), 7, DB([])); said = ''
except Exception as e: said = str(e)
ok('... up to MOST_LOOSE (the first one, by account 1, is not its own)', mcpbox._loose_of(fb, 7, set()) == mcpbox.MOST_LOOSE and said == '', said)
try: mcpbox.install(fb, {**SPEC, 'version': '2.1.0'}, sandbox.Limits(), 7, DB([])); said = ''
except Exception as e: said = str(e)
ok('... the next past MOST_LOOSE: refused, saying why', 'no MCP server of yours uses' in said, said)
try: mcpbox.install(fb, {**SPEC, 'version': '2.1.0'}, sandbox.Limits(), 7, DB([{**SPEC, 'version': '1.0.0'}])); said = ''
except Exception as e: said = str(e)
ok('... one of them saved by a server: room again', said == '', said)
for h in mcpbox._home(fb, SPEC).parent.iterdir():
    if h.is_dir():
        (h / 'used').write_text(str(time.time() - (mcpbox.LOOSE_DAYS + 1) * 86400))
n = mcpbox.tidy(fb, DB([{**SPEC, 'version': '1.0.0'}]))
left = sorted(h.name for h in mcpbox._home(fb, SPEC).parent.iterdir() if h.is_dir())
ok('tidied: those no saved server uses, unused for days, deleted; the saved one kept', left == [mcpbox._home(fb, {**SPEC, 'version': '1.0.0'}).name] and n >= 5, (n, left))

# ---------- a5: programs running at once ----------
mcpbox._running.clear()
ok("an account's at once, so many", all(mcpbox._take(3) for _ in range(mcpbox.MOST_EACH)) and not mcpbox._take(3))
ok("the server's at once, so many", all(mcpbox._take(100 + i) for i in range(mcpbox.MOST_RUNNING - mcpbox.MOST_EACH)) and not mcpbox._take(999))
mcpbox._give(3)
ok('given back: room again', mcpbox._take(3))
mcpbox._running.clear()
fb.state['limits'] = 'each'
try: mcpbox.usable(fb); said = ''
except Exception as e: said = str(e)
ok("no systemd's limits of the whole: programs refused", 'systemd' in said, said)
ok('a1: no package has the network, whatever the old list says', mcpbox.net_for(None, SPEC) is False and mcpbox.Proc(fb, SPEC, 'x', {}, sandbox.Limits(), True, 1).net is False)

# ---------- askcat's own web search and page reading: as before ----------
class Search(httpx.AsyncBaseTransport):
    async def handle_async_request(self, r):
        return httpx.Response(200, stream=httpx.ByteStream(json.dumps({'results': [{'url': 'https://example.com/a', 'title': 'A', 'content': 'about a', 'engines': ['x']}]}).encode()), headers={'content-type': 'application/json'})
class Page(httpx.AsyncBaseTransport):
    async def handle_async_request(self, r):
        self.seen = (r.url.host, r.headers['host'], r.extensions.get('sni_hostname'))
        return httpx.Response(200, stream=httpx.ByteStream(('<title>T</title><p>' + 'words here ' * 40 + '</p>').encode()), headers={'content-type': 'text/html; charset=utf-8'})
net.local_transport = Search()
found = asyncio.run(web.search('http://127.0.0.1:9', 'a'))
ok("web search through the admin's SearXNG: still works", [x['url'] for x in found['results']] == ['https://example.com/a'], found)
p_, was = net.PublicOnly(), socket.getaddrinfo
p_.inner = Page(); net.public_transport = p_
socket.getaddrinfo = lambda host, *a, **k: [(2, 1, 6, '', ('93.184.216.34', 443))]
try:
    got_ = asyncio.run(web.page('https://example.com/'))
finally:
    socket.getaddrinfo, net.public_transport, net.local_transport = was, None, None
ok('a page read through net.PublicOnly: still works, sent to the address it checked', got_['title'] == 'T' and p_.inner.seen == ('93.184.216.34', 'example.com', 'example.com'), got_)
print(f'test_mcp_envs: {N[0]} checks passed')
