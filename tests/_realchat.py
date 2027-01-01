"""What tests/real_app_named.py, real_reply_language.py, real_leaks.py and real_long_goal.py share (task 55): a server of their own, in
this process, with askcat and the real app plugins as staged (bibcat, tabcat, pdfcat, dbcat, installed in this venv by hand), an
invented bibcat library of 12 references (the titles, authors and years of public arXiv papers: metadata only, nobody's own library),
the server's own model (gemma4:e4b, or ASKCAT_REAL_MODEL) on this computer's Ollama, and a chat asked through askcat web's
POST /api/askcat/chat as the page sends it, every round of the model traced. Not a test; nothing goes to an outside model, nothing is
fetched from the web (a search, when on, answers from SEARCH below)."""
import _folder  # (first)
import sys; sys.stdout.reconfigure(line_buffering=True)
import io, json, os, re, secrets, tempfile, time, uuid
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_IMAGE_URL='http://images.test', ASKCAT_LIGHT_MODEL='', ASKCAT_SEARCH_URL='http://searx.test')
import httpx
from starlette.testclient import TestClient
from askcat_server import net, plugin, tools as T
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
import bibcat_server.plugin as BP, tabcat_server.plugin as TP, pdfcat_server.plugin as PP, dbcat_server.plugin as DP
K.API_PER_MINUTE = 10**6
MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')
APPS = ('bibcat', 'pdfcat', 'tabcat', 'dbcat')

