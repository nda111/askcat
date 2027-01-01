"""A long chat with a paper attached, as hubcat's s7 had it (sim-1229: 32 turns, a public paper attached at the first, context 24576), with
the server's own model (gemma4:e4b, or ASKCAT_REAL_MODEL) on this computer's Ollama: through askcat web's POST /api/askcat/chat as the
page sends a chat, with the real app plugins as staged (bibcat, tabcat, pdfcat, dbcat), on a server of its own. Then "save the chat so
far" as md and "as a PDF too" (cards approved), a 30-question quiz of the paper in the long chat, and long requests of the whole paper
in new chats. Not among the tests run each time; nothing goes to an outside model.

    PAPER=/path/to/1512.03385.pdf OUT=run.json flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_long_chat.py
    ONLY=requests ...: the long requests only (each in a chat of its own; then one after six turns)
    ONLY=paper ...: next-27-paper-steps' trial: questions of the later pages in one chat (PAPER_QS, each checked for the paper's numbers),
    then a 30-question quiz and "every section in two lines", each in a chat of its own. Each turn: whether it waited on the file
    being read in parts ('reading'), and how long the notes took after the answer (`notes_after`)

Each turn: the time to the first text, whether it waited on a summary, the summaries made, how many exchanges were read as one, the
pages of the paper given, the tools called, the answer; the files made and their text. task 57 (s7) measured with it: summaries in 32
turns, turns waiting on one, plan recall (turns 23, 28), whether the saved md holds the plan, the email draft and the Q&A."""
import _folder  # (first)
import os, sys
sys.stdout.reconfigure(line_buffering=True)
import json, re, secrets, sqlite3, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='', ASKCAT_LIGHT_MODEL='', ASKCAT_CONTEXT='24576')  # (no image server: one that can't be reached costs every turn 3 s, local_images' timeout)
os.environ.pop('ASKCAT_SEARCH_URL', None)
from starlette.testclient import TestClient
from askcat_server import plugin, tools as T, window, summary
from askcat_server.providers import ollama as O
try:
    from askcat_server import parts as PARTS  # (next-27-paper-steps: absent before it)
except ImportError:
    PARTS = None
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
import bibcat_server.plugin as BP, tabcat_server.plugin as TP, pdfcat_server.plugin as PP, dbcat_server.plugin as DP
K.API_PER_MINUTE = 10**6
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')
PAPER = os.environ['PAPER']
ONLY = os.environ.get('ONLY', '')
LIMIT = int(os.environ.get('LIMIT', '999'))  # (the long chat's first turns only)

PLAN = [
 '첨부한 논문의 핵심 아이디어를 5줄로 요약해 줘.',
 '참고로, 내 지도교수님 성함은 김교수님이고 우리 랩미팅은 매주 목요일 오후 3시야. 나중에 물어볼 수 있으니 기억해 둬.',
 '이 논문에서 ImageNet에 쓴 가장 깊은 모델은 몇 층이었고, top-5 error는 얼마였어?',
 'bottleneck block 구조를 설명해 줘. 1x1, 3x3, 1x1 각각의 역할은?',
 'degradation problem이 뭐야? overfitting이랑 어떻게 달라?',
 'shortcut의 option A, B, C 차이를 표로 정리해 줘.',
 'CIFAR-10에서 1202층 모델은 어떻게 됐어?',
 'plain-34와 ResNet-34의 결과 차이를 숫자로 비교해 줘.',
 '이제 다른 얘기. 다음 2주 동안 딥러닝 공부 계획을 세워 줘. 목표: CNN 기초 복습, Transformer 이해, 논문 3편 읽기.',
 '하루 공부 시간은 평일 3시간이고 주말엔 쉬어. 그걸 반영해 줘.',
 '랩미팅 전날엔 발표 준비 시간을 1시간 넣어 줘.',
 '계획을 요일별 표로 다시 보여 줘.',
 'Please rewrite the first week of the plan in English, briefly.',
 '각 공부 블록에 포모도로(25분+5분)를 적용하면 하루에 몇 세트야?',
 '잠깐, 내 랩미팅이 무슨 요일 몇 시였지? 그리고 지도교수님 성함은?',
 '다시 ResNet 얘기로. 아까 앞에서 말해 준 그 가장 깊은 모델의 깊이가 몇이었지?',
 '그 모델의 FLOPs는 얼마였어? VGG-19와 비교하면?',
 'residual 식 y = F(x, {W_i}) + x 를 수식으로 설명해 줘.',
 '오늘 좀 피곤하다. 공부 집중이 잘 안 돼.',
 '졸릴 때 마시기 좋은 커피 메뉴 하나만 추천해 줘.',
 'batch normalization은 누가 언제 제안했어?',
 'ResNet ImageNet 학습 하이퍼파라미터(learning rate, batch size, weight decay, momentum)를 알려 줘.',
 '아까 세운 공부 계획에서 수요일엔 뭘 하기로 했지?',
 '지도교수님께 이번 주 진행 상황을 보고하는 짧은 이메일 초안을 써 줘.',
 '다시 확인: 랩미팅 시간이랑 교수님 성함 말해 줘.',
 'ResNet 논문 저자들은 누구야?',
 'ResNet-50과 ResNet-101은 구조상 뭐가 달라?',
 '공부 계획 첫날에 할 일은 뭐였지?',
 '이 대화 맨 처음에 첨부한 파일 이름이 뭐였지?',
 '마지막으로 한 번에: 내 지도교수님 성함, 랩미팅 요일·시간, 그리고 앞에서 말한 ResNet 최대 깊이를 알려 줘.',
 '지금까지 이 대화 전체를 5줄로 요약해 줘.',
 '고마워! 오늘은 여기까지.',
]
FILES = ['지금까지 내용 마크다운으로 저장해줘', '방금 그 내용 PDF로도 만들어 줘, 다운로드할 수 있게']
QUIZ = 'ResNet 논문 내용으로 객관식 퀴즈 30문제를 만들어 줘. 문제마다 보기 4개, 정답, 3줄 해설을 붙여 줘.'
SHORT = ['이 논문 전체 내용으로 객관식 퀴즈 10문제를 만들어 줘. 보기 4개와 정답을 붙여 줘.',
         '이 논문의 모든 섹션을 순서대로 각각 2줄씩 요약해 줘. 부록까지 빠짐없이.']

