"""A tool's call a model wrote out as words (leaked.py), and an answer that came to nothing after tools were used (tools.rounds), with fakes: never shown, not for a moment; run where it's read for certain, by the same permission as any
other; else an answer in words asked for, once; and one who asks about such calls is answered.
Run: uv run python tests/test_leaked.py"""
import _folder  # (first)
import asyncio
import json
import sys

from askcat_server import perm, tools, web
from askcat_server.leaked import Leaked, spoken_of
from askcat_server.providers.base import chunk

checks = 0


def check(ok, what):
    global checks
    checks += 1
    if not ok:
        print('FAIL', what, flush=True)
        sys.exit(1)


NAMES = ['web_search', 'read_page', 'remember']
Q = '<|"|>'
TOOLS = [tools.TOOLS['web_search'], tools.TOOLS['read_page'], tools.Tool('remember', 'x', {'fact': {'type': 'string'}, 'instead_of': {'type': 'string'}}, None, 'read'), tools.Tool('erase', 'x', {'x': {'type': 'string'}}, None, 'lasting')]


def through(text, cut=1, names=NAMES, off=False):
    """(what was shown, the whole of what was ever let out on the way, the Leaked)"""
    k, out, way = Leaked(names, off), '', []
    for i in range(0, len(text), cut):
        out += k.feed(text[i:i + cut]); way.append(out)
    out += k.end()
    return out, way, k


# ---------- what's a call, what isn't; however it's cut as it comes ----------
R1 = f'call:read_page{{page:{Q}1{Q}}}<tool_call|><|tool_response>'  # (seen: gemma4:e4b, 2026-12-20)
for text, shown, read in (
        (R1, '', ('read_page', {'page': '1'})), ('<|tool_response>', '', None), (f'<|tool_call>call:web_search{{query:{Q}seoul weather{Q}}}<tool_call|>', '', ('web_search', {'query': 'seoul weather'})),
        ('call:read_page{page:1}', '', ('read_page', {'page': '1'})), (f'\n\n{R1}', '\n\n', ('read_page', {'page': '1'})), (f'Let me look.\n{R1}', 'Let me look.\n', ('read_page', {'page': '1'})), (f'Let me look.{"<|tool_call>" + R1}', 'Let me look.', ('read_page', {'page': '1'})),
        (f'call:read_page{{page:{Q}1', '', None), (f'{R1}{R1}', '', None), ('call:read_page{}', '', None), (f'call:read_page{{pages:{Q}1{Q}}}', '', None), (f'call:read_page{{page:{Q}1{Q},all:true}}', '', None), (f'call:read_page{{page:{Q}1{Q},}}', '', None), (f'call:read_page{{page:{Q}1{Q}}} and so on', '', None),
        (f'call:remember{{fact:{Q}Keeps bees, two hives{Q},instead_of:{Q}{Q}}}', '', ('remember', {'fact': 'Keeps bees, two hives', 'instead_of': ''})),
        ('remember(fact="Keeps bees", instead_of="")', '', ('remember', {'fact': 'Keeps bees', 'instead_of': ''})), ('`remember(fact="날짜는 2026-01-31처럼 써 줘.", instead_of="")`\n\n날짜 표기 방식을 기억했습니다.', '', ('remember', {'fact': '날짜는 2026-01-31처럼 써 줘.', 'instead_of': ''})),
        ('remember(fact="Keeps bees", instead_of=None)', '', None),  # (seen; not all that it needs: in doubt)
        ('{"name": "web_search", "arguments": {"query": "x"}}', '', ('web_search', {'query': 'x'})), ('<tool_call>\n{"name": "web_search", "arguments": {"query": "x"}}\n</tool_call>', '', ('web_search', {'query': 'x'})),
        (f'read_page{{page:{Q}1{Q}}}', '', ('read_page', {'page': '1'})), ('read_page{page:\n\nthe page is needed first', '', None), ('read_page{ page : 1}', '', ('read_page', {'page': '1'})),  # (the first words of all, without its "call:": seen, 2026-12-20)
        ('<tool_call>{"name": "nothing_such", "arguments": {}}</tool_call>', '', None)):
    for cut in (1, 2, 3, 7, 1000):
        out, way, k = through(text, cut)
        check(out == shown and k.found and all(shown.startswith(w) for w in way) and k.call(TOOLS) == read, f'a call, by {cut}: {text!r} → {out!r}, {k.call(TOOLS)}')
for text in ('Plain words, and more.', 'I call: read this page { it is good }', 'The call:read_page part comes later in this line: call:read_page{page}', '```\ncall:read_page{page:1}<tool_call|>\n```\nThat is how.', 'It writes `<|tool_call>` first, then the name.', 'Use `call:read_page{…}` there.',
             '```python\nremember(fact="x", instead_of="")\n```', 'a < b and <toolbox> and [TOOLS]', 'remember(that the sea is cold)', 'remember the milk', '{"name": "Kim", "age": 3}', '{"name": "web', 'web_search is a tool.', 'Then `remember(fact="x", instead_of="")` is called.', 'call', '<|', '<|tool', 'x\n~~~\n<|tool_response>\n~~~',
             '`read_page` reads a page', '한국어로 씁니다.\n- 하나\n- 둘', 'call:unknown{a:1}', 'read_page{}', 'read_page{1, 2}', 'unknown{page:1}', 'It is so:\nread_page{page:1}', 'read_page{page', '`read_page{page:1}` is how'):
    for cut in (1, 3, 1000):
        out, way, k = through(text, cut)
        check(out == text and not k.found, f'words, by {cut}: {text!r} → {out!r}')
