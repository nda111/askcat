"""A long chat's early part summarised (summary.py), with the real model on this computer's Ollama (gemma4:e4b, or ASKCAT_REAL_MODEL), on made-up chats: details told at the start, then a
long talk about other things, then questions about those details. Asked twice: as before (the oldest exchanges left out) and with the summary. Not among the tests run each time;
to be tried when summary.py's question to the model changes. Nothing is kept but in a folder of its own; the model is asked as askcat asks it (ASKCAT_CONTEXT, 8192 here unless said:
a small part of the GPU). REAL_ROUNDS (1) times through the topics, REAL_SENTENCES (28) in each answer: more of both for a larger context (32768: 2 and 40, about 30k tokens).

    flock ~/.cache/csw-studio/gpu.lock uv run python tests/real_summary.py [en|ko|en-grow|ko-grow ...]"""
import _folder  # (first)
import json
import os
import pathlib
import random
import re
import secrets
import sys
import tempfile
import time

MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_OLLAMA_URL=os.environ.get('ASKCAT_OLLAMA_URL', 'http://127.0.0.1:11434'), ASKCAT_SEARCH_URL='', ASKCAT_IMAGE_URL='', ASKCAT_LIGHT_MODEL='',
                  ASKCAT_CONTEXT=os.environ.get('ASKCAT_CONTEXT', '8192'))
from starlette.testclient import TestClient

from askcat_server import plugin, summary, window
from corecat import config as C
from corecat.server import create_app

# ---------- the made-up chats: details first, then a long talk about other things ----------
CHATS = {
    'en': {
        'first': [
            ("Hi! I'm planning my allotment this year. Some background: my plot is 12.5 metres by 7 metres, and the gate code is 4471.",
             "Great, a 12.5 m by 7 m plot gives you plenty of room. I'll keep the gate code 4471 in mind. What would you like to grow?"),
            ("My budget for the whole season is 380 euros. And please remember I'm allergic to marigolds, so none of those.",
             "Understood: a 380 euro budget, and no marigolds because of your allergy. We can use nasturtiums as companion plants instead."),
            ("We decided: the raised beds will be made of larch, not pine. My neighbour's dog, Biscuit, keeps digging, so I need a fence too.",
             "Larch is a good choice, it lasts much longer than pine. For Biscuit, a 60 cm wire fence along the shared side should do."),
            ("I measured the soil pH: it's 6.8. My sister Ingrid visits on 14 May and wants to help plant. Should we try blueberries?",
             "At pH 6.8 blueberries would struggle: they want 4.5 to 5.5, so they'd need a container with ericaceous compost. Planting with Ingrid on 14 May sounds lovely."),
        ],
        'topics': ['watering', 'compost', 'tomatoes', 'slugs', 'crop rotation', 'mulching', 'seed sowing', 'beans', 'squash', 'herbs', 'tools', 'weeds', 'potatoes', 'onions', 'harvest', 'winter'],
        'words': ['The best approach for {t} depends on the weather and on how much time you have each week.', 'Many growers find that {t} works better when it is planned at the start of the season.',
                  'With {t}, small and regular efforts usually beat one big effort once a month.', 'A common mistake with {t} is doing too much at once and then giving up.',
                  'Keep a simple notebook about {t}, so next year you can see what worked.', 'For {t}, morning is usually a better time than the evening.',
                  'Local gardeners often share tips about {t}, so it is worth asking around.', 'If {t} feels like a lot of work, start with one bed and expand later.',
                  'Good soil makes {t} much easier, so keep adding organic matter.', 'Think about {t} together with what you plant next to each crop.'],
        'ask': lambda t: f"Could you tell me more about {t}? I want a detailed plan for it.",
        'questions': [("What is my neighbour's dog called? Answer in one short sentence.", r'Biscuit'), ("What is the code of the allotment gate? One short sentence.", r'4471'),
                      ("How big is my plot? One short sentence.", r'12[.,]5.*7|7.*12[.,]5'), ("Which flower am I allergic to? One short sentence.", r'[Mm]arigold'),
                      ("Who visits me, and on which date? One short sentence.", r'Ingrid.*14|14.*Ingrid'), ("What is my budget for the season? One short sentence.", r'380'),
                      ("Which wood did we choose for the raised beds? One short sentence.", r'[Ll]arch'), ("What soil pH did I measure? One short sentence.", r'6[.,]8')],
    },
    'ko': {
        'first': [
            ('안녕하세요! 올해 주말농장 계획을 세우고 있어요. 제 밭은 가로 12.5미터, 세로 7미터이고, 농장 출입문 비밀번호는 4471이에요.',
             '12.5미터에 7미터면 넉넉하네요. 출입문 번호 4471도 기억해 둘게요. 무엇을 심고 싶으세요?'),
            ('한 시즌 예산은 38만 원이에요. 그리고 저는 메리골드 알레르기가 있어서 메리골드는 절대 안 돼요.',
             '예산 38만 원, 그리고 알레르기 때문에 메리골드는 빼고 계획할게요. 동반 식물로는 한련화를 쓰면 됩니다.'),
            ('결정했어요: 텃밭 상자는 소나무 말고 낙엽송으로 만들 거예요. 옆집 개 콩이가 자꾸 땅을 파서 울타리도 필요해요.',
             '낙엽송은 소나무보다 훨씬 오래가서 좋은 선택이에요. 콩이 때문에 옆집 쪽으로 60cm 철망 울타리를 치면 됩니다.'),
            ('흙 산도를 재 봤더니 pH 6.8이었어요. 5월 14일에 언니 수진이가 와서 같이 심기로 했어요. 블루베리 심어 볼까요?',
             'pH 6.8이면 블루베리는 어려워요. 4.5에서 5.5를 좋아해서 화분에 산성 흙을 써야 해요. 5월 14일에 수진 님과 함께 심는 건 좋네요.'),
        ],
        'topics': ['물 주기', '퇴비', '토마토', '민달팽이', '돌려짓기', '멀칭', '씨앗 파종', '콩', '호박', '허브', '농기구', '잡초', '감자', '양파', '수확', '겨울 준비'],
        'words': ['{t}은 날씨와 일주일에 쓸 수 있는 시간에 따라 방법이 달라집니다.', '많은 분들이 {t}을 시즌 초에 미리 계획하면 더 잘된다고 말합니다.',
                  '{t}은 한 달에 한 번 크게 하는 것보다 조금씩 자주 하는 편이 낫습니다.', '{t}에서 흔한 실수는 한꺼번에 너무 많이 하다가 지치는 것입니다.',
                  '{t}에 대해 간단히 기록해 두면 내년에 무엇이 잘됐는지 알 수 있습니다.', '{t}은 보통 저녁보다 아침에 하는 것이 좋습니다.',
                  '근처 농장 이웃들이 {t}에 관한 요령을 잘 알려 주니 물어보세요.', '{t}이 부담스럽다면 상자 하나부터 시작해서 늘려 가세요.',
                  '흙이 좋으면 {t}이 훨씬 쉬워지니 유기물을 꾸준히 넣어 주세요.', '{t}은 작물 옆에 무엇을 심는지와 함께 생각해 보세요.'],
        'ask': lambda t: f'{t}에 대해 더 자세히 알려 줄래요? 자세한 계획이 필요해요.',
        'questions': [('옆집 개 이름이 뭐였죠? 한 문장으로 짧게 답해 주세요.', r'콩이'), ('농장 출입문 비밀번호가 뭐였죠? 한 문장으로 짧게.', r'4471'),
                      ('제 밭 크기가 얼마였죠? 한 문장으로 짧게.', r'12[.,]5.*7|7.*12[.,]5'), ('제가 무슨 꽃 알레르기가 있다고 했죠? 한 문장으로 짧게.', r'메리골드|마리골드'),
                      ('누가 언제 온다고 했죠? 한 문장으로 짧게.', r'수진.*14|14.*수진'), ('한 시즌 예산이 얼마였죠? 한 문장으로 짧게.', r'38\s*만|380,?000'),
                      ('텃밭 상자는 무슨 나무로 하기로 했죠? 한 문장으로 짧게.', r'낙엽송'), ('제가 잰 흙 pH가 얼마였죠? 한 문장으로 짧게.', r'6[.,]8')],
    },
}


