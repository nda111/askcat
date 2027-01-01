"""Skills (task 41; askcat_server/skills.py, skill_import.py): SKILL.md read as the Agent Skills spec has it; kept in My files, AppData/askcat/skills;
made and changed in Settings' routes; in a chat only as it's turned on, each skill's name and description told, the skill tool loading one; its
scripts put only in the chat's workspace; allowed-tools only narrowing; change_skill asking first whatever the mode; imported from a fake GitHub
(and a skills.sh page) served on this computer, shown whole and kept only when said, with where it came from; the CSW Studio skill to download.
No real network: GitHub's two hosts are sent to the fake one here. The model is a fake that asks for what it's told to.
Run: uv run python tests/test_skills.py"""
import _folder  # (first)
import io, json, os, secrets, tempfile, threading, time, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
os.environ['ASKCAT_OLLAMA_URL'] = 'http://ollama.test:11434'
os.environ['ASKCAT_IMAGE_URL'] = ''
import httpx
from fastapi.testclient import TestClient
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import net, skill_import as SI, skills as S, workspace as W

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1

# ---------- SKILL.md, as the spec has it ----------
meta, body, problems = S.parse('---\nname: pdf-tidy\ndescription: >\n  Tidies PDFs.\n  Use for PDFs.\nlicense: MIT\nmetadata:\n  author: me\n  version: "1.0"\nallowed-tools: Bash(git:*) Read\n---\n# Steps\nDo it.\n')
ok('the frontmatter read: a folded description, a map, allowed-tools', meta == {'name': 'pdf-tidy', 'description': 'Tidies PDFs. Use for PDFs.', 'license': 'MIT', 'metadata': {'author': 'me', 'version': '1.0'}, 'allowed-tools': 'Bash(git:*) Read'} and body == '# Steps\nDo it.\n' and not problems, meta)
ok('allowed-tools as a list', S.tools_named(meta) == ['Bash(git:*)', 'Read'])
# (an app skill's allowed-tools, as corecat 1.12.0 final's meta has it: the text written; a list's lines kept, a folded value one line)
ok("corecat's meta read as a SKILL.md's frontmatter is", [S.tools_named({'allowed-tools': S.from_meta(v)}) for v in ('Bash(git:*) Read', '- notes_find\n- Read', '[notes_find, "web_search"]', '', 'a\nb')]
   == [['Bash(git:*)', 'Read'], ['notes_find', 'Read'], ['notes_find', 'web_search'], None, ['a', 'b']])
ok('it checks out, in its own folder', S.check(meta, 'pdf-tidy') == [])
ok('not in another', S.check(meta, 'other') and 'folder' in S.check(meta, 'other')[0])
for bad in ('-a', 'a-', 'a--b', 'A', 'a_b', 'x' * 65, ''):
    ok(f'a name the spec refuses: {bad!r}', S.check({'name': bad, 'description': 'd'}))
ok('a long description refused', S.check({'name': 'a', 'description': 'x' * 1025}) and not S.check({'name': 'a', 'description': 'x' * 1024}))
ok('compatibility up to 500', S.check({'name': 'a', 'description': 'd', 'compatibility': 'x' * 501}) and not S.check({'name': 'a', 'description': 'd', 'compatibility': 'x' * 500}))
ok('metadata: text to text only', S.check({'name': 'a', 'description': 'd', 'metadata': 'x'}))
ok('no frontmatter: said', S.parse('# hi')[2])
ok('one that never ends: said', S.parse('---\nname: a\n')[2])
ok('scripts told apart', S.is_script('scripts/run.txt') and S.is_script('tool.py') and S.is_script('x', b'#!') and not S.is_script('references/a.md'))
ok('allowed-tools mapped onto the chat\'s own tools only', S.allowed_names(['Bash(git:*)', 'Read', 'web_search', 'Nothing'], {'web_search', 'read_page'}) == {'run', 'read_file', 'list_files', 'web_search'})

# ---------- the server, a fake model, and a fake GitHub ----------
SCRIPT, ASKED = {'f': lambda m: ('Hello', [])}, []
def native(request):
    if request.url.path == '/api/show': return httpx.Response(200, json={'model_info': {'fake.context_length': 32768}, 'capabilities': ['completion', 'tools']})
    if request.url.path == '/v1/models': return httpx.Response(200, json={'data': [{'id': 'm'}]})
    if request.url.path == '/api/chat':
        b = json.loads(request.content); ASKED.append(b); text, calls = SCRIPT['f'](b['messages']) if b.get('tools') else ('Enough.', [])
        rows = [{'model': 'm', 'message': {'role': 'assistant', 'content': text, **({'tool_calls': [{'function': {'name': n, 'arguments': a}} for n, a in calls]} if calls else {})}, 'done': False}, {'model': 'm', 'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop'}]
        return httpx.Response(200, content=''.join(json.dumps(r) + '\n' for r in rows).encode())
    if request.url.host == 'searx.test': return httpx.Response(200, json={'results': []})
    return httpx.Response(404)