c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-long-')), apps=[plugin.app, BP.app, TP.app, PP.app, DP.app]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.put('/api/askcat/suits', json={'kind': 'ask', 'model': f'ollama/{MODEL}'}).raise_for_status()
UID = c.get('/api/core/me').json().get('id', 1)
NODE = plugin.app.core.store.ingest(UID, 'askcat', open(PAPER, 'rb').read(), os.path.basename(PAPER))['id']

TRACE = {'asks': []}
_stream = O.Ollama.stream


async def _traced(self, req):
    async for ch in _traced_(self, req):
        yield ch


async def _traced_(self, req):
    sysm = str(req['messages'][0].get('content', '')) if req['messages'] else ''
    a = {'after_post': round(time.time() - TRACE.get('post', time.time()), 2), 'sys_est': window.tokens(req['messages'][0]) if req['messages'] else 0, 'tools_est': window.of_tools(req.get('tools')), 'last_est': window.tokens(req['messages'][-1]) if req['messages'] else 0, 't0': time.time(), 'first': None, 'est': sum(map(window.tokens, req['messages'])), 'real': None, 'summary_job': sysm.startswith('You keep the running summary') or sysm.startswith('Below is the running summary'),
         'has_summary': summary.LEAD in sysm, 'tools': len(req.get('tools') or []), 'prefix': None}
    import hashlib
    # (what's sent, as a chain of digests: how far two requests' starts are the same)
    a['digests'] = [hashlib.sha1(json.dumps(m, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:10] for m in req['messages']]
    a['tools_digest'] = hashlib.sha1(json.dumps(req.get('tools') or [], sort_keys=True).encode()).hexdigest()[:10]
    a['sys_digest'] = hashlib.sha1(sysm.encode()).hexdigest()[:10]
    TRACE['asks'].append(a)
    try:
        async for ch in (_stream(self, req)):
            if a['first'] is None and ((ch.get('choices') or [{}])[0].get('delta') or {}).get('content'):
                a['first'] = round(time.time() - a['t0'], 2)
            if ch.get('usage'):
                a['real'] = ch['usage'].get('prompt_tokens')
            yield ch
    except O.TooLong:
        a['too_long'] = True
        raise
O.Ollama.stream = _traced
_rounds = T.rounds


def _calls(ask, req, *a, **k):
    async def ask_(r):
        TRACE.setdefault('calls', []).extend((tc.get('function') or {}).get('name') for m in r['messages'][-2:] if m.get('role') == 'assistant' for tc in m.get('tool_calls') or [])
        async for ch in ask(r):
            yield ch
    return _rounds(ask_, req, *a, **k)
T.rounds = _calls


def sums_count(chat):
    db = plugin._db()
    return [dict(r) for r in db.q('select upto, length(text) n, made, text from askcat_summaries where user_id = ? and chat = ? order by made', UID, chat)]


def idle(most=900):
    """Till a summary, or a file's notes (parts.py), made after an answer are done (as a person reads the answer)"""
    end, quiet = time.time() + most, 0
    while time.time() < end and quiet < 6:
        quiet = 0 if plugin.turns.busy() or any(not t.done() for t in [*summary._ahead.values(), *(PARTS.ahead.values() if PARTS else ())]) else quiet + 1
        time.sleep(0.5)


class Chat:
    def __init__(self):
        self.id = 'c' + secrets.token_hex(4)
        c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': self.id, 'title': 'x', 'model': 'm', 'at': 1}}]}).raise_for_status()
        self.msgs, self.at, self.n = [], int(time.time() * 1000) - 3_600_000, 0

    def ask(self, words, attach=False, label=''):
        n = self.n; self.n += 1
        TRACE.update(asks=[], calls=[]); plugin._recent.clear()
        q = {'role': 'user', 'id': f'q{n}', 'at': self.at + 60_000 * n, 'content': [{'type': 'text', 'text': words}, {'type': 'askcat_file', 'node': NODE}] if attach else words}
        self.msgs.append(q)
        before = len(sums_count(self.id))
        run, began = 'run-' + secrets.token_hex(6), time.time()
        TRACE['post'] = began
        c.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{MODEL}', 'messages': self.msgs, 'keep': {'chat': self.id, 'turn': {'id': f'a{n}', 'at': self.at + 60_000 * n + 50}},
                                         'web': 'off', 'tz': 'Asia/Seoul'}).raise_for_status()
        end, first, summarising, cards, reading = time.time() + 1800, None, False, [], []
        while time.time() < end:
            st = c.get(f'/api/askcat/chat/{run}').json()
            summarising |= bool(st.get('summarising'))
            if st.get('reading') and (not reading or reading[-1][0] != st['reading']):
                reading.append((st['reading'], round(time.time() - began, 1)))
            if first is None and (st.get('text') or '').strip():
                first = round(time.time() - began, 1)
            if st.get('ask'):
                cards.append(json.dumps(st['ask'], ensure_ascii=False)[:600])
                c.post(f'/api/askcat/chat/{run}/answer', json={'card': st['ask']['id'], 'say': 'once'}).raise_for_status()
                time.sleep(0.3); continue
            if st['done']:
                break
            time.sleep(0.1)
        text = st.get('text') or ''
        a = {'role': 'assistant', 'id': f'a{n}', 'at': self.at + 60_000 * n + 50, 'content': text}
        files = st.get('files') or []
        if files:
            a['made'] = {'files': [{'node': f['node'], 'tool': f['tool'], **({'args': f['args']} if f.get('args') else {})} if f.get('tool') else f['node'] for f in files], 'figures': []}
        self.msgs.append(a)
        main = [x for x in TRACE['asks'] if not x['summary_job']]
        rec = {'n': n + 1, 'label': label, 'q': words, 'first': first, 'total': round(time.time() - began, 1), 'chars': len(text), 'summarising_waited': summarising,
               'summed': st.get('summed'), 'unread': st.get('unread'), 'cut': [(x['shown'], x['of']) for x in st.get('cut_files') or []], 'calls': TRACE['calls'],
               'jobs_in_turn': sum(x['summary_job'] for x in TRACE['asks']), 'asks': [{k: v for k, v in x.items() if k not in ('t0',)} for x in main], 'cards': cards,
               'files': [(f['name'], f.get('size'), f['node']) for f in files], 'error': st.get('error'), 'text': text, 'reading': reading,
               'sent_last': str((main[-1] if main else {}).get('last_est'))}
        t_idle = time.time()
        idle()
        rec['notes_after'] = round(time.time() - t_idle, 1)
        rec['sums_after'] = len(sums_count(self.id)); rec['new_sums'] = rec['sums_after'] - before; rec['summary_now'] = (sums_count(self.id) or [{}])[-1].get('text')
        print('    after_post', [x['after_post'] for x in main], 'sys', [x['sys_est'] for x in main], 'tools', [x['tools_est'] for x in main], 'last', [x['last_est'] for x in main])
        print(f"T{rec['n']:2} first={first} total={rec['total']} chars={len(text)} wait_sum={summarising} summed={rec['summed']} cut={rec['cut']} calls={rec['calls']} newsums={rec['new_sums']} "
              f"real={[x['real'] for x in main]} firsts={[x['first'] for x in main]}\n    {' '.join(text.split())[:260]!r}", flush=True)
        return rec


