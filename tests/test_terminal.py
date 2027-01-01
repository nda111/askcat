"""OpenCode's sessions as the terminal launcher sends them (task 51, way b; askcat_server/terminal.py): PUT /api/askcat/terminal/<id> with an
agent's token, listed, read and deleted by the account only; a folder that's a path refused; the caps (turns, text, sessions an account
keeps); the list's search. Then the launcher itself (apps/cli, built with cargo; skipped, and said, without it) with a stand-in `opencode`,
its sessions sent to this server after its run. A real server on 127.0.0.1:8772: no model, no real key, nothing on the network.
Run: uv run python tests/test_terminal.py"""
import _folder  # (first)
import json, os, shutil, subprocess, tempfile, threading, time
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
os.environ['ASKCAT_OLLAMA_URL'] = 'http://127.0.0.1:9'
os.environ['ASKCAT_IMAGE_URL'] = ''
import httpx, uvicorn
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import terminal

ROOT = Path(__file__).resolve().parents[1]
PORT = 8772
N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1

DATA = Path(tempfile.mkdtemp(prefix='askcat-terminal-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 8192\n')
app = create_app(C.load(str(DATA)), apps=[plugin.app])
srv = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=PORT, log_level='warning', lifespan='on'))
threading.Thread(target=srv.run, daemon=True).start()
end = time.monotonic() + 30
while not srv.started:
    assert time.monotonic() < end, 'the server'
    time.sleep(0.05)
BASE = f'http://127.0.0.1:{PORT}'
SECRET = {'X-Askcat-Secret': 'S' * 43}
web = httpx.Client(base_url=BASE, timeout=30)
web.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
web.patch('/api/askcat/admin', json={'rpm': 0}).raise_for_status()
web.post('/api/core/admin/users', json={'username': 'other', 'password': 'correct horse'}).raise_for_status()
other_web = httpx.Client(base_url=BASE, timeout=30); other_web.post('/api/core/login', json={'username': 'other', 'password': 'correct horse'}).raise_for_status()
tok = web.post('/api/askcat/tokens', json={'name': 'askcat-cli on box'}, headers=SECRET).json()['token']  # (read only: what a sign-in gives by default)
agent = httpx.Client(base_url=BASE, timeout=30, headers={'Authorization': f'Bearer {tok}'})
other = httpx.Client(base_url=BASE, timeout=30, headers={'Authorization': f"Bearer {other_web.post('/api/askcat/tokens', json={'name': 'x'}, headers={'X-Askcat-Secret': 'T' * 43}).json()['token']}"})

def session(**over):
    return {'title': 'Fix the build', 'folder': 'catproj', 'created': 1000.0, 'updated': 2000.0, 'cut': 3,
            'turns': [{'role': 'person', 'text': 'Why does **it** fail?', 'at': 1000.0}, {'role': 'answer', 'text': '[tool: read]\n\nThe *lock* file.', 'at': 1001.0}], **over}

# ---------- put, list, read: the account's own ----------
r = agent.put('/api/askcat/terminal/ses_a1', json=session())
ok("an agent's token (read only) puts one", r.status_code == 200 and r.json() == {'id': 'ses_a1', 'turns': 2}, r.text)
got = web.get('/api/askcat/terminal').json()['sessions']
ok('listed for the browser, without the turns (their number with the cut ones)', got == [{'id': 'ses_a1', 'title': 'Fix the build', 'folder': 'catproj', 'created': 1000.0, 'updated': 2000.0, 'turns': 5}], got)
one = web.get('/api/askcat/terminal/ses_a1').json()
ok('read whole: the turns as sent, what was cut said', one['turns'] == session()['turns'] and one['cut'] == 3 and one['folder'] == 'catproj', one)
ok('the agent reads it too', agent.get('/api/askcat/terminal/ses_a1').json() == one)
ok("another account: not in its list, not to be read, not to be deleted", other.get('/api/askcat/terminal').json()['sessions'] == [] and other.get('/api/askcat/terminal/ses_a1').status_code == 404
   and other.delete('/api/askcat/terminal/ses_a1').status_code == 404 and other_web.get('/api/askcat/terminal/ses_a1').status_code == 404 and web.get('/api/askcat/terminal/ses_a1').status_code == 200)
