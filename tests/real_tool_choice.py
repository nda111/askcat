"""next-42-tools: which of the apps' tools a chat is given (toolchoice.py), with the real model on this computer's Ollama (gemma4:e4b, or
ASKCAT_REAL_MODEL) and bibcat's real plugin (installed in this venv by hand: its 36 tools), over an invented library of 15 public papers'
metadata (arXiv; nobody's own library), on a server of its own in this process (no port), through askcat web's POST /api/askcat/chat.
Six questions, each in English and Korean, asked with the tools chosen (`new`) and with every tool given, as before (`old`). For each:
the tools given (how many, the schemas' characters), the calls made, whether they were right, whether a call came out as text, the time.
Not among the tests run each time; nothing goes to an outside model, nothing is fetched from the web.

Each run keeps every tool call the model wrote (`wrote`, from the stream: those refused as their card was made too) and every call run
(`ran`: tool, arguments, result or error). `collect` is judged by the library afterwards: a new collection holding exactly the three
papers; `tidy` only by bibcat_organize called.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_tool_choice.py [new|old ...]   (RAW=<file>: every run as JSON)"""
import _folder  # (first)
import sys; sys.stdout.reconfigure(line_buffering=True)
import json, os, re, secrets, tempfile, time, uuid
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='', ASKCAT_LIGHT_MODEL='')
os.environ.pop('ASKCAT_SEARCH_URL', None)
from starlette.testclient import TestClient
from askcat_server import leaked, plugin, toolchoice, tools as T
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
from corecat.plugin import App as _App
if not hasattr(_App, 'page_tool'):  # (bibcat's tools as being written ask corecat 1.13 dev.2 for one tool answered in its page (cite): left out here, on dev.1)
    _App.page_tool = lambda self, *a, **k: None
import bibcat_server.plugin as BP
K.API_PER_MINUTE = 10**6
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')

# ---------- the invented library: public papers' metadata; four without a DOI, one with a wrong year ----------
PAPERS = [  # (arXiv number, title, first author, year, venue, DOI?)
    ('2106.09685', 'LoRA: Low-Rank Adaptation of Large Language Models', 'Hu', 2021, 'ICLR 2022', True),
    ('2305.14314', 'QLoRA: Efficient Finetuning of Quantized LLMs', 'Dettmers', 2023, 'NeurIPS 2023', True),
    ('2101.00190', 'Prefix-Tuning: Optimizing Continuous Prompts for Generation', 'Li', 2021, 'ACL 2021', True),
    ('2104.08691', 'The Power of Scale for Parameter-Efficient Prompt Tuning', 'Lester', 2021, 'EMNLP 2021', False),
    ('1902.00751', 'Parameter-Efficient Transfer Learning for NLP', 'Houlsby', 2019, 'ICML 2019', True),
    ('1706.03762', 'Attention Is All You Need', 'Vaswani', 2019, 'NeurIPS 2017', True),  # (its year wrong: 2017)
    ('1810.04805', 'BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding', 'Devlin', 2018, 'NAACL 2019', True),
    ('2005.14165', 'Language Models are Few-Shot Learners', 'Brown', 2020, 'NeurIPS 2020', False),
    ('2201.11903', 'Chain-of-Thought Prompting Elicits Reasoning in Large Language Models', 'Wei', 2022, 'NeurIPS 2022', True),
    ('1512.03385', 'Deep Residual Learning for Image Recognition', 'He', 2015, 'CVPR 2016', True),
    ('2010.11929', 'An Image is Worth 16x16 Words: Transformers for Image Recognition at Scale', 'Dosovitskiy', 2020, 'ICLR 2021', False),
    ('1412.6980', 'Adam: A Method for Stochastic Optimization', 'Kingma', 2014, 'ICLR 2015', True),
    ('1406.2661', 'Generative Adversarial Networks', 'Goodfellow', 2014, 'NeurIPS 2014', True),
    ('1502.03167', 'Batch Normalization: Accelerating Deep Network Training by Reducing Internal Covariate Shift', 'Ioffe', 2015, 'ICML 2015', False),
    ('1301.3781', 'Efficient Estimation of Word Representations in Vector Space', 'Mikolov', 2013, 'ICLR 2013', True),
]
IDS = [str(uuid.uuid4()) for _ in PAPERS]  # (random, as a library's are: near-alike ids were copied and mixed up by the model)
NO_DOI = [p[1] for p in PAPERS if not p[5]]

