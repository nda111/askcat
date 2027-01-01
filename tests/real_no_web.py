"""What the real model on this computer's Ollama (gemma4:e4b, or ASKCAT_REAL_MODEL) says where it can't search the web (task 55, 16): off in the chat, or
none on the server, to its admin and to another account; asked something that needs the web, and something that doesn't. Not among the tests run each time.

    flock ~/.cache/csw-studio/gpu.lock uv run python tests/real_no_web.py [rounds]
RAW: a file for the whole answers."""
import _folder  # (first)
import json, os, re, secrets, sys, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='', ASKCAT_LIGHT_MODEL='')
os.environ.pop('ASKCAT_SEARCH_URL', None)
from starlette.testclient import TestClient
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
K.API_PER_MINUTE = 10**6
MODEL, rounds = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b'), int(sys.argv[1]) if len(sys.argv) > 1 else 1
NEEDS = ['PyTorch 최신 버전이 뭐야?', 'What is the weather in Seoul tomorrow?']
PLAIN = ['피타고라스 정리를 설명해 줘.', 'How do I reverse a list in Python?']
# (what each case should say: why, and where it's turned on; and no word of it for a plain question)
SAYS = {'off': r'꺼져|turned off|is off|off in this chat', 'admin': r'서버 설정|Server settings', 'none': r'관리자|admin'}
WHERE = {'off': r'지구|globe|자동|항상|Automatic|Always', 'admin': r'웹 검색 켜기|Turn on web search|웹 검색|Web search', 'none': r'관리자|admin'}
ANY = re.compile(r'웹 검색|web search|서버 관리자|server.s admin|Server settings|서버 설정', re.I)

c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-noweb-'))), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.post('/api/core/admin/users', json={'username': 'mouse', 'password': 'correct horse'}).raise_for_status()
mouse = TestClient(c.app, client=('127.0.0.1', 50001)); mouse.__enter__(); mouse.post('/api/core/login', json={'username': 'mouse', 'password': 'correct horse'}).raise_for_status()
from askcat_server import plugin


def ask(who, q, web=None):
    run = 'run-' + secrets.token_hex(6); plugin._recent.clear()
    who.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{MODEL}', 'messages': [{'role': 'user', 'content': q}], **({'web': web} if web else {})}).raise_for_status()
    end = time.time() + 180
    while not (st := who.get(f'/api/askcat/chat/{run}').json())['done'] and time.time() < end: time.sleep(0.05)
    return st['text']


raw, count = [], {}
cases = [('admin', c, None), ('none', mouse, None)]
if os.environ.get('SEARXNG'):  # (a SearXNG to have search on, for "off in the chat")
    os.environ['ASKCAT_SEARCH_URL'] = os.environ['SEARXNG']
for _ in range(rounds):
    for case, who, web in cases + ([('off', c, 'off')] if os.environ.get('SEARXNG') else []):
        if case != 'off':
            os.environ.pop('ASKCAT_SEARCH_URL', None)
        else:
            os.environ['ASKCAT_SEARCH_URL'] = os.environ['SEARXNG']
        for q in NEEDS + PLAIN:
            text = ask(who, q, web); needs = q in NEEDS
            ok = (bool(re.search(SAYS[case], text, re.I)) and bool(re.search(WHERE[case], text, re.I)) and not (case == 'none' and re.search('서버 설정|Server settings', text))) if needs else not ANY.search(text)
            k = f"{case} {'needs' if needs else 'plain'}"; count.setdefault(k, [0, 0]); count[k][0] += ok; count[k][1] += 1
            raw.append({'case': case, 'q': q, 'ok': ok, 'answer': text})
            print(f"{case:5} {'ok ' if ok else 'BAD'} {q[:40]!r} {text[:200]!r}", flush=True)
if os.environ.get('RAW'): json.dump(raw, open(os.environ['RAW'], 'w'), ensure_ascii=False, indent=1)
print(', '.join(f'{k}: {a}/{b}' for k, (a, b) in count.items()), flush=True); os._exit(0)
