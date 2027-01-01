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

from . import quiet, trash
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
FILED = {'ko': ('이 논문 단계별로 설명해 줘\n(첨부한 파일: "Attention Is All You Need")', 'Attention Is All You Need 논문 설명'),
         'en': ('What does this paper propose?\n(Attached file: "Attention Is All You Need")', 'Attention Is All You Need explained')}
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


def _with_files(asked: str, titles: list[str] = ()) -> str:
    """The question, with the titles of the files attached to it (task 55, 31a: "논문 이해하기" for every paper, before)"""
    if not titles:
        return asked
    head = '첨부한 파일' if _lang(asked) == 'ko' else 'Attached file'
    return asked + '\n(' + head + ': ' + ', '.join(f'"{t[:120]}"' for t in titles[:3]) + ')'


def _name_ask(asked: str, titles: list[str] = ()) -> list[dict]:
    """The question a chat's name is got with: the task said at every turn, the examples too (a small model answers the message otherwise)"""
    how, shown = NAME[_lang(asked)]
    say = [m for q, a in [*shown, FILED[_lang(asked)]] for m in ({'role': 'user', 'content': how + q}, {'role': 'assistant', 'content': a})]
    return [*say, {'role': 'user', 'content': how + _with_files(asked[:600], titles)}]


# (a chat named again (task 55, E), once, after its third question, if the person hasn't named it: by all it's been about, not its first words only
# ("오늘의 피로감" for a chat mostly about 김치찌개, before)
RENAME = {
    'ko': ('이 대화 전체의 제목(명사구, 2~6단어)을 붙여. 대화가 주로 다룬 것을 담아. 답하지 마.\n\n',
           ('질문들: 비 와서 심심해 | 집에서 할 만한 거 있어? | 퍼즐 추천해 줘 | 1000피스 퍼즐 빨리 맞추는 요령은?', '답의 요지: 집에서 할 일 | 퍼즐과 보드게임 추천 | 1000피스 퍼즐 고르기 | 테두리부터 맞추는 요령', '직소 퍼즐 맞추는 요령')),
    'en': ('Give this whole chat a title (a noun phrase, 2 to 6 words) in its language, naming what it was mostly about. Do not answer it.\n\n',
           ('Questions: It is raining and I am bored | Anything to do at home? | Suggest a puzzle | How do I finish a 1000-piece puzzle faster?', "Answers' gist: things to do at home | puzzles and board games | picking a 1000-piece puzzle | edges first", 'Doing jigsaw puzzles faster')),
}


def _rename_ask(questions: list[str], gists: list[str], titles: list[str] = ()) -> list[dict]:
    lang = _lang(' '.join(questions))
    how, (q, g, a) = RENAME[lang]
    qs, gs = ('질문들', '답의 요지') if lang == 'ko' else ('Questions', "Answers' gist")
    asked = f"{qs}: {' | '.join(x[:100] for x in questions[:8])}\n{gs}: {' | '.join(x[:100] for x in gists[:6])}"
    return [{'role': 'user', 'content': how + q + '\n' + g}, {'role': 'assistant', 'content': a}, {'role': 'user', 'content': how + _with_files(asked, titles)}]


def _gist(text: str) -> str:
    """An answer's first sentence, plain"""
    words = _plain(re.sub(r'```[\s\S]*?```', ' ', shown_words(text or ''))[:600])
    return re.split(r'(?<=[.!?。])\s|(?<=다\.)', words)[0][:100] if words else ''


