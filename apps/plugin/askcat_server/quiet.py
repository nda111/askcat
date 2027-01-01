"""askcat's own words kept out of an answer's prose (task 55 C, decision 6: a prompt rule, and this light filter after it). Small models
(gemma4:e4b) quoted what they were given: tools' names ("bibcat_find로 찾아봤어요"), askcat's count line ("16 results."), the
markers of attached files ("=== File 1 ===", "--- Page 3 ---") and askcat's bracketed notes ("[askcat, not the person, of this answer: …]", an earlier answer's outcome, copied out as its own: task 57 C). As the answer streams:

- outside code blocks, an offered tool's name becomes its app's name ("bibcat"), or plain words for askcat's own (read_attachment: "the
  file"), in the answer's language;
- a line that is only a count ("16 results.", "No results."), a file's or page's marker, or a note of askcat's ("[askcat: …]",
  "[From askcat …]", "(From askcat …)") is dropped, and such a note inside a line taken out;
- none of it when the person asks about the tools themselves (`asks_of_tools`): then the names are the answer.

Only the end of a line that might still become one of these is held back as it comes; the rest goes out at once."""
import re

OWN = {  # (askcat's own tools, in plain words: (en, ko))
    'read_attachment': ('the file', '파일'),
    'ask_person': ('a question', '질문'),
    'web_search': ('a web search', '웹 검색'),
    'read_page': ('the page', '페이지'),
    'show_chart': ('a chart', '차트'),
    'show_function': ('a graph', '그래프'),
    'show_3d': ('a 3D view', '3D 그림'),
    'show_figure': ('a figure', '그림'),
    'draw_picture': ('a picture', '그림'),
    'make_file': ('a file', '파일'),
}
TOOLISH = re.compile(r'도구|툴|\btools?\b|\bfunctions?\b|what can you do|뭘 할 수|무엇을 할 수|뭐 할 수|할 수 있는 (게|것|일)|기능', re.I)
# (a piece of one of askcat's notes, or the model's words about them, copied in brackets: "(they named bibcat. Start with bibcat_outline…)", "(This last note is
# an internal system instruction…)" (task 57, s6 4))
SELF = r'[(\[](?=[^)\]\n]{0,400}?(?:they named \w|not the person|[Nn]ever quote this note|internal (?:system )?(?:instruction|note)|system instruction))[^)\]\n]{0,400}[)\]]'
# (next-44: askcat's notes go to the model as system messages; gemma4:e4b echoed them as its own: "(System message: No new action required, as …)",
# "No further action required for this turn." after one of askcat's "(From askcat …)" notes)
ECHO = r'[(\[]\s*System (?:message|note)\s*:[^)\]\n]{0,400}[)\]]|\[Done as one step\b[^\]\n]{0,400}\]|No (?:further|new|more) action (?:is )?(?:required|needed)(?: (?:for|in) this (?:turn|answer))?\.?'
DROP = re.compile(r'\s*(?:No results\.|\d+ results?\.(?: shown here;[^\n]*)?|\d+ items? in this result\.?|={3}[^=\n]{0,120}={3}|-{3}\s*(?:Page|Slide|Sheet|Part)\s+\d+\s*-{3}|'
                  r'\[askcat, not the person[^\n]*\]|\[askcat[:,][^\]\n]*\]|\[From askcat[^\]\n]*\]|\(From askcat[^)\n]*\)|' + SELF + r'|' + ECHO + r')(?:\s*(?:' + ECHO + r'))*\s*\Z', re.I)
