"""Outside MCP servers in askcat's page, in Chromium (task 43, part 4): Settings → MCP servers (found in a made-up MCP Registry, looked at, its
tools shown with their kinds and what each is sent, added with its key locked with the vault; another browser opens the key), the Apps
menu's own list of them (off, Read only, All), a chat using a reading tool by itself, and a change asked on a card first. English and
Korean. The model, the MCP server (the official SDK's, fake_mcp.py) and the registry are fakes on this computer; the ports are free ones
the system gives (the MCP server's, 8960 and up).
Run: uv run python tests/test_mcp_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, socket, subprocess, sys, tempfile, threading, time
import httpx
from playwright.sync_api import sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD, VAULT = 'correct horse', 'a vault password'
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
        plan = [('mcp_notes_find_notes', {'words': 'milk'})] if 'find milk' in str(asked) else [('mcp_notes_add_note', {'text': 'bread'})] if 'add bread' in str(asked) else []
        if b.get('tools'): Model.last = b
        self.send_response(200); self.end_headers()
        m = {'role': 'assistant', 'content': '' if n < len(plan) else 'All done.', **({'tool_calls': [{'function': {'name': plan[n][0], 'arguments': plan[n][1]}}]} if n < len(plan) else {})}
        self.wfile.write((json.dumps({'message': m, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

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
model, web = serve(Model), serve(functools.partial(Quiet, directory=ROOT / 'apps/web/dist-test'))
home = f'http://askcat.csw.localhost:{web.server_port}/'
data = tempfile.mkdtemp(prefix='askcat-work-')
import fake_stdio_mcp
LINKS = pathlib.Path(tempfile.mkdtemp(prefix='askcat-links-')); fake_stdio_mcp.wheel(LINKS)  # (the program the page adds: from here, not PyPI)
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{model.server_port}"\ncontext = 32768\nimage_url = ""\nsearch_url = "http://127.0.0.1:9"\n')
SERVE = f"""
import os, sys
sys.path.insert(0, {str(ROOT / 'tests')!r})
os.environ['ASKCAT_MCP_REGISTRY'] = 'https://registry.example.org'
import httpx
from corecat import config as C
from corecat.server import create_app
import askcat_server.plugin as askcat
from askcat_server import net
import uvicorn
import corecat.core as K
import fake_mcp
K.API_PER_MINUTE = 100_000
MCP = fake_mcp.Fake()
class ToFake(httpx.AsyncBaseTransport):  # (the MCP server's host to its port here, the registry's answered here; nothing else goes out)
    def __init__(self): self.inner, self.reg = httpx.AsyncHTTPTransport(), httpx.MockTransport(fake_mcp.registry_answer)
    async def handle_async_request(self, request):
        if request.url.host == 'registry.example.org': return await self.reg.handle_async_request(request)
        assert request.url.host == fake_mcp.HOST, request.url
        request.url = request.url.copy_with(scheme='http', host='127.0.0.1', port=MCP.port)
        return await self.inner.handle_async_request(request)
