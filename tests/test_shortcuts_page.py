"""The chat list's shortcuts are heard only where they belong, in Chromium: with a chat open and the focus on the page itself, in its answer, or on a
button elsewhere, D, F, Shift+D, Shift+N and Delete change nothing (the chat shown is never theirs because it's shown); in the list, on the row
picked there, D moves it to the trash and F makes it a favourite, a D held down only once; F2 from the message box renames the chat shown; I in a
pressed answer opens its Info, not on the page; in the Trash, D deletes for good (asked first) only from a row of its list that has the focus.
The menus still show their keys. Made-up chats; the model is a fake. Set up as tests/test_export_page.py.
Run: uv run python tests/test_shortcuts_page.py"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, secrets, subprocess, sys, tempfile, threading, time
import httpx
from playwright.sync_api import sync_playwright, expect

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tests'))
from fake_ollama import free_port
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD = 'correct horse'
failed = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg, flush=True)
    if not cond: failed.append(msg)
def wait(page, js, most=10):
    """Till it's so (Playwright's own way of waiting needs eval, which the page's policy rightly keeps from it)"""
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
        self.rfile.read(int(self.headers['Content-Length']))
        if self.path == '/api/show': return self._json({'capabilities': ['completion'], 'model_info': {'x.context_length': 8192}})
        self.send_response(200); self.end_headers()
        self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': 'Fine.'}, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

SERVER = free_port(9180); HUB_PORT = free_port(SERVER + 1); MODEL_PORT = free_port(HUB_PORT + 1); WEB_PORT = free_port(MODEL_PORT + 1)
SRV, HUB = f'http://127.0.0.1:{SERVER}', f'http://hub.csw.localhost:{HUB_PORT}'
env = {**os.environ, 'PATH': f"{ROOT / '.venv/bin'}:{os.environ['PATH']}"}
def serve(handler, port):
    s = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s
