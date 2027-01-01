"""corecat 1.12.0's app skills and steps in askcat's page, in Chromium (task 51, branch next-10d-app-skills-steps): the Skills menu's
"From apps" group (the app's skill, with its app's name, on; turned off in the chat and sent so: the model isn't told it), Settings'
Skills listing it read-only; a finished answer whose app tool made a step: Undo (its label), then Redo, each said; pressed again after
another tab did it: "Already undone"; after a reload the step still there with the answer, as it is now (undone: Redo; s6); a change that fails once allowed: its error shown,
its card never offered again for the same call; a step's Undo shown while the answer still waits on another card, kept when it's stopped; Korean. A made-up app with a skill folder,
@app.undo and a tool that makes a step; a fake model. Ports 8944-8947.
Run: flock ~/.cache/csw-studio/full-suite.lock uv run python tests/test_app_steps_page.py [folder for pictures]"""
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
        assert time.monotonic() < end, f'waited too long for {js}: ' + page.evaluate("[...document.querySelectorAll('[data-step]')].map((e) => e.outerHTML).join(' | ')")
        time.sleep(0.03)
def free():
    with socket.socket() as s: s.bind(('127.0.0.1', 0)); return s.getsockname()[1]
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

class Model(http.server.BaseHTTPRequestHandler):
    last, systems = {}, []
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 32768}})
        asked = next((m['content'] for m in reversed(b['messages']) if m['role'] == 'user'), ''); last = max((i for i, m in enumerate(b['messages']) if m['role'] == 'user'), default=0); n = sum(m['role'] == 'tool' for m in b['messages'][last:])
        plan = ([('notes_tidy', {'into': 'Later'}), ('notes_move', {'to': 'Nowhere'})] if 'then move' in asked else [('notes_tidy', {'into': 'Reading'})] if 'tidy' in asked or '정리' in asked
                else [('notes_move', {'to': 'Nowhere'})] * 3 if 'move' in asked or '옮겨' in asked else [])
        if b.get('tools'): Model.last = b
        Model.systems.append(b['messages'][0]['content'] if b['messages'] and b['messages'][0]['role'] == 'system' else '')
        self.send_response(200); self.end_headers()
        m = {'role': 'assistant', 'content': '' if n < len(plan) else 'All done.', **({'tool_calls': [{'function': {'name': plan[n][0], 'arguments': plan[n][1]}}]} if n < len(plan) else {})}
        self.wfile.write((json.dumps({'message': m, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

SERVER, HUB_PORT, WEB_PORT, MODEL_PORT = 8944, 8945, 8946, 8947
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
skills_at = pathlib.Path(tempfile.mkdtemp(prefix='askcat-app-skills-'))
(skills_at / 'tidy-notes/references').mkdir(parents=True)
(skills_at / 'tidy-notes/SKILL.md').write_text("---\nname: tidy-notes\ndescription: Tidy the person's notes into collections, as one plan.\nmetadata:\n  title: Tidy notes\n  title-ko: 메모 정리\n  description-ko: 메모를 모음으로 정리해요.\n---\nFirst list them, then tidy.\n")
(skills_at / 'tidy-notes/references/rules.md').write_text('Never tidy a pinned note.')
SERVE = f"""
from corecat import config as C
from corecat.server import create_app
from corecat.tools import Result
import askcat_server.plugin as askcat
import uvicorn
import corecat.core as K
K.API_PER_MINUTE = 100_000
async def _all(user, got, words, session, apps=(), seen=None): return got, got
askcat._pick_skills = _all  # (no embedding model here: every app skill told to the server's own model)
from corecat.plugin import App
NOTES = App('notes', '1.0.0', color=('#aa3300', '#ff8855'), skills={str(skills_at)!r})
@NOTES.tool('tidy', 'Tidy notes into a collection.', {{'into': {{'type': 'string'}}}}, kind='change', touches={{'en': 'your notes', 'ko': '메모'}})
def _tidy(call):
    with call.core.step(call, label={{'en': 'Tidy 2 notes into ' + call.args['into'], 'ko': '메모 2개를 ' + call.args['into'] + '에 정리'}}) as step:
        step.undo({{'id': 'n1'}}); step.undo({{'id': 'n2'}})
        return Result(text='Tidied 2 notes.', undo=step)
@NOTES.tool('move', 'Move notes into a folder.', {{'to': {{'type': 'string'}}}}, kind='change', touches={{'en': 'your notes', 'ko': '메모'}})
def _move(call):
    from corecat.tools import ToolError
    raise ToolError('not-found', 'There is nothing there. List the folder to see what there is.')
@NOTES.undo
def _undo(user, changes, direction): return {{'done': len(changes), 'skipped': []}}
uvicorn.run(create_app(C.load({data!r}, port={SERVER}, hub_origins={HUB!r}), apps=[askcat.app, NOTES]), host='127.0.0.1', port={SERVER}, log_level='warning')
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
    def ask(page, words): page.fill('#ask', words); page.keyboard.press('Enter')
    def done(page): page.locator('#stop').wait_for(state='detached')
    told = lambda: [m['content'] for m in Model.last.get('messages') or [] if m['role'] == 'tool']

    A = browse()
    # the Skills menu: "From apps", the app's skill on, with its app's name; turned off, the next question isn't told of it
    A.locator('#skills').wait_for(); check(A.get_attribute('#skills', 'data-app-skills') == 'notes:tidy-notes', f"the app's skill on by itself ({A.get_attribute('#skills', 'data-app-skills')!r})")
    A.click('#skills'); menu = A.locator('[role=menu][data-state=open]'); menu.wait_for()
    item = menu.locator('[role=menuitemradio]', has_text='Tidy notes'); txt = menu.inner_text()
    check('From apps' in txt and item.count() == 1 and 'Comes with notes' in (item.get_attribute('title') or '') and 'On in this chat' in (item.get_attribute('title') or ''), f'"From apps": the skill, its app, on ({txt!r}, {item.get_attribute("title")!r})')
    shot(A, 'app-skills-menu.png'); item.click()
    wait(A, "document.querySelector('#skills')?.dataset.appSkills === ''")
    ask(A, 'hello there'); done(A)
    check('notes:tidy-notes' not in Model.systems[-1], 'turned off in the chat: the model is not told of it')
    A.click('#skills'); menu = A.locator('[role=menu][data-state=open]'); menu.wait_for()
    item = menu.locator('[role=menuitemradio]', has_text='Tidy notes'); check('Off in this chat' in (item.get_attribute('title') or ''), f'... and the menu says so ({item.get_attribute("title")!r})'); item.click()
    wait(A, "document.querySelector('#skills')?.dataset.appSkills === 'notes:tidy-notes'")
    # a step: Undo with its label, Redo; another tab's undo first: "Already undone"
    ask(A, 'tidy my notes'); card = A.locator('[data-ask=notes_tidy]'); card.wait_for(); card.locator('[data-say=once]:not([disabled])').click(); done(A)
    check('notes:tidy-notes' in Model.last['messages'][0]['content'], 'on again: told')
    row = A.locator('[data-step]').last; row.wait_for()
    check(row.locator('[data-step-label]').inner_text() == 'Tidy 2 notes into Reading' and row.locator('[data-step-do]').inner_text() == 'Undo', f'the finished answer: Undo, and its label ({row.inner_text()!r})')
    shot(A, 'app-step.png')
    row.locator('[data-step-do]').click(); wait(A, "document.querySelector('[data-step] [data-step-said]')?.textContent === 'Undone'")
    check(row.locator('[data-step-do]').inner_text() == 'Redo' and row.get_attribute('data-step-state') == 'undone', f'undone: Redo now ({row.inner_text()!r})')
    row.locator('[data-step-do]').click(); wait(A, "document.querySelector('[data-step] [data-step-said]')?.textContent === 'Done again'")
    check(row.locator('[data-step-do]').inner_text() == 'Undo', 'done again: Undo')
    sid = row.get_attribute('data-step')
    r = boss.post(f'/api/notes/_steps/{sid}/undo'); check(r.status_code == 200, f'(undone elsewhere: {r.text})')
    row.locator('[data-step-do]').click(); wait(A, "document.querySelector('[data-step] [data-step-said]')?.textContent === 'Already undone'")
    check(row.locator('[data-step-do]').inner_text() == 'Redo', 'pressed after another undid it: "Already undone", and Redo')
    # kept with the chat: after a reload, the step still there, and as it is now: undone (s6: every row said Undo again, and pressing it gave 409)
    A.reload(); A.wait_for_selector('#ask'); A.locator('[data-step]').first.wait_for()
    check(A.locator('[data-step]').count() == 1 and A.locator('[data-step-label]').first.inner_text() == 'Tidy 2 notes into Reading', 'after a reload: still with the answer')
    wait(A, "document.querySelector('[data-steps]')?.hasAttribute('data-steps-read')")
    row = A.locator('[data-step]').first
    check(row.get_attribute('data-step-state') == 'undone' and row.locator('[data-step-do]').inner_text() == 'Redo', f'after a reload: undone, so Redo ({row.inner_text()!r})')
    row.locator('[data-step-do]').click(); wait(A, "document.querySelector('[data-step] [data-step-said]')?.textContent === 'Done again'")
    check(row.get_attribute('data-step-state') == 'done', '... pressed: done again, no 409')
    A.reload(); A.wait_for_selector('#ask'); wait(A, "document.querySelector('[data-steps]')?.hasAttribute('data-steps-read')")
    check(A.locator('[data-step]').first.get_attribute('data-step-state') == 'done' and A.locator('[data-step-do]').first.inner_text() == 'Undo', 'and reloaded again: done, so Undo')
    # a change that fails once allowed: its error shown, and its card never offered again for the same call (s6: the same card again and again)
    ask(A, 'move my notes'); card = A.locator('[data-ask=notes_move]:not([inert])'); card.wait_for(); card.locator('[data-say=once]:not([disabled])').click()
    wait(A, "!document.querySelector('[data-ask]:not([inert])')")  # (the one answered, going)
    cards_again, end = 0, time.monotonic() + 20
    while A.locator('#stop').count() and time.monotonic() < end:
        cards_again = max(cards_again, A.locator('[data-ask]:not([inert])').count()); time.sleep(0.05)
    done(A)
    check(cards_again == 0, f'allowed, and it failed: no card again for the same call ({cards_again})')
    bad = A.locator('[data-said-failed]').last
    check(bad.count() == 1 and 'There is nothing there' in bad.inner_text() and "Couldn’t be done" in bad.inner_text(), f"... the tool's error shown, unfolded ({A.locator('#turns').inner_text()[-400:]!r})")
    check(sum('was not run again' in x for x in told()) == 2, f'... the model told twice not to call it again ({told()!r})')
    shot(A, 'app-step-failed.png')
    # a step made in an answer that's still waiting on a card: its Undo there already (s6: a turn that never ended had none)
    ask(A, 'tidy then move'); card = A.locator('[data-ask=notes_tidy]:not([inert])'); card.wait_for(); card.locator('[data-say=once]:not([disabled])').click()
    A.locator('[data-ask=notes_move]:not([inert])').wait_for()
    wait(A, "[...document.querySelectorAll('[data-step-label]')].some((e) => e.textContent === 'Tidy 2 notes into Later')")
    check(A.locator('#stop').count() == 1, 'while the next card waits: its step\'s Undo shown')
    A.click('#stop'); done(A)
    A.reload(); A.wait_for_selector('#ask')
    wait(A, "[...document.querySelectorAll('[data-step-label]')].some((e) => e.textContent === 'Tidy 2 notes into Later')")
    check(True, '... stopped and reloaded: still there')
    # Settings: the app's skill listed, read-only
    A.click('#side-settings'); A.wait_for_selector('#settings'); A.click('#settings-tab-skills'); A.locator('#pane-skills #skills-apps').wait_for(); A.locator('#skills-apps').scroll_into_view_if_needed()
    li = A.locator('#skills-apps [data-app-skill="notes:tidy-notes"]')
    check(li.count() == 1 and 'Comes with notes' in li.inner_text() and li.locator('button').count() == 0 and A.locator('#skills-apps button, #skills-apps input').count() == 0, f'Settings: listed under From apps, nothing to edit or delete ({A.locator("#skills-apps").inner_text()!r})')
    shot(A, 'app-skills-settings.png'); A.keyboard.press('Escape')
    # Korean
    K = browse('ko-KR', size=(380, 760))
    K.click('#skills'); menu = K.locator('[role=menu][data-state=open]'); menu.wait_for()
    ko_item = menu.locator('[role=menuitemradio]', has_text='메모 정리')
    check('앱에서' in menu.inner_text() and 'notes에 들어 있어요' in (ko_item.get_attribute('title') or '') and '메모를 모음으로 정리해요' in (ko_item.get_attribute('title') or '') and 'Tidy notes' not in menu.inner_text(),
          f'Korean: "앱에서", the skill by its Korean title and description from its metadata ({menu.inner_text()!r}, {ko_item.get_attribute("title")!r})'); shot(K, 'app-skills-menu-ko.png'); K.keyboard.press('Escape')
    # (the menu shut: on a narrow page corecat's Back step for it is taken back as it shuts; a chat begun before that lands is undone by it)
    menu.wait_for(state='detached'); K.wait_for_timeout(300)
    ask(K, '메모 정리해 줘'); card = K.locator('[data-ask=notes_tidy]'); card.wait_for(); card.locator('[data-say=once]:not([disabled])').click(); done(K)
    row = K.locator('[data-step]').last; row.wait_for()
    check(row.locator('[data-step-do]').inner_text() == '되돌리기' and row.locator('[data-step-label]').inner_text() == '메모 2개를 Reading에 정리', f'Korean: 되돌리기, the label in Korean ({row.inner_text()!r})')
    row.locator('[data-step-do]').click(); wait(K, "document.querySelector('[data-step] [data-step-said]')?.textContent === '되돌렸어요'")
    check(row.locator('[data-step-do]').inner_text() == '다시 하기', 'Korean: 다시 하기'); shot(K, 'app-step-ko.png')
    boss.post(f"/api/notes/_steps/{row.get_attribute('data-step')}/redo")
    row.locator('[data-step-do]').click(); wait(K, "document.querySelector('[data-step] [data-step-said]')?.textContent === '이미 다시 했어요'")
    check(True, 'Korean: 이미 다시 했어요')
    ask(K, '메모 옮겨 줘'); card = K.locator('[data-ask=notes_move]:not([inert])'); card.wait_for(); card.locator('[data-say=once]:not([disabled])').click(); done(K)
    bad = K.locator('[data-said-failed]').last
    check('하지 못했어요 · notes_move: There is nothing there' in bad.inner_text(), f'Korean: 하지 못했어요, with the tool\'s error ({bad.inner_text()!r})'); shot(K, 'app-step-failed-ko.png')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
