"""What a model is told of the apps' tools turned on in a chat (apptools.py, task 40): one line each in the words before the chat, a
note once when the chat's set changes between two questions, and how many a list result holds. No server: the functions alone.
Run: uv run python tests/test_app_tools_told.py"""
import _folder  # (first)
import sqlite3
from askcat_server import apptools as A
from askcat_server.tools import Tool


async def _none(v, a, once): return ''

on = [Tool('dbcat_list', "List what's in a folder of the person's files.", {}, _none, 'read'),
      Tool('bibcat_find', 'Find references in the bibcat library.', {'words': {'type': 'string'}}, _none, 'read'),
      Tool('bibcat_add', 'Add references.', {}, _none, 'change'),
      Tool('dbcat_trash', 'Move a file to the trash.', {}, _none, 'lasting')]

# ---------- the list in the words before the chat: one line each, by name, its kind; no arguments ----------
t = A.told(on)
assert A.told([]) == ''
lines = t.splitlines()
assert lines[0] == "Tools from the person's apps you can use in this chat:" and lines[1:5] == [
    '- bibcat_add: Add references. (change)', '- bibcat_find: Find references in the bibcat library. (read)',
    "- dbcat_list: List what's in a folder of the person's files. (read)", "- dbcat_trash: Move a file to the trash. (change, can't be undone)"], lines
assert 'Asked which tools you have' in t and 'answer from this list' in t and 'words' not in t and 'the languages you know' in A.told(on, asked='다 나열해봐') and 'answer from this list' not in A.told(on, asked='다 나열해봐')
assert '"[askcat: N items in this result]"' in t and '16' not in t and 'give counts from that line' in t and 'never ask the person' not in t and "say the result doesn't say" in t

# ---------- picked for the question (task 47: the server's own models; no switch, no Read only / All) ----------
t2 = A.told(on[:2], ['dbcat', 'bibcat', 'tabcat'], picked=True)
assert t2.startswith("Tools from the person's apps, chosen for this question from those of all their apps here (bibcat, dbcat, tabcat): ") and '- bibcat_find:' in t2, t2
assert 'given with the questions that need them' in t2 and 'Read only' not in t2
t0 = A.told([], ['bibcat'], picked=True)
assert '(None now: this question looks like it is about none of them. Answer it directly' in t0 and "don't bring up the apps" in t0 and A.told([], ['bibcat']) == ''
assert 'look with these tools first' not in t0 and 'N items' not in t0 and 'Asked which tools you have' in t0, t0  # (none given: nothing more of the apps)
assert 'look with these tools first' in t and 'look with these tools first' in t2
assert A.CALM in t2 and A.CALM not in t  # (picked for a small model: most questions need none of them)
lf = A.look_first(['bibcat', 'pdfcat'])
assert 'keeps in bibcat or pdfcat. If so, look with its tools first' in lf and "If it isn't (a general question" in lf and "don't bring up bibcat or pdfcat" in lf, lf
for gone in ('levels_of', 'level', 'split_levels', 'refused_read_only', 'LEVELS', 'chat_tools'):
    assert not hasattr(A, gone), gone
assert A.app_of(Tool('dbcat_trash', 'x', {}, _none, 'lasting')) == 'dbcat'
# (another app's tools given now, when none of it were: said; a tool of an app given before: not; gone for good: said; only not given: not)
assert A.change_note(['bibcat_find', 'dbcat_list'], ['bibcat_add', 'bibcat_find', 'dbcat_list']) == ''
assert A.change_note(['bibcat_find', 'dbcat_list'], ['bibcat_find'], ['bibcat_find', 'dbcat_list']) == ''
n = A.change_note(['bibcat_find'], ['dbcat_list', 'dbcat_read_file'], ['bibcat_find', 'dbcat_list', 'dbcat_read_file'])
assert 'tools of dbcat (dbcat_list, dbcat_read_file)' in n and 'off now' not in n and 'not for more about what this chat already holds' in n, n
n = A.change_note(['bibcat_find', 'dbcat_list'], ['bibcat_find'], ['bibcat_find'])
assert 'off now and can\'t be used in this chat: dbcat_list' in n and 'tools of' not in n, n  # (dbcat turned off, or kept from the account)