ok('the same id in another account is its own', other.put('/api/askcat/terminal/ses_a1', json=session(title='Theirs')).status_code == 200
   and web.get('/api/askcat/terminal/ses_a1').json()['title'] == 'Fix the build' and other.get('/api/askcat/terminal/ses_a1').json()['title'] == 'Theirs')
agent.put('/api/askcat/terminal/ses_a1', json=session(title='Fix the build, again', updated=3000.0, turns=session()['turns'][:1], cut=0))
one = web.get('/api/askcat/terminal/ses_a1').json()
ok('sent again: over what was', one['title'] == 'Fix the build, again' and len(one['turns']) == 1 and one['cut'] == 0 and len(web.get('/api/askcat/terminal').json()['sessions']) == 1, one)

# ---------- never a path; only what the launcher sends ----------
for folder in ('/home/someone/catproj', 'work/catproj', 'C:\\Users\\x\\proj', '..\\up'):
    r = agent.put('/api/askcat/terminal/ses_p', json=session(folder=folder))
    ok(f'a folder with a path in it refused: {folder!r}', r.status_code == 400 and 'path' in r.json()['detail'], r.text)
ok('nothing kept of those', web.get('/api/askcat/terminal/ses_p').status_code == 404)
bad = {'an id not like OpenCode\'s': ('ses.x', session()), 'a role not known': ('ses_r', session(turns=[{'role': 'system', 'text': 'x', 'at': 1}])),
       'too many turns': ('ses_t', session(turns=[{'role': 'person', 'text': 'x', 'at': 1}] * (terminal.MAX_TURNS + 1))),
       'a time that is not one': ('ses_n', session(updated='soon')), 'a turn that is not text': ('ses_x', session(turns=[{'role': 'answer', 'text': {'a': 1}, 'at': 1}]))}
for what, (sid, body) in bad.items():
    r = agent.put(f'/api/askcat/terminal/{sid}', json=body)
    ok(f'refused: {what}', r.status_code == 400, r.text)
r = agent.put('/api/askcat/terminal/ses_big', json=session(turns=[{'role': 'answer', 'text': 'é' * 70_000, 'at': 1}, {'role': 'answer', 'text': 'é' * 70_000, 'at': 2}]))
ok('too much text refused (over 256 KB)', r.status_code == 413, r.text)
r = agent.put('/api/askcat/terminal/ses_big', json=session(turns=[{'role': 'answer', 'text': 'é' * 100_000, 'at': 1}]))
ok('200 KB taken', r.status_code == 200, r.text)
agent.delete('/api/askcat/terminal/ses_big')

# ---------- the list's search ----------
agent.put('/api/askcat/terminal/ses_s1', json=session(title='Cats and dogs', updated=4000.0, turns=[{'role': 'person', 'text': 'Where is the purring module kept?', 'at': 1}]))
found = {s['id']: s for s in web.get('/api/askcat/terminal', params={'q': 'Purring'}).json()['sessions']}
ok('searched in their words, a line of where', list(found) == ['ses_s1'] and found['ses_s1']['line'] == 'Where is the purring module kept?', found)
ok('in their titles (no line) and folders', [s['id'] for s in web.get('/api/askcat/terminal', params={'q': 'cats'}).json()['sessions']] == ['ses_s1']
   and web.get('/api/askcat/terminal', params={'q': 'cats'}).json()['sessions'][0]['line'] == '' and len(web.get('/api/askcat/terminal', params={'q': 'catproj'}).json()['sessions']) == 2)
ok('all the words', web.get('/api/askcat/terminal', params={'q': 'purring nothing'}).json()['sessions'] == [])
ok('the newest first', [s['id'] for s in web.get('/api/askcat/terminal').json()['sessions']] == ['ses_s1', 'ses_a1'])

# ---------- deleted: askcat's copy ----------
ok('deleted by the browser', web.delete('/api/askcat/terminal/ses_s1').json() == {'ok': True} and web.get('/api/askcat/terminal/ses_s1').status_code == 404
   and web.delete('/api/askcat/terminal/ses_s1').status_code == 404)

# ---------- at most MOST an account: the ones changed longest ago go ----------
was, terminal.MOST = terminal.MOST, 5
for i in range(7):
    agent.put(f'/api/askcat/terminal/ses_c{i}', json=session(updated=10_000.0 + i))
