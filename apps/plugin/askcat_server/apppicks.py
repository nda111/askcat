"""Which of the apps' tools a question to one of the server's own models is given (task 47). There is no Apps switch for CSW Studio's
apps: every app the account may use is there in every chat. An outside model is given all their tools; the server's own models are small
(gemma4:e4b) and do worse with sixty tools in front of them, so each question gets a short list chosen by meaning:

- each app's description (askcat's few words of it, ABOUT, and its tools' own words for what they reach, `touches`, en and ko) and each
  tool's `what` with them are embedded once with the admin's default embedding model (the same as /v1/embeddings without `model`:
  plugin._embed_model) and kept in memory, by the model and the text;
- the question, and the one before it, are embedded too: a text's score is how near it is to the newer, or (OLDER less) to the older;
- the apps: the nearest, if it's at LOW or more, and the next if it's within NEAR of it (two at most).
  Under LOW the question is about none of them: no app's tools. The apps already used in this chat come after, while there's room;
- of each app chosen, its tools that read (all of them: within an app, a tool's `what` tells a question's tool from the others less well
  than an app's words tell the apps apart; and reading is safe), and of those that change things, those among the app's TOP nearest the
  question; MOST in all, the nearest app's first. Two apps near alike (unsure): both apps' tools that read.
LOW, NEAR, TOP and MOST were measured with bge-m3 on invented questions that name no app, ko and en (tests/real_app_picks.py). If
there's no embedding model, or embedding fails or takes too long, every tool that reads is given (said in the server's log, never to
the person). A tool that wasn't picked still runs if the model names it (tools.rounds' `spare`): picking only shortens what it reads."""
import math
import re
from collections import OrderedDict

from . import quiet

LOW = 0.38     # (cosine, with bge-m3: the nearest app under this, the question is about none of them)
NEAR = 0.03    # (the second app goes too when it's this near the first)
TOP = 3        # (an app's tools that change things given: its nearest so many of them)
TOP_ONE = 5    # (the same, for the one app a question is about, or one the person named (task 55, 38: dbcat's folder and move weren't given))
READS = 9      # (an app's tools that read given: its nearest so many (6 lost the right one: tests/real_app_picks.py, 2026-12-28))
MOST = 16      # (tools given at most, every chosen app's tools that change things kept; task 40's list in the words before the chat stays short)
OLDER = 0.03   # (taken from how near a text is to the question before the newest)
WAIT = 20.0    # (seconds the embeddings may take, the model's turn waited for included; past that, as if there were none)
CACHE_MOST = 4096

# (what askcat says of CSW Studio's apps, in both languages: corecat gives an app no description of its own. Another app: its name and
# its tools' `touches` alone)
ABOUT = {
    'bibcat': 'reference manager: papers, articles and references the person keeps and reads, their library, collections, tags and notes '
              '(논문, 참고문헌, 읽던 논문, 서재)',
    'dbcat': "the person's files and folders on their own server: documents, reports, spreadsheets, notes (파일, 폴더, 문서, 보고서)",
    'tabcat': "browser tabs: tabs open now, and tabs, groups and workspaces saved on the board (탭, 저장한 탭, 브라우저, 북마크)",
    'pdfcat': "PDF files on the person's bookshelf: reading pages, highlights and notes in them, editing them (PDF, 책장, 하이라이트)",
}

_vectors: OrderedDict = OrderedDict()   # ((model, text) -> its vector)


def app_text(app: str, specs: list[dict]) -> str:
    """What's embedded of an app: its name, askcat's words for it, and its tools' `touches` (the app's own words, each language once)"""
    touches = list(dict.fromkeys(v for s in specs if s['app'] == app for v in (s.get('touches') or {}).values() if v))
    return f"{app}: {'; '.join(x for x in (ABOUT.get(app, ''), *touches[:4]) if x)}"


def tool_text(s: dict) -> str:
    """What's embedded of a tool (apptools._spec's dict): its name and `what`, then its app's own words for what it reaches"""
    touches = ', '.join(dict.fromkeys(v for v in (s.get('touches') or {}).values() if v))
    return f"{s['full']}: {' '.join(str(s['description']).split())}" + (f' [{touches}]' if touches else '')


def asked_texts(words: list[str]) -> list[str]:
    """The newest question and the one before it (the person's own words), what's embedded of them"""
    got = [w.strip()[:2000] for w in words if isinstance(w, str) and w.strip()]
    return got[-1:] + got[-2:-1] if got else []


def _cos(a, b) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


def known(model: str, text: str):
    v = _vectors.get((model, text))
    if v is not None:
        _vectors.move_to_end((model, text))
    return v


def keep(model: str, text: str, v):
    _vectors[(model, text)] = v
    _vectors.move_to_end((model, text))
    while len(_vectors) > CACHE_MOST:
        _vectors.popitem(last=False)


def forget():
    _vectors.clear()


def near(vectors: list, asked_vectors: list) -> list[float]:
    """Each text's score: how near the newest question, or the one before less OLDER"""
    return [max((_cos(t, q) - (OLDER if i else 0.0) for i, q in enumerate(asked_vectors)), default=0.0) for t in vectors]


