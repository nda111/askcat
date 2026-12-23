"""OpenAI's Responses API on askcat's endpoint (/api/askcat/v1/responses), answered by a made-up Ollama through askcat's one way of asking: a
question, streamed and not; instructions; a function call and its output sent back; a free-text (custom) tool; reasoning; a model's limit
reached; a model refused; a conversation of earlier items. Then `askcat code --with codex`: Codex pointed at it (or kept on its own with
--own-model), and, with ASKCAT_TEST_CODEX naming a Codex, a real one in a home of its own, never signed in, answered by the made-up model
through askcat (and calling askcat-mcp's tool when it's offered). Ports 8846-8847.
Run: uv run python tests/test_responses.py"""
import _folder  # (first)
import json, os, re, shutil, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
PORT, OLLAMA_PORT = 8846, 8847
os.environ['ASKCAT_OLLAMA_URL'] = f'http://127.0.0.1:{OLLAMA_PORT}'
os.environ['ASKCAT_IMAGE_URL'] = ''
os.environ['ASKCAT_SEARCH_URL'] = ''
import httpx, uvicorn
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin

ROOT = Path(__file__).resolve().parents[1]
N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1
def till(what, yes, most=30):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.05)
    return got


# ---------- a made-up Ollama that thinks, calls tools, and reads their output ----------
class Model(BaseHTTPRequestHandler):
    bodies = []
    def log_message(self, *a): pass
    def _json(self, code, b):
        raw = json.dumps(b).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        self._json(200, {'version': '0.9.0', 'models': [{'name': 'coder:1b', 'model': 'coder:1b', 'size': 1}], 'data': [{'id': 'coder:1b'}]})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        if self.path == '/api/show':
            return self._json(200, {'capabilities': ['completion', 'tools', 'thinking'], 'model_info': {'x.context_length': 32768}})
        if self.path != '/api/chat':
            return self._json(404, {'error': 'not found'})
        if b.get('model') != 'coder:1b':
            return self._json(404, {'error': f"model '{b.get('model')}' not found"})
        Model.bodies.append(b)
        msgs, tools = b.get('messages') or [], [t['function']['name'] for t in b.get('tools') or []]
        last = msgs[-1] if msgs else {}
        said = last.get('content') or ''
        self.send_response(200); self.send_header('Content-Type', 'application/x-ndjson'); self.end_headers()
        line = lambda m, done=False, **more: self.wfile.write((json.dumps({'model': b['model'], 'message': {'role': 'assistant', 'content': '', **m}, 'done': done, **more}) + '\n').encode())
        end = lambda reason='stop': line({}, True, done_reason=reason, prompt_eval_count=11, eval_count=7)
        if last.get('role') == 'tool':
            line({'content': f'The tool said: {said.strip()[:200]}'}); return end()
        if 'think first' in said:
            line({'thinking': 'Let me see. '}); line({'thinking': 'Cats sleep.'}); line({'content': 'They sleep '}); line({'content': 'a lot.'}); return end()
        if 'go on and on' in said:
            line({'content': 'and on and'}); return end('length')
        mcp = next((t for t in tools if t.endswith('list_models')), None)
        if mcp and 'which models' in said:  # (a real Codex: askcat-mcp's tool, as it names it)
            line({'tool_calls': [{'function': {'name': mcp, 'arguments': {}}}]}); return end()
        if 'namespaced weather' in said and 'mcp__notes__weather_lookup' in tools:
            line({'tool_calls': [{'function': {'name': 'mcp__notes__weather_lookup', 'arguments': {}}}]}); return end()
        if 'weather' in said and 'get_weather' in tools:
            line({'tool_calls': [{'function': {'name': 'get_weather', 'arguments': {'city': 'Seoul'}}}]}); return end()
        if 'patch' in said and 'apply_patch' in tools:
            line({'tool_calls': [{'function': {'name': 'apply_patch', 'arguments': {'input': '*** Begin Patch\n*** End Patch'}}}]}); return end()
        system = next((m['content'] for m in msgs if m['role'] == 'system'), '')
        line({'content': f"I am the coder{' (told: ' + system[:30] + ')' if 'Be brief' in system else ''}."}); return end()


model_server = ThreadingHTTPServer(('127.0.0.1', OLLAMA_PORT), Model); model_server.daemon_threads = True
threading.Thread(target=model_server.serve_forever, daemon=True).start()

