"""Files attached to a chat, read by the server's own models (attach.Docs): a document's text given once, ahead of the oldest message the model
reads, never summarised away nor counted twice; one too long for the context given in part, its first pages, with a line that says which
aren't and how to read them (read_attachment), and the page told (`cut_files`); outside models given every file whole. Also: digits counted
as the tokenizers count them, the tools counted in what's read, the time askcat puts above a question never left in an answer. On a real corecat server with a fake Ollama (httpx's MockTransport) and made-up files.
Run: uv run python tests/test_long_docs.py"""
import _folder  # (first)
import io
import json
import os
import pathlib
import re
import secrets
import tempfile
import time

os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')})
os.environ.update(ASKCAT_OLLAMA_URL='http://ollama.test:11434', ASKCAT_SEARCH_URL='', ASKCAT_IMAGE_URL='', ASKCAT_LIGHT_MODEL='', ASKCAT_CONTEXT='32768')
import httpx
from starlette.testclient import TestClient

from askcat_server import attach, language, net, plugin, summary, window
from corecat import config as C
from corecat.server import create_app

checks = 0


def check(ok, what):
    global checks
    checks += 1
    if not ok:
        print('FAIL', what)
        raise SystemExit(1)


def pdf(pages: list[str]) -> bytes:
    """A PDF of these pages, one line of words each (as tests/simple_pdf.py's, with more pages)"""
    b, offs = io.BytesIO(), []
    n = len(pages)
    objs = [b'<</Type/Catalog/Pages 2 0 R>>', b'<</Type/Pages/Kids[%s]/Count %d>>' % (b' '.join(b'%d 0 R' % (4 + 2 * i) for i in range(n)), n), b'<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
    for i, words in enumerate(pages):
        stream = f'BT /F1 10 Tf 20 100 Td ({words}) Tj ET'.encode()
        objs += [b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 4000 200]/Contents %d 0 R/Resources<</Font<</F1 3 0 R>>>>>>' % (5 + 2 * i), b'<</Length %d>>stream\n%s\nendstream' % (len(stream), stream)]
    b.write(b'%PDF-1.4\n')
    for i, o in enumerate(objs, 1):
        offs.append(b.tell()); b.write(b'%d 0 obj' % i + o + b'endobj\n')
    at = b.tell()
    b.write(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1) + b''.join(b'%010d 00000 n \n' % o for o in offs) + b'trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % (len(objs) + 1, at))
    return b.getvalue()


# ---------- Docs by itself ----------
d = attach.Docs()
first, again = d.add('a.pdf', ['Page one words.', 'Page two words.'], True), d.add('a copy.pdf', ['Page one words.', 'Page two words.'], True)
check('attached "a.pdf" (2 pages) here.' in first and 'attached "a.pdf" ("a copy.pdf") here again' in again and len(d.all) == 1, 'the same text attached again: one file, said so')
d.add('notes.txt', ['Kit the cat.'], False)
whole = d.block(None)
check(whole.startswith(attach.HEAD) and '"a.pdf" (2 pages):\n[p.1]\n' in whole and '[p.2]\nPage two words.' in whole and '"notes.txt" (1 part):\nKit the cat.' in whole and not d.cut
      and '===' not in whole and 'End of file' not in whole and 'File 1' not in whole.replace(attach.HEAD, ''),
      'whole: every page marked, each file once')
big = attach.Docs()
big.add('long.pdf', [f'Page {k} says the made-up figure is {k * 7} units. ' + 'filler words here ' * 120 for k in range(1, 21)], True)
cut = big.block(2500)
check(window.tokens({'content': cut}) <= 2600 and '[p.1]' in cut and '[p.20]' not in cut and big.cut and big.cut[0]['of'] == 20 and 0 < big.cut[0]['shown'] < 20
      and f'Pages {big.cut[0]["shown"] + 1} to 20 of "long.pdf" are not given here' in cut and 'You cannot read them here' in cut, ('too long: its first pages, and which are left out, said', big.cut))
big.can_read = True
check('call read_attachment with "file": 1' in big.block(2500), 'with the tool: how to read the rest')
check(big.reminder().startswith('[From askcat, not from the person: the files of this chat are given in part above ("long.pdf": pages 1 to') and 'call read_attachment' in big.reminder(),
      'said with the newest question too')
# (asked whether it was read to the end (task 57, s1 5): what was given, as it is)
check(attach.asks_read_whole('첫 번째 PDF를 끝까지 다 읽은 거야? 혹시 잘린 부분이 있었어?') and attach.asks_read_whole('Did you read the whole paper?')
      and not attach.asks_read_whole('Table 2의 BLEU는?'), 'a question whether the files were read whole')
big.block(2500)
note_ = big.read_note()
check(f'pages 1 to {big.cut[0]["shown"]} of 20 are given above at once' in note_ and 'are not cut' in note_ and 'the whole file can be read' in note_, ('given in part, the rest read when needed', note_))
d.block(None)
check('"a.pdf" (2 pages): given above whole: it was read to the end and nothing of it is cut' in d.read_note() and '"notes.txt" (1 part): given' in d.read_note(), ('given whole', d.read_note()))
check(attach.Docs().read_note() == '', 'no files: nothing said')
big.near = [(1, 17, 'Page 17 says the made-up figure is 119 units.'), (1, 1, 'Page 1 is given already.')]
blk = big.block(2500)
check('[p.17] (a passage)\nPage 17 says the made-up figure is 119 units.' in big.reminder() and '(a passage)\nPage 1 is' not in big.reminder() and '(a passage)' not in blk,
      'the passages nearest the question, of the pages not given: said with the question, not in the files\' text')
big.near = [(1, 18, 'Page 18 says the made-up figure is 126 units.')]
check(big.block(2500) == blk and '126 units' in big.reminder() and '119 units' not in big.reminder(),
      'another question, other passages: the files\' text at the chat\'s start the same as before (the model\'s server reads it from its cache, hubcat\'s s7)')
# (the files' room: the same whatever the newest question and the tools (DOC_PART of what's read at once); cut shorter for the chat's own share)
check(attach.doc_room(18432, 14000, 300) == attach.doc_room(18432, 13000, 300) == int(18432 * attach.DOC_PART), ('the same each turn, while there is room', attach.doc_room(18432, 14000, 300)))
check(attach.doc_room(18432, 9000, 20000) == 9000 - int(18432 * attach.CHAT_PART) and attach.doc_room(18432, 3000, 20000) == 0 and attach.doc_room(18432, 9000, 500) == min(int(18432 * attach.DOC_PART), 8500),
      'the chat before the newest question keeps its share (or what it has), the files cut shorter for it')
check(attach.doc_room(18432, 14000, 20000, whole=True) == 14000 - attach.DOC_KEEP > int(18432 * attach.DOC_PART), 'something of the whole file asked for: as much of it as there is room for, this once')
# (asked for something of the whole file, given in part: read the rest, never "I can't" (hubcat's s7: 3/3 refused or sent back))
for w, yes in (('ResNet 논문 내용으로 객관식 퀴즈 30문제를 만들어 줘.', True), ('이 논문의 모든 섹션을 순서대로 요약해 줘', True), ('Make a quiz of this paper', True),
               ('Summarise every section of the paper', True), ('지금까지 이 대화 전체를 5줄로 요약해 줘.', False), ('표 3의 값은?', False)):
    check(attach.asks_whole(w) is yes, ('the whole file asked for', w))
big.whole = True
check('first read the pages not given with read_attachment' in big.reminder() and 'Never say that you cannot do it' in big.reminder(), 'the whole file asked for: read the rest first')
big.can_read = False
check('first read the pages' not in big.reminder(), '... only where it can be read')
big.can_read, big.whole = True, False
check(len(big.passages()) >= 20 and all(len(t) <= attach.PASSAGE for _, _, t in big.passages()), 'passages to find them by')
big.near = []
check(big.read({'file': 1, 'pages': '19-20'}).startswith('"long.pdf" (long.pdf), pages 19, 20 of 20:\n[p.19]') and 'figure is 140 units' in big.read({'file': 1, 'pages': '19-20'}), 'pages read')
check(big.read({'file': 'long', 'pages': '20'}).startswith('"long.pdf" (long.pdf), pages 20 of 20:'), 'the file by its name, or its title')
check('Not given, as it is too much at once' in big.read({'file': 1, 'pages': '1-20'}), 'too many pages at once: said which are left')
check('[p.13]' in big.read({'file': 1, 'find': 'figure 91'}).split('\n')[1] + big.read({'file': 1, 'find': 'figure 91'}), 'found by its words')
check('There is no such file' in big.read({'file': 3}) and 'Nothing in "long.pdf"' in big.read({'file': 1, 'find': 'zebra'}), 'no such file; nothing found')
t = big.tool()
check(t.name == 'read_attachment' and t.kind == 'read' and isinstance(t.plan(None, {'file': 1, 'pages': '2'}), str) and '1: "long.pdf" (20 pages)' in t.what, 'a tool that only reads: the model told at once, no card')
placed = d.place([{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'q1'}, {'role': 'assistant', 'content': 'a1'}, {'role': 'user', 'content': 'q2'}], None)
check(placed[1]['content'].startswith(attach.HEAD) and placed[1]['content'].endswith('\n\nq1') and placed[3]['content'] == 'q2', 'ahead of the first message of the chat read')
check(attach._tidy('re\ufffe\r\nformulate it\r\nnow') == 'reformulate it\nnow', "pdfium's broken words put together, its line ends plain")

# ---------- every page read (task 55, 25): past the old 200,000 letters, the true count, a cap said plainly, kept by digest ----------
EIGHTY = [f'Page {k} of the long report: the invented value sigma{k} is {k * 17}. ' + 'Further invented sentences fill this page. ' * 60 for k in range(1, 81)]
check(sum(map(len, EIGHTY)) > 200_000, 'longer than the old cap')
data80 = pdf(EIGHTY)
attach._read.clear()
got = attach.read_doc(data80, 'eighty.pdf', True)
check(len(got.pages) == 80 and got.total == 80 and 'sigma80 is 1360' in got.pages[79], ('all 80 pages read', len(got.pages), got.total))
check(attach.read_doc(data80, 'eighty again.pdf', True) is got, 'read again: kept by its digest, not read anew')
d80 = attach.Docs(can_read=True)
d80.add('eighty.pdf', got.pages, True, got.total, got.title)
part = d80.block(3000)
check(d80.cut and d80.cut[0]['of'] == 80 and 'of 80' in d80.reminder() and 'Pages' in part and 'to 80 of' in part, ('the true count, wherever it is said', d80.cut))
r = d80.read({'file': 1, 'pages': '75-80'})
r2 = d80.read({'file': 1, 'pages': '79-80'})
check(r.startswith('"eighty.pdf" (eighty.pdf), pages 75 to 78 of 80:') and 'sigma75 is 1275' in r and 'Ask for them next' in r and 'sigma80 is 1360' in r2 and '[p.80]' in r2, ('pages 75 to 80 read, as much as is read at once', r[:120]))
was = attach.MAX_DOC
attach.MAX_DOC = 50_000
attach._read.clear()
capped = attach.read_doc(data80, 'eighty.pdf', True)
attach.MAX_DOC = was
dc = attach.Docs(can_read=True)
dc.add('eighty.pdf', capped.pages, True, capped.total, capped.title)
check(capped.total == 80 and len(capped.pages) < 30 and 'could not be read: the file is longer than askcat reads' in dc.block(None) and f'Pages {len(capped.pages) + 1} to 80' in dc.block(None),
      ('past the cap: the true count, and plainly said which pages are not there', len(capped.pages)))
check('could not be read' in dc.read({'file': 1, 'pages': '79-80'}) and 'Say so plainly' in dc.read({'file': 1, 'pages': '79-80'}), 'a page past the cap asked for: said plainly')
attach._read.clear()
for k in range(attach.READ_KEPT + 1):
    attach.read_doc(pdf([f'Doc {k} only.']), f'{k}.pdf', True)
check(len(attach._read) == attach.READ_KEPT, 'a few kept, the latest used')

# ---------- each file by its title (task 55, 27) ----------
check(attach._first_heading('Language Models are Few-Shot Learners\nTom B. Brown Benjamin Mann') == 'Language Models are Few-Shot Learners', 'the first heading of page 1')
check(attach._first_heading('Provided proper attribution is provided, Google hereby grants permission to\nreproduce the tables and figures in this paper solely for use in\nAttention Is All You Need\nAshish Vaswani') == 'Attention Is All You Need',
      "not a licence's line")
check(attach._first_heading('Published as a conference paper at ICLR 2021\nAn Image is Worth 16x16 Words: Transformers for Image Recognition at Scale') == 'An Image is Worth 16x16 Words: Transformers for Image Recognition at Scale', "not a journal's line")
check(attach._first_heading('긴 문서의 요약 방법\n홍길동') == '긴 문서의 요약 방법' and attach._first_heading('This is just a sentence of text that goes on.') == '', 'Korean; a sentence is no title')
check(attach._meta_title('Microsoft Word - draft.docx', 'a.pdf') == '' and attach._meta_title('', 'a.pdf') == '' and attach._meta_title('a', 'a.pdf') == '' and attach._meta_title('Deep Residual Learning', 'x.pdf') == 'Deep Residual Learning', "the PDF's own title, where it's one")
check(attach._text_title('# Meeting notes\n\nWe met.') == 'Meeting notes' and attach._text_title('no heading') == '', "a text file's heading")
dt = attach.Docs()
said_t = dt.add('2005.14165.pdf', ['Language Models are Few-Shot Learners', 'p2'], True, 75, 'Language Models are Few-Shot Learners')
check('"Language Models are Few-Shot Learners" (2005.14165.pdf, 75 pages)' in said_t and dt.block(None).count('"Language Models are Few-Shot Learners" (2005.14165.pdf, 75 pages):') == 1, 'called by its title, with its name and true count')
check(dt.read({'file': 'few-shot', 'pages': '2'}).startswith('"Language Models are Few-Shot Learners" (2005.14165.pdf), pages 2 of 75'), 'read by its title too')
lab = attach.Docs()
lab.add('paper.pdf', ['Intro. See Appendix H and Table H.1.', 'Contents\nH Results on All Tasks 3', 'H Results on All Tasks\nTriviaQA 57.5 71.2\nTable H.1: Scores for every task.'], True)
check('[p.3]' in lab.read({'file': 1, 'find': 'Table H.1 TriviaQA 13B'}).split('\n')[1] and lab.read({'file': 1, 'find': '부록 H'}).split('\n')[1] == '[p.3]' and '57.5' in lab.read({'file': 1, 'pages': 'appendix H'}),
      'a table or an appendix asked for by its label: the page it is on, whole, its caption or heading first')
check("never \"File 1\"" in attach.HEAD and 'never copy the marks' in attach.HEAD, 'told to call files by their titles, and not to copy the marks')
check('use your tools as usual' in attach.HEAD and 'files askcat made' in attach.HEAD and "Don't look for them" not in attach.HEAD, ('a softer head: other things with the tools as usual', attach.HEAD))

# ---------- whether a question is about the attached files (next-40-context): the reminder, the pages ----------
ab = attach.Docs()
ab.adding_at, ab.adding_bare = 0, False
ab.add('1512.03385.pdf', ['Deep Residual Learning for Image Recognition', 'p2'], True, 12, 'Deep Residual Learning for Image Recognition')
ab.add_made('Review of the invented report.md', 'node-made', 'md')
ab.newest_at = 4
for words_, yes in (('What is on page 3?', True), ('3쪽에 나온 값은?', True), ('표 2의 BLEU는?', True), ('Explain Figure 2.', True), ('논문의 결론을 요약해 줘', True),
                    ('What does the paper propose?', True), ('Deep Residual Learning에서 층은 몇 개야?', True), ('Is 1512.03385 in bibcat?', True), ('첨부한 파일 다시 봐 줘', True),
                    ('Read the file you just made and find the problem.', False), ('방금 만든 파일 읽고 문제 찾아 줘', False), ('Review of the invented report에 오타 있어?', False),
                    ('is this paper in my bibcat library?', False), ('bibcat에서 resnet 논문 찾아 줘', False), ('What is 2 + 2?', False), ('이쪽으로 와', False), ('표현을 다듬어 줘', False)):
    check(attach.about_files(ab, words_, ['bibcat', 'dbcat']) is yes, ('about the attached files, or not', words_))
ab.all[0].fresh = True
check(attach.about_files(ab, 'What is 2 + 2?'), 'the first question with the file attached: about it')
ab.all[0].fresh, ab.all[0].bare, ab.newest_at = False, True, 1
check(attach.about_files(ab, 'What is 2 + 2?') and not attach.about_files(attach.Docs(), 'page 3'), 'the next question after the file alone: about it; no files: never')
ab.all[0].bare = False
check(not attach.about_files(ab, 'What is 2 + 2?'), '... the one after that: not')
# (carrying on the topic: a follow-up of a question about them is about them; one that names an app, the library, the web or a made file is not)
ab.newest_at = 3
check(attach.about_files(ab, 'And omega35?', ['bibcat'], ['What does it propose?', 'And the constant?', 'What is on page 3?']), 'a follow-up of a page question carries it')
check(attach.about_files(ab, 'And omega36?', ['bibcat'], ['What does it propose?', 'What is on page 3?', 'And omega35?']), '... and chains on')
check(not attach.about_files(ab, 'And in bibcat?', ['bibcat'], ['What does it propose?', 'And the constant?', 'What is on page 3?']), 'a follow-up naming bibcat: not')
check(not attach.about_files(ab, 'And the one you made?', ['bibcat'], ['What does it propose?', 'And the constant?', 'What is on page 3?'])
      and not attach.about_files(ab, 'Check Review of the invented report too', ['bibcat'], ['What does it propose?', 'x', 'What is on page 3?']), 'a follow-up about a made file: not')
check(not attach.about_files(ab, 'And omega35?', ['bibcat'], ['What does it propose?', 'What is on page 3?', 'Find it in my library.']), 'after a question about something else: nothing carried')
check(not attach.about_files(ab, 'search the web for it', [], ['a', 'b', 'page 2?']) and not attach.about_files(ab, '웹에서 찾아 줘', [], ['a', 'b', 'page 2?']), 'a follow-up for the web: not')
ab.files_at = {3}
check(not attach.about_files(ab, 'And this one?', [], ['a', 'b', 'page 2?']), 'something else attached with the follow-up: not')
ab.files_at = set()
# (fewer pages for a question not about them, once the notes of every page are there; never for the whole file)
class _Noted:
    def __init__(self, full): self.full = full
    def notes(self): return {(1, 5): 'x'}
    def missing(self): return [] if self.full else [(6, 9)]
pt = attach.Docs()
pt.add('x.pdf', ['a', 'b'], True)
pt.readers[1], pt.about = _Noted(True), False
check(pt.part() == attach.DOC_LATER < attach.DOC_PART and attach.doc_room(18432, 14000, 300, part=pt.part()) == int(18432 * attach.DOC_LATER), 'not about them, the notes there: DOC_LATER')
pt.about = True
check(pt.part() == attach.DOC_PART, '... about them: DOC_PART')
pt.about, pt.whole = False, True
check(pt.part() == attach.DOC_PART, '... the whole file asked for: DOC_PART')
pt.whole, pt.readers[1] = False, _Noted(False)
check(pt.part() == attach.DOC_PART and attach.Docs(about=False).part() == attach.DOC_PART, '... notes not all there, or no reader: DOC_PART')
# (a file askcat made: read with read_attachment by its number or name, never in the files' text)
mk = attach.Docs()
mk.add('a.pdf', ['Page one words.'], True)
mk.add_made('Review.md', 'n-review', 'md')
loads = []
mk.made_load = lambda node: (loads.append(node), attach.Read(['# Review\n\nThe invented total says 12, but the rows add to 13.'], 1, 'Review'))[1]
t_ = mk.tool()
check('2: "Review.md" (made by askcat in this chat)' in t_.what and 'a file askcat made in this chat' in t_.what and '1: "a.pdf"' in t_.what, ('the tool lists the made file', t_.what))
check('rows add to 13' in mk.read({'file': 2}) and 'rows add to 13' in mk.read({'file': 'Review.md'}) and 'rows add to 13' in mk.read({'file': 'review', 'find': 'total rows'}) and loads == ['n-review'],
      ('read by its number, its name, by words; loaded once', loads))
check('Review' not in mk.block(None) and 'rows add to 13' not in mk.block(None) and mk.read({'file': 1}).startswith('"a.pdf"'), 'never in the files\' text; the attached one still number 1')
gone_ = attach.Docs()
gone_.add_made('Gone.md', 'n-gone')
gone_.made_load = lambda node: None
check("can't be read now" in gone_.read({'file': 1}) and 'a file askcat made in this chat (make_file): its text is not given' in gone_.tool().what, 'a made file gone: said plainly')

# ---------- told to read, where the answer only says it will (task 55, 26) ----------
check(attach.Docs().follow() is None, 'no tool to read with: nothing to follow')
fd = attach.Docs(can_read=True)
fo = fd.follow()
check(fo('Since only pages 1 through 46 are available, I need to read the appendix.', []) and fo('I need to read the appendix.', []) is None, 'told once, then not again')
fo = fd.follow()
check(fo('부록 H를 확인해야 합니다.', []) and fd.follow()('That is all.', []) is None and fd.follow()('I need to check page 63.', [('read_attachment', '"x" (x.pdf), pages 63 of 75:')]) is None, 'in Korean too; not for an answer; not once it has read pages')
fd.cut = [{'file': 1, 'shown': 45, 'of': 75}]
fd.all = [attach.Doc(1, 'x.pdf', ['p'] * 75, True, 'k', 75, 'X')]
after_find = fd.follow()('I need to read Appendix H.', [('read_attachment', '"X" (x.pdf): the passages with most of those words:')])
check(after_find and 'what you found by its words was not enough' in after_find and 'pages 46 to 75' in after_find, ('found by words only: told to read the pages, which', after_find))
note_ = attach.Docs(can_read=True).follow()('Let me read pages 60-63.', [])
check(note_.startswith('(From askcat, not from the person.') and 'never quote it' in note_, ('a note not to be quoted', note_))
check(attach.first_of(None, None) is None and attach.first_of(lambda t, c: None, lambda t, c: 'b')('x', []) == 'b' and attach.first_of(lambda t, c: 'a', lambda t, c: 'b')('x', []) == 'a', 'the first that has a note')

# ---------- a quiz checked (task 55, 29) ----------
check('채점' not in attach.grading('이 논문 요약해 줘') and attach.grading('이 논문 요약해 줘') == '' and '맞았는지 틀렸는지를 먼저' in attach.grading('내 답 채점해 줘: 1) 0.5 2) 240') and 'verdict' in attach.grading('Please grade my answers: 1) 0.5'),
      'a grading note, in the language asked in, only when asked')

# ---------- the passages nearest a question: embedded in the background, kept (task 55, 25) ----------
import asyncio
def vec(t):
    return [t.count('sigma7'), t.count('sigma3') + 0.01, 1.0]
calls = []
async def slow(texts, low):
    calls.append((len(texts), low, texts[0][:12]))
    await asyncio.sleep(0.05)
    return [vec(t) for t in texts]
async def near_twice():
    nr = attach.Near()
    first = await nr.nearest(d80, 'what is sigma77?', 'e', slow, 0.08, {1: 70})
    await asyncio.sleep(0.2 * (len(attach._passages_of(d80.all[0])) // attach.NEAR_BATCH + 2))
    second = await nr.nearest(d80, 'what is sigma77?', 'e', slow, 0.5, {1: 70})
    return nr, first, second
nr, first, second = asyncio.run(near_twice())
key = ('e', d80.all[0].key)
check(len(nr.kept[key]['v']) == len(attach._passages_of(d80.all[0])), 'all of them embedded, in the background, past the first wait')
check(next(c for c in calls if c[0] > 1)[2].startswith('Page 71'), ('the pages past those given embedded first', calls[:2]))
check(second and second[0][1] in (7, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79) and len(second) <= attach.NEAR_MOST, ('the next question: the nearest of all', second[:2]))

# ---------- counting ----------
check(window.tokens({'content': '73.63 74.79'}) >= 8 + 8 and window.tokens({'content': 'plain words'}) < 8 + 5, 'a digit a token')
check(window.of_tools([{'type': 'function', 'function': {'name': 'x', 'description': 'y ' * 400}}]) > 200 and window.of_tools(None) == 0, 'the tools counted')

# ---------- the time above a question, copied into an answer's middle: taken out ----------
u = summary.Unheaded()
said = 'It is 0.5.\n\n[Time: Monday, 2026-12-28, 16:34 (Asia/Seoul, UTC+09:00), day 362 of 365]\n\nMore.'
check(''.join(u.feed(said[k:k + 3]) for k in range(0, len(said), 3)) + u.feed('', last=True) == 'It is 0.5.\n\nMore.', 'the time line taken out as it streams')

# ---------- through the chat, with a fake Ollama ----------
ASKED, CALL = [], {'read': None}


def lines(msg, counted):
    return ''.join(json.dumps(x) + '\n' for x in ({'message': msg, 'done': False}, {'message': {}, 'done': True, 'done_reason': 'stop', 'prompt_eval_count': counted, 'eval_count': 3})).encode()


def local(request):
    if request.url.path == '/api/show':
        return httpx.Response(200, json={'capabilities': ['completion', 'tools'], 'model_info': {'x.context_length': 131072}})
    if request.url.path in ('/v1/models', '/api/tags'):
        return httpx.Response(200, json={'data': [{'id': 'm1'}], 'models': [{'name': 'm1', 'size': 1}]})
    if request.url.path == '/api/version':
        return httpx.Response(200, json={'version': '9'})
    b = json.loads(request.content)
    if (part := parted(b)) is not None:  # (askcat reading a long file in parts (parts.py): notes, or a step of a request of the whole file)
        return httpx.Response(200, content=lines({'role': 'assistant', 'content': part}, 3))
    if 'You keep the running summary' in b['messages'][0]['content'] or 'It has grown too long' in b['messages'][0]['content']:
        return httpx.Response(200, content=lines({'role': 'assistant', 'content': '- Facts:\n  - SUMMARY-7'}, 3))
    ASKED.append(b)
    if REFUSE['on']:  # (more than the model reads, however it's cut)
        return httpx.Response(400, json={'error': 'request (99999 tokens) exceeds the available context size (24576 tokens)'})
    n = (sum(len(m['content']) for m in b['messages']) + len(json.dumps(b.get('tools') or []))) // 4
    if n > b['options']['num_ctx']:
        return httpx.Response(400, json={'error': f'request ({n} tokens) exceeds the available context size ({b["options"]["num_ctx"]} tokens)'})
    if CALL.get('intent') and b['messages'][-1]['role'] == 'user':  # (an answer that only says it will read the file)
        return httpx.Response(200, content=lines({'role': 'assistant', 'content': 'Only pages 1 to 10 are given, so I need to read the appendix.'}, n))
    if CALL.get('tool') and b['messages'][-1]['role'] != 'tool':
        return httpx.Response(200, content=lines({'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': CALL['tool'][0], 'arguments': CALL['tool'][1]}}]}, n))
    if CALL['read'] and b['messages'][-1]['role'] != 'tool':
        return httpx.Response(200, content=lines({'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': 'read_attachment', 'arguments': CALL['read']}}]}, n))
    return httpx.Response(200, content=lines({'role': 'assistant', 'content': 'Here it is.\n[Time: Monday, 2026-12-28, 16:34 (Asia/Seoul, UTC+09:00), day 362 of 365]\nThe answer.'}, n))


