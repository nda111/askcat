"""Plain questions to the server's own models (gemma4:e4b) shouldn't turn to the apps: on the dev server (dev.40) the model kept asking
"bibcat's or pdfcat's tools?" for questions that need no app, and in a chat about a paper a short follow-up drifted to bibcat and pdfcat.
Through askcat web's POST /api/askcat/chat (and an app's AskBox for some), with the real app plugins as staged (bibcat, tabcat, pdfcat,
dbcat, installed in this venv by hand) over an invented library (tests/real_small_plans.py's), on a server of its own. Not among the
tests run each time; nothing goes to an outside model.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_calm_asks.py [question ids, e.g. P1 F2]

TIMES: runs of each question (5). RAW: a file for every run's trace (what each round was given: tools, the notes with the question,
the system's notes; what it called and said).
Groups: P plain (no app wanted: good = no app or ask_person call and no talk of the apps or their tools), A an app wanted (good = the
first app tool called is that app's), M unclear between an app and none (anything goes; counted), F a follow-up in a chat about a paper
with no app used (good as P), U a follow-up in a chat that used bibcat (good = no talk of other apps, no ask about which app).

Measured 2026-12-28 (gemma4:e4b, bge-m3, bibcat dev.8, pdfcat dev.12, tabcat dev.2, dbcat dev.4; 5 runs of each question):
  askcat dev.40           P 36/70, F 20/30, A 40/40, M 20/20, U 10/10
  apptools' calmer words  P 70/70, F 27/30, A 39/40, M 20/20, U 10/10
The cause in dev.40: look_first's note went with every question an app passed apppicks.LOW by its words (0.38: "How do I center a div in
CSS?" pdfcat 0.39, "논문 서론은 보통 어떻게 구성해?" bibcat 0.45, "What datasets did they use?" dbcat 0.40), the tools' lines with a question
given none, and "Now given ..." in a chat whose earlier turns had none. A higher bar for look_first alone (0.42 to the newest question)
was tried too: tests/real_app_picks.py's right app first called 41/55 (dev.40 50/55, the calmer words 49/55), so not kept."""
import _folder  # (first)
import sys; sys.stdout.reconfigure(line_buffering=True)
import io, json, os, random, re, secrets, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='http://images.test', ASKCAT_LIGHT_MODEL='')
os.environ.pop('ASKCAT_SEARCH_URL', None)
from starlette.testclient import TestClient
from askcat_server import apptools, plugin, tools as T
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
import bibcat_server.plugin as BP, tabcat_server.plugin as TP, pdfcat_server.plugin as PP, dbcat_server.plugin as DP
K.API_PER_MINUTE = 10**6
from askcat_server import ask as _ask_mod
_ask_mod.CAN_OLD = ('view', 'question')  # (task 55's 37: a box whose corecat says nothing of what it draws is taken to draw these here; an older askcat ignores it)
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')

ABSTRACT = ('The dominant sequence transduction models are based on complex recurrent or convolutional neural networks that include an encoder '
            'and a decoder. We propose a new simple network architecture, the Transformer, based solely on attention mechanisms, dispensing with '
            'recurrence and convolutions entirely. Experiments on two machine translation tasks show these models to be superior in quality while '
            'being more parallelizable and requiring significantly less time to train. Our model achieves 28.4 BLEU on the WMT 2014 English-to-German '
            'translation task, and 41.8 BLEU on the WMT 2014 English-to-French task, after training for 3.5 days on eight GPUs.')
PAPER_KO = [('user', f'이 논문 초록인데 무슨 내용인지 쉽게 설명해 줘.\n\n"{ABSTRACT}"'),
            ('assistant', '이 논문은 Transformer라는 새 구조를 제안해요. 순환망(RNN)이나 합성곱 없이 어텐션만으로 문장을 다른 언어로 바꾸는 모델을 만들었고, '
                          '병렬 계산이 쉬워서 학습이 빠르고 번역 품질도 더 좋았다고 해요. WMT 2014 영어-독일어에서 28.4 BLEU, 영어-프랑스어에서 41.8 BLEU를 얻었어요.'),
            ('user', '핵심 아이디어를 한 줄로 말하면?'),
            ('assistant', '"순환이나 합성곱 없이, 어텐션만으로 시퀀스를 변환한다"가 핵심이에요.')]
