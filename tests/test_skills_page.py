"""Skills in askcat's page, in Chromium (task 41): Settings' Skills (a skill made and saved; one imported from a fake GitHub, shown whole with
every file and its script marked before it's kept; the CSW Studio skill downloaded), the message box's Skills menu (turned on, the chat's
request carries them: their names and descriptions told, the skill tool given), and change_skill's card (asked every time: no "allow for
this chat"). English and Korean. The model and GitHub are fakes on this computer; ports are free ones the system gives.
Run: uv run python tests/test_skills_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, secrets, socket, subprocess, sys, tempfile, threading, time, zipfile
import httpx
from playwright.sync_api import sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD = 'correct horse'
failed = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg, flush=True)
    if not cond: failed.append(msg)
def wait(page, js, most=20):
    end = time.monotonic() + most
    while not page.evaluate(js):
        assert time.monotonic() < end, f'waited too long for {js}'
        time.sleep(0.03)
def free():
    with socket.socket() as s: s.bind(('127.0.0.1', 0)); return s.getsockname()[1]
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

NEW_SKILL = '---\nname: by-model\ndescription: Made in a chat.\n---\nSteps.\n'
class Model(http.server.BaseHTTPRequestHandler):
    last = {}
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 32768}})
        asked = next((m['content'] for m in reversed(b['messages']) if m['role'] == 'user'), ''); last = max((i for i, m in enumerate(b['messages']) if m['role'] == 'user'), default=0); n = sum(m['role'] == 'tool' for m in b['messages'][last:])
        plan = [('change_skill', {'name': 'by-model', 'content': NEW_SKILL})] if 'make a skill' in str(asked) else [('skill', {'name': 'tidy'})] if 'tidy' in str(asked) else []
        if b.get('tools'): Model.last = b
        self.send_response(200); self.end_headers()
        m = {'role': 'assistant', 'content': '' if n < len(plan) else 'All done.', **({'tool_calls': [{'function': {'name': plan[n][0], 'arguments': plan[n][1]}}]} if n < len(plan) else {})}
        self.wfile.write((json.dumps({'message': m, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

SHA = secrets.token_hex(20)
ONE_MD = '---\nname: one\ndescription: The one skill, from GitHub.\n---\n# One\nDo the one thing.\n'
FILES = {'SKILL.md': ONE_MD, 'scripts/go.sh': '#!/bin/sh\necho hi\n', 'references/notes.md': 'Some notes.'}
class GitHub(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body=b'', kind='application/json'):
        self.send_response(code); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        host, p = self.headers.get('X-Fake-Host'), self.path.split('?')[0].strip('/').split('/')
        if host == 'api.github.com' and p[:3] == ['repos', 'acme', 'one']:
            if len(p) == 3: return self.send(200, json.dumps({'default_branch': 'main'}).encode())
            if p[3] == 'commits': return self.send(200, json.dumps({'sha': SHA}).encode())
            if p[3] == 'git': return self.send(200, json.dumps({'tree': [{'path': k, 'type': 'blob', 'size': len(v)} for k, v in FILES.items()]}).encode())
        if host == 'raw.githubusercontent.com' and p[:3] == ['acme', 'one', SHA] and '/'.join(p[3:]) in FILES: return self.send(200, FILES['/'.join(p[3:])].encode(), 'text/plain')
        self.send(404)

SERVER, HUB_PORT = free(), free()
SRV, HUB = f'http://127.0.0.1:{SERVER}', f'http://hub.csw.localhost:{HUB_PORT}'
env = {**os.environ, 'PATH': f"{ROOT / '.venv/bin'}:{os.environ['PATH']}"}
def serve(handler, port=0):
    s = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s
hub_out = pathlib.Path(tempfile.mkdtemp(prefix='askcat-hub-'))
build = subprocess.Popen(['npm', 'run', 'build:test', '-w', '@askcat/web'], cwd=ROOT, stdout=subprocess.DEVNULL, env=env)
subprocess.run(['node', 'node_modules/@corecat/client/test-hub/build.mjs', '--app', 'askcat', '--out', str(hub_out)], cwd=ROOT, check=True, stdout=subprocess.DEVNULL, env=env)
assert build.wait() == 0
(hub_out / '_corecat').mkdir(); (hub_out / '_corecat/site.json').write_text('{}')
serve(functools.partial(Quiet, directory=str(hub_out)), HUB_PORT)
model, web, gh = serve(Model), serve(functools.partial(Quiet, directory=ROOT / 'apps/web/dist-test')), serve(GitHub)
home = f'http://askcat.csw.localhost:{web.server_port}/'
data = tempfile.mkdtemp(prefix='askcat-work-')
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{model.server_port}"\ncontext = 32768\nimage_url = ""\nsearch_url = "http://127.0.0.1:9"\n')
SERVE = f"""
import httpx
from corecat import config as C
from corecat.server import create_app
import askcat_server.plugin as askcat
from askcat_server import net
import uvicorn
import corecat.core as K
K.API_PER_MINUTE = 100_000
class ToFake(httpx.AsyncBaseTransport):  # (GitHub's two hosts, sent to the fake one; nothing else goes out)
    def __init__(self): self.inner = httpx.AsyncHTTPTransport()
    async def handle_async_request(self, request):
        assert request.url.host in ('api.github.com', 'raw.githubusercontent.com'), request.url
        request.headers['X-Fake-Host'] = request.url.host
        request.url = request.url.copy_with(scheme='http', host='127.0.0.1', port={gh.server_port})
        return await self.inner.handle_async_request(request)
