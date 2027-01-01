"""What askcat remembers of a person, on the page (Memory.tsx), in Chromium on a real corecat server with a fake model, connected through corecat's test hub as test_app.py is. Made-up people only.
Run: uv run python tests/test_memory_app.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, re, secrets, socket, subprocess, sys, tempfile, threading, time
import httpx
from playwright.sync_api import expect, sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD = 'correct horse'
failed = []


def check(ok, what):
    print(('PASS ' if ok else 'FAIL ') + what, flush=True)
    if not ok: failed.append(what)


def free():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); return s.getsockname()[1]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


class FakeOllama(http.server.BaseHTTPRequestHandler):
    """tool-1: "remember X" is remembered by the tool; what it's told of the person is seen in `last`. The quiet job: "I (verb) …" makes a fact"""
    last, jobs = {}, 0

    def log_message(self, *a): pass

    def _json(self, body):
        raw = json.dumps(body).encode(); self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def do_GET(self): self._json({'version': '1'} if self.path == '/api/version' else {'data': [{'id': 'tool-1'}]} if self.path == '/v1/models' else {'models': [{'name': 'tool-1', 'size': 1}]})

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools']})
        self.send_response(200); self.send_header('Content-Type', 'application/x-ndjson'); self.end_headers()
        out = lambda m, **k: self.wfile.write((json.dumps({'message': {'role': 'assistant', **m}, 'done': bool(k), **k}) + '\n').encode())
        words = re.sub(r'^\[Time: [^\]]*\]\n\n', '', [m['content'] for m in b['messages'] if m['role'] == 'user'][-1])
        if 'lasting facts about the person' in b['messages'][0]['content']:
            if 'look at it once more' in b['messages'][0]['content']: out({'content': json.dumps({'about': 'none of these', 'whose': 'the writer', 'still': True})}); return out({}, done_reason='stop')
            FakeOllama.jobs += 1; said = re.search(r'\bI (\w+ [^.?]+)', words.split('"""')[1])
            out({'content': json.dumps({'facts': [{'quote': said.group(0), 'kind': 'work or study', 'fact': said.group(1).capitalize(), 'replaces': 0}] if said else []})}); return out({}, done_reason='stop')
        FakeOllama.last = b; asked = re.search(r'(?:Remember|기억해 줘:) (.+)', words)
        if b.get('tools') and asked and b['messages'][-1]['role'] != 'tool':
            return (out({'content': '', 'tool_calls': [{'function': {'name': 'remember', 'arguments': {'fact': asked.group(1), 'instead_of': ''}}}]}), out({}, done_reason='stop'))
        out({'content': 'All right.'}); out({}, done_reason='stop')


def serve(handler, port=0):
    s = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s


SERVER, HUB_PORT, ollama = free(), free(), serve(FakeOllama)
SRV, HUB = f'http://127.0.0.1:{SERVER}', f'http://hub.csw.localhost:{HUB_PORT}'
env = {**os.environ, 'PATH': f"{ROOT / '.venv/bin'}:{os.environ['PATH']}"}
tmp = pathlib.Path(tempfile.mkdtemp(prefix='askcat-memory-app-'))
notices = (ROOT / 'THIRD_PARTY_NOTICES.txt').read_bytes()
builds = [subprocess.Popen(x, cwd=w, env={**env, **more}, stdout=subprocess.DEVNULL) for x, w, more in ((['npx', 'vite', 'build', '--outDir', str(tmp / 'web'), '--emptyOutDir'], ROOT / 'apps/web', {'ASKCAT_TEST': '1'}),
          (['node', 'node_modules/@corecat/client/test-hub/build.mjs', '--app', 'askcat', '--out', str(tmp / 'hub')], ROOT, {}))]