# (an id from a tool's result, put in brackets after a title: "(ID: r01)", "(id: 3f2a…)" (task 55, 32: tests/real_leaks.py))
IDS = re.compile(r'\s*[,;]\s*(?:ids?|IDs?)\s*[:：]\s*`?[\w.:/-]{1,64}`?(?=\s*[)\]])|\s*[(\[]\s*(?:ids?)(?:\s*[:：]\s*|\s+)`?[\w.:/-]{1,64}`?\s*[)\]]|\s*\(\s*`?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}`?\s*\)', re.I)
NOTE = re.compile(r'\s*(?:\[askcat, not the person[^\n]*\]|\[askcat[:,][^\]\n]*\]|\[From askcat[^\]\n]*\]|\(From askcat[^)\n]*\)(?:\s*' + ECHO + r')?|' + SELF + r'|' + ECHO + r')')
# (next-44: an id shown bare, or in backquotes, beside a name: "`cccb1117cc4590b809fb118b`", a UUID. Never in code blocks, a link's address
# (askcat:<id>), or one the person typed themselves (`keep`))
BARE_ID = re.compile(r'(?<![\w/.:#=-])(`?)((?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})|(?![0-9a-f]{40}(?![0-9a-f])|[0-9a-f]{64}(?![0-9a-f]))(?=[0-9a-f]{0,63}\d)(?=[0-9a-f]{0,63}[a-f])[0-9a-f]{16,64}|[a-z]{1,4}_(?=[0-9a-f]{0,40}\d)[0-9a-f]{12,40}'
                     # (next-47: corecat's step ids, 's' and hex (steps.Step: s + 20); a call's id, askcat's (call_<hex>) or a provider's
                     # (call_<letters and digits>, chatcmpl-<hex>))
                     r'|s(?=[0-9a-f]{0,38}\d)(?=[0-9a-f]{0,38}[a-f])[0-9a-f]{8,38}|call_(?=[A-Za-z0-9]{0,40}\d)[A-Za-z0-9]{8,40}|chatcmpl-[0-9a-f]{8,32})\1(?![\w/-])(?!\.\w)', re.I)  # (a full stop after it is the sentence's; "<hex>.pdf" is a name)
# (40 or 64 hex digits: a git commit or a SHA-256 sum, the answer's own; no id of the apps is that long)
# (next-47: placeholders where a list was to be: "(여기에 목록이 표시됨)", "(list goes here)", "[목록]", "<list>". Bracketed only: the words
# inside are of a placeholder and nothing else)
PLACEHOLDER = re.compile(r'(?<![\w`])[(\[<]\s*(?:여기에|이곳에|이 자리에)[^)\]>\n]{0,40}?(?:표시|들어|나열|목록|삽입|입력|채워|보여|나타|출력)[^)\]>\n]{0,20}[)\]>]|'
                         r'(?<![\w`])[(\[<]\s*(?:목록|리스트|항목|항목들|참고\s*문헌\s*목록|list|items?|item list|list of items)\s*(?:\.{3}|…)?\s*[)\]>](?!\()|'
                         r'(?<![\w`])[(\[<]\s*(?:the |your )?(?:full |complete )?(?:list|items?|references|results|table|rows)\s+(?:(?:goes|go|will go|will be|are|is|would be|to be)\s+)?'
                         r'(?:shown |listed |inserted |displayed |placed )?here\s*[)\]>]|'
                         r'(?<![\w`])[(\[<]\s*(?:목록|리스트|항목)[^)\]>\n]{0,12}(?:표시됨|표시됩니다|들어감|들어갑니다|예정)\s*[)\]>]', re.I)
# (a line still being written that might turn out to be one of those, so it's held whole a while: a count, a marker, a note)
MAYBE = re.compile(r'\s*(?:\d|No?\b|No |={1,3}|-{2}|\[(?:$|a|F)|\((?:$|F))')
# (next-49: an id the model was given with a name (by a tool's result, or by the scope of the window it's asked from) is said by that name:
# "pdfcat file id 4ed843… 파일을" became "'paper.pdf' 파일을". The words before it that only say it is an id go with it)
ID_WORDS = r'(?:(?:file|item|document|doc|paper|reference|entry|tab|chat|folder|node|page)\s+)?(?:id|ID|Id|아이디)s?(?:\s*[:：=]|\s+is\b)?\s*|(?:파일|항목|문서|논문|폴더|탭)\s*(?:id|ID|아이디)\s*[:：]?\s*'
ID_TOKEN = r'(?P<q>[`"\'“‘]?)(?P<id>[A-Za-z0-9][A-Za-z0-9_-]{3,127})(?P<dots>…|\.{3})?[`"\'”’]?(?![\w-])'
ID_KEYS = ('id', 'file_id', 'item_id', 'node', 'node_id', 'file', 'doc_id', 'ref_id', 'key', 'tab_id', 'chat_id', 'folder_id')
NAME_KEYS = ('name', 'title', 'filename', 'file_name', 'label')
KNOWN_MOST = 3000
NOTE_MOST = 1500  # (characters of one of askcat's notes held at most: an earlier answer's outcome, a few cards and steps)
HOLD = 80   # (characters a line that might be one is held at most)


def asks_of_tools(asked: str) -> bool:
    """The person's newest message is about the tools themselves"""
    return bool(TOOLISH.search(asked or ''))


