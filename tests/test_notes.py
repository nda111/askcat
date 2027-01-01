"""Task 55's server-side notes and filters, without a model (next-20-notes): the answer's language (language.py), askcat's own words kept
out of an answer as it streams (quiet.py), "[Tool Call: …]" written as words (leaked.py), the app skills' gate and each app's share of
tools (apppicks.py), what an empty list says, what earlier answers' cards and steps said (plugin.outcome_line), what the person unticked
(perm.left_out), a box that can't draw a question, and a done-claim with nothing done.
Run: uv run python tests/test_notes.py"""
import _folder  # (first)
import asyncio
import sys

from askcat_server import apppicks as P, apptools as A, language as L, perm, plugin, question, quiet
from askcat_server.leaked import Leaked

checks = 0


def check(ok, what):
    global checks
    checks += 1
    if not ok:
        print('FAIL', what, flush=True)
        sys.exit(1)


def streamed(make, text, steps=(1, 2, 3, 5, 8, 13, 1000)):
    """What a streaming filter lets out of `text`, fed in pieces of each size: one answer, whatever the pieces"""
    outs = set()
    for n in steps:
        f, out = make(), ''
        for i in range(0, len(text), n):
            out += f.feed(text[i:i + n])
        out += f.feed('', True) if isinstance(f, quiet.Quiet) else f.end()
        outs.add(out.rstrip(' '))
    return outs


# ---------- the language ----------
check(L.ui_lang('ko-KR') == 'ko' and L.ui_lang('en-US') == 'en' and L.ui_lang('ko') == 'ko' and L.ui_lang('') is None and L.ui_lang(3) is None, 'the page\'s lang, normalised')
quote = '이 문장 무슨 뜻이야? "The dominant sequence transduction models are based on complex recurrent or convolutional neural networks"'
check(L.reply([quote], None) == 'ko', 'a Korean question quoting English is Korean')
check(L.reply(['답은 한국어로 해 줘.', 'Explain LoRA in two lines'], 'en') == 'ko', '"답은 한국어로" holds for the chat')
check(L.reply(['Answer in English from now on', '이거 설명해 줘'], 'ko') == 'en', '"answer in English" holds too')
check(L.reply(['영어로 한 단락 써 줘'], 'ko') == 'ko', 'a text asked for in English is not the answers\' language')
check(L.reply(['What is LoRA?'], 'ko') == 'en' and L.reply(['ok'], 'ko') == 'ko' and L.reply(['???'], None) == 'en', 'by the letters, else the page\'s')
check(L.reply(['LoRA랑 QLoRA 차이를 fine-tuning 관점에서 알려 줘'], 'en') == 'ko', 'Korean around English terms')
check('Korean' in L.line('ko') and 'another language' in L.line('ko') and L.hint('ko').startswith('[askcat:') and L.hint('en') == '', 'the line, and the hint where it\'s not English')
check(L.brief('짧게 답해 줘') and L.brief('Explain it briefly') and not L.brief('What is a short circuit?') and not L.brief('```짧게```'), 'a short answer asked for')

# ---------- askcat's own words kept out (quiet.py) ----------
names = {'bibcat_find': 'bibcat', 'read_attachment': '파일'}
text = ('16 results.\nI used `bibcat_find` to look (twice).\n=== File 1 ===\n--- Page 3 ---\nbibcat_find(query="x")로 찾았어요 [askcat: 16 items in this result]\n'
        '[From askcat, not from the person: this may be about it.]\nread_attachment에서 봤어요.\n```\nbibcat_find\n=== kept ===\n```\n1. first\nNo results here though.\nend')
got = streamed(lambda: quiet.Quiet(names), text)
check(len(got) == 1, f'the same however it streams: {got}')
out = got.pop()
check('16 results.' not in out and '=== File' not in out and '--- Page' not in out and '[askcat' not in out and '[From askcat' not in out, f'counts, markers and notes dropped: {out!r}')
check('I used bibcat to look (twice).' in out and 'bibcat로 찾았어요' in out and '파일에서 봤어요.' in out, f'names in plain words: {out!r}')
check('```\nbibcat_find\n=== kept ===\n```' in out and '1. first' in out and 'No results here though.' in out, f'code and ordinary lines as they are: {out!r}')
check(streamed(lambda: quiet.Quiet(names, off=True), text) == {text}, 'asked about the tools: nothing changed')
check(quiet.asks_of_tools('어떤 도구 쓸 수 있어?') and quiet.asks_of_tools('What tools do you have?') and not quiet.asks_of_tools('LoRA 설명해 줘'), 'asked about the tools')
check(quiet.clean('bibcat_find로 더 찾아볼까요?', names) == 'bibcat로 더 찾아볼까요?', 'a whole text (a follow-up\'s suggestion)')
check(quiet.tidy('bibcat_find로 더 찾아볼까요? [askcat: 3 items in this result]', ['bibcat']) == 'bibcat로 더 찾아볼까요?' and quiet.tidy('read_attachment 다시 볼까요?', (), 'ko') == '파일 다시 볼까요?', 'a follow-up\'s suggestion, no names at hand')
check(quiet.claims_done('컬렉션 3개로 정리했어요.') and quiet.claims_done("I've added the tag to 5 papers.") and quiet.claims_done('태그를 추가했습니다')
      and not quiet.claims_done('정리할게요. 카드를 확인해 주세요.') and not quiet.claims_done('Here is the plan; approve the card.') and not quiet.claims_done('```\nadded\n```'), 'a done-claim')

