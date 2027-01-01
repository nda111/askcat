"""The handwritten "Beta" by askcat's name, and the line that askcat can be wrong, in Chromium: the mark is at the name's top right in the
side (light and dark, English and Korean), in a phone's drawer at 360px and on the privacy page; the name's box is the same with it as
without it; it's read out as "askcat Beta"; its colour stands out from what's behind it (3:1 and over); nothing scrolls sideways at 360px
and the mark lies over none of the controls beside it. The new chat's screen says askcat can make mistakes, under where the chats are kept,
and About has it as "Caution"; English and Korean. Set up as tests/test_summary_page.py. Ports 8976 to 8979.
Run: uv run python tests/test_beta_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, subprocess, sys, tempfile, threading, time
import httpx
from playwright.sync_api import sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD = 'correct horse'
SERVER, HUB_PORT, MODEL_PORT, WEB_PORT = 8976, 8977, 8978, 8979
CAUTION = {'en': 'askcat can make mistakes, and what it writes may not be true.', 'ko': 'askcat은 실수할 수 있고, askcat의 출력물은 사실이 아닐 수 있습니다.'}
KEPT = {'en': 'Your chats are kept on your server, the same in all your browsers.', 'ko': '채팅은 서버에 저장되어 모든 브라우저에서 같아요.'}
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
        if self.path == '/api/show': return self._json({'capabilities': ['completion'], 'model_info': {'x.context_length': 4096}})
        self.send_response(200); self.end_headers()
        self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': 'Fine.'}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())

# (the name's box, then again with the mark and its hidden word taken out; the mark's box; whether it's drawn; its colour and what's
# behind it, as sRGB through a canvas (whatever the page writes them in); what's beside it, and whether the page scrolls sideways)
MEASURE = '''(where) => {
  const head = document.querySelector(where), name = head.querySelector('[data-wordmark]'), beta = name.querySelector('[data-beta]'), box = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height] }
  const rgb = (c) => { const x = document.createElement('canvas').getContext('2d'); x.fillStyle = c; x.fillRect(0, 0, 1, 1); return [...x.getImageData(0, 0, 1, 1).data].slice(0, 3) }
  let bg = 'rgba(0, 0, 0, 0)'; for (let e = name; e && /rgba\\(0, 0, 0, 0\\)|transparent/.test(bg); e = e.parentElement) bg = getComputedStyle(e).backgroundColor
  if (/rgba\\(0, 0, 0, 0\\)|transparent/.test(bg)) bg = getComputedStyle(document.body).backgroundColor
  const s = getComputedStyle(beta), colour = beta.tagName === 'svg' ? s.color : s.backgroundColor
  const with_ = box(name), mark = box(beta), parent = box(head), line = getComputedStyle(name).lineHeight
  const near = [...head.parentElement.querySelectorAll('button, input, select, a')].filter((e) => !e.contains(beta) && e.getClientRects().length).map(box)
  const hidden = [...name.querySelectorAll('[data-beta], .sr-only')]; hidden.forEach((e) => e.style.display = 'none')
  const without = box(name); hidden.forEach((e) => e.style.display = '')
  return { with_, without, mark, parent, line, near, colour: rgb(colour), bg: rgb(bg), shown: s.display !== 'none' && s.visibility !== 'hidden' && +s.opacity > 0 && mark[2] > 4 && mark[3] > 4,
           wide: document.scrollingElement.scrollWidth - innerWidth, said: name.textContent }
}'''
def luminance(c):
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (f(x / 255) for x in c); return 0.2126 * r + 0.7152 * g + 0.0722 * b
def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)), reverse=True); return (x + 0.05) / (y + 0.05)
def overlaps(a, b): return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]

def look(page, where, what, phone=False):
    m = page.evaluate(MEASURE, where)
    check(m['shown'], f'{what}: the Beta is drawn ({m["mark"]})')
    check(m['with_'] == m['without'], f"{what}: the name's box is the same with it as without ({m['with_']} / {m['without']})")
    x, y, w, h = m['with_']; bx, by, bw, bh = m['mark']
    check(bx >= x + w - 2 and by < y + h / 2 and by + bh > y - 8, f"{what}: at the name's top right ({m['mark']} by {m['with_']})")
    check(m['said'] == 'askcat Beta', f'{what}: read as "askcat Beta" ({m["said"]!r})')
    k = contrast(m['colour'], m['bg']); check(k >= 3, f'{what}: its colour against what is behind it, {k:.2f}:1 ({m["colour"]} on {m["bg"]})')
    check(not any(overlaps(m['mark'], n) for n in m['near']), f'{what}: over none of the controls beside it')
    if phone: check(m['wide'] <= 0 and bx + bw <= m['parent'][0] + m['parent'][2], f'{what}: no sideways scroll, inside its head ({m["wide"]})')
    return m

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
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{MODEL_PORT}"\ncontext = 4096\nimage_url = ""\nsearch_url = "http://127.0.0.1:9"\n')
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
        page.wait_for_timeout(700)  # (every fade over)
        return page
    def shot(page, name, **kw): SHOTS and page.screenshot(path=str(SHOTS / name), **kw)
    def head_shot(page, name): SHOTS and page.locator('[data-side-head]').screenshot(path=str(SHOTS / name))

    for lang, scheme in (('en', 'light'), ('en', 'dark'), ('ko', 'light'), ('ko', 'dark')):
        P = browse('ko-KR' if lang == 'ko' else 'en-US', scheme); what = f'{lang}, {scheme}'
        look(P, '[data-side-head]', f'the side, {what}')
        check(P.locator('[data-side-head]').aria_snapshot().count('askcat Beta') == 1, f'the side, {what}: "askcat Beta" to a screen reader')
        kept, caution = P.locator('#empty').inner_text(), P.locator('#caution')
        check(caution.inner_text() == CAUTION[lang] and kept.index(KEPT[lang]) < kept.index(CAUTION[lang]), f'the new chat, {what}: "{CAUTION[lang]}", under where the chats are kept')
        k, kc = P.evaluate("() => { const a = getComputedStyle(document.querySelector('#caution')), b = getComputedStyle(document.querySelector('#empty .text-muted-foreground')); return [a.color === b.color && a.fontSize === b.fontSize, a.color] }")
        check(k, f'the new chat, {what}: in the same muted words as the line above ({kc})')
        shot(P, f'app-{lang}-{scheme}.png'); head_shot(P, f'side-head-{lang}-{scheme}.png')
        P.click('#side-about'); P.locator('#about').wait_for(); P.wait_for_timeout(400)
        rows = P.locator('#about dl > div'); last = rows.last.inner_text()
        check(rows.count() >= 5 and last.splitlines()[0] == ('주의' if lang == 'ko' else 'Caution') and CAUTION[lang] in last, f'About, {what}: "Caution" with the sentence, at the end ({last!r})')
        shot(P, f'about-{lang}-{scheme}.png')
        P.keyboard.press('Escape'); P.locator('#about').wait_for(state='detached')
        if lang == 'en':
            P.goto(home + 'privacy.html'); P.locator('[data-wordmark]').wait_for(); P.wait_for_timeout(500)
            look(P, '.doc-head', f'the privacy page, {scheme}')
            check(P.get_by_role('link', name='askcat Beta', exact=True).count() == 1, 'the privacy page: its link read as "askcat Beta"')
            shot(P, f'privacy-en-{scheme}.png', clip={'x': 0, 'y': 0, 'width': 1200, 'height': 260})
        P.context.close()

    for scheme in ('light', 'dark'):
        T = browse('en-US', scheme, (360, 740))
        check(T.evaluate('document.scrollingElement.scrollWidth - innerWidth') <= 0, f'a phone, {scheme}: no sideways scroll')
        check(T.locator('#caution').is_visible(), f'a phone, {scheme}: the caution line shown')
        shot(T, f'phone-{scheme}.png')
        T.get_by_role('button', name='Menu').first.click(); T.locator('[data-side-head]').wait_for(state='visible'); T.wait_for_timeout(600)
        look(T, '[data-side-head]', f'a phone, its drawer, {scheme}', phone=True); shot(T, f'phone-drawer-{scheme}.png')
        if scheme == 'light':
            T.goto(home + 'privacy.html'); T.locator('[data-wordmark]').wait_for(); T.wait_for_timeout(500)
            look(T, '.doc-head', 'the privacy page, a phone', phone=True); shot(T, 'privacy-phone.png', clip={'x': 0, 'y': 0, 'width': 360, 'height': 300})
        T.context.close()
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
