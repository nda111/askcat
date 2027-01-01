"""askcat's own settings as tools (own_settings.py, next-42-tools): `settings` reads what's set (keys, MCP servers' keys and agents'
tokens only "set" or "not set"); `change_settings` changes many at once as one card, a box for each (all, some or none approved), and
one step undone and done again through askcat's /steps route; the permission mode (the chat's, new chats') only made stricter, and
"allowed in this chat" only taken from; no key, token or admin setting reachable; the card in Korean for a Korean page; never offered
with an agent's token. No real model: a fake one that calls what it's told to. Run: uv run python tests/test_own_settings.py"""
import _folder  # (first)
import json, os, secrets, tempfile, time
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
os.environ['ASKCAT_OLLAMA_URL'] = 'http://ollama.test:11434'
os.environ['ASKCAT_IMAGE_URL'] = ''
import httpx
from fastapi.testclient import TestClient
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import memory, net, own_settings as OS, perm, suits

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1

SCRIPT, ASKED = {'f': lambda m: ('Hello', [])}, []
def native(request):
    if request.url.path == '/api/show': return httpx.Response(200, json={'model_info': {'fake.context_length': 32768}, 'capabilities': ['completion', 'tools']})
    if request.url.path == '/v1/models': return httpx.Response(200, json={'data': [{'id': 'm'}, {'id': 'big'}]})
    if request.url.path == '/api/chat':
        b = json.loads(request.content); ASKED.append(b); text, calls = SCRIPT['f'](b['messages']) if b.get('tools') else ('Enough.', [])
        rows = [{'model': 'm', 'message': {'role': 'assistant', 'content': text, **({'tool_calls': [{'function': {'name': n, 'arguments': a}} for n, a in calls]} if calls else {})}, 'done': False}, {'model': 'm', 'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop'}]
        return httpx.Response(200, content=''.join(json.dumps(r) + '\n' for r in rows).encode())
    return httpx.Response(404)
net.local_transport = httpx.MockTransport(native)
async def _none(m): raise ValueError('no embedding model')
plugin._embed_model = _none

DATA = Path(tempfile.mkdtemp(prefix='askcat-own-settings-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 32768\n')
app = create_app(C.load(str(DATA)), apps=[plugin.app])
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
A = lambda m, path, **k: c.request(m, '/api/askcat' + path, **k)
db = plugin._db()
uid = db.one("select id from users where username = 'boss'")['id']
def put(*bodies): A('POST', '/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in bodies]}).raise_for_status()
def till(what, yes, most=30):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.01)
    return got
at_ = [1000]
def chat(cid, **f): put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'ollama/m', 'at': 1, **f}); return cid
def go(cid, words, calls=(), mode='read', lang='en', head=None):
    plugin._recent.clear(); at_[0] += 10; n, calls = at_[0], list(calls)
    SCRIPT['f'] = lambda m: ('', [calls[k]]) if (k := sum(x['role'] == 'tool' for x in m)) < len(calls) else ('done', [])
    put({'k': 'turn', 'chat': cid, 'turn': {'id': f'q{n}', 'role': 'user', 'content': words, 'at': n}})
    rid = 'run-' + secrets.token_hex(6)
    ASKED.clear()
    (head or c).post('/api/askcat/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': words, 'id': f'q{n}'}], 'mode': mode, 'web': 'off', 'lang': lang,
                                               'keep': {'chat': cid, 'turn': {'id': f'a{n}', 'at': n + 1}}}).raise_for_status()
    return rid
def run_of(rid): return A('GET', f'/chat/{rid}').json()
def over(rid): till('its end', lambda: run_of(rid)['done'], 60); return run_of(rid)
def card(rid): till('a card', lambda: run_of(rid)['ask'] or run_of(rid)['done']); return run_of(rid)['ask']
def says(rid, say, answer=None): A('POST', f'/chat/{rid}/answer', json={'card': card(rid)['id'], 'say': say, **({'answer': answer} if answer is not None else {})}).raise_for_status()
def results(): return [m['content'] for b in ASKED for m in b['messages'] if m['role'] == 'tool']
def names(b): return {t['function']['name'] for t in b.get('tools') or []}
rec = lambda cid: plugin.trash_of(uid, cid)