# (next-44: a call of any tool here written mid-answer, on its own line or after a colon (tabcat: "…사용하겠습니다: tabcat_change_settings(theme='dark')"),
# and one named by an app's name (bibcat: "bibcat: bibcat(ids=[…])"), `app.tool(` or `app:tool(`)
APPN = [*NAMES, 'tabcat_change_settings', 'dbcat_list', 'bibcat_check', 'bibcat_find']
APPT = [*TOOLS, tools.Tool('tabcat_change_settings', 'x', {'theme': {'type': 'string'}}, None, 'change'), tools.Tool('dbcat_list', 'x', {'path': {'type': 'string'}}, None, 'read', optional=('path',)),
        tools.Tool('bibcat_check', 'x', {'ids': {'type': 'array'}}, None, 'read'), tools.Tool('bibcat_find', 'x', {'query': {'type': 'string'}}, None, 'read')]
def through_apps(text, cut):
    k, out, way = Leaked(APPN, False, ['tabcat_change_settings'], ['tabcat', 'dbcat', 'bibcat']), '', []
    for i in range(0, len(text), cut):
        out += k.feed(text[i:i + cut]); way.append(out)
    return out + k.end(), way, k
for text, shown, read, bare in (
        ("아래 도구를 사용하겠습니다: tabcat_change_settings(theme='dark')", '아래 도구를 사용하겠습니다: ', ('tabcat_change_settings', {'theme': 'dark'}), ''),
        ("I'll change it now.\ntabcat_change_settings(theme=\"dark\")", "I'll change it now.\n", ('tabcat_change_settings', {'theme': 'dark'}), ''),
        ('dbcat_list(path="내 파일")', '', ('dbcat_list', {'path': '내 파일'}), ''),  # (a read tool's call as the whole answer: dbcat's check)
        ('즐겨찾기를 볼게요.\ndbcat_list(path="내 파일")', '즐겨찾기를 볼게요.\n', ('dbcat_list', {'path': '내 파일'}), ''),
        ('Here: `dbcat_list(path="x")`', 'Here: ', ('dbcat_list', {'path': 'x'}), ''),
        ("bibcat: bibcat(ids=['p1', 'p2'])", 'bibcat: ', None, 'bibcat'),
        ("bibcat.check(ids=['p1', 'p2'])", '', ('bibcat_check', {'ids': ['p1', 'p2']}), ''),
        ("서지를 확인할게요.\nbibcat:find(query=\"LoRA\")", '서지를 확인할게요.\n', ('bibcat_find', {'query': 'LoRA'}), ''),
        ('It is called so:\nremember(fact="x", instead_of="")', 'It is called so:\n', ('remember', {'fact': 'x', 'instead_of': ''}), '')):
    for cut in (1, 2, 5, 1000):
        out, way, k = through_apps(text, cut)
        check(out == shown and k.found and all(shown.startswith(w) for w in way) and k.call(APPT) == read and k.bare == bare, f'a call mid-answer, by {cut}: {text!r} → {out!r}, {k.call(APPT)}, {k.bare!r}')
for text in ('Time: 10:30, and more.', 'See https://example.com/a(b=1)', 'Note: remember(that the sea is cold)', 'bibcat is an app: it keeps papers.', 'Then `dbcat_list` lists them.', 'Use bibcat (the app) for that.',
             'In bibcat.find there is more', 'tabcat: tabs, groups and workspaces.'):
    for cut in (1, 3, 1000):
        out, way, k = through_apps(text, cut)
        check(out == text and not k.found, f'words, by {cut}: {text!r} → {out!r}')
out, way, _ = through('Once upon a time there was a fox.\nIt ran.'); check(all(len(w) >= i for i, w in enumerate(way)), 'ordinary words come as they are written, not held')
check(through(R1, off=True)[0] == R1, 'spoken of: nothing held')
for x in ('show me what a tool call looks like', '도구 호출 형식 예시를 보여 줘', 'what does <|tool_response> mean?', 'write a function call in JSON'):
    check(spoken_of(x), f'about such calls: {x}')
for x in ('Who won the most recent Tour de France?', '오늘 환율 알려 줘', 'Remember that I keep bees', 'call my mother a nice name'):
    check(not spoken_of(x), f'not about them: {x}')


# ---------- the rounds ----------
class Permits:
    def __init__(self, say='go'): self.say, self.refused, self.asked = say, set(), []

    async def may(self, t, what, also=lambda: None, new=(), view=None, got=None, args=None):  # (as perm.py's)
        self.asked.append((t.name, what))
        return (self.say, 'The person said no.' if self.say == 'no' else '')


def go(*says, asked='who won?', say='go', always=False, offered=None, put=(), told=False):
    """The rounds over, the model saying these in turn (words, a list of calls, or both); what came of it"""
    bodies, ran, sent = [], [], []
    visit, put = web.Visit('http://none', asked, asked, 64_000), list(put)  # (`put`: what the tools of each round put in the answer)

    async def run(v, a, once):
        ran.append(a); v.steps.append({'k': 'search', 'q': 'q', 'state': 'done', 'n': 1}); v.number('https://one.example/', 'One')
        return 'It is 42.'
    ts = offered or [tools.Tool(t.name, 'x', t.params, run, t.kind, web=t.web) for t in TOOLS]

    async def ask(r):
        bodies.append(r); x = says[min(len(bodies), len(says)) - 1]; text, calls = x if isinstance(x, tuple) else (x, [])
        for i in range(0, len(text), 3):
            yield chunk('i', 'm', {'content': text[i:i + 3]})
        if calls:
            yield chunk('i', 'm', {'tool_calls': [{'index': i, 'id': f'c{i}', 'function': {'name': n, 'arguments': json.dumps(a)}} for i, (n, a) in enumerate(calls)]})
        yield chunk('i', 'm', finish='tool_calls' if calls else 'stop')

    async def all_():
        p, out = Permits(say), ''
        async for c in tools.rounds(ask, {'model': 'm', 'messages': [{'role': 'user', 'content': asked}]}, visit, always, p, ts, placed=lambda: put.pop(0) if put else '', told=lambda: told):
            for ch in c.get('choices') or []:
                out += (ch.get('delta') or {}).get('content') or ''; sent.append(out)
        return out, p
    out, p = asyncio.run(all_())
    return {'text': out, 'sent': sent, 'bodies': bodies, 'ran': ran, 'permits': p, 'visit': visit}


