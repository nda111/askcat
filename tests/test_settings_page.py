"""Settings in groups (task 56), in Chromium: a wide window's groups down the left (the arrow keys go from one to the next), a phone's list
whose pages slide in (Back and Esc go back to the list); Server opening its own dialog, in four parts; the deep links (a key for a provider
from the model menu, Import chats from the chat list, a device's code) opening the right group with their setting in sight; one short line
per setting, the rest folded under More; the springy scroll at both ends (the wheel, a finger, the keys), and none of that give where the
system asks for less motion. Pictures of every group at 1400 and 390 px, in English and Korean. The model is a fake. Ports 8990-8993.
Run: .venv/bin/python tests/test_settings_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, socket, subprocess, sys, tempfile, threading, time
import httpx
from playwright.sync_api import sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD = 'correct horse'
PANES = ['models', 'chats', 'tools', 'skills', 'programs', 'data']
EN = dict(zip(PANES, ['Models', 'Chats & memory', 'Tools', 'Skills', 'Other programs', 'Data']))
# (each group's settings, by the ids the other tests know them by)
HOLDS = {'models': ['default-model', 'my-keys', 'suited-models'], 'chats': ['new-mode', 'memory-settings', 'personal-row', 'text-size'], 'tools': ['reach', 'mcp-servers'],
         'skills': ['skills-settings'], 'programs': ['agent-tokens', 'harnesses', 'skill-csw'], 'data': ['export-chats', 'import-chats']}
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
class Model(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 32768}})
        self.send_response(200); self.end_headers()
        self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': 'Hello.'}, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

SERVER, HUB_PORT, WEB_PORT, MODEL_PORT = 8990, 8991, 8992, 8993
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
# (how far what's in a ScrollArea is pulled past its end, every frame for a while: the most each way)
SAMPLE = """(sel) => { const el = document.querySelector(sel); window.__pull = { most: 0, least: 0 }; const end = performance.now() + 900
  const look = () => { const m = /(-?[\\d.]+)px$/.exec(el.style.translate || (el.firstElementChild?.style.translate ?? '')); const y = m ? parseFloat(m[1]) : 0
    window.__pull.most = Math.max(window.__pull.most, y); window.__pull.least = Math.min(window.__pull.least, y); if (performance.now() < end) requestAnimationFrame(look) }
  requestAnimationFrame(look) }"""
server = p = None
try:
    server = subprocess.Popen([str(ROOT / '.venv/bin/python'), '-c', SERVE], cwd=str(ROOT), env={**env, 'CORECAT_NO_UPDATES': '1', 'CORECAT_NO_MDNS': '1', 'CORECAT_NO_TAILSCALE': '1', 'CORECAT_NO_DIALOG': '1'})
    for _ in range(300):
        try: httpx.get(f'{SRV}/api/core/server'); break
        except httpx.HTTPError: time.sleep(.1)
    boss = httpx.Client(base_url=SRV)
    boss.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}); boss.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD})
    p = sync_playwright().start(); browser = p.chromium.launch(executable_path=str(CHROME))
    def browse(lang='en-US', size=(1400, 900), touch=False, motion='no-preference', mobile=False):
        ctx = browser.new_context(locale=lang, viewport={'width': size[0], 'height': size[1]}, has_touch=touch, reduced_motion=motion, is_mobile=mobile)
        ctx.add_init_script(f"if (location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
        page = ctx.new_page(); page.set_default_timeout(20_000); page.on('pageerror', lambda e: check(False, f'a page error: {e}')); page.goto(home)
        page.click('#connect'); page.wait_for_url(lambda u: u.startswith(f'{HUB}/connect/')); page.wait_for_load_state('load')
        page.fill('#server', SRV); page.click('button'); page.wait_for_url(lambda u: u.startswith(SRV))
        page.wait_for_selector('#username', state='visible'); page.fill('#username', 'boss'); page.fill('#password', PASSWORD); page.keyboard.press('Enter')
        page.wait_for_url(lambda u: u.startswith(f'{SRV}/connect?')); page.wait_for_selector('#go', state='visible'); page.click('#go'); page.wait_for_url(lambda u: u.startswith(home)); page.wait_for_selector('#ask')
        wait(page, "document.querySelector('#model')?.textContent.trim() === 'm'")
        return page
    def shot(page, name): SHOTS and page.screenshot(path=str(SHOTS / name))
    def open_settings(page):
        if page.viewport_size['width'] < 600: page.locator('button[aria-label=Menu]:visible, button[aria-label=메뉴]:visible').first.click(); page.locator('#side-settings').wait_for(); time.sleep(0.4)
        page.click('#side-settings'); page.locator('#settings').wait_for(); time.sleep(0.4)
    def go(page, pane): page.click(f'#settings-tab-{pane}'); page.locator(f'#pane-{pane}').wait_for(); time.sleep(0.45)
    def pane_scroller(page): return '#settings [role=tabpanel]'  # (its parent's parent is the ScrollArea's [data-scroller])
    def scroller_js(): return "document.querySelector('#settings [role=tabpanel]').closest('[data-scroller]')"

    # ---------- a wide window: the groups down the left ----------
    A = browse()
    open_settings(A)
    tabs = A.locator('#settings [role=tab]')
    check(A.locator('#settings').get_attribute('data-layout') == 'wide' and [tabs.nth(i).get_attribute('data-pane-tab') for i in range(tabs.count())] == PANES, f'six groups down the left, in their order ({tabs.count()})')
    check(A.locator('#settings-tab-models').get_attribute('aria-selected') == 'true' and A.locator('#pane-models').count() == 1, 'Models first, open at once')
    check(A.locator('#open-server').count() == 1 and 'Server' in A.locator('#open-server').inner_text(), 'Server, for an admin, at the foot of the list')
    check(A.locator('#settings footer, #settings [data-slot=dialog-footer]').inner_text().strip() == 'Close', 'the footer has only Close (Personal settings is in Chats & memory now)')
    for pane in PANES:
        go(A, pane)
        here = A.evaluate(f"[...document.querySelectorAll('#pane-{pane} > section, #pane-{pane} > div > section, #pane-{pane} section[id]')].map((e) => e.id)")
        check(all(x in here or A.locator(f'#pane-{pane} #{x}').count() == 1 for x in HOLDS[pane]) and A.locator('[role=tabpanel]').count() == 1, f'{pane}: {", ".join(HOLDS[pane])} ({here})')
        lines = A.evaluate(f"[...document.querySelectorAll('#pane-{pane} section > div:first-child > p')].map((p) => p.textContent.trim())")
        check(all(len(x) <= 90 for x in lines), f'{pane}: one short line per setting, at most 90 letters ({max(map(len, lines), default=0)})')
        shot(A, f'settings-wide-en-{pane}.png')
    # (the arrow keys in the list go from group to group)
    A.focus('#settings-tab-data'); A.keyboard.press('ArrowDown')
    check(A.locator('#settings-tab-models').get_attribute('aria-selected') == 'true' and A.evaluate('document.activeElement.id') == 'settings-tab-models', '↓ at the last group: round to the first')
    A.keyboard.press('ArrowDown'); A.locator('#pane-chats').wait_for()
    check(A.locator('#settings-tab-chats').get_attribute('aria-selected') == 'true', '↓: the next group, opened')
    # (More: what more there is, folded; opened and folded again)
    go(A, 'data')
    more = A.locator('#export-chats-more')
    check(more.get_attribute('aria-expanded') == 'false' and 'AppData' not in A.locator('#export-chats').inner_text(), 'Export: one line; where it goes, under More')
    more.click(); A.locator('#export-chats', has_text='AppData').wait_for()
    check(more.get_attribute('aria-expanded') == 'true' and more.inner_text().strip() == 'Less', 'More opened: the rest, and Less')
    more.click(); A.locator('#export-chats [data-growing]').wait_for(state='detached'); time.sleep(0.2)
    check('AppData' not in A.locator('#export-chats').inner_text(), 'folded again')
    # (Personal settings from Chats & memory; Server settings from the list)
    go(A, 'chats'); A.click('#open-personal'); A.locator('#p-name:not([disabled])').wait_for(); time.sleep(0.3); A.keyboard.press('Escape'); A.locator('#personal').wait_for(state='detached')
    check(A.locator('#settings').count() == 1, 'Personal settings from Chats & memory, and back')
    A.click('#open-server'); A.locator('#server #srv-advanced').wait_for()
    parts = A.evaluate("[...document.querySelectorAll('#server h2[id^=srv-]')].map((h) => h.textContent)")
    check(parts == ['Models', 'Features', 'Accounts', 'Advanced'], f'Server settings in four parts ({parts})')
    check(A.locator('#server #srv-advanced ~ #settings-file-part #edit-settings').count() == 1 and A.locator('#server #ollama-reach, #server #image-server >> text=Only this server').count() == 0, 'the settings file under Advanced; "only this server reaches it" said once')
    time.sleep(0.6); shot(A, 'server-wide-en.png')
    A.keyboard.press('Escape'); A.locator('#server').wait_for(state='detached'); check(A.locator('#settings').count() == 1, 'Esc: back to Settings')

    # ---------- the springy scroll, at both ends ----------
    go(A, 'programs'); A.click('#harnesses-how'); A.locator('[data-lines=token]').wait_for(); time.sleep(0.4)
    room = A.evaluate(f"(() => {{ const el = {scroller_js()}; return el.scrollHeight - el.clientHeight }})()")
    check(room > 50, f'Other programs with its setup open is taller than its page ({room} px)')
    box = A.locator('#pane-programs').bounding_box(); A.mouse.move(box['x'] + box['width'] / 2, box['y'] + 120)
    A.evaluate(f"() => {{ const el = {scroller_js()}; el.dataset.t = '1'; ({SAMPLE})('[data-t]') }}")
    A.mouse.wheel(0, -400); time.sleep(1.0); kick = A.evaluate('window.__pull')
    # (a mouse wheel's turn at the end bounces at once: about 50-60 px here; a firm end's stiffer spring gives about 20)
    check(kick['most'] > 35, f'a turn of the wheel at the top: it bounces, softer than a firm end ({kick})')
    wait(A, f"!({scroller_js()}).style.translate && !({scroller_js()}).firstElementChild.style.translate"); time.sleep(0.3)
    A.evaluate(f"() => ({SAMPLE})('[data-t]')")
    for _ in range(40): A.mouse.wheel(0, -12); time.sleep(0.008)
    time.sleep(1.0); top = A.evaluate('window.__pull')
    check(top['most'] > 62, f'a trackpad pulling at the top: it gives, further than a firm end would (60 px at most) ({top})')
    wait(A, f"!({scroller_js()}).style.translate && !({scroller_js()}).firstElementChild.style.translate")
    check(True, 'and springs back to rest')
    A.click('#pane-programs h3 >> nth=0'); A.keyboard.press('End'); time.sleep(0.8)
    at = A.evaluate(f"(() => {{ const el = {scroller_js()}; return [Math.round(el.scrollTop), el.scrollHeight - el.clientHeight] }})()")
    check(abs(at[0] - at[1]) <= 2, f'End (the focus anywhere in the dialog): to the bottom ({at})')
    A.evaluate(f"() => ({SAMPLE})('[data-t]')"); A.keyboard.press('End'); time.sleep(1.0)
    k = A.evaluate('window.__pull')
    check(k['least'] < -4, f'End again at the bottom: a bounce off it ({k})')
    A.evaluate(f"() => ({SAMPLE})('[data-t]')"); A.mouse.wheel(0, 400); time.sleep(1.0)
    bottom = A.evaluate('window.__pull')
    check(bottom['least'] < -8, f'the wheel at the bottom: it gives the other way ({bottom})')
    A.keyboard.press('Home'); time.sleep(0.8)
    check(A.evaluate(f"({scroller_js()}).scrollTop") <= 1, 'Home: back to the top')
    A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached')

    # ---------- the deep links ----------
    A.click('#import-open'); A.locator('#pane-data #import-chats').wait_for(); time.sleep(1.2)
    check(A.locator('#settings-tab-data').get_attribute('aria-selected') == 'true', 'Import chats (the chat list): Data, opened')
    vis = A.evaluate("(() => { const r = document.querySelector('#import-chats').getBoundingClientRect(), b = document.querySelector('#settings [role=tabpanel]').closest('[data-scroller]').getBoundingClientRect(); return r.top >= b.top - 1 && r.top < b.bottom })()")
    check(vis, 'with Import chats in sight')
    A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached')
    A.click('#model'); A.locator('[role=menu], [role=listbox]').first.wait_for(); A.get_by_text('Anthropic', exact=True).first.click()
    A.locator('#pane-models #add-key').wait_for(); time.sleep(1.0)
    check(A.locator('#settings-tab-models').get_attribute('aria-selected') == 'true' and A.locator('#add-key [role=combobox], #add-key button').first.inner_text().strip().startswith('Anthropic'), 'a provider from the model menu: Models, its key being added')
    A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached')
    robot = httpx.Client(base_url=SRV); d = robot.post('/api/askcat/device', json={'name': 'askcat-cli'}).json()
    A.goto(home + '#device/' + d['user_code'].replace('-', '')); A.wait_for_selector('#ask'); A.locator('#pane-programs #device-asks').wait_for()
    check(A.locator('#settings-tab-programs').get_attribute('aria-selected') == 'true', "a device's code: Other programs, the code asked about")
    A.keyboard.press('Escape'); A.locator('#settings').wait_for(state='detached')

    # ---------- a phone: the list, each page sliding in ----------
    P = browse(size=(390, 844), touch=True)
    open_settings(P)
    check(P.locator('#settings').get_attribute('data-layout') == 'phone' and P.locator('#settings-nav [data-pane-tab]').count() == 7, 'a phone: the groups as a list, Server last')
    shot(P, 'settings-phone-en-list.png')
    for pane in PANES:
        P.click(f'#settings-tab-{pane}'); P.locator(f'#pane-{pane}').wait_for(); time.sleep(0.5)
        check(P.locator('#settings-title').inner_text() == EN[pane] and P.locator('#settings-back').count() == 1, f'{pane}: its page, named, with Back')
        shot(P, f'settings-phone-en-{pane}.png')
        P.click('#settings-back') if pane != 'data' else P.keyboard.press('Escape')
        P.locator('#settings-nav').wait_for(); time.sleep(0.45)
    check(P.locator('#settings').count() == 1, 'Esc on a page: back to the list, Settings still open')
    # (a finger pulling past the top: it gives, and springs back)
    P.click('#settings-tab-programs'); P.locator('#pane-programs').wait_for(); time.sleep(0.5)
    b = P.locator('#pane-programs').bounding_box(); x, y = b['x'] + b['width'] / 2, b['y'] + 60
    cdp = P.context.new_cdp_session(P)
    P.evaluate(f"() => {{ const el = {scroller_js()}; el.dataset.t = '1'; ({SAMPLE})('[data-t]') }}")
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y}]})
    for i in range(1, 13): cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x, 'y': y + i * 15}]}); time.sleep(0.016)
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []}); time.sleep(1.0)
    f = P.evaluate('window.__pull')
    check(f['most'] > 8, f'a finger pulling down at the top: it gives ({f})')
    room = P.evaluate(f"(() => {{ const el = {scroller_js()}; el.scrollTop = el.scrollHeight; return el.scrollHeight - el.clientHeight }})()"); time.sleep(0.3)
    if room > 20:
        P.evaluate(f"() => ({SAMPLE})('[data-t]')")
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y + 300}]})
        for i in range(1, 13): cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x, 'y': y + 300 - i * 15}]}); time.sleep(0.016)
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []}); time.sleep(1.0)
        f = P.evaluate('window.__pull')
        check(f['least'] < -8, f'a finger pushing up at the bottom: it gives the other way ({f})')
    P.keyboard.press('Escape'); P.keyboard.press('Escape'); P.locator('#settings').wait_for(state='detached')

    # ---------- a phone's Back (1.0.0-dev.47, corecat 1.13.0-dev.5): the drawer alone, then Settings and About opened from it ----------
    B = browse(size=(360, 740), touch=True, mobile=True)
    menu = lambda: B.locator('button[aria-label=Menu]:visible').first
    stays = lambda: B.url.startswith(home) and B.locator('#ask').count() == 1
    menu().tap(); B.locator('[data-drawer]').wait_for(); time.sleep(0.4)
    B.go_back(); time.sleep(1.0)
    check(B.locator('[data-drawer]').count() == 0 and stays(), f'a phone, the drawer alone: Back closes it, the page stays ({B.url})')
    for row, sel in (('#side-settings', '#settings'), ('#side-about', '#about')):
        menu().tap(); B.locator(row).wait_for(); time.sleep(0.4)
        B.tap(row); B.locator(f'{sel}[data-state=open]').wait_for(); time.sleep(0.6)
        check(B.locator('[data-drawer]').count() == 0 and B.evaluate(f"!!document.activeElement?.closest('{sel}')"), f'{sel} opened from the drawer: the drawer closes, the dialog has the focus')
        B.go_back(); time.sleep(1.0)
        check(B.locator(sel).count() == 0 and stays(), f'{sel} opened from the drawer: Back closes it, the page stays ({B.url})')
    B.context.close()

    # ---------- less motion, where the system asks for it ----------
    R = browse(motion='reduce')
    open_settings(R); go(R, 'programs'); R.click('#harnesses-how'); time.sleep(0.5)
    box = R.locator('#pane-programs').bounding_box(); R.mouse.move(box['x'] + box['width'] / 2, box['y'] + 120)
    R.evaluate(f"() => {{ const el = {scroller_js()}; el.dataset.t = '1'; ({SAMPLE})('[data-t]') }}"); R.mouse.wheel(0, -400); time.sleep(1.0)
    still = R.evaluate('window.__pull')
    check(still['most'] == 0 and still['least'] == 0, f'less motion: no give at the ends ({still})')
    R.click('#settings-tab-data'); time.sleep(0.05)
    check(R.locator('#pane-data').count() == 1 and R.evaluate("getComputedStyle(document.querySelector('#pane-data').closest('[data-scroller]').parentElement.parentElement).transform") in ('none', 'matrix(1, 0, 0, 1, 0, 0)'),
          'less motion: the next group is there without sliding')
    R.context.close()

    # ---------- Korean, and the pictures ----------
    K = browse(lang='ko-KR')
    open_settings(K)
    names = [K.locator(f'#settings-tab-{x}').inner_text() for x in PANES]
    check(names == ['모델', '채팅과 메모리', '도구', '스킬', '다른 프로그램', '데이터'], f'the groups in Korean ({names})')
    for pane in PANES: go(K, pane); shot(K, f'settings-wide-ko-{pane}.png')
    K.click('#open-server'); K.locator('#server #srv-advanced').wait_for(); time.sleep(0.4); shot(K, 'server-wide-ko.png')
    KP = browse(lang='ko-KR', size=(390, 844), touch=True)
    open_settings(KP); shot(KP, 'settings-phone-ko-list.png')
    for pane in PANES:
        KP.click(f'#settings-tab-{pane}'); KP.locator(f'#pane-{pane}').wait_for(); time.sleep(0.5); shot(KP, f'settings-phone-ko-{pane}.png')
        KP.click('#settings-back'); KP.locator('#settings-nav').wait_for(); time.sleep(0.45)
    P2 = browse(size=(390, 844), touch=True)
    open_settings(P2); P2.click('#open-server'); P2.locator('#server #srv-models').wait_for(); time.sleep(0.5); shot(P2, 'server-phone-en.png')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait()
print(f'\n{len(failed)} failed' if failed else '\nall passed')
sys.exit(1 if failed else 0)