def _can_line(can: dict | None, lang: str) -> str:
    """What the AI of the chat can do, for what the person might ask of it next (task 55, F: "이걸 이메일로 보내면 어때?", "사진 보여 줘", before)"""
    can = can or {}
    apps = [a for a in can.get('apps') or [] if isinstance(a, str)][:8]
    if lang == 'ko':
        yes = ['글, 표, 차트 쓰기'] + ['웹 검색'] * bool(can.get('web')) + ['그림 그리기'] * bool(can.get('draw')) + ([f"앱({', '.join(apps)}) 쓰기"] if apps else [])
        no = ['이메일이나 메시지 보내기', '전화', '예약', '알림'] + ['웹 검색'] * (not can.get('web')) + ['사진이나 그림'] * (not can.get('draw'))
        return f"이 AI가 할 수 있는 것: {', '.join(yes)}. 할 수 없는 것: {', '.join(no)}. 할 수 없는 것은 부탁하지 마. 그림은 모양이나 과정을 다룬 답에만, 차트는 숫자가 여럿 있는 답에만 부탁해."
    yes = ['write text, tables and charts'] + ['search the web'] * bool(can.get('web')) + ['make pictures'] * bool(can.get('draw')) + ([f"use the apps {', '.join(apps)}"] if apps else [])
    no = ['send email or messages', 'make calls', 'book things', 'set reminders'] + ['search the web'] * (not can.get('web')) + ['show photos or pictures'] * (not can.get('draw'))
    return f"This AI can: {', '.join(yes)}. It cannot: {', '.join(no)}. Never ask it for what it cannot do. Ask for a picture only after an answer about shapes or a process, a chart only after one with several numbers."


def _next_ask(asked: str, answer: str, can: dict | None = None) -> list[dict]:
    how, shown = GO_ON[_lang(asked)]
    how = f'{how}\n{_can_line(can, _lang(asked))}'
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


# (a title that says it's an answer: "김치찌개 레시피에 대한 답변" is "김치찌개 레시피"; one with a particle left alone, or two together: none)
ANSWERED = re.compile(r'\s*(에 대한|에 관한|관련(된)?)\s*(답변|대답|응답|설명)$|(?<=\S)\s+(답변|대답|응답)$|^(answer|response|reply) (to|about|on)\s+', re.I)
PARTICLES = re.compile(r'(^|\s)(은|는|이|가|을|를|의|에|와|과|도|로|으로|에서)(\s|$)|[가-힣](을|를|은|는|에서|으로|에게|한테)$|[가-힣](을|를|은|는)(의|을|를|은|는)(\s|$)')


def _name(said: str | None, asked: str, source: str | None = None) -> str | None:
    """A chat's name, out of what a model said: a short phrase; a sentence, a greeting, the question over again, or another language: none.
    `source`: what it's of (the question, the files' titles, the answer): a name with words that aren't there is none (task 55, 41)"""
    x = re.sub(r'(?<=\S) (요청|request)$', '', _plain(quiet.tidy((said or '').strip().split('\n')[0])).rstrip('.'))  # (askcat's notes and tools' names left out: quiet.py)
    x = ANSWERED.sub('', x).strip() if x else x
    ok = x and len(x) <= (24 if _lang(x) == 'ko' else 48) and len(x.split()) <= 7 and not re.search(r'[.!?。！？:…=]', x) and not SENTENCE.search(x) and not TALK.search(x) and not PARTICLES.search(x)
    ok = ok and (source is None or _grounded(x, source))
    return x if ok and not _foreign(x, asked) and re.sub(r'\W', '', x).lower() != re.sub(r'\W', '', asked).lower() else None


# (words a title may have that needn't be in what it's of)
GENERIC_KO = re.compile(r'(방법|이유|선택|추천|정리|요약|설명|비교|작성|계획|문의|질문|첫인사|인사|소개|분석|차이|원리|뜻|의미|목록|아이디어|팁|해결|사용법|만들기|짧은|간단한|문구|메뉴|일정|도움|대화|이야기|궁금증|기초|개념|예시|문제|풀이|요청|논문|파일|문서|내용|핵심|주요|전체|단계별|이해|이해하기|공부|학습|정보|안내|질문들|방식|구조|과정|특징|장단점|효과|결과|활용|적용|사용|정의|종류|예제|퀴즈|채점|번역|수정|검토|비결|레시피|조언|고민|추천|만드는|하는|쓰는|짓기|쓰기|읽기|보기|찾기|고르기|배우기|시작|기본|소감|평가|목표|대처|해석|그리기|종합|전반|개요|입문|원인|영향|관계|역할)')
GENERIC_EN = set(('way ways how why what guide tips ideas idea summary overview comparison choosing choice plan planning question questions explanation explained explaining explain list '
                  'introduction intro basics basic difference differences meaning short quick simple help chat conversation about notes note paper papers file document key main '
                  'reason reasons step steps understanding learning study info information first hello greeting request details detail review analysis example examples problem problems solution '
                  'solutions answer answers proposal proposed method methods structure process making writing reading using use uses role effect effects results result causes cause '
                  'quiz grading translation fixing advice recipe recipes the a an of for and or to in on at with from by your my vs').split())


