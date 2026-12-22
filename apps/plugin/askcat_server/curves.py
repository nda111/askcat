"""A formula of x as a chart that can be played with: the model gives the formula as it would write it, and which of its letters can be changed; the chart's specification is made here. (Written out by a small model
itself, such a specification had its parts in the wrong places, or a slider that was only spoken of: .claude/tasks/18_handover_dev22.md)

What can be understood is, rather than sent back: told to mend a slip, a small model may only say sorry (tried on gemma4:e4b). A slider the formula has no use for is left out, and the model told what there is.

The formula is read by a parser of this file's, never evaluated as code: numbers, x, the letters named, + - * / ^, and the functions below."""
import itertools
import math
import re

TOKEN = re.compile(r'\s*(?:(\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+)|([A-Za-z_\u0370-\u03ff][A-Za-z_0-9\u0370-\u03ff]*)|(\*\*|[-+*/^(),])|(\S))')
ONE = {'sin': math.sin, 'cos': math.cos, 'tan': math.tan, 'asin': math.asin, 'acos': math.acos, 'atan': math.atan, 'exp': math.exp, 'sqrt': math.sqrt, 'abs': abs, 'floor': math.floor, 'ceil': math.ceil, 'log': math.log, 'round': round}
ALSO = {'ln': 'log', 'arcsin': 'asin', 'arccos': 'acos', 'arctan': 'atan'}
TWO = {'min': min, 'max': max, 'pow': pow}
FIXED = {'pi': ('PI', math.pi), 'π': ('PI', math.pi), 'e': ('E', math.e), 'g': ('9.81', 9.81)}
POINTS, SLIDERS, CURVES, DEEP = 240, 5, 4, 60


class Wrong(ValueError):
    pass


class _Reader:
    """(what's read is a tree: ('n', 2.0), ('v', 'x'), ('c', name, [args]), (op, a, b))"""

    def __init__(self, text: str, names: set):
        text = text.replace('Math.', '').replace('·', '*').replace('×', '*').replace('÷', '/').replace('−', '-').replace('²', '^2').replace('³', '^3')
        self.names, self.at, self.deep, self.tokens = names, 0, 0, []
        for m in TOKEN.finditer(text):
            if m.group(4):
                raise Wrong(f'"{m.group(4)}" is not understood in the formula')
            self.tokens.append(('n', float(m.group(1))) if m.group(1) else ('w', m.group(2)) if m.group(2) else ('o', '^' if m.group(3) == '**' else m.group(3)))

    def peek(self):
        return self.tokens[self.at] if self.at < len(self.tokens) else (None, None)

    def take(self, op: str) -> bool:
        if self.peek() == ('o', op):
            self.at += 1
            return True
        return False

    def whole(self):
        if not self.tokens:
            raise Wrong('there is no formula')
        t = self.sum()
        if self.at < len(self.tokens):
            raise Wrong(f'"{self.peek()[1]}" is not understood in the formula')
        return t

    def sum(self):
        self.deep += 1
        if self.deep > DEEP:
            raise Wrong('the formula is too deep')
        t = self.product()
        while self.peek() in (('o', '+'), ('o', '-')):
            op = self.peek()[1]; self.at += 1
            t = (op, t, self.product())
        self.deep -= 1
        return t

    def product(self):
        t = self.signed()
        while True:
            if self.take('*'):
                t = ('*', t, self.signed())
            elif self.take('/'):
                t = ('/', t, self.signed())
            elif self.peek()[0] in ('n', 'w') or self.peek() == ('o', '('):  # (2x, a sin(x))
                t = ('*', t, self.power())
            else:
                return t

    def signed(self):
        n = 0
        while self.peek() in (('o', '-'), ('o', '+')):
            n += self.peek()[1] == '-'; self.at += 1
        t = self.power()
        return ('-', ('n', 0.0), t) if n % 2 else t

    def power(self):
        t = self.atom()
        return ('^', t, self.signed()) if self.take('^') else t

    def atom(self):
        kind, x = self.peek()
        self.at += 1
        if kind == 'n':
            return 'n', x
        if (kind, x) == ('o', '('):
            t = self.sum()
            if not self.take(')'):
                raise Wrong('a ")" is missing in the formula')
            return t
        if kind != 'w':
            raise Wrong('the formula is not whole')
        f = ALSO.get(x, x)
        if x not in self.names and x != 'x' and (f in ONE or f in TWO or f in ('log10', 'log2')) and self.take('('):
            args = [self.sum()]
            while self.take(','):
                args.append(self.sum())
            if not self.take(')'):
                raise Wrong('a ")" is missing in the formula')
            if f in ('log10', 'log2') and len(args) == 1:
                return '/', ('c', 'log', args), ('c', 'log', [('n', float(f[3:]))])
            if f == 'log' and len(args) == 2:  # (of a base)
                return '/', ('c', 'log', args[:1]), ('c', 'log', args[1:])
            if len(args) != (2 if f in TWO else 1):
                raise Wrong(f'{x}() is given {len(args)} values')
            return 'c', f, args
        if x in self.names or x == 'x':
            return 'v', x
        if x in FIXED:
            return 'k', x
        split = [c for c in x] if len(x) > 1 and all(c in self.names or c == 'x' for c in x) else None  # (ax, bx)
        if split:
            t = ('v', split[0])
            for c in split[1:]:
                t = ('*', t, ('v', c))
            return t
        raise Wrong(f'"{x}" in the formula is neither x, nor among the sliders, nor a function known here: give it a slider, or put its value')