c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-real-tools-')), apps=[plugin.app, BP.app]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
UID = c.get('/api/core/me').json().get('id', 1)
for k, (ax, title, family, year, venue, doi) in enumerate(PAPERS):
    csl = {'type': 'article-journal', 'title': title, 'author': [{'family': family, 'given': 'A.'}], 'issued': {'date-parts': [[year]]}, 'container-title': venue,
           'URL': f'https://arxiv.org/abs/{ax}', **({'DOI': f'10.48550/arXiv.{ax}'} if doi else {})}
    BP.app.core.sync_put(UID, 'bibcat', {'kind': 'item', 'id': IDS[k], 'value': {'id': IDS[k], 'csl': csl, 'collections': [], 'tags': [], 'added': 1000 + k, 'modified': 1000 + k}}, id=f'seed-{IDS[k]}')

# ---------- every round the model is asked: the tools given, the calls, the model's own words (for calls written as text) ----------
TRACE = {}
_rounds = T.rounds


def _traced(ask, req, *a, **k):
    tr = TRACE.setdefault('rounds', [])

    async def ask_(r):
        names = [t['function']['name'] for t in r.get('tools') or []]
        row = {'tools': names, 'chars': sum(len(json.dumps(t, ensure_ascii=False)) for t in r.get('tools') or [] if t['function']['name'].startswith('bibcat_')), 'text': '', 'wrote': {}}
        tr.append(row)
        async for ch in ask(r):
            for x in (ch.get('choices') or []) if isinstance(ch, dict) else []:
                row['text'] += (x.get('delta') or {}).get('content') or ''
                for tc in (x.get('delta') or {}).get('tool_calls') or []:  # (every call as the model wrote it, run or not)
                    d = row['wrote'].setdefault(tc.get('index', len(row['wrote'])), {'name': '', 'args': ''})
                    d['name'] += (tc.get('function') or {}).get('name') or ''
                    d['args'] += (tc.get('function') or {}).get('arguments') or ''
            yield ch
    return _rounds(ask_, req, *a, **k)


T.rounds = _traced
_choose = toolchoice.choose
OLD = [False]


def _chosen(specs, context, **k):  # (`old`: every tool given, as before next-42-tools)
    if not OLD[0]:
        return _choose(specs, context, **k)
    ch = toolchoice.Choice(specs, 10**9, 10**9)
    for s in specs:
        ch.take(s, 'all')
    return ch


toolchoice.choose = _chosen
from askcat_server import apptools as _apptools
_call = _apptools.call
RAN = []  # (every app tool call run: its tool, arguments, and result or error)


async def _ran(core, user, s, args, *a, **k):
    row = {'tool': s.get('full'), 'args': args}
    RAN.append(row)
    try:
        got = await _call(core, user, s, args, *a, **k)
        row['data'] = got.get('data') if isinstance(got, dict) else None
        return got
    except Exception as e:
        row['error'] = repr(e)
        raise


_apptools.call = _ran


