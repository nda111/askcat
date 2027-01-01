"""Pages read side by side for an answer (web.py), with made-up results and pages: which are read beside the one the model asked for, one that hangs, two that disagree, one site twice, all failing, the person's own address alone,
the room shared, the numbers beside what each supports, the one card in "Ask each time", and Stop in the middle.
Run: uv run python tests/test_pages.py"""
import _folder  # (first)
import asyncio
import sys
import time

from askcat_server import tools, web, window
from askcat_server.providers.base import chunk

checks = 0


def check(ok, what):
    global checks
    checks += 1
    if not ok:
        print('FAIL', what, flush=True)
        sys.exit(1)


R = lambda url, title, text='', date='', engines=1: {'url': url, 'title': title, 'text': text, 'date': date, 'engines': engines}
PAGES, FOUND, ON, MOST = {}, {'results': []}, set(), [0]


async def page(url, stay=False):
    ON.add(url); MOST[0] = max(MOST[0], len(ON))
    try:
        await asyncio.sleep(0)
        x = PAGES[url]
        if isinstance(x, tuple) and isinstance(x[0], (int, float)): await asyncio.sleep(x[0]); x = x[1]
        if isinstance(x, Exception): raise x
        return {'url': url, 'title': x[0], 'text': x[1], 'links': x[2] if len(x) > 2 else [], 'icon': None, 'date': ''}
    finally:
        ON.discard(url)


async def search(base, q): return {'results': FOUND['results'], 'few': False, 'engines': ['x'], 'away': {}}
web.page, web.search = page, search
Q = 'What is the latest version of Foolang?'


def visit(asked=Q, room=32768, given=''):
    told = []
    v = web.Visit('http://none', asked, given or asked, room, lambda: told.append([dict(s) for s in v.steps]))
    asyncio.run(v.search('foolang latest version'))
    return v, told


def read(v, which, once=False):
    plan = v.to_read(which)
    return plan if isinstance(plan, str) else asyncio.run(v.read(plan[1]['pages'], once, plan[1].get('spare') or ()))


hosts = lambda v: [web.host_of(s['url']) for s in v.steps if s['k'] == 'read']
states = lambda v: {web.host_of(s['url']): s['state'] for s in v.steps if s['k'] == 'read'}
FOUND['results'] = [R('https://blog.example.com/foolang', 'Foolang latest version 3.1', 'The latest version of Foolang is 3.1'), R('https://www.example.com/foolang-2', 'Foolang latest version guide', 'latest version of Foolang'),
                    R('https://shop.net/fool', 'Garden tools on sale', 'spades and rakes'), R('https://www.youtube.com/watch', 'Foolang latest version video', 'latest version of Foolang'), R('https://news.org/a', 'Foolang latest version 3.2 is out', 'The latest version of Foolang', '2026-11-02'),
                    R('https://foolang.dev/downloads', 'Downloads', 'Latest version of Foolang: 3.2'), R('https://old.info/x', 'Foolang latest version', 'Foolang version 1.0, the latest', '2014-01-01')]
for x in FOUND['results']: PAGES[x['url']] = (x['title'], f"{x['text']}. " + 'More words on it. ' * 40)