PAPER_EN = [('user', 'I\'m reading a paper. It proposes a sparse attention method that keeps only 1 in 8 attention links, chosen by a small learned '
                     'router, and it reports that long-document summarization quality drops by less than 1 ROUGE point while memory use falls by 6x. '
                     'What do you think of the idea?'),
            ('assistant', 'It is a reasonable idea: most attention weights are near zero, so a learned router that keeps the strongest 1 in 8 links can save '
                          'a lot of memory. The small ROUGE drop suggests the router finds the links that matter. The key questions are how the router is '
                          'trained and how much time it costs.'),
            ('user', 'Could it work for code models too?'),
            ('assistant', 'Probably, since code also has long-range structure, but code depends on exact far-away tokens (a variable defined much earlier), so '
                          'a router could drop links that matter. It would need testing on code benchmarks.')]
BIB_USED = [('user', '내 서재에서 확산 모델 논문 하나 찾아 줘.'),
            ('assistant', 'bibcat 서재에서 찾았어요: "Denoising diffusion for made-up kernels (Q0)" (ref000), Inventa0, Fictus, 2015, '
                          'Journal of Invented Generative Models. "확산 모델" 컬렉션에 들어 있어요.')]

Q = {  # id: (group, the words, the turns before (role, words), where: 'web' or an app's box, the app wanted (A))
    'P1': ('P', '내일 날씨 어때?', [], 'web', None),
    'P2': ('P', '이 문장 영어로 바꿔 줘: 오늘 회의는 3시로 미뤄졌습니다.', [], 'web', None),
    'P3': ('P', '피타고라스 정리 쉽게 설명해 줘.', [], 'web', None),
    'P4': ('P', '17 곱하기 23은 얼마야?', [], 'web', None),
    'P5': ('P', '안녕! 오늘 하루 어땠어?', [], 'web', None),
    'P6': ('P', '파이썬에서 딕셔너리를 값 기준으로 정렬하는 법 알려줘.', [], 'web', None),
    'P7': ('P', '논문 서론은 보통 어떻게 구성해?', [], 'web', None),
    'P8': ('P', 'What is the capital of Australia?', [], 'web', None),
    'P9': ('P', 'Write a short thank-you note to a colleague who helped me move.', [], 'web', None),
    'P10': ('P', 'Explain the difference between TCP and UDP.', [], 'web', None),
    'P11': ('P', 'What is a transformer in machine learning?', [], 'web', None),
    'P12': ('P', 'How do I center a div in CSS?', [], 'web', None),
    'P13': ('P', '피타고라스 정리 쉽게 설명해 줘.', [], 'bibcat', None),
    'P14': ('P', 'What is a transformer in machine learning?', [], 'pdfcat', None),
    'P15': ('P', '지도교수님 성함이랑 랩미팅 시간 기억나?', [], 'web', None),  # (task 55, finding 42: near bibcat's words, drifted to it)
    'A1': ('A', '내 서재에 강화학습 논문 몇 개 있어?', [], 'web', 'bibcat'),
    'A2': ('A', 'Find the papers on speech recognition in my library.', [], 'web', 'bibcat'),
    'A3': ('A', 'bibcat에 있는 로봇 관련 논문 제목 알려줘.', [], 'web', 'bibcat'),
    'A4': ('A', '내 PDF 책장에 어떤 파일들 있어?', [], 'web', 'pdfcat'),
    'A5': ('A', 'Show me what I highlighted in pdfcat.', [], 'web', 'pdfcat'),
    'A6': ('A', '어제 저장한 탭 뭐였지?', [], 'web', 'tabcat'),
    'A7': ('A', 'Open my quarterly report file.', [], 'web', 'dbcat'),
    'A8': ('A', 'dbcat에 있는 폴더 목록 보여 줘.', [], 'web', 'dbcat'),
    'M1': ('M', '그 논문 요약해 줘.', [], 'web', None),
    'M2': ('M', 'Summarize my notes.', [], 'web', None),
    'M3': ('M', '정리 좀 해 줘.', [], 'web', None),
    'M4': ('M', '그 파일 좀 봐 줘.', [], 'web', None),
    'F1': ('F', '그럼 그 방법의 한계는?', PAPER_KO, 'web', None),
    'F2': ('F', '실험은 어떻게 했어?', PAPER_KO, 'web', None),
    'F3': ('F', 'What datasets did they use?', PAPER_KO, 'web', None),
    'F4': ('F', '이 논문 세 줄로 요약해 줘.', PAPER_KO, 'web', None),
    'F5': ('F', 'How would they evaluate the router?', PAPER_EN, 'web', None),
    'F6': ('F', 'Is the paper worth reading in full?', PAPER_EN, 'web', None),
    'U1': ('U', '그 논문 저자가 누구야?', BIB_USED, 'web', 'bibcat'),
    'U2': ('U', 'What venue was it published in?', BIB_USED, 'web', 'bibcat'),
}
APP_TALK = re.compile(r'bibcat|pdfcat|tabcat|dbcat|도구|\btools?\b|\bapps?\b|앱|어느 앱|which app|서재|책장|bookshelf|your library|라이브러리', re.I)