S = ('', [('web_search', {'query': 'q'})])
told = lambda b: json.dumps(b['messages'], ensure_ascii=False)
g = go(S, '', 'It was Kim.'); check(g['text'] == 'It was Kim.' and len(g['bodies']) == 3 and g['bodies'][2]['tool_choice'] == 'none' and 'It is 42.' in told(g['bodies'][2]) and 'No tool can be called any more' in told(g['bodies'][2]) and not g['visit'].wordless, 'nothing after a search: asked for once more, with what was found, without tools')
g = go(S, '[1]', 'It was Kim.'); check(g['text'].endswith('It was Kim.') and len(g['bodies']) == 3, 'only the number of a page: no answer either')
g = go(S, '', '', 'never'); check(g['text'] == '' and len(g['bodies']) == 3 and g['visit'].wordless, 'nothing then either: no third time, and said so')
g = go(S, R1, 'It was Kim.'); check(g['text'] == 'It was Kim.' and g['ran'] == [{'query': 'q'}, {'page': '1'}] and g['permits'].asked[-1][0] == 'read_page' and 'tool_choice' not in g['bodies'][2], 'a call read for certain: run, by the same permission, and the model goes on')
check(not any('call:' in x or '<|' in x for x in g['sent']) and 'call:read_page' not in told(g['bodies'][-1]) and g['bodies'][-1]['messages'][-2]['tool_calls'][0]['function']['name'] == 'read_page' and g['bodies'][-1]['messages'][-2]['content'] == '', 'never shown, and told to the model again as a call, not as words')
g = go(S, R1, R1, 'It was Kim.'); check(g['text'] == 'It was Kim.' and len(g['ran']) == 2 and g['bodies'][3]['tool_choice'] == 'none', 'a second one isn\'t run: an answer in words is asked for')
g = go(S, '<|tool_response>', 'It was Kim.'); check(g['text'] == 'It was Kim.' and len(g['ran']) == 1 and not any('<' in x for x in g['sent']), 'one that says nothing: asked for in words')
g = go(S, R1, say='no'); check(g['ran'] == [] and all(a[0] in ('web_search', 'read_page') for a in g['permits'].asked), 'what the person doesn\'t allow isn\'t run, written as words or not')
g = go('erase(x="all")', 'Done.', say='no'); check(g['ran'] == [] and g['permits'].asked == [('erase', '{"x": "all"}')], 'one that can\'t be undone: asked about, as any')
g = go(S, 'Let me see.\n<|tool_response>', ''); check(g['text'].startswith('Let me see.') and '<' not in g['text'] and g['visit'].wordless, 'words on the way to it, and then none: no answer came')
g = go(S, 'Let me see.\n<|tool_response>', 'It was Kim.'); check(g['text'] == 'Let me see.\n\n\nIt was Kim.', f'the answer after the words before it ({g["text"]!r})')
g = go('<|tool_response>', 'Hello.', asked='hi'); check(g['text'] == 'Hello.' and g['bodies'][1]['messages'][-1]['role'] == 'system', 'at the very first: asked for in words too')
g = go(S, '', put=['a chart']); check(len(g['bodies']) == 2 and not g['visit'].wordless, 'a chart put in the answer, and no words after it: that is the answer')
g = go(S, '', told=True); check(len(g['bodies']) == 2 and not g['visit'].wordless, 'a drawing that failed, said by the page itself, and no words: not asked for again, nor called empty')
g = go('', asked='hi'); check(len(g['bodies']) == 1 and not g['visit'].wordless, 'nothing, with no tool used: as before')
g = go(R1, asked='show me what a tool call looks like'); check(g['text'] == R1 and g['ran'] == [] and len(g['bodies']) == 1, 'asked for such a thing: it is the answer')
g = go(S, f'It looks so:\n```\n{R1}\n```'); check(R1 in g['text'] and len(g['bodies']) == 2, 'in a code block: words')
g = go(R1, 'It was Kim.', always=True); check(g['text'] == 'It was Kim.' and g['ran'], 'told to look things up always: the same')
g = go(*[('', [('web_search', {'query': f'q{i}'})]) for i in range(7)], ''); check(len(g['bodies']) == tools.ROUNDS and g['visit'].wordless, f'the limit on rounds holds: the last one empty isn\'t asked again ({len(g["bodies"])})')
g = go(*[('', [('web_search', {'query': f'q{i}'})]) for i in range(7)], R1); check(len(g['bodies']) == tools.ROUNDS and g['text'] == '' and len(g['ran']) == 7 and g['visit'].wordless, 'nor is a call in it run')
g = go(('', [('web_search', {'query': 'q'})]), '', '날씨는 맑아요.', asked='오늘 날씨 어때?'); check('한국어 문장으로' in told(g['bodies'][2]), 'asked for in the person\'s language')
# (a call Ollama couldn't read, after words of the round were shown: asked for again once, the words kept, not the answer ended)
from askcat_server.providers.base import ProviderError


