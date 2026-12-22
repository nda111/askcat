"""Small jobs done for a chat after an answer, on the server, in the background (never in the chat's way): the chat's name (once, if the
person hasn't named it), what the person might say next (up to three, in their own words), and a milestone where the talk turns to
something new. `[askcat] light_model` turns them on (one Ollama has: `qwen3.5:0.8b`); unset, none of this happens, and nothing of it shows.
It names and marks; what might be said next, and a name it can't find, are a bigger model's of the server's. Never a provider of the
person's. What's made is kept with the chat, as changes to it in corecat's sync (as an answer the server keeps), so every browser has it.
A model down, slow or saying nonsense: skipped, quietly."""
import asyncio
import json
import re
import time

from . import trash
from .gate import GaveWay
from .shown import words as shown_words
from .web import uncited

TIMEOUT = 120.0  # (a big model may be loaded first)
WAITING = 200   # (chats whose jobs wait, at most: past that, the one that has waited longest is let go)
LATE = 60.0     # (seconds the page's own changes, the chat and the question, may come after the answer)


NEXT = {'type': 'object', 'properties': {'next': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 3, 'maxItems': 5}}, 'required': ['next']}

# What's asked of the small model is shown first (examples, in the language of the chat): told only what to do, it answers the question
# itself, greets back ("한 문장으로 인사해 줘." was named "안녕하세요! 오늘도 행복합니다!"), or offers its help as an assistant does.
NAME = {
    'ko': ('이 메시지의 제목(명사구, 2~5단어)을 붙여. 답하지 마.\n\n메시지: ',
           [('배고픈데 뭐 먹지?', '식사 메뉴 선택'), ('안녕! 반가워', '첫인사'), ('축하 문구 한 줄만 써 줘', '짧은 축하 문구'), ('요즘 잠이 잘 안 와서 힘들어. 어떻게 하면 좋을까?', '불면 해소 방법'), ('엑셀에서 중복된 행을 지우는 법 알려 줘', '엑셀 중복 행 삭제'),
            ('회사에 낼 사직서 좀 써 줘', '사직서 작성'), ('지구는 왜 둥글어?', '지구가 둥근 이유')]),
    'en': ('Give this message a title (a noun phrase, 2 to 5 words) in its language. Do not answer it.\n\nMessage: ',
           [("I'm hungry, what should I eat?", 'Choosing a meal'), ('Hi there!', 'A first hello'), ('Write one line of congratulations', 'Short congratulations'), ("I can't sleep lately. What can I do?", 'Ways to sleep better'), ('How do I delete duplicate rows in Excel?', 'Removing Excel duplicates'),
            ('Write a resignation letter for me', 'Resignation letter'), ('Why is the Earth round?', "Why the Earth is round")]),
}
GO_ON = {
    'ko': ('AI와 대화하던 사용자가 AI의 답을 읽고 이어서 AI에게 보낼 메시지 3개를 써. 모두 "…해 줘" 같은 부탁이나 짧은 질문이야. AI가 하는 말은 쓰지 마.',
           [('3 더하기 4는?', '7입니다. 다른 문제도 풀어 볼까요?', ['다른 수학 문제도 풀어 줘', '곱셈 문제도 내 줘', '덧셈을 쉽게 설명해 줘']),
            ('제주도에서 가 볼 만한 곳 알려 줘', '성산일출봉, 한라산, 협재해수욕장을 추천합니다. 며칠 동안 가시나요?', ['2박 3일 일정으로 짜 줘', '비 오는 날 갈 만한 곳은?', '협재해수욕장 근처 맛집도 알려 줘'])]),
    'en': ("A user is talking with an AI. Write 3 messages the user types next, after reading the AI's answer: each a short request or question to the AI, in the user's language. Never write what the AI would say or ask.",
           [('What is 3 plus 4?', "It's 7. Would you like to try another?", ['Give me a harder one', 'Show me some multiplication', 'Explain addition to a child']),
            ('How do I keep basil alive?', 'Give it six hours of sun and water it when the soil is dry. Is yours indoors?', ['Make a weekly care list', 'Why do the leaves turn yellow?', 'Which herbs grow well next to basil?'])]),
}