def _grounded(title: str, source: str) -> bool:
    """Whether each word of a title that says what it's about is in the source (by how it begins: "lists", "리스트를"), but those any
    title may have ("방법", "summary"); numbers all there (the small model named a lab meeting "잠실 랩 timing", with 잠실 nowhere)"""
    low, flat = source.lower(), re.sub(r'\s+', '', source.lower())
    for w in re.findall(r'[가-힣]+|[A-Za-z][A-Za-z\'’-]*|\d+(?:\.\d+)?', title):
        if w[0].isdigit():
            if w not in source:
                return False
            continue
        if re.match('[가-힣]', w):
            w = re.sub(r'(은|는|이|가|을|를|의|에|에서|으로|로|와|과|도|만|하기|하는|한|된|적|들)$', '', w) if len(w) > 2 else w
            if not w or GENERIC_KO.fullmatch(w):
                continue
            if w[:2] not in flat:
                return False
            continue
        x = w.lower().strip("'’-")
        if x in GENERIC_EN or len(x) < 3:
            continue
        x = re.sub(r"(['’]s|ing|ed|es|s|er|ers|ly)$", '', x) if len(x) > 4 else x
        if x[:4 if len(x) >= 6 else 3] not in low:
            return False
    return True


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


# (what the AI of a chat can't do, whatever the follow-ups say: send, call, book, remind; a photo, a search, an app only where it can. And
# what a person never says: a tool's name, an item's id)
NEVER = re.compile(r'이메일|메일로|메일을|보내|전송|전화|문자를|문자로|카톡|메신저|예약해|예약 ?(좀|해 ?줘)|알림|알람|리마인드|공유해 ?줘|출력해 ?줘|인쇄'
                   r'|\b(e-?mail|send|sent|mail (it|this|them)|call (me|them|him|her)|phone|text (me|it|them)|message (me|them)|remind|reminder|alarm|book (a|me|it|the)|reserve|print|share (it|this) with)\b', re.I)
PICTURE = re.compile(r'사진|이미지|그림|일러스트|\b(photos?|pictures?|images?|illustrat\w+|draw\w*)\b', re.I)
SEARCH = re.compile(r'검색|찾아 ?봐|최신|요즘 뉴스|뉴스|실시간|\b(search|look (it )?up|google|browse|latest|news|current price|today\'s)\b', re.I)
INNARDS = re.compile(r'(?<![A-Za-z0-9_])[a-z]+_[a-z_]+(?![A-Za-z0-9_])|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|\b[0-9a-f]{16,}\b', re.I)
APPS = re.compile(r'(?<![A-Za-z0-9])(tab|pdf|bib|db|ask|hub|core)cat(?![A-Za-z0-9])', re.I)


def _able(x: str, can: dict | None) -> bool:
    """Whether a follow-up asks for what the chat's AI can do (`can` None: not known, only what's never done is let go)"""
    if NEVER.search(x) or INNARDS.search(x):
        return False
    if can is None:
        return True
    apps = {a.lower() for a in can.get('apps') or [] if isinstance(a, str)}
    return (bool(can.get('draw')) or not PICTURE.search(x)) and (bool(can.get('web')) or not SEARCH.search(x)) and all(m.group(0).lower() in apps for m in APPS.finditer(x))


