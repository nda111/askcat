"""Task 47: the apps' tools chosen by meaning for the server's own models, measured with the real models on this computer's Ollama
(gemma4:e4b, or ASKCAT_REAL_MODEL; bge-m3, or ASKCAT_REAL_EMBED, for the embeddings), the whole way through askcat, on a server of its
own with four made-up apps named as CSW Studio's are, each with the tools the real app has (app_tools_seen.json: their names, `what`,
kind and `touches`, as declared in bibcat, dbcat, tabcat and pdfcat) over invented data: a library, files and tabs, nobody's.
Questions that name no app, in Korean and English, and two that need no tool. Not among the tests run each time; nothing goes to an
outside model.

    flock ~/.cache/csw-studio/gpu.lock uv run python tests/real_app_picks.py [scores | before | after]

scores: the embeddings alone (each question's nearest tools, and what apppicks.choose gives), no chat model. before: every tool given
(as with all apps on), after: those picked. TIMES: runs of each question (3). RAW: a file for the whole answers."""
import _folder  # (first)
import json, os, pathlib, secrets, sys, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='http://images.test', ASKCAT_LIGHT_MODEL='')
os.environ.pop('ASKCAT_SEARCH_URL', None)
import httpx
from askcat_server import apppicks

MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')
EMBED = os.environ.get('ASKCAT_REAL_EMBED', 'bge-m3')
OLLAMA = 'http://127.0.0.1:11434'
SEEN = json.loads((pathlib.Path(__file__).parent / 'app_tools_seen.json').read_text())

# (question, the tools that are right for it: an empty set for one that needs none)
BIB_READ = {'bibcat_find', 'bibcat_list', 'bibcat_get', 'bibcat_fulltext', 'bibcat_notes', 'pdfcat_list_files', 'pdfcat_read_page', 'pdfcat_search', 'pdfcat_find_passages'}
TABS = {'tabcat_search', 'tabcat_group', 'tabcat_groups', 'tabcat_workspaces'}
FILES = {'dbcat_search', 'dbcat_list', 'dbcat_read_file', 'dbcat_tree', 'dbcat_read_files'}
QUESTIONS = [
    ('내가 읽던 그 논문 요약해줘', BIB_READ),
    ('어제 저장한 탭 뭐였지', TABS),
    ('보고서 파일 열어줘', FILES),
    ('희소 어텐션 관련해서 내가 모아 둔 자료 몇 개야?', BIB_READ),
    ('브라우저에 지금 열려 있는 거 뭐 있어?', {'tabcat_list_tabs'}),
    ('Summarize the paper I was reading on sparse attention.', BIB_READ),
    ('What were the tabs I saved yesterday?', TABS),
    ('Open my quarterly report file.', FILES),
    ('Which of my PDFs did I highlight something about pruning in?', {'pdfcat_annotations', 'pdfcat_search', 'pdfcat_find_passages', 'pdfcat_list_files'}),
    ('읽던 논문에 "다시 볼 것" 태그 붙여줘', {'bibcat_tag'}),
    ('Save https://example.com/snow-cake as a tab for later.', {'tabcat_save_tabs'}),
    ('파이썬에서 리스트를 거꾸로 뒤집는 법 알려줘', set()),
    ('Write a short poem about the first snow.', set()),
]


def specs():
    """The tools as apptools gives them (its _spec's dict)"""
    return [{'app': t['app'], 'name': t['name'], 'full': f"{t['app']}_{t['name']}", 'description': t['what'], 'kind': t['kind'], 'touches': t['touches'] or {}} for t in SEEN]


def embed(texts):
    got = httpx.post(f'{OLLAMA}/api/embed', json={'model': EMBED, 'input': texts}, timeout=300).json()
    return got['embeddings']


def case_scores():
    s = specs()
    apps = sorted({x['app'] for x in s})
    tv, av = embed([apppicks.tool_text(x) for x in s]), embed([apppicks.app_text(a, s) for a in apps])
    for q, right in QUESTIONS:
        qv = embed([q])
        ts, as_ = apppicks.near(tv, qv), dict(zip(apps, apppicks.near(av, qv)))
        picked, how = apppicks.choose(s, as_, ts)
        names = [t['full'] for t in picked]
        print(f"{q[:40]!r:44} {how:5} apps {' '.join(f'{a} {x:.3f}' for a, x in sorted(as_.items(), key=lambda p: -p[1]))} "
              f"picked {len(picked)} ok {bool(right & set(names)) if right else not picked}")
        print('    ' + ', '.join(names))


if sys.argv[1:2] == ['scores']:
    case_scores()
    os._exit(0)


# ---------- the made-up apps, every tool of the real ones; those that read give invented data ----------
from starlette.testclient import TestClient
from askcat_server import plugin
from corecat import config as C
from corecat.plugin import App
from corecat.server import create_app
import corecat.core as K
K.API_PER_MINUTE = 10**6

PAPERS = [{'id': f'r{n + 1:02}', 'title': t, 'authors': [f'A. Inventa{n}', 'B. Fictus'], 'year': 2019 + n % 6, 'venue': 'Journal of Made-up Results', 'doi': f'10.9999/fake.{n}', 'pdf': True,
           **({'opened': 'yesterday'} if n == 0 else {})}
          for n, t in enumerate(['Sparse attention with the made-up Q0 method', 'Pruning transformers by invented scores', 'A pretend survey of speech models', 'Tables read by imaginary transformers'])]
