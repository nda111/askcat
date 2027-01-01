"""corecat 1.12.0's app skills and one-undo steps in askcat (task 51, branch next-10d-app-skills-steps), on a server of its own with a
made-up app: its skills (a folder beside this test: one with references/, one corecat refuses for its script) listed as <app>:<name> with
the account's, told by name and description, loaded with the skill tool (its body, a reference file through corecat, a file it hasn't:
said), turned off in a chat ('-notes:tidy-notes'), never changed (change_skill refuses them), in temporary chats and in a question from
the app's own page (AskBox) too; with the server's own models chosen by meaning (made-up vectors). A
tool's step (Result(undo=step)) kept with the run (`steps`, which AskBox reads) and the answer's record; undone and done again through
askcat's /steps route (only the account's own answers' steps: another's 404; twice: 409 already-undone / already-done); the app's
<app>_undo kept among the tools given in a chat that has a step of it, and asked about first (kind change) whatever the mode.
No real model: a fake one that calls what it's told to. Run: uv run python tests/test_app_steps.py"""
import _folder  # (first)
import json, os, secrets, shutil, tempfile, time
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
from askcat_server import apppicks as P, apptools as T, net, skills as S

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1

# ---------- the made-up app: its skills, a tool that makes a step, its undo ----------
HERE = Path(tempfile.mkdtemp(prefix='askcat-app-skills-'))
(HERE / 'skills/tidy-notes/references').mkdir(parents=True)
(HERE / 'skills/tidy-notes/SKILL.md').write_text('---\nname: tidy-notes\ndescription: Tidy the person\'s notes into collections, as one plan.\nlicense: MIT\nallowed-tools:\n  - notes_find\n  - notes_tidy\n  - ask_person\n---\n# Tidy\nFirst list them, then tidy with `notes_tidy`; ask with `ask_person` if unsure.\n')
(HERE / 'skills/tidy-notes/references/rules.md').write_text('# Rules\nNever tidy a pinned note.')
(HERE / 'skills/with-script/scripts').mkdir(parents=True)
(HERE / 'skills/with-script/SKILL.md').write_text('---\nname: with-script\ndescription: Has a script.\n---\nRun it.\n')
(HERE / 'skills/with-script/scripts/go.py').write_text('print(1)\n')
NOTES = App('notes', '1.0.0', skills=str(HERE / 'skills'))
UNDONE = []

@NOTES.tool('tidy', 'Tidy notes into a collection.', {'into': {'type': 'string'}}, kind='change', touches={'en': 'your notes', 'ko': '메모'}, **({'step': True} if 'step' in __import__('inspect').signature(App.tool).parameters else {}))
def _tidy(call):
    with call.core.step(call, label={'en': f'Tidy 2 notes into {call.args["into"]}', 'ko': f'메모 2개를 {call.args["into"]}에 정리'}) as step:
        step.undo({'id': 'n1', 'before': 'Inbox', 'after': call.args['into']})
        step.undo({'id': 'n2', 'before': 'Inbox', 'after': call.args['into']})
        return Result(text=f'Tidied 2 notes into {call.args["into"]}.', undo=step)

# (next-49: a light tool (corecat 1.13.0's kind 'light'): done at once in the person's own page; its asks() says a shared one asks)
@NOTES.tool('tag', 'Tag notes.', {'into': {'type': 'string'}}, kind='light', touches={'en': 'your notes', 'ko': '메모'}, step=True, asks=lambda u, a: a.get('into') == 'Shared')
def _tag(call):
    with call.core.step(call, label={'en': f'Tag 2 notes {call.args["into"]}', 'ko': f'메모 2개에 {call.args["into"]} 태그'}) as step:
        step.undo({'id': 'n1', 'before': '', 'after': call.args['into']})
        step.undo({'id': 'n2', 'before': '', 'after': call.args['into']})
        return Result(text=f'Tagged 2 notes {call.args["into"]}.', undo=step)

@NOTES.tool('find', 'Find notes.', {'q': {'type': 'string'}}, kind='read', touches={'en': 'your notes', 'ko': '메모'})
def _find(call): return Result(data={'notes': [{'id': 'n1'}, {'id': 'n2'}]})

MADE = set()
@NOTES.tool('move', 'Move notes into a folder.', {'to': {'type': 'string'}}, kind='change', touches={'en': 'your notes', 'ko': '메모'})
def _move(call):
    from corecat.tools import ToolError
    if call.args['to'] not in MADE:
        raise ToolError('not-found', 'There is nothing there. List the folder to see what there is.')
    return Result(text=f'Moved 2 notes into {call.args["to"]}.')

@NOTES.tool('mkdir', 'Make a folder.', {'name': {'type': 'string'}}, kind='change', touches={'en': 'your notes', 'ko': '메모'})
def _mkdir(call):
    MADE.add(call.args['name'])
    return Result(text=f'Made {call.args["name"]}.')

@NOTES.undo
def _undo(user, changes, direction):
    UNDONE.append((direction, [c['id'] for c in changes]))
    return {'done': len(changes), 'skipped': []}

# ---------- the server, and a fake model ----------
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

# (the server's own models choose by meaning: made-up vectors, by the words in a text)
async def _model(m): return 'fake-embed'
async def _vectors(user, given, model, secret, holder, session='', **k):
    def v(t):
        t = t.lower()
        return [1.0, 0.0, 0.0] if ('tidy' in t or 'notes' in t or '메모' in t) else [0.0, 1.0, 0.0] if 'poem' in t else [0.0, 0.0, 1.0]
    return model, [v(t) for t in given], 0
plugin._embed_model, plugin._embed = _model, _vectors
P.CONTRAST = ('contrast',)  # (the skill gate's anchors, as made-up vectors: away from the skill's)

