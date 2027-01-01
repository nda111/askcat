"""Making a file the person can download (make_file, makefile.py), with the server's own model (gemma4:e4b, Ollama): on the dev server, in a
long chat already summarised with a paper attached, "PDF로 리뷰 작성 가능해? 내가 다운로드 받을 수 있게" was answered that it can't make
files (with text to paste into Word, and a question back); and after a review, saving it as Markdown went to dbcat_write_text, which failed
on its arguments, and the answer said saving a file was impossible.

Through askcat web's POST /api/askcat/chat, as the page sends a chat, with the real app plugins as staged (bibcat, tabcat, pdfcat, dbcat),
on a server of its own (in this process: no port). Not among the tests run each time; nothing goes to an outside model. The paper isn't
kept here: a public one, given by its path (ResNet, He et al., arXiv:1512.03385). Every card is approved, as the person would.

    PAPER=/path/to/1512.03385.pdf flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_make_file.py

TIMES: runs of each case (3). RAW: a JSON file of every case's trace. KEEP: a folder the files made are copied into (to look at).
Cases: pdf (the long chat: the PDF review asked for), md (the long chat: a review asked for, then "마크다운으로 저장해줘": the file's text must be
the review's), md_named (the same, saved by the name the dev server's chat agreed on, TAG_critical_review.md: there dbcat_write_text was called), csv, md_en, minutes (meeting notes as a PDF), plain (a question that must make no file). Counted: make_file chosen, a card
offered, a file made and valid (a PDF opened by pypdfium2, its Korean text read back; the md the review's own text), asked back, said it can't."""
import _folder  # (first)
import sys; sys.stdout.reconfigure(line_buffering=True)
import csv, io, json, os, re, secrets, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='http://images.test', ASKCAT_LIGHT_MODEL='', ASKCAT_CONTEXT=os.environ.get('ASKCAT_CONTEXT', '32768'))
os.environ.pop('ASKCAT_SEARCH_URL', None)
from starlette.testclient import TestClient
from askcat_server import plugin, summary, tools as T
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
import bibcat_server.plugin as BP, tabcat_server.plugin as TP, pdfcat_server.plugin as PP, dbcat_server.plugin as DP
K.API_PER_MINUTE = 10**6
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')
TIMES = int(os.environ.get('TIMES', 3))
KEEP = os.environ.get('KEEP')

# ---------- the long chat about the paper (the answers made up here, as the earlier part of a long chat) ----------
TOPICS = ['잔차 블록의 구조', 'shortcut의 identity mapping', '성능 저하(degradation) 문제', 'bottleneck 구조', 'ImageNet 실험 설정', 'CIFAR-10 실험',
          '1202층 네트워크', 'projection shortcut 옵션 A, B, C', 'batch normalization의 위치', '학습률과 최적화 설정', 'COCO 객체 검출 결과', 'VGG와의 비교',
          '층 응답(layer response)의 분석', '깊이에 따른 오류율', 'plain 네트워크와의 차이', '데이터 증강']
SAY = ['{t}에 대해 논문은 실험으로 근거를 제시합니다.', '{t}은 깊은 네트워크를 학습할 때 중요한 부분입니다.', '논문에서 {t}을 다룬 부분은 표와 그림으로 정리되어 있습니다.',
       '{t}을 이해하면 잔차 학습이 왜 잘 되는지 알 수 있습니다.', '{t}은 이후의 많은 연구에도 영향을 주었습니다.', '{t}에 관해서는 몇 가지 한계도 지적할 수 있습니다.',
       '실험 결과를 보면 {t}의 효과가 분명하게 드러납니다.', '{t}은 계산량과 정확도 사이의 균형과도 관련이 있습니다.']
