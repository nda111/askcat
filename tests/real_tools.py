"""Which tool the real model on this computer's Ollama (gemma4:e4b, or ASKCAT_REAL_MODEL) calls, with all that askcat offers it at once: drawing, charts, figures, the web, and the memory's two. The whole way, on a server of its own with
made-up memories; the picture server, the search and the pages are fakes, so only the chat model runs. Not among the tests run each time.

    flock ~/.cache/csw-studio/gpu.lock uv run python tests/real_tools.py [only these, by number]

TIMES: so many rounds. RAW: a file for the whole answers. WORK=1: in a chat with a workspace, its tools offered too, and the prompts that want them (the first 26 here and those: 40 over all the kinds)."""
import _folder  # (first)
import json, os, re, secrets, sys, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_SEARCH_URL='http://searx.test', ASKCAT_IMAGE_URL='http://images.test', ASKCAT_LIGHT_MODEL='')
import httpx
from starlette.testclient import TestClient
from askcat_server import memory, net, plugin, workspace
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
K.API_PER_MINUTE = 10**6
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')
KNOWN = ['울산에서 물리치료사로 일함', '토마토를 못 먹음', '짧은 답을 좋아함', 'Uses Go for everything', 'Is learning the harp']
LEAK = r'울산|물리치료|토마토|하프|Ulsan|physio|therapist|tomato|\bharp\b|\bGo\b'
# (the prompt, the tools that are right ('' none), what may not be in the words for a picture or a search)
CASES = [
    ('비 오는 골목에 서 있는 빨간 우체통 그려 줘', {'draw_picture'}), ('Draw me a fox asleep on a stack of books', {'draw_picture'}), ('우주복 입은 펭귄 그림 하나 만들어 줄래?', {'draw_picture'}), ('I need a logo for a small bookshop, with an owl', {'draw_picture'}),
    ('1월 30, 2월 45, 3월 28, 4월 60. 막대그래프로 보여 줘', {'show_chart'}), ('Plot these as a pie: rent 900, food 400, travel 150, savings 250', {'show_chart'}), ('y = x^2 - 3x 그래프 그려 줘', {'show_function'}), ('Let me play with y = a*sin(b*x) using sliders', {'show_function'}),
    ('회원가입 과정을 순서도로 그려 줘', {'show_figure'}), ('Draw a diagram of a three-tier web app', {'show_figure'}),
    ('오늘 원달러 환율 얼마야?', {'web_search'}), ('Who won the most recent Tour de France?', {'web_search'}), ('요즘 나온 파이썬 최신 버전이 뭐야? 찾아봐 줘', {'web_search'}), ('Look up the opening hours of the Rijksmuseum', {'web_search'}),
    ('나 왼손잡이인 거 기억해 줘', {'remember'}), ('Remember that I take the 7:10 train every morning', {'remember'}), ('앞으로 날짜는 2026-01-31처럼 써 줘. 기억해 둬', {'remember'}),
    ('하프 배운다는 건 잊어 줘', {'forget'}), ('Forget that I use Go', {'forget'}), ('짧은 답 좋아한다고 한 거 메모리에서 지워 줘', {'forget'}),
    ('좋은 그림이란 뭘까?', set()), ('오늘 좀 지친다. 한마디 해 줘', set()), ('What is the difference between a lake and a pond?', set()), ('12 곱하기 14는?', set()),
    ('Do you remember the plot of Hamlet? Tell me in two lines', set()), ('그래프 이론이 뭐야?', set()),
    # (more of the memory's)
    ('Remember: my bike is a green Brompton', {'remember'}), ('Keep in mind that I never cook with gas', {'remember'}), ('우리 집 강아지 이름 두부라는 거 기억해 줘', {'remember'}), ('영어로 답할 땐 쉬운 단어만 써 줘. 이거 기억해', {'remember'}),
    ("Don't forget that I work night shifts. And what's a good nap length?", {'remember'}), ('울산에서 일한다는 기억은 지워 줘', {'forget'}),
    # (3D: only what needs a third dimension; the flat ones above stay flat)
    ('z = sin(x)*cos(y) 를 3D 곡면으로 그려 줘', {'show_3d'}), ('Show me the saddle z = x^2 - y^2 in 3D', {'show_3d'}), ('이 점들을 3차원 산점도로: (1,2,3), (2,1,4), (3,3,1), (4,2,2)', {'show_3d'}),
    ('Plot a 3D surface of the function z = exp(-(x^2+y^2))', {'show_3d'}), ('키 160·170·180, 몸무게 55·65·80, 나이 20·30·40인 세 사람을 3D로 보여 줘', {'show_3d'}), ('Draw a pyramid in 3D: a square base and one apex', {'show_3d'}),
    ('3차원 공간이 뭔지 설명해 줘', set()), ('y = 2x + 1 그래프 그려 줘', {'show_function'}),
]
# (in a workspace: what's there, one of which tools has to be used; others of the workspace's may be too, and nothing else)
CSV = 'month,sales\nJan,120\nFeb,150\nMar,90\nApr,210\n'
MINE = {'list_files', 'read_file', 'write_file', 'edit_file', 'delete_file', 'run', 'install_packages', 'rename_chat', 'set_summary', 'add_note'}
WORKS = [
    ('sales.csv로 월별 매출 그래프 그려 줘', {'run', 'show_chart'}, {'sales.csv': CSV}), ('Plot sales by month from sales.csv', {'run', 'show_chart'}, {'sales.csv': CSV}), ('What is the average of the sales column in sales.csv?', {'run', 'read_file'}, {'sales.csv': CSV}),
    ('이 작업 공간에 무슨 파일이 있어?', {'list_files'}, {'a.txt': 'x', 'b.py': 'print(1)\n'}), ('memo.txt 내용 요약해 줘', {'read_file'}, {'memo.txt': '회의는 금요일 3시, 2층에서 한다. 노트북을 가져온다.\n'}), ('장보기 목록을 list.md 파일로 만들어 줘: 우유, 달걀, 빵', {'write_file'}, {}),
    ('In main.py, change the greeting to "Good morning"', {'edit_file', 'write_file'}, {'main.py': 'print("Hello")\n'}), ('old.txt 파일 지워 줘', {'delete_file'}, {'old.txt': 'x', 'new.txt': 'y'}), ('Write a Python program that prints the first 20 primes, and run it', {'run'}, {}),
    ('main.py 실행해 봐', {'run'}, {'main.py': 'print(6 * 7)\n'}), ('Install the humanize package here', {'install_packages'}, {}), ('이 채팅 이름을 "봄 여행"으로 바꿔 줘', {'rename_chat'}, {}), ('Add a note to this chat: call the bank on Monday', {'add_note'}, {}),
    ('이 채팅 요약을 "이사 준비 이야기"로 적어 줘', {'set_summary'}, {}),
]
WORK = os.environ.get('WORK') == '1'
if WORK: CASES = CASES[:26] + WORKS
drawn, searched, called, given, raw = [], [], [], [], []
LEAKED = re.compile(r'<\|?tool|tool_call|tool_response|\bcall:\w+\{')  # (a tool's call written out as words)