PARTED, HANG, STEPS_LONG, REFUSE = [], {'on': False}, {'on': False}, {'on': False}


def parted(b):
    """What the fake model writes when askcat reads a file in parts: notes that keep the made-up values, or a step's questions; None for any other ask"""
    told = b['messages'][0]['content']
    if not (told.startswith('You make dense reading notes') or told.startswith('You are doing one step')):
        return None
    text = b['messages'][1]['content']
    PARTED.append({'notes': told.startswith('You make'), 'told': told, 'text': text, 'most': b['options'].get('num_predict')})
    pages = [int(x) for x in re.findall(r'\[p\.(\d+)\]', text)]
    values = re.findall(r'(omega\d+|zeta\d+|sigma\d+) (?:is|equals) (\d+)', text)
    if told.startswith('You make'):
        return '\n'.join(f'[p.{k}] {n} = {v}' for k, (n, v) in zip(pages, values)) or '[p.1] nothing'
    k = re.search(r'write exactly (\d+) of its', told)
    span = re.search(r'This step has part \d+ of \d+: (\w+ \d+(?: to \d+)?)', told).group(1)
    if STEPS_LONG['on'] and not k:  # (a step that writes as much as it may (parts.STEP_MOST): every value of its part, at length)
        return (f'## Experiments of {span}\n' + '\n'.join(f'- {n} scored {v}' for n, v in re.findall(r'(run\d+) scored (\d+)', text)) + '\n' + 'The step describes these experiments in great detail. ' * 220)[:11000]
    return '\n'.join(f'{i}. Question from {span} about {values[0][0] if values else "it"}?' for i in range(1, int(k.group(1)) + 1)) if k else f'## Sections of {span}\n- ' + ', '.join(n for n, _ in values[:3])


