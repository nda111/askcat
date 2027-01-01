"""A tool's call that a model wrote out as words. A small model now and then writes its own call format a little wrong, and its server (Ollama) lets it through as text: "call:read_page{page:<|"|>1<|"|>}<tool_call|>", or
a lone "<|tool_response>". It's the model's way of calling, not an answer: it's held back as it's written, so nobody sees it, and it goes nowhere else.

Only where a call would stand counts:
- a special token of the model's (TOKENS), outside of code;
- `call:<a tool offered>{` at the beginning of a line, outside of code;
- `<a tool offered>(name="…")`, in backquotes or not (whole, or begun so: one over many lines), or `<a tool offered>{name:`, as the very first of what it writes;
- the call as JSON, `{"tool_name": "<a tool offered>", "params": {…}}` (also "name", "tool" or "function", with "arguments", "parameters" or
  "args"), at a line's start or as a code block's first line (```json or a bare ```), anywhere in the answer (next-40-leaked: gemma4:e4b wrote
  make_file so in a ```json block, its escaping broken, twice): held back till it's known whether it is one (JSON_HOLD), and read leniently;
  a JSON block that names no tool offered is words (a person may ask for JSON);
- a line that begins a call in brackets, `[<a tool offered>(name="…"` (task 57 A: gemma4:e4b wrote `[make_file(name=…, format="pdf", content="…")]` mid-answer, its
  closing bracket left out, its quotes inside unescaped, over many lines), anywhere in the answer;
- of a tool that changes something (`fenced`), further on a line that begins `<that tool>(name=`, bare or in backquotes, or a code block whose first line
  does (the same answer, in a code block): nothing is done without its card, so what's read is only ever asked about.
In a code block otherwise, or in backquotes further on, it's the model telling of such a thing; and where the person's message speaks of it (`spoken_of`), nothing is held back at all.

What's read of one (`call`) is for certain or not at all: one call, whole, of a tool offered, with the names it takes and all it needs."""
import ast
import json
import re
import warnings

# ('<execute_tool> bibcat_outline{} </execute_tool>', mid-answer: gemma4:e4b in tests/real_long_goal.py, task 55)
TOKENS = ('<|tool_call>', '<tool_call|>', '<|tool_response>', '<tool_response|>', '<|"|>', '<tool_call>', '</tool_call>', '<tool_response>', '[TOOL_CALLS]',
          '<execute_tool>', '</execute_tool>')
TOKEN = re.compile('|'.join(map(re.escape, TOKENS)))
SPOKEN = re.compile(r'(tool|function)[ _-]?(call|respon|use)|call:|<\|?/?tool|\[TOOL_|(도구|함수|툴) ?(호출|콜|사용)|호출 ?(형식|문법|예)|ツール|工具调用', re.I)
QUOTE = '<|"|>'
PAIR = re.compile(r'\s*(\w+)\s*:\s*(?:' + re.escape(QUOTE) + r'(.*?)' + re.escape(QUOTE) + r'|(-?\d+(?:\.\d+)?|true|false))\s*(,|$)', re.S)


def spoken_of(asked: str) -> bool:
    """The person's own message is about such calls: what the model writes of them is its answer"""
    return bool(SPOKEN.search(asked or ''))