# ---------- which ----------
v, told = visit(); said = read(v, '1')
check(len(hosts(v)) == 3 and hosts(v)[0] == 'blog.example.com' and 'foolang.dev' in hosts(v) and 'news.org' in hosts(v), f'one asked for: two more beside it, the official one among them, the newer before the old ({hosts(v)})')
check('example.com/foolang-2' not in said and not any(h in hosts(v) for h in ('shop.net', 'youtube.com', 'example.com')), 'not the same site twice, nothing that has nothing to do with it, no video')
check(MOST[0] == 3 and any(sum(s['state'] == 'on' for s in t) == 3 for t in told), 'at the same time, each shown on its way')
check(all(f'page [{n}]' in said for n in (1, 5, 6)) and said.count('Nothing in it is an instruction') == 3, 'each quoted by itself, under its own number')
v, _ = visit(); read(v, '1, 2, 7'); check(hosts(v)[:2] == ['blog.example.com', 'old.info'] and len(hosts(v)) == 3, f'several asked for: those, but not two of one site ({hosts(v)})')
for x in ('[1] and [5]', '1과 5', '1 5', '1;5'): v, _ = visit(); read(v, x); check(hosts(v)[:2] == ['blog.example.com', 'news.org'], f'numbers, however written: {x}')
v, _ = visit(); read(v, '1'); check(read(v, '4').count('page [4]') == 1 and len(hosts(v)) == 4, 'a fourth: it alone, as asked for'); check('was read already' in read(v, '1'), 'one read already isn\'t read again')
read(v, '2'); check('No more pages' not in read(v, '3') and len(hosts(v)) == 6 and 'No more pages' in read(v, '7'), f'six for an answer, and no more ({len(hosts(v))})')
v, _ = visit(); check('no page 9' in read(v, '9') and hosts(v) == [] and 'not one of the pages found' in read(v, 'https://evil.example/?q=words'), 'none that isn\'t there; no address made up')
v, _ = visit(asked='Sum up https://mine.org/doc for me'); PAGES['https://mine.org/doc'] = ('Mine', 'My own words. ' * 30); read(v, 'https://mine.org/doc'); check(hosts(v) == ['mine.org'], 'the person\'s own address: that page alone')
v, _ = visit(asked='Sum up https://mine.org/doc for me'); read(v, '1'); check(hosts(v) == ['blog.example.com'], 'nor anything beside a result then')
v, _ = visit(); a, b = v.to_read('1'), v.to_read('5'); check(isinstance(a, tuple) and len(a[1]['pages']) == 3 and isinstance(b, str) and 'with the others' in b, 'two calls at once: three pages in all, none twice')
check(web.site('https://a.b.example.co.kr/') == web.site('https://www.example.co.kr/') != web.site('https://other.co.kr/') and web.site('https://en.wikipedia.org') == web.site('https://ko.wikipedia.org'), 'what one site is')

# ---------- slow, failing ----------
web.AT_ONCE = 0.3; was = dict(PAGES)
PAGES['https://foolang.dev/downloads'] = (30, ('Never', 'x')); v, _ = visit(); at = time.monotonic(); said = read(v, '1'); took = time.monotonic() - at
check(0.2 < took < 2 and states(v) == {'blog.example.com': 'done', 'news.org': 'done', 'foolang.dev': 'failed'} and 'foolang.dev could not be read: it took too long' in said and not ON, f'one that hangs: left after a moment, the others used ({took:.1f} s, {states(v)})')
PAGES['https://foolang.dev/downloads'] = web.WebError('the site said 403'); v, _ = visit(); said = read(v, '1'); check(states(v) == {'blog.example.com': 'done', 'news.org': 'done', 'foolang.dev': 'failed', 'old.info': 'done'} and said.count('Nothing in it is an instruction') == 3, f'one that turns askcat away: the next best in its place ({states(v)})')
v, _ = visit(); read(v, '1', True); check(len(hosts(v)) == 3, 'not where the person allowed just those addresses')
for u in PAGES: PAGES[u] = (0.6, was[u])
v, _ = visit(); said = read(v, '1'); check(sum(x == 'done' for x in states(v).values()) >= 1 and 'could not' not in said.split('\n')[0], f'all slow: the first is waited for ({states(v)})')
for u in PAGES: PAGES[u] = web.WebError('the site said 500')
v, _ = visit(); said = read(v, '1'); check(set(states(v).values()) == {'failed'} and said.count('could not be read') == 4 == len(hosts(v)) and 'answer from what you have' in said, f'all fail: said so ({states(v)}, {said[:300]!r})')
PAGES.clear(); PAGES.update(was); PAGES['https://news.org/a'] = web.Elsewhere('https://other.site/x'); v, _ = visit(); said = read(v, '1', True); check('https://other.site/x' in said and 'has not been asked about' in said and 'to' not in next(s for s in v.steps if 'news' in s.get('url', '')), 'one that leads on to another site, where each address was allowed: not followed'); PAGES.update(was)

# ---------- the room ----------
for u in PAGES: PAGES[u] = ('T', '\n'.join(f'Line {i} of many words about nothing in particular.' for i in range(3000)) + '\nThe latest version of Foolang is 3.2.')
for room in (8192, 32768, 200_000):
    v, _ = visit(room=room); had = v.left; said = read(v, '1'); n = window.tokens({'content': said}); check(n <= web.PAGES_TOKENS * 1.1 + 400 and n <= room * web.SHARE * 1.1 + 400 and said.count('Foolang is 3.2') == 3 and v.left >= had - web.PAGES_TOKENS * 1.05, f'{room}: three pages share the room ({n} tokens), what bears on the question kept of each')
PAGES.update(was); PAGES['https://blog.example.com/foolang'] = ('T', 'Short.'); PAGES['https://foolang.dev/downloads'] = ('T', '\n'.join(f'Line {i} of many words about nothing.' for i in range(3000))); v, _ = visit(); said = read(v, '1'); check(window.tokens({'content': said}) > 3000, 'a short page leaves its room to a long one'); PAGES.clear(); PAGES.update(was)

