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
assert 'Asked what tools you have' in t and 'answer from this list' in t and 'words' not in t
assert '"N results."' in t and '16' not in t and 'give counts from that line' in t and "say the result doesn't say" in t

# ---------- each app of a chat Read only or All (task 43): as set, else Read only on the server's own models, All on others' ----------
assert A.levels_of({'notes': 'read', 'dbcat': 'all', 'x': 'some', 'Bad_Name': 'all', 3: 'all'}) == {'notes': 'read', 'dbcat': 'all'} and A.levels_of(None) == {} and A.levels_of(['read']) == {}
assert A.level({}, 'notes', True) == 'read' and A.level({}, 'notes', False) == 'all' and A.level({'notes': 'all'}, 'notes', True) == 'all' and A.level({'notes': 'read'}, 'notes', False) == 'read'
assert A.split_levels(['bibcat', 'dbcat'], {'dbcat': 'all'}, True) == (['dbcat'], ['bibcat']) and A.split_levels(['bibcat', 'dbcat'], {'dbcat': 'read'}, False) == (['bibcat'], ['dbcat'])
t2 = A.told(on[:2], ['dbcat', 'bibcat'])
assert '- bibcat_add' not in t2 and 'Set to Read only in this chat: bibcat, dbcat. Only their tools that read are given' in t2 and 'as in "bibcat: All"' in t2, t2
assert 'Asked what tools you have' in A.told([], ['bibcat'])
assert 'bibcat is set to Read only in this chat' in A.refused_read_only('bibcat') and 'set bibcat to All' in A.refused_read_only('bibcat')
assert A.app_of(Tool('dbcat_trash', 'x', {}, _none, 'lasting')) == 'dbcat'
kinds = {t.name: t.kind for t in on}
# (set to All: said as such, once; back to Read only: said too; an app turned on at once (Read only): "Now on")
n = A.change_note(['bibcat_find', 'dbcat_list'], ['bibcat_add', 'bibcat_find', 'dbcat_list'], kinds, ['dbcat'])
assert 'bibcat is now set to All in this chat: its tools that change things are given too (bibcat_add).' in n and 'Now on' not in n and 'Now off' not in n, n
n = A.change_note(['bibcat_add', 'bibcat_find', 'dbcat_list'], ['bibcat_find', 'dbcat_list'], kinds, ['bibcat', 'dbcat'])
assert 'bibcat is now set to Read only in this chat: its tools that change things are no longer given (bibcat_add).' in n and 'Now off' not in n, n
n = A.change_note(['bibcat_find'], ['bibcat_find', 'dbcat_list'], kinds, ['dbcat'])
assert 'Now on: dbcat_list.' in n and 'set to' not in n, n
n = A.change_note(['bibcat_find', 'dbcat_list'], ['bibcat_find'], kinds, ['dbcat'])
assert 'Now off: dbcat_list.' in n and 'set to' not in n, n  # (dbcat turned off altogether)
n = A.change_note(['dbcat_list'], ['dbcat_list', 'dbcat_read'], {'dbcat_read': 'read'}, [])
assert 'Now on: dbcat_read.' in n and 'set to All' not in n, n  # (a new reading tool of the app: no level changed)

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
assert A.counted([1, 2]) == '2 results.' and A.counted([]) == 'No results.' and A.counted([{}]) == '1 result.'
assert A.counted({'references': list(range(16))}) == '16 results.'
assert A.counted({'references': list(range(30)), 'more': '12 more: add words to narrow it'}) == '30 results shown here; 12 more: add words to narrow it.'
assert A.counted({'path': 'My files', 'id': 'x', 'items': [1, 2, 3], 'more': '5 more not shown'}) == '3 results shown here; 5 more not shown.'
assert A.counted({'a': [1], 'b': [2]}) == '' and A.counted({'written': 'x'}) == '' and A.counted(None) == '' and A.counted('text') == ''
assert A.for_model({'text': '{"references":[1,2]}', 'data': {'references': [1, 2]}, 'files': []}) == '{"references":[1,2]}\n\n(From askcat: 2 results.)'
assert A.for_model({'text': 'B2 = 42', 'files': []}) == 'B2 = 42'

# ---------- a change between two questions: told once ----------
assert A.change_note(None, ['dbcat_list']) == '' and A.change_note(['a'], ['a']) == ''
n = A.change_note(['bibcat_find'], ['bibcat_find', 'dbcat_list', 'dbcat_read_file'])
assert n.startswith('[From askcat') and 'Now on: dbcat_list, dbcat_read_file.' in n and "Earlier answers that said you couldn't are out of date" in n and 'Now off' not in n, n
n = A.change_note(['bibcat_find', 'dbcat_list'], ['bibcat_find'])
assert 'Now off: dbcat_list.' in n and 'Now on' not in n, n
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
# a kept chat: in the database; a temporary one: in memory, by its first question
assert A.tools_before(db, 1, 'c1', None) is None
A.keep_tools(db, 1, 'c1', None, ['bibcat_find'])
assert A.tools_before(db, 1, 'c1', None) == ['bibcat_find'] and A.tools_before(db, 1, 'c2', None) is None
A.keep_tools(db, 1, 'c1', None, ['dbcat_list', 'bibcat_find'])
assert A.tools_before(db, 1, 'c1', None) == ['bibcat_find', 'dbcat_list']
assert A.temp_key([{'role': 'user', 'id': 'q-1', 'content': 'x'}, {'role': 'user', 'id': 'q-2'}]) == 'q-1' and A.temp_key([{'role': 'user', 'at': 5}]) == '5' and A.temp_key([{'role': 'user'}]) is None
assert A.tools_before(db, 1, None, 'q-1') is None
A.keep_tools(db, 1, None, 'q-1', [])
assert A.tools_before(db, 1, None, 'q-1') == [] and A.tools_before(db, 2, None, 'q-1') is None
A.forget_temp(1); assert A.tools_before(db, 1, None, 'q-1') is None
# (the sequence a chat goes through: nothing on, dbcat on, the same again: one note only)
seen = []
for now in ([], ['dbcat_list'], ['dbcat_list']):
    seen.append(A.change_note(A.tools_before(db, 1, 'c3', None), now)); A.keep_tools(db, 1, 'c3', None, now)
assert seen[0] == '' and 'Now on: dbcat_list.' in seen[1] and seen[2] == '', seen
# the rows of chats gone
A.tidy(db, lambda d, uid, sure=False: {'c1': {}})
assert A.tools_before(db, 1, 'c1', None) and A.tools_before(db, 1, 'c3', None) is None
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
ctx = lambda part: ask_.Asks._context(types.SimpleNamespace(pictures={}), {'id': 1}, 'pdfcat', [part], lent)[1][0]
part = {'kind': 'file', 'node': 'n', 'name': 'report.pdf', 'type': 'application/pdf', 'size': len(BOOK)}
got = ctx({**part, 'pages': [1]}); assert got.startswith("Page 1 of 3 of report.pdf; use pdfcat's tools for the others:\n```\n[Page 1]\none") and 'two' not in got, got
got = ctx({**part, 'pages': [3, 1, 9], 'label': 'The report'}); assert got.startswith("The report (Pages 3, 1 of 3 of report.pdf; use pdfcat's tools for the others):"), got
got = ctx({**part, 'pages': [1, 2, 3]}); assert got.startswith('report.pdf:\n```\n[Page 1]') and 'tools' not in got.split('\n')[0], got
print('test_app_tools_told: ok')
