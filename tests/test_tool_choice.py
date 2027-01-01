"""Which of the apps' tools an answer is given, and why (toolchoice.py, next-42-tools), on a server of its own with made-up apps: shelf, with
40 tools, and notes, with a few. A question naming shelf (by its name or an item word) gets all its tools; an unrelated one, with no
embedding model, each app's tools that read and the one line of what else there is; more_tools adds the ones asked for, for the rest of
that answer; the asking app's tools (its AskBox) are always there; an app the chat used keeps its tools; the budget (a share of what the
model reads at once, in askcat's own count) is kept; why each tool was given is kept with the answer, by name. An outside model (the
functions alone): all its tools while they fit, else the nearest. No real model: a fake one that calls what it's told to. Run: uv run python tests/test_tool_choice.py"""
import _folder  # (first)
import json, os, secrets, tempfile, time
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
os.environ['ASKCAT_OLLAMA_URL'] = 'http://ollama.test:11434'
os.environ['ASKCAT_IMAGE_URL'] = ''
import httpx
from fastapi.testclient import TestClient
from corecat import config as C
from corecat.plugin import App
from corecat.server import create_app
from corecat.tools import Result
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import apppicks as P, net, toolchoice as TC, window

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1

# ---------- the functions alone ----------
def spec(app, name, kind='read', what='x', touches=None):
    return {'app': app, 'name': name, 'full': f'{app}_{name}', 'description': what, 'kind': kind, 'params': {}, 'parameters': {'type': 'object', 'properties': {}},
            'touches': touches or {}, 'label': {}}
LIB = [spec('lib', 'find', what='Find references in the library by words.'), spec('lib', 'list', what='List the references of the library.'),
       spec('lib', 'tag', 'change', 'Tag references of the library.'), spec('lib', 'trash', 'change', 'Move references of the library to the trash. (휴지통)'),
       spec('drive', 'list', what='List the files in a folder.', touches={'en': 'your files', 'ko': '파일'}), spec('drive', 'move', 'change', 'Move files into a folder.')]
w_ = TC.item_words(LIB, about={})
ok('item words from the apps\' own words: an app\'s name, its frequent distinctive words, its Korean ones',
   {'lib', 'reference', 'library'} <= w_['lib']['en'] and 'folder' in w_['drive']['en'] and 'file' in w_['drive']['en'] and '휴지통' in w_['lib']['ko'] and '파일' in w_['drive']['ko'] and 'move' not in w_['drive']['en'], w_)
ok('mentioned: by name, by an item word (plural too), in Korean; nothing in an unrelated question',
   TC.mentioned('open lib', w_) == {'lib': 'lib'} and TC.mentioned('which references lack a DOI?', w_) == {'lib': 'reference'} and TC.mentioned('휴지통 비워 줘', w_) == {'lib': '휴지통'}
   and TC.mentioned('Write a poem about the sea', w_) == {}, TC.mentioned('which references lack a DOI?', w_))
ok('askcat\'s words of an app (apppicks.ABOUT) count too: papers are bibcat\'s', TC.mentioned('my papers', TC.item_words([spec('bibcat', 'find')])) == {'bibcat': 'paper'})
ch = TC.choose(LIB, 32768, small=True)
ok('no embedding model, nothing named: each app\'s tools that read, lists and finds first', [s['full'] for s in ch.given] == ['drive_list', 'lib_find', 'lib_list'] and set(ch.by_why()) == {'reads'}, ch.by_why())
ok('... and what is left, by app, for the one line', ch.left == {'drive': ['move'], 'lib': ['tag', 'trash']} and TC.more_line(ch.left).startswith("More of the apps' tools are there") and 'lib: tag, trash' in TC.more_line(ch.left))
ch = TC.choose(LIB, 32768, named={'lib': 'reference'}, used=['drive'], had=['drive_list'], small=True, picked=[])
ok('named: in full; used: what it had kept', ch.by_why() == {'named': ['lib_find', 'lib_list', 'lib_tag', 'lib_trash'], 'used': ['drive_list']}, ch.by_why())
ch = TC.choose(LIB, 32768, asking='drive', small=True, picked=[])
ok('the asking app: in full, even with nothing ranked', ch.by_why() == {'asking': ['drive_list', 'drive_move']}, ch.by_why())
ok('an outside model, all of them fitting: all', TC.choose(LIB, TC.OUTSIDE_CONTEXT).by_why() == {'all': sorted(s['full'] for s in LIB)})
BIG = [spec('big', f't{k}', 'read' if k < 5 else 'change', 'A tool that does a thing to the big app\'s items. ' * 40) for k in range(60)]
most, first = TC.budget(32768)
ch = TC.choose(BIG, 32768, named={'big': 'big'}, small=True, picked=[])
ok('the budget, in askcat\'s own count: the named app\'s share kept; what does not fit is left for the line',
   0 < ch.spent <= first and ch.spent == sum(window.of_tools([{'type': 'function', 'function': {'name': s['full'], 'description': s['description'], 'parameters': s['parameters']}}]) for s in ch.given)
   and len(ch.given) < 60 and len(ch.left['big']) == 60 - len(ch.given), (ch.spent, first, len(ch.given)))