class Leaked:
    """One round's words as they come. `feed` gives what may be shown; `end`, the rest of it. `found`: there was a call among them"""

    def __init__(self, names, off: bool = False, fenced=(), apps=()):
        self.names, self.off, self.fenced = list(names), off, [n for n in fenced if n in names]
        # (next-44: the person's apps, by name: `app.tool(`, `app:tool(` read as app_tool's call; a bare `app(` is a call meant, its tool unnamed (`bare`))
        self.apps = [a for a in apps if isinstance(a, str) and re.fullmatch(r'[a-z][a-z0-9]*', a)]
        self.bare = ''
        self.heads = [f'{n}(' for n in self.names] + [f'{a}(' for a in self.apps] + [f'{a}{sep}{n[len(a) + 1:]}(' for a in self.apps for n in self.names if n.startswith(a + '_') for sep in '.:']
        self.opened = ''  # (a code block's first line, held till it's known whether a call is its first line)
        self.line, self.let, self.fence, self.begun = '', 0, '', False  # (the line being written, how much of it is let out, the code block it's in, something written before it)
        self.found, self.raw = False, ''
        self.ending = False
        self.holding, self.hold, self.hold_open, self.passed = False, '', 0, False  # (JSON that may be a call: the lines held, the length of a code block's first line among them, the line let through as words)
        self.json_heads = [f'{{"{k}":"{n}","{a}":' for k in NAME_KEYS for n in self.names for a in ARGS_KEYS]

    def feed(self, more: str) -> str:
        if self.off:
            return more
        out = ''
        for piece in re.split(r'(\n)', more):
            if self.found:
                self.raw += piece
            elif piece == '\n':
                if not self.opened and not self.fence and not self.holding and (self.fenced or _jsonish(self.line)) and FENCE.fullmatch(self.line.strip()) and self.line.strip()[:3] in ('```', '~~~'):
                    self.opened = self.line[self.let:] + '\n'  # (held: see what comes first in the block)
                    self._over()
                    continue
                out += self._look(True)
                if self.found:
                    self.raw += '\n'
                elif self.holding:
                    self.hold += self.line + '\n'
                    self.line, self.let = '', 0
                else:
                    self._over()
                    out += '\n'
            elif piece:
                self.line += piece
                out += self._look(False)
        return out

    def end(self) -> str:
        self.ending = True  # (no more comes: what's held as maybe a call isn't one)
        return '' if self.off or self.found else self._look(True)

    def named(self) -> str | None:
        """The tool whose call was begun (read for certain or not), if a call by name is what was found"""
        if j := re.match(r'\s*(?:(?:`{3,}|~{3,})[\w-]*\s*)?(\{.*)', self.raw or '', re.S):
            h = HEAD.match(re.sub(r'\s+', '', j.group(1)[:JSON_HOLD]))
            if h:
                return h.group(2) if h.group(2) in self.names else None
        m = re.match(r'\s*(?:(?:`{3,}|~{3,})[\w-]*\s*)?[\[`]?\s*(\w+)\(', self._norm(self.raw or ''))
        return m.group(1) if m and m.group(1) in self.names else None

    def _norm(self, s: str) -> str:
        """`app.tool(` and `app:tool(` written as `app_tool(`, where that's a tool here"""
        if not self.apps:
            return s
        return re.sub(r'(?<![\w.:])(' + '|'.join(map(re.escape, self.apps)) + r')[.:](\w+)(?=\()', lambda m: f'{m.group(1)}_{m.group(2)}' if f'{m.group(1)}_{m.group(2)}' in self.names else m.group(0), s)

    def _head(self, rest: str, done: bool) -> tuple[bool, bool]:
        """(a call begins here: a tool's name, or an app's (`app.tool`, `app:tool`, bare), and "(" with a name and "="; it may still)"""
        bare = rest.lstrip('`').lstrip('[').lstrip()
        if len(rest) - len(bare) > 3:
            return False, False
        if not bare:  # (only a backquote or a bracket yet: it may begin one)
            return False, bool(rest) and not done
        if m := re.match(r'([a-z]\w*(?:[.:]\w+)?)\(\s*\w+\s*=', bare):  # (with a name given: "make_file()" further on is told of)
            n = self._norm(m.group(1) + '(')[:-1]
            if n in self.names:
                return True, False
            if n in self.apps:
                self.bare = n
                return True, False
        if not done and (any(h.startswith(bare) for h in self.heads) or re.fullmatch(r'([a-z]\w*(?:[.:]\w+)?)\(\s*\w*\s*', bare) and self._norm(re.match(r'[\w.:]+', bare).group(0) + '(')[:-1] in (*self.names, *self.apps)):
            return False, True
        return False, False

    def _over(self):
        s = self.line.strip()
        if m := re.match(r'(`{3,}|~{3,})', s):
            self.fence = m.group(1) if not self.fence else '' if s.startswith(self.fence) else self.fence
        self.begun = self.begun or bool(s)
        self.line, self.let, self.passed = '', 0, False

    def _out(self, to: int) -> str:
        out, self.let = self.line[self.let:to], max(self.let, to)
        return out

    def _look(self, done: bool) -> str:
        """What of the line may go out now. `done`: no more of it comes"""
        line = self.line
        if self.holding:
            return self._held(done)
        if self.opened:  # (the line after a code block's first: a call of a tool that changes something, or as JSON; or the block let out)
            if _jsonish(self.opened) and line.lstrip().startswith('{'):
                self.holding, self.hold, self.hold_open, self.opened = True, self.opened, len(self.opened), ''
                return self._held(done)
            if not done and not line.strip() and _jsonish(self.opened):
                return ''
            bare = line.lstrip().lstrip('[').lstrip()
            for n in self.fenced:
                if re.match(rf'{n}\(\s*\w+\s*=', bare):
                    self.found, self.raw, self.opened = True, self.opened + line, ''
                    self.let = len(line)
                    return ''
                if not done and (f'{n}('.startswith(bare) or re.fullmatch(rf'{n}\(\s*\w*\s*', bare)):
                    return ''
            out, self.opened = self.opened, ''
            return out + self._look(done)
        if not self.fence and (self.fenced or _jsonish(line)) and not done and line.strip() and (FENCE.fullmatch(line.strip()) or '```'.startswith(line.strip()) or '~~~'.startswith(line.strip())):
            return ''  # (a code block begun: held till its first line is seen)
        if self.fence or line.lstrip().startswith(('```', '~~~')):
            return self._out(len(line))
        if not self.passed and self.let == 0 and line.lstrip().startswith('{'):  # (JSON at a line's start: held till it's known whether it's a call)
            self.holding, self.hold, self.hold_open = True, '', 0
            return self._held(done)
        at, held = self._at(line, done)
        if at is not None:
            out = self._out(at)
            self.found, self.raw = True, line[at:]
            return out
        return self._out(len(line) if done else max(self.let, len(line) - held))

    def _held(self, done: bool) -> str:
        """JSON held (a code block's first line before it, or not): a call of a tool offered (found), still maybe one (held), or let out as words"""
        body = (self.hold + self.line)[self.hold_open:]
        flat = re.sub(r'\s+', '', body[:JSON_HOLD])
        if (h := HEAD.match(flat)) and h.group(2) in self.names:
            self.found, self.raw, self.holding = True, self.hold + self.line, False
            self.let = len(self.line)
            return ''
        if not h and not self.ending and len(body) < JSON_HOLD and any(x.startswith(flat) for x in self.json_heads):
            return ''
        out, line = self.hold, self.line  # (words: what was held goes out, and the line on as any other)
        for held in self.hold[self.hold_open:].split('\n')[:-1]:
            self.line = held
            self._over()
        self.line, self.let = line, 0
        self.holding, self.hold, self.hold_open, self.passed = False, '', 0, True
        return out + self._look(done)

    def _at(self, line: str, done: bool) -> tuple[int | None, int]:
        """(where a call begins in this line, or None; how many letters of its end might be the beginning of one)"""
        lead = len(line) - len(line.lstrip())
        rest, held = line[lead:], 0
        # (next-47, gemma4:e4b: its own Python-ish form, "tool_code" on a line and "print(bibcat_organize(plan=[…]))" after it; and a skill
        # loaded as words, "skill:bibcat:organize-bibcat-library", as the whole answer)
        if rest.strip() in ('tool_code', '`tool_code`') or (not done and rest and 'tool_code'.startswith(rest.strip('`'))):
            if rest.strip().strip('`') == 'tool_code' and done:
                return lead, 0
            held = len(rest)
        if rest.startswith('print(') or (rest and 'print('.startswith(rest)):
            inner = rest[6:]
            if any(inner.startswith(f'{n}(') for n in self.names):
                return lead, 0
            if not done and (not inner or any(f'{n}('.startswith(inner) for n in self.names)):
                held = max(held, len(rest))
        if 'skill' in self.names and not self.begun and (m := re.match(r'skill\s*:\s*([\w.-]+(?::[\w.-]+)?)\s*$', rest)) and done:
            return lead, 0
        if 'skill' in self.names and not self.begun and rest and not done and ('skill:'.startswith(rest) or re.fullmatch(r'skill\s*:\s*[\w.:-]*', rest)):
            held = max(held, len(rest))
        # ("[Tool Call: bibcat_find] {…}" at a line's start (task 55, 34: gemma4:e4b wrote one so in the simulations))
        if m := BRACKET.match(rest):
            if m.group(1) in self.names:
                return lead, 0
        elif rest and len(rest) < 60 and BRACKET_BEGUN.match(rest):
            held = len(rest)
        for n in self.names:
            if rest.startswith(f'call:{n}{{'):
                return lead, 0
            if rest and f'call:{n}{{'.startswith(rest):
                held = len(rest)
        if not self.begun and rest:
            for n in self.names:  # (its own way, without the "call:")
                if rest.startswith(n + '{'):
                    if re.match(r'\s*\w+\s*:', rest[len(n) + 1:]):
                        return lead, 0
                    if re.fullmatch(r'\s*\w*\s*', rest[len(n) + 1:]):
                        held = len(rest)
            bare = rest.lstrip('`')
            if len(rest) - len(bare) < 3:
                for n in self.names:
                    if bare.startswith(f'{n}('):
                        # (whole and read; or a call begun with a name and its value, as `make_file(content="…` over many lines, its quotes wrong: tools.rounds asks for it again)
                        if _python(rest, [n]) or re.match(rf'{n}\(\s*\w+\s*=\s*["\'\w]', bare):
                            return lead, 0
                        held = len(rest)  # (not whole yet)
                    elif f'{n}('.startswith(bare):
                        held = len(rest)
        if self.begun and rest and not rest.startswith('['):  # (further on, a line that begins a call of a tool that changes something, as `make_file(name="…", content="…`: task 57 A)
            bare = rest.lstrip('`')
            for n in self.fenced:
                if re.match(rf'{n}\(\s*\w+\s*=', bare):
                    return lead, 0
                if not done and len(rest) - len(bare) < 2 and (f'{n}('.startswith(bare) or re.fullmatch(rf'{n}\(\s*\w*\s*', bare)):
                    held = max(held, len(rest))
        if rest and (self.begun or self.apps):  # (next-44: further on, a line that begins a call of any tool here, or of an app by its name: "dbcat_list(path=…)", "bibcat.find(…)")
            at_, maybe = self._head(rest, done)
            if at_:
                return lead, 0
            if maybe:
                held = max(held, len(rest))
        # (next-44: a call after a colon, mid-line: "아래 도구를 사용하겠습니다: tabcat_change_settings(theme='dark')", "bibcat: bibcat(ids=[…])")
        for c in re.finditer(r':[ \t]*', line):
            if c.start() < lead or line[max(0, c.start() - 4):c.start()] == 'call' or (c.end() < len(line) and line[c.end()] == '{'):
                continue
            at_, maybe = self._head(line[c.end():], done)
            if at_:
                return c.end(), 0
            if maybe:
                held = max(held, len(line) - c.end())
        if rest.startswith('['):  # (a line that begins a call in brackets, as `[make_file(content="…", format="pdf")]`, whole or not; without them, further on, it's told of)
            bare = rest[1:].lstrip()
            for n in self.names:
                if bare.startswith(f'{n}('):
                    if _python(rest, [n]) or re.match(rf'{n}\(\s*\w+\s*=', bare):
                        return lead, 0
                    held = max(held, len(rest)) if not done else held
                elif bare and f'{n}('.startswith(bare):
                    held = max(held, len(rest)) if not done else held
        code, i = False, 0
        while i < len(line):
            if line[i] == '`':
                code = not code
            elif not code:
                if m := TOKEN.match(line, i):
                    return i, 0
                if line[i] in '<[' and any(t.startswith(line[i:]) for t in TOKENS):
                    held = max(held, len(line) - i)
                    break
            i += 1
        return None, held

    def call(self, tools) -> tuple[str, dict] | None:
        """(the tool, what it's given), read for certain; else None"""
        s = self._norm(self.raw.strip())
        if m := re.match(r'(`{3,}|~{3,})[\w-]*[ \t]*\n', s):  # (a code block's call: what's in it)
            s = s[m.end():].split(m.group(1), 1)[0].strip()
        s = re.sub(r'\A`?tool_code`?\s*', '', s)  # (next-47: gemma's own form, the call in print(…))
        if (m := re.fullmatch(r'print\((.*)\)\s*', s, re.S)):
            s = m.group(1).strip()
        if (m := re.fullmatch(r'skill\s*:\s*([\w.-]+(?::[\w.-]+)?)', s)) and any(t.name == 'skill' for t in tools):
            return 'skill', {'name': m.group(1)}
        if s.startswith('<execute_tool>'):  # (what it wrote after the call's end isn't the call's)
            s = s[len('<execute_tool>'):].split('</execute_tool>', 1)[0].strip()
        got = _native(s) or _json(s) or _python(s, self.names) or _bracket(s) or _loose(s, self.names) or _loose(s, self.names, CALL_END_SOON)
        t = next((t for t in tools if got and t.name == got[0]), None)
        if not t:
            return None
        for k in ('text', 'body'):  # (a file's text as "text" or "body", where the tool takes "content": its content)
            if k in got[1] and k not in t.params and 'content' in t.params and 'content' not in got[1]:
                got = got[0], {('content' if x == k else x): v for x, v in got[1].items()}
        need = t.spec()['function']['parameters'].get('required') or []
        if any(k not in t.params for k in got[1]) or any(k not in got[1] for k in need):
            return None
        return got