def choose(specs: list[dict], app_score: dict, tool_score: list[float], used=(), named=(), change: bool = False) -> tuple[list[dict], str]:
    """(the tools given, how: 'one' app, 'two' (unsure between them), 'used' (only the apps used in the chat), 'none'), from the apps' and the
    tools' scores. The apps already used in the chat come after those chosen, while there's room. Each app's share (task 55, 38): its READS
    nearest tools that read, and those that change things among its TOP nearest of all; where the question asks for a change (`change`:
    wants_change), its TOP nearest that change things (TOP_ONE for the one app, or one `named`). Past MOST, the later apps' tools are left
    out, never a chosen or named app's that change things. (Changes given to every question cost the reading ones: gemma4:e4b, given an
    app's five nearest changes with its reads, looked with a tool for 25/55 questions of tests/real_app_picks.py, against 40/55 without)"""
    apps = sorted(app_score.items(), key=lambda p: -p[1])
    chosen = [a for a, x in apps[:2] if x >= LOW and x >= apps[0][1] - NEAR] if apps else []
    how = 'one' if len(chosen) == 1 else 'two' if chosen else 'used'
    first = set(chosen) | set(named)
    chosen += [a for a in named if a not in chosen]
    chosen += [a for a, _ in apps if a in set(used) and a not in chosen]
    shares = []
    for a in chosen:
        mine = sorted(((s, x) for s, x in zip(specs, tool_score) if s['app'] == a), key=lambda p: -p[1])
        top = TOP_ONE if a in set(named) or (how == 'one' and a in first) else TOP
        near_ = {s['full'] for s, _ in mine[:TOP]}
        shares.append((a, [s for s, _ in mine if s['kind'] == 'read'][:READS], [s for s, _ in mine if s['kind'] != 'read' and (change or s['full'] in near_)][:top if change else TOP]))
    keep = {s['full'] for a, _, ch in shares if a in first for s in ch}
    room = max(0, MOST - len(keep))
    out = []
    for a, reads, changes in shares:
        for s in [*reads, *changes]:
            if s['full'] in keep:
                out.append(s)
            elif room > 0:
                out.append(s)
                room -= 1
    return (out, how) if out else ([], 'none')


def named_apps(asked: str, apps) -> list[str]:
    """The apps the person's newest message names ("내 bibcat", "bibcat에서", "my bibcat library")"""
    return [a for a in apps if re.search(rf'(?<![A-Za-z0-9_]){re.escape(a)}(?![A-Za-z0-9_])', asked or '', re.I)]


# (a question for the web before the person's own things (task 55 A): recent or newest papers or news, not "mine")
WEB_FIRST = re.compile(r'\b(recent|latest|newest|current|find|search for|look up)\b.{0,40}\b(papers?|articles?|research|news|releases?|versions?)\b|'
                       r'(최신|최근|요즘|새로 나온).{0,20}(논문|연구|자료|기사|뉴스|버전)|(논문|자료).{0,10}(찾아|검색)', re.I)
MINE = re.compile(r'\b(my|mine|our|saved|i (kept|saved|added|read))\b|내 |내가|나의|저장한|저장해 둔|모아 둔|넣어 둔|읽던|서재|라이브러리|책장', re.I)


# (the person leaves a choice to the model: "키워드는 네가 정해", "up to you" (task 57, N7: gemma4:e4b asked back for keywords 10/10))
LEFT_TO_YOU = re.compile(r'(네가|니가|너가|당신이) ?(정해|골라|알아서|선택해)|알아서 (정해|골라|찾아|해|써)|마음대로|아무거나|맡길게|맡긴다|맡겨|'
                         r'\b(you (choose|decide|pick)|up to you|your (choice|call)|whatever you (think|like|want)|surprise me)\b', re.I)


def left_to_you(asked: str) -> bool:
    return bool(LEFT_TO_YOU.search(asked or ''))


def wants_web(asked: str) -> bool:
    """Newest or recent things to find, not the person's own: the web before an app's library"""
    return bool(WEB_FIRST.search(asked or '')) and not MINE.search(asked or '')


# (a question that asks for a change: when an app's tools for changes weren't given with it, said so (task 55, 38))
CHANGE_WORDS = re.compile(r'만들어|만들기|옮겨|옮기|이동해|바꿔|바꾸|이름|삭제|지워|지우|추가|넣어|달아|붙여|칠해|표시해|정리해|묶어|저장해|닫아|'
                          r'\b(create|make|move|rename|delete|remove|add|tag|highlight|underline|annotate|organi[sz]e|sort|save|close|put)\b', re.I)


UNDO_WORDS = re.compile(r'취소|되돌려|되돌리|원래대로|없던 걸로|빼 줘|빼줘|다시 돌려|\b(undo|revert|roll ?back|take (it|that|them) back|put (it|them) back)\b', re.I)


def wants_undo(asked: str) -> bool:
    return bool(UNDO_WORDS.search(asked or ''))


# (an undo asked of the model, not a question about one: "원래대로 돌려줘", "되돌려줘", "undo that". Its card is the approval: done in that turn,
# never announced and left waiting for a "yes" (next-49: "undo를 사용해서 되돌릴게요", then nothing till "그렇게 해줘"))
UNDO_ASKED = re.compile(r'되돌려|원래대로\s*(?:돌려|되돌려|해|복원|복구|바꿔|만들어)|다시\s*돌려|돌려\s*놔|복원해|복구해|취소해|없던\s*걸로|'
                        r"^\s*(?:please\s+)?(?:undo|revert|roll ?back|restore|put (?:it|them|that) back|take (?:it|that|them) back)\b|"
                        r"\b(?:can|could|would) you (?:please )?(?:undo|revert|roll ?back|restore|put (?:it|them|that) back)\b", re.I)


