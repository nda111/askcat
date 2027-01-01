"""Cards with views and the model's questions in askcat's page, in Chromium (task 51 B, corecat 1.12's views): an app tool's card whose
view is drawn under its first line (corecat's AskView), a part of it approved (a row unticked) and a field changed, the answer reaching the
tool; nothing ticked: Allow held, said why; ask_person's card (Send / Skip, no "for the chat"), a needed choice held till it's picked, the
answer back to the model as JSON and words; Skip; Korean; a phone's width; a card kept when a list of the cards asked for before it came
is back after it. A made-up app (corecat's registry) and a fake model; ask_person
given to the server's own model here without an embedding model (plugin._question_fits stood in for). Ports 8930-8933.
Run: uv run python tests/test_views_page.py [folder for pictures]"""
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
        plan = [('notes_tidy', {'into': 'Reading'})] if 'tidy' in asked or '정리' in asked else [('notes_tag', {'tag': 'PEFT'})] if 'tag my papers' in asked else [('ask_person', Q)] if 'trip' in asked or '여행' in asked else []
        if b.get('tools'): Model.last = b
        self.send_response(200); self.end_headers()
        m = {'role': 'assistant', 'content': '' if n < len(plan) else 'All done.', **({'tool_calls': [{'function': {'name': plan[n][0], 'arguments': plan[n][1]}}]} if n < len(plan) else {})}
        self.wfile.write((json.dumps({'message': m, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

Q = {'summary': 'Which trip?', 'blocks': [{'type': 'choice', 'id': 'where', 'label': 'Where to', 'options': [{'id': 'sea', 'text': 'The sea'}, {'id': 'hills', 'text': 'The hills'}], 'required': True},
                                          {'type': 'field', 'id': 'days', 'label': 'Days', 'kind': 'number'}]}
SERVER, HUB_PORT, WEB_PORT, MODEL_PORT = 8930, 8931, 8932, 8933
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
from corecat import views as V
from corecat.server import create_app
import askcat_server.plugin as askcat
import uvicorn
import corecat.core as K
K.API_PER_MINUTE = 100_000
async def _fits(user, words, session): return True
askcat._question_fits = _fits  # (no embedding model here: ask_person given to the server's own model all the same)
from corecat.plugin import App
NOTES = App('notes', '1.0.0', color=('#aa3300', '#ff8855'))
def _card(u, a, lang):
    return V.Card(text=('노트 3개를 ' + a['into'] + '에 옮겨요:' if lang == 'ko' else 'Move 3 notes into ' + a['into'] + ':') + '\\nn1, n2, n3',
                  view=V.view(V.checks('rows', [('n1', 'Cats nap'), ('n2', 'Dogs run'), ('n3', 'Birds sing')], label='Notes'), V.field('name', 'Collection name', value=a['into']), summary='3 notes'))
@NOTES.tool('tidy', 'Tidy notes into a collection.', {{'into': {{'type': 'string'}}}}, kind='change', touches={{'en': 'your notes', 'ko': '메모'}}, card=_card)
def _tidy(call): return 'Tidied ' + ','.join(sorted(call.answer.ticked('rows'))) + ' into ' + str(call.answer.value('name')) if call.answer else 'Tidied as asked'
# (bibcat 2.4.0.dev11's file/tag/untag/trash/restore cards, as edits._refs_card makes them: a text block, then one tick per reference ('refs'), rows
# with an aside (the year); its handler keeps those call.answer.ticked('refs') holds)
def _tag_card(u, a, lang):
    head = 'Tag 3 references ' + a['tag'] + ':'
    rows = [{{'id': 'r1', 'text': 'LoRA', 'aside': '2021'}}, {{'id': 'r2', 'text': 'GAN', 'aside': '2014'}}, {{'id': 'r3', 'text': 'QLoRA', 'aside': '2023'}}]
    return V.Card(head + '\\n- LoRA\\n- GAN\\n- QLoRA', V.view(V.text(head.rstrip(':')), V.checks('refs', rows), summary=head.rstrip(':')))
@NOTES.tool('tag', 'Tag references.', {{'tag': {{'type': 'string'}}}}, kind='change', touches={{'en': 'your library', 'ko': '서재'}}, card=_tag_card)
def _tag(call): return 'Tagged ' + ','.join(sorted(call.answer.ticked('refs'))) if call.answer else 'Tagged all'
uvicorn.run(create_app(C.load({data!r}, port={SERVER}, hub_origins={HUB!r}), apps=[askcat.app, NOTES]), host='127.0.0.1', port={SERVER}, log_level='warning')
"""
# (the hub's frame: once told, the account's cards listed (asks.ts' look) are held 1.5 s on their way back, as from a busy server)
LATE_LIST = """(() => { const f = window.fetch; window.fetch = async (u, o) => { const r = await f(u, o); if (window.__late && /\\/api\\/askcat\\/asks$/.test(String(u?.url ?? u))) { window.__late = false; await new Promise((d) => setTimeout(d, 1500)); setTimeout(() => { window.__lateBack = true }) } return r } })()"""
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
        ctx.add_init_script(LATE_LIST)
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

    told = lambda: [m['content'] for m in Model.last.get('messages') or [] if m['role'] == 'tool']
    A = browse()
    # a change's card with a view: the first line of its text, the view under it; a row unticked, a field changed: only that is done
    ask(A, 'tidy my notes'); card, what, b = allow(A, 'notes_tidy')
    box = card.locator('[data-ask-view-box]'); box.wait_for()
    check(what == 'Move 3 notes into Reading:' and box.locator('[data-ask-row]').count() == 3 and '3 notes' in box.inner_text(), f'the card: its first line, the view under it ({what!r}, {box.inner_text()!r})')
    box.locator('[data-ask-row=n2] input').uncheck(); f_ = box.locator('[data-ask-view-field=name] input'); f_.fill('Later')
    check('2 of 3' in box.inner_text(), f'the rows kept counted ({box.inner_text()!r})'); shot(A, 'views-card.png')
    b.click(); done(A); check(told()[-1].startswith('Tidied n1,n3 into Later\n\n[askcat: the person unticked these') and 'Dogs run' in told()[-1], f'a part approved, a field changed: only that done, and the model told what was unticked ({told()})')
    # (bibcat dev11's shape: a text, then ticks per reference; one unticked: the others alone reach the tool)
    ask(A, 'tag my papers'); card, what, b = allow(A, 'notes_tag'); box = card.locator('[data-ask-view-box]'); box.wait_for()
    check(what == 'Tag 3 references PEFT:' and box.locator('[data-ask-row]').count() == 3 and '2014' in box.inner_text(), f"bibcat's refs card: its rows with their years ({what!r}, {box.inner_text()!r})")
    check(card.inner_text().count('Tag 3 references PEFT') == 1, f"... its head said once: the view's text and summary, the same words, left out ({card.inner_text()!r})")
    box.locator('[data-ask-row=r2] input').uncheck(); b.click(); done(A)
    check(told()[-1].startswith('Tagged r1,r3') and 'GAN' in told()[-1], f"... GAN unticked: the ticks sent back, call.answer.ticked('refs') without it ({told()[-1][:200]!r})")
    # nothing ticked: Allow held, said why; Don't allow
    ask(A, 'tidy again'); card, what, b = allow(A, 'notes_tidy'); box = card.locator('[data-ask-view-box]')
    box.locator('[data-ask-all]').uncheck(); card.locator('[data-ask-held]').wait_for()
    check(card.locator('[data-say=once]').is_disabled() and 'Nothing is ticked' in card.inner_text(), f'nothing ticked: Allow held, said why ({card.inner_text()!r})')
    card.locator('[data-say=no]').click(); done(A); check('said no' in told()[-1], f'... and no is no ({told()[-1][:80]!r})')
    # ask_person: Send / Skip, no "for the chat"; the needed choice held till picked; the answer back to the model
    ask(A, 'plan a trip'); q = A.locator('[data-ask=ask_person]'); q.wait_for()
    check(q.get_attribute('data-kind') == 'question' and q.locator('[data-say=chat]').count() == 0 and q.locator('[data-ask-words]').count() == 0 and q.locator('[data-say=once]').inner_text() == 'Send'
          and q.locator('[data-say=no]').inner_text() == 'Skip' and 'askcat asks' in q.inner_text() and 'Which trip?' in q.inner_text(), f'a question: Send and Skip ({q.inner_text()!r})')
    wait(A, "document.querySelector('[data-ask=ask_person] [data-say=once]')?.disabled === true"); check('Fill in what is needed first' in q.inner_text(), 'the needed choice: Send held, said why')
    q.locator('[data-ask-option=hills]').click(); q.locator('[data-ask-view-field=days] input').fill('3'); shot(A, 'views-question.png')
    wait(A, "document.querySelector('[data-ask=ask_person] [data-say=once]')?.disabled === false"); q.locator('[data-say=once]').click(); done(A)
    check('"where": "hills"' in told()[-1] and 'Where to: The hills' in told()[-1] and 'Days: 3' in told()[-1], f'the answer to the model, JSON and words ({told()[-1]!r})')
    sl = A.locator('[data-said-toggle]').last; sl.click(); check('Answered' in A.locator('[data-said]').last.inner_text() and sl.inner_text() == 'asked you 1', f'kept with the answer as answered, counted as a question ({A.locator("[data-said]").last.inner_text()!r})')
    ask(A, 'another trip'); q = A.locator('[data-ask=ask_person]'); q.wait_for(); A.locator('[data-ask=ask_person] [data-say=no]:not([disabled])').click(); done(A)
    check('skipped this question' in told()[-1], f'Skip: the model told ({told()[-1][:80]!r})')
    # Korean, on a phone's width
    K = browse('ko-KR', size=(360, 740)); ask(K, '여행 계획 짜 줘'); q = K.locator('[data-ask=ask_person]'); q.wait_for()
    check(q.locator('[data-say=once]').inner_text() == '보내기' and q.locator('[data-say=no]').inner_text() == '건너뛰기' and 'askcat이 물어봐요' in q.inner_text() and '필수' in q.inner_text(), f'Korean: a question ({q.inner_text()!r})')
    fits = K.evaluate("() => [...document.querySelectorAll('[data-ask] *')].every((e) => { const r = e.getBoundingClientRect(); return r.width === 0 || (r.left >= -1 && r.right <= 361) }) && document.documentElement.scrollWidth <= 360")
    check(fits, 'on a phone the question fits, nothing sideways'); shot(K, 'views-question-ko.png')
    q.locator('[data-ask-option=sea]').click(); K.locator('[data-ask=ask_person] [data-say=once]:not([disabled])').click(); done(K)
    # a list of the cards asked for just before one comes, back after it (slow): the card stays (it came later than the list was asked for)
    hub_frame = next(f for f in K.frames if f.url.startswith(HUB)); hub_frame.evaluate('window.__late = true'); K.evaluate("document.dispatchEvent(new Event('visibilitychange', { bubbles: true }))")
    ask(K, '메모 정리해 줘'); card, what, b = allow(K, 'notes_tidy'); wait(hub_frame, 'window.__lateBack === true')
    stays = K.evaluate("new Promise((done) => setTimeout(() => done(document.querySelectorAll('[data-ask=notes_tidy]:not([inert])').length), 300))")
    check(stays == 1, f'a list asked for before the card came, back after it: the card stays ({stays})')
    check(what.startswith('노트 3개를') and '3개 중 3개' in card.inner_text(), f'Korean: a change with a view ({card.inner_text()!r})'); b.click(); done(K)
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
