"""Which apps' tools a question to the server's own models is given (apppicks.py, task 47): the apps by meaning (the nearest; the next
when it's as near; none under LOW), their tools that read and their nearest that change, at most MOST; the apps the chat used after them;
the vectors kept by model and text, each text embedded once; no embedding model, or a failure: every tool that reads. Made-up vectors,
no model. Run: uv run python tests/test_app_picks.py"""
import _folder  # (first)
import asyncio, json, contextlib, io
from askcat_server import apppicks as P


def spec(app, name, kind='read', what='x'):
    return {'app': app, 'name': name, 'full': f'{app}_{name}', 'description': what, 'kind': kind, 'touches': {'en': f'your {app}', 'ko': f'{app} 것'}}


SPECS = [spec('bibcat', 'find'), spec('bibcat', 'get'), spec('bibcat', 'tag', 'change'), spec('bibcat', 'trash', 'change'), spec('bibcat', 'share', 'lasting'),
         spec('dbcat', 'list'), spec('dbcat', 'read_file'), spec('dbcat', 'write_text', 'change'), spec('tabcat', 'search')]
full = lambda got: [s['full'] for s in got]

# ---------- what's embedded ----------
t = P.tool_text(spec('dbcat', 'list', what="List what's in a folder."))
assert t == "dbcat_list: List what's in a folder. [your dbcat, dbcat 것]", t
a = P.app_text('bibcat', SPECS)
assert a.startswith('bibcat: reference manager') and '논문' in a and a.endswith('your bibcat; bibcat 것'), a
assert P.app_text('notes', [spec('notes', 'find')]) == 'notes: your notes; notes 것'
assert P.asked_texts(['first', '  ', 'second', 'third']) == ['third', 'second'] and P.asked_texts([]) == [] and P.asked_texts(['x' * 5000])[0] == 'x' * 2000

# ---------- choosing, from the scores ----------
tool = lambda **k: [k.get(s['full'], 0.1) for s in SPECS]
got, how = P.choose(SPECS, {'bibcat': 0.50, 'dbcat': 0.40, 'tabcat': 0.30}, tool(bibcat_tag=0.6, bibcat_find=0.5, bibcat_trash=0.2, bibcat_share=0.3, bibcat_get=0.4))
assert how == 'one' and full(got) == ['bibcat_find', 'bibcat_get', 'bibcat_tag'], (how, full(got))  # (its READS nearest reads, then those that change among its TOP nearest)
got, how = P.choose(SPECS, {'bibcat': 0.50, 'dbcat': 0.40, 'tabcat': 0.30}, tool(bibcat_tag=0.6, bibcat_find=0.5, bibcat_trash=0.2, bibcat_share=0.3, bibcat_get=0.4), change=True)
assert how == 'one' and full(got) == ['bibcat_find', 'bibcat_get', 'bibcat_tag', 'bibcat_share', 'bibcat_trash'], (how, full(got))  # (a change asked: its TOP_ONE nearest that change, the one app)
got, how = P.choose(SPECS, {'bibcat': 0.50, 'dbcat': 0.40, 'tabcat': 0.30}, tool(bibcat_tag=0.6, bibcat_find=0.5, bibcat_trash=0.2, bibcat_share=0.3, bibcat_get=0.4), named=['dbcat'])
assert {'bibcat_tag', 'dbcat_list'} <= set(full(got)), full(got)  # (a named app's tools too)
got, how = P.choose(SPECS, {'bibcat': 0.50, 'dbcat': 0.48, 'tabcat': 0.30}, tool())
assert how == 'two' and {'bibcat_find', 'bibcat_get', 'dbcat_list', 'dbcat_read_file'} <= set(full(got)) and 'tabcat_search' not in full(got), full(got)
got, how = P.choose(SPECS, {'bibcat': P.LOW - 0.01, 'dbcat': 0.2, 'tabcat': 0.1}, tool())
assert (got, how) == ([], 'none')
got, how = P.choose(SPECS, {'bibcat': P.LOW - 0.01, 'dbcat': 0.2, 'tabcat': 0.1}, tool(), used=['tabcat'])
assert how == 'used' and full(got) == ['tabcat_search'], (how, full(got))  # (about none of them, in a chat that used tabcat: its tools still)
got, how = P.choose(SPECS, {'bibcat': 0.1, 'dbcat': 0.6, 'tabcat': 0.1}, tool(), used=['tabcat'])
assert how == 'one' and full(got)[-1] == 'tabcat_search' and full(got)[0].startswith('dbcat_'), full(got)  # (the nearest first, the used after)
many = [spec('big', f't{n}') for n in range(30)]
assert len(P.choose(many, {'big': 0.9}, [0.5] * 30)[0]) == P.READS  # (its nearest READS of those that read)
assert P.choose([], {}, []) == ([], 'none')
assert full(P.reads(SPECS)) == ['bibcat_find', 'bibcat_get', 'dbcat_list', 'dbcat_read_file', 'tabcat_search']