def wants_change(asked: str) -> bool:
    return bool(CHANGE_WORDS.search(asked or ''))


def reads(specs: list[dict]) -> list[dict]:
    """The fallback: every reading tool"""
    return [s for s in specs if s['kind'] == 'read']


async def pick(specs: list[dict], words: list[str], used, model_of, embed) -> tuple[list[dict], str]:
    """The tools a question gets, and how they were chosen ('one', 'two', 'used', 'none'; 'reads': the fallback). `model_of()`: the embedding
    model (awaited; raises if there's none); `embed(model, texts)`: their vectors, in order (awaited, in the model's turn)"""
    asked = asked_texts(words)
    if not specs or not asked:
        return [], 'none'
    try:
        model = await model_of()
        apps = sorted({s['app'] for s in specs})
        texts, app_texts = [tool_text(s) for s in specs], [app_text(a, specs) for a in apps]
        missing = list(dict.fromkeys(t for t in [*app_texts, *texts, *asked] if known(model, t) is None))
        if missing:
            got = await embed(model, missing)
            if len(got) != len(missing):
                raise ValueError('not as many vectors as texts')
            for t, v in zip(missing, got):
                keep(model, t, v)
        qv = [known(model, t) for t in asked]
        tv, av = [known(model, t) for t in texts], [known(model, t) for t in app_texts]
        if any(v is None for v in [*tv, *av, *qv]):  # (let go meanwhile: a cache too small for them)
            raise ValueError('vectors let go')
    except Exception as e:
        print(f"askcat: the apps' tools for a question could not be chosen by meaning ({type(e).__name__}): all their tools that read are given")
        return reads(specs), 'reads'
    return choose(specs, dict(zip(apps, near(av, qv))), near(tv, qv), used, named_apps(words[-1] if words else '', apps), wants_change(words[-1] if words else ''))


async def tool_scores(specs: list[dict], words: list[str], model_of, embed) -> dict | None:
    """{tool's full name: how near the question it is}, for an outside model whose apps' tools don't all fit (toolchoice.py); None with no
    embedding model, or a failure (said in the log)"""
    asked = asked_texts(words)
    if not specs or not asked:
        return None
    try:
        model = await model_of()
        texts = [tool_text(s) for s in specs]
        missing = list(dict.fromkeys(t for t in [*texts, *asked] if known(model, t) is None))
        if missing:
            got = await embed(model, missing)
            if len(got) != len(missing):
                raise ValueError('not as many vectors as texts')
            for t, v in zip(missing, got):
                keep(model, t, v)
        qv, tv = [known(model, t) for t in asked], [known(model, t) for t in texts]
        if any(v is None for v in [*qv, *tv]):
            raise ValueError('vectors let go')
    except Exception as e:
        print(f"askcat: the apps' tools could not be ranked by meaning ({type(e).__name__}): those that read are given")
        return None
    return {s['full']: x for s, x in zip(specs, near(tv, qv))}


# ---------- askcat's own ask_person (question.py), for the server's own models ----------
# (what a question that wants the person's choice first is like, in both languages: a question's score is how near it is to the nearest
# of these. Measured with bge-m3 on invented questions, ko and en, unclear and clear (tests/real_question_picks.py): ASK_LOW)
ASK_TEXTS = (
    "Help me choose, I'm not sure which one I want; ask me what I prefer first",
    'Plan or schedule something for me, with nothing given yet (계획 세워 줘, 일정 짜 줘, 루틴 짜 줘)',
    'Set it up for me the way I like it, with options: which style, how many, what name',
    '뭘 골라야 할지 모르겠어, 내가 원하는 걸 먼저 물어보고 정해 줘',
    'Organize or sort my things for me (내 것들을 알아서 정리해 줘)',
)
ASK_LOW = 0.56  # (measured 2026-12-24: the unclear questions 0.589 and up, the clear ones 0.539 and under; tests/real_question_picks.py.
# Task 55's plan anchor, "with nothing given yet": the unclear 0.585 and up, 12/12; the clear 1/18 (a list of languages, 0.580) where the trip
# and event anchor before gave the Busan and Jeju plans that said enough too (3/18))


async def asks(words: list[str], model_of, embed) -> bool:
    """Whether a question to one of the server's own models is given ask_person: it's near ASK_TEXTS. No embedding model, or it fails: not
    given (said in the log)"""
    asked = asked_texts(words)[:1]
    if not asked:
        return False
    try:
        model = await model_of()
        missing = list(dict.fromkeys(t for t in [*ASK_TEXTS, *asked] if known(model, t) is None))
        if missing:
            got = await embed(model, missing)
            if len(got) != len(missing):
                raise ValueError('not as many vectors as texts')
            for t, v in zip(missing, got):
                keep(model, t, v)
        qv, av = known(model, asked[0]), [known(model, t) for t in ASK_TEXTS]
        if qv is None or any(v is None for v in av):
            raise ValueError('vectors let go')
    except Exception as e:
        print(f'askcat: whether to give ask_person could not be told by meaning ({type(e).__name__}): not given')
        return False
    return ask_score(qv, av) >= ASK_LOW


