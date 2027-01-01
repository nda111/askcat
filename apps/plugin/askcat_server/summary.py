"""A long chat's older part, summarised rather than dropped, for the server's own models (Ollama's: they read so much at once, `context`).

Before (window.trim), a chat too long for the model lost its oldest exchanges whole. Now, where some would be left out, a summary of them goes
in their place: at the end of the one system message, under a plain heading (LEAD), ahead of the exchanges that are kept. It is written on the
server by the chat's own model (loaded already, with the same context: no other model is loaded for it, and nothing is sent anywhere new), thinking
off. The light model isn't used: it is small (0.8b) and its context isn't the chat's, while what's asked here is to keep facts, names and
numbers right, over many thousands of tokens.

- What's in it: facts, decisions, names, numbers, the person's wishes, open questions. Pictures, sounds, web results and tool results of the
  part it covers are left out, or named in a line. At most an eighth of the context (PART).
- Kept with the chat (askcat_summaries), by how many exchanges it covers (`upto`), the digest of those exchanges as the page sent them (their ids,
  words, files and times), and the id of the last message it covers. It is used only while the chat's first `upto` exchanges are the same:
  a message edited inside them, or another branch (another chat), makes it stale. Made again only when more falls out: the new one is the old
  one with what the newly left-out exchanges add put after it (the old one isn't written again, so nothing in it is lost on the way), its
  sections then merged, one a heading (merged); only when that's past the bound is the whole written again, shorter, once.
- When: after an answer, when the chat is near its limit (the next question would leave something out), in the background, as the light
  model's small jobs are (people's answers first: gate.py's GaveWay), so the next turn has it. If none is there when it's needed, it's made
  then, the page told ('summarising'); if that fails, the oldest exchanges are left out as before (`unread`).
- A temporary chat's are kept in memory only (never in the database), at most a few an account, till the chat ends (/temp/end) or a while
  has gone by; an answer asked with no chat to keep it in (a small job's) is the same.
- Exports leave them out: they're made again when they're needed.
- Outside models (the person's providers) get the whole chat, as before."""
import asyncio
import hashlib
import json
import re
import time

from . import window

PART = 8              # (a summary is at most this part of what the model reads at once)
NEXT = 1500           # (tokens the next question is taken to be, as one is made ahead: no more than an eighth of the room)
SAID = 800            # (tokens for what the summariser is told, besides the summary so far and the part it adds)
LONG = 6000           # (letters of one message read for a summary: a longer one's head and end)
TIMEOUT = 240.0       # (seconds one summary may take)
KEPT = 20             # (summaries kept a chat: the latest, and those older answers read)
TEMP_KEEP = 6 * 3600  # (seconds a temporary chat's are kept unused)
TEMP_MOST = 8         # (a temporary chat's, at most, an account)
TRIES = 40            # (times one made ahead is tried again, after giving way)
LOW = 0.5             # (a summary made anew covers so much that the exchanges after it fill no more than this part of the room they have (what's
                      # left besides the system's words, the files and the summary): the next turns read it as it is, and it's made again only once
                      # they fill that room. Cut where the rest just fit, it was made again after every answer; and 0.6 of the whole room, with
                      # the system's words and a paper in it, was no margin at all: hubcat's s7 made 13 in 32 turns, 5 of them one after another)

SCHEMA = """
create table if not exists askcat_summaries (
  user_id integer not null references users(id) on delete cascade, chat text not null,
  upto integer not null,  -- (how many exchanges it covers, from the chat's first)
  digest text not null,   -- (of those exchanges as the page sent them: another one, and it's stale)
  last text,              -- (the id of the last message it covers)
  text text not null, model text not null, made real not null,
  primary key (user_id, chat, upto));
"""

# (how the summary is put to the model: under this line, at the end of the one system message at the start (task 48). Once it was a system
# message of its own, after that one, under a bracketed sentence ("[Summary of the earlier part of this conversation, written by askcat. …]"):
# some models' chat templates (gemma's among them) don't keep a second system message as the system's, and small models copied that sentence
# into their answers. A plain heading, in the system's own words, reads as nothing to be answered)
LEAD = 'Earlier in this chat (summary):'
LEAD_SAID = ('The messages before those that follow are left out, as the whole chat no longer fits in what you read at once. '
             'This summary of them is what was said before. Never write this heading or this summary out in an answer.')

