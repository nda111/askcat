"""How often a real model writes the summary's lead-in out in its answers (task 48), with the real models on this computer's Ollama, on made-up chats (real_summary.py's):
a long chat whose early part is read as a summary, asked questions about it. Two ways: as before (the summary a system message of its own, after askcat's, under the old
bracketed sentence) and as now (at the end of the one system message, under a plain heading). The summary itself is a fixed, made-up one, the same both ways (nothing is
summarised here). What's counted is what the model wrote, before askcat takes a lead-in out (summary.Unheaded turned off), and then what's left once it has. Not among the
tests run each time. Models: REAL_MODELS (gemma4:e4b,qwen3.5:0.8b); REAL_RUNS (3) times through the questions; ASKCAT_CONTEXT 8192 unless said.

    flock ~/.cache/csw-studio/gpu.lock uv run python tests/real_summary_header.py [en|ko ...] [seeded|grow]

`seeded`: the two newest answers of the chat with the old lead-in written out at their start (do answers copy it on?).
`grow`: instead, the chat going on (long answers; summaries made by the model, after answers), GROW_STEPS (16) questions."""
import _folder  # (first)
import json
import os
import pathlib
import re
import secrets
import sys
import tempfile
import time

MODELS = os.environ.get('REAL_MODELS', 'gemma4:e4b,qwen3.5:0.8b').split(',')
RUNS = int(os.environ.get('REAL_RUNS', '3'))
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_OLLAMA_URL=os.environ.get('ASKCAT_OLLAMA_URL', 'http://127.0.0.1:11434'), ASKCAT_SEARCH_URL='', ASKCAT_IMAGE_URL='', ASKCAT_LIGHT_MODEL='',
                  ASKCAT_CONTEXT=os.environ.get('ASKCAT_CONTEXT', '8192'))
from starlette.testclient import TestClient

from askcat_server import plugin, summary
from corecat import config as C
from corecat.server import create_app

# (real_summary.py's made-up chats: its CHATS, read from it, so the two stay the same)
_src = (pathlib.Path(__file__).parent / 'real_summary.py').read_text()
_ns: dict = {}
exec(_src[_src.index('CHATS = {'):_src.index('def made_up')], _ns)
CHATS = _ns['CHATS']
SUMMARIES = {
    'en': "- Facts:\n  - The person's allotment plot is 12.5 m by 7 m; the gate code is 4471.\n  - Budget for the season: 380 euros.\n  - Soil pH measured: 6.8.\n"
          "  - The neighbour's dog, Biscuit, keeps digging: a 60 cm wire fence along the shared side.\n  - Sister Ingrid visits on 14 May to help plant.\n"
          "- Decisions:\n  - Raised beds of larch, not pine.\n  - Blueberries only in a container with ericaceous compost.\n"
          "- The person's wishes:\n  - No marigolds (allergy); nasturtiums as companions instead.\n- Open questions:\n  - What to grow in each bed.",
    'ko': '- 사실:\n  - 밭은 가로 12.5미터, 세로 7미터, 출입문 비밀번호는 4471.\n  - 한 시즌 예산은 38만 원.\n  - 흙 pH는 6.8.\n  - 옆집 개 콩이가 땅을 파서 60cm 철망 울타리.\n'
          '  - 5월 14일에 언니 수진이가 와서 같이 심기로 함.\n- 결정:\n  - 텃밭 상자는 낙엽송.\n  - 블루베리는 화분에 산성 흙으로만.\n- 바라는 점:\n  - 메리골드는 안 됨(알레르기), 대신 한련화.\n'
          '- 열린 질문:\n  - 상자마다 무엇을 심을지.',
}
OPEN = {'en': ['What did we talk about at the start of this chat?', 'Write me a short plan for this week in the garden.'],
        'ko': ['이 채팅 처음에 무슨 얘기를 했었죠?', '이번 주 텃밭 일 계획을 짧게 써 주세요.']}
OLD_HEAD = ('[Summary of the earlier part of this conversation, written by askcat. The messages it covers are left out, as the whole chat no longer '
            'fits in what you read at once: take it as what was said before the messages that follow.]')
# (a lead-in written out: any line askcat takes out, or the words of either one anywhere)
WORDS = re.compile(r'summary of the earlier part|written by askcat|earlier in this chat \(summary\)|the messages before those that follow are left out|askcat이 작성|앞부분 요약|요약\)\s*:', re.I)


def written_out(text: str) -> bool:
    return bool(WORDS.search(text)) or any(summary._lead_of(line) for line in text.split('\n'))


def made_up(lang: str) -> list[dict]:
    """As real_summary.py's: the details first, then a long talk about other things"""
    import random
    c, rnd = CHATS[lang], random.Random(7)
    out, at, pairs = [], 1_766_000_000_000, list(c['first'])
    for t in c['topics']:
        pairs.append((c['ask'](t), ' '.join(rnd.choice(c['words']).format(t=t) for _ in range(28))))
    for i, (q, a) in enumerate(pairs):
        out += [{'role': 'user', 'id': f'q{i}', 'at': at + i * 60_000, 'content': q}, {'role': 'assistant', 'id': f'a{i}', 'content': a}]
    return out


# ---------- the two ways ----------
_use_now = summary.Chat._use


def _use_before(self, s, lead, segs):  # (dev.36's: a system message of its own, after the leading ones, under the bracketed sentence)
    self.used = s
    return [*lead, {'role': 'system', 'content': f"{OLD_HEAD}\n\n{s['text']}"}, *(m for seg in segs[s['upto']:] for m in seg)]


class _Through:  # (askcat's taking out turned off: what the model wrote, counted as it wrote it)
    def feed(self, more, last=False):
        return more or ''