def broken_then(*after):
    bodies, out = [], []

    async def ask(r):
        bodies.append(r)
        if len(bodies) == 1:
            yield chunk('i', 'm', {'content': 'Let me plan.'})
            raise ProviderError(502, 'ollama: invalid arguments in call to tool "plan": invalid character looking for beginning of value')
        yield chunk('i', 'm', {'content': after[min(len(bodies), len(after) + 1) - 2]})
        yield chunk('i', 'm', finish='stop')

    async def all_():
        visit = web.Visit('http://none', 'plan it', 'plan it', 64_000)
        async for c in tools.rounds(ask, {'model': 'm', 'messages': [{'role': 'user', 'content': 'plan it'}]}, visit, False, Permits(), [tools.Tool('plan', 'x', {}, None, 'read')]):
            for ch in c.get('choices') or []:
                out.append((ch.get('delta') or {}).get('content') or '')
    asyncio.run(all_())
    return ''.join(out), bodies


text, bodies = broken_then('Planned.')
check(text == 'Let me plan.\n\nPlanned.' and len(bodies) == 2 and 'could not be read' in told(bodies[1]), f'a call that could not be read after words: asked again once ({text!r})')
tools.AGAIN_SAID = False
try:
    broken_then('Planned.')
    check(False, 'AGAIN_SAID off: as before, the answer ends')
except ProviderError:
    check(True, 'AGAIN_SAID off: as before, the answer ends')
tools.AGAIN_SAID = True
# (task 57: "bibcat_outline()", a call of a tool that takes nothing, as the whole answer: quiet.py showed it as "bibcat")
outline_ = tools.Tool('bibcat_outline', 'x', {}, None, 'read')
for cut in (1, 3, 1000):
    out_, _, k_ = through('bibcat_outline()', cut, ['bibcat_outline'])
    check(out_ == '' and k_.found and k_.call([outline_]) == ('bibcat_outline', {}), f'a call with nothing given, by {cut}: held and read ({out_!r})')
check(through('Use bibcat_outline() to list them.', 3, ['bibcat_outline'])[0] == 'Use bibcat_outline() to list them.', 'told of in words: shown')
# ---------- task 57 A: a call written as Python in brackets or a code block (gemma4:e4b in a long review chat), read leniently ----------
MF = tools.Tool('make_file', 'x', {'name': {'type': 'string'}, 'format': {'type': 'string'}, 'content': {'type': 'string'}, 'from': {'type': 'string'}, 'folder': {'type': 'string'}}, None, 'change', optional=('content', 'from', 'folder'))
MF_NAMES = ['make_file', 'web_search']
REVIEW = '## LoRA review\\n\\n**Summary**\\nThe method\\\'s idea: $\\sim$100B fewer. "Low-rank" is the key.'
WANT = {'name': 'LoRA_Review', 'format': 'pdf', 'content': '## LoRA review\n\n**Summary**\nThe method\'s idea: $\\sim$100B fewer. "Low-rank" is the key.', 'folder': ''}
for text, shown, read in (
        (f'PDF로 만들어 드릴게요.\n\n[make_file(name="LoRA_Review", format="pdf", content="{REVIEW}", folder="")]\n\n파일이 생성되었습니다.', 'PDF로 만들어 드릴게요.\n\n', WANT),
        (f'PDF로 만들어 드릴게요.\n\n[make_file(name="LoRA_Review", format="pdf", content="{REVIEW}", folder="")\n\n\n\n```\n[make_file(name="LoRA_Review", format="pdf", content="{REVIEW}", folder="")]\n```', 'PDF로 만들어 드릴게요.\n\n', WANT),  # (its bracket left out, then again in a code block: seen)
        ('저장했습니다.\n\n[make_file(name="R", format="md", content="귀 논문 "LORA"을 읽었습니다.\\n\\n점수: 9/10", folder="")]', '저장했습니다.\n\n', {'name': 'R', 'format': 'md', 'content': '귀 논문 "LORA"을 읽었습니다.\n\n점수: 9/10', 'folder': ''}),  # (quotes inside unescaped)
        ('Here.\n[make_file(name="R", format="md", content="# T\n\nbody, with (brackets) and \\"quotes\\"\n")]\nDone.', 'Here.\n', {'name': 'R', 'format': 'md', 'content': '# T\n\nbody, with (brackets) and "quotes"\n'}),  # (over many lines)
        ('Saving it.\n\n```python\nmake_file(name="R", format="md", content="x")\n```\nSaved.', 'Saving it.\n\n', {'name': 'R', 'format': 'md', 'content': 'x'}),  # (in a code block: a tool that changes something)
        ('Saving it.\n```\n[make_file(name="R", format="md", content="x")]\n```', 'Saving it.\n', {'name': 'R', 'format': 'md', 'content': 'x'}),
        ('[make_file(name="R", format="md")', '', {'name': 'R', 'format': 'md'}),  # (its closing bracket left out; make_file itself asks for the text)
        ('[make_file(format="md")]', '', None),  # (not all it needs: in doubt)
        ('make_file(name="R", format="md", content="약점 2: (Table 15)") "R.md" 파일을 만들었습니다.', '', {'name': 'R', 'format': 'md', 'content': '약점 2: (Table 15)'}),  # (words after it on its line: seen for pdfcat_annotate)
        ('저장하겠습니다.\n\nmake_file(name="R", format="md", content="# 리뷰\\n\\n귀 논문 \\"LORA\\"")\n\n저장했습니다.', '저장하겠습니다.\n\n', {'name': 'R', 'format': 'md', 'content': '# 리뷰\n\n귀 논문 "LORA"'}),  # (bare, further on: seen in this task's trial, 3/10)
        ('(파일 생성 중...)\n`make_file(name="R", format="pdf", content="x")`', '(파일 생성 중...)\n', {'name': 'R', 'format': 'pdf', 'content': 'x'}),
        ('[make_file(name="R", format="md", content="never closed', '', None)):
    for cut in (1, 3, 7, 1000):
        k, out, way = Leaked(MF_NAMES, False, ['make_file']), '', []
        for i in range(0, len(text), cut):
            out += k.feed(text[i:i + cut]); way.append(out)
        out += k.end()
        got = k.call([MF, TOOLS[0]])
        check(out == shown and k.found and all(shown.startswith(w) for w in way) and got == (('make_file', read) if read else None) and k.named() == 'make_file', f'a printed call, by {cut}: {text[:60]!r} → {out!r}, {got}')
