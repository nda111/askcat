"""Reasoning at a level for the server's own models (providers/ollama.py), with a fake Ollama (httpx's MockTransport): a model Ollama takes
only on and off for (gemma4) thinks at every level, told the level in a line of the system's words, and is kept to its level's budget by
askcat; past it, asked again with thinking off and the thought so far, the answer going on as one (one thought, no piece twice, none lost);
within it, asked once; gpt-oss is given the level itself; off is off. ChatGPT's plan: the lowest effort when off, nothing shown of it.
Run: uv run python tests/test_think_budget.py"""
import _folder  # (first)
import asyncio
import json

import httpx

from askcat_server.chatgpt import to_responses
from askcat_server.providers import ollama
from askcat_server.providers.ollama import BUDGET, HINT, Ollama

checks = 0


def check(ok, what):
    global checks
    checks += 1
    if not ok:
        raise SystemExit(f'FAIL {what}')


BODIES, SAY = [], {'thinks': 100, 'calls': False}


def fake(request):
    b = json.loads(request.content)
    BODIES.append(b)
    out = []
    if b.get('think') not in (False, None):  # (thinking, a token a piece, then the answer)
        out += [{'message': {'role': 'assistant', 'content': '', 'thinking': f't{i} '}, 'done': False} for i in range(SAY['thinks'])]
        if SAY['calls']:
            out += [{'message': {'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': 'web_search', 'arguments': {'q': 'x'}}}]}, 'done': False}]
        else:
            out += [{'message': {'role': 'assistant', 'content': 'Thought'}, 'done': False}, {'message': {'role': 'assistant', 'content': ' answer.'}, 'done': False}]
    else:
        out += [{'message': {'role': 'assistant', 'content': 'Final'}, 'done': False}, {'message': {'role': 'assistant', 'content': ' answer.'}, 'done': False}]
    out.append({'message': {}, 'done': True, 'done_reason': 'stop', 'prompt_eval_count': 50 + len(json.dumps(b['messages'])) // 20, 'eval_count': 7})
    return httpx.Response(200, content=''.join(json.dumps(x) + '\n' for x in out).encode())


async def _ctx(name):
    return 65536


async def run(model, effort, thinks=100, calls=False, **more):
    BODIES.clear()
    SAY.update(thinks=thinks, calls=calls)
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as client:
        p = Ollama('http://ollama.test:11434/v1', None, client, label='Ollama', ctx=_ctx)
        req = {'model': model, 'messages': [{'role': 'system', 'content': 'You are askcat.'}, {'role': 'user', 'content': 'What is 2+2?'}], 'stream': True,
               **({'reasoning_effort': effort} if effort else {}), **more}
        thought, text, finish, usage, calls_ = '', '', [], None, []
        async for c in p.stream(req):
            usage = c.get('usage') or usage
            for ch in c.get('choices') or []:
                d = ch.get('delta') or {}
                thought += d.get('reasoning_content') or ''
                text += d.get('content') or ''
                calls_ += d.get('tool_calls') or []
                if ch.get('finish_reason'):
                    finish.append(ch['finish_reason'])
    return {'thought': thought, 'text': text, 'finish': finish, 'usage': usage, 'bodies': list(BODIES), 'calls': calls_}


# a model Ollama takes on and off only: thinking on at its level, the level said; past its budget, asked again with what it thought
for level in ('low', 'medium', 'high'):
    n = BUDGET[level]
    got = asyncio.run(run('gemma4:e4b', level, thinks=n * 3))
    b1, *rest = got['bodies']
    check(b1['think'] is True and b1['messages'][0]['role'] == 'system' and b1['messages'][0]['content'] == f'You are askcat.\n\n{HINT[level]}', (level, 'on, with the level said', b1['think'], b1['messages'][0]))
    check(len(rest) == 1, (level, 'past the budget: asked once more', len(got['bodies'])))
    b2 = rest[0]
    want = ''.join(f't{i} ' for i in range(n))
    check(b2['think'] is False and b2['messages'][:-1] == b1['messages'][:-1] and b2['messages'][-1]['role'] == 'user', (level, 'again, thinking off, the same chat', b2['think']))
    last = b2['messages'][-1]['content']
    check(last.startswith('What is 2+2?\n\n') and ollama.NOTE.format(want.strip(), ', in the language of their question') in last and last.endswith('said once.'), (level, 'with the thought so far, then told to answer', last[-200:]))
    check(got['thought'] == want and got['text'] == 'Final answer.' and got['finish'] == ['stop'], (level, 'one thought, as it streamed, never a piece twice nor one lost; the answer after it', len(got['thought']), len(want), got['text']))
    check(got['usage']['completion_tokens'] == n + 7 and got['usage']['prompt_tokens'] >= 0, (level, 'what it wrote: the thought and the answer', got['usage']))
# (asked again: in the question's language, one conclusion, askcat's language hint still the last words (task 57, 3))
k_ = ollama.noted('범인은 누구야?\n\n[askcat: 답은 한국어로 쓰세요.]', 'A lies, so')
check(k_.startswith('범인은 누구야?\n\nYour reasoning so far:\n\nA lies, so') and ', in Korean: one conclusion' in k_ and k_.endswith('\n\n[askcat: 답은 한국어로 쓰세요.]'), k_)
check(', in Korean' in ollama.noted('A, B, C 중 범인은 누구야?', 'x') and ', in the language of their question' in ollama.noted('Who is it?', 'x'), 'Korean by the question\'s own letters')
check(BUDGET['low'] * 2 <= BUDGET['medium'] and BUDGET['medium'] * 2 <= BUDGET['high'], 'each level thinks more than the one below')
from askcat_server import perm as _perm
check(set(_perm.EFFORTS) == set(BUDGET) == set(HINT), "next-49: the command windows' effort levels are the ones Ollama's thinking has a budget and a line for")

# within it: asked once, as it is
got = asyncio.run(run('gemma4:e4b', 'medium', thinks=300))
check(len(got['bodies']) == 1 and got['bodies'][0]['think'] is True and got['thought'] == ''.join(f't{i} ' for i in range(300)) and got['text'] == 'Thought answer.' and got['usage']['completion_tokens'] == 7,
      ('within the budget: one request', len(got['bodies']), got['text']))

# a tool asked for while it thinks: never cut (it's no answer to go on from)
got = asyncio.run(run('qwen3.5:0.8b', 'low', thinks=BUDGET['low'] - 1, calls=True))
check(len(got['bodies']) == 1 and got['calls'] and got['finish'] == ['tool_calls'], 'a tool call within it: as it was')

# what it may write: the budget no more than three quarters of it, nor a quarter of what the model reads
check(ollama.budget({'model': 'gemma4:e4b', 'reasoning_effort': 'high', 'max_tokens': 1000}, 65536) == 750 and ollama.budget({'model': 'gemma4:e4b', 'reasoning_effort': 'high'}, 8192) == 2048
      and ollama.budget({'model': 'gemma4:e4b', 'reasoning_effort': 'none'}, 8192) is None, 'bounded by what it may write and read')
got = asyncio.run(run('gemma4:e4b', 'high', thinks=900, max_tokens=1000))
check(len(got['bodies']) == 2 and len(got['thought'].split()) == 750, ('cut at its bound', len(got['bodies']), len(got['thought'].split())))

# gpt-oss: Ollama keeps the level itself; never cut, no line of askcat's
for name in ('gpt-oss:20b', 'library/gpt-oss:120b'):
    got = asyncio.run(run(name, 'high', thinks=BUDGET['high'] + 500))
    b = got['bodies'][0]
    check(len(got['bodies']) == 1 and b['think'] == 'high' and b['messages'][0]['content'] == 'You are askcat.', (name, 'the level as it is', b['think']))

# off: off, as before; and a request with no level (a summary's, a title's) as it was
for effort in ('none', None):
    got = asyncio.run(run('gemma4:e4b', effort))
    b = got['bodies'][0]
    check(len(got['bodies']) == 1 and b.get('think', 'unset') == (False if effort else 'unset') and b['messages'][0]['content'] == 'You are askcat.' and not got['thought'], (effort, b.get('think')))

# no system message: the level's line is one of its own, first
b = ollama.translate({'model': 'gemma4:e4b', 'messages': [{'role': 'user', 'content': 'hi'}], 'reasoning_effort': 'low'}, 4096)
check(b['messages'][0] == {'role': 'system', 'content': HINT['low']} and b['think'] is True, b['messages'])

# a tool's result last: the thought goes in a message of its own, after it
SAY.update(thinks=BUDGET['low'] + 10, calls=False)
async def _tool_last():
    BODIES.clear()
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as client:
        p = Ollama('http://ollama.test:11434/v1', None, client, label='Ollama', ctx=_ctx)
        req = {'model': 'gemma4:e4b', 'reasoning_effort': 'low', 'messages': [{'role': 'user', 'content': 'Search it'},
               {'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'c1', 'type': 'function', 'function': {'name': 'web_search', 'arguments': '{}'}}]},
               {'role': 'tool', 'tool_call_id': 'c1', 'content': 'found'}]}
        async for _ in p.stream(req):
            pass
    return list(BODIES)
bs = asyncio.run(_tool_last())
check(len(bs) == 2 and bs[1]['messages'][-2]['role'] == 'tool' and bs[1]['messages'][-1]['role'] == 'user' and bs[1]['messages'][-1]['content'].startswith('Your reasoning so far'), [m['role'] for m in bs[1]['messages']])

# ChatGPT's plan: off is the lowest effort it takes (else it reasons at its default), with nothing of it shown; a level as it is
off = to_responses({'model': 'gpt-5.2', 'messages': [{'role': 'user', 'content': 'hi'}]})
on = to_responses({'model': 'gpt-5.2', 'messages': [{'role': 'user', 'content': 'hi'}], 'think': 'high'})
check(off['reasoning'] == {'effort': 'low'} and on['reasoning'] == {'effort': 'high', 'summary': 'auto'}, (off.get('reasoning'), on.get('reasoning')))

print(f'OK {checks} checks', flush=True)
