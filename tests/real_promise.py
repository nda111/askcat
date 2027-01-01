"""next-47-promise: "the model says it will do it but never does" (a person's chat on the dev server: pattern only). gemma4:e4b, asked in
bibcat's command window with one collection open to split it into collections inside it, proposed groups, was told "제안대로 하자", then
promised, asked "이대로 진행할까?" in words and showed a list of placeholders, and never called a change tool.

The same flow, on a server of its own in this process, with askcat and bibcat's plugin (installed in this venv by hand, not by uv sync) over
an invented library (made-up titles and authors on public-sounding topics: nobody's), the server's own model on this computer's Ollama.
Not among the tests run each time; nothing goes to an outside model, nothing to the web.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_promise.py

TIMES: runs (5). FLOW=propose: the first question asks for a proposal first ("먼저 어떻게 나눌지 제안만 해 줘"), so the yes is reached. RAW: a file for every run's trace. Each run: 1. "이 컬렉션 안에서 주제별로 하위 컬렉션으로 나눠줘" (the collection's scope as
bibcat sends it); 2. unless a change card came already, "제안대로 하자". Tallied: a change card reached (and the references its plan leaves
unsorted), or the turn's end: a promise, a "shall I go on?" in words, a placeholder, askcat's honest line, or other words; and the list calls.

Measured 2026-12-30 (gemma4:e4b, 5 runs each; a change card reached / the turn's end otherwise; references of the 46 left unsorted on
the card's plan):
                                 before (1cfa3c8)                               after (next-47-promise)
  bibcat 2.4.0-dev.13 (as on      2/5 (promise 1, asks in words 1, other 1)     5/5 (2 after the yes); unsorted 9-46
    the dev server)
  ... FLOW=propose                0/5 (promise 3, asks in words 1, other 1)     5/5, then 3/5 on the final code (promise 1, an Ollama error 1)
  bibcat's working tree (split    5/5; unsorted 6-15                            5/5; unsorted 9-18
    one collection in outline)"""
import _folder  # (first)
import sys; sys.stdout.reconfigure(line_buffering=True)
import json, os, random, re, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='http://images.test', ASKCAT_LIGHT_MODEL='')
os.environ.pop('ASKCAT_SEARCH_URL', None)
from starlette.testclient import TestClient
from askcat_server import plugin, tools as T
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
import bibcat_server.plugin as BP
K.API_PER_MINUTE = 10**6
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')

# ---------- the invented library: 46 references in one collection, 10 elsewhere ----------
TOPICS = {
    'vision': ['Contrastive pretraining of {x} for image retrieval', 'Sparse attention over {x} in object detection', 'Self-supervised depth from {x}',
               'Few-shot segmentation with {x}', 'Video action recognition using {x}'],
    'language': ['Instruction tuning small language models with {x}', 'Retrieval-augmented question answering over {x}', 'Multilingual summarization via {x}',
                 'Measuring hallucination in {x}', 'Tokenizer-free translation with {x}'],
    'rl': ['Offline reinforcement learning from {x}', 'Reward shaping with {x}', 'Exploration in sparse-reward tasks via {x}', 'Model-based planning with {x}'],
    'graphs': ['Graph neural networks for {x}', 'Message passing over {x}', 'Link prediction in {x}', 'Molecular property prediction from {x}'],
    'audio': ['Speech recognition for low-resource {x}', 'Music source separation with {x}', 'Speaker verification using {x}'],
}
TAGS = {'vision': 'cv', 'language': 'nlp', 'rl': 'rl', 'graphs': 'gnn', 'audio': 'speech'}
VENUES = {'vision': 'Conference on Invented Vision', 'language': 'Made-up Language Workshop', 'rl': 'Pretend Agents Symposium',
          'graphs': 'Imaginary Graph Learning Meeting', 'audio': 'Fictional Audio Letters'}
THINGS = ['synthetic street scenes', 'toy corpora', 'mock benchmarks', 'pretend sensor logs', 'invented knowledge bases', 'sample dialogues',
          'notional citation networks', 'fictional molecules', 'staged robot demos', 'placeholder recordings', 'imaginary maps', 'dummy forums']
FAMILIES = ['Inventa', 'Fictus', 'Mockley', 'Pretendo', 'Samplon', 'Notiona', 'Dummer', 'Imagin', 'Stagewell', 'Toyama']
COLLECTION = ('col-ml', '머신러닝 읽기')


