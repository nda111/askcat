"""askcat in Chromium, connected to a CSW Studio server the real way (as dbcat's tests): a corecat server with askcat's plugin (this
repo's .venv); the hub, corecat's own test hub, built for http://hub.csw.localhost:<port>. The page is told the hub's address in
localStorage 'askcat:hub' (src/hub.ts: only on localhost). The LLMs are fakes: the server's "Ollama" an http server in this process
(slow to begin, as a model loading), and the providers behind keys answered in the server's own process (askcat_server.net's
public_transport): no network, no real key.
- not connected: what askcat is, and Connect; connected: the server's model picked, asked; "Loading the model" while it begins; the
  answer written as it comes, its Markdown drawn
- Settings: the Server (an admin's): Ollama found, its version and address; My keys: a key added, locked with the vault (made here),
  its models offered; another browser: locked there, opened with the vault password; asked with it
- the chats the same in another browser of the account (corecat's sync), a new one coming there as it's asked; disconnected, the
  account's chats and this browser's secret leave the browser
- the secret only as X-Askcat-Secret through the hub (corecat 1.8 lets an app's own header pass)
- an account that isn't an admin: no Server in Settings; the server refuses its admin's requests
The page is served at http://askcat.csw.localhost:<port>, so the hub knows it as askcat by corecat's own list of apps (appAt), as at
askcat.ghyeok.com or a server's own site: an askcat corecat doesn't know can't connect, and this test says so.
Run: uv run python tests/test_app.py [folder for pictures]"""
import _folder  # (first)
import functools, http.server, json, os, pathlib, re, secrets, socket, subprocess, sys, tempfile, threading, time
import httpx
from playwright.sync_api import expect, sync_playwright

for name in ('DISPLAY', 'WAYLAND_DISPLAY'): os.environ.pop(name, None)

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = pathlib.Path.home() / '.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'
PASSWORD, VAULT = 'correct horse', 'a vault password'
FAKE_KEY = 'fake-key-for-tests'  # (no provider ever sees it: the providers are fakes)


def level_sent(body):
    """The level a request to Ollama asks for: a model that thinks only on or off (all here) is given thinking on, its level in a line of
    the system's words (providers/ollama.py)"""
    from askcat_server.providers.ollama import HINT
    e = body.get('reasoning_effort')
    return next((k for k, v in HINT.items() if str(body['messages'][0]['content']).endswith(v)), None) if e is True else e


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


def free():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); return s.getsockname()[1]


SERVER, HUB_PORT, OLLAMA_PORT = free(), free(), free()
SRV, HUB = f'http://127.0.0.1:{SERVER}', f'http://hub.csw.localhost:{HUB_PORT}'
failed = []


def settings_(page, pane='models'):
    """Settings, at one of its groups (task 56: one at a time)"""
    page.click('#side-settings'); page.wait_for_selector('#settings'); page.click(f'#settings-tab-{pane}'); page.wait_for_selector(f'#pane-{pane}')
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg, flush=True)
    if not cond:
        failed.append(msg)


EMOJI = '같으신가요? 😌 골라주시면 👨‍👩‍👧‍👦 좋아요 🇰🇷! ' * 3 + '1️⃣ 첫째 👍🏽 끝.'


class FakeOllama(http.server.BaseHTTPRequestHandler):
    """Ollama's OpenAI-compatible /v1, and its /api/version, /api/tags, /api/pull: the first answer waits, as a model loading"""
    first = True
    installed = ['tiny-1', 'vis-1']
    parts = []
    script, asked = {}, []
    last = {}   # (what it was last asked, the light model apart)
    light = 0   # (how often the small jobs were)
    windows = set()  # (how much each model was asked to read at once)
    next_by = None  # (who was asked what might be said next)

    def log_message(self, *a): pass

    def _json(self, body, status=200):
        raw = json.dumps(body).encode()
        self.send_response(status); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def do_GET(self):
        if self.path == '/api/version':
            return self._json({'version': '0.40.23'})
        if self.path == '/v1/models':
            return self._json({'object': 'list', 'data': [{'id': m} for m in FakeOllama.installed]})
        if self.path == '/api/tags':
            return self._json({'models': [{'name': m, 'size': 700_000_000} for m in FakeOllama.installed]})
        self._json({'error': 'no'}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show':  # (what a model can do: vis-1 sees pictures)
            return self._json({'capabilities': ['completion', 'vision', 'audio', 'thinking', 'tools'] if body.get('model') in ('vis-1', 'gemma4:e4b') else ['completion']})
        if self.path == '/api/pull':
            self.send_response(200); self.send_header('Content-Type', 'application/x-ndjson'); self.end_headers()
            for done in (0, 300, 700):
                self.wfile.write((json.dumps({'status': 'pulling 1a2b', 'total': 700, 'completed': done}) + '\n').encode()); self.wfile.flush(); time.sleep(0.8)
            self.wfile.write(b'{"status": "success"}\n'); FakeOllama.installed.append(body['model'])
            return
        # (Ollama's own chat: put as the OpenAI-like one has it; the answer in lines)
        assert self.path == '/api/chat', self.path
        o = body['options']; FakeOllama.windows.add((body['model'], o['num_ctx']))
        if 'lasting facts about the person' in str(body['messages'][0]['content']):  # (what's to be remembered of the person, asked after an answer: none here, and not taken for what was last asked; test_memory_app.py's)
            self.send_response(200); self.send_header('Content-Type', 'application/x-ndjson'); self.end_headers()
            self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': '{"facts": []}'}, 'done': True, 'done_reason': 'stop'}) + '\n').encode()); return
        if 'think' in body: body['reasoning_effort'] = 'none' if body['think'] is False else body['think']
        import base64
        FakeOllama.raw = [m['content'] for m in body['messages'] if m['role'] == 'user']
        import base64 as b64_; FakeOllama.images_last = [b64_.b64decode(x) for x in ([m for m in body['messages'] if m['role'] == 'user'] or [{}])[-1].get('images') or []]
        for m in body['messages']:  # (a question as the person wrote it: the time askcat puts above it taken off)
            if m['role'] == 'user' and isinstance(m['content'], str): m['content'] = __import__('re').sub(r'^\[Time: [^\]]*\]\n\n', '', m['content'])
        for m in body['messages']:
            if m.get('images'): m['content'] = [{'type': 'text', 'text': m['content']}, *({'type': 'input_audio' if base64.b64decode(x)[:4] == b'RIFF' else 'image_url'} for x in m['images'])]
        def emit(text='', why=None):
            self.wfile.write((json.dumps({'model': body['model'], 'message': {'role': 'assistant', 'content': text}, 'done': bool(why), **({'done_reason': why, 'prompt_eval_count': 5, 'eval_count': 5} if why else {})}) + '\n').encode()); self.wfile.flush()
        self.send_response(200); self.send_header('Content-Type', 'application/x-ndjson'); self.end_headers()
        pace, why = 0.3, 'stop'
        # (asked to look something up, with the tools for it: a search, two pages read, then the answer, with numbers)
        asked = next((m['content'] for m in reversed(body['messages']) if m['role'] == 'user' and isinstance(m['content'], str)), '')
        # (asked for something it has a part to play for: the tools it calls, a round each; then its words. `script`: a piece of the question -> ([calls of a round, ...], words))
        part = next((v for k, v in FakeOllama.script.items() if k in asked), None)
        if part and body.get('tools'):
            at = max(i for i, m in enumerate(body['messages']) if m['role'] == 'user'); n = sum(m['role'] == 'assistant' for m in body['messages'][at:]); FakeOllama.last = body; FakeOllama.asked.append(body)
            if n < len(part[0]): self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': k, 'arguments': a}} for k, a in part[0][n]]}, 'done': False}) + '\n').encode())
            else: emit(part[1])
            return emit(why='stop')
        if 'look up to nothing' in asked or 'look up and leak' in asked:  # (after its search: not a word, however often it's asked; or a call written as words, then, asked for words, some)
            FakeOllama.last = body
            if not any(m['role'] == 'tool' for m in body['messages'][max(i for i, m in enumerate(body['messages']) if m['role'] == 'user'):]):
                self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': 'web_search', 'arguments': {'query': 'the rate now'}}}]}, 'done': False}) + '\n').encode()); return emit(why='stop')
            if 'leak' in asked:
                for w in (('Let me ', 'look.\n', '<|tool', '_resp', 'onse>') if body.get('tools') else ('It is ', 'seven.')): emit(w); time.sleep(0.3)
            return emit(why='stop')
        if body.get('tools') and 'look up' in asked:
            FakeOllama.last, n = body, sum(m['role'] == 'tool' for m in body['messages'])
            calls = [('web_search', {'query': 'the rate now'})] if n == 0 else [('read_page', {'page': '1'}), ('read_page', {'page': '2'}), ('read_page', {'page': '3'})] if n == 1 else []
            if calls:
                self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': k, 'arguments': a}} for k, a in calls]}, 'done': False}) + '\n').encode()); return emit(why='stop')
            for w in ('The rate', ' is 2.5 ', '[2', ']', '. It was', ' raised[1][9].'): emit(w); time.sleep(0.1)
            return emit(why='stop')
        q = body['messages'][-1]['content']
        if body['model'] == 'light-1' or (isinstance(q, str) and ('a title (a noun phrase' in q or 'types next' in q)):  # (the small jobs: a name, what to say next, milestones)
            FakeOllama.light += 1; FakeOllama.next_by = body['model'] if 'types next' in q else FakeOllama.next_by
            said = 'Tea time' if 'a title (a noun phrase' in q else '{"next": ["Which tea is best?", "Would you like some tea?", "Tell me **how hot**"]}' if 'types next' in q else 'Tea'
            emit(said); emit(why='stop')
            return
        FakeOllama.last = body
        if FakeOllama.first:
            FakeOllama.first = False
            time.sleep(6)  # (loading)
        words = ['Cats ', 'are ', '**curious**', '.\n\n', '- one\n', '- two']
        last = body['messages'][-1]['content']
        FakeOllama.parts = [x.get('type') for x in last] if isinstance(last, list) else []
        if isinstance(last, list) or re.search(r'\b([Aa]ttached (file|PDF)|was attached here|The person attached)\b', last):  # (files attached, read in by the server: attach.Docs.add's line)
            text = last if isinstance(last, str) else ' '.join(p.get('text', '') for p in last if p.get('type') == 'text')
            if isinstance(last, str):  # (a file's text is given once, ahead of the chat's oldest message, not with the question: attach.Docs.place)
                text = ' '.join(m['content'] for m in body['messages'] if isinstance(m.get('content'), str))
            words = ['It is ', 'Kit.' if 'called Kit' in text else 'unknown.']
            last = ''
        if 'again' in last:
            words = ['Again', '.']
        if 'maths' in last:
            words = ['## Area\n\n', 'Area is ', '$\\pi r^2$', '.']
        if 'lengthy' in last:
            words, pace = [f'line {n}: ' + ' '.join(chr(97 + (n * k) % 26) * 5 for k in (1, 3, 7, 11)) + '\n\n' for n in range(60)], 0.06
        if 'Its last words were' in last:  # (carried on)
            words, last = ['right ', 'here', ', and on 🌊 to the end.'], ''
        elif 'cut short' in last:
            words, why = ['It stops 🌊 ', 'right '], 'length'
        if 'nothing' in last:
            words, why = [], 'length' if 'limit' in last else 'stop'
        if 'emoji' in last:
            words, pace = [x for x in EMOJI], 0.03
        if 'repeat' in last and 'Its last words were' not in last:  # (a model going round in circles: lines alike but for their numbers)
            words = [f'[{n}] the same song, sung once more\n' for n in range(70, 95)]
        if 'count' in last:  # (a local reasoning model: its <think> part in the answer)
            words = ['<think>', 'Let me ', 'count.', '</think>', '\n\n', 'Four.']
        try:
            for w in words:
                emit(w); time.sleep(pace)
            emit(why=why)
        except (BrokenPipeError, ConnectionResetError):
            pass  # (askcat let go of the answer: stopped, as one repeating itself is)


class FakePictures(http.server.BaseHTTPRequestHandler):
    """stable-diffusion.cpp's sd-server, as askcat asks it: OpenAI's images API, slow to draw"""
    def log_message(self, *a): pass

    def _json(self, body):
        raw = json.dumps(body).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def do_GET(self):
        self._json({'data': [{'id': 'sd-cpp-local'}]} if self.path == '/v1/models' else {'loaded': True, 'recipe': 'tiny-flux'})

    fails = False   # (an edit asked for fails)
    edited, hold, made = [], threading.Event(), 0   # (each edit asked: its form; `hold` set: an edit waits till it's cleared)

    @staticmethod
    def picture(n):  # (a room, told apart by its colour, with something in it to see; no two the same: corecat would answer with the one there is)
        import io
        from PIL import Image, ImageDraw
        im = Image.new('RGB', (960, 640), [(214, 196, 170), (170, 196, 214), (186, 214, 170), (214, 170, 196)][n % 4]); d = ImageDraw.Draw(im); d.rectangle([100, 380, 300, 560], fill=(140, 90, 50)); d.ellipse([560, 180, 760, 380], fill=(240, 240, 235)); im.putpixel((0, 0), (n % 256, n // 256, 7)); b = io.BytesIO(); im.save(b, 'PNG'); return b.getvalue()

    def do_POST(self):
        import base64
        raw = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        if self.path == '/v1/images/edits':
            if not raw: self.send_response(400); self.send_header('Content-Length', '0'); self.end_headers(); return
            from email import message_from_bytes
            FakePictures.edited.append({p.get_param('name', header='content-disposition'): p.get_payload(decode=True) for p in message_from_bytes(b'Content-Type: ' + self.headers['Content-Type'].encode() + b'\r\n\r\n' + raw).get_payload()})
            until = time.time() + 60
            while FakePictures.hold.is_set() and time.time() < until: time.sleep(0.05)
        else: time.sleep(2)
        if FakePictures.fails:  # (as sd-server says it when the GPU is full)
            raw = b'ggml_vulkan: Device memory allocation failed: ErrorOutOfDeviceMemory'; self.send_response(500); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw); return
        FakePictures.made += 1
        try: self._json({'data': [{'b64_json': base64.b64encode(FakePictures.picture(FakePictures.made - 1)).decode()}]})
        except (BrokenPipeError, ConnectionResetError): pass  # (stopped meanwhile)


PICTURES_PORT = free()
pictures = http.server.ThreadingHTTPServer(('127.0.0.1', PICTURES_PORT), FakePictures)
threading.Thread(target=pictures.serve_forever, daemon=True).start()
ollama = http.server.ThreadingHTTPServer(('127.0.0.1', OLLAMA_PORT), FakeOllama)
threading.Thread(target=ollama.serve_forever, daemon=True).start()

env = {**os.environ, 'PATH': f"{ROOT / '.venv/bin'}:{os.environ['PATH']}"}
hub_out = pathlib.Path(tempfile.mkdtemp(prefix='askcat-hub-'))
subprocess.run(['npm', 'run', 'build:test', '-w', '@askcat/web'], cwd=ROOT, check=True, stdout=subprocess.DEVNULL, env=env)
subprocess.run(['node', 'node_modules/@corecat/client/test-hub/build.mjs', '--app', 'askcat', '--out', str(hub_out)], cwd=ROOT, check=True, stdout=subprocess.DEVNULL, env=env)
(hub_out / '_corecat').mkdir(); (hub_out / '_corecat/site.json').write_text('{}')
hub_srv = http.server.ThreadingHTTPServer(('127.0.0.1', HUB_PORT), functools.partial(Quiet, directory=str(hub_out)))
threading.Thread(target=hub_srv.serve_forever, daemon=True).start()
web = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=ROOT / 'apps/web/dist-test'))
threading.Thread(target=web.serve_forever, daemon=True).start()
# (at http://askcat.<anything>.localhost: the hub takes the page for askcat by corecat's own appAt, as it does an app's real address, only
# if askcat is among corecat's APPS; not at http://localhost:<port>, which the test hub takes for the app named whatever corecat knows)
home = f'http://askcat.csw.localhost:{web.server_port}/'

data = tempfile.mkdtemp(prefix='askcat-srv-')
SERVE = f"""
import json, httpx
from corecat import config as C
from corecat.server import create_app
import askcat_server.plugin as askcat
from askcat_server import net
import uvicorn
import corecat.core as K
K.API_PER_MINUTE = 100_000  # (every browser of the test is one address)

SEARCH = '<a href="/library/tinyllm" class="group grid"><h2>tinyllm</h2><p class="mt-1">A tiny model.</p><span title="12 downloads"></span></a>'
TAGS = '<a href="/library/tinyllm:1b" class="md:hidden flex"><span>tinyllm:1b</span><span class="font-mono">abc</span> • 700MB • 32K context window •</a>'

DOWN = {str(pathlib.Path(data) / 'provider-down')!r}

LIB = {str(pathlib.Path(data))!r}
POPULAR = ''.join(f'<a href="/library/{{n}}" class="group w-full"><p>About {{n}}.</p><span class="text-indigo-600 x">{{c}}</span><span >{{p}}</span> <span class="hidden">&nbsp;Pulls</span></a>' for n, p, c in (('tinyllm', '121.9M', 'tools'), ('embedder', '90M', 'embedding'), ('pop2', '80M', 'tools'), ('pop3', '70M', 'vision'), ('pop4', '60M', 'tools'), ('pop5', '50M', 'tools'), ('pop6', '40M', 'tools')))

# (SearXNG as askcat installs it, made here; and the pages it finds)
import sys; sys.path.insert(0, {str(ROOT / 'tests')!r})
import fake_searxng
from askcat_server import searx, web
searx.LOCK, dl = fake_searxng.made(app=fake_searxng.APP.replace("'https://found.example/', 'content': 'some words', 'engines': on[:2]}}]", "f'https://{{h}}.example/', 'content': 'some words', 'engines': on[:2], **({{'title': 'Zyx', 'content': 'qqq'}} if h == 'four' else {{}})}} for h in ('one', 'two', 'broken', 'four')]") % 'aaaaaaa')
searx.Searx.__init__.__defaults__ = searx.wheels.__defaults__ = (searx.LOCK,); searx.plan.__defaults__ = (searx.LOCK, None)
fit_ = searx.unfit
def unfit(folder):
    import os
    return searx.SetupError('no', 'noexec', folder='/data') if os.path.exists(f'{{LIB}}/dl-noexec') else fit_(folder)
searx.unfit = unfit
PAGE = '<title>{{0}} &lt;b&gt;page</title><link rel=icon href=/i.png><article><p>' + 'Words about the rate. ' * 40 + '</p></article>'

async def provider(request):
    import asyncio, os
    if request.url.host == 'dl.example':
        while os.path.exists(f'{{LIB}}/dl-slow'): await asyncio.sleep(0.02)
        return httpx.Response(200, stream=httpx.ByteStream(dl[str(request.url)][:-1 if os.path.exists(f'{{LIB}}/dl-bad') else None]))
    if request.url.host.endswith('.example'):
        if request.url.path == '/robots.txt': return httpx.Response(404, stream=httpx.ByteStream(b''))
        if request.url.path == '/i.png': return httpx.Response(200, stream=httpx.ByteStream(bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cfc0f01f0005000201a4a5fb7c0000000049454e44ae426082')))
        while os.path.exists(f'{{LIB}}/page-slow'): await asyncio.sleep(0.02)
        if 'broken' in request.url.host: return httpx.Response(500, stream=httpx.ByteStream(b''))
        return httpx.Response(200, headers={{'content-type': 'text/html'}}, stream=httpx.ByteStream(PAGE.format(request.url.host.split('.')[0].title()).encode()))
    for host, name in (('ollama.com', 'ollama'), ('huggingface.co', 'hf')):
        if request.url.host == host:
            while os.path.exists(f'{{LIB}}/{{name}}-slow'): await asyncio.sleep(0.02)
            if os.path.exists(f'{{LIB}}/{{name}}-down'): raise httpx.ConnectError('no route to host', request=request)
    if request.url.host == 'huggingface.co':
        if request.url.path.endswith('/tree/main'): return httpx.Response(200, json=[{{'path': 'x-Q4_K_M.gguf', 'size': 600_000_000}}])
        q = request.url.params['search']; return httpx.Response(200, json=[{{'id': f'someone/{{q}}-chat-GGUF', 'downloads': 5_000_000, 'tags': ['license:mit']}}, {{'id': f'someone/{{q}}llm-GGUF', 'downloads': 70, 'tags': []}}, {{'id': f'x/{{q}}-embed-GGUF', 'downloads': 9, 'tags': []}}])
    if request.url.host == 'ollama.com' and request.url.path == '/library': return httpx.Response(200, text=POPULAR)
    # (models nothing of which runs here, with nothing to get, and whose variants can't be had)
    if request.url.host == 'ollama.com' and request.url.path.endswith('/tags') and 'huge' in request.url.path: return httpx.Response(200, text=TAGS.replace('700MB', '900TB'))
    if request.url.host == 'ollama.com' and request.url.path.endswith('/tags') and 'bare' in request.url.path: return httpx.Response(200, text='')
    if request.url.host == 'ollama.com' and request.url.path.endswith('/tags') and 'odd' in request.url.path: return httpx.Response(500, text='')
    if request.url.host == 'ollama.com' and request.url.path == '/search': q = request.url.params['q']; return httpx.Response(200, text=SEARCH.replace('tinyllm', f'{{q}}llm') + SEARCH.replace('tinyllm', f'about-{{q}}'))
    return known(request)

def known(request):
    import os
    if os.path.exists(DOWN) and request.url.host != 'ollama.com':
        raise httpx.ConnectError('no route to host', request=request)
    if request.url.host == 'ollama.com':
        return httpx.Response(200, text=SEARCH if request.url.path == '/search' else TAGS)
    if request.headers.get('authorization') != 'Bearer {FAKE_KEY}':
        return httpx.Response(401, json={{'error': {{'message': 'Incorrect API key provided'}}}})
    if request.url.path.endswith('/models'):
        return httpx.Response(200, json={{'data': [{{'id': 'gpt-fake'}}, {{'id': 'gpt-image-1'}}]}})
    if request.url.path.endswith('/images/generations'):
        import base64
        png = base64.b64encode(bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cfc0f01f0005000201a4a5fb7c0000000049454e44ae426082')).decode()
        return httpx.Response(200, json={{'data': [{{'b64_json': png}}]}})
    c = {{'id': 'y', 'object': 'chat.completion.chunk', 'created': 1, 'model': 'gpt-fake', 'choices': [{{'index': 0, 'delta': {{'content': 'From the key.'}}, 'finish_reason': 'stop'}}]}}
    return httpx.Response(200, content=f'data: {{json.dumps(c)}}\\n\\ndata: [DONE]\\n\\n'.encode(), headers={{'content-type': 'text/event-stream'}})

net.public_transport = httpx.MockTransport(provider)
cfg = C.load({data!r}, port={SERVER}, hub_origins={HUB!r})
uvicorn.run(create_app(cfg, apps=[askcat.app]), host='127.0.0.1', port={SERVER}, log_level='warning')
"""
# (at first an address where nothing answers: not this computer's own Ollama, if it has one)
pathlib.Path(data, 'config.toml').write_text('# the test server\n\n[askcat]\n# Ollama, on this computer\nollama_url = "http://127.0.0.1:9"\n')


def start_server():
    s = subprocess.Popen([str(ROOT / '.venv/bin/python'), '-c', SERVE], cwd=str(ROOT),
                         env={**env, 'CORECAT_NO_UPDATES': '1', 'CORECAT_NO_MDNS': '1', 'CORECAT_NO_TAILSCALE': '1', 'CORECAT_NO_DIALOG': '1'})
    for _ in range(100):
        try:
            httpx.get(f'{SRV}/api/core/server'); break
        except httpx.HTTPError:
            time.sleep(.3)
    return s


server = None
try:
    server = start_server()
    boss = httpx.Client(base_url=SRV)
    boss.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD})
    boss.post('/api/core/login', json={'username': 'boss', 'password': PASSWORD})
    boss.post('/api/core/admin/users', json={'username': 'ann', 'password': PASSWORD})
    boss.patch('/api/askcat/admin', json={'default_model': 'ollama/tiny-1'})  # (the server's default: kept on the plain model, for the steps below)

    p = sync_playwright().start()
    browser = p.chromium.launch(executable_path=str(CHROME))

    def browse(lang='en-US', scheme='light', touch=False, languages=None):
        ctx = browser.new_context(locale=lang, color_scheme=scheme, viewport={'width': 1200, 'height': 780}, has_touch=touch)
        ctx.add_init_script(f"if (top === self && location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
        if languages:  # (the browser's list of languages, its own first)
            ctx.add_init_script(f"Object.defineProperty(navigator, 'languages', {{ get: () => {json.dumps(languages)} }})")
        page = ctx.new_page()
        page.on('pageerror', lambda e: print(f'  [page error] {e}', flush=True))
        page.goto(home)
        return page

    def connect(page, name):
        page.click('#connect')
        page.wait_for_url(lambda u: u.startswith(f'{HUB}/connect/')); page.wait_for_load_state('load')
        page.fill('#server', SRV); page.click('button'); page.wait_for_url(lambda u: u.startswith(SRV), timeout=15_000)
        page.wait_for_selector('#username', state='visible'); page.fill('#username', name); page.fill('#password', PASSWORD); page.keyboard.press('Enter')
        page.wait_for_url(lambda u: u.startswith(f'{SRV}/connect?')); page.wait_for_selector('#go', state='visible'); page.click('#go')
        page.wait_for_url(lambda u: u.startswith(home), timeout=15_000)

    def shot(page, name):
        if SHOTS:
            page.screenshot(path=str(SHOTS / name))

    def over(page):
        """What's asked is answered, or stopped (the Send button fades in and out: its being there says nothing)"""
        page.wait_for_function("() => !document.querySelector('#stop') && document.querySelector('#send') && !document.querySelector('#turns[data-busy]')", timeout=20_000)

    # (a phone, held in a finger: Enter is a new line there, and Send sends)
    PHONE_ = "matchMedia('(pointer: coarse)').matches && matchMedia('(max-width: 599px), (max-height: 499px)').matches"
    # (next-49: the model menu is corecat's ModelMenu, the command windows': a connected company's models in its own submenu, opened by its row)
    def shut_(page):  # (Escape goes up out of a submenu first, then closes the menu)
        for _ in range(3):
            if not page.locator('[role=menu][data-state=open]').count(): break
            page.keyboard.press('Escape'); page.wait_for_timeout(150)
    def sub_(page, company): page.locator('[role=menu][data-state=open]').get_by_text(company, exact=True).first.hover(); page.wait_for_timeout(250)
    def ask(page, text):
        page.fill('#ask', text)
        if page.evaluate(PHONE_): page.click('#send')
        else: page.keyboard.press('Enter')

    # ---------- not connected, then connected; the server's model ----------
    A = browse()
    A.wait_for_selector('#welcome, #absent'); shot(A, '1-welcome.png')
    check(A.locator('#welcome p').inner_text() != 'The hub couldn’t be reached. Check your connection and reload.', 'the hub takes the page for askcat (corecat knows askcat)')
    check(A.locator('#welcome h1').inner_text() == 'Connect your server', 'not connected: Connect')
    connect(A, 'boss')
    A.wait_for_selector('#empty')
    check('boss' in A.locator('#greeting').inner_text(), f"a new chat greets the person by name ({A.locator('#greeting').inner_text()})")
    # (the server's Ollama: its address written into config.toml by the admin, from Server settings)
    settings_(A); A.wait_for_selector('#settings')
    check(A.locator('#my-keys p').first.inner_text() == 'Kept sealed on the server, and opened only for your own browsers and agents.', 'the keys\' note, only that')
    A.click('#open-server'); A.wait_for_selector('#server')
    expect(A.locator('#ollama-none')).to_be_visible()
    A.keyboard.press('Escape'); expect(A.locator('#server')).to_have_count(0)
    check(A.locator('#settings').count() == 1, 'Server settings over Settings: Esc goes back to Settings, not closing both')
    A.click('#open-server'); A.wait_for_selector('#server')
    expect(A.locator('#ollama')).to_contain_text('Only this server reaches it'); check(True, 'Server settings: a dialog of its own; Ollama not found yet, and that only the server reaches it')
    A.click('#edit-settings'); expect(A.locator('#settings-text')).to_have_value('# Ollama, on this computer\nollama_url = "http://127.0.0.1:9"\n')
    A.fill('#settings-text', 'model = "x"\n'); A.click('#settings-save')
    expect(A.locator('#settings-error')).to_contain_text('not one of askcat')
    A.fill('#settings-text', f'# Ollama, on this computer\nollama_url = "http://127.0.0.1:{OLLAMA_PORT}"\nimage_url = "http://127.0.0.1:{PICTURES_PORT}"\n'); A.click('#settings-save')
    expect(A.locator('#settings-error')).to_have_count(0); expect(A.locator('#restart')).to_have_count(0)
    expect(A.get_by_text('Saved. It takes effect now.')).to_be_visible()
    conf = pathlib.Path(data, 'config.toml').read_text()
    check(conf == f'# the test server\n\n[askcat]\n# Ollama, on this computer\nollama_url = "http://127.0.0.1:{OLLAMA_PORT}"\nimage_url = "http://127.0.0.1:{PICTURES_PORT}"\n' and pathlib.Path(data, 'config.toml.bak').exists(),
          'the settings file: a bad key refused; ollama_url saved, the rest as it was, a .bak kept, no restart needed')
    A.locator('#server').get_by_role('button', name='Close').last.click(); expect(A.locator('#server')).to_have_count(0)
    A.click('#open-server'); A.wait_for_selector('#server')
    expect(A.locator('#ollama-state')).to_have_text('Found, version 0.40.23')
    check(True, 'and Ollama is found there at once')
    A.locator('#server').get_by_role('button', name='Close').last.click()
    A.reload(); A.wait_for_selector('#empty')
    expect(A.locator('#model')).to_have_text('tiny-1', timeout=10_000)
    check(True, 'connected: the server\'s model offered')
    ask(A, 'Tell me about cats')
    expect(A.locator('[data-waiting=thinking]')).to_be_visible()
    expect(A.locator('[data-waiting=loading]')).to_be_visible(timeout=6_000)
    check(True, 'thinking, then "Loading the model" while the first words are awaited')
    shot(A, '2-loading.png')
    expect(A.locator('[data-answer] .answer')).to_contain_text('Cats are', timeout=15_000)
    check(A.locator('#stop').count() == 1, 'the answer comes as it is written, Stop meanwhile')
    over(A)
    ans = A.locator('[data-answer] .answer').last
    check(ans.locator('strong').inner_text() == 'curious' and ans.locator('li').count() == 2, 'its Markdown drawn (bold, a list)')
    check(A.locator('[data-chat]').count() == 1 and 'Tell me about cats' in A.locator('#chat-list').inner_text(), 'the chat at the side, named by its question')
    snap = A.locator('#chat-list').aria_snapshot()
    check(snap.count('Tell me about cats') == 1, f'a screen reader hears the chat\'s name once ({snap!r})')
    shot(A, '3-answer.png')
    A.evaluate("document.querySelectorAll('#turns [data-turn]').forEach((e) => { e.dataset.kept = 'yes' })")
    old = A.evaluate("[...document.querySelectorAll('#turns [data-turn]')].map((e) => e.dataset.turn)")
    drawn_before = A.evaluate(f"(() => {{ const d = window.__askcatDrawn || {{}}; return {json.dumps(old)}.map((id) => d[id] || 0) }})()")
    ask(A, 'again please')
    time.sleep(0.15)
    moving = A.evaluate("[...document.querySelectorAll('#turns [data-kept]')].filter((e) => { const st = getComputedStyle(e); return parseFloat(st.opacity) < 0.99 || (st.transform !== 'none' && st.transform !== 'matrix(1, 0, 0, 1, 0, 0)') }).length")
    expect(A.locator('[data-answer] .answer').nth(1)).to_have_text('Again.', timeout=15_000)
    kept = A.evaluate("document.querySelectorAll('#turns [data-kept]').length")
    drawn_after = A.evaluate(f"(() => {{ const d = window.__askcatDrawn || {{}}; return {json.dumps(old)}.map((id) => d[id] || 0) }})()")
    check(kept == len(old) and moving == 0, f'asked again: the earlier messages are the same elements, with no motion of their own ({kept}/{len(old)} kept, {moving} moving)')
    check(all(a - b <= 2 for a, b in zip(drawn_after, drawn_before)), f'and they are not drawn again for each piece of the answer (drawn {drawn_before} → {drawn_after})')
    check(True, 'asked again in the same chat (no loading the second time)')
    A.reload(); A.wait_for_selector('#chat-list')
    A.locator('[data-chat]').first.click()
    expect(A.locator('[data-mine]')).to_have_count(2)
    check(True, 'the chat kept in this browser, after a reload')

    check(A.evaluate("(() => { const b = document.querySelector('[data-mine]'); return getComputedStyle(b, '::selection').backgroundColor !== getComputedStyle(b).backgroundColor && getComputedStyle(b, '::selection').backgroundColor !== 'rgba(0, 0, 0, 0)' })()"),
          'text picked in the person\'s bubble has a colour of its own')
    # renamed, in place
    A.locator('[data-chat]').first.click(button='right'); A.get_by_role('menuitem', name='Rename').click()
    A.fill('[data-naming]', 'About cats'); A.keyboard.press('Enter')
    expect(A.locator('#chat-list')).to_contain_text('About cats')
    check(True, 'a chat renamed in place')

    # ---------- reasoning, folded; maths; the text's size ----------
    A.locator('#new-chat').click(); A.click('#think'); expect(A.locator('#think')).to_have_attribute('data-level', 'medium')
    ask(A, 'count to four')
    expect(A.locator('[data-answer] .answer').last).to_have_text('Four.', timeout=15_000)
    expect(A.locator('[data-thought-toggle]')).to_contain_text('Thought for')
    A.click('[data-thought-toggle]'); expect(A.locator('[data-thought-text]')).to_have_text('Let me count.')
    check(True, 'reasoning asked for: a local model\'s <think> part folded as "Thought for N s", opened to read')
    ask(A, 'maths please')
    expect(A.locator('[data-answer] .katex').last).to_be_visible(timeout=15_000)
    check(A.locator('[data-answer] h2').last.inner_text() == 'Area' and float(A.locator('[data-answer] h2').last.evaluate("e => parseFloat(getComputedStyle(e).fontSize)")) > float(A.locator('[data-answer] .answer p').last.evaluate("e => parseFloat(getComputedStyle(e).fontSize)")),
          'maths drawn (KaTeX); a heading looks like one')
    over(A)
    ask(A, 'repeat after me')
    expect(A.locator('[data-repeating]')).to_be_visible(timeout=15_000)
    check(A.locator('[data-answer] .answer').last.inner_text().count('the same song') < 10, 'an answer going round in circles is stopped, and said so')
    before = A.evaluate("parseFloat(getComputedStyle(document.querySelector('#turns')).fontSize)")
    settings_(A, 'chats'); A.wait_for_selector('#text-size'); A.locator('#text-size input[type=range]').focus(); A.keyboard.press('ArrowRight'); A.keyboard.press('ArrowRight')
    A.keyboard.press('Escape'); expect(A.locator('#settings')).to_have_count(0)
    after = A.evaluate("parseFloat(getComputedStyle(document.querySelector('#turns')).fontSize)")
    check(after > before, f'the chats\' text size from Settings ({before} → {after})')
    shot(A, '4-answer-thought-maths.png')

    # ---------- Server settings: getting a model, beside it ----------
    settings_(A); A.click('#open-server'); A.wait_for_selector('#server')
    check(A.locator('#ollama-url').input_value() == f'http://127.0.0.1:{OLLAMA_PORT}' and A.locator('#installed [data-model="tiny-1"]').count() == 1, 'Server: its address, its models')
    expect(A.locator('#image-state')).to_have_text('Found · tiny-flux'); check(True, 'Server: the picture server, found, its model')
    # the server dialog's scrolling: one scroll area, its bar at the dialog's right edge; the wheel moves it, not the page behind; where
    # it is holds as its data comes again; the same on a phone (the dialog kept as the window narrows)
    SCROLLERS = "(() => { const d = document.querySelector('#server').getBoundingClientRect(); return [...document.querySelectorAll('#server [data-scroller]')].map((e) => { const r = e.getBoundingClientRect(); return { right: Math.round(d.right - r.right), scrolls: e.scrollHeight > e.clientHeight, top: e.scrollTop } }) })()"
    A.set_viewport_size({'width': 1200, 'height': 520}); time.sleep(0.4)
    sc = A.evaluate(SCROLLERS)
    check(len(sc) == 1 and abs(sc[0]['right']) <= 2 and sc[0]['scrolls'], f'the server dialog: one scroll area, its bar at the dialog\'s right edge ({sc})')
    box = A.locator('#server [data-scroller]').bounding_box(); A.mouse.move(box['x'] + 100, box['y'] + 100); A.mouse.wheel(0, 200); time.sleep(0.4)
    after = A.evaluate(SCROLLERS)[0]['top']; page_top = A.evaluate("document.scrollingElement.scrollTop")
    check(after > 0 and page_top == 0, f'the wheel scrolls it, not the page behind ({after}, page {page_top})')
    # (a click sent as is: Playwright's own click would scroll the box into view first)
    A.locator('#server [data-account=ann] [role=checkbox]').dispatch_event('click'); time.sleep(0.6); A.locator('#server [data-account=ann] [role=checkbox]').dispatch_event('click'); time.sleep(0.6)
    held = A.evaluate(SCROLLERS)[0]['top']
    check(abs(held - after) <= 2, f'where it is holds as its data comes again ({after} → {held})')
    A.set_viewport_size({'width': 390, 'height': 700}); time.sleep(0.5)
    expect(A.locator('#server #ollama-url')).to_be_visible()
    sc = A.evaluate(SCROLLERS)
    check(len(sc) == 1 and abs(sc[0]['right']) <= 2, f'a phone: the dialog kept as it was, one scroll area at its right edge ({sc})')
    A.set_viewport_size({'width': 1200, 'height': 780}); time.sleep(0.3)
    A.click('#open-search'); A.wait_for_selector('#library-q')
    expect(A.locator('#library-popular [data-rank]')).to_have_text(['1', '2', '3', '4', '5'], timeout=10_000); A.fill('#library-q', 'tiny')
    check(A.locator('[data-found=tinyllm] [data-page]').get_attribute('href') == 'https://ollama.com/library/tinyllm', 'a found model links to its own page')
    A.locator('[data-found=tinyllm] button').first.click()
    v = A.locator('[data-variant="tinyllm:1b"]'); expect(v).to_contain_text('Fits')
    v.get_by_role('button', name='Get').click()
    expect(A.locator('[data-pull="tinyllm:1b"]')).to_be_visible()
    shot(A, '4-server.png')
    expect(A.locator('[data-pull="tinyllm:1b"][data-state=done]')).to_be_visible(timeout=15_000)
    expect(A.locator('#installed')).to_contain_text('tinyllm:1b', timeout=5_000)
    expect(A.locator('[data-variant="tinyllm:1b"] [data-downloaded]')).to_be_visible(timeout=5_000)
    check(True, 'a model found on Ollama\'s library, its size and fit, got with its progress shown; then "Downloaded"')
    check(A.locator('#library-q').count() == 1 and A.locator('#installed').count() == 1, 'the search beside Server settings, both open')
    A.keyboard.press('Escape'); expect(A.locator('#library-q')).to_have_count(0)
    check(A.locator('#server').count() == 1, 'Esc closes the search first')
    A.locator('#server').get_by_role('button', name='Close').last.click(); expect(A.locator('#server')).to_have_count(0)
    A.keyboard.press('Escape'); expect(A.locator('#settings')).to_have_count(0)

    # ---------- the model picker: a provider with no key yet; a key, locked with the vault ----------
    A.click('#model'); expect(A.get_by_text('Others', exact=True)).to_be_visible(); A.get_by_text('Anthropic', exact=True).first.click()
    A.wait_for_selector('#add-key')
    check(A.locator('#key-name').input_value() == 'claude', 'a provider with no key yet, in the model picker: Settings opens to add its key')
    A.locator('#settings').get_by_role('button', name='Close').last.click(); expect(A.locator('#settings')).to_have_count(0)
    settings_(A); A.wait_for_selector('#settings')
    A.click('#add-key-open'); A.fill('#key-value', FAKE_KEY); A.click('#key-add')
    A.wait_for_selector('#vault-password'); A.fill('#vault-password', VAULT); A.fill('#vault-again', VAULT); A.click('#vault-go')
    expect(A.locator('[data-provider=openai]')).to_contain_text('Ready here', timeout=10_000)
    check(True, 'a key added, locked with the vault (made now), ready in this browser')
    A.click('#add-key-open'); A.get_by_role('button', name='Provider').click(); A.get_by_role('menuitemradio', name='Anthropic (Claude)').click()
    expect(A.locator('#key-only')).to_contain_text('A Claude subscription can’t be used here'); where_ = {}
    for name_ in ('Anthropic (Claude)', 'OpenAI', 'Google Gemini', 'Mistral', 'DeepSeek', 'xAI (Grok)', 'Groq', 'Other (OpenAI-compatible)'):
        A.get_by_role('button', name='Provider').click(); A.get_by_role('menuitemradio', name=name_, exact=True).click(); expect(A.get_by_role('button', name='Provider')).to_contain_text(name_)
        where_[name_] = (A.locator('#key-where a').get_attribute('href') if A.locator('#key-where').count() else None, A.locator('#key-only').count())
    check(where_['Anthropic (Claude)'] == ('https://platform.claude.com/keys/api-keys', 1) and where_['OpenAI'] == ('https://platform.openai.com/api-keys', 1) and where_['Other (OpenAI-compatible)'] == (None, 0) and all(u and u.startswith('https://') and not n for k, (u, n) in where_.items() if k not in ('Anthropic (Claude)', 'OpenAI', 'Other (OpenAI-compatible)')), f'each provider says where its key comes from; Claude and OpenAI, that a subscription is none ({where_})')
    A.get_by_role('button', name='Provider').click(); A.get_by_role('menuitemradio', name='Anthropic (Claude)').click()
    shot(A, '4-settings.png')
    A.locator('#settings').get_by_role('button', name='Close').last.click(); expect(A.locator('#settings')).to_have_count(0)
    A.locator('#new-chat').click()
    A.click('#model'); sub_(A, 'OpenAI'); A.get_by_role('menuitemradio', name='gpt-fake').first.click()
    ask(A, 'with my key')
    expect(A.locator('[data-answer] .answer').last).to_have_text('From the key.', timeout=15_000)
    check(True, 'asked with the key')
    stored = boss.get('/api/askcat/providers').json()['providers'][0]
    check(FAKE_KEY not in json.dumps(stored), 'the server sends no key back')

    # ---------- files attached; a picture made ----------
    note = pathlib.Path(tempfile.mkdtemp()) / 'notes.txt'; note.write_text('The cat is called Kit.')
    A.set_input_files('#attach-input', str(note))
    expect(A.locator('#attached [data-file="notes.txt"]')).to_be_visible(); expect(A.locator('#attached .animate-spin')).to_have_count(0, timeout=10_000)
    A.click('#model'); A.get_by_role('menuitemradio', name='tiny-1').click()
    ask(A, 'what is it called?')
    expect(A.locator('[data-answer] .answer').last).to_have_text('It is Kit.', timeout=15_000)
    check(A.locator('[data-file="notes.txt"]').count() == 1, 'a file attached: kept on the server, read in for the model, shown with my message')
    from PIL import Image
    pic = pathlib.Path(tempfile.mkdtemp()) / 'dot.png'; Image.new('RGB', (64, 64), (100, 149, 237)).save(pic)
    A.set_input_files('#attach-input', str(pic)); expect(A.locator('#attached .animate-spin')).to_have_count(0, timeout=10_000)
    expect(A.locator('#attached [data-file="dot.png"] [data-thumb]')).to_be_visible(timeout=10_000)
    expect(A.locator('#other-model')).to_contain_text('vis-1 will answer this one: tiny-1 can’t take pictures.')
    ask(A, 'what is in it?')
    expect(A.locator('[data-answer] .answer').last).to_have_text('It is unknown.', timeout=15_000)
    expect(A.locator('[data-instead=see]')).to_have_count(1); check(A.locator('#confirm').count() == 0 and A.locator('#model').inner_text() == 'tiny-1', 'a picture, square with its name; a model that can\'t see it: said beforehand who answers, and that one does; the chat keeps its own')
    A.click('#model'); A.get_by_role('menuitemradio', name='vis-1').click(); expect(A.locator('#model')).to_have_text('vis-1')
    # Attach from dbcat: My files as they are on a real server: listed, a folder gone into, searched; picked, sent, and read for the model
    was_chat = A.evaluate('() => location.hash.slice(6)'); A.locator('#new-chat').click(); A.wait_for_selector('#empty')  # (in a chat of its own: what comes after goes on in the one before)
    sys.path.insert(0, str(ROOT / 'tests')); from simple_pdf import pdf; import hashlib, io as io_
    root_ = next(s_['root']['id'] for s_ in boss.get('/api/askcat/store/spaces').json()['spaces'] if s_['space'] == 'files'); trips_ = boss.post('/api/askcat/store/folders', json={'parent': root_, 'name': 'Trips'}).json()['id']; blue_ = io_.BytesIO(); Image.new('RGB', (80, 60), (20, 90, 200)).save(blue_, 'PNG')
    def stored_(name, data, kind, parent):
        h = hashlib.sha256(data).hexdigest(); up = boss.post('/api/askcat/store/uploads', json={'name': name, 'size': len(data), 'type': kind, 'blocks': [[h, len(data)]], 'sha256': h, 'parent': parent}).json()
        if up['missing']: boss.put(f"/api/askcat/store/uploads/{up['upload']}/blocks/{h}", content=data, headers={'Content-Type': 'application/octet-stream'}).raise_for_status()
        return boss.post(f"/api/askcat/store/uploads/{up['upload']}/done", json={}).json()['id']
    mine_ = [stored_('paper.pdf', pdf('Cats like boxes'), 'application/pdf', root_), stored_('shopping.txt', b'milk and bread', 'text/plain', root_), stored_('map.png', blue_.getvalue(), 'image/png', trips_)]
    row_d = lambda name: A.locator(f'#drive-pick [data-drive-place=here] [data-drive-node="{name}"]:not([aria-hidden])'); picked_d = []
    for do_ in ('root', 'folder', 'search'):
        A.click('#attach-drive'); expect(row_d('paper.pdf') if do_ != 'folder' else row_d('Trips')).to_be_visible(timeout=10_000); check(A.locator('#drive-pick [data-drive-message]').count() == 0, f'Attach from dbcat: My files are listed ({do_})')
        if do_ == 'root': row_d('paper.pdf').click(); shot(A, 'drive.png')
        elif do_ == 'folder': row_d('Trips').dblclick(); expect(row_d('map.png')).to_be_visible(timeout=10_000); row_d('map.png').click()
        else: A.locator('#drive-pick input').first.fill('shopp'); expect(row_d('shopping.txt')).to_be_visible(timeout=10_000); expect(row_d('paper.pdf')).to_have_count(0); row_d('shopping.txt').click()
        expect(A.locator('#drive-pick-ok')).to_be_enabled(); A.click('#drive-pick-ok'); expect(A.locator('#drive-pick')).to_have_count(0, timeout=10_000); picked_d = A.locator('#attached [data-file]').evaluate_all('(x) => x.map((e) => e.dataset.file)')
    check(sorted(picked_d) == ['map.png', 'paper.pdf', 'shopping.txt'], f'picked from the top, in a folder, and by a search ({picked_d})'); A.click('#model'); A.get_by_role('menuitemradio', name='vis-1').click(); ask(A, 'what are these of mine?'); A.wait_for_function("() => document.querySelector('#turns') && !document.querySelector('#turns[data-busy]')", timeout=20_000)
    said_d = FakeOllama.raw[-1]; imgs_d = FakeOllama.images_last; check('Cats like boxes' in str(said_d) and 'milk and bread' in str(said_d) and imgs_d == [blue_.getvalue()], f'the model is sent the words of the PDF and of the text, and the picture itself ({len(imgs_d)})')
    dbf_ = lambda q, *a: __import__('sqlite3').connect(next(pathlib.Path(data).glob('*.db')), timeout=10).execute(q, a).fetchall(); cid_d = A.evaluate("() => location.hash.slice(6)"); told_d = lambda: {r[0] for r in dbf_("select node from store_uses where app = 'askcat' and ref = ? and gone is null", f'chat/{cid_d}')}
    for _ in range(150):
        if set(mine_) <= told_d(): break
        A.wait_for_timeout(100)
    check(set(mine_) <= told_d() and not dbf_(f"select 1 from askcat_files where node in ({','.join('?' * 3)})", *mine_) and A.evaluate("(id) => window.__askcatData()[id].turns.flatMap((t) => t.files ?? []).filter((f) => ['paper.pdf', 'map.png', 'shopping.txt'].includes(f.name)).every((f) => !f.own)", cid_d), "dbcat is told that the chat uses them; they are the person's: no note of askcat's")
    # an edit takes out a turn with picked files: they're still the chat's (Undo brings it back), the page's record and the server's the same; a file waiting in the box is held
    import sqlite3 as sq_; from askcat_server import made as made_, trash as trash_; uid_d = boss.get('/api/core/me').json(); uid_d = (uid_d.get('user') or uid_d)['id']
    def soon_(ok, most=15):
        end = time.time() + most
        while not ok() and time.time() < end: A.wait_for_timeout(50)
        return ok()
    def srv_(): k = sq_.connect(next(pathlib.Path(data).glob('*.db')), timeout=10); r = trash_.chats_of(made_._Read(k), uid_d); k.close(); return r.get(cid_d, {})
    held_d = lambda: {r[0] for r in dbf_('select node from askcat_held')}
    check(soon_(lambda: not held_d()), 'sent, and on the server: the page holds its files no more')
    A.click('#attach-drive'); expect(row_d('shopping.txt')).to_be_visible(timeout=10_000); row_d('shopping.txt').click(); A.click('#drive-pick-ok'); check(soon_(lambda: held_d() == {mine_[1]}), 'a file waiting in the message box: held on the server')
    A.locator('#attached [data-file="shopping.txt"] button').last.click(); check(soon_(lambda: not held_d()), 'put aside: let go of')
    last_d = A.locator('#turns [data-mine]').last; last_d.hover(); A.locator('#turns [data-edit]').last.click(); A.fill('[data-editing] textarea', 'never mind those'); A.click('#edit-save'); A.wait_for_function("() => document.querySelector('#turns') && !document.querySelector('#turns[data-busy]')", timeout=20_000)
    left_ = lambda: A.evaluate('(id) => window.__askcatData()[id].left ?? []', cid_d)
    check(soon_(lambda: set(left_()) | set(srv_().get('left') or []) == set() or sorted(left_()) == sorted(srv_().get('left') or [])), f"an edit: what it took out, the same here and on the server ({len(left_())})")
    cut_d = A.evaluate('(id) => { const c = window.__askcatData()[id]; return [c.turns.flatMap((t) => t.files ?? []).map((f) => f.node), c.left ?? []] }', cid_d)
    check(set(mine_) <= set(cut_d[0]) | set(cut_d[1]) and soon_(lambda: set(mine_) <= told_d()), f'the picked files are the chat\'s still ({cut_d})')
    A.locator('[data-sonner-toast]').filter(has_text='Edited.').get_by_role('button', name='Undo').click(); check(soon_(lambda: not left_() and not srv_().get('left') and A.locator('#turns [data-file="paper.pdf"]').count() == 1), 'Undo: the turn back with its files, none left over')
    # a file deleted meanwhile (in dbcat, say): the chat says so
    gone_d = stored_('soon gone.txt', b'not for long', 'text/plain', root_)
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'turn', 'chat': cid_d, 'turn': {'id': 'gone-1', 'role': 'user', 'content': 'and that', 'at': int(time.time() * 1000), 'files': [{'node': gone_d, 'name': 'soon gone.txt', 'type': 'text/plain', 'size': 12}]}}}]}).raise_for_status()
    dbx_ = sq_.connect(next(pathlib.Path(data).glob('*.db')), timeout=10); dbx_.execute('delete from store_nodes where id = ?', (gone_d,)); dbx_.commit(); dbx_.close(); A.reload()
    expect(A.locator('#turns [data-file="soon gone.txt"][data-gone]')).to_contain_text('Deleted from the server', timeout=20_000); check(A.locator('#turns [data-gone]').count() == 1, 'a file that is gone: the chat says so, of that one alone'); shot(A, 'gone.png')
    # askcat's own: in My files, under AppData/askcat
    way_ = lambda q: [[p['name'] for p in n['path']] for n in boss.get('/api/askcat/store/find', params={'q': q}).json()['nodes']]; check([w[-2:] for w in way_('notes.txt') + way_('dot.png')] == [['AppData', 'askcat']] * 2, f"what's attached from this computer is put in AppData/askcat ({way_('notes.txt')})")
    # a file merged into one that was there goes by two ids in the chats: the Library has it once, and it opens by either
    old_d = 'f' * 24; dbw_ = __import__('sqlite3').connect(next(pathlib.Path(data).glob('*.db')), timeout=10); dbw_.execute('insert into store_alias (old, new) values (?, ?)', (old_d, mine_[1])); dbw_.commit(); dbw_.close()
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'turn', 'chat': cid_d, 'turn': {'id': 'old-id', 'role': 'user', 'content': 'and this', 'at': int(time.time() * 1000) + 5, 'files': [{'node': old_d, 'name': 'shopping.txt', 'type': 'text/plain', 'size': 14}]}}}]}).raise_for_status(); A.reload(); expect(A.locator('[data-turn=old-id] [data-file="shopping.txt"]')).to_be_visible(timeout=15_000)
    def lib_(): A.click('#library'); expect(A.locator('[role=menu]')).to_be_visible(); x = [r_ for r_ in A.locator('[role=menuitem]').all_inner_texts() if 'shopping' in r_]; A.keyboard.press('Escape'); expect(A.locator('[role=menu]')).to_have_count(0); return len(x)
    t_ = time.time()
    while lib_() != 1 and time.time() - t_ < 15: A.wait_for_timeout(200)
    check(lib_() == 1 and boss.get(f'/api/askcat/store/{old_d}').json()['name'] == 'shopping.txt', 'a file with an older id too: once in the Library, and found by either')
    A.locator(f'[data-chat="{was_chat}"]').first.click(); expect(A.locator('#turns [data-file="dot.png"]')).to_have_count(1, timeout=10_000); boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'del', 'id': cid_d}}]}).raise_for_status(); expect(A.locator(f'[data-chat="{cid_d}"]')).to_have_count(0, timeout=10_000)
    A.click('#model'); A.get_by_role('menuitemradio', name='tiny-1').click()
    check(True, 'My files opens to attach from (corecat\'s drive window)')
    A.click('#model')
    out_ = '[role=img][aria-label*="outside your server"]'
    check(A.get_by_role('menuitemradio', name='vis-1').locator(out_).count() == 0 and A.get_by_role('menuitemradio', name='tiny-1').locator(out_).count() == 0,
          'the model menu (corecat\'s, the windows\'): the server\'s own under This server, with no globe')
    sub_(A, 'OpenAI')
    check(A.get_by_role('menuitemradio', name='gpt-image-1').first.locator(out_).count() == 1,
          'a key\'s models in its company\'s submenu (OpenAI), each marked as run outside the server')
    A.get_by_role('menuitemradio', name='gpt-image-1').first.click()
    time.sleep(0.05)
    fading = A.evaluate("[document.querySelector('#drawing'), document.querySelector('#think')].filter(Boolean).map((e) => parseFloat(getComputedStyle(e).opacity))")
    expect(A.locator('#drawing')).to_be_visible(); expect(A.locator('#think')).to_have_count(0)
    check(any(0 < o < 1 for o in fading), f'switching to a picture model: "Reasoning" and "Makes a picture" cross-fade (opacities seen: {fading})')
    check(A.locator('#model [role=img]').count() == 0, 'and no marks beside the name picked: they are in the list')
    ask(A, 'a small cat')
    expect(A.locator('[data-answer] [data-picture] img').last).to_be_visible(timeout=15_000)
    made = [n for n in boss.get('/api/askcat/store/find', params={'q': 'small cat'}).json().get('nodes', [])]
    check(any(n['name'].endswith('a small cat.png') for n in made), f'a picture made by an image model, shown, and kept in askcat\'s Images ({[n["name"] for n in made]})')
    shot(A, '5-files-picture.png')
    # a sound, and a model that can't hear it: one that can answers, for this prompt
    A.click('#model'); A.get_by_role('menuitemradio', name='tiny-1').click()
    snd = pathlib.Path(tempfile.mkdtemp()) / 'hello.wav'; snd.write_bytes(b'RIFF\x24\x00\x00\x00WAVEfmt fake sound')
    A.set_input_files('#attach-input', str(snd)); expect(A.locator('#attached .animate-spin')).to_have_count(0, timeout=10_000)
    expect(A.locator('#other-model')).to_contain_text('vis-1 will answer this one: tiny-1 can’t take sounds.')
    ask(A, 'what is said?'); expect(A.locator('[data-instead=hear]')).to_have_text('vis-1 answered this one: tiny-1 can’t hear sounds.', timeout=15_000)
    over(A)
    check('input_audio' in FakeOllama.parts, f'a sound attached, a model that can\'t hear it: said beforehand who answers; sent to that one as sound ({FakeOllama.parts})')
    # the providers on the internet: the browser offline, then the provider itself unreachable: their rows off, marked; the server's own still on
    A.click('#model'); sub_(A, 'OpenAI'); A.get_by_role('menuitemradio', name='gpt-fake').first.click()
    A.context.set_offline(True); time.sleep(0.3)
    A.click('#model'); sub_(A, 'OpenAI')
    off_row = A.get_by_role('menuitemradio', name='gpt-fake').first
    check(off_row.get_attribute('data-disabled') is not None and 'Can’t be reached now' in off_row.inner_text()
          and A.get_by_role('menuitemradio', name='tiny-1').get_attribute('data-disabled') is None, 'the browser offline: the external models\' rows off and marked, the server\'s own still on')
    shut_(A)
    turns_before = A.locator('[data-mine]').count()
    ask(A, 'are you there?')
    expect(A.get_by_text('gpt-fake can’t be reached now')).to_be_visible()
    check(A.locator('[data-mine]').count() == turns_before, 'and the model picked offline: nothing sent, said why')
    A.context.set_offline(False); time.sleep(0.3)
    pathlib.Path(data, 'provider-down').write_text('')
    A.reload(); A.wait_for_selector('#chat-list')
    A.locator('[data-chat]').filter(has_text='with my key').first.click()
    A.click('#model'); sub_(A, 'OpenAI')
    expect(A.get_by_role('menuitemradio', name='gpt-fake').first).to_have_attribute('data-disabled', '', timeout=10_000)
    check('Can’t be reached now' in A.get_by_role('menuitemradio', name='gpt-fake').first.inner_text(), 'the provider itself unreachable (the server says so): its rows off and marked')
    shut_(A)
    pathlib.Path(data, 'provider-down').unlink()
    A.locator('[data-answer] [data-picture]').last.click(); expect(A.locator('#picture img')).to_be_visible()
    check(A.locator('#picture-download').count() == 1 and A.locator('#picture-save').inner_text() == 'Save to dbcat', 'a drawn picture opens large, with Download and Save to dbcat')
    A.keyboard.press('Escape'); expect(A.locator('#picture')).to_have_count(0)
    # the server's own picture server (sd-server): a picture model of the server's, slow to draw, no key
    A.click('#model'); A.get_by_role('menuitemradio', name='tiny-flux').click()
    expect(A.locator('#drawing')).to_be_visible()
    ask(A, 'a red fox')
    expect(A.locator('[data-drawing]')).to_be_visible()
    expect(A.locator('[data-answer] [data-picture]')).to_have_count(2, timeout=15_000)
    made = boss.get('/api/askcat/store/find', params={'q': 'red fox'}).json().get('nodes', [])
    check(any(n['name'].endswith('a red fox.png') for n in made), 'a picture from the server\'s own picture server: drawing shown, then the picture, kept in askcat\'s Images')

    # another browser of the account: locked there, opened with the vault password
    B = browse('ko-KR', 'dark')
    connect(B, 'boss'); B.wait_for_selector('#empty')
    settings_(B); B.wait_for_selector('#settings')
    B.locator('[data-provider=openai] [data-open-here]').click()
    B.wait_for_selector('#vault-password'); B.fill('#vault-password', VAULT); B.click('#vault-go')
    expect(B.locator('[data-provider=openai]')).to_contain_text('이 브라우저에서 사용 가능', timeout=10_000)
    check(True, 'another browser: the key opened there with the vault password (in Korean)')
    B.locator('#settings').get_by_role('button', name='닫기').last.click(); expect(B.locator('#settings')).to_have_count(0)
    B.click('#model'); expect(B.get_by_role('menuitemradio', name='tiny-flux')).to_be_visible(); expect(B.get_by_text('클라우드', exact=True)).to_be_visible(); B.keyboard.press('Escape')
    check(True, 'the picture model named by its model (tiny-flux), the external ones under 클라우드')
    settings_(B); B.wait_for_selector('#settings')
    shot(B, '5-other-browser-ko-dark.png')
    B.locator('#settings').get_by_role('button', name='닫기').last.click(); expect(B.locator('#settings')).to_have_count(0)

    # ---------- the chats in both browsers (sync) ----------
    expect(B.locator('[data-chat]')).to_have_count(3, timeout=15_000)
    check('About cats' in B.locator('#chat-list').inner_text(), "the other browser has the account's chats, by their names")
    B.locator('[data-chat]').filter(has_text='About cats').click()
    expect(B.locator('[data-answer] .answer').first).to_contain_text('Cats are curious', timeout=10_000)
    check(B.locator('[data-mine]').count() == 2, 'with their questions and answers')
    A.locator('#new-chat').click(); A.click('#model'); A.get_by_role('menuitemradio', name='tiny-1').click()
    ask(A, 'again from A')
    expect(A.locator('[data-answer] .answer').last).to_have_text('Again.', timeout=15_000)
    expect(B.locator('[data-chat]')).to_have_count(4, timeout=15_000)
    B.locator('[data-chat]').filter(has_text='again from A').click()
    expect(B.locator('[data-answer] .answer').last).to_have_text('Again.', timeout=15_000)
    check(True, 'a chat asked in one browser comes to the other, its answer once it is finished')
    B.locator('[data-chat]').filter(has_text='again from A').click(button='right'); B.get_by_role('menuitem', name='휴지통으로 이동').click()
    expect(A.locator('[data-chat]')).to_have_count(3, timeout=15_000)
    expect(A.locator('#trash-count')).to_have_text('1', timeout=15_000)
    check(True, 'moved to the trash in one browser: gone from the other\'s list, in its trash (synced)')
    A.click('#trash-row'); A.wait_for_selector('#trash')
    check(A.locator('[data-trashed] [data-left]').first.inner_text() == '30 days left', 'the trash: each with how long it\'s kept (30 days)')
    A.locator('[data-trashed]').first.locator('[data-restore]').click()
    expect(A.locator('#trash-empty')).to_be_visible(); A.locator('#trash').get_by_role('button', name='Close').last.click(); expect(A.locator('#trash')).to_have_count(0)
    expect(B.locator('[data-chat]')).to_have_count(4, timeout=15_000); check(True, 'restored from the trash: back in both browsers')
    B.locator('[data-chat]').filter(has_text='again from A').click(button='right'); B.get_by_role('menuitem', name='휴지통으로 이동').click()
    B.click('#trash-row'); B.locator('[data-trashed] [data-purge]').first.click(); B.locator('#confirm').get_by_role('button', name='완전히 삭제').click()
    expect(B.locator('#trash-empty')).to_be_visible(); B.locator('#trash').get_by_role('button', name='닫기').last.click(); expect(B.locator('#trash')).to_have_count(0)
    expect(A.locator('#trash-count')).to_have_count(0, timeout=15_000)
    check(A.locator('[data-chat]').count() == 3, 'deleted permanently from the trash (asked first): gone everywhere')

    # ---------- not an admin ----------
    C = browse()
    connect(C, 'ann'); C.wait_for_selector('#empty')
    settings_(C); C.wait_for_selector('#settings')
    C.wait_for_selector('#my-keys')
    check(C.locator('#open-server').count() == 0, 'not an admin: no Server settings')
    ann = httpx.Client(base_url=SRV); ann.post('/api/core/login', json={'username': 'ann', 'password': PASSWORD})
    check(ann.get('/api/askcat/admin').status_code == 403, 'and the server refuses its admin requests')

    # ---------- the chats are the server's: it started again, a new browser has them all ----------
    server.terminate(); server.wait(10); server = start_server()
    D = browse()
    connect(D, 'boss'); D.wait_for_selector('#empty')
    expect(D.locator('[data-chat]')).to_have_count(3, timeout=15_000)
    D.locator('[data-chat]').filter(has_text='About cats').click()
    expect(D.locator('[data-answer] .answer')).to_have_count(2, timeout=10_000)
    check('Cats are curious' in D.locator('[data-answer] .answer').first.inner_text() and D.locator('[data-mine]').count() == 2, 'the server started again: a new browser has every chat, every message')

    # ---------- the list: groups, dragging, favourites, picking several, search; a message edited into a branch ----------
    D.click('#new-group'); D.fill('[data-naming]', 'Work'); D.keyboard.press('Enter')
    group = D.locator('[data-kind=group]').filter(has_text='Work'); expect(group).to_have_count(1)
    gid = group.get_attribute('data-chat'); time.sleep(0.8)
    src = D.locator('[data-chat][data-kind=chat]').filter(has_text='About cats').first
    gb, sb = group.bounding_box(), src.bounding_box()
    D.mouse.move(sb['x'] + 40, sb['y'] + sb['height'] / 2); D.mouse.down()
    D.mouse.move(sb['x'] + 44, sb['y'] + sb['height'] / 2 + 8, steps=4); time.sleep(.3)
    gb = group.bounding_box()  # (measured after the lift: corecat 1.8.0-dev.5's rows make room as one is carried)
    D.mouse.move(gb['x'] + 60, gb['y'] + gb['height'] / 2, steps=12); time.sleep(.15); D.mouse.move(gb['x'] + 61, gb['y'] + gb['height'] / 2, steps=2); time.sleep(.3)
    D.mouse.up(); time.sleep(.6)
    expect(D.locator('[data-kind=group]').filter(has_text='Work').locator('svg').first).to_be_visible()
    def parent_of(page, title):
        return page.evaluate(f"(() => {{ const d = window.__askcatData(); const c = Object.values(d).find((x) => x.title === {json.dumps(title)}); return c ? (c.parent ?? null) : 'none' }})()")
    for _ in range(50):
        if parent_of(D, 'About cats') == gid: break
        time.sleep(0.1)
    check(parent_of(D, 'About cats') == gid, 'a chat dragged into a group')
    for _ in range(80):
        if parent_of(A, 'About cats') == gid: break
        time.sleep(0.1)
    check(parent_of(A, 'About cats') == gid, 'and it is there in the other browser too (synced)')
    D.locator('[data-chat]').filter(has_text='count to four').first.click(button='right'); D.get_by_role('menuitem', name='Add to favourites').click()
    expect(D.locator('#favourites')).to_contain_text('count to four'); check(True, 'a favourite, at the top')
    # a finger: held, then dragged (a chat into the group)
    T = browse(touch=True); connect(T, 'boss'); T.wait_for_selector('#empty')
    title = 'count to four'; row = T.locator('[data-chat][data-kind=chat]').filter(has_text=title).first; expect(row).to_be_visible(timeout=15_000)
    expect(T.locator('[data-kind=group]').filter(has_text='Work')).to_have_count(1); expect(T.locator('#favourites')).to_be_visible(); time.sleep(0.8)
    gb, rb = T.locator('[data-kind=group]').filter(has_text='Work').bounding_box(), row.bounding_box()
    cdp = T.context.new_cdp_session(T)
    x0, y0, x1, y1 = rb['x'] + 60, rb['y'] + rb['height'] / 2, gb['x'] + 60, gb['y'] + gb['height'] / 2
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x0, 'y': y0}]}); time.sleep(0.6)
    for k in range(1, 16):
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x0 + (x1 - x0) * k / 15, 'y': y0 + (y1 - y0) * k / 15}]}); time.sleep(0.03)
    time.sleep(0.2)
    # (the side's list stays where it was while a finger carries a row: corecat 1.8.0-dev.4's scroll-feel leaves a held finger alone)
    g2 = T.locator('[data-kind=group]').filter(has_text='Work').bounding_box()
    check(abs(g2['y'] - gb['y']) <= 1, f"the side's list stays put while a finger carries a row (moved {g2['y'] - gb['y']:.1f}px)")
    carrying = T.evaluate("document.documentElement.hasAttribute('data-dragging')")
    lit = T.locator('[data-drop-into]').count()
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []}); time.sleep(0.6)
    for _ in range(50):
        if parent_of(T, title) == gid: break
        time.sleep(0.1)
    check(carrying, 'a finger held on a chat: it is carried')
    check(parent_of(T, title) == gid, f'and dropped into a group ({title}; lit: {lit})')
    T.context.close()

    # search: across chats, then in the chat found
    D.click('#search'); D.fill('#chat-search', 'curious'); expect(D.locator('[data-found-chat]')).to_have_count(1)
    D.locator('[data-found-chat] button').click()
    expect(D.locator('#find-count')).to_have_text('1 found'); D.wait_for_function("() => [...(CSS.highlights.get('askcat-find') ?? [])].length === 1"); check(True, 'search across chats, the chat found opened with its words lit')
    D.keyboard.press('Escape'); D.click('#search-cancel'); expect(D.locator('#chat-found')).to_have_count(0)
    # the text's own menu: Ask about this
    D.locator('[data-answer] .answer').first.locator('strong').dblclick()
    D.locator('[data-answer] .answer').first.locator('strong').click(button='right'); D.get_by_role('menuitem', name='Ask about this').click()
    expect(D.locator('#quote')).to_contain_text('curious')
    check(True, "selected text's menu: Ask about this quotes it over the message box")
    D.get_by_role('button', name='Remove the quote').click()
    # my message edited: a branch, kept with the chat in a group of its branches
    D.locator('[data-mine]').first.hover(); D.locator('[data-edit]').first.click()
    D.fill('[data-editing] textarea', 'Tell me about dogs again'); D.click('#edit-branch')
    expect(D.locator('[data-kind=group] [class*=lucide-git-branch]')).to_have_count(1, timeout=10_000)
    expect(D.locator('[data-answer] .answer').last).to_have_text('Again.', timeout=15_000)
    expect(D.locator('#turns [data-mine]')).to_have_count(1); expect(D.locator('#chat-title').last).to_contain_text('About cats ('); check(True, 'my message edited: asked anew as a branch, in a group with the chat')
    # several picked, deleted together
    rows = D.locator('[data-chat][data-kind=chat]')
    D.wait_for_function("() => !document.querySelector('#chat-list [data-leaving]')")  # (the chat that went into its group with its branch: folded away)
    n_before = rows.count()
    rows.nth(0).click(); rows.nth(1).click(modifiers=['Control'])  # (Ctrl picks from the chat shown)
    expect(D.locator('[data-chat][data-picked]')).to_have_count(2)
    D.keyboard.press('Delete')
    check(rows.count() == n_before, 'Del is not the trash key (the apps\' shared key is D)')
    D.keyboard.press('d')
    expect(rows).to_have_count(n_before - 2, timeout=5_000); expect(D.locator('#trash-count')).to_have_text('2')
    check(True, 'two chats picked with Ctrl, moved to the trash together (D, no question)')
    D.keyboard.press('Control+z')
    expect(rows).to_have_count(n_before, timeout=5_000); check(D.locator('#trash-count').count() == 0, 'and Ctrl+Z brings both back')
    D.keyboard.press('Control+Shift+z'); expect(rows).to_have_count(n_before - 2, timeout=5_000)
    D.keyboard.press('Control+z'); expect(rows).to_have_count(n_before, timeout=5_000); check(True, 'Ctrl+Shift+Z redoes it, Ctrl+Z undoes it again')
    rows.nth(0).click(button='right'); D.wait_for_selector('[role=menuitem]')
    shown = D.locator('[role=menuitem] [data-shortcut]').all_inner_texts()
    trash_key = D.get_by_role('menuitem', name=re.compile('^Move to trash')).locator('[data-shortcut]').inner_text()
    D.keyboard.press('Escape')
    check({'Enter', 'F2', 'F', 'Ctrl+A', 'D'} <= set(shown) and 'Del' not in shown and trash_key == 'D', f"the chat's menu shows the apps' shared keys ({shown})")
    # Personal settings, told to the model; usage
    settings_(D, 'chats'); D.click('#open-personal'); D.wait_for_selector('#p-name:not([disabled])')
    D.fill('#p-name', 'Boss'); D.fill('#p-style', 'Short answers.'); D.click('#p-save'); expect(D.locator('#personal')).to_have_count(0)
    check(boss.get('/api/askcat/profile').json()['profile'] == {'name': 'Boss', 'style': 'Short answers.'} and D.locator('#settings').count() == 1, 'Personal settings kept on the server (over Settings, back to it)')
    D.keyboard.press('Escape')
    D.click('#usage-chip'); D.wait_for_selector('#usage')
    expect(D.locator('[data-usage="ollama/tiny-1"]').first).to_be_visible(); check(True, 'usage: by day and model, from the account row')
    expect(D.locator('#left [data-left=server]')).to_contain_text('requests this minute'); expect(D.locator('#left [data-left=openai]')).to_be_visible()
    check(True, "what's left: the server's limit; each provider, as far as it tells")
    shot(D, '6-usage.png'); D.keyboard.press('Escape')

    # ---------- a chat deleted permanently: the files askcat kept for it go too (an attached picture, a drawn one) ----------
    def names(q): return [n['name'] for n in boss.get('/api/askcat/store/find', params={'q': q}).json().get('nodes', [])]
    check('dot.png' in names('dot') and any('red fox' in x for x in names('red fox')), 'before: the attached picture and the drawn one are kept in askcat\'s space')
    D.locator('[data-chat]').filter(has_text='with my key').first.click(button='right'); D.get_by_role('menuitem', name='Move to trash').click()
    D.click('#trash-row'); D.locator('[data-trashed]').filter(has_text='with my key').locator('[data-purge]').click(); D.locator('#confirm').get_by_role('button', name='Delete permanently').click()
    for _ in range(50):
        if 'dot.png' not in names('dot'): break
        time.sleep(0.2)
    check('dot.png' not in names('dot') and not any('red fox' in x for x in names('red fox')), 'deleted permanently: its files askcat kept are gone too')
    D.locator('#trash').get_by_role('button', name='Close').last.click()

    # ---------- 1.0.0-dev.15: the conversation (seeded through sync: an account's chats as another browser left them) ----------
    def seed(chat, title, turns, *more, model='ollama/tiny-1'):
        ops = [{'k': 'chat', 'id': chat, 'title': title, 'model': model, 'at': turns[-1][2]}]
        ops += [{'k': 'turn', 'chat': chat, 'turn': {'id': f'{chat}-{i}', 'role': role, 'content': text, 'at': at, **({'model': model, 'took_ms': 2300} if role == 'assistant' else {})}} for i, (role, text, at) in enumerate(turns)]
        ops += more
        boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': f'{chat}-op-{i}', 'body': b} for i, b in enumerate(ops)]}).raise_for_status()


    T0 = int(time.time() * 1000) - 3_600_000
    BASEL = r'\sum_{n=1}^{\infty} \frac{1}{n^2} = \frac{\pi^2}{6}'
    seed('basel', 'Basel', [('user', 'Show me the Basel sum', T0), ('assistant', '\n'.join([f'Inline \\({BASEL}\\) and **bold** words.', '', f'\\[ {BASEL} \\]', '', '```bash', 'echo one line', '```', '', '```python', 'a = 1', 'b = 2', '```']), T0 + 1000)])
    seed('long', 'A long one', [(('user', f'Question {i}', T0 + i * 1000) if i % 2 == 0 else ('assistant', f'Answer {i}. ' + 'Some words of it. ' * 30, T0 + i * 1000)) for i in range(24)],
         {'k': 'milestone', 'chat': 'long', 'turn': 'long-0', 'at': T0, 'line': 'where it began'}, {'k': 'milestone', 'chat': 'long', 'turn': 'long-12', 'at': T0 + 12000, 'line': 'the middle part'})
    seed('gone', 'Its model is gone', [('user', 'hi', T0), ('assistant', 'Hello.', T0 + 1000)], model='ollama/taken-off')
    E = browse(languages=['en-US', 'ko-KR', 'ko'])
    check(E.evaluate('navigator.languages').count('ko-KR') == 1 and E.locator('#welcome h1').inner_text() == 'Connect your server', 'an English browser that lists Korean after it: English (its first language decides, as in the other apps)')
    connect(E, 'boss'); E.context.grant_permissions(['clipboard-read', 'clipboard-write'])
    E.wait_for_selector('#empty')
    E.locator('#greeting').click(button='right'); E.wait_for_timeout(150)
    check(E.locator('[role=menu]').count() == 0, 'a new, empty chat: no conversation menu')
    clip = lambda: E.evaluate('navigator.clipboard.readText()')
    go_to = lambda title: E.locator('[data-chat]').filter(has_text=title).first.click()

    # opened: one fades over the other, the name too
    go_to('Basel'); expect(E.locator('#turns .katex-display')).to_have_count(1)
    E.evaluate("""() => { window.__both = 0; const look = () => { const n = document.querySelectorAll('[data-scroller] [data-turn]'), boxes = new Set([...n].map((e) => e.closest('[data-scroller]'))), names = document.querySelectorAll('header button.truncate').length; if (boxes.size > 1 && names > 1) window.__both++; requestAnimationFrame(look) }; look() }""")
    go_to('Its model is gone'); expect(E.locator('#turns')).to_contain_text('Hello.'); expect(E.locator('header button.truncate')).to_have_count(1)
    check(E.evaluate('window.__both') >= 2, 'another chat opened: its conversation and its name fade in over the last')
    expect(E.locator('#model')).to_have_text('tiny-1')
    check(True, "a chat whose model was taken off the server: the server's default instead")
    go_to('Basel'); expect(E.locator('#turns .katex-display')).to_have_count(1)

    # maths: small parts small (the styles are those of the KaTeX that draws: 0.18 named its sizes .katex-sizing, once .sizing), a block a block
    sizes = E.evaluate("""() => [...document.querySelectorAll('#turns .katex-html')].map((k) => { const base = parseFloat(getComputedStyle(k).fontSize), small = [...k.querySelectorAll('.katex-sizing')].map((s) => parseFloat(getComputedStyle(s).fontSize) / base); return [Math.max(...small), small.length] })""")
    check(len(sizes) == 2 and all(s[0] < 0.8 and s[1] >= 3 for s in sizes), f'the Basel sum, in a line and as a block: its limits, powers and fractions small as they should be ({sizes})')
    bold, plain = E.evaluate("[getComputedStyle(document.querySelector('#turns strong')), getComputedStyle(document.querySelector('#turns .answer'))].map((s) => s.color)")
    check(bold == plain, 'bold words: bold, no colour of their own')
    E.locator('#turns .katex-display .katex').click(button='right'); E.get_by_role('menuitem', name='Copy as LaTeX').click(); E.wait_for_function('() => navigator.clipboard.readText().then((x) => x.startsWith("\\\\sum"))')
    check(clip().strip() == BASEL, "a formula's menu: Copy as LaTeX")
    E.evaluate('navigator.clipboard.writeText("")'); E.locator('#turns .answer p').first.click(click_count=3, position={'x': 6, 'y': 6})
    check('Inline' in E.evaluate('getSelection().toString()'), f"the line picked ({E.evaluate('getSelection().toString()')!r})")
    E.keyboard.press('Control+c'); E.wait_for_function('() => navigator.clipboard.readText().then((x) => x.length > 0)')
    check(clip().startswith(f'Inline ${BASEL}$') and clip().count('sum') == 1 and '∑' not in clip(), f'words picked with a formula, copied: the formula once, as its LaTeX (task 57, N7: "(𝑟 r)") ({clip()!r})')
    E.evaluate('getSelection().removeAllRanges()')
    mids = E.evaluate("""() => [...document.querySelectorAll('#turns [data-code]')].map((c) => { const r = c.getBoundingClientRect(), b = c.querySelector('[data-copy-code]').getBoundingClientRect(); return [Math.abs((b.top + b.bottom) / 2 - (r.top + r.bottom) / 2), b.top - r.top, r.right - b.right] })""")
    E.locator('#turns [data-copy-code]').nth(1).click(); E.wait_for_function('() => navigator.clipboard.readText().then((x) => x.startsWith("a = 1"))')
    check(mids[0][0] < 1.5 and mids[1][1] < 12 and mids[1][2] < 12 and clip() == 'a = 1\nb = 2', f'code: Copy at the top right, in the middle of a single line ({mids})')

    # the menus: a question's, an answer's; Info; Copy
    rows = lambda: [x.split('\n')[0].strip() for x in E.locator('[role=menuitem]').all_inner_texts()]
    E.locator('#turns [data-mine]').click(button='right'); E.wait_for_selector('[role=menuitem]'); mine = rows(); E.keyboard.press('Escape'); expect(E.locator('[role=menu]')).to_have_count(0)
    E.locator('#turns .answer p').first.click(button='right'); E.wait_for_selector('[role=menuitem]'); theirs = rows()
    check([re.sub(r'(Ctrl\+.|I)$', '', x).strip() for x in mine] == ['Edit', 'New branch', 'Go back to here', 'Make a milestone', 'Copy', 'Select all'] and [re.sub(r'(Ctrl\+.|\bI)$', '', x).strip() for x in theirs] == ['Info', 'Regenerate', 'Make a milestone', 'Copy', 'Copy as Markdown', 'Select all'], f'a question and an answer have menus of their own ({mine}, {theirs})')
    E.get_by_role('menuitem', name='Info').click(); card = E.locator('[data-info-card]'); expect(card).to_be_visible()
    check(all(x in card.inner_text() for x in ('tiny-1', 'Written', '2.3 s')), f'Info: the model, when, how long ({card.inner_text()!r})')
    E.keyboard.press('Escape'); expect(card).to_have_count(0)
    E.locator('#turns [data-info]').hover(); expect(card).to_be_visible(); E.mouse.move(5, 5); expect(card).to_have_count(0); check(True, 'and as the pointer rests on its (i)')
    E.locator('#turns .answer p').first.click(button='right'); E.get_by_role('menuitem', name='Copy as Markdown').click(); E.wait_for_function('() => navigator.clipboard.readText().then((x) => x.includes("**bold**"))')
    E.locator('#turns [data-copy]').click(); E.wait_for_function('() => navigator.clipboard.readText().then((x) => !x.includes("**") && x.includes("bold words"))')
    check('$$' in clip() and 'echo one line' in clip(), 'Copy: as it reads (formulas as LaTeX); Copy as Markdown: as it was written')
    before = E.evaluate("document.querySelector('#chat-title').getBoundingClientRect().top"); E.locator('#chat-title').hover(); E.wait_for_timeout(300)
    check(E.evaluate("document.querySelector('#chat-title').getBoundingClientRect().top") == before, "the chat's name stays put as the pointer's on it")

    # Ask about this: a chip over the box, sent as a quote
    E.locator('#turns strong').dblclick(); E.locator('#turns strong').click(button='right'); E.get_by_role('menuitem', name='Ask about this').click()
    expect(E.locator('#quote')).to_contain_text('bold'); check(E.locator('#ask').input_value() == '', 'Ask about this: quoted over the message box, not in it')
    E.get_by_role('button', name='Remove the quote').click(); expect(E.locator('#quote')).to_have_count(0)
    E.locator('#turns strong').dblclick(); E.locator('#turns strong').click(button='right'); E.get_by_role('menuitem', name='Ask about this').click()
    expect(E.locator('#quote')).to_contain_text('bold'); ask(E, 'what again?'); expect(E.locator('#turns [data-quote]')).to_have_text('bold'); over(E)
    check(FakeOllama.last['messages'][-1]['content'] == '> bold\n\nwhat again?' and E.locator('#quote').count() == 0, 'and sent with the question as a quote')

    # edited: the bubble grows into the editor; Cancel; Edit drops what came after and asks again there
    E.evaluate("""() => { window.__w = []; const look = () => { const e = document.querySelector('#turns [data-turn="basel-0"] [data-editing], #turns [data-turn="basel-0"] [data-mine]'); if (e) window.__w.push(Math.round(e.getBoundingClientRect().width)); requestAnimationFrame(look) }; look() }""")
    E.locator('#turns [data-mine]').first.hover(); E.locator('#turns [data-edit]').first.click(); expect(E.locator('[data-editing] textarea')).to_have_value('Show me the Basel sum')
    E.wait_for_function("() => { const w = window.__w; return w.length > 4 && w.at(-1) === w.at(-2) && w.at(-1) === w.at(-4) && w.at(-1) > w[0] + 100 }")
    check(len(set(E.evaluate('window.__w'))) >= 5 and E.locator('[data-edit-buttons] button').all_inner_texts() == ['Cancel', 'New branch', 'Edit'], 'editing: the bubble grows into the editor; Cancel, New branch, Edit')
    E.evaluate('window.__w = []'); E.click('#edit-cancel'); expect(E.locator('[data-editing]')).to_have_count(0)
    E.wait_for_function("() => { const w = window.__w; return new Set(w).size >= 5 && w.at(-1) === w.at(-4) }"); check(True, 'and shrinks back on Cancel')
    E.locator('#turns [data-mine]').first.hover(); E.locator('#turns [data-edit]').first.click(); E.fill('[data-editing] textarea', 'once again please'); E.click('#edit-save')
    expect(E.locator('#turns [data-mine]')).to_have_text(['once again please']); expect(E.locator('#turns .answer')).to_have_text(['Again.'], timeout=15_000)
    check(E.evaluate('() => Intl.DateTimeFormat().resolvedOptions().timeZone') in FakeOllama.raw[-1].split(']')[0] and FakeOllama.raw[-1].startswith('[Time: ') and '[Time' not in E.locator('#turns').inner_text(), f'the model is told the time where the person is; none of it on the page ({FakeOllama.raw[-1][:90]})')
    check([m['content'] for m in FakeOllama.last['messages'] if m['role'] != 'system'] == ['once again please'], 'Edit: the conversation after it dropped, asked again from there, in the same chat')

    # reasoning at a level, as the provider takes it; no tooltip
    E.click('#model'); E.get_by_role('menuitemradio', name='vis-1').click(); E.click('#think'); E.locator('[data-level-pick=high]').click(); expect(E.locator('#think')).to_have_attribute('data-level', 'high'); ask(E, 'again'); expect(E.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000)
    over(E); check(level_sent(FakeOllama.last) == 'high', 'and the level is sent as the model takes it')

    # a long one: opened at its end; its bar at its column's edge; the head's shadow; milestones beside the bar
    go_to('A long one'); expect(E.locator('#turns [data-turn]')).to_have_count(24)
    el = "document.querySelector('#turns').closest('[data-scroller]')"
    E.wait_for_function(f"() => {{ const e = {el}; return e.scrollHeight - e.clientHeight - e.scrollTop < 2 }}")
    bar, col, win = E.evaluate(f"() => {{ const e = {el}; return [e.parentElement.querySelector('[data-scroll-thumb]').getBoundingClientRect().right, document.querySelector('#turns').getBoundingClientRect().right, innerWidth] }}")
    check(21 <= bar - col <= 161 and win - bar > 20 and E.locator('header[data-under]').count() == 1, f"a long chat: its bar at the column's right edge, some room beside ({bar}, column {col}, window {win}); a shadow under the head")
    track = E.locator('#milestones').bounding_box(); check(E.locator('#milestones [data-milestone]').count() == 2, 'its milestones ticked along the bar')
    on_mark = lambda p, turn: (lambda b: p.mouse.move(b['x'] + b['width'] / 2, b['y'] + b['height'] / 2))(p.locator(f'[data-milestone="{turn}"]').bounding_box())
    on_mark(E, 'long-0'); expect(E.locator('#milestone-card').last).to_contain_text('where it began')
    on_mark(E, 'long-12'); expect(E.locator('#milestone-card').last).to_contain_text('the middle part'); check(True, 'and the pointer on one tells its date and what it was about')
    E.mouse.move(400, 300); expect(E.locator('#milestone-card')).to_have_count(0)

    # asked there: what was there slides up; scrolled up while it's written, it stays; the button goes down again
    E.evaluate(f"() => {{ window.__tops = []; const look = () => {{ const e = {el}; window.__tops.push([e.scrollTop, e.scrollHeight - e.clientHeight]); window.__frame = requestAnimationFrame(look) }}; look() }}")
    ask(E, 'a lengthy one'); expect(E.locator('#turns .answer').last).to_contain_text('line 12', timeout=15_000)
    tops = E.evaluate('window.__tops'); steps_ = [b[0] - a[0] for a, b in zip(tops, tops[1:])]
    check(sum(s > 0.5 for s in steps_) > 12 and max(steps_) < 45 and min(steps_) > -1, f'asked: the conversation slides up, never jumping (its largest step {max(steps_):.0f}px)')
    E.evaluate('cancelAnimationFrame(window.__frame)'); E.mouse.move(600, 300); E.mouse.wheel(0, -500); expect(E.locator('#to-end')).to_be_visible(); E.wait_for_function(f"(n) => {{ const e = {el}; window.__at = window.__at ?? e.scrollTop; return document.querySelectorAll('#turns .answer').length && [...document.querySelectorAll('#turns .answer')].at(-1).innerText.includes('line 30') }}", arg=0)
    held = E.evaluate(f"() => {{ const e = {el}; return e.scrollHeight - e.clientHeight - e.scrollTop }}"); check(held > 300, f'scrolled up while it is written: it stays there ({held:.0f}px from the end)')
    E.click('#to-end'); E.wait_for_function(f"() => {{ const e = {el}; return e.scrollHeight - e.clientHeight - e.scrollTop < 4 }}"); expect(E.locator('#to-end')).to_have_count(0); over(E); check(True, 'and the button goes back to the end')

    # the search at the head of the side: grows over the name, and back
    w0 = E.locator('#search').bounding_box()['width']; E.click('#search'); E.wait_for_function("() => document.querySelector('#search').getBoundingClientRect().width > 150"); expect(E.locator('#chat-search')).to_be_focused()
    E.fill('#chat-search', 'middle'); E.fill('#chat-search', 'Question 4'); expect(E.locator('[data-found-chat]')).to_have_count(1); E.click('#search-cancel')
    E.wait_for_function(f"() => Math.abs(document.querySelector('#search').getBoundingClientRect().width - {w0}) < 1"); expect(E.locator('#chat-found')).to_have_count(0); check(w0 < 40, 'the search: a glass beside the name, grown into a field, and back on Cancel')

    # the files of this chat, to mention again
    doc = pathlib.Path(tempfile.mkdtemp()) / 'plan.txt'; doc.write_text('The plan.'); check(E.locator('#library').count() == 0, 'no files in the chat: no library button')
    E.set_input_files('#attach-input', str(doc)); expect(E.locator('#attached .animate-spin')).to_have_count(0, timeout=10_000); expect(E.locator('#attached [data-file="plan.txt"]')).to_be_visible(); ask(E, 'again, with it'); expect(E.locator('#library')).to_be_visible()
    over(E); E.click('#library'); E.get_by_role('menuitem', name='plan.txt').click(); expect(E.locator('#attached [data-file="plan.txt"]')).to_be_visible(); check(True, "the chat's files: one mentioned again")

    # the light model (a fake): none of its things till the admin sets it; then a name, what to ask next, milestones
    E.locator('#new-chat').click(); E.wait_for_selector('#empty'); ask(E, 'again tell me'); expect(E.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); over(E)
    quiet = FakeOllama.light; conf_ = pathlib.Path(data, 'config.toml'); kept_conf = conf_.read_text(); conf_.write_text(kept_conf.rstrip('\n') + '\nlight_model = "light-1"\n')
    E.locator('#new-chat').click(); E.wait_for_selector('#empty'); ask(E, 'again about tea'); expect(E.locator('#followups button')).to_have_text(['Which tea is best?', 'Tell me how hot'], timeout=20_000)
    expect(E.locator('#chat-title').last).to_contain_text('Tea time', timeout=10_000); expect(E.locator('#chat-list')).to_contain_text('Tea time'); expect(E.locator('[data-milestone]')).to_have_count(1, timeout=15_000)
    check(quiet == 0, 'the light model: unset, nothing of it; set, the chat named, two questions to go on with, a milestone')
    E.locator('#followups button').first.click(); expect(E.locator('#turns [data-mine]').last).to_have_text('Which tea is best?'); check(True, 'and a question of those pressed is asked')
    over(E); conf_.write_text(kept_conf)

    # settings: the settings file's editor grows; About's privacy words
    settings_(E); E.wait_for_selector('#my-keys'); E.locator('#add-key-open').click(); E.get_by_role('button', name='Provider').click(); E.get_by_role('menuitemradio', name='Anthropic (Claude)').click()
    E.click('#open-server'); E.wait_for_selector('#edit-settings'); E.evaluate("() => { window.__h = []; const look = () => { const e = document.querySelector('#settings-file'); window.__h.push(e ? Math.round(e.closest('.overflow-hidden.-mx-1').getBoundingClientRect().height) : 0); requestAnimationFrame(look) }; look() }")
    E.click('#edit-settings'); E.wait_for_function("() => window.__h.length > 10 && window.__h.at(-1) > 150 && window.__h.at(-1) === window.__h.at(-5)"); grew = len(set(E.evaluate('window.__h'))); E.evaluate('window.__h = []'); E.click('#edit-settings'); expect(E.locator('#settings-file')).to_have_count(0)
    check(grew >= 5 and len(set(E.evaluate('window.__h'))) >= 5, "the settings file's editor grows and shrinks, what's below it going along")
    E.keyboard.press('Escape'); expect(E.locator('#server')).to_have_count(0); E.keyboard.press('Escape'); expect(E.locator('#settings')).to_have_count(0)
    E.click('#side-about'); check(E.locator('#about').get_by_role('link', name='askcat.ghyeok.com/privacy').count() == 1, 'About: the privacy page by its address, as the other apps'); E.keyboard.press('Escape')

    # kept in this browser by IndexedDB; what an older askcat kept in localStorage is taken over
    was = E.evaluate("""async () => { const d = await new Promise((ok) => { const r = indexedDB.open('askcat', 1); r.onsuccess = () => ok(r.result) }), s = d.transaction('kv').objectStore('kv'), get = (k) => new Promise((ok) => { const r = s.get(k); r.onsuccess = () => ok(r.result) })
      const [chats, kept] = await Promise.all([get('chats'), get('kept')]); localStorage.setItem('askcat:chats', JSON.stringify(chats)); localStorage.setItem('askcat:sync', JSON.stringify(kept))
      await new Promise((ok) => { const t = d.transaction('kv', 'readwrite'); t.objectStore('kv').clear(); t.oncomplete = ok }); return Object.keys(chats).length }""")
    E.reload(); E.wait_for_function(f"() => window.__askcatData && Object.keys(window.__askcatData()).length >= {was}", timeout=15_000)
    check(was > 4 and E.evaluate("localStorage.getItem('askcat:chats')") is None and E.evaluate("window.__askcatKept().then((x) => Object.keys(x).length)") >= was, f'the chats an older askcat kept in localStorage, taken over into IndexedDB ({was})')

    # ---------- the welcome in the middle; each chat at an address of its own, and where it was being read ----------
    E.locator('#new-chat').click(); E.wait_for_selector('#empty')
    MIDDLE = "() => { const e = document.querySelector('#empty').getBoundingClientRect(), top = document.querySelector('header').getBoundingClientRect().bottom, end = document.querySelector('#composer').getBoundingClientRect().top; return Math.abs((e.top + e.bottom) / 2 - (top + end) / 2) }"
    offs = []
    for size in ({'width': 1200, 'height': 780}, {'width': 390, 'height': 720}):
        E.set_viewport_size(size)
        for words in ('', 'one\ntwo\nthree\nfour\nfive'):
            E.fill('#ask', words); E.wait_for_function(f"() => {{ const n = ({MIDDLE})(); window.__m = (window.__m ?? []).concat(n).slice(-6); return window.__m.length > 5 && window.__m.every((x) => Math.abs(x - n) < 0.05) }}")
            offs.append(round(E.evaluate(MIDDLE), 1)); E.evaluate('window.__m = []')
    check(max(offs) <= 2, f'a new chat: the welcome in the middle between the head and the message box, on a computer and a phone, the box small or grown (off by {offs})')
    E.set_viewport_size({'width': 1200, 'height': 780}); E.fill('#ask', '')
    where = lambda: E.evaluate('location.hash')
    SC = "document.querySelector('#turns').closest('[data-scroller]')"
    LEFT = f"(() => {{ const e = {SC}; return e.scrollHeight - e.clientHeight - e.scrollTop }})()"
    topof = lambda turn: E.evaluate(f"document.querySelector('#turns [data-turn=\"{turn}\"]').getBoundingClientRect().top - {SC}.getBoundingClientRect().top")

    # a new chat gets its address with its first message, the same elements all along; Back and Forward go between chats
    check(where() == '', 'the new chat screen: no id in the address')
    steps_n = E.evaluate('history.length'); ask(E, 'again, a new one'); E.wait_for_selector('#turns [data-mine]'); E.evaluate("document.querySelector('#turns').dataset.mark = 'same'")
    expect(E.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); fresh_id = where()
    check(re.fullmatch(r'#chat/[\w-]{36}', fresh_id) is not None and E.evaluate('history.length') == steps_n and E.locator('#turns').get_attribute('data-mark') == 'same', f'its first message: its id in the address, no new step, nothing drawn anew ({fresh_id})')
    go_to('A long one'); expect(E.locator('#turns [data-turn="long-3"]')).to_have_count(1); check(where() == '#chat/long' and E.evaluate('history.length') > steps_n, 'another chat opened: its own address, a step of the history')
    E.go_back(); expect(E.locator('#turns')).to_contain_text('again, a new one'); check(where() == fresh_id, 'Back: the chat before'); E.go_forward(); expect(E.locator('#turns [data-turn="long-3"]')).to_have_count(1); check(where() == '#chat/long', 'Forward: on again')
    settings_(E); E.wait_for_selector('#settings'); E.keyboard.press('Escape'); expect(E.locator('#settings')).to_have_count(0); check(where() == '#chat/long', 'a dialog opened and closed: the same chat')

    # reloaded: the same chat, the same message at the same height; at its end, its end (and an answer being written followed on)
    E.locator('#to-end').click() if E.locator('#to-end').count() else None
    E.wait_for_function(f'() => {LEFT} < 4'); E.mouse.move(600, 300); E.mouse.wheel(0, -2200); E.wait_for_function(f"() => {LEFT} > 900 && JSON.parse(localStorage.getItem('askcat:places') ?? '{{}}').long?.turn")
    E.wait_for_function(f"() => {{ const e = {SC}; const same = window.__t === e.scrollTop; window.__t = e.scrollTop; window.__n = same ? (window.__n ?? 0) + 1 : 0; return window.__n > 20 }}")
    kept_at = E.evaluate("JSON.parse(localStorage.getItem('askcat:places')).long"); was_at = topof(kept_at['turn'])
    E.add_init_script(f"window.__seen = []; (function look() {{ const r = document.querySelector('#turns [data-turn=\"{kept_at['turn']}\"]'); if (r) window.__seen.push(Math.round(r.getBoundingClientRect().top - r.closest('[data-scroller]').getBoundingClientRect().top)); requestAnimationFrame(look) }})()")
    E.reload(); E.wait_for_selector(f"#turns [data-turn=\"{kept_at['turn']}\"]"); E.wait_for_function('() => window.__seen.length > 40')
    seen_at = E.evaluate('window.__seen'); check(where() == '#chat/long' and all(abs(y - was_at) <= 2 for y in seen_at), f'reloaded in the middle of a chat: the same message at the same height from its first frame ({was_at:.0f}px; seen {min(seen_at)} to {max(seen_at)})')
    E.set_viewport_size({'width': 700, 'height': 780}); E.reload(); E.wait_for_selector(f"#turns [data-turn=\"{kept_at['turn']}\"]"); E.wait_for_function('() => window.__seen.length > 20')
    check(abs(topof(kept_at['turn']) - was_at) <= 40, 'and in a narrower window, its rows taller: the same message still'); E.set_viewport_size({'width': 1200, 'height': 780})
    E.click('#to-end'); E.wait_for_function(f"() => {LEFT} < 4 && JSON.parse(localStorage.getItem('askcat:places')).long?.end")
    ask(E, 'a lengthy one'); expect(E.locator('#turns .answer').last).to_contain_text('line 5', timeout=15_000)
    E.reload(); expect(E.locator('#turns .answer').last).to_contain_text('line 59', timeout=25_000); over(E); E.wait_for_function(f'() => {LEFT} < 4')
    check(E.locator('#to-end').count() == 0 and E.locator('#turns [data-error]').count() == 0, 'reloaded at the end while an answer is written: it goes on being written, and followed')

    # an id that's no chat of the account's; one in its trash; a touch screen's Back
    E.evaluate("location.hash = '#chat/no-such-chat'"); expect(E.get_by_text('That chat isn’t here any more.')).to_be_visible(timeout=10_000); expect(E.locator('#empty')).to_be_visible(); check(where() == '', "an id that's no chat here: the new chat screen, why, and the address cleared")
    go_to('Its model is gone'); expect(E.locator('#turns')).to_contain_text('Hello.'); E.locator('#turns .answer').click(); E.keyboard.press('d'); E.wait_for_timeout(300); check(E.locator('#empty').count() == 0 and where() == '#chat/gone', 'D in the conversation: nobody\'s, the chat shown as it was')
    E.locator('[data-chat=gone]').first.click(button='right'); E.wait_for_selector('[role=menu]'); E.keyboard.press('d'); expect(E.locator('#empty')).to_be_visible(); check(where() == '', 'the chat shown moved to the trash from its row: out of the address')
    for _ in range(100):  # (sent to the server before the page goes)
        if any(o['body'].get('k') == 'trash' and o['body'].get('id') == 'gone' for o in boss.get('/api/askcat/sync/ops', params={'after': 0}).json().get('ops', [])): break
        time.sleep(0.1)
    E.goto('about:blank'); E.goto(home + '#chat/gone'); expect(E.get_by_text('That chat is in the trash.')).to_be_visible(timeout=15_000); check(where() == '', 'its address opened: in the trash, said so')
    P = browser.new_context(locale='en-US', viewport={'width': 390, 'height': 760}, has_touch=True, is_mobile=True); P.add_init_script(f"if (top === self && location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})")
    P = P.new_page(); P.goto(home + '#chat/basel'); P.wait_for_selector('#connect'); connect(P, 'boss'); expect(P.locator('#turns')).to_contain_text('once again please', timeout=15_000)
    check(P.evaluate('location.hash') == '#chat/basel', 'signed out at a chat\'s address: kept through the sign-in, and opened')
    P.get_by_role('button', name='Menu').tap(); P.locator('[data-chat]').filter(has_text='A long one').tap(); expect(P.locator('#turns [data-turn="long-3"]')).to_have_count(1); expect(P.locator('[data-drawer]')).to_have_count(0)
    P.wait_for_function('() => history.state?.["corecat-over"] > 0'); P.evaluate('history.back()'); expect(P.locator('#turns')).to_contain_text('once again please'); P.wait_for_function("() => location.hash === '#chat/basel'"); check(True, "a phone's Back: the chat before")
    P.context.close()

    # ---------- 1.0.0-dev.16: an edit undone and done again, the same in another browser ----------
    import hashlib
    raw_ = b'kept with the question'; h_ = hashlib.sha256(raw_).hexdigest()
    up_ = boss.post('/api/askcat/store/uploads', json={'name': 'kept.txt', 'size': len(raw_), 'type': 'text/plain', 'blocks': [[h_, len(raw_)]], 'sha256': h_}).json()
    if up_.get('missing'): boss.put(f"/api/askcat/store/uploads/{up_['upload']}/blocks/{h_}", content=raw_, headers={'Content-Type': 'application/octet-stream'}).raise_for_status()
    node_ = boss.post(f"/api/askcat/store/uploads/{up_['upload']}/done", json={}).json()['id']
    seed('ed', 'To be edited', [('user', 'first question', T0), ('assistant', 'First answer.', T0 + 1000), ('user', 'second question', T0 + 2000), ('assistant', 'Second answer.', T0 + 3000), ('user', 'third question', T0 + 4000), ('assistant', 'Third answer.', T0 + 5000)],
         {'k': 'turn', 'chat': 'ed', 'turn': {'id': 'ed-2', 'role': 'user', 'content': 'second question', 'quote': 'First answer', 'at': T0 + 2000, 'files': [{'node': node_, 'name': 'kept.txt', 'type': 'text/plain', 'size': len(raw_), 'own': True}]}},
         {'k': 'milestone', 'chat': 'ed', 'turn': 'ed-2', 'at': T0 + 2000, 'line': 'the second part'}, {'k': 'followups', 'chat': 'ed', 'turn': 'ed-5', 'items': ['And a fourth?', 'Or a fifth?']})
    F = browse(); connect(F, 'boss'); F.wait_for_function("() => window.__askcatData().ed?.followups")
    ALL = "const c = window.__askcatData().ed; const all = JSON.stringify([c.turns.map((t) => [t.id, t.content, t.quote ?? '', (t.files ?? []).map((f) => f.node), !!t.stopped]), c.milestones ?? [], c.followups && c.turns.some((t) => t.id === c.followups.turn) ? c.followups : null]);"
    state = lambda page: page.evaluate(f'() => {{ {ALL} return all }}')
    same_in = lambda want: [p.wait_for_function(f'(want) => {{ {ALL} return all === want }}', arg=want, timeout=15_000) for p in (E, F)]
    shown = lambda: E.locator('#turns [data-mine]').all_inner_texts()
    blur = lambda: E.evaluate('() => document.activeElement?.blur()')
    def edit_(turn, words):
        E.locator(f'#turns [data-turn="{turn}"] [data-mine]').hover(); E.locator(f'#turns [data-turn="{turn}"] [data-edit]').click(); E.fill('[data-editing] textarea', words); E.keyboard.press('Enter')
    done_ = lambda said='Again.': (expect(E.locator('#turns .answer').last).to_have_text(said, timeout=15_000), over(E), E.wait_for_function("() => window.__askcatData().ed.turns.at(-1).took_ms"))
    go_to('To be edited'); expect(E.locator('#turns [data-turn]')).to_have_count(6); ORIG = state(E); same_in(ORIG)

    # edited; undone from its notice: the question, its file and quote, its answer and all after it, as they were; done again
    edit_('ed-2', 'again, the second'); done_('It is unknown.');  # (what the fake says to a file)
    EDITED = state(E); same_in(EDITED)
    check('ed-2' not in EDITED and 'ed-5' not in EDITED and boss.get(f'/api/askcat/store/{node_}').status_code == 200, 'a question edited: what came after it out, its file kept')
    E.locator('[data-sonner-toast]').filter(has_text='Edited.').get_by_role('button', name='Undo').click(); same_in(ORIG)
    expect(E.locator('#turns [data-file="kept.txt"]')).to_be_visible(); expect(E.locator('#turns [data-quote]')).to_have_text('First answer'); expect(E.locator('#followups button')).to_have_count(2)
    check(E.locator('#turns [data-turn]').count() == 6 and boss.get(f'/api/askcat/store/{node_}').status_code == 200, 'Undo on its notice: the conversation as it was, with its file, quote, milestone and what to ask next, in both browsers')
    E.keyboard.press('Control+Shift+z'); same_in(EDITED); check(shown()[-1].endswith('again, the second'), 'Ctrl+Shift+Z: the edited one again, with its answer')
    E.fill('#ask', 'some words'); E.keyboard.press('Control+z'); check(state(E) == EDITED, 'Ctrl+Z while typing is the field\'s own'); E.fill('#ask', ''); blur()
    E.keyboard.press('Control+z'); same_in(ORIG); check(True, 'and Ctrl+Z: as it was')

    # undone while its answer is being written: stopped, and nothing of it comes in after
    edit_('ed-4', 'a lengthy one'); expect(E.locator('#turns .answer').last).to_contain_text('line 3', timeout=15_000); late = E.evaluate('() => window.__askcatData().ed.turns.at(-1).id')
    E.keyboard.press('Control+z'); same_in(ORIG); over(E)
    def ops_of(turn): return [o for o in boss.get('/api/askcat/sync/ops', params={'after': 0}).json().get('ops', []) if o['body'].get('k') == 'turn' and o['body']['turn'].get('id') == turn]
    for _ in range(100):
        if ops_of(late): break
        time.sleep(0.1)
    boss.post('/api/askcat/sync/ops', json={'device': 'late', 'ops': [{'id': 'late-f', 'body': {'k': 'followups', 'chat': 'ed', 'turn': late, 'items': ['Late?']}}, {'id': 'late-m', 'body': {'k': 'milestone', 'chat': 'ed', 'turn': late, 'at': T0, 'line': 'late'}}, {'id': 'late-e', 'body': {'k': 'fav', 'id': 'ed', 'fav': True}}]}).raise_for_status()
    for p_ in (E, F): p_.wait_for_function('() => window.__askcatData().ed.fav')
    check(bool(ops_of(late)) and ops_of(late)[0]['body']['turn'].get('stopped') and state(E) == ORIG and state(F) == ORIG, 'undone while the answer is written: it is stopped, and what the server kept of it stays out, in both browsers')

    # edited, and talked on after: undone, all of that is kept for Redo; steps go in order
    edit_('ed-0', 'again, one'); done_(); ask(E, 'again, two'); expect(E.locator('#turns [data-mine]')).to_have_count(2); done_(); TALKED = state(E); same_in(TALKED); blur()
    E.keyboard.press('Control+z'); same_in(ORIG); E.keyboard.press('Control+z'); check(state(E) == ORIG, 'edited, another sent, undone: the conversation as it was; nothing before that to undo')
    E.keyboard.press('Control+Shift+z'); same_in(TALKED); check(shown() == ['again, one', 'again, two'], 'Redo: the edited one, with what was sent after it')
    two = E.evaluate('() => window.__askcatData().ed.turns.at(-2).id'); edit_(two, 'again, three'); done_(); THREE = state(E); same_in(THREE); blur()
    E.keyboard.press('Control+z'); same_in(TALKED); E.keyboard.press('Control+z'); same_in(ORIG); E.keyboard.press('Control+Shift+z'); same_in(TALKED); E.keyboard.press('Control+Shift+z'); same_in(THREE)
    check(True, 'two edits, one after the other: undone and done again a step at a time, in both browsers')

    # changed in another browser meanwhile: said, nothing broken
    blur(); boss.post('/api/askcat/sync/ops', json={'device': 'other', 'ops': [{'id': 'o-cut', 'body': {'k': 'cut', 'chat': 'ed', 'ids': E.evaluate('() => window.__askcatData().ed.turns.map((t) => t.id)')}}]}).raise_for_status(); E.wait_for_function('() => !window.__askcatData().ed.turns.length')
    E.keyboard.press('Control+z'); expect(E.get_by_text('That can’t be put back')).to_be_visible(); check(E.evaluate('() => window.__askcatData().ed.turns.length') == 0, 'the chat changed in another browser since: said so, and left as it is')
    F.context.close()
    E.context.close()

    # ---------- 1.0.0-dev.16's list: an answer interrupted, Regenerate undone, milestones, the reasoning's level, a phone by touch, the settings' motion ----------
    T0 = 1_760_000_000_000
    def put_(*bodies): boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in bodies]}).raise_for_status()
    import secrets
    long_ = [{'k': 'turn', 'chat': 'lng', 'turn': {'id': f'lng-{n}', 'role': 'assistant' if n % 2 else 'user', 'content': (f'Answer {n}. ' + 'word ' * 120) if n % 2 else f'Question {n}', 'at': T0 + n * 1000, 'model': 'ollama/tiny-1'}} for n in range(24)]
    put_({'k': 'chat', 'id': 'lng', 'title': 'A longer one', 'named': True, 'model': 'ollama/tiny-1', 'at': T0}, *long_, {'k': 'milestone', 'chat': 'lng', 'turn': 'lng-0', 'at': T0, 'line': 'where it began'}, {'k': 'milestone', 'chat': 'lng', 'turn': 'lng-12', 'at': T0 + 12000, 'line': 'the middle part'})
    G = browse(); connect(G, 'boss'); G.wait_for_selector('#empty'); expect(G.locator('#model')).to_have_text('tiny-1', timeout=10_000)
    def turns_(page, chat): return page.evaluate("(id) => window.__askcatData()[id].turns.map((t) => [t.role, t.content, !!t.stopped, !!t.interrupted])", chat)
    def open_(page): return page.evaluate("() => location.hash.slice(6)")
    def idle_(page, ms=20_000): page.wait_for_function("() => document.querySelector('#turns') && !document.querySelector('#turns[data-busy]')", timeout=ms)
    # item 11: interrupted while written, the rest of it nowhere
    ask(G, 'a lengthy one'); expect(G.locator('#turns .answer').last).to_contain_text('line 5', timeout=15_000)
    check(G.locator('#send').count() == 0 and G.locator('#stop').count() == 1, 'an answer being written: Stop, nothing to send')
    G.fill('#ask', 'again now'); expect(G.locator('#send')).to_be_visible(); check(G.locator('#stop').count() == 1, 'words written meanwhile: Send beside Stop')
    G.evaluate("() => { const f = document.querySelector('#ask'); f.focus(); f.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true, cancelable: true })); f.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', keyCode: 229, bubbles: true, cancelable: true })) }")
    check(G.locator('#turns [data-mine]').count() == 1 and G.input_value('#ask') == 'again now', 'Enter that ends a Hangul syllable sends nothing')
    G.keyboard.press('Enter'); G.keyboard.press('Enter')
    expect(G.locator('[data-stopped=interrupted]')).to_have_count(1); expect(G.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); idle_(G)
    gid = open_(G); tt = turns_(G, gid); check([x[0] for x in tt] == ['user', 'assistant', 'user', 'assistant'] and tt[1][2:] == [True, True] and 'line 5' in tt[1][1] and 'line 59' not in tt[1][1] and tt[3][1:] == ['Again.', False, False], f'Enter interrupts: what was written stays, marked; a second Enter sends nothing more ({[x[0] for x in tt]})')
    sent_ = [m['content'] for m in FakeOllama.last['messages'] if m['role'] != 'system']; check(len(sent_) == 3 and sent_[1].startswith('line 0') and sent_[2] == 'again now', 'and the new answer is given what was written before it')
    G.wait_for_function("() => !document.querySelector('[data-waiting]')"); cut_ = G.evaluate("(id) => window.__askcatData()[id].turns[1].content.length", gid)
    for _ in range(100):
        kept_ = [o['body']['turn'] for o in boss.get('/api/askcat/sync/ops', params={'after': 0}).json()['ops'] if o['body'].get('k') == 'turn' and o['body'].get('chat') == gid and o['body']['turn']['role'] == 'assistant']
        if len(kept_) >= 4: break
        time.sleep(.05)
    H = browse(); connect(H, 'boss'); H.wait_for_function("(id) => window.__askcatData()[id]?.turns.length === 4", arg=gid); 
    G.wait_for_function("(id) => window.__askcatData()[id]?.turns.length === 4", arg=gid); check(turns_(H, gid) == turns_(G, gid) and all(k.get('interrupted') for k in kept_ if k['content'] != 'Again.'), 'another browser of the account: the same, marked too; nothing of it came late')
    # cut off at the model's limit: said, and carried on in the same answer; none at all: why
    G.locator('#new-chat').click(); G.wait_for_selector('#empty'); ask(G, 'something cut short'); expect(G.locator('[data-cut-off]')).to_contain_text("Cut off: the answer reached the model’s limit."); idle_(G); cid = open_(G); n_ = G.locator('#turns [data-turn]').count()
    H.wait_for_function("(id) => window.__askcatData()[id]?.turns[1]?.cut_off", arg=cid); G.click('[data-continue]'); expect(G.locator('#turns .answer')).to_have_text('It stops 🌊 right here, and on 🌊 to the end.', timeout=15_000); idle_(G); WHOLE_ = 'It stops 🌊 right here, and on 🌊 to the end.'
    for pg in (G, H): pg.wait_for_function("([id, w]) => { const t = window.__askcatData()[id].turns; return t.length === 2 && t[1].content === w && !t[1].cut_off }", arg=[cid, WHOLE_])
    check(G.locator('#turns [data-turn]').count() == n_ and G.locator('[data-cut-off]').count() == 0, 'an answer cut off at the limit: said so; Continue carries on in the same one, its last words not twice, the same in another browser')
    ask(G, 'nothing at the limit'); expect(G.locator('[data-cut-off]')).to_contain_text('No answer'); expect(G.locator('[data-continue]')).to_have_text('Try again'); idle_(G); ask(G, 'nothing'); expect(G.locator('[data-blank]')).to_be_visible(); idle_(G); check(True, 'an answer with no words says why')
    # every letter of an answer full of emoji: over the bus, by polling, in the record, in another browser
    for how in ('bus', 'poll'):
        if how == 'poll': G.evaluate("() => { window.__deaf = true }")
        G.locator('#new-chat').click(); G.wait_for_selector('#empty'); ask(G, 'an emoji one'); idle_(G, 30_000); eid = open_(G); G.wait_for_function("([id, w]) => window.__askcatData()[id].turns[1]?.content === w", arg=[eid, EMOJI], timeout=10_000); H.wait_for_function("([id, w]) => window.__askcatData()[id]?.turns[1]?.content === w", arg=[eid, EMOJI], timeout=10_000)
        ops_ = [o for o in boss.get('/api/askcat/sync/ops', params={'after': 0}).json()['ops'] if o['body'].get('k') == 'turn' and o['body'].get('chat') == eid and o['body']['turn']['role'] == 'assistant']
        check([o['body']['turn']['content'] for o in ops_] == [EMOJI] and ops_[0]['id'].startswith('answer-'), f'an answer full of emoji, letter for letter, in the page, its record (the server\'s own copy, the only one) and another browser ({how})')
    G.evaluate("() => { window.__deaf = false }")
    check(len({m for m, _ in FakeOllama.windows}) == len(FakeOllama.windows) and all(n >= 8192 for _, n in FakeOllama.windows), f'each model always asked for with the same window ({sorted(FakeOllama.windows)})')
    # before the first words; twice quickly
    G.locator('#new-chat').click(); G.wait_for_selector('#empty'); ask(G, 'a lengthy two'); ask(G, 'a lengthy three'); ask(G, 'again at last')
    expect(G.locator('#turns .answer').last).to_have_text('Again.', timeout=20_000); idle_(G); tt = turns_(G, open_(G))
    check([x[0] for x in tt] == ['user', 'assistant'] * 3 and [x[3] for x in tt if x[0] == 'assistant'] == [True, True, False], f'interrupted before its first words, twice in a row: each its own question, in order ({[(x[0][0], x[1][:12]) for x in tt]})')
    runs_ = G.evaluate("() => sessionStorage.getItem('askcat:runs')"); check(runs_ == '[]', 'nothing left running')
    # the model's button pressed again right after a choice
    G.locator('#new-chat').click(); G.wait_for_selector('#empty')
    for n_ in range(3):
        G.click('#model'); expect(G.locator('[role=menu][data-state=open]')).to_have_count(1); x_, y_ = G.evaluate("() => { const r = document.querySelector('#model').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2] }")
        G.evaluate("() => { [...document.querySelectorAll('[role=menuitemradio]')].find((e) => e.textContent.includes('tiny-1')).click(); window.__t = performance.now() }"); G.mouse.click(x_, y_); fast_ = G.evaluate('() => performance.now() - window.__t'); G.wait_for_timeout(300)
        check(G.locator('[role=menu][data-state=open]').count() == 1, f"the model's button pressed again {fast_:.0f} ms after a choice: its list opens, and stays"); G.keyboard.press('Escape'); expect(G.locator('[role=menu]')).to_have_count(0)
    # a picture interrupted
    G.locator('#new-chat').click(); G.wait_for_selector('#empty'); G.click('#model'); G.get_by_role('menuitemradio', name='tiny-flux').click(); ask(G, 'a red boat'); expect(G.locator('[data-drawing]')).to_be_visible()
    G.click('#model'); G.get_by_role('menuitemradio', name='tiny-1').click(); ask(G, 'again instead'); expect(G.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); idle_(G)
    check(G.locator('[data-drawing]').count() == 0 and G.locator('[data-stopped=interrupted]').count() == 1 and [x[2:] for x in turns_(G, open_(G))][1] == [True, True], f'a picture being drawn: the same, the drawing stops ({turns_(G, open_(G))})')
    # an edit undone around an interrupted answer
    G.locator('#new-chat').click(); G.wait_for_selector('#empty'); G.click('#model'); G.get_by_role('menuitemradio', name='tiny-1').click(); ask(G, 'a lengthy four'); expect(G.locator('#turns .answer').last).to_contain_text('line 3', timeout=15_000); ask(G, 'again first'); expect(G.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); idle_(G); before_ = turns_(G, open_(G))
    G.locator('#turns [data-mine]').first.hover(); G.locator('#turns [data-edit]').first.click(); G.fill('[data-editing] textarea', 'a lengthy five'); G.click('#edit-save'); expect(G.locator('#turns .answer').last).to_contain_text('line 2', timeout=15_000); ask(G, 'again second'); expect(G.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); idle_(G); after_ = turns_(G, open_(G))
    G.locator('#turns').click(position={'x': 5, 'y': 5}); G.keyboard.press('Control+z'); G.wait_for_function("(id) => window.__askcatData()[id].turns[0].content === 'a lengthy four'", arg=open_(G)); ok_ = turns_(G, open_(G)) == before_
    G.keyboard.press('Control+Shift+z'); G.wait_for_function("(id) => window.__askcatData()[id].turns[0].content === 'a lengthy five'", arg=open_(G)); check(ok_ and turns_(G, open_(G)) == after_, 'an edit undone and done again around interrupted answers: as they were')
    shot(G, 'interrupted.png')
    # Regenerate, undone and done again, as Edit is
    rg_ = [{'k': 'turn', 'chat': 'rg', 'turn': {'id': f'rg-{n}', 'role': 'assistant' if n % 2 else 'user', 'content': f'Reply {n}' if n % 2 else f'again {n}', 'at': T0 + n * 1000, 'model': 'ollama/tiny-1', **({'stopped': True, 'interrupted': True} if n == 1 else {}), **({'files': [{'node': 'nf', 'name': 'pic.png', 'type': 'image/png', 'size': 5, 'own': True}]} if n == 3 else {})}} for n in range(6)]
    put_({'k': 'chat', 'id': 'rg', 'title': 'Asked over', 'named': True, 'model': 'ollama/tiny-1', 'at': T0}, *rg_, {'k': 'milestone', 'chat': 'rg', 'turn': 'rg-2', 'at': T0 + 2000, 'line': 'part two'}, {'k': 'followups', 'chat': 'rg', 'turn': 'rg-5', 'items': ['Tell me more']})
    WHOLE = "() => { const c = window.__askcatData().rg; return JSON.stringify([c.turns.map((t) => [t.id, t.content, !!t.stopped, !!t.interrupted, (t.files ?? []).map((f) => f.node)]), c.milestones, c.followups, c.loose ?? []]) }"
    G.wait_for_function("() => window.__askcatData().rg?.followups"); G.locator('[data-chat]', has_text='Asked over').first.click(); expect(G.locator('#turns [data-turn]')).to_have_count(6); whole_ = G.evaluate(WHOLE)
    def again_(page, turn): page.locator(f'#turns [data-turn="{turn}"] .answer').click(button='right'); page.get_by_role('menuitem', name='Regenerate').click(); check(page.locator('#confirm').count() == 0, 'Regenerate: at once, no question first')
    again_(G, 'rg-1'); expect(G.locator('#turns [data-turn]')).to_have_count(2); expect(G.locator('#turns .answer')).to_have_text(['Again.'], timeout=15_000); idle_(G); redone_ = G.evaluate(WHOLE)
    G.locator('[data-sonner-toast]', has_text='Answering again').get_by_role('button', name='Undo').click(); expect(G.locator('#turns [data-turn]')).to_have_count(6); check(G.evaluate(WHOLE) == whole_, 'Regenerate undone by its notice: the earlier answer and all after it, with its picture, milestone and suggestions')
    G.locator('#turns').click(position={'x': 5, 'y': 5}); G.keyboard.press('Control+Shift+z'); expect(G.locator('#turns [data-turn]')).to_have_count(2); ok_ = G.evaluate(WHOLE) == redone_; G.keyboard.press('Control+z'); expect(G.locator('#turns [data-turn]')).to_have_count(6); check(ok_ and G.evaluate(WHOLE) == whole_, 'redone and undone by the keys')
    again_(G, 'rg-5'); expect(G.locator('#turns[data-busy]')).to_have_count(1); G.locator('#turns').click(position={'x': 5, 'y': 5}); G.keyboard.press('Control+z'); expect(G.locator('#turns[data-busy]')).to_have_count(0); expect(G.locator('#turns [data-turn]')).to_have_count(6); check(G.evaluate(WHOLE) == whole_, 'undone while the new answer is written: it stops, the earlier one back')
    again_(G, 'rg-3'); expect(G.locator('#turns[data-busy]')).to_have_count(1); ask(G, 'again over it'); expect(G.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); idle_(G); inter_ = G.evaluate(WHOLE); G.locator('#turns').click(position={'x': 5, 'y': 5}); G.keyboard.press('Control+z'); expect(G.locator('#turns [data-turn]')).to_have_count(6); ok_ = G.evaluate(WHOLE) == whole_; G.keyboard.press('Control+Shift+z'); expect(G.locator('#turns [data-stopped=interrupted]')).to_have_count(2); ok2_ = G.evaluate(WHOLE) == inter_; G.keyboard.press('Control+z'); expect(G.locator('#turns [data-turn]')).to_have_count(6)
    H.wait_for_function("(w) => { const c = window.__askcatData().rg; return c && JSON.stringify([c.turns.map((t) => [t.id, t.content, !!t.stopped, !!t.interrupted, (t.files ?? []).map((f) => f.node)]), c.milestones, c.followups, c.loose ?? []]) === w }", arg=whole_, timeout=10_000); check(ok_ and ok2_, 'with an interrupted answer in what took its place: both ways whole, and another browser the same')
    # item 5, 7, 9: milestones
    G.locator('[data-chat]', has_text='A longer one').first.click(); expect(G.locator('#turns [data-turn]')).to_have_count(24); EL = "document.querySelector('#turns').closest('[data-scroller]')"
    G.wait_for_function(f"() => {{ const e = {EL}; return e.scrollHeight - e.clientHeight - e.scrollTop < 2 }}"); expect(G.locator('#milestones')).to_have_count(1); track = G.locator('#milestones').bounding_box()
    on_mark(G, 'lng-12'); card = G.locator('#milestone-card'); expect(card).to_contain_text('the middle part'); cb = card.bounding_box()
    G.mouse.move(cb['x'] + cb['width'] + 2, cb['y'] + 20); G.mouse.move(cb['x'] + cb['width'] - 20, cb['y'] + 20, steps=4); G.wait_for_timeout(500); check(card.count() == 1, "a milestone's bubble stays as the pointer goes to it")
    G.evaluate(f"() => {{ window.__tops = []; const look = () => {{ window.__tops.push({EL}.scrollTop); window.__frame = requestAnimationFrame(look) }}; look() }}")
    G.mouse.click(cb['x'] + cb['width'] - 20, cb['y'] + 20)
    AT = "(id) => { const e = document.querySelector(`#turns > [data-turn=\"${id}\"]`).getBoundingClientRect(), s = document.querySelector('#turns').closest('[data-scroller]').getBoundingClientRect(); return Math.abs(e.top - s.top - 12) < 2 }"
    G.wait_for_function(AT, arg='lng-12'); tops = G.evaluate('() => { cancelAnimationFrame(window.__frame); return window.__tops }'); d = [b - a for a, b in zip(tops, tops[1:])]
    check(max(d) <= 0.5 and sum(x < 0 for x in d) > 10, f'pressed: the conversation slides to that place, one way ({sum(x < 0 for x in d)} frames)')
    G.click('#milestones-open'); expect(G.locator('#milestone-list [data-milestone-row]')).to_have_count(2); G.locator('[data-milestone-row=lng-0]').click(); G.wait_for_function(f"() => {EL}.scrollTop < 5"); G.locator('[data-milestone-row=lng-12]').click(); G.wait_for_function(AT, arg='lng-12'); G.wait_for_timeout(400)
    check(G.evaluate(AT, 'lng-12') and G.evaluate("() => { const h = document.querySelector('header').getBoundingClientRect(), p = document.querySelector('#chat-panel').getBoundingClientRect(); return Math.abs(p.right - h.right) < 1 && Math.abs(p.top - h.bottom) < 1 }"), 'the Milestones button in the title bar: a panel under it at the right, its rows going there too'); shot(G, 'milestones.png')
    G.click('#panel-close'); expect(G.locator('#milestone-list')).to_have_count(0)
    gaps = []
    for w_ in (900, 1200, 1500, 2200): G.set_viewport_size({'width': w_, 'height': 780}); G.wait_for_timeout(120); gaps.append(G.evaluate(f"() => {{ const e = {EL}; return [Math.round(e.parentElement.querySelector('[data-scroll-thumb]').getBoundingClientRect().right - document.querySelector('#turns').getBoundingClientRect().right), Math.round(document.querySelector('#turns').getBoundingClientRect().width)] }}"))
    G.set_viewport_size({'width': 1200, 'height': 780}); check(14 <= gaps[0][0] < gaps[2][0] < gaps[3][0] <= 161 and gaps[1][0] >= 40 and {g[1] for g in gaps[1:]} == {768}, f'the room beside the conversation grows with the window to a limit, its width the same ({gaps})')
    # the marks: seen, told apart, pressed beside where they're drawn; one by hand, one removed, undone, the same elsewhere (no light model set)
    put_({'k': 'chat', 'id': 'mk', 'title': 'Marked', 'named': True, 'model': 'ollama/tiny-1', 'at': T0}, *({'k': 'turn', 'chat': 'mk', 'turn': {'id': f'mk-{n}', 'role': 'assistant' if n % 2 else 'user', 'content': (f'**Answer** {n}. ' + 'word ' * 90) if n % 2 else f'Question {n}', 'at': T0 + n * 1000, 'model': 'ollama/tiny-1'}} for n in range(60)))
    G.locator('[data-chat]', has_text='Marked').first.click(); expect(G.locator('#turns [data-turn]')).to_have_count(60); expect(G.locator('#milestones-open')).to_have_count(0); check(True, 'no milestone: no button')
    def menu_(page, turn, name): page.locator(f'#turns [data-turn="{turn}"]').locator('.answer, [data-mine]').first.click(button='right', position={'x': 12, 'y': 12}); page.get_by_role('menuitem', name=name, exact=True).click()
    marks_ = lambda page: page.evaluate("() => (window.__askcatData().mk.milestones ?? []).map((m) => [m.turn, m.line, !!m.own])")
    menu_(G, 'mk-58', 'Make a milestone'); menu_(G, 'mk-59', 'Make a milestone'); expect(G.locator('#milestones-open')).to_be_visible(); expect(G.locator('[data-milestone]')).to_have_count(2); n_ = marks_(G)
    check(n_[0] == ['mk-58', 'Question 58', True] and n_[1][0] == 'mk-59' and n_[1][1].startswith('Answer 59. word') and len(n_[1][1]) <= 60, f'a question and an answer made milestones by hand, with no light model: their first words, plain ({[x[1][:20] for x in n_]})')
    H.wait_for_function("() => window.__askcatData().mk?.milestones?.length === 2"); check(marks_(H) == n_, 'the same in another browser')
    put_({'k': 'milestone', 'chat': 'mk', 'turn': 'mk-58', 'at': T0, 'line': 'automatic'}, *({'k': 'milestone', 'chat': 'mk', 'turn': f'mk-{n}', 'at': T0 + n * 1000, 'line': f'part {n}'} for n in (0, 2, 4, 30))); expect(G.locator('[data-milestone]')).to_have_count(6); check(marks_(G)[4] == n_[0], 'one made by hand is not replaced by the automatic')
    LUM = "const lum = (c) => { const v = c.match(/[\\d.]+/g).slice(0, 3).map(Number).map((x) => { x /= c.startsWith('color(') ? 1 : 255; return x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4 }); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2] }, ratio = (a, b) => (Math.max(a, b) + .05) / (Math.min(a, b) + .05);"
    for scheme_ in ('light', 'dark'):
        G.emulate_media(color_scheme=scheme_); G.wait_for_timeout(350)
        seen_ = G.evaluate("() => { " + LUM + """ const c = document.createElement('canvas').getContext('2d', { willReadFrequently: true }), on = (...cs) => { c.clearRect(0, 0, 1, 1); for (const x of cs) { c.fillStyle = x; c.fillRect(0, 0, 1, 1) } const d = c.getImageData(0, 0, 1, 1).data; return lum(`rgb(${d[0]}, ${d[1]}, ${d[2]})`) }
          const page = getComputedStyle(document.body).backgroundColor, mark = getComputedStyle(document.querySelector('.chat-mark')).backgroundColor, thumb = getComputedStyle(document.querySelector('.chat-scroll > [data-scroll-thumb] > *')).backgroundColor; return [ratio(on(mark), on(page)), ratio(on(mark), on(page, thumb))] }""")
        check(min(seen_) >= 3, f'the marks against the page and the thumb, {scheme_}: {seen_[0]:.1f}:1 and {seen_[1]:.1f}:1'); shot(G, f'marks-{scheme_}.png')
    G.emulate_media(color_scheme='light')
    GEO = "() => [...document.querySelectorAll('[data-milestone]')].map((b) => { const r = b.getBoundingClientRect(), i = r; return [r.top, r.bottom, r.left, r.right, i.top, i.bottom, i.left, i.right, +getComputedStyle(b).opacity] }).sort((a, b) => a[0] - b[0])"; G.mouse.move(400, 300); G.wait_for_timeout(300)
    geo = G.evaluate(GEO); th_ = G.evaluate("() => document.querySelector('.chat-scroll > [data-scroll-thumb] > *').getBoundingClientRect().left")
    check(all(b[0] - a[1] >= 3 for a, b in zip(geo, geo[1:])) and all(g[8] == 1 and g[3] <= th_ for g in geo), f'marks apart, beside the thumb, there with the bar at rest too ({[round(g[0]) for g in geo]})')
    # a mouse is on a mark only where it is drawn: a pixel inside, yes; two outside, the bar's and nothing of the mark's
    m_ = geo[3]; mx_, my_ = (m_[2] + m_[3]) / 2, (m_[0] + m_[1]) / 2; hit_ = lambda x, y: G.evaluate("([x, y]) => document.elementsFromPoint(x, y).find((e) => e.closest('[data-milestone], #milestone-card'))?.closest('[data-milestone]')?.dataset.milestone ?? null", [x, y]); tip_ = lambda: G.locator('#milestone-card').count()
    inside_ = [(mx_, m_[0] + 1), (mx_, m_[1] - 1), (m_[2] + 1, my_), (m_[3] - 1, my_)]; outside_ = [(mx_, m_[0] - 2), (mx_, m_[1] + 2), (m_[2] - 2, my_), (m_[3] + 2, my_)]; G.mouse.move(400, 300)
    check(all(hit_(*p_) == 'mk-30' for p_ in inside_) and all(hit_(*p_) is None for p_ in outside_), f'a mark is where it is drawn: 1 px inside is on it, 2 px outside is not ({[hit_(*p_) for p_ in inside_]}, {[hit_(*p_) for p_ in outside_]}, {m_[:4]})')
    at_ = G.evaluate(f"() => {EL}.scrollTop"); seen_ = []
    for p_ in outside_[:4]: G.mouse.move(400, 300); G.mouse.move(*p_); G.wait_for_timeout(120); seen_.append(tip_()); G.mouse.click(*p_)
    G.wait_for_timeout(400); check(seen_ == [0] * 4 and G.evaluate(f"() => {EL}.scrollTop") == at_, 'beside it: no bubble, and a press goes nowhere')
    # (at its edge, going slowly in and out: the bubble comes once and goes once, not back and forth)
    G.evaluate("() => { window.__n = 0; new MutationObserver((ms) => { for (const m of ms) for (const e of [...m.addedNodes]) if (e.id === 'milestone-card') window.__n++ }).observe(document.querySelector('#milestones'), { childList: true, subtree: true }) }"); G.mouse.move(mx_, m_[0] - 6)
    for k_ in range(0, 40): G.mouse.move(mx_, m_[0] - 4 + k_ * 0.25); G.wait_for_timeout(12)
    G.wait_for_timeout(600); check(G.evaluate('() => window.__n') == 1 and tip_() == 0, 'across its edge and on: one bubble, gone after')
    G.mouse.move(mx_, my_); expect(G.locator('#milestone-card')).to_be_visible(); cb_ = G.locator('#milestone-card').bounding_box(); G.mouse.move(m_[2] - 3, my_); G.mouse.move(cb_['x'] + cb_['width'] - 4, my_, steps=3); G.wait_for_timeout(450); check(tip_() == 1, 'the bubble stays for the pointer to come to it'); G.mouse.move(400, 300); expect(G.locator('#milestone-card')).to_have_count(0)
    m_ = geo[1]; G.mouse.click(m_[2] + 1.5, (m_[0] + m_[1]) / 2); G.wait_for_function(AT, arg='mk-2'); check(True, 'pressed on its edge: there')
    # a formula asked about with nothing picked: in an answer, of its own line or within one; as typed in the person's own words; by a long press
    put_({'k': 'chat', 'id': 'fo', 'title': 'Formulas', 'named': True, 'model': 'ollama/tiny-1', 'at': T0}, {'k': 'turn', 'chat': 'fo', 'turn': {'id': 'fo-0', 'role': 'user', 'content': 'What is $a^2+b^2$ here, at $5 each?', 'at': T0}}, {'k': 'turn', 'chat': 'fo', 'turn': {'id': 'fo-1', 'role': 'assistant', 'content': 'Inline $x_1 + y$ and\n\n$$\n\\frac{a}{b}\n$$\n\nsome words after.', 'at': T0 + 1, 'model': 'ollama/tiny-1'}})
    G.locator('[data-chat]', has_text='Formulas').first.click(); expect(G.locator('#turns .katex')).to_have_count(2); menu_rows = lambda: G.evaluate("() => { const out = [[]]; for (const e of document.querySelectorAll('[role=menu] [role=menuitem], [role=menu] [role=separator]')) { if (e.getAttribute('role') === 'separator') out.push([]); else { const c = e.cloneNode(true); c.querySelectorAll('[data-shortcut]').forEach((x) => x.remove()); out.at(-1).push(c.textContent.trim()) } } return out }")
    def quoted_(where, tex, pos=None):
        where.click(button='right', **({'position': pos} if pos else {})); names_ = menu_rows(); G.get_by_role('menuitem', name='Ask about this formula').click(); expect(G.locator('#quote [data-formula] .katex')).to_have_count(1); got_ = G.locator('#quote annotation').text_content(); G.locator('#quote button').click(); expect(G.locator('#quote')).to_have_count(0); return got_ == tex and names_[0] == ['Copy', 'Copy as LaTeX', 'Ask about this formula']
    check(quoted_(G.locator('#turns .katex').first, 'x_1 + y') and quoted_(G.locator('#turns .katex-display .katex'), '\\frac{a}{b}') and quoted_(G.locator('#turns .katex-display .mfrac .mathnormal').last, '\\frac{a}{b}'), 'a formula, wherever in it: asked about whole, drawn above the message box')
    where_ = G.evaluate("() => { const n = document.querySelector('[data-turn=fo-0] [data-words]').firstChild, r = document.createRange(); r.setStart(n, 10); r.setEnd(n, 12); const b = r.getBoundingClientRect(); r.setStart(n, 28); r.setEnd(n, 29); const c = r.getBoundingClientRect(), o = n.parentElement.getBoundingClientRect(); return [[b.left - o.left, b.top - o.top + b.height / 2], [c.left - o.left, c.top - o.top + c.height / 2]] }"); mine_ = G.locator('[data-turn=fo-0] [data-words]')
    mine_.click(button='right', position={'x': where_[1][0], 'y': where_[1][1]}); check(not any('formula' in x for x in G.get_by_role('menuitem').all_inner_texts()), 'a price in the words is no formula'); G.keyboard.press('Escape'); check(quoted_(mine_, 'a^2+b^2', {'x': where_[0][0], 'y': where_[0][1]}), "one in the person's own words, as typed")
    G.locator('#turns .katex').first.click(button='right'); G.get_by_role('menuitem', name='Ask about this formula').click(); expect(G.locator('#quote')).to_be_visible(); ask(G, 'again why'); expect(G.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); idle_(G); check(FakeOllama.last['messages'][-1]['content'] == '> $x_1 + y$\n\nagain why' and G.locator('#turns [data-mine] [data-quote] .katex').count() == 1, f"sent as its LaTeX, and drawn above the question ({FakeOllama.last['messages'][-1]['content']!r}, {G.locator('#turns [data-mine] [data-quote] .katex').count()})")
    # the row where that of picked words is; what's picked with a formula in it, whole; its colour the words' beside it, light and dark; one too wide, one that can't be read
    G.locator('#turns .katex').first.click(button='right'); f_ = menu_rows(); G.keyboard.press('Escape'); G.evaluate("() => { const s = getSelection(), p = document.querySelector('[data-turn=fo-1] .answer p'), r = document.createRange(); r.setStart(p.firstChild, 2); r.setEndAfter(p.querySelector('.katex-html .mbin')); s.removeAllRanges(); s.addRange(r) }"); G.locator('#turns .katex').first.click(button='right', position={'x': 4, 'y': 8}); p_ = menu_rows()
    check(p_[0][:3] == ['Copy', 'Copy as LaTeX', 'Ask about this'] and [r_.index('Ask about this formula') for r_ in f_ if 'Ask about this formula' in r_] == [p_[0].index('Ask about this')] and 'Ask about this formula' in f_[0] and sum('LaTeX' in x for r_ in f_ for x in r_) == 1, f'the row stands where that of picked words does ({f_[0]}, {p_[0]})')
    G.get_by_role('menuitem', name='Ask about this', exact=True).click(); expect(G.locator('#quote [data-formula] .katex')).to_have_count(1); check(G.evaluate("() => { const c = document.querySelector('#quote [data-quoted]').cloneNode(true); c.querySelectorAll('.katex').forEach((e) => e.replaceWith('#' + e.querySelector('annotation').textContent + '#')); return c.textContent }") == 'line #x_1 + y#', 'words picked with part of a formula: quoted with all of it, drawn'); G.locator('#quote button').click()
    wide_ = '\\\\color{red}\\\\sqrt{' + ' + '.join(f'x_{{{n}}}' for n in range(60)) + '} = \\\\frac{a}{b}'.replace('\\\\', '\\'); wide_ = wide_.replace('\\\\', '\\'); put_({'k': 'turn', 'chat': 'fo', 'turn': {'id': 'fo-9', 'role': 'assistant', 'content': f'Wide:\n\n$$\n{wide_}\n$$', 'at': int(time.time() * 1000) + 5000, 'model': 'ollama/tiny-1'}}); expect(G.locator('[data-turn=fo-9] .katex-display')).to_be_visible()
    h0_ = G.locator('#composer').bounding_box(); G.wait_for_timeout(500); G.locator('[data-turn=fo-9] .katex-display .sqrt svg').first.click(button='right', position={'x': 60, 'y': 6}); G.get_by_role('menuitem', name='Ask about this formula').click(); expect(G.locator('#quote [data-cut=x]')).to_have_count(1); G.wait_for_timeout(450); h1_ = G.locator('#composer').bounding_box(); cols_ = []
    for scheme_ in ('light', 'dark'):
        G.emulate_media(color_scheme=scheme_); G.wait_for_timeout(300); cols_.append(G.evaluate("() => { const q = document.querySelector('#quote [data-quoted]'), c = getComputedStyle(q).color; return [c, [...q.querySelectorAll('.katex-html *')].every((e) => getComputedStyle(e).color === c), [...q.querySelectorAll('.frac-line')].every((e) => getComputedStyle(e).borderBottomColor === c), [...q.querySelectorAll('svg')].every((e) => getComputedStyle(e).fill === c), getComputedStyle(document.querySelector('#attach')).color] }")); shot(G, f'quote-{scheme_}.png')
    G.emulate_media(color_scheme='light'); check(all(x[1] and x[2] and x[3] for x in cols_) and cols_[0][0] != cols_[1][0] and h1_['width'] == h0_['width'] and h1_['x'] == h0_['x'] and h1_['height'] - h0_['height'] < 90 and G.evaluate('() => document.documentElement.scrollWidth <= innerWidth'), f'drawn in the colour of the words there, rules and roots too, light and dark; one too wide fades at the edge, the message box as wide as it was ({[x[0] for x in cols_]}, +{h1_["height"] - h0_["height"]:.0f}px)'); G.locator('#quote button').click()
    put_({'k': 'turn', 'chat': 'fo', 'turn': {'id': 'fo-q', 'role': 'user', 'content': 'q', 'quote': 'ok $x^2$ and $\\\\frac{$ end'.replace('\\\\', '\\'), 'at': int(time.time() * 1000) + 9000}}); expect(G.locator('[data-turn=fo-q] [data-quote] .katex')).to_have_count(1); check(G.locator('[data-turn=fo-q] [data-formula-source]').inner_text() == '$\\frac{$' and G.evaluate("() => { const q = document.querySelector('[data-turn=fo-q] [data-quote]'); return [...q.querySelectorAll('.katex-html *')].every((e) => getComputedStyle(e).color === getComputedStyle(q).color) }"), "on the message sent too, in its colour; one that can't be read as its source"); put_({'k': 'cut', 'chat': 'fo', 'ids': ['fo-9', 'fo-q']}); expect(G.locator('[data-turn=fo-q]')).to_have_count(0)
    G.evaluate("() => { const s = getSelection(), r = document.createRange(); r.selectNodeContents(document.querySelector('[data-turn=fo-1] .answer p')); s.removeAllRanges(); s.addRange(r) }"); G.locator('#turns .katex').first.click(button='right'); n1_ = [x for x in G.get_by_role('menuitem').all_inner_texts() if 'Ask' in x]; G.keyboard.press('Escape'); check(n1_ == ['Ask about this'], f'words picked, and the press on them: those are asked about, only ({n1_})'); G.evaluate('() => getSelection().removeAllRanges()'); G.locator('[data-chat]', has_text='Marked').first.click(); expect(G.locator('#turns [data-turn]')).to_have_count(60); (G.locator('#milestone-list').count() or None)
    # the panel's x
    G.click('#milestones-open'); rm_ = G.locator('[data-milestone-remove=mk-30]'); check(rm_.get_attribute('aria-label') == 'Remove milestone' and rm_.evaluate('(e) => getComputedStyle(e).opacity') == '0', 'an x on each row, unseen till it is wanted'); G.locator('[data-milestone-row=mk-30]').hover(); G.wait_for_function("() => getComputedStyle(document.querySelector('[data-milestone-remove=mk-30]')).opacity === '1'"); shot(G, 'remove.png'); top_ = G.evaluate(f"() => {EL}.scrollTop")
    G.evaluate("() => { window.__h = []; const look = () => { const li = document.querySelector('[data-milestone-row=mk-30]')?.closest('li'), m = document.querySelector('[data-milestone=mk-30]'); window.__h.push([li ? li.getBoundingClientRect().height : 0, m ? +getComputedStyle(m).opacity : 0]); if (window.__h.at(-1)[0] || window.__h.at(-1)[1]) requestAnimationFrame(look) }; look() }"); rm_.click(); expect(G.locator('[data-milestone-row=mk-30]')).to_have_count(0); G.wait_for_function("() => window.__h.at(-1)[0] === 0 && window.__h.at(-1)[1] === 0"); hs_ = G.evaluate('() => window.__h')
    check(len({round(h[0]) for h in hs_}) >= 5 and len({h[1] for h in hs_}) >= 5 and all(b[0] <= a[0] + 0.1 for a, b in zip(hs_, hs_[1:])) and abs(G.evaluate(f"() => {EL}.scrollTop") - top_) < 1, 'pressed: the row shrinks out and the mark fades, the conversation where it was')
    put_({'k': 'milestone', 'chat': 'mk', 'turn': 'mk-30', 'at': T0 + 30000, 'line': 'again'}, {'k': 'fav', 'id': 'mk', 'fav': True}); G.wait_for_function("() => window.__askcatData().mk.fav"); check(not any(m[0] == 'mk-30' for m in marks_(G)), 'one removed is not made again by itself')
    G.locator('[data-sonner-toast]', has_text='Milestone removed').first.get_by_role('button', name='Undo').click(); expect(G.locator('[data-milestone-row=mk-30]')).to_have_count(1); check(['mk-30', 'part 30', False] in marks_(G), 'Undo: it is back, as it was')
    G.locator('#turns').click(position={'x': 3, 'y': 3}); G.keyboard.press('Control+Shift+z'); expect(G.locator('[data-milestone-row=mk-30]')).to_have_count(0); G.keyboard.press('Control+z'); expect(G.locator('[data-milestone-row=mk-30]')).to_have_count(1); check(True, 'by the keys too')
    menu_(G, 'mk-2', 'Remove milestone'); expect(G.locator('[data-milestone-row=mk-2]')).to_have_count(0); G.keyboard.press('Control+z'); expect(G.locator('[data-milestone-row=mk-2]')).to_have_count(1); check(True, "a milestone's message says Remove milestone in its menu")
    # with Edit and Regenerate, and their undo
    before_ = marks_(G); G.locator('[data-turn=mk-59] .answer').click(button='right'); G.get_by_role('menuitem', name='Regenerate').click(); expect(G.locator('[data-turn=mk-59]')).to_have_count(0); less_ = marks_(G); idle_(G); G.locator('#turns').click(position={'x': 3, 'y': 3}); G.keyboard.press('Control+z'); expect(G.locator('[data-turn=mk-59]')).to_have_count(1); one_ = marks_(G)
    G.locator('[data-turn=mk-58]').hover(); G.locator('[data-turn=mk-58] [data-edit]').click(); G.fill('[data-editing] textarea', 'again, changed'); G.click('#edit-save'); expect(G.locator('[data-turn=mk-58]')).to_have_count(0); idle_(G); G.locator('#turns').click(position={'x': 3, 'y': 3}); G.keyboard.press('Control+z'); expect(G.locator('[data-turn=mk-58]')).to_have_count(1)
    check(len(less_) == len(before_) - 1 and one_ == before_ and marks_(G) == before_, 'Regenerate and Edit take their milestones along, and Undo brings them back, those by hand as they were'); H.wait_for_function("(w) => JSON.stringify(window.__askcatData().mk.milestones.map((m) => [m.turn, m.line, !!m.own])) === JSON.stringify(w)", arg=before_)
    # finding in the chat: in the panel the milestones have, one giving way to the other in it
    fd_ = {1: ('We begin with **the nee**dle in `code needle` and $needle^2$.', 'Thinking of a needle here.'), 41: ('| a | b |\n|---|---|\n| needle | two |\n\n' + 'needle needle needle.', ''), 90: ('찾을 말은 안녕하세요 입니다. Needle!', '')}
    put_({'k': 'chat', 'id': 'fd', 'title': 'Haystack', 'named': True, 'model': 'ollama/tiny-1', 'at': T0}, *({'k': 'turn', 'chat': 'fd', 'turn': {'id': f'fd-{n}', 'role': 'assistant' if n % 2 else 'user', 'content': fd_.get(n, ('Filler ' + 'word ' * 120 if n % 2 else f'Straw {n}', ''))[0], 'at': T0 + n * 1000, 'model': 'ollama/tiny-1', **({'thought': fd_[n][1], 'thought_ms': 900} if n in fd_ and fd_[n][1] else {})}} for n in range(120)), {'k': 'milestone', 'chat': 'fd', 'turn': 'fd-0', 'at': T0, 'line': 'start'})
    LIT_ = "() => { const r = [...(CSS.highlights.get('askcat-find-now') ?? [])][0]; if (!r) return false; const b = r.getBoundingClientRect(), s = document.querySelector('#turns').closest('[data-scroller]').getBoundingClientRect(), was = window.__was; window.__was = b.top; return b.height > 0 && b.top >= s.top && b.bottom <= s.bottom && was === b.top }"
    G.locator('[data-chat]', has_text='Haystack').first.click(); expect(G.locator('#turns [data-turn]')).to_have_count(120); (G.locator('#milestone-list').count() or G.click('#milestones-open')); expect(G.locator('#milestone-list')).to_be_visible(); G.wait_for_timeout(400)
    G.click('#find-open'); expect(G.locator('#find-q')).to_be_focused(); G.wait_for_timeout(600)
    expect(G.locator('#find-hint')).to_be_visible(); check(G.locator('#find-open').get_attribute('aria-expanded') == 'true' and G.locator('#milestones-open').get_attribute('aria-expanded') == 'false', 'its button lit, the other not'); G.keyboard.type('needle', delay=15); expect(G.locator('#find-count')).to_have_text('9 found')
    heads_ = G.locator('#find-list > li').evaluate_all("(x) => x.map((e) => e.dataset.foundTurn)"); words_ = G.locator('[data-hit]').all_inner_texts(); check(heads_ == ['fd-1', 'fd-41', 'fd-90'] and not any(c in ''.join(words_) for c in ('**', '`', '$', '|')) and 'We begin with the needle in code needle and needle^2.' in ' '.join(words_).replace('\n', ' ') and G.locator('[data-found-turn=fd-90] p').inner_text().startswith('You') and G.locator('[data-found-turn=fd-1] p').inner_text().startswith('tiny-1') and G.locator('[data-more]').count() == 2, f"listed by message, in the chat's order, with who and when, the words as they read ({words_[:3]})"); shot(G, 'find.png')
    G.locator('[data-hit="fd-1 thought 0"]').click(); expect(G.locator('[data-turn=fd-1] [data-thought-text]')).to_be_visible(); G.wait_for_function(LIT_); check(G.evaluate("() => [...CSS.highlights.get('askcat-find-now')][0].toString()") == 'needle' and G.locator('[data-hit][aria-current]').get_attribute('data-hit') == 'fd-1 thought 0', 'one in a folded part, far off: unfolded, slid to the very words, lit there and in the list')
    G.locator('[data-more=fd-1]').click(); G.locator('[data-hit="fd-1 text 2"]').click(); G.wait_for_function(LIT_); check('needle' in G.evaluate("() => [...CSS.highlights.get('askcat-find-now')][0].toString()"), 'one in a formula'); G.locator('#find-q').focus()
    seen_ = [];
    for k_ in ('Enter', 'Enter', 'Shift+Enter'): G.keyboard.press(k_); G.wait_for_function(LIT_); seen_.append(G.locator('[data-hit][aria-current]').get_attribute('data-hit'))
    # (the conversation at rest first, the same over 12 frames: the words may be in sight, and lit, before the slide to them is over)
    at_ = G.evaluate(f"() => new Promise((ok, no) => {{ const end = performance.now() + 5000; let was = -1, n = 0; const look = () => {{ const y = {EL}.scrollTop; n = y === was ? n + 1 : 0; was = y; if (n >= 12) ok(y); else if (performance.now() > end) no(new Error('still sliding')); else requestAnimationFrame(look) }}; look() }})"); G.keyboard.press('ArrowDown'); G.keyboard.press('ArrowDown'); seen_.append(G.locator('[data-hit][aria-current]').get_attribute('data-hit')); check(seen_ == ['fd-41 text 0', 'fd-41 text 1', 'fd-41 text 0', 'fd-41 text 2'] and abs(G.evaluate(f"() => {EL}.scrollTop") - at_) < 1, f'Enter and Shift+Enter: the next, the one before; the arrows only in the list ({seen_})')
    G.evaluate("() => { const q = document.querySelector('#find-q'), put = (v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(q, v); q.dispatchEvent(new InputEvent('input', { bubbles: true, isComposing: true })) }; q.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true })); window.__put = put; put('안녀') }"); expect(G.locator('#find-count')).to_have_text('1 found'); G.evaluate("() => window.__put('안녕ㅎ')"); expect(G.locator('[data-hit]')).to_have_count(1); G.evaluate("() => { window.__put('안녕하'); document.querySelector('#find-q').dispatchEvent(new CompositionEvent('compositionend', { bubbles: true, data: '하' })) }"); expect(G.locator('#find-count')).to_have_text('1 found'); check(True, 'a Hangul letter being put together: found as far as it goes, the list kept')
    G.fill('#find-q', 'no such words'); expect(G.locator('#find-none')).to_be_visible(); G.fill('#find-q', 'straw 1'); expect(G.locator('#find-count')).to_have_text('15 found'); G.keyboard.press('Control+f'); check(G.evaluate("() => { const q = document.querySelector('#find-q'); return q.selectionEnd - q.selectionStart }") == 7, 'Ctrl+F again: what is typed is picked')
    # emphasis as Korean is written: a sign inside it, a particle straight after; as drawn, as found, and its source as it is
    bold_ = {1: "고양이는 **'푹신한 방석'** 을 줘요.", 3: "**'푹신한 방석'**을 주고, **'푹신한 방석'**이 크고, **'푹신한 방석'**은 좋아요.", 5: '그는**"말"**이라고, *(괄호)*를, ***《책》***과 ~~[옛것]~~은, **`코드`**를 그리고 **[링크](https://a.example)**를.', 7: '2 * 3 * 4 는 24, f(**kwargs), snake_case_name, `**a**`\n\n* 하나\n* 둘\n\n```\n**b**\n```\n\n$a*b*c$'}
    put_({'k': 'chat', 'id': 'bo', 'title': 'Bold', 'named': True, 'model': 'ollama/tiny-1', 'at': T0}, *({'k': 'turn', 'chat': 'bo', 'turn': {'id': f'bo-{n}', 'role': 'assistant' if n % 2 else 'user', 'content': bold_.get(n, 'q'), 'at': T0 + n * 1000, 'model': 'ollama/tiny-1'}} for n in range(8))); G.locator('[data-chat]', has_text='Bold').first.click(); expect(G.locator('#turns [data-turn]')).to_have_count(8)
    of_ = lambda n, sel: G.locator(f'[data-turn=bo-{n}] .answer {sel}').all_inner_texts(); said_ = [G.locator(f'[data-turn=bo-{n}] .answer').inner_text() for n in (1, 3, 5)]
    check(of_(1, 'strong') == ["'푹신한 방석'"] and of_(3, 'strong') == ["'푹신한 방석'"] * 3 and of_(5, 'strong') == ['"말"', '《책》', '코드', '링크'] and of_(5, 'em') == ['(괄호)', '《책》'] and of_(5, 'del') == ['[옛것]'] and not any(c in ''.join(said_) for c in '*~'), f'emphasis with a sign inside and a particle after it, drawn ({said_[1]})'); check(of_(7, 'strong') + of_(7, 'em') == [] and of_(7, 'li') == ['하나', '둘'] and '2 * 3 * 4' in G.locator('[data-turn=bo-7] .answer').inner_text() and 'f(**kwargs)' in G.locator('[data-turn=bo-7] .answer').inner_text(), 'sums, code and lists as before'); shot(G, 'bold.png')
    expect(G.locator('#find-q')).to_be_visible(); G.fill('#find-q', "방석'을"); expect(G.locator('#find-count')).to_have_text('1 found'); G.locator('[data-hit="bo-3 text 0"]').click(); G.wait_for_function(LIT_); check(G.evaluate("() => [...CSS.highlights.get('askcat-find-now')][0].toString()") == "방석'을", 'found across the end of the bold, and lit there'); G.locator('[data-chat]', has_text='Haystack').first.click(); expect(G.locator('#turns [data-turn]')).to_have_count(120)
    # it goes where it is: by Esc, its x, its own button; the conversation where it was till then
    GOES = "([act]) => new Promise((done) => { const b = document.querySelector('#find-q').closest('label'), s = document.querySelector('#turns').closest('[data-scroller]'), out = []; const seen = (e) => { let o = 1; for (; e; e = e.parentElement) o *= +getComputedStyle(e).opacity; return o }; const look = () => { if (!b.isConnected) return done(out); const r = b.getBoundingClientRect(); out.push([r.left, r.top, r.width, seen(b), s.scrollTop]); requestAnimationFrame(look) }; look(); act === 'Escape' ? document.querySelector('#find-q').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })) : document.querySelector(act).click() })"
    for act_ in ('Escape', '#panel-close', '#find-open'):
        if not G.locator('#find-q').count(): G.locator('#ask').focus(); G.keyboard.press('Control+f'); expect(G.locator('#find-q')).to_be_focused(); G.wait_for_timeout(700)
        rows = G.evaluate(GOES, [act_]); far = [max(r[k] for r in rows) - min(r[k] for r in rows) for k in (0, 1, 2, 4)]; check(max(far) <= 1 and rows[-1][3] < 0.25 and len({round(r[3], 2) for r in rows}) >= 4, f'shut by {act_}: the box fades where it is ({[round(x, 2) for x in far]}, opacity to {rows[-1][3]:.2f}, {len(rows)} frames)'); expect(G.locator('#find-pane')).to_have_count(0)
    check(G.evaluate("() => document.activeElement.id") in ('ask', 'find-open') and G.evaluate("() => (CSS.highlights.get('askcat-find')?.size ?? 0) === 0"), 'shut: the focus back where it was, nothing lit'); G.click('#milestones-open'); expect(G.locator('#milestone-list')).to_be_visible(); G.click('#panel-close'); G.wait_for_timeout(600); G.locator('[data-chat]', has_text='Marked').first.click(); expect(G.locator('#turns [data-turn]')).to_have_count(60)
    # the last one removed
    put_({'k': 'chat', 'id': 'one', 'title': 'Only one', 'named': True, 'model': 'ollama/tiny-1', 'at': T0}, {'k': 'turn', 'chat': 'one', 'turn': {'id': 'one-0', 'role': 'user', 'content': 'Hm', 'at': T0}}, {'k': 'milestone', 'chat': 'one', 'turn': 'one-0', 'at': T0, 'line': 'alone'}); G.locator('[data-chat]', has_text='Only one').first.click(); expect(G.locator('#turns [data-turn]')).to_have_count(1); (G.click('#milestones-open') if not G.locator('#milestone-list').count() else None); G.locator('[data-milestone-row=one-0]').hover(); G.click('[data-milestone-remove=one-0]'); expect(G.locator('#milestone-list')).to_have_count(0); expect(G.locator('#milestones-open')).to_have_count(0); G.wait_for_function("() => document.querySelector('#composer').getBoundingClientRect().width > 700"); check(True, 'the last one removed: the panel shuts, the button goes'); G.keyboard.press('Control+z'); expect(G.locator('#milestones-open')).to_have_count(1)
    # the room beside the conversation, by the window's width, the panel shut and open
    G.locator('[data-chat]', has_text='Marked').first.click(); expect(G.locator('#turns [data-turn]')).to_have_count(60); room = {}
    SIDES = f"() => {{ const h = document.querySelector('header').getBoundingClientRect(), e = {{ left: h.left, right: document.querySelector('#chat-panel')?.getBoundingClientRect().left ?? h.right }}, c = document.querySelector('#turns').getBoundingClientRect(), t = document.querySelector('#milestones').getBoundingClientRect(), b = document.querySelector('#composer').parentElement.getBoundingClientRect(); return [Math.round(t.right - c.right), Math.round(c.width), Math.round(c.left - e.left), Math.round(e.right - c.right), Math.round(b.left - c.left)] }}"
    for open_ in (False, True):
        if open_: G.click('#milestones-open'); G.wait_for_timeout(500)
        for w_ in (1280, 1440, 1920): G.set_viewport_size({'width': w_, 'height': 800}); G.wait_for_timeout(150); room[(w_, open_)] = G.evaluate(SIDES)
    G.click('#panel-close'); G.set_viewport_size({'width': 1200, 'height': 780}); check(all(abs(r[2] - r[3]) <= 1 and r[4] == 0 and r[0] >= 14 for r in room.values()) and all(r[1] == 768 for r in room.values()), f'the room beside the conversation, the same at both sides ({room})')
    # item 10: Ctrl+Shift+F
    G.locator('#ask').focus(); G.keyboard.press('Control+Shift+F'); expect(G.locator('#chat-search')).to_be_focused(); G.keyboard.press('Escape')
    G.evaluate("() => { window.__e = new KeyboardEvent('keydown', { key: 'ㄹ', code: 'KeyF', ctrlKey: true, shiftKey: true, bubbles: true, cancelable: true }); document.querySelector('#ask').dispatchEvent(window.__e) }"); expect(G.locator('#chat-search')).to_be_focused(); check(G.evaluate('() => window.__e.defaultPrevented'), "Ctrl+Shift+F: the panel's search, on a Hangul keyboard too"); G.keyboard.press('Escape')
    G.evaluate("() => document.querySelector('#ask').dispatchEvent(new KeyboardEvent('keydown', { key: 'ㄹ', code: 'KeyF', ctrlKey: true, bubbles: true, cancelable: true }))"); expect(G.locator('#find-q')).to_be_focused(); check(G.locator('#chat-search').evaluate('(e) => e !== document.activeElement'), 'and Ctrl+F stays the find bar, there too'); G.keyboard.press('Escape')
    # item 1, 14
    r_ = G.evaluate("() => { const rows = [...document.querySelectorAll('#chat-list [data-tree-row]')].at(-1).getBoundingClientRect(), t = document.querySelector('#trash-row').getBoundingClientRect(), e = document.querySelector('#list-end').getBoundingClientRect(); return [t.top - rows.bottom, e.height, e.top - t.bottom] }"); check(0 <= r_[0] <= 4 and r_[1] == 36, f'Trash right after the last chat, a row of room at the very end ({r_})')
    G.click('#side-about'); expect(G.locator('#about').get_by_role('link', name='askcat.ghyeok.com/privacy', exact=True)).to_have_count(1); check(True, 'About: the privacy page by its address'); G.keyboard.press('Escape'); expect(G.locator('#about')).to_have_count(0)
    # item 2, a window with room
    G.locator('#new-chat').click(); G.wait_for_selector('#empty'); G.click('#model'); G.get_by_role('menuitemradio', name='vis-1').click(); expect(G.locator('#think')).to_have_text('Reasoning'); check(G.locator('#model [data-mark], #model [role=img]').count() == 0, "no marks beside the model's name in the row")
    check(G.locator('[data-levels]').get_attribute('inert') is not None and G.locator('[data-levels]').bounding_box()['width'] == 0, 'Reasoning off: its levels shut, out of the keyboard\'s reach'); G.click('#think'); expect(G.locator('#levels [role=radio]')).to_have_text(['Low', 'Medium', 'High']); G.wait_for_function("() => new Set([...document.querySelectorAll('#levels [role=radio]')].map((e) => Math.round(e.getBoundingClientRect().width))).size === 1"); check(G.locator('#levels [aria-checked=true]').inner_text() == 'Medium', 'Reasoning on, at the middle level, its three levels beside it in equal parts')
    G.locator('#levels [aria-checked=true]').focus(); G.keyboard.press('ArrowRight'); expect(G.locator('#levels [aria-checked=true]')).to_have_text('High'); shot(G, 'levels.png'); ask(G, 'again'); expect(G.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); check(level_sent(FakeOllama.last) == 'high', 'by the arrow keys too, and sent'); G.click('#think'); G.wait_for_function("() => document.querySelector('[data-levels]').getBoundingClientRect().width === 0")
    # Reasoning, one pill of four: it grows to the right only, its own part where it was
    PILL = "(clicks) => new Promise((done) => { const out = [], t0 = performance.now(), q = (s) => document.querySelector(s); const due = [...clicks]; const f = () => { const t = performance.now() - t0; while (due.length && t >= due[0]) { due.shift(); q('#think').click() } const a = q('#reasoning').getBoundingClientRect(), b = q('#think').getBoundingClientRect(), l = q('#levels').getBoundingClientRect(), m = q('#model').getBoundingClientRect(); out.push([a.left, a.width, b.left, b.width, b.height, l.width, l.left - b.right, a.height]); t < (clicks.at(-1) + 700) ? requestAnimationFrame(f) : done(out) }; requestAnimationFrame(f) })"
    def way(v): d = [b - a for a, b in zip(v, v[1:]) if abs(b - a) > 0.05]; return d
    for up in (True, False):
        G.evaluate("() => document.querySelector('#think').blur()"); rows = G.evaluate(PILL, [0]); d = way([r[1] for r in rows]); still_ = [max(r[k] for r in rows) - min(r[k] for r in rows) for k in (0, 2, 3, 4, 5, 6, 7)]
        check(len(d) >= 5 and all((x > 0) == up for x in d) and max(still_) < 1, f"Reasoning {'opens into' if up else 'shrinks back from'} one pill of four: its width one way ({len(d)} frames), its left edge, its own part and the levels' width where they were (moved at most {max(still_):.2f}px)")
        if up: shot(G, 'pill.png'); w_ = G.evaluate("() => [...document.querySelectorAll('#levels [role=radio]')].map((e) => Math.round(e.getBoundingClientRect().width * 10))"); check(max(w_) - min(w_) <= 1 and G.evaluate("() => { const on = getComputedStyle(document.querySelector('#reasoning')).backgroundColor, lit = getComputedStyle(document.querySelector('#levels [data-lit]')).backgroundColor; return on !== lit && document.querySelectorAll('#levels [data-lit]').length === 1 }"), f'its levels equally wide, the one chosen lit apart from the part that is on ({w_})')
    rows = G.evaluate(PILL, [0, 110]); v = [r[1] for r in rows]; top_ = v.index(max(v)); d1, d2 = way(v[:top_ + 1]), way(v[top_:]); full_ = v[0] + rows[0][5]
    check(all(x > 0 for x in d1) and all(x < 0 for x in d2) and v[-1] == v[0] and max(v) < full_ + 1 and max(abs(x) for x in d2) < 60, f'pressed again on the way: it turns round from where it is ({v[0]:.0f} → {max(v):.0f} → {v[-1]:.0f}, its steps back at most {max(abs(x) for x in d2):.0f}px)')
    G.locator('#think').focus(); G.keyboard.press('Tab'); check(G.evaluate("() => !document.querySelector('#levels').contains(document.activeElement)"), 'shut: Tab passes the levels by')
    G.locator('#think').focus(); G.keyboard.press('Space'); G.keyboard.press('Tab'); check(G.evaluate("() => document.activeElement.dataset.levelPick") == 'medium' and G.locator('#think').get_attribute('aria-pressed') == 'true', 'open: the toggle pressed, then Tab to the level chosen'); G.click('#think')
    for lang_ in ('en-US', 'ko-KR'):
        N = G if lang_ == 'en-US' else browse('ko-KR'); (connect(N, 'boss'), N.wait_for_selector('#empty'), N.click('#model'), N.get_by_role('menuitemradio', name='vis-1').click()) if N is not G else None; seen_ = []
        for w_ in (1200, 1024, 900, 820, 700, 600):
            N.set_viewport_size({'width': w_, 'height': 560}); N.fill('#ask', 'x'); N.wait_for_timeout(150); pc_ = N.locator('[data-levels]').count() == 1; N.click('#think'); N.wait_for_timeout(420)
            seen_.append((w_, pc_, N.evaluate("() => { const b = document.querySelector('#composer').getBoundingClientRect(); return [...document.querySelectorAll('#composer-row button')].filter((e) => e.id !== 'think-level').every((e) => { const r = e.getBoundingClientRect(); return r.left >= b.left && r.right <= b.right && r.width > 20 }) && document.documentElement.scrollWidth <= innerWidth }")))
            if w_ == 900: shot(N, f'narrow-{lang_}.png')
            N.click('#think'); N.wait_for_timeout(400)
        check(all(x[2] for x in seen_) and seen_[0][1] and not seen_[-1][1], f'{lang_}: nothing leaves the box at any width; with no room for the pill, the phone\'s way ({seen_})'); N.fill('#ask', ''); N.set_viewport_size({'width': 1200, 'height': 780})
        if N is not G: N.context.close()
    # items 4, 8: the light model
    idle_(G); conf_ = pathlib.Path(data, 'config.toml'); kept_conf = conf_.read_text(); conf_.write_text(kept_conf.rstrip('\n') + '\nlight_model = "light-1"\n'); G.locator('#new-chat').click(); G.wait_for_selector('#empty')
    G.evaluate("""() => { window.__f = []; const look = () => { const of = (box) => [...document.querySelectorAll(box)].map((e) => [e.textContent.includes('Tea time'), +getComputedStyle(e).opacity]); window.__f.push([of('[id=chat-title]'), of(`#chat-list [data-chat="${location.hash.slice(6)}"] span.inline-block.max-w-full`)]); window.__ff = requestAnimationFrame(look) }; look() }""")
    ask(G, 'again about tea'); expect(G.locator('#followups button')).to_have_text(['Which tea is best?', 'Tell me how hot'], timeout=20_000); expect(G.locator('#chat-title').last).to_contain_text('Tea time'); G.wait_for_function("() => document.querySelectorAll('[id=chat-title]').length === 1")
    ff = G.evaluate('() => window.__f'); both_ = [any(len(x[i]) == 2 and any(o[0] and 0 < o[1] < 1 for o in x[i]) and any(not o[0] and 0 < o[1] < 1 for o in x[i]) for x in ff) for i in (0, 1)]; check(both_ == [True, True], f'the chat named: its old name fades out as the new one fades in, at the top and at the side ({both_})')
    G.locator('#followups button').first.click(); expect(G.locator('#turns [data-mine]').last).to_have_text('Which tea is best?'); idle_(G); check(True, "suggestions in the person's words, nothing the AI would ask; sent as shown"); check(FakeOllama.next_by == 'vis-1', f"made by the chat's own model, the server's ({FakeOllama.next_by})"); conf_.write_text(kept_conf)
    # item 2, 3 on a phone, by touch
    P = browser.new_context(locale='ko-KR', viewport={'width': 360, 'height': 740}, has_touch=True, is_mobile=True, device_scale_factor=2); P.add_init_script(f"localStorage.setItem('askcat:hub', {json.dumps(HUB)}); navigator.vibrate = (n) => {{ (window.__buzz ??= []).push(n); return true }}"); Q = P.new_page(); Q.goto(home); connect(Q, 'boss'); Q.wait_for_selector('#empty')
    cdp = P.new_cdp_session(Q)
    def touch(kind, x=None, y=None): cdp.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': [] if x is None else [{'x': x, 'y': y}]})
    def mid(sel): b = Q.locator(sel).bounding_box(); return b['x'] + b['width'] / 2, b['y'] + b['height'] / 2
    expect(Q.locator('#model')).to_have_text('tiny-1', timeout=10_000); expect(Q.locator('#think')).to_have_text('추론', timeout=10_000); Q.wait_for_function("() => { const x = document.querySelector('#think').getBoundingClientRect().x, same = window.__x === x; window.__x = x; return same }", polling=120); Q.evaluate("() => { window.__menu = 0; addEventListener('contextmenu', (e) => { if (!e.defaultPrevented) window.__menu++ }) }")
    x, y = mid('#think'); touch('touchStart', x, y); touch('touchEnd'); expect(Q.locator('#think')).to_have_text('보통'); touch('touchStart', *mid('#think')); touch('touchEnd'); expect(Q.locator('#think')).to_have_text('추론'); check(Q.locator('[data-level-cover]').count() == 0, 'a phone: a tap turns Reasoning on at the middle level, and off')
    touch('touchStart', x, y); expect(Q.locator('[data-level-cover]')).to_be_visible(); buzz = Q.evaluate('() => window.__buzz'); shot(Q, 'cover.png'); touch('touchEnd'); Q.wait_for_timeout(200)
    check(buzz == [12] and Q.locator('[data-level-cover]').count() == 1 and Q.evaluate('() => window.__menu') == 0 and Q.evaluate("() => getSelection().toString()") == '' and Q.locator('#think').get_attribute('data-level') == 'off', f'held: a buzz, and the levels over the row; lifting the finger picks nothing, no menu of the browser\'s, no text picked ({buzz})')
    touch('touchStart', *mid('[data-level-pick=high]')); touch('touchEnd'); expect(Q.locator('[data-level-cover]')).to_have_count(0); expect(Q.locator('#think')).to_have_text('높음'); check(True, 'one picked, and the row is back')
    touch('touchStart', *mid('#think')); expect(Q.locator('[data-level-cover]')).to_be_visible(); touch('touchEnd'); touch('touchStart', 180, 200); touch('touchEnd'); expect(Q.locator('[data-level-cover]')).to_have_count(0); check(Q.locator('#think').get_attribute('data-level') == 'high', 'touched elsewhere: closed, the level as it was')
    a, b = mid('#think'); touch('touchStart', a, b)
    for n in range(1, 6): touch('touchMove', a, b - n * 8)
    Q.wait_for_timeout(500); touch('touchEnd'); check(Q.locator('[data-level-cover]').count() == 0, 'moved meanwhile: not a long press')
    # held, slid to a level, let go: one gesture
    LIT = "() => [...document.querySelectorAll('[data-level-cover] [data-lit]')].map((e) => e.dataset.levelPick)"; shut_ = lambda: expect(Q.locator('[data-level-cover]')).to_have_count(0); level_ = lambda: Q.locator('#think').get_attribute('data-level')
    def held_(): px, py = mid('#think'); touch('touchStart', px, py); expect(Q.locator('[data-level-cover]')).to_be_visible(); Q.wait_for_function("() => +getComputedStyle(document.querySelector('[data-level-cover]')).opacity === 1"); return px, py
    def slide(x0, y0, x1, y1, n=6):
        for k in range(1, n + 1): touch('touchMove', x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n)
    got_ = []
    for lv in ('low', 'medium', 'high'):
        px, py = held_(); tx, ty = mid(f'[data-level-pick={lv}]'); slide(px, py, tx, ty - 24); Q.wait_for_function(f"() => document.querySelectorAll('[data-level-cover] [data-lit]').length === 1 && document.querySelector('[data-level-cover] [data-lit]').dataset.levelPick === '{lv}'"); touch('touchEnd'); shut_(); got_.append(level_())
    check(got_ == ['low', 'medium', 'high'], f'held, slid to each level and let go there (a little over it): chosen, the row back ({got_})')
    px, py = held_(); one_ = Q.evaluate(LIT); touch('touchEnd'); Q.wait_for_timeout(150); stays_ = Q.locator('[data-level-cover]').count(); touch('touchStart', *mid('[data-level-pick=low]')); touch('touchEnd'); shut_(); check(one_ == ['high'] and stays_ == 1 and level_() == 'low', 'let go without moving: the levels stay, for a tap')
    Q.evaluate("() => { window.__buzz = []; window.__sc = 0; addEventListener('scroll', () => window.__sc++, true) }")
    px, py = held_(); hx, hy = mid('[data-level-pick=high]'); Q.evaluate("() => { window.__c = []; const e = document.querySelector('[data-level-pick=high]'), l = document.querySelector('[data-level-pick=low]'); const look = () => { if (!e.isConnected) return; window.__c.push([getComputedStyle(e).backgroundColor, getComputedStyle(l).backgroundColor, document.querySelectorAll('[data-level-cover] [data-lit]').length]); requestAnimationFrame(look) }; look() }"); slide(px, py, hx, hy, 3)
    Q.wait_for_function("() => document.querySelector('[data-level-pick=high]').getAnimations().length === 0 && document.querySelector('[data-level-pick=high]').dataset.lit !== undefined"); cs_ = Q.evaluate('() => window.__c'); shot(Q, 'slide.png')
    check(len({x[0] for x in cs_}) >= 5 and len({x[1] for x in cs_}) >= 5 and {x[2] for x in cs_} == {1}, f"the light goes from level to level through the colours between, never two at once ({len({x[0] for x in cs_})} and {len({x[1] for x in cs_})} colours)")
    slide(hx, hy, 180, hy - 200); Q.wait_for_function("() => document.querySelector('[data-level-cover] [data-lit]').dataset.levelPick === 'low'"); touch('touchEnd'); shut_(); check(level_() == 'low' and Q.evaluate('() => [window.__sc, window.__menu, getSelection().toString()]') == [0, 0, ''], "let go clearly outside: shut, the level as it was; no scroll, no menu of the browser's, no text picked")
    buzz = Q.evaluate('() => window.__buzz'); check(buzz[0] == 12 and 1 <= buzz.count(5) <= 4, f'a small tick as the level under the finger changes ({buzz})')
    px, py = held_(); slide(px, py, hx, hy); touch('touchCancel'); shut_(); one_ = level_()
    px, py = held_(); slide(px, py, hx, hy); cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': hx, 'y': hy, 'id': 0}, {'x': 100, 'y': 300, 'id': 1}]}); shut_(); touch('touchEnd'); two_ = level_()
    px, py = held_(); slide(px, py, hx, hy); Q.set_viewport_size({'width': 740, 'height': 360}); shut_(); touch('touchEnd'); Q.set_viewport_size({'width': 360, 'height': 740}); check([one_, two_, level_()] == ['low'] * 3, 'called off by the system, a second finger, or the phone turned: shut, unchanged')
    touch('touchStart', *mid('#think')); touch('touchEnd'); expect(Q.locator('#think')).to_have_attribute('data-level', 'off'); touch('touchStart', *mid('#think')); touch('touchEnd'); expect(Q.locator('#think')).to_have_attribute('data-level', 'medium'); touch('touchStart', *mid('#think')); touch('touchEnd'); expect(Q.locator('#think')).to_have_attribute('data-level', 'off'); check(True, 'and nothing stuck: a tap is a tap again')
    px, py = held_(); tx, ty = mid('[data-level-pick=high]'); slide(px, py, tx, ty); touch('touchEnd'); shut_()
    Q.locator('#think').focus(); Q.keyboard.press('ArrowUp'); expect(Q.locator('#levels [role=radio][tabindex="0"]')).to_be_focused(); Q.keyboard.press('ArrowLeft'); Q.keyboard.press('Escape'); expect(Q.locator('#think')).to_be_focused(); check(Q.locator('#think').get_attribute('data-level') == 'medium', 'and by the keyboard')
    Q.fill('#ask', 'x'); inside = Q.evaluate("() => { const b = document.querySelector('#composer').getBoundingClientRect(); return [...document.querySelectorAll('#composer-row button')].filter((e) => e.id !== 'think-level').every((e) => { const r = e.getBoundingClientRect(); return r.left >= b.left && r.right <= b.right }) && document.documentElement.scrollWidth <= innerWidth }")
    Q.set_viewport_size({'width': 320, 'height': 640}); Q.wait_for_timeout(200); tight = Q.evaluate("() => { const b = document.querySelector('#composer').getBoundingClientRect(); return [...document.querySelectorAll('#composer-row button')].filter((e) => e.id !== 'think-level').every((e) => { const r = e.getBoundingClientRect(); return r.left >= b.left && r.right <= b.right }) }"); shot(Q, 'phone320.png'); check(inside and tight, 'every button of the row inside the box, at 360 and at 320 wide'); Q.set_viewport_size({'width': 360, 'height': 740}); Q.fill('#ask', '')
    Q.keyboard.press('Control+Shift+F'); expect(Q.locator('#chat-search')).to_be_focused(); check(Q.locator('[data-drawer]').count() == 1, 'the panel shut: Ctrl+Shift+F opens it, and its search')
    Q.keyboard.press('Escape'); Q.locator('[data-chat]', has_text='A longer one').first.click(); expect(Q.locator('#turns [data-turn]')).to_have_count(24); Q.click('#milestones-open'); expect(Q.locator('#chat-sheet [data-milestone-row]')).to_have_count(2); Q.wait_for_timeout(350); shot(Q, 'sheet.png')
    check(Q.locator('[data-milestone-remove=lng-0]').evaluate('(e) => getComputedStyle(e).opacity') == '1' and Q.locator('[data-milestone-remove=lng-0]').get_attribute('aria-label') == '마일스톤 제거', 'on a phone the x is always there'); bx = Q.locator('#chat-sheet').bounding_box(); Q.locator('[data-milestone-row=lng-12]').click(); expect(Q.locator('#chat-sheet')).to_have_count(0); Q.wait_for_function(AT, arg='lng-12'); check(abs(bx['y'] + bx['height'] - 740) < 2 and bx['x'] == 0, 'a phone: the milestones in a sheet at the bottom; one picked: there, the sheet gone'); shot(Q, 'phone-marks.png'); pg = Q.evaluate("() => [...document.querySelectorAll('[data-milestone]')].map((b) => { const r = b.getBoundingClientRect(), c = document.querySelector('#turns').getBoundingClientRect(); return [r.left - (c.right - 16), innerWidth - r.right] })"); check(all(x[0] >= 0 and x[1] >= 0 for x in pg), f"a phone's marks in the column's margin, over no words ({pg})")
    touch('touchStart', *mid('[data-milestone=lng-0]')); touch('touchEnd'); Q.wait_for_function(f"() => {EL}.scrollTop < 5"); check(True, 'and one tapped there goes to its place')
    Q.click('#find-open'); expect(Q.locator('#chat-sheet #find-q')).to_be_visible(); Q.fill('#find-q', 'Answer 13'); expect(Q.locator('[data-hit]')).to_have_count(1); shot(Q, 'find-phone.png'); Q.locator('[data-hit]').tap(); expect(Q.locator('#chat-sheet')).to_have_count(0); Q.wait_for_function(LIT_); check(Q.evaluate('() => document.documentElement.scrollWidth <= innerWidth'), 'finding on a phone: a sheet; one pressed: the sheet gone, the place in sight and lit')
    Q.click('#find-open'); expect(Q.locator('#chat-sheet')).to_be_visible(); Q.go_back(); expect(Q.locator('#chat-sheet')).to_have_count(0); check(Q.locator('#turns').count() == 1, 'and Back closes it')
    # item 3: the model's list, on the finger's up (corecat's)
    x, y = mid('#model'); touch('touchStart', x, y); Q.wait_for_timeout(120); down_ = Q.locator('[role=menu]').count(); touch('touchEnd'); expect(Q.locator('[role=menu]')).to_be_visible(); check(down_ == 0, f"a phone: the model's list opens as the finger lifts, not as it comes down ({down_})")
    # items 12, 13: frames
    FakeOllama.installed.append('pop2:latest'); settings_(G); G.wait_for_selector('#my-keys'); G.click('#open-server'); G.wait_for_selector('#edit-settings'); G.wait_for_timeout(400)
    REC = """([act, sels, ms]) => new Promise((done) => { const out = [], t0 = performance.now(); document.querySelector(act).click(); const f = () => { out.push(sels.map((s) => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.width, r.height, r.right].map((n) => Math.round(n * 10) / 10) })); performance.now() - t0 < ms ? requestAnimationFrame(f) : done(out) }; requestAnimationFrame(f) })"""
    def one_way(v, up, big): d = [b - a for a, b in zip(v, v[1:])]; s = 1 if up else -1; moving = [x * s for x in d if abs(x) > 0.05]; return all(x > 0 for x in moving) and len(moving) >= 5 and moving[-1] <= big, moving[-3:]
    # (the settings file is under Advanced now (task 56): its own section grows, not Ollama's box)
    for up in (True, False):
        rows = G.evaluate(REC, ['#edit-settings', ['#settings-file-part'], 700]); ok_, end_ = one_way([r[0][2] for r in rows], up, 6); check(ok_, f"the settings file {'opened' if up else 'shut'}: the box's height in one movement to its end (its last steps: {end_})")
        G.wait_for_timeout(200)
    for up in (True, False):
        if up: rows = G.evaluate(REC, ['#open-search', ['#server', '#search-side', '#library-q', '#server [data-scroller]'], 700]); G.wait_for_timeout(200); shot(G, 'split.png')
        else: rows = G.evaluate(REC, ['#search-back', ['#server', '#search-side', '#library-q', '#server [data-scroller]'], 700])
        ok_, end_ = one_way([r[0][1] for r in rows], up, 20); wide = {r[1][1] for r in rows if r[1]}; field = {r[2][1] for r in rows if r[2]}; left = {r[3][1] for r in rows}
        check(ok_ and len(wide) == 1 and len(field) == 1 and len(left) == 1, f"the split {'opened' if up else 'shut'}: the dialog one way to its end, the search laid out at its own width all along, the settings as wide as ever (last steps {end_}, widths {wide} {field} {left})")
    # the model search: every source at once, each row saying where it is from; the popular ones while nothing is typed
    lib_ = lambda name, on: (pathlib.Path(data, name).touch() if on else pathlib.Path(data, name).unlink(missing_ok=True))
    G.click('#open-search'); expect(G.locator('#popular')).to_have_text('Popular models', timeout=10_000); pop_ = G.locator('#library-popular [data-found]').evaluate_all("(x) => x.map((e) => [e.querySelector('[data-rank]').textContent, e.dataset.found, e.querySelector('[data-count]').textContent, e.querySelector('[data-page]').textContent])"); check([x[:2] for x in pop_] == [['1', 'tinyllm'], ['2', 'pop2'], ['3', 'pop3'], ['4', 'pop4'], ['5', 'pop5']] and pop_[0][2] == '121.9M pulls' and {x[3] for x in pop_} == {'Ollama'} and G.locator('#library-popular [data-found=pop2] [data-have]').count() == 1, f'nothing typed: the five most popular that chat, the source\'s own order and figures; one the server has says so ({pop_[:2]})'); shot(G, 'popular.png')
    box_ = G.locator('#get-model > [data-shown]').bounding_box(); rows_ = lambda: G.locator('#library-found [data-found]').evaluate_all("(x) => x.map((e) => [e.dataset.from, e.dataset.found])")
    lib_('hf-slow', True); G.fill('#library-q', 'neat'); expect(G.locator('#library-found [data-found]')).to_have_count(2, timeout=10_000); check({r[0] for r in rows_()} == {'ollama'} and G.locator('#library-busy').count() == 1, 'the first source to answer shown at once, the other waited for'); row_ = G.locator('#library-found [data-found=neatllm]'); row_.hover(); y_ = row_.bounding_box()['y']; expect(G.locator('#library-said')).to_have_text('Still waiting for Hugging Face…', timeout=8_000)
    lib_('hf-slow', False); expect(G.locator('#library-found [data-found]')).to_have_count(4, timeout=10_000); G.wait_for_timeout(400); check(abs(row_.bounding_box()['y'] - y_) < 0.5 and rows_()[0] == ['ollama', 'neatllm'] and not any('embed' in r[1] for r in rows_()), f'the rest comes in after the row pointed at, which stays ({rows_()})'); expect(G.locator('#library-said')).to_have_text('')
    G.mouse.move(5, 5); G.fill('#library-q', 'tiny'); expect(G.locator('#library-found [data-found]')).to_have_count(4, timeout=10_000); G.wait_for_function("() => !document.querySelector('#library-busy')"); r_ = rows_(); check(r_.index(['hf', 'someone/tinyllm-GGUF']) - r_.index(['ollama', 'tinyllm']) == 1 and G.locator('[data-found="someone/tiny-chat-GGUF"] [data-count]').inner_text() == '5M downloads in 30 days' and G.locator('[data-found="someone/tinyllm-GGUF"] [data-page]').get_attribute('href') == 'https://huggingface.co/someone/tinyllm-GGUF' and G.locator('[data-found="someone/tinyllm-GGUF"] [data-page]').get_attribute('aria-label').startswith('Hugging Face'), f'the same name in both, side by side; each says where it is from, and what its figure counts ({r_})'); shot(G, 'sources.png')
    lib_('hf-slow', True); G.fill('#library-q', 'older'); expect(G.locator('[data-found=olderllm]')).to_be_visible(timeout=10_000); G.fill('#library-q', 'newer'); expect(G.locator('[data-found=newerllm]')).to_be_visible(timeout=10_000); lib_('hf-slow', False); expect(G.locator('[data-found="someone/newer-chat-GGUF"]')).to_be_visible(timeout=10_000); G.wait_for_timeout(300); check(not any('older' in r[1] for r in rows_()), 'a late answer to what was typed before is let go')
    lib_('hf-down', True); G.fill('#library-q', 'half'); expect(G.locator('#library-said')).to_have_text('Hugging Face didn’t answer.', timeout=10_000); check({r[0] for r in rows_()} == {'ollama'}, 'one source away: the other\'s, and a quiet line'); lib_('ollama-down', True); G.fill('#library-q', 'none'); expect(G.locator('#library-said')).to_have_text('Ollama, Hugging Face didn’t answer.', timeout=10_000); lib_('hf-down', False); lib_('ollama-down', False)
    # before a row is opened: the best any of its variants does here; nothing that runs here, or nothing to get: said, and it doesn't open
    G.fill('#library-q', 'tiny'); row_ = G.locator('#library-found [data-found=tinyllm]'); expect(row_).to_have_attribute('data-best', re.compile('^(gpu|ram)$'), timeout=10_000); expect(row_.locator('[data-fit]')).to_have_text(re.compile('Fits the GPU|In memory'))
    check(G.locator('[data-found="someone/tinyllm-GGUF"]').get_attribute('data-best') in ('gpu', 'ram') and row_.locator('button').first.get_attribute('aria-disabled') is None, "a found model's best fit shown before it's opened, from either source")
    for q_, best_, says_ in (('huge', 'no', 'Too big for this server'), ('bare', 'none', 'Nothing to get here')):
        G.fill('#library-q', q_); row_ = G.locator(f'#library-found [data-found={q_}llm]'); expect(row_).to_have_attribute('data-best', best_, timeout=10_000); expect(row_.locator('[data-fit]')).to_have_text(says_); b_ = row_.locator('button').first
        b_.click(force=True); G.wait_for_timeout(300); page_ = row_.locator('[data-page]')  # (force: Playwright waits on aria-disabled; a person's click comes all the same)
        check(row_.locator('[data-variants]').count() == 0 and row_.get_attribute('data-open') is None and b_.get_attribute('aria-disabled') == 'true' and b_.get_attribute('aria-expanded') is None and b_.evaluate('(e) => getComputedStyle(e).cursor') == 'not-allowed'
              and page_.get_attribute('href') == f'https://ollama.com/library/{q_}llm' and page_.is_enabled(), f'{best_}: "{says_}", the row doesn\'t open, its page still linked')
    shot(G, 'no-fit.png'); G.fill('#library-q', 'odd'); row_ = G.locator('#library-found [data-found=oddllm]'); expect(row_).to_have_attribute('data-best', '', timeout=10_000)
    check(row_.locator('[data-fit]').count() == 0 and row_.locator('button').first.get_attribute('aria-disabled') is None and row_.locator('button').first.get_attribute('aria-expanded') == 'false', 'its variants not to be had: unknown, nothing said, it opens as before')
    G.fill('#library-q', ''); expect(G.locator('#library-popular [data-found]')).to_have_count(5); check(G.locator('#library-popular [data-found=pop2]').get_attribute('data-best') in ('gpu', 'ram'), 'the popular ones too say their best fit'); b2_ = G.locator('#get-model > [data-shown]').bounding_box(); check(abs(b2_['y'] - box_['y']) < 1 and abs(b2_['height'] - box_['height']) < 1, 'the box emptied: the popular ones again, the panel as high as it was')
    for from_, id_, tag_ in (('hf', 'someone/tiny-chat-GGUF', 'hf.co/someone/tiny-chat-GGUF:Q4_K_M'), ('ollama', 'about-tiny', 'tinyllm:1b')):
        G.fill('#library-q', 'tiny'); G.locator(f'[data-from={from_}][data-found="{id_}"] button').first.click(); v_ = G.locator(f'[data-found="{id_}"] [data-variant="{tag_}"]'); expect(v_).to_be_visible(timeout=10_000)
        if v_.get_by_role('button').count(): v_.get_by_role('button', name='Get').click()
        expect(v_.locator('[data-downloaded]')).to_be_visible(timeout=20_000)
    check('hf.co/someone/tiny-chat-GGUF:Q4_K_M' in FakeOllama.installed, f'got from either, by the name each goes by ({FakeOllama.installed})'); FakeOllama.installed.remove('pop2:latest')
    G.keyboard.press('Escape'); expect(G.locator('#library-q')).to_have_count(0)
    for d_ in ('#server', '#settings'): G.keyboard.press('Escape'); expect(G.locator(d_)).to_have_count(0)
    # reasoning shown as it comes, before the answer has a word
    G.locator('#new-chat').click(); G.wait_for_selector('#empty'); G.click('#model'); G.get_by_role('menuitemradio', name='vis-1').click(); (G.locator('#think').get_attribute('data-level') == 'off' and G.click('#think')); ask(G, 'count to four'); expect(G.locator('#turns [data-thought]')).to_be_visible(timeout=10_000); check(G.locator('#turns .answer').count() == 0, 'reasoning shown while it comes, with no word of the answer yet'); idle_(G); G.click('#think')
    # several asking at once: whose turn it is, told as it changes; nobody's name
    def fresh_(page, words): page.locator('#new-chat').click(); page.wait_for_selector('#empty'); page.click('#model'); page.get_by_role('menuitemradio', name='tiny-1').click(); ask(page, words)
    Y = browse(); connect(Y, 'ann'); Y.wait_for_selector('#empty'); expect(Y.locator('#model')).to_have_text('tiny-1', timeout=10_000)
    fresh_(G, 'a lengthy mine'); expect(G.locator('#turns .answer').last).to_contain_text('line 1', timeout=15_000); fresh_(G, 'again mine'); expect(G.locator('[data-ahead=mine]')).to_have_text('Waiting: your other answer comes first'); shot(G, 'ahead.png')
    ask(Y, 'again ann'); expect(Y.locator('[data-ahead]')).to_have_text('Waiting: 1 ahead of you'); expect(G.locator('[data-ahead]')).to_have_text('Waiting: 1 ahead of you'); check('boss' not in Y.locator('#turns').inner_text() and 'mine' not in Y.locator('#turns').inner_text(), 'two people: each told how many come first, not who')
    expect(Y.locator('#turns .answer')).to_have_text('Again.', timeout=20_000); expect(G.locator('#turns .answer')).to_have_text('Again.', timeout=20_000); ends_ = [p_.evaluate("() => { const c = Object.values(window.__askcatData()).sort((a, b) => b.at - a.at)[0]; return [c.turns[1].content, c.turns[1].took_ms] }") for p_ in (Y, G)]; idle_(G); check(all(e_[0] == 'Again.' for e_ in ends_) and all((e_[1] or 0) < 2500 for e_ in ends_), f'then each is answered; the time is the model\'s, not the wait ({ends_})')
    # stopped while it waits; the server started again while one is written and one waits
    fresh_(G, 'a lengthy first'); expect(G.locator('#turns .answer').last).to_contain_text('line 1', timeout=15_000); ask(Y, 'again two'); expect(Y.locator('[data-ahead]')).to_be_visible(); Y.click('#stop'); expect(Y.locator('[data-stopped]')).to_have_count(1); expect(Y.locator('[data-ahead]')).to_have_count(0); ask(Y, 'again three'); expect(Y.locator('[data-ahead]')).to_have_text('Waiting: 1 ahead of you')
    server.terminate(); server.wait(20); server = start_server(); expect(Y.locator('[data-lost]')).to_contain_text('The server started again before this was answered.', timeout=40_000); expect(G.locator('[data-lost]')).to_be_visible(timeout=40_000); check(Y.locator('[data-ahead]').count() == 0 and 'line 1' in G.locator('#turns .answer').last.inner_text(), 'the server started again: said so, what was written kept')
    Y.wait_for_function("() => !document.querySelector('#turns[data-busy]')"); Y.click('[data-ask-again]'); expect(Y.locator('#turns .answer').last).to_have_text('Again.', timeout=30_000); check(Y.locator('[data-lost]').count() == 0, 'and asked again from there'); Y.context.close()
    # web search, set up by the admin: what it downloads said first, then how far, then running; tried; its engines
    web_ = lambda name, on: (pathlib.Path(data, name).touch() if on else pathlib.Path(data, name).unlink(missing_ok=True))
    check(G.locator('#web').count() == 0, 'no web search on the server: nothing of it by the message box'); web_('dl-slow', True); settings_(G); G.wait_for_selector('#my-keys'); G.click('#open-server'); expect(G.locator('#web-turn-on')).to_be_visible(timeout=10_000)
    plan_ = G.locator('[data-web-plan]').inner_text(); check('dl.example' in plan_ and 'AGPL-3.0-or-later' in plan_ and 'Nothing is downloaded before you press' in plan_ and not pathlib.Path(data, 'askcat-searxng').exists(), f'turning it on says first what it downloads, from where and under what licence ({plan_[:120]})'); G.locator('#web-turn-on').scroll_into_view_if_needed(); shot(G, 'web-plan.png')
    G.click('#web-turn-on'); expect(G.locator('#web-job')).to_be_visible(); G.click('#web-cancel'); expect(G.locator('#web-turn-on')).to_be_visible(timeout=10_000); check(True, 'called off on its way'); web_('dl-slow', False)
    # what can't be, in the admin's language: a file that isn't the one, a folder nothing may be run from (said before anything is downloaded)
    web_('dl-bad', True); G.click('#web-turn-on'); expect(G.locator('#web-failed')).to_have_text('Failed: what was downloaded isn’t what was expected, so none of it was used', timeout=15_000); web_('dl-noexec', True)
    K_ = browse('ko-KR'); connect(K_, 'boss'); K_.goto(home + '?code=an-old-one'); expect(K_.locator('#side-settings')).to_be_visible(timeout=15_000); settings_(K_); K_.wait_for_selector('#my-keys'); K_.click('#open-server'); expect(K_.locator('#web-cannot')).to_contain_text('서버의 데이터 폴더(/data)가 noexec로', timeout=10_000); expect(K_.locator('#web-failed')).to_have_text('실패: 내려받은 파일이 예상한 것과 달라서 쓰지 않았어요'); check(K_.locator('#web-turn-on').count() == 0, 'what stops it is said in Korean too, in place of the button'); K_.locator('#web-cannot').scroll_into_view_if_needed(); shot(K_, 'web-cannot.png'); K_.context.close()
    web_('dl-bad', False); web_('dl-noexec', False); G.click('#web-turn-on'); expect(G.locator('#web-state')).to_have_text('Running', timeout=20_000)
    G.fill('#web-try', 'a word'); G.click('#web-try-go'); expect(G.locator('#web-tried li')).to_have_count(4, timeout=10_000); expect(G.locator('[data-engine=duckduckgo] [data-said=no]')).to_be_visible(); expect(G.locator('[data-engine="google cse"] [data-said=ok]')).to_be_visible(); G.locator('#web-engines').scroll_into_view_if_needed(); shot(G, 'web-on.png'); check(True, 'installed, running, tried; which engines answered')
    for d_ in ('#server', '#settings'): G.keyboard.press('Escape'); expect(G.locator(d_)).to_have_count(0)
    # an answer that looks things up: each step as it is taken, then folded; its numbers; the same elsewhere; the page itself asks no site
    asked_ = []; G.on('request', lambda r: asked_.append(r.url)); expect(G.locator('#web')).to_be_visible(timeout=10_000); G.locator('#new-chat').click(); G.wait_for_selector('#empty'); G.click('#model'); G.get_by_role('menuitemradio', name='vis-1').click(); expect(G.locator('#web')).to_have_attribute('data-web-mode', 'auto'); web_('page-slow', True); ask(G, 'look up the rate')
    expect(G.locator('[data-web=live] [data-step=search]')).to_contain_text('the rate now', timeout=15_000); expect(G.locator('[data-web=live] [data-step=read][data-state=on]')).to_have_count(3, timeout=15_000); shot(G, 'web-live.png'); web_('page-slow', False)
    expect(G.locator('[data-web=folded]')).to_contain_text('Read 2 pages', timeout=20_000); idle_(G); ids_ = G.evaluate("() => location.hash.slice(6)"); expect(G.locator('#turns .answer')).to_have_text('The rate is 2.51. It was raised2.'); c_ = G.locator('#turns [data-cite]').evaluate_all("(x) => x.map((e) => [e.textContent, e.href, e.title])"); check(c_ == [['1', 'https://two.example/', 'Two <b>page'], ['2', 'https://one.example/', 'One <b>page']], f'live, step by step; then folded to how many it read; its numbers open the pages, one it made up gone ({c_})')
    G.click('[data-web-toggle]'); expect(G.locator('[data-web-steps] [data-step]')).to_have_count(4); check(G.locator('[data-step=read][data-state=failed]').count() == 1 and 'couldn’t be read' in G.locator('[data-step=read][data-state=failed]').inner_text() and G.locator('[data-web-steps] b').count() == 0, 'unfolded: each page, and the one that could not be read; a title with HTML in it is only words'); G.wait_for_function("() => document.querySelectorAll('[data-site-icon]').length >= 2 && [...document.querySelectorAll('[data-site-icon]')].every((e) => e.src.startsWith('data:image/png'))", timeout=10_000); check(not any(__import__('urllib.parse').parse.urlsplit(u).hostname.endswith('.example') for u in asked_ if '://' in u and u.startswith('http')), "the sites' icons by way of the server: the page asked no site"); shot(G, 'web-done.png')
    H.wait_for_function("(id) => window.__askcatData()[id]?.turns[1]?.web?.sources.length === 2", arg=ids_); H.locator(f'[data-chat="{ids_}"]').click(); expect(H.locator('#turns [data-cite]')).to_have_count(2); expect(H.locator('[data-web=folded]')).to_contain_text('Read 2 pages'); check(True, 'kept with the chat: the same in another browser')
    G.context.grant_permissions(['clipboard-read', 'clipboard-write']); G.locator('#turns .answer').click(button='right', position={'x': 20, 'y': 8}); G.get_by_role('menuitem', name='Copy as Markdown').click(); G.wait_for_function("() => navigator.clipboard.readText().then((x) => x.includes('Sources:'))"); md_ = G.evaluate('navigator.clipboard.readText()'); G.locator('[data-turn] [data-copy]').last.click(); G.wait_for_function("() => navigator.clipboard.readText().then((x) => x.includes('— https') && x.includes('2.5[1]') && x.includes('2. One <b>page — https://one.example/'))", timeout=10_000); tx_ = G.evaluate('navigator.clipboard.readText()'); check(md_ == 'The rate is 2.5 [1]. It was raised[2].\n\nSources:\n1. [Two <b>page](https://two.example/)\n2. [One <b>page](https://one.example/)' and '2.5[1]' in tx_ and '2. One <b>page — https://one.example/' in tx_, f'copied with the pages its numbers point to ({md_!r}, {tx_!r})')
    G.keyboard.press('Control+f'); G.fill('#find-q', '2.5. It was'); expect(G.locator('#find-count')).to_have_text('1 found'); G.locator('[data-hit]').click(); G.wait_for_function(LIT_); G.keyboard.press('Escape'); check(True, 'found across a number, as it reads')
    ask(G, 'again please'); expect(G.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); idle_(G); sent_ = [m['content'] for m in FakeOllama.last['messages'] if m['role'] == 'assistant']; check(sent_ == ['The rate is 2.5. It was raised.'] and [t_['function']['name'] for t_ in FakeOllama.last['tools']] == ['web_search', 'read_page', 'show_chart', 'show_function', 'show_3d', 'show_figure', 'draw_picture'], 'asked on: the answer without its numbers')
    # never, kept with the chat; a model that can't; stopped on its way
    G.click('#web'); G.get_by_role('menuitemradio', name='Off').click(); ask(G, 'look up again'); expect(G.locator('#turns .answer').last).to_have_text('Again.', timeout=15_000); idle_(G); H.wait_for_function("(id) => window.__askcatData()[id].web === 'off'", arg=ids_); check([t_['function']['name'] for t_ in FakeOllama.last['tools']] == ['show_chart', 'show_function', 'show_3d', 'show_figure', 'draw_picture'] and G.locator('[data-web]').count() == 1, 'turned off for a chat: none of the web\'s tools given, the same in another browser')
    G.click('#web'); G.get_by_role('menuitemradio', name='Automatic').click(); web_('page-slow', True); ask(G, 'look up once more'); expect(G.locator('[data-web=live] [data-step=read][data-state=on]')).to_have_count(3, timeout=15_000); G.click('#stop'); idle_(G); web_('page-slow', False); expect(G.locator('[data-stopped]').last).to_be_visible(); expect(G.locator('[data-web]').last).to_have_text('Searched the web'); check(G.locator('[data-web]').last.locator('[data-step]').count() == 0, 'stopped while pages were on their way: at once, what had been done kept')
    # nothing after a search: said plainly, with the pages found and a way to try again, the same after a reload; a call written as words: never seen, not for a moment
    G.locator('#new-chat').click(); G.wait_for_selector('#empty'); ask(G, 'look up to nothing'); blank_ = G.locator('#turns [data-blank]'); expect(blank_).to_contain_text('The model ended without writing an answer.', timeout=15_000); idle_(G)
    for where_ in ('', 'loaded again: '):
        expect(blank_.locator('[data-blank-found] a')).to_have_count(2, timeout=15_000); links_ = blank_.locator('[data-blank-found] a').evaluate_all('(x) => x.map((e) => e.href)'); check(links_ == ['https://one.example/', 'https://two.example/'] and blank_.locator('[data-ask-again]').inner_text() == 'Try again', f'{where_}no answer came, though askcat read for it: said so, with the pages read and Try again ({links_})')
        if not where_: shot(G, 'web-blank.png'); G.reload(); expect(blank_).to_be_visible(timeout=15_000)
    was_ = G.locator('#turns [data-answer]').get_attribute('data-turn'); blank_.locator('[data-ask-again]').click(); check(G.evaluate('() => document.activeElement.id') == 'ask', 'Try again pressed: the focus is in the message box'); G.wait_for_function("(id) => { const e = document.querySelector('#turns [data-answer]'); return e && e.dataset.turn !== id && e.querySelector('[data-blank]') }", arg=was_, timeout=15_000); idle_(G); check(G.locator('#turns [data-answer]').count() == 1, 'Try again: asked anew, in its place')
    G.evaluate("() => { window.__leak = []; new MutationObserver(() => { const x = document.querySelector('#turns')?.textContent ?? ''; if (/<\\||tool_/.test(x)) window.__leak.push(x) }).observe(document.body, { childList: true, subtree: true, characterData: true }) }")
    ask(G, 'look up and leak'); expect(G.locator('#turns .answer').last).to_contain_text('It is seven.', timeout=20_000); idle_(G); kept_l = G.evaluate("() => JSON.stringify(window.__askcatData()[location.hash.slice(6)])"); check(G.evaluate('() => window.__leak') == [] and 'tool_resp' not in kept_l and G.locator('#turns .answer').last.inner_text().split() == ['Let', 'me', 'look.', 'It', 'is', 'seven.'], f"a call written as words: never in sight, nor kept; the answer comes ({G.locator('#turns .answer').last.inner_text()!r})")
    # how far the model may act by itself: asked before each thing, in every browser, with exactly what it would do
    card_ = lambda x=None: (x or G).locator('[data-ask]:not([inert])'); what_ = lambda x=None: card_(x).locator('[data-ask-what]'); rec_ = lambda: G.evaluate("() => { const c = window.__askcatData()[location.hash.slice(6)]; return [c.mode, c.allowed ?? [], c.turns.at(-1)] }")
    def mode_(name, x=None): (x or G).click('#mode'); (x or G).get_by_role('menuitemradio', name=name, exact=True).click()
    G.click('#model'); G.get_by_role('menuitemradio', name='vis-1').click(); G.locator('#new-chat').click(); G.wait_for_selector('#empty'); G.click('#mode'); modes_ = G.get_by_role('menuitemradio').all_inner_texts(); G.keyboard.press('Escape'); check(modes_ == ['Ask each time', 'Read by itself', 'Plan only', 'All by itself'] and G.locator('#mode').get_attribute('data-mode') == 'read', f'the modes; "All by itself" too, as a workspace has tools that change things ({modes_})')
    mode_('Ask each time'); ask(G, 'look up the fee'); expect(what_()).to_have_text('the rate now', timeout=15_000); ida_ = G.evaluate('() => location.hash.slice(6)'); shot(G, 'ask-card.png')
    expect(G.locator('[data-step]')).to_have_count(0)  # (those of the chat left, as it fades out; one taken unasked here would stay)
    check(G.evaluate("() => document.activeElement.id") == 'ask' and not boss.get('/api/askcat/asks').json()['asks'] == [], 'asked first: the words themselves, nothing searched yet, the focus still in the message box'); G.keyboard.type('123'); expect(card_()).to_have_count(1); check(G.input_value('#ask') == '123', 'what is typed in the message box answers nothing'); G.fill('#ask', '')
    H.locator(f'[data-chat="{ida_}"]').click(); expect(what_(H)).to_have_text('the rate now', timeout=15_000); card_(H).locator('[data-say=once]').click(); G.wait_for_function("() => document.querySelector('[data-ask]:not([inert]) [data-ask-what]')?.textContent.startsWith('https://one.example/')", polling='raf'); soon_m = G.evaluate("() => { const c = document.querySelector('[data-ask]:not([inert])'); return [[...c.querySelectorAll('[data-say]')].every((b) => b.disabled), [...document.querySelectorAll('[data-ask]')].map((e) => [Math.round(e.getBoundingClientRect().top), e.inert])] }"); check(soon_m[0], f'the next card takes no answer at first, so a press meant for the last allows nothing unread ({soon_m[1]})'); three_ = '\n'.join(f'https://{h}.example/' for h in ('one', 'two', 'broken')); texts_ = [what_(x_).evaluate('(e) => e.textContent') for x_ in (G, H) if expect(what_(x_)).to_contain_text('one.example', timeout=15_000) is None]; check(texts_ == [three_] * 2 and 'Read these pages?' in card_().inner_text(), f'the same card in another browser; answered there, both go on to the next: one card for the pages read at once, each by its whole address ({texts_})'); shot(G, 'ask-pages.png')
    cdm_ = G.context.new_cdp_session(G); G.evaluate("""() => { window.__e = null; const c = document.querySelector('[data-ask]:not([inert])'); c.focus() }"""); expect(card_().locator('[data-say=once]')).to_be_enabled(); [cdm_.send('Input.dispatchKeyEvent', {'type': k_, 'key': '2', 'code': 'Digit2', 'windowsVirtualKeyCode': 50}) for k_ in ('keyDown', 'keyUp')]; expect(G.locator('#turns .answer').last).to_contain_text('The rate is 2.5', timeout=20_000); idle_(G); expect(card_()).to_have_count(0); expect(card_(H)).to_have_count(0)
    G.wait_for_function("() => window.__askcatData()[location.hash.slice(6)].allowed?.length === 1"); r_ = rec_(); check(r_[0] == 'ask' and r_[1] == ['read_page'] and [(x['tool'], x['said']) for x in r_[2]['said']] == [('web_search', 'once'), ('read_page', 'chat')], f'2, on the card: allowed for this chat, so the other pages are read unasked ({r_[:2]})')
    G.locator('[data-said-toggle]').last.click(); expect(G.locator('[data-said]').last).to_contain_text('Web search: the rate now'); expect(G.locator('[data-said-toggle]').last).to_have_text('you allowed 2'); check(True, 'what was allowed is kept with the answer')
    mode_('Reading pages: ask again'); G.wait_for_function("() => !window.__askcatData()[location.hash.slice(6)].allowed.length"); check(G.locator('#mode').get_attribute('data-mode') == 'ask', 'taken back in the same menu')
    # no, with words; the page loaded again meanwhile; stopped; set to another mode
    ask(G, 'look up it once more'); expect(what_()).to_have_text('the rate now', timeout=15_000); G.reload(); expect(what_()).to_have_text('the rate now', timeout=15_000); check(True, 'loaded again: the card is there still'); expect(card_().locator('[data-say=no]')).to_be_enabled(); G.fill('[data-ask-words]', 'use what you know'); G.keyboard.press('Enter'); idle_(G); expect(G.locator('[data-said-toggle]').last).to_have_text('you refused 1'); told_m = [m['content'] for m in FakeOllama.last['messages'] if m['role'] == 'tool'][0]; check('The person said no' in told_m and 'use what you know' in told_m, 'no, and the words beside it go to the model')
    ask(G, 'look up again now'); expect(card_()).to_have_count(1, timeout=15_000); expect(card_(H)).to_have_count(1, timeout=15_000); G.click('#stop'); expect(card_()).to_have_count(0); expect(card_(H)).to_have_count(0, timeout=15_000); idle_(G); check(True, 'stopped: the card goes, in both')
    ask(G, 'look up in another mode'); expect(card_()).to_have_count(1, timeout=15_000); mode_('Read by itself'); expect(card_()).to_have_count(0, timeout=15_000); idle_(G); expect(G.locator('#turns .answer').last).to_contain_text('The rate is 2.5'); check(not rec_()[2].get('said'), 'set to read by itself while it asks: it goes on, unasked')
    # a plan, and its go-ahead
    mode_('Plan only'); ask(G, 'look up and plan it'); idle_(G); expect(G.locator('#go-ahead')).to_be_visible(timeout=15_000); check('Plan only' in FakeOllama.last['messages'][0]['content'] and rec_()[2]['plan'] is True, 'plan only: the model is told'); shot(G, 'plan.png'); G.click('#go-ahead-mode'); G.get_by_role('menuitemradio', name='Ask each time').click(); G.click('#go-ahead'); expect(G.locator('#go-ahead')).to_have_count(0); idle_(G); r_ = rec_(); check(r_[0] == 'ask' and G.locator('#turns [data-mine]').last.inner_text() == 'Go ahead with the plan.' and not r_[2].get('plan'), f'Go ahead: in the mode chosen beside it ({r_[0]})')
    # a temporary chat asks in its own page alone
    G.locator('#new-chat').click(); G.wait_for_selector('#empty'); G.click('#temp-chat'); mode_('Ask each time'); ask(G, 'look up a secret'); expect(card_()).to_have_count(1, timeout=15_000); check(boss.get('/api/askcat/asks').json()['asks'] == [], 'a temporary chat: asked in its own page alone'); card_().locator('[data-say=no]').click(); idle_(G); G.click('#temp-chat'); G.get_by_role('menuitem').last.click(); G.click('#temp-end'); expect(G.locator('#temp-leave')).to_have_count(0); G.wait_for_selector('#empty'); check(G.locator('#mode').get_attribute('data-mode') == 'read', 'a mode picked for one new chat is that one\'s: the next starts with the account\'s'); mode_('Ask each time')
    # what new chats start with; the furthest an admin lets an account go
    settings_(G, 'chats'); G.wait_for_selector('#new-mode'); shot(G, 'new-mode.png'); G.locator('#new-mode button').first.click(); G.get_by_role('menuitemradio', name='Plan only').click(); expect(G.locator('[role=menu]')).to_have_count(0); expect(G.locator('#new-mode button').first).to_contain_text('Plan only'); G.keyboard.press('Escape'); expect(G.locator('#settings')).to_have_count(0); G.locator('#new-chat').click(); G.click('#model'); G.get_by_role('menuitemradio', name='vis-1').first.click(); expect(G.locator('#mode')).to_have_attribute('data-mode', 'plan', timeout=10_000); boss.put('/api/askcat/mode', json={'mode': 'read'}).raise_for_status(); check(True, 'what a new chat starts with, set in Settings')
    me_m = next(a for a in boss.get('/api/askcat/admin').json()['accounts'] if a['username'] == 'boss')['id']; boss.put(f'/api/askcat/admin/accounts/{me_m}/most', json={'most': 'ask'}).raise_for_status(); G.reload(); G.wait_for_selector('#mode'); G.click('#mode'); expect(G.get_by_role('menuitemradio', name='Read by itself')).to_have_attribute('aria-disabled', 'true', timeout=10_000); G.keyboard.press('Escape'); boss.put(f'/api/askcat/admin/accounts/{me_m}/most', json={'most': 'all'}).raise_for_status(); check(True, "past the admin's furthest: shown, not to be chosen")
    # a phone, in Korean
    Q.set_viewport_size({'width': 360, 'height': 740}); Q.reload(); Q.wait_for_selector('#mode'); Q.click('#model'); Q.get_by_role('menuitemradio', name='vis-1').first.click(); mode_('매번 묻기', Q); Q.fill('#ask', 'look up by phone'); Q.click('#send'); expect(card_(Q)).to_be_visible(timeout=15_000); b_ = [card_(Q).bounding_box(), *(x.bounding_box() for x in Q.locator('[data-say]').all())]; check(all(x['x'] >= 0 and x['x'] + x['width'] <= 360 for x in b_), 'on a phone the card and its buttons fit'); shot(Q, 'ask-phone.png'); card_(Q).locator('[data-say=no]').click(); expect(card_(Q)).to_have_count(0)
    G.evaluate("(id) => { location.hash = '#chat/' + id }", ids_)
    G.click('#model'); G.get_by_role('menuitemradio', name='tiny-1').click(); expect(G.locator('#web')).to_have_attribute('data-web-mode', 'unable'); check(G.locator('#web').get_attribute('title') == 'This model can’t search the web.', "a model that takes no tools says it can't")
    # the message box's row on narrow phones, in both languages: with nothing on its way, and with an answer on its way (held by a card) and something typed, so Stop and Send are both there
    E_ = browse('en-US', touch=True); connect(E_, 'boss'); E_.wait_for_selector('#empty')
    ROW_ = "() => { const b = document.querySelector('#composer').getBoundingClientRect(); return [...document.querySelectorAll('#composer-row button')].filter((e) => e.id !== 'think-level').map((e) => { const r = e.getBoundingClientRect(); return [e.id, Math.round(r.left - b.left), Math.round(b.right - r.right), Math.round(r.width)] }) }"
    def row_still_(x):  # (its motion over: the same over 12 frames)
        x.evaluate("""(f) => new Promise((done) => { const look = eval(f); let was = '', n = 0; const go = () => { const now = JSON.stringify(look()); n = now === was ? n + 1 : 0; was = now; n >= 12 ? done() : requestAnimationFrame(go) }; go() })""", ROW_); return x.evaluate(ROW_)
    FakeOllama.installed.append('gemma4:e4b')  # (the longest name of those on the server)
    for x_, tongue_, ask_each_ in ((Q, 'ko', '매번 묻기'), (E_, 'en', 'Ask each time')):
        x_.set_viewport_size({'width': 360, 'height': 740}); x_.reload(); expect(x_.locator('#web')).to_be_visible(timeout=15_000); x_.wait_for_function("() => !document.querySelector('#turns[data-busy]')"); x_.click('#model'); x_.get_by_role('menuitemradio', name='gemma4:e4b').first.click(); mode_(ask_each_, x_)
        for on_, files_ in ((False, False), (True, True), (False, True)):  # (with a file in the chat there's the Library's button too)
            if on_: x_.set_input_files('#attach-input', str(note)); expect(x_.locator('#attached .animate-spin')).to_have_count(0, timeout=10_000); expect(x_.locator('#attached [data-file]')).to_have_count(1); ask(x_, 'look up and hold'); expect(card_(x_)).to_have_count(1, timeout=15_000)
            elif files_: x_.click('#stop'); expect(card_(x_)).to_have_count(0); expect(x_.locator('#library')).to_be_visible()
            x_.fill('#ask', 'x')
            for w_, h_ in ((320, 640), (360, 740), (390, 800)):
                x_.set_viewport_size({'width': w_, 'height': h_}); expect(x_.locator('#send')).to_be_visible(); expect(x_.locator('#stop')).to_have_count(1 if on_ else 0); expect(x_.locator('#library')).to_have_count(1 if files_ and w_ != 320 and not (on_ and w_ == 360) else 0); fit_ = row_still_(x_)
                name_w = x_.evaluate("() => { const e = document.querySelector('#model span'); return [e.textContent, e.clientWidth, e.scrollWidth, document.querySelector('#think').textContent] }"); check(name_w[0] == 'gemma4:e4b' and name_w[3] == '' and (name_w[2] <= name_w[1] + 1 if not on_ else name_w[1] >= 24), f"the model's name stays at {w_}, {tongue_}; Reasoning is its icon ({name_w})")
                check(all(b[1] >= 0 and b[2] >= 0 and b[3] >= 24 for b in fit_) and all(a[1] + a[3] <= b[1] for a, b in zip(fit_, fit_[1:])) and x_.locator('#think').get_attribute('aria-label') in ('추론', 'Reasoning'), f"the message box's row fits at {w_}, {tongue_}, {'an answer on its way' if on_ else 'at rest'}{', files in the chat' if files_ else ''} ({[(b[0], b[1], b[2], b[3]) for b in fit_]})")
            x_.fill('#ask', '')
    FakeOllama.installed.remove('gemma4:e4b'); E_.context.close()
    shot(Q, 'web-phone.png')
    P.close(); H.context.close(); G.context.close()

    # ---------- 1.0.0-dev.20: the shortcuts the menus show, pressed as a person does (real keys, on what has the focus by itself) ----------
    T = browse(); connect(T, 'boss'); T.wait_for_selector('#empty'); t0_ = int(time.time() * 1000)
    put_(*({'k': 'chat', 'id': f'ky-{n}', 'title': f'Key {n}', 'named': True, 'model': 'ollama/tiny-1', 'at': t0_ + n} for n in range(1, 5)), *({'k': 'turn', 'chat': f'ky-{n}', 'turn': {'id': f'ky-{n}-{i}', 'role': 'assistant' if i else 'user', 'content': f'words {n} {i}', 'at': t0_ + n * 10 + i, 'model': 'ollama/tiny-1'}} for n in range(1, 5) for i in (0, 1)),
         {'k': 'group', 'id': 'ky-g', 'title': 'Key group', 'at': t0_}, {'k': 'place', 'id': 'ky-g', 'parent': None, 'rank': -1e9}, {'k': 'place', 'id': 'ky-4', 'parent': 'ky-g', 'rank': 0})
    row_ = lambda i: T.locator(f'#chat-list [role=tree] [data-chat="ky-{i}"]'); expect(row_(3)).to_be_visible(timeout=10_000)
    if not row_(4).count(): row_('g').click()
    expect(row_(4)).to_be_visible(); row_(1).click(); T.wait_for_function("() => location.hash === '#chat/ky-1'"); cdp_ = T.context.new_cdp_session(T)
    def rc_(i, at=None): expect(T.locator('[role=menu]')).to_have_count(0); (at or row_(i)).click(button='right', **({'position': {'x': 8, 'y': 8}} if at else {})); T.wait_for_function("() => document.activeElement?.closest('[role=menu][data-state=open]')")  # (the menu has the focus: some 20 ms, before which nobody presses a key)
    def shut_(): T.keyboard.press('Escape'); expect(T.locator('[role=menu]')).to_have_count(0)
    def raw_(key, code): [cdp_.send('Input.dispatchKeyEvent', {'type': k, 'key': key, 'code': code, 'windowsVirtualKeyCode': 229 if key == 'Process' else 68}) for k in ('keyDown', 'keyUp')]
    def other_(): b = row_(3).bounding_box(); T.mouse.move(b['x'] + 30, b['y'] + 10)
    def between_(open_, shut): rc_(2); shut_(); open_(); shut(); row_(2).click(button='right'); shut_()
    D_ = lambda: T.keyboard.press('d')
    ways_ = {
        'its menu open': lambda: (rc_(2), D_()), 'its menu open, the pointer on another row': lambda: (rc_(2), other_(), D_()), 'its menu shut again': lambda: (rc_(2), shut_(), D_()),
        'its menu shut, the pointer on another row': lambda: (rc_(2), shut_(), other_(), D_()), 'a Hangul keyboard (ㅇ)': lambda: (rc_(2), raw_('ㅇ', 'KeyD')), 'its IME (Process), the menu shut': lambda: (rc_(2), shut_(), raw_('Process', 'KeyD')), 'Caps Lock': lambda: (rc_(2), raw_('D', 'KeyD')),
        'after the find panel': lambda: (between_(lambda: (T.click('#find-open'), expect(T.locator('#find-q')).to_be_focused()), lambda: (T.keyboard.press('Escape'), expect(T.locator('#find-pane')).to_have_count(0))), D_()),
        'after Settings': lambda: (between_(lambda: (settings_(T), T.wait_for_selector('#my-keys')), lambda: (T.keyboard.press('Escape'), expect(T.locator('#settings')).to_have_count(0))), D_()),
        'after the trash': lambda: (between_(lambda: (T.click('#trash-row'), T.wait_for_selector('#trash')), lambda: (T.keyboard.press('Escape'), expect(T.locator('#trash')).to_have_count(0))), D_()),
    }
    bad_ = []
    for how_, do_ in ways_.items():
        do_()
        try: expect(row_(2)).to_have_count(0, timeout=3_000)
        except AssertionError: bad_.append(how_); T.keyboard.press('Escape'); continue
        if row_(1).count() != 1 or T.evaluate('() => location.hash') != '#chat/ky-1': bad_.append(f'{how_}: the open chat went')
        T.keyboard.press('Control+z'); expect(row_(2)).to_be_visible()
    check(not bad_, f'D on a row, not the chat shown, each way ({len(ways_)} ways; failing: {bad_})')
    fav_ = lambda i: T.evaluate('(i) => !!window.__askcatData()[i].fav', f'ky-{i}'); bad_ = []
    def tried_(name, ok):
        for _ in range(60):
            if ok(): return
            T.wait_for_timeout(50)
        bad_.append(name)
    for shut in (False, True):
        at_ = 'menu shut' if shut else 'menu open'; go_ = lambda i: (rc_(i), shut_() if shut else None); naming_ = lambda: T.evaluate("() => document.activeElement.hasAttribute('data-naming')")
        go_(2); T.keyboard.press('f'); tried_(f'F, {at_}', lambda: fav_(2)); go_(2); T.keyboard.press('f'); tried_(f'F again, {at_}', lambda: not fav_(2))
        go_(2); T.keyboard.press('F2'); tried_(f'F2, {at_}', naming_); T.keyboard.press('Escape')
        go_(2); T.keyboard.press('Enter'); tried_(f'Enter, {at_}', lambda: T.evaluate('() => location.hash') == '#chat/ky-2'); row_(1).click(); T.wait_for_function("() => location.hash === '#chat/ky-1'")
        go_(4); T.keyboard.press('Shift+D'); tried_(f'Shift+D, {at_}', lambda: T.evaluate("() => !window.__askcatData()['ky-4'].parent")); T.keyboard.press('Control+z'); tried_(f'and undone, {at_}', lambda: T.evaluate("() => window.__askcatData()['ky-4'].parent") == 'ky-g')
        go_('g'); T.keyboard.press('Shift+N'); tried_(f'Shift+N, {at_}', lambda: naming_() and T.evaluate("() => Object.values(window.__askcatData()).some((c) => c.kind === 'group' && c.parent === 'ky-g' && !c.trashed)")); T.keyboard.press('Escape')
        new_ = T.evaluate("() => Object.values(window.__askcatData()).find((c) => c.kind === 'group' && c.parent === 'ky-g' && !c.trashed)?.id")
        if new_: rc_(0, T.locator(f'[data-chat="{new_}"]')); T.keyboard.press('d'); expect(T.locator(f'[data-chat="{new_}"]')).to_have_count(0)
        go_(2); T.keyboard.press('Control+a'); tried_(f'Ctrl+A, {at_}', lambda: T.locator('#chat-list [data-picked]').count() > 4); row_(1).click(); expect(T.locator('#chat-list [data-picked]')).to_have_count(0)
    rc_(2); lit_ = lambda w: T.wait_for_function("(w) => document.querySelector('[role=menu] [data-highlighted]')?.dataset.item === w", arg=w); T.mouse.move(700, 400); T.keyboard.press('ArrowDown'); lit_('Open'); T.keyboard.press('ArrowDown'); lit_('Rename'); T.keyboard.press('Enter'); tried_('a row reached by the arrows, then Enter: that row', lambda: T.evaluate("() => document.activeElement.hasAttribute('data-naming')")); T.keyboard.press('Escape')
    row_(2).click(); row_(3).click(modifiers=['Control']); T.keyboard.press('d'); tried_('two picked with Ctrl, D', lambda: row_(2).count() == 0 and row_(3).count() == 0); T.keyboard.press('Control+z'); expect(row_(3)).to_be_visible()
    check(not bad_, f'F, F2, Enter, Shift+D, Shift+N, Ctrl+A, with the menu open and shut; several picked (failing: {bad_})'); bad_ = []
    # a chat clicked: the message box has the focus, where letters are letters; F2 types nothing, and renames
    row_(3).click(); T.wait_for_function("() => location.hash === '#chat/ky-3'"); expect(T.locator('#ask')).to_be_focused(); T.keyboard.type('df'); ok_ = T.input_value('#ask') == 'df' and row_(3).count() == 1 and not fav_(3); T.keyboard.press('F2'); tried_('F2 from the message box', lambda: T.evaluate("() => document.activeElement.hasAttribute('data-naming')")); T.keyboard.press('Escape')
    check(ok_ and not bad_, 'a chat clicked, then D and F typed: two letters in the message box, the chat as it was; F2 renames it'); T.fill('#ask', '')
    # the conversation's menu, and the trash's
    T.context.grant_permissions(['clipboard-read', 'clipboard-write']); clip_ = lambda: T.evaluate('() => navigator.clipboard.readText()'); T.evaluate("() => navigator.clipboard.writeText('-')"); ans_ = T.locator('[data-turn=ky-3-1] .answer'); rc_(0, ans_); T.keyboard.press('Control+c'); tried_('Ctrl+C in the conversation\'s menu', lambda: clip_() == 'words 3 1')
    rc_(0, ans_); T.keyboard.press('Control+a'); tried_('Ctrl+A there', lambda: 'words 3 0' in T.evaluate('() => getSelection().toString()')); T.evaluate('() => getSelection().removeAllRanges()')
    for shut in (False, True): rc_(0, ans_); (shut_() if shut else None); T.keyboard.press('i'); tried_(f'I there, the menu {"shut" if shut else "open"}', lambda: T.locator('[data-info], #info').count() > 0); T.keyboard.press('Escape'); T.wait_for_timeout(250)
    rc_(2); T.keyboard.press('d'); expect(row_(2)).to_have_count(0); rc_(3); T.keyboard.press('d'); expect(row_(3)).to_have_count(0)
    tr_ = lambda i: T.locator(f'#trash [data-trashed="ky-{i}"]')
    T.click('#trash-row'); expect(tr_(2)).to_be_visible()
    for shut in (False, True): tr_(2).locator('[data-row]').click(button='right', position={'x': 60, 'y': 12}); T.wait_for_function("() => document.activeElement?.closest('[role=menu][data-state=open]')"); (shut_() if shut else None); T.keyboard.press('d'); tried_(f'D in the trash, the menu {"shut" if shut else "open"}: asked first', lambda: T.locator('#confirm-cancel').count() > 0); T.click('#confirm-cancel'); expect(T.locator('#confirm')).to_have_count(0)
    tr_(2).locator('[data-row]').click(button='right', position={'x': 60, 'y': 12}); T.wait_for_function("() => document.activeElement?.closest('[role=menu][data-state=open]')"); T.keyboard.press('r'); tried_('R in the trash, the menu open', lambda: tr_(2).count() == 0); tr_(3).locator('[data-row]').click(button='right', position={'x': 60, 'y': 12}); T.wait_for_function("() => document.activeElement?.closest('[role=menu][data-state=open]')"); shut_(); T.keyboard.press('r'); tried_('R there, the menu shut', lambda: tr_(3).count() == 0); T.keyboard.press('Escape'); expect(T.locator('#trash')).to_have_count(0); expect(row_(2)).to_be_visible(); expect(row_(3)).to_be_visible()
    check(not bad_, f'the conversation\'s menu and the trash\'s: their keys, the menu open and shut (failing: {bad_})')

    # ---------- a temporary chat ----------
    conf_ = pathlib.Path(data, 'config.toml'); kept_conf = conf_.read_text(); conf_.write_text(kept_conf.rstrip('\n') + '\nlight_model = "light-1"\n'); U = browse(); connect(U, 'boss'); U.wait_for_selector('#empty')
    def everywhere_(word):  # (any file of the server's: the database, its journal, the stored files)
        w = word.encode(); return sorted({p.name for p in pathlib.Path(data).rglob('*') if p.is_file() and not p.is_symlink() and w in p.read_bytes()})
    here_ = lambda word: T.evaluate("async (w) => [JSON.stringify(await window.__askcatKept() ?? null).includes(w), JSON.stringify({ ...localStorage }).includes(w), JSON.stringify({ ...sessionStorage }).includes(w), location.href.includes(w)]", word); there_ = lambda word: U.evaluate('(w) => JSON.stringify(window.__askcatData()).includes(w)', word)
    row_(1).click(); T.wait_for_function("() => location.hash === '#chat/ky-1'"); b_ = [T.locator(x).bounding_box()['x'] for x in ('#find-open', '#temp-chat')]; T.click('#temp-chat'); expect(T.locator('#temp-line')).to_contain_text('it’s gone with its files'); T.wait_for_timeout(450); shot(T, 'temp-empty.png')
    lit_ = T.get_attribute('#temp-chat', 'aria-pressed'); T.click('#temp-chat'); expect(T.locator('#temp-line')).to_have_count(0); off_ = T.get_attribute('#temp-chat', 'aria-pressed'); T.click('#temp-chat'); expect(T.locator('#temp-line')).to_be_visible(); check(b_[0] < b_[1] and (lit_, off_) == ('true', 'false') and T.evaluate('() => location.hash') == '', 'its button, after the others: from a chat to an empty temporary one; pressed there, an ordinary one, and back')
    n_ = T.locator('#chat-list [role=tree] [data-chat]').count(); T.click('#model'); T.get_by_role('menuitemradio', name='tiny-1').click(); T.set_input_files('#attach-input', {'name': 'giraffe.txt', 'mimeType': 'text/plain', 'buffer': b'quokka notes'}); expect(T.locator('#attached')).to_contain_text('giraffe.txt'); T.wait_for_function("() => !document.querySelector('#attached .animate-spin')"); T.fill('#ask', 'again zebrafish'); expect(T.locator('#send')).to_be_enabled(timeout=10_000); T.keyboard.press('Enter'); expect(T.locator('#turns .answer')).to_have_text('It is unknown.', timeout=20_000); idle_(T)
    expect(T.locator('#followups button')).not_to_have_count(0, timeout=20_000); check(True, 'what might be said next is suggested in it too'); expect(T.locator('#temp-title')).to_have_text('Temporary chat')
    ask(T, 'again walrus'); expect(T.locator('#turns .answer')).to_have_count(2, timeout=20_000); idle_(T); T.wait_for_timeout(1200)
    seen_ = {w: (everywhere_(w), here_(w), there_(w)) for w in ('zebrafish', 'walrus')}; check(all(not a and not any(b) and not c_ for a, b, c_ in seen_.values()) and T.locator('#chat-list [role=tree] [data-chat]').count() == n_ and T.evaluate('() => location.hash') == '', f'nothing of it on the server, in this browser\'s storage, the list, the address or another browser ({seen_})'); shot(T, 'temp-chat.png')
    T.click('#search'); T.fill('#chat-search', 'zebrafish'); expect(T.locator('#chat-found')).to_contain_text('Nothing found'); T.keyboard.press('Escape'); file_ = T.evaluate("() => window.__askcatData()[window.__askcatTemp()].turns[0].files[0].node"); held_ = lambda n: __import__('sqlite3').connect(next(pathlib.Path(data).glob('*.db'))).execute('select (select count(*) from askcat_files where node = ? and temp = 1), (select count(*) from store_nodes where id = ?)', (n, n)).fetchone(); check(held_(file_) == (1, 1), 'its file is told to the server as a temporary one\'s')
    # edited, undone; Edit has no New branch
    T.locator('#turns [data-mine]').last.click(button='right'); rows_t = menu_rows_(T) if 'menu_rows_' in globals() else T.locator('[role=menuitem]').all_inner_texts(); T.keyboard.press('Escape'); check(not any('branch' in x for x in rows_t), 'no branches of it')
    T.locator('#turns [data-mine]').last.hover(); T.locator('#turns [data-edit]').last.click(); T.fill('[data-editing] textarea', 'again pangolin'); T.keyboard.press('Enter'); expect(T.locator('#turns [data-mine]').last).to_have_text('again pangolin'); idle_(T); T.locator('#turns').click(position={'x': 4, 'y': 4}); T.keyboard.press('Control+z'); expect(T.locator('#turns [data-mine]').last).to_have_text('again walrus'); check(not everywhere_('pangolin'), 'Edit and its Undo work in it, nothing of that kept')
    # leaving it: asked once; stayed; the browser's Back too; a reload is the browser's question
    row_(2).click(); expect(T.locator('#temp-leave')).to_be_visible(); T.wait_for_timeout(250); shot(T, 'temp-leave.png'); T.click('#temp-stay'); expect(T.locator('#temp-leave')).to_have_count(0); expect(T.locator('#temp-title')).to_be_visible(); T.go_back(wait_until='commit'); expect(T.locator('#temp-leave')).to_be_visible(); T.keyboard.press('Escape'); expect(T.locator('#temp-leave')).to_have_count(0); expect(T.locator('#turns [data-mine]')).to_have_count(2)
    asks_ = []; T.once('dialog', lambda d: (asks_.append(d.type), d.dismiss()))
    try: T.reload(timeout=3_000)
    except Exception: pass
    check(asks_ == ['beforeunload'] and T.locator('#turns [data-mine]').count() == 2, 'left for another chat, by Back: asked, and stayed in; reloaded: the browser asks')
    # ended: gone, with its file
    row_(2).click(); T.click('#temp-end'); T.wait_for_function("() => location.hash === '#chat/ky-2'"); expect(T.locator('#temp-title')).to_have_count(0)
    for _ in range(100):
        if held_(file_) == (0, 0): break
        T.wait_for_timeout(100)
    check(held_(file_) == (0, 0) and T.evaluate("() => window.__askcatTemp()") is None and 'zebrafish' not in T.evaluate('() => JSON.stringify(window.__askcatData())'), f'ended: it is gone, and its file from the server ({held_(file_)})')
    # kept while it's answered: where it stands, then everywhere
    T.click('#temp-chat'); expect(T.locator('#temp-line')).to_be_visible(); ask(T, 'again armadillo'); expect(T.locator('#turns .answer')).to_have_text('Again.', timeout=20_000); idle_(T); ask(T, 'a lengthy capybara'); expect(T.locator('#turns .answer').last).to_contain_text('line 1', timeout=15_000)
    T.evaluate("() => { window.__same = document.querySelector('#turns'); window.__row = document.querySelector('#turns [data-turn]'); window.__top = document.querySelector('#composer').getBoundingClientRect().top }"); T.click('#temp-chat'); expect(T.get_by_role('menuitem', name='Keep as a chat')).to_be_visible(); shot(T, 'temp-menu.png'); T.get_by_role('menuitem', name='Keep as a chat').click(); T.wait_for_function("() => location.hash.startsWith('#chat/')"); kid_ = T.evaluate("() => location.hash.slice(6)")
    still_ = T.evaluate("() => [window.__same === document.querySelector('#turns'), window.__row.isConnected, document.querySelector('#composer').getBoundingClientRect().top === window.__top, !!document.querySelector('#turns[data-busy]')]"); check(all(still_), f'kept while an answer is written: nothing drawn anew, nothing jumps, the answer goes on ({still_})'); expect(T.locator('#temp-title')).to_have_count(0); check(T.get_attribute('#temp-chat', 'aria-pressed') == 'false', 'its button is dark again, with no way back')
    idle_(T, 40_000); U.wait_for_function("(id) => { const c = window.__askcatData()[id]; return c?.turns.length === 4 && c.turns[3].took_ms }", arg=kid_, timeout=20_000); same_ = [p_.evaluate("(id) => window.__askcatData()[id].turns.map((t) => [t.role, t.content])", kid_) for p_ in (T, U)]; check(same_[0] == same_[1] and [x[1] for x in same_[0]][0::2] == ['again armadillo', 'a lengthy capybara'] and everywhere_('armadillo'), 'and it is an ordinary chat in another browser, all of it, in order'); U.wait_for_function("(id) => window.__askcatData()[id].auto", arg=kid_, timeout=20_000); check(True, 'named as any other')
    T.reload(); expect(T.locator('#turns [data-mine]').first).to_have_text('again armadillo', timeout=15_000); check(T.evaluate("() => location.hash.slice(6)") == kid_, 'reloaded: it is there'); conf_.write_text(kept_conf)

    # ---------- the panel: from under the bar; the glass that comes down ----------
    put_({'k': 'chat', 'id': 'lg', 'title': 'Five hundred', 'named': True, 'model': 'ollama/tiny-1', 'at': t0_ + 99}, *({'k': 'turn', 'chat': 'lg', 'turn': {'id': f'lg-{n}', 'role': 'assistant' if n % 2 else 'user', 'content': (f'Answer {n}. ' + 'Some **words** of `it`. ' * 30 + '\n\n- one\n- two\n\n$x_{' + str(n) + '}$') if n % 2 else f'Question {n}', 'at': t0_ + n * 1000, 'model': 'ollama/tiny-1'}} for n in range(500)), {'k': 'milestone', 'chat': 'lg', 'turn': 'lg-0', 'at': t0_, 'line': 'first'}, {'k': 'milestone', 'chat': 'lg', 'turn': 'lg-250', 'at': t0_, 'line': 'middle'})
    T.locator('[data-chat=lg]').click(); expect(T.locator('#turns [data-turn]')).to_have_count(500, timeout=20_000); T.evaluate("() => { const e = document.querySelector('#turns').closest('[data-scroller]'); e.dispatchEvent(new WheelEvent('wheel', { bubbles: true })); e.scrollTop = e.scrollHeight / 2 }"); T.wait_for_timeout(1500)
    REC = """([acts, ms]) => new Promise((done) => { const q = (s) => document.querySelector(s), r = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return [b.left, b.top, b.width, b.height, +getComputedStyle(e).opacity] }, out = [], t0 = performance.now(); let i = 0
      const bar = [...q('header').querySelectorAll('button')]
      const look = (now) => { while (i < acts.length && now - t0 >= acts[i][1]) q(acts[i++][0]).click(); out.push({ t: now - t0, bar: bar.map(r), head: r(q('header')), btn: r(q('#find-open')), box: r(q('[data-find-box]')), n: document.querySelectorAll('[data-find-box]').length, col: r(q('#turns')), panel: r(q('#chat-panel')), focus: document.activeElement.id, list: r(q('[data-find-list]')), top: q('#turns').closest('[data-scroller]').scrollTop }); now - t0 < ms ? requestAnimationFrame(look) : done(out) }
      requestAnimationFrame(look) })"""
    # (settled first: the fonts in, and the bar where it stays for two frames running (it was measured mid-move once, 1.8 px off))
    SETTLED = "(sel) => document.fonts.ready.then(() => new Promise((r) => { const at = () => JSON.stringify(document.querySelector(sel).getBoundingClientRect()); let was = at(), n = 0; const look = () => { const now = at(); n = now === was ? n + 1 : 0; was = now; n >= 2 ? r(true) : requestAnimationFrame(look) }; requestAnimationFrame(look) }))"
    def rec_(sel, ms): T.hover(sel); T.wait_for_timeout(700); T.wait_for_function(SETTLED, arg=sel); T.evaluate('(a) => { window.__rec = (' + REC + ')(a) }', [[], ms]); T.mouse.down(); T.mouse.up(); return T.evaluate('() => window.__rec')
    off_ = lambda rows: max(abs(a[k] - b[k]) for r in rows for a, b in zip(r['bar'] + [r['head']], rows[0]['bar'] + [rows[0]['head']]) for k in range(4))
    gaps_ = lambda rows: sorted((round(b['t'] - a['t'], 1) for a, b in zip(rows, rows[1:])), reverse=True)
    for w_ in (1280, 1920):
        T.set_viewport_size({'width': w_, 'height': 800}); T.wait_for_timeout(400)
        rows = rec_('#find-open', 1200); box_ = [r['box'] for r in rows if r['box']]; b0_ = next(r['btn'] for r in rows if r['box']); f_ = [b0_[0] + b0_[2] / 2, b0_[1] + b0_[3] / 2]; wide_ = [b[2] for b in box_]; peak_ = wide_.index(max(wide_)); col_ = [r['col'][0] for r in rows]; c0_ = box_[0]; last_b = box_[-1]; pan_ = rows[-1]['panel']  # (f_: the button where it is in the very frame the circle first is)
        check(off_(rows) <= 0.5, f'{w_}: nothing in the bar moves ({off_(rows):.2f}px)'); check(abs(c0_[0] + c0_[2] / 2 - f_[0]) <= 1 and abs(c0_[1] + c0_[3] / 2 - f_[1]) <= 1.5 and abs(c0_[2] - c0_[3]) <= 0.5 and rows[-1]['n'] == 1, f'{w_}: a circle, right on the button ({[round(x, 1) for x in c0_]}, {[round(x, 1) for x in f_]})')
        check(all(b >= a - 0.2 for a, b in zip(wide_[:peak_], wide_[1:peak_ + 1])) and last_b[2] * 1.01 < max(wide_) < last_b[2] * 1.2 and len({round(b[3], 1) for b in box_}) == 1 and pan_[0] < last_b[0] and last_b[0] + last_b[2] < pan_[0] + pan_[2] and last_b[1] >= 48, f'{w_}: it only widens, past its width ({max(wide_):.0f}) and back ({last_b[2]:.0f}), as high as it was, in the panel')
        from_ = next(i for i, r in enumerate(rows) if r['box']); focus_, step_, tops_ = next((i for i, r in enumerate(rows) if r['focus'] == 'find-q'), 99) - from_, max(b - a for a, b in zip(col_, col_[1:])), max(r['top'] for r in rows) - min(r['top'] for r in rows)
        check(focus_ <= 2 and step_ <= 0.5 and abs((col_[0] - col_[-1]) - pan_[2] / 2) <= 1 and {round(r['col'][2], 1) for r in rows} == {768.0} and tops_ <= 1, f'{w_}: typing goes to it from the first; the conversation slides aside by half the panel ({col_[0] - col_[-1]:.0f}px), as wide as it was, where it was read (focus at frame {focus_}, back {step_:.1f}, scrolled {tops_:.1f}px, width {sorted({round(r["col"][2], 1) for r in rows})})')
        T.wait_for_timeout(300); opened_ = [(gaps_(rows), gaps_(T.evaluate(REC, [[], 900])))]
        rows = rec_('#find-open', 700); fade_ = [r['box'] for r in rows if r['box']]; check(max(abs(b[k] - fade_[0][k]) for b in fade_ for k in range(4)) <= 0.5 and fade_[-1][4] < 0.4 and rows[-1]['box'] is None and abs(rows[-1]['col'][0] - col_[0]) <= 0.5 and off_(rows) <= 0.5, f'{w_}: shut, the box fades where it is, the conversation back where it was')
        # (opened three times, and judged by the middle one: a frame over 50 ms, or more than three over 25, is too much, and two such openings of the three fail. Why three: one frame, the opening's own, is long nearly each time, and now and
        # then two or three more are, at no fixed time and from no known cause (1.0.0-dev.22 and dev.24 alike: 20_dev24_memory.md), so a single opening went over by itself in 2 full runs of 5. Each is printed, so a slow drift is seen. If this
        # fails, look into it: the limits aren't to be loosened)
        for _ in range(2): rows = rec_('#find-open', 1200); T.wait_for_timeout(300); opened_.append((gaps_(rows), gaps_(T.evaluate(REC, [[], 900])))); rec_('#find-open', 700)
        over_ = [g[0] > max(50, r[0] * 2) or sum(x > 25 for x in g) > 3 for g, r in opened_]
        check(sum(over_) < 2, f"{w_}: 500 messages, no long frames, opened three times ({'; '.join(f'{g[:4]} ms, {sum(x > 25 for x in g)} over 25, at rest {r[0]}' + (' OVER' if o else '') for (g, r), o in zip(opened_, over_))})")
    T.set_viewport_size({'width': 1280, 'height': 800}); T.wait_for_timeout(400); rows = T.evaluate(REC, [[['#find-open', 0], ['#find-open', 150], ['#find-open', 230]], 1300]); box_ = [r['box'] for r in rows if r['box']]; jump_ = max(abs(b[0] + b[2] - a[0] - a[2]) + abs(b[1] - a[1]) for a, b in zip(box_, box_[1:])); check(all(r['n'] <= 1 for r in rows) and jump_ < 40 and rows[-1]['box'] and abs(rows[-1]['box'][4] - 1) < 0.01 and T.locator('[data-find-box]').count() == 1, f'pressed again, and again, on its way: one box, from where it is, to its place (at most {jump_:.0f}px between two frames)')
    rows = T.evaluate(REC, [[['#milestones-open', 0]], 700]); check(len({round(r['col'][0], 1) for r in rows}) == 1 and off_(rows) <= 0.5 and rows[-1]['box'] is None and T.locator('#milestone-list').is_visible(), 'from finding to the milestones: the conversation where it is'); rows = T.evaluate(REC, [[['#find-open', 0]], 900]); box_ = [r['box'] for r in rows if r['box']]; check(len({round(r['col'][0], 1) for r in rows}) == 1 and abs(box_[0][2] - 36) < 1 and box_[-1][2] > 100, 'and back: the glass comes down again, the conversation where it is'); T.click('#panel-close'); expect(T.locator('#chat-panel')).to_have_count(0)
    T.locator('#ask').focus(); T.keyboard.press('Control+f'); T.keyboard.type('Question 4', delay=0); expect(T.locator('#find-q')).to_have_value('Question 4'); check(True, 'Ctrl+F the same, what is typed at once all in it'); expect(T.locator('#find-count')).to_contain_text('found'); T.wait_for_timeout(700); shot(T, 'panel-find.png'); T.keyboard.press('Escape'); expect(T.locator('#chat-panel')).to_have_count(0); U.context.close(); T.context.close()

    # ---------- a picture askcat made, changed: markup, notes, words; undone and done again; its keys ----------
    X = browse(); connect(X, 'boss'); X.wait_for_selector('#empty'); FakePictures.edited.clear()
    X.click('#model'); X.get_by_role('menuitemradio', name='tiny-flux').first.click(); ask(X, 'a room with a chair'); big_ = lambda: X.locator('#turns [data-picture]'); expect(big_()).to_have_count(1, timeout=30_000); idle_(X); orig_ = X.evaluate("() => Object.values(window.__askcatData()).find((c) => c.turns[0]?.content === 'a room with a chair').turns[1].files[0].node"); chat_ = open_x = X.evaluate("() => location.hash.slice(6)")
    asked_ = []; shot_ = lambda n: shot(X, n); img_ = lambda p=X: p.locator('#picture-stage img').last; ready_ = lambda p=X: (expect(p.locator('#picture-marks')).to_be_visible(timeout=15_000), p.wait_for_function("() => document.querySelector('#picture [data-steps]').contains(document.activeElement)"))
    big_().click(); ready_(); check(not X.locator('#markup-tools').is_visible() and not X.locator('#picture-prompt').is_visible() and not X.locator('#picture-stage').get_attribute('data-tool') and X.locator('#picture-download').is_visible() and X.locator('#picture-save').inner_text() == 'Save to dbcat', 'a generated picture pressed: large, to look at, downloaded or saved to dbcat; the tools quiet'); shot_('edit-look.png')
    at_ = lambda fx, fy, p=X: (lambda b: (b['x'] + b['width'] * fx, b['y'] + b['height'] * fy))(p.locator('[data-sheet]').bounding_box())
    def drag_(a, b): X.mouse.move(*at_(*a)); X.mouse.down(); X.mouse.move(*at_((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), steps=4); X.mouse.move(*at_(*b), steps=4); X.mouse.up()
    marks_x = lambda: X.locator('#picture-marks [data-mark]').evaluate_all('(x) => x.map((e) => e.dataset.mark)'); tool_ = lambda: X.locator('#picture-stage').get_attribute('data-tool')
    # markup: each kind by its number, undone and done again, rubbed out; a Korean keyboard's keys
    X.keyboard.press('m'); expect(X.locator('#markup-tools')).to_be_visible(); X.wait_for_function("() => !document.querySelector('#picture [data-growing]')"); drag_((0.15, 0.2), (0.4, 0.3))
    for n_, a_, b_ in (('2', (0.1, 0.55), (0.35, 0.9)), ('3', (0.55, 0.25), (0.82, 0.62)), ('4', (0.5, 0.9), (0.6, 0.65))): X.keyboard.press(n_); drag_(a_, b_)
    check(marks_x() == ['pen', 'box', 'oval', 'arrow'] and X.locator('#picture-stage').get_attribute('data-kind') == 'arrow', f'markup: a pen, a box, an oval, an arrow, each by its number ({marks_x()})')
    X.keyboard.press('Control+z'); X.keyboard.press('Control+z'); two_ = marks_x(); X.keyboard.press('Control+Shift+z'); three_ = marks_x(); X.keyboard.press('Control+y'); check(two_ == ['pen', 'box'] and three_ == ['pen', 'box', 'oval'] and len(marks_x()) == 4, 'Ctrl+Z, Ctrl+Shift+Z and Ctrl+Y over them')
    X.keyboard.press('5'); X.mouse.move(*at_(0.1, 0.7)); X.mouse.down(); X.mouse.move(*at_(0.12, 0.72), steps=3); X.mouse.up(); rub_ = marks_x(); X.keyboard.press('Control+z'); check(rub_ == ['pen', 'oval', 'arrow'] and len(marks_x()) == 4, 'the eraser takes what it goes over, as one step'); X.click('[data-pen=yellow]'); X.click('[data-thick="2"]'); X.keyboard.press('1'); drag_((0.7, 0.8), (0.9, 0.85)); check(X.locator('#picture-marks [data-mark]').last.locator('path').get_attribute('stroke') == '#ffe100', 'a colour and a width'); shot_('edit-markup.png')
    cdx_ = X.context.new_cdp_session(X); hang_ = lambda key, code, vk: [cdx_.send('Input.dispatchKeyEvent', {'type': t_, 'key': key, 'code': code, 'windowsVirtualKeyCode': vk}) for t_ in ('keyDown', 'keyUp')]
    hang_('ㅡ', 'KeyM', 77); off_x = tool_(); hang_('Process', 'KeyN', 229); on_x = tool_(); check(off_x is None and on_x == 'note', f'the keys on a Korean keyboard too ({off_x}, {on_x})')
    # notes: put, written, moved, written again, deleted
    nt_ = lambda: X.locator('#picture-stage [data-note]').evaluate_all('(x) => x.map((e) => e.dataset.note)'); rings_ = lambda: X.locator('#picture-marks [data-ring] circle:last-child').evaluate_all("(x) => x.map((e) => [+e.getAttribute('cx'), +e.getAttribute('cy')])")
    X.mouse.click(*at_(0.2, 0.72)); expect(X.locator('#note-text')).to_be_focused(); X.keyboard.type('make this blue'); X.keyboard.press('Enter'); X.mouse.click(*at_(0.68, 0.45)); expect(X.locator('#note-text')).to_be_focused(); X.keyboard.type('mmm'); X.keyboard.press('Control+z'); X.keyboard.type('a clock here'); X.keyboard.press('Enter'); check(len(nt_()) == 2 and nt_()[0] == 'make this blue' and nt_()[1].endswith('a clock here') and tool_() == 'note' and len(marks_x()) == 5, f"notes: pinned and written; in the box, letters are letters and Ctrl+Z is the box's own ({nt_()})")
    r0_ = rings_(); drag_((0.2, 0.72), (0.3, 0.6)); r1_ = rings_(); X.keyboard.press('Control+z'); r2_ = rings_(); X.keyboard.press('Control+Shift+z'); check(abs(r1_[0][0] - 288) <= 3 and abs(r1_[0][1] - 384) <= 3 and r2_ == r0_ and rings_() == r1_, f'moved, and that undone and done again ({r0_[0]}, {r1_[0]})')
    X.mouse.click(*at_(0.68, 0.45)); expect(X.locator('#note-text')).to_be_focused(); X.keyboard.press('Control+a'); X.keyboard.type('a round clock'); X.keyboard.press('Enter'); X.keyboard.press('Delete'); gone_ = nt_(); X.keyboard.press('Control+z'); check(gone_ == ['make this blue'] and nt_() == ['make this blue', 'a round clock'], f'written again; Delete takes the one chosen ({gone_})')
    # a note opened by its words, whatever tool is taken up: the caret after them; one step for each change; emptied, it's gone; Enter on the one chosen; its menu
    steps_ = lambda: int(X.locator('#picture [data-steps]').get_attribute('data-steps')); words_ = lambda t_: X.locator(f'#picture-stage [data-note="{t_}"] [role=button]')
    X.keyboard.press('Escape'); expect(X.locator('#picture-stage')).not_to_have_attribute('data-tool', 'note'); n0_ = steps_(); words_('a round clock').click(); expect(X.locator('#note-text')).to_be_focused(); X.keyboard.type(', big'); X.keyboard.press('Enter'); check(nt_() == ['make this blue', 'a round clock, big'] and steps_() == n0_ + 1 and tool_() is None, f'a note pressed on its words: opened, the caret at their end; one step ({nt_()})')
    X.keyboard.press('Enter'); expect(X.locator('#note-text')).to_be_focused(); caret_ = X.evaluate("() => { const e = document.querySelector('#note-text'); return e.selectionStart === e.value.length && e.value }"); X.keyboard.press('Enter'); check(caret_ == 'a round clock, big' and steps_() == n0_ + 1, 'Enter on the one chosen opens it; left as it was, no step')
    X.keyboard.press('Control+z'); X.keyboard.press('n'); words_('a round clock').click(); expect(X.locator('#note-text')).to_have_value('a round clock'); X.keyboard.press('Control+a'); X.keyboard.press('Backspace'); X.keyboard.press('Enter'); one_ = nt_(); X.keyboard.press('Control+z'); check(one_ == ['make this blue'] and nt_() == ['make this blue', 'a round clock'], f'with the note tool too (no second one is begun); emptied, it is gone, and Undo has it back ({one_})')
    words_('a round clock').click(button='right'); menu_ = X.locator('[role=menuitem]').all_inner_texts(); X.locator('[role=menuitem]').filter(has_text='Change note').click(); expect(X.locator('#note-text')).to_be_focused(); X.keyboard.type('!'); X.keyboard.press('Enter'); X.keyboard.press('Control+z')
    words_('make this blue').click(button='right'); X.keyboard.press('Delete'); expect(X.locator('[role=menu]')).to_have_count(0); gone_ = nt_(); X.keyboard.press('Control+z'); check([m_.split('\n')[0] for m_ in menu_] == ['Change note', 'Copy picture', 'Download', 'Save to dbcat', 'Delete note'] and gone_ == ['a round clock'] and len(nt_()) == 2, f'its menu, and its keys while it is open ({menu_})')
    # each tool has its own bar and nothing of the others', and the picture keeps its size through all of them, in every frame
    X.evaluate("""() => { window.__rec = []; const go = () => { const s = document.querySelector('#picture-stage'), i = document.querySelector('#picture-stage img'); if (!s || !window.__rec) return; const r = s.getBoundingClientRect(), p = i.getBoundingClientRect(), c = [...document.querySelectorAll('#picture-marks [data-ring] circle:last-child')].map((x) => { const b = x.getBoundingClientRect(); return [(b.x + b.width / 2 - p.x) / p.width, (b.y + b.height / 2 - p.y) / p.height] }); window.__rec.push([r.height, p.width, p.height, c, p.y]); requestAnimationFrame(go) }; go() }""")
    bars_ = lambda: [b_ for b_ in ('markup-tools', 'note-tools', 'prompt-tools') if X.locator(f'#{b_}').is_visible()]; seen_ = []
    X.keyboard.press('Escape')
    for k_, want_ in (('m', 'markup-tools'), ('n', 'note-tools'), ('p', 'prompt-tools'), (None, None)):
        X.click('#tool-prompt') if k_ is None else X.keyboard.press('Escape') if tool_() == 'prompt' else None
        if k_: X.keyboard.press(k_)
        X.wait_for_function("(w) => [...document.querySelectorAll('#markup-tools, #note-tools, #prompt-tools')].every((b) => getComputedStyle(b).visibility === (b.id === w ? 'visible' : 'hidden'))", arg=want_); seen_.append((bars_(), X.locator('#picture-undo').is_visible(), X.locator('#edit-go').is_visible()))
    rec_ = X.evaluate("() => { const r = window.__rec; window.__rec = null; return r }"); check(seen_ == [(['markup-tools'], True, True), (['note-tools'], True, True), (['prompt-tools'], True, True), ([], True, True)], f'each tool has its own bar, with Undo and Edit always there ({seen_})')
    check(len(rec_) > 10 and len({tuple(round(v, 2) for v in (r_[0], r_[1], r_[2], r_[4])) for r_ in rec_}) == 1, f'the picture keeps its size and place through all of them, in each of {len(rec_)} frames')
    # zoomed, the window made smaller: nothing moves on the picture
    frac_ = lambda: X.evaluate("() => { const i = document.querySelector('#picture-stage img').getBoundingClientRect(); return [...document.querySelectorAll('#picture-marks [data-ring] circle:last-child')].map((c) => { const r = c.getBoundingClientRect(); return [(r.x + r.width / 2 - i.x) / i.width, (r.y + r.height / 2 - i.y) / i.height] }) }"); f0_ = frac_(); X.mouse.move(*at_(0.5, 0.5)); X.mouse.wheel(0, -600); X.wait_for_function("() => +document.querySelector('#picture-stage').dataset.zoom > 1.5"); f1_ = frac_(); X.set_viewport_size({'width': 900, 'height': 700}); X.wait_for_function("() => innerWidth === 900 && document.querySelector('#picture-stage').clientWidth < 900"); f2_ = frac_(); X.mouse.wheel(0, 4000); X.set_viewport_size({'width': 1200, 'height': 780}); check(max(abs(a - b) for g_ in (f1_, f2_) for p_, q_ in zip(g_, f0_) for a, b in zip(p_, q_)) < 0.004, 'zoomed, and the window smaller: each where it was on the picture'); X.wait_for_function("() => document.querySelector('#picture-stage').dataset.zoom === '1.00'")
    # a prompt of many lines: the picture gives way in one movement, what's on it with it in every frame; and back
    X.keyboard.press('p'); expect(X.locator('#picture-prompt')).to_be_focused(); X.wait_for_function("() => +getComputedStyle(document.querySelector('#prompt-tools')).opacity === 1")
    for what_, do_ in (('grown', lambda: X.fill('#picture-prompt', 'one\ntwo\nthree\nfour\nfive')), ('back', lambda: X.fill('#picture-prompt', ''))):
        h0_ = X.evaluate("""() => { window.__rec = []; const go = (at) => { if (!window.__rec) return; const s = document.querySelector('#picture-stage'), i = s.querySelector('img'), p = i.getBoundingClientRect(), r = s.getBoundingClientRect(); window.__rec.push([at, r.height, p.height, [...document.querySelectorAll('#picture-marks [data-ring] circle:last-child')].map((x) => { const b = x.getBoundingClientRect(); return [(b.x + b.width / 2 - p.x) / p.width, (b.y + b.height / 2 - p.y) / p.height] }), (p.y + p.height / 2) - (r.y + r.height / 2)]) }, after = new MessageChannel(); let at_; after.port1.onmessage = () => go(at_); const tick = (at) => { if (!window.__rec) return; at_ = at; after.port2.postMessage(0); requestAnimationFrame(tick) }; requestAnimationFrame(tick); return document.querySelector('#picture-stage').clientHeight }""")
        do_(); X.wait_for_function("(h) => { const r = window.__rec, n = r.length; return n > 12 && Math.abs(r[n - 1][1] - h) > 20 && r.slice(-8).every((x) => Math.abs(x[1] - r[n - 1][1]) < 0.01) }", arg=h0_, timeout=10_000); rec_ = X.evaluate("() => { const r = window.__rec; window.__rec = null; return r }")
        hs_ = [r_[1] for r_ in rec_]; go_ = abs(hs_[-1] - hs_[0]); leap_ = max(abs(b - a) / max(1, (rb[0] - ra[0]) / 16.7) for (a, ra), (b, rb) in zip(zip(hs_, rec_), zip(hs_[1:], rec_[1:]))); one_way = all((b - a) * (1 if hs_[-1] > hs_[0] else -1) >= -0.5 for a, b in zip(hs_, hs_[1:])); off_ = max(abs(a - b) for r_ in rec_ for p_, q_ in zip(r_[3], f0_) for a, b in zip(p_, q_)); mid_ = max(abs(r_[4]) for r_ in rec_); ways_ = len({round(h) for h in hs_})
        check(go_ > 20 and leap_ < go_ * 0.4 and one_way and ways_ >= 6 and off_ < 0.004 and mid_ < 1, f'a prompt of five lines, {what_}: {go_:.0f} px in {ways_} places, {leap_:.1f} px in a frame at the most, one way; notes off by {off_:.4f}, the picture off the middle by {mid_:.2f} px{"" if one_way else " " + str([round(h, 1) for h in hs_])}')
    X.keyboard.type('warm light'); shot_('edit-notes.png')
    # shut with that on it, opened again: as it was; Esc lets go of the tool first
    X.keyboard.press('Escape'); expect(X.locator('#picture')).to_be_visible(); check(tool_() is None, 'Esc lets go of the tool'); X.keyboard.press('Escape'); expect(X.locator('#picture')).to_have_count(0); big_().click(); ready_(); check(nt_() == ['make this blue', 'a round clock'] and len(marks_x()) == 5 and X.input_value('#picture-prompt') == 'warm light' and not FakePictures.edited, 'then shuts; opened again, all of it is there, nothing sent')
    # kept elsewhere: on the clipboard as PNG, on this computer, and in a folder of My files: the person's from then on
    X.context.grant_permissions(['clipboard-read', 'clipboard-write']); raw_x = boss.get(f'/api/askcat/store/{orig_}/content').content; clip_ = "async () => { const i = (await navigator.clipboard.read())[0], b = await i.getType('image/png'), m = await createImageBitmap(b); return [i.types, m.width, m.height, [...new Uint8Array(await b.arrayBuffer())].slice(0, 4)] }"
    X.keyboard.press('Control+c'); expect(X.locator('[data-sonner-toast]').filter(has_text='Picture copied')).to_be_visible(timeout=10_000); got_ = X.evaluate(clip_); check(got_ == [['image/png'], 960, 640, [137, 80, 78, 71]], f'Ctrl+C: the picture itself, as PNG ({got_})')
    with X.expect_download() as d_: X.keyboard.press('Control+s')
    check(pathlib.Path(d_.value.path()).read_bytes() == raw_x, 'Ctrl+S: on this computer, as it is')
    root_x = next(s_['root']['id'] for s_ in boss.get('/api/askcat/store/spaces').json()['spaces'] if s_['space'] == 'files'); boss.post('/api/askcat/store/folders', json={'parent': root_x, 'name': 'Kept pictures'}).raise_for_status(); in_ = lambda: sorted(n_['name'] for n_ in boss.get('/api/askcat/store', params={'folder': next(n_['id'] for n_ in boss.get('/api/askcat/store', params={'folder': root_x}).json()['nodes'] if n_['name'] == 'Kept pictures')}).json()['nodes'])
    for way_x, name_x in (('button', None), ('menu', 'room.png'), ('again', 'room.png')):
        X.click('#picture-save') if way_x == 'button' else (X.mouse.click(*at_(0.95, 0.05), button='right'), X.locator('[role=menuitem]').filter(has_text='Save to dbcat').click())
        expect(X.locator('#drive-pick-name')).to_be_visible(timeout=10_000)
        if way_x == 'button': X.locator('#drive-pick [data-drive-place=here] [data-drive-node="Kept pictures"]').dblclick()
        expect(X.locator('#drive-pick [data-drive-path]')).to_contain_text('Kept pictures', timeout=10_000)
        if name_x: X.fill('#drive-pick-name', name_x)
        expect(X.locator('#drive-pick-ok')).to_be_enabled(); X.click('#drive-pick-ok'); expect(X.locator('#drive-pick')).to_have_count(0, timeout=10_000); expect(X.locator('[data-sonner-toast]').filter(has_text='Saved in Kept pictures').first).to_be_visible(timeout=10_000)
        n_ = {'button': 1, 'menu': 2, 'again': 3}[way_x]; t_ = time.time()
        while (len(in_()) != n_ or (n_ == 3 and 'room (2).png' not in in_())) and time.time() - t_ < 10: X.wait_for_timeout(50)
    kept_x = in_(); check(len(kept_x) == 3 and 'room.png' in kept_x and 'room (2).png' in kept_x and any(k_.endswith('a room with a chair.png') for k_ in kept_x), f'saved to dbcat by the button and by the menu, in the folder picked (the last one first); a name taken gets a number ({kept_x})'); expect(X.locator('#picture')).to_be_visible()
    files_x = [n_ for n_ in boss.get('/api/askcat/store/find', params={'q': 'room'}).json()['nodes'] if n_['path'][-1]['name'] == 'Kept pictures']; db_ = __import__('sqlite3').connect(next(pathlib.Path(data).glob('*.db'))); check(len(files_x) == 3 and not any(db_.execute('select 1 from askcat_files where node = ?', (n_['id'],)).fetchone() for n_ in files_x), "they are the person's: askcat notes none of them as its own")
    # made: what goes to the model; the chat has it; here it takes the place of the one before; undone, that one with all on it
    was_x = img_().get_attribute('src'); FakePictures.hold.set(); X.keyboard.press('Control+Enter'); expect(X.locator('#edit-busy')).to_be_visible(); expect(X.locator('#edit-stop')).to_be_visible(); X.wait_for_function("() => document.querySelector('#picture-undo').disabled"); t_ = time.time()
    while not FakePictures.edited and time.time() - t_ < 20: X.wait_for_timeout(50)
    shot_('edit-busy.png'); FakePictures.hold.clear(); X.wait_for_function("(was) => { const i = document.querySelectorAll('#picture-stage img'); return i.length === 1 && i[0].src !== was }", arg=was_x, timeout=30_000); form_ = FakePictures.edited[-1]; import io as io_; from PIL import Image as Im_; pic_x = Im_.open(io_.BytesIO(form_['image[]'])).convert('RGB'); near_x = lambda p, w: sum(abs(a - b) for a, b in zip(p, w)) < 90
    check(form_['prompt'].decode() == 'Inside the red circle: make this blue. Inside the blue circle: a round clock. The orange and yellow lines and shapes drawn on the picture show the places meant. warm light. Then remove all the drawn circles, lines and shapes completely. Keep everything else exactly the same.' and pic_x.size == (960, 640) and near_x(pic_x.getpixel((288 - 64 + 3, 384)), (230, 30, 30)) and near_x(pic_x.getpixel((96, 460)), (255, 130, 0)) and form_['size'] == b'960x640', f'one marked picture and the words go to the model ({form_["prompt"].decode()[:90]}…)')
    check(marks_x() == [] and nt_() == [] and X.input_value('#picture-prompt') == '' if X.locator('#picture-prompt').count() else marks_x() == [], 'the new picture in its place, nothing on it'); X.keyboard.press('Control+z'); X.wait_for_function("(was) => [...document.querySelectorAll('#picture-stage img')].some((i) => i.src === was)", arg=was_x); check(nt_() == ['make this blue', 'a round clock'] and len(marks_x()) == 5 and X.input_value('#picture-prompt') == 'warm light', 'undone: the one before, with all that was on it'); X.keyboard.press('Control+Shift+z'); expect(X.locator('#picture-stage [data-note]')).to_have_count(0)
    X.keyboard.press('Escape'); expect(X.locator('#picture')).to_have_count(0); idle_(X); expect(big_()).to_have_count(2); q_ = X.locator('#turns [data-mine]').last.inner_text(); rec_x = X.evaluate("(id) => { const t = window.__askcatData()[id].turns; return [t.length, t[1].files[0].node, t[3].files[0].node, t[3].files[0].own, t[2].files[0].own ?? null, window.__askcatData()[id].model] }", chat_); check(q_ == 'warm light\n1. make this blue\n2. a round clock' and rec_x[0] == 4 and rec_x[1] == orig_ and rec_x[2] != orig_ and rec_x[3] is True and rec_x[4] is None, f'in the chat: what was asked, with the picture it was asked of, then the new one; the first as it was ({rec_x})'); shot_('edit-chat.png')
    X.locator('#turns [data-mine]').last.click(button='right'); rows_x = X.locator('[role=menuitem]').all_inner_texts(); X.keyboard.press('Escape'); expect(X.locator('[role=menu]')).to_have_count(0); check(not any(r_.startswith(('Edit', 'New branch')) for r_ in rows_x), 'the question itself is not edited as words')
    # asked again: the same change, not a new picture from words; shut while it's made: it's there when opened; reloaded while it's made; stopped
    n_x = len(FakePictures.edited); X.locator('#turns [data-answer]').last.locator('[data-picture]').click(button='right'); X.get_by_role('menuitem', name='Regenerate').click(); X.wait_for_function("() => document.querySelectorAll('#turns [data-picture]').length === 2 && !document.querySelector('#turns[data-busy]')", timeout=30_000); check(len(FakePictures.edited) == n_x + 1 and FakePictures.edited[-1]['prompt'] == form_['prompt'], 'Regenerate makes the same change again')
    big_().last.click(); ready_(); X.keyboard.press('n'); X.mouse.click(*at_(0.5, 0.5)); X.keyboard.type('a cat'); FakePictures.hold.set(); X.keyboard.press('Control+Enter'); expect(X.locator('#edit-busy')).to_be_visible(); X.keyboard.press('Escape'); expect(X.locator('#picture')).to_have_count(0); expect(X.locator('#turns[data-busy]')).to_have_count(1); FakePictures.hold.clear(); expect(big_()).to_have_count(3, timeout=30_000); idle_(X); big_().nth(1).click(); ready_(); check(X.locator('#picture [data-steps]').get_attribute('data-steps') == '2' and nt_() == [], 'shut while it was made: it came into the chat, and is there as it is opened again'); X.keyboard.press('Escape'); expect(X.locator('#picture')).to_have_count(0)
    big_().last.click(); ready_(); X.keyboard.press('p'); X.keyboard.type('at night'); n_x = len(FakePictures.edited); FakePictures.hold.set(); X.keyboard.press('Control+Enter'); t_ = time.time()
    while len(FakePictures.edited) == n_x and time.time() - t_ < 20: X.wait_for_timeout(50)
    X.reload(); X.wait_for_selector('#turns', timeout=20_000); expect(X.locator('#turns[data-busy]')).to_have_count(1, timeout=20_000); FakePictures.hold.clear(); expect(big_()).to_have_count(4, timeout=30_000); idle_(X); check(FakePictures.edited[-1]['prompt'] == b'at night. Keep everything else exactly the same.', 'reloaded while it was made: followed, and it came; words alone go as they are')
    big_().last.click(); ready_(); X.keyboard.press('p'); X.keyboard.type('in the rain'); FakePictures.hold.set(); X.keyboard.press('Control+Enter'); expect(X.locator('#edit-stop')).to_be_visible(); X.click('#edit-stop'); expect(X.locator('#edit-busy')).to_have_count(0, timeout=15_000); FakePictures.hold.clear(); check(X.input_value('#picture-prompt') == 'in the rain' and X.locator('#edit-why').count() == 0, 'stopped: the words are still there'); X.keyboard.press('Escape'); X.keyboard.press('Escape'); expect(X.locator('#picture')).to_have_count(0)
    # the picture's menu in the conversation: what's copied and kept is the picture; its editor from there; the keys as it has been pressed
    big_().first.click(button='right'); rows_x = [r_.split('\n')[0] for r_ in X.locator('[role=menuitem]').all_inner_texts()]; X.keyboard.press('Control+c'); expect(X.locator('[role=menu]')).to_have_count(0); expect(X.locator('[data-sonner-toast]').filter(has_text='Picture copied').first).to_be_visible(timeout=10_000); check(rows_x[:1] == ['Info'] and [r_ for r_ in rows_x if r_ in ('Edit picture', 'Regenerate', 'Copy picture', 'Download', 'Save to dbcat', 'Copy')] == ['Edit picture', 'Regenerate', 'Copy picture', 'Download', 'Save to dbcat'] and rows_x[-1] == 'Select all', f"in the conversation, the picture's own menu ({rows_x})")
    X.locator('#turns [data-answer]').nth(1).locator('[data-picture]').click(button='right'); X.locator('[role=menuitem]').filter(has_text='Edit picture').click(); ready_(); X.keyboard.press('Escape'); expect(X.locator('#picture')).to_have_count(0); X.locator('#turns [data-mine] [data-node], #turns [data-node]:not([data-picture])').first.click(button='right'); rows_x = [r_.split('\n')[0] for r_ in X.locator('[role=menuitem]').all_inner_texts()]; X.keyboard.press('Escape'); expect(X.locator('[role=menu]')).to_have_count(0); check('Download' in rows_x and 'Save to dbcat' in rows_x and 'Edit picture' not in rows_x, f"opened from there; on a picture in the question, all but editing ({rows_x})")
    # a phone: a finger draws, two zoom and move; no words yet, and why; in a temporary chat it stays one
    P = browser.new_context(locale='ko-KR', viewport={'width': 390, 'height': 760}, has_touch=True, is_mobile=True, device_scale_factor=2); P.add_init_script(f"localStorage.setItem('askcat:hub', {json.dumps(HUB)})"); Z = P.new_page(); Z.goto(home); connect(Z, 'boss'); Z.wait_for_selector('#empty'); Z.tap('#temp-chat'); Z.tap('#model'); Z.get_by_role('menuitemradio', name='tiny-flux').first.tap(); Z.fill('#ask', 'a walrus room'); Z.tap('#send'); expect(Z.locator('#turns [data-picture]')).to_have_count(1, timeout=30_000); Z.locator('#turns [data-picture]').tap(); expect(Z.locator('#picture-marks')).to_be_visible(timeout=15_000); cdz_ = P.new_cdp_session(Z)
    touch_ = lambda kind, pts: cdz_.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': [{'x': x, 'y': y, 'id': i} for i, (x, y) in enumerate(pts)]})
    Z.tap('#tool-markup'); expect(Z.locator('#markup-tools')).to_be_visible(); Z.wait_for_function("() => !document.querySelector('#picture [data-growing]')"); a_ = at_(0.2, 0.3, Z); touch_('touchStart', [a_]); [touch_('touchMove', [(a_[0] + 15 * n, a_[1] + 8 * n)]) for n in range(1, 8)]; touch_('touchEnd', []); expect(Z.locator('#picture-marks [data-mark]')).to_have_count(1); expect(Z.locator('#edit-why')).to_contain_text('노트나 프롬프트로'); c_ = at_(0.5, 0.5, Z)
    # a finger that isn't quite still presses a note open; one that goes on moves it; held, its menu, and no note opened after
    Z.tap('#tool-note'); touch_('touchStart', [c_]); touch_('touchEnd', []); expect(Z.locator('#note-text')).to_be_visible(); Z.keyboard.type('시계'); Z.keyboard.press('Enter'); w_ = Z.locator('#picture-stage [data-note="시계"] [role=button]').bounding_box(); w_ = (w_['x'] + w_['width'] / 2, w_['y'] + w_['height'] / 2); zs_ = lambda: int(Z.locator('#picture [data-steps]').get_attribute('data-steps')); z0_ = zs_()
    touch_('touchStart', [w_]); touch_('touchMove', [(w_[0] + 5, w_[1] + 6)]); touch_('touchEnd', []); expect(Z.locator('#note-text')).to_have_value('시계'); Z.keyboard.press('Enter'); check(zs_() == z0_, 'a finger not quite still: a press, not a drag')
    zr_ = lambda: Z.locator('#picture-marks [data-ring] circle:last-child').evaluate_all("(x) => x.map((e) => +e.getAttribute('cy'))"); y0_ = zr_(); touch_('touchStart', [w_]); [touch_('touchMove', [(w_[0], w_[1] - 10 * n)]) for n in range(1, 6)]; touch_('touchEnd', []); check(zr_()[0] < y0_[0] - 40 and zs_() == z0_ + 1 and Z.locator('#note-text').count() == 0, f'going on, it moves it ({y0_}, {zr_()})')
    w_ = Z.locator('#picture-stage [data-note="시계"] [role=button]').bounding_box(); w_ = (w_['x'] + w_['width'] / 2, w_['y'] + w_['height'] / 2); touch_('touchStart', [w_]); expect(Z.locator('[role=menu]')).to_be_visible(timeout=5000); touch_('touchEnd', []); rows_z = [r_.split('\n')[0] for r_ in Z.locator('[role=menuitem]').all_inner_texts()]; check(rows_z[0] == '노트 고치기' and rows_z[-1] == '노트 삭제' and 'dbcat에 저장' in rows_z and Z.locator('#note-text').count() == 0, f'held: its menu ({rows_z})'); Z.locator('[role=menuitem]').last.tap(); expect(Z.locator('#picture-stage [data-note]')).to_have_count(0); expect(Z.locator('[role=menu]')).to_have_count(0); Z.tap('#tool-note')
    touch_('touchStart', [(c_[0] - 30, c_[1])]); touch_('touchStart', [(c_[0] - 30, c_[1]), (c_[0] + 30, c_[1])]); [touch_('touchMove', [(c_[0] - 30 - 10 * n, c_[1]), (c_[0] + 30 + 10 * n, c_[1])]) for n in range(1, 8)]; touch_('touchEnd', []); Z.wait_for_function("() => +document.querySelector('#picture-stage').dataset.zoom > 2"); check(Z.locator('#picture-marks [data-mark]').count() == 1 and Z.evaluate("() => [...document.querySelectorAll('#picture button')].filter((b) => b.checkVisibility()).every((b) => { const r = b.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight })"), 'a phone: one finger draws, two zoom, every button in sight'); shot(Z, 'edit-phone.png')
    Z.tap('#tool-prompt'); Z.tap('#picture-prompt'); Z.keyboard.type('밤으로'); Z.tap('#edit-go'); Z.wait_for_function("() => { const c = window.__askcatData()[window.__askcatTemp()]; return c?.turns.length === 4 && c.turns[3].files }", timeout=30_000); db_ = __import__('sqlite3').connect(next(pathlib.Path(data).glob('*.db'))); ns_ = Z.evaluate("() => window.__askcatData()[window.__askcatTemp()].turns.filter((t) => t.files?.[0].own).map((t) => t.files[0].node)"); check(len(ns_) == 2 and all(db_.execute('select temp from askcat_files where node = ?', (n,)).fetchone() == (1,) for n in ns_) and '밤으로' in FakePictures.edited[-1]['prompt'].decode(), 'in a temporary chat: edited, and still a temporary one\'s; Korean as it is where no model puts it into English'); P.close()
    # no model that edits: said why
    row_no = X.evaluate("() => document.querySelectorAll('#turns [data-picture]').length"); check(row_no == 4, 'the chat as it was')
    # the keys go on being heard, whatever went away from under the focus: nothing here gives the focus to anything
    heard_ = lambda: X.evaluate("() => { const a = document.activeElement; return !!a && a !== document.body && !!a.closest('#picture') && !a.closest('[inert]') }"); steps_x = lambda: int(X.locator('#picture [data-steps]').get_attribute('data-steps')); src_x = lambda: img_().get_attribute('src'); rest_ = lambda: X.wait_for_function("() => !document.querySelector('#edit-busy') && document.querySelectorAll('#picture-stage img').length === 1", timeout=30_000); turns_x = lambda: X.evaluate("(id) => window.__askcatData()[id].turns.length", chat_)
    big_().last.click(); ready_(); lost_ = []; X.keyboard.press('p'); X.keyboard.press('Control+a'); X.keyboard.press('Delete'); X.keyboard.press('Escape')  # (words an earlier check left there)
    for way_ in ('Ctrl+Enter in the box', 'the button'):
        one_x = src_x(); X.keyboard.press('n'); X.mouse.click(*at_(0.3, 0.4)); X.keyboard.type('a lamp'); X.keyboard.press('Enter'); X.keyboard.press('p'); expect(X.locator('#picture-prompt')).to_be_focused(); X.keyboard.type('blue'); n_t = turns_x(); FakePictures.hold.set(); X.keyboard.press('Control+Enter') if way_ != 'the button' else X.click('#edit-go'); expect(X.locator('#edit-busy')).to_be_visible(); on_way = heard_(); FakePictures.hold.clear(); X.wait_for_function("(was) => { const i = document.querySelectorAll('#picture-stage img'); return i.length === 1 && i[0].src !== was && !document.querySelector('#edit-busy') }", arg=one_x, timeout=30_000)
        at_end = heard_(); X.keyboard.press('Control+z'); X.wait_for_function("(was) => document.querySelectorAll('#picture-stage img').length === 1 && document.querySelector('#picture-stage img').src === was", arg=one_x, timeout=5000); back_ = nt_(), X.input_value('#picture-prompt'); X.keyboard.press('m'); m_x = tool_(); X.keyboard.press('n'); n_k = tool_(); X.keyboard.press('p'); p_x = X.evaluate("() => document.activeElement.id"); X.keyboard.press('Escape'); X.keyboard.press('Control+Shift+z'); X.wait_for_function("(was) => document.querySelectorAll('#picture-stage img').length === 1 && document.querySelector('#picture-stage img').src !== was", arg=one_x, timeout=5000)
        check(on_way and at_end and back_ == (['a lamp'], 'blue') and (m_x, n_k, p_x) == ('markup', 'note', 'picture-prompt'), f'an edit made by {way_}: the focus stays in the editor while it runs and after; Ctrl+Z at once brings the first picture back with all on it, then M, N, P ({on_way}, {at_end}, {back_}, {m_x}, {n_k}, {p_x})')
    # stopped, and failed: the words are there again, and the person in them; in them Ctrl+Z is the box's own
    for how_ in ('stopped', 'failed'):
        X.keyboard.press('p'); expect(X.locator('#picture-prompt')).to_be_focused(); X.keyboard.type('red'); s0_ = steps_x(); FakePictures.hold.set(); FakePictures.fails = how_ == 'failed'; X.keyboard.press('Control+Enter'); expect(X.locator('#edit-stop')).to_be_visible(); mid_x = heard_(); (X.click('#edit-stop') if how_ == 'stopped' else None); FakePictures.hold.clear(); expect(X.locator('#edit-busy')).to_have_count(0, timeout=20_000); expect(X.locator('#picture-prompt')).to_be_focused(); (how_ == 'stopped' or expect(X.locator('#edit-why')).to_have_text('The server’s GPU has no room for this right now. Ask again in a moment.')); X.keyboard.type('dish'); said_x = X.input_value('#picture-prompt'); X.keyboard.press('Control+z'); own_ = X.input_value('#picture-prompt'); FakePictures.fails = False
        check(mid_x and said_x == 'reddish' and own_ != 'reddish' and steps_x() == s0_, f"{how_}: back in the words, as they were; Ctrl+Z in them is the box's own ({mid_x}, {said_x!r}, {own_!r})"); X.fill('#picture-prompt', ''); X.keyboard.press('Escape')
    # a note deleted from its own button, Undo pressed till there's none left, a menu shut, the window for saving shut by its button and by Esc: M is heard at once after each
    on_x = lambda: X.evaluate("() => { const a = document.activeElement; return `${a?.tagName} ${a?.id} ${a?.getAttribute('role') ?? ''} ${a?.getAttribute('data-state') ?? ''}`.trim() }")
    def deaf_(what): was_o, had_t = on_x(), tool_(); X.keyboard.press('m'); ok_ = heard_() and tool_() == 'markup'; ok_ or lost_.append((what, was_o, had_t, on_x(), tool_())); (X.keyboard.press('Escape') if tool_() else None)
    X.keyboard.press('n'); X.mouse.click(*at_(0.6, 0.5)); X.keyboard.type('gone soon'); X.keyboard.press('Enter'); X.keyboard.press('Escape'); X.locator('#picture-stage [data-note="gone soon"] [role=button]').click(); expect(X.locator('#note-text')).to_be_focused(); X.keyboard.press('Control+a'); X.keyboard.press('Backspace'); X.keyboard.press('Enter'); expect(X.locator('#picture-stage [data-note="gone soon"]')).to_have_count(0); deaf_('a note emptied')
    X.keyboard.press('n'); X.mouse.click(*at_(0.6, 0.5)); X.keyboard.type('gone too'); X.keyboard.press('Enter'); X.keyboard.press('Escape'); X.mouse.click(*at_(0.6, 0.5), button='right'); X.locator('[role=menuitem]').filter(has_text='Delete note').click(); expect(X.locator('#picture-stage [data-note="gone too"]')).to_have_count(0); deaf_('a note deleted from its menu')
    while X.locator('#picture-undo').is_enabled(): X.click('#picture-undo')
    deaf_('Undo till there is none'); X.wait_for_function("() => !document.querySelector('[role=menu]')"); MENU_HAS = "() => !!document.activeElement.closest('[role=menu][data-state=open]')"; X.mouse.click(*at_(0.9, 0.1), button='right'); expect(X.locator('[role=menu]')).to_be_visible(); X.keyboard.press('ArrowDown'); X.evaluate(MENU_HAS) or lost_.append('a menu just opened'); X.keyboard.press('Escape'); deaf_('a menu shut'); X.keyboard.press('m'); X.mouse.click(*at_(0.9, 0.1), button='right'); X.wait_for_function(MENU_HAS, timeout=5000); X.keyboard.press('ArrowDown'); in_menu = X.evaluate(MENU_HAS); X.keyboard.press('Escape'); one_esc = tool_(); X.keyboard.press('Escape'); now_esc = (in_menu, one_esc, tool_(), X.locator('#picture').get_attribute('data-state')); now_esc == (True, 'markup', None, 'open') or lost_.append(('Esc, and again while the menu fades', now_esc))
    for by_w, open_w in (('button', lambda: X.click('#picture-save')), ('menu', lambda: (X.mouse.click(*at_(0.9, 0.1), button='right'), X.locator('[role=menuitem]').filter(has_text='Save to dbcat').click()))):
        for how_w, shut_w in (('Cancel', lambda: X.click('#drive-pick-cancel')), ('Esc', lambda: X.keyboard.press('Escape'))): open_w(); expect(X.locator('#drive-pick-name')).to_be_focused(timeout=10_000); shut_w(); expect(X.locator('#drive-pick')).to_have_count(0, timeout=10_000); deaf_(f'the window for saving, by the {by_w}, shut by {how_w}')
    X.click('#tool-markup'); X.click('[data-pen=yellow]'); X.keyboard.press('p'); X.keyboard.press('Escape'); deaf_('a tool left whose bar had the focus'); check(lost_ == [], f'and after each of the rest the keys are heard at once (deaf after: {lost_})')
    while X.locator('#picture-redo').is_enabled(): X.click('#picture-redo')
    X.keyboard.press('Escape'); X.locator('#picture').count() and X.keyboard.press('Escape'); expect(X.locator('#picture')).to_have_count(0)
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'del', 'id': chat_}}]}).raise_for_status(); boss.post('/api/askcat/files/drop', json={'nodes': [orig_], 'chats': [chat_]}).raise_for_status(); check(boss.get(f'/api/askcat/store/{orig_}').status_code == 404 and all(boss.get(f"/api/askcat/store/{n_['id']}").status_code == 200 and len(boss.get(f"/api/askcat/store/{n_['id']}/content").content) == len(raw_x) for n_ in files_x), 'the chat deleted for good: its picture is gone, and the copies saved stay, whole'); X.context.close()

    # ---------- 1.0.0-dev.22: charts and figures written as code, drawn in the answer ----------
    sys.path.insert(0, str(ROOT / 'tests')); import escapes
    V = browse(); connect(V, 'boss'); V.wait_for_selector('#empty'); V.click('#model'); V.get_by_role('menuitemradio', name='vis-1').click()
    BARS = {'title': 'Sales <img src=x onerror=top.hurt=1>', 'data': {'values': [{'month': m, 'won': w} for m, w in (('1월', 120), ('2월', 150), ('<b>3월</b>', 90), ('</script><script>top.hurt=1</script>', 200))]}, 'mark': 'bar', 'encoding': {'x': {'field': 'month', 'type': 'nominal', 'sort': None}, 'y': {'field': 'won', 'type': 'quantitative'}}}
    TREE = '<svg viewBox="0 0 300 200" onload="top.hurt=1"><script>top.hurt=1; fetch("https://evil.example/")</script><circle cx="150" cy="40" r="20" fill="#6495ed"/><text x="150" y="45" text-anchor="middle">다섯</text><a href="https://evil.example/"><text x="40" y="150">link</text></a><image href="https://evil.example/x.png"/></svg>'
    figs_ = lambda p=V: p.locator('#turns [data-figure-frame]'); state_ = lambda n=-1, p=V: p.locator('#turns [data-figure]').nth(n) if n >= 0 else p.locator('#turns [data-figure]').last
    def inner_(fig):  # (the code's own frame, in the frame)
        return fig.locator('[data-figure-frame]').element_handle().content_frame().child_frames[0]
    def fig_(text, ms=20_000, state='drawn'):  # (asked for, and there: the last of one more)
        n = V.locator('#turns [data-figure]').count(); ask(V, text); expect(V.locator('#turns [data-figure]')).to_have_count(n + 1, timeout=ms)
        expect(state_()).to_have_attribute('data-figure-state', state, timeout=ms); idle_(V)
    drawn_ = lambda fig, ms=20_000: expect(fig).to_have_attribute('data-figure-state', 'drawn', timeout=ms)
    FakeOllama.script = {'bars please': ([[('show_chart', {'spec': json.dumps(BARS, ensure_ascii=False) + '}', 'alt': 'Sales by month, in <i>won</i>'})]], 'April sold the most.'), 'a tree please': ([[('show_figure', {'code': TREE, 'alt': 'A <b>tree</b>'})]], 'Five is the root.')}; bars_v = FakeOllama.script['bars please']
    before_v = V.evaluate("() => performance.getEntriesByType('resource').filter((r) => r.name.includes('figure-vega')).length"); fig_('bars please'); f_ = inner_(state_())
    check(before_v == 0 and f_.evaluate("() => document.querySelectorAll('#chart svg .mark-rect path, #chart svg .mark-rect.role-mark path').length") == 4 and V.locator('#turns .answer').last.inner_text().strip().endswith('April sold the most.') and V.evaluate("() => { const a = [...document.querySelectorAll('#turns .answer')].at(-1); return [...a.children].map((e) => e.tagName) }") == ['FIGURE', 'P'], "a chart in its place in the answer, its words after it; what draws charts read only now")
    check(V.evaluate('() => window.hurt ?? null') is None and 'onerror' in f_.evaluate("() => document.querySelector('#chart').textContent") and state_().locator('figcaption').inner_text() == 'Sales by month, in iwon/i', f"markup in its titles and labels is letters ({state_().locator('figcaption').inner_text()})")
    fonts_v = f_.evaluate("() => [...document.fonts].filter((x) => x.status === 'loaded').map((x) => x.family)"); check(any('Archivo' in x for x in fonts_v) and any('Pretendard' in x for x in fonts_v) and f_.evaluate("() => origin") == 'null', f"the app's letters in it; an origin of its own ({sorted(set(fonts_v))})"); shot(V, 'figure-chart.png')
    h_v = state_().locator('[data-figure-frame]').bounding_box()['height']; check(200 <= h_v <= 400 and abs(h_v - f_.evaluate('() => document.body.scrollHeight')) <= 2, f'as high as what is in it ({h_v})')
    # its code, its picture, and where they go
    state_().locator('[data-figure-code]').click(); check('"mark": "bar"' in state_().locator('[data-figure-source]').inner_text(), 'its code is there to be read'); state_().locator('[data-figure-code]').click()
    def menu_v(fig, row): fig.locator('[data-figure-menu]').click(); V.locator('[role=menuitem]').filter(has_text=row).click()
    V.context.grant_permissions(['clipboard-read', 'clipboard-write']); menu_v(state_(), 'Copy picture'); expect(V.locator('[data-sonner-toast]').filter(has_text='Picture copied').first).to_be_visible(timeout=10_000); size_v = V.evaluate("async () => { const i = (await navigator.clipboard.read())[0], m = await createImageBitmap(await i.getType('image/png')); return [m.width, m.height] }"); check(size_v[0] > 900 and size_v[1] > 400, f'copied as a picture, twice as fine ({size_v})')
    with V.expect_download() as d_: menu_v(state_(), 'Download as PNG')
    check(pathlib.Path(d_.value.path()).read_bytes()[:4] == b'\x89PNG' and d_.value.suggested_filename == 'Sales by month in iwoni.png', f'downloaded as PNG, named by what it shows ({d_.value.suggested_filename})')
    with V.expect_download() as d_: menu_v(state_(), 'Download as SVG')
    svg_v = pathlib.Path(d_.value.path()).read_text(); check(svg_v.startswith('<svg') and '<script' not in svg_v and 'mark-rect' in svg_v, 'and as SVG')
    menu_v(state_(), 'Save to dbcat'); expect(V.locator('#drive-pick-name')).to_be_visible(timeout=10_000); V.fill('#drive-pick-name', 'my chart.png'); expect(V.locator('#drive-pick-ok')).to_be_enabled(); V.click('#drive-pick-ok'); expect(V.locator('#drive-pick')).to_have_count(0, timeout=15_000); expect(V.locator('[data-sonner-toast]').filter(has_text='Saved in').first).to_be_visible(timeout=10_000)
    saved_v = boss.get('/api/askcat/store/find', params={'q': 'my chart'}).json()['nodes']; dbv_ = __import__('sqlite3').connect(next(pathlib.Path(data).glob('*.db'))); check(len(saved_v) == 1 and not dbv_.execute('select 1 from askcat_files where node = ?', (saved_v[0]['id'],)).fetchone(), "saved to dbcat: the person's")
    state_().locator('[data-figure-enlarge]').click(); drawn_(V.locator('[data-figure-big] [data-figure]')); big_v = V.locator('[data-figure-big] [data-figure-frame]').bounding_box(); check(big_v['width'] > 900 and big_v['height'] > 500, f'enlarged ({big_v["width"]:.0f} x {big_v["height"]:.0f})'); shot(V, 'figure-big.png'); V.keyboard.press('Escape'); expect(V.locator('[data-figure-big]')).to_have_count(0)
    # a figure drawn by hand: its own script runs in there at most; as a file, nothing in it runs or reaches out
    fig_('a tree please'); check(V.evaluate('() => window.hurt ?? null') is None and inner_(state_()).evaluate("() => document.querySelector('svg > title').textContent") == 'A btree/b', 'a figure as SVG'); shot(V, 'figure-svg.png')
    with V.expect_download() as d_: menu_v(state_(), 'Download as SVG')
    svg_v = pathlib.Path(d_.value.path()).read_text(); check('다섯' in svg_v and not any(x in svg_v for x in ('<script', 'onload', 'evil.example', '<a')), f'downloaded: no script, no link, no address in it ({svg_v[:120]})')
    with V.expect_download() as d_: menu_v(state_(), 'Download as PNG')
    check(pathlib.Path(d_.value.path()).read_bytes()[:4] == b'\x89PNG', 'as PNG too')
    # kept with the chat: drawn again after a reload, in another browser, in the dark; told to the model as the calls that made them, never as words
    vid_ = V.evaluate("() => location.hash.slice(6)"); V.reload(); V.wait_for_selector('#turns', timeout=20_000); drawn_(state_(0)); drawn_(state_(1)); check(True, 'drawn again after a reload'); W = browse(scheme='dark'); connect(W, 'boss'); W.locator(f'[data-chat="{vid_}"]').first.click(timeout=20_000); expect(W.locator('#turns [data-answer]')).to_have_count(2, timeout=15_000); W.locator('#turns [data-answer]').first.scroll_into_view_if_needed(); drawn_(state_(1, W)); drawn_(state_(0, W)); ink_ = inner_(state_(0, W)).evaluate("() => getComputedStyle(document.querySelector('#chart svg .role-axis-title text, #chart svg .role-title-text text')).fill"); check(ink_ == 'rgb(231, 229, 225)', f'drawn again from the chat, after a reload and in another browser, in the dark ({ink_})'); shot(W, 'figure-dark.png'); W.context.close()
    FakeOllama.script['and then'] = ([], 'Nothing more.'); ask(V, 'and then?'); expect(V.locator('#turns .answer').last).to_have_text('Nothing more.', timeout=15_000); idle_(V); m_v = [m for m in FakeOllama.last['messages'] if m['role'] != 'system']; check([m['role'] for m in m_v] == ['user', 'assistant', 'tool', 'assistant'] * 2 + ['user'] and [m['tool_calls'][0]['function']['name'] for m in m_v if m.get('tool_calls')] == ['show_chart', 'show_figure'] and 'show:' not in json.dumps(m_v), f"told again as calls ({[m['role'] for m in m_v]})")
    # one that only looks like it (the model wrote the block itself, with another turn's id): code, drawn only if the person says so; a file that isn't this turn's: words
    fid_ = V.evaluate("(id) => window.__askcatData()[id].turns[1].figures[0]", vid_); FakeOllama.script['copy it'] = ([], f'Here:\n\n```svg show:{fid_}\n{TREE}\n```\n\n![a secret](askcat:{saved_v[0]["id"]})\n\n```vega-lite\n{json.dumps(BARS)}\n```'); asks_v = []; V.on('request', lambda r: asks_v.append(r.url)); n_f = V.locator('#turns [data-figure]').count(); ask(V, 'copy it'); expect(V.locator('#turns [data-draw-it]')).to_have_count(2, timeout=15_000); idle_(V)
    check(V.locator('#turns [data-figure]').count() == n_f and V.locator('#turns .answer').last.locator('img, [data-node]').count() == 0 and 'a secret' in V.locator('#turns .answer').last.inner_text() and not any(saved_v[0]['id'] in u for u in asks_v), 'a block or a file the model only wrote: code and words, nothing drawn, nothing asked for')
    V.locator('#turns [data-draw-it]').first.click(); drawn_(state_()); check(V.evaluate('() => window.hurt ?? null') is None, 'Draw it: drawn, as the person said so, in the same frame')
    # what tries to get out, in a browser that writes down each name it looks up: first with no frame round it (what gets there shows what the trap sees), then as figures
    netlog = pathlib.Path(tempfile.mkdtemp()); sly = p.chromium.launch(executable_path=str(CHROME), args=[f'--log-net-log={netlog}/net.json', '--host-resolver-rules=MAP *.trap.test 127.0.0.1']); loose, trap = escapes.Trap(), escapes.Trap()
    far = lambda who, tr: (lambda name: f'http://{name}.{who}.trap.test:{tr.port}/{name}'); C_ = sly.new_page(); C_.goto(loose.at); loose.came.clear()
    C_.set_content(escapes.page(loose, escapes.GOES)); C_.evaluate("(x) => { const d = document.createElement('div'); document.body.append(d); d.innerHTML = x }", ''.join(f'<svg {escapes.NS} width="90" height="90">{x}</svg>' for k_, x in escapes.svgs(far('loose', loose)).items() if k_ != 'a page sent on'))
    # (and a script that sends its own frame elsewhere: why no figure has one)
    C_.evaluate("(u) => { const f = document.createElement('iframe'); f.sandbox = 'allow-scripts'; f.srcdoc = `<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline'\"><script>location.href = '${u}'</scr` + 'ipt>'; document.body.append(f) }", far('loose', loose)('location'))
    MUST = {'TCP', 'UDP stun', *(f'GET /{x}' for x in ('prerender', 'image', 'nested-inner', 'nested-shadow', 'image-xlink', 'feimage', 'import', 'background', 'import-escaped', 'font', 'foreign-img', 'animate', 'set', 'set-afar', 'animate-xlink', 'onerror'))}; t_ = time.time()
    while not MUST <= set(loose.came) and time.time() - t_ < 20: C_.wait_for_timeout(50)
    C_.close(); free_ = set(loose.came); check(MUST <= free_, f'(the trap works: with no frame round them, {len(free_)} ways get there; missing {sorted(MUST - free_)})')
    ctx_ = sly.new_context(locale='en-US', viewport={'width': 1200, 'height': 780}); ctx_.add_init_script(f"if (top === self && location.href.startsWith({json.dumps(home)})) localStorage.setItem('askcat:hub', {json.dumps(HUB)})"); Q_ = ctx_.new_page(); Q_.goto(home); connect(Q_, 'boss'); Q_.wait_for_selector('#empty'); Q_.click('#model'); Q_.get_by_role('menuitemradio', name='vis-1').click()
    caught = far('caught', trap); ways_ = {**{f'svg: {k_}': f'```svg\n<svg {escapes.NS} viewBox="0 0 90 90">{x}</svg>\n```' for k_, x in escapes.svgs(caught).items()}, 'svg: every script': f'```svg\n<svg {escapes.NS} viewBox="0 0 90 90"><rect width="9" height="9"/><script>{escapes.script(trap)}</script></svg>\n```', **{f'chart: {k_}': f'```vega-lite\n{json.dumps(x)}\n```' for k_, x in escapes.charts(caught).items()}}
    got_w, names_w, url_w = {}, list(ways_), None
    for at_w in range(0, len(names_w), 6):  # (a few to an answer, each drawn as the person says Draw it: the server has looked at nothing of them)
        some = names_w[at_w:at_w + 6]; FakeOllama.script = {f'ways {at_w}!': ([], '\n\n'.join(ways_[x] for x in some))}; ask(Q_, f'ways {at_w}!'); expect(Q_.locator('#turns [data-draw-it]')).to_have_count(len(some), timeout=20_000); idle_(Q_); url_w = url_w or Q_.url
        for x in some:
            n_w = Q_.locator('#turns [data-figure]').count(); Q_.locator('#turns [data-draw-it]').first.click(); expect(Q_.locator('#turns [data-figure]')).to_have_count(n_w + 1); fig_w = Q_.locator('#turns [data-figure]').last; fig_w.scroll_into_view_if_needed(); expect(fig_w).not_to_have_attribute('data-figure-state', 'drawing', timeout=20_000); got_w[x] = fig_w.get_attribute('data-figure-state')
            if got_w[x] == 'drawn' and fig_w.locator('[data-figure-frame]').count():  # (pressed, where a link or a mark may be)
                b_w = fig_w.locator('[data-figure-frame]').bounding_box(); [Q_.mouse.click(b_w['x'] + b_w['width'] * fx, b_w['y'] + b_w['height'] * fy) for fx, fy in ((0.5, 0.5), (0.3, 0.53), (0.45, 0.4))]
    # the same by the model's tools; and nothing put into the frame runs there
    FakeOllama.script = {'sly ones': ([[('show_figure', {'code': f"<svg {escapes.NS} viewBox='0 0 90 90'>{''.join(escapes.svgs(caught).values())}<script>{escapes.script(trap)}</script></svg>", 'alt': 'Sly'}), ('show_chart', {'spec': escapes.charts(caught)['an image mark'], 'alt': 'Sly'})]], 'Sly.')}; n_w = Q_.locator('#turns [data-figure]').count(); ask(Q_, 'sly ones'); expect(Q_.locator('#turns [data-figure]')).to_have_count(n_w + 2, timeout=20_000); expect(Q_.locator('#turns [data-figure]').last).to_have_attribute('data-figure-state', 'drawn', timeout=20_000); idle_(Q_)
    other_w = inner_(Q_.locator('#turns [data-figure-kind=svg]').last).evaluate("() => [...document.querySelectorAll('body svg, body svg *')].filter((e) => e.namespaceURI !== 'http://www.w3.org/2000/svg').length + document.querySelectorAll('link, iframe, object, embed, img, video, audio, meta[http-equiv=refresh], foreignObject, svg a, svg script').length"); check(other_w == 0, f'nothing but SVG in an SVG, so no link that has a name looked up beforehand ({other_w})')
    ran_ = inner_(Q_.locator('#turns [data-figure]').last).evaluate("() => { const s = document.createElement('script'); s.textContent = 'window.ran = 1'; document.body.append(s); const d = document.createElement('div'); document.body.append(d); d.setAttribute('onclick', 'window.ran = 2'); d.click(); return window.ran ?? null }")
    Q_.wait_for_timeout(2000)  # (nothing to wait for: nothing may come. Each has its name in its address, so one look at the end tells which)
    check(trap.came == [] and Q_.url == url_w and len(ctx_.pages) == 1 and Q_.locator('#ask').is_visible(), f'{len(names_w)} ways an SVG or a chart can reach out, {len(escapes.TRIES)} more in a script of one, drawn by hand and by the tools: none got there ({trap.came[:8]})'); check(ran_ is None, f'a script that is not askcat\'s does not run in there ({ran_})')
    print('   ', {k_: v for k_, v in got_w.items() if v != 'drawn'}, flush=True); check(all(v == 'drawn' for k_, v in got_w.items() if k_.startswith('svg')), 'and each SVG is drawn, without what it may not have')
    ctx_.close(); sly.close(); log_ = (netlog / 'net.json').read_text(errors='replace'); seen_l, seen_c = (set(re.findall(rf'([a-z0-9-]+)\.{w}\.trap\.test', log_)) for w in ('loose', 'caught'))
    check({'location', 'image'} <= seen_l and not seen_c, f'nor is a name of theirs looked up (with no frame round them, {len(seen_l)} are: {sorted(seen_l)}; of the figures {sorted(seen_c)[:8]})'); loose.close(); trap.close()
    # a chart that's too much: askcat's page goes on as it was; it's taken away, those beside it are drawn again, and so is the next. One that's enormous has a limit
    HEAVY = {'data': {'values': [{'a': 1, 't': 'a' * 34 + '!'}]}, 'transform': [{'calculate': "test(regexp('^(a+)+$'), datum.t)", 'as': 'c'}], 'mark': 'point', 'encoding': {'x': {'field': 'c', 'type': 'nominal'}}}
    FakeOllama.script = {'bars please': bars_v, 'too much': ([[('show_chart', {'spec': HEAVY, 'alt': 'Heavy'})]], 'Heavy.'), 'an enormous one': ([[('show_figure', {'code': '<svg width="300" height="1000000" viewBox="0 0 300 1000000">' + '<text y="20">row</text>' * 3000 + '</svg>', 'alt': 'Big'})]], 'Big.')}
    fig_('bars please'); V.evaluate("() => { window.__gaps = []; let was = performance.now(); const go = (t) => { if (!window.__gaps) return; window.__gaps.push(t - was); was = t; requestAnimationFrame(go) }; requestAnimationFrame(go) }"); n_h = V.locator('#turns [data-figure]').count(); ask(V, 'too much'); expect(V.locator('#turns [data-figure]')).to_have_count(n_h + 1, timeout=20_000); idle_(V); V.fill('#ask', 'still here'); expect(state_()).to_have_attribute('data-figure-state', 'stopped', timeout=30_000)
    gap_ = V.evaluate("() => { const g = window.__gaps; window.__gaps = null; return Math.max(...g.slice(1)) }"); check(gap_ < 500 and V.input_value('#ask') == 'still here' and state_().locator('iframe').count() == 0, f'a chart that is too much: the page goes on ({gap_:.0f} ms at the most between two frames), and it is stopped'); drawn_(V.locator('#turns [data-figure]').nth(n_h - 1), 30_000); check(True, 'the one beside it, held up by it, is drawn again'); V.fill('#ask', ''); fig_('bars please', 30_000); fig_('an enormous one', 30_000)
    big_h = state_().locator('[data-figure-frame]').bounding_box()['height']; check(big_h <= 720, f'and the next ones are drawn, an enormous one no higher than its limit ({big_h})')
    # what a model leaves out or puts otherwise is put right: a histogram's "count", days in the order given and lying flat, a pie's colours
    FakeOllama.script = {'a count': ([[('show_chart', {'spec': {'data': {'values': [{'s': n} for n in (60, 65, 70, 70, 90)]}, 'mark': 'bar', 'encoding': {'x': {'field': 's', 'bin': True}, 'y': {'field': 's', 'type': 'count'}}}})]], 'x'), 'the week': ([[('show_chart', {'spec': {'data': {'values': [{'d': d, 'n': n} for n, d in enumerate('월화수목금', 3)]}, 'mark': 'line', 'encoding': {'x': {'field': 'd', 'type': 'ordinal'}, 'y': {'field': 'n', 'type': 'quantitative'}}}})]], 'x'), 'a pie': ([[('show_chart', {'spec': {'data': {'values': [{'what': w, 'n': n} for w, n in (('Rent', 50), ('Food', 30), ('Fun', 20))]}, 'mark': 'arc', 'encoding': {'theta': {'field': 'n', 'type': 'quantitative'}}}})]], 'x')}
    fig_('a count'); n_c = inner_(state_()).evaluate("() => document.querySelectorAll('#chart .mark-rect.role-mark path').length"); fig_('the week'); days_ = inner_(state_()).evaluate("() => [...document.querySelectorAll('#chart .role-axis-label text')].map((e) => [e.textContent, /rotate\\((?!0)/.test(e.getAttribute('transform') ?? '')]).filter(([x]) => /[가-힣]/.test(x))"); fig_('a pie'); cols_ = inner_(state_()).evaluate("() => new Set([...document.querySelectorAll('#chart .mark-arc.role-mark path')].map((e) => e.getAttribute('fill'))).size")
    check(n_c >= 3 and days_ == [[d, False] for d in '월화수목금'] and cols_ == 3, f'put right as it is drawn: a histogram ({n_c} bars), the days in their order and flat ({days_}), a pie of {cols_} colours')
    # an SVG drawn past its own edge: the edge put further out, the same in what's saved and enlarged; one that's whole, cut on purpose, or has something far off or a ground larger than all of it, stays as it is
    box_s = '<rect x="10" y="60" width="120" height="80"/><rect x="170" y="60" width="120" height="80"/>'; EDGES = {'third box': f'<svg viewBox="0 0 400 200">{box_s}<rect x="330" y="60" width="160" height="80" stroke="red" stroke-width="4"/></svg>', 'whole': f'<svg viewBox="0 0 400 200">{box_s}</svg>', 'cut': '<svg viewBox="0 0 400 200"><defs><clipPath id="c"><rect width="390" height="190"/></clipPath></defs><g clip-path="url(#c)"><rect x="300" y="20" width="250" height="90"/></g></svg>',
        'far off': f'<svg viewBox="0 0 400 200">{box_s}<circle cx="5000" cy="90" r="20"/></svg>', 'a ground': f'<svg viewBox="0 0 400 200"><rect x="-900" y="-900" width="4000" height="4000" fill="#eee"/>{box_s}</svg>', 'moving': '<svg viewBox="0 0 400 200"><circle cx="40" cy="90" r="20"><animate attributeName="cx" values="40;470;40" dur="2s" repeatCount="indefinite"/></circle></svg>', 'sized': f'<svg width="400" height="200">{box_s}<rect x="330" y="60" width="160" height="80"/></svg>'}
    was_e = V.evaluate("() => location.hash.slice(6)"); V.click('#new-chat'); V.wait_for_selector('#empty'); FakeOllama.script = {'edges': ([], '\n\n'.join(f'```svg\n{x}\n```' for x in EDGES.values()))}; ask(V, 'edges'); expect(V.locator('#turns [data-draw-it]')).to_have_count(len(EDGES), timeout=15_000); idle_(V); got_e = {}
    for name_e in EDGES: V.locator('#turns [data-draw-it]').first.click(); fig_e = V.locator('#turns [data-figure]').nth(len(got_e)); fig_e.scroll_into_view_if_needed(); drawn_(fig_e); got_e[name_e] = inner_(fig_e).evaluate("() => { const s = document.querySelector('body > svg'), r = s.getBoundingClientRect(); return [s.getAttribute('viewBox'), s.getAttribute('width'), Math.round(r.width / r.height * 100)] }")
    nums_e = {k: [float(x) for x in v[0].split()] for k, v in got_e.items()}; check(nums_e['third box'][:2] == [0, 0] and 492 <= nums_e['third box'][2] <= 515 and nums_e['third box'][3] == 200 and all(got_e[k][0] == '0 0 400 200' for k in ('whole', 'cut', 'far off', 'a ground')) and 490 <= nums_e['moving'][2] <= 520 and 490 <= nums_e['sized'][2] <= 515 and int(got_e['sized'][1]) == round(nums_e['sized'][2]), f'an SVG drawn past its edge has it put further out, and no other ({got_e})')
    first_e = V.locator('#turns [data-figure]').first; first_e.scroll_into_view_if_needed(); drawn_(first_e); shot(V, 'svg-edge.png')
    with V.expect_download() as d_: menu_v(first_e, 'Download as SVG')
    svg_e = pathlib.Path(d_.value.path()).read_text()
    with V.expect_download() as d_: menu_v(first_e, 'Download as PNG')
    from PIL import Image as ImE; png_e = ImE.open(d_.value.path()); first_e.locator('[data-figure-enlarge]').click(); drawn_(V.locator('[data-figure-big] [data-figure]')); big_e = inner_(V.locator('[data-figure-big]')).evaluate("() => document.querySelector('body > svg').getAttribute('viewBox')"); V.keyboard.press('Escape'); expect(V.locator('[data-figure-big]')).to_have_count(0); check(f'viewBox="{got_e["third box"][0]}"' in svg_e and abs(png_e.width / png_e.height - nums_e['third box'][2] / 200) < 0.05 and big_e == got_e['third box'][0], f'the same saved as SVG and PNG, and enlarged ({png_e.size}, {big_e})')
    V.locator(f'[data-chat="{was_e}"]').first.click(); V.wait_for_function("(id) => location.hash.slice(6) === id", arg=was_e)  # (what comes after goes on in the chat before)
    # one to play with: sliders, a choice, a tick, made of plain fields that look like askcat's; by keyboard; its height stays; a picture of it is as it stands; opened again, as it was made
    PLAY = {'params': [{'name': 'a', 'value': 1, 'bind': {'input': 'range', 'min': 0, 'max': 3, 'step': 0.5, 'name': '진폭: '}}, {'name': 'b', 'value': 'sin', 'bind': {'input': 'select', 'options': ['sin', 'flat'], 'labels': ['사인', '평평'], 'name': '모양'}}, {'name': 'up', 'value': False, 'bind': {'input': 'checkbox', 'name': '위로'}}, {'name': 'odd', 'value': 'x', 'bind': {'input': 'text'}}],
            'data': {'sequence': {'start': 0, 'stop': 6.3, 'step': 0.1, 'as': 'x'}}, 'transform': [{'calculate': "(b == 'sin' ? a * sin(datum.x) : 0) + (up ? 1 : 0)", 'as': 'y'}], 'mark': 'line', 'encoding': {'x': {'field': 'x', 'type': 'quantitative'}, 'y': {'field': 'y', 'type': 'quantitative', 'scale': {'domain': [-4, 4]}}}}
    FakeOllama.script = {'let me play': ([[('show_chart', {'spec': {**PLAY, 'params': PLAY['params'][:3]}, 'alt': 'A wave'})]], 'Try it.')}; fig_('let me play'); i_p = inner_(state_()); line_p = lambda f=None: (f or inner_(state_())).evaluate("() => document.querySelector('#chart .mark-line path').getAttribute('d')"); d0_ = line_p(); hp_ = state_().locator('[data-figure-frame]').bounding_box()['height']
    kinds_ = i_p.evaluate("() => [...document.querySelectorAll('#controls .vega-bind')].map((e) => [e.querySelector('.vega-bind-name').textContent, e.querySelector('input, select').type, getComputedStyle(e.querySelector('input, select')).touchAction])"); check(kinds_ == [['진폭', 'range', 'none'], ['모양', 'select-one', 'auto'], ['위로', 'checkbox', 'auto']], f'a chart to play with: its controls ({kinds_})'); shot(V, 'figure-play.png')
    i_p.press('#controls input[type=range]', 'ArrowRight'); i_p.press('#controls input[type=range]', 'ArrowRight');  # (focused and pressed as one: the answer's end may move the focus meanwhile)
    i_p.wait_for_function("(d) => document.querySelector('#chart .mark-line path').getAttribute('d') !== d", arg=d0_); d1_ = line_p(); val_ = i_p.inner_text('#controls input[type=range] + span'); i_p.select_option('#controls select', label='평평'); i_p.wait_for_function("(d) => document.querySelector('#chart .mark-line path').getAttribute('d') !== d", arg=d1_); flat_ = line_p(); i_p.click('#controls input[type=checkbox]'); i_p.wait_for_function("(d) => document.querySelector('#chart .mark-line path').getAttribute('d') !== d", arg=flat_)
    check(val_ == '2' and d1_ != d0_ and state_().locator('[data-figure-frame]').bounding_box()['height'] == hp_, f'moved by keyboard, its value beside it, the chart going along; its height stays ({val_}, {hp_})')
    with V.expect_download() as d_: menu_v(state_(), 'Download as SVG')
    check(line_p() in pathlib.Path(d_.value.path()).read_text(), 'saved as it stands'); V.reload(); V.wait_for_selector('#turns', timeout=20_000); drawn_(state_()); check(line_p() == d0_, 'opened again, as it was made')
    # (no device_scale_factor: emulated, a frame in another process has it counted twice, and is laid out half as wide. A browser really at 2x or 3x does no such thing)
    # by a finger, on a phone: the slider moves, the chat doesn't; the wheel over a chart that zooms goes on scrolling the chat
    pid_v = V.evaluate("() => location.hash.slice(6)"); PH = browser.new_context(locale='ko-KR', viewport={'width': 360, 'height': 640}, has_touch=True, is_mobile=True); PH.add_init_script(f"if (top === self) localStorage.setItem('askcat:hub', {json.dumps(HUB)})"); Y_ = PH.new_page(); Y_.goto(home); connect(Y_, 'boss'); Y_.wait_for_selector('#empty'); Y_.wait_for_function("(id) => window.__askcatData()[id]?.turns.at(-1)?.figures", arg=pid_v, timeout=20_000); Y_.keyboard.press('Control+Shift+F'); expect(Y_.locator('#chat-search')).to_be_focused(); Y_.locator(f'[data-chat="{pid_v}"]').first.click(); Y_.wait_for_selector('#turns', timeout=20_000); fy_ = Y_.locator('#turns [data-figure]').last; drawn_(fy_); iy_ = inner_(fy_); iy_.locator('#controls input[type=range]').scroll_into_view_if_needed()
    scr_ = lambda: Y_.evaluate("() => [scrollY, document.querySelector('.chat-scroll [data-radix-scroll-area-viewport], .chat-scroll').scrollTop, ...[...document.querySelectorAll('.chat-scroll *')].filter((e) => e.scrollHeight > e.clientHeight + 40).slice(0, 2).map((e) => e.scrollTop)]"); b_y = iy_.locator('#controls input[type=range]').bounding_box(); s0_, dy0_ = scr_(), line_p(iy_); cdy_ = PH.new_cdp_session(Y_); ty_ = lambda kind, pts: cdy_.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': [{'x': x, 'y': y} for x, y in pts]}); x0_, y0_y = b_y['x'] + b_y['width'] / 3, b_y['y'] + b_y['height'] / 2
    shot(Y_, 'figure-play-phone0.png')
    ty_('touchStart', [(x0_, y0_y)]); [ty_('touchMove', [(x0_ + 12 * n, y0_y - 9 * n)]) for n in range(1, 9)]; ty_('touchEnd', []); iy_.wait_for_function("(d) => document.querySelector('#chart .mark-line path').getAttribute('d') !== d", arg=dy0_, timeout=10_000); check(scr_() == s0_, f'a finger on the slider moves it, and the chat stays where it is ({s0_}, {scr_()})'); shot(Y_, 'figure-play-phone.png'); PH.close()
    # one that can't be drawn: why, and the model mends it, once; kept mended
    WRONG = {'data': {'values': [{'a': 1, 'b': 2}]}, 'mark': 'nonsense', 'encoding': {'x': {'field': 'a'}}}; RIGHT = {**WRONG, 'mark': 'point'}
    FakeOllama.script = {'could not be drawn': ([[('show_chart', {'spec': RIGHT, 'alt': 'Mended'})]], ''), 'a wrong chart': ([[('show_chart', {'spec': WRONG, 'alt': 'Wrong'})]], 'There.')}; FakeOllama.asked.clear(); fig_('a wrong chart', 30_000); expect(state_().locator('figcaption')).to_have_text('Mended'); n_m = sum('could not be drawn' in str(b['messages'][-1]['content']) or any('could not be drawn' in str(m['content']) for m in b['messages'] if m['role'] == 'user') for b in FakeOllama.asked)
    V.reload(); V.wait_for_selector('#turns', timeout=20_000); drawn_(state_()); expect(state_().locator('figcaption')).to_have_text('Mended'); check(V.locator('#turns .answer').last.inner_text().strip().endswith('There.'), f'one that could not be drawn: given back once, and kept mended ({n_m} rounds)')
    # a long chat has only those near sight
    frames_v = V.locator('#turns [data-figure-frame]').count(); all_v = V.evaluate("() => window.__askcatData()[location.hash.slice(6)].turns.reduce((n, t) => n + (t.figures?.length ?? 0), 0)"); check(all_v >= 6 and 1 <= frames_v < all_v, f'only the figures near sight have a frame ({frames_v} of {all_v})'); V.context.close()

    # ---------- 1.0.0-dev.22: the right model for one prompt ----------
    R_ = browse(); connect(R_, 'boss'); R_.wait_for_selector('#empty'); R_.click('#model'); R_.get_by_role('menuitemradio', name='vis-1').click()
    FakeOllama.script = {'draw me a fox': ([[('draw_picture', {'prompt': 'A red fox in the snow'})]], 'There it is.'), 'make it night': ([[('draw_picture', {'prompt': 'At night', 'change': '1'})]], 'Night now.')}
    FakePictures.hold.set(); ask(R_, 'draw me a fox'); expect(R_.locator('[data-drawing-by]')).to_have_text('Drawing with tiny-flux…', timeout=15_000); shot(R_, 'draw-doing.png'); FakePictures.hold.clear(); pics_ = lambda: R_.locator('#turns .answer [data-picture]'); expect(pics_()).to_have_count(1, timeout=30_000); idle_(R_); rid_ = R_.evaluate("() => location.hash.slice(6)"); rec_ = R_.evaluate("(id) => { const c = window.__askcatData()[id], t = c.turns[1]; return [c.model, t.model, t.files.length, t.files[0].own] }", rid_)
    check(rec_ == ['ollama/vis-1', 'ollama/vis-1', 1, True] and R_.locator('#model').inner_text() == 'vis-1' and R_.locator('#turns .answer').last.inner_text().strip() == 'There it is.', f'asked for in words: drawn by the picture model, in the answer; the chat goes on with its own ({rec_})'); shot(R_, 'draw-done.png')
    n_e = len(FakePictures.edited); ask(R_, 'make it night'); expect(pics_()).to_have_count(2, timeout=30_000); idle_(R_); check(len(FakePictures.edited) == n_e + 1 and FakePictures.edited[-1]['prompt'] == b'At night. Keep everything else exactly the same.', 'changed in words, by its number in the chat'); R_.reload(); R_.wait_for_selector('#turns', timeout=20_000); expect(pics_()).to_have_count(2, timeout=20_000)
    pics_().first.click(); expect(R_.locator('#picture-marks')).to_be_visible(timeout=15_000); R_.keyboard.press('Escape'); expect(R_.locator('#picture')).to_have_count(0); check(True, 'one drawn so opens in the editor as any other')
    # a picture for a model that can't see: a quiet line says who answers; that one answers, and the chat's stays chosen
    R_.click('#model'); R_.get_by_role('menuitemradio', name='tiny-1').click(); from PIL import Image as ImR; p_r = pathlib.Path(tempfile.mkdtemp()) / 'dot.png'; ImR.new('RGB', (64, 64), (100, 149, 237)).save(p_r); R_.set_input_files('#attach-input', str(p_r)); expect(R_.locator('#other-model')).to_contain_text('vis-1 will answer this one: tiny-1 can’t take pictures.', timeout=10_000); shot(R_, 'other-model.png'); expect(R_.locator('#attached .animate-spin')).to_have_count(0, timeout=10_000); ask(R_, 'what is it?'); R_.wait_for_function("(id) => window.__askcatData()[id].turns.length === 6", arg=rid_, timeout=10_000)
    expect(R_.locator('[data-instead=see]')).to_have_text('vis-1 answered this one: tiny-1 can’t see pictures.', timeout=15_000); idle_(R_); last_r = FakeOllama.last; now_r = (R_.evaluate('(id) => { const c = window.__askcatData()[id]; return [c.turns.at(-1).model, c.model] }', rid_), [m.get('images') is not None for m in last_r['messages'] if m['role'] == 'user'][-1:], R_.locator('#confirm').count(), R_.locator('#model').inner_text()); expect(R_.locator('#other-model')).to_have_count(0); check(now_r == (['ollama/vis-1', 'ollama/tiny-1'], [True], 0, 'tiny-1'), f'no question in the way; answered by the one that sees ({now_r})'); ask(R_, 'and now?'); idle_(R_); R_.wait_for_function("(id) => window.__askcatData()[id].turns.at(-1).model === 'ollama/tiny-1'", arg=rid_, timeout=15_000); check(R_.locator('[data-instead]').count() == 1, 'the next one by its own again')
    # a narrow phone: the model's name, and Reasoning as its icon, lit and told with its level; both where there's room
    for tongue_, lang_ in (('en', 'en-US'), ('ko', 'ko-KR')):
        NP = browser.new_context(locale=lang_, viewport={'width': 320, 'height': 640}, has_touch=True, is_mobile=True, device_scale_factor=2); NP.add_init_script(f"if (top === self) localStorage.setItem('askcat:hub', {json.dumps(HUB)})"); N_ = NP.new_page(); N_.goto(home); connect(N_, 'boss'); N_.wait_for_selector('#empty'); N_.tap('#model'); N_.get_by_role('menuitemradio', name='vis-1').first.tap(); N_.tap('#think'); expect(N_.locator('#think')).to_have_attribute('data-level', 'medium'); seen_n = {}
        # (measured once its fade is over: at 320, once, the Reasoning button was read mid-fade, as unlit)
        STILL_N = "() => document.fonts.ready.then(() => new Promise((r) => { const look = () => (document.querySelector('#think').getAnimations().length || document.querySelector('#composer-row').getAnimations({ subtree: true }).length ? requestAnimationFrame(look) : requestAnimationFrame(() => r(true))); look() }))"
        for w_ in (320, 360, 390, 430):
            N_.set_viewport_size({'width': w_, 'height': 700}); N_.wait_for_function("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))"); N_.wait_for_function(STILL_N); seen_n[w_] = N_.evaluate("() => { const m = document.querySelector('#model span'), k = document.querySelector('#think'), b = document.querySelector('#composer').getBoundingClientRect(); return [m.scrollWidth <= m.clientWidth + 1, k.textContent, k.getAttribute('aria-label'), getComputedStyle(k).backgroundColor !== 'rgba(0, 0, 0, 0)', [...document.querySelectorAll('#composer-row button')].filter((e) => e.id !== 'think-level').every((e) => e.getBoundingClientRect().right <= b.right)] }")
        shot(N_, f'narrow-{tongue_}.png'); level_n = {'en': 'Reasoning: Medium', 'ko': '추론: 보통'}[tongue_]; check(all(v[0] and v[3] and v[4] and v[2] == level_n for v in seen_n.values()) and seen_n[430][1] != '', f'narrow phones, {tongue_}: the name whole, Reasoning lit and told by its level, its word where there is room ({seen_n})'); NP.close()
    # a model or a mode chosen while writing: the focus is back in the message box at once, and stays; from its button by a key, it's back on the button
    R_.fill('#ask', ''); R_.click('#ask'); typed_r = ''
    for n_ in range(6):
        R_.click('#model'); R_.get_by_role('menuitemradio', name='vis-1' if n_ % 2 else 'tiny-1').first.click(); R_.keyboard.type(f'word{n_} '); typed_r += f'word{n_} '; n_ == 5 and expect(R_.locator('[role=menu]')).to_have_count(0)
    check(R_.input_value('#ask') == typed_r and R_.evaluate("() => document.activeElement.id") == 'ask', f"words typed straight after choosing go into the message box ({R_.input_value('#ask')!r})"); R_.click('#model'); R_.keyboard.press('Escape'); expect(R_.locator('[role=menu]')).to_have_count(0); one_f = R_.evaluate("() => document.activeElement.id"); R_.focus('#model'); R_.keyboard.press('Enter'); expect(R_.locator('[role=menu]')).to_be_visible(); R_.keyboard.press('Escape'); expect(R_.locator('[role=menu]')).to_have_count(0); check((one_f, R_.evaluate("() => document.activeElement.id")) == ('ask', 'model'), f'shut with Esc: where the person was ({one_f})'); R_.fill('#ask', '')
    R_.click('#model'); R_.get_by_role('menuitemradio', name='tiny-1').first.click()
    # the GPU full as the chat's model has a picture drawn: askcat says so itself, whatever the model says, also after a reload; asked again, it's drawn
    R_.click('#new-chat'); R_.wait_for_selector('#empty'); R_.click('#model'); R_.get_by_role('menuitemradio', name='vis-1').click(); FakeOllama.script = {'draw a hill': ([[('draw_picture', {'prompt': 'A hill'})]], 'Hm.')}; FakePictures.fails = True; ask(R_, 'draw a hill'); plain_ = 'The picture couldn’t be drawn: the server’s GPU has no room for it right now. Ask again in a moment.'; expect(R_.locator('[data-undrawn]')).to_have_text(plain_, timeout=20_000); idle_(R_); FakePictures.fails = False; R_.reload(); R_.wait_for_selector('#turns', timeout=20_000); expect(R_.locator('[data-undrawn]')).to_have_text(plain_); expect(R_.locator('#model')).to_have_text('vis-1', timeout=15_000)
    ask(R_, 'draw a hill'); expect(R_.locator('#turns .answer [data-picture]')).to_have_count(1, timeout=30_000); idle_(R_); check(R_.locator('[data-undrawn]').count() == 1 and R_.locator('[data-drawing-by]').count() == 0, 'a full GPU while the chat\'s model has a picture drawn: said plainly by askcat, kept; asked again, it is drawn')
    # Stop, Try again and Continue go away as they're pressed: what's typed next is in the message box
    heard_r = []
    for what_r, go_r in (('Stop', lambda: (ask(R_, 'a lengthy one'), expect(R_.locator('#turns .answer').last).to_contain_text('line 3', timeout=15_000), R_.click('#stop'))), ('Try again', lambda: (ask(R_, 'nothing at the limit'), expect(R_.locator('[data-continue]')).to_be_visible(timeout=15_000), idle_(R_), R_.click('[data-continue]'))),
                         ('Continue', lambda: (ask(R_, 'something cut short'), expect(R_.locator('[data-continue]')).to_be_visible(timeout=15_000), idle_(R_), R_.click('[data-continue]')))):
        go_r(); R_.keyboard.type('next words'); R_.input_value('#ask') == 'next words' or heard_r.append((what_r, R_.input_value('#ask'), R_.evaluate("() => document.activeElement.id || document.activeElement.tagName"))); idle_(R_); R_.fill('#ask', '')
    check(heard_r == [], f'after Stop, Try again and Continue, words typed at once are in the message box (not after: {heard_r})'); R_.click('#model'); R_.get_by_role('menuitemradio', name='tiny-1').first.click()
    # in Settings: off, then nobody; by itself only the server's own
    settings_(R_); R_.wait_for_selector('#suited-models'); R_.click('#suited-open'); R_.locator('#suited-models [data-growing]').wait_for(state='detached'); R_.locator('#suited-models').scroll_into_view_if_needed(); shot(R_, 'suited.png'); R_.locator('#suited-models').get_by_role('button', name='For seeing pictures').click(); R_.get_by_role('menuitemradio', name='Off').click(); t_ = time.time()
    while boss.get('/api/askcat/server').json()['suits']['set'].get('see') != 'off' and time.time() - t_ < 10: R_.wait_for_timeout(50)
    R_.locator('#settings').get_by_role('button', name='Close').last.click(); expect(R_.locator('#settings')).to_have_count(0); R_.set_input_files('#attach-input', str(p_r)); expect(R_.locator('#other-model')).to_contain_text('no model set for it can', timeout=10_000); check(R_.locator('#use-another').count() == 1, 'off: said plainly, with another to be picked'); R_.click('#use-another'); R_.get_by_role('menuitemradio', name='vis-1').last.click(); expect(R_.locator('#other-model')).to_contain_text('vis-1 will answer this one'); boss.put('/api/askcat/suits', json={'kind': 'see', 'model': 'auto'}).raise_for_status(); FakeOllama.script = {}; R_.context.close()

    # ---------- Korean typed at once into each box that opens with a motion ----------
    # As a keyboard composes it (ㅂ, 바, 받, then 바 and 다), as fast as it goes, from the moment the box has the focus and at points through its opening
    I_ = browse(); connect(I_, 'boss'); I_.wait_for_selector('#empty'); cdi_ = I_.context.new_cdp_session(I_)
    boss.post('/api/askcat/sync/ops', json={'device': 'seed', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in ({'k': 'chat', 'id': 'ime', 'title': 'Typed', 'named': True, 'model': 'ollama/tiny-1', 'at': int(time.time() * 1000)}, *({'k': 'turn', 'chat': 'ime', 'turn': {'id': f'ime-{n}', 'role': r, 'content': w, 'at': int(time.time() * 1000) + n}} for n, (r, w) in enumerate((('user', '바다로 가자'), ('assistant', '네, 바다 좋아요.')))))]}).raise_for_status()
    I_.locator('[data-chat=ime]').first.click(); expect(I_.locator('#turns [data-mine]').first).to_be_visible()
    def bada_():
        for how, x in (('c', 'ㅂ'), ('c', '바'), ('c', '받'), ('i', '바'), ('c', 'ㄷ'), ('c', '다'), ('i', '다')):
            if how == 'c': cdi_.send('Input.imeSetComposition', {'text': x, 'selectionStart': len(x), 'selectionEnd': len(x)})
            else: cdi_.send('Input.insertText', {'text': x})
    def boxes_(name, sel, opens, shuts, before=''):
        said = []
        for late in (0, 0, 30, 60, 100, 150, 200, 260, 350):
            opens(); expect(I_.locator(sel)).to_be_focused(); late and I_.wait_for_timeout(late); bada_(); said.append((late, I_.input_value(sel))); shuts()
        check(all(v == before + '바다' for _, v in said), f'Korean typed at once as it opens: {name} ({said})')
    none_ = lambda sel: expect(I_.locator(sel)).to_have_count(0); esc_ = lambda sel: lambda: (I_.keyboard.press('Escape'), none_(sel))
    boxes_('finding in the chat', '#find-q', lambda: (I_.locator('#ask').focus(), I_.keyboard.press('Control+f')), esc_('#find-q'))
    I_.keyboard.press('Control+f'); expect(I_.locator('#find-q')).to_be_focused(); bada_(); expect(I_.locator('#find-count')).to_contain_text('2'); esc_('#find-q')(); check(True, 'and what is typed so is found')
    boxes_('searching the chats', '#chat-search', lambda: I_.click('#search'), lambda: (I_.fill('#chat-search', ''), I_.click('#search-cancel'), I_.wait_for_function("() => document.querySelector('#search').getBoundingClientRect().width < 40")))
    boxes_("a chat's name", '[data-naming]', lambda: (I_.locator('[data-chat=ime]').first.click(), I_.keyboard.press('F2')), esc_('[data-naming]'))
    boxes_('a message changed', '[data-editing] textarea', lambda: (I_.locator('#turns [data-mine]').first.hover(), I_.locator('#turns [data-edit]').first.click()), lambda: (I_.click('#edit-cancel'), none_('[data-editing]')), '바다로 가자')
    settings_(I_); I_.wait_for_selector('#my-keys'); I_.click('#open-server'); I_.wait_for_selector('#open-search')
    boxes_('the model search', '#library-q', lambda: (I_.click('#open-search'), I_.locator('#library-q').focus()), esc_('#library-q'))
    for d_ in ('#server', '#settings'): I_.keyboard.press('Escape'); none_(d_)
    I_.click('#new-chat'); I_.click('#model'); I_.get_by_role('menuitemradio', name='tiny-flux').first.click(); ask(I_, 'a boat'); expect(I_.locator('#turns [data-picture]')).to_have_count(1, timeout=30_000); idle_(I_); I_.locator('#turns [data-picture]').click()
    expect(I_.locator('#picture-marks')).to_be_visible(timeout=15_000); I_.wait_for_function("() => document.querySelector('#picture [data-steps]').contains(document.activeElement)"); I_.keyboard.press('n'); expect(I_.locator('#picture-stage')).to_have_attribute('data-tool', 'note'); I_.wait_for_function("() => !document.querySelector('#picture [data-growing]')"); spot_ = iter([(0.1 + 0.18 * (n % 5), 0.15 + 0.2 * (n // 5)) for n in range(9)])
    def note_(): f, sheet_ = next(spot_), I_.locator('[data-sheet]').bounding_box(); I_.mouse.click(sheet_['x'] + sheet_['width'] * f[0], sheet_['y'] + sheet_['height'] * f[1])
    boxes_('a note on a picture', '#note-text', note_, lambda: (I_.keyboard.press('Enter'), none_('#note-text'), I_.keyboard.press('Control+z'), expect(I_.locator('#picture-stage [data-note]')).to_have_count(0)))
    I_.keyboard.press('Escape'); boxes_("what to change in a picture", '#picture-prompt', lambda: I_.keyboard.press('p'), lambda: (I_.fill('#picture-prompt', ''), I_.keyboard.press('Escape')))
    I_.context.close()

    # ---------- disconnected: the account's chats and secret leave this browser ----------
    check(B.evaluate("Object.keys(localStorage).some((k) => k.startsWith('askcat:secret:'))") and B.evaluate("window.__askcatKept().then((x) => !!x && Object.keys(x).length > 0)"), 'before: chats and a secret kept here')
    B.locator('#btn-account').click(); B.click('#account-disconnect'); B.locator('#confirm').get_by_role('button', name='연결 끊기').click()
    B.wait_for_selector('#welcome', timeout=15_000)
    left = B.evaluate("Object.keys(localStorage).filter((k) => k.startsWith('askcat:secret:') || k === 'askcat:model')") + (B.evaluate("window.__askcatKept().then((x) => Object.keys(x ?? {}))") or [])
    check(left == [] and B.locator('[data-chat]').count() == 0, f'disconnected: the chats and the secret are gone from this browser ({left})')
    browser.close(); p.stop()
finally:
    if server:
        server.terminate(); server.wait(10)

print('all passed' if not failed else f'{len(failed)} failed: {failed}')
sys.exit(1 if failed else 0)