net.public_transport = ToFake()
uvicorn.run(create_app(C.load({data!r}, port={SERVER}, hub_origins={HUB!r}), apps=[askcat.app]), host='127.0.0.1', port={SERVER}, log_level='warning')
"""
server = p = None
try:
    server = subprocess.Popen([str(ROOT / '.venv/bin/python'), '-c', SERVE], cwd=str(ROOT), env={**env, 'CORECAT_NO_UPDATES': '1', 'CORECAT_NO_MDNS': '1', 'CORECAT_NO_TAILSCALE': '1', 'CORECAT_NO_DIALOG': '1'})
    for _ in range(300):
        try: httpx.get(f'{SRV}/api/core/server'); break
        except httpx.HTTPError: time.sleep(.1)
    boss = httpx.Client(base_url=SRV)
    boss.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}); boss.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD})
    p = sync_playwright().start(); browser = p.chromium.launch(executable_path=str(CHROME))
    def browse(lang='en-US', scheme='light', size=(1200, 820)):
        ctx = browser.new_context(locale=lang, color_scheme=scheme, viewport={'width': size[0], 'height': size[1]}, accept_downloads=True)
        ctx.add_init_script(f"if (location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
        page = ctx.new_page(); page.set_default_timeout(20_000); page.on('pageerror', lambda e: check(False, f'a page error: {e}')); page.goto(home)
        page.click('#connect'); page.wait_for_url(lambda u: u.startswith(f'{HUB}/connect/')); page.wait_for_load_state('load')
        page.fill('#server', SRV); page.click('button'); page.wait_for_url(lambda u: u.startswith(SRV))
        page.wait_for_selector('#username', state='visible'); page.fill('#username', 'boss'); page.fill('#password', PASSWORD); page.keyboard.press('Enter')
        page.wait_for_url(lambda u: u.startswith(f'{SRV}/connect?')); page.wait_for_selector('#go', state='visible'); page.click('#go'); page.wait_for_url(lambda u: u.startswith(home)); page.wait_for_selector('#ask')
        wait(page, "document.querySelector('#model')?.textContent.trim() === 'm'")
        return page
    def shot(page, name): SHOTS and page.screenshot(path=str(SHOTS / name))
    def ask(page, words): page.fill('#ask', words); page.keyboard.press('Enter')
    def done(page): page.locator('#stop').wait_for(state='detached')
    def settings(page, pane='skills'): page.click('#side-settings'); page.wait_for_selector('#settings'); page.click(f'#settings-tab-{pane}'); page.locator(f'#pane-{pane}').wait_for(); page.locator('#pane-skills #skills-settings, #pane-programs #skill-csw').first.scroll_into_view_if_needed()

    A = browse()
    check(A.locator('#skills').count() == 0, 'no skills yet: no Skills button in the message box')
    settings(A)
    sec = A.locator('#skills-settings')
    check('Skills' in sec.inner_text() and 'AppData/askcat/skills' in sec.inner_text() and 'In new chats' in sec.inner_text(), f'Settings: the Skills section, where they\'re kept ({sec.inner_text()[:200]!r})')
    A.click('#skill-new'); A.fill('#skill-new-name', 'tidy'); A.keyboard.press('Enter')
    A.wait_for_selector('#skill-editor'); text = A.locator('#skill-text').input_value()
    check(text.startswith('---\nname: tidy\ndescription:'), f'a new skill begins from a SKILL.md with its name ({text[:60]!r})')
    A.fill('#skill-text', '---\nname: tidy\ndescription: Tidy a messy PDF, step by step.\n---\nFirst look, then tidy.\n'); A.click('#skill-save')
    A.locator('#skill-editor').wait_for(state='detached'); A.locator('[data-skill=tidy]').wait_for()
    check('Tidy a messy PDF' in A.locator('[data-skill=tidy]').inner_text(), 'saved: listed with its description')
    A.click('[data-skill=tidy] [data-skill-edit]'); A.wait_for_selector('#skill-editor')
    A.fill('#skill-text', '---\nname: other\ndescription: x\n---\n'); A.click('#skill-save'); A.wait_for_selector('#skill-error')
    check('folder' in A.locator('#skill-error').inner_text(), f"a wrong name: said, nothing saved ({A.locator('#skill-error').inner_text()!r})")
    A.keyboard.press('Escape'); A.locator('#skill-editor').wait_for(state='detached')
    # (imported: shown whole first)
    A.click('#skill-import'); A.wait_for_selector('#skill-import-dialog'); A.fill('#skill-url', 'https://github.com/acme/one'); A.click('#skill-look'); A.wait_for_selector('#skill-shown')
    check(A.locator('#skill-md').inner_text() == ONE_MD.rstrip('\n') or A.locator('#skill-md').inner_text() == ONE_MD, f"the whole SKILL.md shown ({A.locator('#skill-md').inner_text()!r})")
    files = A.locator('#skill-files [data-file]')
    check(files.count() == 3 and A.locator('#skill-files [data-file="scripts/go.sh"][data-script]').count() == 1 and A.locator('#skill-files [data-file="references/notes.md"][data-script]').count() == 0, 'every file listed, the script marked')
    check(A.locator('#skill-warn-scripts').count() == 1 and SHA[:12] in A.locator('#skill-shown').inner_text(), 'a warning for the script; the commit shown')
    A.click('#skill-files [data-file="scripts/go.sh"] button'); check('echo hi' in A.locator('#skill-files [data-file="scripts/go.sh"]').inner_text(), 'a file opened: its text')
    shot(A, 'skills-import.png')
    check(boss.get('/api/askcat/skills').json()['skills'].__len__() == 1, 'nothing kept by looking')
    A.click('#skill-keep'); A.locator('#skill-import-dialog').wait_for(state='detached'); A.locator('[data-skill=one]').wait_for()
    check('From acme/one' in A.locator('[data-skill=one]').inner_text() and A.locator('[data-skill=one] [data-skill-update]').count() == 1, 'kept: where it came from, and a way to look for an update')
    A.click('#settings-tab-programs'); A.locator('#pane-programs #skill-csw').wait_for()
    with A.expect_download() as d: A.click('#skill-csw-download')
    z = zipfile.ZipFile(d.value.path())
    check(z.namelist() == ['csw-studio/SKILL.md'] and 'name: csw-studio' in z.read('csw-studio/SKILL.md').decode(), 'the CSW Studio skill downloaded, as its folder')
    shot(A, 'skills-settings.png')
    A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached')
    # (the message box: all on in a new chat by default (task 42); the request carries them)
    A.locator('#skills').wait_for()
    wait(A, "document.querySelector('#skills')?.dataset.skills === '*'")
    check(A.locator('#skills').get_attribute('data-skills') == '*', 'the Skills button: all on in a new chat (the default)')
    ask(A, 'tidy this, please'); done(A)
    system = Model.last['messages'][0]['content']; names = {t['function']['name'] for t in Model.last.get('tools') or []}
    check('- tidy: Tidy a messy PDF, step by step.' in system and '- one: The one skill, from GitHub.' in system and 'First look' not in system, 'told the names and descriptions, not the bodies')
    check({'skill', 'change_skill'} <= names, f'the skill tools given ({sorted(names)})')
    check(any(m['role'] == 'tool' and 'First look, then tidy.' in m['content'] for m in Model.last['messages']), 'the skill loaded by the tool')
    check(A.locator('#skills').get_attribute('data-skills') == '*', 'kept with the chat')
    # (change_skill: asked, every time)
    ask(A, 'make a skill for me'); card = A.locator('[data-ask=change_skill]'); card.wait_for()
    check(NEW_SKILL.strip() in card.locator('[data-ask-what]').inner_text() and 'Write this to a skill?' in card.inner_text(), 'its card: all of what would be written')
    check(card.locator('[data-say=chat]').count() == 0, 'no "allow for this chat" on it')
    shot(A, 'skills-card.png')
    card.locator('[data-say=no]:not([disabled])').click(); done(A)
    check(all(s['name'] != 'by-model' for s in boss.get('/api/askcat/skills').json()['skills']), 'said no: nothing written')

    K = browse('ko-KR', 'dark')
    settings(K)
    check('스킬' in K.locator('#skills-settings').inner_text() and '새 채팅에서' in K.locator('#skills-settings').inner_text(), 'Korean: the section')
    K.click('[data-skill=one] [data-skill-update]'); K.wait_for_selector('#skill-shown')
    check('“one” 스킬이 이미 있어요' in K.locator('#skill-shown').inner_text() and K.locator('#skill-keep').inner_text().strip() == '“one” 바꾸기', 'Korean: an update looked at, said to replace the one there')
    shot(K, 'skills-update-ko.png')
    K.keyboard.press('Escape')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