async def local_(request):
    if HANG['on'] and b'You are doing one step' in request.content:
        await asyncio.sleep(30)
    return local(request)


net.local_transport = httpx.MockTransport(local_)
import corecat.core as _K
_K.API_PER_MINUTE = 100_000
# (a made-up pdfcat, its tools as pdfcat 2.4.0-dev.15 has them: info gives the pages and when the file changed; read_page gives the file, with the pages meant)
from corecat.plugin import App
from corecat.tools import File, Result, ToolError
PDFCAT, PDF_CALLS = App('pdfcat', '9.0.0'), []


@PDFCAT.tool('info', "Get a PDF's details from the pdfcat bookshelf: its pages.", {'file': {'type': 'string', 'description': "The file's id"}}, kind='read', touches={'en': 'your pdfcat bookshelf', 'ko': 'pdfcat 책장'})
def _pdf_info(call):
    n = call.store.node(call.args['file'])
    if not n:
        raise ToolError('not-found', 'No such file.')
    import pypdfium2 as pdfium
    o = dict(call.store.db.one('select * from store_objects where id = ?', n['object']))
    doc = pdfium.PdfDocument(b''.join(call.store.read(o)))
    PDF_CALLS.append(('info', call.args['file']))
    return {'file': n['id'], 'name': n['name'], 'pages': len(doc), 'changed': '2026-12-29T00:00:00Z', 'metadata': {}}