# ---------- "[Tool Call: …]" written as words (leaked.py) ----------


class T:
    name, params = 'bibcat_find', {'query': {}}

    def spec(self):
        return {'function': {'parameters': {'required': ['query']}}}


src = 'Let me look.\n[Tool Call: bibcat_find] {"query": "LoRA"}\n'
for n in (1, 2, 4, 100):
    lk, out = Leaked(['bibcat_find']), ''
    for i in range(0, len(src), n):
        out += lk.feed(src[i:i + n])
    out += lk.end()
    check(out == 'Let me look.\n' and lk.found and lk.call([T()]) == ('bibcat_find', {'query': 'LoRA'}), f'the bracketed call held and read ({n}): {out!r}')
lk = Leaked(['bibcat_find'])
check(lk.feed('[Tool Call: bibcat_find] {"query": ') + lk.end() == '' and lk.found and lk.call([T()]) is None, 'a bracketed call not whole: held, not run')
lk = Leaked(['bibcat_find'])
check(lk.feed('[Tools are nice]\n') + lk.end() == '[Tools are nice]\n' and not lk.found, 'other brackets let out')
lk = Leaked(['bibcat_find'])
check(lk.feed('[Tool Call: other_tool] {}\n') + lk.end() == '[Tool Call: other_tool] {}\n' and not lk.found, 'a tool not offered: words')

# ---------- the app skills' gate and the tools' shares (apppicks.py) ----------
sk = [{'app': 'bibcat', 'name': 'bibcat:organize'}, {'app': 'dbcat', 'name': 'dbcat:report'}]
check(P.gate_skills(sk, [0.72, 0.65], 0.60, {'bibcat'}) == [sk[0]], 'past the gate: its app picked, 0.60, over the contrast')
check(P.gate_skills(sk, [0.54, 0.1], 0.40, {'bibcat'}) == [], 'under SKILL_GATE')
check(P.gate_skills(sk, [0.65, 0.1], 0.66, {'bibcat'}) == [], 'not over the contrast by SKILL_MARGIN')
check(P.gate_skills(sk, [0.65, 0.1], [0.60, 0.70], {'bibcat'}) == [sk[0]] and P.gate_skills(sk, [0.65, 0.1], [0.70, 0.60], {'bibcat'}) == [], "each skill's own contrast")
check(P.kin_left([[1, 0, 0], [0, 1, 0]], [[1, 0, 0], [0, 0, 1]], [0.9, 0.3]) == [0.3, 0.9], 'an anchor near the skill itself is left out of its contrast')
check(P.gate_skills(sk, [0.70, 0.1], 0.40, {'dbcat'}) == [], 'its app not among the question\'s')
check('[' not in P.skill_text({'app': 'bibcat', 'name': 'bibcat:x', 'description': 'd'}), 'no ABOUT in a skill\'s text')
check(P.named_apps('내 bibcat 라이브러리 논문 인용해서 써 줘', ['bibcat', 'dbcat']) == ['bibcat'] and P.named_apps('bibcat에서 찾아 줘', ['bibcat']) == ['bibcat']
      and P.named_apps('my bibcatx', ['bibcat']) == [], 'an app named')
check(P.wants_web('Find recent LoRA papers') and P.wants_web('최신 LoRA 논문 찾아 줘') and not P.wants_web('내 서재에서 최신 논문 찾아 줘')
      and not P.wants_web('find the papers I saved') and not P.wants_web('LoRA 설명해 줘'), 'the web before the library')
check(P.wants_change('폴더 만들어서 옮겨 줘') and P.wants_change('highlight this') and not P.wants_change('이게 뭐야?'), 'a change asked for')
spec = lambda app, name, kind: {'app': app, 'name': name, 'full': f'{app}_{name}', 'kind': kind}
specs = [spec('dbcat', f'r{i}', 'read') for i in range(9)] + [spec('dbcat', f'c{i}', 'change') for i in range(11)] + \
        [spec('bibcat', f'r{i}', 'read') for i in range(10)] + [spec('bibcat', f'c{i}', 'change') for i in range(5)]