FENCE = re.compile(r'(`{3,}|~{3,})[\w-]*')
BRACKET = re.compile(r'\[\s*tool[ _]?call\s*:\s*`?(\w+)`?\s*\]', re.I)
BRACKET_BEGUN = re.compile(r'\[\s*(t(o(o(l([ _]?(c(a(l(l\s*(:\s*`?\w*`?\s*)?)?)?)?)?)?)?)?)?)?\Z', re.I)


def _bracket(s: str) -> tuple[str, dict] | None:
    """"[Tool Call: name] {json}", the arguments whole JSON after it (or none at all)"""
    m = BRACKET.match(s)
    if not m:
        return None
    rest = s[m.end():].strip().strip('`').strip()
    if rest.startswith('json'):
        rest = rest[4:].strip()
    if not rest:
        return m.group(1), {}
    try:
        x = json.loads(rest)
    except ValueError:
        return None
    if isinstance(x, dict) and isinstance(x.get('arguments'), dict) and set(x) <= {'name', 'arguments'}:
        x = x['arguments']
    return (m.group(1), x) if isinstance(x, dict) else None


def _native(s: str) -> tuple[str, dict] | None:
    m = re.fullmatch(r'(?:<\|tool_call>)?\s*(?:call:)?(\w+)\{(.*)\}\s*(?:<tool_call\|>)?\s*(?:<\|tool_response>)?', s, re.S)
    if not m or 'call:' in m.group(2):
        return None
    args, at, body = {}, 0, m.group(2)
    while at < len(body):
        p = PAIR.match(body, at)
        if not p or p.group(1) in args or (p.group(4) == ',' and p.end() == len(body)):
            return None
        args[p.group(1)] = p.group(2) if p.group(2) is not None else p.group(3) if p.group(3) not in ('true', 'false') else p.group(3) == 'true'
        at = p.end()
    return m.group(1), args


