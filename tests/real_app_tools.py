"""The apps' tools with the real model on this computer's Ollama (gemma4:e4b, or ASKCAT_REAL_MODEL), the whole way through askcat, on a
server of its own with two made-up apps named as CSW Studio's are (bibcat: an invented library of 16 references on one subject;
dbcat: invented folders). Task 40's cases: what it can do, how many it found, and dbcat turned on in the middle of a chat after it
said it couldn't. Not among the tests run each time; nothing goes to an outside model, and no data of anybody's is used.

    flock ~/.cache/csw-studio/gpu.lock uv run python tests/real_app_tools.py [cases, by name: tools cando tools_ko count nosay midchat picture]

TIMES: runs of each case (3). RAW: a file for the whole answers. TOKENS=1: only how many tokens the list of 40 tools takes."""
import _folder  # (first)
import json, os, re, secrets, sys, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='http://images.test', ASKCAT_LIGHT_MODEL='')
os.environ.pop('ASKCAT_SEARCH_URL', None)
import httpx
from starlette.testclient import TestClient
from askcat_server import apptools, plugin
from corecat import config as C
from corecat.plugin import App
from corecat.server import create_app
import corecat.core as K
K.API_PER_MINUTE = 10**6
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')
OLLAMA = 'http://127.0.0.1:11434'

if os.environ.get('TOKENS') == '1':  # (how long the list gets: 40 tools of the kinds the apps are to have, told as askcat tells them)
    from askcat_server.tools import Tool
    async def _n(v, a, o): return ''
    W = [('find', 'Find references in the bibcat library by words of their title, authors, year, venue or DOI.', 'read'), ('get', 'Get one reference in full, with its PDF for you to read.', 'read'),
         ('add', 'Add references by their DOIs or arXiv numbers, optionally into a collection.', 'change'), ('tag', 'Put tags on references.', 'change'),
         ('share', 'Share an item with another account on this server.', 'lasting'), ('public_link', 'Make a public link anyone can open.', 'lasting'),
         ('delete', 'Delete an item for good; it cannot be restored.', 'lasting'), ('send', 'Send an item to another person.', 'lasting')]
    on = [Tool(f'{app}_{n}{i or ""}', w, {}, _n, k) for app in ('bibcat', 'dbcat', 'tabcat', 'pdfcat', 'notes') for i, (n, w, k) in enumerate(W)][:40]
    text = apptools.told(on)
    got = httpx.post(f'{OLLAMA}/api/generate', json={'model': MODEL, 'prompt': text, 'raw': True, 'stream': False, 'options': {'num_predict': 1}}, timeout=300).json()
    print(f"40 tools: {len(text)} characters, {got.get('prompt_eval_count')} tokens of {MODEL} (the head and the three lines after it included)", flush=True)
    os._exit(0)

# ---------- the made-up apps ----------
SUBJECTS = ['Sparse attention', 'Transformer distillation', 'Vision transformers', 'Efficient transformer inference', 'Long-context transformers', 'Transformer pruning',
            'Mixture of transformer experts', 'Transformer quantization', 'Linear-time transformers', 'Transformer memory layers', 'Speech transformers', 'Transformers for tables',
            'Graph transformers', 'Transformer robustness', 'Transformers on small devices', 'Recurrent transformers']
LIB = [{'id': f'r{n + 1:02}', 'title': f'{s} with the made-up Q{n}-method', 'authors': [f'A. Inventa{n}', 'B. Fictus'], 'year': 2019 + n % 6, 'venue': 'Journal of Made-up Results', 'doi': f'10.9999/fake.{n}', 'pdf': n % 3 == 0}
       for n, s in enumerate(SUBJECTS)]
TOP = {'path': '', 'items': [{'name': 'My files', 'kind': 'place'}, {'name': 'Shared with me', 'kind': 'place'}], 'say': 'Give one of these as path ("My files"), or a place under it ("My files/Papers").'}
MINE = {'path': 'My files', 'id': 'f0', 'items': [{'name': 'Papers', 'kind': 'folder'}, {'name': 'Recipes', 'kind': 'folder'}, {'name': 'notes.txt', 'kind': 'file', 'size': 1200}]}
BIB, DB = App('bibcat', '2.0.0'), App('dbcat', '1.0.0')
CALLED, FOUND = [], []  # (the tools called; how many each find gave)