def idlike(v: str) -> bool:
    """An id, not a word or a number of the answer's own ("notes", "2024"): letters and digits both, or a long one"""
    return bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{3,127}', v)) and (bool(re.search(r'\d', v) and re.search(r'[A-Za-z]', v)) or len(v) >= 12)


def learn(known: dict, data, depth: int = 0) -> None:
    """Into `known` ({an id: its name}): the ids of a tool's result (its JSON data, or JSON text) paired with a name beside them"""
    if known is None or depth > 8 or len(known) >= KNOWN_MOST:
        return
    if isinstance(data, str):
        t = data.strip()
        if t[:1] in '[{':
            try:
                import json
                return learn(known, json.loads(t[:t.rfind(CUT_AT)] if CUT_AT in t else t), depth)
            except ValueError:
                pass
        # (not whole JSON (cut, or text with JSON in it): "id" and a name in the same braces)
        for m in re.finditer(r'\{[^{}]{0,2000}\}', t[:200_000]):
            try:
                import json
                learn(known, json.loads(m.group(0)), depth + 1)
            except ValueError:
                continue
        return
    if isinstance(data, list):
        for x in data[:2000]:
            learn(known, x, depth + 1)
        return
    if not isinstance(data, dict):
        return
    name = next((v for k in NAME_KEYS if isinstance(v := data.get(k), str) and v.strip()), None)
    for k, v in data.items():
        if isinstance(v, (dict, list)):
            learn(known, v, depth + 1)
            continue
        if not isinstance(v, (str, int)) or isinstance(v, bool):
            continue
        v = str(v)
        if not idlike(v):
            continue
        own = None
        if k in ID_KEYS:
            own = name
        elif k.endswith('_id'):  # ("paper_id" beside "paper_title")
            own = next((w for n in NAME_KEYS if isinstance(w := data.get(f'{k[:-3]}_{n}'), str) and w.strip()), None) or (name if k[:-3] in ('file', 'item', 'doc', 'node') else None)
        if own and own.strip() != v:
            known.setdefault(v, ' '.join(own.split())[:200])


CUT_AT = '\n[Cut '


def scoped(known: dict, text: str) -> None:
    """Into `known`: the ids an app's page named with the question ("<label> (id: <id>)", ask.py's scope_block; '"<name>" … its file id is <id>')"""
    if known is None or not text:
        return
    for m in re.finditer(r'(?:^|[:;]\s)([^;:\n()]{1,300}?) \(id: ([A-Za-z0-9][A-Za-z0-9_-]{3,127})\)', text, re.M):
        if (n := m.group(1).strip()) and n != '(untitled)' and idlike(m.group(2)):
            known.setdefault(m.group(2), n)
    for m in re.finditer(r'"([^"\n]{1,300})"[^"\n]{0,200}?\bid is ([A-Za-z0-9][A-Za-z0-9_-]{3,127})', text):
        if idlike(m.group(2)):
            known.setdefault(m.group(2), m.group(1).strip())


def unscoped(text: str) -> str:
    """An earlier question without the lines an app's page put before it that name ids (scoped's): those ids are no words of the person's"""
    return re.sub(r'(?m)^.*(?:\(id: [A-Za-z0-9_-]{4,128}\)|\bid is [A-Za-z0-9_-]{4,128}).*$', '', text or '')