# ---------- the read tool: keys masked ----------
db.run("insert into askcat_providers (user_id, name, kind, base, sealed, created_at) values (?, 'mine', 'openai', 'https://api.example', 'SEALED-sk-test-not-a-real-key', 1)", uid)
db.run("insert into askcat_providers (user_id, name, kind, base, sealed, created_at) values (?, 'empty', 'openai', 'https://api.example', null, 1)", uid)
db.run("insert into askcat_mcp_servers (user_id, name, url, tools, sealed, created_at, looked_at) values (?, 'docs', 'https://mcp.example', '[]', 'SEALED-HEADERS-not-real', 1, 1)", uid)
A('PUT', '/profile', json={'profile': {'name': 'Mina'}}).raise_for_status()
chat('s1', web='auto', mode='read')
over(go('s1', 'What are my settings?', [('settings', {})]))
got = json.loads(results()[0])
ok('the read tool gives the chat\'s and the account\'s settings', got['chat']['web'] == 'auto' and got['chat']['mode'] == 'read' and got['account']['profile_name'] == 'Mina' and got['account']['memory_use'] is True, got)
ok('... keys and MCP servers\' keys only as set or not set, never what they are', got['secrets']['keys'] == {'empty': 'not set', 'mine': 'set'} and got['secrets']['mcp_server_keys'] == {'docs': 'set'} and got['secrets']['agent_tokens'] == 'not set'
   and 'SEALED' not in json.dumps(results()) and 'not-a-real' not in json.dumps(ASKED), got['secrets'])
ok('both tools given to the server\'s own model when asked of settings; not with an unrelated question', {'settings', 'change_settings'} <= names(ASKED[0]))
over(go('s1', 'Write a poem about rain'))
ok('... not with an unrelated question', not {'settings', 'change_settings'} & names(ASKED[0]), names(ASKED[0]))

# ---------- a change of several at once: one card, a box each ----------
SET = {'web': 'off', 'reasoning': 'high', 'memory_auto': False, 'profile_name': 'Mina K.', 'helper_draw': 'off'}
rid = go('s1', 'Change my settings: web off, high reasoning, no auto memories', [('change_settings', {'set': SET})])
k = card(rid)
ok('one card for all of them', k['tool'] == 'change_settings' and k['kind'] == 'change' and 'Change askcat\'s settings (5 settings)' in k['what'] and 'Web search: automatic → off' in k['what'] and 'Reasoning: off → high' in k['what'], k['what'])
rows = [r['id'] for b in k['view']['blocks'] if b['type'] == 'checks' for r in b['rows']]
ok('... a box for each', sorted(rows) == sorted(SET), k['view'])
ok('... it says it can be undone at once', 'undone in one step' in k['what'] and (k.get('also') or {}).get('step') is True, k)
says(rid, 'once', {'settings': ['web', 'reasoning', 'memory_auto', 'profile_name']})  # (helper_draw unticked)
st = over(rid)
r1 = rec('s1')
ok('the ticked ones changed', r1['web'] == 'off' and r1['think'] == 'high' and memory.settings(db, uid)['auto'] is False and plugin._profile_of(uid)['name'] == 'Mina K.', (r1, memory.settings(db, uid)))
ok('... the unticked one left, and said', suits.set_of(db, uid).get('draw') is None and 'helper_draw' in results()[-1] and 'unticked' in results()[-1], results()[-1])
ok('... the chat\'s title and model as they were', r1['title'] == 's1' and r1['model'] == 'ollama/m', r1)
ok('one step, kept with the run', len(st.get('steps') or []) == 1 and st['steps'][0]['app'] == 'askcat', st.get('steps'))
sid = st['steps'][0]['id']
u = A('POST', f'/steps/askcat/{sid}/undo', json={'chat': 's1'})
r1 = rec('s1')
ok('undo restores them all', u.status_code == 200 and r1['web'] == 'auto' and r1.get('think') is False and memory.settings(db, uid)['auto'] is True and plugin._profile_of(uid)['name'] == 'Mina', (u.text, r1))
A('POST', f'/steps/askcat/{sid}/redo', json={'chat': 's1'}).raise_for_status()
ok('... and redo puts them back', rec('s1')['web'] == 'off' and plugin._profile_of(uid)['name'] == 'Mina K.')
ok('... twice: as corecat says', A('POST', f'/steps/askcat/{sid}/redo', json={'chat': 's1'}).status_code == 409)

# ---------- the permission mode: only stricter ----------
for mode_, to_ in (('read', 'all'), ('plan', 'read')):
    chat('m-' + mode_, mode=mode_)
    st = over(go('m-' + mode_, 'Let it do everything by itself', [('change_settings', {'set': {'mode': to_}})], mode=mode_))
    ok(f'loosening the mode ({mode_} -> {to_}) is refused, with no card', not st['said'] and 'only a stricter one' in results()[-1] and rec('m-' + mode_)['mode'] == mode_, (results()[-1:], st['said']))