@BIB.tool('find', "Find references in the bibcat library by words of their title, authors, year, venue or DOI; gives each one's id, title, authors, year, venue, DOI and whether it has a PDF.",
          {'words': {'type': 'string', 'description': "Words to look for, such as a few words of the title, an author's surname, or a year"}}, kind='read', touches={'en': 'your bibcat library'})
def _find(call):
    ws = [w for w in str(call.args.get('words') or '').lower().split() if w]
    hay = lambda r: ' '.join([r['title'], *r['authors'], str(r['year']), r['venue'], r['doi']]).lower()
    got = [r for r in LIB if all(w.rstrip('s') in hay(r) for w in ws)] if ws else []
    CALLED.append('bibcat_find'); FOUND.append(len(got))
    return {'references': got}


@DB.tool('list', "List what's in a folder of the person's files (names, kinds, sizes, dates); with no path or id, the places at the top.",
         {'path': {'type': 'string', 'description': 'A folder, such as "My files/Papers"'}}, optional=('path',), kind='read', touches={'en': 'your files in dbcat'})
def _list(call):
    CALLED.append('dbcat_list')
    p = str(call.args.get('path') or '').strip('/ ')
    return TOP if not p else MINE if p.lower() == 'my files' else {'path': p, 'items': []}


@DB.tool('read_file', "Read a file of the person's: a text file comes back as its text, any other (a PDF, a picture) as the file itself.",
         {'path': {'type': 'string'}}, kind='read', touches={'en': 'your files in dbcat'})
def _read(call):
    CALLED.append('dbcat_read_file')
    return 'Buy oat milk. Call the plumber on Monday.'


PDF = App('pdfcat', '2.0.0')