class Quiet:
    """One answer's words as they come: `feed(more, last)` gives what may be shown. `names`: {a tool's name: the words it becomes}.
    `known`: {an id: its name} (learn, scoped; filled as the answer's tools give results): such an id is said by its name"""

    def __init__(self, names: dict[str, str], off: bool = False, apps=(), keep: str = '', known: dict | None = None):
        self.off = off
        self.known = known if known is not None else {}
        self.app_names = sorted(set(apps), key=len, reverse=True)
        self.id_said = re.compile(r'(?:(?<![\w/.:#=-])(?:(?:' + '|'.join(map(re.escape, self.app_names)) + r')\s+)?(?:' + ID_WORDS + r'))?(?<![\w/.:#=-])' + ID_TOKEN if self.app_names else
                                  r'(?:(?<![\w/.:#=-])(?:' + ID_WORDS + r'))?(?<![\w/.:#=-])' + ID_TOKEN)
        self.id_tail = re.compile(r'(?:(?<![\w-])(?:' + '|'.join([*map(re.escape, self.app_names), 'file', 'item', 'document', 'doc', 'id', '파일', '항목', '문서', '아이디']) + r')[\s:：]*){1,3}\Z|[\w-]+\.{1,2}\Z', re.I)
        self.keep = keep or ''  # (the person's own words: an id they typed is theirs to see)
        self.lines_seen: set[str] = set()  # (paragraphs said already: one said again word for word is dropped (next-44))
        self.names = {n: w for n, w in names.items() if n and re.fullmatch(r'[A-Za-z][\w-]*', n)}
        # (any "<app>_<tool>" of the person's apps, given in this answer or not ("dbcat_write_text를 사용해서": task 55, a dev-server chat))
        self.apps = re.compile(r'`?(?<![A-Za-z0-9_-])(' + '|'.join(map(re.escape, sorted(set(apps), key=len, reverse=True))) + r')_[a-z][a-z0-9_]*(?![A-Za-z0-9_-])(?:\([^()\n]{0,300}\)|\{[^{}\n]{0,300}\})?`?') if apps else None
        self.find = re.compile(r'`?(?<![A-Za-z0-9_-])(' + '|'.join(map(re.escape, sorted(self.names, key=len, reverse=True))) + r')(?![A-Za-z0-9_-])(?:\([^()\n]{0,300}\)|\{[^{}\n]{0,300}\})?`?') if self.names else None
        self.line, self.fence, self.begun = '', '', False  # (the line being written, the code block it's in, some of the line let out)
        self.ticks = 0  # (backquotes in what's let out of the line so far: inline code goes on into the rest)
        self.shown = ''  # (what's let out of the line so far, its end: a name said just before an id)

    def _words(self, s: str, start: bool = True) -> str:
        if '[' in s or '(' in s:
            # (a note at a line's start goes with the space after it; elsewhere with the space before it)
            s = NOTE.sub('', s) if not start else re.sub(r'\A' + NOTE.pattern + r'[ \t]*', '', s, count=1)
            s = NOTE.sub('', s)
            s = IDS.sub('', s)
        if self.apps and ('(' in s or '[' in s or '<' in s):  # (next-47: a placeholder for a list, in a chat with the person's apps: never shown)
            s = re.sub(r'[ \t]*(?:' + PLACEHOLDER.pattern + r')', lambda m: m.group(0) if (self.ticks + s.count('`', 0, m.start())) % 2 else '', s, flags=re.I)  # (not in inline code: `[item]`)

        if self.known:
            s = self._named(s)
        s = self.find.sub(lambda m: self.names[m.group(1)], s) if self.find else s
        s = self.apps.sub(lambda m: m.group(1), s) if self.apps else s
        if re.search(r'[0-9a-f]{8}', s, re.I):
            cut_ = BARE_ID.sub(lambda m: m.group(0) if m.group(2) in self.keep else '', s)
            # (what's left where ids were taken out: "(ID:,)", "()", spaces; only then (a checkbox "[ ]" elsewhere is the answer's own)
            s = cut_ if cut_ == s else re.sub(r'(?<=\S)[ \t]{2,}(?=\S)', ' ', re.sub(r'[ \t]+([,.)])', r'\1', re.sub(r'\s*\(\s*(?:ids?\s*[:：]?)?[\s,;、]*\)|\s*\[\s*(?:ids?\s*[:：]?[\s,;、]*|[,;、][\s,;、]*)\]', '', cut_, flags=re.I)))
        return s

    def _name_of(self, i: str, dots: bool) -> str | None:
        if i in self.known:
            return self.known[i]
        if dots and len(i) >= 6:  # ("4ed843…": the one known id it begins)
            got = {n for k, n in self.known.items() if k.startswith(i) and len(k) > len(i)}
            return got.pop() if len(got) == 1 else None
        return None

    def _named(self, s: str) -> str:
        """Known ids said by their names, outside inline code and never one the person typed"""
        def one(m):
            i = m.group('id')
            if (self.ticks + s.count('`', 0, m.start())) % 2 or (i in self.keep and not m.group('dots')):
                return m.group(0)
            name = self._name_of(i, bool(m.group('dots')))
            if not name:
                return m.group(0)
            before = (self.shown + s[:m.start()]).rstrip(' \t\'"“‘「`*')
            if before.endswith(name):  # ("paper.pdf `4ed843…`": its name is said already)
                return ''
            if m.group('q') in ('"', "'", '“', '‘'):
                return m.group('q') + name + {'"': '"', "'": "'", '“': '”', '‘': '’'}[m.group('q')]
            return f"'{name}'"
        out = self.id_said.sub(one, s)
        if out != s and self.shown[-1:] in (' ', '\t'):
            out = out.lstrip(' \t')
        return out if out == s else re.sub(r'[ \t]+([,.)])', r'\1', re.sub(r'(?<=\S)[ \t]{2,}(?=\S)', ' ', out))

    def _whole(self, line: str) -> str | None:
        """A whole line: what goes out of it (None: nothing, not even its line break)"""
        s = line.strip()
        if m := re.match(r'(`{3,}|~{3,})', s):
            self.fence = m.group(1) if not self.fence else '' if s.startswith(self.fence) else self.fence
            return line
        if self.fence:
            return line
        if s and DROP.match(line):
            return None
        if s and self.apps and re.fullmatch(r'(?:[-*+]|\d+[.)])?\s*(?:' + PLACEHOLDER.pattern + r')\s*[.:]?', s, re.I):  # (a line of a placeholder only: gone whole)
            return None
        out = self._words(line, not self.begun)
        # (a paragraph said word for word again (next-44: a closing paragraph repeated): dropped. Not lists, tables, headings or short lines)
        key = ' '.join(out.split())
        if len(key) >= 30 and not self.begun and not re.match(r'[-*+|#>]|\d+[.)]', key):
            if key in self.lines_seen:
                return None
            self.lines_seen.add(key)
        return out

    def feed(self, more: str, last: bool = False) -> str:
        if self.off:
            return more
        self.line += more
        out = []
        while '\n' in self.line:
            line, self.line = self.line.split('\n', 1)
            got = self._whole(line)
            if got is not None or self.begun:  # (a line begun already keeps its break)
                out.append((got or '') + '\n')
            self.begun, self.ticks, self.shown = False, 0, ''
        if last:
            out.append((self._whole(self.line) or '') if self.line else '')
            self.line, self.begun, self.ticks, self.shown = '', False, 0, ''
            return ''.join(out)
        rest = self.line
        if self.fence and not rest.lstrip().startswith(self.fence[0]):
            out.append(rest)
            self.line, self.begun = '', self.begun or bool(rest)
        elif (not MAYBE.match(rest) and not rest.lstrip().startswith(('`', '~'))) or len(rest) > HOLD:
            # (all but its last word, which might be the beginning of a name, or a call or a note begun and not closed yet)
            cut = len(rest) - len(re.search(r'[`\w-]*\s*\Z', rest).group(0))
            o = max(rest.rfind('[', 0, cut), rest.rfind('(', 0, cut))
            if o >= 0 and len(rest) - o < 300 and not re.search(r'[\])]', rest[o:]):
                cut = o - len(re.search(r'[`\w-]*\s*\Z', rest[:o]).group(0))
            if not self.begun and re.match(r'\s*(?:' + SELF + r')', rest) and len(rest) < NOTE_MOST:  # (a line that begins with one: held whole, to go whole)
                cut = 0
            # (one of askcat's notes, or corecat's "[Done as one step, …]" said back, brackets inside it too: held till its line ends)
            if (n := max(rest.rfind('[askcat', 0, max(cut, 1)), rest.rfind('[Done', 0, max(cut, 1)))) >= 0 and len(rest) - n < NOTE_MOST:
                cut = n - len(re.search(r'\s*\Z', rest[:n]).group(0))
            if self.known and cut > 0 and (t := self.id_tail.search(rest[:cut])):
                cut = t.start()  # ("pdfcat file id " with its id still to come: held with it)
            if cut > 0:
                out.append(self._words(rest[:cut], not self.begun))
                self.shown = (self.shown + out[-1])[-300:]
                self.line, self.begun, self.ticks = rest[cut:], True, self.ticks + rest[:cut].count('`')
        return ''.join(out)