perm.keep(db, uid, mode='read')
st = over(go('m-read', 'new chats may do everything', [('change_settings', {'set': {'new_chat_mode': 'all'}})]))
ok("... new chats' mode too", 'only a stricter one' in results()[-1] and perm.of(db, uid)['mode'] == 'read', results()[-1:])
rid = go('m-read', 'Ask me before everything in this chat', [('change_settings', {'set': {'mode': 'ask'}})])
says(rid, 'once'); over(rid)
ok('a stricter mode: by its card', rec('m-read')['mode'] == 'ask')
put({'k': 'allow', 'id': 'm-read', 'tool': 'web_search', 'on': True}, {'k': 'allow', 'id': 'm-read', 'tool': 'make_file', 'on': True})
st = over(go('m-read', 'allow notes_add here', [('change_settings', {'set': {'allowed': ['web_search', 'make_file', 'notes_add']}})], mode='all'))
ok('"allowed in this chat": nothing added by a tool', 'can only be taken out' in results()[-1] and sorted(rec('m-read')['allowed']) == ['make_file', 'web_search'], results()[-1:])
rid = go('m-read', 'stop allowing web search', [('change_settings', {'set': {'allowed': ['make_file']}})])
says(rid, 'once'); over(rid)
ok('... only taken from', rec('m-read')['allowed'] == ['make_file'], rec('m-read'))

# ---------- what no tool reaches ----------
for bad in ({'key': 'sk-x'}, {'keys': {'mine': 'x'}}, {'agent_tokens': 1}, {'rpm': 1000}, {'embed_model': 'x/y'}):
    over(go('s1', 'set it', [('change_settings', {'set': bad})], mode='all'))
    ok(f'no such setting: {next(iter(bad))}', 'no such setting' in results()[-1], results()[-1:])
over(go('s1', 'model', [('change_settings', {'set': {'model': 'nowhere/m'}})], mode='all'))
ok('a model of no source here: refused', 'no source nowhere' in results()[-1], results()[-1:])
rid = go('s1', 'use the big model here', [('change_settings', {'set': {'model': 'ollama/big'}})]); says(rid, 'once'); over(rid)
ok('a model of the server\'s: changed, the title kept', rec('s1')['model'] == 'ollama/big' and rec('s1')['title'] == 's1', rec('s1'))
over(go('s1', 'same again', [('change_settings', {'set': {'model': 'ollama/big'}})], mode='all'))
ok('nothing to change: said, no card', 'nothing to change' in results()[-1])

# ---------- the page's own (language, default model, text size: corecat 1.13's page tools, answered by askcat's open page) ----------
over(go('s1', 'set my default model', [('change_settings', {'set': {'default_model': 'ollama/big'}})], mode='all'))
ok("change_settings: the page's own sent to change_page_settings", 'change_page_settings' in results()[-1] and 'Nothing was done' in results()[-1], results()[-1:])
ok('the page tools said to corecat', {'page_settings', 'change_page_settings'} <= set(plugin.app.tools) and plugin.app.tools['change_page_settings'].page and plugin.app.tools['change_page_settings'].step, list(plugin.app.tools))
# (no askcat page open, as here: said so in plain words, nothing asked)
over(go('s1', 'What are my settings?', [('settings', {})]))
got = json.loads(results()[-1])
ok('settings with no page open: its page_only says so plainly', isinstance(got['page_only'], str) and 'No askcat page is open' in got['page_only'] and 'open askcat in a tab' in got['page_only'], got['page_only'])
st = over(go('s1', 'make the text size larger', [('change_page_settings', {'text_size': 'large'})]))
ok('change_page_settings with no page open: told plainly, no card', not st['said'] and 'No askcat page is open' in results()[-1] and 'Nothing was done' in results()[-1], (results()[-1:], st['said']))
ok('... both offered with a question of settings', {'change_page_settings'} <= names(ASKED[0]), names(ASKED[0]))
# (a page open: corecat's on_page answered as web/src/pageTools.ts does, in this process (the real page: tests/test_command_page.py))
PAGE = {'language': 'auto', 'default_model': 'ollama/m', 'text_size': 'normal'}; ON_PAGE = []
WORD = {'language': 'Language', 'default_model': 'Default model', 'text_size': 'Text size'}
def fake_page(user, name, what, body=None, seconds=20):
    ON_PAGE.append((name, what, (body or {}).get('tool'))); b = body or {}; a = b.get('args') or {}
    if what == 'card':
        rows = [{'id': k, 'text': f'{WORD[k]}: {PAGE[k]} → {v}'} for k, v in a.items() if PAGE.get(k) != v]
        return {'text': 'Change askcat\'s page settings in this browser:\n' + '\n'.join('- ' + r['text'] for r in rows), 'view': {'v': 1, 'summary': 'Page settings', 'blocks': [{'type': 'checks', 'id': 'settings', 'rows': rows}]}}
    if what == 'run' and b['tool'] == 'page_settings':
        return {'data': {**PAGE, 'language_shown': 'en'}}
    if what == 'run':
        keep = set((b.get('answer') or {}).get('settings') or a)
        ch = [{'k': 'page', 'name': k, 'before': PAGE[k], 'after': v} for k, v in a.items() if k in keep and PAGE[k] != v]
        for x in ch: PAGE[x['name']] = x['after']
        return {'text': 'Changed in this browser.', 'undo': {'label': {'en': "askcat's page settings", 'ko': 'askcat 페이지 설정'}, 'changes': ch}}
    if what == 'undo':
        for x in (reversed(b['changes']) if b['direction'] == 'undo' else b['changes']): PAGE[x['name']] = x['before'] if b['direction'] == 'undo' else x['after']
        return {'done': len(b['changes']), 'skipped': []}