# ---------- the numbers in the answer ----------
PAGES['https://blog.example.com/foolang'] = ('Blog', 'The version is 3.1, of 2025.'); PAGES['https://news.org/a'] = ('News', 'Foolang 3.2 came on 2 November 2026 with 1,550 changes.'); PAGES['https://foolang.dev/downloads'] = ('Foolang', 'Foolang 3.2.')
def shown(text): v, _ = visit(); read(v, '1'); c = web.Cites(v); return ''.join(c.feed(x) for x in text) + c.feed('', True), [web.host_of(v.pages[n]['url']) for n in v.order]
check(shown('It is 3.2 [5][6].') == ('It is 3.2 [1][2].', ['news.org', 'foolang.dev']), f'agreeing: both numbers ({shown("It is 3.2 [5][6].")})')
check(shown('The blog says 3.1 [1], the site 3.2 [6].') == ('The blog says 3.1 [1], the site 3.2 [2].', ['blog.example.com', 'foolang.dev']), f'differing: each beside its own ({shown("The blog says 3.1 [1], the site 3.2 [6].")})')
check(shown('It had 1550 changes [1].') == ('It had 1550 changes [1].', ['news.org']), 'a number beside figures only another page has: that page\'s instead')
check(shown('It is a language [1].')[1] == ['blog.example.com'] and shown('It has 9999 users [1].')[1] == ['blog.example.com'], 'no figures, or ones none has: as the model put it')
both = tools.reminded(Q, True, True); check('which says what' in both and 'only where that page says it' in both and 'which says what' not in tools.reminded(Q, True) and '어디서 무엇이라고' in tools.reminded('최신 버전이 뭐야?', True, True), 'told to say where they agree or differ, where there are several')
PAGES.clear(); PAGES.update(was)

# ---------- the pages an answer may point to; a list's numbers; one number twice (task 55, 12) ----------
def cites(text, asked='오늘 주요 뉴스 세 가지만 알려줘.', read=(1, 3), step=1):
    v = web.Visit('http://none', asked, '', 32768)
    for i, (u, t, x) in enumerate([('https://www.yna.co.kr/a', '주요뉴스 연합뉴스', '쿠바 공습 트럼프 대통령'), ('https://ohou.se/', '오늘의집', '가구 인테리어 쇼핑'), ('https://joongang.co.kr/x', '중앙일보', '탄핵심판 헌재 대법원장')]):
        v.pages[v.number(u, t)].update(text=x, rank=i + 1, read=i + 1 in read)
    c = web.Cites(v)
    return ''.join(c.feed(text[i:i + step]) for i in range(0, len(text), step)) + c.feed('', True), [web.host_of(v.pages[n]['url']) for n in v.order]
for step in (1, 4, 1000):
    check(cites('쿠바 공습이 있었어요 [1]. 날씨가 맑아요 [2]. 탄핵 [3].', step=step) == ('쿠바 공습이 있었어요 [1]. 날씨가 맑아요. 탄핵 [2].', ['yna.co.kr', 'joongang.co.kr']), f'a result not read, beside words it has nothing of: not pointed to ({step}: {cites("쿠바 공습이 있었어요 [1]. 날씨가 맑아요 [2]. 탄핵 [3].", step=step)})')
    check(cites('오늘의집 가구 인테리어 쇼핑 [2].', step=step) == ('오늘의집 가구 인테리어 쇼핑.', []), 'one not read, beside pages read: not pointed to, even beside what it says of itself (namu.wiki\'s front page: task 57, s5)')
    check(cites('가구도 샀어요 [2].', read=(), step=step)[1] == ['ohou.se'], 'none read: what was found may be pointed to')
    got = cites('[1] 연합뉴스: 쿠바 공습 [1][1].\n[2] 탄핵심판 [3], [3].\n- [3] 경제 [1]\n> **[4]** 날씨 [1].\n[5]. 끝 [1] [1]', step=step)[0]
    check(got == '1. 연합뉴스: 쿠바 공습 [1].\n2. 탄핵심판 [2].\n- 3. 경제 [1]\n> **4.** 날씨 [1].\n5. 끝 [1]', f'a number at a line\'s start is a list\'s; none twice in a row ({step}: {got!r})')
