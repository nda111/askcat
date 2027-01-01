"""A chat's workspace, in Chromium: the switch, the cards with exactly what's asked about, each step as it's taken, what a program says as it says it, the files and pictures it made, the same after a reload; and
the admin's part in Server settings. A real server and a real sandbox; the model is a fake that asks for what the question tells it to. Set up as tests/test_app.py (the hub: corecat's test hub).
Run: uv run python tests/test_workspace_page.py [folder for pictures]"""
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

# a picture of 120 by 80, drawn with Python's own library alone
DRAW = '''import struct, zlib
row = lambda y: b"\\0" + b"".join(bytes((100, 149, 237)) if (x // 12 + y // 12) % 2 else b"\\xff\\xff\\xff" for x in range(120))
part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
open("chart.png", "wb").write(b"\\x89PNG\\r\\n\\x1a\\n" + part(b"IHDR", struct.pack(">IIBBBBB", 120, 80, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(b"".join(map(row, range(80))))) + part(b"IEND", b""))
open("numbers.csv", "w").write("a,b\\n1,2\\n")
print("drawn")
'''
PLANS = {
    'once more': [('write_file', {'path': 'draw.py', 'content': DRAW + '# again\n'}), ('run', {'command': 'python draw.py; echo x > extra.txt'})],
    'chart': [('write_file', {'path': 'draw.py', 'content': DRAW}), ('run', {'command': 'echo starting; sleep 1.2; python draw.py'})],
    'fail': [('run', {'command': 'python -c "raise ValueError(5)"'})],
    'install': [('install_packages', {'packages': 'pip install numpi idna==3.10'})],
    'edit': [('edit_file', {'path': 'numbers.csv', 'old': '1,2', 'new': '3,4'})],
}
class Model(http.server.BaseHTTPRequestHandler):
    last = {}
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 32768}})
        asked = next((m['content'] for m in reversed(b['messages']) if m['role'] == 'user'), ''); last = max((i for i, m in enumerate(b['messages']) if m['role'] == 'user'), default=0); n = sum(m['role'] == 'tool' for m in b['messages'][last:])  # (of this question: an earlier run's picture is told as a call too)
        plan = next((v for k, v in PLANS.items() if k in asked), []) if b.get('tools') else []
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
sandbox.Box._look = lambda self: {{'ok': False, 'why': 'apparmor', 'say': 'bwrap: setting up uid map: Permission denied', 'fix': 'sudo apparmor_parser -r /etc/apparmor.d/bwrap'}} if os.path.exists({data + '/refused'!r}) else look(self)
uvicorn.run(create_app(C.load({data!r}, port={SERVER}, hub_origins={HUB!r}), apps=[askcat.app]), host='127.0.0.1', port={SERVER}, log_level='warning')
"""
server = p = None
try:
    pathlib.Path(data, 'refused').touch()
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
    # (a phone, held in a finger: Enter is a new line there, and Send sends, as in test_app)
    PHONE = "matchMedia('(pointer: coarse)').matches && matchMedia('(max-width: 599px), (max-height: 499px)').matches"
    def ask(page, words):
        page.fill('#ask', words)
        if page.evaluate(PHONE): page.click('#send')
        else: page.keyboard.press('Enter')
    def allow(page, tool, say='once'):
        card = page.locator(f'[data-ask={tool}]'); card.wait_for(); what = card.locator('[data-ask-what]').inner_text(); b = card.locator(f'[data-say={say}]:not([disabled])'); b.wait_for(); return card, what, b
    def done(page): page.locator('#stop').wait_for(state='detached')
    SAID = "(w) => [...document.querySelectorAll('[data-sonner-toast]')].some((e) => e.textContent.includes(w))"
    STATE = lambda page: page.locator('#work').get_attribute('data-work-state')
    def menu(page):
        """The open menu's heading line (or None), and its two choices: name, checked, disabled"""
        page.locator('[role=menu][data-state=open]').wait_for(); m = page.locator('[role=menu][data-state=open]')
        heads = m.locator('div[data-tip-cut]').all_inner_texts()
        items = [(e.inner_text().strip(), e.get_attribute('aria-checked') == 'true', e.get_attribute('data-disabled') is not None) for e in m.locator('[role=menuitemradio]').all()]
        return (heads[0] if heads else None), items

    # ---------- the admin: no sandbox, why, and what mends it; then it works, and who may ----------
    A = browse()
    A.locator('#work').wait_for(); check(A.locator('#work').get_attribute('title') == 'Workspace' and A.locator('#work').get_attribute('aria-label') == 'Workspace: Off' and STATE(A) == 'off', "the workspace's button: its name, and what's chosen said to a screen reader")
    A.click('#work'); head, items = menu(A); check(head == 'Can’t run code here' and items == [('On', False, False), ('Off', True, False)], f'no sandbox: pressed, a menu: On, Off (checked), and one short line that code can’t run here ({head!r}, {items})')
    check('no sandbox' in (A.locator('[role=menuitemradio]', has_text='On').get_attribute('title') or ''), 'the whole why, told as the pointer rests on On'); A.wait_for_timeout(300); shot(A, 'work-menu-norun.png'); A.keyboard.press('Escape'); A.locator('[role=menu]').wait_for(state='detached'); check(STATE(A) == 'off' and A.locator('[data-sonner-toast]').count() == 0, 'shut: nothing chosen, no toast')
    A.click('#side-settings'); A.click('#open-server'); A.wait_for_selector('#server')
    S = A.locator('#code-server'); S.wait_for(); S.scroll_into_view_if_needed()
    check('AppArmor' in S.locator('#sandbox-state').inner_text() and S.locator('#sandbox-fix').inner_text().startswith('sudo apparmor_parser') and S.locator('#code-accounts').count() == 0, 'no sandbox: why, and the one command; nobody can be let run code')
    shot(A, 'code-refused.png')
    pathlib.Path(data, 'refused').unlink(); A.click('#sandbox-again'); S.locator('[data-sandbox=ok]').wait_for()
    check('works' in S.locator('#sandbox-state').inner_text(), 'tried again, with no restart: it works')
    row = S.locator('[data-code-account=boss]'); check(row.locator('[role=checkbox]').first.get_attribute('aria-checked') == 'false', 'running code is off till the admin says so')
    row.locator('[role=checkbox]').first.click()
    S.locator('[data-code-account=boss] [role=checkbox][aria-checked=true]').first.wait_for(); check(next(a for a in boss.get('/api/askcat/admin').json()['accounts'])['run'] is True, 'and on as they do'); S.scroll_into_view_if_needed(); shot(A, 'code-works.png')
    A.keyboard.press('Escape'); A.locator('#server').wait_for(state='detached'); A.keyboard.press('Escape'); A.locator('[role=dialog]').wait_for(state='detached')
    A.click('#work'); head, items = menu(A); check(head is None and items == [('On', False, False), ('Off', True, False)] and A.locator('[role=menuitemradio]', has_text='On').get_attribute('title') is None, f'allowed: the menu has no line of its own, only On and Off ({head!r})'); A.keyboard.press('Escape'); A.locator('[role=menu]').wait_for(state='detached')

    # ---------- an ordinary chat has none of it ----------
    ask(A, 'chart'); A.locator('[data-answer]').wait_for(); done(A); names = {t['function']['name'] for t in Model.last.get('tools') or []}; check({'web_search', 'read_page', 'show_chart'} <= names and not names & {'list_files', 'read_file', 'write_file', 'edit_file', 'delete_file', 'run', 'install_packages', 'rename_chat', 'set_summary', 'add_note'} and A.locator('[data-work]').count() == 0, 'an ordinary chat: no tools of a workspace')
    # ---------- on: the cards, the steps, the picture, the files ----------
    A.click('#new-chat'); wait(A, "!document.querySelector('[data-answer]')")
    check(STATE(A) == 'off', 'the button: off for a new chat'); A.click('#ask'); A.click('#work'); A.get_by_role('menuitemradio', name='On', exact=True).click(); A.locator('[role=menu]').wait_for(state='detached')
    check(STATE(A) == 'on' and 'bg-selected' in A.locator('#work').get_attribute('class') and A.locator('#work').get_attribute('aria-label') == 'Workspace: On' and A.locator('#mode').count() == 1, 'On chosen: the button lit; and what it may do by itself is there to choose')
    wait(A, "document.activeElement?.id === 'ask'"); check(not A.evaluate(f"({SAID})('Workspace')"), 'no toast; the caret back in the message box, as with the menus beside it')
    A.click('#work'); head, items = menu(A); check(items == [('On', True, False), ('Off', False, False)], 'the menu again: On checked'); ON_OFF = "() => document.activeElement?.getAttribute('role') === 'menuitemradio' ? document.activeElement.textContent : ''"
    for _ in range(3):
        A.keyboard.press('ArrowDown'); A.wait_for_timeout(50)
        if A.evaluate(ON_OFF) == 'Off': break
    A.keyboard.press('Enter'); A.locator('[role=menu]').wait_for(state='detached'); check(STATE(A) == 'off', f'Off, by the keys ({STATE(A)})')
    A.locator('#work').focus(); A.keyboard.press('Enter'); menu(A); wait(A, "document.activeElement?.getAttribute('role') === 'menuitemradio' && document.activeElement.textContent === 'On'"); A.keyboard.press('Enter'); A.locator('[role=menu]').wait_for(state='detached'); check(STATE(A) == 'on', 'and On again, the menu opened by a key too: its first choice in the focus')
    check(A.locator('#mode').get_attribute('title') == 'Permissions' and A.locator('#mode').get_attribute('aria-label') == 'Permissions', "the permissions' button: its name alone, not the mode chosen")
    A.click('#mode'); A.get_by_text('All by itself').wait_for(); check(A.locator('[role=menuitemradio][aria-checked=true]').inner_text() == {'ask': 'Ask each time', 'read': 'Read by itself', 'plan': 'Plan only', 'all': 'All by itself'}[A.locator('#mode').get_attribute('data-mode')], '"All by itself" can be chosen now; the one chosen is seen in the menu'); A.keyboard.press('Escape')
    A.click('#mode'); A.get_by_role('menuitemradio', name='Ask each time', exact=True).click()
    ask(A, 'draw a chart'); card, what, b = allow(A, 'write_file'); check(what.startswith('draw.py\n\nimport struct') and 'print("drawn")' in what and 'Write this file?' in card.inner_text(), 'the card: the file whole, before it is written'); shot(A, 'card-write.png'); b.click()
    card, what, b = allow(A, 'run'); check(what == 'echo starting; sleep 1.2; python draw.py' and 'Run this command?' in card.inner_text(), 'the card: exactly the command'); check('runs any command in this chat without asking, also files it changes later' in card.locator('[data-ask-chat-means]').inner_text() and card.locator('[data-ask-also]').count() == 0, 'and what "for this chat" would mean'); shot(A, 'card-run.png'); b.click()
    A.locator('[data-work=live] [data-work-out]', has_text='starting').wait_for(); check(A.locator('[data-work-step=run][data-state=on]').count() == 1, 'what it says, as it says it'); shot(A, 'live.png')
    done(A); A.locator('[data-work=folded]').wait_for(); pic = A.locator('[data-answer] [data-picture]'); pic.wait_for(); wait(A, "document.querySelector('[data-answer] [data-picture] img')?.naturalWidth === 120")
    check(True, 'the picture it made is in the answer'); check(A.locator('[data-work-files] [data-file="numbers.csv"]').count() == 1 and A.locator('[data-work-files] [data-file="draw.py"]').count() == 1, 'and the other files, as chips')
    check(A.locator('[data-work-step]').count() == 0 and '2 steps' in A.locator('[data-work-toggle]').inner_text(), 'folded after'); shot(A, 'done.png')
    A.locator('[data-work-files] [data-file="numbers.csv"] button').first.click(); view = A.locator('#file-view[data-file-view=table]'); view.wait_for(); view.locator('[data-file-table] tr td').first.wait_for()
    rows = [r.locator('td').all_inner_texts() for r in view.locator('[data-file-table] tr').all()]; check(rows == [['a', 'b'], ['1', '2']], f'a chip opens its file here: the CSV as a table ({rows})')
    A.keyboard.press('Escape'); view.wait_for(state='detached')
    A.click('[data-work-toggle]'); A.locator('[data-work-step=run] button[aria-expanded]').click(); check('drawn' in A.locator('[data-work-step=run] [data-work-out]').inner_text(), 'unfolded: what the program said'); shot(A, 'unfolded.png')
    A.reload(); A.locator('[data-work=folded]').wait_for(); wait(A, "document.querySelector('[data-answer] [data-picture] img')?.naturalWidth === 120"); check(STATE(A) == 'on' and A.locator('[data-work-files] [data-file]').count() == 2, 'the same after a reload')
    # ---------- reads by itself: it writes here by itself too; the run's card names what it may run; a step taken back ----------
    A.click('#mode'); A.get_by_role('menuitemradio', name='Read by itself', exact=True).click()
    ask(A, 'once more'); card, what, b = allow(A, 'run'); check([x.strip() for x in card.locator('[data-ask-also] button').all_inner_texts()] == ['draw.py'], 'written without asking, and named on the card of what may run it'); shot(A, 'card-unseen.png')
    b.click(); done(A); folds = A.locator('[data-work-toggle]'); folds.last.click(); last = A.locator('[data-answer]').last; check(last.locator('[data-undo-step]').count() == 2, 'a way back beside each step that changed something')
    last.locator('[data-work-step=write_file] button[aria-expanded]').click(); check('import struct' in last.locator('[data-work-step=write_file] [data-work-out]').inner_text(), 'what was written is there to see'); last.locator('[data-work-step=run] [data-undo-step]').click(); last.locator('[data-work-step=run] [data-undone]').wait_for(); check(last.locator('[data-undo-step]').count() == 1, 'taken back: said so'); shot(A, 'undone.png')
    A.reload(); A.locator('[data-work-toggle]').last.click(); A.locator('[data-answer]').last.locator('[data-work-step=run] [data-undone]').wait_for(); check(True, 'and after a reload'); A.click('#mode'); A.get_by_role('menuitemradio', name='Ask each time', exact=True).click()
    # ---------- for this chat, refused, failed ----------
    ask(A, 'edit it'); card, what, b = allow(A, 'edit_file', 'chat'); check(what == 'numbers.csv\n\n- 1,2\n+ 3,4', 'a change: what goes and what comes'); b.click(); done(A); A.click('#mode'); check(A.get_by_text('Changing files: ask again').count() == 1, 'allowed for the chat: to be taken back in the menu'); A.keyboard.press('Escape')
    ask(A, 'install'); card, what, b = allow(A, 'install_packages', 'no'); pk = card.locator('[data-ask-packages]'); check(what == 'numpi idna==3.10' and [x.get_attribute('data-package') for x in pk.locator('[data-new] [data-package]').all()] == ['numpi', 'idna'] and 'helper 2.0' in pk.locator('[data-with]').inner_text(), 'packages: their names, what comes with them')
    check('numpy' in pk.locator('[data-package=numpi] [data-like]').inner_text() and pk.locator('[data-package=idna] [data-like]').count() == 0 and pk.locator('[data-package=idna] a').get_attribute('href') == 'https://pypi.org/project/idna/', 'one a letter off a well-known one is marked; each can be looked at'); shot(A, 'card-packages.png'); b.click(); done(A); check(A.locator('[data-work-step=install_packages]').count() == 0, 'refused: not done')
    A.click('#mode'); A.get_by_role('menuitemradio', name='All by itself', exact=True).click(); ask(A, 'install, please'); card, what, b = allow(A, 'install_packages'); check(True, 'in "All by itself" too'); b.click(); done(A); A.locator('[data-work-toggle]').last.click(); A.locator('[data-work-step=install_packages] button[aria-expanded]').last.click(); check('helper==2.0' in A.locator('[data-work-step=install_packages] [data-work-out]').last.inner_text(), 'the step shows what was installed')
    ask(A, 'install again'); done(A); check(A.locator('[data-ask]').count() == 0, 'allowed once: not asked again')
    A.click('#side-settings'); A.click('#settings-tab-tools'); L = A.locator('#pane-tools #allowed-packages'); L.wait_for(); L.locator('[data-package=numpi]').wait_for(); check([x.get_attribute('data-package') for x in L.locator('[data-package]').all()] == ['idna', 'numpi'], 'Settings: those allowed'); L.scroll_into_view_if_needed(); shot(A, 'packages-settings.png'); L.locator('[data-package=numpi] button').click(); L.locator('[data-package=numpi]').wait_for(state='detached'); check(L.locator('[data-package=idna]').count() == 1, 'one taken off'); A.click('#packages-clear'); L.wait_for(state='detached'); check(True, 'and all')
    A.keyboard.press('Escape'); A.locator('[role=dialog]').wait_for(state='detached'); A.click('#mode'); A.get_by_role('menuitemradio', name='Ask each time', exact=True).click()
    ask(A, 'fail'); allow(A, 'run')[2].click(); done(A); A.locator('[data-work=folded]').last.wait_for(); check('the last one failed' in A.locator('[data-work-toggle]').last.inner_text(), 'a program that fails is said to')
    # ---------- deleted for good, a chat with no file of its own: the server is told, and clears its workspace away at once (not an hour later, by its tidy) ----------
    import sqlite3
    def top_(): d = sqlite3.connect(f'file:{next(pathlib.Path(data).glob("*.db"))}?mode=ro', uri=True); r = d.execute("select f.trashed is not null from store_nodes f join store_nodes p on p.id = f.parent where p.name = 'workspaces' and f.name = ?", (cid,)).fetchone(); d.close(); return r and r[0]
    cid = A.evaluate('location.hash.slice(6)'); check(top_() == 0, 'its workspace is there'); A.locator(f'[data-chat="{cid}"]').click(button='right'); A.get_by_role('menuitem', name='Move to trash').click(); A.locator('#trash-row').click(); A.locator(f'[data-trashed="{cid}"] [data-purge]').click(); check(top_() == 0, "in the chats' trash: there still"); A.locator('#confirm').get_by_role('button', name='Delete permanently').click()
    end = time.monotonic() + 15
    while not top_() and time.monotonic() < end: time.sleep(0.05)
    check(top_() == 1, 'deleted for good: its workspace in the trash, at once'); A.locator('#trash').get_by_role('button', name='Close').last.click(); A.locator('#trash').wait_for(state='detached')
    # ---------- a temporary chat has none ----------
    A.click('#new-chat'); wait(A, "!document.querySelector('[data-answer]')"); check(STATE(A) == 'off', 'the next new chat: off again')
    A.click('#temp-chat'); wait(A, "document.querySelector('#work')?.getAttribute('data-work-state') === 'unable'"); A.click('#work'); head, items = menu(A); check(head == 'Not in a temporary chat' and items == [('On', False, True), ('Off', True, True)], f'a temporary chat: pressed, its one short reason, and neither to be chosen ({head!r}, {items})'); A.wait_for_timeout(300); shot(A, 'work-menu-temp.png')
    A.keyboard.press('Escape'); A.locator('[role=menu]').wait_for(state='detached'); check(STATE(A) == 'unable' and A.locator('#work').get_attribute('aria-label') == 'Workspace: Off', f"still not on ({STATE(A)}, {A.locator('#work').get_attribute('aria-label')!r})"); check(not A.evaluate(f"({SAID})('temporary')"), f"no toast ({A.locator('[data-sonner-toast]').all_inner_texts()})")
    # ---------- Korean, dark, a phone: nothing pushed out of the row ----------
    K = browse('ko-KR', 'dark', (360, 740), True); K.evaluate("document.querySelector('[data-chat]')?.click()")
    over = lambda pg: pg.evaluate("(() => { const r = document.querySelector('#composer-row'); return [...r.querySelectorAll('button')].some((b) => b.getBoundingClientRect().right > r.getBoundingClientRect().right + 1) })()")
    check(K.locator('#work').count() == 0, 'a phone: the switch gives way to the word Reasoning, into the menu beside it'); check(K.locator('#mode').get_attribute('title') == '권한' and K.locator('#mode').get_attribute('aria-label') == '권한', 'in Korean: 권한, its name alone'); tick = lambda page, name: page.locator('[role=menu][data-state=open]').get_by_role('menuitemradio', name=name, exact=True).locator('svg').count() > 0
    K.click('#mode'); check(K.get_by_text('작업 공간', exact=True).count() == 1 and tick(K, '끄기') and not tick(K, '켜기') and K.get_by_role('menuitemradio', name='켜기', exact=True).count() == 1, 'tucked into the permissions menu: under 작업 공간, 켜기 and 끄기, a tick before 끄기'); shot(K, 'work-tucked.png')
    K.get_by_role('menuitemradio', name='켜기', exact=True).click(); check(not over(K) and not K.evaluate(f"({SAID})('작업 공간')"), 'a phone: the row holds it; no toast'); K.click('#mode'); K.get_by_role('menuitemradio', name='읽기는 자동').click(); ask(K, 'draw a chart'); card, what, b = allow(K, 'run'); check('이 명령을 실행할까요?' in card.inner_text() and '묻지 않고 실행해요' in card.inner_text(), 'in Korean'); shot(K, 'phone-card.png'); b.click(); done(K); K.locator('[data-answer] [data-picture]').last.wait_for(); check(not over(K), 'and after'); shot(K, 'phone-done.png')
    check(K.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'nothing wider than the phone')
    # (the narrowest, with an answer on its way and something typed: the switch gives way first, into the menu beside it; nothing is pushed out)
    K.set_viewport_size({'width': 320, 'height': 700}); ask(K, 'draw a chart'); allow(K, 'run'); K.fill('#ask', '다음'); K.locator('#send').wait_for(); K.locator('#work').wait_for(state='detached'); wait(K, "!(() => { const r = document.querySelector('#composer-row').getBoundingClientRect(); return [...document.querySelectorAll('#composer-row button')].some((b) => b.getBoundingClientRect().right > r.right + 1) })()"); check(True, 'at 320: all of the row in sight'); shot(K, 'phone-320.png')
    K.click('#mode'); check(tick(K, '켜기') and not tick(K, '끄기'), 'tucked: the tick before 켜기 now'); K.get_by_role('menuitemradio', name='끄기', exact=True).click(); wait(K, "!document.querySelector('[role=menu]') && document.activeElement?.id === 'ask'"); K.keyboard.type('!'); check(K.locator('#ask').input_value() == '다음!', 'the switch used from the menu while typing: the caret is in the message box again'); check(K.locator('#work').count() == 0, 'and the workspace is turned off from the menu'); K.click('#mode'); K.get_by_role('menuitemradio', name='켜기', exact=True).wait_for(); check(tick(K, '끄기'), 'and to be turned on again'); K.keyboard.press('Escape'); K.locator('#stop').click(); done(K)
    K.click('#temp-chat'); wait(K, "!document.querySelector('[data-answer]')"); check(K.locator('#work').count() == 0, 'a temporary chat on the phone: tucked too'); K.click('#mode'); K.get_by_text('작업 공간 · 임시 채팅에서는 쓸 수 없어요', exact=True).wait_for(); dis = [K.get_by_role('menuitemradio', name=x, exact=True).get_attribute('data-disabled') is not None for x in ('켜기', '끄기')]; check(dis == [True, True], f'tucked, a temporary chat: the one reason in its heading, neither to be chosen ({dis})'); K.keyboard.press('Escape')
    browser.close(); p.stop(); p = None
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
