"""Which language an answer is in, and what the model is told of it (task 55 B: gemma4:e4b answered Korean questions in English in about
8 of 14 turns of the simulations, even after "답은 한국어로").

- The page's UI language (`ui`: what askcat-web, or an app's AskBox, sends as `lang`) is the language of cards, tools' words and askcat's
  own lines (decision 3): normalised to 'ko' or 'en'.
- The reply's language: the newest message that names one for the answers ("답은 한국어로", "answer in English") holds for the chat;
  else the newest message's own letters, quotes and code left out (a Korean question quoting a long English sentence is Korean); where
  the letters don't tell, the UI language.
- The model is told it once before the chat (`line`), and once more as the very last words of the newest message (`hint`), after every
  note askcat adds (most of them English), in that language."""
import re

NAMES = {'ko': 'Korean', 'en': 'English'}
CODE = re.compile(r'```.*?(```|$)|`[^`\n]*`', re.S)
# (a quote long enough to be text asked about, not a word: left out when telling the question's own language)
QUOTED = re.compile(r'"[^"\n]{12,}"|“[^”]{12,}”|\'[^\'\n]{24,}\'|‘[^’]{12,}’|「[^」]{12,}」|^>.*$', re.M)
# (a message that sets the answers' language, not one that asks for a text in another: "영어로 한 단락 써 줘" is the latter)
SET_KO = re.compile(r'(답|대답|답변|말)(은|는|을|를|도)?\s*(꼭\s*|항상\s*|계속\s*)?(한국어|한글|우리말)로|(한국어|한글|우리말)로\s*(만\s*)?(답|대답|말)(해|하|을|을래|좀)|'
                    r'\b(answer|reply|respond|speak|talk|write)\s+(to me\s+)?(only\s+)?in\s+Korean\b', re.I)
SET_EN = re.compile(r'(답|대답|답변|말)(은|는|을|를|도)?\s*(꼭\s*|항상\s*|계속\s*)?영어로|영어로\s*(만\s*)?(답|대답|말)(해|하|을|좀)|'
                    r'\b(answer|reply|respond|speak|talk)\s+(to me\s+)?(only\s+)?in\s+English\b', re.I)


def ui_lang(x) -> str | None:
    """The page's language as sent ('ko', 'ko-KR', 'en-US', ...): 'ko', 'en', or None (not said)"""
    if not isinstance(x, str) or not x.strip():
        return None
    return 'ko' if x.strip().lower().startswith('ko') else 'en'


def letters(text: str) -> str | None:
    """'ko' or 'en' by a message's own letters (code and long quotes left out), None where they don't tell"""
    s = QUOTED.sub(' ', CODE.sub(' ', text or ''))
    ko, latin = len(re.findall('[가-힣]', s)), len(re.findall('[A-Za-z]', s))
    if ko and ko * 2 >= latin:
        return 'ko'
    if ko >= 4 and ko * 5 >= latin:  # (a Korean sentence around English terms and names)
        return 'ko'
    if latin >= 3 and not ko:
        return 'en'
    return None


def set_by(words: list[str]) -> str | None:
    """The language the person set for the answers, by the newest message that sets one; None: none did"""
    for w in reversed([w for w in words if isinstance(w, str)]):
        s = CODE.sub(' ', w)
        ko, en = SET_KO.search(s), SET_EN.search(s)
        if ko or en:
            return 'ko' if ko and (not en or ko.start() > en.start()) else 'en'
    return None


def reply(words: list[str], ui: str | None) -> str:
    """'ko' or 'en': what the answer is written in"""
    newest = next((w for w in reversed(words) if isinstance(w, str) and w.strip()), '')
    return set_by(words) or letters(newest) or ui or 'en'


def line(to: str) -> str:
    """Before the chat"""
    name = NAMES.get(to, 'English')
    # (task 55: a longer line, also saying askcat's notes don't change the language, cost ask_person in Korean: 0/10 against 5/10 with none
    # (tests/real_small_plans.py, A1 and A3, 2026-12-28): the notes were taken for less)
    return f'Answer in {name}; a text they ask for in another language (a translation, a paragraph in English) is in that language.'