score = [1 - i / 100 for i in range(len(specs))]
got, how = P.choose(specs, {'dbcat': 0.6, 'bibcat': 0.3}, score)
check(how == 'one' and [s['name'] for s in got] == [f'r{i}' for i in range(P.READS)], f'one app, no change asked: its nearest reads, and those changes among its TOP nearest (none here): {[s["full"] for s in got]}')
got, how = P.choose(specs, {'dbcat': 0.6, 'bibcat': 0.3}, score, change=True)
check(how == 'one' and [s['name'] for s in got] == [f'r{i}' for i in range(P.READS)] + [f'c{i}' for i in range(P.TOP_ONE)], f'one app, a change asked: its nearest reads and TOP_ONE changes: {[s["full"] for s in got]}')
got, how = P.choose(specs, {'dbcat': 0.6, 'bibcat': 0.59}, score, change=True)
check(how == 'two' and len(got) <= max(P.MOST, 2 * P.TOP) and all(any(s['full'] == f'{a}_c{i}' for s in got) for a in ('dbcat', 'bibcat') for i in range(P.TOP)),
      f'two apps: each one\'s changes kept: {[s["full"] for s in got]}')
got, how = P.choose(specs, {'dbcat': 0.2, 'bibcat': 0.1}, score, named=['bibcat'], change=True)
check([s['full'] for s in got if s['kind'] != 'read'] == [f'bibcat_c{i}' for i in range(P.TOP_ONE)], 'a named app: TOP_ONE changes')
check(not any('Plan a trip' in x for x in P.ASK_TEXTS), 'no trip among the ask anchors')
note = P.follow_up([{'name': 'bibcat:organize', 'app': 'bibcat', 'body': 'call bibcat_organize'}], [{'full': 'bibcat_organize', 'app': 'bibcat', 'kind': 'change'}], False)('words', [])
check(note.startswith('[askcat') and 'did nothing' not in note and 'Never quote' in note, f'follow_up, plainly: {note!r}')

# ---------- what tools' results say (apptools.py) ----------
check(A.counted([1, 2]) == '2 items in this result' and A.counted([]) == 'no items in this result' and A.counted({'items': [1], 'more': '3'}) == '1 item in this result shown here; 3 more', 'counts')
check(A.for_model({'text': '{"references":[1,2]}', 'data': {'references': [1, 2]}}) == '{"references":[1,2]}\n\n[askcat: 2 items in this result. ' + A.IDS_NOTE + ']', 'a count after the data')
zero = A.for_model({'text': '{"references":[]}', 'data': {'references': []}}, 'bibcat_outline')
check('no items in this result' in zero and 'bibcat_outline' in zero and 'never ask the person for ids' in zero and 'one name or word' in zero, f'an empty list: what to do: {zero!r}')
check(A.lister_of([spec('bibcat', 'find', 'read'), spec('bibcat', 'outline', 'read'), spec('dbcat', 'list', 'read')], 'bibcat') == 'bibcat_outline'
      and A.lister_of([spec('dbcat', 'list_folder', 'read')], 'dbcat') == 'dbcat_list_folder' and A.lister_of([spec('x', 'get', 'read')], 'x') == '', 'an app\'s list')
told = A.told([], ['bibcat'], True)
check('Ids come only' not in told and "never a tool's name" not in told and 'never ask the person for one' in A.for_model({'text': '[1]', 'data': [1]}), "told: nothing of ids before the chat; after a list, the ids are the tools'")
from askcat_server import language as L_
check(L_.about_languages('너 할 줄 아는 언어 뭐야?') and L_.about_languages('What languages do you speak?') and not L_.about_languages('이 문장 무슨 말이야?') and not L_.about_languages('파이썬 말고 어떤 언어 배울까?')
      and '이름으로' in L_.LANGUAGES['ko'], 'asked its languages: told to name them (task 57, 2)')
check(L_.fixes('문법만 고쳐 줘: "x"') and L_.fixes('Proofread this') and not L_.fixes('이 문장 영어로 바꿔줘') and L_.adds('LoRA와 prefix-tuning을 대비하는 문장을 하나 추가해 줘') and not L_.adds('표에 행 추가해 줘'), 'a text to fix, a sentence to add (task 57)')
check('너 할 줄 아는 언어 뭐야?' in L_.back_note(['너 할 줄 아는 언어 뭐야?', '다 나열해봐'], 'ko') and L_.back_note(['q', 'LoRA 더 알려줘'], 'ko') == '' and L_.back_note(['다 나열해봐'], 'ko') == '', 'a short follow-up: of the question before (task 57, 2)')
check(L_.chooses('네가 골라서 끝까지 해 줘.') and L_.chooses('You pick') and not L_.chooses('둘 중에 뭘 고를까?'), 'the choice left to it (hubcat s6)')
check('한 줄씩 짧은 목록' in L_.BRIEF['ko'] and 'stay a list' in L_.BRIEF['en'], 'short keeps a list (task 57, 6)')
check(A.ABOUT_TOOLS.search('너 뭐 할 수 있어?') and A.ABOUT_TOOLS.search('What can you do?') and not A.ABOUT_TOOLS.search('너 할 줄 아는 언어 뭐야?') and not A.ABOUT_TOOLS.search('다 나열해봐'), 'a question of the tools told apart')
check('answer from this list' not in A.told([], ['bibcat'], True, (), '다 나열해봐') and 'answer from this list' in A.told([], ['bibcat'], True, (), '무슨 도구 있어?') and 'answer from this list' in A.told([], ['bibcat'], True), 'answered from the list only when asked of tools')
check('ask again naming dbcat' in A.no_changes('dbcat') and 'these tabs' in A.box_context('tabcat'), 'notes: no changes given, the box\'s context')
check(A.look_first(['bibcat'], named=True).startswith('[askcat') and 'writing included' in A.look_first(['bibcat'], named=True)
      and 'search the web next' in A.look_first(['bibcat'], web_next=True) and 'search the web' not in A.look_first(['bibcat']), 'look_first: named, web next')
