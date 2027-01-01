"""OpenCode's sessions in askcat web's list (task 51, way b; Terminal.tsx): sent as the terminal launcher sends them (PUT /api/askcat/terminal,
an agent's token), their group "In the terminal" with the folder and the time, one opened read only (the person's words, the answers as
Markdown, what was cut said), the line to go on in the terminal copied, the list's search finding them, a chat opened again in its place,
and Delete (askcat's copy only, asked first). Also What's new (news.ts, in the sidebar's foot): 1.0.0's items, a page each, every one with
its picture drawn (public/news), and the releases' link on the last. English and Korean. The model is a fake. Ports 8774-8777.
Run: uv run python tests/test_terminal_page.py [folder for pictures]"""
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

SERVER, HUB_PORT, WEB_PORT, MODEL_PORT = 8774, 8775, 8776, 8777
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

    tok = boss.post('/api/askcat/tokens', json={'name': 'askcat-cli on box'}, headers={'X-Askcat-Secret': 'S' * 43}).json()['token']
    agent = httpx.Client(base_url=SRV, headers={'Authorization': f'Bearer {tok}'})
    now = time.time()
    agent.put('/api/askcat/terminal/ses_fix1', json={'title': 'Fix the build', 'folder': 'catproj', 'created': now - 3600, 'updated': now - 60, 'cut': 4, 'turns': [
        {'role': 'person', 'text': 'Why does the build fail?', 'at': now - 3600}, {'role': 'answer', 'text': '[tool: read]\n\nIt is **the lock file**: run `cargo update`.', 'at': now - 3500}]}).raise_for_status()
    agent.put('/api/askcat/terminal/ses_old2', json={'title': 'Tidy the notes', 'folder': 'notes', 'created': now - 90000, 'updated': now - 86400,
        'turns': [{'role': 'person', 'text': 'Sort my zebra notes', 'at': now - 90000}, {'role': 'answer', 'text': 'Done.', 'at': now - 86400}]}).raise_for_status()

    A = browse()
    g = A.locator('#terminal-chats'); g.wait_for()
    rows = g.locator('[data-terminal]')
    check(rows.count() == 2 and rows.nth(0).get_attribute('data-terminal') == 'ses_fix1', 'the group: both, the newest first')
    check('In the terminal' in g.locator('h2').inner_text(), 'its heading')
    meta = rows.nth(0).locator('[data-terminal-meta]').inner_text()
    check(meta.startswith('catproj · ') and len(meta) > len('catproj · '), f'the folder and the time ({meta!r})')
    check(A.evaluate("document.querySelector('#terminal-chats').compareDocumentPosition(document.querySelector('#trash-row')) & Node.DOCUMENT_POSITION_FOLLOWING") > 0, 'after the chats, before the Trash')
    rows.nth(0).click(); v = A.locator('#terminal-view'); v.locator('[data-terminal-turn]').first.wait_for()
    check(A.locator('#terminal-title').inner_text() == 'Fix the build' and A.locator('#ask').is_hidden(), 'opened in place of the chat, no message box')
    check(v.locator('[data-terminal-turn=person]').inner_text() == 'Why does the build fail?', "the person's words")
    ans = v.locator('[data-terminal-turn=answer]')
    check(ans.locator('strong').inner_text() == 'the lock file' and ans.locator('code').inner_text() == 'cargo update' and '[tool: read]' in ans.inner_text(), 'the answer as Markdown, the tool as its line')
    check('catproj' in A.locator('#terminal-from').inner_text() and A.locator('#terminal-cut').inner_text() == 'The first 4 turns weren’t sent.', 'where it is from, what was cut')
    check(A.locator('#terminal-continue').inner_text().startswith('Continue in the terminal:') and A.locator('#terminal-line').inner_text() == 'askcat -r ses_fix1', 'the line to go on in the terminal')
    A.click('#terminal-copy'); time.sleep(0.2)
    check(A.evaluate('navigator.clipboard.readText()') == 'askcat -r ses_fix1', 'copied')
    shot(A, 'terminal-open.png')
    A.click('#new-chat'); A.locator('#terminal-view').wait_for(state='detached')
    check(A.locator('#ask').is_visible(), 'a new chat: the chat again')
    # (the list's search: in their words, a line of where)
    A.fill('#chat-search', 'zebra'); f = A.locator('#terminal-found [data-terminal]'); f.wait_for()
    check(f.count() == 1 and f.get_attribute('data-terminal') == 'ses_old2' and 'zebra notes' in f.inner_text(), f'found by the search ({f.inner_text()!r})')
    f.click(); A.locator('#terminal-title').wait_for()
    check(A.locator('#terminal-title').inner_text() == 'Tidy the notes', 'opened from the search')
    A.fill('#chat-search', '')
    # (Delete: asked, then askcat's copy gone)
    A.click('#terminal-delete'); A.locator('#confirm').wait_for()
    check('stays in OpenCode' in A.locator('#confirm').inner_text(), 'asked first: only the copy goes')
    A.click('#confirm-ok'); A.locator('#terminal-view').wait_for(state='detached')
    wait(A, "document.querySelectorAll('#terminal-chats [data-terminal]').length === 1")
    check(agent.get('/api/askcat/terminal/ses_old2').status_code == 404, 'deleted on the server')
    # (from the row's menu)
    A.locator('[data-terminal=ses_fix1]').click(button='right'); A.get_by_role('menuitem', name='Delete').click(); A.click('#confirm-ok')
    A.locator('#terminal-chats').wait_for(state='detached')
    check(agent.get('/api/askcat/terminal').json()['sessions'] == [], 'the last one deleted: the group gone')

    # (What's new: 1.0.0's seven items, each its picture, drawn; the releases' link on the last page)
    A.click('#side-news'); A.wait_for_selector('#corecat-news')
    slides = A.locator('#corecat-news [aria-roledescription=slide]')
    pics = [slides.nth(i).locator('img').get_attribute('src') for i in range(slides.count())]
    check(pics == [f'/news/1.0.0-{n}.webp' for n in ('models', 'tools', 'skills', 'mcp', 'terminal', 'long', 'security')], f"What's new: 1.0.0's seven items, a picture each ({pics})")
    wait(A, "[...document.querySelectorAll('#corecat-news [aria-roledescription=slide] img')].every((i) => i.complete && i.naturalWidth === 800 && i.naturalHeight === 500)")
    news = A.locator('#corecat-news').inner_text()
    check(all(w in news for w in ('Your own and outside models', 'Your apps’ tools, and cards', 'Skills', 'MCP', 'In the terminal', 'Long documents', 'Only you approve')), f'... their titles ({news[:300]!r})')
    check(A.locator('#corecat-news a.corecat-news-releases').get_attribute('href') == 'https://github.com/nda111/askcat/releases', "... and the link to askcat's releases")
    shot(A, 'news.png'); A.keyboard.press('Escape'); A.wait_for_selector('#corecat-news', state='detached')

    # (Korean)
    agent.put('/api/askcat/terminal/ses_ko', json={'title': '', 'folder': '고양이', 'created': now, 'updated': now, 'cut': 2, 'turns': [{'role': 'person', 'text': '안녕', 'at': now}]}).raise_for_status()
    K = browse('ko-KR')
    g = K.locator('#terminal-chats'); g.wait_for()
    check('터미널에서' in g.locator('h2').inner_text() and '제목 없는 세션' in g.inner_text() and '고양이 · ' in g.inner_text(), 'Korean: the group, an untitled one, its folder')
    g.locator('[data-terminal]').click(); K.locator('#terminal-line').wait_for()
    check(K.locator('#terminal-continue').inner_text().startswith('터미널에서 이어 하기:') and K.locator('#terminal-cut').inner_text() == '처음 2개 턴은 보내지 않았어요.' and '고양이 폴더' in K.locator('#terminal-from').inner_text(), 'Korean: the view')
    K.click('#terminal-delete'); K.locator('#confirm').wait_for()
    check('OpenCode에 남고' in K.locator('#confirm').inner_text(), 'Korean: asked first')
    shot(K, 'terminal-ko.png'); K.click('#confirm-cancel')
    K.click('#side-news'); K.wait_for_selector('#corecat-news')
    news = K.locator('#corecat-news').inner_text()
    check('새 소식' in news and all(w in news for w in ('내 모델과 바깥 모델', '앱의 도구와 카드', '터미널에서', '긴 문서', '허락은 나만')), f"Korean: What's new in Korean ({news[:200]!r})")
    K.keyboard.press('Escape')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print(f'{len(failed)} failed' if failed else 'all passed')
sys.exit(1 if failed else 0)