# (an answer that stopped as what it was given is too long for the model even cut short: said to the person in their language, where the
# page shows the server's words as they are (corecat's AskBox, in pdfcat's panel: check-1229 C2). The chat page says the same (i18n.ts tooLong))
TOO_LONG = {'en': 'This is longer than the model can read at once, even cut short. Ask about one part at a time, or start a new chat.',
            'ko': '모델이 한 번에 읽기에는 너무 길어요. 줄여도 들어가지 않았어요. 한 부분씩 묻거나 새 대화에서 물어봐 주세요.'}


def too_long(lang: str | None) -> str:
    return TOO_LONG.get(lang or 'en', TOO_LONG['en'])


# (before the chat, to the server's own model, for a Korean answer: in Korean. The search-off sentence, Korean, was there for every question
# before task 57 and kept the answers Korean; without it "다른 채팅에서 … 기억해?" was answered in English (tests/real_reply_language.py L1))
KO_LINE = '답은 한국어로 쓰세요. 다른 언어로 써 달라고 한 글만 그 언어로 쓰세요.'


def hint(to: str) -> str:
    """The very last words of the newest message, after askcat's notes: only where the answer isn't English (the notes are)"""
    if to == 'ko':
        # (next-44: "undo를 통해 한 번에 되돌릴 수 있습니다": the page's own Korean words, not English ones)
        return '[askcat: 답은 한국어로 쓰세요. 다른 언어로 써 달라고 한 글만 그 언어로 쓰세요. 화면의 한국어 낱말을 쓰세요: undo가 아니라 되돌리기, card가 아니라 카드.]'
    return ''


# (a short answer asked for (task 55 D))
BRIEFLY = re.compile(r'짧게|간단히|간단하게|간략히|간략하게|한 줄로|한두 줄|한두 문장|\b(briefly|in brief|keep it short|short answer|in short|in a sentence|in one line|tl;?dr|concise(ly)?)\b', re.I)
# (short is fewer words, not one paragraph: "5분 스트레칭 알려줘. 짧게." ran five stretches into one sentence 2/2 with "a few sentences" (task 57, 6))
BRIEF = {'ko': '[askcat: 짧게 답해 달라고 했어요. 말을 줄이고, 한 가지 안만 쓰고, 덧붙이는 팁이나 다른 버전은 빼세요. 여러 항목(단계, 동작, 재료)은 한 줄씩 짧은 목록으로 쓰세요.]',
         'en': "[askcat: they asked for it short: fewer words, one version, no extra tips or alternatives. Several items (steps, moves, ingredients) stay a list, one short line each.]"}


# (a text to fix, or to add a sentence to: one text back (task 57, hubcat's s3: "문법만 고쳐 줘" got 3 versions and ~1000 characters; "문장 하나 추가"
# gave back the paragraph with a sentence of it twice))
FIXES = re.compile(r'(문법|맞춤법|오타|띄어쓰기)(만|을|를|이|좀)?\s*(좀\s*)?(고쳐|교정|수정|바로잡|봐 ?줘|확인)|교정해|첨삭|\b(proofread|fix (the |my )?(grammar|spelling|typos)|correct (the |my )?(grammar|spelling))\b', re.I)
FIX = {'ko': '[askcat: 고친 글 하나만 쓰세요. 다른 버전, 고른 이유, 덧붙이는 설명은 빼세요. 고친 곳을 말하려면 한두 줄로만.]',
       'en': "[askcat: give back the one corrected text: no other versions or long explanations; at most a line or two on what changed.]"}
ADDS = re.compile(r'(문장|한 줄|내용|예시|부분)\S{0,3}\s*(을|를)?\s*(하나|한 ?개|몇 ?개)?\s*(더\s*)?(추가|넣어|덧붙)|\badd (a|one|another) (sentence|line)\b', re.I)
ADD = {'ko': '[askcat: 앞의 글 전체를 다시 쓰되, 새 문장만 맞는 자리에 더하세요. 다른 문장은 그대로 두고, 어느 문장도 두 번 쓰지 마세요.]',
       'en': "[askcat: write the whole text again with only the new sentence added where it fits: every other sentence as it was, none of them twice.]"}


