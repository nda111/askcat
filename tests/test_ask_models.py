"""The models an app's command window may pick (corecat 1.13's model chip): askcat's ask provider's `models(user, app)` (ask.py, plugin.ask_models), the
model picked coming to start() as `asking.model`, and which model answered in the run's state.
- Listed: only what can answer for this person now, by the chat page's own rules (/v1/models, _listed): the server's sources that answer, with the admin's
  pick of each; groups with what all their members have and allow; not an embedding model, not a picture model, not one too big for this server
  (library.fit, as Server settings' model search); the default first; 50 at most.
- Picked: used if listed; else the default, with no error; never a model the person couldn't pick in the chat page.
The server's Ollamas are made-up ones on real ports, 8765 and up (fake_ollama.py); the person's own provider is a fake in this process. No model, no GPU,
no real key. The provider's methods are called directly (corecat 1.13.0-dev.5 has no route for the list yet).
Run: uv run python tests/test_ask_models.py"""
import _folder  # (first)
import json, os, secrets, tempfile, time, types
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
from fake_ollama import Fake
GB = 1024 ** 3
A = Fake('alpha', ('gemma4:e4b', 'qwen2.5:3b', 'qwen3.5:0.8b', 'nomic-embed-text', 'huge:70b'),
         sizes={'gemma4:e4b': 9 * GB, 'qwen2.5:3b': 2 * GB, 'qwen3.5:0.8b': GB, 'nomic-embed-text': GB // 4, 'huge:70b': 40 * GB},
         caps={'nomic-embed-text': ['embedding'], 'qwen3.5:0.8b': ['completion', 'tools', 'thinking']})
B = Fake('beta', ('gemma4:e4b', 'qwen3.5:0.8b'))
GONE = Fake('gone', ('lost:1b',))
MANY = Fake('many', tuple(f'm{i:02d}:1b' for i in range(60)))
os.environ['ASKCAT_OLLAMA_URL'] = A.url
os.environ['ASKCAT_IMAGE_URL'] = ''
os.environ['ASKCAT_SEARCH_URL'] = ''
import httpx
from fastapi.testclient import TestClient
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import ask as askm, library, net

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1
def till(what, yes, most=30):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.02)
    return got

# (the person's own provider: an OpenAI-compatible service made up here)
def public(request):
    if request.url.path.endswith('/models'):
        return httpx.Response(200, json={'data': [{'id': 'own-1'}]})
    if request.url.path.endswith('/chat/completions'):  # (next-49: it answers, streamed, saying who asked)
        req_ = json.loads(request.content); OWN_ASKED.append(req_['model']); OWN_REQ.append(req_)
        ch = lambda d, f=None: 'data: ' + json.dumps({'id': 'own', 'object': 'chat.completion.chunk', 'model': 'own-1', 'choices': [{'index': 0, 'delta': d, 'finish_reason': f}]}) + '\n\n'
        # (next-49: given the asking page's view tool, it calls it once, then answers; what the tool said is kept for the checks)
        if any(t_['function']['name'] == 'page_go_to' for t_ in req_.get('tools') or []):
            told_ = [m_ for m_ in req_['messages'] if m_.get('role') == 'tool']
            if not told_:
                return httpx.Response(200, text=ch({'role': 'assistant', 'tool_calls': [{'index': 0, 'id': 'pc1', 'type': 'function', 'function': {'name': 'page_go_to', 'arguments': '{"page": 3}'}}]}) + ch({}, 'tool_calls') + 'data: [DONE]\n\n', headers={'content-type': 'text/event-stream'})
            PAGE_TOLD.append(told_[-1]['content'] if isinstance(told_[-1]['content'], str) else json.dumps(told_[-1]['content']))
        return httpx.Response(200, text=ch({'role': 'assistant', 'content': 'I am mine.'}) + ch({}, 'stop') + 'data: [DONE]\n\n', headers={'content-type': 'text/event-stream'})
    return httpx.Response(404)
OWN_ASKED, PAGE_TOLD, OWN_REQ = [], [], []
net.public_transport = httpx.MockTransport(public)
net.local_transport = None  # (the server's own: real ports)
# (this server: 16 GB of memory, an 8 GB GPU. huge:70b (40 GB) fits neither; gemma4:e4b (9 GB) runs in memory)
library.memory = lambda: {'ram': 16 * GB, 'vram': 8 * GB}
plugin._mem_seen[:] = [0.0, None]