def ask_score(question_vector, anchor_vectors) -> float:
    return max((_cos(question_vector, a) for a in anchor_vectors), default=0.0)


# ---------- the apps' own skills (corecat 1.12.0), for the server's own models ----------
# (a skill is told when its words are near the question, as a tool is: its full name, its description and askcat's words for its app.
# Measured with bge-m3 on invented skills and questions, ko and en (tests/real_skill_picks.py, 2026-12-28): the fitting skill 0.546 and
# up, and always the nearest; a question about none of them 0.423 and under; another skill of a fitting question up to 0.578, but 0.07
# or more under the nearest)
SKILL_LOW = 0.50
SKILL_NEAR = 0.05  # (the others told too only when this near the nearest)
SKILL_MOST = 3     # (app skills told at most, the nearest first)


def skill_text(s: dict) -> str:
    """What's embedded of an app's skill (skills.app_skills'): its full name and its description (not askcat's words for its app: with
    them, any question about papers came near bibcat's skill (task 55 A))"""
    return f"{s['name']}: {' '.join(str(s['description']).split())}"


# (the gate an app skill passes to be put inline, its tools given and followed (task 55 A, decision 1): its app among those the
# question's tools come from (picked or named), a score of SKILL_GATE, and nearer the question than any of CONTRAST, what's often
# asked near an app's skill and isn't one, by SKILL_MARGIN. Measured with bge-m3 on the real bibcat organize skill and the simulations'
# questions (tests/real_skill_picks.py, 2026-12-28): the organize requests 0.606 and up, +0.046 and up over CONTRAST; the others (a
# related work citing the library, a review, OpenReview, Pythagoras, minutes, "show me my library") under 0.60 or -0.05 and under.
# An anchor that is itself near a skill (SKILL_KIN: "Summarise ..." and a skill summarising highlights) doesn't count against it: with that,
# on the five fake skills and the real one, 13/14 right picks, no wrong one (against 10/14 with every anchor counted, and 14/14 with 17
# wrong picks with no gate; tests/real_skill_picks.py)
SKILL_GATE = 0.55
SKILL_MARGIN = 0.0
SKILL_KIN = 0.60
CONTRAST = (
    'Write a text that cites papers: related work, an introduction (인용해서 글쓰기)',
    'Show, list or find some of my things (보여 줘, 찾아 줘)',
    'Summarise, explain or tidy up this text, these notes or minutes (요약, 회의록 정리, 설명)',
    'Review, critique or explain a paper, its method or its maths (논문 리뷰, 설명)',
)


def gate_skills(skills: list[dict], scores: list[float], contrast, apps) -> list[dict]:
    """Those of these skills (with their scores) past the gate, nearest first. `contrast`: the question's score to the nearest of CONTRAST,
    one for all or a list, each skill's (kin_left); `apps`: the apps whose tools the question is given (or that it names)"""
    apps = set(apps)
    each = list(contrast) if isinstance(contrast, (list, tuple)) else [contrast] * len(skills)
    ranked = sorted(zip(skills, scores, each), key=lambda p: -p[1])
    return [s for s, x, c in ranked if s['app'] in apps and x >= SKILL_GATE and x - c >= SKILL_MARGIN]


def kin_left(sv: list, cv: list, to_question: list[float]) -> list[float]:
    """Each skill's contrast: the question's score to the nearest anchor of CONTRAST that isn't itself near the skill (SKILL_KIN)"""
    return [max((x for c, x in zip(cv, to_question) if _cos(v, c) < SKILL_KIN), default=0.0) for v in sv]


def choose_skills(skills: list[dict], scores: list[float]) -> list[dict]:
    ranked = sorted(zip(skills, scores), key=lambda p: -p[1])
    if not ranked or ranked[0][1] < SKILL_LOW:
        return []
    return [s for s, x in ranked if x >= SKILL_LOW and x >= ranked[0][1] - SKILL_NEAR][:SKILL_MOST]


async def pick_skills(skills: list[dict], words: list[str], model_of, embed, apps=(), seen: dict | None = None) -> tuple[list[dict], str, list[dict]]:
    """(the apps' skills told for a question to one of the server's own models, how: 'near', 'none'; 'all': the fallback, as with no
    embedding model, or it fails, every one is told: they're a line each, and a skill not told can't be thought of; and those past the
    gate (gate_skills: `apps`, those the question's tools come from), to be put inline: none in the fallback)"""
    asked = asked_texts(words)
    if not skills:
        return [], 'none', []
    if not asked:
        return [], 'none', []
    try:
        model = await model_of()
        texts = [skill_text(s) for s in skills]
        missing = list(dict.fromkeys(t for t in [*texts, *CONTRAST, *asked] if known(model, t) is None))
        if missing:
            got = await embed(model, missing)
            if len(got) != len(missing):
                raise ValueError('not as many vectors as texts')
            for t, v in zip(missing, got):
                keep(model, t, v)
        qv, sv, cv = [known(model, t) for t in asked], [known(model, t) for t in texts], [known(model, t) for t in CONTRAST]
        if any(v is None for v in [*qv, *sv, *cv]):
            raise ValueError('vectors let go')
    except Exception as e:
        print(f"askcat: the apps' skills for a question could not be chosen by meaning ({type(e).__name__}): all of them are told")
        return list(skills), 'all', []
    scores = near(sv, qv)
    out = choose_skills(skills, scores)
    contrast = kin_left(sv, cv, near(cv, qv))
    gated = gate_skills(skills, scores, contrast, apps)
    if seen is not None:  # (next-44: each skill's score, its contrast and whether it passed: names and numbers only, never the question)
        seen.update(how='near' if out else 'none', scores=gate_scores(skills, scores, contrast, apps, out, gated))
    return out, 'near' if out else 'none', gated