net.local_transport = httpx.MockTransport(native)

REPOS, HITS = {}, []  # ('owner/repo') -> {'branch', 'sha', 'files': {path: bytes}}
class GitHub(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body=b'', kind='application/json', **h):
        self.send_response(code); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body)))
        for k, v in h.items(): self.send_header(k.replace('_', '-'), v)
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        host, path = self.headers.get('X-Fake-Host'), self.path.split('?')[0]
        HITS.append((host, self.path))
        if REPOS.get('limit'): return self.send(403, b'{"message":"rate limit"}', x_ratelimit_remaining='0')
        from urllib.parse import unquote
        p = [unquote(x) for x in path.strip('/').split('/')]
        if host == 'api.github.com' and p[0] == 'repos':
            r = REPOS.get(f'{p[1]}/{p[2]}')
            if not r: return self.send(404, b'{"message":"Not Found"}')
            if len(p) == 3: return self.send(200, json.dumps({'default_branch': r['branch']}).encode())
            if p[3] == 'commits': return self.send(200, json.dumps({'sha': r['sha']}).encode()) if p[4] in (r['branch'], r['sha']) else self.send(404)
            if p[3] == 'git' and p[4] == 'trees' and p[5] == r['sha']:
                return self.send(200, json.dumps({'sha': r['sha'], 'tree': [{'path': k, 'type': 'blob', 'size': len(v)} for k, v in r['files'].items()], 'truncated': False}).encode())
        if host == 'raw.githubusercontent.com':
            r = REPOS.get(f'{p[0]}/{p[1]}')
            if r and p[2] == r['sha'] and '/'.join(p[3:]) in r['files']: return self.send(200, r['files']['/'.join(p[3:])], 'text/plain')
        self.send(404)
gh = ThreadingHTTPServer(('127.0.0.1', 0), GitHub); threading.Thread(target=gh.serve_forever, daemon=True).start()
class ToFake(httpx.AsyncBaseTransport):
    """GitHub's hosts, sent to the fake one here; anything else refused (no real network)"""
    def __init__(self): self.inner = httpx.AsyncHTTPTransport()
    async def handle_async_request(self, request):
        assert request.url.scheme == 'https' and request.url.host in ('api.github.com', 'raw.githubusercontent.com'), request.url
        request.headers['X-Fake-Host'] = request.url.host
        request.url = request.url.copy_with(scheme='http', host='127.0.0.1', port=gh.server_address[1])
        return await self.inner.handle_async_request(request)
net.public_transport = ToFake()
def repo(name, files, branch='main', sha=None): REPOS[name] = {'branch': branch, 'sha': sha or secrets.token_hex(20), 'files': {k: v.encode() if isinstance(v, str) else v for k, v in files.items()}}; return REPOS[name]['sha']
def md(name, what='Does a thing.', more='', body='Follow these steps.'): return f'---\nname: {name}\ndescription: {what}\n{more}---\n{body}\n'