DATA = Path(tempfile.mkdtemp(prefix='askcat-ask-models-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 8192\n')
app = create_app(C.load(str(DATA)))
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
db = plugin._db()
uid = db.one("select id from users where username = 'boss'")['id']
user = dict(db.one('select * from users where id = ?', uid))
S1 = {'X-Askcat-Secret': secrets.token_urlsafe(32)}
G = '/api/askcat'
c.patch(f'{G}/admin', json={'rpm': 0, 'default_model': 'ollama/gemma4:e4b'}).raise_for_status()

def source(name, f, **patch):
    sid = c.post(f'{G}/admin/sources', json={'name': name, 'base': f.url}).json()['id']
    c.patch(f'{G}/admin/sources/{sid}', json={'kind': 'ollama', **patch}).raise_for_status()
    return sid
source('pc2', B, models=['gemma4:e4b'])         # (the admin allows only gemma4:e4b of pc2's)
source('pc3', GONE); GONE.stop()                 # (can't be reached)
source('quiet', B, models=[])                    # (turned off: the admin allows none of its models)
many_id = source('many', MANY)
c.post(f'{G}/admin/groups', json={'name': 'both', 'members': ['ollama', 'pc2']}).raise_for_status()
ok('the own provider, with its key in this browser', c.post(f'{G}/providers', json={'name': 'mine', 'kind': 'openai', 'base': 'https://own.example/v1', 'key': 'fake-' + secrets.token_hex(4)}, headers=S1).status_code == 200)

asks = askm.Asks(plugin)
def listed(): return c.portal.call(asks.models, user, 'notes')

# ---------- the list ----------
got = listed(); ids = [m['id'] for m in got['models']]
ok('the shape', set(got) == {'models', 'default', 'others'} and all(set(m) - {'effort', 'locked', 'reason', 'open'} == {'id', 'name', 'provider', 'default', 'external', 'group'} for m in got['models']), got)
ok("the server's own: not outside it, group 'server'", all(not m['external'] and m['group'] == 'server' for m in got['models'] if not m['id'].startswith('mine/')), got['models'][:3])
ok("next-49: `others`: the companies not connected, each to connect in askcat's Settings (a key's; ChatGPT's sign-in)", {(o['provider'], o['how'], o['connect']) for o in got['others']} >= {('xai', 'key', 'settings/providers/xai'), ('anthropic', 'key', 'settings/providers/anthropic'), ('chatgpt', 'signin', 'settings/providers/chatgpt')}
   and next(o for o in got['others'] if o['provider'] == 'xai')['name'] == 'xAI' and len(got['others']) <= 20, got['others'])
ok('at most 50 (many has 60)', len(ids) == plugin.ASK_MODELS_MOST == 50, len(ids))
ok('the default first, and said', got['default'] == 'ollama/gemma4:e4b' == ids[0] and got['models'][0]['default'] and not any(m['default'] for m in got['models'][1:]), got['models'][:3])
c.patch(f'{G}/admin/sources/{many_id}', json={'models': ['m00:1b', 'm01:1b']}).raise_for_status()
got = listed(); ids = [m['id'] for m in got['models']]
ok("the server's own that answer, and fit", {'ollama/gemma4:e4b', 'ollama/qwen2.5:3b', 'ollama/qwen3.5:0.8b', 'pc2/gemma4:e4b', 'many/m00:1b', 'many/m01:1b'} <= set(ids), ids)
ok('not an embedding model', 'ollama/nomic-embed-text' not in ids, ids)
ok('not one too big for this server', 'ollama/huge:70b' not in ids, ids)
ok('not one the admin didn\'t allow', 'pc2/qwen3.5:0.8b' not in ids and 'many/m02:1b' not in ids, ids)
ok('not one of a source turned off', not any(i.startswith('quiet/') for i in ids), ids)
ok('not one of a source that can\'t be reached', not any(i.startswith('pc3/') for i in ids), ids)
ok('a group: what all its members have and allow (qwen3.5:0.8b is on both, but pc2 doesn\'t allow it)', 'both/gemma4:e4b' in ids and 'both/qwen3.5:0.8b' not in ids and 'both/qwen2.5:3b' not in ids, ids)
mine_ = [(m['id'], m['provider'], m['group'], m['external'], m.get('locked'), m['default']) for m in got['models'] if m['id'].startswith('mine/')]
ok("next-49: the person's own provider before a browser opened its key (none held): listed locked, under its name, outside the server, with why; never the default", mine_ == [('mine/mine', 'mine', 'cloud', True, True, False)]
   and next(m for m in got['models'] if m['id'] == 'mine/mine')['reason'] == 'Open askcat once in the browser where you added your mine key to use it here', got['models'][-2:])
ok('names short, providers by the source', all(len(m['name']) <= 80 and len(m['provider']) <= 80 for m in got['models']) and next(m for m in got['models'] if m['id'] == 'pc2/gemma4:e4b')['provider'] == 'This server’s, on pc2' and next(m for m in got['models'] if m['id'] == 'ollama/gemma4:e4b')['provider'] == 'This server’s', got['models'])
ok('only these', len(ids) == 8, ids)
own_ = c.portal.call(asks.models, user, 'askcat')
ok("askcat's own command window: the same list", own_ == got, (own_, got))

# ---------- next-49: the account's own ChatGPT plan (a made-up sign-in; its models and answers faked here, nothing sent) ----------
from askcat_server import chatgpt as cg
K_ = secrets.token_hex(32)
now_ = time.time()
db.run("insert into askcat_chatgpt (user_id, box, state, made_at, changed_at) values (?, ?, '', ?, ?)", uid, cg._lock_box(uid, K_, {'access': 'fake', 'refresh': 'fake', 'until': now_ + 3600}), now_, now_)
async def _plan_models(self): return [{'id': 'gpt-fake', 'name': 'GPT Fake', 'input': ['text'], 'output': ['text'], 'plan': True}]
async def _plan_stream(self, req):
    from askcat_server.providers.base import chunk as ch_, new_id as id_
    PLAN_ASKED.append((self.uid, req['model'])); i_ = id_()
    yield ch_(i_, req['model'], {'role': 'assistant', 'content': 'I am the plan.'}); yield ch_(i_, req['model'], {}, 'stop')
PLAN_ASKED = []
cg.ChatGPTPlan.models, cg.ChatGPTPlan.stream = _plan_models, _plan_stream
lk_ = [m for m in c.portal.call(asks.models, user, 'notes', 'ko')['models'] if m['id'].startswith('chatgpt-plan/')]
ok('the plan before a browser of the account has opened it (the server started since): listed locked, with why and where to open askcat, never the default', [(m['id'], m['provider'], m['external'], m.get('locked'), m.get('reason'), m['default']) for m in lk_] == [('chatgpt-plan/chatgpt', 'ChatGPT 계정', True, True, 'ChatGPT를 연결한 브라우저에서 askcat을 한 번 열면 쓸 수 있어요', False)]
   and lk_[0]['open'].startswith('https://') and listed()['default'] == 'ollama/gemma4:e4b', lk_)
cg.keep_key(db, uid, S1['X-Askcat-Secret'], plugin.keys.holder_of(S1['X-Askcat-Secret']), K_)
v1_ = {m['id']: m for m in c.get(f'{G}/v1/models', headers=S1).json()['data']}
ok("the chat page: the plan and the own provider marked as outside the server, with their provider's name; the server's own not", v1_['chatgpt-plan/gpt-fake'].get('external') is True and v1_['chatgpt-plan/gpt-fake'].get('provider') == 'ChatGPT'
   and v1_['mine/own-1'].get('external') is True and v1_['mine/own-1'].get('provider') == 'mine' and 'external' not in v1_['ollama/gemma4:e4b'], v1_.get('chatgpt-plan/gpt-fake'))
got_p = listed(); pl_ = [m for m in got_p['models'] if m['id'].startswith('chatgpt-plan/')]
ok('the plan: in the windows once a browser of the account opened it, unlocked, under its own heading, outside the server, group cloud', [(m['id'], m['provider'], m['external'], m['group'], m.get('locked')) for m in pl_] == [('chatgpt-plan/gpt-fake', 'ChatGPT', True, 'cloud', None)]
   and any(m['provider'] == 'ChatGPT 계정' for m in c.portal.call(asks.models, user, 'notes', 'ko')['models']), got_p['models'])
ok("next-49: the own provider too, once a browser of the account opened its key (the chat page's /v1/models): unlocked, group cloud, by its name; ChatGPT no longer in `others`",
   [(m['id'], m['provider'], m['group'], m['external'], m.get('locked')) for m in got_p['models'] if m['id'].startswith('mine/')] == [('mine/own-1', 'mine', 'cloud', True, None)]
   and not any(o['provider'] == 'chatgpt' for o in got_p['others']), got_p['models'])
heads_ = [m['provider'] for m in got_p['models']]
ok('each heading one run of the list (corecat heads each run of one provider)', len([h for k_, h in enumerate(heads_) if k_ == 0 or heads_[k_ - 1] != h]) == len(set(heads_)), heads_)
ok("another account: never this one's plan", cg.for_windows(db, uid + 999) is None)

# (the chat page's menu agrees: /v1/models less what it leaves out (embedding, too_big), with the own provider's too where this browser has its key)
v1 = c.get(f'{G}/v1/models', headers=S1).json()['data']
menu = {m['id'] for m in v1 if not m.get('embedding') and not m.get('too_big') and not m.get('image')}
ok('the chat page marks the one too big, and lists the same of the server\'s own', next(m for m in v1 if m['id'] == 'ollama/huge:70b').get('too_big') and menu - {'mine/own-1', 'chatgpt-plan/gpt-fake'} == set(ids) - {'mine/mine'}, sorted(menu ^ set(ids)))
ok('a too-big model is never the default', plugin._default_model([{'name': 'x', 'models': [{'id': 'big', 'too_big': True}, {'id': 'small'}]}]) == 'x/small')

# ---------- the default: the account's model for questions from the apps, if listed ----------
c.put(f'{G}/suits', json={'kind': 'ask', 'model': 'ollama/qwen2.5:3b'}, headers=S1).raise_for_status()
got = listed(); ok('the account\'s own choice for questions', got['default'] == 'ollama/qwen2.5:3b' == got['models'][0]['id'], got['models'][:2])
c.put(f'{G}/suits', json={'kind': 'ask', 'model': 'mine/own-1'}, headers=S1).raise_for_status()
got = listed(); ok('next-49: the own provider, its key held for the windows: that one', got['default'] == 'mine/own-1', got['default'])
c.put(f'{G}/suits', json={'kind': 'ask', 'model': 'off'}, headers=S1).raise_for_status()
ok('questions from the apps turned off: nothing to pick', listed() == {'models': [], 'default': None, 'others': []})
c.put(f'{G}/suits', json={'kind': 'ask', 'model': 'auto'}, headers=S1).raise_for_status()
try:
    c.portal.call(asks.models, {**user, 'session_kind': 'token', 'session_apps': '["askcat"]'}, 'askcat'); ok("a program's token at askcat's own: refused", False)
except Exception as e:
    ok("a program's token at askcat's own: refused", getattr(e, 'status_code', None) == 404, e)

# ---------- picking: the model asked with ----------
class Lent:
    def close(self): pass
def asking(prompt, model=...):
    a = types.SimpleNamespace(user=user, app='notes', prompt=prompt, context=[], chat=None, keep=False, lang='en', lent=Lent(), can=('view', 'question'), tell=lambda *a, **k: None)
    if model is not ...:
        a.model = model
    return a
def run(prompt, model=...):
    before = {f.name: len(f.bodies) for f in (A, B)}
    r = c.portal.call(asks.start, asking(prompt, model))
    first = c.portal.call(asks.state, user, 'notes', r['run'])
    s = till('its answer', lambda: (x := c.portal.call(asks.state, user, 'notes', r['run']))['done'] and x)
    to = [(f.name, b['model']) for f in (A, B) for b in f.bodies[before[f.name]:]]
    return first, s, to

first, s, to = run('Which model are you? (none picked)')
ok('none picked: the default answers', to == [('alpha', 'gemma4:e4b')] and s['text'] == 'I am alpha.' and not s['error'], (to, s.get('text'), s.get('error')))
ok('the state says which, from its first look', first['model'] == s['model'] == {'id': 'ollama/gemma4:e4b', 'name': 'gemma4:e4b'}, (first.get('model'), s.get('model')))
first, s, to = run('Which model are you? (qwen2.5:3b)', 'ollama/qwen2.5:3b')
ok('a listed one picked: it answers', to == [('alpha', 'qwen2.5:3b')] and s['model'] == {'id': 'ollama/qwen2.5:3b', 'name': 'qwen2.5:3b'} and not s['error'], (to, s.get('model')))
first, s, to = run('Which model are you? (pc2)', 'pc2/gemma4:e4b')
ok("another source's: it answers", to == [('beta', 'gemma4:e4b')] and s['text'] == 'I am beta.' and s['model']['id'] == 'pc2/gemma4:e4b', (to, s.get('model')))
for bad in ('ollama/no-such:1b', 'ollama/huge:70b', 'ollama/nomic-embed-text', 'pc2/qwen3.5:0.8b', 'quiet/gemma4:e4b', 'pictures/local', '', 'x' * 500, None, 42):
    first, s, to = run(f'Which model are you? ({bad!r})', bad)
    ok(f'{str(bad)[:40]!r}: not one to pick, so the default answers, with no error', to == [('alpha', 'gemma4:e4b')] and s['model']['id'] == 'ollama/gemma4:e4b' and not s['error'], (to, s.get('model'), s.get('error')))
first, s, to = run('Which model are you? (the plan)', 'chatgpt-plan/gpt-fake')
ok('the plan picked in a window: it answers, for this account', s['text'] == 'I am the plan.' and s['model']['id'] == 'chatgpt-plan/gpt-fake' and PLAN_ASKED[-1:] == [(uid, 'gpt-fake')] and not s['error'], (s.get('text'), s.get('model'), s.get('error')))
first, s, to = run('Which model are you? (mine)', 'mine/own-1')
ok("next-49: the own provider picked in a window: it answers with the key a browser of the account opened", s['text'] == 'I am mine.' and s['model']['id'] == 'mine/own-1' and OWN_ASKED[-1:] == ['own-1'] and not s['error'], (s.get('text'), s.get('model'), s.get('error')))
plugin._held.clear()  # (as after the server starts again: no key held for the windows)
try:
    c.portal.call(asks.start, asking('Which model are you? (mine, locked)', 'mine/own-1')); ok('the own provider locked, picked: refused', False)
except Exception as e:
    ok('the own provider locked, picked: refused with what to do, no other model instead', getattr(e, 'status_code', None) == 409 and 'added your mine key' in str(getattr(e, 'detail', '')), e)
plugin._known.pop((uid, 'mine'), None)
ok("after a restart: the own provider's models by name, kept from the last list (ids and names only), locked", [(m['id'], m.get('locked')) for m in listed()['models'] if m['id'].startswith('mine/')] == [('mine/own-1', True)]
   and db.one('select models from askcat_kept_models')['models'] == '[{"id": "own-1", "name": "own-1"}]')
c.get(f'{G}/v1/models', headers=S1).raise_for_status()  # (opened again by the browser)
cg._windows.pop(uid, None)
try:
    c.portal.call(asks.start, asking('Which model are you? (the plan, locked)', 'chatgpt-plan/gpt-fake')); ok('the plan locked, picked: refused', False)
except Exception as e:
    ok('the plan locked, picked: refused with what to do, no other model instead', getattr(e, 'status_code', None) == 409 and 'Open askcat once' in str(getattr(e, 'detail', '')), e)
plugin._known.pop((uid, cg.NAME), None)  # (as after the server starts again: no key held, nothing in memory)
lk_ = [m for m in listed()['models'] if m['id'].startswith('chatgpt-plan/')]
ok("after a restart: the plan's models by their own names, kept from the last list (ids and names only), locked", [(m['id'], m['name'], m.get('locked')) for m in lk_] == [('chatgpt-plan/gpt-fake', 'GPT Fake', True)]
   and cg.kept_models(db, uid) == {'models': [{'id': 'gpt-fake', 'name': 'GPT Fake'}], 'default': 'gpt-fake'}, lk_)
cg.clear(db, uid)
ok('disconnected: the kept list gone with it, and the plan no longer listed', cg.kept_models(db, uid) == {} and not any(m['id'].startswith('chatgpt-plan/') for m in listed()['models']))
db.run('update askcat_chatgpt set box = ? where user_id = ?', cg._lock_box(uid, K_, {'access': 'fake', 'refresh': 'fake', 'until': time.time() + 3600}), uid)  # (signed in again, for the route's checks)
cg.keep_key(db, uid, S1['X-Askcat-Secret'], plugin.keys.holder_of(S1['X-Askcat-Secret']), K_); c.get(f'{G}/v1/models', headers=S1).raise_for_status()
first, s, to = run('An older corecat: no model said', ...)
ok('an older corecat\'s asking (no `model`): the default', to == [('alpha', 'gemma4:e4b')], to)
c.put(f'{G}/suits', json={'kind': 'ask', 'model': 'ollama/qwen3.5:0.8b'}, headers=S1).raise_for_status()
first, s, to = run('Which model are you? (unknown, with the account\'s own default)', 'ollama/unknown')
ok("an unknown one with the account's own model for questions: that one", to == [('alpha', 'qwen3.5:0.8b')] and s['model']['id'] == 'ollama/qwen3.5:0.8b', to)
for saved in ('ollama/no-such:1b', 'ollama/huge:70b'):  # (one of the server's own, but not in the list: gone, or too big for this server)
    c.put(f'{G}/suits', json={'kind': 'ask', 'model': saved}, headers=S1).raise_for_status()
    got = listed(); first, s, to = run(f'Which model are you? (saved {saved}, none picked)')
    ok(f"the account's model for questions is {saved}, not listed: the list's default is what answers", got['default'] == 'ollama/gemma4:e4b' and to == [('alpha', 'gemma4:e4b')] and s['model']['id'] == got['default'] and not s['error'], (got['default'], to, s.get('model'), s.get('error')))
c.put(f'{G}/suits', json={'kind': 'ask', 'model': 'mine/own-1'}, headers=S1).raise_for_status()
first, s, to = run('Which model are you? (the account\'s own provider for questions, none picked)')
ok("next-49: the account's own provider for questions, its key held: it answers, none picked", s['model']['id'] == 'mine/own-1' and s['text'] == 'I am mine.' and not s['error'], (to, s.get('model'), s.get('error')))
ok('next-49: a key held for the windows, the own provider\'s and the plan\'s, before a browser forgets its keys', any(k[0] == uid for k in plugin._held) and uid in cg._windows)
c.delete(f'{G}/keys/here', headers={'X-Askcat-Secret': secrets.token_urlsafe(32)}).raise_for_status()  # (another browser of the account forgets its keys)
ok('... gone at once for the windows, not 24 hours later', not any(k[0] == uid for k in plugin._held) and uid not in cg._windows
   and all(m.get('locked') for m in listed()['models'] if m['id'].startswith(('mine/', 'chatgpt-plan/'))))
c.get(f'{G}/v1/models', headers=S1).raise_for_status()  # (opened again by the browser that still keeps them)
ok('... held again as a browser that keeps them opens askcat', any(k[0] == uid for k in plugin._held) and uid in cg._windows)
c.put(f'{G}/suits', json={'kind': 'ask', 'model': 'auto'}, headers=S1).raise_for_status()
# ---------- next-49: the asking page's own view tools (corecat 1.13's `page`): called through the run's state, answered by the page ----------
from askcat_server import pageview as pv_
GO_TO = [{'name': 'go_to', 'about': 'Go to a page of the document.', 'params': {'type': 'object', 'properties': {'page': {'type': 'integer'}}, 'required': ['page']}, 'done': {'en': 'Went to page {page}', 'ko': '{page}쪽으로 갔어요'}}]
def paged(prompt):
    a = asking(prompt, 'mine/own-1'); a.page = GO_TO
    r = c.portal.call(asks.start, a)
    return r['run']
run_ = paged('Show me page 3')
calls_ = till('the page call', lambda: c.portal.call(asks.state, user, 'notes', run_)['page_calls'])
ok('a page tool given with the question: the model calls it as page_go_to, and the run says so for the page to run', [(x['name'], x['args']) for x in calls_] == [('page_go_to', {'page': 3})], calls_)
ok('... answered by the page (page_answer)', c.portal.call(asks.page_answer, user, 'notes', run_, calls_[0]['id'], True, {'shown': 3}, None) == {'ok': True})
s_ = till('its answer', lambda: (x := c.portal.call(asks.state, user, 'notes', run_))['done'] and x)
ok("... the model told it was done, the done line in the run's state (`viewed`), filled from the call; no page call waits", 'Done on the page' in PAGE_TOLD[-1] and '"shown": 3' in PAGE_TOLD[-1]
   and s_['viewed'] == [{'tool': 'page_go_to', 'text': 'Went to page 3'}] and s_['page_calls'] == [] and s_['text'] == 'I am mine.', (PAGE_TOLD[-1:], s_['viewed']))
try:
    c.portal.call(asks.page_answer, user, 'notes', run_, calls_[0]['id'], True, None, None); ok('answered twice: refused', False)
except Exception as e:
    ok('the same call answered twice: refused (404)', getattr(e, 'status_code', None) == 404, e)
ok('... the model told to answer such a question in one short line', 'one short line' in json.dumps(OWN_REQ[-1]['messages']))
ok("the page's done line in the run's language: a Korean run with only an English done gets askcat's Korean line, never the English",
   pv_.done_line({'about': 'Go there.', 'done': {'en': 'Went there'}}, {}, 'ko') == '화면을 옮겼어요' and pv_.done_line({'about': 'Go there.', 'done': 'Went there'}, {}, 'ko') == '화면을 옮겼어요'
   and pv_.done_line({'about': 'Go there.', 'done': {'en': 'Went to {page}', 'ko': '{page}쪽으로 갔어요'}}, {'page': 4}, 'ko') == '4쪽으로 갔어요' and pv_.done_line({'about': 'Go there.'}, {}, 'en') == 'Done on the page')
was_wait = pv_.WAIT; pv_.WAIT = 0.3
run_ = paged('Show me page 3 again')
till('the page call', lambda: c.portal.call(asks.state, user, 'notes', run_)['page_calls'])
s_ = till('its answer', lambda: (x := c.portal.call(asks.state, user, 'notes', run_))['done'] and x)
ok("the page didn't answer in time: the model told it may have been closed, the answer went on", PAGE_TOLD[-1].startswith("The page didn't answer") and s_['text'] == 'I am mine.' and not s_['error'] and s_['viewed'] == [], PAGE_TOLD[-1:])
pv_.WAIT = was_wait
was_gone = pv_.GONE; pv_.GONE = 0.0
run_ = paged('Show me page 3 once more')
s_ = till('its answer', lambda: (x := c.portal.call(asks.state, user, 'notes', run_))['done'] and x)
ok('a page that stopped looking at the run: the call said to have gone at once, never put to it', PAGE_TOLD[-1].startswith("The page didn't answer") and s_['viewed'] == [], PAGE_TOLD[-1:])
pv_.GONE = was_gone
try:
    c.portal.call(asks.page_answer, {**user, 'session_kind': 'token', 'session_apps': '["notes"]'}, 'notes', run_, 'pg0', True, None, None); ok("a program's token answering a page call: refused", False)
except Exception as e:
    ok("a program's token answering a page call: refused", getattr(e, 'status_code', None) == 404, e)

# ---------- next-49: the window's history (made-up chats): the account's own, this app's first; one read; gone on with from another app ----------
from askcat_server import apptools as at_
core_ = plugin.app.core
for cid, frm_, t0 in (('h-notes', {'app': 'notes', 'label': 'Cats.pdf'}, 1000), ('h-own', None, 3000), ('h-gone', None, 4000)):
    at_.sync_put(core_, uid, {'k': 'chat', 'id': cid, 'title': f'About {cid}', 'model': 'ollama/gemma4:e4b', 'at': t0, **({'from': frm_} if frm_ else {})})
    at_.sync_put(core_, uid, {'k': 'turn', 'chat': cid, 'turn': {'id': f'{cid}-q', 'role': 'user', 'content': 'The person is looking at x (id: abc123def).\n\nWhere do cats nap?', 'asked': 'Where do cats nap?', 'at': t0 + 1}})
    at_.sync_put(core_, uid, {'k': 'turn', 'chat': cid, 'turn': {'id': f'{cid}-a', 'role': 'assistant', 'content': 'In the sun.', 'at': t0 + 2}})
at_.sync_put(core_, uid, {'k': 'trash', 'id': 'h-gone', 'at': 5000})
h_ = c.portal.call(asks.chats, user, 'notes')['chats']
ok("the history: the account's own, not in the trash, this app's first, then the newest", [x['id'] for x in h_] == ['h-notes', 'h-own'] and h_[0] == {'id': 'h-notes', 'title': 'About h-notes', 'app': 'notes', 'updated': 1002} and h_[1]['app'] is None, h_)
ok('... found by words, any case, in a title or a turn; a limit kept to 1..50', [x['id'] for x in c.portal.call(asks.chats, user, 'notes', 'ABOUT H-OWN')['chats']] == ['h-own'] and len(c.portal.call(asks.chats, user, 'notes', 'cats nap')['chats']) == 2
   and len(c.portal.call(asks.chats, user, 'notes', None, 0)['chats']) == 1)
ch_ = c.portal.call(asks.turns, user, 'other', 'h-own')
ok("one read from another app's window (turns): the question as asked, its answer", ch_ == [{'id': 'h-own-q', 'asked': 'Where do cats nap?', 'answer': 'In the sun.', 'at': 3001}], ch_[:1])
c.post('/api/core/admin/users', json={'username': 'mouse', 'password': 'correct horse 2'}).raise_for_status()
mouse_ = dict(db.one("select * from users where username = 'mouse'"))
ok("in the trash, another account's, none: not read (404)", all(c.portal.call(asks.turns, w_, 'notes', i_) is None for w_, i_ in ((user, 'h-gone'), (mouse_, 'h-own'), (user, 'no-such'))))
ok("another account's history: none of these", c.portal.call(asks.chats, mouse_, 'notes')['chats'] == [])
go_ = asking('And at night?'); go_.chat, go_.keep, go_.app = 'h-own', True, 'bibcat'
r_ = c.portal.call(asks.start, go_); till('its answer', lambda: c.portal.call(asks.state, user, 'bibcat', r_['run'])['done'])
ok("gone on with from another app's window: the same chat, its turns before sent with it", r_['chat'] == 'h-own' and any('Where do cats nap?' in str(m.get('content')) for m in A.bodies[-1]['messages']), A.bodies[-1]['messages'][:3])
till('the new turns in that chat', lambda: [t.get('content') for t in plugin.trash_of(uid, 'h-own').get('turns') or [] if t.get('role') == 'assistant'][-1:] == ['I am alpha.'])
go_ = asking('x'); go_.user, go_.chat, go_.keep = mouse_, 'h-own', True
try:
    c.portal.call(asks.start, go_); ok("another account's chat: refused", False)
except Exception as e:
    ok("another account's chat: refused (404)", getattr(e, 'status_code', None) == 404, e)

# ---------- next-49: the window's "/" list (GET _ask/skills) and a skill picked (asking.skill) ----------
sk_ = c.portal.call(asks.skills, user, 'notes', [], None, 'ko')['skills']
ok('the "/" list of a window: everywhere built-ins in Korean, not askcat-only ones', 'summarize' in [x['name'] for x in sk_] and 'tidy-chats' not in [x['name'] for x in sk_] and set(sk_[0]) == {'name', 'title', 'about', 'apps', 'needs', 'pinned', 'source', 'app_of'}, sk_[:2])
go_ = asking('/요약 the cats'); go_.skill = {'name': 'summarize', 'input': 'the cats'}
r_ = c.portal.call(asks.start, go_); till('its answer', lambda: c.portal.call(asks.state, user, 'notes', r_['run'])['done'])
ok("a skill picked: the model asked its prompt, filled with what was typed", 'Summarize the cats in a few short bullet points' in str(A.bodies[-1]['messages'][-1]['content']), A.bodies[-1]['messages'][-1])
go_ = asking('/nothing'); go_.skill = {'name': 'no-such', 'input': ''}
try:
    c.portal.call(asks.start, go_); ok('no such skill: 404', False)
except Exception as e:
    ok('no such skill: 404, saying so', getattr(e, 'status_code', None) == 404 and '/no-such' in str(getattr(e, 'detail', '')), e)

# ---------- next-49: effort (asking.effort): levels only for a model that thinks; the chat's own kept; else the account's "Effort" ----------
em_ = {m['id']: m.get('effort') for m in listed()['models']}
ok('effort: listed for a model of Ollama\'s that says it thinks and for the plan, not for one that doesn\'t', em_.get('ollama/qwen3.5:0.8b') == ['low', 'medium', 'high'] and em_.get('chatgpt-plan/gpt-fake') == ['low', 'medium', 'high'] and em_.get('ollama/gemma4:e4b') is None, em_)
def asked_(prompt, model, effort=..., chat=None, keep=False):
    a = asking(prompt, model); a.chat, a.keep = chat, keep
    if effort is not ...:
        a.effort = effort
    r = c.portal.call(asks.start, a); s = till('its answer', lambda: (x := c.portal.call(asks.state, user, 'notes', r['run']))['done'] and x)
    return r, s, A.bodies[-1]
from askcat_server.providers.ollama import HINT as HINT_
lv_ = lambda b: next((k for k, h in HINT_.items() if b.get('think') and any(h in str(m.get('content')) for m in b['messages'] if m.get('role') == 'system')), None)  # (Ollama: thinking on, its level said)
r_, s_, b_ = asked_('Think hard', 'ollama/qwen3.5:0.8b', 'high')
ok('effort picked: the model asked at that level, the state says it', s_['effort'] == 'high' and lv_(b_) == 'high', (s_.get('effort'), {k: b_.get(k) for k in ('think', 'reasoning_effort')}))
r_, s_, b_ = asked_('Think as you like', 'ollama/qwen3.5:0.8b')
ok('none picked: the account\'s "Effort" (medium unless set)', s_['effort'] == 'medium' and lv_(b_) == 'medium', s_.get('effort'))
ok('"Effort" set in Settings: low; a bad one refused', c.put(f'{G}/effort', json={'effort': 'low'}, headers=S1).status_code == 200 and c.put(f'{G}/effort', json={'effort': 'max'}, headers=S1).status_code == 400
   and c.get(f'{G}/server', headers=S1).json().get('effort') == 'low')
r_, s_, b_ = asked_('Think as you like, again', 'ollama/qwen3.5:0.8b')
ok('... and then used', s_['effort'] == 'low' and lv_(b_) == 'low', s_.get('effort'))
r_, s_, b_ = asked_('No thinking here', 'ollama/gemma4:e4b', 'high')
ok('a model with no levels: not asked to think, whatever was picked', s_['effort'] is None and not b_.get('think') and not b_.get('reasoning_effort'), (s_.get('effort'), b_.get('think')))
r_, s_, b_ = asked_('A kept chat, thinking hard', 'ollama/qwen3.5:0.8b', 'high', keep=True)
till('the chat kept, with its level', lambda: (plugin.trash_of(uid, r_['chat']) or {}).get('think') == 'high')
r2_, s_, b_ = asked_('And on, none picked', 'ollama/qwen3.5:0.8b', chat=r_['chat'], keep=True)
ok("gone on with, none picked: the chat's own level", s_['effort'] == 'high', s_.get('effort'))
r2_, s_, b_ = asked_('And on, medium now', 'ollama/qwen3.5:0.8b', 'medium', chat=r_['chat'], keep=True)
ok('another picked for it: the chat\'s now', s_['effort'] == 'medium' and till('kept', lambda: plugin.trash_of(uid, r_['chat']).get('think') == 'medium'), s_.get('effort'))
c.put(f'{G}/effort', json={'effort': 'medium'}, headers=S1).raise_for_status()

# ---------- next-49: going back in a chat (rewind_view, rewind, restore): the turns cut, kept for one restore ----------
ch_ = c.portal.call(asks.turns, user, 'notes', r_['chat'])
ok('a chat\'s turns say their ids (the window names a turn by it)', len(ch_) == 3 and all(isinstance(x.get('id'), str) for x in ch_) and s_.get('turn') == ch_[-1]['id'], ch_)
sid_ = 's' + secrets.token_hex(10)
at_.sync_put(core_, uid, {'k': 'turn', 'chat': r_['chat'], 'turn': {'id': 'a-step', 'role': 'assistant', 'content': 'Did it.', 'at': ch_[-1]['at'] + 5, 'steps': [{'app': 'notes', 'id': sid_, 'label': 'Tag 3 notes', 'at': 5}]}})
v_ = c.portal.call(asks.rewind_view, user, 'notes', r_['chat'], ch_[1]['id'])
ok('rewind_view: the questions that go, the steps after it, with whether each can be undone', v_['removed'] == 2 and v_['chat'] == r_['chat'] and [(x['id'], x['label'], x['kind'], x['undoable']) for x in v_['steps']] == [(sid_, 'Tag 3 notes', 'change', False)], v_)
ok('... by index too, the same', c.portal.call(asks.rewind_view, user, 'notes', r_['chat'], '1')['removed'] == 2)
for bad_ in ('no-such', '9'):
    try:
        c.portal.call(asks.rewind_view, user, 'notes', r_['chat'], bad_); ok(f'no such turn {bad_}: 404', False)
    except Exception as e:
        ok(f'no such turn {bad_}: 404', getattr(e, 'status_code', None) == 404, e)
try:
    c.portal.call(asks.rewind, user, 'notes', r_['chat'], '1', [sid_]); ok("a step that can't be undone, chosen: 409", False)
except Exception as e:
    ok("a step that can't be undone, chosen: 409, and nothing cut", getattr(e, 'status_code', None) == 409 and len(c.portal.call(asks.turns, user, 'notes', r_['chat'])) == 3, e)
g_ = c.portal.call(asks.rewind, user, 'notes', r_['chat'], '1', [])
ok('rewind: that question and those after it gone; a restore given', g_['removed'] == 2 and g_['undone'] == [] and g_['failed'] == [] and g_['restore'] and [x['id'] for x in c.portal.call(asks.turns, user, 'notes', r_['chat'])] == [ch_[0]['id']], g_)
ok('restore: the turns back', c.portal.call(asks.restore, user, 'notes', r_['chat'], g_['restore']) == {} and [x['id'] for x in c.portal.call(asks.turns, user, 'notes', r_['chat'])] == [x['id'] for x in ch_])
try:
    c.portal.call(asks.restore, user, 'notes', r_['chat'], g_['restore']); ok('a restore once only', False)
except Exception as e:
    ok('a restore once only (404 after)', getattr(e, 'status_code', None) == 404, e)
g_ = c.portal.call(asks.rewind, user, 'notes', r_['chat'], ch_[2]['id'], [])
asked_('Something new after going back', 'ollama/qwen3.5:0.8b', chat=r_['chat'], keep=True)
try:
    c.portal.call(asks.restore, user, 'notes', r_['chat'], g_['restore']); ok('the chat went on since: 409', False)
except Exception as e:
    ok('the chat went on since: restore refused (409)', getattr(e, 'status_code', None) == 409, e)
rt_ = asked_('A temporary one', 'ollama/gemma4:e4b')[0]; asked_('and its second', 'ollama/gemma4:e4b', chat=rt_['chat'])
tt_ = c.portal.call(asks.turns, user, 'notes', rt_['chat'])
g_ = c.portal.call(asks.rewind, user, 'notes', rt_['chat'], '1', [])
ok("a temporary chat: its second question gone, and the model's messages with it", len(tt_) == 2 and len(c.portal.call(asks.turns, user, 'notes', rt_['chat'])) == 1 and len(asks.temps[(uid, rt_['chat'])]['messages']) == 2, asks.temps[(uid, rt_['chat'])]['messages'])
ok('... and back', c.portal.call(asks.restore, user, 'notes', rt_['chat'], g_['restore']) == {} and c.portal.call(asks.turns, user, 'notes', rt_['chat']) == tt_)

# ---------- through corecat's route (1.13.0: GET _ask/models, POST _ask's `model`): only with a corecat that has it ----------
import corecat.routes.ask as _route
if hasattr(_route, 'models_of'):
    r = c.get('/api/askcat/_ask/models'); got = r.json()
    ok('the route: the same list, the default first', r.status_code == 200 and got['default'] == 'ollama/gemma4:e4b' and [m['id'] for m in got['models']] == [m['id'] for m in listed()['models']], got)
    ok('the route: `external` and `provider` passed on', [(m['provider'], m.get('external')) for m in got['models'] if m['id'].startswith('chatgpt-plan/')] == [('ChatGPT', True)] and got['models'][0].get('external') is False, got['models'][-2:])
    for picked, want in (('ollama/qwen2.5:3b', ('alpha', 'qwen2.5:3b')), ('ollama/no-such:1b', ('alpha', 'gemma4:e4b'))):
        before = len(A.bodies)
        r = c.post('/api/askcat/_ask', json={'prompt': f'Which model are you? (route, {picked})', 'lang': 'en', 'keep': False, 'model': picked})
        ok(f'the route: asked with {picked}', r.status_code == 200, r.text)
        s = till('its answer', lambda: (x := c.get(f"/api/askcat/_ask/{r.json()['run']}").json())['done'] and x)
        ok(f'the route: {picked} → {want[1]} answers, and the state says so', [('alpha', b['model']) for b in A.bodies[before:]] == [want] and s['model']['id'] == f'ollama/{want[1]}' and not s['error'], (A.bodies[before:], s.get('model')))
    ok('the route: a model id too long is refused', c.post('/api/askcat/_ask', json={'prompt': 'x', 'lang': 'en', 'keep': False, 'model': 'x' * 300}).status_code == 400)
    if hasattr(_route, 'EFFORTS'):
        r = c.get(f"/api/askcat/_ask/chats/{r_['chat']}/rewind?turn=0")
        ok('the route: rewind_view from the person\'s own page', r.status_code == 200 and r.json()['removed'] >= 1, r.text)
        ok('the route: effort passed on in the list', any(m.get('effort') == ['low', 'medium', 'high'] for m in c.get('/api/askcat/_ask/models').json()['models']))
    print('test_ask_models: through corecat\'s route as well')
else:
    print("test_ask_models: corecat here has no _ask/models route (before 1.13.0's): the route's checks skipped")

print(f'test_ask_models: {N[0]} checks passed')
c.__exit__(None, None, None)
for f in (A, B, MANY):
    f.stop()