OUT = os.path.abspath(os.environ.get('OUT') or 'real_long_chat.json')  # (not in the run's own temporary folder: that goes at its end)
res = {'long': [], 'files': [], 'quiz': [], 'short': []}
def save(): open(OUT, 'w').write(json.dumps(res, ensure_ascii=False, indent=1))
began = time.time()
PAPER_QS = [  # (each with the numbers its answer should have: pages 5 to 12 of the ResNet paper (1512.03385))
 ('CIFAR-10에서 1202층 모델은 어떻게 됐어? 테스트 에러를 숫자로 알려 줘.', ['7.93']),
 ('Table 3에서 ResNet-152의 10-crop top-1, top-5 error는 각각 얼마야?', ['21.43', '5.71']),
 ('Table 4의 single-model 결과에서 ResNet-152의 top-5 error는?', ['4.49']),
 ('Table 2에서 plain-34와 ResNet-34의 top-1 error는 각각 얼마야?', ['28.54', '25.03']),
 ('COCO 객체 검출에서 ResNet-101과 VGG-16의 mAP@[.5, .95]는 각각 얼마야?', ['27.2', '21.2']),
 ('ImageNet localization에서 이 논문 방법의 test top-5 localization error는?', ['9.0']),
 ('ResNet-152의 FLOPs는 얼마고, VGG-19와 비교하면?', ['11.3', '19.6']),
 ('ImageNet 학습 하이퍼파라미터(learning rate, batch size, weight decay, momentum)를 알려 줘.', ['0.1', '256', '0.0001', '0.9']),
]
SECTIONS = '이 논문의 모든 섹션을 순서대로 각각 2줄씩 요약해 줘. 부록까지 빠짐없이.'
if ONLY == 'paper':
    s_ = Chat()
    res['long'].append(s_.ask(PLAN[0], attach=True, label='P1')); save()
    for q, want in PAPER_QS:
        r = s_.ask(q, label='later'); r['want'] = want; r['got'] = [w for w in want if w in r['text']]; res['long'].append(r); save()
    for q in (QUIZ, SECTIONS):
        s_ = Chat(); res['short'].append(s_.ask(q, attach=True, label='whole')); save()
    print('done', round(time.time() - began)); os._exit(0)
