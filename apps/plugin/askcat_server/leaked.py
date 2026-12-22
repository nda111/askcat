"""A tool's call that a model wrote out as words. A small model now and then writes its own call format a little wrong, and its server (Ollama) lets it through as text: "call:read_page{page:<|"|>1<|"|>}<tool_call|>", or
a lone "<|tool_response>". It's the model's way of calling, not an answer: it's held back as it's written, so nobody sees it, and it goes nowhere else.

Only where a call would stand counts:
- a special token of the model's (TOKENS), outside of code;
- `call:<a tool offered>{` at the beginning of a line, outside of code;
- `<a tool offered>(name="…")`, in backquotes or not, `<a tool offered>{name:`, or the call as JSON, as the very first of what it writes.
In a code block, or in backquotes further on, it's the model telling of such a thing; and where the person's message speaks of it (`spoken_of`), nothing is held back at all.

What's read of one (`call`) is for certain or not at all: one call, whole, of a tool offered, with the names it takes and all it needs."""
import ast
import json
import re

TOKENS = ('<|tool_call>', '<tool_call|>', '<|tool_response>', '<tool_response|>', '<|"|>', '<tool_call>', '</tool_call>', '<tool_response>', '[TOOL_CALLS]')
TOKEN = re.compile('|'.join(map(re.escape, TOKENS)))
SPOKEN = re.compile(r'(tool|function)[ _-]?(call|respon|use)|call:|<\|?/?tool|\[TOOL_|(도구|함수|툴) ?(호출|콜|사용)|호출 ?(형식|문법|예)|ツール|工具调用', re.I)
QUOTE = '<|"|>'
PAIR = re.compile(r'\s*(\w+)\s*:\s*(?:' + re.escape(QUOTE) + r'(.*?)' + re.escape(QUOTE) + r'|(-?\d+(?:\.\d+)?|true|false))\s*(,|$)', re.S)


def spoken_of(asked: str) -> bool:
    """The person's own message is about such calls: what the model writes of them is its answer"""
    return bool(SPOKEN.search(asked or ''))


class Leaked:
    """One round's words as they come. `feed` gives what may be shown; `end`, the rest of it. `found`: there was a call among them"""

    def __init__(self, names, off: bool = False):
        self.names, self.off = list(names), off
        self.line, self.let, self.fence, self.begun = '', 0, '', False  # (the line being written, how much of it is let out, the code block it's in, something written before it)
        self.found, self.raw = False, ''

    def feed(self, more: str) -> str:
        if self.off:
            return more
        out = ''
        for piece in re.split(r'(\n)', more):
            if self.found:
                self.raw += piece
            elif piece == '\n':
                out += self._look(True)
                if not self.found:
                    self._over()
                    out += '\n'
                else:
                    self.raw += '\n'
            elif piece:
                self.line += piece
                out += self._look(False)
        return out

    def end(self) -> str:
        return '' if self.off or self.found else self._look(True)

    def _over(self):
        s = self.line.strip()
        if m := re.match(r'(`{3,}|~{3,})', s):
            self.fence = m.group(1) if not self.fence else '' if s.startswith(self.fence) else self.fence
        self.begun = self.begun or bool(s)
        self.line, self.let = '', 0

    def _out(self, to: int) -> str:
        out, self.let = self.line[self.let:to], max(self.let, to)
        return out

    def _look(self, done: bool) -> str:
        """What of the line may go out now. `done`: no more of it comes"""
        line = self.line
        if self.fence or line.lstrip().startswith(('```', '~~~')):
            return self._out(len(line))
        at, held = self._at(line, done)
        if at is not None:
            out = self._out(at)
            self.found, self.raw = True, line[at:]
            return out
        return self._out(len(line) if done else max(self.let, len(line) - held))

    def _at(self, line: str, done: bool) -> tuple[int | None, int]:
        """(where a call begins in this line, or None; how many letters of its end might be the beginning of one)"""
        lead = len(line) - len(line.lstrip())
        rest, held = line[lead:], 0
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
                        if _python(rest, [n]):
                            return lead, 0
                        held = len(rest)  # (not whole yet)
                    elif f'{n}('.startswith(bare):
                        held = len(rest)
            if rest.startswith('{'):
                if (m := re.match(r'\{\s*"name"\s*:\s*"(\w*)("?)', rest)):
                    if m.group(2) and m.group(1) in self.names and re.match(r'\{\s*"name"\s*:\s*"\w+"\s*,\s*"(arguments|parameters)"', rest):
                        return lead, 0
                    if (m.group(1) in self.names if m.group(2) else any(n.startswith(m.group(1)) for n in self.names)) and len(rest) < 90:
                        held = len(rest)
                elif len(rest) < 20 and '{"name":"'.startswith(re.sub(r'\s', '', rest)):
                    held = len(rest)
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
        s = self.raw.strip()
        got = _native(s) or _json(s) or _python(s, self.names)
        t = next((t for t in tools if got and t.name == got[0]), None)
        if not t:
            return None
        need = t.spec()['function']['parameters'].get('required') or []
        if any(k not in t.params for k in got[1]) or any(k not in got[1] for k in need):
            return None
        return got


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


def _json(s: str) -> tuple[str, dict] | None:
    m = re.fullmatch(r'(?:<tool_call>)?\s*(\{.*\})\s*(?:</tool_call>)?', s, re.S)
    try:
        x = json.loads(m.group(1)) if m else None
    except ValueError:
        return None
    if not isinstance(x, dict) or not isinstance(x.get('name'), str):
        return None
    args = x.get('arguments', x.get('parameters'))
    return (x['name'], args) if isinstance(args, dict) else None


def _python(s: str, names) -> tuple[str, dict] | None:
    """`remember(fact="…", instead_of="")` as the first line, in backquotes or not"""
    line = s.split('\n')[0].strip().strip('`').strip()
    if not any(line.startswith(f'{n}(') for n in names) or not line.endswith(')'):
        return None
    try:
        e = ast.parse(line, mode='eval').body
    except (SyntaxError, ValueError):
        return None
    if not isinstance(e, ast.Call) or not isinstance(e.func, ast.Name) or e.args or not e.keywords or not all(k.arg and isinstance(k.value, ast.Constant) for k in e.keywords):
        return None
    return e.func.id, {k.arg: k.value.value for k in e.keywords if k.value.value is not None}