for text in ('Files are made so:\nmake_file is a tool', 'It can be:\nmake_file()', 'A code block:\n```python\nprint("make_file")\n```\nEnd.', 'One:\n```\nmake_file is how files are made\n```', '```\n```', '``inline`` and `make_file`', 'Use [make_file] to save.', 'See [the docs](x).', 'Text\n```\nweb_search(query="x")\n```'):
    for cut in (1, 3, 1000):
        k, out = Leaked(MF_NAMES, False, ['make_file']), ''
        for i in range(0, len(text), cut):
            out += k.feed(text[i:i + cut])
        out += k.end()
        check(out == text and not k.found, f'words, with make_file offered, by {cut}: {text!r} → {out!r}')


def made(*says, asked='PDF로 저장해 줘'):
    ran = []

    async def run(v, a, once):
        ran.append(a)
        return 'Made "R.pdf". Now say so in one short sentence.'
    return go(*says, asked=asked, offered=[tools.Tool('make_file', 'x', MF.params, run, 'change', optional=MF.optional)]), ran


P = 'PDF로 만들게요.\n\n[make_file(name="R", format="pdf", content="# 리뷰\\n\\n본문 "LoRA" 끝.", folder="")\n\n파일이 생성되었습니다.'
(g, ran) = made(P, 'R.pdf를 만들었어요.')
check(ran == [{'name': 'R', 'format': 'pdf', 'content': '# 리뷰\n\n본문 "LoRA" 끝.', 'folder': ''}] and g['permits'].asked[0][0] == 'make_file' and 'make_file(' not in g['text'] and '생성되었습니다' not in g['text']
      and g['text'] == 'PDF로 만들게요.\n\n\n\nR.pdf를 만들었어요.', f'a printed call: run through the same permission, never shown ({g["text"]!r})')
check(not any('make_file(' in x for x in g['sent']) and g['bodies'][1]['messages'][-2]['tool_calls'][0]['function']['name'] == 'make_file', 'nor shown for a moment; told to the model as a call')
(g, ran) = made(('', [('make_file', {'name': 'R', 'format': 'pdf', 'content': '# 리뷰'})]), '만들었어요.\n\n[make_file(name="R", format="pdf", content="# 리뷰")]')
check(len(ran) == 1 and g['text'] == '만들었어요.\n\n' and len(g['bodies']) == 2, f'the real call, then the same printed after it: run once, the printed one held back ({g["text"]!r})')
(g, ran) = made(('Saving.\n```\nmake_file(name="R", format="md", content="x")\n```', [('make_file', {'name': 'R', 'format': 'md', 'content': 'x'})]), 'Saved.')
check(len(ran) == 1 and 'make_file(' not in g['text'], 'the real call and the printed one in the same round: run once, the printed one held back')
(g, ran) = made(('', [('make_file', {'name': 'R', 'format': 'md', 'content': 'x'})]), 'And the PDF.\n[make_file(name="R", format="pdf", content="x")]', 'Both made.', asked='md랑 pdf로 저장해 줘')
check([a['format'] for a in ran] == ['md', 'pdf'] and g['text'].endswith('Both made.'), 'another call (another format) printed after a real one: run too')
(g, ran) = made('[make_file(name="R", format="pdf", content="x")]', asked='how do I call make_file? show the function call')
check(ran == [] and 'make_file(' in g['text'], 'asked about such calls: the answer, as it is')
# (task 57, s1 2: a panel's whole answer was `pdfcat_list_files()`; an app's tool not picked for the question (spare) is read too)
LF = tools.Tool('pdfcat_list_files', 'x', {}, None, 'read')
for text in ('pdfcat_list_files()', '`pdfcat_list_files()`', '\npdfcat_list_files()\n\nThe file is…'):
    for cut in (1, 3, 1000):
        k, out = Leaked(['pdfcat_list_files'], False), ''
        for i in range(0, len(text), cut):
            out += k.feed(text[i:i + cut])
        out += k.end()
        check(out.strip() == '' and k.found and k.call([LF]) == ('pdfcat_list_files', {}), f'a call with nothing given, by {cut}: {text!r} → {out!r}')
for text in ('Files are listed so:\npdfcat_list_files()', 'pdfcat_list_files() lists them.'):
    out, _, k = through(text, 3, ['pdfcat_list_files'])
    check(out == text and not k.found, f'told of: {text!r}')