def names_of(tools, lang: str, labels: dict | None = None) -> dict[str, str]:
    """{a tool's name: its words} for the tools of an answer (tools.Tool, or names): an app's tool its label in the answer's language
    (`labels`: {full name: {lang: words}}, apptools.label_of's; next-44: "최근 삭제를 사용하여", not "tabcat을 사용하여"), else its app's name;
    askcat's own in words"""
    import inspect
    k = 1 if lang == 'ko' else 0
    out = {}
    for t in tools:
        name = t if isinstance(t, str) else getattr(t, 'name', '')
        if name in OWN:
            out[name] = OWN[name][k]
        elif '_' in name and not isinstance(t, str):
            also = getattr(t, 'also', None)
            # (only a plain function's: one that's async (the workspace's install_packages: Work._about) is never called here, its coroutine
            # left unawaited (next-44))
            try:
                got = also(None, {}) if callable(also) and not inspect.iscoroutinefunction(also) else None
                if inspect.isawaitable(got):
                    getattr(got, 'close', lambda: None)()
                    got = None
                app = got.get('app') if isinstance(got, dict) else None
            except Exception:
                app = None
            if app and name.startswith(app + '_'):
                lab = (labels or {}).get(name) or {}
                out[name] = lab.get(lang) or (lab.get('en') if lang != 'ko' else None) or app
    return out


