"""A file too long for what the server's own model reads at once, read whole in parts (task 57, next-27-paper-steps).

Before, such a file was given in part: its first pages, the passages nearest the question, and read_attachment for the rest. A question
about the later pages, or of the whole file (a quiz of it, every section), was answered from what the model chose to read, or not at all.
Now askcat itself reads the whole file once, part by part, one model call a part, and keeps dense notes of each part (its headings, every
number and table row, captions, definitions, method details and settings). One mechanism for every source of such a file:

- a file attached to the chat (attach.Docs): its notes are given in place of the pages not given in full, within the file's room, beside
  the raw pages nearest the question; read_attachment still reads any page;
- a PDF the model reads through pdfcat's tools (read_page, search, find_passages): askcat reads all of it through pdfcat's read_page, as
  the person, and the notes come with the tool's result; a request of the whole of a PDF the question names on pdfcat's bookshelf is done
  in steps before the answer, the model calling nothing (plugin.py: _pdf_reader, _pdf_named, _pdf_whole).

The notes are kept by the file (its text's digest, or pdfcat's object and when it changed), the model and its context: made once a file.
They are made right after the first answer with the file, in the background, as summaries are (people's answers first); a later
question that finds them missing makes them then, the page told which pages are being read ('reading'). A request of the whole file is
done in steps instead: each part with its own raw text, the request done for that part; then the answer puts the steps together, in the
chat's language. Outside models (the person's providers) read every file whole, as before: none of this is for them."""
import asyncio
import collections
import math
import re
import time

from . import window

PART_TOKENS = 3500   # (tokens of a file's text read in one call, as near as whole pages make it)
NOTES_PART = 0.55    # (the notes of a file, at most this part of the file's room (attach.doc_room's share))
NOTE_MOST = 1200     # (tokens of one part's notes, at most)
NOTE_LEAST = 250     # (... and at least: fewer, larger parts rather than notes thinner than this)
SAID = 1500          # (tokens for what a call is told besides the part's text)
STEP_MOST = 2400     # (tokens a step of a request of the whole file writes, at most, but a quiz's)
PER_QUESTION = 260   # (tokens a step writes for each question of a quiz, its choices, answer and explanation)
TIMEOUT = 300.0      # (seconds one call may take)
KEPT = 40            # (files whose notes an account keeps, the latest made)
TRIES = 40           # (times notes made after an answer are tried again, after giving way)

SCHEMA = """
create table if not exists askcat_doc_notes (
  user_id integer not null references users(id) on delete cascade,
  source text not null,   -- (the file: 'text:<digest of its text>', or 'pdfcat:<file id>:<when it changed>')
  model text not null, ctx integer not null,
  a integer not null, b integer not null,  -- (the pages (or parts) the notes are of)
  text text not null, made real not null,
  primary key (user_id, source, model, ctx, a, b));
"""

NOTES_TOLD = """You make dense reading notes of one part of a long file, for an assistant that will answer questions about the whole file without seeing this part again: whatever it may be asked must be in your notes.
Keep, exactly as written in the file:
- every section and subsection heading, with its number;
- every number with what it measures: results, errors, accuracies, sizes, depths, counts, costs (such as FLOPs), dates;
- every table: its number and caption, then each row with all its values;
- every figure: its number, its caption and what it shows;
- definitions, equations (as plain text) and the names of things (methods, models, datasets, people and works cited by name);
- method details and settings: hyper-parameters (learning rate, batch size, weight decay, momentum, iterations, schedules), augmentation, training and testing procedures.
Write short lines, no prose, in the file's own language. Begin each line with the page it is from, as [p.N]. No introduction, no summary at the end. At most {words} words."""

STEP_TOLD = """You are doing one step of a request about a whole file that is too long to be read at once. It is read in parts, each in a step of its own, and the steps are put together afterwards.
This step has part {i} of {n}: {span} of {total} of {title}.
Do what the request asks, for this part only, from its text: {what}
Write in {tongue}. Start at once with the content: no introduction, no closing words, and never speak of parts or steps. Keep the file's own numbers and names exactly."""

COUNT = re.compile(r'(\d{1,3})\s*(?:개의?\s*)?(?:문제|문항|개|questions?|items?|problems?|mcqs?)|(?:문제|문항)\s*(\d{1,3})\s*개', re.I)
QUIZ = re.compile(r'퀴즈|시험|문제|문항|\bquiz|\bquestions?\b|\bexam\b|\bmcqs?\b', re.I)