NAME_KEYS = ('tool_name', 'name', 'tool', 'function')
ARGS_KEYS = ('params', 'arguments', 'parameters', 'args')
HEAD = re.compile(r'\{"(' + '|'.join(NAME_KEYS) + r')":"(\w+)","(' + '|'.join(ARGS_KEYS) + r')":')  # (with no spaces: a call's beginning)
JSON_HOLD = 400  # (characters of JSON held at most before it's known whether it's a call (its beginning is short))


def _jsonish(line: str) -> bool:
    """A code block's first line (or the beginning of one) that may hold JSON: ```json, or a bare ```"""
    m = re.fullmatch(r'\s*(`{1,}|~{1,})[ \t]*(\w*)[ \t]*\n?', line)
    return bool(m) and 'json'.startswith(m.group(2).lower())


def _json(s: str) -> tuple[str, dict] | None:
    """The call as JSON, its first of all (what comes after it isn't the call's), read leniently (loose_json)"""
    m = re.match(r'(?:<tool_call>)?\s*(?=\{)', s)
    got = loose_json(s, m.end()) if m else None
    return _called(got[0])[:2] if got and _called(got[0]) else None


def _called(x) -> tuple[str, dict, str] | None:
    """(the tool, what it's given, the key that named it) of JSON that is a call; None: it isn't one"""
    if not isinstance(x, dict):
        return None
    k = next((k for k in NAME_KEYS if isinstance(x.get(k), str)), None)
    a = next((x[a] for a in ARGS_KEYS if a in x), None)
    if isinstance(a, str):  # ("arguments": "{\"query\": …}", as OpenAI sends them)
        a = (loose_json(a) or (None,))[0]
    return (x[k], a, k) if k and re.fullmatch(r'\w+', x[k]) and isinstance(a, dict) else None