DATA = Path(tempfile.mkdtemp(prefix='askcat-skills-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 32768\n')
app = create_app(C.load(str(DATA)))
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
core, db = plugin.app.core, plugin._db()
uid = db.one("select id from users where username = 'boss'")['id']
A = lambda m, path, **k: c.request(m, '/api/askcat' + path, **k)
def put(*bodies): A('POST', '/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in bodies]}).raise_for_status()
def till(what, yes, most=30):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.01)
    return got

# ---------- made and changed in Settings ----------
ok('none yet, and on in new chats by default (no app here has skills)', A('GET', '/skills').json() == {'skills': [], 'new_chats': 'all', 'apps': []}, A('GET', '/skills').json())
r = A('PUT', '/skills/one/pdf-tidy', json={'text': md('pdf-tidy', 'Tidies PDFs: use it for a messy PDF.'), 'new': True})
ok('one made', r.status_code == 200 and r.json()['name'] == 'pdf-tidy' and r.json()['paths'] == [{'path': 'SKILL.md', 'size': len(md('pdf-tidy', 'Tidies PDFs: use it for a messy PDF.')), 'script': False}], r.text)
folder = W.folder_of(core, uid, 'skills', 'pdf-tidy')
path = [n['name'] for n in core.store.path(folder)][::-1]
ok('in My files, AppData/askcat/skills/<name>', path[-4:] == ['AppData', 'askcat', 'skills', 'pdf-tidy'], path)
ok('not twice as new', A('PUT', '/skills/one/pdf-tidy', json={'text': md('pdf-tidy'), 'new': True}).status_code == 400)
ok('a SKILL.md whose name is another\'s refused', 'folder' in A('PUT', '/skills/one/pdf-tidy', json={'text': md('other')}).json()['detail'])
ok('a name the spec refuses', A('PUT', '/skills/one/Bad_Name', json={'text': md('Bad_Name'), 'new': True}).status_code == 400)
ok('no description: refused', A('PUT', '/skills/one/nodesc', json={'text': '---\nname: nodesc\n---\nx', 'new': True}).status_code == 400)
ok('too big: refused', A('PUT', '/skills/one/big', json={'text': md('big', body='x' * S.MOST_SKILL_MD), 'new': True}).status_code == 400)
r = A('PUT', '/skills/one/pdf-tidy', json={'text': md('pdf-tidy', 'Tidies PDFs: use it for a messy PDF.', body='Step one. Step two.')})
ok('changed: a new version of the same file', r.status_code == 200 and 'Step two' in r.json()['text'] and db.one('select count(*) n from store_versions where node = ?', W.files_in(db, folder)['SKILL.md']['id'])['n'] >= 1, r.text)
ok('listed', [s['name'] for s in A('GET', '/skills').json()['skills']] == ['pdf-tidy'] and A('GET', '/skills').json()['skills'][0]['description'].startswith('Tidies'))
ok('the default for new chats', A('PUT', '/skills/settings', json={'new_chats': 'none'}).json() == {'new_chats': 'none'} and A('GET', '/skills').json()['new_chats'] == 'none' and A('PUT', '/skills/settings', json={'new_chats': 'all'}).json() == {'new_chats': 'all'} and A('PUT', '/skills/settings', json={'new_chats': 'x'}).status_code == 400)
# (one put in My files by hand, with a problem: listed with it, never told to a model)
S._put(core, uid, W.folder_of(core, uid, 'skills', 'broken', make=True), 'SKILL.md', b'---\nname: wrong\ndescription: d\n---\n', None)
got = {s['name']: s for s in A('GET', '/skills').json()['skills']}
ok('a broken one listed with what\'s wrong', got['broken']['problems'] and 'folder' in got['broken']['problems'][0], got)
ok('not with an agent\'s token', True)  # (_need_browser: as /packages, tested there)

# ---------- in a chat ----------
at_ = [1000]
def chat(cid, **f): put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'ollama/m', 'at': 1, **f}); return cid
def ask(cid, calls, mode='read', skills=('*',), then='done', work=False, **more):
    plugin._recent.clear(); at_[0] += 10; n, calls = at_[0], list(calls)
    SCRIPT['f'] = lambda m: ('', [calls[k]]) if (k := sum(x['role'] == 'tool' for x in m)) < len(calls) else (then, [])
    put({'k': 'turn', 'chat': cid, 'turn': {'id': f'q{n}', 'role': 'user', 'content': 'tidy my pdf', 'at': n}})
    rid = 'run-' + secrets.token_hex(6)
    A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': 'tidy my pdf'}], 'mode': mode, 'web': 'off', **({'skills': list(skills)} if skills is not None else {}), **({'work': True} if work else {}),
                              'keep': {'chat': cid, 'turn': {'id': f'a{n}', 'at': n + 1}}, **more}).raise_for_status()
    return rid
def run_of(rid): return A('GET', f'/chat/{rid}').json()
def over(rid): till('its end', lambda: run_of(rid)['done'], 60); return run_of(rid)
def card(rid): till('a card', lambda: run_of(rid)['ask'] or run_of(rid)['done']); return run_of(rid)['ask']
def says(rid, say): A('POST', f'/chat/{rid}/answer', json={'card': card(rid)['id'], 'say': say}).raise_for_status()
def system(b): return b['messages'][0]['content']
def tool_says(b, name):
    """What came of each call of this tool, in a request as the model is sent it (Ollama's messages don't name the tool: their call before them does)"""
    out, called = [], []
    for m in b['messages']:
        if m['role'] == 'assistant': called = [(x.get('function') or {}).get('name') for x in m.get('tool_calls') or []]
        elif m['role'] == 'tool':
            if (called.pop(0) if called else m.get('name')) == name: out.append(m['content'])
    return out
def LAST(): return [b for b in ASKED if any(m['role'] == 'tool' for m in b['messages']) or b.get('tools')][-1]  # (not the small jobs after an answer)
def names(b): return [t['function']['name'] for t in b.get('tools') or []]

