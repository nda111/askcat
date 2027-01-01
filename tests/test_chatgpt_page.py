"""Sign in with ChatGPT in Chromium, against a made-up OpenAI on this computer (tests/fake_openai.py: never OpenAI's, never a real sign-in): offered in the
model picker; Settings' section with OpenAI's "Continue with ChatGPT"; signed in by the server's own listener (a browser on the server's computer), the key
locked with the vault, "You're using your ChatGPT plan" once; "Using ChatGPT plan" by the model; an answer; the usage limit with Manage usage first, and
asked again; another browser signing in by pasting the address it landed on (a wrong one refused first); Usage as plan use; the admin's setting; an
account that isn't an admin sees none of it; Korean, dark. Set up as tests/test_import_page.py.
Run: uv run python tests/test_chatgpt_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, re, socket, subprocess, sys, tempfile, threading, time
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
sys.path.insert(0, str(ROOT / 'tests'))
from fake_openai import Fake
fake = Fake().start()
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{model.server_port}"\ncontext = 32768\nimage_url = ""\nsearch_url = ""\n')
SERVE = f"""
from corecat import config as C
from corecat.server import create_app
import askcat_server.plugin as askcat
import uvicorn
import corecat.core as K
K.API_PER_MINUTE = 100_000
uvicorn.run(create_app(C.load({data!r}, port={SERVER}, hub_origins={HUB!r}), apps=[askcat.app]), host='127.0.0.1', port={SERVER}, log_level='warning')
"""
VAULT = 'a vault password'
server = p = None
try:
    server = subprocess.Popen([str(ROOT / '.venv/bin/python'), '-c', SERVE], cwd=str(ROOT), env={**env, 'CORECAT_NO_UPDATES': '1', 'CORECAT_NO_MDNS': '1', 'CORECAT_NO_TAILSCALE': '1', 'CORECAT_NO_DIALOG': '1',
                                                                                     'ASKCAT_CHATGPT_ISSUER': fake.url, 'ASKCAT_CHATGPT_API': fake.api})
    for _ in range(300):
        try: httpx.get(f'{SRV}/api/core/server'); break
        except httpx.HTTPError: time.sleep(.1)
    boss = httpx.Client(base_url=SRV)
    boss.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}); boss.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD})
    boss.post('/api/core/admin/users', json={'username': 'cat', 'password': PASSWORD}).raise_for_status()
    p = sync_playwright().start(); browser = p.chromium.launch(executable_path=str(CHROME))
    def browse(lang='en-US', scheme='light', size=(1200, 820), who='boss'):
        ctx = browser.new_context(locale=lang, color_scheme=scheme, viewport={'width': size[0], 'height': size[1]})
        ctx.add_init_script(f"if (location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
        page = ctx.new_page(); page.set_default_timeout(20_000); page.on('pageerror', lambda e: check(False, f'a page error: {e}')); page.goto(home)
        page.click('#connect'); page.wait_for_url(lambda u: u.startswith(f'{HUB}/connect/')); page.wait_for_load_state('load')
        page.fill('#server', SRV); page.click('button'); page.wait_for_url(lambda u: u.startswith(SRV))
        page.wait_for_selector('#username', state='visible'); page.fill('#username', who); page.fill('#password', PASSWORD); page.keyboard.press('Enter')
        page.wait_for_url(lambda u: u.startswith(f'{SRV}/connect?')); page.wait_for_selector('#go', state='visible'); page.click('#go'); page.wait_for_url(lambda u: u.startswith(home)); page.wait_for_selector('#ask')
        wait(page, "document.querySelector('#model')?.textContent.trim() === 'm'")
        return page
    def shot(page, name): SHOTS and page.screenshot(path=str(SHOTS / name))
    def ask(page, words): page.fill('#ask', words); page.keyboard.press('Enter')
    def done(page): page.locator('#stop').wait_for(state='detached')

    A = browse()
    # ---------- offered, and Settings' section ----------
    # (next-49: the model menu is corecat's, the windows': ChatGPT under Others, with Connect)
    A.click('#model'); A.locator('[role=menu][data-state=open]').get_by_text('ChatGPT', exact=True).click()
    A.locator('#chatgpt-plan').wait_for(); btn = A.locator('#chatgpt-continue')
    check(btn.inner_text().strip() == 'Continue with ChatGPT' and btn.get_attribute('data-oai-siwc-button') == '' and btn.locator('svg').count() == 1, 'offered in the model picker; Settings opens at it, with OpenAI\'s button and logo')
    check(A.evaluate("getComputedStyle(document.querySelector('#chatgpt-continue')).backgroundColor") == 'rgb(0, 0, 0)', '…black, as approved')
    check(A.locator('#add-key').count() == 0, 'the keys\' form isn\'t opened for it')
    # (task 57: OpenAI recommends the label and says nothing of other languages (developers.openai.com/siwc/website): in Korean, in Korean)
    K0 = browse('ko-KR'); K0.click('#model'); K0.locator('[role=menu][data-state=open]').get_by_text('ChatGPT', exact=True).click(); K0.locator('#chatgpt-continue').wait_for()
    check(K0.locator('#chatgpt-continue').inner_text().strip() == 'ChatGPT로 계속하기', f"Korean: the button's words in Korean ({K0.locator('#chatgpt-continue').inner_text()!r})")
    shot(K0, 'chatgpt-continue-ko.png'); K0.context.close()
    shot(A, 'chatgpt-settings.png')
    # ---------- signed in by the server's own listener ----------
    with A.context.expect_page() as pi: btn.click()
    tab = pi.value
    tab.wait_for_url(lambda u: '/auth/callback' in u, timeout=20_000); tab.wait_for_load_state('load')
    check('Signed in with ChatGPT' in tab.inner_text('body'), 'the tab comes back to the server\'s listener, which says it\'s done')
    A.wait_for_selector('#vault-password'); A.fill('#vault-password', VAULT); A.fill('#vault-again', VAULT); A.click('#vault-go')
    A.locator('#chatgpt-welcome').wait_for()
    check('You’re using your ChatGPT plan' in A.locator('#chatgpt-welcome').inner_text() and A.locator('#chatgpt-welcome [data-manage-usage]').get_attribute('href') == 'https://chatgpt.com/settings/usage', 'the key locked with the vault; then, the first time: "You\'re using your ChatGPT plan", with Manage usage')
    A.wait_for_timeout(700); shot(A, 'chatgpt-welcome.png')
    A.click('#chatgpt-got-it'); A.locator('#chatgpt-welcome').wait_for(state='detached')
    A.locator('#chatgpt-who').wait_for(); check(fake.email in A.locator('#chatgpt-who').inner_text(), 'signed in, as whom')
    tab.close(); A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached')
    # ---------- chosen and asked ----------
    A.click('#model'); A.locator('[role=menu][data-state=open]').get_by_text('ChatGPT', exact=True).hover(); A.get_by_role('menuitemradio', name='GPT-6 (fake)').click()
    A.locator('#plan-line').wait_for()
    check('Using ChatGPT plan' in A.locator('#plan-line').inner_text() and A.locator('#plan-line a').get_attribute('href') == 'https://chatgpt.com/settings/usage', '"Using ChatGPT plan" by the model, with Manage usage')
    shot(A, 'chatgpt-composer.png')
    ask(A, 'hello'); done(A); wait(A, "document.querySelector('#turns').innerText.includes('Hello from the plan.')")
    check(True, 'answered by the plan')
    fake.mode = 'limit'; ask(A, 'again'); A.locator('[data-plan-error=limit]').wait_for()
    card = A.locator('[data-plan-error=limit]')
    check('Usage limit reached.' in card.inner_text() and card.locator('a').first.get_attribute('href') == 'https://chatgpt.com/settings/usage' and not re.search(r'\d+ ?(h|min|hour|minute)', card.inner_text()),
          'the usage limit: said, Manage usage first, no time guessed')
    A.wait_for_timeout(700); shot(A, 'chatgpt-limit.png')
    asked = len(fake.bodies); ask(A, 'and again'); A.wait_for_timeout(1500)
    check(len(fake.bodies) == asked and A.locator('[data-plan-error=limit]').count() >= 2, 'paused: the next one isn\'t sent')
    fake.mode = 'ok'; A.locator('[data-plan-error=limit] button').last.click(); A.wait_for_timeout(500)
    ask(A, 'once more'); done(A); wait(A, "document.querySelectorAll('#turns [data-plan-error]').length >= 2 && document.querySelector('#turns').innerText.split('Hello from the plan.').length >= 3")
    check(True, 'asked again by the person: answered')
    # ---------- usage ----------
    A.click('#usage-chip'); A.locator('#usage').wait_for(); A.locator('[data-plan-use]').first.wait_for()
    check(A.locator('#plan-usage [data-manage-usage]').count() == 1 and A.locator('[data-left=chatgpt-plan] [data-manage-usage]').count() == 1, 'Usage: plan use, not cost; Manage usage by the summary and in what\'s left')
    shot(A, 'chatgpt-usage.png'); A.keyboard.press('Escape')
    # ---------- the admin's setting ----------
    A.click('#side-settings'); A.click('#open-server'); A.locator('#chatgpt-signin').wait_for()
    check('1 signed in' in A.locator('#chatgpt-signin').inner_text() and 'Admins only' in A.locator('#chatgpt-signin').inner_text() and fake.email not in A.locator('#server').inner_text(), 'Server settings: who may, how many, never who')
    shot(A, 'chatgpt-admin.png'); A.keyboard.press('Escape'); A.keyboard.press('Escape')

    # ---------- another browser: signed in by pasting where it landed ----------
    B = browse()
    B.click('#side-settings'); B.locator('#chatgpt-open-here').wait_for()
    landed = {}
    def far(route):  # (OpenAI's page answers; where it sends the browser back to isn't reached from another device: kept, not gone to)
        r = route.fetch(max_redirects=0); landed['url'] = r.headers['location']
        route.fulfill(status=200, content_type='text/plain', body='This site can’t be reached')
    B.context.route(re.compile(re.escape(fake.url) + r'/api/accounts/authorize'), far)
    with B.context.expect_page() as pi: B.click('#chatgpt-continue')
    tab = pi.value
    end = time.monotonic() + 20
    while 'url' not in landed and time.monotonic() < end: B.wait_for_timeout(100)
    check('url' in landed, 'on another device the tab lands on 127.0.0.1, which isn\'t reached there')
    B.locator('#chatgpt-signing-in').wait_for(); B.wait_for_timeout(700); shot(B, 'chatgpt-paste.png')
    check('/auth/callback?code=' in B.locator('#chatgpt-looks-like').inner_text(), 'what the address looks like, in words')
    B.fill('#chatgpt-address', landed['url'].replace('127.0.0.1', 'localhost')); B.click('#chatgpt-finish'); B.locator('#chatgpt-paste-error').wait_for()
    check('http://127.0.0.1' in B.locator('#chatgpt-paste-error').inner_text(), 'a wrong address: refused, said how the right one looks')
    B.fill('#chatgpt-address', landed['url']); B.click('#chatgpt-finish')
    B.wait_for_selector('#vault-password'); B.fill('#vault-password', VAULT); B.click('#vault-go')
    B.locator('#chatgpt-who').wait_for(); B.wait_for_timeout(500)
    check(B.locator('#chatgpt-welcome').count() == 0, 'pasted: signed in; "You\'re using your ChatGPT plan" not shown again')
    tab.close(); B.bring_to_front(); shot(B, 'chatgpt-pasted.png'); B.locator('#settings').get_by_role('button', name='Close').last.click(); B.locator('#settings').wait_for(state='detached')
    B.click('#model'); B.locator('[role=menu][data-state=open]').get_by_text('ChatGPT', exact=True).hover(); B.get_by_role('menuitemradio', name='GPT-6 (fake)').click(); ask(B, 'hello from B'); done(B)
    wait(B, "document.querySelector('#turns').innerText.includes('Hello from the plan.')"); check(True, 'and used there')

    # ---------- Korean, dark ----------
    K = browse('ko-KR', 'dark'); K.click('#side-settings'); K.locator('#chatgpt-plan').wait_for(); K.wait_for_timeout(400)
    txt = K.locator('#chatgpt-plan').inner_text()
    check('사용량 관리' in txt and 'ChatGPT 요금제' in txt, 'Korean: its words'); shot(K, 'chatgpt-ko-dark.png')
    # ---------- an account that isn't an admin: none of it while it's "admin" ----------
    N = browse(who='cat'); N.click('#model'); N.wait_for_timeout(300)
    check(N.locator('[role=menu][data-state=open]').get_by_text('ChatGPT', exact=True).count() == 0, 'not an admin: not offered'); N.keyboard.press('Escape')
    N.click('#side-settings'); N.locator('#settings').wait_for(); N.wait_for_timeout(400); check(N.locator('#chatgpt-plan').count() == 0, '…nor in Settings')
    check(fake.log and all(k != 'authorize' or v['client_id'] in ('dynamic_agent_client',) or v['client_id'].startswith('oaiapp_') for k, v in [(x[0], x[1] if isinstance(x[1], dict) else {}) for x in fake.log] if k == 'authorize'), 'only the fake was asked')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
    fake.stop()
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