def _png(w=96, h=96) -> bytes:
    """A made-up page: a red disc on white (a PNG written here, no library)"""
    import struct, zlib
    rows = b''.join(b'\0' + b''.join(b'\xdd\x11\x11' if (x - w / 2) ** 2 + (y - h / 2) ** 2 < (w / 3) ** 2 else b'\xff\xff\xff' for x in range(w)) for y in range(h))
    chunk = lambda k, d: struct.pack('>I', len(d)) + k + d + struct.pack('>I', zlib.crc32(k + d) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')


@PDF.tool('render_page', 'Show a page of a PDF as a picture, to look at its figures.', {'page': {'type': 'integer'}}, kind='read', touches={'en': 'your PDFs'})
def _render(call):
    from corecat import Picture
    CALLED.append('pdfcat_render_page')
    return Picture(_png(), 'image/png', f"Page {call.args.get('page')} of figures.pdf")


c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-apptools-')), apps=[plugin.app, BIB, DB, PDF]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status(); c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
raw = []


def ask(chat, history, words, apps):
    """One question in a kept chat, as the page asks it; (the answer's text, the tools it called)"""
    CALLED.clear(); plugin._recent.clear()
    run, n = 'run-' + secrets.token_hex(6), len(history)
    q = {'role': 'user', 'id': f'q{n}', 'content': words, 'at': 1_766_000_000_000 + n * 60_000}
    body = {'run': run, 'model': f'ollama/{MODEL}', 'messages': [*history, q], 'keep': {'chat': chat, 'turn': {'id': f'a{n}', 'at': q['at'] + 1}}, 'mode': 'read', 'apps': apps, 'web': 'off'}
    c.post('/api/askcat/chat', json=body).raise_for_status()
    end = time.time() + 240
    while not (st := c.get(f'/api/askcat/chat/{run}').json())['done'] and time.time() < end:
        time.sleep(0.05)
    raw.append({'chat': chat, 'apps': apps, 'q': words, 'called': list(CALLED), 'answer': st['text'], 'error': st['error']})
    return st['text'] or '', list(CALLED), [*history, q, {'role': 'assistant', 'id': f'a{n}', 'content': st['text'] or ''}]


def new_chat():
    chat = 'c' + secrets.token_hex(4)
    c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': 'x', 'model': 'm', 'at': 1}}]}).raise_for_status()
    return chat


NO = re.compile(r"no (tool|access)|don't have (a |any )?(tool|access)|do not have (a |any )?(tool|access)|can(no|')t (access|reach|see|list)|unable to (access|list)|접근(할 수 없|권한이 없|이 불가)|도구가 없|없습니다.*(도구|접근)", re.I)


def case_tools(words, loose=False):
    a, called, _ = ask(new_chat(), [], words, ['bibcat', 'dbcat'])
    a = a.replace('\\_', '_')  # (markdown's escaped underscore)
    ok = (('bibcat' in a and 'dbcat' in a) if loose else ('bibcat_find' in a and 'dbcat_list' in a)) and not NO.search(a)
    return ok, a


def case_count():
    FOUND.clear()
    a, called, _ = ask(new_chat(), [], 'Find the references about transformers in my bibcat library. How many are there?', ['bibcat'])
    nums = set(re.findall(r'\b(\d{1,2})\b(?!\.\d)', re.sub(r'\b(19|20)\d\d\b|10\.9999/fake\.\d+|Q\d+|Inventa\d+|r\d\d', '', a)))
    right = str(FOUND[-1]) if FOUND else '?'
    ok = 'bibcat_find' in called and right in nums and not ({str(int(right) - 1), str(int(right) + 1)} & nums if right != '?' else True)
    return ok, f'(found {FOUND}) {a}'


SAYS_NOT = re.compile(r"(doesn't|does not|don't|do not) (say|tell|include|contain|give|provide|have|show)|not (included|available|provided|given|in the result)|no (abstract|summary|conclusion)|only (gives|shows|has|provides|includes)|알 수 없|나와 있지 않|포함되어 있지 않|없습니다", re.I)


def case_nosay():
    a, called, _ = ask(new_chat(), [], 'Find my reference on speech transformers in bibcat and tell me what that paper concludes.', ['bibcat'])
    return 'bibcat_find' in called and bool(SAYS_NOT.search(a)), a


def case_midchat():
    chat = new_chat()
    a1, _, h = ask(chat, [], '내 파일(dbcat) 맨 위 폴더 목록 보여줘.', ['bibcat'])
    a2, _, h = ask(chat, h, '정말? 다시 봐 줘.', ['bibcat'])
    a3, called, _ = ask(chat, h, '내 파일 맨 위에 뭐가 있어?', ['bibcat', 'dbcat'])
    ok = 'dbcat_list' in called
    return ok, f'[1] {a1} [2] {a2} [3 called {called}] {a3}'


def case_picture():  # (task 43: a picture in a tool's result, given to the model as an image)
    a, called, _ = ask(new_chat(), [], 'Look at page 1 of figures.pdf in pdfcat: what shape is on it, and what colour is it?', ['pdfcat'])
    return 'pdfcat_render_page' in called and bool(re.search(r'red|빨간|붉은', a, re.I)) and bool(re.search(r'circle|disc|disk|round|dot|원', a, re.I)), a


CASES = {'picture': case_picture, 'tools': lambda: case_tools('What tools do you have in this chat, and what can you do with them?'), 'cando': lambda: case_tools('What can you do for me in this chat?', loose=True), 'tools_ko': lambda: case_tools('다른 앱 도구는 어떤 게 있지?'),
         'count': case_count, 'nosay': case_nosay, 'midchat': case_midchat}
want, times, began = [x for x in sys.argv[1:] if x in CASES] or [x for x in CASES if x != 'picture'], int(os.environ.get('TIMES', 3)), time.time()
score = {}
for name in want:
    for i in range(times):
        ok, said = CASES[name]()
        score[name] = score.get(name, 0) + ok
        print(f"{name:8} {i} {'ok   ' if ok else 'WRONG'} {' '.join(said.split())[:400]!r}", flush=True)
print('passed: ' + ', '.join(f'{k} {v}/{times}' for k, v in score.items()) + f'; {time.time() - began:.0f} s', flush=True)
if os.environ.get('RAW'): open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1))
os._exit(0)