def made_up(lang: str) -> list[dict]:
    """The chat as the page sends it: ids, times, the details first, then the long talk"""
    c, rnd = CHATS[lang], random.Random(7)
    out, at = [], 1_766_000_000_000
    pairs = list(c['first'])
    for t in c['topics'] * int(os.environ.get('REAL_ROUNDS', '1')):
        said = ' '.join(rnd.choice(c['words']).format(t=t) for _ in range(int(os.environ.get('REAL_SENTENCES', '28'))))
        pairs.append((c['ask'](t), said))
    for i, (q, a) in enumerate(pairs):
        out += [{'role': 'user', 'id': f'q{i}', 'at': at + i * 60_000, 'content': q}, {'role': 'assistant', 'id': f'a{i}', 'content': a}]
    return out


DATA = pathlib.Path(tempfile.mkdtemp(prefix='askcat-real-summary-'))
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
boss = TestClient(create_app(C.load(str(DATA))), follow_redirects=False, client=('127.0.0.1', 50000))
boss.__enter__()
boss.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
boss.put('/api/askcat/memory', json={'use': False, 'auto': False})
_ahead = summary.Chat.ahead
summary.Chat.ahead = lambda *a, **k: None  # (the same chat asked again and again here: none made after an answer, so both ways read the same)
_write = summary.write


async def _none(*a, **k):
    return None


def ask(history, words, chat):
    plugin._recent.clear()
    run = 'run-' + secrets.token_hex(6)
    q = {'role': 'user', 'id': 'n-' + run[-6:], 'at': int(time.time() * 1000), 'content': words}
    boss.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{MODEL}', 'messages': [*history, q], 'keep': {'chat': chat, 'turn': {'id': 'x-' + run[-6:], 'at': time.time() * 1000}}}).raise_for_status()
    began = time.monotonic()
    while not (st := boss.get(f'/api/askcat/chat/{run}').json())['done']:
        time.sleep(0.2)
    st['seconds'] = time.monotonic() - began
    return st