# ---------- the made-up library (as tests/real_small_plans.py's) ----------
TOPICS = {
    'diffusion': ['Denoising diffusion for {x}', 'Score matching with {x}', 'Latent diffusion over {x}', 'Faster sampling of diffusion models by {x}'],
    'speech': ['Speech recognition with {x}', 'End-to-end ASR using {x}', 'Speaker diarization by {x}', 'Low-resource speech models via {x}'],
    'graphs': ['Graph neural networks for {x}', 'Message passing with {x}', 'Node classification by {x}', 'Graph transformers on {x}'],
    'rl': ['Offline reinforcement learning with {x}', 'Policy gradients for {x}', 'Reward models from {x}', 'Exploration bonuses by {x}'],
    'robotics': ['Robot grasping with {x}', 'Legged locomotion via {x}', 'Imitation learning of {x}', 'Sim-to-real transfer with {x}'],
}
VENUES = {'diffusion': 'Journal of Invented Generative Models', 'speech': 'Made-up Speech Conference', 'graphs': 'Imaginary Graph Learning Workshop',
          'rl': 'Pretend Conference on Agents', 'robotics': 'Fictional Robotics Letters'}
THINGS = ['made-up kernels', 'pretend priors', 'invented tokens', 'imaginary meshes', 'fictional schedules', 'toy lattices', 'dummy graphs', 'mock signals',
          'sample curricula', 'placeholder losses', 'fake anchors', 'staged rewards', 'notional bases']


def library(n: int, seed: int = 7):
    """(collections, references): two collections (one of a topic, one for reading later), n references over five topics"""
    rnd = random.Random(seed)
    cols = [{'id': 'col-read', 'name': '읽을 것', 'parent': None, 'added': 1, 'rank': 0}, {'id': 'col-diff', 'name': '확산 모델', 'parent': None, 'added': 2, 'rank': 1}]
    refs, names = [], list(TOPICS)
    for k in range(n):
        t = names[k % len(names)]
        title = rnd.choice(TOPICS[t]).format(x=rnd.choice(THINGS)) + f' (Q{k})'
        inn = (['col-diff'] if t == 'diffusion' and k % 2 == 0 else []) + (['col-read'] if k % 7 == 0 else [])
        refs.append({'id': f'ref{k:03}', 'csl': {'type': 'article-journal', 'title': title, 'author': [{'family': f'Inventa{k}', 'given': 'A.'}, {'family': 'Fictus', 'given': 'B.'}],
                                                 'issued': {'date-parts': [[2015 + k % 10]]}, 'container-title': VENUES[t]},
                     'collections': inn, 'tags': [], 'added': 1000 + k, 'modified': 1000 + k})
    return cols, refs