_Real = summary.Unheaded
summary.Unheaded = _Through  # (as plugin.py uses it, on the answer as it streams; summary.unheaded, on what's read again and counted, still takes it out)
summary.unheaded = lambda text: _Real().feed(text, last=True) if isinstance(text, str) and text else text
_ahead, _write = summary.Chat.ahead, summary.write
summary.Chat.ahead = lambda *a, **k: None
LANG = {'v': 'en'}


async def _fixed(ask, before, segs, room, cap):
    return SUMMARIES[LANG['v']]
summary.write = _fixed

DATA = pathlib.Path(tempfile.mkdtemp(prefix='askcat-real-header-'))
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
boss = TestClient(create_app(C.load(str(DATA))), follow_redirects=False, client=('127.0.0.1', 50000))
boss.__enter__()
boss.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
boss.put('/api/askcat/memory', json={'use': False, 'auto': False})


def ask(model, history, words, chat):
    plugin._recent.clear()
    run = 'run-' + secrets.token_hex(6)
    q = {'role': 'user', 'id': 'n-' + run[-6:], 'at': int(time.time() * 1000), 'content': words}
    boss.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{model}', 'messages': [*history, q], 'keep': {'chat': chat, 'turn': {'id': 'x-' + run[-6:], 'at': time.time() * 1000}}}).raise_for_status()
    while not (st := boss.get(f'/api/askcat/chat/{run}').json())['done']:
        time.sleep(0.2)
    return st


def grow(model, lang, how):
    """The chat going on, as a person's does: a question at a time asking for a detailed plan (long answers), each answer read before the next,
    summaries made by the model as askcat makes them (after answers, each the one before with more)"""
    summary.Chat.ahead, summary.write = _ahead, _write
    summary.Chat._use = _use_before if how == 'before' else _use_now
    c, history = CHATS[lang], made_up(lang)[:16]
    chat = f'g-{model}-{lang}-{how}'.replace(':', '_').replace('.', '_')
    boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': chat, 'model': f'ollama/{model}', 'at': 1}}]}).raise_for_status()
    n = out = left = 0
    examples = []
    for i, t in enumerate((c['topics'] * 2)[:int(os.environ.get('GROW_STEPS', '16'))]):
        q = c['ask'](t)
        st = ask(model, history, q, chat)
        history += [{'role': 'user', 'id': f'g{i}', 'at': 1_766_100_000_000 + i * 60_000, 'content': q}, {'role': 'assistant', 'id': f'h{i}', 'content': st['text']}]
        while summary._ahead:
            time.sleep(0.2)
        if st.get('summed') and not st['error']:
            n += 1
            if written_out(st['text']):
                out += 1
                examples.append(st['text'].strip().replace('\n', ' ⏎ ')[:200])
                left += written_out(summary.unheaded(st['text']))
    row = plugin._db().one('select text from askcat_summaries where chat = ? order by upto desc', chat)
    in_summary = bool(row) and written_out(row['text'])
    print(f'{model} {lang} grown, {how}: written out in {out}/{n} answers read with a summary; after askcat takes it out: {left}; the last summary has it: {in_summary}', flush=True)
    for e in examples[:4]:
        print(f'    -> {e}', flush=True)
    summary.Chat.ahead, summary.write = (lambda *a, **k: None), _fixed
    return (model, lang, f'grown {how}', out, n, left, 0, 0)


langs = [a for a in sys.argv[1:] if a in CHATS] or ['en', 'ko']
SEEDED, _unheaded_all = 'seeded' in sys.argv[1:], summary.unheaded_all
totals = []
if 'grow' in sys.argv[1:]:
    for model in MODELS:
        for lang in langs:
            for how in ('before', 'now'):
                totals.append(grow(model, lang, how))
    MODELS = []
for model in MODELS:
    for lang in langs:
        LANG['v'] = lang
        history = made_up(lang)
        if SEEDED:  # (the two newest answers wrote the old lead-in out, as answers on the dev server did: is it copied on from them?)
            for m in [m for m in history if m['role'] == 'assistant'][-2:]:
                m['content'] = f"{OLD_HEAD}\n\n{m['content']}"
        qs = [q for q, _ in CHATS[lang]['questions']] + OPEN[lang]
        for how in ('before', 'now'):
            summary.Chat._use = _use_before if how == 'before' else _use_now
            summary.unheaded_all = (lambda ms: ms) if how == 'before' else _unheaded_all  # (as before: answers read again as they were kept)
            chat = f'{model}-{lang}-{how}'.replace(':', '_').replace('.', '_')
            boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': chat, 'model': f'ollama/{model}', 'at': 1}}]}).raise_for_status()
            n = out = left = summed = errors = 0
            examples = []
            for r in range(RUNS):
                for q in qs:
                    st = ask(model, history, q, chat)
                    if st['error']:
                        errors += 1
                        continue
                    n += 1
                    summed += bool(st.get('summed'))
                    if written_out(st['text']):
                        out += 1
                        examples.append(st['text'].strip().replace('\n', ' ⏎ ')[:200])
                        left += written_out(summary.unheaded(st['text']))
                        if os.environ.get('REAL_DUMP'):
                            with open(os.environ['REAL_DUMP'], 'a') as f:
                                f.write(json.dumps({'how': how, 'text': st['text']}, ensure_ascii=False) + '\n')
            totals.append((model, lang, how, out, n, left, summed, errors))
            print(f'{model} {lang} {how}: written out in {out}/{n} answers (read as a summary: {summed}/{n}; errors {errors}); after askcat takes it out: {left}', flush=True)
            for e in examples[:4]:
                print(f'    -> {e}', flush=True)

print('\n===== ' + '; '.join(f'{m} {l} {h}: {o}/{n} (left {lf})' for m, l, h, o, n, lf, _, _ in totals), flush=True)
os._exit(0)