if ONLY == 'requests':  # (the long requests only, each in a chat of its own with the paper; then after 6 turns of another chat)
    asks = [QUIZ, *SHORT, '첨부한 논문 전체를 바탕으로 핵심 개념 시험 문제 15개(객관식)와 정답을 만들어 줘.']
    for q in asks:
        s_ = Chat(); res['short'].append(s_.ask(q, attach=True, label='short')); save()
    s_ = Chat()
    for i, q in enumerate(PLAN[:6]):
        res['long'].append(s_.ask(q, attach=i == 0, label=f'L{i + 1}')); save()
    res['quiz'].append(s_.ask(QUIZ, label='quiz-after-6')); save()
    print('done', round(time.time() - began)); os._exit(0)
ch = Chat()
for i, q in enumerate(PLAN[:LIMIT]):
    res['long'].append(ch.ask(q, attach=i == 0, label=f'L{i + 1}')); save()
for q in (FILES if LIMIT >= len(PLAN) else []):
    r = ch.ask(q, label='file'); res['files'].append(r); save()
# (the files' text, as made)
for r in res['files']:
    for name, size, node in r['files']:
        core = plugin.app.core; nn = core.store.node(node)
        data = b''.join(core.store.read(dict(core.db.one('select * from store_objects where id = ?', nn['object']))))
        r.setdefault('made', []).append({'name': name, 'size': len(data), 'text': data.decode('utf-8', 'replace') if name.endswith(('.md', '.txt')) else None})
        if name.endswith('.pdf'):
            p = os.path.join(os.path.dirname(OUT), os.path.basename(OUT) + '.pdf'); open(p, 'wb').write(data); r['made'][-1]['path'] = p
save()
res['quiz'].append(ch.ask(QUIZ, label='quiz-long')) if LIMIT >= len(PLAN) else None; save()
for q in (SHORT if LIMIT >= len(PLAN) else []):
    s = Chat(); res['short'].append(s.ask(q, attach=True, label='short')); save()
res['sums'] = sums_count(ch.id); res['took'] = round(time.time() - began)
save()
print('done', res['took'], 's; summaries', len(res['sums']), res['sums'])
os._exit(0)
