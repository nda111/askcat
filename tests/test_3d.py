"""3D charts in Chromium (show_3d; figure/plotly.ts in the figure's frame): drawn in the answer from a formula and from traces, turned by a drag, zoomed by Ctrl and the wheel (the wheel alone scrolls the chat),
set back by its button; light and dark; saved as PNG and its data as JSON; enlarged; its code; and a browser with no WebGL, which is told so in the figure's place. The model is a fake that calls the tool.
WebGL is SwiftShader's (the computer's GPU isn't used). Set up as test_workspace_page.py.
Run: uv run python tests/test_3d.py [folder for pictures]"""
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

# a picture of 120 by 80, drawn with Python's own library alone
DRAW = '''import struct, zlib
row = lambda y: b"\\0" + b"".join(bytes((100, 149, 237)) if (x // 12 + y // 12) % 2 else b"\\xff\\xff\\xff" for x in range(120))
part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
open("chart.png", "wb").write(b"\\x89PNG\\r\\n\\x1a\\n" + part(b"IHDR", struct.pack(">IIBBBBB", 120, 80, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(b"".join(map(row, range(80))))) + part(b"IEND", b""))
open("numbers.csv", "w").write("a,b\\n1,2\\n")
print("drawn")
'''
PLANS = {
    'surface please': [('show_3d', {'formula': 'sin(x)*cos(y)', 'x_from': '-pi', 'x_to': 'pi', 'y_from': '-pi', 'y_to': 'pi', 'z_name': 'height', 'alt': 'A wavy surface'})],
    'points please': [('show_3d', {'traces': [{'type': 'scatter3d', 'mode': 'markers', 'x': [1, 2, 3, 4], 'y': [4, 3, 2, 1], 'z': [1, 4, 9, 16], 'name': 'squares'}, {'type': 'mesh3d', 'x': [0, 1, 0, 0], 'y': [0, 0, 1, 0], 'z': [0, 0, 0, 1], 'i': [0, 0, 0, 1], 'j': [1, 1, 2, 2], 'k': [2, 3, 3, 3], 'name': 'a solid', 'opacity': 0.6}], 'alt': 'Points and a solid'})],
    'once more': [('write_file', {'path': 'draw.py', 'content': DRAW + '# again\n'}), ('run', {'command': 'python draw.py; echo x > extra.txt'})],
    'chart': [('write_file', {'path': 'draw.py', 'content': DRAW}), ('run', {'command': 'echo starting; sleep 1.2; python draw.py'})],
    'fail': [('run', {'command': 'python -c "raise ValueError(5)"'})],
    'install': [('install_packages', {'packages': 'pip install numpi idna==3.10'})],
    'edit': [('edit_file', {'path': 'numbers.csv', 'old': '1,2', 'new': '3,4'})],
}
class Model(http.server.BaseHTTPRequestHandler):
    last = {}
    seen = []
    tooled = {}
    def log_message(self, *a): pass
    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self._json({'version': '1', 'models': [{'name': 'm', 'size': 1}], 'data': [{'id': 'm'}]})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show': return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 32768}})
        asked = next((m['content'] for m in reversed(b['messages']) if m['role'] == 'user'), ''); last = max((i for i, m in enumerate(b['messages']) if m['role'] == 'user'), default=0); n = sum(m['role'] == 'tool' for m in b['messages'][last:])  # (of this question: an earlier run's picture is told as a call too)
        plan = next((v for k, v in PLANS.items() if k in asked), []) if b.get('tools') else []
        if 'title' not in asked: Model.last = b
        Model.seen.append(asked)
        if b.get('tools'): Model.tooled = b
        self.send_response(200); self.end_headers()
        m = {'role': 'assistant', 'content': '' if n < len(plan) else 'All done: see **the files**.', **({'tool_calls': [{'function': {'name': plan[n][0], 'arguments': plan[n][1]}}]} if n < len(plan) else {})}
        self.wfile.write((json.dumps({'message': m, 'done': False}) + '\n' + json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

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
# (a file there: as if AppArmor refused the sandbox)
SERVE = f"""
import os
from corecat import config as C
from corecat.server import create_app
import askcat_server.plugin as askcat
from askcat_server import sandbox
import uvicorn
import corecat.core as K
K.API_PER_MINUTE = 100_000
look = sandbox.Box._look
# (PyPI isn't asked here: what it would say, and an install that does nothing)
sandbox.Box.resolve = lambda self, names, *a: ([x if '==' in x else x + '==1.0' for x in names] + ['helper==2.0'], '')
sandbox.Box.install = lambda self, names, *a: sandbox.Out(code=0, text='Installed 3 packages\\n + helper==2.0')
sandbox.Box._look = lambda self: {{'ok': False, 'why': 'apparmor', 'say': 'bwrap: setting up uid map: Permission denied', 'fix': 'sudo apparmor_parser -r /etc/apparmor.d/bwrap'}} if os.path.exists({data + '/refused'!r}) else look(self)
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
    p = sync_playwright().start(); browser = p.chromium.launch(executable_path=str(CHROME), args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
    def browse(lang='en-US', scheme='light', size=(1200, 820), touch=False):
        ctx = browser.new_context(locale=lang, color_scheme=scheme, viewport={'width': size[0], 'height': size[1]}, has_touch=touch, accept_downloads=True)
        ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
        ctx.add_init_script(f"if (top === self && location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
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

    def inner(page, n=-1):
        """The figure's own document (the frame inside askcat's frame)"""
        fr = [f for f in page.frames if f.parent_frame and f.parent_frame.parent_frame]; return fr[n]
    eye = lambda page, n=-1: inner(page, n).evaluate("(() => { const e = document.getElementById('chart')._fullLayout.scene._scene.getCamera().eye; return [e.x, e.y, e.z] })()")
    drawn = lambda page, n=1: wait(page, f"document.querySelectorAll('[data-figure-kind=\"plotly-3d\"][data-figure-state=drawn]').length >= {n}", 40)
    A = browse()
    ask(A, 'a surface please'); done(A); drawn(A)
    fig = A.locator('[data-figure-kind="plotly-3d"]').last; box = fig.locator('[data-figure-frame]').bounding_box()
    info = inner(A).evaluate("(() => { const g = document.getElementById('chart'); return { traces: g.data.map((t) => t.type), canvas: document.querySelectorAll('canvas').length, z: g.data[0].z.length, bg: g._fullLayout.paper_bgcolor, title: g._fullLayout.scene.zaxis.title.text } })()")
    check(info['traces'] == ['surface'] and info['canvas'] >= 1 and info['z'] == 41 and info['bg'] == '#ffffff' and info['title'] == 'height', f'a formula: a surface drawn in WebGL, its names, on the light ground ({info})')
    check(fig.locator('figcaption').inner_text() == 'A wavy surface' and box['height'] >= 370, f"its caption, and its room ({box['height']})")
    pixels = inner(A).evaluate("(async () => { const b = await window.__askcat.made.png(), im = await createImageBitmap(b), x = document.createElement('canvas'); x.width = im.width; x.height = im.height; const k = x.getContext('2d'); k.drawImage(im, 0, 0); const d = k.getImageData(0, 0, x.width, x.height).data; let n = 0; for (let i = 0; i < d.length; i += 4 * 97) if (d[i + 3] && (d[i] < 200 || d[i + 1] < 200)) n++; return n })()")
    check(pixels > 50, f'something drawn on it ({pixels})'); shot(A, '3d-light.png')
    was = eye(A); A.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2); A.mouse.down(); A.mouse.move(box['x'] + box['width'] / 2 + 120, box['y'] + box['height'] / 2 + 30, steps=8); A.mouse.up(); A.wait_for_timeout(200); now = eye(A)
    check(now != was and abs(sum(v * v for v in now) - sum(v * v for v in was)) < 0.05, f'turned by a drag, not nearer or farther ({was} to {now})')
    A.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2); A.keyboard.down('Control'); A.mouse.wheel(0, 300); A.keyboard.up('Control'); A.wait_for_timeout(300); far = eye(A)
    check(sum(v * v for v in far) > sum(v * v for v in now) * 1.1, f'Ctrl and the wheel: farther ({far})')
    A.mouse.wheel(0, 200); A.wait_for_timeout(300); check(eye(A) == far, 'the wheel alone: the chart stays as it is (the chat is scrolled)')
    A.mouse.move(box['x'] + box['width'] / 2, box['y'] + 30); A.wait_for_timeout(200)
    inner(A).locator('.modebar-btn[data-attr="scene.camera"][data-val="reset"], .modebar-btn[data-title*="Reset"]').first.click(force=True); A.wait_for_timeout(300)
    back = eye(A); check(all(abs(a - b) < 0.01 for a, b in zip(back, [1.5, 1.5, 1.1])), f'set back by its button ({back})')
    check(inner(A).evaluate("getComputedStyle(document.getElementById('chart')).touchAction") == 'none', 'a finger on it turns it, and leaves the chat be')
    # saved: a PNG, its data; enlarged; its code
    fig.hover(); fig.locator('[data-figure-menu]').click()
    with A.expect_download() as d: A.get_by_role('menuitem', name='Download as PNG').click()
    png = pathlib.Path(d.value.path()).read_bytes(); check(png[:8] == b'\x89PNG\r\n\x1a\n' and len(png) > 20_000, f'as a PNG ({len(png)} bytes)')
    fig.hover(); fig.locator('[data-figure-menu]').click(); check(A.get_by_role('menuitem', name='Download as SVG').count() == 0, 'no SVG of a 3D chart')
    with A.expect_download() as d: A.get_by_role('menuitem', name='Download as JSON').click()
    spec = json.loads(pathlib.Path(d.value.path()).read_text()); check(spec['data'][0]['type'] == 'surface' and spec['formula']['formula'] == 'sin(x)*cos(y)', 'its data as JSON')
    fig.locator('[data-figure-code]').click(); check('"surface"' in fig.locator('[data-figure-source]').inner_text(), 'its code, to read'); fig.locator('[data-figure-code]').click()
    fig.locator('[data-figure-enlarge]').click(); wait(A, "document.querySelector('[data-figure-big] [data-figure-state=drawn]')", 40); big = A.locator('[data-figure-big] [data-figure-frame]').bounding_box()
    check(big['height'] > 500, f"enlarged ({big['height']})"); shot(A, '3d-big.png'); A.keyboard.press('Escape'); A.locator('[data-figure-big]').wait_for(state='detached')
    # traces: points and a solid, with a legend
    ask(A, 'points please'); done(A); drawn(A, 2)
    info = inner(A).evaluate("(() => { const g = document.getElementById('chart'); return { traces: g.data.map((t) => t.type), legend: g._fullLayout.showlegend } })()")
    check(info == {'traces': ['scatter3d', 'mesh3d'], 'legend': True}, f'traces: points and a solid, named ({info})'); shot(A, '3d-points.png')
    # told again: the next question's history has the call, by its formula
    ask(A, 'and now?'); done(A); calls = [c['function'] for m in Model.tooled['messages'] for c in m.get('tool_calls') or []]
    check(any(c['name'] == 'show_3d' and 'sin(x)*cos(y)' in json.dumps(c['arguments']) for c in calls), f'told again as the call that made it ({json.dumps(Model.tooled.get("messages"))[:600]})')
    # dark, Korean
    K = browse('ko-KR', 'dark'); K.locator('[data-chat]').first.click(); drawn(K, 1)
    bg = inner(K, 0).evaluate("document.getElementById('chart')._fullLayout.paper_bgcolor"); check(bg == '#262522', f'dark: on the dark ground ({bg})'); shot(K, '3d-dark.png')
    # a phone: a finger turns it, and the chat stays where it was
    T = browse('en-US', 'light', (1200, 820), True); T.locator('[data-chat]').first.click(); T.set_viewport_size({'width': 390, 'height': 844}); drawn(T, 1)
    tf = T.locator('[data-figure-kind="plotly-3d"]').first; tf.scroll_into_view_if_needed(); T.wait_for_timeout(600); tb = tf.locator('[data-figure-frame]').bounding_box(); T.wait_for_function('(b) => { const r = document.querySelector("[data-figure-kind=plotly-3d] [data-figure-frame]").getBoundingClientRect(); return Math.abs(r.y - b) < 1 }', arg=tb['y']); cdp = T.context.new_cdp_session(T)
    tn = [i for i, f in enumerate([f for f in T.frames if f.parent_frame and f.parent_frame.parent_frame]) if f.evaluate("!!document.getElementById('chart')?._fullLayout?.scene?.camera && document.getElementById('chart').data[0].type === 'surface'")][0]
    was = eye(T, tn); x0, y0 = tb['x'] + tb['width'] / 2, tb['y'] + tb['height'] / 2
    top = T.evaluate("[...document.querySelectorAll('*')].filter((e) => e.scrollHeight > e.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(e).overflowY)).map((e) => e.scrollTop)")
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x0, 'y': y0}]})
    for k in range(1, 11): cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x0 + 9 * k, 'y': y0 + 6 * k}]}); T.wait_for_timeout(16)
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []}); T.wait_for_timeout(300); now = eye(T, tn)
    check(now != was, f'a phone: turned by a finger ({was} to {now})')
    check(T.evaluate("[...document.querySelectorAll('*')].filter((e) => e.scrollHeight > e.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(e).overflowY)).map((e) => e.scrollTop)") == top, 'and the chat is not scrolled by it')
    check(T.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'nothing wider than the phone'); shot(T, '3d-phone.png'); T.context.close()
    # ---------- a browser with no WebGL: said so where it would be, its data still there ----------
    flat = p.chromium.launch(executable_path=str(CHROME), args=['--disable-3d-apis', '--disable-gpu'])
    for lang, says in (('en-US', 'can’t draw in 3D'), ('ko-KR', '3D를 그릴 수 없어요')):
        ctx = flat.new_context(locale=lang, viewport={'width': 1200, 'height': 820}); ctx.add_init_script(f"if (top === self && location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
        N = ctx.new_page(); N.on('pageerror', lambda e: check(False, f'a page error: {e}')); N.goto(home); N.click('#connect'); N.wait_for_url(lambda u: u.startswith(f'{HUB}/connect/')); N.wait_for_load_state('load'); N.fill('#server', SRV); N.click('button'); N.wait_for_url(lambda u: u.startswith(SRV))
        N.wait_for_selector('#username', state='visible'); N.fill('#username', 'boss'); N.fill('#password', PASSWORD); N.keyboard.press('Enter'); N.wait_for_url(lambda u: u.startswith(f'{SRV}/connect?')); N.wait_for_selector('#go', state='visible'); N.click('#go'); N.wait_for_url(lambda u: u.startswith(home)); N.wait_for_selector('#ask')
        asked = len(Model.seen); N.locator('[data-chat]').first.click(); wait(N, "document.querySelector('[data-figure-kind=\"plotly-3d\"][data-figure-state=failed]')", 40)
        f = N.locator('[data-figure-kind="plotly-3d"][data-figure-state=failed]').first; check(says in f.locator('[data-figure-why]').inner_text() and f.locator('[data-figure-code]').count() == 1, f'{lang}: no WebGL, said in its place, its data still there')
        N.wait_for_timeout(1500); check(len(Model.seen) == asked, 'and not given back to the model to mend'); shot(N, f'3d-no-webgl-{lang[:2]}.png'); ctx.close()
    flat.close()
    browser.close(); p.stop(); p = None
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
