"""make_file (makefile.py): a file the person can download, made from what askcat wrote. Each format (md, txt, csv checked and made CSV, a
PDF from Markdown with its Korean text read back by pypdfium2), a name that's there already numbered, a card asked first (a write: kind
change) and nothing made on a no, approved: the file in the answer's files (the chip) and in My files (AppData/askcat/Files), one step undone
(the file to the trash) and redone through /steps; the body by reference (`from`: the answer before, this answer's words); a temporary
chat's file noted as the temporary chat's; Plan only makes nothing; an agent's token: without the change scope refused, in a temporary chat
refused at once, never at the steps' routes; given to the server's own model only when the words speak of a file (the Korean words too),
with the line that it can make files; a call with wrong arguments asked again, once, before an answer in words.
No real model: a fake one that calls what it's told to. Run: uv run python tests/test_make_file.py"""
import _folder  # (first)
import json, os, re, secrets, tempfile, time
from pathlib import Path
for flag in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS'): os.environ.setdefault(flag, '1')
os.environ['ASKCAT_OLLAMA_URL'] = 'http://ollama.test:11434'
os.environ['ASKCAT_IMAGE_URL'] = ''
import httpx
import pypdfium2
from fastapi.testclient import TestClient
from corecat import config as C
from corecat.server import create_app
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
import askcat_server.plugin as plugin
from askcat_server import makefile as M, made, net, tools as TL

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1

# (askcat's instructions copied into a file (task 57, s1 3): not made, the model told why)
ok('instructions in a file: found', M.instructed('## 🤖 askcat의 주요 지침 및 역할\n- `read_attachment` 도구를 호출') and M.instructed('[askcat, not the person, of this answer: x]')
   and not M.instructed('# LoRA 리뷰\n\n저랭크 행렬로 학습한다. 52%, 83%.') and not M.instructed('The file reads attachments.'))
ok('a placeholder for the content: found', all(M.PLACEHOLDER.fullmatch(x) for x in ('[위에서 작성된 영어 리뷰 전문을 여기에 넣습니다.]', '**[리뷰 전문을 여기에 삽입합니다. 여기서는 간결함을 위해 내용을 생략합니다.]**', '[앞선 리뷰 텍스트 내용]', '...', '<the review>'))
   and not any(M.PLACEHOLDER.fullmatch(x) for x in ('# 리뷰\n\n본문', '(a) 첫째 (b) 둘째 이유가 있다.\n끝')))

# ---------- the formats, by themselves ----------
REVIEW = ('# ResNet 리뷰\n\n**요약:** 잔차 학습으로 *깊은* 네트워크를 학습한다.\n\n## 강점\n- 152층\n- top-5 오류 3.57%\n\n1. 하나\n2. 둘\n\n'
          '| 모델 | 오류 |\n|---|---|\n| ResNet-34 | 21.53 |\n\n```\ny = F(x) + x  # 코드\n```\n\n[arXiv](https://arxiv.org/abs/1512.03385)\n')
pdf = M.pdf(REVIEW, 'ResNet 리뷰')
doc = pypdfium2.PdfDocument(pdf)
words = doc[0].get_textpage().get_text_range()
ok('a PDF of A4 pages, its Korean text read back', pdf.startswith(b'%PDF') and abs(doc[0].get_size()[0] - 595.28) < 1 and '잔차 학습으로' in words and 'ResNet-34' in words and '코드' in words, words[:200])
ok('... the fonts embedded (CSW Hangul for Korean, Archivo for Latin letters)', b'CSWHangul' in pdf and b'Archivo' in pdf)
ok('a long one goes on to more pages', len(pypdfium2.PdfDocument(M.pdf('\n\n'.join(f'문단 {i}: ' + '가나다라 ' * 60 for i in range(60))))) > 3)
mt = r'잔차 함수 $H(x) = F(x) + x$ 와 $\alpha \cdot x^{2}$, 비율 $\frac{a}{b}$.' + '\n\n' + r'$$y = \sum_{i=1}^{n} w_i$$' + '\n\n' + '가격은 $137.59에서 $138.49로 올랐다. `$x$` 그대로.'
mh = M._html(mt); mw = pypdfium2.PdfDocument(M.pdf(mt))[0].get_textpage().get_text_range()
ok('formulas: without their dollars, in italics, \\alpha as α, ^ raised; prices and code left as they are (md.ts dollars())',
   '<i>H(x) = F(x) + x</i>' in mh and '<i>α · x<sup>2</sup></i>' in mh and '<i>a/b</i>' in mh and '<sub>i=1</sub>' in mh and '$137.59에서 $138.49' in mh and '<code>$x$</code>' in mh
   and 'H(x) = F(x) + x' in mw and '$H' not in mw and 'α' in mw and '$137.59' in mw, (mh, mw))
ok('CSV: as given, made plain', M.check_csv('a,b\n1,2\n') == 'a,b\n1,2\n')
ok('CSV: a Markdown table made CSV', M.check_csv('| 이름 | 점수 |\n|---|---|\n| 철수 | 90 |') == '이름,점수\n철수,90\n')
try:
    M.check_csv('a,b\n1,2,3\n'); ok('CSV: rows of different widths refused', False)
except M.Bad as e:
    ok('CSV: rows of different widths refused', 'different numbers' in str(e))
ok('a name: no folder in it, the format\'s ending', M.clean_name('../a/b: c.PDF', 'pdf') == 'a b c.pdf' and M.clean_name('', 'md') == 'file.md' and M.clean_name('notes.txt', 'md') == 'notes.md')
ok('a folder: under Files, three deep at most', M.clean_folder('Files/Reviews/2026') == ('Reviews', '2026') and M.clean_folder('../x') == ('x',))

# ---------- the server, and a fake model ----------
SCRIPT, ASKED = {'f': lambda m: ('Hello', [])}, []
def native(request):
    if request.url.path == '/api/show': return httpx.Response(200, json={'model_info': {'fake.context_length': 32768}, 'capabilities': ['completion', 'tools']})
    if request.url.path == '/v1/models': return httpx.Response(200, json={'data': [{'id': 'm'}]})
    if request.url.path == '/api/chat':
        b = json.loads(request.content); ASKED.append(b); text, calls = SCRIPT['f'](b['messages']) if b.get('tools') else ('Enough.', [])
        rows = [{'model': 'm', 'message': {'role': 'assistant', 'content': text, **({'tool_calls': [{'function': {'name': n, 'arguments': a}} for n, a in calls]} if calls else {})}, 'done': False}, {'model': 'm', 'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop'}]
        return httpx.Response(200, content=''.join(json.dumps(r) + '\n' for r in rows).encode())
    return httpx.Response(404)
net.local_transport = httpx.MockTransport(native)

from corecat.plugin import App
from corecat.tools import Result
FILES, WROTE = App('files', '1.0.0'), []
@FILES.tool('write_text', 'Write a text file.', {'path': {'type': 'string'}, 'text': {'type': 'string'}}, kind='change', touches={'en': 'your files', 'ko': '파일'})
def _write(call):
    WROTE.append(dict(call.args)); return Result(text='Written.')

DATA = Path(tempfile.mkdtemp(prefix='askcat-make-file-'))
(DATA / 'config.toml').write_text('name = "box"\n\n[askcat]\ncontext = 32768\n')
app = create_app(C.load(str(DATA)), apps=[plugin.app, FILES])
c = TestClient(app, follow_redirects=False, client=('127.0.0.1', 50000)); c.__enter__()
c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
core, db = plugin.app.core, plugin._db()
uid = db.one("select id from users where username = 'boss'")['id']
A = lambda m, path, **k: c.request(m, '/api/askcat' + path, **k)
def put(*bodies): A('POST', '/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': b} for b in bodies]}).raise_for_status()
def till(what, yes, most=30):
    end = time.monotonic() + most
    while not (got := yes()):
        assert time.monotonic() < end, f'waited too long for {what}'
        time.sleep(0.01)
    return got
at_ = [1000]
def chat(cid): put({'k': 'chat', 'id': cid, 'title': cid, 'model': 'ollama/m', 'at': 1}); return cid
def ask(cid, calls, words='PDF로 만들어줘', mode='read', before=(), then='Done.', headers=None, **more):
    plugin._recent.clear(); at_[0] += 10; n, calls = at_[0], list(calls)
    SCRIPT['f'] = lambda m: ('', [calls[k]]) if (k := sum(x['role'] == 'tool' for x in m)) < len(calls) else (then, [])
    rid = 'run-' + secrets.token_hex(6)
    r = A('POST', '/chat', headers=headers or {}, json={'model': 'ollama/m', 'run': rid, 'messages': [*before, {'role': 'user', 'content': words, 'id': f'q{n}'}], 'mode': mode, 'web': 'off',
                                                       **({'keep': {'chat': cid, 'turn': {'id': f'a{n}', 'at': n + 1}}} if cid else {'temp': True}), **more})
    r.raise_for_status()
    return rid