# ---------- pictures in a result (corecat 1.10's Picture): a line in its text; to a model that sees, after the results ----------
PIC = {'type': 'image/png', 'label': 'Page 3 of a.pdf', 'size': 4, 'data': 'iVBO'}
assert A.for_model({'text': 'One page.', 'files': [], 'pictures': [PIC]}) == 'One page.\n\n[Picture: Page 3 of a.pdf (image/png)]'
assert A.for_model({'text': None, 'files': [], 'pictures': [{**PIC, 'label': ''}]}) == '[Picture: no label (image/png)]'
x = A.said('t', [PIC]); assert x == 't' and isinstance(x, str) and x.pictures == (PIC,) and A.said('u').pictures == ()
sh = A.Shown(True)
notes, m = sh.after([('c1', 'pdfcat_render_page', (PIC,)), ('c2', 'dbcat_list', ())])
assert not notes and m['role'] == 'user' and m['content'][0]['text'].startswith('[From askcat, not from the person') and m['content'][1:] == [
    {'type': 'text', 'text': 'Picture from pdfcat_render_page: Page 3 of a.pdf'}, {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,iVBO'}}], m
assert sh.after([('c3', 'dbcat_list', ())]) == ({}, None)
notes, m = A.Shown(False).after([('c1', 'pdfcat_render_page', (PIC, PIC))])
assert m is None and notes['c1'].count("this model can't see pictures, so it wasn't shown") == 2 and 'Page 3 of a.pdf' in notes['c1'], notes
sh = A.Shown(True); sh.after([('c', 'p', (PIC,) * 4)]); sh.after([('c', 'p', (PIC,) * 4)]); notes, m = sh.after([('c9', 'p', (PIC,))])
assert m is None and 'not shown, as 8 pictures' in notes['c9'] and sh.given == 8
assert A.for_outside({'text': 'x', 'files': [], 'pictures': [PIC]}) == {'content': 'x', 'pictures': [PIC]}


# ---------- how many came back ----------
assert A.counted([1, 2]) == '2 items in this result' and A.counted([]) == 'no items in this result' and A.counted([{}]) == '1 item in this result'
assert A.counted({'references': list(range(16))}) == '16 items in this result'
assert A.counted({'references': list(range(30)), 'more': '12 more: add words to narrow it'}) == '30 items in this result shown here; 12 more: add words to narrow it'
assert A.counted({'path': 'My files', 'id': 'x', 'items': [1, 2, 3], 'more': '5 more not shown'}) == '3 items in this result shown here; 5 more not shown'
assert A.counted({'a': [1], 'b': [2]}) == '' and A.counted({'written': 'x'}) == '' and A.counted(None) == '' and A.counted('text') == ''
assert A.for_model({'text': '{"references":[1,2]}', 'data': {'references': [1, 2]}, 'files': []}) == '{"references":[1,2]}\n\n[askcat: 2 items in this result. ' + A.IDS_NOTE + ']'
assert A.for_model({'text': 'B2 = 42', 'files': []}) == 'B2 = 42'

# ---------- a change between two questions: told once ----------
assert A.change_note(None, ['dbcat_list']) == '' and A.change_note(['a'], ['a']) == ''
n = A.change_note(['bibcat_find'], ['bibcat_find', 'dbcat_list', 'dbcat_read_file'])
assert n.startswith('[askcat, not the person') and 'tools of dbcat (dbcat_list, dbcat_read_file)' in n and "where earlier answers said you couldn't, that is out of date" in n and 'off now' not in n and 'Never quote' in n, n
n = A.change_note(['bibcat_find', 'dbcat_list'], ['bibcat_find'])
assert 'off now and can\'t be used in this chat: dbcat_list' in n and 'tools of' not in n, n
ms = [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'q1'}, {'role': 'assistant', 'content': 'a'}, {'role': 'user', 'content': 'q2'}]
got = A.noted(ms, '[note]')
assert got[3]['content'] == 'q2\n\n[note]' and got[1]['content'] == 'q1' and ms[3]['content'] == 'q2' and A.noted(ms, '') is ms
got = A.noted([{'role': 'user', 'content': [{'type': 'text', 'text': 'q'}]}], '[note]')
assert got[0]['content'][-1] == {'type': 'text', 'text': '[note]'}


class Db:  # (corecat's db, as far as these use it)
    def __init__(self):
        self.c = sqlite3.connect(':memory:'); self.c.row_factory = sqlite3.Row
        self.c.execute('create table users (id integer primary key)'); self.c.execute('insert into users values (1)'); self.c.executescript(A.CHAT_TOOLS)
    def one(self, q, *a): return self.c.execute(q, a).fetchone()
    def q(self, q, *a): return self.c.execute(q, a).fetchall()
    def run(self, q, *a): self.c.execute(q, a)


db = Db()
# a kept chat: in the database; a temporary one: in memory, by its first question; with the apps the chat used (task 47)
assert A.tools_before(db, 1, 'c1', None) == (None, [])
A.keep_tools(db, 1, 'c1', None, ['bibcat_find'])
assert A.tools_before(db, 1, 'c1', None) == (['bibcat_find'], []) and A.tools_before(db, 1, 'c2', None) == (None, [])
A.keep_tools(db, 1, 'c1', None, ['dbcat_list', 'bibcat_find'], {'dbcat'})
assert A.tools_before(db, 1, 'c1', None) == (['bibcat_find', 'dbcat_list'], ['dbcat'])
db.run("insert into askcat_chat_tools (user_id, chat, tools) values (1, 'old', '[\"tabcat_search\"]')")  # (as kept before task 47: a list)
assert A.tools_before(db, 1, 'old', None) == (['tabcat_search'], [])
assert A.temp_key([{'role': 'user', 'id': 'q-1', 'content': 'x'}, {'role': 'user', 'id': 'q-2'}]) == 'q-1' and A.temp_key([{'role': 'user', 'at': 5}]) == '5' and A.temp_key([{'role': 'user'}]) is None
assert A.tools_before(db, 1, None, 'q-1') == (None, [])
A.keep_tools(db, 1, None, 'q-1', [], ['bibcat'])
assert A.tools_before(db, 1, None, 'q-1') == ([], ['bibcat']) and A.tools_before(db, 2, None, 'q-1') == (None, [])
A.forget_temp(1); assert A.tools_before(db, 1, None, 'q-1') == (None, [])
# (the sequence a chat goes through: nothing given, dbcat's, the same again: one note only)
seen = []
for now in ([], ['dbcat_list'], ['dbcat_list']):
    seen.append(A.change_note(A.tools_before(db, 1, 'c3', None)[0], now)); A.keep_tools(db, 1, 'c3', None, now)
assert seen[0] == '' and 'tools of dbcat (dbcat_list)' in seen[1] and seen[2] == '', seen
# the rows of chats gone
A.tidy(db, lambda d, uid, sure=False: {'c1': {}})
assert A.tools_before(db, 1, 'c1', None)[0] and A.tools_before(db, 1, 'c3', None) == (None, [])
# pages of a PDF lent with a question (an AskBox's {kind: 'file', pages}): the block says which were given, of how many, and that the asking
# app's own tools read the others; all of it given: said as before
import io, types
import pypdfium2 as pdfium
from simple_pdf import pdf
from askcat_server import ask as ask_
book = pdfium.PdfDocument.new()
for w in ('one', 'two', 'three'):
    book.import_pages(pdfium.PdfDocument(pdf(w)))
buf = io.BytesIO(); book.save(buf); BOOK = buf.getvalue()
lent = types.SimpleNamespace(open=lambda node: io.BytesIO(BOOK))
ctx = lambda part: ask_.Asks._context(types.SimpleNamespace(pictures={}, _place=lambda user, node: ''), {'id': 1}, 'pdfcat', [part], lent)[1][0]
part = {'kind': 'file', 'node': 'n', 'name': 'report.pdf', 'type': 'application/pdf', 'size': len(BOOK)}
got = ctx({**part, 'pages': [1]}); assert got.startswith("Page 1 of 3 of report.pdf; use pdfcat's tools for the others:\n```\n[Page 1]\none") and 'two' not in got, got
got = ctx({**part, 'pages': [3, 1, 9], 'label': 'The report'}); assert got.startswith("The report (Pages 3, 1 of 3 of report.pdf; use pdfcat's tools for the others):"), got
got = ctx({**part, 'pages': [1, 2, 3]}); assert got.startswith('report.pdf:\n```\n[Page 1]') and 'tools' not in got.split('\n')[0], got
# (task 57, s6: "read_page returned 29 characters": pdfcat's read_page gives only "name, page N of M." and the PDF as a File; askcat reads the
# File's pages and gives their text after it. The 29 were the summary as the page shows the call, not what the model was given)
got = A.read_file(lambda: pdf('LoRA freezes the pretrained weights'), '2106.09685.pdf', 'application/pdf', 900, [1])
told = A.for_model({'text': '2106.09685.pdf, page 1 of 1.', 'files': [got]})
assert got['given'] == [1] and 'LoRA freezes the pretrained weights' in told and told.index('[Page 1]') > told.index('page 1 of 1.'), told
got = A.read_file(lambda: pdf('x'), 'a.pdf', 'application/pdf', 900, [5]); assert got['given'] == [] and got['of'] == 1 and 'it has 1 pages' in got['text'], got

# ---------- an empty result: one note to try once more with other words, once a tool an answer (next-40-context) ----------
import asyncio
assert A.empty_result([]) and A.empty_result({}) and A.empty_result({'references': []}) and A.empty_result({'references': [], 'total': 0, 'query': 'resnet'})
assert not A.empty_result({'references': [1]}) and not A.empty_result({'folder': {'id': 'x'}, 'items': []}) and not A.empty_result({'written': 'x'}) and not A.empty_result(None) and not A.empty_result('')
SPEC = lambda name: {'app': 'bibcat', 'name': name, 'full': f'bibcat_{name}', 'description': 'x', 'params': {}, 'optional': (), 'kind': 'read', 'touches': {}, 'label': {}}
GOT, seen_calls = {'find': {'references': []}, 'outline': {'references': [{'id': 'r1', 'title': 'Deep Residual Learning for Image Recognition'}]}}, []
async def fake_call(core, user, s, a, lang, view=None, answer=None):
    data = GOT[s['name']] if not (s['name'] == 'find' and a.get('words') == 'Deep Residual') else {'references': [{'id': 'r1'}]}
    return {'text': __import__('json').dumps(data), 'data': data, 'files': []}
_call0, A.call = A.call, fake_call
tools_ = A.as_tools(None, {'id': 1}, [SPEC('find'), SPEC('outline')], 'en', called=lambda *x, **k: seen_calls.append((x, k)), every_=[SPEC('find'), SPEC('outline')])
find_ = next(t for t in tools_ if t.name == 'bibcat_find')
run_ = lambda t, a: asyncio.run(t.run(None, a, False))
r1, r2 = run_(find_, {'words': 'resnet'}), run_(find_, {'words': 'resnet 2015'})
assert r1.count('[askcat') == 1 and "no items in this result. Nothing matched: before you say it isn't there, search once more with other words (words of its title, an author, a year; one at a time) or list everything with bibcat_outline" in r1 and 'Never ask the person for ids' in r1 and 'Search again with one name' not in r1, r1  # (one note, not two)
assert 'Nothing matched' not in r2 and 'no items in this result. Search again with one name or word at a time' in r2 and r2.count('[askcat') == 1, r2  # (once a tool an answer; the count line as before)
GOT['find'] = {}
r3 = run_(A.as_tools(None, {'id': 1}, [SPEC('find')], 'en')[0], {'words': 'x'})
assert "nothing matched. Before you say it isn't there, try once more with other words" in r3 and r3.count('[askcat') == 1, r3  # (no count line: the note alone)
GOT['find'] = {'references': []}
assert 'once more' not in run_(find_, {'words': 'Deep Residual'}) and 'once more' not in run_(next(t for t in tools_ if t.name == 'bibcat_outline'), {})
done_ = [(x, k) for x, k in seen_calls if x[3] is True]
assert done_[0][1]['args'] == {'words': 'resnet'} and done_[0][0][4] == 0, seen_calls[:2]  # (the call's arguments to the record (args_shape), its text no further)
find2 = A.as_tools(None, {'id': 1}, [SPEC('find')], 'en')[0]
assert 'search once more' in run_(find2, {'words': 'x'}), 'the next answer: once again'
A.call = _call0
print('test_app_tools_told: ok')

# ---------- askcat's notes on a result: after a blank line, on a line of their own, never inside its JSON (next-43: a small model copied
# "[askcat: 3 items in this result. The ids in it are for these tools: …" into an ids array) ----------
import json as _json
data_ = {'references': [{'id': f'r{i}', 'title': f'Paper {i}'} for i in range(3)]}
told_ = A.for_model({'text': _json.dumps(data_), 'data': data_})
head_, _, note_ = told_.rpartition('\n\n')
assert _json.loads(head_) == data_ and note_.startswith('[askcat: 3 items in this result.') and '\n' not in note_, told_
# (cut by corecat mid-value, its line after: the JSON closed again at its last whole value, the cut line, then askcat's note apart)
long_ = _json.dumps({'references': [{'id': f'r{i}', 'title': 'x' * 50} for i in range(40)]})
cut_ = long_[:1000] + '\n[Cut at 24000 characters: ask for less, with the tool\'s own arguments.]'
told_ = A.for_model({'text': cut_, 'cut': True})
body_ = told_.split('\n[Cut at ')[0]
got_ = _json.loads(body_); assert got_['references'] and all(set(r) == {'id', 'title'} for r in got_['references']) and long_.startswith(body_[:-3].rstrip(',')[:900]), told_[-300:]
assert A.closed_json('[1, 2, 3') == '[1, 2]' and A.closed_json('{"a": [1]}') == '{"a": [1]}' and A.closed_json('plain words, cut') == 'plain words, cut'
assert A.closed_json('{"a": "x, y') == '```\n{"a": "x, y\n```'  # (one that can't be closed: fenced)
assert _json.loads(A.closed_json('{"ids": ["r1", "r2", "r3')) == {'ids': ['r1', 'r2']}
# (as a tool gives it to the model, with a note after: still apart, after the closed JSON)
note_line = A.empty_note('')
whole_ = A.for_model({'text': cut_, 'cut': True}) + '\n\n' + note_line
assert whole_.split('\n\n')[-1] == note_line and _json.loads(whole_.split('\n[Cut at ')[0]), whole_[-200:]
print('test_app_tools_told: notes apart: ok')