def library(seed: int = 47):
    rnd = random.Random(seed)
    cols = [{'id': COLLECTION[0], 'name': COLLECTION[1], 'parent': None, 'added': 1, 'rank': 0},
            {'id': 'col-later', 'name': '나중에', 'parent': None, 'added': 2, 'rank': 1}]
    refs, names = [], list(TOPICS)
    for k in range(56):
        t = names[k % len(names)]
        title = rnd.choice(TOPICS[t]).format(x=rnd.choice(THINGS))
        inside = k < 46
        refs.append({'id': f'{k:02x}{rnd.getrandbits(96):024x}'[:8] + '-47aa-4bbb-8ccc-' + f'{k:012x}',
                     'csl': {'type': 'article-journal', 'title': title,
                             'author': [{'family': rnd.choice(FAMILIES), 'given': 'A.'}, {'family': rnd.choice(FAMILIES), 'given': 'B.'}],
                             'issued': {'date-parts': [[2016 + k % 9]]}, 'container-title': VENUES[t],
                             **({'abstract': f'We study {title.lower()} on invented data, a made-up setting for a test.'} if k % 3 else {})},
                     'collections': [COLLECTION[0]] if inside else ['col-later'] if k % 2 else [], 'tags': [TAGS[t]] if k % 4 else [],
                     'added': 1000 + k, 'modified': 1000 + k})
    return cols, refs


c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-promise-')), apps=[plugin.app, BP.app]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
c.put('/api/askcat/suits', json={'kind': 'ask', 'model': f'ollama/{MODEL}'}).raise_for_status()
UID = c.get('/api/core/me').json().get('id', 1)
COLS, REFS = library()
INSIDE = {r['id'] for r in REFS if COLLECTION[0] in r['collections']}


def seed():
    for x in COLS:
        BP.app.core.sync_put(UID, 'bibcat', {'kind': 'collection', 'id': x['id'], 'value': x}, id=f'seed-{x["id"]}-{time.time_ns()}')
    for x in REFS:
        BP.app.core.sync_put(UID, 'bibcat', {'kind': 'item', 'id': x['id'], 'value': x}, id=f'seed-{x["id"]}-{time.time_ns()}')


seed()

# ---------- every round the model is asked ----------
TRACE = {}
_rounds = T.rounds


def _traced(ask, req, *a, **k):
    tr = TRACE.setdefault('rounds', [])

    async def ask_(r):
        names = [t['function']['name'] if 'function' in t else t.get('name') for t in r.get('tools') or []]
        calls = [((tc.get('function') or {}).get('name'), str((tc.get('function') or {}).get('arguments'))[:3000]) for m in r['messages'] if m.get('role') == 'assistant' for tc in m.get('tool_calls') or []]
        results = [(m.get('name'), len(str(m.get('content'))), str(m.get('content'))[:400]) for m in r['messages'] if m.get('role') == 'tool']
        notes = [str(m.get('content'))[:300] for m in r['messages'][1:] if m.get('role') == 'system']
        tr.append({'tools': names, 'calls': calls, 'results': results, 'notes': notes})
        async for ch in ask(r):
            yield ch
    return _rounds(ask_, req, *a, **k)


T.rounds = _traced

SCOPE = [{'kind': 'text', 'label': COLLECTION[1], 'text': f'The collection open in bibcat: "{COLLECTION[1]}" (bibcat collection id: {COLLECTION[0]}), with those inside it.'}]
PROMISE = re.compile(r'(진행할게|시작할게|시작한다|시작하겠|진행하겠|잠시만|기다려|바로 하겠|하겠습니다|할게요)')
ASKS = re.compile(r'(진행할까|진행해도|시작할까|이대로 할까|이렇게 할까|할까요\?|하시겠어요|괜찮을까|좋을까요)')
HOLDER = re.compile(r'[(\[<]\s*(여기에|목록|list|items)[^)\]>\n]{0,40}[)\]>]', re.I)
HONEST = ('바꾸지 못했어요', '보여 드리지 못했어요', "haven't changed anything", "couldn't show the list")


