"""A long chat's older part summarised, not dropped (summary.py), on a real corecat server with a fake Ollama (in this process: httpx's MockTransport) and made-up chats:
made when it's needed (the page told), used in place of the exchanges it covers, kept with the chat and read back; made again only when more falls out (the old one with the
new part, merged, each heading once); stale when a message inside it is edited; made after an answer when the chat is near its limit, so the next one has it; a temporary chat's in memory only; what it reads
(no tool results, pictures named); bounded; a summariser that fails: left out as before. Outside models: the whole chat, as before.
Run: uv run python tests/test_summary.py"""
import _folder  # (first)
import json
import os
import pathlib
import secrets
import tempfile
import time

os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_OLLAMA_URL='http://ollama.test:11434', ASKCAT_SEARCH_URL='', ASKCAT_IMAGE_URL='', ASKCAT_LIGHT_MODEL='', ASKCAT_CONTEXT='4096')
import httpx
from starlette.testclient import TestClient

from askcat_server import net, plugin, summary, window
from corecat import config as C
from corecat.server import create_app

PASSWORD = 'correct horse'
checks = 0


def check(ok, what):
    global checks
    checks += 1
    if not ok:
        print('FAIL', what, flush=True)
        os._exit(1)


# ---------- what it reads, and how it's put together ----------
lead, segs = summary.segments([{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'a'}, {'role': 'assistant', 'content': 'b'}, {'role': 'tool', 'content': 'r'},
                               {'role': 'assistant', 'content': 'c'}, {'role': 'user', 'content': 'd'}])