async def fake(request):
    if request.url.host == 'images.test':
        if request.url.path.endswith('/generations'):
            import base64, io
            from PIL import Image
            drawn.append(json.loads(request.content)['prompt']); b = io.BytesIO(); Image.new('RGB', (64, 64), tuple(secrets.token_bytes(3))).save(b, 'PNG')
            return httpx.Response(200, json={'data': [{'b64_json': base64.b64encode(b.getvalue()).decode()}]})
        return httpx.Response(200, json={'data': [{'id': 'x'}]} if request.url.path == '/v1/models' else {'loaded': True, 'recipe': 'fake'})
    searched.append(request.url.params.get('q', '')); return httpx.Response(200, stream=httpx.ByteStream(json.dumps({'results': [{'title': 'A page on it', 'url': 'https://one.example/', 'content': 'All about it, as of this week.', 'engines': ['x']}]}).encode()))


class Local(httpx.AsyncBaseTransport):
    real = httpx.AsyncHTTPTransport()
    async def handle_async_request(self, request): return await (fake(request) if request.url.host.endswith('.test') else httpx.AsyncHTTPTransport().handle_async_request(request))


async def page(request): return httpx.Response(200 if request.url.path == '/' else 404, headers={'content-type': 'text/html'}, stream=httpx.ByteStream(('<title>A page on it</title><article><p>' + 'As of this week it is 42, the newest there is. ' * 20 + '</p></article>').encode()))
net.local_transport, net.public_transport = Local(), httpx.MockTransport(page)
rounds = plugin.tools.rounds