RULES = """Keep, exactly as they were said: facts, decisions, names, numbers, dates, amounts, versions, places, what was made or agreed, the person's wishes and preferences, and questions or tasks still open. Keep who said what (the person, or the assistant).
Write every name exactly as it was written, in the same letters: never translate a name or write it in other letters.
The person's own details and every decision come first.
What the assistant made for the person (a plan, a schedule, a table, a list, a draft of an email or a letter, code) is kept by what is in it, in short: every item the person may ask about later (each day of a plan and what is in it, each row of a table, a draft's main lines), not only that it was made. Where it was changed later, keep it as it is now.
What the assistant only explained or advised gets one short line per subject at most.
Leave out greetings and small talk. Leave out pictures, sounds, web search results and tool results: name them in one line at most.
Write it in {tongue}, as short bullet points under these headings, written exactly so: {headings}. Leave a heading out when it has nothing."""

# (the headings, in the person's language: told to write "Facts, Decisions, …" in Korean too, gemma4:e4b kept them in English (hubcat's s7:
# "**Facts**" in the summary a Korean chat's page shows))
HEADINGS = {
    'English': ('Facts', 'Decisions', 'What was made', "The person's wishes", 'Open questions'),
    'Korean': ('사실', '결정', '만든 것', '바라는 점', '남은 질문'),
    'Japanese': ('事実', '決まったこと', '作ったもの', '希望', '未解決の質問'),
    'Chinese': ('事实', '决定', '做出的内容', '用户的愿望', '待解决的问题'),
}
_HEADED = re.compile(r"^([ \t]*(?:#{1,6}[ \t]*)?(?:[-*][ \t]+)?(?:\*\*|__)?)(facts|decisions|what was made|the person'?s wishes|open questions)((?:\*\*|__)?[ \t]*[:：]?[ \t]*(?:\*\*|__)?[ \t]*)$", re.I | re.M)


def headings(lang: str) -> str:
    return ', '.join(HEADINGS.get(lang, HEADINGS['English']))


def headed(text: str, lang: str) -> str:
    """The summary with its headings in the person's language, where the model wrote them in English"""
    to = HEADINGS.get(lang)
    if not to or lang == 'English' or not text:
        return text
    by = {k.lower().replace("'", ''): v for k, v in zip((x.replace("'", '') for x in HEADINGS['English']), to)}
    return _HEADED.sub(lambda m: m.group(1) + by.get(m.group(2).lower().replace("'", ''), m.group(2)) + m.group(3), text)


# (the part that falls out, summarised on its own and put after the summary so far: what's in that one is never written again, and so never
# lost on the way, till the whole is too long. Then it's written once, shorter. Tried on gemma4:e4b: written again at every step, a detail
# of the first exchanges was lost now and then after some 30 steps. But each part comes with its own headings: check-1229's long chat had
# "만든 것" and the rest 3-4 times over, its first "Day N" plan beside the weekday table that replaced it ("수요일엔 뭐 하기로 했지?": 0/2).
# So the whole is merged in code after each part (merged))
TOLD = """You keep the running summary of a conversation between a person and an AI assistant. The assistant will no longer see the messages you summarise: it will read your summary in their place, so whatever it needs later must be in it.

""" + RULES + """
When there is a summary so far, it stays as it is, and what you write is put after it: write only what the new part of the conversation adds, nothing the summary so far says already. If the new part changes a point of the summary so far, or answers one of its open questions, say so in a point.
At most {words} words. Write the new points only, nothing before or after them."""

SHORTER = """Below is the running summary of a conversation between a person and an AI assistant, written in parts. The assistant reads it in place of the earlier messages, so whatever it needs later must stay in it. It has grown too long: write it again as one summary, shorter.

""" + RULES + """
Keep every point about the person, every decision, every name, number and date, what the assistant made (each item of it, in short), and every question still open; merge what is said twice; drop open questions answered since; shorten what the assistant explained.
At most {words} words. Write the summary only, nothing before or after it."""


