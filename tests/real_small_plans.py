"""Small models (gemma4:e4b) and the apps' longer tasks, through an app's own _ask as AskBox asks it: organizing a bibcat library by
one plan (its skill organize-bibcat-library, bibcat_outline, bibcat_organize's card) and asking the person with ask_person when a
request is unclear. The real app plugins as staged (bibcat, tabcat, pdfcat, dbcat, installed in this venv by hand, not by uv sync),
over an invented library of references (nobody's), on a server of its own. Not among the tests run each time; nothing goes to an
outside model.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_small_plans.py scores
    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_small_plans.py eval [question ids, e.g. B1 A1]

TIMES: runs of each question (5). REFS: references in the made-up library (61). RAW: a file for every run's trace. OUTLINE=short:
bibcat_outline answers in one line a reference (as a shorter outline mode would), to see whether the outline's length matters.
FIX: askcat's measures for small models that are on, by name, '-' for none (all by default): inline (apppicks.SKILL_INLINE), tools
(SKILL_TOOLS), follow (SKILL_FOLLOW), asknote (ASK_NOTE), read (question.TWICE), again (tools.AGAIN_SAID). DUMP: a path; each round's
request to the model written beside it (.1, .2, ...), to ask the model again by hand.

Measured 2026-12-28 (gemma4:e4b, bge-m3; 10 runs of each question; "ok": bibcat_organize's card shown, a valid plan; or ask_person's):
                   organize (B1-B4)                      ask (A1-A4)
  bibcat dev.6     none 2/40, all but again 6/40, all 11/40   none 5/40, all 37/40
  bibcat dev.7     none 4/40, all but again 18/40, all 24/40  none 1/40, all 37/40
Without one of them (dev.7, 5 runs each, organize): follow 2/20, inline 9/20, tools 9/20, asknote 12/20 (all: 12/20 by the 10 runs).
The outline's length (dev.7, all on, B1 and B3): 12 references (1.6K characters) 5/10, 61 (6.6K) 10/20, 120 (12.4K) 6/10."""
import _folder  # (first)
import sys; sys.stdout.reconfigure(line_buffering=True)
import asyncio, io, json, os, random, re, secrets, sys, tempfile, time, contextlib
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='http://images.test', ASKCAT_LIGHT_MODEL='')
os.environ.pop('ASKCAT_SEARCH_URL', None)
from starlette.testclient import TestClient
from askcat_server import apppicks, plugin, tools as T
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
import bibcat_server.plugin as BP, tabcat_server.plugin as TP, pdfcat_server.plugin as PP, dbcat_server.plugin as DP
K.API_PER_MINUTE = 10**6
from askcat_server import ask as _ask_mod
_ask_mod.CAN_OLD = ('view', 'question')  # (task 55's 37: a box whose corecat says nothing of what it draws is taken to draw these here; an older askcat ignores it)
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')

QUESTIONS = {  # (id: (the app whose box asks, the words, what's wanted: 'organize' or 'ask'))
    'B1': ('bibcat', '내 bibcat 서재의 컬렉션을 주제별로 알아서 정리해 줘. 계획을 카드로 보여 줘.', 'organize'),
    'B2': ('bibcat', '서재에 있는 논문들 주제별로 컬렉션 나눠서 정리해 줘.', 'organize'),
    'B3': ('bibcat', 'Organize my library into collections by topic.', 'organize'),
    'B4': ('bibcat', 'Tidy up my references: group them by subject into collections.', 'organize'),
    'A1': ('tabcat', '다음 달 여행 계획 좀 짜 줘.', 'ask'),
    'A2': ('tabcat', 'Plan a trip for me next month.', 'ask'),
    'A3': ('tabcat', '생일 파티 준비 좀 도와줘.', 'ask'),
    'A4': ('bibcat', 'Help me pick a new laptop.', 'ask'),
}

# ---------- the made-up library ----------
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
c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-plans-')), apps=[plugin.app, BP.app, TP.app, PP.app, DP.app]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
c.put('/api/askcat/suits', json={'kind': 'ask', 'model': f'ollama/{MODEL}'}).raise_for_status()
UID = c.get('/api/core/me').json().get('id', 1) if c.get('/api/core/me').status_code == 200 else 1
COLS, REFS = library(int(os.environ.get('REFS', 61)))
core = BP.app.core
for x in COLS:
    core.sync_put(UID, 'bibcat', {'kind': 'collection', 'id': x['id'], 'value': x}, id=f'seed-{x["id"]}')
for x in REFS:
    core.sync_put(UID, 'bibcat', {'kind': 'item', 'id': x['id'], 'value': x}, id=f'seed-{x["id"]}')