def run_of(rid, headers=None): return A('GET', f'/chat/{rid}', headers=headers or {}).json()
def over(rid, headers=None): till('its end', lambda: run_of(rid, headers)['done'], 60); return run_of(rid, headers)
def card(rid): till('a card', lambda: run_of(rid)['ask'] or run_of(rid)['done']); return run_of(rid)['ask']
def says(rid, say): A('POST', f'/chat/{rid}/answer', json={'card': card(rid)['id'], 'say': say}).raise_for_status()
def names(b): return [t['function']['name'] for t in b.get('tools') or []]
def told(b, name): return [m['content'] for m in b['messages'] if m['role'] == 'tool' and name in (m.get('name'), m.get('tool_name'))]
def content(nid): n = core.store.node(nid); return b''.join(core.store.read(db.one('select * from store_objects where id = ?', n['object'])))
def make(**a): return ('make_file', a)
def LAST(): return [b for b in ASKED if b.get('tools')][-1]

# ---------- a card, then the file ----------
chat('c1')
ASKED.clear(); rid = ask('c1', [make(name='리뷰', format='pdf', content=REVIEW)])
k = card(rid)
ok('a card first (a write: change), saying where and what', k and k['tool'] == 'make_file' and k['kind'] == 'change' and '내 파일/AppData/askcat/Files/리뷰.pdf' in k['what'] and '잔차 학습' in k['what'], (k, run_of(rid), [names(b) for b in ASKED], [str(m.get('content'))[:300] for b in ASKED for m in b['messages'] if m['role'] == 'tool']))
ok('... nothing made before it is answered', not db.one("select 1 x from store_nodes where name = '리뷰.pdf'"))
says(rid, 'once')
r = over(rid)
f = (r['files'] or [None])[0]
ok('approved: the file in the answer (its chip), a PDF, askcat\'s own', f and f['name'] == '리뷰.pdf' and f['type'] == 'application/pdf' and f['own'] and f.get('tool') == 'make_file' and f'askcat:{f["node"]}' in r['text'], r)
n = core.store.node(f['node'])
ok('... in My files, AppData/askcat/Files', [p['name'] for p in core.store.path(n)][::-1][1:] == ['AppData', 'askcat', 'Files', '리뷰.pdf'], [p['name'] for p in core.store.path(n)])
ok('... noted as made by askcat (so a deleted chat takes it along, as a drawn picture)', dict(db.one('select why, chat, temp from askcat_files where node = ?', f['node'])) == {'why': 'file', 'chat': 'c1', 'temp': 0})
ok('... and its text is the PDF\'s', '잔차 학습으로' in pypdfium2.PdfDocument(content(f['node']))[0].get_textpage().get_text_range())
ok('the model told it is made, and not to write it again', 'Made "리뷰.pdf"' in told(LAST(), 'make_file')[0], told(LAST(), 'make_file'))
step = (r.get('steps') or [None])[0]
ok('one step, for the answer\'s Undo', step and step['app'] == 'askcat' and '리뷰.pdf' in step['label'], r.get('steps'))
u = A('POST', f"/steps/askcat/{step['id']}/undo", json={'chat': 'c1'})
ok('undone: the file in the trash', u.status_code == 200 and u.json()['done'] == 1 and core.store.in_trash(core.store.node(f['node'])), u.text)
ok('... once only', A('POST', f"/steps/askcat/{step['id']}/undo", json={'chat': 'c1'}).status_code == 409)
d = A('POST', f"/steps/askcat/{step['id']}/redo", json={'chat': 'c1'})
ok('done again: back where it was', d.status_code == 200 and not core.store.in_trash(core.store.node(f['node'])) and core.store.node(f['node'])['name'] == '리뷰.pdf', d.text)

# (next-40-context: the file made is the chat's: named after its answer, how many characters, and read with read_attachment)
aid, made_text = f'a{at_[0]}', r['text']
kept_ = till('kept', lambda: next((t for t in (plugin.trash_of(uid, 'c1').get('turns') or []) if t.get('id') == aid), None))
ok('the made file kept with its length', isinstance(kept_['files'][0].get('chars'), int) and kept_['files'][0]['chars'] > 100, kept_['files'])
line_ = plugin.outcome_line(kept_)
ok('... and named in the outcome line', f'made "리뷰.pdf" (pdf, {kept_["files"][0]["chars"]} chars); read it with read_attachment' in line_, line_)
ASKED.clear()
rid = ask('c1', [('read_attachment', {'file': 1, 'pages': '1'})] * 2, words='방금 만든 파일 읽고 문제 찾아 줘',
          before=[{'role': 'user', 'content': 'PDF로 만들어줘', 'id': 'q-made'}, {'role': 'assistant', 'content': made_text, 'id': aid, 'made': {'files': [{'node': f['node'], 'tool': 'make_file', 'args': {'name': '리뷰', 'format': 'pdf'}}], 'figures': []}}],
          then='읽었어요.')
r2 = over(rid)
ra_ = next((t['function'] for t in ASKED[0].get('tools') or [] if t['function']['name'] == 'read_attachment'), {})
ok('read_attachment offered for it, with no file attached', '1: "리뷰.pdf" (made by askcat in this chat)' in ra_.get('description', ''), names(ASKED[0]))
ok('... and it reads the file\'s text', any('잔차 학습' in x for x in told(LAST(), 'read_attachment')) or any('잔차 학습' in str(m.get('content')) for m in LAST()['messages'] if m['role'] == 'tool'),
   [str(m.get('content'))[:200] for m in LAST()['messages'] if m['role'] == 'tool'])
ok('... the earlier answer told with what it made', any('made "리뷰.pdf"' in str(m.get('content')) for m in ASKED[0]['messages'] if m['role'] == 'assistant'), [str(m.get('content'))[:300] for m in ASKED[0]['messages'] if m['role'] == 'assistant'])

# ---------- no ----------
rid = ask('c1', [make(name='other', format='md', content='# x')])
says(rid, 'no'); r = over(rid)
ok('a no: nothing made', not r['files'] and not db.one("select 1 x from store_nodes where name = 'other.md'"))

# ---------- each format, a name that's there ----------
for fmt, text, want in (('md', '# 제목\n본문', '# 제목\n본문'), ('txt', '그냥 글', '그냥 글'), ('csv', '| a | b |\n|---|---|\n| 1 | 2 |', '\ufeffa,b\n1,2\n')):
    rid = ask('c1', [make(name='same', format=fmt, content=text)]); says(rid, 'once'); r = over(rid)
    ok(f'{fmt}: written as it is (UTF-8; a CSV with its BOM, for Excel on Windows)', r['files'] and content(r['files'][0]['node']).decode() == want and r['files'][0]['name'] == f'same.{fmt}', r['files'])
rid = ask('c1', [make(name='same', format='md', content='# 다른 글')]); says(rid, 'once'); r = over(rid)
ok('a name that is there already: numbered', r['files'] and r['files'][0]['name'] != 'same.md' and r['files'][0]['name'].startswith('same') and r['files'][0]['name'].endswith('.md'), r['files'])
rid = ask('c1', [make(name='x', format='csv', content='a,b\n1,2,3')], then='Sorry.')
r = over(rid)
ok('CSV that isn\'t: no card, the model told what\'s wrong', not r['files'] and 'different numbers of fields' in told(LAST(), 'make_file')[0] if told(LAST(), 'make_file') else False, [m for m in LAST()['messages'][-3:]])

# ---------- the body by reference ----------
before = [{'role': 'user', 'content': '리뷰 써 줘', 'id': 'u0'}, {'role': 'assistant', 'content': REVIEW, 'id': 'r0'}]
rid = ask('c1', [make(name='review', format='md', **{'from': 'last_answer'})], words='마크다운으로 저장해줘', before=before)
k = card(rid); says(rid, 'once'); r = over(rid)
ok('from="last_answer": the answer before, whole, without its being written again', r['files'] and content(r['files'][0]['node']).decode() == REVIEW.strip() and '잔차 학습' in k['what'], r['files'])
rid = ask('c1', [make(name='review2', format='md', **{'from': 'r0'})], words='저장해줘', before=before); says(rid, 'once'); r = over(rid)
ok('... or by its id', r['files'] and content(r['files'][0]['node']).decode() == REVIEW.strip())
rid = ask('c1', [make(name='none', format='md', **{'from': 'last_answer'})], words='저장해줘', then='Sorry.'); r = over(rid)
ok('... none there: the model told to give the text', not r['files'] and 'Give the whole text as content' in (told(LAST(), 'make_file') or [''])[0])
shorter = REVIEW.replace('\n\n```\ny = F(x) + x  # 코드\n```', '').replace('- top-5 오류 3.57%\n', '')
rid = ask('c1', [make(name='copied', format='md', content=shorter)], words='마크다운으로 저장해줘', before=before); says(rid, 'once'); r = over(rid)
ok('the answer before written out again, shortened: that answer saved, whole', r['files'] and content(r['files'][0]['node']).decode() == REVIEW.strip(), r['files'])
rid = ask('c1', [make(name='short', format='md', content=shorter)], words='요약해서 저장해줘', before=before); says(rid, 'once'); r = over(rid)
ok('... unless a shorter one is asked for', r['files'] and content(r['files'][0]['node']).decode() == shorter)
# (hubcat's s7: "지금까지 내용 저장해줘" written by the model from the chat's summary: no plan, no email draft, little of the Q&A. The chat itself)
long_chat = [{'role': 'user', 'content': '2주 공부 계획 세워 줘', 'id': 'p0'}, {'role': 'assistant', 'content': '| 요일 | 할 일 |\n|---|---|\n| 수요일 | Transformer 논문 읽기 |', 'id': 'p1'},
             {'role': 'user', 'content': [{'type': 'text', 'text': '이 논문 요약해 줘'}], 'id': 'p2'}, {'role': 'assistant', 'content': '잔차 학습을 제안합니다.', 'id': 'p3'},
             {'role': 'user', 'content': '교수님께 이메일 초안', 'id': 'p4'}, {'role': 'assistant', 'content': '김교수님께,\n\n이번 주 진행 상황을 말씀드립니다.', 'id': 'p5'}]