# ---------- a chat's exchanges ----------
def segments(messages: list) -> tuple[list, list[list]]:
    """(the system's words at the start, the exchanges: a question with all that came after it till the next), as window.trim takes them"""
    lead = next((i for i, m in enumerate(messages) if not (isinstance(m, dict) and m.get('role') in ('system', 'developer'))), len(messages))
    rest = messages[lead:]
    if not rest:
        return messages[:lead], []
    cuts = [0, *(i for i, m in enumerate(rest) if i and isinstance(m, dict) and m.get('role') == 'user')]
    return messages[:lead], [rest[a:b] for a, b in zip(cuts, [*cuts[1:], len(rest)])]


def chain(segs: list[list]) -> list[str]:
    """The digest of the first k exchanges, for each k from 0"""
    out, h = [''], ''
    for s in segs:
        h = hashlib.sha256((h + '\n' + '\n'.join(json.dumps(m, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str) for m in s)).encode()).hexdigest()
        out.append(h)
    return out


def note(text: str) -> str:
    """The summary as it's put at the end of the system message"""
    return f'{LEAD}\n{LEAD_SAID}\n\n{unheaded(text).strip()}'


def placed(lead: list, text: str) -> list:
    """The messages at the start (the system's) with the summary at the end of the first: one system message, never a second (nor an
    assistant's turn), so a provider that takes one system text (Anthropic's, OpenAI's Responses) or a chat template that keeps only the first
    as the system's reads it the same. Those after the first (as small jobs might send) are joined to it"""
    texts = [c if isinstance(c := m.get('content'), str) else '\n'.join(p.get('text') or '' for p in c or [] if isinstance(p, dict)) for m in lead if isinstance(m, dict)]
    return [{'role': 'system', 'content': '\n\n'.join([*(t for t in texts if t.strip()), note(text)])}]


# ---------- the lead-in, should a model write it out (task 48) ----------
# (at the start of a line, with its Markdown around it, if any: the old bracketed one and its kin (a bracket at the start of a line that
# says it's a summary of the earlier conversation, as a model writes it, in English or Korean), the old one without its brackets, the new
# heading and its Korean)
_MARK = r'[ \t]*(?:[#>*_]+[ \t]*)*'
_BRACKET = re.compile(_MARK + r'\[([^\]\n]{0,600})\][*_]*[ \t]*')
_SUMMARY = re.compile(r'summary|summarised|summarized|요약', re.I)
_EARLIER = re.compile(r'earlier|before|previous|askcat|conversation|chat|앞부분|앞선|이전|초반|대화|채팅', re.I)
_BARE = re.compile(_MARK + r'summary of the earlier part of this conversation\b[^\n]*', re.I)
_HEADING = re.compile(_MARK + r'(?:earlier in this (?:chat|conversation)|(?:이\s*)?(?:채팅|대화)(?:의)?\s*(?:앞부분|초반|이전\s*부분)|(?:앞선|이전|앞의)\s*(?:채팅|대화)(?:\s*내용)?)'
                      r'\s*(?:\(\s*(?:a\s+)?(?:summary|요약)\s*\)|（\s*요약\s*）)\s*[:：]?[*_]*[ \t]*$', re.I)
_STARTS = ('summary of the earlier part of this conversation', 'earlier in this chat', 'earlier in this conversation', '이 채팅', '이채팅', '이 대화', '이대화',
           '채팅의', '대화의', '채팅 ', '대화 ', '앞선 ', '이전 ', '앞의 ')
_SAID_STARTS = tuple(LEAD_SAID.lower()[:n] for n in (40,))
# (and the time askcat puts above a question (identity.stamp: "[Time: Monday, 2026-12-28, 16:34 (Asia/Seoul, UTC+09:00), day 362 of 365]"),
# should a model copy it into its answer, at the start of any line, not only the answer's first (identity.Unstamped): in English or Korean)
_TIME = re.compile(_MARK + r'\[\\?(?:[Tt]ime|TIME|시간|현재 시각|현재 시간|시각)\s*[:：][^\]\n]{0,300}\][*_]*[ \t]*')