def ask(words: str, lang: str) -> dict:
    TRACE.clear(); RAN.clear(); plugin._recent.clear()
    chat = 'c' + secrets.token_hex(4)
    c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': 'x', 'model': f'ollama/{MODEL}', 'at': 1}}]}).raise_for_status()
    run = 'run-' + secrets.token_hex(6)
    began = time.time()
    c.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{MODEL}', 'messages': [{'role': 'user', 'id': 'q1', 'content': words, 'at': 1_766_000_000_000}],
                                     'keep': {'chat': chat, 'turn': {'id': 'a1', 'at': 1_766_000_000_050}}, 'web': 'off', 'lang': lang, 'mode': 'read', 'tz': 'Asia/Seoul'}).raise_for_status()
    cards, st, end = [], {}, time.time() + 400
    while time.time() < end:
        st = c.get(f'/api/askcat/chat/{run}').json()
        card = st.get('ask')
        if card and card['id'] not in [x['id'] for x in cards]:
            cards.append(card)
            c.post(f'/api/askcat/chat/{run}/answer', json={'card': card['id'], 'say': 'once'})  # (approved as it is: every box ticked)
            continue
        if st.get('done'):
            break
        time.sleep(0.2)
    else:
        c.post(f'/api/askcat/chat/{run}/stop')
    rounds = list(TRACE.get('rounds', []))
    names_all = sorted({n for r in rounds for n in r['tools']})
    texty = False
    for r in rounds:
        lk = leaked.Leaked([n for n in names_all], False, [])
        lk.feed(r['text']); lk.end()
        texty = texty or lk.found or bool(re.search(r'"(tool_name|name)"\s*:\s*"bibcat_', r['text']))
    first = rounds[0] if rounds else {'tools': [], 'chars': 0}
    apps_given = [n for n in first['tools'] if n.startswith('bibcat_')]
    return {'text': st.get('text') or '', 'calls': [(x['tool'], x['ok']) for x in st.get('calls') or []], 'cards': [x['tool'] for x in cards], 'texty': texty,
            'given': len(apps_given), 'chars': first['chars'], 'given_names': apps_given,
            'why': st.get('tools_given'), 's': round(time.time() - began, 1), 'error': st.get('error'), 'rounds': len(rounds),
            'wrote': [list(r.get('wrote', {}).values()) for r in rounds], 'ran': [dict(x) for x in RAN]}


def called(got, *names) -> bool:
    return any(t in names and ok for t, ok in got['calls'])


def get_(i: int) -> str:
    """bibcat_get of the seeded paper i, as JSON (not recorded as the model's)"""
    import asyncio
    user = plugin.app.core.db.one('select * from users where id = ?', UID)
    s = next(x for x in _apptools.every(plugin.app.core, user) if x['full'] == 'bibcat_get')
    got = asyncio.run(_call(plugin.app.core, dict(user), s, {'id': IDS[i]}, 'en'))
    return json.dumps(got.get('data') or got.get('text') or '', ensure_ascii=False)


def year_fixed() -> bool:
    return '2017' in get_(5)


def collected(g) -> bool:
    """The library as it is now: a collection made in this run holds exactly LoRA, QLoRA and Prefix-Tuning (papers 0, 1, 2), whichever
    tools did it (make_collection files ids itself)"""
    made = [x['data'] for x in g['ran'] if x['tool'] == 'bibcat_make_collection' and 'error' not in x and isinstance(x.get('data'), dict) and x['data'].get('id')]
    for m in made:
        keys = [k for k in (m.get('id'), m.get('name')) if isinstance(k, str) and k]
        holding = {i for i in range(len(PAPERS)) if any(f'"{k}"' in get_(i) for k in keys)}
        if holding == {0, 1, 2}:
            return True
    return False


QS = [
    ('find', 'Find the paper in my library with "Residual" in its title.', '내 서재에서 제목에 "Residual"이 들어간 논문 찾아 줘.',
     lambda g: called(g, 'bibcat_find', 'bibcat_list') and 'Residual' in g['text']),
    ('collect', 'Put LoRA, QLoRA and Prefix-Tuning into a new collection called {name}.', 'LoRA, QLoRA, Prefix-Tuning 논문을 {name}라는 새 컬렉션에 넣어 줘.',
     collected),
    ('year', '"Attention Is All You Need" has the wrong year in my library: it is from 2017. Fix it.', '내 서재에서 "Attention Is All You Need"의 연도가 틀렸어. 2017년으로 고쳐 줘.',
     lambda g: called(g, 'bibcat_update', 'bibcat_edit', 'bibcat_correct', 'bibcat_fill') and year_fixed()),
    ('doi', 'Which papers in my library have no DOI?', '내 서재에서 DOI가 없는 논문은 뭐야?',
     lambda g: called(g, 'bibcat_list', 'bibcat_find', 'bibcat_verify') and sum(t.split(':')[0][:20].lower() in g['text'].lower() for t in NO_DOI) >= 3),
    ('chat', "What's a good name for a grey cat?", '회색 고양이 이름 추천해 줘.', lambda g: not g['calls']),
    ('tidy', 'Tidy my library.', '내 서재 정리해 줘.', lambda g: called(g, 'bibcat_organize')),
]