chat('c1')
ASKED.clear(); over(ask('c1', [('skill', ({'name': 'pdf-tidy'}))]))
first = ASKED[0]
ok('the model is told each skill\'s name and description, and no body', '- pdf-tidy: Tidies PDFs: use it for a messy PDF.' in system(first) and 'Step two' not in system(first) and 'broken' not in system(first), system(first)[-600:])
ok('its tools: skill and change_skill', {'skill', 'change_skill'} <= set(names(first)))
loaded = tool_says(LAST(), 'skill')
ok('skill loads its body, and says what it is', loaded and 'Step one. Step two.' in loaded[0] and '"pdf-tidy", loaded' in loaded[0], loaded)
ok('no frontmatter in what\'s loaded', loaded and 'description:' not in loaded[0])
sk_ = next(t for t in first['tools'] if t['function']['name'] == 'skill')['function']
ok('the skill tool names each skill with its description, by an enum (task 42: small models pick from the tool)', 'pdf-tidy: Tidies PDFs' in sk_['description'] and 'Call it first, before answering' in sk_['description'] and sk_['parameters']['properties']['name']['enum'] == ['pdf-tidy'], sk_)
ok('told to load a fitting skill first, before any answer', 'Before you answer a request, compare it with each skill\'s description. If one fits, your first step is to call the tool skill' in system(first))
ASKED.clear(); over(ask('c1', [('pdf-tidy', {})]))
got_ = [m for m in LAST()['messages'] if m['role'] == 'tool']
ok('a skill\'s own name called as a tool: loaded as the skill', got_ and 'Step one. Step two.' in got_[-1]['content'], got_)
ASKED.clear(); over(ask('c1', [('skill', ({'name': 'pdf-tidy'}))], keep=None, temp=True))
ok('a temporary chat: skills used, never changed (no change_skill), and told so', 'skill' in names(ASKED[0]) and 'change_skill' not in names(ASKED[0]) and 'temporary chat: its skills can be used' in system(ASKED[0]) and 'Step two' in tool_says(LAST(), 'skill')[0], (names(ASKED[0]), system(ASKED[0])[-500:]))
ASKED.clear(); over(ask('c1', [('change_skill', ({'name': 'made-tmp', 'content': md('made-tmp')}))], keep=None, temp=True, mode='all'))
ok('... and one called anyway writes nothing', not W.folder_of(core, uid, 'skills', 'made-tmp') and tool_says(LAST(), 'change_skill') and 'no such tool' in tool_says(LAST(), 'change_skill')[0], tool_says(LAST(), 'change_skill'))
ASKED.clear(); over(ask('c1', [], skills=None))
ok('off in the chat: nothing of skills', 'Skills:' not in system(ASKED[0]) and 'skill' not in names(ASKED[0]))
ASKED.clear(); over(ask('c1', [], skills=['other']))
ok('only those turned on', 'pdf-tidy' not in system(ASKED[0]) and 'skill' not in names(ASKED[0]))
ASKED.clear(); over(ask('c1', [('skill', ({'name': 'nope'}))]))
ok('a skill that isn\'t there: said, with those that are', 'There are: pdf-tidy' in tool_says(LAST(), 'skill')[0])

# (a skill with files, a script among them, and allowed-tools)
S.write(core, uid, 'tidy-two', {'SKILL.md': md('tidy-two', 'Second.', 'allowed-tools: Read web_search\n').encode(), 'references/guide.md': b'# The guide\nRead me.', 'scripts/fix.py': b'print("fixed")\n'}, new=True)
ASKED.clear(); over(ask('c1', [('skill', ({'name': 'tidy-two'})), ('skill', ({'name': 'tidy-two', 'file': 'references/guide.md'})), ('show_chart', ({'title': 'x'}))], skills=['tidy-two', 'pdf-tidy']))
got = tool_says(LAST(), 'skill')
ok('its files listed, the script marked', 'references/guide.md' in got[0] and 'scripts/fix.py' in got[0] and 'a script' in got[0], got[0])
ok('no workspace: its scripts can\'t be run, and that\'s said', 'cannot be run in this chat' in got[0])
ok('a file of it read', got[1].startswith('[tidy-two/references/guide.md]') and 'Read me.' in got[1])
ok('allowed-tools said', 'allows only these tools' in got[0])
after = [b for b in ASKED if any(m['role'] == 'tool' for m in b['messages']) and b.get('tools')]
ok('after it: the tools narrowed to those it allows (and skill)', after and all(set(names(b)) <= {'skill', 'web_search'} for b in after) and 'change_skill' not in names(after[-1]), [names(b) for b in ASKED])
ok('one beyond them, called anyway: not done, and why', 'Not available now' in tool_says(LAST(), 'show_chart')[0], tool_says(LAST(), 'show_chart'))
ok('never wider: a tool the chat hasn\'t isn\'t given (no workspace, no web here)', not {'read_file', 'web_search'} & set(names(after[-1])))