def clean(text: str, names: dict[str, str]) -> str:
    """A whole text at once (a follow-up's suggestion, a title): as the filter leaves it, ends trimmed"""
    q = Quiet(names)
    return q.feed(text, True).strip()


# (an answer that says a change was made (task 55, 33): checked against the changes made in it)
DONE = re.compile(r'(?:남겼|생성됐|생성되었|생성했|뗐|떼었|뺐|빼었)(?:어요|습니다)|'
                  # (next-44: the past forms themselves, "형광펜으로 표시했습니다", "컬렉션에 넣었습니다" (none of the stems before took them))
                  r'(?:표시|칠|추가|삭제|저장|정리|이동|등록|적용|변경|수정|분류|작성|강조|복원|설정|교체|병합|해제|생성)(?:했|하였|됐|되었)(?:어요|습니다|어\b|다\b)|'
                  r'(?:넣었|옮겼|바꿨|바꾸었|지웠|만들었|달았|붙였|묶었|남겼|칠했|꺼졌|켜졌|바뀌었|옮겨졌|지워졌|들어갔)(?:어요|습니다)|(정리|추가|옮기|옮겼|이동|만들|저장|삭제|지웠|바꿨|바꾸었|달았|붙였|넣었|칠했|표시했|묶었|분류|등록|태그|작성|적용|강조|하이라이트|메모|제거|떼었|뗐|빼었|뺐)[가-힣 ]{0,8}(했어요|했습니다|했어|었어요|었습니다|았어요|았습니다|됐어요|됐습니다|되었어요|되었습니다|완료)|'
                  r'(완료했|완료됐|완료되었|마쳤어요|마쳤습니다)|'
                  r"\b(I(?:'ve| have)?|has been|have been|were|was|are now|is now)\s+(?:all\s+|now\s+|successfully\s+)?(added|moved|created|organi[sz]ed|saved|deleted|removed|renamed|tagged|highlighted|filed|sorted|updated|grouped|applied|annotated)\b|"
                  r"\bI(?:'ve| have)? (?:left|added|put) (?:a |the |your |\d+ )?(?:notes?|comments?|highlights?)\b|"
                  r'\b(all done|done!|it\'s done|changes (?:have been|were) (?:made|applied))|^\s*done[.!]?\s*$', re.I | re.M)


# (a file askcat made, as its line among the words (shown.py): a model copies an earlier one's, `![…](askcat:<old id>)`, as if it had made a file now (task 57))
CHIP = re.compile(r'!?\[[^\]\n]*\]\(askcat:([A-Za-z0-9_-]{1,64})\)')  # (a plain link too: "[R.md](askcat:<made-up id>)" (gemma4:e4b))


def chips(text: str) -> list[str]:
    """The ids of the files the answer's prose (code left out) shows by their line"""
    return CHIP.findall(re.sub(r'```.*?(```|$)', ' ', text or '', flags=re.S))


def claims_done(text: str, made=None) -> bool:
    """The answer's prose (code left out) says a change was made. `made`: the files made in this answer (their ids): the line of any other
    file among the words, as if it was made now, says so too"""
    prose = re.sub(r'```.*?(```|$)', ' ', text or '', flags=re.S)
    return bool(DONE.search(prose)) or (made is not None and any(i not in made for i in CHIP.findall(prose)))


def tidy(text: str, apps=(), lang: str = 'en') -> str:
    """A short text made apart from an answer (a follow-up's suggestion, a title: light.py's), with no names list at hand: any
    "<app>_<name>" of these apps becomes the app's name, askcat's own tools plain words, and askcat's notes and counts go"""
    names = {n: w[1 if lang == 'ko' else 0] for n, w in OWN.items()}
    for a in apps:
        for n in re.findall(rf'(?<![A-Za-z0-9_-]){re.escape(a)}_[a-z0-9_]+', text or ''):
            names[n] = a
    return clean(text, names)
