"""The other apps' tools in askcat's page, in Chromium (step 2; task 47): no Apps switch (every app's tools in every chat, those for the
question given), an app tool's card (the app, what it reaches), Settings' "Apps’ tools" (the apps and their tools, read only), the
admin keeping an account from an app (Settings says so; a chat that tried says so under the answer, with nothing to press), the admin's
per-account apps in Server settings, and Settings' "For questions from the apps". English and Korean. The apps' tools are two made-up apps' (corecat 1.10's registry); the model is a fake. Ports 8886-8889.
Run: uv run python tests/test_apps_page.py [folder for pictures]"""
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
    last = {}
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 32768}})
        asked = next((m['content'] for m in reversed(b['messages']) if m['role'] == 'user'), ''); last = max((i for i, m in enumerate(b['messages']) if m['role'] == 'user'), default=0); n = sum(m['role'] == 'tool' for m in b['messages'][last:])
        plan = [('notes_add', {'title': 'cats'})] if 'note this' in asked else [('notes_find', {'words': 'cats'})] if 'find' in asked else []
        if b.get('tools'): Model.last = b
        self.send_response(200); self.end_headers()
        m = {'role': 'assistant', 'content': '' if n < len(plan) else 'All done.', **({'tool_calls': [{'function': {'name': plan[n][0], 'arguments': plan[n][1]}}]} if n < len(plan) else {})}
        self.wfile.write((json.dumps({'message': m, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

SERVER, HUB_PORT, WEB_PORT, MODEL_PORT = 8886, 8887, 8888, 8889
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
from corecat.plugin import App
NOTES, SHEET = App('notes', '1.0.0', color=('#aa3300', '#ff8855')), App('sheet-x', '1.0.0')
@NOTES.tool('find', 'Find notes by their words.', {{'words': {{'type': 'string'}}}}, kind='read', touches={{'en': 'your notes', 'ko': '메모'}})
def _find(call): return [{{'id': 'n1', 'title': 'About ' + call.args['words']}}]
@NOTES.tool('add', 'Add a note.', {{'title': {{'type': 'string'}}}}, kind='change', touches={{'en': 'your notes', 'ko': '메모'}}, card=lambda u, a, lang: ('메모 추가: ' if lang == 'ko' else 'Add the note: ') + a['title'])
def _add(call): return 'Added.'
@SHEET.tool('look_up', 'Look up a cell.', {{'cell': {{'type': 'string'}}}}, kind='read')
def _look(call): return call.args['cell'] + ' = 42'
uvicorn.run(create_app(C.load({data!r}, port={SERVER}, hub_origins={HUB!r}), apps=[askcat.app, NOTES, SHEET]), host='127.0.0.1', port={SERVER}, log_level='warning')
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

    offered = lambda: {t['function']['name'] for t in Model.last.get('tools') or []}

    A = browse()
    # (task 47) no Apps switch: no button without an MCP server; every app's tools in every chat, those for the question given (no embedding
    # model here: every tool that reads), the rest still run when the model names one, a change asked first on its card
    check(A.locator('#apps').count() == 0, 'no Apps button in the message box (no switch for the apps; no MCP server here)')
    shot(A, 'apps-box.png')
    ask(A, 'find it'); done(A); check({'notes_find', 'sheet-x_look_up'} <= offered() and 'notes_add' not in offered(), f"the server's model: the tools that read, of every app ({sorted(offered())})")
    ask(A, 'please note this in notes'); card, what, b = allow(A, 'notes_add')
    check(what == 'Add the note: cats', f"the card: the app's own words ({what!r})")
    check(card.locator('[data-ask-app=notes]').count() == 1 and 'Do this in notes?' in card.inner_text() and 'It reaches your notes.' in card.inner_text(), f'the card: the app and what it reaches ({card.inner_text()!r})')
    shot(A, 'apps-card.png'); b.click(); done(A)
    sent_ = A.evaluate("() => Object.values(window.__askcatData()).map((c) => [c.apps, c.reads, c.levels])")
    check(all(x == [None, None, None] for x in sent_), f'nothing of a switch kept with the chats ({sent_})')
    # Settings › Tools › Apps' tools, read only: the apps and their tools, by what they do
    A.click('#side-settings'); A.wait_for_selector('#settings'); A.click('#settings-tab-models'); A.click('#suited-open'); A.locator('#suited-models', has_text='For questions from the apps').wait_for()
    check(True, 'Settings: the model for questions from the apps (Models › Helper models)')
    A.click('#settings-tab-tools'); reach = A.locator('#pane-tools #reach'); reach.wait_for(); A.click('#reach-open'); reach.locator('[data-reach-app]').first.wait_for(); reach.scroll_into_view_if_needed()
    check('Apps’ tools' in reach.inner_text() and reach.locator('[data-reach-app]').count() == 2 and '1 read · 1 change' in reach.locator('[data-reach-app=notes]').inner_text(), f'Settings: the apps with tools ({reach.inner_text()!r})')
    reach.locator('[data-reach-app=notes] button[aria-expanded]').click(); reach.locator('[data-reach-app=notes] [data-reach-tool=notes_add]').wait_for()
    check(reach.locator('[data-reach-app=notes] [data-reach-kind=read] [data-reach-tool=notes_find]').count() == 1 and reach.locator('[data-reach-app=notes] [data-reach-kind=change] [data-reach-tool=notes_add]').count() == 1
          and 'Add a note.' in reach.inner_text() and reach.locator('input, [role=switch], [role=checkbox]').count() == 0, f'... its tools, by read and change; nothing to switch ({reach.inner_text()!r})')
    shot(A, 'apps-reach.png')
    # the admin keeps the account from notes: in Server settings
    A.click('#open-server'); A.wait_for_selector('#server')
    check(A.locator('#small-tools').count() == 0, "Server: no setting of task 42's narrowing")
    acc = A.locator('[data-account=boss] [data-account-apps]'); acc.wait_for(); check(acc.get_attribute('data-account-apps') == '*' and 'All apps' in acc.inner_text(), 'Server: each account, all apps by default')
    acc.click(); A.get_by_text('notes', exact=True).last.click()
    wait(A, "document.querySelector('[data-account=boss] [data-account-apps]')?.dataset.accountApps === 'sheet-x'")
    check('1 of 2 apps' in acc.inner_text(), f'the admin took notes away ({acc.inner_text()!r})'); shot(A, 'apps-admin.png')
    for d in ('[role=menu], [role=listbox]', '#server', '#settings'):  # (the menu first: Esc closes one at a time)
        if A.locator(d).count(): A.keyboard.press('Escape'); A.locator(d).first.wait_for(state='detached')
    A.reload(); A.wait_for_selector('#ask'); A.click('#side-settings'); A.wait_for_selector('#settings'); A.click('#settings-tab-tools'); A.click('#reach-open')
    wait(A, "document.querySelector('#reach [data-reach-app=notes]')?.hasAttribute('data-admin')")
    check('turned its tools off for your account' in A.locator('#reach [data-reach-app=notes]').inner_text(), 'Settings: kept by the admin, said so')
    A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached')
    # a chat asks: the tool tried, refused; said under the answer, nothing to press
    A.click('#new-chat') if A.locator('#new-chat').count() else None
    ask(A, 'find the cats'); done(A)
    ref = A.locator('[data-refused-why=admin]').last; ref.wait_for()
    check("the server’s admin has turned off the tools of notes" in ref.inner_text() and ref.locator('button').count() == 0, f'refused by the admin: said, nothing to press ({ref.inner_text()!r})')
    check('notes_find' not in offered() and 'sheet-x_look_up' in offered(), f'kept by the admin: not offered ({sorted(offered())})')
    shot(A, 'apps-refused.png')
    # Korean
    K = browse('ko-KR'); K.click('#side-settings'); K.wait_for_selector('#settings'); K.click('#settings-tab-tools'); r_ = K.locator('#pane-tools #reach'); r_.wait_for(); K.click('#reach-open'); r_.locator('[data-reach-app]').first.wait_for(); r_.scroll_into_view_if_needed()
    check('앱 도구' in r_.inner_text() and '읽기 1 · 바꾸기 0' in r_.locator('[data-reach-app=sheet-x]').inner_text() and '관리자' in r_.locator('[data-reach-app=notes]').inner_text(), f'Korean: Settings ({r_.inner_text()!r})')
    shot(K, 'apps-reach-ko.png')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
