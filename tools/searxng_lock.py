"""Makes apps/plugin/askcat_server/searxng.json: the SearXNG askcat installs (searx.py), to the byte. Run by whoever makes askcat, when it's to go on to
a newer SearXNG (never by a server): `uv run python tools/searxng_lock.py <a SearXNG folder at that commit>`. Then the real install is tried
(tests/real_searxng.py) before it's released.

What's in it: SearXNG's commit, its archive at GitHub (its SHA-256, and one of what's in it, as GitHub may pack the same files another way), and
each package it needs, at the versions SearXNG names, as PyPI's ready-made wheels: their addresses, sizes and SHA-256s, for the Pythons and the systems
askcat's server runs on."""
import hashlib
import io
import json
import pathlib
import re
import subprocess
import sys
import tarfile
import urllib.request

from packaging.utils import parse_wheel_filename

OUT = pathlib.Path(__file__).resolve().parent.parent / 'apps/plugin/askcat_server/searxng.json'
PYTHONS = ('cp311', 'cp312', 'cp313', 'cp314')
src = pathlib.Path(sys.argv[1])
git = lambda *a: subprocess.run(['git', '-C', str(src), *a], capture_output=True, text=True, check=True).stdout.strip()
get = lambda url: urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'askcat-build'}), timeout=60).read()

commit, when = git('rev-parse', 'HEAD'), git('show', '-s', '--format=%cs')
lock = subprocess.run(['uv', 'pip', 'compile', str(src / 'requirements.txt'), '--universal', '--python-version', '3.11', '--only-binary', ':all:', '-q', '--no-annotate', '--no-header'], capture_output=True, text=True, check=True).stdout
url = f'https://codeload.github.com/searxng/searxng/tar.gz/{commit}'
archive = get(url)


def tree(data: bytes) -> str:
    """(as searx.py's: of each file SearXNG runs from, its path and what's in it)"""
    h = hashlib.sha256()
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as t:
        for m in sorted((m for m in t if m.isreg()), key=lambda m: m.name.split('/', 1)[-1]):
            name = m.name.split('/', 1)[-1]
            if name.startswith('searx/') or name == 'LICENSE':
                h.update(f'{name}\0{hashlib.sha256(t.extractfile(m).read()).hexdigest()}\n'.encode())
    return h.hexdigest()


packages = []
for line in lock.splitlines():
    m = re.match(r'([A-Za-z0-9._-]+)==([^ ;]+)\s*(?:;\s*(.+))?$', line.strip())
    if not m:
        continue
    name, version, marker = m.groups()
    wheels = []
    for f in json.loads(get(f'https://pypi.org/pypi/{name}/{version}/json'))['urls']:
        if f['packagetype'] != 'bdist_wheel' or f['yanked']:
            continue
        tags = parse_wheel_filename(f['filename'])[3]
        # (those a Python or a system askcat's server doesn't run on are left out)
        if any((t.interpreter.startswith('py3') or t.interpreter in PYTHONS or (t.abi == 'abi3' and int(t.interpreter[3:] or 0) <= 11)) and t.abi in ('none', 'abi3', t.interpreter)
               and (t.platform == 'any' or re.search(r'(linux|macosx).*(x86_64|aarch64|arm64|universal2)$|^win_(amd64|arm64)$', t.platform)) for t in tags):
            assert f['url'].startswith('https://files.pythonhosted.org/'), f['url']
            wheels.append({'url': f['url'], 'size': f['size'], 'sha256': f['digests']['sha256']})
    assert wheels, name
    packages.append({'name': name, 'version': version, **({'marker': marker} if marker else {}), 'wheels': wheels})
OUT.write_text(json.dumps({'commit': commit, 'date': when, 'license': 'AGPL-3.0-or-later', 'source': f'https://github.com/searxng/searxng/tree/{commit}',
                           'archive': {'url': url, 'size': len(archive), 'sha256': hashlib.sha256(archive).hexdigest(), 'tree': tree(archive)}, 'packages': packages}, indent=1) + '\n')
print(OUT, commit, len(packages), 'packages', sum(len(p['wheels']) for p in packages), 'wheels', OUT.stat().st_size, 'bytes')
