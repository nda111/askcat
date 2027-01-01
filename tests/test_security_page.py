"""The security review's page findings (tasks/52), in Chromium: askcat's page says its policy (script-src 'self', object-src 'none',
base-uri 'none') and works under it (no violation as it connects and answers, a figure drawn); SVG cleaned of every outside url(), however
it's written; disconnecting forgets the keys the server kept for this browser. Set up as tests/test_beta_page.py. Ports 8964 to 8967.
Run: uv run python tests/test_security_page.py"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, re, subprocess, sys, tempfile, threading, time
import httpx
from playwright.sync_api import sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD = 'correct horse'
SERVER, HUB_PORT, MODEL_PORT, WEB_PORT = 8964, 8965, 8966, 8967
FIGURE = '<svg viewBox="0 0 10 10"><rect width="10" height="10" fill="teal"/></svg>'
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
class Model(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 4096}})
        self.send_response(200); self.end_headers()
        last = max((i for i, m in enumerate(b['messages']) if m['role'] == 'user'), default=0)
        drew = any(m['role'] == 'tool' for m in b['messages'][last:])
        m = {'role': 'assistant', 'content': 'Here: $x^2$'} if drew or not b.get('tools') else {'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': 'show_figure', 'arguments': {'code': FIGURE, 'alt': 'A teal square'}}}]}
        self.wfile.write((json.dumps({'message': m, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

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

# ---------- the policy, as the page says it ----------
html = (ROOT / 'apps/web/dist-test/index.html').read_text()
m = re.search(r'http-equiv="Content-Security-Policy" content="([^"]*)"', html)
policy = (m.group(1) if m else '').replace('&#39;', "'")
for d in ("script-src 'self'", "object-src 'none'", "base-uri 'none'"):
    check(d in [x.strip() for x in policy.split(';')], f'the page says {d} ({policy[:80]}…)')
check(html.index('Content-Security-Policy') < html.index('<script'), 'the policy before any script')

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
    ctx = browser.new_context(locale='en-US', viewport={'width': 1200, 'height': 820})
    ctx.add_init_script(f"try {{ if (location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)}) }} catch {{}}")  # (not in the figure's sandboxed frame)
    ctx.add_init_script("window.__csp = []; addEventListener('securitypolicyviolation', (e) => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI), true)")
    P = ctx.new_page(); P.set_default_timeout(20_000); P.on('pageerror', lambda e: check(False, f'a page error: {e}')); P.goto(home)
    P.click('#connect'); P.wait_for_url(lambda u: u.startswith(f'{HUB}/connect/')); P.wait_for_load_state('load')
    P.fill('#server', SRV); P.click('button'); P.wait_for_url(lambda u: u.startswith(SRV))
    P.wait_for_selector('#username', state='visible'); P.fill('#username', 'boss'); P.fill('#password', PASSWORD); P.keyboard.press('Enter')
    P.wait_for_url(lambda u: u.startswith(f'{SRV}/connect?')); P.wait_for_selector('#go', state='visible'); P.click('#go'); P.wait_for_url(lambda u: u.startswith(home)); P.wait_for_selector('#ask')
    wait(P, "document.querySelector('#model')?.textContent.trim() === 'm'")

    # (an answer with maths (KaTeX) and a figure (its frame), under the policy)
    P.fill('#ask', 'draw a square'); P.keyboard.press('Enter')
    P.locator('#turns .answer .katex').first.wait_for(timeout=20_000)
    wait(P, "document.querySelectorAll('[data-figure-state=drawn]').length >= 1", 40)
    P.wait_for_timeout(800)
    check(P.evaluate('window.__csp') == [], f"no violation of the page's policy as it connects, answers with maths and draws a figure ({P.evaluate('window.__csp')})")

    # ---------- inert(): every url() that isn't the SVG's own ----------
    CASES = {
        'second url() in one attribute': ('<svg xmlns="http://www.w3.org/2000/svg"><rect fill="url(#a) url(https://evil.example/1)"/></svg>', 'fill'),
        'url() after a local one in a style': ('<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:url(#g);background:url(https://evil.example/2)"/></svg>', 'style'),
        'an escaped url() in a style': ('<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:u\\72l(https://evil.example/3)"/></svg>', 'style'),
        "an escaped url() in a style element": ('<svg xmlns="http://www.w3.org/2000/svg"><style>rect{fill:u\\72l(https://evil.example/4)}</style><rect/></svg>', None),
        'image-set() with a bare string': ('<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:image-set(\'https://evil.example/6\' 1x)"/></svg>', 'style'),
        '-webkit-image-set() in a style element': ('<svg xmlns="http://www.w3.org/2000/svg"><style>rect{background:-webkit-image-set("//evil.example/7" 1x)}</style><rect/></svg>', None),
        'filter=url(http)': ('<svg xmlns="http://www.w3.org/2000/svg"><rect filter="url( \'https://evil.example/5\')"/></svg>', 'filter'),
    }
    for what, (svg, attr) in CASES.items():
        out = P.evaluate('(s) => window.__askcatInert(s)', svg)
        bad = 'url(https' in out.replace(' ', '').replace("'", '').replace('"', '') or '\\' in out or 'evil.example' in out or (attr and f'{attr}=' in out)
        check(not bad, f'inert: {what}, gone ({out})')
    keep = P.evaluate('(s) => window.__askcatInert(s)', '<svg xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="g"/></defs><rect fill="url(#g)" style="stroke:url(#g)"/></svg>')
    check('fill="url(#g)"' in keep and 'stroke:url(#g)' in keep, f"inert: the SVG's own url(#…) kept ({keep})")

    # ---------- disconnecting: the server's copies for this browser forgotten ----------
    secret = P.evaluate("() => Object.entries(localStorage).find(([k]) => k.startsWith('askcat:secret:'))?.[1]")
    check(bool(secret), "the page's secret is there")
    H = {'X-Askcat-Secret': secret}
    pid = boss.post('/api/askcat/providers', headers=H, json={'name': 'acme', 'kind': 'openai', 'base': 'https://api.example.com/v1', 'key': 'FAKE-KEY', 'sealed': 'SEALED'}).json()['id']
    here = lambda: [x['key_here'] for x in boss.get('/api/askcat/providers', headers=H).json()['providers'] if x['id'] == pid]
    check(here() == [True], "the key kept for this browser's secret")
    P.locator('#btn-account').click(); P.click('#account-disconnect'); P.locator('#confirm').get_by_role('button', name='Disconnect').click()
    P.wait_for_selector('#welcome', timeout=15_000)
    end = time.monotonic() + 10
    while here() != [False] and time.monotonic() < end: time.sleep(0.1)
    check(here() == [False], 'disconnected: the key kept for this browser forgotten on the server')
    ctx.close()
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