DATA = Path(tempfile.mkdtemp(prefix='askcat-app-steps-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 32768\n')
app = create_app(C.load(str(DATA)), apps=[plugin.app, NOTES])
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.post('/api/core/admin/users', json={'username': 'ann', 'password': 'correct horse'}).raise_for_status()
ann = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50001)); ann.portal = c.portal
ann.post('/api/core/login', json={'username': 'ann', 'password': 'correct horse'}).raise_for_status()
core, db = plugin.app.core, plugin._db()
uid = db.one("select id from users where username = 'boss'")['id']
A = lambda m, path, **k: c.request(m, '/api/askcat' + path, **k)
def put(*bodies): A('POST', '/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in bodies]}).raise_for_status()
def till(what, yes, most=30):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.01)
    return got
at_ = [1000]
def chat(cid, **f): put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'ollama/m', 'at': 1, **f}); return cid
def ask(cid, calls, words='tidy my notes', mode='read', skills=None, then='done', script=None, **more):
    plugin._recent.clear(); at_[0] += 10; n, calls = at_[0], list(calls)
    SCRIPT['f'] = script or (lambda m: ('', [calls[k]]) if (k := sum(x['role'] == 'tool' for x in m)) < len(calls) else (then, []))
    if cid:
        put({'k': 'turn', 'chat': cid, 'turn': {'id': f'q{n}', 'role': 'user', 'content': words, 'at': n}})
    rid = 'run-' + secrets.token_hex(6)
    A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': words, 'id': f'q{n}'}], 'mode': mode, 'web': 'off', **({'skills': list(skills)} if skills is not None else {}),
                              **({'keep': {'chat': cid, 'turn': {'id': f'a{n}', 'at': n + 1}}} if cid else {'temp': True}), **more}).raise_for_status()
    return rid
def run_of(rid): return A('GET', f'/chat/{rid}').json()
def over(rid): till('its end', lambda: run_of(rid)['done'], 60); return run_of(rid)
def card(rid): till('a card', lambda: run_of(rid)['ask'] or run_of(rid)['done']); return run_of(rid)['ask']
def says(rid, say): A('POST', f'/chat/{rid}/answer', json={'card': card(rid)['id'], 'say': say}).raise_for_status()
def system(b): return b['messages'][0]['content']
def names(b): return [t['function']['name'] for t in b.get('tools') or []]
def tool_says(b, name):
    out, called = [], []
    for m in b['messages']:
        if m['role'] == 'assistant': called = [(x.get('function') or {}).get('name') for x in m.get('tool_calls') or []]
        elif m['role'] == 'tool':
            if (called.pop(0) if called else m.get('name')) == name: out.append(m['content'])
    return out
def LAST(): return [b for b in ASKED if any(m['role'] == 'tool' for m in b['messages']) or b.get('tools')][-1]
def record(cid): return plugin.trash_of(uid, cid)

# ---------- listed ----------
got = A('GET', '/skills').json()
ok("the app's skills listed beside the account's, as <app>:<name>, without their bodies; one with a script refused by corecat",
   got['skills'] == [] and got['apps'] == [{'name': 'notes:tidy-notes', 'app': 'notes', 'skill': 'tidy-notes', 'description': "Tidy the person's notes into collections, as one plan.", 'files': ['references/rules.md'], 'allowed_tools': ['notes_find', 'notes_tidy', 'ask_person']}], got)
ok('not editable: no route of the account\'s reads or writes them', A('GET', '/skills/one/notes:tidy-notes').status_code in (400, 404) and A('PUT', '/skills/one/notes:tidy-notes', json={'text': 'x'}).status_code in (400, 404))
ok('an admin keeping the app from the account: its skills gone too', (T.keep_apps(db, uid, []) or True) and A('GET', '/skills').json()['apps'] == [] and (T.keep_apps(db, uid, None) or True) and len(A('GET', '/skills').json()['apps']) == 1)
ok("ann's account lists them too (every account that may use the app)", [x['name'] for x in ann.get('/api/askcat/skills').json()['apps']] == ['notes:tidy-notes'])

# ---------- in a chat ----------
chat('c1')
ASKED.clear(); r = over(ask('c1', [('skill', {'name': 'notes:tidy-notes'}), ('skill', {'name': 'notes:tidy-notes', 'file': 'references/rules.md'}), ('skill', {'name': 'notes:tidy-notes', 'file': 'scripts/go.py'})]))
first = ASKED[0]
ok("told by name and description, on in a chat whose Skills menu has none of the account's on", '- notes:tidy-notes: Tidy the person\'s notes into collections, as one plan.' in system(first) and 'come with that app' in system(first), system(first)[-700:])
ok("the server's own model: the nearest skill picked has its instructions and files told before the chat, already loaded", 'First list them, then tidy' in system(first) and 'already loaded' in system(first) and '- references/rules.md' in system(first), system(first)[-700:])
ok('... and what they name given with it: ask_person too, though the question is not near what asks the person', 'ask_person' in names(first) and 'notes_tidy' in names(first), names(first))
sk_ = next(t for t in first['tools'] if t['function']['name'] == 'skill')['function']
ok('the skill tool names it', sk_['parameters']['properties']['name']['enum'] == ['notes:tidy-notes'] and 'notes:tidy-notes: Tidy' in sk_['description'])
loaded = tool_says(LAST(), 'skill')
ok('loaded by name all the same: said to be in the words before the chat already', 'is loaded already' in loaded[0] and 'First list them' not in loaded[0], loaded[0])
ok('a reference file, read through corecat', loaded[1] == '[notes:tidy-notes/references/rules.md]\n# Rules\nNever tidy a pinned note.', loaded[1])
ok('a file it has not: said, with those it has', 'not a file of the skill' in loaded[2] and 'references/rules.md' in loaded[2], loaded[2])
# (its allowed-tools (corecat 1.12.0 final's meta, a YAML list): inlined, the tools narrowed from the answer's start, never widened)
ok('inlined: its allowed-tools narrow the tools from the start (skill stays; change_skill, of the chat, gone)', sorted(names(first)) == ['ask_person', 'notes_find', 'notes_tidy', 'skill'], names(first))
ok('... and the words before the chat say so', 'allows only some tools for this answer' in system(first))
ASKED.clear(); over(ask('c1', [('change_skill', {'name': 'notes:tidy-notes', 'content': '---\nname: tidy-notes\ndescription: x\n---\nx'})], mode='all'))
ok('... a tool it leaves out, called: not run, whatever the mode, and nobody asked', 'Not available now: the skill notes:tidy-notes allows only these tools' in tool_says(LAST(), 'change_skill')[0], tool_says(LAST(), 'change_skill'))
inchat = S.InChat(core, uid, [], apps=S.app_skills(core, core.db.one('select * from users where id = ?', uid)))
ok('change_skill refuses an app\'s skill, and asks nobody', 'comes with the app notes' in inchat._to_change(None, {'name': 'notes:tidy-notes', 'content': '---\nname: tidy-notes\ndescription: x\n---\nx'}))
# (loaded with the skill tool, not inlined: narrowed from then on)
was_inline = P.SKILL_INLINE; P.SKILL_INLINE = 0
try:
    ASKED.clear(); over(ask('c1', [('skill', {'name': 'notes:tidy-notes'}), ('change_skill', {'name': 'x', 'content': 'x'}), ('notes_find', {'q': 'all'})], mode='all'))