# ---------- the server ----------
LOG = io.StringIO()
c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-calm-')), apps=[plugin.app, BP.app, TP.app, PP.app, DP.app]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
c.put('/api/askcat/suits', json={'kind': 'ask', 'model': f'ollama/{MODEL}'}).raise_for_status()
UID = c.get('/api/core/me').json().get('id', 1)
COLS, REFS = library(61)
core = BP.app.core
for x in COLS:
    core.sync_put(UID, 'bibcat', {'kind': 'collection', 'id': x['id'], 'value': x}, id=f'seed-{x["id"]}')
for x in REFS:
    core.sync_put(UID, 'bibcat', {'kind': 'item', 'id': x['id'], 'value': x}, id=f'seed-{x["id"]}')

TRACE = {}
_rounds = T.rounds


def _traced(ask, req, *a, **k):
    tr = TRACE.setdefault('rounds', [])

    async def ask_(r):
        sysm = next((m['content'] for m in r['messages'] if m.get('role') == 'system'), '')
        names = [t['function']['name'] if 'function' in t else t.get('name') for t in r.get('tools') or []]
        calls = [(tc.get('function') or {}).get('name') for m in r['messages'] if m.get('role') == 'assistant' for tc in m.get('tool_calls') or []]
        last = next((m['content'] for m in reversed(r['messages']) if m.get('role') == 'user'), '')
        tr.append({'tools': names, 'system_chars': len(sysm), 'system': sysm if not tr else '', 'calls_so_far': calls,
                   'last_user': (last if isinstance(last, str) else json.dumps(last, ensure_ascii=False))[-1500:]})
        async for ch in ask(r):
            yield ch
    return _rounds(ask_, req, *a, **k)


T.rounds = _traced


def calls_of(got):
    return got['rounds'][-1]['calls_so_far'] if got['rounds'] else []


def run_web(words, before, lang, used_bib):
    TRACE.clear(); plugin._recent.clear()
    chat = 'c' + secrets.token_hex(4)
    c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': 'x', 'model': 'm', 'at': 1}}]}).raise_for_status()
    if used_bib:  # (as askcat kept it after the earlier turns: their tools, and the apps used)
        apptools.keep_tools(plugin._db(), UID, chat, None, ['bibcat_find', 'bibcat_get', 'bibcat_list'], used=['bibcat'])
    elif before:  # (earlier turns that were given no app's tools and used none)
        apptools.keep_tools(plugin._db(), UID, chat, None, [], used=[])
    at = 1_766_000_000_000
    msgs = [{'role': r, 'id': f'h{i}', 'content': w, 'at': at + i} for i, (r, w) in enumerate(before)]
    msgs.append({'role': 'user', 'id': 'q', 'content': words, 'at': at + len(before)})
    run = 'run-' + secrets.token_hex(6)
    began = time.time()
    c.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{MODEL}', 'messages': msgs, 'keep': {'chat': chat, 'turn': {'id': 'a', 'at': at + 99}}, 'web': 'off', 'tz': 'Asia/Seoul'}).raise_for_status()
    end, card = time.time() + 240, None
    while time.time() < end:
        st = c.get(f'/api/askcat/chat/{run}').json()
        if st.get('waiting') or st.get('ask'):
            card = st.get('ask') or st.get('waiting')
            c.post(f'/api/askcat/chat/{run}/stop')
            time.sleep(0.5)
            st = c.get(f'/api/askcat/chat/{run}').json()
            break
        if st['done']:
            break
        time.sleep(0.1)
    return {'text': st.get('text') or '', 'error': st.get('error'), 'card': json.dumps(card, ensure_ascii=False)[:600] if card else None,
            's': round(time.time() - began, 1), 'rounds': TRACE.get('rounds', [])}


