"""A long paper read through pdfcat's tools, not attached (next-27-paper-steps), with the server's own model (gemma4:e4b, or
ASKCAT_REAL_MODEL) on this computer's Ollama: the real pdfcat plugin as staged, on a server of its own, the paper in pdfcat's own files
(its bookshelf). Questions of its later pages, then a 30-question quiz of the whole paper, each in a chat of its own, naming pdfcat. Each:
the time to the first text, the tools called, whether the page was told which pages were being read, the numbers the answer should have.
Not among the tests run each time; nothing goes to an outside model.

    PAPER=/path/to/1512.03385.pdf OUT=run.json flock ~/.cache/csw-studio/gpu.lock .venv-trial/bin/python tests/real_pdfcat_paper.py"""
import _folder  # (first)
import os, sys
sys.stdout.reconfigure(line_buffering=True)
import json, secrets, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='', ASKCAT_LIGHT_MODEL='', ASKCAT_CONTEXT='24576')
os.environ.pop('ASKCAT_SEARCH_URL', None)
from starlette.testclient import TestClient
from askcat_server import plugin, tools as T
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
import pdfcat_server.plugin as PP, dbcat_server.plugin as DP
K.API_PER_MINUTE = 10**6
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')
PAPER = os.environ['PAPER']
NAME = os.path.basename(PAPER)
QS = [(f'pdfcat에 있는 {NAME} 논문을 읽고, CIFAR-10에서 1202층 모델의 테스트 에러가 얼마였는지 알려 줘.', ['7.93']),
      (f'pdfcat에 있는 {NAME} 논문에서 COCO 객체 검출 결과, ResNet-101과 VGG-16의 mAP@[.5, .95]는 각각 얼마야?', ['27.2', '21.2']),
      (f'pdfcat에 있는 {NAME} 논문에서 ImageNet localization의 test top-5 localization error는?', ['9.0']),
      (f'pdfcat에 있는 {NAME} 논문 전체 내용으로 객관식 퀴즈 30문제를 만들어 줘. 문제마다 보기 4개, 정답, 3줄 해설을 붙여 줘.', [])]

c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-pdfcat-')), apps=[plugin.app, PP.app, DP.app]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.put('/api/askcat/memory', json={'use': False, 'auto': False})
UID = c.get('/api/core/me').json().get('id', 1)
NODE = plugin.app.core.store.ingest(UID, 'pdfcat', open(PAPER, 'rb').read(), NAME, type='application/pdf')['id']
CALLS = []
_rounds = T.rounds


def _calls(ask, req, *a, **k):
    async def ask_(r):
        CALLS.extend(((tc.get('function') or {}).get('name'), json.dumps((tc.get('function') or {}).get('arguments'), ensure_ascii=False)[:80]) for m in r['messages'][-2:] if m.get('role') == 'assistant' for tc in m.get('tool_calls') or [])
        async for ch in ask(r):
            yield ch
    return _rounds(ask_, req, *a, **k)
T.rounds = _calls


def asked(words):
    chat = 'c' + secrets.token_hex(4)
    c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': 'x', 'model': 'm', 'at': 1}}]}).raise_for_status()
    CALLS.clear(); plugin._recent.clear()
    run, began = 'run-' + secrets.token_hex(6), time.time()
    c.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{MODEL}', 'messages': [{'role': 'user', 'id': 'q0', 'at': int(time.time() * 1000), 'content': words}],
                                     'keep': {'chat': chat, 'turn': {'id': 'a0', 'at': int(time.time() * 1000) + 50}}, 'web': 'off', 'tz': 'Asia/Seoul'}).raise_for_status()
    first, reading, end = None, [], time.time() + 1800
    while time.time() < end:
        st = c.get(f'/api/askcat/chat/{run}').json()
        if st.get('reading') and (not reading or reading[-1][0] != st['reading']):
            reading.append((st['reading'], round(time.time() - began, 1)))
        if st.get('ask'):
            c.post(f'/api/askcat/chat/{run}/answer', json={'card': st['ask']['id'], 'say': 'once'}).raise_for_status()
        if first is None and (st.get('text') or '').strip():
            first = round(time.time() - began, 1)
        if st['done']:
            break
        time.sleep(0.1)
    return {'q': words, 'first': first, 'total': round(time.time() - began, 1), 'calls': list(CALLS), 'reading': reading, 'text': st.get('text') or '', 'error': st.get('error')}


OUT = os.path.abspath(os.environ.get('OUT') or 'real_pdfcat_paper.json')
res = []
for q, want in QS:
    r = asked(q); r['want'] = want; r['got'] = [w for w in want if w in r['text']]; res.append(r)
    open(OUT, 'w').write(json.dumps(res, ensure_ascii=False, indent=1))
    print(f"first={r['first']} total={r['total']} calls={[x[0] for x in r['calls']]} reading={r['reading'][:1] + r['reading'][-1:]} got={r['got']}/{want}\n    {' '.join(r['text'].split())[:240]!r}", flush=True)
os._exit(0)