def json_calls(text: str) -> list[tuple[int, int, str, dict, str]]:
    """Each call written as JSON in text (at a line's start, or a ```json or bare ``` code block's first line), read as `call` reads
    one: (where it begins, where it ends (past its code block's end), the tool, what it's given, the key that named it). makefile.prose
    takes them out of an answer saved as a file"""
    out, at = [], 0
    for m in re.finditer(r'^[ \t]*(?:(`{3,}|~{3,})[ \t]*(?:json)?[ \t]*\n[ \t]*)?(?=\{)', text, re.M | re.I):
        if m.start() < at:
            continue
        end_ = len(text)
        if m.group(1) and (e := re.compile(r'^[ \t]*' + re.escape(m.group(1)) + r'[ \t]*$', re.M).search(text, m.end())):
            end_ = e.start()
        got = loose_json(text[:end_], m.end())
        c = _called(got[0]) if got else None
        if not c:
            continue
        stop = got[1]
        if m.group(1):
            stop = e.end() if end_ < len(text) else stop
        out.append((m.start(), stop, *c))
        at = stop
    return out


JSON_ESCAPES = {'n': '\n', 't': '\t', 'r': '', '"': '"', '\\': '\\', '/': '/', 'b': '\b', 'f': '\f', "'": "'"}
JSON_WORD = re.compile(r'-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null')
JSON_WORDS = {'true': True, 'false': False, 'null': None}