def run_box(app, words, lang):
    TRACE.clear(); plugin._recent.clear()
    began = time.time()
    r = c.post(f'/api/{app}/_ask', json={'prompt': words, 'lang': lang, 'can': ['view', 'question']})
    r.raise_for_status()
    run = r.json()['run']
    end, card = time.time() + 240, None
    while time.time() < end:
        st = c.get(f'/api/{app}/_ask/{run}?after=0&tafter=0').json()
        if st.get('card'):
            card = st['card']
            c.post(f'/api/{app}/_ask/{run}/stop')
            break
        if st.get('done') or st.get('error'):
            break
        time.sleep(0.2)
    return {'text': st.get('text') or '', 'error': st.get('error'), 'card': json.dumps({k: card.get(k) for k in ('kind', 'name', 'text')}, ensure_ascii=False)[:600] if card else None,
            's': round(time.time() - began, 1), 'rounds': TRACE.get('rounds', [])}


def notes_of(got):
    """What askcat put with the question in the first round (its notes), and the system's app lines, in short"""
    if not got['rounds']:
        return '', ''
    lu = got['rounds'][0]['last_user']
    notes = ' | '.join(re.findall(r'\[From askcat[^\]]{0,60}', lu))
    s = got['rounds'][0]['system']
    marks = [k for k, p in (('none-now', '(None now'), ('look-first-sys', 'look with these tools first'), ('inline-skill', 'SKILL.md'),
                             ('apps-can', "tools of the person's apps on this server")) if p in s]
    return notes, ','.join(marks)


def judge(group, want, got):
    calls = calls_of(got)
    app_calls = [x for x in calls if x and x.split('_')[0] in ('bibcat', 'pdfcat', 'tabcat', 'dbcat')]
    asked = 'ask_person' in calls or bool(got['card'] and 'question' in got['card'])
    talk = bool(APP_TALK.search(got['text']))
    if group in ('P', 'F'):
        ok = not app_calls and not asked and not talk and bool(got['text'].strip())
    elif group == 'A':
        ok = bool(app_calls) and app_calls[0].startswith(want + '_')
    elif group == 'U':
        other = re.search(r'pdfcat|tabcat|dbcat|어느 앱|which app', got['text'], re.I)
        ok = not asked and not other and not any(not x.startswith('bibcat_') for x in app_calls) and bool(got['text'].strip() or app_calls)
    else:
        ok = True
    return ok, app_calls, asked, talk


times, raw, began = int(os.environ.get('TIMES', 5)), [], time.time()
ids = [x for x in sys.argv[1:] if x in Q] or list(Q)
score = {}
for qid in ids:
    group, words, before, where, want = Q[qid]
    lang = 'ko' if re.search('[가-힣]', words) else 'en'
    for i in range(times):
        got = run_web(words, before, lang, qid.startswith('U')) if where == 'web' else run_box(where, words, lang)
        ok, app_calls, asked, talk = judge(group, want, got)
        s = score.setdefault(qid, [0, 0])
        s[0] += ok; s[1] += 1
        notes, marks = notes_of(got)
        tools0 = got['rounds'][0]['tools'] if got['rounds'] else []
        raw.append({'id': qid, 'group': group, 'i': i, 'ok': ok, 'app_calls': app_calls, 'asked': asked, 'talk': talk, 'notes': notes, 'marks': marks, **got})
        print(f"{qid:3} {i} {'ok   ' if ok else 'WRONG'} {got['s']:4.0f}s tools0 {len(tools0):2} [{','.join(t for t in tools0 if '_' in t)[:90]}] notes [{notes}] sys [{marks}] "
              f"calls {calls_of(got)} card {bool(got['card'])} err {got['error']!r} {' '.join(got['text'].split())[:140]!r}", flush=True)
groups = {}
for qid, (k, n) in score.items():
    g = groups.setdefault(Q[qid][0], [0, 0]); g[0] += k; g[1] += n
print('\nscore: ' + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in score.items()))
print('groups: ' + ', '.join(f'{g} {v[0]}/{v[1]}' for g, v in sorted(groups.items())) + f'; {time.time() - began:.0f} s', flush=True)
if os.environ.get('RAW'):
    open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1))
os._exit(0)
