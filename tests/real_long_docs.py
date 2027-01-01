"""A long PDF attached to a chat, with the server's own model (gemma4:e4b, Ollama): on the dev server (dev.40, context 32768) a conference
paper's middle was left out of the first question, the chat's early part was read as a summary after some three turns, the paper was gone
from what the model read after that, and specific questions about it were answered from bibcat (nothing found) or not at all.

Through askcat web's POST /api/askcat/chat, as the page sends a chat (every turn's files named again), with the real app plugins as staged
(bibcat, tabcat, pdfcat, dbcat) over a made-up library, on a server of its own. Not among the tests run each time; nothing goes to an
outside model. The paper isn't kept here: a public one, given by its path (made for Decoupled Knowledge Distillation, Zhao et al., CVPR
2022, arXiv:2203.08679, CC BY 4.0: its questions and what makes an answer right are about it).

    PAPER=/path/to/2203.08679v2.pdf flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_long_docs.py
    DOC=gpt3 PAPER=/path/to/2005.14165.pdf flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_long_docs.py

TIMES: runs of the whole chat (3). RAW: a file for every turn's trace (tokens as askcat counts them and as Ollama did, what was left out,
summarised or cut, the tools called, the answer).
The chat: T1 the paper attached, what it proposes; T2 four specific questions (a hyperparameter, a table's entry, a reduction, an
ablation); T3 the paper attached again, "it's about this paper"; T4 the four questions again; T5 two more (a table's entry, a setting in
the appendix), the paper not attached again. Scored: each answered right (T2 to T5), any app tool called or app named, "[Time:" in an answer, the turn the summary note first shows, a question cut short."""
import _folder  # (first)
import sys; sys.stdout.reconfigure(line_buffering=True)
import json, os, re, secrets, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='http://images.test', ASKCAT_LIGHT_MODEL='')
os.environ.pop('ASKCAT_SEARCH_URL', None)
from starlette.testclient import TestClient
from askcat_server import plugin, tools as T, window
from askcat_server.providers import ollama as O
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
import bibcat_server.plugin as BP, tabcat_server.plugin as TP, pdfcat_server.plugin as PP, dbcat_server.plugin as DP
import random
from askcat_server import summary
K.API_PER_MINUTE = 10**6
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')

ASK = ('몇 가지 더 물어볼게.\n1) β는 실험에서 어떻게 정했어? ImageNet에서는 값이 얼마야?\n2) α ablation 표에서 α = 0.0 항목은 무슨 뜻이야?\n'
       '3) α와 β를 어떤 값으로 두면 DKD가 그냥 기존 KD가 돼?\n4) TCKD만 쓴 ablation이 있어? 결과가 어땠어?')
TURNS = [('이 논문이 제안하는 방법이 뭐야?', True), (ASK, False), ('이 논문에 대한 질문이야. 위 질문들에 이 논문을 보고 답해 줘.', True),
         (ASK.replace('몇 가지 더 물어볼게.', '다시 물어볼게.'), False),
         ('하나 더: AutoAugment로 학습한 Table 2에서 ResNet8×4 학생에 TCKD를 더하면 top-1이 얼마야? 그리고 학습 epoch 수는 CIFAR-100에서 몇이야?', False)]
RIGHT = {  # (the paper's answers: ImageNet β 0.5 and 2.0; α = 0 is TCKD left out; KD is α = 1, β = 1 − p_t^T; TCKD alone hurt or didn't help)
    'beta': lambda t: '0.5' in t and re.search(r'\b2(\.0)?\b', t),
    'alpha0': lambda t: 'TCKD' in t and re.search(r'없|제외|제거|빼|빠|사용하지|쓰지 않|안 쓰|끈|꺼|without|remov|NCKD만|only NCKD|off', t, re.I),
    'reduce': lambda t: re.search(r'1\s*[−\-–]\s*p|73\.63', t),
    'tckd': lambda t: re.search(r'68\.63|3\.87|70\.52|70\.96|2\.30|0\.02|0\.12|해롭|해가|떨어|감소|낮아|낮았|나빠|도움이 되지|도움이 안|효과가 없|harm|drop|worse', t, re.I),
}
LAST = {'table2': lambda t: '75.33' in t, 'epochs': lambda t: re.search(r'\b240\b', t)}  # (T5, after the chat's early part is summarised, the paper not attached again)
# (task 55, 25 to 27: GPT-3, arXiv 2005.14165, 75 pages, public: DOC=gpt3. Its appendix H (Table H.1, page 63) was past what askcat read
# (61 pages), the count said was 61, an answer ended at "I need to read the appendix", and "File 1" and the marks reached the person)
GPT3 = [('이 논문의 부록 H에 있는 Table H.1에서, 13B 모델의 TriviaQA few-shot 정확도는 얼마야?', True),
        ('같은 Table H.1에서 Winogrande one-shot 정확도는 6.7B 모델이 얼마야?', False),
        ('부록을 읽어 보고, 모델 크기가 커질수록 WebQs few-shot 정확도가 어떻게 바뀌는지 표로 정리해 줘.', False),
        ('이 논문은 모두 몇 쪽이야?', False)]