finally:
    P.SKILL_INLINE = was_inline
rounds_ = [b for b in ASKED if b.get('tools')]
ok('loaded: before it, the chat\'s tools whole', 'change_skill' in names(rounds_[0]) and 'already loaded' not in system(rounds_[0]), names(rounds_[0]))
ok('... its load says what it allows', 'This skill allows only these tools for the rest of this answer: ask_person, notes_find, notes_tidy, skill.' in tool_says(LAST(), 'skill')[0], tool_says(LAST(), 'skill'))
ok('... after it, only those', sorted(names(rounds_[1])) == ['ask_person', 'notes_find', 'notes_tidy', 'skill'] and 'Not available now' in tool_says(LAST(), 'change_skill')[0], names(rounds_[1]))
ok('... and one it allows still runs', any('n1' in x for x in tool_says(LAST(), 'notes_find')), tool_says(LAST(), 'notes_find'))
# (a model's NaN in a tool's arguments: told it's not JSON, and the answer kept (corecat 1.12.0 keeps only strict JSON))
chat('cn')
ASKED.clear(); r = over(ask('cn', [('notes_find', {'q': float('nan')})], words='write a poem', mode='all'))
ok('NaN in the arguments: the tool not run, the model told, the answer kept', r['error'] is None and tool_says(LAST(), 'notes_find') == ['What was given with the tool could not be read. Give it as JSON.'] and record('cn')['turns'][-1]['content'] == 'done', (r['error'], tool_says(LAST(), 'notes_find')))
# (an app skill with no allowed-tools: no narrowing)
plain = S.InChat(core, uid, [], apps=[{'name': 'notes:plain', 'app': 'notes', 'skill': 'plain', 'description': 'd', 'body': 'b', 'files': []}])
plain.put_inline(plain.skills, 1000); plain.offer([])
ok('an app skill without allowed-tools narrows nothing, inlined or loaded', plain.allow is None and 'allows only' not in plain._load_app(plain.skills[0], None) and plain.allow is None)
ASKED.clear(); over(ask('c1', [], skills=['-notes:tidy-notes']))
ok('turned off in the chat: not told, no skill tool', 'notes:tidy-notes' not in system(ASKED[0]) and 'skill' not in names(ASKED[0]), names(ASKED[0]))
ASKED.clear(); over(ask('c1', [], skills=['*', '-notes:tidy-notes']))
ok("... with all the account's on too", 'notes:tidy-notes' not in system(ASKED[0]))
ASKED.clear(); over(ask(None, [('skill', {'name': 'notes:tidy-notes'})]))
ok('a temporary chat: used, and change_skill not there', 'notes:tidy-notes' in system(ASKED[0]) and 'change_skill' not in names(ASKED[0]) and 'loaded already' in tool_says(LAST(), 'skill')[0])
# (an answer that ends in words while the skill's tool that changes things wasn't called: told once to call it; not when it was)
nudges = lambda b: [m['content'] for m in b['messages'] if m['role'] == 'system' and 'no change was made yet' in str(m['content'])]
ASKED.clear(); over(ask(None, [('notes_find', {'q': 'all'})], then='I would tidy them into Reading.'))
ok('ended in words, the change not made: told once, naming it', len(nudges(LAST())) == 1 and 'call of notes_tidy' in nudges(LAST())[0] and len(ASKED) == 3, (nudges(LAST()), len(ASKED)))
ASKED.clear(); over(ask(None, [('notes_tidy', {'into': 'Reading'})], mode='all', then='Tidied.'))
ok('... made: nothing said', not nudges(LAST()) and len(ASKED) == 2, len(ASKED))
ASKED.clear(); over(ask(None, [], words='write a poem', then='A poem.'))
ok('... a question the skill was not picked for: nothing said', not nudges(ASKED[-1]) and len(ASKED) == 1, len(ASKED))
# (the server's own models: only those near the question told; the others still loaded if named)
ASKED.clear(); over(ask('c1', [], words='write a poem'))
ok('the server\'s own model, a question about something else: the app\'s skill not told', 'notes:tidy-notes' not in system(ASKED[0]) and 'skill' not in names(ASKED[0]), system(ASKED[0])[-400:])
ok('picked by meaning: near', [s['name'] for s in P.choose_skills([{'name': 'a'}, {'name': 'b'}, {'name': 'c'}], [0.9, 0.87, 0.6])] == ['a', 'b'] and P.choose_skills([{'name': 'a'}], [P.SKILL_LOW - 0.01]) == [])
import asyncio
async def _fails(model, texts): raise RuntimeError('no model')
async def _m(): return 'x'
ok('no embedding model: all of them told', asyncio.run(P.pick_skills([{'name': 'a', 'app': 'notes', 'description': 'd'}], ['hi'], _m, _fails))[1] == 'all')