agent.put('/api/askcat/terminal/ses_old', json=session(updated=1.0))
ids = [s['id'] for s in web.get('/api/askcat/terminal').json()['sessions']]
ok('the cap: the newest kept, and the one just sent, however old', ids == ['ses_c6', 'ses_c5', 'ses_c4', 'ses_c3', 'ses_old'], ids)
ok("the cap is each account's: the other's untouched", [s['id'] for s in other.get('/api/askcat/terminal').json()['sessions']] == ['ses_a1'])
terminal.MOST = was

# ---------- the launcher: OpenCode's sessions sent after its run ----------
CARGO = shutil.which('cargo') or str(Path.home() / '.cargo/bin/cargo')
if Path(CARGO).exists():
    subprocess.run([CARGO, 'build', '--quiet'], cwd=ROOT / 'apps/cli', check=True, env={**os.environ, 'PATH': f"{Path(CARGO).parent}:{os.environ['PATH']}"})
    CLI = ROOT / 'apps/cli/target/debug/askcat'
    HOME = Path(tempfile.mkdtemp(prefix='askcat-cli-')); (HOME / 'proj' / 'mything').mkdir(parents=True)
    (HOME / 'config.json').write_text(json.dumps({'server': BASE, 'token': tok}))
    listed = [{'id': 'ses_cli1', 'title': 'From the terminal', 'created': 5_000_000, 'updated': 9_000_000, 'projectId': 'p', 'directory': str(HOME / 'proj' / 'mything')}]
    export = {'info': {'id': 'ses_cli1', 'title': 'From the terminal'}, 'messages': [
        {'type': 'user', 'time': {'created': 5_000_000}, 'text': 'List my files', 'files': [{'path': str(HOME / 'secret.txt')}]},
        {'type': 'assistant', 'time': {'created': 5_001_000}, 'content': [{'type': 'tool', 'name': 'bash', 'state': {'status': 'completed', 'input': {'command': f'ls {HOME}'}, 'output': 'TOOL OUTPUT'}}, {'type': 'text', 'text': 'Two **files**.'}]}]}
    (HOME / 'list.json').write_text(json.dumps(listed)); (HOME / 'export.json').write_text(json.dumps(export))
    oc = HOME / 'opencode'
    oc.write_text(f'#!/bin/sh\n[ "$1" = --standalone ] && shift\n[ "$1 $2" = "session list" ] && exec cat {HOME}/list.json\n[ "$1 $2" = "session export" ] && exec cat {HOME}/export.json\nexit 0\n'); oc.chmod(0o755)
    env = {**{k: v for k, v in os.environ.items() if not k.startswith('ASKCAT_')}, 'ASKCAT_CONFIG': str(HOME / 'config.json'), 'ASKCAT_OPENCODE': str(oc), 'ASKCAT_MCP': 'true'}
    r = subprocess.run([str(CLI)], cwd=HOME / 'proj' / 'mything', env=env, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    ok('the launcher ran OpenCode, quietly', r.returncode == 0 and "weren't sent" not in r.stderr, (r.returncode, r.stderr))
    one = web.get('/api/askcat/terminal/ses_cli1').json()
    ok('its session here: the folder by its last name, the turns as text, a tool as one line',
       one['folder'] == 'mything' and one['title'] == 'From the terminal' and one['updated'] == 9000.0
       and one['turns'] == [{'role': 'person', 'text': 'List my files', 'at': 5000.0}, {'role': 'answer', 'text': '[tool: bash]\n\nTwo **files**.', 'at': 5001.0}], one)
    ok('nothing of the computer\'s paths, files or tool output', str(HOME) not in json.dumps(one) and 'TOOL OUTPUT' not in json.dumps(one) and 'secret' not in json.dumps(one))
    web.delete('/api/askcat/terminal/ses_cli1')
    subprocess.run([str(CLI)], cwd=HOME / 'proj' / 'mything', env=env, capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    ok('deleted here, not sent again till it changes in OpenCode', web.get('/api/askcat/terminal/ses_cli1').status_code == 404)
    listed[0]['updated'] = 9_500_000; (HOME / 'list.json').write_text(json.dumps(listed))
    subprocess.run([str(CLI)], cwd=HOME / 'proj' / 'mything', env=env, capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    ok('changed there: sent again', web.get('/api/askcat/terminal/ses_cli1').json()['updated'] == 9500.0)
else:
    print('(no cargo: the launcher is not tried)')

srv.should_exit = True
print(f'test_terminal: {N[0]} checks passed')
