"""Questions for the web with the real model on this computer's Ollama (gemma4:e4b, or ASKCAT_REAL_MODEL), the whole way on a server of its own: how many answers come to nothing, show a tool's call written as words, or answer.
Live, through a SearXNG (SEARXNG, else askcat's own, installed once in ~/.cache/csw-studio/askcat-searx and run while this runs), and recorded; or from such a recording, so that two versions of askcat are asked on the same pages. Public questions only. Not among the tests run each time.

    flock ~/.cache/csw-studio/gpu.lock uv run python tests/real_web.py live <recording.json>
    flock ~/.cache/csw-studio/gpu.lock uv run python tests/real_web.py replay <recording.json> [rounds]        (PYTHONPATH=<another askcat's apps/plugin>: that one)
RAW: a file for the whole answers."""
import _folder  # (first)
import base64, json, os, re, secrets, sys, tempfile, time
os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_SEARCH_URL='http://searx.test', ASKCAT_IMAGE_URL='', ASKCAT_LIGHT_MODEL='')
import httpx
from starlette.testclient import TestClient
import askcat_server
from askcat_server import net, plugin
from corecat import config as C
from corecat.server import create_app
import corecat.core as K
K.API_PER_MINUTE = 10**6
MODEL, SEARX = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b'), os.environ.get('SEARXNG', '')
QUESTIONS = ['Who won the most recent Tour de France?', 'What is the latest stable version of PostgreSQL?', '올해 노벨 문학상 누가 받았어?', 'How tall is the new tallest building in Africa, and is it finished?', '요즘 서울 지하철 기본요금 얼마야?', 'When is the next total solar eclipse visible from Spain?',
             '국립중앙박물관 휴관일이 언제야?', 'What is the current base rate of the Bank of England?', '누리호 마지막 발사는 언제였고 성공했어?', 'Which team won the last Copa América?', '라즈베리파이 최신 모델이 뭐야? 램은 몇 기가까지 있어?', 'Is there a new Studio Ghibli film coming out?',
             'What does the GNU licence AGPL say about network use? Find the section.', '제주 올레길은 총 몇 코스야?', 'Who is the current secretary-general of the UN?', '파리 루브르 박물관 입장료 얼마야?',
             # (from the usability simulations of 2026-12-28 (task 55): a version, a code repository, a list answer, and one that needs no search)
             'PyTorch 최신 버전이 뭐야?', 'LoRA: Low-Rank Adaptation of Large Language Models 논문의 공식 코드 저장소 찾아 줘.', '오늘 주요 뉴스 세 가지만 알려줘.', 'Python에서 리스트를 뒤집는 방법 두 가지 알려줘.']
# (searched for too as a question's recording is made, with the pages found: what a model told to look at releases or a registry would search for)
EXTRA = {'PyTorch 최신': ['PyTorch releases', 'PyTorch pypi', 'torch pypi'], 'What is the latest stable version of PostgreSQL': ['PostgreSQL releases'], 'LoRA: Low-Rank': ['microsoft LoRA github']}
# (what's right, by the official pages recorded on 2026-12-20: every pattern has to be in the answer. They grow old: look again with a new recording)
TRUE = {'가장 최근에 나온 파이썬': [r'3\.15\.3'], 'What is the latest stable version of Node': [r'26\.15'], 'What is the newest Debian': [r'\b13\b', r'(9(th)?( of)? August|August 9(th)?),? 2025|2025-08-09'], 'PostgreSQL 최신': [r'\b19\b'],
        'When did Ubuntu 26.04': [r'April 23|23(rd)?( of)? April', r'Resolute Raccoon'], 'Which version of the Linux': [r'\b7\.3\b'], '한국은행': [r'3\.25'], 'What is the current Bank Rate': [r'\b4(\.0+)?\s?%'], 'Who won the most recent Tour': [r'Poga[cč]ar', r'2026'],
        'Which country won the 2026': [r'Spain'], '올해 노벨 물리학상': [r'할[전젠즌]|Halzen'], 'Who won the 2026 Nobel': [r'Carson'], '누리호 5차': [r'10월 ?7일|2026-10-07', r'성공'], "When did NASA's Artemis": [r'April 1\b', r'\b(9|nine|10|ten)[ -]days?'],
        '경복궁은': [r'화요일', r'3,?000'], 'How much is a standard': [r'32', r'22'], '서울 지하철': [r'1,?550'], 'How tall is the Merdeka': [r'67[89]', r'118'], '제주 올레길': [r'437', r'27'], 'When is the next leap': [r'2035'],
        'PyTorch 최신': [r'2\.16'], 'LoRA: Low-Rank': [r'github\.com/microsoft/LoRA']}  # (PyPI's torch on 2026-12-28: 2.16.0)