check(A.change_note(['bibcat_find'], ['bibcat_find', 'dbcat_list']).startswith('[askcat') and 'Now given' not in A.change_note(['bibcat_find'], ['bibcat_find', 'dbcat_list']), 'change_note, plainly')

# ---------- what the person unticked (perm.py), and earlier answers' outcomes (plugin.outcome_line) ----------
view = {'blocks': [{'type': 'checks', 'id': 'rows', 'rows': [{'id': 'a', 'text': 'Tag A'}, {'id': 'b', 'text': 'Tag B'}, {'id': 'c', 'text': 'Tag C'}]},
                   {'type': 'tree', 'id': 't', 'checks': True, 'nodes': [{'id': 'n1', 'name': 'Speech', 'children': [{'id': 'n2', 'name': 'Chain-of-Thought'}]}]}]}
left = perm.left_out(view, {'rows': ['a', 'c'], 't': ['n1']})
check(left == ['Tag B', 'Chain-of-Thought'], f'unticked rows and nodes: {left}')
check('Chain-of-Thought' in perm.left_note(left) and "don't propose them again" in perm.left_note(left) and perm.left_note([]) == '', 'the unticked note')
turn = {'said': [{'tool': 'bibcat_organize', 'what': 'Organize 12 references', 'said': 'once', 'left': ['Chain-of-Thought']}, {'tool': 'ask_person', 'what': 'Which?', 'said': 'no', 'kind': perm.QUESTION}],
        'steps': [{'app': 'bibcat', 'id': 's0123456789', 'label': 'Organize'}]}
line = plugin.outcome_line(turn, lambda st: 'done')
check(line.startswith('[askcat') and 'bibcat_organize (Organize 12 references): allowed' in line and 'left as they were: Chain-of-Thought' in line
      and 'a question (Which?): skipped' in line and 's0123456789' in line and 'not undone' in line and 'bibcat_undo' in line, f'an outcome line: {line!r}')
check(plugin.outcome_line({'said': [{'tool': 'x', 'said': 'scope'}]}) == '' and plugin.outcome_line({}) == '', 'nothing to tell')
check('since undone' in plugin.outcome_line(turn, lambda st: 'undone'), 'an undone step said so')
# (task 57 D: the answer just before undone since: the newest question carries a note to read it again)
from types import SimpleNamespace
_trash, _core = plugin.trash_of, plugin.app.core
pturn = {'id': 'a1', 'role': 'assistant', 'steps': [{'app': 'pdfcat', 'id': 's1e6a6b2', 'label': 'Highlight on p. 21'}]}
plugin.trash_of = lambda uid, chat: {'turns': [pturn]}
for state, want in (('undone', True), ('done', False)):
    plugin.app.core = SimpleNamespace(steps=SimpleNamespace(get=lambda user, app_, id_, state=state: {'state': state}))
    ms = plugin._with_outcomes({'id': 1}, 'c1', [{'role': 'user', 'content': 'p.21 강조해 줘'}, {'role': 'assistant', 'id': 'a1', 'content': '강조했어요.'}, {'role': 'user', 'content': '남은 게 뭐야?'}])
    check(('read it again with pdfcat' in ms[-1]['content'] and 'Highlight on p. 21 in pdfcat' in ms[-1]['content']) == want and ms[-1]['content'].startswith('남은 게 뭐야?'), f'undone since ({state}): told to read again: {ms[-1]["content"]!r}')
plugin.trash_of, plugin.app.core = _trash, _core

# ---------- a box that can't draw a question (perm.py) ----------


class Core:
    class db:
        one = staticmethod(lambda *a: None)
    sync_head = staticmethod(lambda *a: 0)


p = perm.Permits(Core(), 1, 'ask')
p.each = True
p.card, p._answer = {'id': 'k', 'kind': perm.QUESTION, 'tool': 'ask_person', 'view': {'blocks': [{'type': 'field', 'id': 'f', 'label': 'x', 'kind': 'text', 'required': True}]}}, None


async def boxless():
    p._answer = asyncio.get_running_loop().create_future()
    ok = p.answer('k', 'once')
    return ok, p._answer.result(), p._boxless
