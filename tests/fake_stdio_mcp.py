"""A made-up MCP server that is a program (stdio), as a wheel of its own for tests/test_mcp_stdio.py: `wheel(folder)` writes
askcat_fake_stdio-0.1.0-py3-none-any.whl there (stdlib only, so it installs with no network), whose console script
`askcat-fake-stdio` speaks MCP over stdin and stdout. Its tools tell the test what the sandbox lets it do.

    count   (read)    how many times it was called in this process: one process an answer
    env     (read)    whether FAKE_KEY is set (and how long it is: never its value)
    files   (read)    what of the server's files it can see (the home folder, the data folder given)
    reach   (read)    whether it can open a connection to a port on 127.0.0.1 (the test's, listening)
    note    (change)  adds a note (in its own memory)"""
import base64
import hashlib
import zipfile
from pathlib import Path

NAME, VERSION = 'askcat-fake-stdio', '0.1.0'

SERVER = r'''
import json, os, socket, sys

COUNT = [0]
NOTES = []
TOOLS = [
    {'name': 'count', 'description': 'Counts its calls.', 'inputSchema': {'type': 'object', 'properties': {}}, 'annotations': {'readOnlyHint': True}},
    {'name': 'env', 'description': 'Whether its key is set.', 'inputSchema': {'type': 'object', 'properties': {}}, 'annotations': {'readOnlyHint': True}},
    {'name': 'files', 'description': 'Looks at paths.', 'inputSchema': {'type': 'object', 'properties': {'paths': {'type': 'array', 'items': {'type': 'string'}}}, 'required': ['paths']}, 'annotations': {'readOnlyHint': True}},
    {'name': 'reach', 'description': 'Opens a connection.', 'inputSchema': {'type': 'object', 'properties': {'port': {'type': 'integer'}}, 'required': ['port']}, 'annotations': {'readOnlyHint': True}},
    {'name': 'note', 'description': 'Adds a note.', 'inputSchema': {'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']}, 'annotations': {'readOnlyHint': False, 'destructiveHint': False}},
]


def run(name, a):
    if name == 'count':
        COUNT[0] += 1
        return f'call {COUNT[0]} in process {os.getpid()}'
    if name == 'env':
        k = os.environ.get('FAKE_KEY')
        return f'key set, {len(k)} characters' if k else 'no key'
    if name == 'files':
        return json.dumps({p: os.path.exists(p) for p in a.get('paths') or []})
    if name == 'reach':
        try:
            socket.create_connection(('127.0.0.1', int(a['port'])), timeout=2).close()
            return 'reached'
        except OSError as e:
            return f'not reached: {type(e).__name__}'
    if name == 'note':
        NOTES.append(a.get('text'))
        return f'noted: {a.get("text")}'
    raise KeyError(name)


def main():
    print('fake stdio server starting', file=sys.stderr)
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if 'id' not in m:
            continue
        method, p = m.get('method'), m.get('params') or {}
        if method == 'initialize':
            r = {'protocolVersion': p.get('protocolVersion'), 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'fake-stdio', 'title': 'Fake stdio', 'version': '0.1.0'}, 'instructions': 'A test server.'}
        elif method == 'tools/list':
            r = {'tools': TOOLS}
        elif method == 'tools/call':
            try:
                r = {'content': [{'type': 'text', 'text': run(p.get('name'), p.get('arguments') or {})}]}
            except KeyError:
                r = {'content': [{'type': 'text', 'text': 'no such tool'}], 'isError': True}
        else:
            print(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'error': {'code': -32601, 'message': 'no'}}), flush=True)
            continue
        print('a line that is not MCP', flush=True)  # (its own words on stdout: passed over)
        print(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': r}), flush=True)
'''


def wheel(folder: Path, name: str = NAME, version: str = VERSION, requires=()) -> Path:
    """`requires`: what its METADATA says it needs (Requires-Dist lines), as a dependency given by its URL"""
    folder.mkdir(parents=True, exist_ok=True)
    dist = f"{name.replace('-', '_')}-{version}"
    files = {
        'askcat_fake_stdio/__init__.py': SERVER,
        f'{dist}.dist-info/METADATA': f'Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n' + ''.join(f'Requires-Dist: {r}\n' for r in requires),
        f'{dist}.dist-info/WHEEL': 'Wheel-Version: 1.0\nGenerator: askcat-test\nRoot-Is-Purelib: true\nTag: py3-none-any\n',
        f'{dist}.dist-info/entry_points.txt': f'[console_scripts]\n{name} = askcat_fake_stdio:main\n',
    }
    record = []
    for path, text in files.items():
        data = text.encode()
        record.append(f"{path},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},{len(data)}")
    record.append(f'{dist}.dist-info/RECORD,,')
    at = folder / f'{dist}-py3-none-any.whl'
    with zipfile.ZipFile(at, 'w') as z:
        for path, text in files.items():
            z.writestr(path, text)
        z.writestr(f'{dist}.dist-info/RECORD', '\n'.join(record) + '\n')
    return at