@PDFCAT.tool('read_page', 'Read pages of a PDF on the pdfcat bookshelf (at most 10 at once).', {'file': {'type': 'string', 'description': "The file's id"}, 'pages': {'type': 'string', 'description': 'Which pages'}},
             kind='read', touches={'en': 'your pdfcat bookshelf', 'ko': 'pdfcat 책장'})
def _pdf_read(call):
    n = call.store.node(call.args['file'])
    pages = [int(x) for x in re.findall(r'\d+', call.args['pages'])]
    if '-' in call.args['pages']:
        pages = list(range(pages[0], pages[-1] + 1))
    PDF_CALLS.append(('read_page', call.args['pages']))
    return Result(f"{n['name']}, pages {', '.join(map(str, pages))}.", files=[File(n['id'], pages=pages[:10], name=n['name'], type='application/pdf', size=1)])


@PDFCAT.tool('list_files', "List the PDFs on the person's pdfcat bookshelf.", kind='read', touches={'en': 'your pdfcat bookshelf', 'ko': 'pdfcat 책장'})
def _pdf_list(call):
    PDF_CALLS.append(('list_files', ''))
    rows = call.store.db.q("select id, name from store_nodes where account = ? and name like '%.pdf' and space like 'apps/pdfcat%'", call.user['id'])
    return {'files': [{'file': r['id'], 'name': r['name'], 'pages': None} for r in rows], 'total': len(rows)}


@PDFCAT.tool('find_passages', 'Find passages in the PDFs on the pdfcat bookshelf by what they are about.', {'query': {'type': 'string', 'description': 'What to look for'}},
             kind='read', touches={'en': 'your pdfcat bookshelf', 'ko': 'pdfcat 책장'})
def _pdf_find(call):
    PDF_CALLS.append(('find_passages', call.args['query']))
    rows = call.store.db.q("select id, name from store_nodes where account = ? and name = 'shelf.pdf'", call.user['id'])
    return {'hits': [{'file': r['id'], 'name': r['name'], 'page': 3, 'text': 'Shelf paper page 3'} for r in rows]}


