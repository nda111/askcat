"""What a person attached to a message: files of the server's storage (askcat's space, or picked from My files: corecat's drive window),
named in the message as `{type: 'askcat_file', node}` parts. Read here, as askcat may read them, as the model is asked: a picture as one
(image_url, a data: address; Anthropic's adapter makes it its own), a PDF as its text (pypdfium2, corecat's own), a text file as text.
What can't be read (locked with the vault, too big, another kind) is said in words, not sent."""
import base64
import collections
import hashlib
import re
import threading
import time
from dataclasses import dataclass, field

MAX_PICTURE = 8 * 1024 * 1024
MAX_TEXT = 200_000  # (characters of a file's text put in a message)
MAX_FILE = 30 * 1024 * 1024
PICTURES = ('image/png', 'image/jpeg', 'image/webp', 'image/gif')
SOUNDS = {'audio/mpeg': 'mp3', 'audio/mp3': 'mp3', 'audio/wav': 'wav', 'audio/x-wav': 'wav', 'audio/wave': 'wav', 'audio/ogg': 'ogg', 'audio/webm': 'webm',
          'audio/mp4': 'm4a', 'audio/x-m4a': 'm4a', 'audio/aac': 'aac', 'audio/flac': 'flac'}
MAX_SOUND = 20 * 1024 * 1024
TEXTISH = ('application/json', 'application/xml', 'application/javascript', 'application/x-yaml', 'application/toml', 'application/x-sh',
           'application/sql', 'application/x-python', 'application/csv')


def _bytes(store, o) -> bytes:
    return b''.join(store.read(o))  # (o: the object's row, as a dict)


def _tidy(text: str) -> str:
    """A PDF page's text as pdfium gives it, without what costs a model tokens and says nothing: its line ends (\r\n) as \n, a word broken
    at a line's end (pdfium marks the break with U+FFFE) put together again"""
    return re.sub(r'\ufffe\r?\n?', '', text.replace('\r\n', '\n').replace('\r', '\n'))


def _pdf_pages(data: bytes, most: int = MAX_TEXT) -> list[str]:
    """The text of each page (till `most` letters in all)"""
    return _pdf_read(data, most)[0]


def _pdf_read(data: bytes, most: int) -> tuple[list[str], int, dict]:
    """(the text of each page till `most` letters in all, how many pages it has, its metadata)"""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    try:
        out, size = [], 0
        for i in range(len(doc)):
            out.append(_tidy(doc[i].get_textpage().get_text_range()))
            size += len(out[-1])
            if size > most:
                break
        try:
            meta = doc.get_metadata_dict()
        except Exception:
            meta = {}
        return out, len(doc), meta
    finally:
        doc.close()


def _pdf_join(pages: list[str]) -> str:
    return '\n\n'.join(pages)


def _pdf_text(data: bytes) -> str:
    return _pdf_join(_pdf_pages(data))


# ---------- a document's text, read once (task 55, 25): every page, up to MAX_DOC letters; kept a while by its bytes' digest ----------
# (Before, a PDF was read only till MAX_TEXT letters: the GPT-3 paper's last 14 of 75 pages were never there, nor said to be, and the
# model was told it had 61. Now all of it, its true number of pages, and plainly said where a file is longer than askcat reads)
MAX_DOC = 5_000_000  # (letters of a document's text read at most, all its pages)
READ_KEPT = 8        # (documents whose text is kept, the latest used)


@dataclass
class Read:
    pages: list[str]    # (a PDF's pages; a text file's parts)
    total: int          # (how many it has: more than `pages` where it's longer than MAX_DOC)
    title: str          # (what it's called: its own title, else its first heading, else the file's name)


_read: 'collections.OrderedDict[tuple, Read]' = collections.OrderedDict()
_read_lock = threading.Lock()
_titles: 'collections.OrderedDict[str, tuple]' = collections.OrderedDict()  # (a file's node: (its account, its title), as last read, for the chat's name (light.py))


