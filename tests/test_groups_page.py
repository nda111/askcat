"""Several servers of a model, in Chromium: Server settings' other servers (another computer's Ollama, added, its kind), a model on two of them offered to be used
together, the group with each member's state; the group in the model menu, a chat answered through it and the server that answered in the answer's Info; one
gone, left out, said till when and why; a person's own group in Settings; several GPUs in Running code; Korean. The Ollamas are made-up ones on real ports
(fake_ollama.py), the GPUs made up too: no model, no real GPU. Set up as tests/test_import_page.py.
Run: uv run python tests/test_groups_page.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, socket, subprocess, sys, tempfile, threading, time
import httpx
from playwright.sync_api import sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tests'))
from fake_ollama import Fake, free_port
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
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

A, B = Fake('alpha'), Fake('beta')
SERVER = free_port(A.port + 1); HUB_PORT = free_port(SERVER + 1)
SRV, HUB = f'http://127.0.0.1:{SERVER}', f'http://hub.csw.localhost:{HUB_PORT}'
env = {**os.environ, 'PATH': f"{ROOT / '.venv/bin'}:{os.environ['PATH']}"}
def serve(handler, port=0):
    s = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s
hub_out = pathlib.Path(tempfile.mkdtemp(prefix='askcat-hub-'))
build = None if os.environ.get('ASKCAT_DIST') else subprocess.Popen(['npm', 'run', 'build:test', '-w', '@askcat/web'], cwd=ROOT, stdout=subprocess.DEVNULL, env=env)
subprocess.run(['node', 'node_modules/@corecat/client/test-hub/build.mjs', '--app', 'askcat', '--out', str(hub_out)], cwd=ROOT, check=True, stdout=subprocess.DEVNULL, env=env)
assert build is None or build.wait() == 0
(hub_out / '_corecat').mkdir(); (hub_out / '_corecat/site.json').write_text('{}')
serve(functools.partial(Quiet, directory=str(hub_out)), HUB_PORT)
web = serve(functools.partial(Quiet, directory=os.environ.get('ASKCAT_DIST') or ROOT / 'apps/web/dist-test'), free_port(HUB_PORT + 1))
home = f'http://askcat.csw.localhost:{web.server_port}/'
data = tempfile.mkdtemp(prefix='askcat-work-')
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "{A.url}"\ncontext = 8192\nimage_url = ""\nsearch_url = ""\ngpu_most = 2\n')
gpus = pathlib.Path(data) / 'gpus'
SERVE = f"""
import os, pathlib
from corecat import config as C
from corecat.server import create_app
import askcat_server.plugin as askcat
from askcat_server import gpu as G
import uvicorn
import corecat.core as K
K.API_PER_MINUTE = 100_000
# (two made-up GPUs: what NVML would say of them, and the driver's folder; no real one is read)
g = pathlib.Path({str(gpus)!r}); (g / 'proc').mkdir(parents=True); (g / 'dev').mkdir()
for i, minor in enumerate((1, 0)):
    (g / 'proc' / f'0000:0{{i + 1}}:00.0').mkdir(); (g / 'proc' / f'0000:0{{i + 1}}:00.0' / 'information').write_text(f'GPU UUID: \\t GPU-fake-{{i}}\\nBus Location: \\t 0000:0{{i + 1}}:00.0\\nDevice Minor: \\t {{minor}}\\n')
    (g / 'dev' / f'nvidia{{minor}}').write_text('')