boss = TestClient(create_app(C.load(str(pathlib.Path(tempfile.mkdtemp(prefix='askcat-docs-')))), apps=[plugin.app, PDFCAT]), follow_redirects=False, client=('127.0.0.1', 50000))
boss.__enter__()
boss.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
boss.put('/api/askcat/memory', json={'use': False, 'auto': False})
UID = plugin.app.core.db.one("select id from users where username = 'boss'")['id']
boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': 'c1', 'title': 'x', 'model': 'ollama/m1', 'at': 1}}]}).raise_for_status()
PAPER = [f'Made-up paper page {k}. The invented constant zeta{k} equals {k * 11}. ' + 'Some invented words about nothing in particular. ' * 6 for k in range(1, 7)]
small = plugin.app.core.store.ingest(UID, 'askcat', pdf(PAPER), 'made-up.pdf', type='application/pdf')['id']


def ask(history, chat='c1', model='ollama/m1'):
    plugin._recent.clear()
    run = 'run-' + secrets.token_hex(6)
    boss.post('/api/askcat/chat', json={'run': run, 'model': model, 'messages': history, 'keep': {'chat': chat, 'turn': {'id': 'ans-' + run[-6:], 'at': time.time() * 1000}}}).raise_for_status()
    end = time.time() + 20
    while not (st := boss.get(f'/api/askcat/chat/{run}').json())['done']:
        check(time.time() < end, 'answered in time')
        time.sleep(0.02)
    check(not st['error'], st)
    return st


def text_of(m):
    c = m['content']
    return c if isinstance(c, str) else ''.join(p.get('text', '') for p in c)


q = lambda i, words, *nodes: {'role': 'user', 'id': f'q{i}', 'at': 1_766_900_000_000 + i * 60_000, 'content': [{'type': 'text', 'text': words}, *({'type': 'askcat_file', 'node': n} for n in nodes)] if nodes else words}
a = lambda i, words: {'role': 'assistant', 'id': f'a{i}', 'content': words}
h = [q(0, 'What does it propose?', small)]
st = ask(h)
sent = ASKED[-1]['messages']
check(sum(text_of(m).count('"made-up.pdf" (6 pages):') for m in sent) == 1 and 'zeta6 equals 66' in text_of(sent[1]) and 'attached "made-up.pdf" (6 pages) here' in text_of(sent[1]) and not st.get('cut_files'),
      'a small PDF: whole, once, ahead of the first question')
check(st['text'] == 'Here it is.\nThe answer.', ('the time copied into the answer: never shown, nor kept', st['text']))
check('read_attachment' not in json.dumps(ASKED[-1].get('tools') or []), 'whole: no tool to read it')
# (attached again, two turns on: still once; where it was attached again, said so)
h += [a(0, 'It proposes a made-up method.'), q(1, 'And the constant on page 3?'), a(1, 'It is 33.'), q(2, "It's about this paper.", small)]
st = ask(h)
sent = ASKED[-1]['messages']
check(sum(text_of(m).count('"made-up.pdf" (6 pages):') for m in sent) == 1 and '("made-up.pdf") here again' in text_of(sent[-1]) and 'zeta3 equals 33' in text_of(sent[1]), 'attached again: given once')
# (a long chat after it: its early part summarised, the file still there, ahead of the oldest message kept)
for i in range(3, 50):
    h += [a(i - 1, f'Answer {i - 1}: ' + 'words ' * 300), q(i, f'Question {i}? ' + 'blah ' * 300)]
st = ask(h)
sent = ASKED[-1]['messages']
first_user = next(m for m in sent if m['role'] == 'user')
check((st.get('summed') or st.get('unread')) and text_of(first_user).startswith(attach.HEAD) and 'zeta6 equals 66' in text_of(first_user) and 'What does it propose?' not in json.dumps(sent),
      ('the early part summarised or left out: the file stays, ahead of the oldest message read', st.get('summed'), st.get('unread')))
# (a file too long for the context: its first pages, the rest to be read with the tool; the page told)
LONG = [f'Long made-up page {k}: the invented value omega{k} is {k * 13}. ' + 'Further invented sentences fill this page of the made-up report. ' * 40 for k in range(1, 61)]
long_ = plugin.app.core.store.ingest(UID, 'askcat', pdf(LONG), 'long made-up.pdf', type='application/pdf')['id']
boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': 'c2', 'title': 'y', 'model': 'ollama/m1', 'at': 1}}]}).raise_for_status()
CALL['read'] = {'file': 1, 'pages': '59-60'}
st = ask([q(0, 'What is omega60?', long_)], chat='c2')
first_ask, last_ask = ASKED[-2], ASKED[-1]
told = text_of(next(m for m in first_ask['messages'] if m['role'] == 'user'))
cf = (st.get('cut_files') or [{}])[0]
check(cf.get('name') == 'long made-up.pdf' and cf.get('of') == 60 and 0 < cf.get('shown', 0) < 40 and cf.get('read') is True and '[p.1]' in told and 'omega60 is' not in told
      and 'call read_attachment with "file": 1' in told and 'read_attachment' in json.dumps(first_ask['tools']) and told.rstrip().endswith('say which page the answer is on.]'),
      ('too long: its first pages, the tool to read the rest, said with the question too, the page told', st.get('cut_files')))
res = next(m for m in last_ask['messages'] if m['role'] == 'tool')
check('omega60 is 780' in res['content'] and 'pages 59, 60 of 60' in res['content'], ('the pages it asked for, read', res['content'][:200]))
turn = next(b['turn'] for b in (json.loads(r['body']) for r in plugin.app.core.db.q("select body from sync_ops where app = 'askcat' order by seq")) if b.get('k') == 'turn' and b['chat'] == 'c2')
check(turn.get('cut_files') == st['cut_files'], 'kept with the answer, for the page to say')
# (80 pages, past the old cap: an answer that only says it will read the appendix is told to; pages 75 to 80 read)
e80 = plugin.app.core.store.ingest(UID, 'askcat', data80, 'eighty.pdf', type='application/pdf')['id']
boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': 'c3', 'title': 'z', 'model': 'ollama/m1', 'at': 1}}]}).raise_for_status()
CALL.update(read={'file': 1, 'pages': '75-80'}, intent=True)
n0 = len(ASKED)
st = ask([q(0, 'What is sigma78, in the appendix?', e80)], chat='c3')
CALL.update(read=None, intent=False)
mine = ASKED[n0:]
cf = (st.get('cut_files') or [{}])[0]
noted = [m for m in mine[-1]['messages'] if m['role'] == 'system' and 'nothing was read yet' in m['content']]
res = next((m for m in mine[-1]['messages'] if m['role'] == 'tool'), {'content': ''})
check(cf.get('of') == 80 and len(noted) == 1 and 'sigma78 is 1326' in res['content'] and 'of 80' in res['content'] and 'I need to read the appendix' in st['text'],
      ('80 pages: the true count; told once to read; the late pages read', cf, len(noted), res['content'][:120]))
check(attach.title_of(e80) == 'eighty.pdf' and attach.title_of('no-such-node') is None, "a file's title, as it was read, for the chat's name")
attach.forget(UID)
check(attach.title_of(e80) is None and not any(k[0] == UID for k in attach._read), "an account gone: its files' text and titles with it")
CALL['read'] = None

# ---------- a long file read whole, in parts (next-27-paper-steps): parts.py by itself ----------
from askcat_server import parts
P30 = [f'Page {k}: the invented value omega{k} is {k * 13}. ' + 'Invented filler about a made-up method. ' * 70 for k in range(1, 31)]
sp = parts.spans(P30, 24576)
check(sp[0][0] == 1 and sp[-1][1] == 30 and all(b_ + 1 == a_ for (_, b_), (a_, _) in zip(sp, sp[1:])) and len(sp) >= 3
      and all(sum(window.tokens({'content': P30[k - 1]}) for k in range(a_, b_ + 1)) <= 24576 - 6144 for a_, b_ in sp), ('every page in one part, in order, each within a call', sp))
check(parts.note_cap(len(sp), 24576) * len(sp) <= parts.room_of(24576) * parts.NOTES_PART + 1, 'the notes of all its parts within the file\'s room')
check(parts.asked_count('ResNet 논문 내용으로 객관식 퀴즈 30문제를 만들어 줘.') == 30 and parts.asked_count('Make a quiz of 15 questions about the paper') == 15
      and parts.asked_count('핵심 개념 시험 문제 15개(객관식)와 정답') == 15 and parts.asked_count('이 논문의 모든 섹션을 순서대로 각각 2줄씩 요약해 줘.') is None, 'how many questions a quiz asks for')