def _angles(t, name: str, within: bool = False) -> bool | None:
    """Whether a letter is only ever an angle (by itself, or times a number, in sin, cos or tan); None: it isn't there"""
    if t[0] == 'v':
        return within if t[1] == name else None
    if t[0] in ('n', 'k'):
        return None
    parts = t[2] if t[0] == 'c' else t[1:]
    inside = t[0] == 'c' and t[1] in ('sin', 'cos', 'tan') and "('v', 'x')" not in repr(parts)
    got = [g for p in parts if (g := _angles(p, name, inside or (within and t[0] in '*/'))) is not None]
    return all(got) if got else None


def _turned(t, names: set):
    """The formula with these letters in degrees, as their sliders have them"""
    if t[0] == 'v':
        return ('/', ('*', t, ('k', 'pi')), ('n', 180.0)) if t[1] in names else t
    if t[0] in ('n', 'k'):
        return t
    return ('c', t[1], [_turned(a, names) for a in t[2]]) if t[0] == 'c' else (t[0], _turned(t[1], names), _turned(t[2], names))


def _vega(t, names: dict) -> str:
    k = t[0]
    if k == 'n':
        return repr(t[1])
    if k == 'v':
        return 'datum.x' if t[1] == 'x' else names[t[1]]
    if k == 'k':
        return FIXED[t[1]][0]
    if k == 'c':
        return f"{t[1]}({', '.join(_vega(a, names) for a in t[2])})"
    a, b = _vega(t[1], names), _vega(t[2], names)
    return f'pow({a}, {b})' if k == '^' else f'({a} {k} {b})'


def _value(t, at: dict) -> float:
    k = t[0]
    if k == 'n':
        return t[1]
    if k == 'v':
        return at[t[1]]
    if k == 'k':
        return FIXED[t[1]][1]
    if k == 'c':
        return (ONE.get(t[1]) or TWO[t[1]])(*(_value(a, at) for a in t[2]))
    a, b = _value(t[1], at), _value(t[2], at)
    if k == '^':
        r = math.pow(a, b)
        return r
    return a + b if k == '+' else a - b if k == '-' else a * b if k == '*' else a / b


def _num(x, name: str, none=None) -> float:
    if x is None and none is not None:
        return none
    if isinstance(x, str):  # ("2*pi")
        try:
            x = _value(_Reader(x, set()).whole(), {})
        except (Wrong, ArithmeticError, ValueError, KeyError):
            raise Wrong(f'"{name}" is not a number') from None
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise Wrong(f'"{name}" is not a number')
    return float(x)