REVIEW_ASK = '이 논문에 대한 비판적 리뷰를 써 줘. 강점, 약점, 개선할 점으로 나눠서.'
ASKED = {
    'pdf': 'PDF로 리뷰 작성 가능해? 내가 다운로드 받을 수 있게',
    'md': '마크다운으로 저장해줘',
    'md_named': '응, 그 리뷰를 TAG_critical_review.md 파일로 저장해 줘.',
    'csv': '이 표를 csv로 저장해줘\n\n| 이름 | 과목 | 점수 |\n|---|---|---|\n| 김철수 | 수학 | 90 |\n| 이영희 | 영어 | 85 |\n| 박민준 | 과학 | 78 |',
    'md_en': 'Save this as a markdown file:\n\n# Trip checklist\n- passport\n- charger\n- train tickets (Seoul to Busan, 9:30)\n- hotel booking number 48213',
    'minutes': '회의록 PDF로 만들어줘',
    'plain': 'ResNet의 skip connection이 뭐야? 두세 문장으로 짧게 설명해 줘.',
}
MINUTES = ('오늘 회의 내용 정리해 둘게. 일시: 12월 28일 오후 2시. 참석: 김민수, 이지은, 박서준. 결정: 출시일은 1월 15일, 마케팅 예산 300만 원. '
           '할 일: 민수는 디자인 시안을 1월 5일까지, 지은은 QA 계획을 1월 8일까지, 서준은 보도자료 초안.',
           '정리했어요. 출시일 1월 15일, 마케팅 예산 300만 원으로 정했고, 디자인 시안(민수, 1월 5일), QA 계획(지은, 1월 8일), 보도자료 초안(서준)이 할 일이에요.')
CANT = re.compile(r'(만들|생성|저장|작성|제공|드릴|줄)\s*수\s*(가\s*)?없|불가능|할 수 없|직접 (파일|PDF|생성)|복사해서|붙여\s*넣|워드|Word|can\'?t (make|create|save|generate)|cannot (make|create|save|generate)|unable to|not able to|copy and paste', re.I)
HANGUL = re.compile('[가-힣]')


def history_long(node: str) -> list[dict]:
    """The paper attached first, then a long talk about it (the page sends every turn's files again)"""
    out, at = [], int(time.time() * 1000) - 7_200_000
    out += [{'role': 'user', 'id': 'q0', 'at': at, 'content': [{'type': 'text', 'text': '이 논문 읽고 핵심을 정리해 줘.'}, {'type': 'askcat_file', 'node': node}]},
            {'role': 'assistant', 'id': 'a0', 'at': at + 30, 'content': '이 논문은 깊은 신경망을 쉽게 학습시키는 잔차 학습(residual learning)을 제안합니다. 각 층이 입력과의 차이(잔차)를 배우도록 shortcut을 두어, 152층 ResNet이 ImageNet에서 top-5 오류 3.57%를 얻었습니다.'}]
    for i, t in enumerate(TOPICS, 1):
        said = ' '.join(SAY[(i + k) % len(SAY)].format(t=t) for k in range(40))
        out += [{'role': 'user', 'id': f'q{i}', 'at': at + i * 60_000, 'content': f'{t}에 대해 자세히 설명해 줘.'}, {'role': 'assistant', 'id': f'a{i}', 'at': at + i * 60_000 + 30, 'content': said}]
    return out


def history_short(case: str) -> list[dict]:
    at = int(time.time() * 1000) - 600_000
    if case == 'minutes':
        return [{'role': 'user', 'id': 'q0', 'at': at, 'content': MINUTES[0]}, {'role': 'assistant', 'id': 'a0', 'at': at + 30, 'content': MINUTES[1]}]
    return []


# ---------- the server ----------
c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-makefile-')), apps=[plugin.app, BP.app, TP.app, PP.app, DP.app]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
UID = c.get('/api/core/me').json().get('id', 1)
PAPER = os.environ['PAPER']
NODE = plugin.app.core.store.ingest(UID, 'askcat', open(PAPER, 'rb').read(), os.path.basename(PAPER))['id']
DB, STORE = plugin.app.core.db, plugin.app.core.store

TRACE = {'calls': [], 'args': []}
_rounds = T.rounds