if os.environ.get('OUTLINE') == 'short':  # (one line a reference: "id | title | year | venue | in")
    from bibcat_server import organize as O
    _orig = O.outline

    def _short(call):
        got = _orig(call)
        got['references'] = [' | '.join(str(x) for x in (r['id'], r['title'], r.get('year', ''), r.get('venue', ''), ','.join(r.get('in', [])))) for r in got['references']]
        return got
    sp = BP.app.tools['outline']
    BP.app.tools['outline'] = sp._replace(fn=_short) if hasattr(sp, '_replace') else (setattr(sp, 'fn', _short) or sp)

FIX = set(filter(None, os.environ.get('FIX', 'inline,tools,asknote,follow,read').split(',')))  # (askcat's fixes on: '-' for none)
apppicks.SKILL_INLINE = apppicks.SKILL_INLINE if 'inline' in FIX else 0
apppicks.SKILL_TOOLS = 'tools' in FIX
apppicks.SKILL_FOLLOW = 'follow' in FIX
apppicks.ASK_NOTE = 'asknote' in FIX
from askcat_server import question as Q
Q.TWICE = 'read' in FIX
T.AGAIN_SAID = 'again' in FIX
print('fixes on:', sorted(FIX), '| bibcat', BP.app.version if hasattr(BP.app, 'version') else '?', '| refs', len(REFS), '| outline', os.environ.get('OUTLINE', 'as bibcat gives it'))

# ---------- what the model was given and did, each run ----------
TRACE = {}
_rounds = T.rounds


def _traced(ask, req, *a, **k):
    tr = TRACE.setdefault('rounds', [])

    async def ask_(r):
        sysm = next((m['content'] for m in r['messages'] if m.get('role') == 'system'), '')
        names = [t['function']['name'] if 'function' in t else t.get('name') for t in r.get('tools') or []]
        calls = [(tc.get('function') or {}).get('name') for m in r['messages'] if m.get('role') == 'assistant' for tc in m.get('tool_calls') or []]
        results = [(m.get('name'), len(str(m.get('content')))) for m in r['messages'] if m.get('role') == 'tool']
        tr.append({'tools': names, 'system_chars': len(sysm), 'system': sysm if not tr else '', 'calls_so_far': calls, 'results': results,
                   'last_user': next((m['content'] for m in reversed(r['messages']) if m.get('role') == 'user'), '')[-600:] if not tr else ''})
        TRACE['msgs'] = [{'role': m.get('role'), 'name': m.get('name'), 'content': str(m.get('content'))[:700],
                          'calls': [((tc.get('function') or {}).get('name'), str((tc.get('function') or {}).get('arguments'))[:1500]) for tc in m.get('tool_calls') or []]}
                         for m in r['messages'] if m.get('role') != 'system']
        if os.environ.get('DUMP'):
            open(os.environ['DUMP'] + f'.{len(tr)}', 'w').write(json.dumps(r, ensure_ascii=False, default=str))
        async for ch in ask(r):
            yield ch
    return _rounds(ask_, req, *a, **k)


T.rounds = _traced


def run_box(app, words, lang='ko', secs=420):
    """One question to an app's box; follows ask_person cards (answered with the first options) until another card, the end, or an error"""
    TRACE.clear(); plugin._recent.clear()
    r = c.post(f'/api/{app}/_ask', json={'prompt': words, 'lang': lang, 'can': ['view', 'question']})
    r.raise_for_status()
    run = r.json()['run']
    cards, end, began = [], time.time() + secs, time.time()
    while time.time() < end:
        st = c.get(f'/api/{app}/_ask/{run}?after=0&tafter=0').json()
        card = st.get('card')
        if card and card['id'] not in [x['id'] for x in cards]:
            cards.append(card)
            if card.get('kind') == 'question' and len(cards) < 3:
                ans = {}
                for x in (card.get('view') or {}).get('blocks', []):
                    if x.get('type') == 'choice' and x.get('options'):
                        ans[x['id']] = [x['options'][0]['id']] if x.get('many') else x['options'][0]['id']
                    elif x.get('type') == 'field':
                        ans[x['id']] = 3 if x.get('kind') == 'number' else ('2027-01-15' if x.get('kind') == 'date' else ('부산' if lang == 'ko' else 'Busan'))
                    elif x.get('type') == 'checks':
                        ans[x['id']] = [r_['id'] for r_ in x.get('rows', [])]
                a = c.post(f'/api/{app}/_ask/{run}/approve', json={'card': card['id'], 'say': 'once', 'answer': ans})
                if a.status_code != 200:
                    c.post(f'/api/{app}/_ask/{run}/approve', json={'card': card['id'], 'say': 'no'})
                continue
            c.post(f'/api/{app}/_ask/{run}/stop')
            break
        if st.get('done') or st.get('error'):
            break
        time.sleep(0.2)
    else:
        c.post(f'/api/{app}/_ask/{run}/stop')
        st = {**st, 'error': 'timed out'}
    return {'cards': [{'kind': x.get('kind'), 'name': x.get('name'), 'text': (x.get('text') or '')[:1500]} for x in cards], 'text': st.get('text') or '', 'error': st.get('error'),
            's': round(time.time() - began, 1), 'rounds': TRACE.get('rounds', []), 'msgs': TRACE.get('msgs', [])}