hub_out = pathlib.Path(tempfile.mkdtemp(prefix='askcat-hub-'))
build = None if os.environ.get('ASKCAT_DIST') else subprocess.Popen(['npm', 'run', 'build:test', '-w', '@askcat/web'], cwd=ROOT, stdout=subprocess.DEVNULL, env=env)
subprocess.run(['node', 'node_modules/@corecat/client/test-hub/build.mjs', '--app', 'askcat', '--out', str(hub_out)], cwd=ROOT, check=True, stdout=subprocess.DEVNULL, env=env)
assert build is None or build.wait() == 0
(hub_out / '_corecat').mkdir(); (hub_out / '_corecat/site.json').write_text('{}')
serve(functools.partial(Quiet, directory=str(hub_out)), HUB_PORT)
serve(Model, MODEL_PORT); serve(functools.partial(Quiet, directory=os.environ.get('ASKCAT_DIST') or ROOT / 'apps/web/dist-test'), WEB_PORT)
home = f'http://askcat.csw.localhost:{WEB_PORT}/'
data = tempfile.mkdtemp(prefix='askcat-work-')
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{MODEL_PORT}"\ncontext = 8192\nimage_url = ""\nsearch_url = ""\n')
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
    ctx.add_init_script(f"if (location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
    P = ctx.new_page(); P.set_default_timeout(20_000); P.on('pageerror', lambda e: check(False, f'a page error: {e}')); P.goto(home)
    P.click('#connect'); P.wait_for_url(lambda u: u.startswith(f'{HUB}/connect/')); P.wait_for_load_state('load')
    P.fill('#server', SRV); P.click('button'); P.wait_for_url(lambda u: u.startswith(SRV))
    P.wait_for_selector('#username', state='visible'); P.fill('#username', 'boss'); P.fill('#password', PASSWORD); P.keyboard.press('Enter')
    P.wait_for_url(lambda u: u.startswith(f'{SRV}/connect?')); P.wait_for_selector('#go', state='visible'); P.click('#go'); P.wait_for_url(lambda u: u.startswith(home)); P.wait_for_selector('#empty')

    # (made-up chats: three, and a group with a fourth in it)
    t0 = int(time.time() * 1000)
    ops = [*({'k': 'chat', 'id': f'sk-{n}', 'title': f'Short {n}', 'named': True, 'model': 'm', 'at': t0 + n} for n in range(1, 5)),
           *({'k': 'turn', 'chat': f'sk-{n}', 'turn': {'id': f'sk-{n}-{i}', 'role': 'assistant' if i else 'user', 'content': f'words {n} {i}', 'at': t0 + n * 10 + i, 'model': 'm'}} for n in range(1, 5) for i in (0, 1)),
           {'k': 'group', 'id': 'sk-g', 'title': 'Short group', 'at': t0}, {'k': 'place', 'id': 'sk-g', 'parent': None, 'rank': -1e9}, {'k': 'place', 'id': 'sk-4', 'parent': 'sk-g', 'rank': 0}]
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in ops]}).raise_for_status()
    row = lambda i: P.locator(f'#chat-list [role=tree] [data-chat="sk-{i}"]')
    expect(row(3)).to_be_visible(timeout=15_000)
    if not row(4).count(): row('g').click()
    expect(row(4)).to_be_visible()
    state = lambda: P.evaluate("() => { const d = window.__askcatData(); return Object.values(d).filter((c) => !c.temp).map((c) => [c.id, !!c.trashed, !!c.fav, c.parent ?? null, c.title]).sort() }")
    hash_ = lambda: P.evaluate('() => location.hash')
    row(4).click(); wait(P, "location.hash === '#chat/sk-4'"); expect(P.locator('#ask')).to_be_focused()
    P.keyboard.type('df'); check(P.input_value('#ask') == 'df', 'a chat clicked: the message box has the focus, and D and F typed there are letters'); P.fill('#ask', '')
    P.locator('#chat-list [role=tree]').focus(); row(4).click(); expect(P.locator('#ask')).to_be_focused(); check(hash_() == '#chat/sk-4', 'the chat shown clicked again: to its message box too')
    cdp = P.context.new_cdp_session(P)

    # ---------- the chat open, the focus elsewhere: the list's keys are nobody's ----------
    before = state()
    KEYS_ = ['d', 'f', 'Shift+D', 'Shift+N', 'Delete', 'Backspace']
    def none_(where, focus):
        focus()
        for k in KEYS_: P.keyboard.press(k)
        P.wait_for_timeout(400)
        now = state()
        check(now == before and hash_() == '#chat/sk-4' and P.locator('[data-naming]').count() == 0 and P.locator('[role=dialog]').count() == 0,
              f'{where}: {", ".join(KEYS_)} change nothing, the chat shown is still there ({[x for x in now if x not in before]})')
    none_('the focus on the page itself', lambda: (P.evaluate('() => document.activeElement?.blur()'), wait(P, 'document.activeElement === document.body')))
    none_('an answer pressed', lambda: (P.locator('[data-turn="sk-4-1"] .answer').click(), wait(P, "!!document.activeElement?.closest('#turns')")))
    none_('a button outside the list', lambda: (P.locator('#side-settings').focus(), wait(P, "document.activeElement?.id === 'side-settings'")))
    none_('the conversation\'s menu shut again', lambda: (P.locator('[data-turn="sk-4-1"] .answer').click(button='right'), P.wait_for_selector('[role=menu]'), P.keyboard.press('Escape'), expect(P.locator('[role=menu]')).to_have_count(0)))
    # (a held key, as the browser repeats it: the same)
    P.evaluate('() => document.activeElement?.blur()')
    for k in ('keyDown', 'keyUp'): cdp.send('Input.dispatchKeyEvent', {'type': k, 'key': 'd', 'code': 'KeyD', 'windowsVirtualKeyCode': 68, 'text': 'd' if k == 'keyDown' else None, 'autoRepeat': True} if k == 'keyDown' else {'type': k, 'key': 'd', 'code': 'KeyD', 'windowsVirtualKeyCode': 68})
    P.wait_for_timeout(300); check(state() == before, 'D held down on the page: nothing')

    # ---------- I: in the answer pressed, not on the page ----------
    P.evaluate('() => document.activeElement?.blur()'); P.keyboard.press('i'); P.wait_for_timeout(300)
    check(P.locator('[data-info-card]').count() == 0, 'I on the page: no Info')
    P.locator('[data-turn="sk-4-1"] .answer').click(); P.keyboard.press('i'); expect(P.locator('[data-info-card]').first).to_be_visible(timeout=5_000); check(True, 'I in the answer pressed: its Info')
    P.keyboard.press('Escape'); P.wait_for_timeout(300)

    # ---------- the menus show their keys still ----------
    row(2).click(button='right'); P.wait_for_selector('[role=menu]')
    items = P.locator('[role=menuitem]').all_inner_texts()
    shows = {x.split('\n')[0]: x.split('\n')[-1] for x in items}
    check(shows.get('Rename') == 'F2' and shows.get('Add to favourites') == 'F' and shows.get('Move to trash') == 'D' and shows.get('Select all') == 'Ctrl+A', f'a row\'s menu shows its keys ({items})')
    P.keyboard.press('Escape'); expect(P.locator('[role=menu]')).to_have_count(0)

    # ---------- in the list, on the row picked there ----------
    wait(P, "!!document.activeElement?.closest('#chat-list [role=tree]')")
    check(P.locator('#chat-list [data-chat="sk-2"][data-picked]').count() == 1, 'its menu shut: the row picked, the list has the focus')
    P.keyboard.press('f'); wait(P, "!!window.__askcatData()['sk-2'].fav"); check(True, 'F in the list: that row a favourite')
    P.keyboard.press('f'); wait(P, "!window.__askcatData()['sk-2'].fav"); check(True, 'and F again: not one')
    # (held down: once, then nothing more as the browser repeats it)
    for i, rep in enumerate((False, True, True)):
        cdp.send('Input.dispatchKeyEvent', {'type': 'keyDown', 'key': 'd', 'code': 'KeyD', 'windowsVirtualKeyCode': 68, 'text': 'd', 'autoRepeat': rep})
    cdp.send('Input.dispatchKeyEvent', {'type': 'keyUp', 'key': 'd', 'code': 'KeyD', 'windowsVirtualKeyCode': 68})
    wait(P, "!!window.__askcatData()['sk-2'].trashed"); P.wait_for_timeout(300)
    now = {x[0]: x for x in state()}
    check(not now['sk-4'][1] and not now['sk-1'][1] and not now['sk-3'][1] and hash_() == '#chat/sk-4', 'D in the list: that row in the trash, once; the chat shown, and the others, as they were')
    P.keyboard.press('Control+z'); wait(P, "!window.__askcatData()['sk-2'].trashed"); check(True, 'Ctrl+Z in the list: back')
    # (the list itself has the focus, nothing picked: no row's key)
    P.locator('#chat-list [role=tree]').focus(); P.keyboard.press('Escape'); wait(P, "!document.querySelector('#chat-list [data-picked]')")
    b2 = state(); P.keyboard.press('d'); P.keyboard.press('f'); P.wait_for_timeout(300); check(state() == b2, 'the list with nothing picked: D and F on no row, not on the chat shown')
    # (a favourite's row: its own)
    row(1).click(button='right'); P.wait_for_selector('[role=menu]'); P.keyboard.press('f'); wait(P, "!!window.__askcatData()['sk-1'].fav")
    fav = P.locator('#favourites [data-fav="sk-1"] button').first; fav.focus(); P.keyboard.press('f'); wait(P, "!window.__askcatData()['sk-1'].fav"); check(True, 'F on a favourite\'s row with the focus: that one')

    # ---------- F2 from the message box ----------
    row(2).click(); wait(P, "location.hash === '#chat/sk-2'"); expect(P.locator('#ask')).to_be_focused()
    P.keyboard.press('F2'); wait(P, "document.activeElement?.hasAttribute('data-naming')"); check(True, 'F2 from the message box: the chat shown renamed in place')
    P.keyboard.press('Escape'); expect(P.locator('[data-naming]')).to_have_count(0)
    # (the open chat's row clicked and F2 at once, with no wait or a few ms between, as a person quick at it: each time its name box opens, has
    # the focus and keeps it; the click's way to the message box doesn't take it a frame later)
    kept = []
    for late in (0,) * 12 + (5, 10, 16, 20, 33, 50, 80, 120):
        row(2).click(); late and P.wait_for_timeout(late)
        P.keyboard.press('F2')
        opened = P.locator('[data-naming]').count() == 1 and P.evaluate("document.activeElement?.hasAttribute('data-naming')")
        P.wait_for_timeout(150); still = P.evaluate("document.activeElement?.hasAttribute('data-naming') === true")
        kept.append((late, opened, still))
        if P.locator('[data-naming]').count(): P.keyboard.press('Escape')
        expect(P.locator('[data-naming]')).to_have_count(0)
    check(all(o and s for _, o, s in kept), f'F2 at once after clicking the chat shown: its name box, every time, and it keeps the focus ({[k for k in kept if not (k[1] and k[2])] or len(kept)})')

    # ---------- the Trash: D for good only from its list ----------
    row(3).click(button='right'); P.wait_for_selector('[role=menu]'); P.keyboard.press('d'); wait(P, "!!window.__askcatData()['sk-3'].trashed")
    P.click('#trash-row'); tr = P.locator('#trash [data-trashed="sk-3"]'); expect(tr).to_be_visible()
    P.locator('#trash').focus(); P.keyboard.press('d'); P.wait_for_timeout(400)
    check(P.locator('#confirm').count() == 0 and tr.count() == 1, 'the Trash open, its list without the focus: D asks nothing, deletes nothing')
    tr.locator('[data-row]').focus(); P.keyboard.press('d'); expect(P.locator('#confirm-ok')).to_be_visible(); check(True, 'D on a row of the Trash: asked first')
    P.click('#confirm-ok'); expect(tr).to_have_count(0); wait(P, "!window.__askcatData()['sk-3'] || !!window.__askcatData()['sk-3'].purged || !document.querySelector('#trash [data-trashed=\"sk-3\"]')")
    check(True, 'and yes: deleted for good')
    expect(P.locator('#confirm')).to_have_count(0); P.locator('#trash').focus(); P.keyboard.press('Escape'); expect(P.locator('#trash')).to_have_count(0)
    final = {x[0]: x for x in state()}
    check(all(not final[k][1] for k in ('sk-1', 'sk-2', 'sk-4')) and hash_() == '#chat/sk-2', 'the other chats all there at the end')
    ctx.close()
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