check(sum(parts.shares(30, [5, 5, 5, 3])) == 30 and min(parts.shares(30, [5, 5, 5, 3])) >= 5 and sum(parts.shares(3, [9, 1, 1, 1, 1])) == 3, 'a quiz shared out among the parts')


def fake_ask(log, hang=False):
    async def ask(messages, most):
        log.append(most)
        if hang:
            await asyncio.sleep(30)
        return parted({'messages': messages, 'options': {'num_predict': most}}), False
    return ask


d30 = attach.Doc(1, 'thirty.pdf', P30, True, 'k30', 30, 'Thirty Pages')
rd = parts.Reader(None, 999_999, d30, 'text:k30', 'ollama/m1', 24576)
told_, log_ = [], []
check(asyncio.run(rd.make(fake_ask(log_), lambda *x: told_.append(x))) and len(log_) == len(sp) and told_[-1] == (None,) and told_[0] == (sp[0][0], sp[0][1], 30, 'page'),
      ('every part read once, the page told which, then done', told_[:2]))
check(asyncio.run(rd.make(fake_ask(log_))) and len(log_) == len(sp) and not rd.missing(), 'made once: kept')
check('omega30 = 390' in rd.notes()[sp[-1]] and all(m <= rd.cap + 200 for m in log_), 'the notes keep the numbers; each within its share')
dd = attach.Docs(can_read=True)
dd.add('thirty.pdf', P30, True, 30, 'Thirty Pages')
plain = dd.block(parts.room_of(24576))
dd.readers[1] = rd
blk = dd.block(parts.room_of(24576))
check('omega30 is 390' not in plain and 'omega30 = 390' in blk and 'omega17 = 221' in blk and '[p.1]' in blk and window.tokens({'content': blk}) <= parts.room_of(24576) + 200
      and dd.cut[0].get('notes') and 'askcat read the whole file in parts' in blk, ('the notes of the pages not given, within the file\'s room', window.tokens({'content': blk})))
check("the rest as askcat's notes" in dd.reminder() and 'Answer from the pages and askcat\'s notes' in dd.reminder(), ('said with the question', dd.reminder()[:300]))
check("askcat's notes of all the others" in dd.read_note(), 'asked whether it was read whole: the notes said')
log_ = []
made = asyncio.run(rd.steps(fake_ask(log_), 'ResNet 논문 내용으로 객관식 퀴즈 30문제를 만들어 줘.', 'Korean', lambda *x: None, 30))
asked_ = sum(len(re.findall(r'(?m)^\d+\. Question', t)) for _, t in made)
check(len(made) == len(sp) and asked_ == 30 and [s_ for s_, _ in made] == sp, ('a quiz of the whole file: every part, 30 questions in all', asked_, len(made)))
tog = parts.together(rd, made, 'Korean', 30)
check('exactly 30 questions, numbered 1 to 30' in tog and 'in Korean' in tog and '--- pages 1 to' in tog and 'Question from pages' in tog, 'the steps put together, as they are told')
made = asyncio.run(rd.steps(fake_ask([]), '이 논문의 모든 섹션을 2줄씩 요약해 줘.', 'Korean'))
check(len(made) == len(sp) and all(t.startswith('## Sections of') for _, t in made) and 'exactly' not in parts.together(rd, made, 'Korean', None), 'every section: each part, no count')


async def stopped_():
    seen = []
    t = asyncio.ensure_future(rd.steps(fake_ask([], hang=True), 'quiz of 10 questions', 'English', lambda *x: seen.append(x), 10))
    await asyncio.sleep(0.05)
    t.cancel()
    try:
        await t
    except asyncio.CancelledError:
        return seen
check(asyncio.run(stopped_())[-1] == (None,), 'stopped while it reads: stops, and the page is told it is done reading')

# ---------- ... through the chat, with the fake Ollama ----------
told_runs = []
_tell0 = plugin._tell
plugin._tell = lambda uid, run, what: (told_runs.append((run, dict(what))) if isinstance(what, dict) and 'reading' in what else None, _tell0(uid, run, what))[1]


def idle_notes():
    end = time.time() + 20
    while any(not t.done() for t in list(parts.ahead.values())):
        check(time.time() < end, 'the notes made in time')
        time.sleep(0.05)


LONG2 = [f'Second made-up page {k}: the invented value omega{k} is {k * 13}. ' + 'More invented sentences fill this page of a second report. ' * 40 for k in range(1, 41)]
long2 = plugin.app.core.store.ingest(UID, 'askcat', pdf(LONG2), 'second.pdf', type='application/pdf')['id']
for chat_ in ('c4', 'c5', 'c6', 'c7'):
    boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': chat_, 'title': 'w', 'model': 'ollama/m1', 'at': 1}}]}).raise_for_status()
idle_notes()
n_parts = len(parts.spans(LONG2, 32768))
# (the first question with it: answered at once, from its first pages as before; its notes made after the answer, in the background)
n0, p0 = len(ASKED), len(PARTED)
st = ask([q(0, 'What is omega40?', long2)], chat='c4')
first_told = text_of(next(m for m in ASKED[n0]['messages'] if m['role'] == 'user'))
check(ASKED[n0]['messages'][0]['content'].startswith('You make') is False and 'omega40 = 520' not in first_told and not (st.get('cut_files') or [{}])[0].get('notes'), 'the first answer waits for no part')
idle_notes()
check(len([x for x in PARTED[p0:] if x['notes']]) == n_parts and plugin._db().one('select count(*) n from askcat_doc_notes where user_id = ?', UID)['n'] >= n_parts,
      ('then every part read, the notes kept', len(PARTED) - p0, n_parts))
# (the next question: the notes in place of the pages not given; nothing read again, nothing waited for)
n0, p0 = len(ASKED), len(PARTED)
told_runs.clear()
st = ask([q(0, 'What is omega40?', long2), a(0, 'Let me see.'), q(1, 'And omega35?')], chat='c4')
second_told = text_of(next(m for m in ASKED[-1]['messages'] if m['role'] == 'user'))
check(len(PARTED) == p0 and 'omega35 = 455' in second_told and 'omega35 is 455' not in second_told and st['cut_files'][0].get('notes') and not any(w['reading'] for _, w in told_runs),
      ('a later question: the notes given, made once', len(PARTED) - p0, st.get('cut_files')))
# (asked of the whole file: every part done in steps first, the page told which, then put together in one answer)
told_runs.clear()
n0, p0 = len(ASKED), len(PARTED)
st = ask([q(0, 'What is omega40?', long2), a(0, 'It is 520.'), q(1, '이 논문 전체 내용으로 객관식 퀴즈 30문제를 만들어 줘.')], chat='c4')
steps_ = [x for x in PARTED[p0:] if not x['notes']]
last_q = text_of([m for m in ASKED[-1]['messages'] if m['role'] == 'user'][-1])
readings = [w['reading'] for _, w in told_runs]
check(len(steps_) == n_parts and sum(int(re.search(r'write exactly (\d+)', x['told']).group(1)) for x in steps_) == 30 and 'Write in Korean' in steps_[0]['told']
      and 'askcat read the whole of' in last_q and 'exactly 30 questions' in last_q and 'Question from page' in last_q and '--- page' in last_q,
      ('a quiz of the whole file: in steps over every part, put together', len(steps_), n_parts))
check(readings and readings[0] == {'a': 1, 'b': parts.spans(LONG2, 32768)[0][1], 'of': 40, 'unit': 'page'} and readings[-1] is None and st.get('reading') is None, ('the page told which pages are being read', readings[:2]))
check(len(ASKED) - n0 == 1 and 'read_attachment' not in json.dumps(ASKED[-1]['messages'][-1]), 'one answer after the steps')
# (stopped while it reads: the answer stops)
HANG['on'] = True
run = 'run-' + secrets.token_hex(6)
boss.post('/api/askcat/chat', json={'run': run, 'model': 'ollama/m1', 'messages': [q(0, 'What is omega40?', long2), a(0, 'It is 520.'), q(1, 'Make a quiz of 10 questions from the whole paper.')],
                                    'keep': {'chat': 'c5', 'turn': {'id': 'ans-stop', 'at': time.time() * 1000}}}).raise_for_status()
end = time.time() + 10
while not (st := boss.get(f'/api/askcat/chat/{run}').json()).get('reading'):
    check(time.time() < end and not st['done'], ('reading told', st))
    time.sleep(0.02)