# ---------- the whole way: embedded once, kept by model and text; the fallback ----------
DIMS = {'bibcat': 0, 'dbcat': 1, 'tabcat': 2}
asked = []


def vec(text):
    """Made up: a text near the app it names, the question 'paper' near bibcat"""
    v = [0.05, 0.05, 0.05]
    for app, i in DIMS.items():
        if text.startswith(app) or (app == 'bibcat' and 'paper' in text):
            v[i] = 1.0
    return v


async def embed(model, texts):
    asked.append((model, list(texts)))
    return [vec(t) for t in texts]


async def model_of(): return 'ollama/bge-m3'


P.forget()
got, how = asyncio.run(P.pick(SPECS, ['summarize the paper'], (), model_of, embed))
assert how == 'one' and {s['app'] for s in got} == {'bibcat'} and 'bibcat_find' in full(got), (how, full(got))
assert len(asked) == 1 and len(asked[0][1]) == 3 + len(SPECS) + 1, asked  # (the apps, the tools, the question: one call)
got, how = asyncio.run(P.pick(SPECS, ['summarize the paper'], (), model_of, embed))
assert len(asked) == 1  # (all kept)
asyncio.run(P.pick(SPECS, ['summarize the paper', 'and that paper?'], (), model_of, embed))
assert len(asked) == 2 and asked[1][1] == ['and that paper?'], asked  # (only what's new)


async def other(): return 'ollama/another'
asyncio.run(P.pick(SPECS, ['summarize the paper'], (), other, embed)); assert len(asked[2][1]) == 3 + len(SPECS) + 1  # (another model: its own)
out = io.StringIO()
async def none(): raise ValueError('no embedding model')
async def broken(model, texts): raise RuntimeError('ollama down')
async def short(model, texts): return [[1.0]]
with contextlib.redirect_stdout(out):
    for m, e in ((none, embed), (model_of, broken), (other, short)):
        P.forget()
        got, how = asyncio.run(P.pick(SPECS, ['anything'], (), m, e))
        assert how == 'reads' and full(got) == full(P.reads(SPECS)), (how, full(got))
