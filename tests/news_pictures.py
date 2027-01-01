"""The pictures of askcat's "What's new" (apps/web/public/news), made from invented things only: made-up chats, an account, a stand-in
bibcat with made-up tools and a public paper's title (arXiv 1512.03385), a made-up MCP server, terminal sessions and a PDF written
here; nothing real in them, nothing asked outside. 800×500, light, English, webp. It runs as tests/test_app_steps_page.py does: a corecat
server on this computer with askcat's plugin, corecat's test hub, the test build, and a fake Ollama answering as written here.
Ports: free ones from 8765 up.
Run: uv run python tests/news_pictures.py [name ...] (models tools skills mcp terminal long security; none: all)
README's pictures (docs/chat, card, models, each -light and -dark, 2400×1520 PNG: the window at 1200×760, twice as sharp) are made the
same way, right before a public release: uv run python tests/news_pictures.py readme"""
import _folder  # (first)
import functools, http.server, io, json, os, pathlib, re, subprocess, sys, tempfile, threading, time
import httpx
from PIL import Image
from playwright.sync_api import sync_playwright
from fake_ollama import free_port

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)
ROOT = pathlib.Path(__file__).resolve().parent.parent; OUT = ROOT / 'apps/web/public/news'; OUT.mkdir(exist_ok=True)
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
VERSION = '1.0.0'
ALL = ['models', 'tools', 'skills', 'mcp', 'terminal', 'long', 'security']
WANT = sys.argv[1:] or ALL
README = WANT == ['readme']
assert README or set(WANT) <= set(ALL), WANT
DOCS = ROOT / 'docs'
PASSWORD = 'correct horse'
# (anything of this computer's or of a real person's that must never show)
# (nothing of this computer or its person: the login name and home folder as they are here, any home or temp path, the papers' real authors)
REAL = re.compile('(?i)' + '|'.join([re.escape(pathlib.Path.home().name), re.escape(os.environ.get('USER') or pathlib.Path.home().name), '/home/', '/tmp/', 'kaiming', 'xiangyu', 'shaoqing']))
SMALL = 'llama3.2:3b'  # (a small model with a small window: the long paper is read in parts)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


# (what the fake model does, by a piece of the question: [calls of a round, ...], then its words)
SCRIPT = {
    'file my residual network papers': ([[('bibcat_find', {'words': 'residual'})], [('bibcat_file', {'collection': 'Residual networks', 'refs': ['r1', 'r2', 'r3', 'r4']})]],
                                        'Done: 3 papers are in **Residual networks** now.'),
    'Add my bread recipe': ([[('mcp_recipes_add_recipe', {'title': 'Simple bread loaf', 'steps': '500 g flour, 7 g yeast, 10 g salt, 350 ml warm water. Knead, rise 1 h, shape, rise again, bake 30 min at 220 °C.'})]],
                            'Added to your recipe box.'),
}
TITLES = {'file my residual': 'Filing residual network papers', 'bread recipe': 'Bread recipe for the box'}


