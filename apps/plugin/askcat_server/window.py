"""What fits in what a model reads at once (its context): a chat too long for it loses its oldest exchanges, whole, never its system's
words nor its newest question; an answer that was cut off, carried on; and text counted as the page counts it."""
import re

ROOM = 8192  # (tokens left for the answer, its reasoning too; no more than a quarter of the whole)


def tokens(m: dict) -> int:
    """About how many tokens a message is, rather too many than too few (no count can be asked for beforehand): letters of the Latin kind
    about four to a token, a digit one (gemma's and others' tokenizers split numbers into digits: a paper's tables and figures, some
    sixth of its tokens), others one and a half; a picture or a sound so many"""
    c = m.get('content')
    parts = [{'type': 'text', 'text': c}] if isinstance(c, str) else [p for p in c or [] if isinstance(p, dict)]
    n = 8.0 + len(str(m.get('tool_calls') or '')) * 0.35
    for p in parts:
        if p.get('type') == 'text':
            t = p.get('text') or ''
            plain, digits = sum(x < '\u0080' for x in t), sum(x in '0123456789' for x in t)
            n += (plain - digits) * 0.3 + digits + (len(t) - plain) * 0.7
        elif p.get('type') == 'input_audio':
            n += min(6000, 200 + len((p.get('input_audio') or {}).get('data') or '') / 1700)  # (16 kHz, 16 bits: 25 a second)
        else:
            n += 800
    return int(n)


def of_tools(tools) -> int:
    """About how many tokens the tools given with a request are (their names, descriptions and parameters: read with the prompt, though
    not among its messages)"""
    import json
    return tokens({'content': json.dumps(tools, ensure_ascii=False)}) if tools else 0


def trim(messages: list, most: int, last: int = 1, measured: int | None = None) -> tuple[list, int]:
    """(the messages that fit in `most` tokens, how many were left out): whole exchanges from the oldest on (a question, with all that came
    after it till the next), but not the `last` ones. `measured`: what all of them were, where the model's server said so"""
    lead = next((i for i, m in enumerate(messages) if m.get('role') not in ('system', 'developer')), len(messages))
    system, rest = messages[:lead], messages[lead:]
    starts = [i for i, m in enumerate(rest) if m.get('role') == 'user' and i] or []
    if rest and rest[0].get('role') == 'user':
        starts = [0, *starts]
    total = sum(map(tokens, messages))
    by = max(1.0, (measured or 0) / max(1, total))
    keep = starts[-last] if len(starts) >= last else 0
    out = 0
    for at in [s for s in starts if 0 < s <= keep]:
        if total * by <= most:
            break
        total -= sum(map(tokens, rest[out:at]))
        out = at
    return system + rest[out:], out


def clip(messages: list, over: float) -> list | None:
    """The longest text of the newest question (a file's, say) cut short by this part of the whole (None: nothing long enough there)"""
    i = next((i for i in range(len(messages) - 1, -1, -1) if messages[i].get('role') == 'user'), None)
    if i is None:
        return None
    c = messages[i].get('content')
    parts = [{'type': 'text', 'text': c}] if isinstance(c, str) else list(c or [])
    j = max((j for j, p in enumerate(parts) if p.get('type') == 'text'), key=lambda j: len(parts[j].get('text') or ''), default=None)
    if j is None or len(parts[j]['text']) < 2000:
        return None
    t = parts[j]['text']
    n = max(1000, int(len(t) * (1 - over)))
    head, tail = t[:int(n * 0.8)], t[-int(n * 0.2):]  # (what's asked may be at its start or its end)
    parts[j] = {**parts[j], 'text': f'{head}\n[… a part in the middle is left out here: it is too long to be read at once …]\n{tail}'}
    return [*messages[:i], {**messages[i], 'content': parts if not isinstance(c, str) else parts[0]['text']}, *messages[i + 1:]]


# ---------- an answer carried on ----------
def last_words(before: str) -> str:
    """The end of it, from a word's beginning: what's written on begins with"""
    t = before[-40:]
    return (t if len(before) <= 40 else t[re.search(r'\s|$', t).end():] or t).lstrip()


def go_on(before: str) -> str:
    """(the last words are asked for again: whether a space comes after them is told by that alone. Left out again: Joined)"""
    return (f'Your answer stopped in the middle of a sentence. Its last words were:\n\n{last_words(before)}\n\nWrite these last words once more, exactly as they are, '
            'and go on from there: the rest of that sentence, then the rest of the answer. Nothing else: not the beginning of the answer again, nothing about having stopped.')


class Joined:
    """The first of what's written on: held till it can be told whether it says the last words over again, or begins with dots; those are
    left out. What's let out goes right after what there was"""
    HOLD = 200

    def __init__(self, before: str):
        self.before, self.held, self.done = before, '', False

    def feed(self, piece: str) -> str:
        if self.done:
            return piece
        self.held += piece
        return self.end() if len(self.held) >= self.HOLD else ''

    def end(self) -> str:
        if self.done:
            return ''
        self.done = True
        t, b = self.held, self.before
        t = re.sub(r'^\s*(?:"\s*)?(?:…|\.{3,})\s*', '', t)
        s = t.lstrip()
        for n in range(min(len(s), len(b), 180), 2, -1):
            if b.endswith(s[:n]):
                return s[n:]
        return t


# ---------- text as the page counts it: JavaScript's, in UTF-16 units (an emoji is two, or more) ----------
def whole(text: str) -> str:
    """Halves of a letter that came one after the other, put together"""
    return text.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass') if any('\ud800' <= c <= '\udfff' for c in text[-64:]) else text


def units(text: str) -> int:
    return len(text) + sum(c > '\uffff' for c in text)


def after(text: str, at: int) -> tuple[int, str]:
    """(where it is, the text from there on): `at` in units, put back to a letter's beginning if it's in the middle of one"""
    raw = text.encode('utf-16-le', 'surrogatepass')
    at = max(0, min(at, len(raw) // 2))
    if 0 < at < len(raw) // 2 and 0xDC <= raw[2 * at + 1] <= 0xDF and 0xD8 <= raw[2 * at - 1] <= 0xDB:
        at -= 1
    return at, raw[2 * at:].decode('utf-16-le', 'surrogatepass')