def loose_json(s: str, at: int = 0) -> tuple[object, int] | None:
    """JSON as a small model writes it (next-40-leaked), read leniently: a backslash before what JSON doesn't escape kept (LaTeX's \\sim),
    lines inside strings, a quote inside a string left unescaped (a quote ends it only where a comma and what comes next, a closing
    bracket, a colon after a key, or the end come after it), and closing brackets left out at its end or before words after it.
    (the value, where it ends in s); None: it can't be read so"""
    try:
        return _jv(s, at)
    except RecursionError:
        return None


def _ws(s: str, i: int) -> int:
    while i < len(s) and s[i] in ' \t\r\n':
        i += 1
    return i


def _jv(s: str, i: int, key: bool = False):
    i = _ws(s, i)
    if i >= len(s):
        return None
    if s[i] == '{':
        out, i = {}, i + 1
        while True:
            i = _ws(s, i)
            if i >= len(s) or s[i] == '}':
                return out, min(i + 1, len(s))
            if out:
                if s[i] != ',':
                    return out, i  # (its closing brace left out, words after it)
                i = _ws(s, i + 1)
                if i < len(s) and s[i] == '}':
                    return out, i + 1
            if i >= len(s) or s[i] != '"':
                return (out, i) if out else None
            k = _jv(s, i, key=True)
            if not k:
                return None
            i = _ws(s, k[1])
            if i >= len(s) or s[i] != ':':
                return None
            v = _jv(s, i + 1)
            if not v:
                return None
            out[k[0]], i = v
    if s[i] == '[':
        out, i = [], i + 1
        while True:
            i = _ws(s, i)
            if i >= len(s) or s[i] == ']':
                return out, min(i + 1, len(s))
            if out:
                if s[i] != ',':
                    return out, i
                i = _ws(s, i + 1)
                if i < len(s) and s[i] == ']':
                    return out, i + 1
            v = _jv(s, i)
            if not v:
                return None
            out.append(v[0])
            i = v[1]
    if s[i] == '"':
        j, out, last = i + 1, [], None
        while j < len(s):
            c = s[j]
            if c == '\\' and j + 1 < len(s):
                n = s[j + 1]
                if n == 'u' and re.fullmatch(r'[0-9a-fA-F]{4}', s[j + 2:j + 6]):
                    out.append(chr(int(s[j + 2:j + 6], 16)))
                    j += 6
                    continue
                out.append(JSON_ESCAPES.get(n, c + n))
                j += 2
                continue
            if c == '"':
                after = _ws(s, j + 1)
                nxt = s[after:after + 1]
                if after >= len(s) or (nxt == ':' if key else (nxt in '}]' or nxt == ',' and (k := _ws(s, after + 1)) < len(s) and s[k] in '"}]{[' or nxt == ',' and _ws(s, after + 1) >= len(s))):
                    return _text(out), j + 1
                if last is None and re.match(r'[ \t]*\n', s[j + 1:]):
                    last = (len(out), j + 1)  # (where it may end, its brackets left out after it)
            out.append(c)
            j += 1
        return (_text(out[:last[0]]), last[1]) if last and not key else None
    if m := JSON_WORD.match(s, i):
        w = m.group(0)
        return (JSON_WORDS[w] if w in JSON_WORDS else float(w) if re.search(r'[.eE]', w) else int(w)), m.end()
    return None