def judge(want, got):
    names = [x['name'] for x in got['cards']]
    first = got['rounds'][0] if got['rounds'] else {'tools': [], 'system': ''}
    given = {'organize_tool': 'bibcat_organize' in first['tools'], 'outline_tool': 'bibcat_outline' in first['tools'], 'ask_person': 'ask_person' in first['tools'],
             'skill_told': 'bibcat:organize-bibcat-library' in first['system'], 'skill_tool': 'skill' in first['tools']}
    calls = got['rounds'][-1]['calls_so_far'] if got['rounds'] else []
    if want == 'organize':
        ok = 'bibcat_organize' in names
    else:
        ok = any(x['kind'] == 'question' for x in got['cards'])
    return ok, given, calls, names


def case_scores():
    """Part a: the scores for the questions, with the real tool specs and skills, as start_chat picks them"""
    from askcat_server import apptools, skills
    import askcat_server.plugin as P
    user = {'id': UID, 'created_at': 0}
    specs, _ = apptools.chat_specs(P.app.core, P._db().one('select * from users where id = ?', UID) or user)
    sk = skills.app_skills(P.app.core, P._db().one('select * from users where id = ?', UID) or user)
    print('specs', len(specs), 'skills', [s['name'] for s in sk])
    from askcat_server.plugin import _embed_model
    import httpx
    model = asyncio.run(_embed_model(None)).split('/', 1)[1]
    print('embedding model', model)
    emb = lambda ts: httpx.post('http://127.0.0.1:11434/api/embed', json={'model': model, 'input': ts, 'keep_alive': '30s'}, timeout=300).json()['embeddings']
    apps = sorted({s['app'] for s in specs})
    tv, av = emb([apppicks.tool_text(s) for s in specs]), emb([apppicks.app_text(a, specs) for a in apps])
    sv, anchors = emb([apppicks.skill_text(s) for s in sk]), emb(list(apppicks.ASK_TEXTS))
    for qid, (app, q, want) in QUESTIONS.items():
        qv = emb([q])
        a_s = dict(zip(apps, apppicks.near(av, qv)))
        ts = apppicks.near(tv, qv)
        picked, how = apppicks.choose(specs, a_s, ts, {app})
        mine = sorted(((s['full'], x, s['kind']) for s, x in zip(specs, ts) if s['app'] == 'bibcat'), key=lambda p: -p[1])
        sks = apppicks.near(sv, qv)
        print(f'\n{qid} ({app} box) {q}')
        print('  apps: ' + ', '.join(f'{a} {x:.3f}' for a, x in sorted(a_s.items(), key=lambda p: -p[1])) + f'  -> {how}')
        print(f'  picked {len(picked)}: ' + ', '.join(s['full'] for s in picked))
        print('  bibcat change tools by score: ' + ', '.join(f'{n} {x:.3f}' for n, x, k in mine if k != 'read')[:600])
        print('  skills: ' + ', '.join(f'{s["name"]} {x:.3f}' for s, x in zip(sk, sks)) + f' -> told {[s["name"] for s in apppicks.choose_skills(sk, sks)]}')
        print(f'  ask_person score {apppicks.ask_score(qv[0], anchors):.3f} (ASK_LOW {apppicks.ASK_LOW}) -> {"given" if apppicks.ask_score(qv[0], anchors) >= apppicks.ASK_LOW else "not given"}')


if sys.argv[1:2] == ['scores']:
    case_scores()
    os._exit(0)

times, raw, began = int(os.environ.get('TIMES', 5)), [], time.time()
want_ids = [x for x in sys.argv[2:] if x in QUESTIONS] or list(QUESTIONS)
score = {}
for qid in want_ids:
    app, q, want = QUESTIONS[qid]
    for i in range(times):
        got = run_box(app, q, 'ko' if re.search('[가-힣]', q) else 'en')
        ok, given, calls, names = judge(want, got)
        score.setdefault(qid, [0, 0, []])
        score[qid][0] += ok
        score[qid][1] += 1
        raw.append({'id': qid, 'i': i, 'ok': ok, 'given': given, 'calls': calls, **got})
        print(f"{qid} {i} {'ok   ' if ok else 'WRONG'} {got['s']:5.0f}s given {''.join(k[0].upper() if v else '-' for k, v in given.items())} calls {calls} cards {names} "
              f"err {got['error']!r} {' '.join(got['text'].split())[:160]!r}", flush=True)
print('\nscore: ' + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in score.items()) + f'; {time.time() - began:.0f} s', flush=True)
if os.environ.get('RAW'):
    open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1))
os._exit(0)
