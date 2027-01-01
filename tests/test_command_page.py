"""askcat's own command window (1.0.0-dev.46: corecat 1.13's CommandWindow), in Chromium: the cat at the bottom right; Ctrl+K opens it from the page
and from the message box (a plain K stays a letter there), not over a dialog; what it's about, the chat open (its chip, and its last turns told
to the model) or askcat; a question answered by a fake model, temporary (nothing in the list) until Continue keeps it as a chat and opens it
(#chat/<id>, in the same tab: corecat 1.13.0-dev.3's onContinue); Escape closes it, the focus back where it was. In Korean, dark, on a phone:
its own words, a sheet from the bottom, the cat hidden behind it. next-43: a file askcat made, offered to download; a lasting tool's card
("This can't be undone"); the settings this browser alone keeps (text size), read and changed by a card through this very page (corecat's
page tools), and undone from the window's Undo.
Made-up chats; the model is a fake. Set up as tests/test_shortcuts_page.py.
Run: uv run python tests/test_command_page.py"""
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
SHOTS = os.environ.get('ASKCAT_SHOTS')  # (a folder: each look kept as a picture there, to be looked at)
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
def shot(page, name):
    if SHOTS: pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True); page.screenshot(path=str(pathlib.Path(SHOTS, f'{name}.png')))
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
ASKED = []  # (what the fake model was asked: each chat's messages)
class Model(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])) or b'{}')
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 8192}})
        msgs = body.get('messages') or []
        ASKED.append(msgs)
        last = max((i for i, m in enumerate(msgs) if m.get('role') == 'user'), default=0); n = sum(m.get('role') == 'tool' for m in msgs[last:]); asked = str(msgs[last].get('content') if msgs else '')
        names = {t['function']['name'] for t in body.get('tools') or []}
        plan = next((p for k, p in PLANS if k in asked), [])
        plan = [x for x in plan if x[0] in names]
        said = 'Fine, from the cat.' if any('command' in str(m.get('content')) for m in msgs) else 'Fine.'
        m = {'role': 'assistant', 'content': '' if n < len(plan) else said, **({'tool_calls': [{'function': {'name': plan[n][0], 'arguments': plan[n][1]}}]} if n < len(plan) else {})}
        self.send_response(200); self.end_headers()
        self.wfile.write((json.dumps({'message': m, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())
# (what the fake model calls, by words in the question: the window's own tools and a made-up app's)
PLANS = [('larger text', [('change_page_settings', {'text_size': 'large'})]), ('page settings now', [('settings', {})]),
         ('for good', [('notes_purge', {'id': 'n1'})]), ('markdown file', [('make_file', {'name': 'Nap times', 'format': 'md', 'content': '# Nap times\n\nAt noon, in the sun.'})])]

SERVER = free_port(9380); HUB_PORT = free_port(SERVER + 1); MODEL_PORT = free_port(HUB_PORT + 1); WEB_PORT = free_port(MODEL_PORT + 1)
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
from corecat import App
notes = App(name='notes', version='1.0.0')  # (a made-up app with a tool that can't be undone)
@notes.tool('purge', 'Delete a note for good.', {{'id': {{'type': 'string'}}}}, kind='lasting', card=lambda u, a, lang: f"Delete note {{a['id']}} for good")
def purge(call): return 'Deleted.'
import corecat.core as K
K.API_PER_MINUTE = 100_000
uvicorn.run(create_app(C.load({data!r}, port={SERVER}, hub_origins={HUB!r}), apps=[askcat.app, notes]), host='127.0.0.1', port={SERVER}, log_level='warning')
"""
def connect(P):
    P.goto(home)
    P.click('#connect'); P.wait_for_url(lambda u: u.startswith(f'{HUB}/connect/')); P.wait_for_load_state('load')
    P.fill('#server', SRV); P.click('button'); P.wait_for_url(lambda u: u.startswith(SRV))
    P.wait_for_selector('#username', state='visible'); P.fill('#username', 'boss'); P.fill('#password', PASSWORD); P.keyboard.press('Enter')
    P.wait_for_url(lambda u: u.startswith(f'{SRV}/connect?')); P.wait_for_selector('#go', state='visible'); P.click('#go'); P.wait_for_url(lambda u: u.startswith(home)); P.wait_for_selector('#empty')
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
    def context(**more):
        ctx = browser.new_context(**more)
        ctx.add_init_script(f"if (location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
        return ctx
    ctx = context(locale='en-US', viewport={'width': 1200, 'height': 820}, color_scheme='light')
    P = ctx.new_page(); P.set_default_timeout(20_000); P.on('pageerror', lambda e: check(False, f'a page error: {e}')); connect(P)

    # (a made-up chat to be open: its words are what the window's scope names)
    t0 = int(time.time() * 1000)
    ops = [{'k': 'chat', 'id': 'cw-1', 'title': 'Cat naps', 'named': True, 'model': 'ollama/m', 'at': t0},
           {'k': 'turn', 'chat': 'cw-1', 'turn': {'id': 'cw-1-q', 'role': 'user', 'content': 'When do cats nap?', 'at': t0 + 1}},
           {'k': 'turn', 'chat': 'cw-1', 'turn': {'id': 'cw-1-a', 'role': 'assistant', 'content': 'Mostly at noon, in the sun.', 'at': t0 + 2, 'model': 'ollama/m'}}]
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in ops]}).raise_for_status()
    row = lambda i: P.locator(f'#chat-list [role=tree] [data-chat="{i}"]')
    expect(row('cw-1')).to_be_visible(timeout=15_000)
    cat, box = P.locator('[data-command-cat]'), P.locator('[data-command-box]')

    # ---------- the cat, at the bottom right, clear of the message box's Send ----------
    expect(cat).to_be_visible(timeout=15_000); P.wait_for_timeout(1200)  # (it springs in)
    cb = cat.bounding_box(); vw = P.viewport_size
    send = P.locator('#send').bounding_box() if P.locator('#send').count() else None
    check(cb['x'] + cb['width'] > vw['width'] - 60 and cb['y'] + cb['height'] > vw['height'] - 60 and cb['width'] > 40, f'the cat sits at the bottom right ({cb})')
    over_ = lambda a, b: a and b and a['x'] < b['x'] + b['width'] and b['x'] < a['x'] + a['width'] and a['y'] < b['y'] + b['height'] and b['y'] < a['y'] + a['height']
    check(not over_(cb, send), f"the cat clear of the message box's Send ({cb}, {send})")
    check(cat.get_attribute('aria-label') == 'Ask askcat (⌘K)' or cat.get_attribute('aria-label').startswith('Ask askcat'), f"its name: {cat.get_attribute('aria-label')}")
    shot(P, 'en-light-cat')

    # ---------- Ctrl+K from the page: about askcat (no chat open) ----------
    P.evaluate('() => document.activeElement?.blur()'); wait(P, 'document.activeElement === document.body')
    P.keyboard.press('Control+k'); expect(box).to_be_visible(); expect(P.locator('[data-command-field]')).to_be_focused()
    chips = P.locator('[data-command-scope]')
    check(chips.count() == 1 and chips.first.get_attribute('data-command-scope') == 'askcat' and chips.first.get_attribute('aria-checked') == 'true', 'Ctrl+K on the page: the window, about askcat (no chat open)')
    check(P.locator('[data-command-suggestion]').all_inner_texts() == ['What can you do?'], f"its suggestion: {P.locator('[data-command-suggestion]').all_inner_texts()}")
    shot(P, 'en-light-open')
    P.keyboard.press('Escape'); expect(box).to_have_count(0); check(True, 'Escape: closed')

    # ---------- from the message box, a chat open: about the chat; a plain K stays a letter ----------
    row('cw-1').click(); wait(P, "location.hash === '#chat/cw-1'"); expect(P.locator('#ask')).to_be_focused()
    P.keyboard.type('k'); check(P.input_value('#ask') == 'k' and box.count() == 0, 'a plain K in the message box: a letter, no window'); P.fill('#ask', '')
    P.keyboard.press('Control+k'); expect(box).to_be_visible(); expect(P.locator('[data-command-field]')).to_be_focused()
    check([c.get_attribute('data-command-scope') for c in chips.all()] == ['chat', 'askcat'] and chips.first.get_attribute('aria-checked') == 'true' and chips.first.inner_text() == 'Cat naps',
          f"Ctrl+K in the message box: the window, about the chat open ({[(c.get_attribute('data-command-scope'), c.inner_text()) for c in chips.all()]})")
    check(P.locator('[data-command-suggestion]').all_inner_texts() == ['Sum up this chat', 'What’s still open?'], f"the chat's suggestions: {P.locator('[data-command-suggestion]').all_inner_texts()}")
    P.keyboard.press('Escape'); expect(box).to_have_count(0); expect(P.locator('#ask')).to_be_focused(); check(True, 'Escape: closed, the focus back in the message box')

    # ---------- not over a dialog ----------
    P.click('#side-settings'); P.wait_for_selector('[role=dialog]'); P.keyboard.press('Control+k'); P.wait_for_timeout(300)
    check(box.count() == 0, 'Ctrl+K with Settings open: nothing'); P.keyboard.press('Escape'); expect(P.locator('[role=dialog]')).to_have_count(0)

    # ---------- a question answered; temporary until Continue keeps it ----------
    ASKED.clear(); listed = P.evaluate("() => Object.keys(window.__askcatData()).length")
    P.evaluate('() => document.activeElement?.blur()'); P.keyboard.press('Control+k'); expect(box).to_be_visible()
    P.fill('[data-command-field]', 'A command: how long do they nap?'); P.keyboard.press('Enter')
    answer = P.locator('[data-command-answer]')
    expect(answer).to_contain_text('Fine, from the cat.', timeout=20_000); check(True, 'asked: the fake model\'s answer, in the window again')
    told = json.dumps(ASKED[-1]) if ASKED else ''
    check('The person is looking at Cat naps' in told and 'Mostly at noon, in the sun.' in told and 'cw-1' in told and "askcat's tools" not in told, 'the model was told what it was about: the chat, by its id, with its last turns (no tools of askcat\'s named for it)')
    P.wait_for_timeout(400); check(P.evaluate("() => Object.keys(window.__askcatData()).length") == listed, 'a temporary question: nothing new among the chats')
    shot(P, 'en-light-answered')
    # (corecat 1.13.0-dev.3's onContinue: kept, then opened here, in this tab, as any chat is; no new tab)
    P.evaluate("() => { window.__opened = []; window.open = (u) => { window.__opened.push(String(u)); return null } }")
    P.click('[data-command-continue]'); wait(P, "() => location.hash.startsWith('#chat/') && location.hash !== '#chat/cw-1'", 20)
    kept = P.evaluate("() => decodeURIComponent(location.hash.slice('#chat/'.length))")
    expect(box).to_have_count(0)  # (closed: its way out drawn first)
    check(bool(kept) and P.evaluate('() => window.__opened.length') == 0 and box.count() == 0, f'Continue in askcat: the chat kept and opened in this tab, the window closed (#chat/{kept})')
    expect(row(kept)).to_be_visible(timeout=15_000)
    turns = P.evaluate(f"() => (window.__askcatData()[{json.dumps(kept)}]?.turns ?? []).map((x) => [x.role, x.content])")
    check(len(turns) == 2 and turns[1] == ['assistant', 'Fine, from the cat.'] and turns[0][1].endswith('A command: how long do they nap?'), f'the kept chat in the list, its question and answer ({turns})')
    expect(P.locator('#turns')).to_contain_text('Fine, from the cat.'); check(True, 'and askcat shows the kept chat')
    # ---------- next-43: a file made, to download; a lasting card; this browser's settings by a card through this page ----------
    def ask_cmd(words):
        if box.count(): P.keyboard.press('Escape')
        expect(box).to_have_count(0)  # (the one before closed, its way out drawn: else Ctrl+K would find it still there)
        P.evaluate('() => document.activeElement?.blur()'); P.keyboard.press('Control+k'); expect(box).to_be_visible()
        P.locator('[data-command-new]').click() if P.locator('[data-command-new]').count() else None
        P.fill('[data-command-field]', words); P.keyboard.press('Enter')
    P.evaluate("() => { location.hash = '' }"); wait(P, "() => location.hash === ''")
    ask_cmd('Make a markdown file of nap times')
    allow = P.locator('[data-ask-card] [data-ask-allow]'); expect(allow).to_be_visible(timeout=20_000); allow.click()
    P.locator('[data-command-cat]').click() if box.count() == 0 else None
    expect(P.locator('[data-command-file]')).to_be_visible(timeout=20_000)
    check('Nap times' in P.locator('[data-command-file]').inner_text(), f"a file askcat made: offered in the window ({P.locator('[data-command-file]').inner_text()!r})")
    with P.expect_download() as dl: P.locator('[data-command-download]').click()
    path_ = dl.value.path(); body_ = pathlib.Path(path_).read_bytes() if path_ else b''
    check(dl.value.suggested_filename.startswith('Nap times') and b'At noon, in the sun.' in body_, f'... downloaded from it ({dl.value.suggested_filename}, {body_[:40]!r})')
    P.keyboard.press('Escape'); expect(box).to_have_count(0)
    ask_cmd('Delete note n1 in notes for good')
    card_ = P.locator('[data-ask-card]'); expect(card_).to_be_visible(timeout=20_000)
    check(P.locator('[data-ask-card-lasting]').inner_text() == "This can't be undone.", f"a lasting tool's card: the line that it can't be undone ({card_.inner_text()!r})")
    P.locator('[data-ask-card] [data-ask-deny]').click(); expect(P.locator('[data-command-answer]')).to_contain_text('Fine', timeout=20_000)  # (its answer over first)
    if box.count(): P.keyboard.press('Escape')
    step_was = P.evaluate("() => localStorage.getItem('askcat:text-size')")
    ask_cmd('What are my page settings now?')
    P.wait_for_timeout(300)
    for _ in range(200):
        told_ = [m for msgs in ASKED for m in msgs if m.get('role') == 'tool' and 'page_only' in str(m.get('content'))]
        if told_: break
        time.sleep(0.1)
    po = json.loads(told_[-1]['content'])['page_only'] if told_ else {}
    check(isinstance(po, dict) and po.get('text_size') == 'normal' and po.get('language') == 'auto', f"settings, read with askcat's page open: what this browser keeps ({po})")
    if box.count(): P.keyboard.press('Escape')
    ask_cmd('Use a larger text, please')
    card_ = P.locator('[data-ask-card]'); expect(card_).to_be_visible(timeout=20_000)
    check('Text size: Normal → Large' in card_.inner_text() and P.locator('[data-ask-card-lasting]').count() == 0, f"this browser's setting: one card, worded by this page ({card_.inner_text()!r})")
    P.locator('[data-ask-card] [data-ask-allow]').click()
    wait(P, "() => localStorage.getItem('askcat:text-size') === '3'", 20)
    check(True, 'approved: the text size changed in this browser, through its page tool')
    if box.count() == 0: P.locator('[data-command-cat]').click()
    undo_ = P.locator('[data-ask-undo]').first; expect(undo_).to_be_visible(timeout=20_000); undo_.click()
    wait(P, f"() => localStorage.getItem('askcat:text-size') === {json.dumps(step_was or '2')}", 20)
    check(True, "its Undo: the text size back as it was, through the page again")
    if box.count(): P.keyboard.press('Escape')
    # (signed out: the commands asked before go with the account's data)
    check(P.evaluate("() => Object.keys(localStorage).some((k) => k.startsWith('corecat:recent-commands:askcat:'))"), 'the command asked is kept as one asked before (this browser)')
    ctx.close()

    # ---------- in Korean, dark, on a phone ----------
    ctx = context(locale='ko-KR', viewport={'width': 390, 'height': 800}, color_scheme='dark', has_touch=True, is_mobile=True)
    P = ctx.new_page(); P.set_default_timeout(20_000); P.on('pageerror', lambda e: check(False, f'a page error (phone): {e}')); connect(P)
    cat, box = P.locator('[data-command-cat]'), P.locator('[data-command-box]')
    expect(cat).to_be_visible(timeout=15_000)
    P.wait_for_timeout(1200); cb = cat.bounding_box(); send = P.locator('#send').bounding_box() if P.locator('#send').count() else None; comp = P.locator('#composer').bounding_box()
    check(cb['x'] + cb['width'] > 390 - 40 and 40 < cb['width'] <= 64, f'a phone: the cat smaller, at the right ({cb})')
    check(not over_(cb, send) and comp and cb['y'] + cb['height'] <= comp['y'] + 1, f"a phone: the cat above the message box, clear of its Send ({cb}, {comp})")
    check(cat.get_attribute('aria-label').startswith('askcat에게 묻기'), f"its name in Korean: {cat.get_attribute('aria-label')}")
    shot(P, 'ko-dark-phone-cat')
    cat.click(); expect(box).to_be_visible(); P.wait_for_timeout(600); bb = box.bounding_box()
    check(abs(bb['y'] + bb['height'] - 800) < 2 and bb['width'] >= 389, f'a phone: a sheet from the bottom, as wide as the screen ({bb})')
    check(not cat.is_visible() and P.locator('[data-command-dock]').get_attribute('aria-hidden') == 'true', 'a phone: the cat hidden behind the sheet while it is open')
    check(P.locator('[data-command-field]').get_attribute('placeholder') == 'askcat에게 시킬 일을 적어 주세요' and P.locator('[data-command-suggestion]').all_inner_texts() == ['무엇을 할 수 있어?'],
          f"its words in Korean ({P.locator('[data-command-suggestion]').all_inner_texts()})")
    lum = lambda css: sum(int(x) for x in css[css.index('(') + 1:css.index(')')].split(',')[:3])
    bg = P.evaluate("() => getComputedStyle(document.querySelector('[data-command-box]')).backgroundColor")
    page_bg = P.evaluate("() => getComputedStyle(document.body).backgroundColor")
    check(lum(bg) < 200 and lum(page_bg) < 200, f'dark: the page and the box dark ({page_bg}, {bg})')
    shot(P, 'ko-dark-phone-open')
    P.click('[data-command-close]'); expect(box).to_have_count(0); check(True, 'its Close: closed')
    ctx.close()
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