def gate_scores(skills: list[dict], scores: list[float], contrast: list[float], apps, told: list[dict], gated: list[dict]) -> list[dict]:
    """[{skill, score, contrast, app_in, told, inline}] for the log, nearest first (next-44)"""
    apps = set(apps)
    rows = [{'skill': s['name'], 'score': round(x, 3), 'contrast': round(c, 3), 'app_in': s['app'] in apps, 'told': s in told, 'inline': s in gated[:1]}
            for s, x, c in zip(skills, scores, contrast)]
    return sorted(rows, key=lambda r: -r['score'])


# ---------- what a picked app skill brings with it, for the server's own models (measured with gemma4:e4b: tests/real_small_plans.py) ----------
# (a small model told a skill's name and description calls `skill`, then often stops, or asks in words what the skill says to ask with a
# form. So the nearest picked skill's instructions are put in the words before the chat, at most SKILL_INLINE characters of them, and
# the tools they name are given with it, whether or not they were among the nearest)
SKILL_INLINE = 6000
SKILL_TOOLS = True  # (the tools its instructions name given with it)
SKILL_FOLLOW = True  # (an answer that ends in words before any of the tools that change things it names was made: told to call it: follow_up)
ASK_NOTE = True  # (with ask_person given, said with the question to ask with it, not in words: question.NOTE, NOTE_FIRST)
NAMED = re.compile(r'(?<![A-Za-z0-9_])([a-z][a-z0-9]*_[a-z0-9_]+)(?![A-Za-z0-9_])')


def named_in(skills: list[dict], specs: list[dict]) -> list[dict]:
    """The apps' tools (specs) that these skills' bodies name, in the order they're named; only the skills' own apps' tools"""
    by = {s['full']: s for s in specs}
    out = []
    for sk in skills:
        for n in NAMED.findall(str(sk.get('body') or '')):
            t = by.get(n)
            if t and t['app'] == sk.get('app') and t not in out:
                out.append(t)
    return out


def names_ask(skills: list[dict]) -> bool:
    """A skill's body names ask_person (question.py)"""
    return any('ask_person' in NAMED.findall(str(s.get('body') or '')) for s in skills)


FOLLOW_MOST = 3  # (said at most so often in an answer, and again only after another call: after reading, after the person's answer, after a refused call)


# (an answer's last sentence that says it will do something now, or asks to wait: a promise with no call after it (task 55, a dev-server
# chat: "잠시만 기다려봐.", "지금 바로 dbcat_write_text를 사용해서 파일에 내용을 쓸게."; next-47: "진행할게 / 시작한다 / 잠시만 기다려" for four
# turns after "제안대로 하자", with no call)
PROMISE = re.compile(r'(잠시만|잠깐만|조금만)\s*(기다려|기다리)|기다려\s*(주세요|줘|봐)|'
                     r'(지금|바로|곧|이제)\s.{0,60}(할게|쓸게|만들게|옮길게|정리할게|추가할게|저장할게|찾아볼게|볼게|드릴게|나눌게|하겠습니다|쓰겠습니다|만들겠습니다|나누겠습니다)|'
                     r'(할게요|쓸게요|만들게요|옮길게요|넣을게요|나눌게요|저장할게요|해 볼게요|해볼게요|드릴게요|하겠습니다|진행하겠습니다)\s*[.!]?\s*$|'
                     # (next-47: going on, starting)
                     r'(되돌릴게|되돌리겠|되돌려\s*(?:놓을게|드릴게|놓겠|드리겠)|복원할게|복원하겠|복구할게|복구하겠|취소할게|취소하겠|돌려\s*(?:놓을게|드릴게|놓겠|드리겠))|'
                     r'(진행|시작|착수|작업)(을|를)?\s*(할게|할게요|하겠습니다|하겠어요|합니다|한다|해볼게|해 볼게|할께)|(진행|시작)(할게|하겠|한다|합니다)|바로\s*(하겠습니다|할게|해 ?드릴게)|'
                     r"\b(wait a (moment|sec|second|minute)|one moment|hold on|give me a (moment|sec|second))\b|"
                     r"\b(starting now|(I'?m|I am) (now )?(starting|proceeding|getting started|on it)|proceeding now|here goes)\b|"
                     r"\b(I'?ll|I will|let me|I'm going to)\s+(now\s+)?(do|write|create|make|add|move|save|put|tag|organi[sz]e|sort|split|check|look|search|get|start|begin|proceed|go ahead|undo|revert|restore|roll)\b[^.?!\n]{0,80}[.!]?\s*$", re.I | re.M)