def _lead_of(line: str) -> int:
    """How much of the start of `line` (one line, with no newline) is a lead-in: 0, none"""
    if (m := _BRACKET.match(line)) and _SUMMARY.search(m[1]) and _EARLIER.search(m[1]):
        return m.end()
    if m := _TIME.match(line):
        return m.end()
    if (m := _BARE.match(line)) and 'askcat' in m[0].lower():
        return m.end()
    if _HEADING.match(line):
        return len(line)
    if line.strip().lower().startswith(_SAID_STARTS):  # (the sentence under the heading)
        return len(line)
    return 0


def _could(line: str) -> bool:
    """Whether this start of a line could still become a lead-in, as more comes"""
    t = re.sub(r'^[ \t]*(?:[#>*_]+[ \t]*)*', '', line).lower()
    if not t:
        return len(line) < 40
    if t.startswith('['):
        return len(t) < 600 and (']' not in t or bool(re.fullmatch(r'\[[^\]]*\][*_ \t]*', t)))  # (and the Markdown after it, if any)
    if t.startswith(_STARTS[0][:len(t)]) or t.startswith(_STARTS[0]) or any(k.startswith(t) for k in _SAID_STARTS) or t.startswith(_SAID_STARTS):
        return len(t) < 600
    return len(t) <= 48 and any(k.startswith(t) or t.startswith(k) for k in _STARTS)


def unheaded(text: str) -> str:
    """`text` without the summary's lead-ins, should a model have written one out (an answer, or a summary)"""
    return Unheaded().feed(text, last=True) if isinstance(text, str) and text else text


def unheaded_all(messages: list) -> list:
    """The messages, the assistant's answers in them without those lead-ins (answers kept before this was taken out of them, read again)"""
    return [{**m, 'content': unheaded(m['content'])} if isinstance(m, dict) and m.get('role') == 'assistant' and isinstance(m.get('content'), str) else m for m in messages]


class Unheaded:
    """An answer as it streams, without those lead-ins (and a blank line one leaves behind): the start of a line is held back only while it
    could still be one. What it lets through is never taken back, so it can be told as it comes"""

    def __init__(self):
        self.held, self.at_start, self.after_cut, self.blank_before, self.mid = '', True, False, True, False

    def feed(self, more: str, last: bool = False) -> str:
        self.held += more or ''
        out = []
        while self.held:
            if self.mid:  # (one taken out before its line ended: the spaces after it too)
                self.held = self.held.lstrip(' \t')
                if not self.held:
                    break
                self.mid = False
            i = self.held.find('\n')
            if not self.at_start:  # (a line let through: the rest of it)
                if i < 0:
                    out.append(self.held)
                    self.held = ''
                    break
                out.append(self.held[:i + 1])
                self.held, self.at_start = self.held[i + 1:], True
                continue
            line = self.held if i < 0 else self.held[:i]
            if i < 0 and not last and _could(line):
                break
            if n := _lead_of(line):
                rest = line[n:].lstrip()
                self.held = rest + self.held[len(line):] if rest else self.held[len(line) + 1:]
                self.after_cut, self.mid = not rest, not rest and i < 0
                continue
            if self.after_cut and i >= 0 and not line.strip() and self.blank_before:
                self.held = self.held[i + 1:]
                continue
            self.after_cut, self.at_start = False, False
            self.blank_before = i >= 0 and not line.strip()
        return ''.join(out)


def _tokens(messages) -> int:
    return sum(map(window.tokens, messages))


# ---------- what the summariser reads ----------
def _clip(text: str, most: int) -> str:
    if len(text) <= most:
        return text
    head = int(most * 0.75)
    return f'{text[:head]}\n[… {len(text) - most} letters left out here …]\n{text[-(most - head):]}'


def _said(m: dict, most: int = LONG) -> str:
    """One message as the summariser reads it: its words; pictures and sounds named"""
    c = m.get('content')
    parts = [{'type': 'text', 'text': c}] if isinstance(c, str) else [p for p in c or [] if isinstance(p, dict)]
    words = '\n'.join(p.get('text') or '' for p in parts if p.get('type') == 'text').strip()
    pics = sum(p.get('type') == 'image_url' for p in parts)
    sounds = sum(p.get('type') == 'input_audio' for p in parts)
    words = _clip(words, most)
    if pics:
        words += f"\n[{pics} picture{'s' if pics > 1 else ''} attached here: left out]"
    if sounds:
        words += f"\n[{sounds} sound{'s' if sounds > 1 else ''} attached here: left out]"
    return words.strip()


