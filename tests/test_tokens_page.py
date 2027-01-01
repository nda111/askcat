"""Settings → Tokens for agents, in Chromium: a token made with its scopes (read always; can't-be-undone only beside change), shown once, listed with
its scopes and last use, ended; a device connected by its code (from the link the terminal prints): the name and address that asked shown, scopes
chosen, allowed, the program given its token; a code said no to; Claude Code and Codex: the askcat-mcp lines to add it to their settings, copied. English and Korean. The model is a fake. Ports 8852-8855.
Run: uv run python tests/test_tokens_page.py [folder for pictures]"""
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

SERVER, HUB_PORT, WEB_PORT, MODEL_PORT = 8852, 8853, 8854, 8855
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
model, web = serve(Model, MODEL_PORT), serve(functools.partial(Quiet, directory=ROOT / 'apps/web/dist-test'), WEB_PORT)
home = f'http://askcat.csw.localhost:{web.server_port}/'
data = tempfile.mkdtemp(prefix='askcat-work-')
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{model.server_port}"\ncontext = 32768\nimage_url = ""\nsearch_url = "http://127.0.0.1:9"\n')
SERVE = f"""
import os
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

    A = browse()
    def settings(page):
        page.click('#import-open'); page.locator('#pane-data').wait_for(); page.click('#settings-tab-programs'); page.locator('#agent-tokens').wait_for(); page.locator('#agent-tokens').scroll_into_view_if_needed()
    settings(A)
    check(A.locator('#token-list').inner_text().strip() == 'No tokens yet.', 'none yet')
    A.click('#make-token-open'); A.fill('#token-name', 'Claude Code')
    check(A.locator('#token-scope-read').get_attribute('data-state') == 'checked' and A.locator('#token-scope-read').is_disabled(), 'read: always')
    check(A.locator('#token-scope-lasting').is_disabled() and A.locator('#token-scope-change').get_attribute('data-state') == 'unchecked', "change: off; can't be undone: only beside change")
    A.click('#token-scope-change'); A.click('#token-scope-lasting'); A.click('#token-scope-change')
    check(A.locator('#token-scope-lasting').get_attribute('data-state') == 'unchecked', "change off again: can't-be-undone off with it")
    A.click('#token-scope-change'); shot(A, 'tokens-make.png'); A.click('#token-make')
    A.locator('#token-made').wait_for(); tok = A.locator('#token-value').inner_text().strip(); shot(A, 'tokens-made.png')
    r = httpx.get(f'{SRV}/api/askcat/tokens/this', headers={'Authorization': f'Bearer {tok}'}).json()
    check(r.get('scopes') == ['read', 'change'] and r.get('name') == 'Claude Code', f'the token shown works, with its scopes ({r})')
    row = A.locator('#token-list [data-token]'); row.wait_for()
    check(row.locator('[data-scopes]').get_attribute('data-scopes') == 'read change' and 'Read · Change · Not used yet' in row.inner_text(), f'listed: name, scopes, last use ({row.inner_text()!r})')
    A.click('#token-made-close'); A.locator('#token-value').wait_for(state='detached'); check(A.locator('#token-value').count() == 0, 'shown once: gone when closed')
    A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached'); settings(A)
    check(tok not in A.locator('#settings').inner_text(), 'not shown again')
    # (Claude Code and Codex: right below the tokens, the lines to add askcat-mcp, placeholders only, each block copied)
    h = A.locator('#harnesses'); A.click('#harnesses-how'); h.locator('[data-lines=token]').wait_for(); h.scroll_into_view_if_needed(); said = h.inner_text()
    check(A.evaluate("document.querySelector('#agent-tokens').nextElementSibling?.id") == 'harnesses', 'Claude Code and Codex: just after Tokens for agents')
    check('Claude Code and Codex' in said and 'claude mcp add --scope user askcat -- askcat-mcp' in said and 'codex mcp add askcat -- askcat-mcp' in said
          and 'uv tool install askcat-mcp' in said and 'askcat login' in said, f'the lines to add askcat-mcp ({said!r})')
    check('ASKCAT_TOKEN=YOUR_TOKEN' in said and 'https://your-server.example' in said and SRV not in said, 'placeholders only: no address or token of anyone')
    h.locator('[data-lines=add] button').click(); A.locator('[data-sonner-toast]', has_text='Copied').first.wait_for()
    check(A.evaluate('navigator.clipboard.readText()') == 'claude mcp add --scope user askcat -- askcat-mcp\ncodex mcp add askcat -- askcat-mcp', 'the lines copied as they are')
    shot(A, 'harnesses.png')
    # (a device: as the terminal app begins it)
    robot = httpx.Client(base_url=SRV)
    d = robot.post('/api/askcat/device', json={'name': 'askcat-cli on laptop'}).json()
    A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached')
    A.goto(home + '#device/' + d['user_code'].replace('-', '')); A.wait_for_selector('#ask')
    A.locator('#device-asks').wait_for()
    said = A.locator('#device-asks').inner_text()
    check('“askcat-cli on laptop” asks to use askcat' in said and 'From 127.0.0.1' in said, f'the link: Settings opened at the code, the name and the address that asked shown ({said!r})')
    check('#device' not in A.url, 'the code taken out of the address')
    shot(A, 'tokens-device.png')
    A.click('#device-allow'); A.locator('#device-asks').wait_for(state='detached')
    got = robot.post('/api/askcat/device/token', json={'device_code': d['device_code']}).json()
    check('token' in got and httpx.get(f"{SRV}/api/askcat/tokens/this", headers={'Authorization': f"Bearer {got.get('token')}"}).json().get('scopes') == ['read'], f'allowed: read only, as chosen by default ({got})')
    wait(A, "document.querySelectorAll('#token-list [data-token]').length === 2")
    check('askcat-cli on laptop' in A.locator('#token-list').inner_text(), 'the device in the list')
    # (said no to, typed by hand)
    d2 = robot.post('/api/askcat/device', json={'name': 'someone else'}).json()
    A.click('#connect-device-open'); A.fill('#device-code', d2['user_code'].lower()); A.click('#device-look'); A.locator('#device-asks').wait_for(); A.click('#device-deny')
    A.locator('#device-asks').wait_for(state='detached')
    check(robot.post('/api/askcat/device/token', json={'device_code': d2['device_code']}).json().get('detail') == 'access_denied', 'said no: the program hears so')
    A.click('#connect-device-open'); A.fill('#device-code', 'BBBB-BBBB'); A.click('#device-look')
    A.locator('[data-sonner-toast]', has_text='no such code').first.wait_for()
    check(True, 'a code not there: said')
    # (ended)
    first = A.locator('#token-list [data-token]').first
    first.locator('button').click(); A.locator('#confirm').get_by_role('button', name='End').click()
    wait(A, "document.querySelectorAll('#token-list [data-token]').length === 1")
    check(httpx.get(f'{SRV}/api/core/me', headers={'Authorization': f'Bearer {tok}'}).status_code == 401, 'ended: its program signed out')
    # (Korean)
    K = browse('ko-KR'); settings(K)
    said = K.locator('#agent-tokens').inner_text()
    check('에이전트용 토큰' in said and '기기 연결' in said and '토큰 만들기' in said, f'Korean ({said[:80]!r})')
    K.click('#make-token-open'); shot(K, 'tokens-ko.png')
    check('되돌릴 수 없는 일' in K.locator('#make-token').inner_text(), 'Korean: the scopes')
    K.click('#harnesses-how'); K.locator('#harnesses [data-lines=token]').wait_for(); said = K.locator('#harnesses').inner_text()
    check('Claude Code와 Codex' in said and 'askcat login의 로그인' in said and 'codex mcp add askcat -- askcat-mcp' in said, f'Korean: Claude Code and Codex ({said[:80]!r})')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
