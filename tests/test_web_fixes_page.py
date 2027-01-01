"""The page fixes from the usability simulations (task 55, next-20-web), in Chromium: prices with $ not drawn as maths; what an answer asked of the apps
(turn.calls) and "nothing was changed" (turn.unverified) drawn from the turn, read as they come; following the end when only what's below gets shorter;
the button down beside the column, with a dot for a card waiting below; a chat still answering opened at its end; the same file attached again is the
same file; a new branch's group opened, its chat in sight, and its menu's Markdown (a zip); one chat's Markdown said to be a zip when it has files, and
written in the page's language; toasts above the message box; titles plain text once settled. English and Korean. Made-up chats; the model is a fake.
Set up as tests/test_export_page.py.
Run: uv run python tests/test_web_fixes_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, io, json, os, pathlib, random, socket, subprocess, sys, tempfile, threading, time, zipfile
import httpx
from playwright.sync_api import sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD = 'correct horse'
WORDS = 'river stone lamp orange violin desk cloud ladder pepper glass winter harbor candle meadow tiger silver rocket garden'.split()
NEW_SKILL = '---\nname: by-model\ndescription: Made in a chat.\n---\nSteps.\n'
failed = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg, flush=True)
    if not cond: failed.append(msg)
def wait(page, js, most=20):
    end = time.monotonic() + most
    while not page.evaluate(js):
        assert time.monotonic() < end, f'waited too long for {js}'
        time.sleep(0.03)
def free():
    with socket.socket() as s: s.bind(('127.0.0.1', 0)); return s.getsockname()[1]
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

class Model(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 32768}})
        asked = str(next((m['content'] for m in reversed(b['messages']) if m['role'] == 'user'), '')); last = max((i for i, m in enumerate(b['messages']) if m['role'] == 'user'), default=0); n = sum(m['role'] == 'tool' for m in b['messages'][last:])
        light = not b.get('tools')
        plan = [('change_skill', {'name': 'by-model', 'content': NEW_SKILL})] if 'make a skill' in asked and not light else []
        self.send_response(200); self.end_headers()
        def line(m, done=False): self.wfile.write((json.dumps({'message': m, 'done': done, **({'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3} if done else {})}) + '\n').encode()); self.wfile.flush()
        if n < len(plan):
            time.sleep(2.5)  # (time to scroll away before the card comes)
            line({'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': plan[n][0], 'arguments': plan[n][1]}}]})
        elif 'slow answer' in asked and not light:
            for i in range(150):
                line({'role': 'assistant', 'content': f'{i}. ' + ' '.join(random.choice(WORDS) for _ in range(14)) + '.\n\n'}); time.sleep(0.1)
        else:
            line({'role': 'assistant', 'content': 'All done.' if not light else 'Short'})
        line({'role': 'assistant', 'content': ''}, True)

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
    def browse(lang='en-US', scheme='light', size=(1400, 860), phone=False):
        ctx = browser.new_context(locale=lang, color_scheme=scheme, viewport={'width': size[0], 'height': size[1]}, accept_downloads=True, has_touch=phone, is_mobile=phone)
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
    def done(page): page.locator('#stop').wait_for(state='detached', timeout=40_000)
    def go(page, cid): page.locator(f'#chat-list [data-chat="{cid}"]').click(); page.locator(f'#turns [data-turn]').first.wait_for(); page.wait_for_timeout(500)
    def zipped(dl): return zipfile.ZipFile(io.BytesIO(pathlib.Path(dl.path()).read_bytes()))
    LEFT = "(() => { const e = document.querySelector('#turns').closest('[data-scroller]'); return e.scrollHeight - e.clientHeight - e.scrollTop })()"

    now = int(time.time() * 1000)
    LONG = '\n\n'.join(f'Paragraph {k}: ' + 'words that go on for a while ' * 8 for k in range(4))
    turns = {
        'c-math': [('u', 'What did it cost?'), ('a', '$137.59에서 $138.49로 올랐어요.'), ('u', 'And the maths?'), ('a', 'Here: $x^2$ and $y$.')],
        'c-calls': [('u', 'What is in my library?'), ('a', 'You have three papers on cats.', {'calls': [{'app': 'bibcat', 'tool': 'bibcat_find_items', 'kind': 'read', 'ok': True, 'n': 3}, {'app': 'bibcat', 'tool': 'bibcat_get_item', 'kind': 'read', 'ok': True, 'n': 1}, {'junk': 1}, 'x', None], 'unverified': True}),
                    ('u', 'And now?'), ('a', 'Still three.', {'calls': 'garbage', 'unverified': 'yes'}),
                    ('u', 'Mark it'), ('a', 'Marked.', {'calls': [{'app': 'pdfcat', 'tool': 'pdfcat_annotate', 'kind': 'change', 'ok': False}, {'app': 'pdfcat', 'tool': 'pdfcat_annotate', 'kind': 'change', 'ok': True, 'label': {'ko': '형광펜'}},
                                                                 {'app': 'pdfcat', 'tool': 'pdfcat_list_files', 'kind': 'read', 'ok': True, 'n': 2}]})],
        'c-long': [x for k in range(14) for x in (('u', f'Question {k}?'), ('a', LONG))],
        'c-br': [('u', 'Branch from here'), ('a', 'The first answer.')],
    }
    ops = []
    for i, (cid, ts) in enumerate(turns.items()):
        ops += [{'k': 'chat', 'id': cid, 'title': {'c-math': 'Prices', 'c-calls': 'Library', 'c-long': 'A long one', 'c-br': 'Branch me'}[cid], 'model': 'm', 'at': now + i, 'named': True, **({'skills': ['*']} if cid == 'c-long' else {})}, {'k': 'place', 'id': cid, 'parent': None, 'rank': i}]
        for j, x in enumerate(ts):
            ops.append({'k': 'turn', 'chat': cid, 'turn': {'id': f'{cid}-{j}', 'role': 'user' if x[0] == 'u' else 'assistant', **({} if x[0] == 'u' else {'model': 'm'}), 'content': x[1], 'at': now + 10 + j, **(x[2] if len(x) > 2 else {})}})
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': f'seed-{i}', 'body': b} for i, b in enumerate(ops)]}).raise_for_status()
    # (a skill there, so the chat with skills on has change_skill, whose card always asks)
    boss.put('/api/askcat/skills/one/tidy', json={'text': '---\nname: tidy\ndescription: Tidy things.\n---\nTidy.\n', 'new': True}).raise_for_status()

    A = browse()
    # ---- 11: dollar amounts aren't maths; formulas still are
    go(A, 'c-math')
    n1, n2 = A.locator('[data-turn="c-math-1"] .katex').count(), A.locator('[data-turn="c-math-3"] .katex').count()
    said = A.locator('[data-turn="c-math-1"] .answer').inner_text()
    check(n1 == 0 and '$137.59에서 $138.49' in said, f'prices with $: words, not maths ({n1}, {said!r})')
    check(n2 == 2, f'$x^2$ and $y$: still two formulas ({n2})'); shot(A, 'web-dollars.png')

    # ---- 40: a title is plain words once settled (corecat's ChangingText), found and pressed by them
    A.click('#chat-title'); f = A.locator('header input'); f.wait_for(); f.fill('Prices today'); f.press('Enter'); A.wait_for_timeout(1500)
    head = A.get_by_text('Prices today', exact=True)
    check(head.count() >= 2 and A.locator('#chat-title .sr-only').count() == 0, f'renamed and settled: plain words, in the head and the list ({head.count()})')
    A.locator('#chat-list').get_by_text('Prices today', exact=True).click(); check(True, 'the row pressed by its words')

    # ---- 21, 33: the apps' calls and "nothing was changed", from the turn
    go(A, 'c-calls')
    row = A.locator('[data-turn="c-calls-1"] [data-app-calls]')
    check(row.count() == 1 and row.inner_text().strip() == 'bibcat · looked 2 times', f'the calls folded to a line per app ({row.inner_text()!r})')
    row.locator('[data-app-calls-toggle]').click(); A.wait_for_timeout(400)
    items = row.locator('[data-app-call]').all_inner_texts()
    check(len(items) == 2 and 'find items' in items[0] and '3 found' in items[0] and '1 found' in items[1], f'unfolded: each call, odd ones left out ({items})')
    un = A.locator('[data-turn="c-calls-1"] [data-unverified]')
    check(un.count() == 1 and un.inner_text() == 'Nothing was changed in this answer.', 'unverified: the muted line')
    check(A.locator('[data-turn="c-calls-3"] [data-app-calls], [data-turn="c-calls-3"] [data-unverified]').count() == 0, 'calls not a list, unverified not true: nothing drawn, no error')
    shot(A, 'web-app-calls.png')

    # ---- 31b: what's below getting shorter doesn't let the end go; the person's own scrolling does
    go(A, 'c-long'); A.wait_for_timeout(600)
    check(A.locator('#to-end').count() == 0 and A.evaluate(LEFT) < 40, f'opened at its end, following ({A.evaluate(LEFT)})')
    A.evaluate("(() => { const d = document.createElement('div'); d.id = 'tall'; d.style.height = '3000px'; document.querySelector('#turns').append(d) })()"); A.wait_for_timeout(1500)
    A.evaluate("document.querySelector('#tall').remove()"); A.wait_for_timeout(600)
    check(A.locator('#to-end').count() == 0, 'grew, then shrank: still following, no button down')
    A.mouse.move(700, 400); A.mouse.wheel(0, -600); A.locator('#to-end').wait_for(); A.wait_for_timeout(300)
    b, col = A.locator('#to-end').bounding_box(), A.locator('#turns').bounding_box()
    check(b['x'] >= col['x'] + col['width'] - 16 - 1, f'the person scrolled up: the button down, beside the column, over no message ({b}, column right {col["x"] + col["width"]})')
    shot(A, 'web-to-end.png')

    # ---- 40: a card that comes below while scrolled away: the button down says so
    ask(A, 'make a skill for me'); A.wait_for_timeout(900); A.mouse.move(700, 400); A.mouse.wheel(0, -900); A.wait_for_timeout(300)
    A.locator('#to-end[data-waiting]').wait_for(timeout=15_000)
    check(A.locator('#to-end').get_attribute('aria-label') == 'To the end: something below is waiting for you', 'a card below: the dot, and the words')
    shot(A, 'web-card-waiting.png')
    A.click('#to-end'); card = A.locator('[data-ask=change_skill]'); A.wait_for_timeout(900)
    cb, vh = card.bounding_box(), A.viewport_size['height']
    check(cb and cb['y'] + 20 < vh, f'pressed: the card in sight ({cb})')
    card.locator('[data-say=no]:not([disabled])').click(); done(A)

    # ---- 43: a chat still answering, opened again: at its end, following
    A.click('#new-chat'); A.wait_for_selector('#empty'); ask(A, 'slow answer please'); A.locator('#turns .answer').first.wait_for(); A.wait_for_timeout(2500)
    cid = A.evaluate('location.hash.slice(6)'); A.mouse.move(700, 400); A.mouse.wheel(0, -250); A.wait_for_timeout(400)
    A.click('#new-chat'); A.wait_for_selector('#empty'); A.wait_for_timeout(500)
    A.locator(f'#chat-list [data-chat="{cid}"]').click(); A.locator('#turns .answer').first.wait_for(); A.wait_for_timeout(1200)
    st = (A.locator('#stop').count(), A.locator('#to-end').count(), A.evaluate(LEFT))
    check(st[0] == 1 and st[1] == 0 and st[2] < 60, f'still answering: opened at the end, following (stop, down button, left: {st})')
    shot(A, 'web-busy-reopened.png'); done(A)

    # ---- 30: the same file attached again: the same file, no "(2)"
    note = pathlib.Path(data, 'notes.txt'); note.write_text('milk, eggs, bread\n')
    A.click('#new-chat'); A.wait_for_selector('#empty')
    for words in ('first look', 'again look'):
        A.set_input_files('#attach-input', str(note)); A.wait_for_timeout(300); wait(A, "document.querySelectorAll('#attached [data-node]').length === 1 && !document.querySelector('#attached [data-node^=up-]')")
        ask(A, words); done(A)
    nodes = A.locator('#turns [data-turn] [data-node]').evaluate_all('(es) => es.map((e) => [e.dataset.node, e.dataset.file])')
    check(len(nodes) == 2 and nodes[0] == nodes[1] and nodes[0][1] == 'notes.txt', f'both messages: one file ({nodes})')
    filed = A.evaluate('location.hash.slice(6)')

    # ---- 45: its Markdown said to be a zip, the person called "You"
    r = A.locator(f'#chat-list [data-chat="{filed}"]'); r.click(button='right')
    item = A.locator('[role=menu] [data-item="Download as Markdown (.zip with its files)"]'); item.wait_for(); shot(A, 'web-export-zip-menu.png')
    with A.expect_download() as d: item.click()
    z = zipped(d.value); md = next(z.read(x).decode() for x in z.namelist() if x.endswith('.md'))
    check(d.value.suggested_filename.endswith('.zip') and z.namelist().count('files/notes.txt') == 1 and '**You**' in md, f'a zip, the file once, "You" ({z.namelist()})')

    # ---- 44 + 46: a new branch: its group opened, the chat shown in sight; the toast above the message box; the group's Markdown
    go(A, 'c-br'); mine = A.locator('[data-turn="c-br-0"]'); mine.hover(); mine.locator('[data-edit]').click()
    A.locator('[data-turn="c-br-0"] textarea').fill('Branch from here, differently'); A.click('#edit-branch')
    toast = A.locator('[data-sonner-toast]', has_text='A new branch of the chat'); toast.wait_for(); A.wait_for_timeout(700)
    tb, cb = toast.bounding_box(), A.locator('#composer').bounding_box()
    check(tb['y'] + tb['height'] <= cb['y'] + 1, f'the toast: above the message box, not over its buttons (toast bottom {tb["y"] + tb["height"]}, box top {cb["y"]})')
    shot(A, 'web-branch-toast.png'); done(A); A.wait_for_timeout(600)
    new = A.evaluate('location.hash.slice(6)'); here = A.locator(f'#chat-list [data-chat="{new}"]')
    check(new != 'c-br' and here.is_visible() and here.get_attribute('aria-current') == 'page', 'the branch: its group opened, its chat in sight, marked as the one shown')
    shot(A, 'web-branch-list.png')
    g = A.locator('#chat-list [data-kind=group]', has_text='Branch me'); g.click(button='right')
    item = A.locator('[role=menu] [data-item="Download its chats as Markdown (.zip)"]'); item.wait_for(); shot(A, 'web-group-menu.png')
    with A.expect_download() as d: item.click()
    names = sorted(zipped(d.value).namelist())
    check(d.value.suggested_filename == 'Branch me.zip' and names == ['Branch me (2).md', 'Branch me.md'], f'the group: its chats as Markdown, a zip ({d.value.suggested_filename!r}, {names})')
    A.keyboard.press('Escape')

    # ---- the conversation's ends: springy (not firm), a bounce at both, by the wheel; still following after it
    BOUNCE = """() => { const el = document.querySelector('#turns').closest('[data-scroller]'), t0 = performance.now(); window.__most = 0
      const off = (e) => Math.abs(parseFloat((e?.style.translate || '0 0').split(' ')[1] ?? '0') || 0)
      const look = () => { window.__most = Math.max(window.__most, off(el), off(el.firstElementChild)); if (performance.now() - t0 < 1500) requestAnimationFrame(look) }; requestAnimationFrame(look) }"""
    def to_top(page):
        # (at the very top, and staying there: what's above is drawn as it comes near, which moves the view while it's held)
        for _ in range(20):
            page.evaluate("document.querySelector('#turns').closest('[data-scroller]').scrollTop = 0"); page.wait_for_timeout(400)
            if page.evaluate("document.querySelector('#turns').closest('[data-scroller]').scrollTop") == 0: page.wait_for_timeout(400)
            if page.evaluate("document.querySelector('#turns').closest('[data-scroller]').scrollTop") == 0: return
    def bounced(page, act):
        page.evaluate(BOUNCE); act(); page.wait_for_timeout(900); return page.evaluate('window.__most')
    go(A, 'c-long'); A.wait_for_timeout(600); A.mouse.move(700, 400)
    down_ = bounced(A, lambda: A.mouse.wheel(0, 400))
    A.wait_for_timeout(600)
    check(down_ > 2 and A.locator('#to-end').count() == 0 and A.evaluate(LEFT) < 40, f'the wheel past the end: a bounce ({down_:.1f}px), still at the end, following')
    to_top(A)
    up_ = bounced(A, lambda: A.mouse.wheel(0, -400))
    check(up_ > 2, f'the wheel past the top: a bounce ({up_:.1f}px)')
    A.locator('#turns').click(position={'x': 5, 'y': 5}); A.keyboard.press('End'); A.wait_for_timeout(900)
    check(A.evaluate(LEFT) < 40, f'keys still scroll it: End to the end ({A.evaluate(LEFT)})')

    # ---- a phone: Enter is a new line, the button sends; a finger past either end bounces
    P = browse(size=(390, 844), phone=True)
    P.locator('#ask').tap(); P.keyboard.type('one'); P.keyboard.press('Enter'); P.keyboard.type('two'); P.wait_for_timeout(300)
    check(P.input_value('#ask') == 'one\ntwo' and P.locator('#turns [data-mine]').count() == 0, f'phone: Enter made a new line, nothing sent ({P.input_value("#ask")!r})')
    P.tap('#send'); P.locator('#turns [data-mine]').wait_for(); done(P)
    check('one\ntwo' in P.locator('#turns [data-mine]').first.inner_text(), 'phone: the button sent both lines')
    shot(P, 'web-phone-enter.png')
    D = browse()
    D.fill('#ask', 'desk one'); D.keyboard.press('Shift+Enter'); D.keyboard.type('two'); check(D.input_value('#ask') == 'desk one\ntwo', 'desktop: Shift+Enter a new line')
    D.keyboard.press('Enter'); D.locator('#turns [data-mine]').wait_for(); check(D.input_value('#ask') == '', 'desktop: Enter sends'); done(D); D.context.close()
    P.get_by_role('button', name='Menu').first.click(); P.locator('#chat-list [data-chat="c-long"]').click(); P.locator('#turns [data-turn]').first.wait_for(); P.wait_for_timeout(1200)
    cdp = P.context.new_cdp_session(P)
    def drag(y0, y1):
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': 200, 'y': y0}]})
        for k in range(1, 13): cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': 200, 'y': y0 + (y1 - y0) * k / 12}]}); P.wait_for_timeout(16)
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
    pull = bounced(P, lambda: drag(600, 300)); P.wait_for_timeout(700)
    check(pull > 2 and P.evaluate(LEFT) < 40 and P.locator('#to-end').count() == 0, f'phone: a finger past the end: it gives and comes back ({pull:.1f}px), still following')
    to_top(P)
    pull = bounced(P, lambda: drag(300, 600))
    check(pull > 2, f'phone: a finger past the top ({pull:.1f}px)')
    P.context.close()

    # ---- Korean
    K = browse('ko-KR', 'dark')
    go(K, 'c-calls')
    check(K.locator('[data-turn="c-calls-1"] [data-app-calls]').inner_text().strip() == 'bibcat · 2번 찾아봄' and K.locator('[data-turn="c-calls-1"] [data-unverified]').inner_text() == '이 답에서 실제로 바뀐 것은 없어요.', 'Korean: the calls and the muted line')
    # (task 57, s2 G: no raw tool name in Korean; only what went well counted as a change)
    row = K.locator('[data-turn="c-calls-5"] [data-app-calls]')
    check(row.inner_text().strip() == 'pdfcat · 1번 찾아봄, 1번 바꿈, 1번 실패', f'Korean: a failed change counted apart ({row.inner_text()!r})')
    row.locator('[data-app-calls-toggle]').click(); K.wait_for_timeout(400)
    items = [' '.join(x.split()) for x in row.locator('[data-app-call]').all_inner_texts()]
    check(items == ['pdfcat · 변경 · 실패', 'pdfcat · 형광펜 (변경)', 'pdfcat · 읽기 · 2개 찾음'] and not any(w in ' '.join(items) for w in ('annotate', 'list files', 'list_files')), f'Korean: each call by the app and its kind, or its own Korean name ({items})')
    shot(K, 'web-app-calls-ko.png')
    K.locator(f'#chat-list [data-chat="{filed}"]').click(button='right'); item = K.locator('[role=menu] [data-item="Markdown으로 내려받기 (파일 포함 .zip)"]'); item.wait_for()
    with K.expect_download() as d: item.click()
    z = zipped(d.value); md = next(z.read(x).decode() for x in z.namelist() if x.endswith('.md'))
    check('**나**' in md and '**You**' not in md and '년' in md, f'Korean: "나", the date in Korean ({md[:160]!r})')
    K.keyboard.press('Escape'); K.locator('#chat-list [data-kind=group]', has_text='Branch me').click(button='right')
    check(K.locator('[role=menu] [data-item="채팅들을 Markdown으로 내려받기 (.zip)"]').count() == 1, 'Korean: the group\'s row'); K.keyboard.press('Escape')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
