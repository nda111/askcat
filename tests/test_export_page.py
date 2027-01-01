"""askcat's chats taken out and brought back, in Chromium: one chat from its menu as Markdown (downloaded); all of them from Settings (made, then downloaded from My files), memories in it;
that zip imported: a new group with the chats in it, memories marked; the same zip again: said, and brought again as another group when asked. English and Korean. Made-up chats only;
the model is a fake. Set up as tests/test_import_page.py.
Run: uv run python tests/test_export_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, socket, subprocess, sys, tempfile, threading, time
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
    """Till it's so (Playwright's own way of waiting needs eval, which the page's policy rightly keeps from it)"""
    end = time.monotonic() + most
    while not page.evaluate(js):
        assert time.monotonic() < end, f'waited too long for {js}'
        time.sleep(0.03)
def free():
    with socket.socket() as s: s.bind(('127.0.0.1', 0)); return s.getsockname()[1]
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

class Model(http.server.BaseHTTPRequestHandler):
    last, n = {}, 0
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        Model.n += 1
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 32768}})
        asked = next((m['content'] for m in reversed(b['messages']) if m['role'] == 'user'), ''); last = max((i for i, m in enumerate(b['messages']) if m['role'] == 'user'), default=0); n = sum(m['role'] == 'tool' for m in b['messages'][last:])  # (of this question: an earlier run's picture is told as a call too)
        plan = []
        if 'title' not in asked: Model.last = b
        self.send_response(200); self.end_headers()
        m = {'role': 'assistant', 'content': '' if n < len(plan) else 'All done: see **the files**.', **({'tool_calls': [{'function': {'name': plan[n][0], 'arguments': plan[n][1]}}]} if n < len(plan) else {})}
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
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{model.server_port}"\ncontext = 32768\nimage_url = ""\nsearch_url = "http://127.0.0.1:9"\n')
# (a file there: as if AppArmor refused the sandbox)
SERVE = f"""
import os
from corecat import config as C
from corecat.server import create_app
import askcat_server.plugin as askcat
from askcat_server import sandbox
import uvicorn
import corecat.core as K
K.API_PER_MINUTE = 100_000
look = sandbox.Box._look
# (PyPI isn't asked here: what it would say, and an install that does nothing)
sandbox.Box.resolve = lambda self, names, *a: ([x if '==' in x else x + '==1.0' for x in names] + ['helper==2.0'], '')
sandbox.Box.install = lambda self, names, *a: sandbox.Out(code=0, text='Installed 3 packages\\n + helper==2.0')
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
    def browse(lang='en-US', scheme='light', size=(1200, 820), touch=False):
        ctx = browser.new_context(locale=lang, color_scheme=scheme, viewport={'width': size[0], 'height': size[1]}, has_touch=touch, accept_downloads=True)
        ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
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
    def allow(page, tool, say='once'):
        card = page.locator(f'[data-ask={tool}]'); card.wait_for(); what = card.locator('[data-ask-what]').inner_text(); b = card.locator(f'[data-say={say}]:not([disabled])'); b.wait_for(); return card, what, b
    def done(page): page.locator('#stop').wait_for(state='detached')

    import io, zipfile
    now = int(time.time() * 1000)
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': f'seed-{i}', 'body': b} for i, b in enumerate([
        {'k': 'group', 'id': 'g-seed', 'title': 'Kitchen', 'at': now}, {'k': 'place', 'id': 'g-seed', 'parent': None, 'rank': -1},
        {'k': 'chat', 'id': 'c-seed', 'title': 'Seeded chat', 'model': 'm', 'at': now, 'named': True}, {'k': 'place', 'id': 'c-seed', 'parent': 'g-seed', 'rank': 0},
        {'k': 'turn', 'chat': 'c-seed', 'turn': {'id': 's1', 'role': 'user', 'content': 'How long do eggs boil?', 'at': now + 1}},
        {'k': 'turn', 'chat': 'c-seed', 'turn': {'id': 's2', 'role': 'assistant', 'model': 'm', 'content': 'About **seven** minutes.', 'at': now + 2}}])]}).raise_for_status()
    A = browse(); asked_before = Model.n
    r = boss.post('/api/askcat/memory', json={'text': 'Likes soft eggs', 'own': True, 'chat': 'c-seed', 'turn': 's1'}); check(r.status_code == 200, f'a memory put in ({r.status_code})')
    A.locator('#chat-list [data-kind=group]', has_text='Kitchen').click(); row = A.locator('#chat-list [data-kind=chat]', has_text='Seeded chat'); row.wait_for()
    row.click(button='right'); item = A.locator('[role=menu] [data-item="Download as Markdown"]'); item.wait_for(); shot(A, 'export-menu.png')
    with A.expect_download() as d: item.click()
    dl = d.value; md = pathlib.Path(dl.path()).read_text()
    check(dl.suggested_filename == 'Seeded chat.md' and '# Seeded chat' in md and md.index('How long do eggs boil?') < md.index('About **seven** minutes.'), f'one chat, from its menu: Markdown ({dl.suggested_filename!r})')
    A.click('#import-open'); A.locator('#export-chats').wait_for(); A.locator('#export-chats').scroll_into_view_if_needed(); shot(A, 'export-section.png')
    check(A.locator('#export-memories').get_attribute('data-state') == 'checked', 'memories in, by default')
    A.click('#export-all'); A.locator('#export-result[data-state=done]').wait_for(timeout=30_000); said = A.locator('#export-result').inner_text()
    check('1 chats' in said and 'Exports' in said, f'made, and where it is ({said!r})'); shot(A, 'export-done.png')
    with A.expect_download() as d: A.click('#export-download')
    dl = d.value; zpath = pathlib.Path(data) / 'all.zip'; dl.save_as(zpath); z = zipfile.ZipFile(zpath)
    man = json.loads(z.read('manifest.json'))
    check(dl.suggested_filename.startswith('askcat-') and man['format'] == 'askcat-export' and man['chats'] == 1 and man['memories'] == 1, f'downloaded: the zip ({dl.suggested_filename!r}, {man})')
    A.set_input_files('#import-file', str(zpath)); A.locator('#import-result[data-state=done]').wait_for(timeout=30_000); said = A.locator('#import-result').inner_text()
    check('From askcat: 1 added' in said and 'In the chat list, in the group “Imported from askcat ' in said and '0 memories brought back' in said and '1 weren’t' in said, f'imported: said ({said!r})')
    A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached')
    imp = A.locator('#chat-list [data-kind=group]', has_text='Imported from askcat'); imp.wait_for(); imp.click()
    kit = A.locator('#chat-list [data-kind=group]', has_text='Kitchen'); wait(A, "document.querySelectorAll('#chat-list [data-kind=group]').length === 3")
    for i in range(2):  # (the one inside the import's: the one that's shut)
        if A.locator('#chat-list [data-kind=chat]', has_text='Seeded chat').count() < 2: kit.nth(i).click(); A.wait_for_timeout(400)
    wait(A, "[...document.querySelectorAll('#chat-list [data-kind=chat]')].filter((e) => e.textContent.includes('Seeded chat')).length === 2")
    A.locator('#chat-list [data-kind=chat]:has([data-imported=askcat])', has_text='Seeded chat').click(); A.locator('header [data-imported=askcat]').wait_for(); A.wait_for_timeout(500)
    check('About seven minutes.' in A.locator('#turns').inner_text().replace('**', '') and A.locator('header [data-imported=askcat]').count() == 1, 'the chat: as it was, in its group, inside the import\'s'); shot(A, 'export-imported.png')
    A.click('#import-open'); A.locator('#import-chats').wait_for(); A.set_input_files('#import-file', str(zpath)); A.locator('#import-result[data-state=known]').wait_for(timeout=30_000)
    said = A.locator('#import-result').inner_text(); check('This export is here already' in said and A.locator('#import-again').is_visible(), f'the same again: said, and asked ({said!r})'); shot(A, 'export-known.png')
    for m in boss.get('/api/askcat/memory').json()['items']: boss.delete(f"/api/askcat/memory/{m['id']}")
    A.click('#import-again'); A.locator('#import-result[data-state=done]').wait_for(timeout=30_000)
    check('1 memories brought back' in A.locator('#import-result').inner_text(), 'again: the memory, gone meanwhile, back')
    A.click('#settings-tab-chats'); A.locator('#pane-chats #memory-open').wait_for(); A.click('#memory-open'); A.locator('#memory-list').wait_for(); came = A.locator('#memory-list [data-memory-came=askcat]'); came.wait_for()
    check(came.inner_text().startswith('Imported from askcat'), f'where it came from, said in the list ({came.inner_text()!r})'); shot(A, 'export-memory-came.png'); A.keyboard.press('Escape'); A.locator('#memory').wait_for(state='detached')
    A.keyboard.press('Escape')
    wait(A, "document.querySelectorAll('#chat-list [data-chat]').length && [...document.querySelectorAll('#chat-list [data-kind=group]')].filter((e) => e.textContent.includes('Imported from askcat')).length === 2")
    check(True, 'brought again when asked: a second group')
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': 'seed-m', 'body': {'k': 'chat', 'id': 'c-seed', 'title': 'Seeded chat', 'model': 'm', 'at': now, 'named': True}}]})
    check(Model.n == asked_before, f'no model was asked by any of it ({Model.n - asked_before})')
    K = browse('ko-KR', 'dark'); K.click('#import-open'); K.locator('#export-chats').wait_for(); K.wait_for_timeout(400)
    check('채팅 내보내기' in K.locator('#export-chats').inner_text() and 'askcat이 기억하는 것도 함께' in K.locator('#export-chats').inner_text(), 'Korean'); K.locator('#export-chats').scroll_into_view_if_needed(); shot(K, 'export-ko-dark.png')
    K.keyboard.press('Escape'); K.locator('#chat-list [data-kind=group]', has_text='Kitchen').first.click(); r2 = K.locator('#chat-list [data-kind=chat]', has_text='Seeded chat').first; r2.wait_for(); r2.click(button='right')
    check(K.locator('[role=menu] [data-item="Markdown으로 내려받기"]').count() == 1, 'the menu row, in Korean'); K.keyboard.press('Escape')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