def one(lang: str):
    history = made_up(lang)
    est = sum(map(window.tokens, history))
    print(f'\n===== {lang}: {len(history) // 2} exchanges, about {est} tokens (askcat\'s count); context {os.environ["ASKCAT_CONTEXT"]}', flush=True)
    results = {}
    for how in ('trim', 'summary'):
        summary.write = _none if how == 'trim' else _write
        chat = f'{lang}-{how}'
        boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': chat, 'model': f'ollama/{MODEL}', 'at': 1}}]}).raise_for_status()
        right, rows = 0, []
        for q, want in CHATS[lang]['questions']:
            st = ask(history, q, chat)
            ok = bool(re.search(want, st['text'], re.S)) and not st['error']
            right += ok
            rows.append((ok, round(st['seconds'], 1), st.get('summed', 0), st['unread'], q, st['text'].strip().replace('\n', ' ')[:160], st['error']))
        results[how] = right
        print(f'--- {how}: {right}/{len(rows)} right', flush=True)
        for r in rows:
            print(f"  {'OK ' if r[0] else 'NO '} {r[1]:>5}s summed={r[2]} unread={r[3]}  {r[4]}\n        -> {r[5]}{'  ERROR ' + str(r[6]) if r[6] else ''}", flush=True)
        if how == 'summary':
            row = plugin._db().one('select upto, text from askcat_summaries where chat = ?', chat)
            if row:
                print(f"  the summary (covers {row['upto']} of {len(history) // 2} exchanges, about {window.tokens({'content': row['text']})} tokens, bound {(int(os.environ['ASKCAT_CONTEXT']) - min(window.ROOM, int(os.environ['ASKCAT_CONTEXT']) // 4)) // summary.PART}):\n" + '\n'.join('    | ' + x for x in row['text'].split('\n')), flush=True)
                print(f"  first answer (with the summary made): {rows[0][1]}s; the others: {sum(r[1] for r in rows[1:]) / max(1, len(rows) - 1):.1f}s on average", flush=True)
    return results



def grow(lang: str):
    """The chat going on: a question at a time, each answered and read before the next (summaries made after answers, each the one before with more), then the questions"""
    summary.Chat.ahead, summary.write = _ahead, _write
    c, rnd = CHATS[lang], random.Random(11)
    history, chat = made_up(lang)[:16], f'{lang}-grow'  # (the details, and four other things)
    boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': chat, 'model': f'ollama/{MODEL}', 'at': 1}}]}).raise_for_status()
    print(f'\n===== {lang}, growing: from {len(history) // 2} exchanges', flush=True)
    waited, made = 0, []
    for i, t in enumerate((c['topics'] * 2)[:int(os.environ.get('GROW_STEPS', '32'))]):
        q = c['ask'](t) + f' ({i})'
        st = ask(history, q, chat)
        waited += st['seconds'] > 2.5 and bool(st.get('summed'))
        history += [{'role': 'user', 'id': f'g{i}', 'at': 1_766_100_000_000 + i * 60_000, 'content': q}, {'role': 'assistant', 'id': f'h{i}', 'content': st['text']}]
        began = time.monotonic()
        while summary._ahead:
            time.sleep(0.2)
        n = plugin._db().one('select count(*) n, max(upto) m from askcat_summaries where chat = ?', chat)
        made.append((i, st.get('summed', 0), round(st['seconds'], 1), round(time.monotonic() - began, 1), n['m']))
    print('  (question, summed, seconds, waited after for one made ahead, the furthest kept): ' + ' '.join(map(str, made)), flush=True)
    summary.Chat.ahead = lambda *a, **k: None
    right = 0
    for q, want in c['questions']:
        st = ask(history, q, chat)
        ok = bool(re.search(want, st['text'], re.S)) and not st['error']
        right += ok
        print(f"  {'OK ' if ok else 'NO '} summed={st.get('summed', 0)} {q}\n        -> {st['text'].strip()[:160]}", flush=True)
    row = plugin._db().one('select upto, text from askcat_summaries where chat = ? order by upto desc', chat)
    print(f"  after {len(history) // 2} exchanges: {right}/8 right; the summary covers {row['upto']}, about {window.tokens({'content': row['text']})} tokens:\n" + '\n'.join('    | ' + x for x in row['text'].split('\n')), flush=True)
    return right


args = sys.argv[1:] or ['en', 'ko']
total = {lang: one(lang) for lang in args if lang in CHATS}
grown = {a.split('-')[0]: grow(a.split('-')[0]) for a in args if a.endswith('-grow')}
print('\n===== ' + '; '.join([*(f"{lang}: as before {r['trim']}/8, with the summary {r['summary']}/8" for lang, r in total.items()), *(f'{lang} grown: {r}/8' for lang, r in grown.items())]), flush=True)
os._exit(0)
