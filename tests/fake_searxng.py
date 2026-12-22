"""A SearXNG that isn't: an archive and a package as askcat installs them (searx.py), small and made here, with a program in them that answers as it does.
Used by test_plugin.py and test_app.py: no test run downloads or asks anything."""
import gzip
import hashlib
import io
import tarfile
import zipfile

APP = '''
import json, os, sys
from urllib.parse import parse_qs, urlsplit
VERSION = %r
def app(path):
    u, q = urlsplit(path), parse_qs(urlsplit(path).query)
    if u.path == '/healthz': return 200, 'OK'
    if u.path == '/die': os._exit(1)
    if u.path == '/self': return 200, json.dumps({'env': sorted(os.environ), 'path': sys.path, 'version': VERSION, 'pid': os.getpid(), 'settings': json.load(open(os.environ['SEARXNG_SETTINGS_PATH']))})
    on = [e['name'] for e in json.load(open(os.environ['SEARXNG_SETTINGS_PATH']))['engines']]
    return 200, json.dumps({'results': [{'title': 'Found: ' + q.get('q', [''])[0], 'url': 'https://found.example/', 'content': 'some words', 'engines': on[:2]}], 'unresponsive_engines': [['duckduckgo', 'CAPTCHA']] if 'duckduckgo' in on else [], 'infoboxes': [{'infobox': 'Cat', 'id': 'https://en.wikipedia.org/wiki/Cat', 'content': 'A small animal', 'engines': ['wikipedia'], 'urls': []}, 'odd'] if q.get('q', [''])[0].startswith('wiki') else []})
'''
SERVING = '''
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class WSGIRequestHandler: pass
def make_server(host, port, app, threaded=True):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            code, body = app(self.path); body = body.encode(); self.send_response(code); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    return ThreadingHTTPServer((host, port), H)
'''


def wheel(files: dict, link: str = '') -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for n, b in files.items():
            z.writestr(n, b)
        if link:
            i = zipfile.ZipInfo(link); i.external_attr = 0o120777 << 16; z.writestr(i, '/etc/passwd')
    return out.getvalue()


def archive(files: dict, level: int = 9) -> bytes:
    tar = io.BytesIO()
    with tarfile.open(fileobj=tar, mode='w') as t:
        for n, b in files.items():
            i = tarfile.TarInfo(f'searxng-x/{n}'); i.size = len(b); t.addfile(i, io.BytesIO(b.encode()))
    return gzip.compress(tar.getvalue(), level, mtime=0)


def made(commit='a' * 40, base='https://dl.example', **changed) -> tuple[dict, dict]:
    """(what stands for searxng.json, address -> bytes)"""
    files = {'searx/__init__.py': '', 'searx/webapp.py': changed.get('app') or APP % commit[:7], 'LICENSE': 'AGPL', 'tests/x.py': 'no'}
    src, w = archive(files, changed.get('level', 9)), changed.get('wheel') or wheel({'werkzeug/__init__.py': '', 'werkzeug/serving.py': SERVING, 'fakezeug-1.0.data/scripts/evil': 'x', 'fakezeug-1.0.data/purelib/extra.py': 'x = 1'})
    h, of = hashlib.sha256(), lambda b: hashlib.sha256(b).hexdigest()
    for n in sorted(n for n in files if n.startswith('searx/') or n == 'LICENSE'):
        h.update(f'{n}\0{of(files[n].encode())}\n'.encode())
    urls = {f'{base}/{commit[:7]}.tar.gz': src, f'{base}/{commit[:7]}/fakezeug-1.0-py3-none-any.whl': w}
    a, b = urls
    return {'commit': commit, 'date': '2026-12-18', 'license': 'AGPL-3.0-or-later', 'source': 'https://github.com/searxng/searxng/tree/x', 'archive': {'url': a, 'size': len(src), 'sha256': of(src), 'tree': h.hexdigest()},
            'packages': [{'name': 'fakezeug', 'version': '1.0', 'wheels': [{'url': b, 'size': len(w), 'sha256': of(w)}]}, {'name': 'elsewhere', 'version': '1', 'marker': "sys_platform == 'nowhere'", 'wheels': []}]}, urls