class Model(http.server.BaseHTTPRequestHandler):
    """An Ollama: /api/tags, /api/show, /api/chat in lines; it replays SCRIPT's turns, and is slow on a long paper's parts so they're seen"""
    def log_message(self, *a): pass

    def _json(self, b):
        raw = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def do_GET(self):
        names = ['gemma3:12b', SMALL, 'qwen3:8b']
        if self.path == '/api/version': return self._json({'version': '0.40.23'})
        self._json({'models': [{'name': m, 'size': 7_000_000_000} for m in names], 'data': [{'id': m} for m in names]})

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show':
            return self._json({'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 8192 if b.get('model') == SMALL else 32768}})
        msgs = b['messages']; first = msgs[0]['content'] if msgs and isinstance(msgs[0]['content'], str) else ''
        last = msgs[-1]['content'] if msgs and isinstance(msgs[-1]['content'], str) else ''
        asked = next((re.sub(r'^\[Time: [^\]]*\]\n\n', '', m['content']) for m in reversed(msgs) if m['role'] == 'user' and isinstance(m['content'], str)), '')
        calls, said = [], 'Fine.'
        if first.startswith('You make dense reading notes') or first.startswith('You are doing one step'):
            time.sleep(2.5)  # (slow enough to be seen)
            said = '[p.3] A deeper plain network has a higher training error; residual blocks fix that.' if first.startswith('You make') else '1. What does a shortcut connection add?\nA) its input B) noise C) a bias D) nothing\nAnswer: A'
        elif 'lasting facts about the person' in first:
            said = '{"facts": []}'
        elif 'a title (a noun phrase' in last:
            said = next((v for k, v in TITLES.items() if k in last), 'A chat')
        elif 'types next' in last:
            said = '{"next": []}'
        elif (part := next((v for k, v in SCRIPT.items() if k in asked), None)) and b.get('tools'):
            at = max(i for i, m in enumerate(msgs) if m['role'] == 'user'); n = sum(m['role'] == 'assistant' for m in msgs[at:])
            if n < len(part[0]): calls, said = part[0][n], ''
            else: said = part[1]
        elif 'quiz' in asked:
            said = '## A quiz of the whole paper\n\n1. What does a shortcut connection add to a block’s output?\n   - **Its input**, unchanged'
        self.send_response(200); self.send_header('Content-Type', 'application/x-ndjson'); self.end_headers()
        m = {'role': 'assistant', 'content': said, **({'tool_calls': [{'function': {'name': k, 'arguments': a}} for k, a in calls]} if calls else {})}
        self.wfile.write((json.dumps({'model': b['model'], 'message': m, 'done': False}) + '\n' + json.dumps({'model': b['model'], 'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop', 'eval_count': 3, 'prompt_eval_count': 3}) + '\n').encode())


def pdf(pages):
    """A PDF of these pages, a few lines of words each (as tests/test_summary_page.py's)"""
    b, offs, n = io.BytesIO(), [], len(pages)
    objs = [b'<</Type/Catalog/Pages 2 0 R>>', b'<</Type/Pages/Kids[%s]/Count %d>>' % (b' '.join(b'%d 0 R' % (4 + 2 * i) for i in range(n)), n), b'<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
    for i, lines in enumerate(pages):
        stream = ('BT /F1 9 Tf 40 760 Td 11 TL ' + ' '.join(f'({x}) Tj T*' for x in lines) + ' ET').encode()
        objs += [b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents %d 0 R/Resources<</Font<</F1 3 0 R>>>>>>' % (5 + 2 * i), b'<</Length %d>>stream\n%s\nendstream' % (len(stream), stream)]
    b.write(b'%PDF-1.4\n')
    for i, o in enumerate(objs, 1):
        offs.append(b.tell()); b.write(b'%d 0 obj' % i + o + b'endobj\n')
    at = b.tell()
    b.write(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1) + b''.join(b'%010d 00000 n \n' % o for o in offs) + b'trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % (len(objs) + 1, at))
    return b.getvalue()


SECTIONS = ['Introduction', 'Related work', 'Deep residual learning', 'Residual learning', 'Identity mapping by shortcuts', 'Network architectures',
            'Implementation', 'Experiments', 'ImageNet classification', 'CIFAR-10 and analysis', 'Object detection', 'Conclusion']
page_lines = lambda k: [f'Deep Residual Learning for Image Recognition (arXiv 1512.03385), page {k}: {SECTIONS[(k - 1) * len(SECTIONS) // 32]}.'] + \
    [f'Line {j}: a residual block learns F(x) and adds its input x through a shortcut; deeper plain networks train worse than shallower ones.' for j in range(12)]

SERVER, HUB_PORT = free_port(8765), None
HUB_PORT = free_port(SERVER + 1); WEB_PORT = free_port(HUB_PORT + 1); MODEL_PORT = free_port(WEB_PORT + 1)
SRV, HUB = f'http://127.0.0.1:{SERVER}', f'http://hub.csw.localhost:{HUB_PORT}'
env = {**os.environ, 'PATH': f"{ROOT / '.venv/bin'}:{os.environ['PATH']}"}


def serve(handler, port):
    s = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s


hub_out = pathlib.Path(tempfile.mkdtemp(prefix='askcat-news-hub-'))
build = subprocess.Popen(['npm', 'run', 'build:test', '-w', '@askcat/web'], cwd=ROOT, stdout=subprocess.DEVNULL, env=env)
subprocess.run(['node', 'node_modules/@corecat/client/test-hub/build.mjs', '--app', 'askcat', '--out', str(hub_out)], cwd=ROOT, check=True, stdout=subprocess.DEVNULL, env=env)
assert build.wait() == 0
(hub_out / '_corecat').mkdir(); (hub_out / '_corecat/site.json').write_text('{}')
serve(functools.partial(Quiet, directory=str(hub_out)), HUB_PORT)
serve(Model, MODEL_PORT); serve(functools.partial(Quiet, directory=ROOT / 'apps/web/dist-test'), WEB_PORT)
home = f'http://askcat.csw.localhost:{WEB_PORT}/'
data = tempfile.mkdtemp(prefix='askcat-news-srv-')
pathlib.Path(data, 'config.toml').write_text(f'[askcat]\nollama_url = "http://127.0.0.1:{MODEL_PORT}"\ncontext = 32768\nimage_url = ""\nsearch_url = "http://127.0.0.1:9"\n')
PAPER = pathlib.Path(data, 'paper.pdf'); PAPER.write_bytes(pdf([page_lines(k) for k in range(1, 33)]))
NODE = pathlib.Path(data, 'paper.node')
skills_at = pathlib.Path(tempfile.mkdtemp(prefix='askcat-news-skills-'))
(skills_at / 'cite-papers').mkdir(parents=True)
(skills_at / 'cite-papers/SKILL.md').write_text('---\nname: cite-papers\ndescription: Cite papers from your library, in the style the person asks for.\nmetadata:\n  title: Cite papers\n---\nFind the papers first, then cite them.\n')
SERVE = f"""
import sys, threading, time, pathlib
sys.path.insert(0, {str(ROOT / 'tests')!r})
import httpx
from corecat import config as C, views as V
from corecat.server import create_app
from corecat.plugin import App
import askcat_server.plugin as askcat
from askcat_server import net
import uvicorn
import corecat.core as K
import fake_mcp, mcp.types as types
K.API_PER_MINUTE = 100_000
async def _all(user, got, words, session, apps=(), seen=None): return got, got
askcat._pick_skills = _all  # (no embedding model here)
# (a made-up MCP server: a recipe box)
_o = lambda props, req=(): {{'type': 'object', 'properties': props, 'required': list(req)}}
fake_mcp.TOOLS = [
    types.Tool(name='find_recipes', description='Find recipes that have these words.', input_schema=_o({{'words': {{'type': 'string'}}}}, ['words']), annotations=types.ToolAnnotations(read_only_hint=True)),
    types.Tool(name='read_recipe', description='Read one recipe.', input_schema=_o({{'id': {{'type': 'string'}}}}, ['id']), annotations=types.ToolAnnotations(read_only_hint=True)),
    types.Tool(name='add_recipe', description='Add a recipe.', input_schema=_o({{'title': {{'type': 'string'}}, 'steps': {{'type': 'string'}}}}, ['title']), annotations=types.ToolAnnotations(read_only_hint=False, destructive_hint=False)),
    types.Tool(name='plan_week', description='Plan a week of meals.', input_schema=_o({{}}), annotations=types.ToolAnnotations(read_only_hint=False, destructive_hint=False)),
]
_S = fake_mcp.Server  # (its name and words its own, not the tests' notes)
fake_mcp.Server = lambda *a, **k: _S('recipe-box', version='1.2', title='Recipe box', instructions='A box of recipes.', on_list_tools=k['on_list_tools'], on_call_tool=k['on_call_tool'])
MCP = fake_mcp.Fake()
class ToFake(httpx.AsyncBaseTransport):  # (the MCP server's host to its port here; nothing else goes out)
    def __init__(self): self.inner = httpx.AsyncHTTPTransport()
    async def handle_async_request(self, request):
        assert request.url.host == fake_mcp.HOST, request.url
        request.url = request.url.copy_with(scheme='http', host='127.0.0.1', port=MCP.port)
        return await self.inner.handle_async_request(request)
net.public_transport = ToFake()
# (a stand-in bibcat: a library of public papers, a skill, and a change shown on a card first)
PAPERS = {{'r1': ('Deep Residual Learning for Image Recognition', '2015'), 'r2': ('Identity Mappings in Deep Residual Networks', '2016'),
          'r3': ('Aggregated Residual Transformations for Deep Neural Networks', '2016'), 'r4': ('Densely Connected Convolutional Networks', '2016')}}
BIB = App('bibcat', '2.4.0', color=('#17703a', '#3fae6a'), skills={str(skills_at)!r})
@BIB.tool('find', 'Find papers in the library.', {{'words': {{'type': 'string'}}}}, kind='read', touches={{'en': 'your library', 'ko': '서재'}})
def _find(call): return '\\n'.join(f'{{k}}: {{t}} ({{y}})' for k, (t, y) in PAPERS.items())
def _card(user, args, lang):
    head = f"Put {{len(args['refs'])}} in the collection {{args['collection']}}:"
    rows = [{{'id': i, 'text': PAPERS[i][0], 'aside': PAPERS[i][1]}} for i in args['refs']]
    return V.Card(head, V.check(V.view(V.text(head), V.checks('refs', rows), summary=head)))
@BIB.tool('file', 'File papers into a collection.', {{'collection': {{'type': 'string'}}, 'refs': {{'type': 'array', 'items': {{'type': 'string'}}}}}}, kind='change', touches={{'en': 'your library', 'ko': '서재'}}, card=_card)
def _file(call): return 'Filed.'
def seed():  # (the paper in the account's files, once the account is there)
    while True:
        try:
            u = askcat.app.core.db.one("select id from users where username = 'mina'")
            if u: break
        except Exception: pass
        time.sleep(0.1)
    n = askcat.app.core.store.ingest(u['id'], 'askcat', pathlib.Path({str(PAPER)!r}).read_bytes(), 'Deep Residual Learning.pdf', type='application/pdf')
    pathlib.Path({str(NODE)!r}).write_text(n['id'] + ' ' + str(n.get('size') or 0))
threading.Thread(target=seed, daemon=True).start()
uvicorn.run(create_app(C.load({data!r}, port={SERVER}, hub_origins={HUB!r}), apps=[askcat.app, BIB]), host='127.0.0.1', port={SERVER}, log_level='warning')
"""
server = p = None
try:
    server = subprocess.Popen([str(ROOT / '.venv/bin/python'), '-c', SERVE], cwd=str(ROOT),
                              env={**env, 'CORECAT_NO_UPDATES': '1', 'CORECAT_NO_MDNS': '1', 'CORECAT_NO_TAILSCALE': '1', 'CORECAT_NO_DIALOG': '1', 'ASKCAT_LIGHT_MODEL': ''})
    for _ in range(300):
        try: httpx.get(f'{SRV}/api/core/server'); break
        except httpx.HTTPError: time.sleep(.1)
    mina = httpx.Client(base_url=SRV, timeout=60)
    mina.post('/api/core/setup', json={'username': 'mina', 'password': PASSWORD}); mina.post('/api/core/login', json={'username': 'mina', 'password': PASSWORD})
    mina.patch('/api/askcat/admin', json={'default_model': 'ollama/gemma3:12b'})
    mina.put('/api/askcat/memory', json={'use': False, 'auto': False})
    SECRET = {'X-Askcat-Secret': 'S' * 43}

    # ---------- the invented chats ----------
    T0 = int(time.time() * 1000) - 86_400_000
    def seed(chat, title, turns, model='ollama/gemma3:12b', at=0, files=None):
        ops = [{'k': 'chat', 'id': chat, 'title': title, 'named': True, 'model': model, 'at': T0 + at}]
        ops += [{'k': 'turn', 'chat': chat, 'turn': {'id': f'{chat}-{i}', 'role': role, 'content': text, 'at': T0 + at + i * 1000,
                 **({'model': model, 'took_ms': 2300} if role == 'assistant' else {}), **({'files': files} if files and i == 0 else {})}} for i, (role, text) in enumerate(turns)]
        mina.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': f'{chat}-op-{i}', 'body': b} for i, b in enumerate(ops)]}).raise_for_status()
    seed('tea', 'Green and black tea', [('user', 'What is the difference between green and black tea?'), ('assistant', 'They come from the same plant. Black tea is left to oxidise before it is dried; green tea is heated soon after picking, so it stays green.')], at=1000)
    seed('bread', 'Simple bread loaf recipe', [('user', 'A simple bread loaf, please'), ('assistant', '500 g flour, 7 g yeast, 10 g salt and 350 ml warm water. Knead, let it rise for an hour, shape, rise again, and bake at 220 °C for 30 minutes.')], at=2000)
    seed('moon', 'How far away the Moon is', [('user', 'How far away is the Moon?'), ('assistant', 'The Moon is about **384,400 km** away on average.\n\n| | Distance |\n|---|---|\n| Closest | 363,300 km |\n| Farthest | 405,500 km |\n\nLight covers it in about 1.28 seconds.')], at=3000)
    if README:  # (README's first picture: a chat with a formula and a table; the numbers are the paper's own, arXiv 1512.03385)
        seed('resnet', 'Residual networks (ResNet)', [('user', 'Explain residual networks (ResNet) in short, with how deep they go'), ('assistant',
             "ResNet (He et al., 2015, [arXiv 1512.03385](https://arxiv.org/abs/1512.03385)) lets each block learn a **residual** instead of a whole new mapping. "
             "A block's output is its input plus what its layers add:\n\n$$y = \\mathcal{F}(x, \\{W_i\\}) + x$$\n\n"
             "If the best thing a block can do is nothing, it only has to push $\\mathcal{F}$ towards zero, which is far easier than learning the identity "
             "through several layers. That is why very deep networks still train.\n\n"
             "| Network | Layers | Blocks | Top-1 error (ImageNet val) | FLOPs |\n|---|--:|---|--:|--:|\n| VGG-16 | 16 | plain | 28.1 % | 15.3 B |\n"
             "| ResNet-34 | 34 | basic | 24.5 % | 3.6 B |\n| ResNet-50 | 50 | bottleneck | 22.9 % | 3.8 B |\n| ResNet-152 | 152 | deeper bottleneck stack | 21.4 % | 11.3 B |\n\n"
             "ResNet-152 is ten times deeper than VGG-16 and still needs fewer operations, because its bottleneck blocks squeeze the channels with "
             "$1 \\times 1$ convolutions before the $3 \\times 3$ one.")], at=4000)
    else:
        seed('resnet', 'Residual networks', [('user', 'What is a residual network, in two lines?'), ('assistant', 'A network whose blocks learn a change $F(x)$ and add their input back: $y = F(x) + x$. The shortcut lets very deep networks train well.')], at=4000)

    # ---------- before the page: its skills, an MCP server, agents' tokens, terminal sessions (the page reads them as it loads) ----------
    for name, text in [('weekly-report', 'Write a short weekly report from the notes the person gives: what was done, what is next, and what is in the way.'),
                       ('explain-simply', 'Explain a hard idea in plain words, with one everyday example and no jargon.')]:
        mina.put(f'/api/askcat/skills/one/{name}', json={'text': f'---\nname: {name}\ndescription: {text}\n---\nKeep it short.\n', 'new': True}, headers=SECRET).raise_for_status()
    r = mina.post('/api/askcat/mcp', json={'url': 'https://mcp.example.org/mcp', 'name': 'recipes'}, headers=SECRET); r.raise_for_status()
    mina.post('/api/askcat/tokens', json={'name': 'Claude Code', 'scopes': ['read', 'change']}, headers=SECRET).raise_for_status()
    mina.post('/api/askcat/tokens', json={'name': 'OpenCode', 'scopes': ['read']}, headers=SECRET).raise_for_status()
    tok = mina.post('/api/askcat/tokens', json={'name': 'askcat on laptop'}, headers=SECRET).json()['token']
    agent = httpx.Client(base_url=SRV, headers={'Authorization': f'Bearer {tok}'})
    now = time.time()
    agent.put('/api/askcat/terminal/ses_dark1', json={'title': 'Add a dark theme', 'folder': 'whisker-app', 'created': now - 3600, 'updated': now - 120, 'turns': [
        {'role': 'person', 'text': 'Add a dark theme to the settings page', 'at': now - 3600},
        {'role': 'answer', 'text': '[tool: read]\n\n[tool: edit]\n\nDone. The settings page has a **Theme** choice now: *Light*, *Dark* or *System*. It is kept in `localStorage` as `theme`, and `prefers-color-scheme` decides *System*.', 'at': now - 3500},
        {'role': 'person', 'text': 'Run the tests', 'at': now - 300},
        {'role': 'answer', 'text': '[tool: bash]\n\nAll 48 tests pass.', 'at': now - 120}]}).raise_for_status()
    agent.put('/api/askcat/terminal/ses_note2', json={'title': 'Sort the field notes', 'folder': 'notes', 'created': now - 90000, 'updated': now - 86400,
        'turns': [{'role': 'person', 'text': 'Sort my field notes by date', 'at': now - 90000}, {'role': 'answer', 'text': 'Done.', 'at': now - 86400}]}).raise_for_status()

    p = sync_playwright().start(); browser = p.chromium.launch(executable_path=str(CHROME))
    ctx = browser.new_context(locale='en-US', color_scheme='light', viewport={'width': 1200, 'height': 760} if README else {'width': 1280, 'height': 800}, device_scale_factor=2 if README else 1)
    ctx.add_init_script(f"if (location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
    outside = []
    ctx.route(re.compile(r'^https?://(?!localhost|127\.0\.0\.1|[a-z]+\.csw\.localhost).*'), lambda r: (outside.append(r.request.url), r.abort()))
    page = ctx.new_page(); page.set_default_timeout(30_000); page.on('pageerror', lambda e: print('PAGEERR', e, flush=True)); page.goto(home)
    page.click('#connect'); page.wait_for_url(lambda u: u.startswith(f'{HUB}/connect/')); page.wait_for_load_state('load')
    page.fill('#server', SRV); page.click('button'); page.wait_for_url(lambda u: u.startswith(SRV))
    page.wait_for_selector('#username', state='visible'); page.fill('#username', 'mina'); page.fill('#password', PASSWORD); page.keyboard.press('Enter')
    page.wait_for_url(lambda u: u.startswith(f'{SRV}/connect?')); page.wait_for_selector('#go', state='visible'); page.click('#go'); page.wait_for_url(lambda u: u.startswith(home)); page.wait_for_selector('#ask')
    page.add_style_tag(content='[data-sonner-toaster] { display: none !important }')
    page.locator('#chat-list [data-chat=moon]').wait_for()

    def save(png, name):
        im = Image.open(io.BytesIO(png)).convert('RGB').resize((800, 500), Image.LANCZOS); q = 88
        while True:
            buf = io.BytesIO(); im.save(buf, 'WEBP', quality=q, method=6)
            if buf.tell() < 150_000 or q < 40: break
            q -= 8
        (OUT / f'{VERSION}-{name}.webp').write_bytes(buf.getvalue()); print(f'{VERSION}-{name}.webp', buf.tell(), flush=True)

    def looked():
        page.mouse.move(2, 400); page.wait_for_timeout(900)
        text = page.locator('body').inner_text(); assert not REAL.search(text), REAL.search(text)

    def still(name):
        """The whole window, 1280×800, at 800×500"""
        looked(); save(page.screenshot(), name)

    def picture(el, name, pad=40):
        """The element and a margin round it, widened to 16:10, at 800×500"""
        looked()
        b = page.locator(el).bounding_box(); vw, vh = 1280, 800
        w = max(b['width'] + 2 * pad, (b['height'] + 2 * pad) * 1.6); w = min(w, vw); h = w / 1.6
        x = min(max(0, b['x'] + b['width'] / 2 - w / 2), vw - w); y = min(max(0, b['y'] + b['height'] / 2 - h / 2), vh - h)
        save(page.screenshot(clip={'x': x, 'y': y, 'width': w, 'height': h}), name)

    def open_chat(cid): page.locator(f'#chat-list [data-chat={cid}]').click(); page.locator(f'[data-turn={cid}-1]').wait_for()
    def settings(pane): page.click('#side-settings'); page.wait_for_selector('#settings'); page.click(f'#settings-tab-{pane}'); page.locator(f'#pane-{pane}').wait_for()
    def close_settings(): page.keyboard.press('Escape'); page.locator('#settings').wait_for(state='detached')

    def both(name):
        """README's picture, light and dark (the page follows the system's scheme): the whole window, 2400×1520 PNG"""
        for scheme in ('light', 'dark'):
            page.emulate_media(color_scheme=scheme); page.evaluate('() => document.activeElement?.closest("#composer-row") && document.activeElement.blur()'); page.wait_for_timeout(500); looked()
            (DOCS / f'{name}-{scheme}.png').write_bytes(page.screenshot()); print(f'docs/{name}-{scheme}.png', flush=True)
        page.emulate_media(color_scheme='light')

    if README:
        open_chat('resnet'); page.locator('.katex').first.wait_for(); both('chat')
        open_chat('moon'); page.click('#model'); page.locator('[role=menu][data-state=open]').wait_for(); page.wait_for_timeout(400)
        both('models'); page.keyboard.press('Escape')
        page.click('#new-chat'); page.wait_for_selector('#empty')
        page.fill('#ask', 'Please file my residual network papers into a collection'); page.keyboard.press('Enter')
        card = page.locator('[data-ask=bibcat_file]'); card.wait_for()
        card.get_by_text('Densely Connected Convolutional Networks').click(); page.wait_for_timeout(300)
        both('card')
        card.locator('[data-say=no]:not([disabled])').click(); page.locator('#stop').wait_for(state='detached')
    if 'models' in WANT:  # 1: the model picker, the server's own and outside models
        open_chat('moon'); page.click('#model'); page.locator('[role=menu][data-state=open]').wait_for(); page.wait_for_timeout(400)
        still('models'); page.keyboard.press('Escape')
    if 'tools' in WANT:  # 2: an app's tool used, and its change on a card first
        page.click('#new-chat'); page.wait_for_selector('#empty')
        page.fill('#ask', 'Please file my residual network papers into a collection'); page.keyboard.press('Enter')
        card = page.locator('[data-ask=bibcat_file]'); card.wait_for()
        card.get_by_text('Densely Connected Convolutional Networks').click(); page.wait_for_timeout(300)
        still('tools')
        card.locator('[data-say=once]:not([disabled])').click(); page.locator('#stop').wait_for(state='detached')
    if 'skills' in WANT:  # 3: Settings' Skills: one's own, one from GitHub's format, and an app's
        settings('skills'); page.locator('[data-skill=weekly-report]').wait_for(); page.locator('#skills-apps').wait_for()
        still('skills')
        close_settings()
    if 'mcp' in WANT:  # 4: an outside MCP server turned on in a chat, its change asked on a card first
        page.click('#new-chat'); page.wait_for_selector('#empty')
        for name in ('recipes', 'All'):
            page.click('#apps'); page.get_by_role('menuitemradio', name=name, exact=True).click(); page.locator('[role=menu]').wait_for(state='detached')
        page.wait_for_function("() => document.querySelector('#apps')?.dataset.mcp === 'recipes:all'")
        page.fill('#ask', 'Add my bread recipe to my recipe box'); page.keyboard.press('Enter')
        card = page.locator('[data-ask=mcp_recipes_add_recipe]'); card.wait_for()
        still('mcp')
        card.locator('[data-say=no]:not([disabled])').click(); page.locator('#stop').wait_for(state='detached')
    if 'terminal' in WANT:  # 5: a terminal session, read in the page
        page.locator('#terminal-chats [data-terminal=ses_dark1]').click(); page.locator('#terminal-view [data-terminal-turn]').first.wait_for()
        still('terminal')
        page.click('#new-chat'); page.locator('#terminal-view').wait_for(state='detached')
    if 'long' in WANT:  # 6: a long paper read whole, in parts, the pages being read shown
        for _ in range(100):
            if NODE.exists(): break
            time.sleep(0.1)
        node, size = NODE.read_text().split()
        pf = {'node': node, 'name': 'Deep Residual Learning.pdf', 'type': 'application/pdf', 'size': int(size)}
        seed('paper', 'Deep Residual Learning', [('user', 'What is this paper about?'), ('assistant', 'It shows that very deep networks train well when each block learns a change to its input and adds the input back through a shortcut.')],
             model=f'ollama/{SMALL}', at=5000, files=[pf])
        open_chat('paper')
        page.fill('#ask', 'Make a quiz of every section of the paper'); page.keyboard.press('Enter')
        page.locator('[data-reading]').wait_for(timeout=30_000)
        page.wait_for_function("() => { const r = document.querySelector('[data-reading]'); if (!r) return false; const [a, b] = r.dataset.reading.split('-').map(Number); return a > 1 && b > a }", timeout=60_000)
        still('long')
        page.locator('#stop').wait_for(state='detached', timeout=120_000)
    if 'security' in WANT:  # 7: agents' tokens and their scopes; approving stays with the person
        settings('programs'); page.locator('#agent-tokens').wait_for(); page.click('#make-token-open'); page.fill('#token-name', 'Codex')
        page.locator('#agent-tokens').scroll_into_view_if_needed()
        still('security')
        close_settings()
    assert not outside, outside
    print('nothing asked outside', flush=True)
except Exception:
    if p and os.environ.get('NEWS_DEBUG'): page.screenshot(path=os.environ['NEWS_DEBUG'])
    raise
finally:
    if p: p.stop()
    if server: server.terminate(); server.wait(10)