# ---------- next-40-leaked: a call written as JSON ({"tool_name": …, "params": …} and the like), in a ```json block or mid-answer, read leniently ----------
JM = '```json\n{"tool_name": "make_file", "params": {"name": "Notes", "format": "md", "content": "# Notes\\n\\nA line about tide pools."}}\n```'
JM_ARGS = {'name': 'Notes', 'format': 'md', 'content': '# Notes\n\nA line about tide pools.'}
BROKEN_ = '```json\n{\n  "tool_name": "make_file",\n  "params": {\n    "name": "R",\n    "format": "md",\n    "content": "# 리뷰\n\n귀 논문 "LoRA"는 \\_좋다. It\\\'s $\\sim$ fine.\\n끝"\n  }\n```'  # (broken escapes, raw lines, quotes unescaped, its last brace left out)
for text, shown, read in (
        (f'Here is the file.\n\n{JM}', 'Here is the file.\n\n', ('make_file', JM_ARGS)),
        (f'네, 파일로 만들어 드릴게요.\n\n{JM}\n\n파일이 만들어졌습니다.', '네, 파일로 만들어 드릴게요.\n\n', ('make_file', JM_ARGS)),
        (JM.replace('```json', '```'), '', ('make_file', JM_ARGS)),  # (a bare fence)
        ('Saving it now.\n{"name": "make_file", "arguments": {"name": "Notes", "format": "md", "content": "# Notes\\n\\nA line about tide pools."}}\nDone.', 'Saving it now.\n', ('make_file', JM_ARGS)),  # (mid-answer, no fence)
        ('첫 줄.\n\n{"tool": "make_file", "args": {"name": "Notes", "format": "md", "text": "# Notes\\n\\nA line about tide pools."}}', '첫 줄.\n\n', ('make_file', JM_ARGS)),  # ("text" for its content)
        ('Let me look.\n```JSON\n{"function": "web_search", "parameters": {"query": "tide tables"}}\n```', 'Let me look.\n', ('web_search', {'query': 'tide tables'})),
        ('{"name": "web_search", "arguments": "{\\"query\\": \\"tide tables\\"}"}', '', ('web_search', {'query': 'tide tables'})),  # (its arguments as a string of JSON)
        (f'정리했어요.\n\n{BROKEN_}', '정리했어요.\n\n', ('make_file', {'name': 'R', 'format': 'md', 'content': '# 리뷰\n\n귀 논문 "LoRA"는 \\_좋다. It\'s $\\sim$ fine.\n끝'}))):
    for cut in (1, 2, 3, 7, 1000):
        out, way, k = through(text, cut, [*NAMES, 'make_file'])
        got = k.call([*TOOLS, MF])
        check(out == shown and k.found and all(shown.startswith(w) for w in way) and got == read and k.named() == read[0], f'a call as JSON, by {cut}: {text[:50]!r} → {out!r}, {got}')
for text in ('```json\n{"tool_name": "fly_kite", "params": {"height": 3}}\n```\nThat is all.', '```json\n{"name": "Kim", "age": 3, "pets": ["cat"]}\n```', '{"title": "Tide pools", "tags": ["sea"]}',
             'The record:\n{"name": "web_search", "note": "a tool"}\nEnd.', '사람 정보는 이렇게 써요.\n```json\n{\n  "name": "김하나",\n  "age": 30\n}\n```\n이상입니다.', '```\n{x}\n```', '{"name": "web', 'Sets: {a, b}\n{a} and {b}'):
    for cut in (1, 3, 1000):
        out, way, k = through(text, cut, [*NAMES, 'make_file'])
        check(out == text and not k.found, f'JSON that is no call: words, by {cut}: {text!r} → {out!r}')
out, way, _ = through('```json\n{"name": "Kim", "age": 3, "about": "' + 'a fox. ' * 80 + '"}\n```\nEnd.', 5, [*NAMES, 'make_file'])
check('a fox. a fox.' in way[-3], 'JSON that is no call is let out as it comes, once it is known (not held to its end)')
check(through(JM, 3, [*NAMES, 'make_file'], off=True)[0] == JM, 'asked about such calls: nothing held')
J1 = 'Let me look that up.\n```json\n{"tool_name": "web_search", "params": {"query": "q"}}\n```'
g = go(J1, 'It was Kim.'); check(g['text'] == 'Let me look that up.\n\n\nIt was Kim.' and g['ran'] == [{'query': 'q'}] and g['permits'].asked[0][0] == 'web_search' and not any('tool_name' in x or '```' in x for x in g['sent'])
                                and g['bodies'][1]['messages'][-2]['tool_calls'][0]['function']['name'] == 'web_search', f'a JSON call: run by the same permission, never shown, told to the model as a call ({g["text"]!r})')
g = go(J1, J1.split('\n', 1)[1], 'It was Kim.'); check(g['ran'] == [{'query': 'q'}] and g['text'].endswith('It was Kim.') and not any('tool_name' in x for x in g['sent']), f'the same JSON call in two rounds: run once, neither shown ({g["text"]!r})')
J2 = '```json\n{"tool_name": "read_page", "params": {"page": "1"}}\n```'
g = go(J1, J2, 'It was Kim.'); check(g['ran'] == [{'query': 'q'}] and g['text'].endswith('It was Kim.') and not any('tool_name' in x for x in g['sent']), f'another JSON call in the next round: as a second printed call is (not run), never shown ({g["text"]!r})')
g = go('```json\n{"name": "Kim", "age": 3}\n```', asked='give me a person as JSON'); check(g['text'] == '```json\n{"name": "Kim", "age": 3}\n```' and g['ran'] == [] and len(g['bodies']) == 1, 'JSON the person asked for: the answer, as it is')
g = go('```json\n{"tool_name": "fly_kite", "params": {"height": 3}}\n```'); check('fly_kite' in g['text'] and g['ran'] == [] and len(g['bodies']) == 1, 'a JSON call of no tool offered: words')
JMK = f'리뷰를 파일로 저장할게요.\n\n{JM}\n\n파일이 생성되었습니다.'
(g, ran) = made(JMK, 'Notes.md를 만들었어요.', asked='마크다운으로 저장해 줘')
check(ran == [JM_ARGS] and g['permits'].asked[0][0] == 'make_file' and 'tool_name' not in g['text'] and not any('```' in x or 'tool_name' in x for x in g['sent']) and g['text'] == '리뷰를 파일로 저장할게요.\n\n\n\nNotes.md를 만들었어요.', f'make_file as JSON (seen: gemma4:e4b): its card, never shown ({g["text"]!r})')
(g, ran) = made(JMK, JMK, 'Notes.md를 만들었어요.', asked='마크다운으로 저장해 줘')
check(ran == [JM_ARGS] and not any('tool_name' in x or '```' in x for x in g['sent']), f'... written so again in the next round, words and all: made once, the copy held back ({g["text"]!r})')