rid = ask('c1', [make(name='대화 정리', format='md', content='# 요약\n\n- 계획을 세움')], words='지금까지 내용 마크다운으로 저장해줘', before=long_chat); k = card(rid); says(rid, 'once'); r = over(rid)
got = content(r['files'][0]['node']).decode() if r['files'] else ''
ok('"save the chat so far": the chat\'s own messages, whatever the model wrote', got.startswith('# 대화 정리\n\n**나**\n\n2주 공부 계획 세워 줘') and '| 수요일 | Transformer 논문 읽기 |' in got
   and '이번 주 진행 상황을 말씀드립니다.' in got and '**askcat**\n\n잔차 학습을 제안합니다.' in got and '계획을 세움' not in got and '지금까지 내용' not in got and r['files'][0].get('args', {}).get('from') == 'this_chat', got[:300])
rid = ask('c1', [make(name='짧게', format='md', content='# 요약\n\n- 계획을 세움')], words='지금까지 대화를 요약해서 저장해줘', before=long_chat); says(rid, 'once'); r = over(rid)
ok('... a summary of it asked for: what the model wrote', r['files'] and content(r['files'][0]['node']).decode() == '# 요약\n\n- 계획을 세움')
rid = ask('c1', [make(name='chat', format='md', **{'from': 'this_chat'})], words='save this as a file', before=long_chat[:2]); says(rid, 'once'); r = over(rid)
ok('from="this_chat" asked by the model: the same, said in the words\' language', r['files'] and '**You**' in content(r['files'][0]['node']).decode() and '| 수요일 |' in content(r['files'][0]['node']).decode())
# ("방금 그 내용 PDF로도": the md just made, as it is, not written anew with other sections)
md_node = [f for f in run_of(rid)['files']][0]
made_before = [*long_chat, {'role': 'user', 'content': '지금까지 내용 마크다운으로 저장해줘', 'id': 'p6'},
               {'role': 'assistant', 'content': f'![대화.md](askcat:{md_node["node"]})\n\n저장했어요.', 'id': 'p7', 'made': {'files': [{'node': md_node['node'], 'tool': 'make_file', 'args': {'name': 'chat', 'format': 'md'}}], 'figures': []}}]
# (the md's call, told in the chat, counts as one call made already: the fake's script is given the PDF's twice)
rid = ask('c1', [make(name='대화', format='pdf', content='# 다른 글\n\n새로 쓴 것')] * 2, words='방금 그 내용 PDF로도 만들어 줘', before=made_before); k = card(rid); says(rid, 'once'); r = over(rid)
ok('"PDF로도": the md made last, made a PDF, not what the model wrote anew', r['files'] and r['files'][0]['name'] == '대화.pdf' and '| 수요일 |' in k['what'] and '새로 쓴 것' not in k['what']
   and content(r['files'][0]['node']).startswith(b'%PDF') and r['files'][0].get('args', {}).get('from') == 'last_file', (r['files'], k['what'][:300]))
later = [*made_before, {'role': 'user', 'content': '요약 하나 더', 'id': 'p8'}, {'role': 'assistant', 'content': '# 새 요약\n\n- 하나', 'id': 'p9'}]
rid = ask('c1', [make(name='새', format='pdf', content='# 새 요약\n\n- 하나')] * 2, words='방금 그 내용 PDF로도 만들어 줘', before=later); k = card(rid); says(rid, 'once'); r = over(rid)
ok('... a file made answers before, and an answer since: "그 내용" is the answer, not the old file', r['files'] and '| 수요일 |' not in k['what'] and '새 요약' in k['what'], k['what'][:200])
rid = ask('c1', [make(name='x', format='pdf', **{'from': 'last_file'})], words='PDF로도 만들어 줘', before=long_chat, then='Sorry.'); r = over(rid)
ok('... none made in the chat: the model told to give the text', not r['files'] and 'no Markdown or text file was made in this chat' in (told(LAST(), 'make_file') or [''])[0])
ASKED.clear()
seq = iter([('# 회의록\n\n- 출시일 1월 15일\n\nPDF로 만들었어요.', []), ('', [make(name='회의록', format='pdf', **{'from': 'this_answer'})]), ('만들었어요.', [])])
SCRIPT['f'] = lambda m: next(seq)
plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': '회의록 PDF로 만들어줘', 'id': 'qf'}], 'mode': 'all', 'web': 'off', 'keep': {'chat': 'c1', 'turn': {'id': 'af', 'at': 9}}}).raise_for_status()
r = over(rid)
ok('asked for a file, an answer in words without make_file: told once to make it now, and then made', r['files'] and r['files'][0]['name'] == '회의록.pdf'
   and '출시일' in pypdfium2.PdfDocument(content(r['files'][0]['node']))[0].get_textpage().get_text_range() and any('make_file was not called' in str(m.get('content')) for b in ASKED for m in b['messages']), r['text'])
ASKED.clear()
seq = iter([('make_file(name="리뷰", format="md", content="# 리뷰\n\n"인용" 부분이 있다")', []), ('저장했어요.', [])])
SCRIPT['f'] = lambda m: next(seq)
plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': '마크다운으로 저장해줘', 'id': 'qp'}], 'mode': 'all', 'web': 'off', 'keep': {'chat': 'c1', 'turn': {'id': 'ap', 'at': 9}}}).raise_for_status()
r = over(rid)
ok('its call written as words, its quotes wrong (gemma4:e4b, a long text): read leniently (task 57 A), run by its card, never shown', len(r['files']) == 1 and 'make_file(' not in r['text']
   and '"인용" 부분이 있다' in content(r['files'][0]['node']).decode() and not any('could not be read' in str(m.get('content')) for b in ASKED for m in b['messages'] if m['role'] == 'system'), r['text'])
# (next-40-leaked: make_file written as JSON in a ```json block (gemma4:e4b, its escaping broken): read leniently, run, the file its content)
ASKED.clear()
JSON_CALL = '```json\n{"tool_name": "make_file", "params": {"name": "메모", "format": "md", "content": "# 메모\n\n조수 웅덩이의 "작은 게" 관찰.\\_끝"}}\n```'
seq = iter([(f'파일로 저장할게요.\n\n{JSON_CALL}\n\n저장했습니다.', []), ('메모.md를 만들었어요.', [])])
SCRIPT['f'] = lambda m: next(seq)
plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': '마크다운으로 저장해줘', 'id': 'qj'}], 'mode': 'all', 'web': 'off', 'keep': {'chat': 'c1', 'turn': {'id': 'aj', 'at': 9}}}).raise_for_status()
r = over(rid)
ok('make_file written as JSON: run, the file its content, the JSON never shown', len(r['files']) == 1 and r['files'][0]['name'] == '메모.md' and content(r['files'][0]['node']).decode() == '# 메모\n\n조수 웅덩이의 "작은 게" 관찰.\\_끝'
   and 'tool_name' not in r['text'] and '```' not in r['text'], (r['text'], r['files'] and content(r['files'][0]['node']).decode()))
JSON_ANSWER = '네, 메모를 정리했어요.\n\n## 오늘 본 것\n- 조개\n\n```json\n{"tool_name": "make_file", "params": {"name": "메모", "format": "md", "content": "# 메모\\n\\n조수 웅덩이 관찰."}}\n```\n\n파일이 생성되었습니다.'
ok('prose: an answer that held make_file as JSON is that call\'s content, never the answer with the JSON in it', M.prose(JSON_ANSWER) == '# 메모\n\n조수 웅덩이 관찰.' and M._drafted(M.prose(JSON_ANSWER)) == '# 메모\n\n조수 웅덩이 관찰.'
   and M.prose(JSON_ANSWER.replace('"content"', '"text"')) == '# 메모\n\n조수 웅덩이 관찰.' and M._printed(JSON_ANSWER) == ('네, 메모를 정리했어요.\n\n## 오늘 본 것\n- 조개\n\n파일이 생성되었습니다.', '# 메모\n\n조수 웅덩이 관찰.'), (M.prose(JSON_ANSWER), M._printed(JSON_ANSWER)))
