"""A long chat's early part read as a summary (summary.py), in Chromium: the page says it's being summarised while it is, then that the early part is read as a summary;
the summary opens and reads; it's still there after a reload (asked of the server); English and Korean. A made-up chat; the model is a fake (its "summary" a fixed text).
Also a long PDF read whole in parts (parts.py): the page says which pages are being read, in English and Korean, and that askcat read them all.
Ports 8848 to 8851. Set up as tests/test_export_page.py.
Run: uv run python tests/test_summary_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, subprocess, sys, tempfile, threading, time
import httpx
from playwright.sync_api import sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD = 'correct horse'
SERVER, HUB_PORT, MODEL_PORT, WEB_PORT = 8848, 8849, 8850, 8851
failed = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg, flush=True)
    if not cond: failed.append(msg)
def wait(page, js, most=20):
    end = time.monotonic() + most
    while not page.evaluate(js):
        assert time.monotonic() < end, f'waited too long for {js}'
        time.sleep(0.03)
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

OLD_HEAD = '[Summary of the earlier part of this conversation, written by askcat. The messages it covers are left out, as the whole chat no longer fits in what you read at once: take it as what was said before the messages that follow.]'
SUMMARY = '- Facts:\n  - The gate code of the garden is CODE-4471.\n- Open questions:\n  - Which roses to plant.'
class Model(http.server.BaseHTTPRequestHandler):
    sums, answers, asked, parts = 0, 0, [], 0
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion'], 'model_info': {'x.context_length': 4096}})
        first = b['messages'][0]['content'] if b['messages'] else ''
        if first.startswith('You make dense reading notes') or first.startswith('You are doing one step'):
            Model.parts += 1; time.sleep(1.5)  # (slow enough to be seen)
            said = '[p.11] the value on page 11 is 1111' if first.startswith('You make') else '1. A question?\nA) a B) b C) c D) d\nAnswer: A'
        elif 'You keep the running summary' in first:
            Model.sums += 1; time.sleep(1.5)  # (slow enough to be seen)
            said = SUMMARY if 'Summary so far' not in b['messages'][1]['content'] else '- Facts:\n  - The talk went on about the garden.'  # (what a part adds)
        else:
            Model.answers += 1; Model.asked.append(b['messages']); said = 'Fine.' if 'title' not in str(b['messages'][-1]['content']) else 'Garden'
            if 'gate code' in str(b['messages'][-1]['content']): said = OLD_HEAD + '\n\nThe gate code is CODE-4471.'  # (a model that writes the old lead-in out, task 48)
        self.send_response(200); self.end_headers()
        self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': said}, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

SRV, HUB = f'http://127.0.0.1:{SERVER}', f'http://hub.csw.localhost:{HUB_PORT}'
env = {**os.environ, 'PATH': f"{ROOT / '.venv/bin'}:{os.environ['PATH']}"}
def serve(handler, port):
    s = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s
hub_out = pathlib.Path(tempfile.mkdtemp(prefix='askcat-hub-'))
build = subprocess.Popen(['npm', 'run', 'build:test', '-w', '@askcat/web'], cwd=ROOT, stdout=subprocess.DEVNULL, env=env)
subprocess.run(['node', 'node_modules/@corecat/client/test-hub/build.mjs', '--app', 'askcat', '--out', str(hub_out)], cwd=ROOT, check=True, stdout=subprocess.DEVNULL, env=env)
assert build.wait() == 0
(hub_out / '_corecat').mkdir(); (hub_out / '_corecat/site.json').write_text('{}')
serve(functools.partial(Quiet, directory=str(hub_out)), HUB_PORT)
serve(Model, MODEL_PORT); serve(functools.partial(Quiet, directory=ROOT / 'apps/web/dist-test'), WEB_PORT)
home = f'http://askcat.csw.localhost:{WEB_PORT}/'
data = tempfile.mkdtemp(prefix='askcat-work-')


def pdf(pages):
    """A PDF of these pages, one line of words each (as tests/test_long_docs.py's)"""
    import io
    b, offs, n = io.BytesIO(), [], len(pages)
    objs = [b'<</Type/Catalog/Pages 2 0 R>>', b'<</Type/Pages/Kids[%s]/Count %d>>' % (b' '.join(b'%d 0 R' % (4 + 2 * i) for i in range(n)), n), b'<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
    for i, words in enumerate(pages):
        stream = f'BT /F1 10 Tf 20 100 Td ({words}) Tj ET'.encode()
        objs += [b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 4000 200]/Contents %d 0 R/Resources<</Font<</F1 3 0 R>>>>>>' % (5 + 2 * i), b'<</Length %d>>stream\n%s\nendstream' % (len(stream), stream)]
    b.write(b'%PDF-1.4\n')
    for i, o in enumerate(objs, 1):
        offs.append(b.tell()); b.write(b'%d 0 obj' % i + o + b'endobj\n')
    at = b.tell()
    b.write(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1) + b''.join(b'%010d 00000 n \n' % o for o in offs) + b'trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % (len(objs) + 1, at))
    return b.getvalue()


PAPER = pathlib.Path(data, 'paper.pdf')
PAPER.write_bytes(pdf([f'Made-up page {k}: the value on page {k} is {k * 101}. ' + 'Invented words fill the page. ' * 35 for k in range(1, 13)]))
NODE = pathlib.Path(data, 'paper.node')
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{MODEL_PORT}"\ncontext = 4096\nimage_url = ""\nsearch_url = "http://127.0.0.1:9"\n')
SERVE = f"""
from corecat import config as C
from corecat.server import create_app
import askcat_server.plugin as askcat
import uvicorn, threading, time, pathlib
import corecat.core as K
K.API_PER_MINUTE = 100_000
def seed():  # (a long PDF in the account's files, once the account is there)
    while True:
        try:
            u = askcat.app.core.db.one("select id from users where username = 'boss'")
            if u:
                break
        except Exception:
            pass
        time.sleep(0.1)
    n = askcat.app.core.store.ingest(u['id'], 'askcat', pathlib.Path({str(PAPER)!r}).read_bytes(), 'long made-up.pdf', type='application/pdf')
    pathlib.Path({str(NODE)!r}).write_text(n['id'] + ' ' + str(n.get('size') or 0))
threading.Thread(target=seed, daemon=True).start()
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

    now = int(time.time() * 1000) - 3_600_000
    ops = [{'k': 'chat', 'id': 'c-long', 'title': 'The garden', 'model': 'ollama/m', 'at': now, 'named': True}, {'k': 'place', 'id': 'c-long', 'parent': None, 'rank': -1}]
    for i in range(14):  # (made up: long enough not to fit in 4096 tokens)
        ops += [{'k': 'turn', 'chat': 'c-long', 'turn': {'id': f'q{i}', 'role': 'user', 'content': f'Question {i} about the garden. ' + 'blah ' * 150, 'at': now + 10 * i}},
                {'k': 'turn', 'chat': 'c-long', 'turn': {'id': f'a{i}', 'role': 'assistant', 'model': 'ollama/m', 'content': (OLD_HEAD + '\n\n' if i == 13 else '') + f'Answer {i}. ' + ('\n\n[Time: Monday, 2026-12-28, 16:34 (Asia/Seoul, UTC+09:00), day 362 of 365]\n\n' if i == 12 else '') + 'words ' * 150, 'at': now + 10 * i + 1,
                                                                **({'cut_files': [{'name': 'made-up.pdf', 'shown': 8 if i == 11 else 7, 'of': 13, 'read': True}]} if i in (11, 12) else {}), **({'summed': 3} if i == 9 else {})}}]
    # (an answer stopped as too long even cut short: the server's words (in English before 1.0.0, from any page), said in the page's language (check-1229 C2))
    ops += [{'k': 'chat', 'id': 'c-stop', 'title': 'The stopped one', 'model': 'ollama/m', 'at': now - 5, 'named': True}, {'k': 'place', 'id': 'c-stop', 'parent': None, 'rank': -2},
            {'k': 'turn', 'chat': 'c-stop', 'turn': {'id': 'sq0', 'role': 'user', 'content': 'All the experiments, please.', 'at': now - 4}},
            {'k': 'turn', 'chat': 'c-stop', 'turn': {'id': 'sa0', 'role': 'assistant', 'model': 'ollama/m', 'content': '', 'error': 'this is longer than the model can read at once', 'at': now - 3}}]
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': f'seed-{i}', 'body': b} for i, b in enumerate(ops)]}).raise_for_status()
    def stop_said(page):
        page.locator('#chat-list [data-kind=chat]', has_text='The stopped one').click(); page.locator('[data-turn=sa0] [data-error]').wait_for()
        return page.locator('[data-turn=sa0] [data-error]').inner_text()

    A = browse()
    said_ = stop_said(A)
    check(said_ == 'This is longer than the model can read at once, even cut short. Ask about one part at a time, or start a new chat.', f'too long even cut short: said as the page says it ({said_!r})')
    A.locator('#chat-list [data-kind=chat]', has_text='The garden').click(); A.locator('[data-turn=a13]').wait_for()
    check(A.locator('[data-turn=a13] .answer').inner_text().lstrip().startswith('Answer 13.') and 'Summary of the earlier' not in A.locator('[data-turn=a13]').inner_text(), 'an answer kept with the old lead-in: shown without it')
    check('[Time:' not in A.locator('[data-turn=a12] .answer').inner_text() and A.locator('[data-turn=a12] .answer').inner_text().lstrip().startswith('Answer 12.'), 'an answer kept with the time copied into it: shown without it')
    check('“made-up.pdf” is longer than the model can read at once: it was given pages 1–8 of 13' in A.locator('[data-turn=a11] [data-cut-file]').inner_text(), 'a file given in part: said under the answer')
    check(A.locator('[data-turn=a12] [data-cut-file]').count() == 0 and A.locator('[data-summed]').count() == 1 and A.locator('[data-turn=a9] [data-summed]').count() == 1,
          'each note once: a file given in part said under the first answer only (hubcat\'s s7: under every answer); "read as a summary" under the latest that read one')
    A.fill('#ask', 'What was the gate code?'); A.keyboard.press('Enter')
    A.locator('[data-summarising]').wait_for(timeout=15_000)
    check('Summarising the early part of the chat' in A.locator('[data-summarising]').inner_text(), 'while it is made: said'); shot(A, 'summary-making.png')
    A.locator('#stop').wait_for(state='detached', timeout=30_000)
    note = A.locator('[data-answer]').last.locator('[data-summed]'); note.wait_for()
    check(A.locator('[data-summed]').count() == 1 and A.locator('[data-turn=a9] [data-summed]').count() == 0, 'the summary note moved to the newest answer, not said twice')
    check(Model.sums >= 1 and 'its early part is read as a summary' in note.inner_text() and A.locator('[data-summarising]').count() == 0 and A.locator('[data-answer]').last.locator('[data-unread]').count() == 0, f'then: the early part is read as a summary ({note.inner_text()!r})')
    last_answer = A.locator('[data-answer]').last.locator('.answer').inner_text()
    check('The gate code is CODE-4471.' in last_answer and 'Summary of the earlier' not in last_answer, f'one that writes it out: shown without it ({last_answer!r})')
    sent = next(ms for ms in reversed(Model.asked) if 'gate code' in str(ms[-1]['content']))
    check([m['role'] for m in sent].count('system') == 1 and sent[0]['role'] == 'system' and 'Earlier in this chat (summary):' in sent[0]['content'] and 'CODE-4471' in sent[0]['content']
          and not any('Summary of the earlier' in str(m['content']) for m in sent), 'the model gets the summary in the one system message, and the old answer without the lead-in')
    note.locator('[data-summary-open]').click(); A.locator('[data-summary-text]').wait_for()
    A.wait_for_timeout(1500)  # (every fade over: the greeting's going, as a chat is opened from the new chat's screen, and the card's coming)
    PROBE = '''() => { const c = document.querySelector('[data-summary]'), r = c.getBoundingClientRect(), o = []; for (let e = c; e; e = e.parentElement) o.push(getComputedStyle(e).opacity)
      const pts = [[r.left + 10, r.top + 10], [r.right - 10, r.bottom - 10], [(r.left + r.right) / 2, (r.top + r.bottom) / 2]]
      return { op: o, bg: getComputedStyle(c).backgroundColor, inside: r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight, over: pts.map(([x, y]) => c.contains(document.elementFromPoint(x, y))), greet: !!document.querySelector('#greeting'), greetOp: document.querySelector('#greeting') && getComputedStyle(document.querySelector('#greeting').closest('[style]') || document.querySelector('#greeting')).opacity } }'''
    seen = A.evaluate(PROBE)
    check(all(x == '1' for x in seen['op']) and not seen['bg'].endswith(', 0)') and seen['inside'] and all(seen['over']), f'once its fade is over: opaque, above the messages, inside the view ({seen})')
    check(not seen['greet'], 'a chat with turns: no greeting')
    check('CODE-4471' in A.locator('[data-summary-text]').inner_text() and 'first' in A.locator('[data-summary]').inner_text(), 'the summary opens, and reads'); shot(A, 'summary-open.png')
    A.keyboard.press('Escape'); A.locator('[data-summary]').wait_for(state='detached')
    A.reload(); A.wait_for_selector('#ask'); A.locator('[data-answer]').last.locator('[data-summed]').wait_for()
    A.locator('[data-answer]').last.locator('[data-summary-open]').click(); A.locator('[data-summary-text]').wait_for()
    check('CODE-4471' in A.locator('[data-summary-text]').inner_text(), 'after a reload: read from the server'); A.keyboard.press('Escape')

    # (a long PDF attached before: read whole, in parts, before the next answer; the page says which pages, then that it was read whole)
    for _ in range(100):
        if NODE.exists(): break
        time.sleep(0.1)
    node, size = NODE.read_text().split()
    pf = {'node': node, 'name': 'long made-up.pdf', 'type': 'application/pdf', 'size': int(size)}
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': f'paper-{i}', 'body': b} for i, b in enumerate([
        {'k': 'chat', 'id': 'c-paper', 'title': 'The paper', 'model': 'ollama/m', 'at': now + 500, 'named': True}, {'k': 'place', 'id': 'c-paper', 'parent': None, 'rank': -2},
        {'k': 'turn', 'chat': 'c-paper', 'turn': {'id': 'pq0', 'role': 'user', 'content': 'What is it about?', 'files': [pf], 'at': now + 501}},
        {'k': 'turn', 'chat': 'c-paper', 'turn': {'id': 'pa0', 'role': 'assistant', 'model': 'ollama/m', 'content': 'Made-up values.', 'at': now + 502}}])]}).raise_for_status()
    A.locator('#chat-list [data-kind=chat]', has_text='The paper').click(); A.locator('[data-turn=pa0]').wait_for()
    A.fill('#ask', 'What is the value on page 11?'); A.keyboard.press('Enter')
    A.locator('[data-reading]').wait_for(timeout=15_000)
    said_ = A.locator('[data-reading]').inner_text()
    check(said_.startswith('Reading pages 1–') and said_.endswith('of 12…'), f'a long file read in parts: which pages, as it reads ({said_!r})'); shot(A, 'reading-pages.png')
    A.locator('#stop').wait_for(state='detached', timeout=30_000)
    cut_ = A.locator('[data-answer]').last.locator('[data-cut-file]')
    check(Model.parts >= 2 and A.locator('[data-reading]').count() == 0 and cut_.count() == 1 and 'askcat read all 12 pages in parts' in cut_.inner_text(), f'then: gone, and said it was read whole ({cut_.all_inner_texts()})')
    sent = Model.asked[-1]
    check('the value on page 11 is 1111' in json.dumps(sent, ensure_ascii=False), 'the notes given to the model')
    parts_before = Model.parts
    A.fill('#ask', 'And on page 12?'); A.keyboard.press('Enter'); A.locator('#stop').wait_for(state='detached', timeout=30_000)
    check(Model.parts == parts_before and A.locator('[data-answer]').last.locator('[data-cut-file]').count() == 0, 'the next question: nothing read again; the note said once')

    K = browse('ko-KR', 'dark')
    said_ = stop_said(K)
    check(said_ == '모델이 한 번에 읽기에는 너무 길어요. 줄여도 들어가지 않았어요. 한 부분씩 묻거나 새 대화에서 물어봐 주세요.', f'Korean: too long even cut short, in Korean ({said_!r})')
    K.locator('#chat-list [data-kind=chat]', has_text='The paper').click(); K.locator('[data-turn=pa0]').wait_for()
    K.fill('#ask', '이 논문 전체 내용으로 객관식 퀴즈 4문제를 만들어 줘'); K.keyboard.press('Enter')
    K.locator('[data-reading]').wait_for(timeout=15_000)
    said_ = K.locator('[data-reading]').inner_text()
    check(said_.startswith('12쪽 중 1–') and said_.endswith('쪽 읽는 중…'), f'Korean: a request of the whole file, in steps ({said_!r})'); shot(K, 'reading-ko.png')
    K.locator('#stop').wait_for(state='detached', timeout=30_000)
    K.locator('#chat-list [data-kind=chat]', has_text='The garden').click()
    K.locator('#chat-list [data-kind=chat]', has_text='The garden').click(); n = K.locator('[data-answer]').last.locator('[data-summed]'); n.wait_for()
    check('앞부분은 요약으로 읽어요' in n.inner_text() and '요약 보기' in n.inner_text(), f'Korean ({n.inner_text()!r})')
    n.locator('[data-summary-open]').click(); K.locator('[data-summary-text]').wait_for()
    K.wait_for_timeout(1500); seen = K.evaluate(PROBE)
    check(all(x == '1' for x in seen['op']) and seen['inside'] and all(seen['over']) and not seen['greet'], f'Korean, dark: the same, and no greeting ({seen})')
    check('앞부분 요약' in K.locator('[data-summary]').inner_text(), 'Korean: the summary'); shot(K, 'summary-ko-dark.png')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