def read_doc(data: bytes, name: str, pdf: bool, owner: int | None = None) -> Read:
    """A document's text, all of it (up to MAX_DOC letters), its true number of pages or parts, and its title. Kept by its digest:
    read again (the same file in the next question, or attached again) it isn't read anew; the account's own (`owner`), gone with it
    (forget). ValueError (and pdfium's): it can't be read"""
    key = (owner, hashlib.sha256(data).hexdigest() + ('p' if pdf else 't'))
    with _read_lock:
        if key in _read:
            _read.move_to_end(key)
            return _read[key]
    if pdf:
        pages, total, meta = _pdf_read(data, MAX_DOC)
        title = _meta_title(meta.get('Title') or '', name) or _first_heading(pages[0] if pages else '') or name
    else:
        text = data.decode('utf-8')
        pages = _text_parts(text[:MAX_DOC])
        total = len(pages) + (-(-(len(text) - MAX_DOC) // 4000) if len(text) > MAX_DOC else 0)
        title = _text_title(text) or name
    got = Read(pages, max(total, len(pages)), title)
    with _read_lock:
        _read[key] = got
        while len(_read) > READ_KEPT:
            _read.popitem(last=False)
    return got


def title_of(node: str) -> str | None:
    """The title of a file attached in a chat, as it was last read (None: not read since the server started)"""
    with _read_lock:
        return (_titles.get(node) or (None, None))[1]


def forget(uid: int):
    """An account that's gone: the text of its files, and their titles"""
    with _read_lock:
        for k in [k for k in _read if k[0] == uid]:
            _read.pop(k, None)
        for k in [k for k, v in _titles.items() if v[0] == uid]:
            _titles.pop(k, None)


def _keep_title(node: str, title: str, owner: int | None = None):
    with _read_lock:
        _titles[node] = (owner, title)
        _titles.move_to_end(node)
        while len(_titles) > 400:
            _titles.popitem(last=False)


_NOT_TITLE = re.compile(r'^(untitled|microsoft word|document\d*|title|slide \d+|\d+)$|\.(docx?|pdf|tex|dvi|pptx?|odt|rtf|txt)$|^(arxiv|doi)\b|^https?:', re.I)
_RUNNING = re.compile(r'\b(preprint|conference|proceedings|journal|workshop|arxiv|copyright|licen[cs]e|permission|vol\.|volume|pp\.|issn|isbn|doi|http|www\.|published|accepted|submitted|under review|draft|page \d+)\b|@|©', re.I)
_SMALL = set('a an the of and or for to in on at by with from as is are be via vs into over under without about its their our your we you it this that'.split())


def _meta_title(t: str, name: str) -> str:
    """A PDF's own title, where it's one: not empty, not the name of the file it was made from"""
    t = re.sub(r'\s+', ' ', t or '').strip()
    stem = re.sub(r'\.\w+$', '', name).lower()
    if not t or len(t) < 4 or len(t) > 200 or _NOT_TITLE.search(t) or t.lower() == stem or not re.search(r'[^\W\d_]{3}', t):
        return ''
    return t


def _first_heading(page: str) -> str:
    """The first line of a page that reads as a title: a few words, no full stop at its end, most of them capitalised (Latin letters) or
    in another script, not a line of the journal's or the licence's"""
    for line in [x.strip() for x in page.split('\n') if x.strip()][:12]:
        words = line.split()
        if not (2 <= len(words) <= 20 and 6 <= len(line) <= 160) or line.endswith(('.', ',', ';', ':')) or _RUNNING.search(line) or sum(c.isdigit() for c in line) > len(line) / 4:
            continue
        latin = [w for w in words if re.match(r'[A-Za-z]', w)]
        if len(latin) >= len(words) / 2:
            big = [w for w in latin if w.lower() not in _SMALL]
            if big and sum(w[0].isupper() for w in big) >= 0.7 * len(big):
                return line
        elif re.search(r'[^\W\d_A-Za-z]', line):
            return line
    return ''


def _text_title(text: str) -> str:
    """A text file's title: its first Markdown heading, near its start"""
    m = re.search(r'^#{1,2}\s+(.{3,120})$', text[:4000], re.M)
    return m.group(1).strip().strip('#').strip() if m else ''


def _text_parts(text: str, size: int = 4000) -> list[str]:
    """A text file in parts of about `size` letters, at line ends where it can (as a PDF has pages, to be read a part at a time)"""
    out, at = [], 0
    while at < len(text):
        end = len(text) if len(text) - at <= size else (text.rfind('\n', at + size // 2, at + size) + 1 or at + size)
        out.append(text[at:end])
        at = end
    return out or ['']


def _uid(who) -> int | None:
    try:
        return who.uid
    except (AttributeError, KeyError, TypeError):
        return None


def place_of(store, who, n: dict) -> str:
    """Where an attached file is in the person's files, as dbcat names it, and its id there: ' (in dbcat: "My files/Papers/a.pdf", id …)', for
    the model to name it to the apps exactly, not by its name alone (s6: a name sent as the id, and a 404). '' for one not the account's own"""
    try:
        if n.get('account') != _uid(who):
            return ''
        chain = [dict(x) for x in reversed(store.path(store.node(n['id'])))]
        space = n.get('space') or ''
        names = ['My files' if space == 'files' else f'{space[5:]}’s files' if space.startswith('apps/') else space]
        names += ['(name locked)' if x.get('name_locked') else str(x['name']) for x in chain[1:]]
        return f' (in dbcat: "{"/".join(names)}", id {n["id"]})'
    except Exception:
        return ''


def part_of(store, who, node: str, docs: 'Docs | None' = None) -> dict:
    """One attached file as a part of a Chat Completions message. `docs`: a PDF's or a text file's text goes there, once a chat, and the part
    says where it was attached (Docs: given at the start of the chat, never summarised away)"""
    from corecat.storage.store import StoreError
    try:
        n = dict(store.need(who, node, 'read'))
        o = dict(store.object_of(who, node))
    except StoreError as e:
        return {'type': 'text', 'text': f'[An attached file could not be read: {e.detail if hasattr(e, "detail") else e}]'}
    name, type, size = n['name'], (o.get('type') or n.get('type') or '').split(';')[0], o['size']
    place = place_of(store, who, n)
    if o.get('locked') or n.get('name_locked'):
        return {'type': 'text', 'text': '[An attached file is locked with the vault: askcat can\'t read it]'}
    if size > MAX_FILE:
        return {'type': 'text', 'text': f'[Attached file "{name}"{place} is too big to read here]'}
    data = _bytes(store, o)
    if type in PICTURES and size <= MAX_PICTURE:
        return {'type': 'image_url', 'image_url': {'url': f'data:{type};base64,{base64.b64encode(data).decode()}'}}
    if type in SOUNDS and size <= MAX_SOUND:
        return {'type': 'input_audio', 'input_audio': {'data': base64.b64encode(data).decode(), 'format': SOUNDS[type]}}
    if type == 'application/pdf' or name.lower().endswith('.pdf'):
        try:
            got = read_doc(data, name, True, _uid(who))
        except Exception:
            return {'type': 'text', 'text': f'[Attached PDF "{name}" could not be read]'}
        _keep_title(node, got.title, _uid(who))
        if docs is not None:
            return {'type': 'text', 'text': docs.add(name, got.pages, True, got.total, got.title, place)}
        return {'type': 'text', 'text': f'Attached file "{name}"{place} (its text):\n```\n{_pdf_join(got.pages)[:MAX_TEXT]}\n```'}
    if type.startswith('text/') or type in TEXTISH or not type:
        try:
            got = read_doc(data, name, False, _uid(who))
        except UnicodeDecodeError:
            return {'type': 'text', 'text': f'[Attached file "{name}"{place} isn\'t text askcat can read]'}
        _keep_title(node, got.title, _uid(who))
        if docs is not None:
            return {'type': 'text', 'text': docs.add(name, got.pages, False, got.total, got.title, place)}
        return {'type': 'text', 'text': f'Attached file "{name}"{place}:\n```\n{"".join(got.pages)[:MAX_TEXT]}\n```'}
    return {'type': 'text', 'text': f'[Attached file "{name}"{place} ({type}) isn\'t a kind askcat can send to a model]'}


def resolve(store, who, messages: list, docs: 'Docs | None' = None) -> list:
    """The messages with their attached files read in (`docs`: the text of documents put there, as part_of says)"""
    out = []
    newest = max((i for i, m in enumerate(messages) if isinstance(m, dict) and m.get('role') == 'user'), default=-1)
    asked = 0  # (the person's messages so far: each file's `at`)
    for i, m in enumerate(messages):
        c = m.get('content') if isinstance(m, dict) else None
        if isinstance(m, dict) and m.get('role') == 'user':
            asked += 1
            if docs is not None and i == newest:
                docs.newest_at = asked - 1
        if isinstance(c, list) and any(isinstance(p, dict) and p.get('type') == 'askcat_file' for p in c):
            if docs is not None:
                docs.adding_fresh = i == newest
                docs.adding_at = asked - 1
                docs.files_at.add(asked - 1)
                docs.adding_bare = not any(isinstance(p, dict) and p.get('type') == 'text' and str(p.get('text') or '').strip() for p in c)
            parts = [part_of(store, who, str(p.get('node', '')), docs) if isinstance(p, dict) and p.get('type') == 'askcat_file' else p for p in c]
            m = {**m, 'content': parts}
        out.append(m)
    return out


# ---------- the documents of a chat: given once, at its start ----------
# (Before, a file's text went with each message it was attached to, every turn, and was counted every turn: a 10-page paper (some 18k
# tokens of gemma4:e4b's) left little of a 32k context, so the second question had the chat summarised, the paper with it (a summary
# keeps a message's first and last 6000 letters); attached again, it was there twice, and the newest question was cut in its middle.
# Now each file's text is given once, ahead of the oldest message the model reads, whatever is summarised or left out after; where it is
# attached a line says so. One too long for what's left of the context is given in part, its first pages, with a line that says which
# pages aren't, and the model may read them (read_attachment), a few at a time)
DOC_KEEP = 4000      # (tokens kept for the chat besides the files and its newest question, as files are cut to fit, at least (doc_room))
DOC_PART = 0.4       # (the files' text, at most this part of what's read at once (the answer's room left out). The same each turn, whatever the newest
                     # question, the tools given with it or the system's words: the pages given stay the same, and the model's server reads them from
                     # its cache. Before, a 15k-token paper took all that was left but a sixth: given 5 to 8 pages of 12, a turn this many, the next
                     # that many, it was read anew each turn, and the chat had room for one long answer, summarised again after nearly each (hubcat's s7))
DOC_LATER = 0.15     # (... and this part, for a question that isn't about the files, once askcat's notes of every page are there (Docs.part): the
                     # pages not given are there as the notes. Before, a long PDF took 23k tokens of a 36k prompt every turn, and a question about
                     # a file askcat made, or about bibcat, was answered from the PDF)
CHAT_PART = 0.3      # (... and the chat before the newest question keeps at least this part of it, the files cut shorter for it)


def doc_room(base: int, free: int, earlier: int, whole: bool = False, part: float = DOC_PART) -> int:
    """Tokens for the files' text: `base` what's read at once less the answer's room, `free` what's left of it beside the system's words,
    the tools and the newest exchange, `earlier` the chat before that. `whole`: the question asks for something of the whole file (a quiz of
    it): as much of it as there is room for, the chat kept to DOC_KEEP, for this question only. `part`: Docs.part's"""
    if whole:
        return max(0, free - min(earlier, DOC_KEEP))
    return max(0, min(int(base * part), free - min(earlier, max(DOC_KEEP, int(base * CHAT_PART)))))
READ_MOST = 12_000   # (letters read_attachment gives at once)
FIND_MOST = 5        # (passages read_attachment finds by words)
PASSAGE = 900        # (letters of a passage, as the passages nearest a question are found)
NEAR_MOST = 8        # (passages nearest a question kept, at most)
HEAD = ("Files attached in this chat. The text of each is given here once; the person's messages below say where each was attached. "
        "Answer questions about these files from this text. For anything else (other files, the person's apps, their library, files askcat made) use your tools as usual. "
        "Call each file by its title, never \"File 1\" or \"file 2\"; say pages in words (\"on page 12\"); never copy the marks such as [p.12] into your answer.")


@dataclass
class Doc:
    n: int              # (its number in the chat: the first attached 1, then 2, ...; for read_attachment only, never said to the person)
    name: str
    pages: list[str]    # (a PDF's pages; a text file's parts: those read, all of them but past MAX_DOC)
    pdf: bool
    key: str            # (the digest of its text: attached again, or the same text in another file, it's one)
    total: int = 0      # (how many pages it has, those not read too)
    title: str = ''     # (what it's called: read_doc's)
    fresh: bool = False  # (first attached in the newest question: its notes (parts.py) are made after this answer, not before it)
    at: int = 0         # (the person's message it was first attached in: 0 for the first)
    bare: bool = False  # (... a message with no words of its own, the file alone)
    again: bool = False  # (attached again in the newest question)
    made: bool = False  # (a file askcat made in this chat (make_file): read with read_attachment only, never given at the chat's start)

    def __post_init__(self):
        self.total = max(self.total or 0, len(self.pages))
        self.title = (self.title or '').strip() or self.name

    @property
    def unit(self) -> str:
        return 'page' if self.pdf else 'part'

    @property
    def short(self) -> str:
        return f'"{self.title}"'

    @property
    def label(self) -> str:
        """As it's named to the model: '"Its title" (file.pdf, 75 pages)'"""
        many = f'{self.total} {self.unit}{"s" if self.total != 1 else ""}'
        return f'"{self.name}" ({many})' if self.title == self.name else f'"{self.title}" ({self.name}, {many})'

    def mark(self, k: int) -> str:
        return f'[p.{k}]' if self.pdf else f'[part {k}]'

    def unread(self) -> str:
        """Said where the file is longer than askcat reads: which pages aren't there at all"""
        a, b = len(self.pages) + 1, self.total
        if a > b:
            return ''
        span = f'{self.unit.capitalize()} {a}' if a == b else f'{self.unit.capitalize()}s {a} to {b}'
        return (f'[{span} of {self.short} could not be read: the file is longer than askcat reads ({MAX_DOC:,} letters). '
                'If the question needs them, say so plainly, and that the person can attach those pages by themselves.]')

    def section(self, upto: int | None = None) -> str:
        """Its text as given at the chat's start: every page marked, the first `upto` of them (None: all)"""
        k = len(self.pages) if upto is None else upto
        many = len(self.pages) > 1
        body = '\n'.join((f'{self.mark(i + 1)}\n' if many else '') + p.strip() for i, p in enumerate(self.pages[:k]))
        end = f'\n{self.unread()}' if upto is None and self.unread() else ''
        return f'{self.label}:\n{body}{end}'


@dataclass
class Docs:
    all: list[Doc] = field(default_factory=list)
    can_read: bool = False                      # (read_attachment given: what isn't shown can be read)
    cut: list[dict] = field(default_factory=list)  # (as last placed: {name, shown, of} of each given in part)
    near: list[tuple] = field(default_factory=list)  # ((file, page, passage) nearest the newest question by meaning, nearest first: given with a file in part)
    asked_whole: bool = False                   # (the newest question asks whether they were read to the end: read_note)
    passages_said: list[str] = field(default_factory=list)  # (as last placed: those of `near` said with the newest question)
    whole: bool = False                         # (the newest question asks for something of the whole file (a quiz of it, every section): reminder)
    readers: dict = field(default_factory=dict)  # (file: its parts.Reader, a file too long to be given whole: its notes given in place of the pages not given)
    told: str = ''                              # (a request of the whole file, done in steps (parts.together): said with the newest question)
    adding_fresh: bool = False                  # (resolve's: the files being added are attached in the newest question)
    adding_at: int = 0                          # (resolve's: ... in the person's message this many after their first)
    adding_bare: bool = False                   # (resolve's: ... in one with no words of its own)
    newest_at: int = 0                          # (resolve's: the newest question's place among the person's messages)
    files_at: set = field(default_factory=set)  # (resolve's: the person's messages with a file attached, by place)
    again_at: set = field(default_factory=set)  # (... those with one of these files attached again)
    about: bool = True                          # (the newest question is about the attached files (about_files): else no reminder, and fewer pages (part))
    made: list = field(default_factory=list)    # (the files askcat made in this chat (make_file): {n, name, node, format}, read with read_attachment only)
    made_load: object = None                    # (node -> Read | None: a made file's text, read when it's asked for)
    _made_docs: dict = field(default_factory=dict)

    def add(self, name: str, pages: list[str], pdf: bool, total: int | None = None, title: str | None = None, place: str = '') -> str:
        """The line said where it was attached"""
        key = hashlib.sha256('\x00'.join(pages).encode()).hexdigest()
        d = next((d for d in self.all if d.key == key), None)
        if d:
            d.again = d.again or self.adding_fresh
            self.again_at.add(self.adding_at)
            return (f'[The person attached {d.short} ("{name}") here again{place}, the same file as before: what they ask in this message is about it, '
                    'so answer it from that file, in full, even if you answered something like it before. Its text is given once, at the start of this chat, '
                    'under "Files attached in this chat".]')
        d = Doc(len(self.all) + 1, name, pages, pdf, key, total or 0, title or '', self.adding_fresh, self.adding_at, self.adding_bare)
        self.all.append(d)
        return f'[The person attached {d.label} here{place}. Its text is given once, at the start of this chat, under "Files attached in this chat".]'

    def part(self) -> float:
        """The files' part of what's read at once, for this question (doc_room's `part`): DOC_PART, the same each turn; DOC_LATER for a question
        that isn't about them (about_files), once askcat's notes of every page of a file are there (parts.Reader), which stand for the pages
        not given. Never for a request of the whole file, nor one asking whether it was read to the end"""
        if self.about or self.whole or self.told or self.asked_whole or not self.readers:
            return DOC_PART
        try:
            noted = any(r.notes() and not r.missing() for r in self.readers.values())
        except Exception:
            noted = False
        return DOC_LATER if noted else DOC_PART

    def add_made(self, name: str, node: str, fmt: str = ''):
        """A file askcat made in this chat, to be read with read_attachment (numbered after the attached ones: call after resolve)"""
        if any(m['node'] == node for m in self.made):
            return
        self.made.append({'n': len(self.all) + len(self.made) + 1, 'name': name, 'node': node, 'format': fmt or (name.rsplit('.', 1)[-1].lower() if '.' in name else '')})

    def _made_doc(self, m: dict) -> 'Doc | None':
        if m['n'] in self._made_docs:
            return self._made_docs[m['n']]
        got = None
        try:
            r = self.made_load(m['node']) if callable(self.made_load) else None
            if r is not None:
                got = Doc(m['n'], m['name'], r.pages, m['format'] == 'pdf' or m['name'].lower().endswith('.pdf'), hashlib.sha256('\x00'.join(r.pages).encode()).hexdigest(),
                          r.total, m['name'], made=True)
        except Exception as e:
            print(f'askcat: a file askcat made could not be read ({type(e).__name__})')
        self._made_docs[m['n']] = got
        return got

    def tokens(self) -> int:
        from .window import tokens
        return tokens({'content': self.block(None)}) if self.all else 0

    def block(self, room: int | None) -> str:
        """The files' text, within `room` tokens as askcat counts them (None: all of each). A file that doesn't fit, its first pages, and a
        line that says which aren't given and how they can be read. Sets `cut`"""
        from .window import tokens
        self.cut, self.passages_said = [], []
        if not self.all:
            return ''
        whole = [d.section() for d in self.all]
        if room is None or tokens({'content': HEAD + '\n\n'.join(whole)}) <= room:
            return HEAD + '\n\n' + '\n\n'.join(whole)
        sizes = [tokens({'content': w}) for w in whole]
        left = max(0, room - tokens({'content': HEAD}) - 120 * len(self.all))
        out = []
        for d, w, size in zip(self.all, whole, sizes):
            share = left * size / max(1, sum(sizes))  # (each as much as its part of the whole)
            if size <= share:
                out.append(w)
                continue
            k, used = 0, 60
            while k < len(d.pages) and used + tokens({'content': d.pages[k]}) + 10 <= share:
                used += tokens({'content': d.pages[k]}) + 10
                k += 1
            k = max(k, 1 if share >= 200 else 0)  # (its first page at least, where there's any room)
            notes = ''
            if (r := self.readers.get(d.n)) and r.notes():  # (askcat read it whole in parts: the notes of the pages not given, and as many pages as leave room for them)
                from . import parts
                sizes_ = [tokens({'content': p}) + 10 for p in d.pages]
                for k_ in range(k, -1, -1):
                    notes, nt = parts.notes_block(r, k_, int(share * 0.7))
                    if 60 + sum(sizes_[:k_]) + nt + 120 <= share or k_ == 0:
                        k = k_
                        break
                if k == 0 and share >= 200:
                    k = 1
                    notes, _ = parts.notes_block(r, 1, int(share * 0.7))
            a, b = k + 1, len(d.pages)
            shown = d.section(k)
            if a <= b and notes:
                span = f'{d.unit.capitalize()} {a}' if a == b else f'{d.unit.capitalize()}s {a} to {b}'
                how = (f'For the exact words of a page, or what the notes don\'t have, call read_attachment with "file": {d.n} and the {d.unit}s you need, or with words to find in it.'
                       if self.can_read else '')
                shown += (f'\n[{span} of {d.short} are not given here in full, as the file is longer than you can read at once; askcat read the whole file in parts, '
                          f'and below are its notes of them: headings, numbers, table rows, captions, definitions and settings, each line marked with its {d.unit}. {how}]\n{notes}')
            elif a <= b:
                span = f'{d.unit.capitalize()} {a}' if a == b else f'{d.unit.capitalize()}s {a} to {b}'
                how = (f'To read them, call read_attachment with "file": {d.n} and the {d.unit}s you need (such as "{a}-{min(b, a + 2)}"), or with words to find in it.'
                       if self.can_read else 'You cannot read them here: if the question needs them, say so, and that the person can attach those pages by themselves.')
                shown += f'\n[{span} of {d.short} are not given here: the file is longer than you can read at once. {how}]'
            if d.unread():
                shown += f'\n{d.unread()}'
            # (of those, the passages nearest the newest question by meaning, as many as a sixth of its share holds: said with the question
            # (reminder), not here, so what's here is the same from one question to the next)
            near, used = [], 0
            for n_, k_, t in self.near:
                if n_ == d.n and k_ > k and used + tokens({'content': t}) + 10 <= share / 6:
                    near.append(f'{d.mark(k_)} (a passage)\n{t}')
                    used += tokens({'content': t}) + 10
            if near:
                self.passages_said.append(f'Passages of the {d.unit}s of {d.short} not given above, nearest this question:\n' + '\n'.join(near))
            out.append(shown)
            self.cut.append({'file': d.n, 'name': d.name, 'title': d.title, 'shown': k, 'of': d.total, 'read': self.can_read, **({'notes': True} if notes and a <= b else {})})
        return HEAD + '\n\n' + '\n\n'.join(out)

    def shown_guess(self, room: int) -> dict:
        """{file: the pages of it likely given at the start}, for a context of `room` tokens (as _fitting will make it: about what's left
        besides the chat): the passages past those are the ones worth finding first"""
        from .window import ROOM
        self.block(int((room - min(ROOM, room // 4)) * DOC_PART))
        got = {c['file']: c['shown'] for c in self.cut}
        self.cut = []
        return {d.n: got.get(d.n, len(d.pages)) for d in self.all}

    def place(self, messages: list, room: int | None) -> list:
        """The messages with the files' text ahead of the first of the person's after the system's (where it stays as the chat goes on, till
        that one is summarised or left out: then ahead of the next, as a model reads it)"""
        if not self.all:
            return messages
        text = self.block(room)
        i = next((i for i, m in enumerate(messages) if isinstance(m, dict) and m.get('role') not in ('system', 'developer')), len(messages))
        if i < len(messages) and messages[i].get('role') == 'user':
            c = messages[i].get('content')
            content = f'{text}\n\n{c}' if isinstance(c, str) else [{'type': 'text', 'text': text}, *(c or [])]
            return [*messages[:i], {**messages[i], 'content': content}, *messages[i + 1:]]
        return [*messages[:i], {'role': 'user', 'content': text}, *messages[i:]]

    def passages(self) -> list[tuple]:
        """(file, page, passage) of every file: its pages in parts of about PASSAGE letters, at paragraph or line ends where they can be"""
        return [(d.n, k, t) for d in self.all for k, t in _passages_of(d)]

    def reminder(self) -> str:
        """Said with the newest question while a file is given in part (a small model heeds a line there, not one at the chat's start)"""
        if not self.cut:
            return ''
        if self.told:  # (a request of the whole file, done in steps: what they made, to be put together)
            return self.told
        parts = '; '.join(f'{d.short}: {d.unit}s 1 to {c["shown"]} of {c["of"]}' + (', the rest as askcat\'s notes' if c.get('notes') else '') for c in self.cut for d in self.all if d.n == c['file'])
        how = ('If the answer may be in what is not given (an appendix, a table, the settings of an experiment), call read_attachment for those pages before you answer, '
               'and say which page the answer is on.' if self.can_read else 'If the answer may be in what is not given, say so.')
        if any(c.get('notes') for c in self.cut):
            how = ('Answer from the pages and askcat\'s notes of the rest, and say which page the answer is on. Only where the exact words of a page, or a detail '
                   'the notes don\'t have, are needed, call read_attachment for those pages first.' if self.can_read else 'Answer from the pages and the notes.')
        if self.whole and self.can_read:  # (s7: "I can't make multiple-choice quizzes", "only pages 1-6 are given": asked of the whole paper, 3/3)
            how = ('This question asks for something of the whole file: first read the pages not given with read_attachment, a few at a time, then do all of '
                   'what was asked, yourself, in your answer. Never say that you cannot do it, nor ask the person for the pages.')
        passages = ''.join(f'\n{p}' for p in self.passages_said)
        return f'[From askcat, not from the person: the files of this chat are given in part above ({parts}). {how}]{passages}'

    def read_note(self) -> str:
        """Said with a question that asks whether the files were read to the end, or cut (task 57, s1 5: with nothing to go by, gemma4:e4b
        said a 15-page paper given whole was "not read to the end", and of a 75-page one "only pages 1-41", after answering from p.46 and
        p.63): what askcat gave of each, as it is. Call after `block`"""
        if not self.all:
            return ''
        cut = {c['file']: c['shown'] for c in self.cut}
        said = []
        for d in self.all:
            n, k = d.total, cut.get(d.n, len(d.pages))
            unit = f'{d.unit}s'
            if k >= len(d.pages):
                said.append(f'{d.short} ({n} {unit if n != 1 else d.unit}): given above whole'
                            + (f', but {d.unread()[1:-1]}' if d.unread() else ': it was read to the end and nothing of it is cut'))
            else:
                said.append(f'{d.short}: {unit} 1 to {k} of {n} are given above at once' + (', and askcat\'s notes of all the others, as askcat read the whole file in parts' if any(c.get('notes') for c in self.cut if c['file'] == d.n) else '') + (
                    f'; the others, {k + 1} to {len(d.pages)}, are not cut: you read them with read_attachment whenever a question needs them '
                    '(earlier answers in this chat that cite those pages read them), so the whole file can be read' if self.can_read else
                    f'; {unit} {k + 1} to {len(d.pages)} can\'t be read here') + (f'; {d.unread()[1:-1]}' if d.unread() else ''))
        return ('[From askcat, not from the person; never quote it. What askcat gave you of the files in this chat, for their question about whether '
                'you read them to the end: ' + '; '.join(said) + '. Answer from this, plainly, and name no tools or apps.]')

    # ---------- read_attachment ----------
    def _which(self, said) -> 'Doc | dict | None':
        """The file asked for: by its number, its title or its file's name (an attached one first, then one askcat made: its {n, name, …})"""
        try:
            n = int(str(said if said not in (None, '') else (1 if self.all else self.made[0]['n'] if self.made else 1)).strip().split()[-1].strip('#'))
            return next((d for d in self.all if d.n == n), None) or next((m for m in self.made if m['n'] == n), None)
        except ValueError:
            x = str(said).strip().strip('"\'“”').lower()
            if not x:
                return None
            stem = lambda name: re.sub(r'\.\w{1,4}$', '', name.lower())
            return (next((m for m in self.made if x == m['name'].lower() or x == stem(m['name'])), None)
                    or next((d for d in self.all if x in d.title.lower() or x in d.name.lower() or d.title.lower() in x), None)
                    or next((m for m in self.made if x in m['name'].lower() or stem(m['name']) in x), None))

    def listed(self) -> str:
        """The chat's files, as the model is told them: the attached, then those askcat made"""
        return '; '.join([*(f'{x.n}. {x.label}' for x in self.all), *(f'{m["n"]}. "{m["name"]}" (made by askcat in this chat)' for m in self.made)])

    def read(self, a: dict) -> str:
        """What read_attachment gives: pages of a file, or the passages that have the words asked for"""
        d = self._which(a.get('file'))
        if isinstance(d, dict):
            d = self._made_doc(d) or f'"{d["name"]}", the file askcat made, can\'t be read now: it may have been deleted or moved. Say so plainly.'
            if isinstance(d, str):
                return d
        if not d:
            return 'There is no such file in this chat. Its files: ' + self.listed() + '.'
        find = str(a.get('find') or '').strip()
        if find and not a.get('pages'):
            return self._find(d, find)
        if a.get('pages') and not _numbers(str(a['pages']), d.total) and re.search(r'[^\W\d_]{3}', str(a['pages'])):  # ("appendix H": words, not pages)
            return self._find(d, f"{a['pages']} {find}".strip())
        want = _numbers(str(a.get('pages') or ''), d.total) or [1]
        out, given = [], []
        for k in [k for k in want if k <= len(d.pages)]:
            t = f'{d.mark(k)}\n{d.pages[k - 1].strip()}'
            if out and sum(map(len, out)) + len(t) > READ_MOST:
                break
            out.append(t[:READ_MOST])
            given.append(k)
        rest = [k for k in want if k not in given and k <= len(d.pages)]
        gone = [k for k in want if k > len(d.pages)]
        head = f'{d.short} ({d.name}), {d.unit}s {_span(given)} of {d.total}:\n' if given else f'{d.short} ({d.name}), {d.total} {d.unit}s:\n'
        return (head + '\n'.join(out)
                + (f'\n[Not given, as it is too much at once: {d.unit}s {_span(rest)}. Ask for them next.]' if rest else '')
                + (f'\n[{d.unit.capitalize()}s {_span(gone)} could not be read: the file is longer than askcat reads ({MAX_DOC:,} letters). Say so plainly.]' if gone else ''))

    def _find(self, d: Doc, find: str) -> str:
        """The passages with most of the words asked for, on the pages with most of them; a table, a figure or an appendix asked for by
        its label ("Table H.1", "부록 H"): the page it's on, whole (its rows are apart from its caption, and from the words of its header)"""
        words = {w for w in re.findall(r'\w+', find.lower()) if len(w) > 1}
        labels = list(dict.fromkeys(_label(m.group(1) or m.group(3), m.group(2) or m.group(4)) for m in LABEL.finditer(find)))
        if labels:
            on = [(k, page) for k, page in enumerate(d.pages, 1) if any(_has_label(page, x) for x in labels)]
            on.sort(key=lambda x: (not any(_has_label(x[1], y, True) for y in labels), x[0]))  # (its caption first, then where it's named)
            out = []
            for k, page in on[:3]:
                t = f'{d.mark(k)}\n{page.strip()}'
                if out and sum(map(len, out)) + len(t) > READ_MOST:
                    break
                out.append(t[:READ_MOST])
            if out:
                return f'{d.short} ({d.name}): the pages where {", ".join(labels)} is:\n' + '\n'.join(out)
        found, of_page = [], {}
        for k, page in enumerate(d.pages, 1):
            of_page[k] = len(words & set(re.findall(r'\w+', page.lower())))
            for part in re.split(r'\n\s*\n', page) if '\n\n' in page else [page[i:i + 900] for i in range(0, len(page), 800)]:
                have = {w for w in re.findall(r'\w+', part.lower())}
                hit = len(words & have)
                if hit:
                    found.append((hit + 0.5 * of_page[k], k, part.strip()))
        found.sort(key=lambda x: (-x[0], x[1]))
        if not found:
            return f'Nothing in {d.short} has those words. Try other words, as they would be written in the file (its language), or read its {d.unit}s.'
        return (f'{d.short} ({d.name}): the passages with most of those words:\n'
                + '\n'.join(f'{d.mark(k)}\n{t[:1500]}' for _, k, t in found[:FIND_MOST]))

    def tool(self):
        from .tools import Tool
        files = '; '.join([*(f'{d.n}: {d.label}' for d in self.all), *(f'{m["n"]}: "{m["name"]}" (made by askcat in this chat)' for m in self.made)])
        which = ('a file attached in this chat that is not given in full at its start, or a file askcat made in this chat (make_file)' if self.all and self.made
                 else 'a file askcat made in this chat (make_file): its text is not given to you otherwise' if self.made else 'a file attached in this chat that is not given in full at its start')
        return Tool('read_attachment', f'Read pages of {which} (the files: {files}), or find passages in it by their words.',
                    {'file': {'type': 'integer', 'description': f'Which file: its number in the list above ({self.all[0].n if self.all else self.made[0]["n"] if self.made else 1} for the first)'},
                     'pages': {'type': 'string', 'description': 'The pages (or parts) to read, such as "9-11" or "4, 12"'},
                     'find': {'type': 'string', 'description': 'Instead of pages: words to find in the file, as they would be written in it (its language)'}},
                    lambda v, a, once: _now(self.read(a)), 'read', lambda v, a: self.read(a), optional=('pages', 'find'))

    def follow(self):
        """For tools.rounds' `follow` (task 55, 26): an answer that ends by saying it has to read the file first, with read_attachment given
        and not called: told once to read it now (gemma4:e4b wrote "I need to read the appendix." and stopped). None: no tool to read with"""
        if not self.can_read:
            return None
        told = []

        def note(text: str, called: list[tuple[str, str]]) -> str | None:
            if told or not READ_INTENT.search((text or '')[-400:]):
                return None
            read = [r for n, r in called if n == 'read_attachment']
            if read and any(', pages ' in r[:300] or 'the pages where' in r[:300] for r in read[-1:]):  # (pages read last: it's not for want of reading)
                return None
            told.append(1)
            rest = '; '.join(f'{d.short}: {d.unit}s {c["shown"] + 1} to {c["of"]}' for c in self.cut for d in self.all if d.n == c['file'] and c['shown'] < c['of'])
            return ('(From askcat, not from the person. This note is not part of the chat: never quote it or speak of it.) '
                    + ('You said you have to read more of the file, but what you found by its words was not enough. ' if read else 'You said you have to read more of the file, but nothing was read yet. ')
                    + 'Call read_attachment now with the pages themselves' + (f' (not given at the start: {rest}; an appendix is among the last pages)' if rest else '')
                    + ', then answer the question in full, in the language the person wrote in.')
        return note


# (a label a part of a paper is called by: "Table H.1", "Figure 3", "Appendix H", "표 2", "부록 B")
LABEL = re.compile(r'\b(table|tab\.|figure|fig\.|appendix|section|sec\.|algorithm|equation|eq\.)\s*([A-Z]?\.?\d+(?:\.\d+)*|[A-Z])\b|(표|그림|부록|절)\s*([A-Z]?\.?\d+(?:\.\d+)*|[A-Z])(?![A-Za-z0-9]|\.\d)', re.I)
_LABEL_WORD = {'tab.': 'table', 'fig.': 'figure', 'sec.': 'section', 'eq.': 'equation', '표': 'table', '그림': 'figure', '부록': 'appendix', '절': 'section'}


def _label(kind: str, x: str) -> str:
    kind = kind.lower()
    return f'{_LABEL_WORD.get(kind, kind).capitalize()} {x}'


def _has_label(page: str, label: str, caption: bool = False) -> bool:
    """Whether a page has a label: as a caption ("Table H.1:"), or at all; an appendix by its heading ("H Results on …") too"""
    kind, x = label.split(' ', 1)
    flat = re.sub(r'\s+', ' ', page)
    if kind == 'Appendix' and re.fullmatch(r'[A-Z]', x):
        if re.search(rf'(?m)^{x} [A-Z][a-z][^\n]*[^\d\s.]\s*$', page) or re.search(rf'\b{x}\.\d+:', page):  # (its heading, not a line of the contents: no page number at its end)
            return True
        return not caption and bool(re.search(rf'\bAppendix {x}\b', flat))
    m = re.search(rf'\b{re.escape(kind[:3])}\w*\.? ?{re.escape(x)}(?![\d.]\d)(:)?', flat, re.I)
    return bool(m) and (not caption or bool(m.group(1)))


def _passages_of(d: Doc) -> list[tuple[int, str]]:
    out = []
    for k, page in enumerate(d.pages, 1):
        for part in _text_parts(page.strip(), PASSAGE):
            if len(part.strip()) > 40:
                out.append((k, part.strip()))
    return out


# (what an answer says, near its end, when it means to read the file next and stops instead)
READ_INTENT = re.compile(r"\b(I|we) (still |first )?(need|have|will need|would need|must|'ll need|should) to (first )?(read|check|look at|look through|consult|review|see|open|go through)\b|\blet me (first )?(read|check|look at|look through|open)\b|\bI(['’]ll| will) (now )?(read|check|look at|look through)\b"
                         r"|읽어(야|볼게|보겠|봐야)|확인해(야|볼게|보겠|봐야)|살펴(봐야|볼게|보겠)|찾아(봐야|볼게|보겠)|읽은 (뒤|후)에", re.I)


# (a question whether the attached files were read whole, or cut: Docs.read_note)
READ_WHOLE = re.compile(r'끝까지|다 ?읽|전부 ?읽|모두 ?읽|빠짐없이|잘린|잘렸|잘려|빠진 (부분|쪽|페이지)|안 읽은|못 읽은|'
                        r'\bread (it |them |the (whole|entire) \w+ )?(all|whole|to the end|in full|completely)\b|\b(whole|entire|full) (file|paper|pdf|document)\b|'
                        r'\bcut off\b|\btruncated\b|\bmissing pages\b|\bevery page\b', re.I)


def asks_read_whole(words: str) -> bool:
    return bool(READ_WHOLE.search(words or ''))


# ---------- whether the newest question is about the attached files (next-40-context): the reminder, and how many pages ----------
# (Before, while a file was given in part, every question had "answer from the pages… say which page" with it: "read the file you just made
# and find the problem" was answered about the PDF, a bibcat question pulled back to it. Now only a question that is about them.)
# A page, a figure, a table, an appendix; the attached file pointed at: about them, whatever else it names
POINTS = re.compile(r'\bpages?\b|\bpp?\.\s*\d|\bfig(?:ure|ures|s)?\b|\btables?\b|\bappendi(?:x|ces)\b|\bsections?\s+\d|\bchapters?\b|\bequations?\b|\babstract\b|\bcaptions?\b|\bfootnotes?\b'
                    r'|\battach(?:ed|ment|ments)\b|\buploaded\b'
                    r'|\d+\s*(?:쪽|페이지)|(?:첫|마지막|몇|다음|어느|해당)\s*(?:쪽|페이지)|(?<![가-힣])(?:이|그|앞|뒤)\s+(?:쪽|페이지)|페이지|그림|도표|(?<![가-힣])표(?![가-힣])|표\s*\d|부록|수식|초록|본문|각주|캡션'
                    r'|첨부|올린 ?(?:파일|문서|논문|pdf)', re.I)
# ... a paper, a PDF, "this paper": about them unless the question names an app, the library, or a file askcat made
LOOSE = re.compile(r'\bpdfs?\b|\bpapers?\b|\bdocuments?\b|\barticles?\b|\b(?:this|that|above) (?:file|report)\b|논문|문서|(?<![a-z])pdf|(?<![가-힣])(?:이|위|그) ?(?:파일|글|자료|보고서)', re.I)
ELSEWHERE = re.compile(r'\blibrary\b|\bbookshelf\b|\bmy files\b|\bdrive\b|\bweb\b|\binternet\b|\bonline\b|라이브러리|서재|책장|내 파일|드라이브|웹에서|인터넷', re.I)
# ... a file askcat made: never about the attached ones, but where it names one of them
MADE_REF = re.compile(r'\b(?:you|askcat)\s+(?:just\s+|have\s+|had\s+)?(?:made|wrote|written|created|saved|generated|exported)\b|\b(?:made|new|saved|generated|created) (?:file|md|markdown|pdf|csv|txt)\b'
                      r'|(?:만든|만들어 ?준|만들었던|작성한|작성해 ?준|저장한|저장해 ?준|생성한|써 ?준|내보낸)\s*(?:파일|문서|md|마크다운|pdf|csv|txt|것|거|글)', re.I)


def about_files(docs: 'Docs', words: str, apps=(), before=None) -> bool:
    """Whether the newest question is plausibly about the files attached in the chat (the same words, the same answer): the first question
    after a file was attached (in it, or the next after one with the file alone), attached again; one that names a file by its title or
    name; one that says a page, a figure, a table, or points at the attached file; or that says "paper", "PDF" while it names no app, no
    library and no file askcat made. `before`: the person's earlier questions, oldest first: one that follows a question about them is
    about them too ("And omega35?"), unless it names an app, the library, the web or a file askcat made, or attaches something else"""
    if not docs.all:
        return False
    if before is None:
        return _about_at(docs, words, docs.newest_at, apps) is True
    said, was = [*before, words], False
    for i, w in enumerate(said):
        got = _about_at(docs, w, i, apps, i == len(said) - 1)
        was = got if isinstance(got, bool) else was  # (None: it says nothing either way, and carries on the question before it)
    return was


def _about_at(docs: 'Docs', words: str, i: int, apps=(), newest: bool = True):
    """The person's question number `i` (0 the first): True, about the files; False, about something else (an app, the library, the web, a
    file askcat made, another attachment), or before any file was attached; None, neither: it follows the question before it"""
    here = [d for d in docs.all if d.at <= i]
    if not here:
        return False
    w = ' '.join((words or '').split())
    low = w.lower()
    for d in here:
        if d.at == i or (newest and (d.fresh or d.again)) or i in docs.again_at or (d.bare and i == d.at + 1):
            return True
        names = {d.title.lower(), d.name.lower(), re.sub(r'\.\w{1,4}$', '', d.name.lower())}
        title = re.findall(r'\w+', d.title.lower())
        if any(len(x) >= 4 and x in low for x in names) or any(' '.join(title[k:k + 3]) in ' '.join(re.findall(r'\w+', low)) for k in range(len(title) - 2)):
            return True
    if (newest and docs.whole) or asks_read_whole(w):
        return True
    if MADE_REF.search(w) or any(len(x := re.sub(r'\.\w{1,4}$', '', m['name'].lower())) >= 4 and x in low for m in docs.made):
        return False
    if i in docs.files_at and not any(d.at == i for d in docs.all) and i not in docs.again_at:  # (something else attached with it: a picture, say)
        return False
    if POINTS.search(w) or LABEL.search(w):
        return True
    named = ELSEWHERE.search(w) or any(re.search(rf'(?<![a-z]){re.escape(a.lower())}(?![a-z])', low) for a in apps if a)
    if named:
        return False
    return True if LOOSE.search(w) else None


def first_of(*follows):
    """tools.rounds' `follow` of several (apppicks.follow_up's, Docs.follow's): the first that has a note says it. None: none of them"""
    fs = [f for f in follows if f]
    if not fs:
        return None
    return lambda text, called: next((x for f in fs if (x := f(text, called))), None)


# ---------- something of the whole file asked for (hubcat's s7: a quiz of the paper, refused or sent back when only its first pages were given) ----------
WHOLE = re.compile(r'퀴즈|시험 ?문제|문제를? ?\d+ ?(개|문제)|\d+ ?문제|모든 (섹션|장|절|페이지|쪽|부분)|(섹션|장|절)(마다|별로)|전체|전부|빠짐없이|처음부터 끝까지|통째로|'
                   r'\bquiz|\bexam questions\b|\b(whole|entire|full)\b|\bevery (section|chapter|page|part)\b|\ball (of )?(the |its )?(sections|chapters|pages|parts)\b|\bfrom start to finish\b', re.I)
OF_FILE = re.compile(r'논문|파일|문서|pdf|책|자료|보고서|\b(paper|file|document|book|report|article)s?\b', re.I)


def asks_whole(words: str) -> bool:
    """The newest question asks for something made of the whole of an attached file (a quiz of it, a summary of every section)"""
    w = words or ''
    return bool(WHOLE.search(w) and (OF_FILE.search(w) or re.search(r'퀴즈|\bquiz', w, re.I)))


# ---------- a quiz checked (task 55, 29): said with the question that asks for it, in the person's language ----------
GRADING = re.compile(r'채점|맞았|틀렸|맞혔|맞게 (답|풀)|정답(인지|이야|이에요|일까|확인)|\bgrade\b|\bgrading\b|check my answers?|\bmark my\b|did I get (it|them|this) right|am I right', re.I)


def grading(words: str) -> str:
    """The note for a question that asks to check answers against the attached files ('' for any other)"""
    if not GRADING.search(words or ''):
        return ''
    if re.search('[가-힣]', words):
        return ('[askcat의 안내이며, 사람이 쓴 말이 아닙니다. 인용하지 마세요: 답을 하나씩 첨부한 파일의 본문과 맞춰 보고, 답마다 맞았는지 틀렸는지를 먼저 말한 뒤 '
                '틀린 곳이 정확히 무엇인지, 파일에는 무엇이라고 되어 있는지 짚어 주세요. 한국어로 답하세요.]')
    return ('[From askcat, not from the person; never quote it: check each answer against the text of the attached files, give the verdict for each first '
            '(right or wrong), then name the exact mistake and what the file says instead.]')


# ---------- the passages nearest a question, found by meaning (task 55, 25): embedded once, in the background ----------
NEAR_BATCH = 64      # (passages embedded at once, in the background: the model's turn held a short while each time)
NEAR_KEPT = 8        # (files whose passages' vectors are kept, the latest used)


class Near:
    """The vectors of each file's passages, by (embedding model, the file's digest): made in the background, the pages past those given
    at the start first, and kept as they come, so a question that comes before they're all made uses those there are, and the next
    question all of them. Before, they were made within apppicks.WAIT, or dropped altogether"""

    def __init__(self):
        self.kept: collections.OrderedDict = collections.OrderedDict()  # ((model, key) -> {'v': {i: vector}, 'task': asyncio.Task | None})

    def _start(self, model: str, d: Doc, after: int, embed):
        import asyncio
        key = (model, d.key)
        got = self.kept.get(key)
        if got is None:
            got = self.kept[key] = {'v': {}, 'task': None}
            while len(self.kept) > NEAR_KEPT:
                old = next((k for k, x in self.kept.items() if k != key and not (x['task'] and not x['task'].done())), None)
                if old is None:
                    break
                self.kept.pop(old)
        self.kept.move_to_end(key)
        parts = _passages_of(d)
        if len(got['v']) >= len(parts) or (got['task'] and not got['task'].done()):
            return got, parts
        order = [i for i, (k, _) in enumerate(parts) if k > after] + [i for i, (k, _) in enumerate(parts) if k <= after]
        order = [i for i in order if i not in got['v']]

        async def fill():
            began = time.monotonic()
            for at in range(0, len(order), NEAR_BATCH):
                some = order[at:at + NEAR_BATCH]
                try:
                    vs = await embed([parts[i][1] for i in some], time.monotonic() - began > NEAR_FIRST)
                except Exception as e:
                    print(f"askcat: a file's passages could not all be found by meaning ({type(e).__name__})")
                    return
                got['v'].update(zip(some, vs))
        got['task'] = asyncio.get_running_loop().create_task(fill())
        return got, parts

    async def nearest(self, docs: Docs, asked: str, model: str, embed, wait: float, shown: dict | None = None) -> list[tuple]:
        """(file, page, passage) nearest `asked`, nearest first, of those whose vectors there are within `wait` seconds.
        `embed(texts, low)`: their vectors (`low`: as a batch, after everybody's answers); `shown`: {file: pages given at the start}"""
        import asyncio
        if not asked or not docs.all:
            return []
        began = time.monotonic()
        each = [(d, *self._start(model, d, (shown or {}).get(d.n, 0), embed)) for d in docs.all]
        q = (await asyncio.wait_for(embed([asked[:2000]], False), wait))[0]
        running = [g['task'] for _, g, _ in each if g['task'] and not g['task'].done()]
        if running:
            await asyncio.wait(running, timeout=max(0.0, wait - (time.monotonic() - began)))
        from .apppicks import _cos
        scored = [(_cos(q, v), d.n, parts[i][0], parts[i][1]) for d, g, parts in each for i, v in list(g['v'].items()) if i < len(parts)]
        scored.sort(key=lambda x: -x[0])
        return [(n, k, t) for _, n, k, t in scored[:NEAR_MOST]]


NEAR_FIRST = 15.0  # (seconds the passages are embedded as the question's own; after, as a batch that waits for everybody's answers)
NEAR = Near()


async def _now(text: str) -> str:
    return text


def _numbers(said: str, most: int) -> list[int]:
    """The page numbers said ("9-11, 13"), those the file has, at most 50 of a span"""
    out = []
    for a, b, one in re.findall(r'(\d+)\s*(?:[-–~]|to)\s*(\d+)|(\d+)', said):
        lo, hi = (int(a), int(b)) if a else (int(one), int(one))
        for k in range(lo, min(hi, lo + 50) + 1):
            if 1 <= k <= most and k not in out:
                out.append(k)
    return out


def _span(ks: list[int]) -> str:
    return ', '.join(str(k) for k in ks) if len(ks) < 3 or ks != list(range(ks[0], ks[-1] + 1)) else f'{ks[0]} to {ks[-1]}'


def without_pictures(messages: list) -> list:
    """The messages with their pictures left out, said in words (a model that can't see them would refuse the whole request)"""
    out = []
    for m in messages:
        c = m.get('content') if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(p, dict) and p.get('type') == 'image_url' for p in c):
            m = {**m, 'content': [{'type': 'text', 'text': '[A picture was attached here; this model can\'t see pictures, so it was left out]'}
                                  if isinstance(p, dict) and p.get('type') == 'image_url' else p for p in c]}
        out.append(m)
    return out


def fit(messages: list, takes: set | None) -> list:
    """The messages with what the model doesn't take (pictures, sounds) left out, said in words. `takes` None: not known, all sent"""
    if takes is None:
        return messages
    drop = {'image_url': 'image', 'input_audio': 'audio'}
    word = {'image': 'a picture', 'audio': 'a sound'}
    out = []
    for m in messages:
        c = m.get('content') if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(p, dict) and drop.get(p.get('type')) and drop[p['type']] not in takes for p in c):
            m = {**m, 'content': [{'type': 'text', 'text': f"[{word[drop[p['type']]].capitalize()} was attached here; this model can't take it, so it was left out]"}
                                  if isinstance(p, dict) and drop.get(p.get('type')) and drop[p['type']] not in takes else p for p in c]}
        out.append(m)
    return out