ok('... another tool\'s JSON call taken out too; JSON that is a person\'s data kept',
   M.prose('앞.\n\n```json\n{"tool_name": "web_search", "params": {"query": "조수"}}\n```\n\n뒤.') == '앞.\n\n뒤.' and M.prose('사람:\n\n```json\n{"name": "김하나", "params": {"age": 30}}\n```') == '사람:\n\n```json\n{"name": "김하나", "params": {"age": 30}}\n```'
   and M.prose('표:\n\n```json\n{"title": "조수표"}\n```') == '표:\n\n```json\n{"title": "조수표"}\n```')
rid = ask('c1', [make(name='메모', format='md', **{'from': 'last_answer'})], words='마크다운으로 저장해줘', before=[{'role': 'user', 'content': '메모 정리해 줘', 'id': 'j1'}, {'role': 'assistant', 'content': JSON_ANSWER, 'id': 'j2'}])
says(rid, 'once'); r = over(rid)
ok('... from=last_answer on such an answer: the call\'s content is the file', r['files'] and content(r['files'][0]['node']).decode().strip() == '# 메모\n\n조수 웅덩이 관찰.', r['files'] and content(r['files'][0]['node']).decode())
from askcat_server.leaked import Leaked
L_ = Leaked(['make_file']); t_ = '만들게요.\n\n[make_file(content="# 회의록", format="pdf", name="회의록")]\n\n[make_file(content="# 회의록", format="pdf", name="회의록")]'
out_ = ''.join(L_.feed(t_[i:i + 4]) for i in range(0, len(t_), 4)) + L_.end()
ok('a whole call in brackets further on (gemma4:e4b, written again and again): held back and read as the call', out_ == '만들게요.\n\n' and L_.call([plugin_tool_ := type('T', (), {'name': 'make_file', 'params': {'name', 'format', 'content', 'from', 'folder'}, 'spec': lambda self: {'function': {'parameters': {'required': ['name', 'format']}}}})()]) == ('make_file', {'content': '# 회의록', 'format': 'pdf', 'name': '회의록'}), (out_, L_.raw))
SCRIPT_TEXT = '# 지금 쓴 글\n\n이 답에서 쓴 내용입니다.'
calls = [make(name='now', format='md', **{'from': 'this_answer'})]
def this_answer(m):
    return (SCRIPT_TEXT, calls[:1]) if not any(x['role'] == 'tool' for x in m) else ('Saved.', [])
SCRIPT['f'] = this_answer
plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': '이거 파일로 저장해줘', 'id': 'qn'}], 'mode': 'all', 'web': 'off', 'keep': {'chat': 'c1', 'turn': {'id': 'an', 'at': 9}}}).raise_for_status()
r = over(rid)
ok('from="this_answer": what this answer has said so far (mode All: no card for a change)', r['files'] and content(r['files'][0]['node']).decode() == SCRIPT_TEXT, r)

# (task 57, after the merge (the user's case: a long chat, the md written, "저장했습니다", no make_file, both notes ignored): askcat's own card,
# from="this_answer", the format and name from the request; nothing made without the person's word, also in mode All)
DRAFT_MD = '리뷰를 정리했어요.\n\n```markdown\n# LoRA 리뷰\n\n## 강점\n- 파라미터가 적다\n\n## 약점\n- 랭크 선택이 경험적이다\n```\n\n저장했습니다.'
def stubborn(m):
    if any(x['role'] == 'tool' for x in m): return ('파일을 만들었어요.', [])
    return (DRAFT_MD, []) if not any(x['role'] == 'system' and 'make_file' in str(x.get('content')) for x in m[1:]) else ('저장했습니다.', [])
for mode_, say_ in (('read', 'once'), ('all', 'once'), ('all', 'no')):
    ASKED.clear(); SCRIPT['f'] = stubborn
    plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6); at_[0] += 10
    A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': '이 리뷰 마크다운 파일로 저장해 줘', 'id': f'qo{at_[0]}'}], 'mode': mode_, 'web': 'off',
                             'keep': {'chat': 'c1', 'turn': {'id': f'ao{at_[0]}', 'at': at_[0]}}}).raise_for_status()
    k = card(rid)
    ok(f'both notes ignored ({mode_}): askcat offers the make_file card itself, the name from the text, md as asked', k and k['tool'] == 'make_file' and 'Files/LoRA 리뷰.md' in k['what'] and '## 약점' in k['what']
       and sum('make_file was not called' in str(x.get('content')) or 'Still no file was made' in str(x.get('content')) for x in ASKED[-1]['messages'] if x['role'] == 'system') == 2, (k, run_of(rid)['text']))
    says(rid, say_); r = over(rid)
    if say_ == 'once':
        ok('... approved: the file is what the answer wrote, its fence off', r['files'] and content(r['files'][0]['node']).decode() == '# LoRA 리뷰\n\n## 강점\n- 파라미터가 적다\n\n## 약점\n- 랭크 선택이 경험적이다', r['files'])
    else:
        ok('... refused: no file', not r['files'], r['files'])
ok('M.offer: nothing written and nothing before to save: no card', M.offer('파일로 만들어 줘', '저장했습니다.') is None and M.offer('아까 답 md로 저장해 줘', '저장했습니다.', lambda: '# 이전 답\n\n내용').args == {'name': '이전 답', 'format': 'md', 'from': 'last_answer'})
ok("M.offer with next-25-long's refs: the chat saved (this_chat), the file just made again in another format (last_file)",
   M.offer('지금까지 내용 마크다운으로 저장해줘', '저장했습니다.').args == {'name': '대화', 'format': 'md', 'from': 'this_chat'}
   and M.offer('PDF로도 만들어 줘', '만들었어요.', file=lambda: '# 학습 계획\n\n- 1일').args == {'name': '학습 계획', 'format': 'pdf', 'from': 'last_file'}
   and M.offer('PDF로도 만들어 줘', '만들었어요.') is None)
# (check-1229: "마크다운 파일로 저장했습니다", "PDF를 만들었습니다" with no file made, in fresh chats. A make_file call sent back for its arguments
# (from="last_file" with none made) counted as made, so the notes stopped and the claim stood)
CLAIMS_ = ('마크다운 파일로 저장했습니다… 다운로드하실 수 있습니다', 'PDF를 만들었습니다. 파일을 확인해 주세요.', '파일로 만들어 두었습니다.', '"채팅 기록.md" 파일로 저장되었습니다.',
           '시험기간_공부_팁_5가지.pdf 파일이 생성되었습니다.', '저장해 드렸습니다.', 'PDF 생성 완료!', 'I saved it as notes.md.', "I've saved the chat as a Markdown file.", 'Here is your PDF.',
           "Here's the file you asked for.", 'The file has been created.')
NOT_CLAIMS_ = ('저장소를 찾아 줘', '코드 저장소에 올렸어요?', 'I can save it if you like.', '저장할게요.', '저장할 수 있어요.', 'PDF로 저장하시겠어요?', '파일을 만들려면 카드를 승인해 주세요.',
               'Would you like me to save it as a file?', 'I will create the PDF now.', '저장 공간이 부족합니다', 'Here is the summary.', '```\nsaved it as x.md\n```')
ok('a file claimed made: Korean and English wordings', all(M.claims_file(x) for x in CLAIMS_), [x for x in CLAIMS_ if not M.claims_file(x)])
ok('... not "저장소", an offer, a promise, a question', not any(M.claims_file(x) for x in NOT_CLAIMS_), [x for x in NOT_CLAIMS_ if M.claims_file(x)])
SENT_BACK_ = [('make_file', 'make_file was not done, as its arguments were wrong: from: no Markdown or text file was made in this chat yet to take.')]
ok('M.made_in: a call sent back for its arguments made nothing; one made, or said no to, did', not M.made_in(SENT_BACK_) and not M.made_in([])
   and M.made_in([('make_file', 'Made "a.md" (3 characters of text): the person sees it')]) and M.made_in([('make_file', '(From askcat) The person said no to this. It was not run.')]))
f_ = M.follow('지금까지 내용 마크다운으로 저장해줘', lambda: '# 팁\n\n본문')
n1_, n2_, n3_ = (f_('마크다운 파일로 저장했습니다.', SENT_BACK_) for _ in range(3))
ok('follow: a call sent back, then "저장했습니다": told twice, then askcat\'s own card (the chat)', 'make_file was not called' in n1_ and 'Still no file was made' in n2_
   and isinstance(n3_, TL.Offer) and n3_.args['from'] == 'this_chat', (n1_, n2_, n3_))
f_ = M.follow('PDF로 만들어 줘', lambda: '🌟 시험 기간 꿀팁 5가지\n\n🧠 **계획 세우기**: 큰 목표를 작게 나누세요.\n⏰ **시간 관리**: 포모도로 기법.')
_ = [f_('PDF를 만들었습니다.', []) for _ in range(2)]
o_ = f_('PDF를 만들었습니다.', [])
ok('follow: "PDF를 만들었습니다" with no draft, an answer before with text: the card of that answer (last_answer), as a PDF', isinstance(o_, TL.Offer) and o_.args['from'] == 'last_answer' and o_.args['format'] == 'pdf', getattr(o_, 'args', o_))
f_ = M.follow('PDF로도 만들어 줘', lambda: '"채팅 기록.md" 파일로 저장되었습니다. 다운로드할 수 있습니다.')
_ = [f_('PDF를 만들었습니다.', SENT_BACK_) for _ in range(2)]
o_, again_ = f_('PDF를 만들었습니다.', SENT_BACK_), f_('PDF를 만들었습니다.', SENT_BACK_)
ok('... no text to save (the answer before only said a file was made): no card, the model told once more that no file was made, and then no more',
   isinstance(o_, str) and 'No file was made' in o_ and again_ is None and f_('저장할 수 있어요.', []) is None, (o_, again_))