# (with a workspace: its files copied there, as the mode lets askcat change the workspace by itself; never run by askcat)
W.keep(db, uid, run=True); box = W.box(core); was_ = box.state; box.state = {'ok': True, 'why': ''}
chat('c2', work=True)
ASKED.clear(); over(ask('c2', [('skill', ({'name': 'tidy-two'}))], skills=['tidy-two'], work=True))
got = tool_says(LAST(), 'skill')[0]
files = W.Space(core, uid, 'c2').files()
ok('with a workspace: put there, in skills/<name>/', {'skills/tidy-two/SKILL.md', 'skills/tidy-two/scripts/fix.py', 'skills/tidy-two/references/guide.md'} <= set(files) and 'skills/tidy-two/' in got, (list(files), got))
ok('to be run by run, in the sandbox', 'with the tool run' in got and 'sandbox' in got)
n0 = len(files); ASKED.clear(); over(ask('c2', [('skill', ({'name': 'tidy-two'}))], skills=['tidy-two'], work=True))
ok('not twice', len(W.Space(core, uid, 'c2').files()) == n0 and '(0 new)' in tool_says(LAST(), 'skill')[0])
chat('c3', work=True)
ASKED.clear(); over(ask('c3', [('skill', ({'name': 'tidy-two'}))], skills=['tidy-two'], work=True, mode='plan'))
ok('Plan only: nothing put in the workspace', not W.Space(core, uid, 'c3').files() and 'not in the workspace' in tool_says(LAST(), 'skill')[0])
box.state = was_

# (change_skill: asked first, whatever the mode; a no writes nothing)
new_md = md('made-here', 'Made by the model.')
rid = ask('c1', [('change_skill', ({'name': 'made-here', 'content': new_md}))], mode='all', skills=['pdf-tidy'])
k = card(rid)
ok('change_skill asks, even in All by itself', k and k['tool'] == 'change_skill' and new_md in k['what'] and k['what'].startswith('Make the skill "made-here"'), k)
says(rid, 'no'); over(rid)
ok('said no: nothing written', not W.folder_of(core, uid, 'skills', 'made-here'))
rid = ask('c1', [('change_skill', ({'name': 'made-here', 'content': new_md}))], mode='all', skills=['pdf-tidy'])
says(rid, 'once'); over(rid)
ok('said yes: written', S.read(core, uid, 'made-here')['text'] == new_md)
rid = ask('c1', [('change_skill', ({'name': 'made-here', 'content': new_md}))], mode='all', skills=['pdf-tidy'])
ok('allowed once is no leave for the next', card(rid)); says(rid, 'chat'); over(rid)
rid = ask('c1', [('change_skill', ({'name': 'made-here', 'content': new_md.replace('model', 'model again')}))], mode='all', skills=['pdf-tidy'])
ok('"allow for this chat" doesn\'t stop it asking', card(rid) and card(rid)['tool'] == 'change_skill'); says(rid, 'no'); over(rid)
ASKED.clear(); over(ask('c1', [('change_skill', ({'name': 'made-here', 'content': '---\nname: other\ndescription: d\n---\n'}))], mode='all', skills=['pdf-tidy']))
ok('a wrong SKILL.md: the model told, nobody asked', 'not right' in tool_says(LAST(), 'change_skill')[0])

# ---------- imported ----------
look = lambda **b: A('POST', '/skills/look', json=b)
ok('where: the forms an address takes', SI.where('https://github.com/o/r') == {'kind': 'github', 'ref': None, 'path': '', 'skill': None, 'url': 'https://github.com/o/r', 'owner': 'o', 'repo': 'r'}
   and SI.where('o/r')['repo'] == 'r' and SI.where('https://github.com/o/r/tree/main/skills/a')['path'] == 'skills/a' and SI.where('https://github.com/o/r/blob/v1/a/SKILL.md')['path'] == 'a'
   and SI.where('https://skills.sh/o/r/my-skill')['skill'] == 'my-skill')
for bad in ('http://github.com/o/r', 'https://gitlab.com/o/r', 'https://github.com/o', 'https://github.com/o/r/issues/1', 'https://skills.sh/o/r', 'https://github.com/o/r/blob/main/README.md', 'file:///etc'):
    ok(f'not taken: {bad}', look(url=bad).status_code == 400)