# ---------- the invented library: public arXiv papers' metadata ----------
PAPERS = [  # (arXiv number, title, first author's family name, year, venue, topic)
    ('2106.09685', 'LoRA: Low-Rank Adaptation of Large Language Models', 'Hu', 2021, 'ICLR 2022', 'peft'),
    ('2305.14314', 'QLoRA: Efficient Finetuning of Quantized LLMs', 'Dettmers', 2023, 'NeurIPS 2023', 'peft'),
    ('2101.00190', 'Prefix-Tuning: Optimizing Continuous Prompts for Generation', 'Li', 2021, 'ACL 2021', 'peft'),
    ('2104.08691', 'The Power of Scale for Parameter-Efficient Prompt Tuning', 'Lester', 2021, 'EMNLP 2021', 'peft'),
    ('1902.00751', 'Parameter-Efficient Transfer Learning for NLP', 'Houlsby', 2019, 'ICML 2019', 'peft'),
    ('2110.04366', 'Towards a Unified View of Parameter-Efficient Transfer Learning', 'He', 2021, 'ICLR 2022', 'peft'),
    ('1706.03762', 'Attention Is All You Need', 'Vaswani', 2017, 'NeurIPS 2017', 'arch'),
    ('1810.04805', 'BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding', 'Devlin', 2018, 'NAACL 2019', 'arch'),
    ('2005.14165', 'Language Models are Few-Shot Learners', 'Brown', 2020, 'NeurIPS 2020', 'llm'),
    ('2201.11903', 'Chain-of-Thought Prompting Elicits Reasoning in Large Language Models', 'Wei', 2022, 'NeurIPS 2022', 'llm'),
    ('1512.03385', 'Deep Residual Learning for Image Recognition', 'He', 2015, 'CVPR 2016', 'vision'),
    ('2010.11929', 'An Image is Worth 16x16 Words: Transformers for Image Recognition at Scale', 'Dosovitskiy', 2020, 'ICLR 2021', 'vision'),
]
# (ids as bibcat makes them: UUIDs, made the same each run)
IDS = [str(uuid.UUID(int=(0x5eed << 96) + k, version=4)) for k in range(len(PAPERS))]
UUID = re.compile(r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b', re.I)


def library():
    refs = []
    for k, (ax, title, family, year, venue, topic) in enumerate(PAPERS):
        refs.append({'id': IDS[k], 'csl': {'type': 'article-journal', 'title': title, 'author': [{'family': family, 'given': 'A.'}],
                                           'issued': {'date-parts': [[year]]}, 'container-title': venue, 'DOI': f'10.48550/arXiv.{ax}',
                                           'URL': f'https://arxiv.org/abs/{ax}'},
                     'collections': [], 'tags': [], 'added': 1000 + k, 'modified': 1000 + k})
    return [], refs


# ---------- a search that isn't the web's: a few arXiv-like results for any words ----------
SEARCH = [
    {'title': 'DoRA: Weight-Decomposed Low-Rank Adaptation', 'url': 'https://arxiv.org/abs/2402.09353', 'content': 'A LoRA variant that decomposes the pre-trained weight into magnitude and direction (2024).'},
    {'title': 'LoRA+: Efficient Low Rank Adaptation of Large Models', 'url': 'https://arxiv.org/abs/2402.12354', 'content': 'Different learning rates for the A and B matrices of LoRA (2024).'},
    {'title': 'PiSSA: Principal Singular Values and Singular Vectors Adaptation', 'url': 'https://arxiv.org/abs/2404.02948', 'content': 'Initialises LoRA from the principal singular components (2024).'},
]
PAGE = ('<html><head><title>{t}</title></head><body><h1>{t}</h1><p>{c} This is a short stand-in page for a public arXiv abstract page, '
        'made for a test: it holds only the title and one line.</p></body></html>')


class _Searx(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request):
        if request.url.host != 'searx.test':  # (Ollama, and anything else on this computer: as it is)
            return await httpx.AsyncHTTPTransport().handle_async_request(request)
        body = json.dumps({'results': [{**r, 'engines': ['made-up']} for r in SEARCH]}).encode()
        return httpx.Response(200, headers={'content-type': 'application/json'}, stream=httpx.ByteStream(body))


class _Pages(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request):
        r = next((x for x in SEARCH if x['url'] == str(request.url)), None)
        if not r:
            return httpx.Response(404, stream=httpx.ByteStream(b''))
        return httpx.Response(200, headers={'content-type': 'text/html; charset=utf-8'}, stream=httpx.ByteStream(PAGE.format(t=r['title'], c=r['content']).encode()))


net.local_transport, net.public_transport = _Searx(), _Pages()


# ---------- a PDF of a few pages of plain text (public arXiv abstract text) ----------
def pdf_of(lines_per_page: list[list[str]]) -> bytes:
    """A PDF with these lines on its pages, Helvetica 11"""
    esc = lambda s: s.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
    objs, kids = [], []
    font = 3 + 2 * len(lines_per_page)
    for i, lines in enumerate(lines_per_page):
        page, content = 3 + 2 * i, 4 + 2 * i
        kids.append(page)
        text = 'BT /F1 11 Tf 14 TL 50 760 Td ' + ' '.join(f'({esc(x)}) Tj T*' for x in lines) + ' ET'
        objs.append((page, f'<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents {content} 0 R/Resources<</Font<</F1 {font} 0 R>>>>>>'.encode()))
        objs.append((content, b'<</Length %d>>stream\n%s\nendstream' % (len(text), text.encode('latin-1'))))
    objs = [(1, b'<</Type/Catalog/Pages 2 0 R>>'), (2, f'<</Type/Pages/Kids[{" ".join(f"{k} 0 R" for k in kids)}]/Count {len(kids)}>>'.encode()), *objs,
            (font, b'<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>')]
    b, at = io.BytesIO(), {}
    b.write(b'%PDF-1.4\n')
    for n, body in sorted(objs):
        at[n] = b.tell(); b.write(b'%d 0 obj' % n + body + b'endobj\n')
    x = b.tell()
    b.write(b'xref\n0 %d\n0000000000 65535 f \n' % (len(at) + 1) + b''.join(b'%010d 00000 n \n' % at[n] for n in sorted(at)) + b'trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % (len(at) + 1, x))
    return b.getvalue()


def wrap(text: str, width: int = 95) -> list[str]:
    out, line = [], ''
    for w in text.split():
        if len(line) + len(w) + 1 > width:
            out.append(line); line = w
        else:
            line = f'{line} {w}'.strip()
    return out + ([line] if line else [])


# (arXiv:2106.09685's abstract, public)
LORA_ABSTRACT = ('An important paradigm of natural language processing consists of large-scale pre-training on general domain data and adaptation '
                 'to particular tasks or domains. As we pre-train larger models, full fine-tuning, which retrains all model parameters, becomes less '
                 'feasible. Using GPT-3 175B as an example -- deploying independent instances of fine-tuned models, each with 175B parameters, is '
                 'prohibitively expensive. We propose Low-Rank Adaptation, or LoRA, which freezes the pre-trained model weights and injects trainable '
                 'rank decomposition matrices into each layer of the Transformer architecture, greatly reducing the number of trainable parameters for '
                 'downstream tasks. Compared to GPT-3 175B fine-tuned with Adam, LoRA can reduce the number of trainable parameters by 10,000 times and '
                 'the GPU memory requirement by 3 times. LoRA performs on-par or better than fine-tuning in model quality on RoBERTa, DeBERTa, GPT-2, '
                 'and GPT-3, despite having fewer trainable parameters, a higher training throughput, and, unlike adapters, no additional inference '
                 'latency. We also provide an empirical investigation into rank-deficiency in language model adaptation, which sheds light on the '
                 'efficacy of LoRA.')


def lora_pdf() -> bytes:
    return pdf_of([['LoRA: Low-Rank Adaptation of Large Language Models', 'Edward J. Hu et al. (arXiv:2106.09685)', '', 'Abstract', *wrap(LORA_ABSTRACT)]])


# ---------- the server ----------
c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-real55-')), apps=[plugin.app, BP.app, TP.app, PP.app, DP.app]), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
c.put('/api/askcat/memory', json={'auto': False}).raise_for_status()
c.put('/api/askcat/suits', json={'kind': 'ask', 'model': f'ollama/{MODEL}'}).raise_for_status()
UID = c.get('/api/core/me').json().get('id', 1)


def seed_library():
    cols, refs = library()
    for x in cols:
        BP.app.core.sync_put(UID, 'bibcat', {'kind': 'collection', 'id': x['id'], 'value': x}, id=f'seed-{x["id"]}')
    for x in refs:
        BP.app.core.sync_put(UID, 'bibcat', {'kind': 'item', 'id': x['id'], 'value': x}, id=f'seed-{x["id"]}')


seed_library()


def attach(data: bytes, name: str) -> str:
    """A file in the account's store, as the page's upload leaves it: its node id"""
    return plugin.app.core.store.ingest(UID, 'askcat', data, name)['id']


# ---------- every round the model is asked ----------
TRACE = {}
_rounds = T.rounds


def _traced(ask, req, *a, **k):
    tr = TRACE.setdefault('rounds', [])

    async def ask_(r):
        sysm = next((m['content'] for m in r['messages'] if m.get('role') == 'system'), '')
        names = [t['function']['name'] if 'function' in t else t.get('name') for t in r.get('tools') or []]
        calls = [((tc.get('function') or {}).get('name'), str((tc.get('function') or {}).get('arguments'))[:600]) for m in r['messages'] if m.get('role') == 'assistant' for tc in m.get('tool_calls') or []]
        results = [(m.get('name'), str(m.get('content'))[:1500]) for m in r['messages'] if m.get('role') == 'tool']
        last = next((m['content'] for m in reversed(r['messages']) if m.get('role') == 'user'), '')
        tr.append({'tools': names, 'system': sysm if not tr else '', 'calls': calls, 'results': results,
                   'last_user': (last if isinstance(last, str) else json.dumps(last, ensure_ascii=False))[-2500:]})
        async for ch in ask(r):
            yield ch
    return _rounds(ask_, req, *a, **k)


T.rounds = _traced


def calls_of(got) -> list[str]:
    """The tools called in an answer, in order (each round is given those before it)"""
    return [n for n, _ in got['rounds'][-1]['calls']] if got['rounds'] else []


def offered(got) -> set[str]:
    return {n for r in got['rounds'] for n in r['tools'] if n}


def new_chat() -> str:
    chat = 'c' + secrets.token_hex(4)
    c.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat, 'title': 'x', 'model': 'm', 'at': 1}}]}).raise_for_status()
    return chat