HANGUL = re.compile('[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]')


def _lang(text: str) -> str:
    """The language of the examples: Korean for a message with Hangul in it, else English (and the message's own is asked for)"""
    return 'ko' if re.search('[가-힣]', text) else 'en'


def _name_ask(asked: str) -> list[dict]:
    """The question a chat's name is got with: the task said at every turn, the examples too (a small model answers the message otherwise)"""
    how, shown = NAME[_lang(asked)]
    say = [m for q, a in shown for m in ({'role': 'user', 'content': how + q}, {'role': 'assistant', 'content': a})]
    return [*say, {'role': 'user', 'content': how + asked[:600]}]


def _next_ask(asked: str, answer: str) -> list[dict]:
    how, shown = GO_ON[_lang(asked)]
    u, i, n = ('사용자', 'AI의 답', '사용자의 다음 메시지') if _lang(asked) == 'ko' else ('User', "AI's answer", "User's next messages")
    put = lambda q, a: f'{how}\n\n{u}: {q}\n{i}: {a}\n\n{n}:'
    say = [m for q, a, x in shown for m in ({'role': 'user', 'content': put(q, a)}, {'role': 'assistant', 'content': json.dumps({'next': x}, ensure_ascii=False)})]
    return [*say, {'role': 'user', 'content': put(asked[:600], answer[:700])}]


def _plain(text: str) -> str:
    """Words without Markdown's marks: shown as they are, and sent as they're shown"""
    text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'(\*\*|__|~~|`+)(.+?)\1', r'\2', text)
    text = re.sub(r'(?<!\w)([*_])(?=\S)(.+?)(?<=\S)\1(?!\w)', r'\2', text)
    return re.sub(r'\s+', ' ', re.sub(r'^\s*(?:[-*•>]\s+|#+\s+|\d+[.)]\s+)+', '', text)).replace('**', '').replace('`', '').strip().strip('"“”\'‘’「」').strip()


def _foreign(text: str, asked: str) -> bool:
    """In another script than the question: not Hangul where that is, or Chinese letters where it has none (the small model slips into them)"""
    return (_lang(asked) == 'ko' and _lang(text) != 'ko') or (bool(re.search('[\u3040-\u30ff\u4e00-\u9fff]', text)) and not re.search('[\u3040-\u30ff\u4e00-\u9fff]', asked))


SENTENCE = re.compile(r'(니다|세요|[어아해여워와]요|[까나가네군지]요|죠|줘|[했었았였겠싫]어|좋아|같아|(?<!바)(?<!수)(?<!판)다|(?<![이오견피방올화새공])[해돼]|할까|일까|할래|[었았했]니|하자|보자)$')
TALK = re.compile(r"^(안녕하|네[,. ]|물론|sure\b|here('s| is| are)\b|hello[,! ]|hi[,! ]|i['’ ]|you['’ ]|yes\b|of course|title\b|the user\b|please\b)", re.I)


def _name(said: str | None, asked: str) -> str | None:
    """A chat's name, out of what a model said: a short phrase; a sentence, a greeting, the question over again, or another language: none"""
    x = re.sub(r'(?<=\S) (요청|request)$', '', _plain((said or '').strip().split('\n')[0]).rstrip('.'))
    ok = x and len(x) <= (24 if _lang(x) == 'ko' else 48) and len(x.split()) <= 7 and not re.search(r'[.!?。！？:…=]', x) and not SENTENCE.search(x) and not TALK.search(x)
    return x if ok and not _foreign(x, asked) and re.sub(r'\W', '', x).lower() != re.sub(r'\W', '', asked).lower() else None