def transcript(seg: list, most: int = LONG) -> str:
    """An exchange as plain text: the person's words and the assistant's; what tools gave (web results among them) named only"""
    lines, results = [], 0
    for m in seg:
        if not isinstance(m, dict):
            continue
        role = m.get('role')
        if role == 'tool':
            results += 1
            continue
        if role in ('system', 'developer'):
            continue
        said = _said(m, most)
        if role == 'assistant':
            said = unheaded(said)  # (one an answer wrote out isn't summarised into the next summary)
        calls = [((t.get('function') or {}).get('name') or '?') for t in m.get('tool_calls') or [] if isinstance(t, dict)]
        if calls:
            said = (said + '\n' if said else '') + f"[used: {', '.join(dict.fromkeys(calls))}]"
        if said:
            lines.append(f"{'Person' if role == 'user' else 'Assistant'}: {said}")
    if results:
        lines.append(f"[{results} tool result{'s' if results > 1 else ''} (web pages, programs' output and the like) left out]")
    return '\n\n'.join(lines)


def tongue(segs: list[list]) -> str:
    """The language the person writes in, where their letters tell it (tools.tongue: Korean, Japanese, Chinese); else the conversation's own"""
    from .tools import tongue as by_letters
    said = '\n'.join(_said(m, 2000) for s in segs for m in s if isinstance(m, dict) and m.get('role') == 'user')
    t = by_letters(re.sub(r'\[[^\]\n]{0,200}\]', '', said))  # (askcat's own lines, the time, aren't theirs)
    return t if t in ('Korean', 'Japanese', 'Chinese') else 'the language of the conversation'  # (a small model drifts into English from those; the others it keeps)


def _asked(before: str | None, part: str, words: int, lang: str = 'the language of the conversation') -> list[dict]:
    before = merged(unheaded(before)) if before else before  # (the summary so far: never with a lead-in in it, to be written on into the next; one kept before merging: its headings once)
    so_far = f'Summary so far:\n\n{before}\n\n' if before else 'There is no summary yet.\n\n'
    return [{'role': 'system', 'content': TOLD.format(words=words, tongue=lang, headings=headings(lang))},
            {'role': 'user', 'content': f'{so_far}The new part of the conversation:\n\n{part}\n\nWrite what it adds now.'}]


def _shorter(text: str, words: int, lang: str) -> list[dict]:
    return [{'role': 'system', 'content': SHORTER.format(words=words, tongue=lang, headings=headings(lang))},
            {'role': 'user', 'content': f'The summary:\n\n{text}\n\nWrite it again, shorter, now.'}]


# ---------- one section per heading (merged) ----------
# (a heading's line: the heading alone, with its Markdown and a colon, if any, in any of the languages' headings)
_NAMES = {re.sub(r"[\s']+", ' ', n.lower()).strip(): i for hs in HEADINGS.values() for i, n in enumerate(hs)}
_WORD = re.compile(r'\w+')
COVERS = 0.6  # (an older section is dropped when so much of its words are in the newer one of the same heading)
SAME = 0.8    # (an older line is dropped when so much of its words are in one line of the newer section)


def _heading(line: str) -> int | None:
    """Which heading this line is (its place in HEADINGS), or None"""
    t = re.sub(r'^[\s#>*_-]+|[\s*_:：]+$', '', line)
    return _NAMES.get(re.sub(r"[\s']+", ' ', t.lower()).strip()) if 0 < len(t) <= 40 else None


def _words(text: str) -> set:
    return set(_WORD.findall(text.lower()))


def _part(words: set, of: set) -> float:
    return len(words & of) / len(words) if words else 1.0