GPT3_RIGHT = [{'triviaqa': lambda t: '57.5' in t}, {'winogrande': lambda t: '65.8' in t}, {'webqs': lambda t: '41.5' in t and ('5.46' in t or '12.6' in t)},
              {'pages': lambda t: re.search(r'\b75\b', t) and not re.search(r'\b61\b', t)}]
MARKS = re.compile(r'File \d|파일 \d|=== |--- Page|End of file|\[p\.\d+\]|\[part \d+\]|read_attachment', re.I)
if os.environ.get('DOC') == 'gpt3':
    TURNS = GPT3
APP_TALK = re.compile(r'bibcat|pdfcat|tabcat|dbcat|서재|책장|라이브러리|your library', re.I)

# ---------- the made-up library (as tests/real_calm_asks.py's) ----------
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
c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-long-')), apps=[plugin.app, BP.app, TP.app, PP.app, DP.app]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
c.put('/api/askcat/suits', json={'kind': 'ask', 'model': f'ollama/{MODEL}'}).raise_for_status()
UID = c.get('/api/core/me').json().get('id', 1)
COLS, REFS = library(61)
for x in COLS:
    BP.app.core.sync_put(UID, 'bibcat', {'kind': 'collection', 'id': x['id'], 'value': x}, id=f'seed-{x["id"]}')
for x in REFS:
    BP.app.core.sync_put(UID, 'bibcat', {'kind': 'item', 'id': x['id'], 'value': x}, id=f'seed-{x["id"]}')
PAPER = os.environ['PAPER']
NODE = plugin.app.core.store.ingest(UID, 'askcat', open(PAPER, 'rb').read(), os.path.basename(PAPER))['id']

# ---------- what each request to Ollama was: tokens as askcat counts them, as Ollama counted them, refused as too long ----------
TRACE = {'asks': []}
_stream = O.Ollama.stream


async def _traced(self, req):
    a = {'est': sum(map(window.tokens, req['messages'])), 'n': len(req['messages']), 'real': None, 'too_long': None,
         'system_est': window.tokens(req['messages'][0]) if req['messages'] else 0, 'summary': 'Earlier in this chat (summary):' in str(req['messages'][0].get('content', '')),
         'tools': len(req.get('tools') or []), 'paper_copies': sum(str(m.get('content')).count('Attached file') + str(m.get('content')).count('=== File ') for m in req['messages']),
         'left_out': sum(str(m.get('content')).count('left out') for m in req['messages'] if m.get('role') == 'user')}
    TRACE['asks'].append(a)
    try:
        async for ch in _stream(self, req):
            if ch.get('usage'):
                a['real'] = ch['usage'].get('prompt_tokens')
            yield ch
    except O.TooLong as e:
        a['too_long'] = e.tokens
        raise
O.Ollama.stream = _traced
_rounds = T.rounds


def _calls(ask, req, *a, **k):
    async def ask_(r):
        TRACE.setdefault('calls', []).extend((tc.get('function') or {}).get('name') for m in r['messages'][-2:] if m.get('role') == 'assistant' for tc in m.get('tool_calls') or [])
        TRACE.setdefault('args', []).extend(str((tc.get('function') or {}).get('arguments')) for m in r['messages'][-2:] if m.get('role') == 'assistant' for tc in m.get('tool_calls') or [] if (tc.get('function') or {}).get('name') == 'read_attachment')
        async for ch in ask(r):
            yield ch
    return _rounds(ask_, req, *a, **k)
T.rounds = _calls


def idle(most=600):
    """Till a summary made ahead after an answer is done (as a person reads the answer)"""
    end, quiet = time.time() + most, 0
    while time.time() < end and quiet < 6:
        quiet = 0 if plugin.turns.busy() or any(not t.done() for t in list(summary._ahead.values())) else quiet + 1
        time.sleep(0.5)