# ---------- a step ----------
UNDONE.clear(); ASKED.clear()
rid = ask('c1', [('notes_tidy', {'into': 'Reading'})], mode='all')
r = over(rid)
st = r.get('steps') or []
ok('the step kept with the run: {app, id, label, labels, at}', len(st) == 1 and st[0]['app'] == 'notes' and st[0]['id'].startswith('s') and st[0]['label'] == 'Tidy 2 notes into Reading' and st[0]['labels'] == {'en': 'Tidy 2 notes into Reading', 'ko': '메모 2개를 Reading에 정리'}, r)
ok('the model told its id and notes_undo', f'notes_undo(step="{st[0]["id"]}")' in tool_says(LAST(), 'notes_tidy')[0], tool_says(LAST(), 'notes_tidy'))
kept = till('the answer kept', lambda: next((t for t in record('c1').get('turns') or [] if t.get('role') == 'assistant' and t.get('steps')), None))
ok('kept with the answer in the chat\'s record', kept['steps'] == st, kept)
sid = st[0]['id']
r = A('POST', f'/steps/notes/{sid}/undo', json={'chat': 'c1'})
ok('undone through askcat\'s route (core.steps)', r.status_code == 200 and r.json()['state'] == 'undone' and UNDONE == [('undo', ['n2', 'n1'])], (r.text, UNDONE))
r = A('POST', f'/steps/notes/{sid}/undo', json={'chat': 'c1'})
ok('twice: 409 already-undone', r.status_code == 409 and r.json()['detail'] == 'already-undone', r.text)
r = A('POST', f'/steps/notes/{sid}/redo', json={'chat': 'c1'})
ok('done again', r.status_code == 200 and r.json()['state'] == 'done' and UNDONE[-1] == ('redo', ['n1', 'n2']), r.text)
ok('redone twice: 409 already-done', A('POST', f'/steps/notes/{sid}/redo', json={'chat': 'c1'}).json()['detail'] == 'already-done')
plugin._stepped.clear()  # (as after the server started again: known by the chat's record alone)
ok('known by the chat\'s record (the server started again)', A('POST', f'/steps/notes/{sid}/undo', json={'chat': 'c1'}).status_code == 200)
ok('... not without the chat', A('POST', f'/steps/notes/{sid}/redo', json={}).status_code == 404)
ok("another account: 404, nothing done", ann.post(f'/api/askcat/steps/notes/{sid}/redo', json={'chat': 'c1'}).status_code == 404 and UNDONE[-1][0] == 'undo')
ok('a step id of nobody\'s answers: 404', A('POST', '/steps/notes/s0123456789abcdef0123/undo', json={'chat': 'c1'}).status_code == 404)
ok('not a step id, or another direction: 400', A('POST', '/steps/notes/x/undo', json={}).status_code == 400 and A('POST', f'/steps/notes/{sid}/again', json={}).status_code == 400)
# (a step made in another chat doesn't open this one's)
chat('c2'); ok('a chat that holds no such step: 404', A('POST', f'/steps/notes/{sid}/redo', json={'chat': 'c2'}).status_code == 404)

# ---------- <app>_undo: kept among the tools, asked first ----------
ASKED.clear(); over(ask('c1', [], words='write a poem'))
ok('a chat with a step of notes: notes_undo given, though the question is about something else', 'notes_undo' in names(ASKED[0]), names(ASKED[0]))
ok('... as the picker alone would give it too few: unit', [s_['full'] for s_ in T.undo_specs([{'app': 'notes', 'name': 'undo', 'full': 'notes_undo'}, {'app': 'notes', 'name': 'tidy', 'full': 'notes_tidy'}, {'app': 'x', 'name': 'undo', 'full': 'x_undo'}], ['notes'])] == ['notes_undo'])
ASKED.clear(); over(ask('c2', [], words='write a poem'))
ok('a chat with none: not given', 'notes_undo' not in names(ASKED[0]), names(ASKED[0]))
plugin._stepped[uid] = {}
UNDONE.clear()
rid = ask('c1', [('notes_undo', {'step': sid})], words='write a poem', mode='all')
over(rid)
ok('notes_undo as the mode says (all: by itself, no card): of one undone already, nothing done and said so', UNDONE == [] and 'undone already' in tool_says(LAST(), 'notes_undo')[0], tool_says(LAST(), 'notes_undo'))
A('POST', f'/steps/notes/{sid}/redo', json={'chat': 'c1'}).raise_for_status(); UNDONE.clear()
rid = ask('c1', [('notes_undo', {'step': sid})], words='write a poem', mode='read')
c_ = card(rid)
ok('notes_undo in the mode that asks: a card, "Undo: <label>"', c_ and c_.get('tool') == 'notes_undo' and 'Undo: Tidy 2 notes into Reading' in (c_.get('what') or c_.get('text') or ''), c_)
says(rid, 'once'); over(rid)
ok('... allowed once: undone', UNDONE == [('undo', ['n2', 'n1'])], UNDONE)
# (task 55, 17: a change made as one step says so on its card, in the page's language (corecat 1.12.0's Spec 'step'))
for lang_, line_ in (('en', 'It can be undone in one step afterwards.'), ('ko', '나중에 한 번에 되돌릴 수 있어요.')):
    rid = ask('c2', [('notes_tidy', {'into': 'Later'})], words='tidy my notes', mode='read', lang=lang_)
    c_ = card(rid)
    ok(f'the card says it can be undone at once ({lang_})', c_ and line_ in (c_.get('what') or ''), c_)
    says(rid, 'no'); over(rid)