DATA = Path(tempfile.mkdtemp(prefix='askcat-responses-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 8192\n')
app = create_app(C.load(str(DATA)))
srv = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=PORT, log_level='warning', lifespan='on'))
threading.Thread(target=srv.run, daemon=True).start()
till('the server', lambda: srv.started)
BASE = f'http://127.0.0.1:{PORT}'
web = httpx.Client(base_url=BASE, timeout=60)
web.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
SECRET = {'X-Askcat-Secret': 'S' * 43}
web.patch('/api/askcat/admin', json={'rpm': 0}).raise_for_status()
tok = web.post('/api/askcat/tokens', json={'name': 'Codex'}, headers=SECRET).json()['token']
agent = httpx.Client(base_url=BASE, timeout=60, headers={'Authorization': f'Bearer {tok}'})
MODEL = 'ollama/coder:1b'
listed = {m['id']: m for m in agent.get('/api/askcat/v1/models').json()['data']}
ok('the made-up model is there', MODEL in listed)
ok("... with its context window, what askcat has it read at once ([askcat] context, under the model's own 32768), and as the server's default",
   listed[MODEL].get('context_window') == 8192 and listed[MODEL].get('default') is True, listed[MODEL])


def events(body):
    """A streamed answer's events, as (event, data)"""
    out = []
    with agent.stream('POST', '/api/askcat/v1/responses', json={**body, 'stream': True}) as r:
        assert r.status_code == 200, r.read()
        assert r.headers['content-type'].startswith('text/event-stream')
        kind = None
        for line in r.iter_lines():
            if line.startswith('event: '):
                kind = line[7:]
            elif line.startswith('data: '):
                d = json.loads(line[6:]); assert d['type'] == kind, (kind, d); out.append(d)
    return out


# ---------- not streamed ----------
r = agent.post('/api/askcat/v1/responses', json={'model': MODEL, 'input': 'Who are you?', 'store': False})
got = r.json()
ok('a question: the response, its text, its usage', r.status_code == 200 and got['object'] == 'response' and got['status'] == 'completed' and got['model'] == MODEL
   and got['output'][0]['type'] == 'message' and got['output'][0]['content'][0] == {'type': 'output_text', 'text': 'I am the coder.', 'annotations': []}
   and got['usage']['input_tokens'] == 11 and got['usage']['output_tokens'] == 7 and got['usage']['total_tokens'] == 18 and got['store'] is False, got)
asked = Model.bodies[-1]
ok('... asked as a chat of one user message', [m['role'] for m in asked['messages']] == ['user'] and asked['messages'][0]['content'] == 'Who are you?', asked)
got = agent.post('/api/askcat/v1/responses', json={'model': MODEL, 'instructions': 'Be brief.', 'input': [{'type': 'message', 'role': 'developer', 'content': [{'type': 'input_text', 'text': 'Use tabs.'}]},
                                                                                                  {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'Hi'}]}]}).json()
asked = Model.bodies[-1]
ok('instructions and a developer message: system messages', [m['role'] for m in asked['messages']] == ['system', 'system', 'user'] and asked['messages'][0]['content'] == 'Be brief.'
   and asked['messages'][1]['content'] == 'Use tabs.' and 'told: Be brief.' in got['output'][0]['content'][0]['text'], (asked, got))
r = agent.post('/api/askcat/v1/responses', json={'model': 'ollama/none:1b', 'input': 'x'})
ok('a model not there: an error, in OpenAI\'s shape', r.status_code >= 400 and 'error' in r.json(), r.text)
r = agent.post('/api/askcat/v1/responses', json={'model': MODEL, 'input': 'x', 'previous_response_id': 'resp_1'})
ok('previous_response_id: refused, nothing being kept', r.status_code == 400 and 'previous_response_id' in r.json()['error']['message'], r.text)
ok('no input: refused', agent.post('/api/askcat/v1/responses', json={'model': MODEL, 'input': []}).status_code == 400)
ok('no sign-in: refused', httpx.post(f'{BASE}/api/askcat/v1/responses', json={'model': MODEL, 'input': 'x'}).status_code == 401)

# ---------- streamed ----------
ev = events({'model': MODEL, 'input': 'Who are you?'})
kinds = [e['type'] for e in ev]
ok('streamed: created, in progress, the message item, its text in pieces, done, completed', kinds[:2] == ['response.created', 'response.in_progress'] and kinds[-1] == 'response.completed'
   and kinds.index('response.output_item.added') < kinds.index('response.content_part.added') < kinds.index('response.output_text.delta') < kinds.index('response.output_text.done')
   < kinds.index('response.content_part.done') < kinds.index('response.output_item.done') and [e['sequence_number'] for e in ev] == list(range(1, len(ev) + 1)), kinds)