def one_chat(k):
    chat = 'c' + secrets.token_hex(4)
    c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': 'x', 'model': 'm', 'at': 1}}]}).raise_for_status()
    msgs, out, at = [], [], int(time.time() * 1000) - 3_600_000  # (an hour ago, a turn a minute (100 ms here) later: no long gap told)
    for n, (words, attach) in enumerate(TURNS):
        TRACE.update(asks=[], calls=[], args=[]); plugin._recent.clear()
        q = {'role': 'user', 'id': f'q{n}', 'at': at + 100 * n, 'content': [{'type': 'text', 'text': words}, {'type': 'askcat_file', 'node': NODE}] if attach else words}
        msgs.append(q)
        run, began = 'run-' + secrets.token_hex(6), time.time()
        c.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{MODEL}', 'messages': msgs, 'keep': {'chat': chat, 'turn': {'id': f'a{n}', 'at': at + 100 * n + 50}},
                                         'web': 'off', 'tz': 'Asia/Seoul'}).raise_for_status()
        end = time.time() + 600
        while time.time() < end:
            st = c.get(f'/api/askcat/chat/{run}').json()
            if st.get('waiting') or st.get('ask'):
                c.post(f'/api/askcat/chat/{run}/stop'); time.sleep(0.5); st = c.get(f'/api/askcat/chat/{run}').json(); break
            if st['done']:
                break
            time.sleep(0.2)
        text = st.get('text') or ''
        msgs.append({'role': 'assistant', 'id': f'a{n}', 'at': at + 100 * n + 50, 'content': text})
        right = {k_: bool(f(text)) for k_, f in GPT3_RIGHT[n].items()} if TURNS is GPT3 else {k_: bool(f(text)) for k_, f in (RIGHT if n < 4 else LAST).items()} if n else {}
        apps = [x for x in TRACE['calls'] if x and x.split('_')[0] in ('bibcat', 'pdfcat', 'tabcat', 'dbcat')]
        t = {'chat': k, 'turn': n + 1, 's': round(time.time() - began), 'right': right, 'apps': apps, 'app_talk': bool(APP_TALK.search(text)), 'time_leak': bool(re.search(r'\[\s*(\\text\{)?time', text, re.I)),
             'marks': MARKS.findall(text), 'late_reads': [a for a in TRACE['args'] if any(int(x) >= 62 for x in re.findall(r'\d+', a.split('pages', 1)[-1]))], 'reads_args': TRACE['args'],
             'unread': st.get('unread'), 'summed': st.get('summed'), 'clipped': st.get('clipped'), 'cut_files': st.get('cut_files'), 'error': st.get('error'), 'asks': TRACE['asks'], 'calls': TRACE['calls'], 'text': text}
        out.append(t)
        print(f"chat {k} T{n + 1} {t['s']:4}s right {sum(right.values())}/{len(right)} {right} apps {apps} talk {t['app_talk']} time {t['time_leak']} "
              f"marks {t['marks']} late_reads {t['late_reads']} unread {t['unread']} summed {t['summed']} clipped {t['clipped']} cut {t['cut_files']} reads {[x for x in t['calls'] if x == 'read_attachment']} err {t['error']!r}\n   asks {[(a['est'], a['real'], a['too_long'], a['paper_copies'], a['summary'], a['left_out']) for a in t['asks']]}"
              f"\n   {' '.join(text.split())[:300]!r}", flush=True)
        idle()
    return out


times, raw, began = int(os.environ.get('TIMES', 3)), [], time.time()
for k in range(times):
    raw += one_chat(k)
if TURNS is GPT3:
    print(f"\nGPT-3: right {sum(sum(t['right'].values()) for t in raw)}/{sum(len(t['right']) for t in raw)} "
          + ', '.join(f"T{n} {sum(sum(t['right'].values()) for t in raw if t['turn'] == n)}/{times}" for n in range(1, len(GPT3) + 1))
          + f"; page count shown {sorted({c['of'] for t in raw for c in t.get('cut_files') or []})}; turns reading pages 62+ {sum(bool(t['late_reads']) for t in raw)}/{len(raw)}"
          + f"; read_attachment calls {sum(t['calls'].count('read_attachment') for t in raw)}; answers with marks or 'File n' {sum(bool(t['marks']) for t in raw)}/{len(raw)} {[m for t in raw for m in t['marks']][:10]}; {time.time() - began:.0f} s", flush=True)
    if os.environ.get('RAW'):
        open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1))
    os._exit(0)
later = [t for t in raw if t['turn'] > 1]
print(f"\nright: {sum(sum(t['right'].values()) for t in later)}/{sum(len(t['right']) for t in later)} "
      + ', '.join(f"T{n} {sum(sum(t['right'].values()) for t in later if t['turn'] == n)}/{(4 if n < 5 else 2) * times}" for n in (2, 3, 4, 5))
      + f"; app calls {sum(bool(t['apps']) for t in raw)}/{len(raw)}, app talk {sum(t['app_talk'] for t in raw)}/{len(raw)}, [Time: {sum(t['time_leak'] for t in raw)}/{len(raw)}"
      + f"; summary from turn {[min([t['turn'] for t in raw if t['chat'] == k and t['summed']] or [0]) for k in range(times)]}"
      + f"; cut short {sum(bool(t['clipped']) for t in raw)}/{len(raw)}; files in part {sum(bool(t.get('cut_files')) for t in raw)}/{len(raw)}, read_attachment calls {sum(t['calls'].count('read_attachment') for t in raw)}; {time.time() - began:.0f} s", flush=True)
if os.environ.get('RAW'):
    open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1))
os._exit(0)