# (task 55, a dev-server chat: a promise with no call ("잠시만 기다려봐."): told once to make the call; it's made, and its name never shown)
chat('c8'); rid = ask('c8', [], words='메모 찾아 줘', mode='all', lang='ko', script=lambda m: (('', [('notes_find', {'q': 'all'})]) if 'no tool was called' in str(m[-1].get('content')) or any('no tool was called' in str(x.get('content')) for x in m) else ('잠시만 기다려봐. notes_find로 찾을게.', [])) if not any(x['role'] == 'tool' for x in m) else ('찾았어요.', []))
r = over(rid)
ok('a promise with no call: the call made after one note, the tool\'s name kept out', any(x['role'] == 'tool' for x in ASKED[-1]['messages']) and 'notes_find' not in r['text'] and r['text'].rstrip().endswith('찾았어요.'), r['text'])
# ---------- task 55 (next-20-notes): the answer's language, askcat's words kept out, the apps' calls, a done-claim, earlier outcomes ----------
chat('c5')
ASKED.clear(); r = over(ask('c5', [('notes_find', {'q': 'all'})], words='시 한 편 써 줘', mode='all', then='notes_find로 찾았어요.\n2 results.\n태그를 추가했어요.', lang='ko'))
first = ASKED[0]; newest_ = [m for m in first['messages'] if m['role'] == 'user'][-1]['content']
after_ = ASKED[1]['messages'][-1]['content']  # (after a tool's result: the very last words, at the end of that result (task 57, next-25-chat-sense))
ok('the page\'s ko, to the server\'s own model: no line before the chat; the hint not before it chose a tool (its own words say it), and after a tool\'s result as the very last words (the result\'s end)',
   'Answer in Korean' not in system(first) and '[askcat: 답은 한국어로' not in newest_ and after_.rstrip().endswith(__import__('askcat_server.language', fromlist=['hint']).hint('ko')), (newest_[-200:], after_[-200:]))
ok("tools' names and counts kept out of the answer", 'notes_find' not in r['text'] and '2 results.' not in r['text'] and 'notes로 찾았어요' in r['text'], r['text'])
shape_ = plugin.args_shape({'q': 'all'})
ok('the app\'s call kept with the run, with its arguments\' shape (length, hash), never their text', r.get('calls') == [{'app': 'notes', 'tool': 'notes_find', 'kind': 'read', 'ok': True, 'n': 2, **shape_}]
   and shape_ == {'alen': len('{"q":"all"}'), 'ahash': __import__('hashlib').sha256(b'{"q":"all"}').hexdigest()[:12]} and plugin.args_shape({'b': 1, 'a': 'x'}) == plugin.args_shape({'a': 'x', 'b': 1}), r.get('calls'))
ok('a done-claim with no change made: unverified', r.get('unverified') is True, r)
k5 = till('kept', lambda: next((t for t in record('c5').get('turns') or [] if t.get('role') == 'assistant'), None))
ok('... both kept with the answer', k5.get('calls') == r['calls'] and k5.get('unverified') is True, k5)
from askcat_server import chatfile as CF, exporter as EX
rec5 = {**plugin.trash_of(uid, 'c5'), 'title': 'c5'}
said5 = json.dumps(EX.chat_of({k: v for k, v in rec5.items() if k != 'turns'} | {'turns': [{k: v for k, v in t.items() if k != 'files'} for t in rec5['turns']]}, None)) + EX.markdown(rec5, {}, 'ko') + CF.text(rec5, now=0)
ok('... never in an export or a chat\'s file', 'alen' not in said5 and 'ahash' not in said5 and shape_['ahash'] not in said5 and 'notes' in said5, said5[:300])
calls_tsx = (Path(__file__).parent.parent / 'apps/web/src/AppCalls.tsx').read_text()
ok('... nor shown by the page (AppCalls reads only app, tool, kind, ok, n, label)', 'const { app, tool, kind, ok, n, label } = c' in calls_tsx and 'alen' not in calls_tsx and 'ahash' not in calls_tsx
   and not any('alen' in x.read_text() or 'ahash' in x.read_text() for x in (Path(__file__).parent.parent / 'apps/web/src').rglob('*.ts*')))
ASKED.clear(); r = over(ask('c5', [('notes_tidy', {'into': 'Poems'})], words='시 한 편 써 줘', mode='all', then='정리했어요.', lang='ko'))
ok('... a change made: not unverified', not r.get('unverified') and r['calls'][0]['kind'] == 'change', r)
# (an earlier answer's steps told with it, from the chat's record)
kept1 = next(t for t in record('c1')['turns'] if t.get('role') == 'assistant' and t.get('steps'))
at_[0] += 10; SCRIPT['f'] = lambda m: ('Ok.', [])
ASKED.clear(); rid = 'run-' + secrets.token_hex(6)
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'web': 'off', 'mode': 'read', 'keep': {'chat': 'c1', 'turn': {'id': f'a{at_[0]}', 'at': at_[0]}},
                         'messages': [{'role': 'user', 'content': 'tidy my notes', 'id': 'qz'}, {'role': 'assistant', 'content': kept1['content'], 'id': kept1['id']},
                                      {'role': 'user', 'content': 'write a poem', 'id': f'q{at_[0]}'}]}).raise_for_status()