(g / 'dev' / 'nvidiactl').write_text('')
G.PROC, G.DEV = str(g / 'proc'), str(g / 'dev')
G.READERS = [('nvml', lambda: [G.Card(i, f'GPU-fake-{{i}}', f'0000:0{{i + 1}}:00.0', f'Fake {{i}}', f * G.MIB, 24576 * G.MIB) for i, f in enumerate((3000, 20000))])]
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
        wait(page, "document.querySelector('#model')?.textContent.trim() === 'gemma4:e4b'")
        return page
    def shot(page, name): SHOTS and page.screenshot(path=str(SHOTS / name))
    def ask(page, words): page.fill('#ask', words); page.keyboard.press('Enter')
    def done(page): page.locator('#stop').wait_for(state='detached')
    def close(page):
        for d in ('#server', '#settings'):
            if page.locator(d).count(): page.keyboard.press('Escape'); page.locator(d).wait_for(state='detached')
    def settings(page): page.click('#side-settings'); page.wait_for_selector('#settings'); page.click('#settings-tab-models'); page.wait_for_selector('#pane-models')
    def server_settings(page): settings(page); page.click('#open-server'); page.wait_for_selector('#server')

    X = browse()
    server_settings(X)
    X.locator('#other-servers').scroll_into_view_if_needed()
    check(X.locator('#other-servers [data-source]').count() == 0, 'other servers: none yet')
    X.fill('#add-server input[aria-label=Name]', 'pc2'); X.fill('#add-server input[aria-label=Address]', B.url)
    X.locator('#add-server button', has_text='Add a server').click()
    X.locator('[data-source=pc2] [data-up=yes]').wait_for()
    check('Models: 1' in X.locator('[data-source=pc2]').inner_text() and 'Ollama' in X.locator('[data-source=pc2]').inner_text(), 'added: answering, asked as Ollama')
    offer = X.locator('[data-offer="gemma4:e4b"]'); offer.wait_for()
    check('ollama, pc2' in offer.inner_text(), f'the model on both: offered to be used together ({offer.inner_text()!r})'); shot(X, 'groups-offer.png')
    offer.get_by_role('button').click()
    row = X.locator('[data-group="gemma4-e4b"]'); row.wait_for()
    check(row.locator('[data-member=ollama][data-member-state=answering]').count() == 1 and row.locator('[data-member=pc2][data-member-state=answering]').count() == 1, 'the group: both members answering')
    check(X.locator('[data-offer]').count() == 0, 'offered no more')
    shot(X, 'groups-made.png')
    close(X)

    X.click('#model'); X.wait_for_timeout(300)
    menu = X.locator('[role=menu]').inner_text()
    check('gemma4:e4b · gemma4-e4b: servers together' in menu and 'gemma4:e4b · on pc2' in menu, f'the menu (corecat\'s, the windows\'): the group, and the other server, each said by its name ({menu!r})')
    X.get_by_role('menuitemradio', name='gemma4:e4b · gemma4-e4b: servers together').click(); X.wait_for_timeout(300)
    ask(X, 'hello'); done(X)
    said = X.locator('#turns').inner_text(); check('I am alpha.' in said or 'I am beta.' in said, 'answered through the group')
    X.locator('#turns [data-info]').last.click(); card = X.locator('[data-info-card]'); card.wait_for()
    by = 'ollama' if 'I am alpha.' in said else 'pc2'
    check('Server' in card.inner_text() and by in card.inner_text(), f'its Info: the server that answered ({card.inner_text()!r})'); shot(X, 'groups-info.png')
    X.keyboard.press('Escape')

    # (the one that answered goes: the chat is kept on it, so it's asked first and left out)
    (B if by == 'pc2' else A).stop(); other = 'alpha' if by == 'pc2' else 'beta'
    for w in ('one more', 'and another'): ask(X, w); done(X)
    check(X.locator('#turns').inner_text().count(f'I am {other}.') >= 2 and not X.locator('#turns [data-error]').count(), 'one gone: answered by the other, no error')
    server_settings(X); row = X.locator('[data-group="gemma4-e4b"]'); row.wait_for()
    X.wait_for_timeout(4500)  # (looked at again every few seconds)
    m = row.locator(f'[data-member={by}]').inner_text(); seen_out = time.time()
    check(row.locator(f'[data-member={by}][data-member-state=skipped]').count() == 1 and 'Left out till' in m and 'not reached' in m, f'its state: left out till when, and why ({m!r})'); shot(X, 'groups-skipped.png')
    if X.locator('#code-gpu-more').count(): X.click('#code-gpu-more'); X.locator('#code-gpu').wait_for()
    gpu = X.locator('#code-gpu')
    if gpu.count():
        g_ = gpu.inner_text(); check('GPU 0: 3000 MB free of 24576 MB' in g_ and 'GPU 1: 20000 MB free' in g_ and 'up to 2 GPUs' in g_, f'Running code: each GPU, and how many one program may have ({g_!r})')
    else:
        check(True, 'Running code: no sandbox here, its GPUs not shown (not looked at)')
    close(X)

    for n, host in (('one', 'a.example'), ('two', 'b.example')):
        boss.post('/api/askcat/providers', json={'name': n, 'kind': 'openai', 'base': f'https://{host}/v1'}).raise_for_status()
    X.reload(); X.wait_for_selector('#ask')
    settings(X)
    X.locator('#my-groups-open').scroll_into_view_if_needed(); X.click('#my-groups-open'); X.locator('#my-groups').wait_for(); X.click('#my-group-new')
    X.fill('#my-groups input[aria-label="Group name"]', 'mine')
    for n in ('one', 'two'): X.locator('#my-groups label', has_text=n).locator('button[role=checkbox]').click()
    X.locator('#my-groups button', has_text='Make the group').click()
    row = X.locator('#my-groups [data-group=mine]'); row.wait_for()
    check(row.locator('[data-member-state=answering]').count() == 2, 'a person\'s own group, in Settings under their keys'); shot(X, 'groups-mine.png')

    K = browse('ko-KR', 'dark'); server_settings(K); K.locator('#server-groups').wait_for()
    K.locator('#server-groups [data-group="gemma4-e4b"]').wait_for()  # (the section is there before its list: it keeps its place while it loads)
    t_ = K.locator('#server-groups').inner_text() + K.locator('#other-servers').inner_text()
    check('서버 함께 쓰기' in t_ and '다른 모델 서버' in t_ and '제외' in t_, f'Korean ({time.time() - seen_out:.0f} s after the English page saw it left out; {t_[:300]!r})'); shot(K, 'groups-ko-dark.png')
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
    for f in (A, B): f.stop()
print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