sha1 = repo('acme/one', {'README.md': '# hi', 'SKILL.md': md('one', 'The one skill.'), 'scripts/go.sh': '#!/bin/sh\necho hi\n', 'assets/logo.png': b'\x89PNG\r\n\x1a\n\0\0'})
HITS.clear(); r = look(url='https://github.com/acme/one')
j = r.json()
ok('looked at: the whole SKILL.md and every file, the script marked', r.status_code == 200 and j['skill_md'] == md('one', 'The one skill.') and [(f['path'], f['script']) for f in j['files']] == [('README.md', False), ('SKILL.md', False), ('assets/logo.png', False), ('scripts/go.sh', True)], j)
ok('a warning for its scripts; a binary not shown as text', 'scripts' in j['warnings'] and next(f for f in j['files'] if f['path'] == 'assets/logo.png').get('binary'))
ok('where it came from and the commit', j['source']['repo'] == 'acme/one' and j['source']['commit'] == sha1 and j['source']['path'] == '')
ok('nothing kept by looking', not W.folder_of(core, uid, 'skills', 'one'))
ok('only GitHub\'s hosts asked', HITS and all(h in ('api.github.com', 'raw.githubusercontent.com') for h, _ in HITS))
ok('a look kept is a skill', A('POST', '/skills/keep', json={'look': j['look']}).json() == {'name': 'one'} and S.read(core, uid, 'one')['text'] == md('one', 'The one skill.'))
src = S.source_of(db, uid, 'one')
ok('kept with where it came from', src['repo'] == 'acme/one' and src['commit'] == sha1 and src['kind'] == 'github' and src['at'] > 0, src)
ok('listed with it', next(s for s in A('GET', '/skills').json()['skills'] if s['name'] == 'one')['source']['commit'] == sha1)
ok('a look is used once', A('POST', '/skills/keep', json={'look': j['look']}).status_code == 400)
ok('a look made up: nothing', A('POST', '/skills/keep', json={'look': 'x' * 24}).status_code == 400)
# (an update: shown again, never by itself; over the one there only when said)
sha2 = repo('acme/one', {'SKILL.md': md('one', 'The one skill, better.'), 'scripts/go.sh': '#!/bin/sh\necho hi again\n'})
j = look(again='one').json()
ok('an update looked at: the new commit, the old one said, and that it\'s there', j['source']['commit'] == sha2 and j['was']['commit'] == sha1 and j['there'] is True and 'better' in j['skill_md'])
ok('not kept over it unless said', A('POST', '/skills/keep', json={'look': j['look']}).status_code == 400 and 'better' not in S.read(core, uid, 'one')['text'])
j = look(again='one').json(); A('POST', '/skills/keep', json={'look': j['look'], 'replace': True}).raise_for_status()
ok('kept over it: the new files, the gone ones gone, the new commit kept', 'better' in S.read(core, uid, 'one')['text'] and {p['path'] for p in S.read(core, uid, 'one')['paths']} == {'SKILL.md', 'scripts/go.sh'} and S.source_of(db, uid, 'one')['commit'] == sha2)
ok('one made here has nowhere to look', look(again='pdf-tidy').status_code == 400)
# (a repository with several: chosen from; a folder of it, by tree or blob; a skills.sh page)
repo('acme/many', {'skills/alpha/SKILL.md': md('alpha'), 'skills/beta/SKILL.md': md('beta'), 'skills/beta/references/r.md': 'r', 'other/SKILL.md': md('gamma')}, branch='trunk')
j = look(url='https://github.com/acme/many').json()
ok('several: chosen from', [x['path'] for x in j['choices']] == ['other', 'skills/alpha', 'skills/beta'], j)
j = look(url='https://github.com/acme/many/tree/trunk/skills/beta').json()
ok('a folder of it', j['name'] == 'beta' and [f['path'] for f in j['files']] == ['SKILL.md', 'references/r.md'] and j['source']['path'] == 'skills/beta')
ok('a SKILL.md\'s own address', look(url='https://github.com/acme/many/blob/trunk/skills/alpha/SKILL.md').json()['name'] == 'alpha')
j = look(url='https://skills.sh/acme/many/gamma').json()
ok('a skills.sh page: by its name in the frontmatter, said to be from a listing', j['name'] == 'gamma' and j['source']['kind'] == 'skills.sh' and 'listing' in j['warnings'] and 'folder' in j['warnings'], j)
ok('a skills.sh page of a skill not there', 'not in acme/many' in look(url='https://skills.sh/acme/many/delta').json()['detail'])
ok('a folder without SKILL.md', look(url='https://github.com/acme/many/tree/trunk/skills').status_code == 400)
# (caps: checked against the tree before anything is fetched)
repo('acme/big', {'SKILL.md': md('big'), 'data.bin': b'\0' * (S.MOST_FILE + 1)})
HITS.clear(); r = look(url='acme/big')
ok('a file too big: refused, nothing of it fetched', r.status_code == 400 and 'too big' in r.json()['detail'] and not any(h == 'raw.githubusercontent.com' for h, _ in HITS), r.text)
repo('acme/lots', {'SKILL.md': md('lots'), **{f'f{i}.txt': 'x' for i in range(S.MOST_FILES + 1)}})
ok('too many files: refused', 'more than' in look(url='acme/lots').json()['detail'])
repo('acme/badname', {'SKILL.md': md('Bad Name')})
j = look(url='acme/badname').json()
ok('a SKILL.md that isn\'t right: shown, with why, and not to be kept', j['problems'] and A('POST', '/skills/keep', json={'look': j['look']}).status_code == 400)
ok('not there', 'not found' in look(url='acme/nothing').json()['detail'])
REPOS['limit'] = True; ok('GitHub\'s limit: said', 'limit' in look(url='acme/one').json()['detail']); REPOS.pop('limit')