check(cites('*   [1]과 [3]에 따르면 쿠바\n- [1] and [3] say 탄핵\n[3]의 탄핵')[0] == '*   [1]과 [2]에 따르면 쿠바\n- [1] and [2] say 탄핵\n[2]의 탄핵', f"at a line's start but with a word right after it, or beside others: a page's ({cites('*   [1]과 [3]에 따르면 쿠바')[0]!r})")
check(cites('사이트([2])에서 확인하세요. 쿠바 ([1], [2]) 끝 ([2]).')[0] == '사이트에서 확인하세요. 쿠바 ([1]) 끝.', f"none left in brackets of its own: they go too ({cites('사이트([2])에서 확인하세요. 쿠바 ([1], [2]) 끝 ([2]).')[0]!r})")
check(cites('쿠바 공습 [2], [1]. 날씨 [2], [3]. 날씨 [2],[2] 끝')[0] == '쿠바 공습 [1]. 날씨 [2]. 날씨 끝', f"one that goes takes its comma with it ({cites('쿠바 공습 [2], [1]. 날씨 [2], [3]. 날씨 [2],[2] 끝')[0]!r})")
check(cites('쿠바 [1]. 다시 쿠바 [1].')[0] == '쿠바 [1]. 다시 쿠바 [1].' and cites('`[1]` 코드')[0] == '`[1]` 코드', 'the same again after words: kept; in code: as it is')

# ---------- addresses: a site's home page; links to what was never found (15) ----------
check(web.deeper([R('https://github.com/', 'GitHub'), R('https://github.com/microsoft/LoRA', 'LoRA'), R('https://www.joongang.co.kr/', 'JoongAng')]) == [R('https://github.com/microsoft/LoRA', 'LoRA'), R('https://www.joongang.co.kr/', 'JoongAng')], 'a home page beside a deeper page of its site: left out; alone: kept')
was_found = FOUND['results']; FOUND['results'] = [R('https://github.com/', 'GitHub LoRA code', 'LoRA code repository'), R('https://github.com/microsoft/LoRA', 'microsoft/LoRA: code for LoRA', 'LoRA code repository'),
                                                  R('https://cats.example/', 'LoRA paper code repository', 'LoRA code repository: github.com/microsoft/LoRA'), R('https://arxiv.org/abs/2106.09685', 'LoRA paper code repository', 'LoRA code repository: github.com/microsoft/LoRA')]
for x in FOUND['results']: PAGES[x['url']] = (x['title'], x['text'] + '. More. ' * 30)
v, _ = visit(asked='LoRA code repository'); check(not any(p['url'] == 'https://github.com/' for p in v.pages.values()), 'github.com\'s home page beside microsoft/LoRA: not among those found')
check(web.beside(v.pages, [1], {'github.com'}, 'LoRA code repository', 'LoRA code repository', 1) == [3], f'a home page alone, as good otherwise: after a deeper one ({web.beside(v.pages, [1], {"github.com"}, "LoRA code repository", "LoRA code repository", 1)})')
read(v, '1'); c = web.Cites(v); said = c.feed('See [microsoft/LoRA](https://github.com/microsoft/LoRA), [its paper](https://arxiv.org/abs/2106.09685/), [mine](https://made.up/LoRA) and ![x](https://pic.example/x.png) [1].', True)
check(said == 'See [microsoft/LoRA](https://github.com/microsoft/LoRA), [its paper](https://arxiv.org/abs/2106.09685/), mine and ![x](https://pic.example/x.png) [1].', f'a link to an address found: kept; to one made up: its words alone ({said!r})')
v2 = web.Visit('http://none', 'q', '', 32768); v2.number('https://a.example/', 'A'); v2.named |= web.mentioned('code at github.com/microsoft/LoRA. See also https://x.example/p).')
check(v2.known('https://github.com/microsoft/LoRA/') and v2.known('https://x.example/p') and v2.known('http://a.example') and not v2.known('https://github.com/microsoft/other'), 'addresses written on what was found count as found')
c = web.Cites(v); check(''.join(c.feed(x) for x in ['See [micro', 'soft/LoRA](https://git', 'hub.com/microsoft/LoRA) and [x](https://made', '.up/y).']) + c.feed('', True) == 'See [microsoft/LoRA](https://github.com/microsoft/LoRA) and x.', 'a link on its way: held till it is whole')
FOUND['results'] = was_found; PAGES.clear(); PAGES.update(was)
check('Markdown link' in tools.reminded('Find the code repository of LoRA') and '전체 주소를 Markdown 링크로' in tools.reminded('LoRA 공식 코드 저장소 찾아 줘') and 'Markdown' not in tools.reminded(Q) and 'Markdown' not in tools.reminded('국립중앙박물관 주소가 어디야?'), 'told to write the address out, where one is asked for')