ch = TC.choose(BIG, 32768, asking='big', extra=[(BIG[59], 'skill')], small=True, picked=[])
ok("next-47: a skill's tool given first, though the asking app's own reads fill its share", ch.why.get(BIG[59]['full']) == 'skill' and ch.given[0] is BIG[59] and ch.spent <= first, ch.by_why())
from askcat_server import apptools as AT_
SP_ = {'full': 'lib_organize', 'parameters': {'type': 'object', 'properties': {'plan': {'type': 'array'}}}, 'params': {'plan': {'type': 'array'}}}
ok('next-47: a lone argument named otherwise, of the one parameter\'s kind: put under its name; anything else as it was',
   AT_.renamed(SP_, {'collections': ['a: x']}) == {'plan': ['a: x']} and AT_.renamed(SP_, {'collections': 'a'}) == {'collections': 'a'}
   and AT_.renamed(SP_, {'a': [1], 'b': [2]}) == {'a': [1], 'b': [2]} and AT_.renamed(SP_, {'plan': ['x']}) == {'plan': ['x']}
   and AT_.renamed({**SP_, 'params': {'plan': {'type': 'array'}, 'dry': {'type': 'boolean'}}, 'parameters': {'properties': {'plan': {'type': 'array'}, 'dry': {'type': 'boolean'}}}}, {'collections': ['x']}) == {'collections': ['x']})
ch = TC.choose(BIG, 32768, small=True)
ok('... and BUDGET_SHARE for the rest', 0 < ch.spent <= most and all(s['kind'] == 'read' for s in ch.given), (ch.spent, most))
ch = TC.choose(BIG, TC.OUTSIDE_CONTEXT, scores={s['full']: (1.0 if s['name'] == 't40' else 0.1) for s in BIG})
ok('an outside model whose tools do not fit: the nearest first, within the budget', ch.given[0]['name'] == 't40' and ch.spent <= TC.budget(TC.OUTSIDE_CONTEXT)[0] and set(ch.by_why()) == {'ranked'}, ch.by_why())
ok('more_tools finds by the words asked', [s['name'] for s in TC.wanted(LIB, 'lib', 'tag them')] == ['tag'] and [s['name'] for s in TC.wanted(LIB, None, 'move files')][:1] == ['move'])

# ---------- the made-up apps ----------
SHELF = App('shelf', '1.0.0')
DONE = []
READS = ('find', 'list', 'get', 'info', 'count', 'outline', 'recent', 'history', 'stats', 'search')
CHANGES = [f'{v}_{n}' for v in ('tag', 'untag', 'move', 'copy', 'rename', 'pin') for n in ('books', 'shelves', 'labels', 'notes', 'covers')]
for name in [*READS, *CHANGES]:
    kind = 'read' if name in READS else 'change'
    def run(call, name=name):
        DONE.append(name)
        return Result(text=f'{name} done.')
    SHELF.tool(name, f'{name.replace("_", " ").capitalize()} of the books on the shelf.', {'what': {'type': 'string'}}, ('what',), kind, {'en': 'your shelf', 'ko': '책장'})(run)
NOTES = App('notes', '1.0.0')
@NOTES.tool('find', 'Find notes by their words.', {'q': {'type': 'string'}}, kind='read', touches={'en': 'your notes', 'ko': '메모'})
def _nfind(call): return Result(data={'notes': [{'id': 'n1'}]})
@NOTES.tool('add', 'Add a note.', {'title': {'type': 'string'}}, kind='change', touches={'en': 'your notes', 'ko': '메모'})
def _nadd(call): return Result(text='Added.')