f_ = M.follow('그 파일은 어디 있어?')  # (a file spoken of, none asked for: make_file given, the request not one for a file)
ok('not asked for a file: a claimed file told once; plain words, or a summary "작성했습니다", not', f_('요약을 작성했습니다.', []) is None and f_('I can save it if you like.', []) is None
   and 'no file was made' in (f_('요약을 PDF 파일로 저장했습니다.', []) or '') and f_('요약을 PDF 파일로 저장했습니다.', []) is None)
ok('... a file made in the answer: nothing said', M.follow('그 파일은 어디 있어?')('PDF 파일로 저장했습니다.', [('make_file', 'Made "a.pdf"')]) is None
   and M.follow('PDF로 저장해 줘')('저장했습니다.', [('make_file', 'Made "a.pdf"')]) is None)

# (the same through the server: the model's call sent back (from="last_file", no file made), then only "저장했습니다": askcat's card)
TIPS_ = '🌟 시험 기간 꿀팁 5가지\n\n🧠 **계획 세우기**: 큰 목표를 작게 나누세요.\n⏰ **시간 관리**: 포모도로 기법을 써 보세요.\n'
def sent_back(said):
    def f(m):
        if not any(x['role'] == 'tool' for x in m): return (said, [make(name='팁', format='pdf', **{'from': 'last_file'})])
        return (said + ' 확인해 주세요.' * sum(x['role'] == 'system' for x in m), [])  # (not word for word the same each round)
    return f
for words_, said_, ref_ in (('지금까지 내용 마크다운으로 저장해줘', '마크다운 파일로 저장했습니다.', '대화.md'), ('PDF로도 만들어 줘', 'PDF를 만들었습니다. 파일을 확인해 주세요.', '.pdf')):
    ASKED.clear(); SCRIPT['f'] = sent_back(said_); chat('c33')
    plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6); at_[0] += 10
    A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': '시험 기간 공부 팁 5가지', 'id': f'qt{at_[0]}'}, {'role': 'assistant', 'content': TIPS_, 'id': f'at{at_[0]}'},
                                                                         {'role': 'user', 'content': words_, 'id': f'qs{at_[0]}'}], 'mode': 'read', 'web': 'off',
                             'keep': {'chat': 'c33', 'turn': {'id': f'as{at_[0]}', 'at': at_[0]}}}).raise_for_status()
    k = card(rid)
    ok(f'a call sent back, then "{said_}" ({words_}): askcat\'s own make_file card, with the chat\'s text', k and k['tool'] == 'make_file' and ref_ in k['what'] and '계획 세우기' in k['what'], (k, run_of(rid)['text']))
    says(rid, 'no'); r = over(rid)
    ok('... said no to: no file', not r['files'], r['files'])
ok('M.format_of, M.name_of', M.format_of('리뷰 pdf랑 md로 저장해 줘') == 'pdf' and M.format_of('2106.09685.pdf 요약해서 마크다운으로 저장해줘') == 'md' and M.format_of('저장해 줘') == 'md'
   and M.name_of('파일 이름은 "주간 계획"으로 저장해 줘', '# 다른 제목') == '주간 계획' and M.name_of('저장해 줘', '# **LoRA** 리뷰\n\n본문') == 'LoRA 리뷰'
   and M.name_of('저장해 줘', '네, 작성하신 리뷰 전체를 저장할게요.\n\n**Summary**\n본문') == 'Summary' and M.name_of('저장해 줘', '제목: "LoRA: Low-Rank"\n\n본문') == 'LoRA: Low-Rank'
   and M.name_of('저장해 줘', '네, 작성하신 리뷰 전체를 저장할게요.\n\n본문') == 'askcat')
# (an earlier file's line written as if one was made now, not asked for a file: told once that none was made)
ASKED.clear()
seq = iter([('PDF를 만들었습니다.\n\n![리뷰](askcat:n0ld1dn0ld1d)', []), ('그건 앞에서 만든 파일이에요.', [])])
SCRIPT['f'] = lambda m: next(seq)
plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6); at_[0] += 10
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': '그 PDF 파일 어디 있어?', 'id': f'qc{at_[0]}'}], 'mode': 'read', 'web': 'off', 'keep': {'chat': 'c1', 'turn': {'id': f'ac{at_[0]}', 'at': at_[0]}}}).raise_for_status()
r = over(rid)
ok("an earlier file's line as if made now: told once that no file was made, and the answer marked as not checked", any("that line is an earlier file's" in str(x.get('content')) for b in ASKED for x in b['messages'])
   and r['text'].rstrip().endswith('그건 앞에서 만든 파일이에요.') and r.get('unverified') is True, (r['text'], r.get('unverified')))

# ---------- temporary chats, Plan only ----------
rid = ask(None, [make(name='임시', format='txt', content='잠깐')]); says(rid, 'once'); r = over(rid)
ok("a temporary chat's file: noted as the temporary chat's (gone with it, unless it's kept)", r['files'] and dict(db.one('select temp, chat from askcat_files where node = ?', r['files'][0]['node'])) == {'temp': 1, 'chat': None})
rid = ask('c1', [make(name='plan', format='md', content='x')], mode='plan'); r = over(rid)
ok('Plan only: nothing made, no card', not r['files'] and not r['ask'] and 'Plan only' in (told(LAST(), 'make_file') or [''])[0])

# ---------- an agent's token ----------
tok = A('POST', '/tokens', json={'name': 'terminal'}).json()
AG = {'Authorization': f"Bearer {tok['token']}"}
rid = ask('c1', [make(name='tok', format='md', content='x')], headers=AG); r = over(rid, AG)
ok("a token that may only read: refused, no card, nothing made", not r['files'] and any(x.get('said') == 'scope' for x in r['said']) and not db.one("select 1 x from store_nodes where name = 'tok.md'"), r['said'])
tok2 = A('POST', '/tokens', json={'name': 'terminal2', 'scopes': ['read', 'change']}).json()
AG2 = {'Authorization': f"Bearer {tok2['token']}"}
rid = ask(None, [make(name='tok2', format='md', content='x')], headers=AG2); r = over(rid, AG2)
ok("a token that may change, in a temporary chat: refused at once (only a browser approves)", not r['files'] and 'approval' in (told(LAST(), 'make_file') or [''])[0])
ok("the steps' routes are a browser's", A('POST', f"/steps/askcat/{step['id']}/undo", headers=AG2, json={'chat': 'c1'}).status_code in (400, 403)
   and c.post(f"/api/askcat/_steps/{step['id']}/undo", headers=AG2).status_code in (400, 403))

# ---------- given when the words speak of a file ----------
for words in ('PDF로 리뷰 작성 가능해? 내가 다운로드 받을 수 있게', '마크다운으로 저장해줘', '이 표를 csv로 저장해줘', '파일로 줘', '내보내기 해 줘', 'Save this as a markdown file', 'export it', '회의록 PDF로 만들어줘'):
    ASKED.clear(); over(ask('c1', [], words=words))
    ok(f'given for "{words}", and told it can make files', 'make_file' in names(ASKED[0]) and 'Never say that you cannot make or save files' in ASKED[0]['messages'][0]['content'], names(ASKED[0]))
for words in ('ResNet의 skip connection이 뭐야?', 'hello there'):
    ASKED.clear(); over(ask('c1', [], words=words))
    ok(f'not given for "{words}"', 'make_file' not in names(ASKED[0]) and 'make_file' not in ASKED[0]['messages'][0]['content'])

# ---------- wrong arguments: asked again, once ----------
ASKED.clear()
seq = iter([('', [make(name='r', format='docx', content='x')]), ('파일은 만들 수 없어요.', []), ('', [make(name='r', format='md', content='# 됐다')]), ('Saved.', [])])
SCRIPT['f'] = lambda m: next(seq)
plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': '파일로 저장해줘', 'id': 'qw'}], 'mode': 'all', 'web': 'off', 'keep': {'chat': 'c1', 'turn': {'id': 'aw', 'at': 9}}}).raise_for_status()
r = over(rid)
ok('a call with wrong arguments, then words: asked to call it again, once; the words given up with not shown', r['files'] and content(r['files'][0]['node']).decode() == '# 됐다'
   and '만들 수 없' not in r['text'] and any('failed only because of how it was called' in str(m.get('content')) for b in ASKED for m in b['messages'] if m['role'] == 'system'), r['text'])