def spare_run():
    ran, bodies = [], []

    async def run(v, a, once):
        ran.append(a); return '1706.03762.pdf (15 pages)'

    async def ask(r):
        bodies.append(r)
        for x in (['pdfcat_list_files()'], ['p. 14 of 1706.03762.pdf.'])[len(bodies) - 1]:
            yield chunk('i', 'm', {'content': x})
        yield chunk('i', 'm', finish='stop')

    async def all_():
        out = ''
        visit = web.Visit('http://none', 'q', 'q', 64_000)
        async for c in tools.rounds(ask, {'model': 'm', 'messages': [{'role': 'user', 'content': '지금 보이는 페이지는 몇 쪽이야?'}]}, visit, False, Permits(), [tools.TOOLS['web_search']], spare=[tools.Tool('pdfcat_list_files', 'x', {}, run, 'read')]):
            for ch in c.get('choices') or []:
                out += (ch.get('delta') or {}).get('content') or ''
        return out
    return asyncio.run(all_()), ran


out, ran = spare_run()
check(ran == [{}] and out == 'p. 14 of 1706.03762.pdf.', f'a spare tool\'s call written as words: run, never shown ({out!r})')
# ---------- next-44, through the rounds: an app's bare name, a call mid-answer, a read call as the whole answer, a claimed change held ----------
from askcat_server import apppicks as _AP


def rounds_with(says, ts, follow=None, hold=False, apps=('bibcat', 'tabcat', 'dbcat', 'pdfcat'), holds=None):
    bodies, ran = [], []
    def mk(n):
        async def run(v, a, once):
            ran.append((n, a)); return f'{n} done.'
        return run
    ts = [tools.Tool(t.name, t.what, t.params, mk(t.name), t.kind, optional=t.optional) for t in ts]

    async def ask(r):
        bodies.append(r); x = says[min(len(bodies), len(says)) - 1]; text, calls = x if isinstance(x, tuple) else (x, [])
        for i in range(0, len(text), 2):
            yield chunk('i', 'm', {'content': text[i:i + 2]})
        if calls:
            yield chunk('i', 'm', {'tool_calls': [{'index': i, 'id': f'c{i}', 'function': {'name': n, 'arguments': json.dumps(a)}} for i, (n, a) in enumerate(calls)]})
        yield chunk('i', 'm', finish='tool_calls' if calls else 'stop')

    async def all_():
        p, out, way = Permits('go'), '', []
        async for c in tools.rounds(ask, {'model': 'm', 'messages': [{'role': 'user', 'content': 'q'}]}, web.Visit('http://none', 'q', 'q', 64_000), False, p, ts, follow=follow, apps=apps, hold_claims=hold, holds=holds):
            for ch in c.get('choices') or []:
                out += (ch.get('delta') or {}).get('content') or ''; way.append(out)
        return out, p, way
    out, p, way = asyncio.run(all_())
    return {'text': out, 'bodies': bodies, 'ran': ran, 'permits': p, 'way': way}


BT = lambda: [tools.Tool('bibcat_check', 'x', {'ids': {'type': 'array'}}, None, 'read'), tools.Tool('bibcat_find', 'x', {'query': {'type': 'string'}}, None, 'read')]
g = rounds_with([("bibcat: bibcat(ids=['p1', 'p2'])", []), ('', [('bibcat_check', {'ids': ['p1', 'p2']})]), '서지를 확인했어요.'], BT())
note_ = json.dumps(g['bodies'][1]['messages'], ensure_ascii=False)
check('named only the app bibcat' in note_ and 'bibcat_check' in note_ and g['ran'] == [('bibcat_check', {'ids': ['p1', 'p2']})] and 'bibcat(' not in g['text'] and g['text'].endswith('서지를 확인했어요.'), f'an app\'s bare name: hidden, told to name its tool ({g["text"]!r})')
g = rounds_with(["bibcat.check(ids=['p1'])", 'Checked.'], BT())
check(g['ran'] == [('bibcat_check', {'ids': ['p1']})] and g['text'] == 'Checked.', f'app.tool read as app_tool: {g}')
TT = lambda: [tools.Tool('tabcat_change_settings', 'x', {'theme': {'type': 'string'}}, None, 'change'), tools.Tool('dbcat_list', 'x', {'path': {'type': 'string'}}, None, 'read', optional=('path',))]
g = rounds_with(["아래 도구를 사용하겠습니다: tabcat_change_settings(theme='dark')", '다크 모드로 바꿨어요.'], TT())
check(g['permits'].asked and g['permits'].asked[0][0] == 'tabcat_change_settings' and g['ran'] == [('tabcat_change_settings', {'theme': 'dark'})] and 'tabcat_change_settings(' not in g['text'], f'a change call after a colon: carded, run ({g["text"]!r})')
g = rounds_with(['dbcat_list(path="내 파일")', '즐겨찾기는 두 개예요.'], TT())
check(g['ran'] == [('dbcat_list', {'path': '내 파일'})] and g['text'] == '즐겨찾기는 두 개예요.', f'a read call as the whole answer: run ({g["text"]!r})')
g = rounds_with(['Let me look.\ndbcat_list(path="Docs")', 'Two files.'], TT())
check(g['ran'] == [('dbcat_list', {'path': 'Docs'})] and g['text'].startswith('Let me look.') and g['text'].endswith('Two files.') and 'dbcat_list(' not in g['text'], f'a read call on its own line mid-answer: run ({g["text"]!r})')
# (a change claimed with no call: held, the model sent back once, and the claim never shown; ko and en)
for claim_, after_ in (('2페이지에 형광펜으로 표시했습니다.', '형광펜을 칠했어요.'), ("I've highlighted it on page 2.", 'Highlighted.')):
    PT = [tools.Tool('pdfcat_highlight', 'x', {'text': {'type': 'string'}}, None, 'change'), tools.Tool('pdfcat_search', 'x', {'q': {'type': 'string'}}, None, 'read')]
    g = rounds_with([claim_, ('', [('pdfcat_highlight', {'text': 'pre-trained'})]), after_], PT, _AP.promised([{'full': 'pdfcat_highlight', 'kind': 'change'}, {'full': 'pdfcat_search', 'kind': 'read'}]), True)
    check(g['ran'] == [('pdfcat_highlight', {'text': 'pre-trained'})] and claim_ not in g['text'] and not any(claim_[:6] in w for w in g['way']) and g['text'].strip() == after_ and 'nothing has changed now' in json.dumps(g['bodies'][1]['messages']), f'a claimed change: held, sent back, not shown ({g["text"]!r})')
    g = rounds_with([claim_], PT, None, True)
    check(g['text'] == claim_, f'no follow: what it said is shown ({g["text"]!r})')