check(len(lead) == 1 and [len(s) for s in segs] == [4, 1], 'exchanges: a question with all that came after it')
ex = [{'role': 'user', 'content': [{'type': 'text', 'text': 'Look at this, my cat Mochi'}, {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,AAAA'}}]},
      {'role': 'assistant', 'content': 'Searching.', 'tool_calls': [{'id': 'c1', 'type': 'function', 'function': {'name': 'web_search', 'arguments': '{}'}}]},
      {'role': 'tool', 'tool_call_id': 'c1', 'content': 'SECRET PAGE TEXT from the web'}, {'role': 'assistant', 'content': 'Mochi is a Scottish Fold.'}]
t = summary.transcript(ex)
check('Mochi' in t and 'SECRET PAGE TEXT' not in t and '1 picture attached here: left out' in t and '[used: web_search]' in t and '1 tool result' in t and 'base64' not in t, t)
check(len(summary.transcript([{'role': 'user', 'content': 'x' * 50_000}])) < 7000, 'a long message: its head and end')
c1 = summary.chain([[{'role': 'user', 'content': 'a'}], [{'role': 'user', 'content': 'b'}]])
c2 = summary.chain([[{'role': 'user', 'content': 'a'}], [{'role': 'user', 'content': 'B'}]])
check(len(c1) == 3 and c1[1] == c2[1] and c1[2] != c2[2], 'the digests: of the first k exchanges')
check(summary.tongue([[{'role': 'user', 'content': '[Time: Monday]\n\n옆집 개 이름은 Biscuit이에요'}]]) == 'Korean' and 'Write it in Korean' in summary._asked(None, 'x', 100, 'Korean')[0]['content']
      and summary.tongue([[{'role': 'user', 'content': 'My dog is Biscuit'}]]) == 'the language of the conversation', 'its language: said where the letters tell it (a small model drifts into English)')
big = '\n'.join(f'- fact number {i} ' + 'word ' * 20 for i in range(200))
check(window.tokens({'content': summary.bounded(big, 300)}) <= 300 and summary.bounded(big, 300).startswith('- fact number 0'), 'bounded: whole lines from its end left out')


async def _batches(say=lambda n, ms: f'summary {n}'):
    asked = []

    async def ask(ms, most):
        asked.append(ms)
        return say(len(asked), ms), False
    got = await summary.write(ask, None, [[{'role': 'user', 'content': f'q{i} ' + 'w ' * 1500}, {'role': 'assistant', 'content': 'a ' * 1500}] for i in range(6)], 3000, 300)
    return got, asked
import asyncio
got, asked = asyncio.run(_batches())
check(len(asked) > 1 and 'There is no summary yet' in asked[0][1]['content'] and 'Summary so far:\n\nsummary 1' in asked[1][1]['content'] and got == '\n\n'.join(f'summary {i + 1}' for i in range(len(asked))),
      f'read in goes that fit, what each adds put after the one before ({len(asked)})')
long_ = lambda n, ms: 'written shorter' if 'grown too long' in ms[0]['content'] else '\n'.join(f'- point {n}.{i} ' + 'x ' * 10 for i in range(12))
got, asked = asyncio.run(_batches(long_))
shorter = [i for i, ms in enumerate(asked) if 'grown too long' in ms[0]['content']]
check(shorter and 'point 1.0' in asked[shorter[0]][1]['content'] and got.startswith('written shorter') and window.tokens({'content': got}) <= 300, f'past its bound: written again, shorter ({len(asked)} asked, {shorter})')

# ---------- the lead-in (task 48): in the one system message; never shown, kept, or summarised on if a model writes it out ----------
OLD_HEAD = ('[Summary of the earlier part of this conversation, written by askcat. The messages it covers are left out, as the whole chat no longer '
            'fits in what you read at once: take it as what was said before the messages that follow.]')
check('[' not in summary.LEAD and 'askcat' not in summary.LEAD and 'written by' not in summary.note('x'), 'a plain heading: no brackets, no "written by askcat"')
one = summary.placed([{'role': 'system', 'content': 'You are askcat.'}, {'role': 'developer', 'content': 'Be kind.'}], f'{OLD_HEAD}\n\n- The gate code is CODE-9.')
check(len(one) == 1 and one[0]['role'] == 'system' and one[0]['content'].startswith('You are askcat.\n\nBe kind.\n\n' + summary.LEAD + '\n') and one[0]['content'].endswith('- The gate code is CODE-9.')
      and 'Summary of the earlier part' not in one[0]['content'], ('the summary at the end of the one system message; the old lead-in never in it', one))
check(summary.placed([], 'x') == [{'role': 'system', 'content': summary.note('x')}], 'with no system message: one of its own, first')
from askcat_server.providers import anthropic as _anth, openai as _oai, ollama as _oll
_ms = [*one, {'role': 'user', 'content': 'q'}]
_a, _r = _anth.translate({'model': 'm', 'messages': _ms}), _oai.to_responses({'model': 'm', 'messages': _ms})
check(summary.LEAD in _a['system'] and all(summary.LEAD not in str(m) for m in _a['messages']) and summary.LEAD in _r['instructions'] and all(summary.LEAD not in str(m) for m in _r['input'])
      and [_oll._message(m, {})['role'] for m in _ms] == ['system', 'user'], 'providers with one system text (Anthropic, OpenAI Responses) read it there too; Ollama gets one system message')
ECHOES = {OLD_HEAD + '\n\nThe code is CODE-9.': 'The code is CODE-9.',
          'Sure.\n\n' + OLD_HEAD + '\n\nThe code is CODE-9.': 'Sure.\n\nThe code is CODE-9.',
          OLD_HEAD + ' The code is CODE-9.': 'The code is CODE-9.',
          OLD_HEAD[1:-1] + '\nThe code is CODE-9.': 'The code is CODE-9.',
          '**[Summary of the earlier part of this conversation, written by askcat.]**\nThe code is CODE-9.': 'The code is CODE-9.',
          '[이 대화의 앞부분 요약, askcat이 작성: 다룬 메시지는 빠져 있습니다.]\n\n코드는 CODE-9입니다.': '코드는 CODE-9입니다.',
          summary.note('- The code is CODE-9.') + '\n\nIt is CODE-9.': '- The code is CODE-9.\n\nIt is CODE-9.',
          # (the time above a question (identity.stamp), copied into an answer: at the start of any line, as dev.40's "… day 362 of 365]" in an answer's middle)
          '[Time: Monday, 22 December 2026]\nhi': 'hi', 'It uses β = 0.5.\n\n[Time: Monday, 2026-12-28, 16:34 (Asia/Seoul, UTC+09:00), day 362 of 365]\n\nMore.': 'It uses β = 0.5.\n\nMore.',
          '**[time: Monday, 2026-12-28, 16:34]** 네.': '네.', '[시간: 2026-12-28 16:34]\n안녕하세요.': '안녕하세요.',
          '### Earlier in this chat (summary)\n- a': '- a', '이 채팅의 앞부분 (요약):\n- 콩이': '- 콩이', '**이전 대화 (요약):**\n\n- 콩이\n\n네.': '- 콩이\n\n네.'}
KEPT_AS_IS = ['See [1] and [the docs](https://example.com).', 'It was sent at [Time: noon] that day.', '[Timeline: 2020-2024]', 'Earlier in this chat, you said CODE-9.', 'A summary of the earlier part: CODE-9.',
              '[Note: summary below]', '이전 대화에서 말씀하신 CODE-9요.', 'a\n\n\nb', '```\n[1, 2,\n 3]\n```', '']
for text, want in [*ECHOES.items(), *((t, t) for t in KEPT_AS_IS)]:
    check(summary.unheaded(text) == want, ('taken out (or left as it is)', text, summary.unheaded(text), want))
    for step in (1, 2, 5, 17, 400):  # (as it streams, in pieces of any size: the same, and nothing taken back)
        u = summary.Unheaded()
        got = ''.join(u.feed(text[k:k + step]) for k in range(0, len(text), step)) + u.feed('', last=True)
        check(got == want, ('as it streams', step, text, got, want))
u = summary.Unheaded()
check(u.feed('Hello, ') == 'Hello, ' and u.feed('world.\n[Su') == 'world.\n' and u.feed('mmary of the earlier part of this conversation, written by askcat.]\n') == '' and u.feed('Bye') == 'Bye',
      'held back only while a line could still be one')
check(summary.unheaded_all([{'role': 'user', 'content': OLD_HEAD}, {'role': 'assistant', 'content': OLD_HEAD + '\n\nok'}]) == [{'role': 'user', 'content': OLD_HEAD}, {'role': 'assistant', 'content': 'ok'}],
      'answers kept before: read without it (the person\'s words as they are)')
# (a summary of a summary: what a model wrote out isn't carried on, nor what the summariser writes, nor a summary so far that had it)
t = summary.transcript([{'role': 'user', 'content': 'And the code?'}, {'role': 'assistant', 'content': OLD_HEAD + '\n\nIt is CODE-9.'}])
check('Summary of the earlier part' not in t and 'CODE-9' in t, t)
check(summary._cleaned(f'{summary.LEAD}\n{OLD_HEAD}\n- CODE-9', False) == '- CODE-9' and 'Summary of the earlier' not in summary._asked(OLD_HEAD + '\n- CODE-9', 'x', 100)[1]['content'], 'the summariser\'s own words: without it')


async def _resummed():
    seen = []

    async def ask(ms, most):
        seen.append(ms[1]['content'])
        return (f'{OLD_HEAD}\n- CODE-{len(seen)}' if len(seen) == 1 else f'{summary.LEAD}\n- more {len(seen)}'), False
    first = await summary.write(ask, None, [[{'role': 'user', 'content': 'q'}, {'role': 'assistant', 'content': OLD_HEAD + ' a'}]], 3000, 300)
    second = await summary.write(ask, first, [[{'role': 'user', 'content': 'q2'}, {'role': 'assistant', 'content': summary.note('- x') + '\nb'}]], 3000, 300)
    return first, second, seen
first, second, seen_ = asyncio.run(_resummed())
check(first == '- CODE-1' and second == '- CODE-1\n\n- more 2' and not any('Summary of the earlier' in x or summary.LEAD in x for x in seen_), ('a summary of a summary: never with a lead-in', first, second, seen_))

# ---------- the fake Ollama ----------
ASKED, SUMS = [], []
SAY = {'summary': None, 'fail': False, 'answer': None}


def lines(text, why='stop', counted=3):
    return ''.join(json.dumps(x) + '\n' for x in ({'message': {'role': 'assistant', 'content': text}, 'done': False}, {'message': {}, 'done': True, 'done_reason': why, 'prompt_eval_count': counted, 'eval_count': 3})).encode()


def local(request):
    if request.url.path == '/api/show':
        return httpx.Response(200, json={'capabilities': ['completion', 'thinking'], 'model_info': {'x.context_length': 131072}})
    if request.url.path in ('/v1/models', '/api/tags'):
        return httpx.Response(200, json={'data': [{'id': 'm1'}], 'models': [{'name': 'm1', 'size': 1}]})
    if request.url.path == '/api/version':
        return httpx.Response(200, json={'version': '9'})
    b = json.loads(request.content)
    first = b['messages'][0]['content'] if b['messages'] else ''
    if 'You keep the running summary' in first or 'It has grown too long' in first:  # (made, or written again shorter: the codes it read)
        SUMS.append(b)
        if SAY['fail']:
            return httpx.Response(500, json={'error': 'llama runner process has terminated'})
        part = b['messages'][1]['content']
        said = SAY['summary'] or '- Facts:\n' + '\n'.join(f'  - {x}' for x in sorted(set(__import__('re').findall(r'CODE-\d+', part))))
        return httpx.Response(200, content=lines(said))
    ASKED.append(b)
    if (n := (b.get('options') or {}).get('num_ctx')) and sum(len(m['content']) for m in b['messages']) // 3 > n:
        return httpx.Response(400, json={'error': f'request exceeds the available context size ({n} tokens)'})
    return httpx.Response(200, content=lines(SAY['answer'] or 'Well, then.', counted=sum(len(m['content']) for m in b['messages']) // 3))


def public(request):
    if request.url.path.endswith('/models'):
        return httpx.Response(200, json={'data': [{'id': 'big'}]})
    OUT.append(json.loads(request.content))
    c = {'id': 'y', 'object': 'chat.completion.chunk', 'created': 1, 'model': 'big', 'choices': [{'index': 0, 'delta': {'content': 'From outside.'}, 'finish_reason': 'stop'}]}
    return httpx.Response(200, content=f'data: {json.dumps(c)}\n\ndata: [DONE]\n\n'.encode(), headers={'content-type': 'text/event-stream'})


OUT = []
net.local_transport, net.public_transport = httpx.MockTransport(local), httpx.MockTransport(public)
DATA = pathlib.Path(tempfile.mkdtemp(prefix='askcat-summary-'))
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
boss = TestClient(create_app(C.load(str(DATA))), follow_redirects=False, client=('127.0.0.1', 50000))
boss.__enter__()
boss.post('/api/core/setup', json={'username': 'boss', 'password': PASSWORD}).raise_for_status()
db = plugin.app.core.db
UID = db.one("select id from users where username = 'boss'")['id']
boss.put('/api/askcat/memory', json={'use': False, 'auto': False})  # (no memory's jobs in the way)


def until(ok, what, most=15):
    end = time.time() + most
    while not (got := ok()):
        if time.time() > end:
            check(False, f'in time: {what}')
        time.sleep(0.01)
    return got


def sync(*bodies):
    boss.post('/api/askcat/sync/ops', json={'device': 'test', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in bodies]}).raise_for_status()


def talk(n, tag='', at=0):
    """A made-up chat of n exchanges, as the page sends it (ids, times); each answer names a code to be kept"""
    out = []
    for i in range(n):
        out += [{'role': 'user', 'id': f'{tag}q{i}', 'at': 1_700_000_000_000 + (at + i) * 1000, 'content': f'Question {tag}{i} about the garden. ' + 'blah ' * 150},
                {'role': 'assistant', 'id': f'{tag}a{i}', 'content': f'Answer {i}: the code is CODE-{1000 + i}. ' + 'words ' * 150}]
    return out


TOLD = []
plugin_tell = plugin._tell
plugin._tell = lambda uid, run, body: (TOLD.append((run, body)), plugin_tell(uid, run, body))[1]


def ask(history, words='And now?', chat='c1', model='ollama/m1', temp=False):
    plugin._recent.clear()
    run = 'run-' + secrets.token_hex(6)
    q = {'role': 'user', 'id': 'newest-' + run[-6:], 'at': int(time.time() * 1000), 'content': words}
    body = {'run': run, 'model': model, 'messages': [*history, q], **({'temp': True} if temp else {'keep': {'chat': chat, 'turn': {'id': 'ans-' + run[-6:], 'at': time.time() * 1000}}})}
    boss.post('/api/askcat/chat', json=body).raise_for_status()
    st = until(lambda: (s := boss.get(f'/api/askcat/chat/{run}').json())['done'] and s, 'answered')
    check(not st['error'], st)
    return st, run


rows = lambda chat='c1': [dict(r) for r in db.q('select upto, digest, last, text from askcat_summaries where user_id = ? and chat = ? order by upto', UID, chat)]
sync({'k': 'chat', 'id': 'c1', 'title': 'x', 'model': 'ollama/m1', 'at': 1})

# a chat that fits: nothing summarised, nothing left out
st, run = ask(talk(2))
until(lambda: not summary._ahead, 'quiet')
check(not st.get('summed') and not st['unread'] and not SUMS and not rows(), ('a short chat: as it is', st, len(SUMS), rows()))
check(all('id' not in m for m in ASKED[-1]['messages']), 'the page\'s ids never go to the model')

# a long one: summarised then, the page told; the summary in place of what it covers, marked; kept with the chat
h = talk(14)
n_sums = len(SUMS)
st, run = ask(h)
sent = ASKED[-1]['messages']
check(st['summed'] > 0 and not st['unread'] and len(SUMS) > n_sums, st)
check([b.get('summarising') for r, b in TOLD if r == run and 'summarising' in b] == [True, False], 'the page is told it is being summarised, then that it is over')
check(sent[0]['role'] == 'system' and f'\n\n{summary.LEAD}\n' in sent[0]['content'] and 'CODE-1000' in sent[0]['content'].split(summary.LEAD)[1] and sent[1]['role'] == 'user'
      and [m['role'] for m in sent].count('system') == 1, 'the summary at the end of the one system message, under its heading: never a second (task 48)')
kept_from = st['summed']
check(sent[1]['content'].endswith(h[2 * kept_from]['content']) and not any('CODE-1000' in str(m['content']) for m in sent[1:]), 'what it covers is left out; the rest kept whole')
check(SUMS[-1]['options'].get('num_ctx') == 4096 and SUMS[-1]['model'] == 'm1' and SUMS[-1].get('think') is False, 'made by the chat\'s own model, with its context (nothing loaded again), thinking off')
r_ = rows()
# (one summary, and another made ahead for the next question where little room is left: whether depends on the length of what's told before the chat (task 55's notes))
check(1 <= len(r_) <= 2 and r_[0]['upto'] == kept_from and r_[0]['last'] == f'a{kept_from - 1}' and r_[0]['digest'] == summary.chain(summary.segments(h)[1])[kept_from], r_)
got = boss.get('/api/askcat/summary', params={'chat': 'c1', 'upto': kept_from}).json()
check(got['text'] == r_[0]['text'] and st['summary']['text'] == got['text'], 'read back by the page')
check(boss.get('/api/askcat/summary', params={'chat': 'c1', 'upto': 99}).status_code == 404, 'none of that')
check(window.tokens({'content': r_[0]['text']}) <= (4096 - 1024) // summary.PART, 'bounded')

# answered after that: made ahead, in the background, as the next question would leave more out
until(lambda: len(rows()) == 2 or (not summary._ahead), 'made ahead, or nothing to do')
ahead_made = len(rows()) == 2
# the same chat, one more exchange: the one there is used, or the one made ahead; none made while the person waits
h2 = [*h, {'role': 'user', 'id': 'x1', 'at': 1, 'content': 'And now?'}, {'role': 'assistant', 'id': 'y1', 'content': 'Well, then.'}]
n_sums = len(SUMS)
st, run = ask(h2)
check(st['summed'] >= kept_from and len(SUMS) == n_sums and not [b for r, b in TOLD if r == run and b.get('summarising')], f'used as it is: nothing to wait for (made ahead: {ahead_made})')

# more falls out: made again, as the old one with the newly left-out part
h3 = [*h2, *talk(6, 'm', 100)]
n_sums = len(SUMS)
before_ = max(r['upto'] for r in rows())
st, run = ask(h3)
check(st['summed'] > before_ and len(SUMS) > n_sums and 'Summary so far:' in SUMS[n_sums]['messages'][1]['content'] and 'CODE-1000' in SUMS[n_sums]['messages'][1]['content'], 'made again: the old one, with what fell out since')
check(not any('Question 0 about' in x['messages'][1]['content'] for x in SUMS[n_sums:]), 'what the old one covers isn\'t read again')
check('CODE-1000' in ASKED[-1]['messages'][0]['content'], 'what was summarised before is still in it')

# a message edited inside what it covers: stale, made anew
h4 = [dict(m) for m in h3]
h4[0] = {**h4[0], 'id': 'q0-edited', 'content': 'Question 0, edited. ' + 'blah ' * 150}
n_sums = len(SUMS)
st, run = ask(h4)
check(st['summed'] and len(SUMS) > n_sums and 'There is no summary yet' in SUMS[n_sums]['messages'][1]['content'] and 'Question 0, edited' in SUMS[n_sums]['messages'][1]['content'], 'an edited message inside it: made anew')

# another chat (a branch) has its own
sync({'k': 'chat', 'id': 'c2', 'title': 'x', 'model': 'ollama/m1', 'at': 1})
n_sums = len(SUMS)
st, run = ask(h, chat='c2')
check(st['summed'] and len(SUMS) > n_sums and rows('c2'), 'another chat: its own')

# made ahead: an answer that brings a chat near its limit leaves one for the next question
sync({'k': 'chat', 'id': 'c3', 'title': 'x', 'model': 'ollama/m1', 'at': 1})
grow, waited = talk(2, 'g'), []
for i in range(40):  # (as the page sends it: the answer it got, then a short question)
    st, run = ask(grow, chat='c3', words=f'More {i}? ' + 'blah ' * 60)
    waited += [b for r, b in TOLD if r == run and b.get('summarising')]
    until(lambda: not summary._ahead, 'quiet')
    if rows('c3'):
        break
    grow = [*grow, {'role': 'user', 'id': f'gq{i}', 'at': 1, 'content': f'More {i}? ' + 'blah ' * 60}, {'role': 'assistant', 'id': f'ga{i}', 'content': 'Well, then.'}]
check(rows('c3') and not waited and not st.get('summed'), (i, len(rows('c3')), waited, st.get('summed'), st['unread']) or 'near the limit: made after the answer, for the next question, before one needed it')
n_sums = len(SUMS)
for j in range(i + 1, i + 6):  # (asked on till it's read)
    grow = [*grow, {'role': 'user', 'id': f'gq{j - 1}', 'at': 1, 'content': f'More {j - 1}? ' + 'blah ' * 60}, {'role': 'assistant', 'id': f'ga{j - 1}', 'content': 'Well, then.'}]
    st, run = ask(grow, chat='c3', words=f'More {j}? ' + 'blah ' * 60)
    waited += [b for r, b in TOLD if r == run and b.get('summarising')]
    if st.get('summed'):
        break
    until(lambda: not summary._ahead, 'quiet')  # (the person reads the answer first)
check(st.get('summed') and not waited, (st.get('summed'), waited, j - i) or 'the next question that needed it had it: nobody waited for it')

# what's kept with the turn: how many exchanges it covers (the server's own copy of the answer)
from askcat_server import trash
turn = next(t for t in trash.chats_of(db, UID)['c3']['turns'] if t['id'] == 'ans-' + run[-6:])
check(turn.get('summed') == st['summed'] and 'unread' not in turn, turn)

# a temporary chat: in memory only, till it ends
n_rows = db.one('select count(*) n from askcat_summaries')['n']
st, run = ask(talk(14, 't'), temp=True)
check(st['summed'] and st['summary']['text'] and db.one('select count(*) n from askcat_summaries')['n'] == n_rows and summary._temp.get(UID), 'a temporary chat: kept in memory only')
n_sums = len(SUMS)
st, run = ask(talk(14, 't'), temp=True)
check(st['summed'] and len(SUMS) == n_sums, 'and used again while it lasts')
boss.post('/api/askcat/temp/end', json={'nodes': []}).raise_for_status()
check(not summary._temp.get(UID), 'gone as it ends')

# the summariser fails: left out as before
SAY['fail'] = True
sync({'k': 'chat', 'id': 'c4', 'title': 'x', 'model': 'ollama/m1', 'at': 1})
st, run = ask(talk(14, 'f'), chat='c4')
check(st['unread'] > 0 and not st.get('summed') and not rows('c4') and ASKED[-1]['messages'][1]['role'] == 'user', st)
SAY['fail'] = False

# one that says too much: bounded
SAY['summary'] = '\n'.join(f'- a long line {i} ' + 'x ' * 30 for i in range(400))
sync({'k': 'chat', 'id': 'c5', 'title': 'x', 'model': 'ollama/m1', 'at': 1})
st, run = ask(talk(14, 'b'), chat='c5')
check(st['summed'] and window.tokens({'content': rows('c5')[0]['text']}) <= (4096 - 1024) // summary.PART, 'too long: cut to its bound')
SAY['summary'] = None

# a model that writes the lead-in out (the old one, or the new): shown and kept without it; an old answer that has it, sent without it
sync({'k': 'chat', 'id': 'c6', 'title': 'x', 'model': 'ollama/m1', 'at': 1})
h6 = talk(14, 'e')
h6[-1] = {**h6[-1], 'content': OLD_HEAD + '\n\n' + h6[-1]['content']}
for said in (OLD_HEAD + '\n\nThe code was CODE-1000.', summary.note('- CODE-1000') + '\n\nThe code was CODE-1000.'):
    SAY['answer'] = said
    st, run = ask(h6, chat='c6')
    turn = next(t for t in trash.chats_of(db, UID)['c6']['turns'] if t['id'] == 'ans-' + run[-6:])
    sent = ASKED[-1]['messages']
    check(st['summed'] and st['text'] == ('The code was CODE-1000.' if said.startswith('[') else '- CODE-1000\n\nThe code was CODE-1000.') and turn['content'] == st['text']
          and not any('Summary of the earlier part' in str(m['content']) for m in sent), ('written out: shown and kept without it; an old answer\'s, sent without it', st['text'], turn['content']))
SAY['answer'] = None

# a long chat asked on and on: a summary made anew covers enough that the next turns read it as it is (summary.LOW), not one made after every
# answer; what's kept moves on only as one is made again; no turn past what the model reads
os.environ['ASKCAT_CONTEXT'] = '16384'
MOST = 16384 - min(window.ROOM, 16384 // 4)
SAY['answer'] = 'It is so. ' + 'words ' * 280  # (an answer as long as the page will send it back: about 500 tokens)
sync({'k': 'chat', 'id': 'c7', 'title': 'x', 'model': 'ollama/m1', 'at': 1})
q7 = lambda i: f'Question L{i} about the garden, CODE-{7000 + i}. ' + 'blah ' * 330
long_, sums_at, uptos, turns_, crossed = [], None, [], 0, None
for i in range(60):
    st, run = ask(long_, chat='c7', words=q7(i))
    sent = ASKED[-1]['messages']
    check(not st['unread'] and sum(map(window.tokens, sent)) <= MOST, ('a turn never past the room', i, st['unread'], sum(map(window.tokens, sent))))
    until(lambda: not summary._ahead, 'quiet')  # (the one made in the background, if any, settled)
    long_ = [*long_, {'role': 'user', 'id': f'Lq{i}', 'at': 1, 'content': q7(i)}, {'role': 'assistant', 'id': f'La{i}', 'content': SAY['answer']}]
    top_ = max((r['upto'] for r in rows('c7')), default=0)
    if crossed is None and top_:
        crossed, sums_at, uptos = i, len(SUMS), [top_]
        continue
    if crossed is not None:
        if top_ != uptos[-1]:
            uptos.append(top_)
        turns_ += 1
        if turns_ == 10:
            break
check(crossed is not None and turns_ == 10 and st.get('summed'), ('crossed, then ten more turns, read with its summary', crossed, turns_, st.get('summed')))
check(len(SUMS) - sums_at <= 3 and len(uptos) - 1 <= 3, ('made again at most 3 times in 10 turns, not after every answer', len(SUMS) - sums_at, uptos))
check(uptos == sorted(set(uptos)) and len(uptos) >= 2, ('what it covers moves on, only as one is made again', uptos))
SAY['answer'] = None
os.environ['ASKCAT_CONTEXT'] = '4096'

# a chat deleted: its summaries go with it, as the server tidies
sync({'k': 'del', 'id': 'c5'})
summary.tidy(db, trash.chats_of)
check(not rows('c5') and rows('c1'), 'a deleted chat\'s, gone; the others\' stay')

# (hubcat's s7: "**Facts**" in a Korean chat's summary; a study plan kept only as "2주 학습 계획 요청")
ko = summary._asked(None, 'x', 100, 'Korean')[0]['content']
check('사실, 결정, 만든 것, 바라는 점, 남은 질문' in ko and 'Facts, Decisions' not in ko and 'each day of a plan' in ko and 'not only that it was made' in ko,
      'the headings told in Korean; what the assistant made kept by what is in it')
check('Facts, Decisions, What was made' in summary._asked(None, 'x', 100, 'the language of the conversation')[0]['content'] and 'each item of it' in summary._shorter('x', 100, 'Korean')[0]['content'],
      'in English otherwise; the shorter one keeps what was made too')
check(summary.headed('**Facts**\n- 김교수님\n\n### Decisions:\n- 목요일\n- Facts are facts\n**Open questions:**', 'Korean') == '**사실**\n- 김교수님\n\n### 결정:\n- 목요일\n- Facts are facts\n**남은 질문:**'
      and summary.headed("- The person's wishes\n- x", 'Korean') == '- 바라는 점\n- x' and summary.headed('**Facts**', 'the language of the conversation') == '**Facts**',
      'English headings written in a Korean chat: in Korean; a line that only starts with the word, kept')

# (check-1229: each new summary was put after the last, so its sections came 3-4 times, and the first "Day N" plan stayed beside the weekday
# table that replaced it: still put after it, then merged in code, one section a heading)
OLD_SUM = '**Facts**\n- Advisor: Prof. Kim\n**What was made**\n- Study plan: Day 1 read ResNet; Day 2 code the blocks; Day 3 recent CNN trends and ResNet review; Day 4 write notes; Day 5 quiz\n**Open questions**\n- Which framework?'
NEW_SUM = ('**Facts**\n- Advisor: Prof. Kim\n- Lab meeting: Thursdays 3 pm\n**Decisions**\n- PyTorch\n**What was made**\n- Study plan, by weekday:\n| Weekday | Task |\n|---|---|\n'
           '| Monday | read ResNet |\n| Tuesday | code the blocks |\n| Wednesday | recent CNN trends and ResNet review |\n| Thursday | write notes |\n| Friday | quiz |')


async def _merging(say):
    seen = []

    async def ask(ms, most):
        seen.append(ms)
        return say(ms), False
    got = await summary.write(ask, OLD_SUM, [[{'role': 'user', 'content': 'Make it a table by weekday, and we use PyTorch.'}, {'role': 'assistant', 'content': 'Done.'}]], 3000, 600)
    return got, seen
got, seen_ = asyncio.run(_merging(lambda ms: OLD_SUM + '\n\n' + NEW_SUM))  # (a model that writes the old one out, then the new)
heads = [ln for ln in got.split('\n') if ln.startswith('**')]
check(sorted(heads) == sorted(set(heads)) and len(heads) == 4 and got.count('Advisor: Prof. Kim') == 1 and 'Lab meeting: Thursdays 3 pm' in got and '- PyTorch' in got
      and 'Which framework?' in got, ('old and new, headings repeated: one section a heading, lines once, what the new one lacks kept', got))
check('| Wednesday | recent CNN trends and ResNet review |' in got and 'Day 3' not in got and got.index('**What was made**') < got.index('| Monday'),
      ('the Day 1-5 plan replaced by the weekday table: the table kept, the old plan dropped', got))
check('Summary so far:\n\n' + OLD_SUM in seen_[0][1]['content'], 'the summary so far given as it is (its headings once)')
got, _ = asyncio.run(_merging(lambda ms: NEW_SUM))  # (a model that writes what the part adds, as told: put after the summary so far, merged)
check(got.count('**What was made**') == 1 and 'Day 3' not in got and 'Which framework?' in got and got.count('Prof. Kim') == 1, ('what the part adds, put after it: merged', got))
got, seen_ = asyncio.run(_merging(lambda ms: '- more'))
check(got == OLD_SUM + '\n\n- more', ('with no heading in what it adds: put after it, as before', got))
ko_old = '**사실**\n- 지도교수: 김교수님\n\n**만든 것**\n- 2주 계획: Day 1 (월) ResNet 읽기, Day 2 (화) 코드 실습, Day 3 (수) 최신 CNN 동향 및 ResNet 재검토'
ko_new = ('### Facts:\n- 지도교수: 김교수님\n- 랩미팅: 매주 목요일 오후 3시\n\n### 만든 것:\n- 2주 계획 (요일별 표):\n| 요일 | 할 일 |\n| 월 | ResNet 읽기 |\n| 화 | 코드 실습 |\n'
          '| 수 | 최신 CNN 동향 및 ResNet 재검토 |\n\n**남은 질문**\n- 실습 환경?')
got = summary.merged(summary.headed(ko_old + '\n\n' + ko_new, 'Korean'))
check(got.count('사실') == 1 and got.count('만든 것') == 1 and 'Facts' not in got and got.count('김교수님') == 1 and '매주 목요일 오후 3시' in got and '| 수 | 최신 CNN 동향 및 ResNet 재검토 |' in got
      and 'Day 3' not in got and '실습 환경?' in got and got.startswith('### 사실:'), ('Korean headings (HEADINGS ko), one in English: merged the same', got))
check(summary.merged('Intro line\n**결정**\n- A\n**결정**\n- B') == 'Intro line\n\n**결정**\n- A\n- B' and summary.merged('- no headings\n- at all') == '- no headings\n- at all'
      and summary.merged('## Facts\n- a\n## Facts\n- a') == '## Facts\n- a', 'what the newer section lacks kept ahead of it; with no heading twice, as it is')

# (the margin is of the room the exchanges have: the system's words and a paper beside it took most of it, and 0.6 of the whole was no margin)
sizes = [1500] * 10
check(summary._cut(6000, lambda e: sum(sizes[e:]), 0, 9, 12000) == 8, ('the rest in half the room left (6000): 2 of 10 exchanges kept', summary._cut(6000, lambda e: sum(sizes[e:]), 0, 9, 12000)))
check(summary._cut(11000, lambda e: sum(sizes[e:]), 0, 9, 12000) == 9, 'no room left: up to the newest')

print(f'OK {checks} checks', flush=True)
os._exit(0)