over(rid)
said_ = [m['content'] for m in ASKED[0]['messages'] if m['role'] == 'assistant']
ok("an earlier answer's step told with it: its id, undone or not, its undo", said_ and '[askcat, not the person, of this answer' in said_[0] and kept1['steps'][0]['id'] in said_[0] and 'notes_undo' in said_[0] and ('not undone' in said_[0] or 'since undone' in said_[0]), said_)

# ---------- s6 (branch next-25-steps): a change that failed, never offered again as it was; the steps' states; the record of the work ----------
chat('c9'); ASKED.clear()
rid = ask('c9', [('notes_move', {'to': 'Nowhere'})] * 3, words='move my notes', mode='read', then='It could not be done.', skills=['-notes:tidy-notes'])
c_ = card(rid); ok('a change: its card', c_ and c_['tool'] == 'notes_move', (c_, names(ASKED[0]), run_of(rid)['text'], [m.get('content') for m in ASKED[-1]['messages'] if m['role'] == 'tool']))
says(rid, 'once'); r = over(rid)
moves = tool_says(LAST(), 'notes_move')
ok('allowed, and it failed: the model told the error, and to tell the person', len(moves) == 3 and 'failed (not-found): There is nothing there' in moves[0] and 'Tell the person' in moves[0], moves)
ok('... the same call again: not run, no second card, the model told not to call it again', all('was not run again' in x and 'There is nothing there' in x for x in moves[1:]) and [x['said'] for x in r['said']] == ['once'], (moves, r['said']))
ok("... the card's entry says it failed, with the tool's error (the page shows it)", r['said'][0].get('failed') == 'There is nothing there. List the folder to see what there is.', r['said'])
ok('... one call of the app, failed', [(x['tool'], x['ok']) for x in r['calls']] == [('notes_move', False)], r['calls'])
k9 = till('kept', lambda: next((t for t in record('c9').get('turns') or [] if t.get('role') == 'assistant'), None))
ok('... kept with the answer', k9['said'][0].get('failed'), k9)
ok("... and told with that answer later (outcome_line)", 'but it failed, so nothing was done: There is nothing there' in plugin.outcome_line(k9), plugin.outcome_line(k9))
# (dbcat's case: the move refused until the folder is made in the same turn: called again once another change was made, it runs)
MADE.clear(); ASKED.clear()
r = over(ask('c9', [('notes_move', {'to': 'Made'}), ('notes_mkdir', {'name': 'Made'}), ('notes_move', {'to': 'Made'})], words='move my notes', mode='all', then='Moved.', skills=['-notes:tidy-notes']))
moves = tool_says(LAST(), 'notes_move')
ok('the same call after another change was made: run again, and done', len(moves) == 2 and 'failed (not-found)' in moves[0] and moves[1].startswith('Moved 2 notes into Made'), moves)
ok('... allowed for the chat (no card): its failure said all the same', [(x['tool'], x['said'], bool(x.get('failed'))) for x in r['said']] == [('notes_move', 'go', True)], r['said'])
# (wrong arguments: asked again once, as before; the very same ones again: not run)
from askcat_server import tools as TL
w = TL.failed('x failed (bad-args): no.', 'no.', wrong=True)
ok('a failure of bad arguments is still Wrong (asked again once) and Failed', isinstance(w, TL.Wrong) and isinstance(w, TL.Failed) and w.why == 'no.')
# (the steps' states, for the answer's Undo after a reload: only the account's own, of that chat)
r = A('POST', '/steps/states', json={'chat': 'c1', 'steps': [{'app': 'notes', 'id': sid}, {'app': 'notes', 'id': 's0123456789abcdef0123'}, {'app': 'x', 'id': 'bad'}]})
ok('the states of a chat\'s steps: as core.steps has them; one not of it left out', r.status_code == 200 and r.json()['states'] == {sid: core.steps.get(core.db.one('select * from users where id = ?', uid), 'notes', sid)['state']}, r.text)
was_ = r.json()['states'][sid]
A('POST', f"/steps/notes/{sid}/{'redo' if was_ == 'undone' else 'undo'}", json={'chat': 'c1'}).raise_for_status()
ok('... and after an undo or redo, its new state', A('POST', '/steps/states', json={'chat': 'c1', 'steps': [{'app': 'notes', 'id': sid}]}).json()['states'][sid] == ('done' if was_ == 'undone' else 'undone'))
ok("... another account's: none", ann.post('/api/askcat/steps/states', json={'chat': 'c1', 'steps': [{'app': 'notes', 'id': sid}]}).json()['states'] == {})
ok('... not a list: 400', A('POST', '/steps/states', json={'chat': 'c1', 'steps': 'x'}).status_code == 400)
# (a report of the work: the record of what was done, from askcat's own, given with the question)
ASKED.clear(); over(ask('c1', [], words='지금까지 한 일을 보고서로 정리해 줘'))
ok("a report asked for: askcat's record of the work given, each step with its state", "askcat's record of what was done in this chat" in system(ASKED[0]) and 'Tidy 2 notes into Reading' in system(ASKED[0]) and ('since undone' in system(ASKED[0]) or 'not undone' in system(ASKED[0])), system(ASKED[0])[-900:])
ASKED.clear(); over(ask('c9', [], words='write a report of what you did'))
ok('... with what failed, and how many changes each tool made and failed', 'but it failed, so nothing was done' in system(ASKED[0]) and 'notes_move 1 done, 1 failed' in system(ASKED[0]), system(ASKED[0])[-900:])
ASKED.clear(); over(ask('c1', [], words='write a poem'))
ok('... not for another question', "askcat's record of what was done" not in system(ASKED[0]))
ok('the record: nothing done, nothing said', plugin.work_record([{'role': 'assistant', 'content': 'hi'}]) == '')
# (a turn cut before its end (the server stopping) with a step made in it: kept, for its Undo)
chat('c10'); UNDONE.clear()
rid = ask('c10', [('notes_tidy', {'into': 'Cut'}), ('notes_move', {'to': 'Nowhere'})], words='tidy my notes', mode='read', skills=['-notes:tidy-notes'])
says(rid, 'once'); card(rid)
till('the step told to the run', lambda: run_of(rid).get('steps'))
run_ = plugin._runs[(uid, rid)]; run_['task'].get_loop().call_soon_threadsafe(run_['task'].cancel)
till('cut', lambda: run_of(rid)['done'])
k10 = till('kept, though cut', lambda: next((t for t in record('c10').get('turns') or [] if t.get('role') == 'assistant'), None))
ok('a turn cut with no words, a step made in it: kept with its step', k10.get('lost') and [x['label'] for x in k10.get('steps') or []] == ['Tidy 2 notes into Cut'], k10)
# (where an attached file is, and its id: in the line the model is given of it)
from corecat.storage.store import Who
from askcat_server import attach as AT
me_ = core.db.one('select * from users where id = ?', uid); who_ = Who(me_, 'askcat')
f_ = core.store.mkdir(who_, None, 'Papers')
ok('an attached file\'s place: where dbcat shows it, and its id', AT.place_of(core.store, who_, dict(core.store.node(f_['id']))) == f' (in dbcat: "askcat’s files/Papers", id {f_["id"]})', AT.place_of(core.store, who_, dict(core.store.node(f_['id']))))
ok("... another account's: nothing said", AT.place_of(core.store, Who(core.db.one("select * from users where username = 'ann'"), 'askcat'), dict(core.store.node(f_['id']))) == '')
d_ = AT.Docs(); ok('... in the line of a document attached', '(in dbcat: "My files/a.pdf", id n1)' in d_.add('a.pdf', ['text'], True, 1, '', ' (in dbcat: "My files/a.pdf", id n1)'))
# (emoji in a PDF: in the emoji font (each emoji one character of its own there: test_make_file); a letter no font has as its name, never dropped unseen)
from askcat_server import glyphs as G, makefile as MF
ok('a letter no font has, as its name; emoji in the emoji font; Korean, Latin and arrows as they are', G.shown('📚 Reading list ✓ 한국어 → café 👍🏽') == f"{G._emoji().seqs[(0x1F4DA,)]} Reading list [check mark] 한국어 → café {G._emoji().seqs[(0x1F44D, 0x1F3FD)]}", G.shown('📚 Reading list ✓ 한국어 → café 👍🏽'))
ok('... a PDF with one made', MF.pdf('# 📚 Papers\n\nLoRA ✓').startswith(b'%PDF'))