# (asked which languages it speaks: a vague "다양한 언어를…" 5/5, and "다 나열해봐" after it listed the apps' tools (task 57, 2))
ABOUT_LANGUAGES = re.compile(r'(할 ?줄 ?아는|할 수 있는|구사(하는|할 수 있는)|가능한|알아듣는|지원하는|쓸 수 있는)\s*(언어|외국어)|(언어|외국어)\S{0,3}\s*(몇 ?개|뭐 ?뭐|할 ?줄|구사|가능해|지원해|할 수 있)|'
                             r'(언어|외국어)로\s*(말|대화|답)\S{0,2}\s*(수 있|할 줄)|너.{0,10}(언어|외국어)\S{0,3}\s*(뭐|몇)|'
                             r'\b(which|what|how many) languages (do|can) you\b|\blanguages (do|can) you\b', re.I)
LANGUAGES = {'ko': '[askcat: 할 줄 아는 언어를 물었어요. 대표적인 언어를 이름으로 여럿 들어 답하세요(한국어, 영어, 일본어, 중국어, 스페인어, 프랑스어, 독일어 …). 도구나 앱 이야기는 하지 마세요.]',
             'en': "[askcat: they asked which languages you know: name many of them (English, Korean, Japanese, Chinese, Spanish, French, German …). Do not bring up tools or apps.]"}


def about_languages(asked: str) -> bool:
    return bool(ABOUT_LANGUAGES.search(CODE.sub(' ', asked or '')))


# (the choice left to it: "네가 골라서 끝까지 해 줘" got 9 ids and the question again (hubcat's s6, 5))
CHOOSE = re.compile(r'(네가|니가|너가|알아서|아무거나|마음대로)\s*(\S{1,6}\s*)?(골라|고르|정해|선택|결정)|(골라서|정해서|선택해서)\s*(끝까지|바로|그냥|해|진행|써)|'
                    r'\b(you (choose|pick|decide)|your (choice|call)|up to you|pick (one|any) yourself)\b', re.I)
CHOSEN = {'ko': '[askcat: 고르는 것은 맡긴다고 했어요. 직접 골라서 바로 끝까지 하세요. 다시 묻지 말고, 무엇을 골랐는지 한 줄로 말하세요. id는 보여 주지 마세요.]',
          'en': "[askcat: they left the choice to you: choose yourself and carry it through now. Don't ask again; say in a line what you chose. Never show ids.]"}


def chooses(asked: str) -> bool:
    return bool(CHOOSE.search(CODE.sub(' ', asked or '')))


# (a short follow-up that says nothing of its own ("다 나열해봐", "더 알려 줘"): of the question before it. "너 할 줄 아는 언어 뭐야?" then
# "다 나열해봐" listed the apps' tools 5/5 (task 57, 2))
BACK = re.compile(r'^\s*(그거|그것|이거|그럼|그러면|좀|다|전부|모두|더|나머지|계속|하나씩|자세히)?\s*(다|전부|모두|더|나머지|계속|하나씩|자세히)\s*\S{0,6}\s*(나열|말해|알려|보여|설명|해)\S{0,4}(\s+\S{1,4})?\s*[.!?~]*\s*$|'
                  r'^\s*(list (them )?all|all of them|tell me more|more|go on|continue|and\?)\s*[.!?]*\s*$', re.I)
BACK_NOTE = {'ko': '[askcat: 이 말은 바로 앞 질문 "{}"에 이어서 하는 말이에요. 그 이야기로 답하세요.]',
             'en': '[askcat: this follows on from the question before it, "{}": answer about that.]'}


def back_note(words: list[str], to: str) -> str:
    """For a short follow-up of nothing of its own: the question before it, said ('' for any other)"""
    if len(words) < 2 or not BACK.search(CODE.sub(' ', words[-1] or '')):
        return ''
    q = ' '.join(str(words[-2] or '').split())[:120].replace('"', "'")
    return BACK_NOTE.get(to, BACK_NOTE['en']).format(q) if q else ''


def fixes(asked: str) -> bool:
    return bool(FIXES.search(CODE.sub(' ', asked or '')))


def adds(asked: str) -> bool:
    return bool(ADDS.search(CODE.sub(' ', asked or '')))


def brief(asked: str) -> bool:
    return bool(BRIEFLY.search(CODE.sub(' ', asked or '')))