ASKED.clear()
seq = iter([('', [make(name='r', format='docx', content='x')]), ('안 돼요.', []), ('그래도 안 돼요.', []), ('x', [])])
SCRIPT['f'] = lambda m: next(seq)
plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': '파일로 저장해줘', 'id': 'qv'}], 'mode': 'all', 'web': 'off', 'keep': {'chat': 'c1', 'turn': {'id': 'av', 'at': 9}}}).raise_for_status()
r = over(rid)
ok('... only once: then its words are the answer', '그래도 안 돼요' in r['text'] and sum('failed only because of how it was called' in str(m.get('content')) for m in LAST()['messages'] if m['role'] == 'system') == 1, r['text'])
ASKED.clear()
seq = iter([('', [('dbcat_save_file', {'filename': 'r.md', 'content': '# x'})]), ('지금은 저장할 수 없어요.', []), ('', [make(name='r', format='md', content='# 됐다 2')]), ('Saved.', [])])
SCRIPT['f'] = lambda m: next(seq)
plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': 'TAG_critical_review.md 파일로 저장해 줘', 'id': 'qu'}], 'mode': 'all', 'web': 'off', 'keep': {'chat': 'c1', 'turn': {'id': 'au', 'at': 9}}}).raise_for_status()
r = over(rid)
ok('a made-up tool name (dbcat_save_file, as gemma4:e4b called on the dev server): asked again once, and make_file then', r['files'] and content(r['files'][0]['node']).decode() == '# 됐다 2' and '저장할 수 없' not in r['text'], r['text'])

ASKED.clear()
seq = iter([('', [('files_write_text', {'filename': 'My files/r.md', 'content': '# x'})]), ('도구 인수에 문제가 생겼네요. 저장은 불가능해요.', []), ('', [('files_write_text', {'path': 'My files/r.md', 'text': '# x'})]), ('Saved.', [])])
SCRIPT['f'] = lambda m: next(seq)
plugin._recent.clear(); rid = 'run-' + secrets.token_hex(6)
A('POST', '/chat', json={'model': 'ollama/m', 'run': rid, 'messages': [{'role': 'user', 'content': 'r.md 파일로 저장해 줘', 'id': 'qa'}], 'mode': 'all', 'web': 'off', 'keep': {'chat': 'c1', 'turn': {'id': 'aa', 'at': 9}}}).raise_for_status()
r = over(rid)
ok("an app's write with the wrong arguments (content, filename for text, path): told what it takes, asked again once, then written", WROTE == [{'path': 'My files/r.md', 'text': '# x'}] and '불가능' not in r['text']
   and any("It takes: path, text" in str(m.get('content')) for m in LAST()['messages'] if m['role'] == 'tool'), (WROTE, r['text']))

# (task 57, 4 and hubcat's s1: given to the server's own model only for the newest words, a short yes after a request, never for a file's name;
# in an app's page only for a clear request on the question's own line)
ok('make_file given by the newest words', M.wanted(['이 표 csv로 만들어줘']) and M.wanted(['PDF로 만들어 줄래?', '응']) and not M.wanted(['이 표 csv로 만들어줘', '교수님께 보낼 답장 메일 좀 써 줘. 짧게.'])
   and not M.wanted(['2106.09685.pdf 이 논문 요약해 줘']) and not M.wanted([]))
ok('"저장" in "저장소" (a repository) and like compounds: no file asked for (the coordinator, after next-25-web)', not M.wanted(['LoRA 코드 저장소 찾아 줘']) and not M.asks('LoRA 코드 저장소 찾아 줘')
   and not M.wanted(['깃허브 저장소에 올라온 코드 알려줘']) and not M.wanted(['저장 공간 얼마나 남았어?']) and not M.wanted(['다운로드 링크 찾아 줘']) and not M.wanted(['내보내기 기능 있어?']) and not M.wanted(['find the download link'])
   and M.wanted(['마크다운으로 저장해 줘']) and M.asks('마크다운으로 저장해 줘') and M.wanted(['저장소 README를 PDF로 다운로드해 줘']) and M.wanted(['PDF로 내보내기 해줘']) and M.wanted(['저장해줘']))
# (next-44: a format word that's what's to be found, searched, downloaded, opened, read or checked is no file to make; a file is wanted only when
# asked to make, save, write, export or convert one: en and ko, both ways, in a plain chat and an app's page)
for w_ in ('이 논문 PDF 찾아줘', '이 논문 PDF 검색해줘', '이 논문 PDF 다운로드해줘', 'PDF 열어줘', '이 PDF 읽어줘', 'PDF 있는지 확인해줘', '이 파일 이름 바꿔줘',
           'find the PDF of this paper', 'search for the pdf', 'download the PDF', 'open the pdf', 'read this paper\'s PDF', 'verify the PDF link'):
    ok(f'no file asked for: {w_}', not M.asks(w_) and not M.wanted([w_]) and not M.wanted([w_], True))
for w_ in ('이 내용 PDF로 만들어줘', '마크다운으로 저장해줘', '이 표 csv로 내보내 줘', 'md로 변환해줘', '보고서를 파일로 써줘', '이 논문 PDF 찾아서 요약을 md로 저장해줘',
           'make a PDF of this', 'save it as markdown', 'export the table as csv', 'convert this to a txt file', 'write it up as a file'):
    ok(f'a file asked for: {w_}', M.asks(w_) and M.wanted([w_]) and M.wanted([w_], True))
ok('a file there is no file to make', not M.wanted(['이 PDF에서 중요한 문장에 하이라이트 해 줘']) and not M.wanted(['highlight the key sentences in this pdf']) and not M.wanted(['이 파일에서 결론 찾아 줘']) and M.wanted(['같은 문단을 PDF로도']) and M.wanted(['Save it as a PDF']))
ok("... in an app's page, a clear request on the question's line only", not M.wanted(['Open in pdfcat: 1706.03762.pdf, page 14\n이 페이지 표를 설명해 줘'], True)
   and not M.wanted(['PDF text of page 3\n세 줄로 요약해 줘'], True) and M.wanted(['Open: a.pdf\n이 요약 PDF로 저장해 줘'], True))
# (the pdfcat panel's words before the question (ask.py's blocks): "The PDF open in pdfcat", "its file id": the whole read as a request for a pdf;
# so plugin.py gives makefile the person's question alone (ask.py's third value of `asking`))
PANEL_HEAD = ('How to read the PDF:\n\n> The PDF open in pdfcat is "a.pdf" (24 pages); on the pdfcat bookshelf its file id is n1.\n'
              "> Its text isn't given here. Read what the question needs through pdfcat's tools with that file id: outline, search, and read_page.\n\n")
ok("... the panel's head (a PDF to read) is no request (next-44: a word for making one is wanted), and the question alone is read",
   not M.asks(PANEL_HEAD + '이 논문 실험 부분 전부 정리해줘') and not M.asks('이 논문 실험 부분 전부 정리해줘')
   and M.format_of(PANEL_HEAD + '이 표를 csv 파일로 만들어 줘') == 'pdf' and M.format_of('이 표를 csv 파일로 만들어 줘') == 'csv')
ok('... and told not to ask for its name or folder', 'its name or its folder' in M.TOLD)

# ---------- task 57 (next-25-file-ui): the sims' reruns s1-s5 ----------
# (s3 N3: a "final version" saved by content that ran the first draft and the final one together: the final one alone)
DRAFT = 'Various approaches have been proposed to adapt large language models efficiently. LoRA (Hu et al., 2021) adds low-rank updates; prefix-tuning optimizes continuous prompts.'
FINAL = 'Parameter-efficient fine-tuning (PEFT) has emerged as a crucial area, yet current methods have limits. While LoRA adds low-rank updates, prefix-tuning optimizes prompts instead; unlike LoRA, it leaves the weights alone.'
hist = [{'role': 'user', 'content': 'related work 문단 써 줘', 'id': 'h1'}, {'role': 'assistant', 'content': DRAFT, 'id': 'h2'},
        {'role': 'user', 'content': '더 비판적으로, 대비 문장 넣어서', 'id': 'h3'}, {'role': 'assistant', 'content': FINAL, 'id': 'h4'},
        {'role': 'user', 'content': '가장 오래된 논문은?', 'id': 'h5'}, {'role': 'assistant', 'content': '가장 오래된 논문은 Hu et al., 2021입니다.', 'id': 'h6'}]
rid = ask('c1', [make(name='Related_Work', format='md', content=DRAFT + '\n\n' + FINAL)], words='아까 쓴 related work 문단(최종본)을 마크다운 파일로 저장해 줘.', before=hist)
k = card(rid)
ok('s3 N3: the draft and the final one run together: the card shows the final one alone', k and FINAL[:60] in k['what'] and DRAFT[:40] not in k['what'], k and k['what'][:400])
says(rid, 'once'); r = over(rid)
ok('... and the file is the final one alone', r['files'] and content(r['files'][0]['node']).decode() == FINAL, r['files'] and content(r['files'][0]['node']).decode()[:300])
ok('s2 F / s3 N6: the card says, before it is approved, that it can be undone (also.step)', (k.get('also') or {}).get('step') is True, k)