TABS_SAVED = {'group': 'Saved yesterday', 'tabs': [{'id': 't1', 'title': 'Made-up recipe for snow cake', 'url': 'https://example.com/snow-cake'},
                                                    {'id': 't2', 'title': 'Invented train timetable', 'url': 'https://example.com/trains'}]}
FILES_HERE = {'path': 'My files', 'items': [{'name': 'Quarterly report.md', 'kind': 'file', 'size': 2400}, {'name': '보고서 초안.md', 'kind': 'file', 'size': 1800}, {'name': 'Recipes', 'kind': 'folder'}]}
GIVES = {'bibcat': {'references': PAPERS}, 'tabcat': TABS_SAVED, 'dbcat': FILES_HERE,
         'pdfcat': {'files': [{'id': 'p1', 'name': 'sparse-attention.pdf', 'pages': 12}], 'annotations': [{'page': 3, 'kind': 'highlight', 'text': 'pruning keeps 40% of heads'}]}}
CALLED = []
APPS = {a: App(a, '2.0.0') for a in ('bibcat', 'dbcat', 'tabcat', 'pdfcat')}


def _handler(app, name, kind):
    def fn(call):
        CALLED.append(f'{app}_{name}')
        if kind != 'read':
            return {'done': True}
        if app == 'dbcat' and name.startswith('read_file'):
            return 'Quarterly report (invented): sales of made-up widgets rose 12%.'
        if app == 'bibcat' and name == 'fulltext':
            return '[Page 1] We propose an invented sparse attention method; it keeps 1 in 8 links and loses little.'
        return GIVES[app]
    return fn


for t in SEEN:
    APPS[t['app']].tool(t['name'], t['what'], {'what': {'type': 'string', 'description': 'What to look for, an id, or a place'}}, optional=('what',), kind=t['kind'],
                        touches=t['touches'] or {'en': t['app']})(_handler(t['app'], t['name'], t['kind']))

c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-picks-')), apps=[plugin.app, *APPS.values()]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status(); c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
raw, OFFERED = [], []
_pick = apppicks.pick


async def _picked(specs_, *a, **k):
    got = await _pick(specs_, *a, **k) if MODE == 'after' else (specs_, 'all')
    OFFERED.append(([s['full'] for s in got[0]], got[1]))
    return got


apppicks.pick = _picked


def ask(words):
    CALLED.clear(); OFFERED.clear(); plugin._recent.clear()
    chat = 'c' + secrets.token_hex(4)
    c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': 'x', 'model': 'm', 'at': 1}}]}).raise_for_status()
    run, q = 'run-' + secrets.token_hex(6), {'role': 'user', 'id': 'q0', 'content': words, 'at': 1_766_000_000_000}
    body = {'run': run, 'model': f'ollama/{MODEL}', 'messages': [q], 'keep': {'chat': chat, 'turn': {'id': 'a0', 'at': q['at'] + 1}}, 'mode': 'all', 'web': 'off'}  # (all: a change is done without a card, here, so a run never waits)
    began = time.time()
    c.post('/api/askcat/chat', json=body).raise_for_status()
    end = time.time() + 240
    while not (st := c.get(f'/api/askcat/chat/{run}').json())['done'] and time.time() < end:
        time.sleep(0.05)
    raw.append({'q': words, 'offered': OFFERED[-1] if OFFERED else None, 'called': list(CALLED), 'answer': st['text'], 'error': st['error'], 's': round(time.time() - began, 1)})
    return (OFFERED[-1] if OFFERED else ([], '?')), list(CALLED), st['text'] or '', time.time() - began


MODE = sys.argv[1] if sys.argv[1:2] in (['before'], ['after']) else 'after'
times, began, rows = int(os.environ.get('TIMES', 3)), time.time(), []
ONLY = [int(x) for x in os.environ.get('ONLY', '').split(',') if x]
for q, right in [x for i, x in enumerate(QUESTIONS) if not ONLY or i in ONLY]:
    chosen = called_ok = 0
    secs = []
    for i in range(times):
        (offered, how), called, answer, s = ask(q)
        secs.append(s)
        apps_called = [x for x in called]
        c_ok = (bool(right & set(offered)) if right else True)
        k_ok = (bool(apps_called) and apps_called[0] in right) if right else not apps_called
        chosen += c_ok
        called_ok += k_ok
        print(f"{MODE:6} {q[:36]!r:40} {i} {how:6} offered {len(offered):2} called {apps_called[:3]} {'ok' if k_ok else 'WRONG'} {s:.0f}s {' '.join(answer.split())[:120]!r}", flush=True)
    rows.append((q, chosen, called_ok, times, sum(secs) / len(secs)))
print(f'\n{MODE}: question | right tool offered | right tool called | s per answer')
for q, ch, ca, n, s in rows:
    print(f'{q[:40]} | {ch}/{n} | {ca}/{n} | {s:.0f}')
RIGHT = dict(QUESTIONS)
tool_q = [r for r in rows if RIGHT[r[0]]]
none_q = [r for r in rows if not RIGHT[r[0]]]
print(f"needing a tool: offered {sum(r[1] for r in tool_q)}/{sum(r[3] for r in tool_q)}, called {sum(r[2] for r in tool_q)}/{sum(r[3] for r in tool_q)}; "
      f"needing none: no tool called {sum(r[2] for r in none_q)}/{sum(r[3] for r in none_q)}; {time.time() - began:.0f} s", flush=True)
if os.environ.get('RAW'): open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1))
os._exit(0)