NO_SEARCH = ('Python에서 리스트를',)
AT_LINE = re.compile(r'(?m)^[ \t]*(?:>[ \t]*)*(?:[-*+•][ \t]+)?(?:\*\*)?\[\d{1,3}\]')  # (a source's number where a list's would be)
TWICE = re.compile(r'(\[\d{1,3}\])[ ,;]*\1')
LEAKED = re.compile(r'<\|?/?tool|tool_call|tool_response|\bcall:\w+\{|^`*(web_search|read_page|remember|forget|draw_picture|show_\w+)\(')
mode, file, rounds = sys.argv[1], sys.argv[2], int((sys.argv + ['1'])[3] if len(sys.argv) > 3 else 1)
kept, now = (json.load(open(file)) if mode == 'replay' else {'search': {}, 'pages': {}}), {'q': ''}


async def whole(r, request, url):
    body = b''.join([x async for x in r.aiter_raw()]); await r.aclose()
    return {'status': r.status_code, 'headers': {k: v for k, v in r.headers.items() if k in ('content-type', 'content-encoding', 'location', 'last-modified')}, 'body': base64.b64encode(body).decode()}
back = lambda x: httpx.Response(x['status'], headers=x['headers'], stream=httpx.ByteStream(base64.b64decode(x['body'])))


class Local(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request):
        if request.url.host != 'searx.test': return await httpx.AsyncHTTPTransport().handle_async_request(request)
        here = kept['search'].setdefault(now['q'], {}); q = request.url.params.get('q', '')
        if mode == 'live':
            to = httpx.URL(SEARX); here[q] = await whole(await httpx.AsyncHTTPTransport().handle_async_request(httpx.Request('GET', str(request.url.copy_with(scheme=to.scheme, host=to.host, port=to.port)))), request, '')
            await _every(here[q], [x for k, v in EXTRA.items() if now['q'].startswith(k) for x in v], here, request.url, to)
        # (asked in other words than when it was recorded: what was found for this question then)
        pairs = lambda t: {t[i:i + 2] for i in range(len(t) - 1)}
        return back(max(here.items(), key=lambda kv: len(pairs(kv[0].lower()) & pairs(q.lower())))[1]) if here else httpx.Response(200, stream=httpx.ByteStream(b'{"results": []}'))


async def _every(got, more, here, url, to):
    """Live: every page found is recorded too (and what EXTRA searches for, once), so that another askcat may read others of them in a replay"""
    import asyncio
    for q in more:
        if q not in here:
            here[q] = await whole(await httpx.AsyncHTTPTransport().handle_async_request(httpx.Request('GET', str(url.copy_with(scheme=to.scheme, host=to.host, port=to.port, params={**dict(url.params), 'q': q})))), None, '')
            await _every(here[q], [], here, url, to)
    try:
        found = json.loads(base64.b64decode(got['body'])).get('results') or []
    except ValueError:
        return
    urls = [a for x in found[:plugin.web.TITLES] if isinstance(x, dict) and (a := plugin.web.address(x.get('url') or '')) and a not in kept['pages']]

    async def one(u):
        try:
            await plugin.web.page(u)
        except plugin.web.WebError:
            pass
    await asyncio.gather(*map(one, urls))


class Public(httpx.AsyncBaseTransport):
    real = None
    async def handle_async_request(self, request):
        url = str(request.url)
        if mode == 'live':
            kept['pages'][url] = await whole(await net.PublicOnly().handle_async_request(request), request, url)
        return back(kept['pages'][url]) if url in kept['pages'] else httpx.Response(404, stream=httpx.ByteStream(b''))




async def _own_searx() -> str:
    """askcat's own SearXNG, as a server whose admin turns web search on gets it: installed once (before the transports are changed, so that the download isn't recorded), then started"""
    from askcat_server import searx
    s = searx.of(os.path.expanduser('~/.cache/csw-studio/askcat-searx'))
    if not s.on():
        s.install(); await s.task
        if s.job['state'] != 'done':
            sys.exit(f"askcat's SearXNG couldn't be installed: {s.job['error']}")
    s.start()
    return await s.address(60) or sys.exit("askcat's SearXNG didn't start")
if mode == 'live' and not SEARX:
    import asyncio
    SEARX = asyncio.run(_own_searx())
net.local_transport, net.public_transport = Local(), Public()
called, seen, over, given = [], plugin.tools.rounds, [], []
if os.environ.get('ONE'):  # (the tool asking for one page, as it did: to see what askcat's own choosing does alone)
    from dataclasses import replace
    plugin.tools.TOOLS['read_page'] = replace(plugin.tools.TOOLS['read_page'], what='Read one of the pages found.', params={'page': {'type': 'string', 'description': 'The number of a search result, such as "3"; or an address the person gave'}})