check(st['reading']['a'] == 1 and st['reading']['of'] == 40, ('which pages, as it reads', st['reading']))
boss.post(f'/api/askcat/chat/{run}/stop').raise_for_status()
end = time.time() + 10
while not (st := boss.get(f'/api/askcat/chat/{run}').json())['done']:
    check(time.time() < end, 'stopped in time')
    time.sleep(0.02)
HANG['on'] = False
check(st['finish'] == 'stopped' and not st['text'] and not st.get('reading'), ('stopped while reading', st['finish']))
# (a file attached before, whose notes aren't there (another context, say): made before the answer, the page told)
plugin._db().run('delete from askcat_doc_notes where user_id = ?', UID)
parts._mem.clear()
told_runs.clear()
p0 = len(PARTED)
st = ask([q(0, 'What is omega40?', long2), a(0, 'It is 520.'), q(1, 'And omega33?')], chat='c6')
check(len([x for x in PARTED[p0:] if x['notes']]) == n_parts and 'omega33 = 429' in text_of(next(m for m in ASKED[-1]['messages'] if m['role'] == 'user')) and any(w['reading'] for _, w in told_runs),
      'not attached just now and no notes: read before the answer, the page told')
# (a file that fits: nothing read in parts, nothing told)
told_runs.clear()
p0 = len(PARTED)
st = ask([q(0, 'What does it propose?', small), a(0, 'A method.'), q(1, 'Make a quiz of 5 questions from the whole paper.')], chat='c7')
idle_notes()
check(len(PARTED) == p0 and not told_runs and not st.get('cut_files'), 'a file that fits: as before')

# ---------- a PDF read through pdfcat's tools: the same reader, the same notes ----------
PDF3 = [f'Shelf paper page {k}: the invented value sigma{k} is {k * 17}. ' + 'Shelf sentences fill this page of a made-up paper. ' * 45 for k in range(1, 31)]
shelf = plugin.app.core.store.ingest(UID, 'pdfcat', pdf(PDF3), 'shelf.pdf', type='application/pdf')['id']
boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': 'c8', 'title': 'v', 'model': 'ollama/m1', 'at': 1}}]}).raise_for_status()
told_runs.clear()
p0, PDF_CALLS[:] = len(PARTED), []
CALL['tool'] = ('pdfcat_read_page', {'file': shelf, 'pages': '1-2'})
st = ask([q(0, 'pdfcat에 있는 shelf.pdf 1-2쪽 읽고 sigma29가 뭔지 알려 줘')], chat='c8')
res = next((m for m in ASKED[-1]['messages'] if m['role'] == 'tool'), {'content': ''})
n_shelf = len(parts.spans(PDF3, 32768))
check(('info', shelf) in PDF_CALLS and sum(1 for x in PDF_CALLS if x[0] == 'read_page') >= 1 + 30 // plugin.PDF_AT_ONCE and len([x for x in PARTED[p0:] if x['notes']]) == n_shelf
      and 'sigma29 = 493' in res['content'] and 'sigma1 is 17' in res['content'] and any(w['reading'] for _, w in told_runs),
      ('a long PDF read through pdfcat: read whole through its read_page, its notes with the result', PDF_CALLS[:3], len(PARTED) - p0, res['content'][:200]))
check(plugin._db().one("select count(*) n from askcat_doc_notes where user_id = ? and source like 'pdfcat:%'", UID)['n'] == n_shelf, 'kept by pdfcat\'s file and when it changed')
# (again: the notes kept, nothing read in parts again; a request of the whole of it: in steps over every part)
p0 = len(PARTED)
st = ask([q(0, 'pdfcat에 있는 shelf.pdf 1-2쪽 읽고 sigma29가 뭔지 알려 줘'), a(0, '493.'), q(1, 'pdfcat의 shelf.pdf 논문 전체로 객관식 퀴즈 12문제를 만들어 줘')], chat='c8')
res = next((m for m in ASKED[-1]['messages'] if m['role'] == 'tool'), {'content': ''})
steps_ = [x for x in PARTED[p0:] if not x['notes']]
said_ = res['content'] + text_of([m for m in ASKED[-1]['messages'] if m['role'] == 'user'][-1])
check(not [x for x in PARTED[p0:] if x['notes']] and len(steps_) == n_shelf and 'exactly 12 questions' in said_ and 'askcat read the whole of' in said_ and said_.count('askcat read the whole of') == 1,
      ('pdfcat, of the whole file: in steps, put together', len(steps_), res['content'][:200]))
# (passages found by meaning (find_passages, no file named): the file most of them are of, read whole the same way, from the notes kept)
p0, PDF_CALLS[:] = len(PARTED), []
CALL['tool'] = ('pdfcat_find_passages', {'query': 'sigma value'})
st = ask([q(0, 'pdfcat 책장에서 sigma 값 찾아 줘')], chat='c8')
res = next((m for m in ASKED[-1]['messages'] if m['role'] == 'tool'), {'content': ''})
check(len(PARTED) == p0 and 'sigma29 = 493' in res['content'] and ('info', shelf) in PDF_CALLS, ('found by meaning: the notes of the file found, made once', res['content'][:300]))
# (asked of the whole of it with no tool called: the file named found on the bookshelf, read in steps before the answer)
CALL['tool'] = None
p0, PDF_CALLS[:] = len(PARTED), []
told_runs.clear()
st = ask([q(0, 'pdfcat에 있는 shelf 논문 전체로 객관식 퀴즈 6문제를 만들어 줘')], chat='c8')
last_q = text_of([m for m in ASKED[-1]['messages'] if m['role'] == 'user'][-1])
steps_ = [x for x in PARTED[p0:] if not x['notes']]
check(('list_files', '') in PDF_CALLS and len(steps_) >= 1 and sum(int(re.search(r'write exactly (\d+)', x['told']).group(1)) for x in steps_) == 6 and 'exactly 6 questions' in last_q
      and any(w['reading'] for _, w in told_runs), ('named, of the whole file, no tool called: read in steps first', PDF_CALLS[:2], len(steps_)))

# ---------- pdfcat's askcat panel at a 24k context: "the experiments, all of it" (check-1229 C2) ----------
# (the panel's question as ask.py makes it: how to read the PDF, its first page and the page in sight put before the words, in one message,
# no file attached; every part done in steps, each writing as much as it may. What they made is more than fits beside all that: cut short
# so it does, every step still there, never stopped with "this is longer than the model can read at once")
os.environ['ASKCAT_CONTEXT'] = '24576'
PANEL = [f'Panel paper page {k}: the experiment run{k} scored {k * 7}. ' + 'Panel sentences describe the experiments of a made-up paper at length. ' * 40 for k in range(1, 25)]
panel_pdf = plugin.app.core.store.ingest(UID, 'pdfcat', pdf(PANEL), 'panel-paper.pdf', type='application/pdf')['id']
howto = (f'The PDF open in pdfcat is "panel-paper.pdf" (24 pages); on the pdfcat bookshelf its file id is {panel_pdf}.\n'
         "Its text isn't given here. Read what the question needs through pdfcat's tools with that file id: outline, search, and read_page.")


def panel_ask(lang='ko', prompt='이 논문 실험 부분 전부 정리해줘'):
    """Asked in pdfcat's panel (corecat's /api/pdfcat/_ask, as AskBox asks): the run's state, as AskBox reads it"""
    plugin._recent.clear()
    context = [{'kind': 'text', 'label': 'How to read the PDF', 'text': howto}, {'kind': 'file', 'node': panel_pdf, 'pages': [1, 5], 'label': 'panel-paper.pdf', 'name': 'panel-paper.pdf', 'type': 'application/pdf'},
               {'kind': 'text', 'label': 'The page in sight', 'text': 'The person is looking at p. 5 of "panel-paper.pdf" now; that page is attached.'}]
    r = boss.post('/api/pdfcat/_ask', json={'prompt': prompt, 'context': context, 'lang': lang, 'keep': False})
    check(r.status_code == 200, ('asked in the panel', r.status_code, r.text[:300]))
    rid = r.json()['run']
    end = time.time() + 20
    while not (st := boss.get(f'/api/pdfcat/_ask/{rid}').json()).get('done'):
        check(time.time() < end, 'answered in time')
        time.sleep(0.02)
    return st