# (next-47: a "shall I go on?" in words, after the person asked for the change or agreed to it: "이대로 진행할까?", "진행할까요?")
GO_ON = re.compile(r'(진행|시작|적용|실행|정리|분류|나누|나눠|옮기|옮겨|만들|반영|되돌려|되돌리|돌려|복원|복구|취소)[가-힣\s]{0,6}(할까|(해|어|아)?도\s*(될까|괜찮)|하시겠|드릴까|볼까|줄까)|(되돌릴|돌릴|복원할|복구할|취소할)까|'
                   r'(이대로|이렇게|그대로|위와\s*같이|다음과\s*같이)\s*[가-힣\s]{0,12}(할까|진행|해도\s*(될까|괜찮)|괜찮을까|좋을까|하시겠|드릴까)|'
                   r"\b(shall|should|can|may) I (now )?(go ahead|proceed|start|begin|apply|undo|revert|restore|do (it|this|that)|make (the|these|those) changes?)\b|"
                   r"\b(do you want|would you like) me to (go ahead|proceed|start|begin|apply|undo|revert|restore)\b|\b(ready|ok(ay)?|good) to (go|proceed)\b|\bproceed\s*\?", re.I)
PLACEHOLDER = quiet.PLACEHOLDER  # (next-47: placeholders where a list was to be)


def promises(text: str) -> bool:
    """The answer's last words (its code left out) say it will do something now, with nothing done yet"""
    t = re.sub(r'```.*?(```|$)', ' ', text or '', flags=re.S).strip()
    return bool(t) and not t.endswith('?') and bool(PROMISE.search(t[-200:]))


def asks_to_go(text: str) -> bool:
    """The answer's last words (its code left out) only ask whether to go on with the change: "이대로 진행할까?", "Shall I proceed?\""""
    t = re.sub(r'```.*?(```|$)', ' ', text or '', flags=re.S).strip()
    return bool(t) and re.sub(r'[^\w?？]+$', '', t).endswith(('?', '？')) and bool(GO_ON.search(t[-160:]))


def placeholders(text: str) -> list[str]:
    """The placeholders in the answer's prose (code left out)"""
    return [m.group(0) for m in PLACEHOLDER.finditer(re.sub(r'```.*?(```|$)', ' ', text or '', flags=re.S))]


def unplaced(text: str) -> str:
    """The answer with its placeholders taken out (lines holding only one go whole), its code as it is"""
    parts = re.split(r'(```.*?(?:```|$))', text or '', flags=re.S)
    out = []
    for k, p in enumerate(parts):
        if k % 2:
            out.append(p)
            continue
        p = re.sub(r'(?m)^[ \t]*(?:[-*+]|\d+[.)])?[ \t]*(?:' + PLACEHOLDER.pattern + r')[ \t]*[.:]?[ \t]*\n?', '', p, flags=re.I)
        out.append(re.sub(r'[ \t]*(?:' + PLACEHOLDER.pattern + r')', '', p, flags=re.I))
    return re.sub(r'\n{3,}', '\n\n', ''.join(out))


# (next-47: a short yes after a proposal: "제안대로 하자", "그렇게 해", "좋아", "응", "시작해줘", "go ahead", "yes do it". Short and whole: a
# longer message is a request of its own)
AGREE = re.compile(r'^\s*(?:(?:네|넹|예|응|어|웅|그래|좋아|좋아요|좋습니다|오케이|ㅇㅋ|ㅇㅇ|콜|맞아|그럼)[\s,.!~]*)*'
                   r'(?:제안(?:하신|한)?\s*대로\s*(?:하자|해|해줘|해 줘|해주세요|해 주세요|진행해?|가자)?|그렇게\s*(?:하자|해|해줘|해 줘|해주세요|해 주세요|진행해|가자)|'
                   r'그대로\s*(?:하자|해|해줘|해 줘|해주세요|해 주세요|진행해|가자)|이대로\s*(?:하자|해|해줘|해 줘|해주세요|해 주세요|진행해|가자)|'
                   r'(?:진행|시작|실행|적용)\s*(?:하자|해|해줘|해 줘|해주세요|해 주세요|하세요|부탁(?:해|해요|드려요|합니다)?)|(?:해|해줘|해 줘|해주세요|해 주세요|하자|고고|ㄱㄱ|가자)|'
                   r'네|넹|예|응|어|웅|그래|좋아|좋아요|좋습니다|오케이|ㅇㅋ|ㅇㅇ|콜|맞아)[\s,.!~]*$|'
                   r"^\s*(?:(?:yes|yeah|yep|sure|ok(?:ay)?|alright|great|perfect|sounds good|fine)[\s,.!]*)*(?:(?:please\s+)?(?:go ahead|do it|go for it|proceed|start|begin|let'?s do it|let'?s go|make it so|apply (?:it|them|that)|do that|carry on)"
                   r"(?:\s+(?:with it|then|now|please))*|yes|yeah|yep|sure|ok(?:ay)?|sounds good)[\s,.!]*$", re.I)