ok, said, flag = asyncio.run(boxless())
check(ok and said[0] == 'no' and flag, f'a box\'s Allow with nothing on a question: skipped ({said}, {flag})')
check('window' in perm.BOXLESS['en'] and '양식' in perm.BOXLESS['ko'], 'and the model told why')
p.ui = 'ko'
check(p.lang() == 'ko', 'the page\'s language for a card\'s words')
# ---------- a tool's text shown as it is (shown.py, apptools.VERBATIM) ----------
from askcat_server import shown
sh = shown.Shown()
check(sh.verbatim('@article{a,\n  title={X}\n}', 'bibtex') and not sh.verbatim('@article{a,\n  title={X}\n}', 'bibtex') and sh.placed() == '```bibtex\n@article{a,\n  title={X}\n}\n```\n\n', 'BibTeX shown once, as a code block')
check(A.VERBATIM[('bibcat', 'export')]({'format': 'bibtex'}) == 'bibtex' and A.VERBATIM[('bibcat', 'export')]({'format': 'csl-json'}) == 'json' and "Don't retype" in A.VERBATIM_NOTE, 'bibcat\'s export, by its format')
check(A.verbatim_brief('@misc{hu2021lora,\n  title = {X}\n}\n\n@inproceedings{devlin2019bert,\n  title = {Y}\n}\n', 'bibtex') == 'BibTeX of 2 references (keys: hu2021lora, devlin2019bert).'
      and A.verbatim_brief('[\n {}\n]', 'json') == 'JSON: 3 lines.', 'what a model is told of a text shown as it is: what it is, not the text (task 57, N5)')
check('bibcat_export once with all their ids' in A.verbatim_note('인용한 논문들의 BibTeX를 bibcat에서 가져와 줘.', ['bibcat_find', 'bibcat_export'])
      and A.verbatim_note('인용한 논문들의 BibTeX', ['bibcat_find']) == '' and A.verbatim_note('LoRA 논문 요약해 줘', ['bibcat_export']) == '', 'BibTeX asked for: how to export, with the tool given')
check("outside the person's library" in A.OUTSIDE[('bibcat', 'related')] and "say plainly" in A.OUTSIDE_NOTE and "aren't theirs" in A.look_first(['bibcat'], named=True)
      and 'pick the words yourself' in A.look_first(['bibcat'], named=True), 'works from outside the library told so (task 57, N1)')
check(P.left_to_you('라이브러리에서 직접 찾아서 써 줘. 키워드는 네가 정해.') and P.left_to_you('Pick the topic, up to you.') and not P.left_to_you('키워드는 LoRA로 정해 줘.'),
      'a choice left to the model (task 57, N7)')
rel_ = {'app': 'bibcat', 'name': 'related'}
check(A.outside_unasked(rel_, 'bibcat에서 "fine-tuning"으로 검색해서 나온 논문들로 related work 문단을 써 줘.') and not A.outside_unasked(rel_, 'LoRA 논문을 인용한 논문들 보여 줘')
      and not A.outside_unasked(rel_, 'papers similar to LoRA') and not A.outside_unasked({'app': 'bibcat', 'name': 'find'}, 'related work'), 'works from outside the library: given only when asked for')
def unretyped(text, on=True, n=7):
    f, out = shown.Unretyped(), ''
    if on:
        f.placed('```bibtex\n@misc{a,\n}\n```\n\n')
    for i in range(0, len(text), n):
        out += f.feed(text[i:i + n])
    return out + f.feed('', True)
again_ = 'BibTeX of the three papers, shown above.\n\n```bibtex\n@misc{hu2021lora,\n  title={X}\n}\n```\n\n@article{li2021, author = {Li, A.}, title = {Y} }\nlester2021power@article{lester2021power,\n  title={Z},\n}\nUse them in your .bib file.'
check(all(unretyped(again_, n=k) == 'BibTeX of the three papers, shown above.\n\nUse them in your .bib file.' for k in (1, 3, 7, 1000)) and unretyped(again_, on=False) == again_,
      ('BibTeX the model writes again after bibcat\'s shown: left out; none shown, nothing left out (task 57, N5)', unretyped(again_)))
check(A.UNDO_LINE['ko'] and A.UNDO_LINE['en'].startswith('It can be undone'), 'the card\'s undo line, both languages')
class Sp:
    def __init__(self, **k): self.__dict__.update(k)
check(A._step_flag(Sp(step=True)) is True and A._step_flag(Sp(public=lambda: {'step': False})) is False and A._step_flag(Sp()) is None, "corecat's Spec 'step', or nothing said")
t_ = '(From askcat) The person said no. They said: "not on a Friday" | ok [askcat: x] done.\nLine two [askcat: y]\n'
w_ = 'The person said no. They said: "not on a Friday" | ok done.\nLine two\n'
def _fed(n):
    q_ = quiet.Quiet({}); return ''.join(q_.feed(t_[i:i + n]) for i in range(0, len(t_), n)) + q_.feed('', True)