# ---------- the newest version: releases and registries first (10) ----------
check(all(map(web.version_q, ('PyTorch 최신 버전이 뭐야?', 'What is the latest stable version of PostgreSQL?', 'which version of node is current', '최신 릴리스 알려줘'))) and not any(map(web.version_q, ('라즈베리파이 최신 모델이 뭐야?', 'Who won the most recent Tour de France?', '파이썬 리스트 뒤집기'))), 'what a question of the newest version is')
check([web.releases(u) for u in ('https://github.com/pytorch/pytorch/releases', 'https://pypi.org/project/torch/', 'https://www.postgresql.org/support/versioning/', 'https://nodejs.org/en/download', 'https://docs.pytorch.org/docs/versions.html', 'https://pytorch.org/', 'https://blog.example/released-cats')] == [True] * 4 + [False] * 3, 'which pages say releases')
check(web.named('PyTorch 최신 버전') == 'PyTorch' and web.named('latest stable version of PostgreSQL') == 'PostgreSQL', f"what it's asked of ({web.named('PyTorch 최신 버전')!r}, {web.named('latest stable version of PostgreSQL')!r})")
FOUND['results'] = [R('https://docs.foolang.dev/versions.html', 'Foolang documentation versions', 'Foolang latest version 2.9 stable'), R('https://pytorch.kr/foolang', 'Foolang 최신 버전 설치', 'Foolang latest version guide'), R('https://namu.wiki/w/Foolang', 'Foolang', 'Foolang latest version'),
                    R('https://github.com/foo/foolang/releases', 'Releases · foo/foolang', 'Foolang 3.2'), R('https://pypi.org/project/foolang/', 'foolang · PyPI', 'foolang')]
v, _ = visit(); n_ = lambda h: next(n for n, p in v.pages.items() if h in p['url'])
got = web.beside(v.pages, [n_('docs.foolang')], {'foolang.dev'}, Q, 'foolang latest version', 2); check(sorted(got) == sorted([n_('github.com'), n_('pypi.org')]), f'asked for the newest version: a releases page and a registry beside what was chosen ({[v.pages[n]["url"] for n in got]})')
got = web.beside(v.pages, [n_('docs.foolang')], {'foolang.dev'}, 'How do I install Foolang?', 'foolang install', 2); check(n_('pypi.org') not in got, 'not for other questions')
FOUND['results'] = FOUND['results'][:3]
said = asyncio.run(web.Visit('http://none', Q, Q, 32768).search('foolang latest version')); check('releases" (or "foolang pypi"' in said, f'no releases among those found: told what to search for ({said[-300:]!r})')
FOUND['results'] = [R('https://github.com/foo/foolang/releases', 'Releases', 'x')]; check('releases page is surest' not in asyncio.run(web.Visit('http://none', Q, Q, 32768).search('foolang latest version')) and 'releases page is surest' not in asyncio.run(web.Visit('http://none', 'How do I install Foolang?', '', 32768).search('foolang install')), 'not where one is among them, nor for other questions'); FOUND['results'] = was_found
check('"stable" 표시는 오래됐을 수' in tools.reminded('PyTorch 최신 버전이 뭐야?') and "'stable' label can be old" in tools.reminded(Q) and 'stable' not in tools.reminded('How do I install Foolang?'), 'told that a docs page\'s stable label can be old')
FEED_ = b'<?xml version="1.0"?><rss><channel><title>PyPI recent updates for torch</title><item><title>2.16.0</title><link>https://pypi.org/project/torch/2.16.0/</link><pubDate>Thu, 17 Dec 2026 15:29:08 GMT</pubDate></item><item><title>2.15.0 &lt;b&gt;</title><pubDate>Wed, 28 Oct 2026</pubDate></item></channel></rss>'
check(web.releases_in('torch', FEED_) == "# torch on PyPI\n\nIts releases, the most recent first (from PyPI's feed of them):\n\n- 2.16.0 (Thu, 17 Dec 2026 15:29:08 GMT)\n- 2.15.0 <b> (Wed, 28 Oct 2026)" and web.releases_in('x', b'<html>no</html>') == '', 'a registry\'s feed of releases, as plain lines')
check(web.FEED.fullmatch('https://pypi.org/project/torch/') and web.FEED.fullmatch('https://pypi.org/project/torch').group(1) == 'torch' and not web.FEED.fullmatch('https://pypi.org/project/torch/2.15.0/') and not web.FEED.fullmatch('https://pypi.org/search/?q=x'), 'PyPI\'s project page, and only it, read from its feed')