SCRIPT, ASKED = {'f': lambda m: ('Hello', [])}, []
def native(request):
    if request.url.path == '/api/show': return httpx.Response(200, json={'model_info': {'fake.context_length': 32768}, 'capabilities': ['completion', 'tools']})
    if request.url.path == '/v1/models': return httpx.Response(200, json={'data': [{'id': 'm'}]})
    if request.url.path == '/api/chat':
        b = json.loads(request.content); ASKED.append(b); text, calls = SCRIPT['f'](b['messages']) if b.get('tools') else ('Enough.', [])
        rows = [{'model': 'm', 'message': {'role': 'assistant', 'content': text, **({'tool_calls': [{'function': {'name': n, 'arguments': a}} for n, a in calls]} if calls else {})}, 'done': False}, {'model': 'm', 'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop'}]
        return httpx.Response(200, content=''.join(json.dumps(r) + '\n' for r in rows).encode())
    return httpx.Response(404)
net.local_transport = httpx.MockTransport(native)
async def _none(m): raise ValueError('no embedding model')  # (none: the fallback, unless a part below gives one)
plugin._embed_model = _none

DATA = Path(tempfile.mkdtemp(prefix='askcat-tool-choice-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 32768\n')
app = create_app(C.load(str(DATA)), apps=[plugin.app, SHELF, NOTES])
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
A = lambda m, path, **k: c.request(m, '/api/askcat' + path, **k)
A('PUT', '/suits', json={'kind': 'ask', 'model': 'ollama/m'}).raise_for_status()
def put(*bodies): A('POST', '/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in bodies]}).raise_for_status()
def till(what, yes, most=30):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.01)
    return got
at_ = [1000]
def chat(cid): put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'ollama/m', 'at': 1}); return cid
def ask(cid, words, calls=(), mode='all', model='ollama/m'):
    plugin._recent.clear(); at_[0] += 10; n, calls = at_[0], list(calls)
    SCRIPT['f'] = lambda m: ('', [calls[k]]) if (k := sum(x['role'] == 'tool' for x in m)) < len(calls) else ('done', [])
    if cid:
        put({'k': 'turn', 'chat': cid, 'turn': {'id': f'q{n}', 'role': 'user', 'content': words, 'at': n}})
    rid = 'run-' + secrets.token_hex(6)
    ASKED.clear()
    A('POST', '/chat', json={'model': model, 'run': rid, 'messages': [{'role': 'user', 'content': words, 'id': f'q{n}'}], 'mode': mode, 'web': 'off',
                              **({'keep': {'chat': cid, 'turn': {'id': f'a{n}', 'at': n + 1}}} if cid else {'temp': True})}).raise_for_status()
    till('its end', lambda: A('GET', f'/chat/{rid}').json()['done'], 60)
    return A('GET', f'/chat/{rid}').json()
def names(b): return {t['function']['name'] for t in b.get('tools') or []}
def shelf_in(b): return {n for n in names(b) if n.startswith('shelf_')}
ALL_SHELF = {f'shelf_{n}' for n in [*READS, *CHANGES]}
ok('the made-up app offers 40 tools', len(ALL_SHELF) == 40)

