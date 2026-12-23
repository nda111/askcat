"""A long chat's early part read as a summary (summary.py), in Chromium: the page says it's being summarised while it is, then that the early part is read as a summary;
the summary opens and reads; it's still there after a reload (asked of the server); English and Korean. A made-up chat; the model is a fake (its "summary" a fixed text).
Ports 8848 to 8851. Set up as tests/test_export_page.py.
Run: uv run python tests/test_summary_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, subprocess, sys, tempfile, threading, time
import httpx
from playwright.sync_api import sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD = 'correct horse'
SERVER, HUB_PORT, MODEL_PORT, WEB_PORT = 8848, 8849, 8850, 8851
failed = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg, flush=True)
    if not cond: failed.append(msg)
def wait(page, js, most=20):
    end = time.monotonic() + most
    while not page.evaluate(js):
        assert time.monotonic() < end, f'waited too long for {js}'
        time.sleep(0.03)
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

SUMMARY = '- Facts:\n  - The gate code of the garden is CODE-4471.\n- Open questions:\n  - Which roses to plant.'
class Model(http.server.BaseHTTPRequestHandler):
    sums, answers = 0, 0
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion'], 'model_info': {'x.context_length': 4096}})
        first = b['messages'][0]['content'] if b['messages'] else ''
        if 'You keep the running summary' in first:
            Model.sums += 1; time.sleep(1.5)  # (slow enough to be seen)
            said = SUMMARY if 'Summary so far' not in b['messages'][1]['content'] else '- Facts:\n  - The talk went on about the garden.'  # (what a part adds)
        else:
            Model.answers += 1; said = 'Fine.' if 'title' not in str(b['messages'][-1]['content']) else 'Garden'
        self.send_response(200); self.end_headers()
        self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': said}, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

SRV, HUB = f'http://127.0.0.1:{SERVER}', f'http://hub.csw.localhost:{HUB_PORT}'
env = {**os.environ, 'PATH': f"{ROOT / '.venv/bin'}:{os.environ['PATH']}"}
def serve(handler, port):
    s = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s
hub_out = pathlib.Path(tempfile.mkdtemp(prefix='askcat-hub-'))
build = subprocess.Popen(['npm', 'run', 'build:test', '-w', '@askcat/web'], cwd=ROOT, stdout=subprocess.DEVNULL, env=env)
subprocess.run(['node', 'node_modules/@corecat/client/test-hub/build.mjs', '--app', 'askcat', '--out', str(hub_out)], cwd=ROOT, check=True, stdout=subprocess.DEVNULL, env=env)
assert build.wait() == 0
(hub_out / '_corecat').mkdir(); (hub_out / '_corecat/site.json').write_text('{}')
serve(functools.partial(Quiet, directory=str(hub_out)), HUB_PORT)
serve(Model, MODEL_PORT); serve(functools.partial(Quiet, directory=ROOT / 'apps/web/dist-test'), WEB_PORT)
home = f'http://askcat.csw.localhost:{WEB_PORT}/'
data = tempfile.mkdtemp(prefix='askcat-work-')
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{MODEL_PORT}"\ncontext = 4096\nimage_url = ""\nsearch_url = "http://127.0.0.1:9"\n')
SERVE = f"""
from corecat import config as C
from corecat.server import create_app
import askcat_server.plugin as askcat
import uvicorn
import corecat.core as K
K.API_PER_MINUTE = 100_000
uvicorn.run(create_app(C.load({data!r}, port={SERVER}, hub_origins={HUB!r}), apps=[askcat.app]), host='127.0.0.1', port={SERVER}, log_level='warning')
"""
server = p = None
try:
    server = subprocess.Popen([str(ROOT / '.venv/bin/python'), '-c', SERVE], cwd=str(ROOT), env={**env, 'CORECAT_NO_UPDATES': '1', 'CORECAT_NO_MDNS': '1', 'CORECAT_NO_TAILSCALE': '1', 'CORECAT_NO_DIALOG': '1', 'ASKCAT_LIGHT_MODEL': ''})
    for _ in range(300):
        try: httpx.get(f'{SRV}/api/core/server'); break
        except httpx.HTTPError: time.sleep(.1)
    boss = httpx.Client(base_url=SRV)
    boss.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}); boss.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD})
    boss.put('/api/askcat/memory', json={'use': False, 'auto': False})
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

    now = int(time.time() * 1000) - 3_600_000
    ops = [{'k': 'chat', 'id': 'c-long', 'title': 'The garden', 'model': 'ollama/m', 'at': now, 'named': True}, {'k': 'place', 'id': 'c-long', 'parent': None, 'rank': -1}]
    for i in range(14):  # (made up: long enough not to fit in 4096 tokens)
        ops += [{'k': 'turn', 'chat': 'c-long', 'turn': {'id': f'q{i}', 'role': 'user', 'content': f'Question {i} about the garden. ' + 'blah ' * 150, 'at': now + 10 * i}},
                {'k': 'turn', 'chat': 'c-long', 'turn': {'id': f'a{i}', 'role': 'assistant', 'model': 'ollama/m', 'content': f'Answer {i}. ' + 'words ' * 150, 'at': now + 10 * i + 1}}]
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': f'seed-{i}', 'body': b} for i, b in enumerate(ops)]}).raise_for_status()

    A = browse()
    A.locator('#chat-list [data-kind=chat]', has_text='The garden').click(); A.locator('[data-turn=a13]').wait_for()
    A.fill('#ask', 'What was the gate code?'); A.keyboard.press('Enter')
    A.locator('[data-summarising]').wait_for(timeout=15_000)
    check('Summarising the early part of the chat' in A.locator('[data-summarising]').inner_text(), 'while it is made: said'); shot(A, 'summary-making.png')
    A.locator('#stop').wait_for(state='detached', timeout=30_000)
    note = A.locator('[data-answer]').last.locator('[data-summed]'); note.wait_for()
    check(Model.sums >= 1 and 'its early part is read as a summary' in note.inner_text() and A.locator('[data-summarising]').count() == 0 and A.locator('[data-answer]').last.locator('[data-unread]').count() == 0, f'then: the early part is read as a summary ({note.inner_text()!r})')
    note.locator('[data-summary-open]').click(); A.locator('[data-summary-text]').wait_for()
    A.wait_for_timeout(1500)  # (every fade over: the greeting's going, as a chat is opened from the new chat's screen, and the card's coming)
    PROBE = '''() => { const c = document.querySelector('[data-summary]'), r = c.getBoundingClientRect(), o = []; for (let e = c; e; e = e.parentElement) o.push(getComputedStyle(e).opacity)
      const pts = [[r.left + 10, r.top + 10], [r.right - 10, r.bottom - 10], [(r.left + r.right) / 2, (r.top + r.bottom) / 2]]
      return { op: o, bg: getComputedStyle(c).backgroundColor, inside: r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight, over: pts.map(([x, y]) => c.contains(document.elementFromPoint(x, y))), greet: !!document.querySelector('#greeting'), greetOp: document.querySelector('#greeting') && getComputedStyle(document.querySelector('#greeting').closest('[style]') || document.querySelector('#greeting')).opacity } }'''
    seen = A.evaluate(PROBE)
    check(all(x == '1' for x in seen['op']) and not seen['bg'].endswith(', 0)') and seen['inside'] and all(seen['over']), f'once its fade is over: opaque, above the messages, inside the view ({seen})')
    check(not seen['greet'], 'a chat with turns: no greeting')
    check('CODE-4471' in A.locator('[data-summary-text]').inner_text() and 'first' in A.locator('[data-summary]').inner_text(), 'the summary opens, and reads'); shot(A, 'summary-open.png')
    A.keyboard.press('Escape'); A.locator('[data-summary]').wait_for(state='detached')
    A.reload(); A.wait_for_selector('#ask'); A.locator('[data-answer]').last.locator('[data-summed]').wait_for()
    A.locator('[data-answer]').last.locator('[data-summary-open]').click(); A.locator('[data-summary-text]').wait_for()
    check('CODE-4471' in A.locator('[data-summary-text]').inner_text(), 'after a reload: read from the server'); A.keyboard.press('Escape')

    K = browse('ko-KR', 'dark')
    K.locator('#chat-list [data-kind=chat]', has_text='The garden').click(); n = K.locator('[data-answer]').last.locator('[data-summed]'); n.wait_for()
    check('앞부분은 요약으로 읽어요' in n.inner_text() and '요약 보기' in n.inner_text(), f'Korean ({n.inner_text()!r})')
    n.locator('[data-summary-open]').click(); K.locator('[data-summary-text]').wait_for()
    K.wait_for_timeout(1500); seen = K.evaluate(PROBE)
    check(all(x == '1' for x in seen['op']) and seen['inside'] and all(seen['over']) and not seen['greet'], f'Korean, dark: the same, and no greeting ({seen})')
    check('앞부분 요약' in K.locator('[data-summary]').inner_text(), 'Korean: the summary'); shot(K, 'summary-ko-dark.png')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