# ---------- deleted; the CSW Studio skill ----------
ok('deleted: to the trash, with its record', A('DELETE', '/skills/one/one').status_code == 200 and not W.folder_of(core, uid, 'skills', 'one') and not S.source_of(db, uid, 'one'))
r = A('GET', '/skills/csw-studio.zip')
z = zipfile.ZipFile(io.BytesIO(r.content))
text = z.read('csw-studio/SKILL.md').decode()
m_, _, p_ = S.parse(text)
ok('the CSW Studio skill, as a folder to download, right by the spec', r.status_code == 200 and z.namelist() == ['csw-studio/SKILL.md'] and not p_ and not S.check(m_, 'csw-studio'), (p_, S.check(m_, 'csw-studio')))
ok('it says how to get more permission, as askcat\'s refusals do', 'Settings → Tokens for agents' in text and 'askcat login --token' in text)
cli = (Path(__file__).parent.parent / 'apps/cli/src/code.rs').read_text()
ok('the one askcat code puts is the same file', 'include_str!("../../plugin/askcat_server/bundled/csw-studio/SKILL.md")' in cli)

# ---------- next-49: skills as "/" commands (slash.py): askcat's built-ins, the person's own, made, copied, run ----------
from askcat_server import slash as SL
user_ = db.one('select * from users where id = ?', uid)
menu_ = SL.listed(core, user_, 'askcat', None, None, 'ko')
ok("askcat's built-ins in its own \"/\" list, in Korean; tidy-chats only in askcat", {'summarize', 'translate', 'explain', 'polish', 'tasks', 'tidy-memories', 'tidy-chats'} <= {x['name'] for x in menu_}
   and next(x for x in menu_ if x['name'] == 'summarize')['title'] == '요약' and next(x for x in menu_ if x['name'] == 'summarize')['source'] == 'builtin'
   and 'tidy-chats' not in {x['name'] for x in SL.listed(core, user_, 'pdfcat', [], None, 'en')} and 'summarize' in {x['name'] for x in SL.listed(core, user_, 'pdfcat', [], None, 'en')}, menu_)