# (a picture or a chart offered next only where one fits the answer (task 57, 7: "이 문장들을 그림으로 그려 줘" after a translation, "차트 그려 줘"
# after plain prose, in 4/4 sets): a picture where the talk is of something seen (a shape, a process, a place), never of words (a translation,
# an email, grammar); a chart where the answer has several numbers)
CHART = re.compile(r'차트|그래프|도표|\b(charts?|graphs?|plot)\b', re.I)
SEEN = re.compile(r'과정|단계|순서|구조|모양|생김새|형태|풍경|경치|여행|장소|요리|음식|레시피|찌개|지도|배치|레이아웃|디자인|로고|캐릭터|동물|식물|꽃|건물|도형|흐름|순환|회로|그림|사진|이미지|'
                  r'\b(process|steps?|structure|shapes?|looks? like|landscape|trips?|places?|recipes?|dish(es)?|food|map|layout|design|logo|character|animals?|plants?|flowers?|buildings?|cycle|flow|circuit|diagram|pictures?|photos?|images?)\b', re.I)
WORDY = re.compile(r'번역|영어로|한국어로|일본어로|중국어로|메일|편지|답장|문법|맞춤법|고쳐|교정|문장|문단|단락|표현|단어|뜻이|무슨 뜻|요약|'
                   r'\b(translat\w*|in english|in korean|e-?mail|letter|grammar|proofread|rephrase|wording|sentences?|paragraphs?|words?|meaning|summar\w*)\b', re.I)
NUMBER = re.compile(r'(?<![\w.])\d[\d,]*(?:\.\d+)?')


def _fits(x: str, asked: str, answer: str) -> bool:
    """Whether a follow-up for a picture or a chart fits what was asked and answered (any other: yes)"""
    if CHART.search(x) and (WORDY.search(asked) or len(NUMBER.findall(answer or '')) < 3):
        return False
    if PICTURE.search(x) and not CHART.search(x) and (WORDY.search(asked) or not SEEN.search(f'{asked}\n{(answer or "")[:700]}')):
        return False
    return True


def _nexts(said: str | None, asked: str, can: dict | None = None, answer: str = '') -> list[str]:
    """What the person might say next, out of what the model said: their own words, ready to send; nothing put to them, none that says the
    one asked again, nor one another, nor one the chat's AI can't do"""
    m = re.search(r'\{[\s\S]*\}', said or '')
    try:
        items = json.loads(m.group(0)).get('next') if m else []
    except (ValueError, AttributeError):
        items = []
    out: list[str] = []
    for x in items if isinstance(items, list) else []:
        if isinstance(x, str) and quiet.BARE_ID.search(x) and not quiet.BARE_ID.search(asked or ''):  # (one with an id in it: none (quiet takes ids out, and what's left is no request))
            continue
        x = _plain(quiet.tidy(x)) if isinstance(x, str) else ''  # (askcat's notes and tools' names left out: quiet.py)
        if 2 < len(x) <= 100 and _says(x, asked) and _able(x, can) and _fits(x, asked, answer) and not (LEAKS.search(x) and not LEAKS.search(asked)) and not _foreign(x, asked) and all(_alike(x, y) < 0.7 for y in [asked, *out]):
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


def later(plugin, uid: int, chat_id: str, answer_id: str | None = None, line: str | None = None, can: dict | None = None):
    """The jobs for an answer just kept (or `line`: for a message made a milestone by hand), put in the queue and left. `can`: what the
    chat's AI could do in that answer (the web, pictures, the apps), for what might be said next"""
    global _worker
    key = (uid, chat_id)
    if key not in _queue and len(_queue) >= WAITING:
        _queue.pop(next(iter(_queue)))
    job = _queue.setdefault(key, {'answers': [], 'lines': []})
    if can is not None:
        job['can'] = can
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
            done = await after_answer(plugin, *key, mine, lines, job.get('can'))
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
    for k in [k for k in list(_renamed) if k[0] == uid]:
        _renamed.discard(k)
    task = _next.pop(uid, None)
    if task:
        task.get_loop().call_soon_threadsafe(task.cancel)