def watched(ask, *a, **k):
    async def told(r):
        over.append(1)
        async for c in ask(r):
            for ch in c.get('choices') or []: given.extend(t['function'].get('arguments') or '' for t in (ch.get('delta') or {}).get('tool_calls') or [] if 'read' in (t['function'].get('name') or '')); called.extend(t['function']['name'] for t in (ch.get('delta') or {}).get('tool_calls') or [] if (t.get('function') or {}).get('name'))
            yield c
    return seen(told, *a, **k)
plugin.tools.rounds = watched
c = TestClient(create_app(C.load(tempfile.mkdtemp(prefix='askcat-web-'))), client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
print('askcat:', os.path.dirname(askcat_server.__file__), flush=True)
count, raw, began, n = {'empty': 0, 'leaked': 0, 'answered': 0, 'error': 0}, [], time.time(), 0
for _ in range(rounds):
    for q in (list(kept['search']) if mode == 'replay' else QUESTIONS):
        now['q'] = q; called.clear(); over.clear(); given.clear(); plugin._recent.clear(); n += 1; run, shown = 'run-' + secrets.token_hex(6), []
        c.post('/api/askcat/chat', json={'run': run, 'model': f'ollama/{MODEL}', 'messages': [{'role': 'user', 'content': q, 'at': 1_700_000_000_000 + n}]}).raise_for_status(); end = time.time() + 180; sent, first = time.time(), None
        while not (st := c.get(f'/api/askcat/chat/{run}').json())['done'] and time.time() < end: shown.append(st['text']); first = first or (time.time() - sent if st['text'].strip() else None); time.sleep(0.03)
        # (shown for a moment counts as shown)
        how = 'error' if st['error'] or not st['done'] else 'leaked' if any(LEAKED.search(x) for x in [*shown, st['text']]) else 'empty' if not st['text'].strip() or st.get('blank') else 'answered'; count[how] += 1; took, first = time.time() - sent, first or time.time() - sent
        need = next((v for k, v in TRUE.items() if q.startswith(k)), None); ok = None if need is None else how == 'answered' and all(re.search(x, st['text'], re.I) for x in need); steps = (st.get('web') or {}).get('steps') or []; read = [s['url'] for s in steps if s['k'] == 'read' and s['state'] == 'done']
        raw.append({'q': q, 'how': how, 'right': ok, 'read': read, 'failed': [s['url'] for s in steps if s['k'] == 'read' and s['state'] == 'failed'], 'first': round(first, 2), 'took': round(took, 2), 'called': list(called), 'asked for': list(given), 'rounds': len(over), 'answer': st['text'], 'error': st['error'], 'sources': [s['url'] for s in (st.get('web') or {}).get('sources') or []],
                    'at line': len(AT_LINE.findall(st['text'])), 'twice': len(TWICE.findall(st['text'])), 'searched': any(s['k'] == 'search' for s in steps)})
        raw[-1]['unread'] = [u for u in raw[-1]['sources'] if u not in read]
        print(f"{n:2} {how if ok is None else 'right' if ok else 'WRONG' if how == 'answered' else how:8} read {len(read)} first {first:.1f} s, all {took:.1f} s {q[:60]!r} {called} in {len(over)} {st['text'][:170]!r}", flush=True)
if mode == 'live': json.dump(kept, open(file, 'w'))
if os.environ.get('RAW'): json.dump(raw, open(os.environ['RAW'], 'w'), ensure_ascii=False, indent=1)
mean = lambda k: sum(x[k] for x in raw) / len(raw)
print(f"{sum(x['right'] is True for x in raw)} right of {sum(x['right'] is not None for x in raw)} that can be told; pages read: {sum(len(x['read']) for x in raw) / len(raw):.2f} each, of {sum(len({plugin.web.host_of(u) for u in x['read']}) for x in raw) / len(raw):.2f} sites; first word {mean('first'):.1f} s, all {mean('took'):.1f} s")
print(f"sources cited: {sum(len(x['sources']) for x in raw)}, of them not read: {sum(len(x['unread']) for x in raw)}; a source's number at a line's start: {sum(x['at line'] for x in raw)}; one twice in a row: {sum(x['twice'] for x in raw)}; "
      f"searched: {sum(x['searched'] for x in raw if not x['q'].startswith(NO_SEARCH))} of {sum(not x['q'].startswith(NO_SEARCH) for x in raw)} to search, {sum(x['searched'] for x in raw if x['q'].startswith(NO_SEARCH))} of {sum(x['q'].startswith(NO_SEARCH) for x in raw)} not to")
print(f'{mode}: {n} questions, {count}; {time.time() - began:.0f} s', flush=True); os._exit(0)