# (what proposed a change in the answer before: a question at its end, or a plan's words)
PROPOSED = re.compile(r'[?？]\s*\W*$|제안|나누|나눠|분류|묶|정리|옮기|옮길|만들|이렇게|다음과 같이|아래와 같이|계획|propos|suggest|plan\b|group|split|organi[sz]|sort|move|shall I|would you like', re.I)
# (the person's newest message asks for a change: a verb of changing things, asked of the model)
CHANGE_ASKED = re.compile(r'(나눠|나누어|정리해|분류해|묶어|옮겨|넣어|빼|만들어|바꿔|고쳐|지워|삭제해|추가해|달아|붙여|합쳐|이름\s*바꿔|태그|하위\s*컬렉션|컬렉션으로)\s*(줘|주세요|주라|줄래|봐|보자|라|요)?|'
                          r'(정리|분류|이동|추가|삭제|변경|수정|적용)\s*(해|해줘|해 줘|해주세요|해 주세요|하자|부탁)|'
                          r'^\s*(please\s+)?(split|organi[sz]e|sort|group|regroup|move|put|file|add|tag|untag|rename|delete|remove|merge|tidy|clean up|make|create)\b|'
                          r'\b(can|could|would) you (please )?(split|organi[sz]e|sort|group|regroup|move|put|file|add|tag|rename|delete|remove|merge|tidy|make|create)\b', re.I)


def agreed(said: str, before: str) -> bool:
    """The person's newest message is a short yes to a change the answer before proposed (next-47: "제안대로 하자")"""
    s = ' '.join((said or '').split())
    return bool(s) and len(s) <= 40 and bool(AGREE.match(s)) and bool(before and PROPOSED.search(re.sub(r'```.*?(```|$)', ' ', before, flags=re.S)))


# (a proposal asked for first: "먼저 어떻게 나눌지 제안만 해 줘", "just suggest a plan first": a "shall I go on?" after it is the answer)
PROPOSAL_ONLY = re.compile(r'제안만|제안부터|먼저\s*(?:제안|계획|보여|알려)|계획만|(?:바꾸지|하지|건드리지)\s*말고|아직\s*(?:바꾸지|하지)\s*마|'
                           r"\b(?:just|only) (?:suggest|propose|a plan|the plan)|(?:suggest|propose|plan)\w* (?:\w+ )?first|(?:don'?t|do not) (?:change|do|touch) (?:anything|it) yet", re.I)


def change_asked(said: str) -> bool:
    """The person's newest message asks for a change of their things (a verb of changing, asked of the model), not for a proposal first"""
    s = ' '.join((said or '').split())[:600]
    return bool(CHANGE_ASKED.search(s) or UNDO_ASKED.search(s)) and not PROPOSAL_ONLY.search(s)


def holds(pressed: bool):
    """For tools.rounds' Claims: what else is held till the round ends, beside a change claimed: a promise, a placeholder, and (`pressed`: the
    person asked for a change, or agreed to one) a "shall I go on?\""""
    return lambda s: promises(s) or bool(PLACEHOLDER.search(re.sub(r'```.*?(```|$)', ' ', s or '', flags=re.S))) or (pressed and asks_to_go(s))


HONEST = {'promise': {'ko': '아직 아무것도 바꾸지 못했어요. 한 번 더 부탁해 주세요.', 'en': "I haven't changed anything yet. Please ask me once more."},
          'placeholder': {'ko': '목록을 여기에 보여 드리지 못했어요.', 'en': "I couldn't show the list here."}}


def promised(given: list[dict], pressed: bool = False, ko: bool = False):
    """For tools.rounds' `follow`: a round that ends in a promise ("I'll do it now", "잠시만 기다려봐") with no call, or (`pressed`: the person
    asked for a change, or agreed to one) only asks in words whether to go on, or shows a placeholder for a list: the model is told, once,
    that nothing happened, to make the call now (its card is how the person approves), or to say plainly what is missing; doing so again,
    its words are replaced by one honest line (tools.Honest, next-47). A change claimed with none made: told once (Unsaid). None: no app's
    tools given"""
    if not given:
        return None
    names, told, again = [s['full'] for s in given][:6], [], []
    changes = {s['full'] for s in given if s.get('kind') != 'read'}
    lang = 'ko' if ko else 'en'

    def note(text: str, called: list[tuple[str, str]]) -> str | None:
        from .tools import Honest, Unsaid  # (what it said, held (tools.rounds' Claims), isn't shown)
        holder = bool(placeholders(text))
        # (a change made in this answer: its closing words ("나머지도 정리할게요") aren't a promise with nothing done, and "I haven't changed
        # anything yet" would be false)
        made_ = any(n in changes and not (r.startswith(f'{n}: ') or r.startswith(f'{n} failed') or r.startswith(f'{n} was not done')) for n, r in called)
        kind = 'placeholder' if holder else 'promise' if not made_ and (promises(text) or (pressed and changes and asks_to_go(text))) else None
        if kind:
            if again:
                return Honest(HONEST[kind][lang], strip=kind == 'placeholder')
            again.append(1)
            if kind == 'placeholder':
                return Unsaid("[askcat, not the person: your answer has a placeholder where real content should be (such as \"(여기에 목록이 표시됨)\" "
                              "or \"(list goes here)\"): nothing is ever put in its place, so the person would see only that. Never write placeholders. "
                              + (f"If they asked for a change or agreed to one, call the change tool now (the tools are here: {', '.join(names)}): its "
                                 "card shows them every item for approval. " if changes else '')
                              + "Otherwise write the real items, from the tools' results. Never quote this note.]")
            return Unsaid("[askcat, not the person: your answer " + ("asked again whether to go on" if pressed and not promises(text) else "said you would do it")
                          + f", but no tool was called, so nothing has happened yet. Make the call now (the tools are here: {', '.join(names)})"
                          + (": the change's card shows the person exactly what will change, and the card is how they approve it, so don't ask in "
                             "words and don't write your own list of the changes first" if changes else '')
                          + ". If something you need is missing, say plainly what it is; don't say it can't be done while a tool for it is here. "
                            "Never quote this note.]")
        if told:
            return None
        # (it says a change was made, and none was made in this answer: "메모를 남겼습니다" with no call (task 57 E), or after the app refused it)
        done = [n for n, r in called if n in changes and not (r.startswith(f'{n}: ') or r.startswith(f'{n} failed') or r.startswith(f'{n} was not done'))]
        # (and a file's line copied from an earlier answer, `![…](askcat:<old id>)`, with no make_file in this one (task 57))
        if changes and not done and quiet.claims_done(text, None if any(n == 'make_file' for n, _ in called) else ()):
            told.append(1)
            failed = [n for n, _ in called if n in changes]
            return Unsaid("[askcat, not the person: your answer says a change was made, but " + ("the app refused it (see its result above)" if failed else "no tool was called in it")
                    + ", so nothing has changed now. Don't say it was done. If the person asked for it now, make the call now, fixed as the result says if it was "
                    f"refused (the tools are here: {', '.join(names)}), or say plainly what is missing; if it was done in an earlier answer, say it was done then. "
                    "Never quote this note.]")
        return None
    return note