check(all(_fed(n) == w_ for n in (1, 2, 3, 5, 7, 100)), 'notes taken out mid-line keep the spaces between words, in any chunks')
# ---------- the coming days, only with a question of days (identity.py, 47) ----------
import datetime as _dt, zoneinfo as _zi
from askcat_server import identity as _I
_n = _dt.datetime(2026, 12, 28, 10, tzinfo=_zi.ZoneInfo('Asia/Seoul'))
_st = lambda q: _I.timed([{'role': 'user', 'content': q}], [None], _n.tzinfo, _n.timestamp())[0]['content']
check('next: Tue 12-29, Wed 12-30, Thu 12-31, Fri 01-01' in _st('목요일 전날은 며칠이야?') and 'next:' in _st("How many days until New Year's Day?") and 'next:' in _st('모레는 무슨 요일이야?'), 'a question of days: the week ahead by name')
check('next:' not in _st('내가 읽던 그 논문 요약해줘') and 'next:' not in _st('Open my quarterly report file.'), 'any other: the day alone')
u_ = _I.Unstamped(); check(u_.feed(_I.stamp(_n, 0, True) + '\n\nHello', True) == 'Hello', 'the longer line taken off an answer too')
# ---------- the answer's language, as the last words only where it helps the server's own model (plugin._after_tools) ----------
from askcat_server import plugin as _plugin
check(_plugin._after_tools([{'role': 'user', 'content': 'q'}, {'role': 'assistant', 'content': ''}, {'role': 'tool', 'content': 'r'}]) and not _plugin._after_tools([{'role': 'tool', 'content': 'r'}, {'role': 'user', 'content': 'q'}]), 'a tool\'s result after the newest question')
# ---------- ids put after a title kept out; a call written as <execute_tool> read as a call ----------
t_ = '가장 최근에 보신 논문("Sparse attention", ID: r01)과 다른 것 (id: 3f2a9c1e-1111-2222-3333-444455556666)에 태그를 붙였어요.\n'
def _fed2(n):
    q_ = quiet.Quiet({}); return ''.join(q_.feed(t_[i:i + n]) for i in range(0, len(t_), n)) + q_.feed('', True)
check(all('r01' not in _fed2(n) and '3f2a' not in _fed2(n) and '("Sparse attention"' in _fed2(n) and '다른 것에 태그' in _fed2(n) for n in (1, 4, 100)), 'ids after titles kept out of the answer')
check(quiet.clean('A good (idea) here, (ids are hard), and (ID 7).', {}) == 'A good (idea) here, (ids are hard), and.', 'a word like "idea" kept: only an id with its colon or space')
from askcat_server import leaked as _L
class _T:
    def __init__(self, n): self.name, self.params = n, {}
    def spec(self): return {'function': {'parameters': {}}}
lk_ = _L.Leaked(['bibcat_outline']); said_ = lk_.feed('먼저 확인하겠습니다. <execute_tool> bibcat_outline{} </execute_tool> 현재 라이브러리') + lk_.end()
check(said_ == '먼저 확인하겠습니다. ' and lk_.call([_T('bibcat_outline')]) == ('bibcat_outline', {}), 'a call written as <execute_tool> … </execute_tool>, mid-answer: run, what came after it not shown')
# ---------- a dev-server chat (task 55): a bare tool's name in prose, and a promise with no call ----------
q_ = quiet.Quiet({}, apps=['dbcat', 'bibcat'])
said_ = ''.join(q_.feed(x) for x in ('지금 바로 dbcat_wri', 'te_text를 사용해서 파일에 내용을 쓸게. ', 'Then `bibcat_find(q="x")` and dbcat.\n')) + q_.feed('', True)
check('dbcat_write_text' not in said_ and 'bibcat_find' not in said_ and '지금 바로 dbcat를 사용해서' in said_ and 'Then bibcat and dbcat.' in said_, "an app's tool by its bare name, given or not, in Korean and English: the app's name")
check(quiet.Quiet({}, True, ['dbcat']).feed('dbcat_write_text', True) == 'dbcat_write_text', '... unless they asked about the tools')
for x_ in ('잠시만 기다려봐.', '지금 바로 dbcat_write_text를 사용해서 파일에 내용을 쓸게.', '좋아요, 바로 정리할게요.', 'Wait a moment.', "OK, I'll write it to the file now."):
    check(P.promises(x_), f'a promise: {x_}')
for x_ in ('파일에 내용을 썼어요.', '어떤 파일에 쓸까요?', 'Here is the summary of the paper.', "I'll need the file's name: which one?", '```\nwait a moment\n```\nDone below.'):
    check(not P.promises(x_), f'not a promise: {x_}')
f_ = P.promised([{'full': 'dbcat_write_text', 'app': 'dbcat', 'kind': 'change'}])
n1_, n2_ = f_('잠시만 기다려봐.', []), f_('잠시만 기다려봐.', [])
from askcat_server.tools import Honest as _Honest, Unsaid as _Unsaid
check(n1_ and isinstance(n1_, _Unsaid) and 'no tool was called' in n1_ and 'dbcat_write_text' in n1_ and "don't say it can't be done" in n1_ and isinstance(n2_, _Honest) and "haven't changed anything" in n2_ and P.promised([]) is None,
      'a promise with no call: told once to make the call, or say what is missing; again: the honest line')