# (s2 A: from=last_answer on an answer that printed the call as words (and again in a code block): the content it meant, once; never the call)
REVIEW2 = '# LoRA 리뷰\n\n## 강점\n- 파라미터가 적다\n\n## 약점\n- 랭크 선택이 경험적이다'
printed = f'리뷰를 PDF로 만들게요.\n\n[make_file(name="LoRA_Review", format="pdf", content="{REVIEW2}")]\n\n```\nmake_file(name="LoRA_Review", format="pdf", content="{REVIEW2}")\n```'
before = [{'role': 'user', 'content': 'PDF로 리뷰 작성 가능해?', 'id': 'p1'}, {'role': 'assistant', 'content': printed, 'id': 'p2'}]
rid = ask('c1', [make(name='LoRA_Review', format='md', **{'from': 'last_answer'})], words='마크다운으로 저장해줘', before=before); says(rid, 'once'); r = over(rid)
got = content(r['files'][0]['node']).decode() if r['files'] else ''
ok('s2 A: from=last_answer on an answer that printed make_file(...) as text: its content once, no call in it', got.strip() == REVIEW2 and 'make_file' not in got, got[:400])
ok('... read as leaked.py reads a printed call: quotes inside unescaped and a bracket in them, the words after it kept (task 57, the merge of next-25-calls and next-25-file-ui)',
   M._printed('저장할게요.\n\n[make_file(name="R", format="md", content="귀 논문 "LoRA (v2"을 읽었다.")\n\n저장했습니다.') == ('저장할게요.\n\n저장했습니다.', '귀 논문 "LoRA (v2"을 읽었다.'),
   M._printed('저장할게요.\n\n[make_file(name="R", format="md", content="귀 논문 "LoRA (v2"을 읽었다.")\n\n저장했습니다.'))
ok('... prose() by itself: the words around a printed call kept, a paragraph written twice in a row kept once',
   M.prose('앞 문장.\n\n[make_file(name="x", format="md", content="짧다")]\n\n뒤 문장은 충분히 길어서 내용이 이쪽이다. ' * 1) == '앞 문장.\n\n뒤 문장은 충분히 길어서 내용이 이쪽이다.' and M.prose('같은 문단.\n\n같은 문단.\n\n다른 문단.') == '같은 문단.\n\n다른 문단.', M.prose('같은 문단.\n\n같은 문단.'))

# (s2 F: the content given as one ```markdown block: the fence is no part of the file, nor of its card)
rid = ask('c1', [make(name='fenced', format='md', content='```markdown\n# 제목\n\n본문\n```')], words='md로 저장해줘')
k = card(rid); says(rid, 'once'); r = over(rid)
ok('s2 F: a ```markdown fence taken off the file and its card', '```' not in k['what'] and r['files'] and content(r['files'][0]['node']).decode() == '# 제목\n\n본문', k['what'])

# (s1 7: the card shows all of the text, to be read before it's approved)
long_text = '# 긴 글\n\n' + '\n\n'.join(f'문단 {i}: ' + '내용 ' * 40 for i in range(12))
rid = ask('c1', [make(name='long', format='md', content=long_text)], words='md로 저장해줘')
k = card(rid); says(rid, 'no'); over(rid)
ok('s1 7: a long file\'s card holds all of it (no "… (709 more characters)")', long_text[-200:] in k['what'] and 'more characters' not in k['what'], k['what'][-200:])

# (s1 8: a folder only where the person named one)
rid = ask('c1', [make(name='sum', format='md', content='# 요약', folder='Summary')], words='요약 md로 저장해줘'); says(rid, 'once'); r = over(rid)
ok('s1 8: a folder the model made up is left out: the file in Files', r['files'] and [p['name'] for p in core.store.path(core.store.node(r['files'][0]['node']))][1] == 'Files', r['files'])
rid = ask('c1', [make(name='sum2', format='md', content='# 요약 둘', folder='Reviews')], words='Reviews 폴더에 md로 저장해줘'); says(rid, 'once'); r = over(rid)
ok('... and kept where the person named it', r['files'] and [p['name'] for p in core.store.path(core.store.node(r['files'][0]['node']))][1:3] == ['Reviews', 'Files'], r['files'])

# (s5 N3: from= on an answer with web sources carries their links)
before = [{'role': 'user', 'content': '최신 소식 찾아줘', 'id': 's1'}, {'role': 'assistant', 'content': '# 요약\n\n새 모델이 나왔다.', 'id': 's2',
          'sources': [{'n': 1, 'title': 'Example news', 'url': 'https://example.com/news/1'}, {'n': 2, 'title': 'Bad', 'url': 'javascript:alert(1)'}]}]
rid = ask('c1', [make(name='news', format='md', **{'from': 'last_answer'})], words='이거 md로 저장해줘', before=before); says(rid, 'once'); r = over(rid)
got = content(r['files'][0]['node']).decode() if r['files'] else ''
ok('s5 N3: from= on an answer with sources: their links listed at its end (only http(s) ones)', '## 출처' in got and '[Example news](https://example.com/news/1)' in got and 'javascript' not in got, got)
ok('... and the tool tells the model to write in the person\'s language', 'Write the file in' in [t_ for t_ in LAST()['tools'] if t_['function']['name'] == 'make_file'][0]['function']['description'])

# (s3 N2: undone after it was downloaded and opened, the chats settled, and another app given all of My files: undone, the file in the trash)
rid = ask('c1', [make(name='Undo_me', format='md', content='# 되돌릴 글\n\n본문.')], words='md로 저장해줘'); says(rid, 'once'); r = over(rid)
f, step = r['files'][0], r['steps'][0]
for o in ({'download': True}, {}):
    u = c.post(f"/api/askcat/store/{f['node']}/url", json=o); c.get(u.json()['path'] + ('?download=1' if o else '')).raise_for_status()
made.settle(core, uid)
root = core.store.path(core.store.node(f['node']))[-1]['id']
db.run("insert into store_grants (node, app, mode, picked, at) values (?, 'files', 'read', 1, ?)", root, time.time())
ok('s3 N2: downloaded, opened, settled, another app given My files: still askcat\'s as made', made.still_made(core, uid, f['node'], step and None) is None, made.still_made(core, uid, f['node'], None))
u = A('POST', f"/steps/askcat/{step['id']}/undo", json={'chat': 'c1'})
ok('... so its Undo puts it in the trash (1 done, 0 left)', u.status_code == 200 and u.json()['done'] == 1 and not u.json()['skipped'] and core.store.in_trash(core.store.node(f['node'])), u.text)
def states(*ids):
    return A('POST', '/steps/states', json={'chat': 'c1', 'steps': [{'app': 'askcat', 'id': i} for i in ids]})
st = states(step['id'])
ok('s2 F: the step\'s state asked for after a reload: undone', st.status_code == 200 and st.json() == {'states': {step['id']: 'undone'}}, st.text)
ok('... and the page told the file is in the trash (its chip shows it)', f['node'] in A('POST', '/files/settle').json().get('trashed', []))
A('POST', f"/steps/askcat/{step['id']}/redo", json={'chat': 'c1'})
ok('... done again: not in the trash, the state done', states(step['id']).json() == {'states': {step['id']: 'done'}} and f['node'] not in A('POST', '/files/settle').json().get('trashed', []))
db.run("delete from store_grants where node = ? and app = 'files'", root)
ok('... a step not of this account\'s answers: left out', states('s0000000000000000000a').json() == {'states': {}})

# (s2 B, s1 6: the PDF writer: a LaTeX command between dollars before a number, bold after a quote before a particle, a list after a heading, \sqrt in \frac)
pdf_md = "# 요약\n\n- **BERT**: 양방향 인코더\n- 둘째\n\n약 $\\sim$100B 파라미터와 **'가상 도구'**을 쓴다. 가격 $137.59에서 $138.49.\n\n$\\text{softmax}(\\frac{QK^T}{\\sqrt{d_k}})V$\n"
html = M._html(pdf_md)
ok('s2 B: "$\\sim$100B" a formula; "**\'…\'**을" bold; prices left as they are', '<i>~</i>100B' in html and "<b>'가상 도구'</b>을" in html and '$137.59에서 $138.49' in html, html)
ok('s1 6: \\frac with \\sqrt in it: a/b with √', '√d<sub>k</sub>' in html and 'frac' not in html, html)
import subprocess, shutil
pdf_path = DATA / 'check.pdf'; pdf_path.write_bytes(M.pdf(pdf_md))
words_ = pypdfium2.PdfDocument(pdf_path.read_bytes())[0].get_textpage().get_text_range()
ok('s1 6: a list right after a heading: its first line drawn (with its bullet), its bold word too', 'BERT' in words_ and words_.count('•') == 2 and 'softmax' in words_ and 'frac' not in words_, words_)
if shutil.which('pdftotext'):
    ok('... and no text drawn without a font ("No font in show")', 'No font' not in subprocess.run(['pdftotext', str(pdf_path), '-'], capture_output=True, text=True).stderr)