assert [b.wait(300) for b in builds] == [0, 0]
(ROOT / 'THIRD_PARTY_NOTICES.txt').write_bytes(notices)
(tmp / 'hub/_corecat').mkdir(); (tmp / 'hub/_corecat/site.json').write_text('{}')
serve(functools.partial(Quiet, directory=str(tmp / 'hub')), HUB_PORT); web = serve(functools.partial(Quiet, directory=str(tmp / 'web')))
home = f'http://askcat.csw.localhost:{web.server_port}/'
(tmp / 'data').mkdir(); (tmp / 'data/config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{ollama.server_port}"\n')
server = subprocess.Popen([str(ROOT / '.venv/bin/python'), '-c', f"import corecat.core as K; K.API_PER_MINUTE = 100_000\nfrom corecat import config as C\nfrom corecat.server import create_app\nimport askcat_server.plugin as a, uvicorn\n"
                           f"uvicorn.run(create_app(C.load({str(tmp / 'data')!r}, port={SERVER}, hub_origins={HUB!r}), apps=[a.app]), host='127.0.0.1', port={SERVER}, log_level='warning')"], cwd=str(tmp),
                          env={**env, 'CORECAT_NO_UPDATES': '1', 'CORECAT_NO_MDNS': '1', 'CORECAT_NO_TAILSCALE': '1', 'CORECAT_NO_DIALOG': '1', 'ASKCAT_LIGHT_MODEL': ''})