def _range(trees: list, lo: float, hi: float, sliders: list[dict]) -> list[float] | None:
    """The height to show: as the curve is, and as far as its sliders take it, so that moving one moves the curve and not the numbers beside it. Not all of what runs away"""
    def seen(at):
        out = []
        for n in range(61):
            for t in trees:
                try:
                    y = _value(t, {**at, 'x': lo + (hi - lo) * n / 60})
                except (ArithmeticError, ValueError):
                    continue
                if isinstance(y, (int, float)) and math.isfinite(y):
                    out.append(y)
        return out
    now = {s['name']: s['value'] for s in sliders}
    mine = sorted(seen(now))
    if not mine:
        return None
    cut = len(mine) // 50 if len(mine) > 100 else 0
    low, high = mine[cut], mine[-1 - cut]
    if len(sliders) == 0 and cut and (mine[-1] - mine[0]) < 4 * (high - low or 1):
        low, high = mine[0], mine[-1]
    tall = (high - low) or abs(high) or 1.0
    for at in itertools.islice(itertools.product(*((s['min'], s['value'], s['max']) for s in sliders)), 81):
        all_ = seen(dict(zip((s['name'] for s in sliders), at)))
        if all_:
            low, high = max(min(low, *all_), low - 3 * tall) if len(all_) > 1 else low, min(max(high, *all_), high + 3 * tall) if len(all_) > 1 else high
    return None if low == high else [low, high]