# ---------- a question from the app's own page (AskBox): its skills there, its steps in the state AskBox reads ----------
UNDONE.clear(); ASKED.clear()
SCRIPT['f'] = lambda m: ('', [('notes_tidy', {'into': 'Later'})]) if not any(x['role'] == 'tool' for x in m) else ('done', [])
r = c.get('/api/notes/_ask').json()
if r.get('ready'):
    rid = c.post('/api/notes/_ask', json={'prompt': 'tidy my notes', 'keep': False}).json()['run']
    till('a card', lambda: (s_ := c.get(f'/api/notes/_ask/{rid}').json()).get('card') or s_.get('done'))
    s_ = c.get(f'/api/notes/_ask/{rid}').json()
    ok("AskBox: the app's skill told there too", 'notes:tidy-notes' in system(ASKED[0]), system(ASKED[0])[-300:])
    if s_.get('card'):
        c.post(f'/api/notes/_ask/{rid}/approve', json={'card': s_['card']['id'], 'say': 'once'}).raise_for_status()
    till('its end', lambda: c.get(f'/api/notes/_ask/{rid}').json().get('done'))
    s_ = c.get(f'/api/notes/_ask/{rid}').json()
    ok('AskBox: the step in the run state it reads (`steps`)', [x['label'] for x in s_.get('steps') or []] == ['Tidy 2 notes into Later'], s_)
    # (next-49: going back to before that question (corecat 1.13.0's /rewind): its step listed, undone, the question gone; restored, the step done again by the window)
    rw_ = f"/api/notes/_ask/chats/{s_['chat']}/rewind"
    v_ = c.get(f'{rw_}?turn=0').json()
    ok('/rewind: the step listed, undoable', v_.get('removed') == 1 and [(x['id'], x['undoable']) for x in v_.get('steps') or []] == [(s_['steps'][0]['id'], True)], v_)
    g_ = c.post(rw_, json={'turn': s_['turn'], 'undo': [s_['steps'][0]['id']]}).json()
    ok('... gone back: the step undone (the app told), the question gone', g_.get('undone') == [s_['steps'][0]['id']] and UNDONE[-1][0] == 'undo' and c.get(f"/api/notes/_ask/chats/{s_['chat']}").json() == [], (g_, UNDONE))
    ok('... restored: the question back (the step left to the window to redo)', c.post(f'{rw_}/restore', json={'restore': g_['restore']}).json() == {} and len(c.get(f"/api/notes/_ask/chats/{s_['chat']}").json()) == 1
       and c.post(f"/api/notes/_steps/{s_['steps'][0]['id']}/redo").json()['state'] == 'done')
    ok("... undone through corecat's own route for the box", c.post(f"/api/notes/_steps/{s_['steps'][0]['id']}/undo").json()['state'] == 'undone')
    # (task 55, 37: ask_person only to a box that says it draws questions (corecat 1.12.0's `can`))
    SCRIPT['f'] = lambda m: ('Ok.', [])
    async def _fits(*a): return True
    fits_, plugin._question_fits = plugin._question_fits, _fits
    for can_, want_ in (([], False), (['view', 'question'], True)):
        ASKED.clear(); rid = c.post('/api/notes/_ask', json={'prompt': 'write a poem', 'keep': False, 'can': can_}).json()['run']
        till('its end', lambda: c.get(f'/api/notes/_ask/{rid}').json().get('done'))
        ok(f"a box that can draw {can_ or 'nothing'}: ask_person {'given' if want_ else 'not given'}", ('ask_person' in names(ASKED[0])) == want_, names(ASKED[0]))
    plugin._question_fits = fits_