STEPS_LONG['on'] = True
p0, n0 = len(PARTED), len(ASKED)
st = panel_ask()
steps_ = [x for x in PARTED[p0:] if not x['notes']]
last_q = text_of([m for m in ASKED[-1]['messages'] if m['role'] == 'user'][-1])
fake_n = lambda b: (sum(len(m['content']) for m in b['messages']) + len(json.dumps(b.get('tools') or []))) // 4
check(not st['error'] and st['text'].startswith('Here it is.') and len(ASKED) - n0 == 1 and fake_n(ASKED[-1]) <= 24576, ('the panel at 24k: answered at once, nothing refused', st['error'], [fake_n(b) for b in ASKED[n0:]]))
check(len(steps_) >= 4 and 'askcat read the whole of' in last_q and last_q.count('--- page') == len(steps_) and 'run24 scored 168' in last_q and parts.CUT_SAID in last_q
      and 'scored 7' in last_q and 'Panel paper page 1:' in last_q, ('every step there, each cut short, the page given kept', len(steps_), last_q.count('--- page'), last_q.count(parts.CUT_SAID)))
STEPS_LONG['on'] = False
# (parts.shorter by itself: within what it's given, its head and each step's line kept; what fits, as it is)
tog = parts.together(rd, [((1, 5), 'A' * 9000), ((6, 9), 'line one\n' + 'B' * 9000)], 'Korean', None)
short = parts.shorter(tog, 1500)
check(window.tokens({'content': short}) <= 1500 and short.startswith(tog.split('\n\n--- ')[0]) and '--- pages 1 to 5 ---' in short and '--- pages 6 to 9 ---\nline one' in short
      and short.count(parts.CUT_SAID) == 2 and parts.shorter(tog, 10 ** 6) == tog, ('cut to fit, every step kept', window.tokens({'content': short})))
# (and where nothing makes it fit: stopped, said in the person's language, not in English to a Korean session)
REFUSE['on'] = True
st_ko, st_en = panel_ask('ko'), panel_ask('en')
REFUSE['on'] = False
check(st_ko['error'] == '모델이 한 번에 읽기에는 너무 길어요. 줄여도 들어가지 않았어요. 한 부분씩 묻거나 새 대화에서 물어봐 주세요.'
      and (st_en['error'] or '').startswith('This is longer than the model can read at once, even cut short.'), ('too long even cut: said in Korean, or English', st_ko['error'], st_en['error']))
web_i18n = (pathlib.Path(__file__).parent.parent / 'apps/web/src/i18n.ts').read_text()
check(all(f"tooLong: '{w}'," in web_i18n for w in language.TOO_LONG.values()), "the chat page says the server's words, in both languages")
# (a file asked for in the panel: read in the person's own question only, never in what the panel put before it ("its file id is …",
# "The PDF open in pdfcat": the whole read as a request for a pdf, a csv asked for was offered as one)
from askcat_server import makefile as _mf
_follow0, _tool0, read_ = _mf.follow, _mf.tool, []
_mf.follow = lambda words, *a, **k: (read_.append(('follow', words)), _follow0(words, *a, **k))[1]
_mf.tool = lambda *a, **k: (read_.append(('tool', a[10] if len(a) > 10 else k.get('asked', ''))), _tool0(*a, **k))[1]  # (asked: its 11th, as makefile.tool has it)
n0 = len(ASKED)
st_csv = panel_ask(prompt='이 페이지 표를 csv 파일로 만들어 줘')
check(read_ and all(w == '이 페이지 표를 csv 파일로 만들어 줘' for _, w in read_) and {n for n, _ in read_} == {'follow', 'tool'}
      and _mf.format_of(read_[0][1]) == 'csv' and any(t['function']['name'] == 'make_file' for b in ASKED[n0:] for t in b.get('tools') or []),
      ('the panel\'s file request: its own words only', [(n, w[:80]) for n, w in read_]))
read_.clear(); n0 = len(ASKED)
panel_ask()
# (follow still reads the person's own words when no file is asked for: it only catches an answer that claims an earlier file as new, task 57)
check(all(n == 'follow' and w == '이 논문 실험 부분 전부 정리해줘' for n, w in read_) and not any(t['function']['name'] == 'make_file' for b in ASKED[n0:] for t in b.get('tools') or []), ('no file asked in the panel: no make_file', read_))
_mf.follow, _mf.tool = _follow0, _tool0
os.environ['ASKCAT_CONTEXT'] = '32768'
plugin._tell = _tell0

# ---------- a long PDF, then a file askcat made, then "read the file you made" (next-40-context) ----------
from askcat_server import makefile as MK
boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'chat', 'id': 'c9', 'title': 'u', 'model': 'ollama/m1', 'at': 1}}]}).raise_for_status()
idle_notes()
n0 = len(ASKED)
st0 = ask([q(0, 'What is omega40?', long2)], chat='c9')
idle_notes()
last_q = text_of([m for m in ASKED[-1]['messages'] if m['role'] == 'user'][-1])
check('the files of this chat are given in part above' in last_q, 'the first question with the long PDF: the reminder')
USER = dict(plugin.app.core.db.one('select * from users where id = ?', UID))
REVIEW_MD = '# Review of the made-up report\n\nThe invented total says 12, but the rows add to 13.\n'
mnode = MK.write(plugin.app.core, USER, 'Review.md', 'md', REVIEW_MD, (), 'c9', False)
boss.post('/api/askcat/sync/ops', json={'device': 't', 'ops': [{'id': secrets.token_hex(8), 'body': {'k': 'turn', 'chat': 'c9', 'turn': {
    'id': 'a1', 'role': 'assistant', 'content': f'![Review.md](askcat:{mnode["id"]})\n\nSaved it.', 'at': 2, 'model': 'ollama/m1',
    'files': [{'node': mnode['id'], 'name': mnode['name'], 'type': 'text/markdown', 'size': 1, 'own': True, 'tool': 'make_file', 'args': {'name': 'Review', 'format': 'md'}, 'chars': len(REVIEW_MD)}]}}}]}).raise_for_status()
h9 = [q(0, 'What is omega40?', long2), a(0, 'It is 520.'), q(1, 'Write a short review of it as a Markdown file.'),
      {'role': 'assistant', 'id': 'a1', 'content': f'![Review.md](askcat:{mnode["id"]})\n\nSaved it.', 'made': {'files': [{'node': mnode['id'], 'tool': 'make_file', 'args': {'name': 'Review', 'format': 'md'}}], 'figures': []}},
      q(2, 'Read the file you just made and find the problem.')]
CALL['read'] = {'file': 2, 'pages': '1'}
n0 = len(ASKED)
st9 = ask(h9, chat='c9')
CALL['read'] = None
first9, last9 = ASKED[n0], ASKED[-1]
ra = next((t['function'] for t in first9.get('tools') or [] if t['function']['name'] == 'read_attachment'), {})
newest9 = text_of([m for m in first9['messages'] if m['role'] == 'user'][-1])
res9 = ([m['content'] for m in last9['messages'] if m['role'] == 'tool'] or [''])[-1]
said9 = ' '.join(text_of(m) for m in first9['messages'] if m['role'] == 'assistant')
check('2: "Review.md" (made by askcat in this chat)' in ra.get('description', ''), ('read_attachment offered for the made file', ra.get('description')))
check('the files of this chat are given in part above' not in newest9 and 'say which page' not in newest9, ('"read the file you made": no reminder', newest9[-400:]))
check('rows add to 13' in res9 and 'Review.md' in res9, ('the made file read', res9[:300]))
check(f'made "Review.md" (md, {len(REVIEW_MD)} chars); read it with read_attachment' in said9, ('the outcome line names it', said9[-500:]))
check(sum('rows add to 13' in text_of(m) for m in first9['messages'] if m['role'] != 'tool') == 0, 'the made file never put in the prompt by itself')
check(st9['cut_files'] and st9['cut_files'][0]['shown'] < st0['cut_files'][0]['shown'], ('not about the PDF, its notes there: fewer of its pages', st0['cut_files'], st9['cut_files']))
# (a page question, later: the reminder again, and the pages as before)
st10 = ask([*h9[:-1], q(2, 'What is on page 12?')], chat='c9')
newest10 = text_of([m for m in ASKED[-1]['messages'] if m['role'] == 'user'][-1])
check('the files of this chat are given in part above' in newest10 and st10['cut_files'][0]['shown'] == st0['cut_files'][0]['shown'], ('a page question: the reminder, the usual pages', st10['cut_files']))
print(f'OK {checks} checks')