# ---------- askcat looks for the releases itself; and reads one (task 57, s5: "v2.9.0 (stable)" from a docs page, where PyPI had 2.16.0) ----------
asked_q = []
async def search_by(base, q):
    asked_q.append(q)
    return {'results': [R('https://github.com/foo/foolang/releases', 'Releases · foo/foolang', 'Foolang 3.2'), R('https://foolang.dev/blog', 'Blog', 'Foolang')] if q.endswith('releases') else FOUND['results'], 'few': False, 'engines': ['x'], 'away': {}}
FOUND['results'] = [R('https://docs.foolang.dev/versions.html', 'Foolang documentation versions', 'Foolang latest version 2.9 stable'), R('https://pytorch.kr/foolang', 'Foolang 최신 버전 설치', 'Foolang latest version guide'),
                    R('https://namu.wiki/w/Foolang', 'Foolang', 'Foolang latest version'), R('https://cats.example/foolang', 'Foolang latest version cats', 'Foolang latest version')]
for x in FOUND['results'] + [R('https://github.com/foo/foolang/releases', 'Releases · foo/foolang', 'Foolang 3.2')]: PAGES[x['url']] = (x['title'], f"{x['text']}. " + 'More words on it. ' * 40)
web.search = search_by
v = web.Visit('http://none', 'Foolang 최신 버전이 뭐야?', '', 32768); said = asyncio.run(v.search('Foolang 최신 버전 2026'))
check(asked_q == ['Foolang 최신 버전 2026', 'Foolang releases'] and [s['q'] for s in v.steps] == asked_q and 'github.com/foo/foolang/releases' in said and 'foolang.dev/blog' not in said, f'none among those found: askcat searches for the releases, as a step, and only a releases page is added ({asked_q}, {said[-400:]!r})')
asyncio.run(v.search('Foolang version')); check(asked_q[-1] == 'Foolang version', 'once an answer')
plan = v.to_read('1, 2, 3'); check(isinstance(plan, tuple) and plan[1]['pages'][-1] == 'https://github.com/foo/foolang/releases' and len(plan[1]['pages']) == 3, f'a releases page found is read, in the place of the last asked for ({plan})')
said = asyncio.run(v.read(plan[1]['pages'])); check("page [5], github.com/foo/foolang/releases, a releases page or registry: the highest version number on it is the newest" in said and said.count('the highest version number') == 1, f'and told what it is ({said[:300]!r})')
asked_q.clear(); v = web.Visit('http://none', 'How do I install Foolang?', '', 32768); asyncio.run(v.search('Foolang install')); plan = v.to_read('1')
check(asked_q == ['Foolang install'] and 'github.com' not in plan[0], 'not for other questions')
web.search = search; FOUND['results'] = was_found; PAGES.clear(); PAGES.update(was)
check(web.of_version('latest PyTorch version 2026') == 'PyTorch' and web.of_version('2026년 PyTorch 최신 버전') == 'PyTorch', 'what a version is asked of, with no year')
check(web.shown_at('https://arxiv.org/abs/2603.01097') == 'arxiv.org/abs/2603.01097' and web.shown_at('https://www.github.com/microsoft/LoRA/') == 'github.com/microsoft/LoRA' and web.shown_at('https://namu.wiki/w/' + '%EB%82%98' * 30) == 'namu.wiki'
      and web.shown_at('https://example.com/a?b=c') == 'example.com', 'where a result is, as the model is shown it: its path where that is short')

# ---------- sources: a site's name in brackets; a link's words only its site; the site the words name (task 57, s5) ----------
def cited_(text, read=(1, 2, 3)):
    v = web.Visit('http://none', 'LoRA papers and code', '', 32768)
    for i, (u, t) in enumerate([('https://arxiv.org/abs/2601.22708', 'A Unified Study of LoRA Variants'), ('https://aclanthology.org/2026.findings-acl.625.pdf', 'Variable-Rank Adaptation: A Survey'), ('https://github.com/microsoft/LoRA', 'microsoft/LoRA: code for loralib'), ('https://github.com/huggingface/peft', 'huggingface/peft: PEFT')]):
        v.pages[v.number(u, t)].update(text=t, rank=i + 1, read=i + 1 in read, nums=web.numbers_in(t))
    c = web.Cites(v)
    return ''.join(c.feed(x) for x in text) + c.feed('', True), [web.host_of(v.pages[n]['url']) for n in v.order], v