assert out.getvalue().count("could not be chosen by meaning") == 3 and 'anything' not in out.getvalue(), out.getvalue()
assert asyncio.run(P.pick(SPECS, [], (), model_of, embed)) == ([], 'none') and asyncio.run(P.pick([], ['x'], (), model_of, embed)) == ([], 'none')
# (the cache: the oldest let go past its size)
P.forget(); most_, P.CACHE_MOST = P.CACHE_MOST, 3
for n in range(5): P.keep('m', f't{n}', [n])
assert P.known('m', 't0') is None and P.known('m', 't4') == [4] and len(P._vectors) == 3
P.CACHE_MOST = most_; P.forget()
# ---------- a picked app skill, for the server's own models: the tools it names, ask_person, the note when an answer ends in words ----------
SK = {'name': 'bibcat:organize', 'app': 'bibcat', 'body': 'Read with `bibcat_find`, ask with `ask_person` if unsure, then one `bibcat_tag` call. Not dbcat_list; not bibcat_nothing.'}
assert full(P.named_in([SK], SPECS)) == ['bibcat_find', 'bibcat_tag'], full(P.named_in([SK], SPECS))  # (its own app's only, as named; none it doesn't have)
assert P.names_ask([SK]) and not P.names_ask([{**SK, 'body': 'no form here; not ask_personal'}]) and P.named_in([], SPECS) == []
note = P.follow_up([SK], SPECS, True)
said = note('I would tag them.', [('bibcat_find', '{"references": []}')])
assert 'no change was made yet' in said and 'call of bibcat_tag' in said and 'ask_person' in said and 'did nothing' not in said, said
assert note('again', [('bibcat_find', 'x')]) is None  # (again only after another call)
said = note('Done, I think.', [('bibcat_find', 'x'), ('bibcat_tag', 'bibcat_tag: Line 1 is not a step')])
assert 'was refused' in said and 'ask_person' not in said, said  # (a refused call: called again, fixed)
assert note('x', [('bibcat_find', 'x'), ('bibcat_tag', 'bibcat_tag: no'), ('bibcat_find', 'y')]) is not None and note('x', [*[('bibcat_find', 'x')] * 9]) is None  # (FOLLOW_MOST)
note = P.follow_up([SK], SPECS, False)
assert note('x', [('bibcat_tag', 'Tagged 2.')]) is None  # (the change made (or a card answered): nothing said)
assert 'ask_person' not in note('x', []) and P.follow_up([SK], [s for s in SPECS if s['kind'] == 'read'], True) is None  # (no change tool given: no note)
from askcat_server import skills as S_
assert S_.inline({'name': 'a:b', 'body': 'Step one.'}, 100).endswith('Step one.') and 'already loaded' in S_.inline({'name': 'a:b', 'body': 'x'}, 100)
assert S_.inline({'name': 'a:b', 'body': 'x' * 50}, 10).endswith('[Cut here: load the skill with the tool skill for the rest.]') and S_.inline({'name': 'a:b', 'body': 'x'}, 0) == ''
# ---------- next-44 ----------
# (a skill loaded with the `skill` tool in this answer: the same follow-up as one put in the system prompt)
LOADED = []
note = P.follow_loaded(lambda: LOADED, SPECS, True)
assert note('I will organise them.', []) is None  # (nothing loaded yet)
LOADED.append(SK)
said = note('I will organise them.', [('skill', '[The skill "bibcat:organize" of the app bibcat, loaded.')])
assert 'no change was made yet' in said and 'call of bibcat_tag' in said, said
assert note('x', [('skill', 'x'), ('bibcat_tag', 'Tagged 2.')]) is None  # (made: nothing said)
assert P.follow_loaded(lambda: [SK], [s for s in SPECS if s['kind'] == 'read'], True) is None
note = P.follow_loaded(lambda: [SK], SPECS, False)
assert 'ask_person' not in note('서재를 정리할게요.', [('skill', 'x')])  # (ko, no ask_person given)
# (the skill gate's scores, for the log: names and numbers only)
rows = P.gate_scores([SK, {'name': 'dbcat:tidy', 'app': 'dbcat'}], [0.58, 0.61], [0.60, 0.40], {'bibcat'}, [SK], [])
assert [r['skill'] for r in rows] == ['dbcat:tidy', 'bibcat:organize'] and rows[1] == {'skill': 'bibcat:organize', 'score': 0.58, 'contrast': 0.6, 'app_in': True, 'told': True, 'inline': False}, rows
seen = {}
async def model_q(): return 'm'
async def emb(model, texts): return [[1.0, float(len(t) % 5)] for t in texts]
P.forget(); asyncio.run(P.pick_skills([{**SK, 'description': 'Organise the library'}], ['tidy my library'], model_q, emb, {'bibcat'}, seen))
assert seen['how'] in ('near', 'none') and seen['scores'][0]['skill'] == 'bibcat:organize' and 'tidy' not in json.dumps(seen), seen
# (a tool named in the answer's words, none called: told once, en and ko; not with a call, not in code, not when asked about the tools)
note = P.named_uncalled(['tabcat_recently_deleted', 'tabcat_restore', 'make_file'])
said = note('tabcat_recently_deleted를 사용하여 최근 삭제한 것을 확인하실 수 있습니다.', [])
assert 'you named tabcat_recently_deleted' in said and 'Never quote' in said and note('tabcat_restore again', []) is None, said  # (once)
note = P.named_uncalled(['tabcat_restore'])
assert note('Use tabcat_restore to bring it back.', [('tabcat_recently_deleted', '[]')]) is None and note('```\ntabcat_restore()\n```', []) is None
assert note('You can use `tabcat_restore`.', []) is not None and P.named_uncalled(['tabcat_restore'], off=True) is None
from askcat_server import quiet as Q_, tools as T_, memory as M_, suits as SU_, workspace as W_, language as L_
# (a change claimed with none made: the claim held, sentence by sentence, till the round ends)
for t in ('2페이지에 형광펜으로 표시했습니다.', '컬렉션에 넣었습니다', '파일을 옮겼습니다.', "I've highlighted it.", 'Done.'):
    assert Q_.claims_done(t), t
for t in ('표시할게요.', '정리해 드릴까요?', '저장할 수 있어요.', 'I can highlight it.', '요약하면 다음과 같습니다.'):
    assert not Q_.claims_done(t), t