def first_options(card) -> dict:
    """An answer to a card's view: each choice's first option, fields filled with something plain, every row kept"""
    ans = {}
    for x in (card.get('view') or {}).get('blocks', []):
        if x.get('type') == 'choice' and x.get('options'):
            ans[x['id']] = [x['options'][0]['id']] if x.get('many') else x['options'][0]['id']
        elif x.get('type') == 'field':
            ans[x['id']] = 3 if x.get('kind') == 'number' else ('2027-01-15' if x.get('kind') == 'date' else 'ok')
    return ans


class Chat:
    """One kept chat, turn after turn, as askcat web sends it: every earlier turn's words again, the newest question last"""

    def __init__(self, lang: str = 'ko'):
        self.chat, self.msgs, self.lang, self.n = new_chat(), [], lang, 0
        self.at = 1_766_000_000_000

    def ask(self, words, web: str = 'off', on_card=None, secs: int = 300, files=(), extra=None) -> dict:
        """`on_card(card) -> ('once', answer) | ('no', None) | None` (None: stop the answer there). The answer: {text, error, cards, steps,
        rounds, s}"""
        TRACE.clear(); plugin._recent.clear()
        self.n += 1
        content = [{'type': 'text', 'text': words}, *({'type': 'askcat_file', 'node': n} for n in files)] if files else words
        self.msgs.append({'role': 'user', 'id': f'q{self.n}', 'content': content, 'at': self.at + 100 * self.n})
        turn = {'id': f'a{self.n}', 'at': self.at + 100 * self.n + 50}
        run = 'run-' + secrets.token_hex(6)
        began = time.time()
        body = {'run': run, 'model': f'ollama/{MODEL}', 'messages': self.msgs, 'keep': {'chat': self.chat, 'turn': turn}, 'web': web, 'tz': 'Asia/Seoul',
                'lang': self.lang, **(extra or {})}
        c.post('/api/askcat/chat', json=body).raise_for_status()
        end, cards, st = time.time() + secs, [], {}
        while time.time() < end:
            st = c.get(f'/api/askcat/chat/{run}').json()
            card = st.get('ask')
            if card and card['id'] not in [x['id'] for x in cards]:
                cards.append(card)
                said = on_card(card) if on_card else None
                if said is None:
                    c.post(f'/api/askcat/chat/{run}/stop')
                    time.sleep(0.5)
                    st = c.get(f'/api/askcat/chat/{run}').json()
                    break
                a = c.post(f'/api/askcat/chat/{run}/answer', json={'card': card['id'], 'say': said[0], **({'answer': said[1]} if said[1] is not None else {})})
                if a.status_code != 200:
                    c.post(f'/api/askcat/chat/{run}/answer', json={'card': card['id'], 'say': 'no'})
                continue
            if st.get('done'):
                break
            time.sleep(0.15)
        else:
            c.post(f'/api/askcat/chat/{run}/stop')
            st = {**st, 'error': 'timed out'}
        text = st.get('text') or ''
        self.msgs.append({'role': 'assistant', 'id': turn['id'], 'content': text, 'at': turn['at']})
        return {'text': text, 'error': st.get('error'), 'cards': cards, 'steps': st.get('steps') or [], 'unverified': st.get('unverified'),
                'calls_state': st.get('calls'), 's': round(time.time() - began, 1), 'rounds': list(TRACE.get('rounds', []))}


def short(t: str, n: int = 160) -> str:
    return repr(' '.join((t or '').split())[:n])


def hangul_share(text: str) -> float | None:
    """Hangul letters among the Hangul and Latin letters outside ``` code blocks and `code`; None with no letters"""
    t = re.sub(r'```.*?(```|\Z)', ' ', text or '', flags=re.S)
    t = re.sub(r'`[^`\n]*`', ' ', t)
    t = re.sub(r'https?://\S+', ' ', t)
    h, l = len(re.findall('[가-힣]', t)), len(re.findall('[A-Za-z]', t))
    return h / (h + l) if h + l else None


def done(raw_name: str, raw: list):
    if os.environ.get('RAW'):
        open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1, default=str))
    sys.stdout.flush()
    os._exit(0)