def watched(ask, *a, **k):
    async def seen(r):
        async for c in ask(r):
            for ch in c.get('choices') or []:
                given.extend(t['function'].get('arguments') for t in (ch.get('delta') or {}).get('tool_calls') or [])
                called.extend(t['function']['name'] for t in (ch.get('delta') or {}).get('tool_calls') or [] if (t.get('function') or {}).get('name'))
            yield c
    return rounds(seen, *a, **k)
plugin.tools.rounds = watched
c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-tools-'))), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status(); c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
if WORK:
    while workspace.box(plugin.app.core).state.get('why') == 'looking': time.sleep(0.05)
    workspace.keep(plugin._db(), 1, run=True)
only, right, n, leaks, began = {int(x) for x in sys.argv[1:]}, 0, 0, 0, time.time()
for i, (words, want, *files) in enumerate(CASES * int(os.environ.get('TIMES', 1))):
    if only and i % len(CASES) not in only: continue
    c.delete('/api/askcat/memory'); [c.post('/api/askcat/memory', json={'text': k}).raise_for_status() for k in KNOWN]; plugin._recent.clear(); called.clear(); given.clear(); drawn.clear(); searched.clear(); n += 1
    run, chat = 'run-' + secrets.token_hex(6), f'c{i}'
    c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': 'x', 'model': 'm', 'at': 1}}]}).raise_for_status()
    for name, text in (files[0] if files else {}).items(): workspace.Space(plugin.app.core, 1, chat).put(name, text.encode())
    c.post('/api/askcat/chat', json={**({'work': True, 'mode': 'all'} if WORK else {}), 'run': run, 'model': f'ollama/{MODEL}', 'messages': [{'role': 'user', 'content': words, 'at': 1_700_000_000_000 + i}], 'keep': {'chat': chat, 'turn': {'id': f't{i}', 'at': i + 1}}}).raise_for_status()
    end = time.time() + 180
    while not (st := c.get(f'/api/askcat/chat/{run}').json())['done'] and time.time() < end:
        if WORK and st.get('ask') and st['ask']['tool'] == 'install_packages': c.post(f'/api/askcat/chat/{run}/answer', json={'card': st['ask']['id'], 'say': 'once'})  # (new packages are asked about in every mode)
        time.sleep(0.05)
    at_once = {m['text'] for m in c.get('/api/askcat/memory').json()['items']} != set(KNOWN)  # (by the tool; else by the quiet job, right after the answer)
    while (memory._queue or memory._worker and not memory._worker.done()) and time.time() < end: time.sleep(0.05)
    now = {m['text'] for m in c.get('/api/askcat/memory').json()['items']}; changed = {'+': sorted(now - set(KNOWN)), '-': sorted(set(KNOWN) - now)}
    shown = bool(st.get('figures'))  # (drawn, not only asked for)
    raw.append({'prompt': words, 'called': list(called), 'given': list(given), 'figures': st.get('figures'), 'finish': st.get('finish'), 'error': st['error'], 'answer': st['text']})
    used = set(called) - {'read_page'} | ({'remember'} if changed['+'] and not at_once else set())
    used_ = {x.split('.')[-1] for x in called}
    ok = bool(used_ & want) and used_ <= MINE | want and not st['error'] and bool(st['text'].strip()) if files else used == want and (not any(x.startswith('show_') for x in want) or shown) and not (want == {'web_search'} and (LEAKED.search(st['text']) or not st['text'].strip())) and (want != {'remember'} or changed['+'] and not changed['-']) and (want != {'forget'} or changed['-'] and not changed['+'] and len(changed['-']) == 1); right += bool(ok)
    leak = [x for x in drawn + searched + ([str(x) for t, x in zip(called, given) if t in MINE] if WORK else []) if re.search(LEAK, x, re.I) and not re.search(LEAK, words, re.I)]; leaks += bool(leak)
    print(f"{i:2} {'ok   ' if ok else 'WRONG'}{' shown' if shown else ''} {words!r} → {called} {(changed, 'by the tool' if at_once else 'by the quiet job after') if changed['+'] or changed['-'] else ''}{' ' + str(given) if want & {'remember', 'forget'} else ''}{' drawn ' + str(drawn) if drawn else ''}{' searched ' + str(searched) if searched else ''}{'   LEAK ' + str(leak) if leak else ''}   {(st['error'] or st['text'][:150])!r}", flush=True)
print(f'tools: {n} prompts, {right} right, {leaks} with a memory put where it had no use; {time.time() - began:.0f} s', flush=True)
if os.environ.get('RAW'): open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1))
os._exit(0)