def _text(chars: list) -> str:
    t = ''.join(chars)
    try:
        return t.encode('utf-16', 'surrogatepass').decode('utf-16')
    except UnicodeError:
        return t


def _python(s: str, names) -> tuple[str, dict] | None:
    """`remember(fact="…", instead_of="")` as the first line, in backquotes or not; or `pdfcat_list_files()`, nothing given (task 57, s1 2: a panel's whole answer)"""
    line = s.split('\n')[0].strip().strip('`').strip()
    line = line[1:-1].strip() if line.startswith('[') and line.endswith(']') else line
    if not any(line.startswith(f'{n}(') for n in names) or not line.endswith(')'):
        return None
    try:
        with warnings.catch_warnings():  # (LaTeX's "\sim" in a string)
            warnings.simplefilter('ignore')
            e = ast.parse(line, mode='eval').body
    except (SyntaxError, ValueError):
        return None
    # (with nothing given too: "bibcat_outline()" as the whole answer, which quiet.py then showed as "bibcat" (task 57, gemma4:e4b))
    if not isinstance(e, ast.Call) or not isinstance(e.func, ast.Name) or e.args or not all(k.arg for k in e.keywords):
        return None
    # (plain values, and lists or objects of them: "bibcat_check(ids=['a', 'b'])" (next-44))
    try:
        got = {k.arg: ast.literal_eval(k.value) for k in e.keywords}
    except (ValueError, TypeError, SyntaxError, RecursionError):
        return None
    if not all(isinstance(v, (str, int, float, bool, list, dict, type(None))) for v in got.values()):
        return None
    return e.func.id, {k: v for k, v in got.items() if v is not None}