# (next-47: more promises; a "shall I go on?" in words only after an ask or an agreement; placeholders; a short yes after a proposal)
for x_ in ('진행할게.', '시작한다!', '작업을 시작하겠습니다.', '바로 하겠습니다.', '이제 정리를 진행합니다.', "I'll start now.", 'Starting now.', 'One moment.', "OK, I'll proceed with the split."):
    check(P.promises(x_), f'a promise: {x_}')
for x_ in ('이대로 진행할까?', '이렇게 나눠도 될까요?', '진행해도 괜찮을까요? 😊', 'Shall I proceed?', 'Do you want me to go ahead?'):
    check(P.asks_to_go(x_) and not P.promises(x_), f'asks whether to go on: {x_}')
for x_ in ('어떤 이름으로 할까요?', '컬렉션 이름을 뭐로 할까요?', 'Which collection do you mean?', '이 논문은 2021년에 나왔어요.', 'Is this the paper you meant?'):
    check(not P.asks_to_go(x_) and not P.promises(x_), f'neither: {x_}')
for x_ in ('(여기에 목록이 표시됨)', '(list goes here)', '[목록]', '(items shown here)', '<list>', '[여기에 참고문헌 목록]', '(목록 표시 예정)', '(The full list will be shown here)'):
    check(P.placeholders(f'그룹 1:\n- {x_}\n') == [x_], f'a placeholder: {x_}')
for x_ in ('[목록](https://example.org)', '(Hu et al., 2021)', '(예: 비전, 언어)', '[1] Attention is all you need', '(목록에서 하나를 골라 주세요)', '<b>list</b>', '(the list of 12 papers)', '- [ ] todo', '```\n(list goes here)\n```'):
    check(not P.placeholders(x_), f'not a placeholder: {x_}')
check(P.unplaced('그룹 1:\n- (여기에 목록이 표시됨)\n그룹 2: (list goes here)\n끝') == '그룹 1:\n그룹 2:\n끝', 'placeholders taken out, lines of one gone')
for x_ in ('제안대로 하자', '그렇게 해', '좋아', '응', '해줘', '시작해줘', '네 진행해주세요', '좋아 그렇게 해줘', 'go ahead', 'yes do it', 'Yes, go ahead.'):
    check(P.agreed(x_, '이렇게 4개로 나눌까요?') and not P.agreed(x_, ''), f'a yes after a proposal: {x_}')
for x_ in ('좋아하는 논문 찾아줘', '왜 시작을 안하니', 'yes but call the third group Theory', '이 컬렉션 안에서 주제별로 하위 컬렉션으로 나눠줘 그리고 태그도'):
    check(not P.agreed(x_, '이렇게 4개로 나눌까요?'), f'not a short yes: {x_}')
check(not P.change_asked('이 컬렉션 안에서 주제별로 하위 컬렉션으로 나눠줘 먼저 어떻게 나눌지 제안만 해 줘.') and not P.change_asked('Organize my library, but just suggest a plan first.') and P.change_asked('이 컬렉션 안에서 주제별로 하위 컬렉션으로 나눠줘') and P.change_asked('Organize my library') and not P.change_asked('이 논문 요약해줘') and not P.change_asked('what is LoRA?'), 'a change asked for')
CH_ = [{'full': 'bibcat_organize', 'app': 'bibcat', 'kind': 'change'}, {'full': 'bibcat_outline', 'app': 'bibcat', 'kind': 'read'}]
f_ = P.promised(CH_, True, True)
n1_ = f_('4개 그룹으로 나눴어요. 이대로 진행할까?', [('bibcat_outline', '…')])
n2_ = f_('네, 이대로 진행할까요?', [])
check(isinstance(n1_, _Unsaid) and 'asked again whether to go on' in n1_ and 'card is how they approve' in n1_ and isinstance(n2_, _Honest) and n2_ == '아직 아무것도 바꾸지 못했어요. 한 번 더 부탁해 주세요.', 'asked for: a "shall I go on?" is re-asked once, then the honest line in Korean')
check(P.promised(CH_, False)('이대로 진행할까요?', []) is None, '... not when nothing was asked for or agreed to')
f_ = P.promised(CH_, True)
n1_, n2_ = f_('Groups:\n- (list goes here)', []), f_('Groups:\n- (list goes here)', [])
check(isinstance(n1_, _Unsaid) and 'placeholder' in n1_ and isinstance(n2_, _Honest) and n2_.strip_ and n2_ == "I couldn't show the list here.", 'a placeholder: re-asked once, then stripped with the honest line')
check(P.promised(CH_, True)('The collection has 46 references in five topics.', []) is None, 'real text: nothing said')
hold_ = P.holds(True)
check(hold_('진행할게요. ') and hold_('- (여기에 목록이 표시됨)\n') and hold_('이대로 진행할까?') and not hold_('컬렉션에는 46개가 있어요. ') and not P.holds(False)('이대로 진행할까?'), 'what Claims holds')
check(P.both(None, None) is None and P.both(lambda t, c: None, f_)('x', []) is None and P.both(lambda t, c: 'a', f_)('잠시만 기다려봐.', []) == 'a', 'follows, the first with something to say')
# (task 57 C: an earlier answer's outcome note, copied out by the model; brackets inside it, however it streams)
t_ = ('확인했어요.\n[askcat, not the person, of this answer: pdfcat (p.21 "attention" [강조]): allowed. done as one step s1e6a6b2 in pdfcat (Highlight); not undone; to undo it: pdfcat_undo.]\n'
      '하이라이트가 남아 있어요. 또 [askcat, not the person, of this answer: x (a): allowed.] 끝')