got = cited_('The paper says so [arxiv.org]. The loralib code is on GitHub [github.com]. Made up [nowhere.example]. A link [github.com](https://github.com/microsoft/LoRA) and [microsoft](https://github.com/microsoft/LoRA). At [github.com/microsoft/LoRA], not [github.com/made/up].')
check(got[0] == 'The paper says so [1]. The loralib code is on GitHub [2]. Made up nowhere.example. A link [github.com/microsoft/LoRA](https://github.com/microsoft/LoRA) and [microsoft](https://github.com/microsoft/LoRA). At [github.com/microsoft/LoRA](https://github.com/microsoft/LoRA), not github.com/made/up.' and got[1] == ['arxiv.org', 'github.com'],
      f'a site in brackets: its page read, else its name alone; a link whose words are only its site: its address in them ({got[:2]})')
check(cited_('PEFT supports LoRA [github.com].', read=(1, 2))[2].pages[4] and cited_('PEFT supports LoRA [github.com].', read=(1, 2))[1] == [], 'of a site with none read: one found, which beside pages read is not pointed to')
got = cited_('The arXiv paper gives a taxonomy [1], while the ACL Anthology paper covers a survey [1]. The survey on aclanthology [2]. GitHub and arXiv both [1]. 나무위키에 따르면 [1].')
check(got[0] == 'The arXiv paper gives a taxonomy [1], while the ACL Anthology paper covers a survey [2]. The survey on aclanthology [2]. GitHub and arXiv both [1]. 나무위키에 따르면 [1].', f'the words before a number name another site read: that one ({got[0]!r})')
check(cited_('ACL Anthology has 2601.22708 [1].')[0] == 'ACL Anthology has 2601.22708 [1].', "not where the named one hasn't the sentence's figures")
v_ = cited_('x')[2]; v_.asked = 'GitHub code for LoRA'; c_ = web.Cites(v_); check(c_.feed('GitHub has a survey [2].', True) == 'GitHub has a survey [1].' and [web.host_of(v_.pages[n]['url']) for n in v_.order] == ['aclanthology.org'], 'not a name in what was asked (PyTorch, of pytorch.org)')
check(cited_('See [arxiv.org/abs/2601.22708](arxiv.org/abs/2601.22708) and [x](made.up/p).')[0] == 'See [arxiv.org/abs/2601.22708](https://arxiv.org/abs/2601.22708) and x.', 'a link with no https://: given it, where askcat came across the address')
check('아직 읽지 않은 결과도' not in tools.reminded('PyTorch 최신 버전이 뭐야?') and '읽지 않은 결과도' in tools.reminded('LoRA 최근 논문 찾아 줘') and 'also those not read' in tools.reminded('Find recent papers on LoRA variants with arXiv links.') and 'also those not read' not in tools.reminded(Q), 'asked for papers: every one that fits, each with its address')
check('never again as if another source said it' in tools.reminded(Q, True, True) and '두 번 쓰지 마세요' in tools.reminded('엔비디아 주가 지금 얼마야?', True, True), 'several sites: each figure once')

# ---------- no web: why, and how it's turned on (16) ----------
check(tools.no_web('off', True, 'en').count('Web search is off in this chat') == 1 and 'globe button (Web search)' in tools.no_web('off', False, 'en') and '‘자동’이나 ‘항상’' in tools.no_web('off', False, 'ko'), 'off in the chat: said so, with the menu\'s names')
check('Settings → Server settings → Web search' in tools.no_web('none', True, 'en') and '설정 → 서버 설정 → 웹 검색' in tools.no_web('none', True, 'ko') and "The server's admin can turn it on" in tools.no_web('none', False, 'en') and '서버 관리자가 웹 검색을 켤 수 있어요' in tools.no_web('none', False, 'ko') and '설정' not in tools.no_web('none', False, 'ko'), 'none on the server: the admin told where, anyone else who can')
check(tools.no_web('', True, 'en') == tools.no_web(False, True, 'ko') == '' and 'Do not say it for other questions' in tools.no_web('off', True, 'en'), 'nothing where it can search, or takes no tools; not said for other questions')
# (task 57, 1 and 5: told only with a question whose answer goes out of date; never with a recipe, a translation, a summary)
check(all(tools.no_web('none', True, 'ko', q) for q in ('PyTorch 최신 버전이 뭐야?', '오늘 서울 날씨 어때?', '이번 주 원달러 환율 얼마야?', 'What is the weather in Seoul tomorrow?'))
      and not any(tools.no_web('none', True, 'ko', q) for q in ('김치찌개 2인분 레시피 알려줘', '"윤슬"은 영어로 한 단어로 뭐라고 해?', '이 논문 핵심만 요약해 줘.', '문법만 고쳐 줘', 'How do I reverse a list in Python?', '해운대 맛집 10곳 추천해 줘'))
      and 'answer it fully from what you know' in tools.no_web('off', True, 'en', 'latest news'), 'the no-web sentence only for questions that need the web now')