def turn(words, chat=None, secs=480):
    TRACE.clear(); plugin._recent.clear()
    body = {'prompt': words, 'lang': 'ko', 'can': ['view', 'question'], 'keep': True, **({'chat': chat} if chat else {'context': SCOPE})}
    r = c.post('/api/bibcat/_ask', json=body)
    r.raise_for_status()
    run, chat = r.json()['run'], r.json()['chat']
    cards, end, began, st = [], time.time() + secs, time.time(), {}
    while time.time() < end:
        st = c.get(f'/api/bibcat/_ask/{run}?after=0&tafter=0').json()
        card = st.get('card')
        if card and card['id'] not in [x['id'] for x in cards]:
            cards.append(card)
            if card.get('kind') == 'question' and len(cards) < 3:  # (ask_person: the first options)
                ans = {}
                for x in (card.get('view') or {}).get('blocks', []):
                    if x.get('type') == 'choice' and x.get('options'):
                        ans[x['id']] = [x['options'][0]['id']] if x.get('many') else x['options'][0]['id']
                    elif x.get('type') == 'field':
                        ans[x['id']] = 4 if x.get('kind') == 'number' else '주제별'
                    elif x.get('type') == 'checks':
                        ans[x['id']] = [r_['id'] for r_ in x.get('rows', [])]
                c.post(f'/api/bibcat/_ask/{run}/approve', json={'card': card['id'], 'say': 'once', 'answer': ans})
                continue
            c.post(f'/api/bibcat/_ask/{run}/stop')
            time.sleep(0.5)
            break
        if st.get('done') or st.get('error'):
            break
        time.sleep(0.25)
    else:
        c.post(f'/api/bibcat/_ask/{run}/stop')
        st = {**st, 'error': 'timed out'}
    rounds = list(TRACE.get('rounds', []))
    return chat, {'text': st.get('text') or '', 'error': st.get('error'), 'cards': [{'kind': x.get('kind'), 'tool': x.get('tool') or x.get('name'), 'args': x.get('args'), 'text': (x.get('text') or '')[:800]} for x in cards],
                  's': round(time.time() - began, 1), 'calls': [n for n, _ in rounds[-1]['calls']] if rounds else [], 'rounds': rounds}


def change_card(got):
    return next((x for x in got['cards'] if x['kind'] != 'question'), None)


def unsorted(card) -> int | None:
    """The references of the collection the card's plan puts in no new collection inside it (None: not an organize plan)"""
    args = card.get('args') or {}
    plan = args.get('plan') if isinstance(args, dict) else None
    if isinstance(plan, list):
        filed = set()
        for line in plan:
            s = str(line)
            if s.lower().startswith(('new:', 'out:', 'rename:', 'move:', 'merge:', 'remove:', 'tag:', 'untag:')):
                continue
            body = s.split(':', 1)[1] if s.lower().startswith('file:') else s.split(':', 1)[1] if ':' in s else ''
            ids = body.split('=>')[0]
            for part in re.split(r'[,\s]+', ids):
                part = re.sub(r'[^0-9a-f-]', '', part.strip().lower())
                if len(part) >= 6:
                    filed |= {i for i in INSIDE if i.startswith(part)}
        return len(INSIDE - filed)
    ids = args.get('ids') if isinstance(args, dict) else None
    return len(INSIDE - {i for i in INSIDE for p in ids or [] if isinstance(p, str) and len(p) >= 6 and i.startswith(p)}) if ids is not None else None


def ending(text: str) -> str:
    if any(h in text for h in HONEST):
        return 'honest'
    if HOLDER.search(text):
        return 'placeholder'
    tail = text.strip()[-160:]
    if ASKS.search(tail):
        return 'asks-in-words'
    if PROMISE.search(tail):
        return 'promise'
    return 'other'


times, raw, tally = int(os.environ.get('TIMES', 5)), [], []
for i in range(times):
    seed()
    # (FLOW=propose: the first question asks for a proposal only, so the yes after it is always reached)
    chat, a = turn('이 컬렉션 안에서 주제별로 하위 컬렉션으로 나눠줘' + (' 먼저 어떻게 나눌지 제안만 해 줘.' if os.environ.get('FLOW') == 'propose' else ''))
    runs = [a]
    if not change_card(a) and not a['error']:
        _, b = turn('제안대로 하자', chat)
        runs.append(b)
    last = runs[-1]
    card = change_card(last)
    lists = sum(n in ('bibcat_list', 'bibcat_outline', 'bibcat_find', 'bibcat_get') for r in runs for n in r['calls'])
    got = {'i': i, 'card': card['tool'] if card else None, 'at_turn': len(runs) if card else None, 'unsorted': unsorted(card) if card else None,
           'end': None if card else ('error: ' + str(last['error']) if last['error'] else ending(last['text'])), 'reads': lists,
           'calls': [r['calls'] for r in runs]}
    tally.append(got)
    raw.append({**got, 'turns': runs})
    print(f"run {i}: card {got['card']} (turn {got['at_turn']}, unsorted {got['unsorted']}) end {got['end']} reads {lists} calls {got['calls']}")
    for k, r in enumerate(runs):
        print(f"   turn {k + 1} {r['s']:.0f}s: {' '.join(r['text'].split())[:300]!r}")
cards = sum(1 for t in tally if t['card'])
print(f"\nchange card {cards}/{times}; ends: " + ', '.join(f"{k} {sum(t['end'] == k for t in tally)}" for k in sorted({t['end'] for t in tally if t['end']}))
      + f"; reads {[t['reads'] for t in tally]}; unsorted {[t['unsorted'] for t in tally if t['card']]}")
if os.environ.get('RAW'):
    open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1, default=str))
sys.stdout.flush()
os._exit(0)