# What a person says to an AI: a request, or a short question. Anything else (an offer, a question put to the person, the AI's own words)
# isn't taken: better none than a wrong one. Korean tells them apart by the ending ("…해 줘", "…는?" against "…드릴까요?", "…신가요?",
# "…나요?"); "…해 주세요" only from one who speaks so (else it's the AI asking for something)
KO_SAYS = re.compile(r'(줘|줄래|부탁해)[.!?]?$|([는은야돼해어때]|[이가] 뭐야|얼마)\?$')
KO_POLITE = re.compile(r'(주세요|주시겠어요|부탁드려요|부탁드립니다)[.!?]?$')
KO_NOT = re.compile(r'신가요|시나요|드릴|드려|드리|도와드|당신|사용자|너는|너의|네가|니가|원하는|좋아하는 (음식|음악|영화|색)|(고민|궁금|선택|대답|답|공감|이해|좋아)해 ?줘|[었았였했]던 .*은\?$|니다[.!] |좋아해\?$')
EN_SAYS = re.compile(r"(now|and|also|then)?,?\s*(what|why|how|which|where|when|who|is|are|does|can|could|explain|show|give|tell|write|make|add|describe|find|list|compare|plan|suggest|translate|summari[sz]e|fix|help|turn|use|try|recommend|create|shorten|say|let's)\b", re.I)
EN_NOT = re.compile(r"\b(you|your|yours|yourself|i help|i assist|the user)\b", re.I)


# (the small model now and then says an example's own things: not in a chat that isn't about them)
LEAKS = re.compile(r'제주|성산|한라산|협재|basil|herbs?\b', re.I)


def _says(x: str, asked: str) -> bool:
    """Whether it's a person's, to the AI"""
    if _lang(x) == 'ko':
        return not KO_NOT.search(x) and bool(KO_SAYS.search(x) or (KO_POLITE.search(x) and re.search(r'(요|니다|니까)[.!?~]*$', asked.strip())))
    if re.search('[\u0400-\u9fff]', x):  # (another script: no telling; the questions it asks for, then)
        return x.endswith(('?', '？'))
    return bool(EN_SAYS.match(x)) and not EN_NOT.search(re.sub(r'^\s*(can|could) you\b', '', x, flags=re.I))


def _nexts(said: str | None, asked: str) -> list[str]:
    """What the person might say next, out of what the model said: their own words, ready to send; nothing put to them, none that says the
    one asked again, nor one another"""
    m = re.search(r'\{[\s\S]*\}', said or '')
    try:
        items = json.loads(m.group(0)).get('next') if m else []
    except (ValueError, AttributeError):
        items = []
    out: list[str] = []
    for x in items if isinstance(items, list) else []:
        x = _plain(x) if isinstance(x, str) else ''
        if 2 < len(x) <= 100 and _says(x, asked) and not (LEAKS.search(x) and not LEAKS.search(asked)) and not _foreign(x, asked) and all(_alike(x, y) < 0.7 for y in [asked, *out]):
            out.append(x)
    return out[:3]


def _pairs(text: str) -> set[str]:
    """A text's pairs of letters, word by word: what two say alike can be told by, in any language, whatever a word's ending is"""
    return {w[i:i + 2] for w in re.findall(r'\w+', text.lower()) for i in range(len(w) - 1)}


def _alike(a: str, b: str) -> float:
    x, y = _pairs(a), _pairs(b)
    return len(x & y) / max(1, len(x), len(y))


# (a question that goes on from what's been said, by how it's put: "그럼…", "다른 … 문제도", "그건", "What about…", "And…", "…it?")
GOES_ON = re.compile(r"^(그럼|그러면|그리고|그래서|그런데 왜|근데 왜|왜\??$|또|더|좀 더|조금 더|하나 더|한 번 더|다시|계속|아니|응|네|그건|그게|그거|그걸|그 |이건|이게|이거|이걸|이 |저 |위)|(것|거|문제|방법|예시|예|걸|문장|답|시|글|버전)도 |더 (자세히|쉽게|짧게|길게|알려)|"
                     r"^(and|but|so|then|also|why\??$|what about|how about|more|another|again|now|ok(ay)?|yes|no|thanks?|make it|can you (also|make it))\b|\b(it|that|this|these|those|they|them|one|instead|else)\b", re.I)
# (of what's there, with nothing new named: "한 줄로 예시 보여 줘")
ASKS_MORE = re.compile(r'((예시|예를|코드|표로|줄로|짧게|쉽게|간단히|자세히).*|(정리|요약|번역|수정)해 ?|(바꿔|고쳐|줄여|늘려) ?)(줘|주세요|볼래)[.!?]*$|^(show|give) me (an? )?(example|code)', re.I)
# (said by the person themselves: another subject now)
ELSE = re.compile(r'(다른 (얘기|이야기|질문|주제)|딴 (얘기|이야기)|그나저나|화제를)|\b(by the way|different (question|topic|subject)|unrelated|change of subject|on another note)\b', re.I)