def both(*follows):
    """For tools.rounds' `follow`: the first of these that has something to say (None: none given)"""
    got = [f for f in follows if f]
    if not got:
        return None
    return lambda text, called: next((x for f in got if (x := f(text, called))), None)


def follow_up(skills: list[dict], given: list[dict], asks: bool):
    """For tools.rounds' `follow`: a round that ends in words while the skill told before the chat (inline) names tools that change things,
    and none of them was made yet (or its call was refused): the model is told that its words did nothing, and to call the first of them,
    or again, fixed; at most FOLLOW_MOST times, and again only after another call (gemma4:e4b wrote the plan in words, or asked in words,
    and stopped: tests/real_small_plans.py). None: no such tool given"""
    changes = [t['full'] for t in named_in(skills, given) if t['kind'] != 'read']
    if not changes:
        return None
    name, told = skills[0]['name'], []  # (told: how many calls there were each time it was said)

    def note(text: str, called: list[tuple[str, str]]) -> str | None:
        done = [n for n, r in called if n in changes and not (r.startswith(f'{n}: ') or r.startswith(f'{n} failed'))]
        if done or len(told) >= FOLLOW_MOST or (told and told[-1] == len(called)):
            return None
        told.append(len(called))
        refused = next((n for n, r in reversed(called) if n in changes), None)
        return ("[askcat, not the person: no change was made yet and no card was shown. "
                + (f"The call of {refused} was refused, as its result says: call it again now, fixed." if refused else
                   f"The skill {name} goes on with a call of {changes[0]}: make that call now, with your plan as its arguments.")
                + (' If you truly need the person\'s choices first, call ask_person instead, with your questions in it.' if asks and not refused else '')
                + " If the request can't be done, say why in a sentence. Never quote this note.]")
    return note


def follow_loaded(loaded, given: list[dict], asks: bool):
    """For tools.rounds' `follow`: as follow_up, for an app skill loaded with the `skill` tool in this answer (next-44: "tidy my library" loaded
    bibcat's organize skill and stopped in words). `loaded()`: those skills now (skills.InChat's, the inlined left out). None: no app's change
    tool given at all"""
    if not any(t.get('kind') != 'read' for t in given):
        return None
    made: dict = {}

    def note(text: str, called: list[tuple[str, str]]) -> str | None:
        sk = loaded()
        if not sk:
            return None
        if sk[0]['name'] not in made:
            made[sk[0]['name']] = follow_up(sk[:1], given, asks)
        f = made[sk[0]['name']]
        return f(text, called) if f else None
    return note


def named_uncalled(names, off: bool = False):
    """For tools.rounds' `follow`: an answer whose words name a tool given (its full name, outside code) and no tool was called in it
    (next-44, tabcat: "tabcat_recently_deleted를 사용하여 … 확인하실 수 있습니다"): told once to call it, or to answer without naming tools.
    `off`: the person asks about the tools themselves"""
    names = sorted({n for n in names if isinstance(n, str) and '_' in n}, key=len, reverse=True)
    if off or not names:
        return None
    find = re.compile(r'(?<![A-Za-z0-9_-])(' + '|'.join(map(re.escape, names)) + r')(?![A-Za-z0-9_-])')
    told = []

    def note(text: str, called: list[tuple[str, str]]) -> str | None:
        if told or called:
            return None
        m = find.search(re.sub(r'```.*?(```|$)', ' ', text or '', flags=re.S))
        if not m:
            return None
        told.append(1)
        return (f"[askcat, not the person: you named {m.group(1)} but didn't call it, so nothing was done. Call it now, or answer without naming "
                "tools. Never quote this note.]")
    return note