# (next-47: a promise, a "shall I go on?" after an ask or a yes, a placeholder: held, re-asked once inside the answer, never shown; again:
# one honest line. Real text: as it is)
OT = lambda: [tools.Tool('bibcat_organize', 'x', {'plan': {'type': 'array'}}, None, 'change'), tools.Tool('bibcat_outline', 'x', {}, None, 'read')]
CH = [{'full': 'bibcat_organize', 'kind': 'change'}, {'full': 'bibcat_outline', 'kind': 'read'}]
PLAN = {'plan': ['new: ML/Vision', 'ML/Vision: a1b2c3d4']}
for first_, label_ in (('알겠어요. 바로 진행할게요.', 'a promise'), ('4개로 나눌게요.\n이대로 진행할까?', 'a "shall I go on?"'), ('그룹:\n- (여기에 목록이 표시됨)\n', 'a placeholder')):
    g = rounds_with([first_, ('', [('bibcat_organize', PLAN)]), '카드에서 확인해 주세요.'], OT(), _AP.promised(CH, True, True), True, holds=_AP.holds(True))
    hidden_ = first_.split('\n')[-1].strip() or first_.split('\n')[-2].strip()
    check(g['ran'] == [('bibcat_organize', PLAN)] and not any(hidden_ in w for w in g['way']) and '[askcat, not the person' in json.dumps(g['bodies'][1]['messages'], ensure_ascii=False)
          and g['text'].strip().endswith('카드에서 확인해 주세요.'), f'{label_}: held, re-asked, then called ({g["text"]!r})')
g = rounds_with(['바로 진행할게요.', '잠시만 기다려 주세요.'], OT(), _AP.promised(CH, True, True), True, holds=_AP.holds(True))
check(g['ran'] == [] and g['text'] == '아직 아무것도 바꾸지 못했어요. 한 번 더 부탁해 주세요.' and not any('기다려' in w or '진행할게' in w for w in g['way']) and len(g['bodies']) == 2, f'a promise again after the re-ask: the honest line only ({g["text"]!r})')
g = rounds_with(['Sure.\nShall I proceed?', 'OK, shall I go ahead?'], OT(), _AP.promised(CH, True, False), True, holds=_AP.holds(True))
check(g['ran'] == [] and 'proceed' not in g['text'] and 'go ahead' not in g['text'] and g['text'].endswith("I haven't changed anything yet. Please ask me once more."), f'asked in words again: the honest line ({g["text"]!r})')
g = rounds_with(['그룹 1: 비전\n- (여기에 목록이 표시됨)\n그룹 2: 언어\n', '그룹 1: 비전\n- [목록]\n그룹 2: 언어'], OT(), _AP.promised(CH, True, True), True, holds=_AP.holds(True))
check(g['ran'] == [] and not any('표시됨' in w or '[목록]' in w for w in g['way']) and g['text'].endswith('그룹 2: 언어\n\n목록을 여기에 보여 드리지 못했어요.'), f'a placeholder again: stripped, with the honest line ({g["text"]!r})')
for real_ in ('이 컬렉션에는 46개의 참고문헌이 있고, 주제는 다섯 가지예요 (비전, 언어, 강화학습, 그래프, 음성).', 'Which collection should the new ones go in?', '[1] Vaswani et al. (2017). Attention Is All You Need.'):
    g = rounds_with([real_], OT(), _AP.promised(CH, True, True), True, holds=_AP.holds(True))
    check(g['text'] == real_ and len(g['bodies']) == 1, f'real text: as it is, not re-asked ({g["text"]!r})')
g = rounds_with(['바로 진행할게요.'], OT(), _AP.promised(CH, True, True), False, holds=_AP.holds(True))
check(len(g['bodies']) == 2, 'no hold (a change made already, or no change tool): still re-asked')
# (next-47, gemma4:e4b: "tool_code" and print(<call>), and a skill loaded as words: never shown, made)
SK = lambda: [*OT(), tools.Tool('skill', 'x', {'name': {'type': 'string'}}, None, 'read')]
g = rounds_with(['tool_code\nprint(bibcat_organize(plan=["new: ML/Vision", "ML/Vision: a1b2c3d4"]))', '카드에서 확인해 주세요.'], SK())
check(g['ran'] == [('bibcat_organize', PLAN)] and 'tool_code' not in g['text'] and 'print(' not in g['text'], f'tool_code and print(…): made, not shown ({g["text"]!r})')
g = rounds_with(['skill:bibcat:organize-bibcat-library', '정리할게요.'], SK())
check(g['ran'] == [('skill', {'name': 'bibcat:organize-bibcat-library'})] and 'skill:' not in g['text'], f'"skill:<name>" as the whole answer: loaded, not shown ({g["text"]!r})')
for real_ in ('printing is fun.', 'skills: many of them.', 'Use print(x) in Python.'):
    g = rounds_with([real_], SK())
    check(g['text'] == real_ and g['ran'] == [], f'words as they are: {real_!r} ({g["text"]!r})')
print(f'all passed ({checks})')