net.public_transport = ToFake()
uvicorn.run(create_app(C.load({data!r}, port={SERVER}, hub_origins={HUB!r}), apps=[askcat.app]), host='127.0.0.1', port={SERVER}, log_level='warning')
"""
server = p = None
try:
    server = subprocess.Popen([str(ROOT / '.venv/bin/python'), '-c', SERVE], cwd=str(ROOT), env={**env, 'ASKCAT_PACKAGE_LINKS': str(LINKS), 'CORECAT_NO_UPDATES': '1', 'CORECAT_NO_MDNS': '1', 'CORECAT_NO_TAILSCALE': '1', 'CORECAT_NO_DIALOG': '1'})
    for _ in range(300):
        try: httpx.get(f'{SRV}/api/core/server'); break
        except httpx.HTTPError: time.sleep(.1)
    boss = httpx.Client(base_url=SRV)
    boss.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}); boss.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD})
    p = sync_playwright().start(); browser = p.chromium.launch(executable_path=str(CHROME))
    def browse(lang='en-US', scheme='light', size=(1200, 820)):
        ctx = browser.new_context(locale=lang, color_scheme=scheme, viewport={'width': size[0], 'height': size[1]})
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
    def settings(page): page.click('#side-settings'); page.wait_for_selector('#settings'); page.click('#settings-tab-tools'); page.locator('#pane-tools #mcp-servers').wait_for(); page.locator('#mcp-servers').scroll_into_view_if_needed()
    def close(page, word='Close'): page.locator('#settings').get_by_role('button', name=word, exact=True).last.click(); page.locator('#settings').wait_for(state='detached')
    def menu_pick(page, name):
        page.click('#apps'); page.get_by_role('menuitemradio', name=name, exact=True).click(); page.locator('[role=menu]').wait_for(state='detached')
    names = lambda: sorted(t['function']['name'] for t in Model.last.get('tools') or [] if t['function']['name'].startswith('mcp_'))

    A = browse()
    check(A.locator('#apps').count() == 0, 'no MCP server: no MCP servers button (the apps have no switch: task 47)')
    settings(A)
    sec = A.locator('#mcp-servers')
    check('MCP servers' in sec.inner_text() and 'No MCP servers yet.' in sec.inner_text(), f'Settings: the MCP servers section ({sec.inner_text()[:160]!r})')
    A.click('#mcp-find-open'); A.fill('#mcp-search', 'notes'); A.keyboard.press('Enter'); A.locator('[data-registry="org.example/notes"]').wait_for()
    check(A.locator('[data-registry="org.example/old-sse"] [data-registry-use]').count() == 0 and 'SSE only' in A.locator('[data-registry="org.example/old-sse"]').inner_text(), "one that can't be added here: said why, no Use")
    shot(A, 'mcp-registry.png')
    A.click('[data-registry="org.example/notes"] [data-registry-use]'); A.wait_for_selector('#mcp-add')
    check(A.locator('#mcp-url').input_value() == 'https://mcp.example.org/secure/mcp' and A.locator('[data-mcp-head="0"] input').first.input_value() == 'Authorization', 'Use: its address and the header it wants filled in')
    A.locator('[data-mcp-head="0"] input').nth(1).fill('Bearer good'); A.click('#mcp-look'); A.wait_for_selector('#mcp-seen')
    seen = A.locator('#mcp-seen')
    check('Fake notes' in seen.inner_text() and 'mcp.example.org' in seen.inner_text(), 'looked at: what it says of itself')
    check(A.locator('[data-mcp-tool=find_notes][data-kind=read]').count() == 1 and A.locator('[data-mcp-tool=add_note][data-kind=change]').count() == 1 and A.locator('[data-mcp-tool=wipe][data-kind=lasting]').count() == 1, 'each tool with its kind, by its hints')
    sends = A.locator('[data-mcp-tool=add_note] [data-mcp-sends]').inner_text()
    check('text (string, always)' in sends and 'pinned (boolean)' in sends, f'what each tool is sent ({sends!r})')
    check(A.locator('#mcp-name').input_value() == 'notes', 'the name it suggests')
    shot(A, 'mcp-look.png')
    check(boss.get('/api/askcat/mcp').json()['servers'] == [], 'nothing kept by looking')
    A.click('#mcp-add-it'); A.wait_for_selector('#vault-password'); A.fill('#vault-password', VAULT); A.fill('#vault-again', VAULT); A.click('#vault-go')
    A.locator('[data-mcp-server=notes]').wait_for()
    check('Key opened here' in A.locator('[data-mcp-server=notes]').inner_text() and '7 tools' in A.locator('[data-mcp-server=notes]').inner_text(), 'added: its key locked with the vault, opened here')
    kept = boss.get('/api/askcat/mcp').text
    check('Bearer good' not in kept and '"sealed"' in kept, "the key's value not sent back, only its sealed copy")
    shot(A, 'mcp-settings.png')
    close(A)

    # (the Apps menu: a list of its own; off, or on as an app is: Read only or All, set under it)
    A.locator('#apps').wait_for()
    menu_pick(A, 'notes')
    wait(A, "document.querySelector('#apps')?.dataset.mcp === 'notes:read'")
    check(True, 'pressed once: on, Read only')
    A.click('#apps')
    check(A.get_by_role('menuitemradio', name='Read only', exact=True).count() == 1 and A.get_by_role('menuitemradio', name='All', exact=True).count() == 1, 'on: Read only and All under it, as for an app')
    A.keyboard.press('Escape'); A.locator('[role=menu]').wait_for(state='detached')
    ask(A, 'find milk'); done(A)
    check(names() == ['mcp_notes_fails', 'mcp_notes_find_notes', 'mcp_notes_huge', 'mcp_notes_long_text', 'mcp_notes_slow'], f'Read only: the tools that say they only read ({names()})')
    check(any(m['role'] == 'tool' and 'Found: milk' in str(m['content']) for m in Model.last['messages']), 'a reading tool ran by itself, with the key; its result given to the model')
    check(A.locator('#apps').get_attribute('data-mcp') == 'notes:read', 'kept with the chat')
    menu_pick(A, 'All')
    wait(A, "document.querySelector('#apps')?.dataset.mcp === 'notes:all'")
    ask(A, 'add bread'); card = A.locator('[data-ask=mcp_notes_add_note]'); card.wait_for()
    check('Send to the MCP server “notes”' in card.inner_text() and 'mcp.example.org' in card.inner_text() and '"text": "bread"' in card.inner_text(), f'All: a change asked first, saying where and exactly what ({card.inner_text()[:200]!r})')
    shot(A, 'mcp-card.png')
    card.locator('[data-say=once]:not([disabled])').click(); done(A)
    check(any(m['role'] == 'tool' and 'Added "bread"' in str(m['content']) for m in Model.last['messages']), 'allowed once: done')
    menu_pick(A, 'notes')
    wait(A, "document.querySelector('#apps')?.dataset.mcp === ''")
    check(True, 'the server pressed again: off')

    # (another browser, in Korean: the key isn't here until opened with the vault)
    K = browse('ko-KR', 'dark')
    K.locator('#apps').wait_for(); K.click('#apps')
    item = K.get_by_role('menuitemradio', name='notes')
    check(item.get_attribute('aria-disabled') == 'true' or item.get_attribute('data-disabled') is not None, 'another browser: a server whose key isn\'t opened here can\'t be turned on')
    K.keyboard.press('Escape')
    settings(K)
    check('MCP 서버' in K.locator('#mcp-servers').inner_text() and 'MCP 레지스트리에서 찾기' in K.locator('#mcp-servers').inner_text(), 'Korean: the section')
    K.click('[data-mcp-server=notes] [data-mcp-open]'); K.wait_for_selector('#vault-password'); K.fill('#vault-password', VAULT); K.click('#vault-go')
    K.locator('[data-mcp-server=notes] [data-mcp-open]').wait_for(state='detached')
    check('여기서 키를 열었어요' in K.locator('[data-mcp-server=notes]').inner_text(), 'opened with the vault there (in Korean)')
    shot(K, 'mcp-settings-ko.png')
    close(K, '닫기')

    # (a program, in the sandbox: once the admin turns them on, its package and exact version; what it runs shown before it's added)
    import askcat_server.sandbox as sandbox_
    if sandbox_.Box(pathlib.Path(tempfile.mkdtemp())).look().get('ok'):
        settings(A)
        check(A.locator('[data-mcp-kind]').count() == 0, 'programs off by default: only addresses')
        close(A)
        boss.patch('/api/askcat/admin', json={'mcp_stdio': 'on'}).raise_for_status()
        boss.put(f"/api/askcat/admin/accounts/{boss.get('/api/core/me').json()['id']}/code", json={'run': True}).raise_for_status()  # (programs only for an account that may run code)
        A.reload(); A.wait_for_selector('#ask'); settings(A)
        A.click('#mcp-add-open'); A.click('[data-mcp-kind=program]'); A.fill('#mcp-package', 'askcat-fake-stdio'); A.fill('#mcp-version', '0.1')
        check(A.locator('#mcp-look').is_disabled() is False, 'a version as 0.1 is exact')
        A.fill('#mcp-version', 'latest'); check(A.locator('#mcp-look').is_disabled(), 'never "latest": an exact version only')
        A.fill('#mcp-version', '0.1.0'); A.click('#mcp-look'); A.wait_for_selector('#mcp-runs', timeout=120_000)
        runs = A.locator('#mcp-runs').inner_text()
        check('askcat-fake-stdio from pypi:askcat-fake-stdio 0.1.0' in runs and 'no network' in runs and A.locator('[data-mcp-tool=note][data-kind=change]').count() == 1, f'shown before it is added: the command, the package, its version, no network ({runs!r})')
        A.click('#mcp-installs'); installs = A.locator('[data-more=mcp-installs]'); installs.locator('[data-mcp-installs]').first.wait_for()
        check(installs.count() == 1 and 'What it installs (1)' in installs.text_content() and 'sha256-' in installs.locator('[data-mcp-installs=askcat_fake_stdio]').text_content(), 'shown before it is added: what it installs, with its hash')
        shot(A, 'mcp-program.png')
        A.fill('#mcp-name', 'fake'); A.click('#mcp-add-it'); A.locator('[data-mcp-server=fake]').wait_for()
        check('sandbox' in A.locator('[data-mcp-server=fake]').inner_text(), 'added: listed as run in the sandbox')
        close(A)
    else:
        check(True, 'no sandbox here: the program part not tried')

    # (the admin's switch)
    boss.patch('/api/askcat/admin', json={'mcp': 'off'}).raise_for_status()
    settings(A)
    check('turned MCP servers off' in A.locator('#mcp-servers').inner_text(), 'turned off by the admin: said so in Settings')
    close(A)
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