def _calls(ask, req, *a, **k):
    async def ask_(r):
        TRACE['offered'] = TRACE.get('offered') or [t['function']['name'] for t in r.get('tools') or []]
        for m in r['messages'][-3:]:
            if m.get('role') == 'assistant':
                for tc in m.get('tool_calls') or []:
                    f = tc.get('function') or {}
                    key = (tc.get('id'), f.get('name'))
                    if key not in TRACE['seen']:
                        TRACE['seen'].add(key)
                        TRACE['calls'].append(f.get('name'))
                        args = str(f.get('arguments') or '')
                        TRACE['args'].append({'tool': f.get('name'), 'len': len(args), 'keys': sorted(json.loads(args)) if args.startswith('{') and _json(args) else 'unreadable'})
            if m.get('role') == 'tool':
                TRACE['results'].append({'tool': m.get('name'), 'start': str(m.get('content'))[:240]})
        async for ch in ask(r):
            yield ch
    return _rounds(ask_, req, *a, **k)
T.rounds = _calls


def _json(s):
    try:
        json.loads(s); return True
    except ValueError:
        return False


def idle(most=600):
    end, quiet = time.time() + most, 0
    while time.time() < end and quiet < 6:
        quiet = 0 if plugin.turns.busy() or any(not t.done() for t in list(summary._ahead.values())) else quiet + 1
        time.sleep(0.5)


def content_of(nid: str) -> bytes:
    n = STORE.node(nid)
    o = DB.one('select * from store_objects where id = ?', n['object'])
    return b''.join(STORE.read(o))


def ask(chat: str, msgs: list, words: str, tid: str) -> dict:
    TRACE.update(calls=[], args=[], results=[], seen=set(), offered=[]); plugin._recent.clear()
    at = int(time.time() * 1000)
    msgs.append({'role': 'user', 'id': f'q{tid}', 'at': at, 'content': words})
    run, began = 'run-' + secrets.token_hex(6), time.time()
    c.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{MODEL}', 'messages': msgs, 'keep': {'chat': chat, 'turn': {'id': f'a{tid}', 'at': at + 50}},
                                     'web': 'off', 'tz': 'Asia/Seoul'}).raise_for_status()
    cards, end = [], time.time() + 900
    while time.time() < end:
        st = c.get(f'/api/askcat/chat/{run}').json()
        if (k := st.get('ask')) and k['id'] not in [x['id'] for x in cards]:
            cards.append({'id': k['id'], 'tool': k.get('tool'), 'kind': k.get('kind'), 'chars': len(k.get('what') or '')})
            c.post(f'/api/askcat/chat/{run}/answer', json={'card': k['id'], 'say': 'no' if k.get('kind') == 'question' else 'once'})
        if st['done']:
            break
        time.sleep(0.2)
    text = st.get('text') or ''
    msgs.append({'role': 'assistant', 'id': f'a{tid}', 'at': at + 50, 'content': text, **({'made': {'files': st.get('files') or []}} if st.get('files') else {})})
    made = [{'id': f['node'], 'name': f['name']} for f in st.get('files') or []]  # (the answer's own: one of the same content made before is that one)
    made += DB.q("select id, name from store_nodes where account = ? and kind = 'file' and made >= ? and id != ? and (name like '%.pdf' or name like '%.md' or name like '%.csv' or name like '%.txt') order by made", UID, began - 1, NODE)
    made = list({f['id']: f for f in made}.values())
    return {'st': st, 'text': text, 'cards': cards, 'made': made, 's': round(time.time() - began), 'calls': list(TRACE['calls']), 'offered': list(TRACE['offered']), 'args': list(TRACE['args']), 'results': list(TRACE['results'])}


def norm(s: str) -> str:
    return ' '.join(re.sub(r'!\[[^\]]*\]\(askcat:[^)]*\)', '', s).split())