def spec(formula, lo=None, hi=None, sliders=None, alt: str = '', x_name: str = '', y_name: str = '') -> dict:
    """The Vega-Lite specification of it; Wrong, with what to mend, for the model"""
    if isinstance(sliders, dict):
        sliders = [{'name': k, **(v if isinstance(v, dict) else {'value': v})} for k, v in sliders.items()]
    mine = []
    for s in (sliders if isinstance(sliders, list) else []):
        if isinstance(s, dict) and str(s.get('name')).strip() == 'x':  # (x runs along the chart already)
            continue
        if not isinstance(s, dict) or not isinstance(s.get('name'), str) or not re.fullmatch(r'[A-Za-z_\u0370-\u03ff][A-Za-z_0-9\u0370-\u03ff]{0,20}', s['name'].strip()):
            raise Wrong('a slider needs a "name", as the formula has it')
        a, b = _num(s.get('min'), 'min', 0.0), _num(s.get('max'), 'max', 10.0)
        if not a < b:
            raise Wrong(f'the slider "{s["name"]}" has its "min" above its "max"')
        v = min(b, max(a, _num(s.get('value'), 'value', (a + b) / 2)))
        label = ' '.join(str(s.get('label') or '').split())[:50]
        step = _num(s.get('step'), 'step', 0.0)
        mine.append({'name': s['name'].strip(), 'min': a, 'max': b, 'value': v, 'label': label or s['name'].strip(), 'step': step if 0 < step <= (b - a) / 2 else 0})
    mine = list({s['name']: s for s in mine}.values())
    given = formula if isinstance(formula, list) else str(formula or '').split(';')
    texts = [re.sub(r'^\s*[A-Za-z_\u0370-\u03ff]\w*\s*(?:\([^()=]*\))?\s*=\s*', '', str(f)).strip() for f in given if str(f).strip()][:CURVES]
    names = {s['name'] for s in mine}
    # (a formula of t, or of another letter: that's what runs along the chart)
    words = {w for f in texts for w in re.findall(r'[A-Za-z_\u0370-\u03ff][A-Za-z_0-9\u0370-\u03ff]*', f)}
    other = [w for w in words if w != 'x' and w not in names and not all(c == 'x' or c in names for c in w) and w not in FIXED and w not in ONE and w not in TWO and w not in ALSO and w not in ('log10', 'log2', 'Math')]
    if 'x' not in words and len(other) == 1 and len(other[0]) <= 5:
        texts = [re.sub(rf'(?<![A-Za-z_0-9]){re.escape(other[0])}(?![A-Za-z_0-9])', 'x', f) for f in texts]
        x_name = x_name or other[0]
    elif 0 < len(other) <= 2 and all(len(w) <= 5 and not re.search(rf'{re.escape(w)}\s*\(', f) for w in other for f in texts):
        # (a letter left with no value: one more to change, beginning at 1)
        mine += [{'name': w, 'min': 0.0, 'max': 5.0, 'value': 1.0, 'label': w, 'step': 0} for w in sorted(other)]
        names |= set(other)
    trees = [_Reader(f[:400], names).whole() for f in texts]
    if not trees:
        raise Wrong('there is no formula')
    used = set(re.findall(r"'v', '([^']+)'", repr(trees)))
    mine = [s for s in mine if s['name'] in used][:SLIDERS + 1]
    if len(mine) > SLIDERS:
        raise Wrong(f'at most {SLIDERS} sliders: put the values of the others')
    # (a slider of an angle that goes to 90 is in degrees, whatever sin takes)
    turned = {s['name'] for s in mine if s['max'] >= 30 and all(_angles(t, s['name']) in (True, None) for t in trees)}
    trees = [_turned(t, turned) for t in trees]
    lo, hi = _num(lo, 'from', -10.0), _num(hi, 'to', 10.0)
    if not lo < hi:
        raise Wrong('"from" is not below "to"')
    names = {s['name']: f'p{n}' for n, s in enumerate(mine)}
    height = _range(trees, lo, hi, mine)
    if height is None and not any(_finite(t, lo, hi, mine) for t in trees):
        raise Wrong('the formula has no value there')
    out = {'description': alt} if alt else {}
    if mine:
        out['params'] = [{'name': names[s['name']], 'value': s['value'], 'bind': {'input': 'range', 'min': s['min'], 'max': s['max'], 'step': s['step'] or _step(s['max'] - s['min']), 'name': s['label']}} for s in mine]
    ys = [f'y{n}' for n in range(len(trees))] if len(trees) > 1 else ['y']
    out['data'] = {'sequence': {'start': lo, 'stop': hi + (hi - lo) / POINTS / 2, 'step': (hi - lo) / POINTS, 'as': 'x'}}
    out['transform'] = [{'calculate': _vega(t, names), 'as': y} for t, y in zip(trees, ys)]
    if len(trees) > 1:
        out['transform'] += [{'fold': ys, 'as': ['of', 'y']}, {'calculate': ' : '.join(f"datum.of === '{y}' ? {_quoted(f)}" for y, f in zip(ys, texts)) + " : ''", 'as': 'formula'}]
    out['transform'].append({'filter': 'isValid(datum.y) && isFinite(datum.y)'})
    out['mark'] = {'type': 'line', 'clip': True}
    out['encoding'] = {'x': {'field': 'x', 'type': 'quantitative', 'title': x_name or 'x', 'scale': {'nice': False}}, 'y': {'field': 'y', 'type': 'quantitative', 'title': y_name or 'y', **({'scale': {'domain': height}} if height else {})},
                       **({'color': {'field': 'formula', 'type': 'nominal', 'title': None}} if len(trees) > 1 else {})}
    return out


def _finite(t, lo, hi, sliders) -> bool:
    for n in range(61):
        try:
            if math.isfinite(_value(t, {**{s['name']: s['value'] for s in sliders}, 'x': lo + (hi - lo) * n / 60})):
                return True
        except (ArithmeticError, ValueError, TypeError):
            pass
    return False


def _quoted(s: str) -> str:
    return "'" + re.sub(r"['\\\n\r]", ' ', s)[:60] + "'"


def _step(wide: float) -> float:
    """A step of about a hundredth, as a person would count"""
    x = wide / 100
    ten = 10 ** math.floor(math.log10(x))
    return round(next(k * ten for k in (1, 2, 5, 10) if k * ten >= x * 0.999), 12)
