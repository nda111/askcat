"""A long chat's older part summarised, not dropped (summary.py), on a real corecat server with a fake Ollama (in this process: httpx's MockTransport) and made-up chats:
made when it's needed (the page told), used in place of the exchanges it covers, kept with the chat and read back; made again only when more falls out (the old one with the
new part); stale when a message inside it is edited; made after an answer when the chat is near its limit, so the next one has it; a temporary chat's in memory only; what it reads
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

# ---------- the fake Ollama ----------
ASKED, SUMS = [], []
SAY = {'summary': None, 'fail': False}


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
    if 'You keep the running summary' in first:
        SUMS.append(b)
        if SAY['fail']:
            return httpx.Response(500, json={'error': 'llama runner process has terminated'})
        part = b['messages'][1]['content']
        said = SAY['summary'] or '- Facts:\n' + '\n'.join(f'  - {x}' for x in sorted(set(__import__('re').findall(r'CODE-\d+', part))))
        return httpx.Response(200, content=lines(said))
    ASKED.append(b)
    if (n := (b.get('options') or {}).get('num_ctx')) and sum(len(m['content']) for m in b['messages']) // 3 > n:
        return httpx.Response(400, json={'error': f'request exceeds the available context size ({n} tokens)'})
    return httpx.Response(200, content=lines('Well, then.', counted=sum(len(m['content']) for m in b['messages']) // 3))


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
check(sent[1]['role'] == 'system' and sent[1]['content'].startswith(summary.HEAD) and 'CODE-1000' in sent[1]['content'] and sent[2]['role'] == 'user', 'one message ahead of the kept exchanges: the summary, marked')
kept_from = st['summed']
check(sent[2]['content'].endswith(h[2 * kept_from]['content']) and not any('CODE-1000' in str(m['content']) for m in sent[2:]), 'what it covers is left out; the rest kept whole')
check(SUMS[-1]['options'].get('num_ctx') == 4096 and SUMS[-1]['model'] == 'm1' and SUMS[-1].get('think') is False, 'made by the chat\'s own model, with its context (nothing loaded again), thinking off')
r_ = rows()
check(len(r_) == 1 and r_[0]['upto'] == kept_from and r_[0]['last'] == f'a{kept_from - 1}' and r_[0]['digest'] == summary.chain(summary.segments(h)[1])[kept_from], r_)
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
check('CODE-1000' in ASKED[-1]['messages'][1]['content'], 'what was summarised before is still in it')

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

# a chat deleted: its summaries go with it, as the server tidies
sync({'k': 'del', 'id': 'c5'})
summary.tidy(db, trash.chats_of)
check(not rows('c5') and rows('c1'), 'a deleted chat\'s, gone; the others\' stay')

print(f'OK {checks} checks', flush=True)
os._exit(0)