# ---------- emoji in a PDF: in colour, in CSW Emoji (Noto Color Emoji's, task 57 next-27), each sequence one glyph; words only for what no font has ----------
from askcat_server import glyphs as G
import contextlib, io
E_ = G._emoji().seqs
def drawn(s):  # (the one character CSW Emoji draws this emoji with)
    return E_[tuple(ord(c) for c in s if c != '\ufe0f')]
def pua(t): return [c for c in t if 0xF0000 <= ord(c) <= 0xFFFFD]
ok('the emoji font and its sequences are there: every emoji of Unicode 18 (emoji-test.txt), 3,900 and more', len(E_) > 3900, len(E_))
ok('an emoji: drawn in the emoji font, not written as its name', G.shown('📚 Reading list') == drawn('📚') + ' Reading list' and '[books]' not in G.shown('📚 Reading list'), G.shown('📚 Reading list'))
for what_, s_ in (('a ZWJ family', '👨‍👩‍👧‍👦'), ('a skin tone', '👍🏽'), ('a ZWJ sequence with a skin tone', '🧑🏽‍💻'), ('a couple with two tones and VS16 inside', '🧑🏻‍❤️‍💋‍🧑🏿'),
                  ('a flag', '🇰🇷'), ('a subdivision flag (tags)', '🏴󠁧󠁢󠁳󠁣󠁴󠁿'), ('the rainbow flag (VS16, ZWJ)', '🏳️‍🌈'), ('a keycap', '1️⃣'), ('a keycap without VS16', '1⃣'), ('#️⃣', '#️⃣')):
    got_ = G.shown(f'a {s_} b')
    ok(f'{what_}: one glyph of its own', got_ == f'a {drawn(s_)} b' and len(pua(got_)) == 1, [hex(ord(c)) for c in got_])
ok('VS16 asks for colour; VS15, or nothing, keeps a text letter the text fonts have (© ↔)', G.shown('© ©️ ↔ ↔︎ ↔️') == f'© {drawn("©")} ↔ ↔ {drawn("↔")}', [hex(ord(c)) for c in G.shown('© ©️ ↔ ↔︎ ↔️')])
ok('... one the text fonts lack (❤), in colour either way, VS15 too', G.shown('❤ ❤️ ❤︎') == f'{drawn("❤")} {drawn("❤")} {drawn("❤")}' and b'CSWEmoji' in M.pdf('❤︎ only'))
ok('plain digits, # and *: text', G.shown('1 2 # * 10') == '1 2 # * 10')
ok('a ZWJ sequence the font hasn\'t (🤖‍🦲): its parts, the joiner gone', G.shown('🤖‍🦲') == drawn('🤖') + drawn('🦲'))
ok('Korean and Latin letters as they are', G.shown('잔차 학습 ResNet café → x') == '잔차 학습 ResNet café → x')
ok('a letter no font has: still its name', G.shown('ᚠ 𓀀') == '[runic letter fehu feoh fe f] [egyptian hieroglyph a001]', G.shown('ᚠ 𓀀'))
said_ = {}
got_ = G.shown('👍🏽 📚 🇰🇷 📚', said_, room=2)
ok('more different emoji than room for: the rest as words', got_ == f'{drawn("👍🏽")} {drawn("📚")} [regional indicator symbol letter k, regional indicator symbol letter r] {drawn("📚")}'
   and said_ == {drawn('👍🏽'): '👍🏽', drawn('📚'): '📚'}, (got_, said_))

EMO = '# 📚 읽을 거리 Reading list\n\n가족 👨‍👩‍👧‍👦, 피부색 👍🏽, 국기 🇰🇷, 키캡 1️⃣, 하트 ❤️ — done ✅\n\n| 항목 | 상태 |\n|---|---|\n| 모델 🤖 | 완료 ✅ |\n\n없는 글자 ᚠ\n'
epdf = M.pdf(EMO, '📚 리뷰')
etext = pypdfium2.PdfDocument(epdf)[0].get_textpage().get_text_range()
ok('a PDF with emoji: CSW Emoji embedded as a colour (Type 3) font', b'CSWEmoji' in epdf and b'/Type3' in epdf)
ok('... its text copies as what was written (the family, the tone, the flag, the keycap), not the characters drawn', all(x in etext for x in ('📚', '👨‍👩‍👧‍👦', '👍🏽', '🇰🇷', '1️⃣', '✅', '🤖', '읽을 거리'))
   and not pua(etext) and '[books]' not in etext and '[runic letter fehu feoh fe f]' in etext, etext)
ok('... its title as given', pypdfium2.PdfDocument(epdf).get_metadata_dict().get('Title') == '📚 리뷰')
ok('a PDF without emoji: no emoji font in it', b'CSWEmoji' not in M.pdf('# 제목\n\n본문 text'))
many_ = ' '.join(''.join(map(chr, k)) for k in [k for k in E_ if len(k) == 1][:300])
out_ = io.StringIO()
with contextlib.redirect_stdout(out_):
    mpdf = M.pdf(many_)
mtext = ''.join(p.get_textpage().get_text_range() for p in pypdfium2.PdfDocument(mpdf))
ok(f'300 different emoji: a PDF all the same (fpdf2\'s Type 3 font holds 255), {M.EMOJI_ROOM} in colour, the rest as words', mpdf.startswith(b'%PDF') and 'plain text' not in out_.getvalue()
   and len(G.shown(many_, said_ := {}, room=M.EMOJI_ROOM) and said_) == M.EMOJI_ROOM and '[' in mtext and b'CSWEmoji' in mpdf, (out_.getvalue(), mtext.count('[')))
G._emoji.cache_clear(); font_, G.EMOJI_FONT = G.EMOJI_FONT, 'no-such-font.ttf'
with contextlib.redirect_stdout(io.StringIO()):
    ok('no emoji font: emoji written as their names, as before', G.shown('📚 Reading list 👍🏽') == '[books] Reading list [thumbs up sign]' and M.pdf('📚 x').startswith(b'%PDF'), G.shown('📚 Reading list 👍🏽'))
G.EMOJI_FONT = font_; G._emoji.cache_clear()

# (check-1229: a long chat's PDF all plain text, its #, ** and --- shown: a table's cell of more than one run of text, as "**Day 1** (Mon)",
# raised NotImplementedError in fpdf2 ("Unsupported nested HTML tags inside <td>"). That cell alone as its words; the rest as it was)
import pypdfium2.raw as PR
TBL = ('# Plan\n\nA **bold** word.\n\n| Day | What |\n| :---: | :--- |\n| **Day 1** (Mon) | $x^2$ grows, see [notes](https://example.com) |\n'
       '| **Day 2** | `read` it ~~not~~ |\n\n## After\n\nMore **bold** here.\n')
html_ = M._html(TBL)
ok('check-1229: a cell of several runs: as one run of its words (fpdf2 takes one); a cell of one run, and the rest, as they were',
   '<td>Day 1 (Mon)</td>' in html_ and '<td>x^2 grows, see notes</td>' in html_ and '<td><b>Day 2</b></td>' in html_ and '<thead>' in html_
   and '<h1>Plan</h1>' in html_ and '<b>bold</b>' in html_, html_)
out_ = io.StringIO()
with contextlib.redirect_stdout(out_):
    tpdf = M.pdf(TBL)
tp_ = pypdfium2.PdfDocument(tpdf)[0].get_textpage()
tt_ = tp_.get_text_range()
def face(s): i = tt_.index(s); return PR.FPDFText_GetFontSize(tp_, i), PR.FPDFText_GetFontWeight(tp_, i) >= 700
ok('... so the PDF is not written as plain text', 'plain text' not in out_.getvalue() and '#' not in tt_ and '**' not in tt_ and '|' not in tt_, (out_.getvalue(), tt_))
ok('... its headings and bold elsewhere kept (Plan at 20pt bold, "bold" bold, "word" not; Day 2 bold)', face('Plan') == (20.0, True) and face('After')[1]
   and face('bold')[1] and not face('word')[1] and face('Day 2')[1], [face(x) for x in ('Plan', 'After', 'bold', 'word', 'Day 2')])
ok('... and the cell that was the trouble readable', all(x in tt_ for x in ('Day 1 (Mon)', 'x^2 grows, see notes', 'read it not')), tt_)

# (... and once it was laid out, a bold paragraph at the top of a page (after a ---) left the line after it undrawn: its font was written
# inside the bold's q … Q and fpdf2 thought it still set after the Q ("No font in show"))
if shutil.which('pdftotext'):
    lost_ = []
    for n_ in range(26, 42):  # (one of these puts "**나**" at a page's top)
        md_ = '# Long\n\n' + '\n\n'.join(f'Line {i} 줄.' for i in range(n_)) + '\n\n---\n\n**나**\n\nbottleneck block 구조.\n'
        pdf_path.write_bytes(M.pdf(md_))
        r_ = subprocess.run(['pdftotext', str(pdf_path), '-'], capture_output=True, text=True)
        if 'No font' in r_.stderr or 'bottleneck block' not in r_.stdout:
            lost_.append(n_)
    ok('a bold paragraph at the top of a page: the text after it drawn (no "No font in show")', not lost_, lost_)

print(f'test_make_file: {N[0]} checks passed')