def merged(text: str) -> str:
    """The summary with each heading once, should the model have written one twice (the summary so far, then the new): a later section is
    the newer. An older one is dropped where the newer covers it (COVERS of its words in it: it was written again); else its lines are kept
    ahead of the newer's, but for those the newer says already (the same line, or SAME of its words in one of the newer's lines). In the
    place of the heading's first; the heading as it was written last. Text before the first heading stays as it is"""
    if not text:
        return text
    head, sections = [], []  # (sections: [heading, its line, its lines])
    for line in text.split('\n'):
        if (h := _heading(line)) is not None:
            sections.append([h, line, []])
        elif sections:
            sections[-1][2].append(line)
        else:
            head.append(line)
    if len({s[0] for s in sections}) == len(sections):
        return text
    key = lambda line: re.sub(r'^[\s*+-]+|\s+$', '', re.sub(r'\*\*|__', '', line)).lower()
    out, done = [], set()
    for h, _, _ in sections:
        if h in done:
            continue
        done.add(h)
        same = [s for s in sections if s[0] == h]
        body = [ln for ln in same[-1][2] if ln.strip()]
        for older in reversed(same[:-1]):
            newer = '\n'.join(body)
            if _part(_words('\n'.join(older[2])), _words(newer)) >= COVERS:
                continue
            keys, lines = {key(ln) for ln in body}, [_words(ln) for ln in body]
            body = [ln for ln in older[2] if ln.strip() and key(ln) not in keys and not any(_part(_words(ln), w) >= SAME for w in lines if w)] + body
        seen, kept = set(), []
        for ln in body:
            if key(ln) not in seen:
                seen.add(key(ln))
                kept.append(ln)
        out.append('\n'.join([same[-1][1], *kept]))
    return '\n'.join([*head, *([''] if head and head[-1].strip() else []), '\n\n'.join(out)]).strip()


def _cleaned(text: str | None, cut: bool) -> str:
    text = unheaded(re.sub(r'<think>.*?</think>', '', text or '', flags=re.S)).strip()  # (nor one the summariser wrote)
    if cut and '\n' in text:  # (it ran out of room: its last line may be half one)
        text = text.rsplit('\n', 1)[0].rstrip()
    return text


def bounded(text: str, cap: int) -> str:
    """No longer than `cap` tokens: whole lines from its end left out"""
    lines = text.split('\n')
    while len(lines) > 1 and window.tokens({'content': '\n'.join(lines)}) > cap:
        lines.pop()
    return '\n'.join(lines).strip()