else:
    print('(no ask model: AskBox part not run)', r)
from types import SimpleNamespace as _NS
ok('task 57: a tool\'s name for people: its own label first (corecat 1.12.1); else the first Korean words its description ends with in brackets; else none',
   T.label_of(_NS(label={'en': 'Highlight', 'ko': '형광펜'}, what='x')) == {'en': 'Highlight', 'ko': '형광펜'}
   and T.label_of(_NS(what='Mark passages in a PDF (형광펜, 밑줄, 메모).')) == {'ko': '형광펜'}
   and T.label_of(_NS(what='Find items (by title, author).')) == {} and T.label_of(_NS(what='')) == {})
# ---------- next-49: a light change (corecat's kind 'light', here its `light` flag): done at once in the person's own page, one Undo ----------
chat('cL'); UNDONE.clear(); ASKED.clear()
r = over(ask('cL', [('notes_tag', {'into': 'Light'})], mode='read', then='Tidied.', skills=['-notes:tidy-notes']))
ok('light alone: no card, done, shown as applied with the answer\'s one step', not r['said'] and r['text'] == 'Tidied.' and r['applied']['count'] == 1 and r['applied']['line'] == 'Made 1 change.'
   and [x['app'] for x in r['applied']['steps']] == ['notes'] and r['steps'] and r['applied']['steps'][0]['id'] == r['steps'][0]['id'] and 'undo it in one step' in next(t['function']['description'] for t in ASKED[0]['tools'] if t['function']['name'] == 'notes_tag'), r)
ok('... its items: label, labels (next-49: the window shows them in its own language), kind, summary, count', r['applied']['items'] == [{'label': 'notes_tag', 'labels': {'en': 'notes_tag'}, 'kind': 'change', 'summary': 'notes_tag(into: "Light")', 'count': 1}], r['applied'])
ok('... and undone in one step', A('POST', f"/steps/notes/{r['applied']['steps'][0]['id']}/undo", json={'chat': 'cL'}).status_code == 200 and UNDONE == [('undo', ['n2', 'n1'])], UNDONE)
rid = ask('cL', [('notes_tag', {'into': 'Light'}), ('notes_mkdir', {'name': 'Box'})], mode='read', then='Both.', skills=['-notes:tidy-notes']); c_ = card(rid)
ok('light and another change: a card for the other only', c_ and c_['tool'] == 'notes_mkdir', (c_, run_of(rid)))
says(rid, 'once'); r = over(rid); ok('... both done, the light one applied', r['applied']['count'] == 1 and 'Box' in MADE and r['text'] == 'Both.', r)
ok('the setting: on by default; off with a browser\'s word', A('GET', '/server').json()['light'] is True and A('PUT', '/light', json={'on': False}).json() == {'on': False} and A('GET', '/server').json()['light'] is False and A('PUT', '/light', json={}).status_code == 400)
rid = ask('cL', [('notes_tag', {'into': 'Off'})], mode='read', skills=['-notes:tidy-notes']); c_ = card(rid)
ok('... off: a card, as any change', c_ and c_['tool'] == 'notes_tag', c_); says(rid, 'no'); over(rid)
A('PUT', '/light', json={'on': True}).raise_for_status()
rid = ask('cL', [('notes_tag', {'into': 'Shared'})], mode='read', skills=['-notes:tidy-notes']); c_ = card(rid)
ok("a light tool whose asks() says ask for this call (corecat's core.tools.light False): a card, as any change", c_ and c_['tool'] == 'notes_tag', c_); says(rid, 'no'); over(rid)
UNDONE.clear(); rid = ask('cL', [('notes_tag', {'into': 'Stopped'}), ('notes_mkdir', {'name': 'Never'})], mode='read', skills=['-notes:tidy-notes']); c_ = card(rid)
A('POST', f'/chat/{rid}/stop').raise_for_status(); r = over(rid)
ok('stopped while a card waits: the light change stays done, its step saved and undone', r['applied']['count'] == 1 and 'Never' not in MADE
   and A('POST', f"/steps/notes/{r['applied']['steps'][0]['id']}/undo", json={'chat': 'cL'}).status_code == 200 and UNDONE == [('undo', ['n2', 'n1'])], (r, UNDONE))
tok_ = A('POST', '/tokens', json={'name': 'agent', 'scopes': ['read', 'change']}).json()['token']
at_[0] += 10; rid = 'run-' + secrets.token_hex(6); SCRIPT['f'] = lambda m: ('', [('notes_tag', {'into': 'Agent'})]) if not any(x['role'] == 'tool' for x in m) else ('Ok.', [])
c.post('/api/askcat/chat', headers={'Authorization': f'Bearer {tok_}'}, json={'model': 'ollama/m', 'run': rid, 'web': 'off', 'mode': 'read', 'skills': ['-notes:tidy-notes'], 'keep': {'chat': 'cL', 'turn': {'id': f'a{at_[0]}', 'at': at_[0]}},
       'messages': [{'role': 'user', 'content': 'tidy my notes', 'id': f'q{at_[0]}'}]}).raise_for_status()
c_ = card(rid); ok("an agent's token: a light change is a card, as any change", c_ and c_['tool'] == 'notes_tag', c_); says(rid, 'no'); over(rid)

c.__exit__(None, None, None)
shutil.rmtree(HERE, ignore_errors=True)
print(f'ok: {N[0]} checks')