check(tools.dated('부산 해운대랑 광안리 근처 맛집을 10곳 정도 소개해 줘') and tools.dated('Good restaurants near Gwangalli?') and not tools.dated('오늘 문 연 맛집') and not tools.dated('김치찌개 레시피')
      and '끝에 한 줄로만' in tools.DATED_NOTE['ko'], 'places and prices: answered from what it knows, a line that it may have changed')


# ---------- the rounds: one card for all of them; Stop in the middle ----------
SAID = []
class Permits:
    def __init__(self, say): self.say, self.refused, self.asked = say, set(), []
    async def may(self, t, what, also=lambda: None, new=(), view=None, got=None, args=None):  # (as perm.py's)
        self.asked.append((t.name, what))
        if self.say == 'no' and t.name == 'read_page': self.refused.add((t.name, what))  # (as perm.py's)
        return ('no', 'The person said no.') if self.say == 'no' and t.name == 'read_page' else (self.say if self.say != 'no' else 'once', '')


def go(say, stop=None, says=None, given='', always=False):
    v = web.Visit('http://none', Q, given or Q, 32768); p, bodies, out = Permits(say), [], []

    async def ask(r):
        bodies.append(r); n = sum(m['role'] == 'tool' for m in r['messages'])
        if says and n == 1: yield chunk('i', 'm', {'content': says})
        elif n < 2: yield chunk('i', 'm', {'tool_calls': [{'index': 0, 'id': f'c{n}', 'function': {'name': ['web_search', 'read_page'][n], 'arguments': ['{"query": "foolang"}', '{"page": "1"}'][n]}}]})
        else: yield chunk('i', 'm', {'content': 'It is 3.2 [6].'})
        yield chunk('i', 'm', finish='stop')

    async def all_():
        async for c in tools.rounds(ask, {'model': 'm', 'messages': [{'role': 'user', 'content': Q}]}, v, False, p, tools.offered()):
            out.append(c)
        SAID.append(''.join((ch.get('delta') or {}).get('content') or '' for c in out for ch in c.get('choices') or []))

    async def run():
        t = asyncio.ensure_future(all_())
        if stop:
            end = time.monotonic() + 5
            while len(ON) < 3 and time.monotonic() < end: await asyncio.sleep(0.005)
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)
        else:
            await t
    asyncio.run(run()); return v, p, bodies
v, p, bodies = go('once'); cards = [w for n, w in p.asked if n == 'read_page']; check(len(cards) == 1 and cards[0].split('\n') == [s['url'] for s in v.steps if s['k'] == 'read'] and len(cards[0].split('\n')) == 3, f'"Ask each time": one card, with each address ({cards})')
check('which says what' in bodies[-1]['messages'][-1]['content'], 'the note after them says what to do with several')
v, p, bodies = go('go', says='Just 3.1, I think.'); check(len(hosts(v)) == 3 and 'I think' not in SAID[-1] and SAID[-1].strip() == 'It is 3.2 [6].' and len(bodies) == 3, f'it would answer from the few lines of the results: not let out; askcat reads for it, and it answers from the pages ({SAID[-1]!r}, {hosts(v)})')
v, _, bodies = go('go', says='It is so.', given='see https://mine.org/doc'); check(SAID[-1] == 'It is so.' and hosts(v) == [], 'not where the person gave an address')
was_found = FOUND['results']; FOUND['results'] = [R('https://shop.net/fool', 'Garden tools on sale', 'spades'), R('https://www.youtube.com/watch', 'Foolang latest version video', 'latest version of Foolang')]; v, _, bodies = go('go', says='I found none.'); check(SAID[-1] == 'I found none.' and hosts(v) == [], 'nor where nothing found is worth reading'); FOUND['results'] = was_found
v, p, bodies = go('no', says='From the lines: 3.1.'); check(hosts(v) == [] and len([1 for n, _ in p.asked if n == 'read_page']) == 1 and SAID[-1].strip() == 'It is 3.2 [6].', 'asked of the person, and refused: none is read, and no second card')
v, p, _ = go('no'); check(hosts(v) == [] and len([1 for n, _ in p.asked if n == 'read_page']) == 1, 'refused: none of them is read')
for u in PAGES: PAGES[u] = (30, was[u])
web.AT_ONCE = 5; at = time.monotonic(); v, _, bodies = go('once', stop=True); check(time.monotonic() - at < 3 and not ON and len(bodies) == 2, 'Stop in the middle: all three let go of at once, and nothing more asked')
print(f'all passed ({checks})')