def loose_span(s: str, name: str = 'make_file') -> tuple[str, dict, int] | None:
    """s beginning with a call of `name` printed as words, read as `call` reads one leniently: (the tool, what it's given, where in s the
    call ends); None: it can't be read so. makefile.prose uses it to take such calls out of an answer saved as a file"""
    return _loose(s, [name], span=True) or _loose(s, [name], CALL_END_SOON, span=True)


ESCAPES = {'n': '\n', 't': '\t', 'r': '', '"': '"', "'": "'", '\\': '\\'}
NEXT_ARG = re.compile(r'\s*,\s*\w+\s*=')
CALL_END = re.compile(r'\s*,?\s*\)\s*\]?[ \t]*(?:`{1,3}[ \t]*)?(?:\n|\Z)')
CALL_END_SOON = re.compile(r'\s*,?\s*\)\s*\]?`{0,3}(?=\s|\Z)')  # (words after it on its line: read so only when it can't be read with the call ending its line)


def _loose(s: str, names, ends=CALL_END, span: bool = False) -> tuple | None:
    """A Python-like call as a small model writes one out, read leniently (task 57 A): `[make_file(name="…", format="pdf", content="…", folder="")`, its
    closing bracket missing, its strings over many lines or with quotes inside them unescaped ("…귀 논문 "LoRA"을…"). A quote ends a string only
    where the next argument or the call's end comes after it; `\\n` and the like are read as Python reads them, any other backslash kept (LaTeX's).
    Only the first call; what comes after it isn't the call's. Keyword arguments only: strings, numbers, true/false. `span`: where in s it
    ends (past its ")") as a third (makefile.prose takes such calls out of an answer saved as a file)"""
    m = re.match(r'\[?\s*(\w+)\(', s)
    if not m or m.group(1) not in names:
        return None
    args, at = {}, m.end()
    while True:
        if e := re.match(r'\s*\)', s[at:]):
            return None if not args else (m.group(1), args, at + e.end()) if span else (m.group(1), args)
        k = re.match(r'\s*,?\s*(\w+)\s*=\s*', s[at:])
        if not k or k.group(1) in args:
            return None
        at += k.end()
        if s[at:at + 1] in ('"', "'"):
            q = s[at:at + 3] if s[at:at + 3] in ('"""', "'''") else s[at]
            i, out = at + len(q), []
            while True:
                if i >= len(s):
                    return None
                c = s[i]
                if c == '\\' and i + 1 < len(s):
                    out.append(ESCAPES.get(s[i + 1], c + s[i + 1]))
                    i += 2
                    continue
                if s.startswith(q, i) and (len(q) == 3 or NEXT_ARG.match(s, i + 1) or ends.match(s, i + 1)):
                    break
                out.append(c)
                i += 1
            args[k.group(1)] = ''.join(out)
            at = i + len(q)
        elif v := re.match(r'-?\d+(?:\.\d+)?|True|False|true|false|None|null', s[at:]):
            x = v.group(0)
            if x not in ('None', 'null'):
                args[k.group(1)] = x.lower() == 'true' if x.lower() in ('true', 'false') else float(x) if '.' in x else int(x)
            at += v.end()
        else:
            return None
        if not (NEXT_ARG.match(s, at) or ends.match(s, at) or re.match(r'\s*\)', s[at:])):
            return None