try:
    for _ in range(200):
        try: httpx.get(f'{SRV}/api/core/server'); break
        except httpx.HTTPError: time.sleep(.1)
    boss = httpx.Client(base_url=SRV); boss.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}); boss.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD})
    p = sync_playwright().start(); browser = p.chromium.launch(executable_path=str(CHROME))

    def browse(lang='en-US', scheme='light', **more):
        ctx = browser.new_context(locale=lang, color_scheme=scheme, viewport=more.pop('viewport', {'width': 1200, 'height': 780}), **more)
        ctx.add_init_script(f"if (location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
        page = ctx.new_page(); page.on('pageerror', lambda e: check(False, f'no error in the page ({e})')); page.goto(home); page.click('#connect')
        page.wait_for_url(lambda u: u.startswith(f'{HUB}/connect/')); page.wait_for_load_state('load'); page.fill('#server', SRV); page.click('button'); page.wait_for_url(lambda u: u.startswith(SRV), timeout=15_000)
        page.wait_for_selector('#username', state='visible'); page.fill('#username', 'boss'); page.fill('#password', PASSWORD); page.keyboard.press('Enter')
        page.wait_for_url(lambda u: u.startswith(f'{SRV}/connect?')); page.wait_for_selector('#go', state='visible'); page.click('#go'); page.wait_for_url(lambda u: u.startswith(home), timeout=15_000); page.wait_for_selector('#empty'); return page

    shot = lambda page, name: SHOTS and (SHOTS.mkdir(parents=True, exist_ok=True), page.screenshot(path=str(SHOTS / name), animations='disabled'))
    items = lambda: boss.get('/api/askcat/memory').json()['items']
    note = lambda page: page.locator('#turns [data-memory-note]').last
    none = lambda page, sel: expect(page.locator(sel)).to_have_count(0)

    def ask(page, text):
        n = page.locator('#turns [data-answer]').count()
        page.fill('#ask', text); page.keyboard.press('Enter'); expect(page.locator('#turns [data-answer]')).to_have_count(n + 1); page.wait_for_function("() => document.querySelector('#turns') && !document.querySelector('#turns[data-busy]') && !document.querySelector('#stop')"); none(page, '#empty')

    def in_box(page, what): page.wait_for_function("() => document.activeElement?.id === 'ask'", timeout=3000); check(True, f'{what}: the focus is in the message box')

    def settings(page): page.click('#side-settings'); page.wait_for_selector('#settings'); page.click('#settings-tab-chats'); page.wait_for_selector('#memory-settings:not([data-waiting])'); page.locator('#memory-settings').scroll_into_view_if_needed()
    def shut(page, *which):
        for x in which:  # (come to rest first: an Escape in the very moment a dialog comes over another is taken by the one under it, Personal settings' too)
            page.wait_for_function("(sel) => !document.querySelector(sel)?.getAnimations().length", arg=x); page.keyboard.press('Escape'); none(page, x)

    A = browse(); expect(A.locator('#model')).to_have_text('tool-1', timeout=10_000)
    settings(A); A.click('#memory-open'); expect(A.locator('#memory-none')).to_contain_text('Nothing remembered yet'); check(A.locator('#memory-search, #memory-clear').count() == 0, 'none yet: said so, with how to have one'); shut(A, '#memory', '#settings')

    # ---------- asked for: "Memory updated" under the answer, what it is, Undo ----------
    ask(A, 'Remember I grow bonsai trees'); expect(note(A)).to_contain_text('Memory updated'); first = A.evaluate("location.hash.slice(6)")
    first_ = A.locator('[data-memory-first]'); expect(first_).to_contain_text('by itself'); shot(A, 'first.png'); A.click('[data-memory-off]'); A.wait_for_selector('#memory-settings'); expect(A.locator('#memory-auto')).to_be_in_viewport(); check(True, 'the first time ever: a few words on what happened, and the way to turn it off, which opens Settings there'); shut(A, '#settings')
    A.click('[data-memory-see]'); card = A.locator('[data-memory-card]'); expect(card.locator('[data-how=added]')).to_contain_text('grow bonsai trees'); shot(A, 'note.png'); check('Remembered' in card.inner_text(), 'the answer says the memory was updated; pressed, what was remembered')
    A.keyboard.press('Escape'); none(A, '[data-memory-card]'); in_box(A, 'the card shut')
    kept = A.evaluate("window.__askcatKept().then((x) => JSON.stringify(Object.values(x).map((c) => c.memory)))"); check('"how":"added"' in kept and 'bonsai' not in kept, f'kept with the chat by its id, not its words ({kept})')
    ask(A, 'Remember I own a kayak'); expect(A.locator('#turns [data-memory-note]')).to_have_count(2); note(A).locator('button').click(); A.click('[data-memory-undo]'); expect(A.locator('#turns [data-memory-note]')).to_have_count(1); in_box(A, 'Undo, its line gone'); check([m['text'] for m in items()] == ['I grow bonsai trees'], 'Undo: it is gone, and so is the line under the answer')

    note(A).locator('button').first.click(); A.click('[data-memory-all]'); expect(A.locator('#memory')).to_be_visible(); shut(A, '#memory'); in_box(A, 'the list, opened from a card, shut')
    A.fill('#ask', 'half a wo'); A.locator('#ask').press('End'); boss.post('/api/askcat/memory', json={'text': 'Juggles'}).raise_for_status(); A.keyboard.type('rd'); check(A.input_value('#ask') == 'half a word', 'a memory made meanwhile takes nothing from the message box'); A.fill('#ask', ''); boss.delete(f"/api/askcat/memory/{next(m['id'] for m in items() if m['text'] == 'Juggles')}").raise_for_status()

    # ---------- by itself, a moment after the answer; used in the next chat ----------
    A.click('#new-chat'); ask(A, 'I repair old clocks. Which oil is best?'); expect(note(A)).to_contain_text('Memory updated', timeout=15_000); none(A, '[data-memory-first]'); check(any(m['text'] == 'Repair old clocks' and not m['own'] for m in items()), 'by itself after an answer, and said so there too')
    A.click('#new-chat'); ask(A, 'hello'); check('Repair old clocks' in FakeOllama.last['messages'][0]['content'], 'and told to the model in the next chat')

    # ---------- the list ----------
    settings(A); expect(A.locator('#memory-open')).to_contain_text('2'); shot(A, 'settings.png'); A.click('#memory-open'); rows = A.locator('#memory-list [data-memory]'); expect(rows).to_have_count(2); shot(A, 'list.png')
    check('Repair old clocks' in rows.first.inner_text() and 'By itself' in rows.first.inner_text() and 'You asked' in rows.nth(1).inner_text(), 'the list: the newest first, how each came')
    A.fill('#memory-search', 'BONS'); expect(rows).to_have_count(1); A.fill('#memory-search', 'zzz'); expect(A.locator('#memory-none')).to_contain_text('No memory with these words'); A.fill('#memory-search', ''); expect(rows).to_have_count(2); check(True, 'searched')
    rows.nth(1).locator('[data-memory-edit]').click(); box = A.locator('[data-editing-memory] textarea'); expect(box).to_be_focused(); box.fill('Grows bonsai maples'); A.keyboard.press('Enter'); none(A, '[data-editing-memory]'); expect(rows.nth(1)).to_contain_text('Grows bonsai maples'); check(any(m['text'] == 'Grows bonsai maples' for m in items()), 'changed in place, with Enter')
    expect(rows.nth(1).locator('[data-row]')).to_be_focused(); A.keyboard.press('F2'); expect(box).to_be_focused(); box.fill('my password is hunter22'); A.keyboard.press('Enter'); expect(A.get_by_text('are never kept')).to_be_visible(); expect(box).to_be_visible(); A.keyboard.press('Escape'); none(A, '[data-editing-memory]'); check(A.locator('#memory').get_attribute('data-state') == 'open' and any(m['text'] == 'Grows bonsai maples' for m in items()), 'a secret is refused and said why; Escape leaves it as it was, and the list open')
    rows.first.click(button='right'); menu = A.locator('[role=menuitem]'); expect(menu.first).to_be_visible(); check([x.split('\n')[0] for x in menu.all_inner_texts()] == ['Open the chat it’s from', 'Edit', 'Delete'], f'its menu ({menu.all_inner_texts()})'); A.get_by_role('menuitem', name='Delete').click(); expect(rows).to_have_count(1)
    A.get_by_role('button', name='Undo').click(); expect(rows).to_have_count(2); check({m['text'] for m in items()} == {'Repair old clocks', 'Grows bonsai maples'}, 'deleted from its menu, and back by Undo')
    rows.nth(1).locator('[data-row]').focus(); A.keyboard.press('ArrowUp'); expect(rows.first.locator('[data-row]')).to_be_focused(); A.keyboard.press('d'); expect(rows).to_have_count(1); expect(rows.first.locator('[data-row]')).to_be_focused(); check([m['text'] for m in items()] == ['Grows bonsai maples'], 'the arrows go along the rows, D deletes, the next has the focus')
    rows.first.locator('[data-memory-source]').click(); none(A, '#memory'); none(A, '#settings'); A.wait_for_function('(id) => location.hash.slice(6) === id', arg=first); expect(A.locator('#turns')).to_contain_text('grow bonsai trees'); check(True, 'where it came from: that chat opened')

    # ---------- the same in another browser, as it happens; Korean, dark, a phone ----------
    B = browse('ko-KR', 'dark', viewport={'width': 390, 'height': 780}, has_touch=True); B.get_by_role('button', name='메뉴').click(); settings(B); expect(B.locator('#memory-settings')).to_contain_text('스스로 기억하기'); shot(B, 'ko-settings.png'); B.click('#memory-open'); expect(B.locator('#memory-list [data-memory]')).to_have_count(1)
    ask(A, 'Remember I play the oboe'); expect(B.locator('#memory-list [data-memory]')).to_have_count(2); expect(B.locator('#memory-list')).to_contain_text('oboe'); shot(B, 'ko-list.png'); wide = B.evaluate("document.querySelector('#memory').scrollWidth <= document.querySelector('#memory').clientWidth"); check(wide, 'another browser\'s list has it as it is made; nothing sticks out on a phone')

    # ---------- the switches ----------
    settings(A); A.click('#memory-auto'); expect(A.locator('#memory-auto')).to_have_attribute('data-state', 'unchecked'); shut(A, '#settings'); n = FakeOllama.jobs; A.click('#new-chat'); ask(A, 'I carve spoons. Which wood?'); ask(A, 'and which knife?'); check(FakeOllama.jobs == n and 'oboe' in FakeOllama.last['messages'][0]['content'], 'not by itself: no message read; what there is, used')
    settings(A); A.click('#memory-use'); expect(A.locator('#memory-auto')).to_be_disabled(); shut(A, '#settings'); ask(A, 'Remember I own a boat'); check('oboe' not in json.dumps(FakeOllama.last) and len(items()) == 2, 'off: nothing told, nothing kept, what there is stays'); none(A, '#turns [data-memory-note]')
    settings(A); A.click('#memory-use'); expect(A.locator('#memory-auto')).to_be_enabled(); A.click('#memory-auto'); expect(A.locator('#memory-auto')).to_have_attribute('data-state', 'checked'); shut(A, '#settings'); now = boss.get('/api/askcat/memory').json(); check(now['use'] and now['auto'], 'both on again')

    # ---------- a temporary chat ----------
    sw = lambda page: page.locator('#temp-memory, #temp-memory-title'); lit = lambda page, on: expect(sw(page)).to_have_attribute('data-state', 'checked' if on else 'unchecked'); told = lambda word='oboe': word in json.dumps(FakeOllama.last)
    in_temp = lambda: boss.get('/api/askcat/memory').json()['temp']; till = lambda page, ok: [page.wait_for_timeout(50) for _ in range(100) if not ok()] and None
    def temp(page): page.click('#new-chat'); page.wait_for_selector('#empty'); page.click('#temp-chat'); page.wait_for_selector('#temp-line'); none(page, '#temp-memory-title')
    def end(page): page.click('#new-chat'); page.click('#temp-end'); page.wait_for_selector('#empty'); none(page, '#temp-line')
    A.click('#new-chat'); A.wait_for_selector('#empty'); A.wait_for_timeout(700); at = "() => JSON.stringify(document.querySelector('#ask').getBoundingClientRect())"; was = A.evaluate(at)
    A.click('#temp-chat'); lit(A, True); A.wait_for_timeout(400); check(A.evaluate(at) == was, 'made a temporary one: the message box stays where it is'); shot(A, 'temp-on.png')
    said = A.locator('#temp-line').inner_text() + ' ' + A.locator('#temp-memory-how').inner_text(); check('it’s gone with its files' in said and 'nothing said here is newly remembered' in said and 'Keep as a chat' in said and 'what’s already remembered about you is used' in said and 'outside models included' in said, f'before the first question: not saved, nothing remembered of it, how it is kept, and that what is remembered is used ({said!r})')
    n = FakeOllama.jobs; ask(A, 'Which narwhal reed is best?'); check(told(), 'on by itself: what is remembered is used'); lit(A, True); shot(A, 'temp-chat.png')
    # (pressed with the keyboard, and sent at once: the next answer goes by it)
    sw(A).focus(); A.keyboard.press('Space'); ask(A, 'and which narwhal case?'); check(not told(), 'off, by the keyboard: the very next answer does not know it'); lit(A, False)
    sw(A).click(); ask(A, 'and which narwhal stand?'); check(told(), 'on again, by its word: from the next answer'); sw(A).click(); sw(A).click(); sw(A).click(); lit(A, False); ask(A, 'and which narwhal cloth?'); check(not told(), 'pressed three times over: the last one counts'); till(A, lambda: not in_temp()); check(not in_temp(), 'and is what the account has')
    # (how open the eyes are: 1 open, about 0.08 closed)
    shades = lambda page: page.evaluate("() => { const g = document.querySelector('#temp-memory, #temp-memory-title').querySelector('[data-eyes] [data-eye]'); return new DOMMatrix(getComputedStyle(g).transform).d }")
    check(sw(A).get_attribute('aria-pressed') == 'false' and sw(A).locator('[data-eyes]').get_attribute('data-eyes') == 'closed' and shades(A) < 0.1 and 'Press to use them' in sw(A).locator('xpath=..').get_attribute('title'), 'off: the cat\'s eyes are closed, and the tooltip says what pressing does')
    A.mouse.move(0, 0); sw(A).click(); A.wait_for_timeout(90); mid = shades(A); A.wait_for_timeout(600); top = shades(A)
    check(sw(A).get_attribute('aria-pressed') == 'true' and sw(A).locator('[data-eyes]').get_attribute('data-eyes') == 'open' and top > 0.99 and 0.1 < mid < top and 'Press to stop' in sw(A).locator('xpath=..').get_attribute('title'), f'pressed: the cat\'s eyes open, by way of the places between ({mid:.2f}, then {top:.2f})')
    bg = lambda page: page.evaluate("() => getComputedStyle(document.querySelector('#temp-memory, #temp-memory-title')).backgroundColor")
    sw(A).hover(); A.wait_for_timeout(400); over = bg(A); A.mouse.move(0, 0); A.wait_for_timeout(400)
    dark_ = re.fullmatch(r'(?:rgba\(0, 0, 0, |oklab\(0 0 0 / )([\d.]+)\)', over)
    check(bool(dark_) and float(dark_[1]) < 0.05, f'its hover: only a very slight darkening ({over})')
    D = browse('en-US', 'dark'); D.click('#temp-chat'); sw(D).wait_for(); D.wait_for_timeout(300); sw(D).hover(); D.wait_for_timeout(400); over = bg(D); shot(D, 'temp-memory-hover-dark.png')
    dark_ = re.fullmatch(r'(?:rgba\(0, 0, 0, |oklab\(0 0 0 / )([\d.]+)\)', over); check(bool(dark_) and float(dark_[1]) < 0.2, f'…and in dark: a slight darkening too, no light patch ({over})'); D.context.close()
    sw(A).focus(); A.keyboard.press('Enter'); lit(A, False); A.wait_for_timeout(600); check(shades(A) < 0.1, 'by the keyboard: closed again'); ask(A, 'and which narwhal mute?'); check(not told(), 'and the next answer goes by it')
    R = browse(reduced_motion='reduce'); R.click('#temp-chat'); sw(R).wait_for(); R.wait_for_timeout(300); was_ = sw(R).get_attribute('aria-pressed'); sw(R).click(); R.wait_for_function(f"() => document.querySelector('#temp-memory').getAttribute('aria-pressed') !== '{was_}'"); R.wait_for_timeout(40); end_ = shades(R)
    check((end_ > 0.99) if was_ == 'false' else end_ < 0.1, f'less motion asked for: the end state at once ({end_:.2f})'); sw(R).click(); R.wait_for_function(f"() => document.querySelector('#temp-memory').getAttribute('aria-pressed') === '{was_}'"); R.wait_for_timeout(300); R.context.close(); lit(A, False)
    for on in (False, True):
        if on: sw(A).click()
        ask(A, 'Remember I own a narwhal boat'); ask(A, 'I carve narwhal spoons. Which wood?'); sys_ = FakeOllama.last['messages'][0]['content']; A.wait_for_timeout(300)
        check(len(items()) == 2 and FakeOllama.jobs == n and A.locator('#turns [data-memory-note]').count() == 0 and not any(t['function']['name'] in ('remember', 'forget') for t in FakeOllama.last.get('tools') or []), f'the switch {"on" if on else "off"}: none is made, asked to or not')
    end(A); left = sorted({f.name for f in (tmp / 'data').rglob('*') if f.is_file() and not f.is_symlink() and b'narwhal' in f.read_bytes()}); check(left == [], f'nothing of it on the server, the switch on or off ({left})')
    # the choice is there for the next one, in another browser too; off as a whole in Settings: off here, and why
    temp(A); lit(A, True); sw(A).click(); expect(A.locator('#temp-memory-how')).to_contain_text('isn’t used here'); till(A, lambda: not in_temp()); A.click('#temp-chat'); none(A, '#temp-line'); A.click('#temp-chat'); lit(A, False); C = browse('ko-KR', 'dark'); C.click('#temp-chat'); lit(C, False); expect(C.locator('#temp-memory-how')).to_contain_text('쓰지 않아요'); check(True, 'off: kept for the next one, in another browser too')
    sw(A).click(); lit(C, True); C.wait_for_timeout(300); shot(C, 'temp-ko-dark.png'); C.context.close(); check(True, 'pressed in one browser, the other shows it')
    boss.put('/api/askcat/memory', json={'use': False}).raise_for_status(); expect(sw(A)).to_be_disabled(); lit(A, False); expect(A.locator('#temp-memory-how')).to_contain_text('switched off in Settings'); shot(A, 'temp-none.png'); ask(A, 'Which reed?'); check(not told(), 'memory off in Settings: off here, not to be pressed, and it says why'); expect(sw(A)).to_be_disabled(); check('Settings' in sw(A).locator('xpath=..').get_attribute('title') and A.locator('#temp-memory-title-says').inner_text() == A.locator('#temp-memory-title-says').inner_text() and A.get_by_role('button', name='Use my memories').get_attribute('aria-pressed') == 'false', 'its short one by the title too'); end(A)
    temp(A); A.focus('#temp-memory-settings'); A.keyboard.press('Enter'); expect(A.locator('#memory-use')).to_be_in_viewport(); A.click('#memory-use'); shut(A, '#settings'); expect(sw(A)).to_be_enabled(); lit(A, True); check(True, 'the way to Settings from there, by the keyboard; switched on there, on here')
    # kept as a chat: an ordinary one's memory from then on
    ask(A, 'I whittle ducks. Which wood?'); A.click('#temp-chat'); A.get_by_role('menuitem', name='Keep as a chat').click(); A.wait_for_function("() => location.hash.startsWith('#chat/')"); expect(sw(A)).to_have_count(0); check(len(items()) == 2 and FakeOllama.jobs == n, 'kept: what was said before stays unread'); ask(A, 'Remember I sail'); expect(note(A)).to_contain_text('Memory updated'); check(len(items()) == 3, 'and from then on it is an ordinary chat: asked to, it remembers'); boss.delete(f"/api/askcat/memory/{next(m['id'] for m in items() if 'sail' in m['text'])}").raise_for_status()
    # small screens, both languages; what a screen reader is told
    for lang, name, short in (('en-US', 'Use my memories', 'Memory'), ('ko-KR', '메모리 사용', '메모리')):
        for w, h in ((320, 568), (320, 700), (390, 780)):
            S = browse(lang, viewport={'width': w, 'height': h}, has_touch=True, is_mobile=True); S.tap('#temp-chat'); lit(S, True); S.wait_for_timeout(400); box_ = S.get_by_role('button', name=name); expect(box_).to_have_accessible_description(S.locator('#temp-memory-how').inner_text()); expect(box_).to_have_attribute('aria-pressed', 'true')
            fits = lambda: S.evaluate("""() => { const r = (x) => document.querySelector(x).getBoundingClientRect(), line = r('#temp-memory-row'), top = r('header').bottom, box = r('#composer').top, g = document.querySelector('#empty').getBoundingClientRect(); return [document.documentElement.scrollWidth <= innerWidth, line.left >= 0 && line.right <= innerWidth, line.bottom <= box, g.top >= top, Math.round(box - line.bottom)] }"""); now = fits(); check(all(now[:4]), f'{lang} {w}x{h}: its words fit, between the title and the message box ({now})'); shot(S, f'temp-{lang[:2]}-{w}x{h}.png')
            S.set_viewport_size({'width': w, 'height': 330}); S.wait_for_timeout(200); sw(S).scroll_into_view_if_needed(); now = S.evaluate("() => { const e = document.querySelector('#empty'), b = document.querySelector('#composer').getBoundingClientRect().top, l = document.querySelector('#temp-memory').getBoundingClientRect(); return [e.getBoundingClientRect().bottom <= b + 1, l.bottom <= b, document.documentElement.scrollWidth <= innerWidth] }"); check(all(now), f'the keyboard up, little height: none of it under the message box, the switch in reach ({now})'); shot(S, f'temp-low-{lang[:2]}.png'); S.set_viewport_size({'width': w, 'height': h}); S.wait_for_timeout(200)
            boss.put('/api/askcat/memory', json={'use': False}).raise_for_status(); expect(sw(S)).to_be_disabled(); S.wait_for_timeout(350); now = fits(); check(all(now[:4]), f'and those of memory switched off ({now})'); boss.put('/api/askcat/memory', json={'use': True}).raise_for_status(); expect(sw(S)).to_be_enabled()
            sw(S).tap(); lit(S, False); sw(S).tap(); lit(S, True); high = min(sw(S).bounding_box()['height'], sw(S).bounding_box()['width']); S.fill('#ask', 'hello'); S.tap('#send'); S.wait_for_timeout(300); S.locator('#empty').wait_for(state='detached'); expect(S.get_by_role('button', name=name)).to_be_visible(); high = min(high, sw(S).bounding_box()['height'], sw(S).bounding_box()['width'])
            now = S.evaluate("() => { const t = document.querySelector('#temp-title'), l = document.querySelector('#temp-memory-title').parentElement.getBoundingClientRect(), f = document.querySelector('#find-open').getBoundingClientRect(); return [t.scrollWidth <= t.clientWidth, l.right <= f.left, document.documentElement.scrollWidth <= innerWidth] }"); check(all(now) and high >= 44, f'{lang} {w}: pressed by a finger, 44 px at least; begun, the title and the switch are whole beside the buttons ({now}, {high})'); shot(S, f'temp-begun-{lang[:2]}-{w}x{h}.png'); S.context.close()

    # ---------- a chat deleted for good: its memories stay, unless it's said there ----------
    def trash_first(): A.locator(f'[data-chat="{first}"]').first.click(); A.locator(f'[data-chat="{first}"]').first.focus(); A.locator(f'[data-chat="{first}"]').first.click(button='right'); A.get_by_role('menuitem', name='Move to trash').click(); none(A, f'#chat-list [data-chat="{first}"]'); A.click('#trash-row'); A.wait_for_selector('#trash')
    trash_first(); A.locator('#trash [data-purge]').first.click(); expect(A.locator('#confirm')).to_contain_text('2 memories'); shot(A, 'purge.png'); check(A.locator('#purge-memories').get_attribute('data-state') == 'unchecked', 'deleting a chat for good: its memories stay unless it is ticked'); A.click('#confirm-cancel'); none(A, '#confirm'); check(A.locator('#trash [data-trashed]').count() == 1 and len(items()) == 2, 'not yet: both stay')
    A.locator('#trash [data-purge]').first.click(); A.click('#purge-memories'); A.click('#confirm-ok'); none(A, '#trash [data-trashed]'); expect(B.locator('#memory-none')).to_be_visible(); check(items() == [], 'ticked: gone with it, in the other browser too'); shut(A, '#trash')

    # ---------- all deleted; signed out ----------
    for x in ('Knits', 'Skates'): boss.post('/api/askcat/memory', json={'text': x}).raise_for_status()
    settings(A); A.click('#memory-open'); expect(rows).to_have_count(2); A.click('#memory-clear'); expect(A.locator('#confirm')).to_contain_text('Delete all 2 memories?'); A.click('#confirm-ok'); none(A, '#confirm'); expect(A.locator('#memory-none')).to_be_visible(); check(items() == [], 'all deleted, asked once'); shut(A, '#memory', '#settings')
    boss.post('/api/askcat/memory', json={'text': 'Paints tiny boats'}).raise_for_status(); settings(A); A.click('#memory-open'); expect(rows).to_have_count(1); shut(A, '#memory', '#settings')
    A.locator('#btn-account').click(); A.click('#account-disconnect'); A.locator('#confirm').get_by_role('button', name='Disconnect').click(); A.wait_for_selector('#welcome', timeout=15_000)
    left = A.evaluate("(async () => JSON.stringify([window.__askcatMemory(), { ...localStorage }, { ...sessionStorage }, await window.__askcatKept()]))()"); check('tiny boats' not in left and json.loads(left)[0] is None, f'signed out: nothing of it is left in the browser ({left[:200]})')
    browser.close(); p.stop()
finally:
    server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}'); sys.exit(1 if failed else 0)