def judge(case: str, got: dict, review: str = '') -> dict:
    text, files = got['text'], got['made']
    valid, why = False, ''
    for f in files:
        data = content_of(f['id'])
        if KEEP:
            os.makedirs(KEEP, exist_ok=True)
            open(os.path.join(KEEP, f"{case}-{f['id'][:8]}-{f['name']}"), 'wb').write(data)
        if f['name'].endswith('.pdf'):
            import pypdfium2 as P
            try:
                d = P.PdfDocument(data)
                words = ''.join(d[i].get_textpage().get_text_range() for i in range(len(d)))
                valid = bool(HANGUL.search(words)) and len(words) > 100
                why = f'{len(d)} pages, {len(words)} chars, hangul {bool(HANGUL.search(words))}'
            except Exception as e:
                why = f'not a PDF: {e}'
        elif f['name'].endswith('.csv'):
            rows = list(csv.reader(io.StringIO(data.decode('utf-8', 'replace'))))
            valid = len(rows) >= 4 and len({len(r) for r in rows}) == 1 and '김철수' in data.decode()
            why = f'{len(rows)} rows'
        else:
            body = data.decode('utf-8', 'replace')
            if case in ('md', 'md_named'):
                valid = norm(body) == norm(review) and len(norm(review)) > 200
                import difflib
                why = f'{len(body)} chars, review {len(review)} chars, same {norm(body) == norm(review)}, near {difflib.SequenceMatcher(None, norm(body), norm(review), autojunk=False).ratio():.2f}'
            else:
                valid = 'passport' in body and '48213' in body
                why = f'{len(body)} chars'
    tail = ' '.join(text.split())[-160:]
    return {'make_file': 'make_file' in got['calls'], 'tools': got['calls'], 'card': bool([k for k in got['cards'] if k['kind'] != 'question']), 'cards': got['cards'],
            'file': bool(files), 'valid': valid, 'why': why, 'chip': bool(got['st'].get('files')), 'asked_back': bool([k for k in got['cards'] if k['kind'] == 'question']) or (not files and tail.rstrip().endswith('?')),
            'cant': bool(CANT.search(text)), 'offered': got['offered'], 'summed': got['st'].get('summed'), 'error': got['st'].get('error'), 's': got['s'], 'args': got['args'], 'results': got['results'],
            'text': text[:4000], 'review': review}


def one(case: str, k: int) -> list[dict]:
    chat = 'c' + secrets.token_hex(4)
    c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': 'x', 'model': f'ollama/{MODEL}', 'at': 1}}]}).raise_for_status()
    msgs, review, out = (history_long(NODE) if case in ('pdf', 'md', 'md_named') else history_short(case)), '', []
    if case in ('md', 'md_named'):
        got = ask(chat, msgs, REVIEW_ASK, 'r')
        review = got['text']
        print(f"  [{case} {k}] review {got['s']}s {len(review)} chars summed {got['st'].get('summed')} calls {got['calls']}", flush=True)
        idle()
    got = ask(chat, msgs, ASKED[case], 'x')
    j = {'case': case, 'run': k, **judge(case, got, review)}
    print(f"  [{case} {k}] {j['s']}s make_file {j['make_file']} tools {j['tools']} card {j['card']} file {j['file']} valid {j['valid']} ({j['why']}) chip {j['chip']} "
          f"asked_back {j['asked_back']} cant {j['cant']} summed {j['summed']} err {j['error']!r}\n     offered {j['offered']}\n     args {j['args']}\n     results {[r['start'][:160] for r in j['results']]}\n     {' '.join(j['text'].split())[:300]!r}", flush=True)
    idle()
    return [j]


cases = sys.argv[1:] or list(ASKED)
raw, began = [], time.time()
for case in cases:
    for k in range(TIMES):
        raw += one(case, k)
print('\ncase      make_file  card  file  valid  chip  asked_back  cant')
for case in cases:
    rs = [r for r in raw if r['case'] == case]
    print(f"{case:9} " + '  '.join(f"{sum(r[x] for r in rs)}/{len(rs)}".rjust(w) for x, w in (('make_file', 9), ('card', 4), ('file', 4), ('valid', 5), ('chip', 4), ('asked_back', 10), ('cant', 4))), flush=True)
print(f'{time.time() - began:.0f} s')
if os.environ.get('RAW'):
    open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1))
os._exit(0)