c_ = T_.Claims(True); out_ = ''.join(c_.feed(x) for x in ['찾았어요. ', '2페이지에 형광펜으로 ', '표시했습니다.', ' 더 필요하면 말해 주세요.'])
assert out_ == '찾았어요. ' and c_.end() == '2페이지에 형광펜으로 표시했습니다. 더 필요하면 말해 주세요.', out_
c_ = T_.Claims(True); out_ = ''.join(c_.feed(x) for x in ['I found it. ', 'Shall I ', 'highlight it?'])
assert out_ == 'I found it. ' and c_.end() == 'Shall I highlight it?'
assert T_.Claims(False).feed('Done.') == 'Done.'
# (an app's tool's name in the words: its label in the answer's language, else its app's; an async `also` never called (no coroutine left))
import warnings as _w
class _T:
    def __init__(self, name, also): self.name, self.also = name, also
async def _about(a): return {'app': 'x'}
with _w.catch_warnings():
    _w.simplefilter('error')
    got_ = Q_.names_of([_T('tabcat_recently_deleted', lambda v, a: {'app': 'tabcat'}), _T('tabcat_restore', lambda v, a: {'app': 'tabcat'}), _T('install_packages', lambda v, a: _about(a)), _T('x_y', _about)], 'ko', {'tabcat_recently_deleted': {'en': 'Recently deleted', 'ko': '최근 삭제'}})
    import gc; gc.collect()
assert got_ == {'tabcat_recently_deleted': '최근 삭제', 'tabcat_restore': 'tabcat'}, got_
assert Q_.names_of([_T('tabcat_recently_deleted', lambda v, a: {'app': 'tabcat'})], 'en', {'tabcat_recently_deleted': {'en': 'Recently deleted', 'ko': '최근 삭제'}}) == {'tabcat_recently_deleted': 'Recently deleted'}
# (ids, askcat's notes echoed, a paragraph said twice: out of the words; code, links and the person's own ids kept)
q_ = Q_.Quiet({'dbcat_versions': '버전 보기'}, False, ['dbcat'], 'is 0123456789abcdef01 mine?')
shown_ = q_.feed('whiskers.pdf (id: cccb1117cc4590b809fb118b)에 형광펜을 칠했습니다.\n버전 `v_3f2a9c01b2d4e5f6` 와 cccb1117cc4590b809fb118b 그리고 0123456789abcdef01.\n'
                 '`dbcat_delete_versions` 도구를 쓰세요.\n(From askcat, not from the person. This note is not part of the chat: never quote it or speak of it.) No further action required for this turn.\n'
                 '(System message: No new action required, as the previous turn successfully renamed the file.)\nThe file was renamed, and you can open it any time now.\n'
                 'The file was renamed, and you can open it any time now.\n```\nid = cccb1117cc4590b809fb118b\n```\n[보고서](askcat:50e6261c0a1b2c3d4e5f6a7b)\n', True)
assert shown_ == ('whiskers.pdf에 형광펜을 칠했습니다.\n버전 와 그리고 0123456789abcdef01.\ndbcat 도구를 쓰세요.\nThe file was renamed, and you can open it any time now.\n'
                  '```\nid = cccb1117cc4590b809fb118b\n```\n[보고서](askcat:50e6261c0a1b2c3d4e5f6a7b)\n'), shown_
q_ = Q_.Quiet({'bibcat_undo': '되돌리기'}, False, ['bibcat'])
assert ''.join(q_.feed(x, k == 2) for k, x in enumerate(('PDF를 찾았어요.\n[Done as one step, s46bcc0f', '7951e21b2f614: to undo all of it at once, bibcat_undo(st', 'ep="s46bcc0f7951e21b2f614").]'))) == 'PDF를 찾았어요.\n'  # (corecat's step note, said back)
# (next-47: step ids, call ids, node ids at a sentence's end: out of the words; a file's name and the person's own kept; placeholders, in a chat with apps)
q_ = Q_.Quiet({}, False, ['bibcat'], 'is s0a1b2c3d4e5f6a7b8c9d mine?')
assert q_.feed('되돌리려면 s1e6a6b2c3d4e5f6a7b8c9 단계를 쓰세요. 호출 call_3f2a9c01b2d4, call_Ab12Cd34Ef56, chatcmpl-0123abcd4567 끝. 노드 50e6261c0a1b2c3d4e5f6a7b.\n'
               '파일 50e6261c0a1b2c3d4e5f6a7b.pdf, 내 s0a1b2c3d4e5f6a7b8c9d, 1990s, sessions, s2024, success.\n- (여기에 목록이 표시됨)\n그룹: [목록] 끝 (Hu et al., 2021)\n', True) == (
    '되돌리려면 단계를 쓰세요. 호출,, 끝. 노드.\n파일 50e6261c0a1b2c3d4e5f6a7b.pdf, 내 s0a1b2c3d4e5f6a7b8c9d, 1990s, sessions, s2024, success.\n그룹: 끝 (Hu et al., 2021)\n')