ok('... the pieces add up', ''.join(e['delta'] for e in ev if e['type'] == 'response.output_text.delta') == 'I am the coder.'
   and ev[-1]['response']['output'][0]['content'][0]['text'] == 'I am the coder.' and ev[-1]['response']['usage']['output_tokens'] == 7, ev[-1])
ev = events({'model': MODEL, 'input': 'think first: do cats sleep?', 'reasoning': {'effort': 'low'}})
done = ev[-1]['response']
ok('reasoning: a reasoning item with its summary, then the message', [o['type'] for o in done['output']] == ['reasoning', 'message'] and done['output'][0]['summary'][0]['text'] == 'Let me see. Cats sleep.'
   and ''.join(e['delta'] for e in ev if e['type'] == 'response.reasoning_summary_text.delta') == 'Let me see. Cats sleep.' and done['output'][1]['content'][0]['text'] == 'They sleep a lot.', done)
ev = events({'model': MODEL, 'input': 'go on and on', 'max_output_tokens': 5})
ok("the model's limit reached: incomplete", ev[-1]['type'] == 'response.incomplete' and ev[-1]['response']['incomplete_details'] == {'reason': 'max_output_tokens'}, ev[-1])
ok('... max_output_tokens sent on', Model.bodies[-1].get('options', {}).get('num_predict') == 5 or 'max_tokens' in json.dumps(Model.bodies[-1]), Model.bodies[-1])

# ---------- tools ----------
WEATHER = {'type': 'function', 'name': 'get_weather', 'description': 'The weather in a city', 'parameters': {'type': 'object', 'properties': {'city': {'type': 'string'}}, 'required': ['city']}, 'strict': False}
PATCH = {'type': 'custom', 'name': 'apply_patch', 'description': 'Edit files with a patch', 'format': {'type': 'grammar', 'syntax': 'lark', 'definition': 'start: "*** Begin Patch" ...'}}
ev = events({'model': MODEL, 'input': 'What is the weather in Seoul?', 'tools': [WEATHER, PATCH], 'tool_choice': 'auto', 'parallel_tool_calls': False})
asked = Model.bodies[-1]
ok('tools as functions; a custom one as a function of one string, its grammar told', [t['function']['name'] for t in asked['tools']] == ['get_weather', 'apply_patch']
   and asked['tools'][1]['function']['parameters']['required'] == ['input'] and 'lark' in asked['tools'][1]['function']['description'], asked['tools'])
call = ev[-1]['response']['output'][0]
ok('a function call: its item, the arguments in pieces and whole', call['type'] == 'function_call' and call['name'] == 'get_weather' and json.loads(call['arguments']) == {'city': 'Seoul'}
   and call['call_id'] and any(e['type'] == 'response.function_call_arguments.delta' for e in ev) and any(e['type'] == 'response.function_call_arguments.done' for e in ev), ev)
ev2 = events({'model': MODEL, 'tools': [WEATHER], 'input': [{'type': 'message', 'role': 'user', 'content': 'What is the weather in Seoul?'},
                                                              {'type': 'reasoning', 'id': 'rs_1', 'summary': [], 'encrypted_content': 'x'},
                                                              {k: call[k] for k in ('type', 'call_id', 'name', 'arguments')},
                                                              {'type': 'function_call_output', 'call_id': call['call_id'], 'output': 'Sunny, 21°C'}]})
asked = Model.bodies[-1]
ok("the call and its output sent back: an assistant's tool call, the tool's answer (reasoning left out)", [m['role'] for m in asked['messages']] == ['user', 'assistant', 'tool']
   and asked['messages'][1]['tool_calls'][0]['function']['name'] == 'get_weather' and asked['messages'][2]['content'] == 'Sunny, 21°C', asked['messages'])
ok('... answered from it', ev2[-1]['response']['output'][0]['content'][0]['text'] == 'The tool said: Sunny, 21°C', ev2[-1])
ev = events({'model': MODEL, 'input': 'make a patch', 'tools': [WEATHER, PATCH]})
call = ev[-1]['response']['output'][0]
ok('a custom tool: called with its free text, as a custom tool call', call['type'] == 'custom_tool_call' and call['input'] == '*** Begin Patch\n*** End Patch' and call['name'] == 'apply_patch'
   and not any(e['type'].startswith('response.function_call_arguments') for e in ev), call)
events({'model': MODEL, 'tools': [PATCH], 'input': [{'type': 'message', 'role': 'user', 'content': 'make a patch'}, {k: call[k] for k in ('type', 'call_id', 'name', 'input')},
                                                     {'type': 'custom_tool_call_output', 'call_id': call['call_id'], 'output': 'Done!'}]})