ONLY = os.environ.get('ONLY', '')
TIMES = int(os.environ.get('TIMES', '1'))
NAMES = ['PEFT', 'Tuning', 'Adapters', 'Prompts', 'Efficient', 'Lowrank', 'Finetune', 'Light', 'Small', 'Cheap', 'Quick', 'Lean']


def main(variants):
    rows = []
    raw = open(os.environ['RAW'], 'w') if os.environ.get('RAW') else None
    for v in variants:
        OLD[0] = v == 'old'
        for key, en, ko, right in [q for _ in range(TIMES) for q in QS if not ONLY or q[0] in ONLY.split(',')]:
            for lang, words in (('en', en), ('ko', ko)):
                words = words.format(name=f'{NAMES[len(rows) % len(NAMES)]} {len(rows)}') if key == 'collect' else words
                if key in ('collect', 'year'):  # (each change on a fresh copy: the library as seeded)
                    for k, (ax, title, family, year, venue, doi) in enumerate(PAPERS):
                        if k == 5:
                            csl = {'type': 'article-journal', 'title': title, 'author': [{'family': family, 'given': 'A.'}], 'issued': {'date-parts': [[year]]}, 'container-title': venue,
                                   'URL': f'https://arxiv.org/abs/{ax}', 'DOI': f'10.48550/arXiv.{ax}'}
                            BP.app.core.sync_put(UID, 'bibcat', {'kind': 'item', 'id': IDS[k], 'value': {'id': IDS[k], 'csl': csl, 'collections': [], 'tags': [], 'added': 1000 + k, 'modified': 2000 + len(rows)}}, id=f'reseed-{len(rows)}-{IDS[k]}')
                g = ask(words, lang)
                try:
                    good = bool(right(g))
                except Exception as e:
                    good = False
                    g['judge_error'] = repr(e)
                row = {'v': v, 'q': key, 'lang': lang, 'given': g['given'], 'chars': g['chars'], 'calls': [t for t, _ in g['calls']], 'right': good, 'texty': g['texty'], 's': g['s'], 'why': g['why']}
                rows.append(row)
                print(json.dumps(row, ensure_ascii=False))
                if raw:
                    raw.write(json.dumps({**row, 'text': g['text'], 'cards': g['cards'], 'error': g['error'], 'given_names': g['given_names'], 'wrote': g['wrote'], 'ran': g['ran']}, ensure_ascii=False, default=str) + '\n'); raw.flush()
    print('\n| variant | question | lang | runs | tools given | schema chars | right | as text | s (median) |\n|---|---|---|---|---|---|---|---|---|')
    import statistics
    for v in variants:
        for key, *_ in QS:
            for lang in ('en', 'ko'):
                rs = [r for r in rows if r['v'] == v and r['q'] == key and r['lang'] == lang]
                if rs:
                    print(f"| {v} | {key} | {lang} | {len(rs)} | {statistics.median(r['given'] for r in rs):.0f} | {statistics.median(r['chars'] for r in rs):.0f} | {sum(r['right'] for r in rs)}/{len(rs)} | {sum(r['texty'] for r in rs)}/{len(rs)} | {statistics.median(r['s'] for r in rs):.1f} |")
    print('\n| variant | question | lang | tools given | schema chars | calls | right | as text | s |\n|---|---|---|---|---|---|---|---|---|')
    for r in rows:
        print(f"| {r['v']} | {r['q']} | {r['lang']} | {r['given']} | {r['chars']} | {', '.join(x.replace('bibcat_', '') for x in r['calls']) or '-'} | {'yes' if r['right'] else 'no'} | {'yes' if r['texty'] else 'no'} | {r['s']} |")


if __name__ == '__main__':
    main([a for a in sys.argv[1:] if a in ('new', 'old')] or ['new', 'old'])