def next_of(plugin, uid: int, run: str, answered_by: str, asked: str, answer: str, can: dict | None = None):
    async def go():
        for _ in range(20):
            while _answering(plugin):
                await asyncio.sleep(0.2)
            try:
                model = plugin.light_model()
                items = model and _nexts(await _ask(plugin, await _bigger(plugin, answered_by, model) or model, _next_ask(asked, answer, can), 250, NEXT), asked, can, answer)
                if items:
                    plugin._tell(uid, run, {'followups': items})
                return
            except GaveWay:
                continue
            except Exception as e:
                return print(f'askcat: the small jobs for a chat were skipped: {type(e).__name__}')
    leave(uid)
    _next[uid] = asyncio.get_running_loop().create_task(go())


async def after_answer(plugin, uid: int, chat_id: str, answers: list[str], lines: list[str] = (), can: dict | None = None) -> bool:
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
    # (an answer of cards only (a question card, a change to approve) has no words: its question is named all the same (task 55, E))
    here = [a for a in here if turns[place[a]].get('content') or turns[place[a]].get('role') == 'assistant']
    if not here and not lines:
        return True
    model_of = turns[place[here[-1]]] if here else next((t for t in reversed(turns) if t.get('model')), {})
    bigger = await _bigger(plugin, model_of.get('model') or '', model)
    # (names and milestones by the bigger model first where it's the one that answered (loaded, and idle now): the small one's were wrong
    # about 6 times in 14 (task 55, 41); else the small one, the bigger only for a chat's name it found none for)
    own = bool(bigger) and bigger == (model_of.get('model') or '')
    namers = [bigger, model] if own else [model]
    said = lambda t: shown_words(uncited(t.get('content') or '') if t.get('web') else t.get('content') or '')

    async def name_of(words: str, source: str, titles: list[str]) -> str | None:
        # (one grounded in what it's of, either model's; else the bigger one's as it is: it puts things in words of its own ("피로 회복" for
        # "피곤하다", "병목 블록" for "bottleneck block"), the small one's ungrounded ones were the wrong ones)
        kept = None
        for m in namers:
            plain = _name(await _ask(plugin, m, _name_ask(words, titles), 40), words)
            if plain and _grounded(plain, source):
                return plain
            kept = kept or (plain if m == bigger else None)
        return kept

    # (a milestone made by hand: a line for it, in place of the message's first words)
    for x in lines:
        words = turns[place[x]].get('content') or ''
        titles = _titles_of(turns[place[x]])
        line = await name_of(words, '\n'.join([words, *titles]), titles) if words.strip() else None
        if line and marks[x].get('own'):
            _op(core, uid, f'line-{x[:40]}-{int(time.time())}', {'k': 'markline', 'chat': chat_id, 'turn': x, 'line': line})
    if not here:
        return True

    # (what the person might say next: after the chat's last words only, and not after an answer that was cut off, nor one of cards only)
    last = turns[-1]
    if last.get('id') == here[-1] and last.get('content') and not last.get('stopped') and not _kept(core, uid, f"follow-{last['id']}"):
        asked = asked_of(len(turns) - 1)
        items = _nexts(await _ask(plugin, bigger or model, _next_ask(asked.get('content') or '', said(last), can), 250, NEXT), asked.get('content') or '', can, said(last))
        if items:
            _op(core, uid, f"follow-{last['id']}", {'k': 'followups', 'chat': chat_id, 'turn': last['id'], 'items': items})

    for a in here:
        asked = asked_of(place[a])
        words, at = asked.get('content') or '', turns.index(asked)
        titles = _titles_of(asked)
        source = '\n'.join([words, *titles, said(turns[place[a]])[:4000]])
        before = turns[:place[a]]  # (the first exchange: one question, or none of those before it answered (interrupted, say))
        first = sum(t.get('role') == 'user' for t in before) == 1 or not any(t.get('role') == 'assistant' and t.get('content') for t in before)
        # (its name: once, after the first exchange, if the person hasn't named it. What the light model says may be no name (an answer, a
        # greeting): then the bigger one is asked, once. Neither: the chat keeps its first words)
        unnamed = first and not chat.get('named') and not chat.get('auto') and bool(words.strip())
        marked = asked['id'] in marks or asked['id'] in off or _kept(core, uid, f"mile-{asked['id']}")  # (one there, the person's own too; one they removed)
        if not unnamed and marked:
            continue
        about = await name_of(words, source, titles)
        if unnamed and not about and bigger and not own and (uid, chat_id) not in _named:
            about = _name(await _ask(plugin, bigger, _name_ask(words, titles), 40), words)  # (the bigger one's as it is: name_of)
            _named.add((uid, chat_id))
        if unnamed and about:
            _op(core, uid, f'name-{chat_id}', {'k': 'autoname', 'id': chat_id, 'title': about})
        # (a milestone where the talk turns to something new: the first question always (by its first words, if it has no better name),
        # then one whose subject isn't what was just talked of)
        line = about or (first and _first_words(words))
        if not marked and line and (first or _turns_new(words, line, '\n'.join(shown_words(t.get('content') or '') for t in turns[max(0, at - 8):at]))):
            _op(core, uid, f"mile-{asked['id']}", {'k': 'milestone', 'chat': chat_id, 'turn': asked['id'], 'at': asked.get('at'), 'line': line})

    # (named again, once, after its third question, if the person hasn't named it: by all it's been about (task 55, E))
    asks = [t for t in turns[:place[here[-1]] + 1] if t.get('role') == 'user' and (t.get('content') or '').strip()]
    if len(asks) >= RENAME_AFTER and not chat.get('named') and (uid, chat_id) not in _renamed and not _kept(core, uid, f'rename-{chat_id}'):
        _renamed.add((uid, chat_id))
        questions = [t['content'] for t in asks]
        gists = [g for t in turns[:place[here[-1]] + 1] if t.get('role') == 'assistant' and (g := _gist(t.get('content') or ''))]
        titles = list(dict.fromkeys(x for t in asks for x in _titles_of(t)))
        source = '\n'.join([*questions, *titles, *(said(t)[:3000] for t in turns if t.get('role') == 'assistant')])
        kept = None
        for m in dict.fromkeys([bigger or model, model]):
            plain = _name(await _ask(plugin, m, _rename_ask(questions, gists, titles), 40), ' '.join(questions[-1:]))
            got = plain if plain and _grounded(plain, source) else None
            kept = kept or (plain if m == bigger else None)
            got = got or (kept if m == model else None)
            if got:
                if got != chat.get('auto'):
                    _op(core, uid, f'rename-{chat_id}', {'k': 'autoname', 'id': chat_id, 'title': got})
                break
    return True


RENAME_AFTER = 3
_renamed: set[tuple[int, str]] = set()  # (chats named again: once each)


def _titles_of(turn: dict) -> list[str]:
    """The titles of the files attached to a question, as they were read for it (attach.title_of): those that say more than the file's name"""
    from .attach import title_of
    out = []
    for f in turn.get('files') or []:
        if isinstance(f, dict) and isinstance(f.get('node'), str):
            t = title_of(f['node'])
            if t and t != f.get('name'):
                out.append(t)
    return out


def _kept(core, uid: int, oid: str) -> bool:
    return bool(core.db.one('select 1 from sync_ops where user_id = ? and app = ? and op_id = ?', uid, trash.APP, oid[:64]))


def _first_words(text: str) -> str:
    line = (text.strip().split('\n') or [''])[0]
    return line if len(line) <= 60 else f'{line[:57]}…'


def _op(core, uid: int, oid: str, body: dict):
    """A change to the account's chats, kept once (by its id), numbered after the rest, every browser told"""
    from .apptools import sync_put
    sync_put(core, uid, body, id=oid[:64])
