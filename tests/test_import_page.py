"""Chats imported from another service, in Chromium: Settings' section (opened from the chat list), an export from this computer, how far, the summary; the chats in the list with their mark, a
branch, a picture and a file said missing; imported again. A made-up export only; the model is a fake that is never asked. Set up as tests/test_workspace_page.py.
Run: uv run python tests/test_import_page.py [folder for pictures]"""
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
    sys.path.insert(0, str(ROOT / 'tests'))
    PNG = bytes.fromhex('89504e470d0a1a0a0000000d4948445200000001000000010806000000') + bytes.fromhex('1f15c4890000000d49444154789c6360f8cfc0f00f0005fe02fedcccda5a0000000049454e44ae426082')
    def node(nid, parent, children, role=None, parts=None, t=0.0, model=None):
        return nid, {'id': nid, 'parent': parent, 'children': children, 'message': None if role is None else {'id': nid, 'author': {'role': role}, 'create_time': t, 'content': {'content_type': 'text' if all(isinstance(p, str) for p in parts) else 'multimodal_text', 'parts': parts}, 'metadata': {'model_slug': model} if model else {}}}
    m = dict([node('r', None, ['u1']), node('u1', 'r', ['a1', 'a1b'], 'user', ['What is a good name for a bakery?', {'content_type': 'image_asset_pointer', 'asset_pointer': 'file-service://file-Logo1'}], 1_700_000_001.0),
              node('a1', 'u1', [], 'assistant', ['**Crumb & Co.** is warm and short.', {'content_type': 'image_asset_pointer', 'asset_pointer': 'file-service://file-Gone2'}], 1_700_000_002.0, 'gpt-4o'),
              node('a1b', 'u1', [], 'assistant', ['How about *Rise*?'], 1_700_000_003.0, 'gpt-4o')])
    conv = {'title': 'Bakery names', 'create_time': 1_700_000_000.0, 'update_time': 1_700_000_003.0, 'mapping': m, 'current_node': 'a1', 'conversation_id': 'b1'}
    old = {'title': 'An old one', 'create_time': 1_500_000_000.0, 'update_time': 1_500_000_001.0, 'conversation_id': 'b2', 'current_node': 'a', 'mapping': dict([node('r', None, ['u']), node('u', 'r', ['a'], 'user', ['hi'], 1_500_000_000.0), node('a', 'u', [], 'assistant', ['hello'], 1_500_000_001.0, 'gpt-3.5')])}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z: z.writestr('conversations.json', json.dumps([conv, old])); z.writestr('file-Logo1-logo.png', PNG)
    export = pathlib.Path(data) / 'export-made-up.zip'; export.write_bytes(buf.getvalue())

    A = browse()
    ask(A, 'hello'); done(A); A.wait_for_timeout(1500); asked_before = Model.n
    A.click('#import-open'); A.locator('#import-chats').wait_for(); wait(A, "(() => { const r = document.querySelector('#import-chats').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight })()"); check(True, 'from the chat list: Settings, at the import'); shot(A, 'import-section.png')
    A.set_input_files('#import-file', str(export)); A.locator('#import-result[data-state=done]').wait_for(timeout=30_000)
    said = A.locator('#import-result').inner_text(); check('From ChatGPT: 2 added, 0 brought up to date, 0 already here, 0 not imported.' in said and '1 files the export only named' in said, f'the summary ({said!r})'); shot(A, 'import-done.png')
    A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached')
    imp = A.locator('#chat-list [data-kind=group]', has_text='Imported from ChatGPT'); imp.wait_for()
    imp.click(); rows = A.locator('#chat-list [data-imported=chatgpt]'); wait(A, "document.querySelectorAll('#chat-list [data-imported=chatgpt]').length >= 1 && document.querySelectorAll('#chat-list [data-kind=group]').length === 2")
    check(A.locator('#chat-list [data-kind=group]').count() == 2, 'the other path: a group of branches, in the import\'s group')
    order = A.evaluate("() => [...document.querySelectorAll('#chat-list [data-chat]')].map((e) => e.dataset.kind + ':' + e.textContent)"); g_ = next(i for i, x in enumerate(order) if x.startswith('group:') and 'Imported' not in x); o_ = next(i for i, x in enumerate(order) if 'An old one' in x)
    check(g_ < o_, f'by their own times: the newer (with its branches) before the older ({order})')
    A.locator('#chat-list [data-kind=chat]', has_text='An old one').click(); A.locator('#chat-title').first.wait_for(); check(A.locator('header [data-imported=chatgpt]').get_attribute('title') == 'Imported from ChatGPT', 'its mark by the title, said')
    A.locator('#chat-list [data-kind=group]', has_text='Bakery names').click(); A.locator('#chat-list [data-kind=chat]', has_text='Bakery names').first.click(); A.locator('[data-missing]').wait_for()
    A.locator('#turns [data-file="file-Logo1-logo.png"] img').wait_for(state='attached', timeout=15_000)  # (the picture's small copy: the server makes it a moment after the import, and the chip asks again every 1.5s (files.ts usePicture))
    check('Crumb & Co.' in A.locator('#turns').inner_text() and 'file-Gone2' in A.locator('[data-missing]').inner_text() and A.locator('#turns img').count() >= 1, 'the chat: its words, its picture, the one missing said'); shot(A, 'import-chat.png')
    check(Model.n == asked_before, f'no model was asked by any of it ({Model.n - asked_before})')
    A.click('#import-open'); A.locator('#import-chats').wait_for(); A.set_input_files('#import-file', str(export)); A.locator('#import-result[data-state=done]').wait_for(timeout=30_000); A.wait_for_timeout(300)
    check('0 added, 0 brought up to date, 2 already here' in A.locator('#import-result').inner_text() and '2 of them were here already' in A.locator('#import-result').inner_text(), 'imported again: none twice, said')
    check(A.locator('#import-again').is_visible(), 'and offered as copies in a new group'); shot(A, 'import-known.png')
    A.click('#import-dismiss'); A.locator('#import-again').wait_for(state='detached'); check(A.locator('#chat-list [data-kind=group]', has_text='Imported from ChatGPT').count() == 1, 'not wanted: nothing more'); A.keyboard.press('Escape')
    K = browse('ko-KR', 'dark'); K.click('#import-open'); K.locator('#import-chats').wait_for(); K.wait_for_timeout(400); check('채팅 가져오기' in K.locator('#import-chats').inner_text() and '0개 추가' in K.locator('#import-result').inner_text(), 'Korean, the last summary there too'); shot(K, 'import-ko-dark.png')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