asked = Model.bodies[-1]
args = asked['messages'][1]['tool_calls'][0]['function']['arguments']  # (Ollama's: an object)
ok('... and its output sent back', (json.loads(args) if isinstance(args, str) else args) == {'input': '*** Begin Patch\n*** End Patch'} and asked['messages'][2]['content'] == 'Done!', asked['messages'])
SPACE = {'type': 'namespace', 'name': 'mcp__notes', 'description': 'Notes', 'tools': [{'type': 'function', 'name': 'weather_lookup', 'parameters': {'type': 'object', 'properties': {}}}]}
ev = events({'model': MODEL, 'input': 'What is the weather in Seoul?', 'tools': [SPACE, {**WEATHER}]})
asked = Model.bodies[-1]
ok('tools in a namespace: each sent as <namespace>__<name>', [t['function']['name'] for t in asked['tools']] == ['mcp__notes__weather_lookup', 'get_weather']
   and asked['tools'][0]['function']['description'].startswith('(Notes)'), asked['tools'])
ev = events({'model': MODEL, 'input': 'namespaced weather, please', 'tools': [SPACE]})
call = ev[-1]['response']['output'][0]
added = next(e['item'] for e in ev if e['type'] == 'response.output_item.added')
ok("... a call of one: its own name and its namespace, as Codex expects", (call['name'], call.get('namespace')) == ('weather_lookup', 'mcp__notes') and (added['name'], added.get('namespace')) == ('weather_lookup', 'mcp__notes'), call)
events({'model': MODEL, 'tools': [SPACE], 'input': [{'type': 'message', 'role': 'user', 'content': 'namespaced weather, please'}, {k: call[k] for k in ('type', 'call_id', 'name', 'namespace', 'arguments')},
                                                     {'type': 'function_call_output', 'call_id': call['call_id'], 'output': [{'type': 'input_text', 'text': 'Wall time: 1s'}, {'type': 'input_text', 'text': 'Rain'}]}]})
asked = Model.bodies[-1]
ok('... sent back under its whole name; an output of parts, a line each', asked['messages'][1]['tool_calls'][0]['function']['name'] == 'mcp__notes__weather_lookup' and asked['messages'][2]['content'] == 'Wall time: 1s\nRain', asked['messages'])
history = [{'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'Hi'}]},
           {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'Hello!'}]},
           {'role': 'user', 'content': 'Who are you?'}]
events({'model': MODEL, 'input': history})
ok('a conversation of earlier items: as messages, in order', [(m['role'], m['content']) for m in Model.bodies[-1]['messages']] == [('user', 'Hi'), ('assistant', 'Hello!'), ('user', 'Who are you?')], Model.bodies[-1])
used = plugin._db().one("select count(*) n from askcat_usage") if plugin._db().one("select name from sqlite_master where name = 'askcat_usage'") else None
ok('usage kept as for chat completions', used is None or used['n'] > 0, used)

