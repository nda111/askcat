"""The other apps' tools in askcat's page, in Chromium (step 2): the message box's Apps menu (off by default; turned on, the chat's request
carries them), an app tool's card (the app, what it reaches), the admin keeping an account from an app (the menu says so; a chat that tried
says so under the answer, with nothing to press), each app Read only or All in a chat (task 43), the admin's per-account apps in Server settings, and Settings' "For questions from the
apps". English and Korean. The apps' tools are two made-up apps' (corecat 1.10's registry); the model is a fake. Ports 8886-8889.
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
    check(A.locator('#apps').get_attribute('data-apps') == '', 'the Apps button: in the message box, none on')
    shot(A, 'apps-box.png')
    A.click('#apps'); row = A.get_by_text('notes', exact=True).first; row.wait_for(); shot(A, 'apps-menu.png')
    hint = lambda page, name: page.locator('[role=menu] [role=menuitemradio], [role=listbox] [role=option]').filter(has_text=name).first.get_attribute('title') or ''
    check('Can change things in it' in hint(A, 'notes') and 'Only reads' in hint(A, 'sheet-x'), f"the menu: what each app may do, as the pointer rests on it ({hint(A, 'notes')!r})")
    row.click(); wait(A, "document.querySelector('#apps')?.dataset.apps === 'notes'")
    check(True, 'turned on: notes')
    # (task 43) each app Read only or All: Read only by default with the server's own model; its change tools not sent
    check(A.locator('#apps').get_attribute('data-levels') == 'notes:read' and 'notes: Read only' in (A.locator('#apps').get_attribute('aria-label') or ''), f"Read only by default with the server's model ({A.locator('#apps').get_attribute('aria-label')!r})")
    ask(A, 'find it'); done(A); check('notes_find' in offered() and 'notes_add' not in offered(), f'Read only: the reading tools only ({sorted(offered())})')
    A.click('#apps'); items = A.locator('[role=menu] [role=menuitemradio]'); items.first.wait_for()
    labels = [x.strip() for x in items.all_inner_texts()]
    check(labels[:4] == ['notes', 'Read only', 'All', 'sheet-x'], f'the menu: Read only and All under an app on that changes things ({labels})'); shot(A, 'apps-levels.png')
    check('the server’s own models' in (items.nth(1).get_attribute('title') or ''), f"Read only's hint ({items.nth(1).get_attribute('title')!r})")
    items.nth(2).click(); wait(A, "document.querySelector('#apps')?.dataset.levels === 'notes:all'")
    check(True, 'set to All')
    ask(A, 'please note this in notes'); card, what, b = allow(A, 'notes_add')
    check(what == 'Add the note: cats', f"the card: the app's own words ({what!r})")
    check(card.locator('[data-ask-app=notes]').count() == 1 and 'Do this in notes?' in card.inner_text() and 'It reaches your notes.' in card.inner_text(), f'the card: the app and what it reaches ({card.inner_text()!r})')
    check({'notes_find', 'notes_add'} <= offered() and 'sheet-x_look_up' not in offered(), f'sent with the chat: notes only ({sorted(offered())})')
    shot(A, 'apps-card.png'); b.click(); done(A)
    check(A.locator('#apps').get_attribute('data-apps') == 'notes' and A.locator('#apps').get_attribute('data-levels') == 'notes:all', 'kept with the chat, at its level')
    A.reload(); A.wait_for_selector('#ask'); wait(A, "document.querySelector('#apps')?.dataset.levels === 'notes:all'"); check(True, 'its level kept through a reload')
    # (Korean: the two levels' words)
    K = browse('ko-KR'); K.click('#apps'); K.get_by_text('notes', exact=True).first.click(); wait(K, "document.querySelector('#apps')?.dataset.levels === 'notes:read'")
    K.click('#apps'); K.locator('[role=menu] [role=menuitemradio]').first.wait_for(); ko_ = [x.strip() for x in K.locator('[role=menu] [role=menuitemradio]').all_inner_texts()]
    check(ko_[:3] == ['notes', '읽기만', '모두'] and '앱: notes: 읽기만' == K.locator('#apps').get_attribute('aria-label'), f'Korean: the levels ({ko_}, {K.locator("#apps").get_attribute("aria-label")!r})'); shot(K, 'apps-levels-ko.png')
    K.keyboard.press('Escape'); K.context.close()
    # the admin keeps the account from notes: in Server settings
    A.click('#side-settings'); A.wait_for_selector('#settings'); check('For questions from the apps' in A.locator('#settings').inner_text(), 'Settings: the model for questions from the apps')
    A.click('#open-server'); A.wait_for_selector('#server')
    check(A.locator('#small-tools').count() == 0, "Server: no setting of task 42's narrowing (each chat's Read only / All instead)")
    acc = A.locator('[data-account=boss] [data-account-apps]'); acc.wait_for(); check(acc.get_attribute('data-account-apps') == '*' and 'All apps' in acc.inner_text(), 'Server: each account, all apps by default')
    acc.click(); A.get_by_text('notes', exact=True).last.click()
    wait(A, "document.querySelector('[data-account=boss] [data-account-apps]')?.dataset.accountApps === 'sheet-x'")
    check('1 of 2 apps' in acc.inner_text(), f'the admin took notes away ({acc.inner_text()!r})'); shot(A, 'apps-admin.png')
    for d in ('[role=menu], [role=listbox]', '#server', '#settings'):  # (the menu first: Esc closes one at a time)
        if A.locator(d).count(): A.keyboard.press('Escape'); A.locator(d).first.wait_for(state='detached')
    A.reload(); A.wait_for_selector('#ask'); A.click('#apps')
    A.locator('[role=menu], [role=listbox]').first.wait_for()
    check('turned its tools off for your account' in hint(A, 'notes'), f"the menu: kept by the admin, said so ({hint(A, 'notes')!r})")
    A.keyboard.press('Escape')
    # a chat that had notes on: tried, refused; said under the answer, nothing to press
    chat_ = A.evaluate("() => Object.values(window.__askcatData()).find((c) => c.apps?.includes('notes'))?.id")
    check(bool(chat_), 'the chat keeps its apps (synced)'); A.locator(f'[data-chat="{chat_}"]').first.click(); A.wait_for_selector('#turns')
    ask(A, 'find the cats'); done(A)
    ref = A.locator('[data-refused-why=admin]').last; ref.wait_for()
    check("the server’s admin has turned off the tools of notes" in ref.inner_text() and ref.locator('button').count() == 0, f'refused by the admin: said, nothing to press ({ref.inner_text()!r})')
    shot(A, 'apps-refused.png')
    # Korean
    K = browse('ko-KR'); K.click('#apps'); K.locator('[role=menu], [role=listbox]').first.wait_for()
    said = K.locator('[role=menu], [role=listbox]').first.inner_text()
    check('관리자' in hint(K, 'notes') and 'sheet-x' in said, f"Korean: the menu ({hint(K, 'notes')!r})"); shot(K, 'apps-ko.png')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