st = ask(chat('c1'), 'Tag the books on my shelf as read')
ok('a question naming the app gets all of its 40 tools', shelf_in(ASKED[0]) == ALL_SHELF, sorted(ALL_SHELF - shelf_in(ASKED[0])))
ok('... why, kept with the answer by name', set(st['tools_given'].get('named') or []) == ALL_SHELF, st.get('tools_given'))
turns_ = [json.loads(r['body'])['turn'] for r in plugin._db().q("select body from sync_ops where app = 'askcat'") if json.loads(r['body']).get('k') == 'turn' and json.loads(r['body'])['turn'].get('role') != 'user']
ok("... kept with the answer in the chat's record too, by name only", any(set((t.get('tools_given') or {}).get('named') or []) == ALL_SHELF for t in turns_), [t.get('tools_given') for t in turns_])
st = ask(chat('c2'), 'Write a short poem about the sea')
sys_ = ASKED[0]['messages'][0]['content']
ok('an unrelated question: the small set (each app\'s tools that read), no tool that changes', shelf_in(ASKED[0]) == {f'shelf_{n}' for n in READS} and 'notes_find' in names(ASKED[0]) and 'notes_add' not in names(ASKED[0]), sorted(names(ASKED[0])))
ok('... with the one line of what else there is, and how to ask', "More of the apps' tools are there, not given now (call more_tools" in sys_ and 'shelf: tag_books' in sys_ and 'notes: add' in sys_ and 'more_tools' in names(ASKED[0]), sys_[-900:])
ok('... why: reads', set(st['tools_given']) == {'reads'}, st['tools_given'])
st = ask(chat('c3'), 'Write a short poem about the sea', [('more_tools', {'app': 'shelf', 'what': 'pin covers'}), ('shelf_pin_covers', {'what': 'all'})])
ok('more_tools adds those asked for, for the rest of the answer, and the call runs', 'shelf_pin_covers' not in names(ASKED[0]) and any('shelf_pin_covers' in names(b) for b in ASKED[1:]) and DONE[-1:] == ['pin_covers'], (sorted(shelf_in(ASKED[-1])), DONE[-3:]))
ok('... said to the model; why: asked', any('shelf_pin_covers' in str(m.get('content')) and 'given now' in str(m.get('content')) for b in ASKED for m in b['messages'] if m['role'] == 'tool') and 'shelf_pin_covers' in st['tools_given'].get('asked', []), st['tools_given'])
ok('... never asked about (a card), whatever the mode', not ask(chat('c3b'), 'a poem', [('more_tools', {'app': 'notes'})], mode='ask')['said'])
r_ = ask(chat('c3c'), 'a poem', [('more_tools', {'app': 'nothing-here'})])
ok('... an app that is not there: said', any('there is no app nothing-here' in str(m.get('content')) for b in ASKED for m in b['messages'] if m['role'] == 'tool'))
st = ask('c3', 'And another poem')
ok('an app the chat used keeps its tools on its next question (those it was given)', {'shelf_pin_covers', 'shelf_find'} <= shelf_in(ASKED[0]) and 'shelf_pin_covers' in st['tools_given'].get('used', []), st['tools_given'])
# (the asking app: its AskBox, an unrelated question; all of its tools there)
r = c.get('/api/shelf/_ask').json()
ok('the asking app is ready to be asked from', r.get('ready'), r)
SCRIPT['f'] = lambda m: ('done', []); ASKED.clear()
rid = c.post('/api/shelf/_ask', json={'prompt': 'what time is it in Paris?', 'keep': False}).json()['run']
till('its end', lambda: c.get(f'/api/shelf/_ask/{rid}').json().get('done'))
ok("the asking app's tools are always there, in full", shelf_in(ASKED[0]) == ALL_SHELF and 'notes_add' not in names(ASKED[0]), sorted(names(ASKED[0])))
# (the budget: a model that reads little; what the apps' tools take stays within it)
ctx_ = plugin.context_of
async def _small(name): return 8192
plugin.context_of = _small
ask(chat('c4'), 'Tag the books on my shelf as read')
given = [t for t in ASKED[0]['tools'] if t['function']['name'].startswith(('shelf_', 'notes_'))]
most, first = TC.budget(8192)
ok('the budget is kept, in askcat\'s own count: past it, fewer than all, the rest in the line', window.of_tools(given) <= first and len(given) < 40 and 'more_tools' in names(ASKED[0]), (window.of_tools(given), first, len(given)))
plugin.context_of = ctx_
# (by meaning, where there is an embedding model: made-up vectors)
async def _model(m): return 'fake-embed'
async def _vectors(user, given, model, secret, holder, session='', **k):
    return model, [[1.0, 0.0, 0.0] if ('shelf' in t.lower() or 'book' in t.lower()) else [0.0, 1.0, 0.0] if 'note' in t.lower() else [0.0, 0.0, 1.0] for t in given], 0
plugin._embed_model, plugin._embed = _model, _vectors
ask(chat('c5'), 'Write a short poem about the sea')
ok('with an embedding model, about none of the apps: no app tool, and the line', not {n for n in names(ASKED[0]) if n.startswith(('shelf_', 'notes_'))} and "More of the apps' tools are there" in ASKED[0]['messages'][0]['content'], sorted(names(ASKED[0])))
plugin._embed_model = _none
print(f'test_tool_choice: {N[0]} checks passed')