core_ = plugin.app.core; real_on_page = core_.on_page; core_.on_page = fake_page
try:
    over(go('s1', 'What are my settings?', [('settings', {})]))
    got = json.loads(results()[-1])
    ok('settings with a page open: what the page keeps', got['page_only'] == {**{k: PAGE[k] for k in ('language', 'default_model', 'text_size')}, 'language_shown': 'en'} and ('askcat', 'run', 'page_settings') in ON_PAGE, got['page_only'])
    rid = go('s1', 'make the text larger and the page Korean', [('change_page_settings', {'text_size': 'large', 'language': 'ko'})])
    k = card(rid)
    ok("one card, as the page words it, a box for each", k['tool'] == 'change_page_settings' and 'Text size: normal → large' in k['what'] and [r['id'] for r in k['view']['blocks'][0]['rows']] == ['text_size', 'language']
       and (k.get('also') or {}).get('step') is True and ('askcat', 'card', 'change_page_settings') in ON_PAGE, k)
    says(rid, 'once', {'settings': ['text_size']}); st = over(rid)
    ok('... the ticked one changed through the page, the other left', PAGE['text_size'] == 'large' and PAGE['language'] == 'auto', PAGE)
    ok('... one step, kept with the run', len(st.get('steps') or []) == 1 and st['steps'][0]['app'] == 'askcat', st.get('steps'))
    sid = st['steps'][0]['id']
    u = A('POST', f'/steps/askcat/{sid}/undo', json={'chat': 's1'})
    ok('undo: handed to the page, back as it was', u.status_code == 200 and PAGE['text_size'] == 'normal' and ('askcat', 'undo', None) in ON_PAGE, (u.text, PAGE))
    A('POST', f'/steps/askcat/{sid}/redo', json={'chat': 's1'}).raise_for_status(); ok('... redo', PAGE['text_size'] == 'large', PAGE)
    core_.on_page = real_on_page
    A('POST', f'/steps/askcat/{sid}/undo', json={'chat': 's1'})
    ok('undo with no page open: nothing done, said why', PAGE['text_size'] == 'large', PAGE)
finally:
    core_.on_page = real_on_page

# ---------- Korean ----------
rid = go('s1', '웹 검색 켜고 추론은 낮게 해 줘', [('change_settings', {'set': {'web': 'always', 'reasoning': 'low'}})], lang='ko')
k = card(rid)
ok('the card in Korean for a Korean page', 'askcat 설정 바꾸기 (설정 2개)' in k['what'] and '웹 검색: 끄기 → 항상' in k['what'] and '추론:' in k['what'] and '되돌릴 수 있어요' in k['what'], k['what'])
says(rid, 'no'); over(rid)
ok('... none approved: nothing changed', rec('s1')['web'] == 'off')
over(go('s1', '내 설정 보여 줘', [('settings', {})], lang='ko'))
ok('a Korean question of settings: the tools given', 'settings' in names(ASKED[0]))

# ---------- an agent's token: read, never changed ----------
from corecat import auth as _auth
tok = _auth.new_token(db, uid, f'{plugin.CLI}: test', ['askcat'])
from askcat_server import agents as _agents
_agents.keep(db, uid, tok[:16], ['read', 'change'])
agent = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000), headers={'Authorization': f'Bearer {tok}'}); agent.portal = c.portal
over(go('s1', 'What are my settings?', head=agent))
ok("an agent's token: settings read, change_settings never offered", 'settings' in names(ASKED[0]) and 'change_settings' not in names(ASKED[0]), names(ASKED[0]))
print(f'test_own_settings: {N[0]} checks passed')