def _turns_new(asked: str, subject: str, before: str) -> bool:
    """Whether a question turns to another subject: said to be, or, not put as going on from what's been said, none of its subject is in
    what was talked of before: none of its words in it (by how they begin: "lists", "리스트를").
    A small model names a subject well, but can't be asked this: it says one or the other whatever is the case. Doubtful: no, so the marks are few"""
    if ELSE.search(asked):
        return True
    if GOES_ON.search(asked.strip()) or ASKS_MORE.search(asked.strip()) and len(asked.split()) < 6 or len(re.findall(r'\w+', asked)) < 3:
        return False
    words = [w for w in re.findall(r'\w+', subject.lower()) if len(w) > 1]
    said = re.findall(r'\w+', before.lower())
    begins = lambda w: w[:2] if re.search('[가-힣]', w) else w[:4]
    return bool(words) and not any(begins(w) in x for w in words for x in said)


def _answering(plugin) -> bool:
    return plugin.turns.busy()


async def _ask(plugin, model: str, messages: list[dict], max_tokens: int, shape: dict | None = None) -> str | None:
    """A small job's answer by one of the server's own models, thinking off (None: it couldn't be asked). Never while a chat's being
    answered: the server's computer is the chat's first (GaveWay, at once, also as one begins: a big model may take a while to load, and
    would hold up the person's next message): the order's gate.py's, people's answers first"""
    from .providers.base import ProviderError, collect
    source, _, name = model.partition('/')
    src = plugin._db().one('select * from askcat_sources where name = ?', source)
    if not src or not name:
        return None
    req = {'model': name, 'messages': messages, 'max_tokens': max_tokens, 'temperature': 0.2}
    if shape:
        req['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'out', 'schema': shape}}
    if source == 'ollama' and 'thinking' in await plugin._ollama_caps(name):
        req['reasoning_effort'] = 'none'
    async def ask():
        p = plugin._local(src)
        try:
            got = await asyncio.wait_for(collect(p.stream(req)), TIMEOUT)
            return ((got.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
        except (ProviderError, asyncio.TimeoutError):
            return None
        finally:
            await p.client.aclose()
    return await plugin.turns.job(ask())


async def _bigger(plugin, answered_by: str, light: str) -> str | None:
    """The server's own model for what the light one can't do (what might be said next; a name it found none for): the one that answered, if
    it's the server's; else the server's default. Never one of the person's providers: that would be a request on their key they didn't
    make. None: there's none but the light one"""
    sources = [{'name': s['name'], 'models': plugin._allowed(s, await plugin._source_models(s) or [])} for s in plugin._db().q('select * from askcat_sources order by name')]
    theirs = {f"{s['name']}/{m['id']}" for s in sources for m in s['models']}
    pick = answered_by if answered_by in theirs else plugin._default_model(sources)
    return pick if pick != light else None


# The chats whose jobs wait, in the order they were answered: (account, chat) -> {answers, lines (milestones made by hand,
# each wanting a line), since (when it was first found without its question)}. They're done one at a time once nothing's
# being answered; stopped by an answer that begins, they're done again after it. A chat answered again meanwhile keeps its place, its
# answers together: what might be said next is asked for the last only, a question's milestone for each.
_queue: dict[tuple[int, str], dict] = {}
_named: set[tuple[int, str]] = set()  # (chats a bigger model has been asked to name: once each)
_worker: asyncio.Task | None = None


def later(plugin, uid: int, chat_id: str, answer_id: str | None = None, line: str | None = None):
    """The jobs for an answer just kept (or `line`: for a message made a milestone by hand), put in the queue and left"""
    global _worker
    key = (uid, chat_id)
    if key not in _queue and len(_queue) >= WAITING:
        _queue.pop(next(iter(_queue)))
    job = _queue.setdefault(key, {'answers': [], 'lines': []})
    for kind, x in (('answers', answer_id), ('lines', line)):
        if x:
            job[kind] = [*(a for a in job[kind] if a != x), x][-20:]
    job.pop('since', None)
    if not _worker or _worker.done():
        _worker = asyncio.get_running_loop().create_task(_work(plugin))


async def _work(plugin):
    while _queue:
        if _answering(plugin):
            await asyncio.sleep(0.2)
            continue
        key, job = next(iter(_queue.items()))
        mine, lines = list(job['answers']), list(job['lines'])
        try:
            done = await after_answer(plugin, *key, mine, lines)
        except GaveWay:
            continue
        except Exception as e:
            print(f'askcat: the small jobs for a chat were skipped: {type(e).__name__}')
            done = True
        if _queue.get(key) is not job:
            continue
        if not done and time.monotonic() - job.setdefault('since', time.monotonic()) < LATE:  # (its question isn't here yet: the others first)
            _queue[key] = _queue.pop(key, job)
            await asyncio.sleep(0.5 / len(_queue))
            continue
        job['answers'] = [a for a in job['answers'] if a not in mine]  # (answered again meanwhile: those left)
        job['lines'] = [x for x in job['lines'] if x not in lines]
        if not job['answers'] and not job['lines']:
            _queue.pop(key, None)


# What might be said next in a temporary chat: from the words given, kept nowhere, told to the page alone. One for an account at a time; let go as soon as something is said
_next: dict[int, asyncio.Task] = {}


def leave(uid: int):
    task = _next.pop(uid, None)
    if task:
        task.cancel()


def forget(uid: int):
    """An account that's gone: its jobs. From any thread"""
    for k in [k for k in list(_queue) if k[0] == uid]:
        _queue.pop(k, None)
    for k in [k for k in list(_named) if k[0] == uid]:
        _named.discard(k)
    task = _next.pop(uid, None)
    if task:
        task.get_loop().call_soon_threadsafe(task.cancel)


def next_of(plugin, uid: int, run: str, answered_by: str, asked: str, answer: str):
    async def go():
        for _ in range(20):
            while _answering(plugin):
                await asyncio.sleep(0.2)
            try:
                model = plugin.light_model()
                items = model and _nexts(await _ask(plugin, await _bigger(plugin, answered_by, model) or model, _next_ask(asked, answer), 250, NEXT), asked)
                if items:
                    plugin._tell(uid, run, {'followups': items})
                return
            except GaveWay:
                continue
            except Exception as e:
                return print(f'askcat: the small jobs for a chat were skipped: {type(e).__name__}')
    leave(uid)
    _next[uid] = asyncio.get_running_loop().create_task(go())


async def after_answer(plugin, uid: int, chat_id: str, answers: list[str], lines: list[str] = ()) -> bool:
    """The jobs for a chat's answers, by how the chat is now: not for what's been edited, undone, asked again or deleted since. False: an
    answer, or its question, isn't in the chat yet (the page's own changes may come a moment after a quick answer)"""
    model = plugin.light_model()
    if not model:
        return True
    core = plugin.app.core
    chat = (await asyncio.to_thread(trash.chats_of, core.db, uid)).get(chat_id)
    if not chat:
        return False  # (deleted, or not here yet: let go after LATE)
    if chat.get('trashed'):
        return True
    turns = sorted((t for t in chat.get('turns', []) if isinstance(t, dict)), key=lambda t: t.get('at') or 0)
    place = {t.get('id'): i for i, t in enumerate(turns)}
    asked_of = lambda i: next((t for t in reversed(turns[:i]) if t.get('role') == 'user'), None)
    gone, off = chat.get('cut') or [], chat.get('unmarked') or []
    marks = {m.get('turn'): m for m in chat.get('milestones') or [] if isinstance(m, dict)}
    here, lines = [a for a in answers if a not in gone], [x for x in lines if x not in gone and x not in off]
    if any(a not in place or not asked_of(place[a]) for a in here) or any(x not in place or x not in marks for x in lines):
        return False
    here = [a for a in here if turns[place[a]].get('content')]
    if not here and not lines:
        return True
    model_of = turns[place[here[-1]]] if here else next((t for t in reversed(turns) if t.get('model')), {})
    bigger = await _bigger(plugin, model_of.get('model') or '', model)

    # (a milestone made by hand: a line for it, in place of the message's first words)
    for x in lines:
        words = turns[place[x]].get('content') or ''
        line = None
        for m in dict.fromkeys([model, bigger]):
            line = line or (_name(await _ask(plugin, m, _name_ask(words), 40), words) if m and words.strip() else None)
        if line and marks[x].get('own'):
            _op(core, uid, f'line-{x[:40]}-{int(time.time())}', {'k': 'markline', 'chat': chat_id, 'turn': x, 'line': line})
    if not here:
        return True

    # (what the person might say next: after the chat's last words only, and not after an answer that was cut off)
    last = turns[-1]
    if last.get('id') == here[-1] and not last.get('stopped') and not _kept(core, uid, f"follow-{last['id']}"):
        asked = asked_of(len(turns) - 1)
        items = _nexts(await _ask(plugin, bigger or model, _next_ask(asked.get('content') or '', shown_words(uncited(last['content']) if last.get('web') else last['content'])), 250, NEXT), asked.get('content') or '')
        if items:
            _op(core, uid, f"follow-{last['id']}", {'k': 'followups', 'chat': chat_id, 'turn': last['id'], 'items': items})

    for a in here:
        asked = asked_of(place[a])
        words, at = asked.get('content') or '', turns.index(asked)
        before = turns[:place[a]]  # (the first exchange: one question, or none of those before it answered (interrupted, say))
        first = sum(t.get('role') == 'user' for t in before) == 1 or not any(t.get('role') == 'assistant' and t.get('content') for t in before)
        # (its name: once, after the first exchange, if the person hasn't named it. What the light model says may be no name (an answer, a
        # greeting): then the bigger one is asked, once. Neither: the chat keeps its first words)
        unnamed = first and not chat.get('named') and not chat.get('auto') and bool(words.strip())
        marked = asked['id'] in marks or asked['id'] in off or _kept(core, uid, f"mile-{asked['id']}")  # (one there, the person's own too; one they removed)
        if not unnamed and marked:
            continue
        about = _name(await _ask(plugin, model, _name_ask(words), 40), words)
        if unnamed and not about and bigger and (uid, chat_id) not in _named:
            about = _name(await _ask(plugin, bigger, _name_ask(words), 40), words)
            _named.add((uid, chat_id))
        if unnamed and about:
            _op(core, uid, f'name-{chat_id}', {'k': 'autoname', 'id': chat_id, 'title': about})
        # (a milestone where the talk turns to something new: the first question always (by its first words, if it has no better name),
        # then one whose subject isn't what was just talked of)
        line = about or (first and _first_words(words))
        if not marked and line and (first or _turns_new(words, line, '\n'.join(shown_words(t.get('content') or '') for t in turns[max(0, at - 8):at]))):
            _op(core, uid, f"mile-{asked['id']}", {'k': 'milestone', 'chat': chat_id, 'turn': asked['id'], 'at': asked.get('at'), 'line': line})
    return True


def _kept(core, uid: int, oid: str) -> bool:
    return bool(core.db.one('select 1 from sync_ops where user_id = ? and app = ? and op_id = ?', uid, trash.APP, oid[:64]))


def _first_words(text: str) -> str:
    line = (text.strip().split('\n') or [''])[0]
    return line if len(line) <= 60 else f'{line[:57]}…'


def _op(core, uid: int, oid: str, body: dict):
    """A change to the account's chats, kept once (by its id), numbered after the rest, every browser told"""
    db = core.db
    with db.lock:
        if db.one('select 1 from sync_ops where user_id = ? and app = ? and op_id = ?', uid, trash.APP, oid[:64]):
            return
        db.run('insert into sync_ops (user_id, app, seq, op_id, device, at, body) values (?, ?, ?, ?, ?, ?, ?)',
               uid, trash.APP, core.sync_head(uid, trash.APP) + 1, oid[:64], 'askcat-server', time.time(), json.dumps(body, separators=(',', ':')))
    core.notify([uid], 'head', {'app': trash.APP, 'head': core.sync_head(uid, trash.APP)})