assert Q_.Quiet({}).feed('[목록]\n', True) == '[목록]\n'  # (no apps: a template's words are its own)
# (next-49: an id given with a name (a tool's result, the window's scope) said by that name, the words saying it's an id with it, as it streams too)
k_ = {}; Q_.learn(k_, '{"files": [{"id": "4ed843aa91bc77de", "name": "paper.pdf"}]}'); Q_.scoped(k_, 'The person is looking at d.pdf in pdfcat (the place): d.pdf (id: 1a2b3c4d5e).')
said_ = 'pdfcat file id 4ed843… 파일을 되돌릴까요? 파일 id 1a2b3c4d5e, unknown id abcdef1234.\n'
assert [''.join(q_.feed(said_[i:i + n], i + n >= len(said_)) for i in range(0, len(said_), n)) for n in (1, 4, 99) if (q_ := Q_.Quiet({}, False, ['pdfcat'], '', k_))] == ["'paper.pdf' 파일을 되돌릴까요? 'd.pdf', unknown id abcdef1234.\n"] * 3
assert P.change_asked('원래대로 돌려줘') and P.change_asked('undo that') and not P.change_asked('되돌리는 방법 알려줘') and P.asks_to_go('원래대로 되돌릴까요?') and P.promises('undo로 되돌릴게요.')  # (an undo asked: done now, never asked again)
assert Q_.Quiet({}).feed('두 논문(ID: 8812e0e0-2594-4ce6-b8ac-34f190ef2db3, f9722d42-7fac-45b6-84b0-5dfeb03e4cc9)을 넣었습니다.\n- [ ] 8812e0e0-2594-4ce6-b8ac-34f190ef2db3 읽기', True) == '두 논문을 넣었습니다.\n- [ ] 읽기'  # (nothing left of the ids' brackets; a checkbox kept)
# ("기억해줘: …" with remember given and not called: told once; not for "don't forget the title")
class _Here(M_.Here):
    def __init__(self, words, names): self.words, self.tools, self.asked = words, [_T(n, None) for n in names], M_.asks(words[-1])
for w_ in ('기억해줘: 나는 커피를 좋아해', 'Remember that I keep bees'):
    f_ = _Here([w_], ['remember']).follow()
    assert 'call remember now' in f_('알겠어요, 기억할게요.', []) and f_('x', []) is None, w_  # (once)
    assert _Here([w_], ['remember']).follow()('ok', [('remember', 'Remembered.')]) is None
assert _Here(['제목 잊지 마'], ['remember']).follow() is None and _Here(['기억해줘: x'], []).follow() is None
# (a picture attached and asked to be changed: draw_picture, once; en and ko)
for w_ in ('이 그림 고쳐줘', 'fix this picture'):
    f_ = SU_.follow(w_, 2)
    assert 'Call draw_picture now, with change "2"' in f_('어떻게 고칠까요?', []) and f_('x', []) is None and SU_.follow(w_, 2)('ok', [('draw_picture', 'drawn')]) is None
assert SU_.follow('이 그림 설명해줘', 1) is None and SU_.follow('이 그림 고쳐줘', None) is None
# (in a workspace, asked to run or work it out: a code block and no run, told once)
for w_ in ('파이썬으로 1부터 100까지 더해줘', 'compute the sum of 1 to 100 in Python'):
    f_ = W_.run_follow(w_)
    assert 'run it with run now' in f_('```python\nprint(sum(range(1, 101)))\n```', []) and f_('```python\nx\n```', []) is None
    assert W_.run_follow(w_)('The sum is 5050.', []) is None and W_.run_follow(w_)('```python\nx\n```', [('run', '5050')]) is None
    assert W_.asks_run(w_) and W_.CODE_WORDS.search(w_)
assert W_.run_follow('파이썬이 뭐야?') is None
# (the Korean hint: the page's own words)
assert '되돌리기' in L_.hint('ko') and L_.hint('en') == ''
print('test_app_picks: ok')
