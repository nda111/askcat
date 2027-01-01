"""make_file in askcat's page, in Chromium (next-24-make-file): asked for a PDF, the write card (make_file) is approved, and the answer shows
the file as a chip with its first page's small picture and a Download button that saves the PDF; the answer's step Undo puts the file in
the trash, Redo brings it back. A fake model. Ports 8996-8999.
Run: flock ~/.cache/csw-studio/full-suite.lock uv run python tests/test_make_file_page.py [folder for pictures]"""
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
    def now():
        try: return page.evaluate(js)
        except Exception as e:  # (a tab still going to its address: asked again (1 in 3 runs, the chip's PDF tab))
            if 'context was destroyed' not in str(e): raise
            return False
    while not now():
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
        plan = [('make_file', {'name': 'ResNet review', 'format': 'pdf', 'content': '# ResNet 리뷰\n\n잔차 학습으로 **깊은** 네트워크를 학습한다.\n\n- 152층\n- top-5 오류 3.57%'})] if 'PDF' in asked else \
               [('make_file', {'name': '점수표', 'format': 'csv', 'content': '이름,점수,메모\n철수,90,"좋음, 꾸준함"\n영희,85,성장'})] if 'CSV' in asked else []
        if b.get('tools'): Model.last = b
        Model.systems.append(b['messages'][0]['content'] if b['messages'] and b['messages'][0]['role'] == 'system' else '')
        self.send_response(200); self.end_headers()
        m = {'role': 'assistant', 'content': '' if n < len(plan) else 'All done.', **({'tool_calls': [{'function': {'name': plan[n][0], 'arguments': plan[n][1]}}]} if n < len(plan) else {})}
        self.wfile.write((json.dumps({'message': m, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

SERVER, HUB_PORT, WEB_PORT, MODEL_PORT = 8996, 8997, 8998, 8999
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
    ask(A, 'PDF로 리뷰 작성해 줘, 다운로드 받을 수 있게'); card = A.locator('[data-ask=make_file]'); card.wait_for()
    check('My files/AppData/askcat/Files/ResNet review.pdf' in card.inner_text(), f'the write card says where, and what ({card.inner_text()[:200]!r})')
    check(card.locator('[id^=ask-]').first.inner_text().strip() == 'Make this file?' and 'make_file' not in card.inner_text(), f'its title in words, no raw tool name ({card.inner_text()[:80]!r})')
    A.wait_for_timeout(4500); check(A.locator('[data-answer] [data-waiting]').count() == 0, 's6 9: while a card waits, no "thinking" or "loading the model" line under it')
    check(card.locator('[data-ask-undoable]').count() == 1 and 'undo' in card.locator('[data-ask-undoable]').inner_text().lower(), 'before it is approved, the card says it can be undone')
    shot(A, 'make-file-card.png'); card.locator('[data-say=once]:not([disabled])').click(); done(A)
    chip = A.locator('[data-answer] [data-file="ResNet review.pdf"]').last; chip.wait_for()
    wait(A, "!!document.querySelector('[data-answer] [data-file=\\'ResNet review.pdf\\'] [data-thumb]')", 30)
    check(chip.locator('[data-thumb] img').count() == 1, 'the chip: the PDF\'s first page as its small picture')
    shot(A, 'make-file-chip.png')
    with A.expect_download() as got:
        chip.locator('[data-download]').click()
    d = got.value; path = d.path()
    check(d.suggested_filename == 'ResNet review.pdf' and open(path, 'rb').read(5) == b'%PDF-', f'Download saves the PDF ({d.suggested_filename!r})')
    row = A.locator('[data-step]').last; row.wait_for()
    check('ResNet review.pdf' in row.locator('[data-step-label]').inner_text(), f'one step with the answer ({row.inner_text()!r})')
    row.locator('[data-step-do]').click(); wait(A, "document.querySelector('[data-step]')?.dataset.stepState === 'undone'")
    in_trash = lambda: [n['name'] for n in boss.get('/api/askcat/store/trash').json()['nodes']]
    check(in_trash() == ['ResNet review.pdf'], f'Undo: the file in the trash ({in_trash()})')
    row.locator('[data-step-do]').click(); wait(A, "document.querySelector('[data-step]')?.dataset.stepState === 'done'")
    check(in_trash() == [], f'Redo: back from the trash ({in_trash()})')
    shot(A, 'make-file-redone.png')
    # (task 57: the chip's body opens the PDF in the browser's viewer at an address of the page's own (blob:), never the server's API)
    with A.context.expect_page() as tab:
        chip.locator('button').nth(1).click()
    opened = tab.value; wait(opened, "location.href !== 'about:blank'", 20)
    check(opened.url.startswith('blob:') and '/api/' not in opened.url, f'the chip opens the PDF at a blob: address ({opened.url[:60]!r})'); opened.close()
    # (undone: the chip says the file is in the trash; after a reload too, and the step says Redo)
    row.locator('[data-step-do]').click(); wait(A, "document.querySelector('[data-step]')?.dataset.stepState === 'undone'")
    wait(A, "!!document.querySelector('[data-answer] [data-file=\"ResNet review.pdf\"][data-trashed]')", 15)
    check(True, 'undone: the chip shows the file in the trash'); shot(A, 'make-file-undone-chip.png')
    A.reload(); A.wait_for_selector('#ask')
    wait(A, "document.querySelector('[data-step]')?.dataset.stepState === 'undone' && !!document.querySelector('[data-answer] [data-file=\"ResNet review.pdf\"][data-trashed]')", 20)
    check(A.locator('[data-step] [data-step-do]').get_attribute('data-step-do') == 'redo', 'after a reload: the step says Redo, the chip the trash')
    A.locator('[data-step] [data-step-do]').click(); wait(A, "document.querySelector('[data-step]')?.dataset.stepState === 'done'")
    wait(A, "!document.querySelector('[data-answer] [data-trashed]')", 15); check(in_trash() == [], 'Redo after the reload: back, the chip as it was')

    # (a CSV: looked at here, as a table; its file has a BOM for Excel, the table doesn't show it)
    ask(A, 'CSV로 점수표 저장해 줘'); card = A.locator('[data-ask=make_file]').last; card.wait_for(); card.locator('[data-say=once]:not([disabled])').click(); done(A)
    chip = A.locator('[data-answer] [data-file="점수표.csv"]').last; chip.wait_for()
    check(chip.locator('[data-ext]').inner_text().strip().lower() == 'csv', 'the chip marks its kind (CSV), its name keeps its ending')
    chip.locator('button').nth(1).click(); view = A.locator('#file-view[data-file-view=table]'); view.wait_for()
    view.locator('[data-file-table] tr td').first.wait_for(); cells = view.locator('[data-file-table] tr').first.locator('td').all_inner_texts()
    check(cells == ['이름', '점수', '메모'] and '좋음, 꾸준함' in view.inner_text(), f'the CSV as a table, its quoted comma kept, no BOM ({cells})')
    time.sleep(0.4); shot(A, 'make-file-csv-view.png')
    with A.expect_download() as got:
        view.locator('#file-view-download').click()
    raw = open(got.value.path(), 'rb').read()
    check(raw.startswith(b'\xef\xbb\xbf') and '이름,점수' in raw.decode('utf-8-sig'), f'... and Download saves it with its UTF-8 BOM ({raw[:12]!r})')
    A.keyboard.press('Escape'); view.wait_for(state='detached')

    # (Korean: the card's words; the web search turned off on the new chat's screen is that chat's only (s5 N2))
    K = browse('ko-KR')
    K.click('#web'); K.locator('[role=menu], [role=listbox]').get_by_text('끄기', exact=True).click()
    wait(K, "document.querySelector('#web')?.dataset.webMode === 'off'")
    ask(K, 'PDF로 하나 더 만들어 줘'); card = K.locator('[data-ask=make_file]'); card.wait_for()
    check(card.locator('[id^=ask-]').first.inner_text().strip() == '이 파일을 만들까요?' and '되돌릴 수 있어요' in card.locator('[data-ask-undoable]').inner_text(), f'Korean: the card\'s title and its undo line ({card.inner_text()[:120]!r})')
    shot(K, 'make-file-card-ko.png'); card.locator('[data-say=no]').click(); done(K)
    K.click('#new-chat'); K.wait_for_selector('#ask')
    wait(K, "document.querySelector('#web')?.dataset.webMode === 'auto'")
    check(True, 's5 N2: the next new chat starts with the web search as the account has it (auto), not off')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
