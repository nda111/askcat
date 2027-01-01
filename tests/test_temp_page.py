"""A temporary chat's empty screen (task 55, G), in Chromium: what it is, the caution line under it, then the switch for what's remembered and what it
does, in that order, none over another, at 1400 and 390 px wide, English and Korean, memory used or not. The model is a fake.
Set up as tests/test_web_fixes_page.py.
Run: uv run python tests/test_temp_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, io, json, os, pathlib, socket, subprocess, sys, tempfile, threading, time, zipfile
import httpx
from playwright.sync_api import sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD = 'correct horse'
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
            for i in range(70):
                line({'role': 'assistant', 'content': f'Line {i} of a long answer, with enough words to fill the row.\n\n'}); time.sleep(0.1)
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
    def browse(lang='en-US', scheme='light', size=(1400, 860)):
        ctx = browser.new_context(locale=lang, color_scheme=scheme, viewport={'width': size[0], 'height': size[1]}, accept_downloads=True)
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

    BOXES = """() => { const r = (x) => { const e = document.querySelector(x); return e && e.getBoundingClientRect() }, ids = ['#greeting', '#temp-line', '#caution', '#temp-memory', '#temp-memory-how'], all = ids.map(r)
      if (all.some((x) => !x || !x.height)) return { missing: ids.filter((_, i) => !all[i] || !all[i].height) }
      const meets = []
      for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) { const a = all[i], b = all[j]; if (a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5) meets.push(ids[i] + ' ' + ids[j]) }
      const order = all.every((x, i) => i === 0 || x.top >= all[i - 1].bottom - 0.5), box = r('#composer'), head = r('header')
      return { meets, order, fits: all.every((x) => x.left >= 0 && x.right <= innerWidth && x.top >= head.bottom - 0.5 && x.bottom <= box.top + 0.5), wide: document.documentElement.scrollWidth <= innerWidth } }"""
    WORDS = {'en': ('This is a temporary chat. When you leave it or reload the page, it’s gone with its files, and nothing said here is newly remembered. To keep it, choose “Keep as a chat” from the button at the top right.',
                    'Still, what’s already remembered about you is used in answers here. The model you ask is told it too (outside models included).', 'Even what’s already remembered about you isn’t used here.'),
             'ko': ('임시 채팅이에요. 나가거나 새로고침하면 파일과 함께 사라지고, 여기서 한 말은 새로 기억하지 않아요. 남기려면 오른쪽 위 버튼에서 “일반 채팅으로 전환”을 고르세요.',
                    '다만 이미 기억한 내용은 여기서도 답에 써요. 묻는 모델에게도 알려 줘요(외부 모델 포함).', '이미 기억한 내용도 여기서는 쓰지 않아요.')}
    for lang in ('en', 'ko'):
        for w, h in ((1400, 860), (390, 844)):
            P = browse('ko-KR' if lang == 'ko' else 'en-US', 'dark' if lang == 'ko' else 'light', (w, h))
            P.click('#temp-chat'); P.locator('#temp-memory-how [data-how]').wait_for(); P.wait_for_timeout(900)
            for on in (True, False):
                if not on: P.click('#temp-memory'); P.locator('#temp-memory-how [data-how=tempMemoryOff]').wait_for(); P.wait_for_timeout(900)
                got = P.evaluate(BOXES)
                check(not got.get('missing') and not got['meets'] and got['order'] and got['fits'] and got['wide'], f'{lang} {w}px, memory {"on" if on else "off"}: none over another, in order, between the head and the message box ({got})')
                line, how = P.locator('#temp-line').inner_text(), P.locator('#temp-memory-how').inner_text()
                check(line == WORDS[lang][0] and how == WORDS[lang][1 if on else 2], f'{lang} {w}px: the words ({line!r}, {how!r})')
                shot(P, f'temp-{lang}-{w}-{"on" if on else "off"}.png')
            P.click('#temp-memory'); P.wait_for_timeout(300)
            P.click('#temp-chat'); P.locator('#temp-line').wait_for(state='detached'); P.wait_for_timeout(600)
            check(P.locator('#caution').count() == 1 and P.locator('#temp-memory').count() == 0 and P.locator('#empty').inner_text().index(P.locator('#caution').inner_text()) > 0, f'{lang} {w}px: back to an ordinary new chat, the caution line kept')
            P.context.close()
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