# ---------- askcat code --with codex ----------
CARGO = shutil.which('cargo') or str(Path.home() / '.cargo/bin/cargo')
if Path(CARGO).exists():
    subprocess.run([CARGO, 'build', '--quiet'], cwd=ROOT / 'apps/cli', check=True, env={**os.environ, 'PATH': f"{Path(CARGO).parent}:{os.environ['PATH']}"})
    CLI = ROOT / 'apps/cli/target/debug/askcat'
    HOME = Path(tempfile.mkdtemp(prefix='askcat-cli-'))
    ENV = {**{k: v for k, v in os.environ.items() if not k.startswith('ASKCAT_')}, 'ASKCAT_CONFIG': str(HOME / 'config.json'), 'NO_COLOR': '1'}
    def cli(*args, env=None, code=0):
        r = subprocess.run([str(CLI), *args], capture_output=True, text=True, env={**ENV, **(env or {})}, timeout=300, stdin=subprocess.DEVNULL)
        assert r.returncode == code, f'askcat {" ".join(args)}: {r.returncode}\n{r.stdout}\n{r.stderr}'
        return r
    cli('login', '--server', BASE, '--token', tok)
    MCP = ROOT / '.venv/bin/askcat-mcp'
    s = json.loads(cli('code', '--with', 'codex', '--print-setup', env={'PATH': '/usr/bin:/bin', 'ASKCAT_MCP': str(MCP)}).stdout)['setup']
    ok('code --with codex: on askcat by the Responses API, the default model, askcat-mcp; the token by its name only',
       {'model_provider="askcat"', 'model_providers.askcat.wire_api="responses"', f'model_providers.askcat.base_url="{BASE}/api/askcat/v1"', 'model_providers.askcat.env_key="ASKCAT_TOKEN"',
        f'model="{MODEL}"', f'mcp_servers.askcat.command="{MCP}"'} <= set(s) and tok not in json.dumps(s), s)
    ok("... with the model's context window as askcat has it, and Codex's compacting point, room for the answer left",
       {'model_context_window=8192', 'model_auto_compact_token_limit=6144'} <= set(s), s)
    s = json.loads(cli('code', '--with', 'codex', '--model', MODEL, '--print-setup', env={'PATH': '/usr/bin:/bin', 'ASKCAT_MCP': str(MCP)}).stdout)['setup']
    ok('--model: the askcat model named', f'model="{MODEL}"' in s and 'model_context_window=8192' in s, s)
    r = cli('code', '--with', 'codex', '--model', 'ollama/nothing:1b', '--print-setup', env={'PATH': '/usr/bin:/bin', 'ASKCAT_MCP': str(MCP)}, code=1)
    ok('... one that isn\'t there: said', 'not among your models' in r.stderr, r.stderr)
    s = json.loads(cli('code', '--with', 'codex', '--own-model', '--print-setup', env={'PATH': '/usr/bin:/bin', 'ASKCAT_MCP': str(MCP)}).stdout)['setup']
    ok('--own-model: Codex on its own, only askcat-mcp given', not any(x.startswith('model') for x in s) and f'mcp_servers.askcat.command="{MCP}"' in s, s)
    real = os.environ.get('ASKCAT_TEST_CODEX')
    if real:  # (a real Codex, in a home of its own, never signed in: answered by the made-up model, through askcat)
        hh = HOME / 'codex-home'; (hh / '.codex').mkdir(parents=True); work = HOME / 'work'; work.mkdir()
        renv = {'PATH': f"{ROOT / '.venv/bin'}:/usr/bin:/bin", 'HOME': str(hh), 'CODEX_HOME': str(hh / '.codex'), 'ASKCAT_CODEX': real, 'ASKCAT_MCP': str(MCP)}
        before = len(Model.bodies)
        r = subprocess.run([str(CLI), 'code', '--with', 'codex', 'exec', '--skip-git-repo-check', '-C', str(work), 'Who are you?'], capture_output=True, text=True, timeout=300,
                           env={**ENV, **renv}, stdin=subprocess.DEVNULL)
        ok('a real Codex, never signed in: answered by the made-up model through askcat', r.returncode == 0 and 'I am the coder.' in r.stdout, (r.returncode, r.stdout[-2000:], r.stderr[-3000:]))
        # (Codex takes the context window given: its session says what it reads at once, under askcat's 8192. Its "Model metadata … not found"
        # warning stays, as of Codex 0.179: only a model catalog of its own (model_catalog_json) would quiet it)
        seen = [int(x) for f in (hh / '.codex' / 'sessions').rglob('*.jsonl') for x in re.findall(r'"model_context_window":(\d+)', f.read_text())]
        ok("... Codex reads the model's context window as askcat has it", seen and all(0 < x <= 8192 for x in seen), seen)
        sent = Model.bodies[before:]
        names = [t['function']['name'] for t in sent[0].get('tools') or []] if sent else []
        ok("... with Codex's tools and askcat-mcp's (in its namespace, sent as one function each) sent on", 'mcp__askcat__list_models' in names and 'exec_command' in names, (names, r.stderr[-4000:]))
        before = len(Model.bodies)
        r = subprocess.run([str(CLI), 'code', '--with', 'codex', 'exec', '--skip-git-repo-check', '-C', str(work), 'which models do I have?'], capture_output=True, text=True, timeout=300,
                           env={**ENV, **renv}, stdin=subprocess.DEVNULL)
        ok("a real Codex: askcat-mcp's tool called, its answer read back", r.returncode == 0 and 'mcp: askcat/list_models (completed)' in r.stdout + r.stderr and MODEL in r.stdout.split('The tool said:')[-1]
           and any(m.get('role') == 'tool' and MODEL in (m.get('content') or '') for b in Model.bodies[before:] for m in b['messages']), (r.returncode, r.stdout[-2000:], r.stderr[-3000:]))
        ok('... and nothing of it in the real home', not (Path.home() / '.codex' / 'config.toml').exists() or 'askcat' not in (Path.home() / '.codex' / 'config.toml').read_text())
    else:
        print('(ASKCAT_TEST_CODEX not set: a real Codex is not tried)')
else:
    print('(no cargo: askcat code is not tried)')

srv.should_exit = True
model_server.shutdown()
print(f'test_responses: {N[0]} checks passed')