def room_of(ctx: int) -> int:
    """The tokens a file's text has in a context of `ctx` on a turn like most (attach.doc_room's share, the answer's room left out)"""
    from .attach import DOC_PART
    return int((ctx - min(window.ROOM, ctx // 4)) * DOC_PART)


def _size(page: str) -> int:
    return window.tokens({'content': page}) + 10


def spans(pages: list[str], ctx: int) -> list[tuple[int, int]]:
    """The parts a file is read in: (first, last) of its pages, from 1, each within one call of a context of `ctx`, as many as its notes
    can be kept within the file's room"""
    if not pages:
        return []
    sizes = [_size(p) for p in pages]
    whole = sum(sizes)
    budget = room_of(ctx) * NOTES_PART
    call = max(1000, ctx - min(window.ROOM, ctx // 4) - SAID - NOTE_MOST)  # (a part's text, at most)
    n = max(1, math.ceil(whole / PART_TOKENS))
    if budget / n < NOTE_LEAST:
        n = max(1, math.ceil(whole / call), int(budget // NOTE_LEAST))
    target = whole / n
    out, a, used = [], 1, 0
    for k, s in enumerate(sizes, 1):
        if used and (used + s > target * 1.15 or used + s > call):
            out.append((a, k - 1))
            a, used = k, 0
        used += s
    out.append((a, len(pages)))
    return out


def note_cap(n: int, ctx: int) -> int:
    """Tokens one part's notes may take, of `n` parts"""
    return int(max(NOTE_LEAST * 0.6, min(NOTE_MOST, room_of(ctx) * NOTES_PART / max(1, n))))


def span_words(unit: str, a: int, b: int) -> str:
    return f'{unit} {a}' if a == b else f'{unit}s {a} to {b}'


def asked_count(words: str) -> int | None:
    """How many questions a quiz asked for has ("객관식 퀴즈 30문제", "15 questions"); None: no number said, or no quiz"""
    if not QUIZ.search(words or ''):
        return None
    for m in COUNT.finditer(words or ''):
        n = int(m.group(1) or m.group(2))
        if 1 <= n <= 200:
            return n
    return None


def shares(total: int, weights: list[int]) -> list[int]:
    """`total` split by `weights`, whole numbers that add up to it (the largest remainders first), each at least 1 where it can be"""
    w = sum(weights) or 1
    raw = [total * x / w for x in weights]
    out = [int(x) for x in raw]
    for i in sorted(range(len(raw)), key=lambda i: -(raw[i] - out[i]))[:total - sum(out)]:
        out[i] += 1
    for i in range(len(out)):  # (a part with none, where another has more than one: one of its)
        if out[i] == 0 and total >= len(out):
            j = max(range(len(out)), key=lambda j: out[j])
            if out[j] > 1:
                out[j] -= 1
                out[i] += 1
    return out


def _cleaned(text: str) -> str:
    return re.sub(r'<think>.*?</think>', '', text or '', flags=re.S).strip()


def bounded(text: str, cap: int) -> str:
    """No longer than `cap` tokens: whole lines from its end left out"""
    lines = text.split('\n')
    while len(lines) > 1 and window.tokens({'content': '\n'.join(lines)}) > cap:
        lines.pop()
    return '\n'.join(lines).strip()


# ---------- kept ----------
_mem: 'collections.OrderedDict[tuple, dict]' = collections.OrderedDict()  # ((account, source, model, ctx): {(a, b): text}): those of temporary chats, and the latest read
MEM_KEPT = 32
ahead: dict[tuple, asyncio.Task] = {}   # ((account, source): notes being made after an answer)


def forget(uid: int):
    for k in [k for k in list(_mem) if k[0] == uid]:
        _mem.pop(k, None)
    for k in [k for k in list(ahead) if k[0] == uid]:
        t = ahead.pop(k, None)
        if t and not t.done():
            t.get_loop().call_soon_threadsafe(t.cancel)


class Reader:
    """One file's parts and notes, for one model and context. `doc`: attach.Doc (its pages, title, unit and marks); `source`: what the
    notes are kept by; `db` None: kept in memory only (a temporary chat's)"""

    def __init__(self, db, uid: int, doc, source: str, model: str, ctx: int):
        self.db, self.uid, self.doc, self.source, self.model, self.ctx = db, uid, doc, source, model, ctx
        self.spans = spans(doc.pages, ctx)
        self.cap = note_cap(len(self.spans), ctx)

    @property
    def _key(self) -> tuple:
        return (self.uid, self.source, self.model, self.ctx)

    def notes(self) -> dict[tuple[int, int], str]:
        """The notes there are, by part"""
        have = dict(_mem.get(self._key) or {})
        if self.db is not None and len(have) < len(self.spans):
            with_db = {(r['a'], r['b']): r['text'] for r in self.db.q('select a, b, text from askcat_doc_notes where user_id = ? and source = ? and model = ? and ctx = ?',
                                                                         self.uid, self.source, self.model, self.ctx)}
            have = {**with_db, **have}
            if have:
                _mem[self._key] = dict(have)
        if self._key in _mem:
            _mem.move_to_end(self._key)
        return {s: have[s] for s in self.spans if s in have}

    def missing(self) -> list[tuple[int, int]]:
        have = self.notes()
        return [s for s in self.spans if s not in have]

    def keep(self, s: tuple[int, int], text: str):
        _mem.setdefault(self._key, {})[s] = text
        _mem.move_to_end(self._key)
        while len(_mem) > MEM_KEPT:
            _mem.popitem(last=False)
        if self.db is not None:
            with self.db.lock:
                self.db.run('insert or replace into askcat_doc_notes (user_id, source, model, ctx, a, b, text, made) values (?, ?, ?, ?, ?, ?, ?, ?)',
                            self.uid, self.source, self.model, self.ctx, s[0], s[1], text, time.time())
                self.db.run('delete from askcat_doc_notes where user_id = ? and source not in (select source from askcat_doc_notes where user_id = ? '
                            'group by source order by max(made) desc limit ?)', self.uid, self.uid, KEPT)

    def text(self, s: tuple[int, int]) -> str:
        """A part's raw text, every page marked"""
        a, b = s
        return '\n'.join(f'{self.doc.mark(k)}\n{self.doc.pages[k - 1].strip()}' for k in range(a, b + 1))

    def _part(self, s) -> str:
        return f'{span_words(self.doc.unit.capitalize(), *s)} of {len(self.doc.pages)}'

    async def note(self, ask, s: tuple[int, int]) -> str | None:
        """One part's notes, made now and kept. `ask(messages, max_tokens)` -> (text, cut) or None"""
        i = self.spans.index(s) + 1
        words = max(80, int(self.cap * 0.55))
        got = await asyncio.wait_for(ask([{'role': 'system', 'content': NOTES_TOLD.format(words=words)},
                                          {'role': 'user', 'content': f'Part {i} of {len(self.spans)} of {self.doc.short}: {self._part(s)}.\n\n{self.text(s)}\n\nWrite the notes of this part now.'}],
                                         self.cap + 200), TIMEOUT)
        if not got:
            return None
        text, cut = got
        text = _cleaned(text)
        if cut and '\n' in text:  # (it ran out of room: its last line may be half one)
            text = text.rsplit('\n', 1)[0].rstrip()
        text = bounded(text, self.cap)
        if not text:
            return None
        self.keep(s, text)
        return text

    async def make(self, ask, progress=lambda *a: None) -> bool:
        """Every part's notes that's missing, made now, one call a part; `progress(a, b, of, unit)` told of each, then `progress(None)`.
        Whether all are there"""
        try:
            for s in self.missing():
                progress(s[0], s[1], len(self.doc.pages), self.doc.unit)
                if not await self.note(ask, s):
                    return False
            return True
        finally:
            progress(None)

    async def steps(self, ask, request: str, tongue: str, progress=lambda *a: None, count: int | None = None) -> list[tuple[tuple[int, int], str]]:
        """A request of the whole file, done for each part with its raw text, in the file's order: [((a, b), what that step made)]. `count`:
        the questions a quiz has, shared out among the parts by their length"""
        n = len(self.spans)
        each = shares(count, [sum(_size(self.doc.pages[k - 1]) for k in range(a, b + 1)) for a, b in self.spans]) if count else [0] * n
        out = []
        try:
            for i, (s, k) in enumerate(zip(self.spans, each), 1):
                if count and not k:
                    continue
                progress(s[0], s[1], len(self.doc.pages), self.doc.unit)
                what = (f'write exactly {k} of its {count} questions, about the content of this part only, numbered 1 to {k}, each in the form the request asks for (its choices, its answer, its explanation)'
                        if count else 'everything the request asks that this part holds (for a request of every section, each section in it, in order, under its heading as the file has it)')
                told = STEP_TOLD.format(i=i, n=n, span=span_words(self.doc.unit, *s), total=len(self.doc.pages), title=self.doc.short, what=what, tongue=tongue)
                most = k * PER_QUESTION + 300 if count else STEP_MOST
                got = await asyncio.wait_for(ask([{'role': 'system', 'content': told},
                                                  {'role': 'user', 'content': f'The request: {request}\n\nThe text of this part:\n{self.text(s)}\n\nDo this step now.'}], most), TIMEOUT)
                text = _cleaned(got[0]) if got else ''
                if text:
                    out.append((s, text))
        finally:
            progress(None)
        return out


def notes_block(r: Reader, after: int, room: int) -> tuple[str, int]:
    """The notes of the parts past page `after`, within `room` tokens (each cut to its share where they don't fit): (the text, its tokens)"""
    have = r.notes()
    got = [(s, t) for s, t in have.items() if s[1] > after]
    if not got:
        return '', 0
    total = sum(window.tokens({'content': t}) + 12 for _, t in got)
    if total > room:
        got = [(s, bounded(t, max(60, int(room / len(got)) - 12))) for s, t in got]
    unit = r.doc.unit.capitalize()
    text = '\n'.join(f'(notes of {span_words(unit, *s).lower()})\n{t}' for s, t in got)
    return text, window.tokens({'content': text})


def together(r: Reader, made: list[tuple[tuple[int, int], str]], tongue: str, count: int | None) -> str:
    """Said with the newest question once a request of the whole file was done in steps: what each made, and how to put them together"""
    if not made:
        return ''
    unit = r.doc.unit
    how = (f' It must have exactly {count} questions, numbered 1 to {count} in order, each with its choices, its answer and its explanation.' if count else '')
    body = '\n\n'.join(f'--- {span_words(unit, *s)} ---\n{t}' for s, t in made)
    return (f'[From askcat, not from the person; never quote it or speak of it. askcat read the whole of {r.doc.short}, all {len(r.doc.pages)} {unit}s, in '
            f'{len(made)} steps for this question; what each step made is below, in the file\'s order. Write your answer from them: put them together '
            f'into one answer to the question, in {tongue}.{how} Keep every item the steps made, with nothing left out and nothing cut short, merging '
            f'only what two steps both said. Never say it was done in steps or parts, and don\'t read the file again for it.]\n\n{body}')


CUT_SAID = '[… askcat cut this step short here, to fit what the model reads at once …]'


def shorter(told: str, most: int) -> str:
    """What the steps made (together), within `most` tokens: each step's text cut short by the same part, its first lines kept, said where
    (a long file at a small context: its steps may make more than the model reads beside the question; cut, never the answer stopped)"""
    if window.tokens({'content': told}) <= most:
        return told
    head, *steps = re.split(r'\n\n(?=--- )', told)
    if not steps:  # (no steps in it: its start)
        keep = max(0, int(len(told) * most / max(1, window.tokens({'content': told}))) - len(CUT_SAID) - 2)
        return told[:keep].rstrip() + '\n' + CUT_SAID
    left = most - window.tokens({'content': head}) - len(steps) * (window.tokens({'content': CUT_SAID}) + 4)
    body = sum(window.tokens({'content': x}) for x in steps)
    share = max(0.0, left / max(1, body))
    out = []
    for x in steps:
        line, _, rest = x.partition('\n')  # (its line "--- pages a to b ---" kept whole)
        n = int(len(rest) * share)
        cut = rest[:n]
        if n < len(rest):
            cut = (cut[:cut.rfind('\n')] if '\n' in cut[n // 2:] else cut).rstrip() + '\n' + CUT_SAID
        out.append(f'{line}\n{cut}')
    return '\n\n'.join([head, *out])


def notes_note(r: Reader, shown: str, room: int) -> str:
    """With a pdfcat read: the notes of the whole file, once a turn"""
    text, _ = notes_block(r, 0, room)
    if not text:
        return ''
    return (f'[From askcat, not from the person; never quote it. {r.doc.short} has {len(r.doc.pages)} pages, more than you can read at once; askcat read it '
            f'whole, in parts, and these are its notes of every part: headings, numbers, tables, captions and settings, each line marked with its page. '
            f'Answer from the pages read{shown} and these notes; read a page again only for its exact words.]\n{text}')