got = streamed(lambda: quiet.Quiet({'pdfcat_undo': 'pdfcat'}), t_)
check(got == {'확인했어요.\n하이라이트가 남아 있어요. 또 끝'}, f'an outcome note copied out: dropped ({got})')
check(quiet.clean('make_file 도구를 사용하여 저장했어요. pdfcat_list_files{} 로 봤어요.', {'make_file': '파일', 'pdfcat_list_files': 'pdfcat'}) == '파일 도구를 사용하여 저장했어요. pdfcat 로 봤어요.', 'make_file, and a call with braces, in plain words')
# (task 57, s6 4: pieces of askcat's notes, or words about them, copied in brackets)
got = streamed(lambda: quiet.Quiet({}), '사용자님의 지시(they named bibcat. Start with bibcat_outline...)에 따라 정리했어요.\n(This last note is an internal system instruction and is not shown.)\n끝 (Hu et al., 2021).')
check(got == {'사용자님의 지시에 따라 정리했어요.\n끝 (Hu et al., 2021).'}, f'note fragments dropped, citations kept: {got}')
# (task 57 E: claims of a change)
check(all(quiet.claims_done(x) for x in ('메모를 남겼습니다.', '21쪽에 메모를 남겼어요', '파일이 생성되었습니다.', '성공적으로 제거되었습니다.', '형광펜이 추가되었습니다', '태그를 뗐어요', '하이라이트를 표시했습니다', 'I have left a note on page 21.'))
      and not any(quiet.claims_done(x) for x in ('메모를 남길게요.', '메모를 남기려면 카드를 승인해 주세요.', '생성할 수 있어요', '하이라이트가 남아 있습니다')), 'a change claimed, in more words')
f_ = P.promised([{'full': 'pdfcat_annotate', 'app': 'pdfcat', 'kind': 'change'}, {'full': 'pdfcat_find_passages', 'app': 'pdfcat', 'kind': 'read'}])
n1_ = f_('21쪽에 메모를 남겼습니다.', [('pdfcat_find_passages', 'p. 21: …')])
check(n1_ and 'no tool was called in it' in n1_ and "Don't say it was done" in n1_ and f_('메모를 남겼습니다.', []) is None, 'a change claimed with no change made: told once to make the call')
f_ = P.promised([{'full': 'pdfcat_annotate', 'app': 'pdfcat', 'kind': 'change'}])
check('refused' in (f_('메모를 남겼습니다.', [('pdfcat_annotate', 'pdfcat_annotate: "x" is not on page 22. It is on page 21.')]) or ''), 'after the app refused it: told it was refused')
f_ = P.promised([{'full': 'pdfcat_annotate', 'app': 'pdfcat', 'kind': 'change'}])
check(f_('메모를 남겼습니다.', [('pdfcat_annotate', 'Done: 1 note on p. 21.')]) is None, 'a change made: nothing said')
# (task 57, after the merge: an earlier file's line, `![…](askcat:<old id>)`, written as if one was made now: a claim with no call)
check(quiet.chips('저장했어요.\n\n![LoRA 리뷰](askcat:n0ld1d)\n```\n![x](askcat:incode)\n```') == ['n0ld1d'] and quiet.claims_done('여기 있어요.\n\n![LoRA 리뷰](askcat:n0ld1d)', ())
      and not quiet.claims_done('여기 있어요.\n\n![LoRA 리뷰](askcat:n0ld1d)', ['n0ld1d']) and not quiet.claims_done('여기 있어요.\n\n![LoRA 리뷰](askcat:n0ld1d)') and quiet.chips('파일을 생성했습니다.\n\n[R.md](askcat:0f05a9a3)') == ['0f05a9a3'], 'an earlier file\'s line: a claim where the files made are given and it is not one of them')
f_ = P.promised([{'full': 'dbcat_move', 'app': 'dbcat', 'kind': 'change'}])
check('no tool was called in it' in (f_('정리한 파일이에요.\n\n![요약](askcat:n0ld1d)', []) or '') and P.promised([{'full': 'dbcat_move', 'app': 'dbcat', 'kind': 'change'}])('정리한 파일이에요.\n\n![요약](askcat:n0ld1d)', [('make_file', 'Made "요약.md"')]) is None,
      "... told so once with no call; not after make_file ran")
from askcat_server import apptools as AT_
check('matched_in' in AT_.FOUND_NOTE and 'only in its abstract' in AT_.FOUND_NOTE and 'in: "title"' in AT_.FOUND_NOTE, "FOUND_NOTE: bibcat dev11's matched_in and in: \"title\"")
print(f'ok: {checks} checks')