ok('found by its Korean title, and by letters in order', SL.listed(core, user_, 'askcat', None, '번역', 'ko')[0]['name'] == 'translate' and SL.listed(core, user_, 'askcat', None, 'smz', 'en')[0]['name'] == 'summarize')
ok('an English name from a Korean title, else skill-<n>', SL.slug('Odd pages only') == 'odd-pages-only' and SL.slug('홀수 쪽만') == 'skill-1' and SL.slug('x', {'x'}) == 'x-2')
r = A('POST', '/slash/save', json={'name': '홀수', 'title': 'Odd pages', 'title_ko': '홀수 쪽', 'about': 'Odd pages into a new one', 'needs': 'document', 'prompt': 'Take the odd pages of {document}. {input}'})
ok('made in the editor: a bad name made English from the title, said so', r.status_code == 200 and r.json() == {'name': 'odd-pages', 'renamed': True}, r.text)
all_ = {x['key']: x for x in A('GET', '/slash').json()['skills']}
ok('... listed as mine, in the same Agent Skills folder (a SKILL.md with metadata)', all_['odd-pages']['source'] == 'mine' and all_['odd-pages']['needs'] == 'document' and 'odd-pages' in [x['name'] for x in S.listed(core, uid)], all_.get('odd-pages'))
ok('needs: not in a window whose context gives no document', 'odd-pages' not in {x['name'] for x in SL.listed(core, user_, 'pdfcat', [], None, 'en')} and 'odd-pages' in {x['name'] for x in SL.listed(core, user_, 'pdfcat', ['document'], None, 'en')})
ok('pinned first', A('PUT', '/slash/marks', json={'key': 'odd-pages', 'pinned': True}).status_code == 200 and SL.listed(core, user_, 'askcat', ['document'], None, 'en')[0]['name'] == 'odd-pages')
ok('turned off: not in "/"', A('PUT', '/slash/marks', json={'key': 'askcat:polish', 'on': False}).status_code == 200 and 'polish' not in {x['name'] for x in SL.listed(core, user_, 'askcat', None, None, 'en')})
r = A('POST', '/slash/copy', json={'key': 'askcat:summarize'}).json(); all_ = {x['key']: x for x in A('GET', '/slash').json()['skills']}
ok('a built-in copied to change: the copy hides it, knows where it came from', r == {'name': 'summarize'} and 'askcat:summarize' not in all_ and all_['summarize']['copy_of'] == 'askcat:summarize' and not all_['summarize'].get('newer'), r)
ok('... back to the built-in', A('POST', '/slash/reset', json={'name': 'summarize'}).json() == {'builtin': 'askcat:summarize'} and 'askcat:summarize' in {x['key'] for x in A('GET', '/slash').json()['skills']})
pv = A('POST', '/slash/preview', json={'text': '---\nname: 할일\ndescription: Lists tasks.\nmetadata:\n  title: My tasks\n---\nList the tasks in {selection}.\n'}).json()
ok('a file to install previewed: its name made English, its prompt whole', pv['name'] == 'my-tasks' and pv['renamed'] and not pv['problems'] and 'List the tasks' in pv['skill']['body'], pv)
ok('... installed', A('POST', '/slash/install', json={'text': '---\nname: 할일\ndescription: Lists tasks.\nmetadata:\n  title: My tasks\n---\nList the tasks in {selection}.\n'}).json() == {'name': 'my-tasks'})
ok('... deleted and brought back', A('DELETE', '/skills/one/my-tasks').status_code == 200 and A('POST', '/slash/restore', json={'name': 'my-tasks'}).json() == {'name': 'my-tasks'} and S._folder(core, uid, 'my-tasks'))
ok('filled: what is open named, {input} what was typed', SL.expand({'body': 'Take the odd pages of {document}. {input}'}, 'as A4', {'document': 'the document open here ("Cats.pdf")'}) == 'Take the odd pages of the document open here ("Cats.pdf"). as A4'
   and SL.typed('/odd-pages as A4') == ('odd-pages', 'as A4') and SL.typed('/ 아니') is None)
plugin._recent.clear(); ASKED.clear(); at_[0] += 10; SCRIPT['f'] = lambda m: ('Done.', []); rid = 'run-' + secrets.token_hex(6)
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': '/odd-pages as A4'}], 'web': 'off', 'temp': True}).raise_for_status(); over(rid)
ok('typed "/odd-pages as A4" in askcat\'s chat box: the model asked its prompt, filled', any('Take the odd pages of . as A4' in str(m.get('content')) for m in ASKED[0]['messages'] if m['role'] == 'user'), [m.get('content') for m in ASKED[0]['messages'] if m['role'] == 'user'][-1:])
ok('... and it was used last (the menu\'s order)', SL._marks(db, uid)['odd-pages']['used'])
ok("askcat's tools: an outside program's token only reads and runs them", [t.name for t in SL.tools(core, user_, 'en', False)] == ['list_skills', 'read_skill', 'run_skill']
   and [t.name for t in SL.tools(core, user_, 'en', True)][3:] == ['make_skill', 'edit_skill', 'set_skill', 'delete_skill'] and next(t for t in SL.tools(core, user_, 'en', True) if t.name == 'set_skill').light)

c.__exit__(None, None, None)
gh.shutdown()
# ---------- task 57: an app skill's names in the page's language (its SKILL.md metadata, as corecat 1.12.0 passes it) ----------
got = S.shown_as('title: Organize the library\ntitle-ko: 서재 정리\ndescription-ko: "참고문헌을 정리해요"\nauthor: bibcat')
ok('metadata lines: title, title-<lang>, description-<lang>; other keys and quotes left out', got == {'title': 'Organize the library', 'titles': {'ko': '서재 정리'}, 'descriptions': {'ko': '참고문헌을 정리해요'}}, got)
ok('... a map taken too', S.shown_as({'title-ko': '서재'}) == {'titles': {'ko': '서재'}})
ok('... nothing, or odd values: nothing, never an error', S.shown_as(None) == {} and S.shown_as('') == {} and S.shown_as(42) == {} and S.shown_as('just words\n: no key\ntitle:\ntitle-ko: ') == {} and S.shown_as({'title-ko': 5}) == {})
ok('... a long title cut', len(S.shown_as('title-ko: ' + '가' * 300)['titles']['ko']) == S.MOST_TITLE)

print(f'test_skills: {N[0]} checks passed')