async def write(ask, before: str | None, segs: list[list], room: int, cap: int) -> str | None:
    """The summary of `before` (the one so far) with these exchanges added: what they add, summarised in as many goes as they need (each
    within `room` tokens), put after it, the sections then merged, one a heading (merged); the whole written again shorter only when it's
    past `cap` tokens. `ask(messages, max_tokens)` ->
    (text, cut) or None. None: it couldn't be made"""
    budget = max(1000, room - cap - SAID)
    lang = tongue(segs)
    texts = [transcript(s) for s in segs]
    texts = [t if window.tokens({'content': t}) <= budget else _clip(t, int(len(t) * budget / max(1, window.tokens({'content': t})) * 0.9)) for t in texts]
    texts = [t for t in texts if t]
    if not texts:
        return before
    while texts:
        part = []
        while texts and (not part or window.tokens({'content': '\n\n---\n\n'.join([*part, texts[0]])}) <= budget):
            part.append(texts.pop(0))
        got = await ask(_asked(before, '\n\n---\n\n'.join(part), max(60, int(cap * 0.25)), lang), cap // 2)
        if not got:
            return None
        more = headed(bounded(_cleaned(*got), cap // 2), lang)
        if not more:
            return None
        whole = merged(f'{before}\n\n{more}' if before else more)  # (one section a heading: the summary so far's and the new part's, merged)
        if window.tokens({'content': whole}) > cap:  # (too long: written again as one, to about half of it, room for what comes next)
            got = await ask(_shorter(whole, max(60, int(cap * 0.3)), lang), cap)
            whole = merged(headed(bounded(_cleaned(*got), cap), lang)) if got else ''
            if not whole:
                return None
        before = whole
    return before


def asker(provider, name: str, thinks: bool):
    """How a model of the server's is asked for a summary: its words whole, thinking off, within TIMEOUT"""
    from .providers.base import ProviderError, collect

    async def ask(messages: list[dict], most: int):
        req = {'model': name, 'messages': messages, 'max_tokens': most, 'temperature': 0.2, **({'reasoning_effort': 'none'} if thinks else {})}
        try:
            got = await asyncio.wait_for(collect(provider.stream(req)), TIMEOUT)
        except (ProviderError, asyncio.TimeoutError):
            return None
        ch = (got.get('choices') or [{}])[0]
        return (ch.get('message') or {}).get('content') or '', ch.get('finish_reason') == 'length'
    return ask


# ---------- kept ----------
_temp: dict[int, list[dict]] = {}          # (a temporary chat's, by account: in memory alone)
_ahead: dict[tuple[int, str], asyncio.Task] = {}  # (one being made after an answer, by account and chat)


def forget(uid: int, temp_only: bool = False):
    """An account's in memory: a temporary chat's, and those under way (an account that's gone). From any thread"""
    _temp.pop(uid, None)
    if temp_only:
        return
    for k in [k for k in list(_ahead) if k[0] == uid]:
        t = _ahead.pop(k, None)
        if t and not t.done():
            t.get_loop().call_soon_threadsafe(t.cancel)


def tidy(db, chats_of):
    """Those of chats that are gone (deleted, or emptied from the trash)"""
    for r in db.q('select distinct user_id from askcat_summaries'):
        try:
            have = chats_of(db, r['user_id'], sure=True)  # (what can't be read: nothing deleted for it)
        except Exception:
            continue
        for c in db.q('select distinct chat from askcat_summaries where user_id = ?', r['user_id']):
            if c['chat'] not in have:
                db.run('delete from askcat_summaries where user_id = ? and chat = ?', r['user_id'], c['chat'])


def read(db, uid: int, chat: str, upto: int) -> dict | None:
    r = db.one('select upto, text, model, made from askcat_summaries where user_id = ? and chat = ? and upto = ?', uid, chat, upto)
    return dict(r) if r else None


def _cut(fixed: float, after, upto: int, top: int, most: int) -> int:
    """Where a summary made now ends (the exchanges before it, covered): the first after `upto` that leaves the rest in LOW of the room
    the exchanges have (`most` less `fixed`: the system's words and the summary), or else the first that leaves it in the room, or else
    `top`. The same on the asking path (Chat.fit) and after an answer (Chat.ahead)"""
    ends = range(upto + 1, top + 1)
    free = max(0.0, most - fixed)
    return next((e for e in ends if after(e) <= LOW * free), None) or next((e for e in ends if fixed + after(e) <= most), top)


class Chat:
    """A chat's summaries, as one answer sees them: `chat` its id (None: kept in memory only, a temporary chat's); `body` its messages as the
    page sent them"""

    def __init__(self, db, uid: int, chat: str | None, body: list, model: str):
        self.db, self.uid, self.chat, self.model = db, uid, chat, model
        _, segs = segments(body)
        self.digests = chain(segs)
        self.lasts = [None, *(next((m.get('id') for m in reversed(s) if isinstance(m, dict) and isinstance(m.get('id'), str)), None) for s in segs)]
        self.made = 0          # (made in this answer)
        self.seen = None       # (what was sent last: (the messages, the room, what the model's server counted them as), for one made ahead)
        self.used = None       # (the one this answer read)
        self.sent = None       # (the messages sent last, as they were sent)

    @property
    def key(self) -> str:
        return self.chat or 'temp'

    def _all(self) -> list[dict]:
        if self.chat:
            return [dict(r) for r in self.db.q('select * from askcat_summaries where user_id = ? and chat = ?', self.uid, self.chat)]
        now = time.time()
        _temp[self.uid] = [e for e in _temp.get(self.uid, []) if now - e['used'] < TEMP_KEEP]
        return _temp[self.uid]

    def best(self, most: int) -> dict | None:
        """The one of the most exchanges, no more than `most`, that's of the chat as it is now"""
        for r in sorted(self._all(), key=lambda r: -r['upto']):
            if 0 < r['upto'] <= most and r['upto'] < len(self.digests) and r['digest'] == self.digests[r['upto']]:
                if not self.chat:
                    r['used'] = time.time()
                return r
        return None

    def keep(self, upto: int, text: str) -> dict:
        e = {'upto': upto, 'digest': self.digests[upto], 'last': self.lasts[upto], 'text': text, 'model': self.model, 'made': time.time()}
        if self.chat:
            with self.db.lock:
                self.db.run('insert or replace into askcat_summaries (user_id, chat, upto, digest, last, text, model, made) values (?, ?, ?, ?, ?, ?, ?, ?)',
                            self.uid, self.chat, upto, e['digest'], e['last'], text, self.model, e['made'])
                self.db.run('delete from askcat_summaries where user_id = ? and chat = ? and upto not in (select upto from askcat_summaries where user_id = ? and chat = ? order by made desc limit ?)',
                            self.uid, self.chat, self.uid, self.chat, KEPT)
        else:
            had = [x for x in _temp.get(self.uid, []) if x['digest'] != e['digest']]
            _temp[self.uid] = [*had, {**e, 'used': e['made']}][-TEMP_MOST:]
        return e

    def _use(self, s: dict, lead: list, segs: list[list]) -> list:
        self.used = s
        return [*placed(lead, s['text']), *(m for seg in segs[s['upto']:] for m in seg)]

    async def fit(self, messages: list, most: int, last: int, measured: int | None, ask, told) -> list | None:
        """The messages with a summary in place of those that don't fit in `most` tokens (made now if there's none for them: `told(True)`
        while it's made); None: none could be had (then they're left out, as before)"""
        lead, segs = segments(messages)
        by = max(1.0, (measured or 0) / max(1, _tokens(messages)))
        tok = lambda ms: _tokens(ms) * by
        top = min(len(segs) - last, len(self.digests) - 1)  # (never the newest question; nor what the page didn't send)
        if top < 1:
            return None
        fixed = tok(lead)
        sizes = [tok(s) for s in segs]
        after = lambda e: sum(sizes[e:])
        have = self.best(top)
        if have and fixed + tok([{'content': note(have['text'])}]) + after(have['upto']) <= most:
            return self._use(have, lead, segs)
        cap = most // PART
        upto = have['upto'] if have else 0
        end = _cut(fixed + cap * by, after, upto, top, most)
        if end <= upto:
            return self._use(have, lead, segs) if have else None
        if self.made >= 2:
            return None
        self.made += 1
        told(True)
        try:
            # (all of it within TIMEOUT: the answer's place in the server's turns is let go if nothing comes of it for 5 minutes)
            text = await asyncio.wait_for(write(ask, have['text'] if have else None, segs[upto:end], int(most / by), cap), TIMEOUT)
        except Exception as e:  # (never the answer's end: left out as before)
            print(f'askcat: a summary could not be made: {type(e).__name__}')
            text = None
        finally:
            told(False)
        return self._use(self.keep(end, text), lead, segs) if text else None

    def ahead(self, answer: str, start, counted: int | None = None) -> None:
        """After an answer: one made now, in the background, if the next question would leave something out that no summary covers.
        `start(upto, before, segs, room, cap)`: a coroutine that makes and keeps it"""
        if not self.seen:
            return
        messages, most, measured = self.seen
        lead, segs = segments(messages)
        top = min(len(segs), len(self.digests) - 1) - 1  # (the newest exchange never: its answer, as the page keeps it, isn't known here)
        if top < 1:
            return
        # (the model's server counted more than askcat does: as it counted, when it said (`counted`: the prompt's tokens, of what was sent last))
        by = max(1.0, (measured or 0) / max(1, _tokens(messages)), (counted or 0) / max(1, _tokens(self.sent or messages)))
        tok = lambda ms: _tokens(ms) * by
        sizes = [tok(s) for s in segs]
        sizes[-1] += tok([{'content': answer}]) + min(NEXT, most // PART)
        fixed, after = tok(lead), lambda e: sum(sizes[e:])
        if fixed + after(0) <= most:
            return
        have = self.best(top)
        if have and fixed + tok([{'content': note(have['text'])}]) + after(have['upto']) <= most:
            return
        cap = most // PART
        upto = have['upto'] if have else 0
        end = _cut(fixed + cap * by, after, upto, top, most)
        if end <= upto:
            return
        key = (self.uid, self.key)
        if (t := _ahead.get(key)) and not t.done():
            t.cancel()
        task = asyncio.get_running_loop().create_task(start(end, have['text'] if have else None, segs[upto:end], int(most / by), cap))
        _ahead[key] = task
        task.add_done_callback(lambda _: _ahead.get(key) is task and _ahead.pop(key, None))
