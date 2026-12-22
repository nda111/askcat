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
             '`read_page` reads a page', 'It is called so:\nremember(fact="x", instead_of="")', '한국어로 씁니다.\n- 하나\n- 둘', 'call:unknown{a:1}', 'read_page{}', 'read_page{1, 2}', 'unknown{page:1}', 'It is so:\nread_page{page:1}', 'read_page{page', '`read_page{page:1}` is how'):
    for cut in (1, 3, 1000):
        out, way, k = through(text, cut)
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

    async def may(self, t, what, also=lambda: None, new=()):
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
print(f'all passed ({checks})')
