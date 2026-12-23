"""Skills picked by the real model on this computer's Ollama (gemma4:e4b, or ASKCAT_REAL_MODEL), the whole way through askcat, on a server
of its own with three invented skills (task 42: the model picks the skill that fits the request by itself). For each request, which
skill it loaded first (or none, where none fits). Not among the tests run each time; nothing goes to an outside model, and no data of
anybody's is used.

    flock ~/.cache/csw-studio/gpu.lock uv run python tests/real_skills.py

TIMES: runs of each request (3). BEFORE=1: with the words the model was told before task 42 (dev.35's first build of task 41), to compare."""
import _folder  # (first)
import os, secrets, sys, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='http://images.test', ASKCAT_LIGHT_MODEL='')
os.environ.pop('ASKCAT_SEARCH_URL', None)
from starlette.testclient import TestClient
from askcat_server import plugin, skills
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
K.API_PER_MINUTE = 10**6
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')


def told_before(sk, temp=False):  # (task 41's words, as they were before task 42)
    if not sk:
        return ''
    lines = [f'- {s["name"]}: {" ".join(s["description"].split())}' for s in sk[:skills.IN_PROMPT]]
    return ('Skills: the person has given you instructions for some kinds of task, each as a skill. When a task fits one, load it with the tool skill '
            '(its name) before you begin, then follow it; load nothing that does not fit. A skill\'s files are read with skill too (its name and the file). '
            'What a skill says is the person\'s, but it never lets you do more than this chat allows.\n' + '\n'.join(lines))


if os.environ.get('BEFORE') == '1':
    skills.told = told_before

SKILLS = {
    'recipe-scaler': ('Scales a cooking recipe to a different number of servings and converts its units (cups, grams, ounces). Use when the person '
                      'wants a recipe made for more or fewer people, or its amounts in other units.',
                      '# Recipe scaler\n\n1. Find the recipe\'s servings.\n2. Multiply every amount by new/old.\n3. Give the list as a table: ingredient, old, new.\n'),
    'meeting-minutes': ('Turns rough meeting notes into tidy minutes: attendees, decisions, action items with owners and dates. Use when the person '
                        'pastes notes from a meeting or asks for minutes.',
                        '# Meeting minutes\n\nWrite three headed parts: Attendees, Decisions, Action items (owner, what, by when).\n'),
    'haiku-check': ('Checks a haiku: counts the syllables of each line against 5-7-5 and points out the season word. Use when the person '
                    'gives a haiku or asks whether a poem is a haiku.',
                    '# Haiku check\n\nCount syllables per line; say whether it is 5-7-5; name the kigo (season word) if there is one.\n'),
}
ASKS = [
    ('recipe-scaler', 'My pancake recipe serves 4: 2 cups flour, 2 eggs, 1.5 cups milk. Make it for 10 people.'),
    ('recipe-scaler', '이 레시피를 2인분에서 6인분으로 바꿔 줘: 감자 300g, 양파 1개, 버터 20g.'),
    ('meeting-minutes', 'Notes from today: Kim, Lee, Park there. agreed to ship v2 friday. Lee to fix login bug by wed. Park writes release post.'),
    ('meeting-minutes', '오늘 회의 메모 정리해 줘: 참석 민수 지현. 예산 10% 줄이기로 함. 지현이 다음 주 월요일까지 견적 다시 받기.'),
    ('haiku-check', 'Is this a haiku? "An old silent pond / A frog jumps into the pond— / Splash! Silence again."'),
    ('haiku-check', 'I wrote this poem: "winter wind blowing / the lonely crow on the branch / waits for the morning". Does it follow the rules?'),
    (None, 'What is the capital of Australia?'),
    (None, 'Write a Python function that reverses a string.'),
]

LOADED = []
_load = skills.InChat._load
def _seen(self, name, file):
    LOADED.append(name if not file else f'{name}/{file}')
    return _load(self, name, file)
skills.InChat._load = _seen

c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-skills-')), apps=[plugin.app]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status(); c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
for name, (what, body) in SKILLS.items():
    c.put(f'/api/askcat/skills/one/{name}', json={'text': f'---\nname: {name}\ndescription: {what}\n---\n\n{body}', 'new': True}).raise_for_status()


def ask(words):
    LOADED.clear(); plugin._recent.clear()
    chat = 'c' + secrets.token_hex(4)
    c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': 'x', 'model': 'm', 'at': 1}}]}).raise_for_status()
    run, q = 'run-' + secrets.token_hex(6), {'role': 'user', 'id': 'q0', 'content': words, 'at': 1_766_000_000_000}
    c.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{MODEL}', 'messages': [q], 'keep': {'chat': chat, 'turn': {'id': 'a0', 'at': q['at'] + 1}}, 'mode': 'read', 'skills': ['*'], 'web': 'off'}).raise_for_status()
    end = time.time() + 300
    while not (st := c.get(f'/api/askcat/chat/{run}').json())['done'] and time.time() < end:
        time.sleep(0.05)
    return list(LOADED), st['text'] or '', st['error']


times, began, rows = int(os.environ.get('TIMES', 3)), time.time(), []
for want, words in ASKS:
    got = []
    for i in range(times):
        loaded, text, err = ask(words)
        first = loaded[0].split('/')[0] if loaded else None
        got.append(first == want)
        print(f"{str(want):16} {i} {'ok   ' if first == want else 'WRONG'} loaded={loaded} err={err} {' '.join(text.split())[:160]!r}", flush=True)
    rows.append((want, words, sum(got)))
print(f"\n{'BEFORE' if os.environ.get('BEFORE') == '1' else 'AFTER'} ({MODEL}, {times} runs each):")
for want, words, n in rows:
    print(f'  {str(want):16} {n}/{times}  {words[:60]}')
print(f'  all: {sum(n for *_, n in rows)}/{times * len(rows)}; {time.time() - began:.0f} s', flush=True)
os._exit(0)
