"""What an answer shows among its words: pictures and files askcat made for it, and charts and figures the model wrote as code, which the page draws.

They're in the words themselves, where they were made, so they're kept, synced, copied and found as the words are:
- a file: a line `![what it is](askcat:<node>)`, with the file in the turn's `files` as any of askcat's own (made.py, the trash and the Library go by that).
- a figure: a fenced block, ```vega-lite show:<id> or ```svg show:<id>, with the id in the turn's `figures`.
A model can write such a line or block by itself, or copy one from a page. So the page draws a file only if it's in that same turn's `files`, and a figure only if its id is in that same turn's `figures`:
an id is made here by chance, as the tool runs, and is told to nobody but the turn. Anything else stays words, or code.

Told to the model later, what was made is the call of a tool and what came of it, as it was (`history`): put in its words as a line, a small model copies the line instead of calling the tool."""
import json
import re
import secrets

from . import curves, three

CONTROLS = ('range', 'select', 'radio', 'checkbox')
FENCE = {'chart': 'vega-lite', 'svg': 'svg', '3d': 'plotly-3d'}
MOST, LONG, WRONG, POINTS = 4, 100_000, 2, 5000   # (an answer's figures, at most; a figure's letters; how often one that's wrong is given back; a plotted function's points)
MARK = re.compile(r'^!\[([^\]\n]*)\]\(askcat:([A-Za-z0-9_-]{1,64})\)[ \t]*$', re.M)
BLOCK = re.compile(r'^(`{3,})(vega-lite|svg|plotly-3d) show:([0-9a-f]{12})[ \t]*\n(.*?)\n\1[ \t]*$', re.M | re.S)


def _line(text, most=200) -> str:
    return re.sub(r'[\[\]()`<>\\]', '', ' '.join(str(text or '').split()))[:most].strip()


def _caption(text, most=200) -> str:
    """A chart's caption, inside its own data: its brackets kept, as in "sin(x)" (as words it goes through _line)"""
    return re.sub(r'[`<>\\]', '', ' '.join(str(text or '').split()))[:most].strip()


class Shown:
    """One answer's"""

    def __init__(self, changed=lambda: None):
        self.changed, self.files, self.figures, self.now, self.wrong, self.undrawn = changed, [], [], {}, 0, ''
        self._put: list[str] = []

    def file(self, node: dict, alt: str = '', tool: str = 'draw_picture', args: dict | None = None, chars: int | None = None):
        """A file of askcat's own, at this point of the answer. (`node`: as the storage has it.) `tool`, `args`: the call that made it, as the model is told of it later; by itself, a picture drawn from `alt`.
        `chars`: how many characters of text it has (make_file's: the model is told so after, with the answer)"""
        call = {'tool': tool, **({'args': args} if args and len(json.dumps(args, ensure_ascii=False)) <= 4000 else {}), **({'chars': chars} if isinstance(chars, int) else {})} if tool != 'draw_picture' else {}
        if not any(f['node'] == node['id'] for f in self.files):
            self.files.append({'node': node['id'], 'name': node['name'], 'type': node.get('type') or '', 'size': node.get('size') or 0, 'own': True, **call})
        self._put.append(f"![{_line(alt) or _line(node['name'])}](askcat:{node['id']})")
        self.changed()

    def figure(self, kind: str, code: str) -> str:
        """Code the page draws, at this point of the answer. Its id"""
        fid = secrets.token_hex(6)
        ticks = '`' * max(3, 1 + max((len(x) for x in re.findall('`+', code)), default=0))
        self.figures.append(fid)
        self._put.append(f'{ticks}{FENCE[kind]} show:{fid}\n{code.strip()}\n{ticks}')
        self.changed()
        return fid

    def doing(self, id: str, what: str = '', **more):
        """What's under way, for the page to say while it is (`what` empty: over)"""
        if what:
            self.now[id] = {'what': what, **more}
        else:
            self.now.pop(id, None)
        self.changed()

    def failed(self, why: str):
        """Something asked for couldn't be made: told to the person by the page, whatever the model says of it"""
        self.undrawn = why[:300]
        self.changed()

    def verbatim(self, text: str, kind: str = '') -> bool:
        """A tool's text, at this point of the answer, exactly as the tool gave it, as a code block (task 55, 22: BibTeX retyped by the model
        came out other than bibcat's). Once for the same text. Whether it was put"""
        text = str(text or '').strip('\n')
        if not text or text in getattr(self, '_verbatim', ()):
            return False
        self._verbatim = (*getattr(self, '_verbatim', ()), text)
        ticks = '`' * max(3, 1 + max((len(x) for x in re.findall('`+', text)), default=0))
        self._put.append(f'{ticks}{re.sub(r"[^a-z0-9-]", "", kind.lower())}\n{text}\n{ticks}')
        self.changed()
        return True

    def placed(self) -> str:
        """What has been put there since it was last asked, for the answer's words"""
        out, self._put = self._put, []
        return '\n\n'.join(out) + '\n\n' if out else ''

    def told(self) -> dict:
        return {'files': self.files, 'figures': self.figures, 'doing': list(self.now.values()), 'undrawn': self.undrawn}


class Unretyped:
    """A model's words, without BibTeX of its own once bibcat's export is shown in the answer (task 57, N5: told only the keys, gemma4:e4b
    still wrote entries again after the shown block, flattened, cut short or made up from what bibcat_find gave). Line by line: a ```bibtex
    block, or an entry from its "@type{" line to the brace that closes it"""
    ENTRY = re.compile(r'^\s*\S{0,80}?@[A-Za-z]+\s*[{(]')
    FENCE = re.compile(r'^\s*`{3,}\s*(bibtex|bib|latex|tex)?\s*$', re.I)

    def __init__(self):
        self.on, self.held, self.depth, self.fenced, self.tail = False, '', 0, False, ''

    def placed(self, text: str):
        if re.search(r'^`{3,}bibtex$', text or '', re.M):
            self.on = True

    def _line(self, line: str) -> str:
        if self.fenced:
            if self.FENCE.match(line) and not re.search(r'bib|tex', line, re.I):
                self.fenced = False
            return ''
        if self.depth > 0:
            self.depth = max(0, self.depth + line.count('{') - line.count('}'))
            return ''
        if m := self.FENCE.match(line):
            if m.group(1):
                self.fenced = True
                return ''
        if self.ENTRY.match(line):
            self.depth = max(0, line.count('{') - line.count('}'))
            return ''
        return line

    def feed(self, more: str, last: bool = False) -> str:
        if not self.on:
            return more
        self.held += more
        *lines, self.held = self.held.split('\n')
        out = ''.join(self._line(x + '\n') for x in lines)
        if last:
            out += self._line(self.held)
            self.held = ''
        out = re.sub(r'\n{3,}', '\n\n', self.tail + out)[len(self.tail):]  # (one empty line at most where an entry was left out)
        self.tail = (self.tail + out)[-2:]
        return out


# ---------- the tools ----------
SAYS = {
    'draw_picture': '- draw_picture: the person asks you to draw, paint, make or change a picture of something: a scene, a person, an animal, a thing, a logo, art, a photo. Do it at once, without asking back.',
    'show_chart': '- show_chart: numbers to compare, a change over time, parts of a whole; or a chart or a graph of numbers is asked for, also when they say "draw" it.',
    'show_function': '- show_function: a formula of x to plot, or to play with by sliders: y = ..., a wave, growth, interest over the years, a curve; also when they say "draw" it.',
    'show_3d': '- show_3d: only what needs a third dimension: a function of two variables, z = f(x, y); points or a path in space; a shape or a solid. Anything flat is clearer with show_chart or show_function.',
    'show_figure': '- show_figure: a structure, a process, a cycle, geometry or a layout to explain; or a diagram, a flowchart or a figure is asked for, also when they say "draw" it; or an animation.',
}


def says(names) -> str:
    """How they're to be used, before the chat. Tried on gemma4:e4b (.claude/tasks/16_dev22.md): plain names, and what each is for side by side"""
    mine = [SAYS[n] for n in SAYS if n in names]
    if not mine:
        return ''
    draws = 'draw_picture' in names
    return ('You can put things to look at in your answer, with these tools. Pick by what is asked:\n' + '\n'.join(mine)
            + '\nUse none of them for anything else: not when pictures, drawing, art or apps for it are only talked about, when words, a text prompt, code or steps for doing it oneself are asked for, when a picture that is there is asked about, '
            'or when a sentence says it as well. Numbers come from this chat, a file or a page you read: say where from. Numbers you made up are examples: say so. The person sees what you show: do not repeat its code or its data'
            + (', and never say that you cannot make pictures or charts.' if draws else ', and never say that you cannot make charts. You cannot make other pictures here: say so if one is asked for.'))


def _spec(given) -> dict | str:
    """A Vega-Lite specification out of what the model gave, or what's wrong with it, for the model. (Small models put a bracket too many at its end: what's whole before it is it)"""
    if isinstance(given, str):
        try:
            given, _ = json.JSONDecoder().raw_decode(given.strip().removeprefix('```json').removeprefix('```vega-lite').lstrip())
        except ValueError as e:
            return f'it is not JSON ({e}). Only plain numbers and strings can be in it: for a formula of x, use show_function'
    if not isinstance(given, dict):
        return 'it is not a JSON object'
    # (its transform put inside its data, as small models do; a sequence with no name for what it counts)
    d = given.get('data')
    if isinstance(d, dict) and isinstance(d.get('transform'), list) and 'transform' not in given:
        given['transform'] = d.pop('transform')
    if isinstance(d, dict) and isinstance(d.get('sequence'), dict):
        d['sequence'].setdefault('as', 'x')
    if not any(k in given for k in ('mark', 'layer', 'hconcat', 'vconcat', 'concat', 'spec')):
        return 'it has no "mark"'

    def look(x):
        if isinstance(x, dict):
            # (what may be changed in it: the page lets nothing else through, whatever is said here)
            for q in x.get('params') if isinstance(x.get('params'), list) else ():
                b = q.get('bind') if isinstance(q, dict) else None
                for one in ([b] if isinstance(b, dict) and 'input' in b else b.values() if isinstance(b, dict) else ()):
                    if not isinstance(one, dict) or one.get('input') not in CONTROLS or 'element' in one:
                        return f'a "bind" can only be one of {", ".join(CONTROLS)}, with nothing else in the page named'
                    if one['input'] in ('select', 'radio') and not (isinstance(one.get('options'), list) and one['options']):
                        return f'a "bind" of "{one["input"]}" needs "options": [...]'
            d = x.get('data')
            if isinstance(d, dict) and isinstance(q := d.get('sequence'), dict):
                n = [q.get(k, 1 if k == 'step' else 0) for k in ('start', 'stop', 'step')]
                if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in n) or not n[2] or abs((n[1] - n[0]) / n[2]) > POINTS:
                    return f'its sequence has more than {POINTS} points, or is none'
            if isinstance(d, dict) and 'url' in d:
                return 'its data is at an address: put the numbers themselves in "data": {"values": [...]}'
            rows = d.get('values') if isinstance(d, dict) else None
            if isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows) and not x.get('transform'):
                names = {k for r in rows for k in r}
                for c, e in (x.get('encoding') or {}).items() if isinstance(x.get('encoding'), dict) else ():
                    f = e.get('field') if isinstance(e, dict) else None
                    if isinstance(f, str) and f.split('.')[0].split('[')[0].replace('\\', '') not in names and f not in names:
                        return f'"{c}" is of the field "{f}", which the data has not: it has {", ".join(sorted(names))}'
            return next((w for v in x.values() if (w := look(v))), None)
        return next((w for v in x if (w := look(v))), None) if isinstance(x, list) else None
    return look(given) or given


def _pick(spec: dict, field: str) -> str | None:
    """A menu to choose what's shown by a field of its data, put in the specification; or what's wrong"""
    rows = (spec.get('data') or {}).get('values') if isinstance(spec.get('data'), dict) else None
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    options = list(dict.fromkeys(r[field] for r in rows if isinstance(r.get(field), (str, int, float, bool))))
    if not options:
        return f'the data has no field "{field}" to pick by: it has {", ".join(sorted({k for r in rows for k in r})) or "none"}'
    if len(options) > 60:
        return f'"{field}" has too many values to pick from'
    name = re.sub(r'\W', '_', field)[:30] if field.isascii() and field[:1].isalpha() else 'picked'
    spec['params'] = [*(p for p in spec.get('params') or [] if isinstance(p, dict) and p.get('name') != f'pick_{name}'), {'name': f'pick_{name}', 'value': options[0], 'bind': {'input': 'select', 'options': options, 'name': field}}]
    spec['transform'] = [{'filter': f'datum[{json.dumps(field, ensure_ascii=False)}] === pick_{name}'}, *(spec.get('transform') or [])]
    # (the same height whichever is picked, so that they can be compared)
    y = (spec.get('encoding') or {}).get('y') if isinstance(spec.get('encoding'), dict) else None
    if isinstance(y, dict) and not y.get('aggregate') and 'scale' not in y and isinstance(y.get('field'), str):
        ns = [r[y['field']] for r in rows if isinstance(r.get(y['field']), (int, float)) and not isinstance(r.get(y['field']), bool)]
        if ns and y.get('stack') is None and max(ns) > 0:
            y['scale'] = {'domain': [min(0, *ns), max(ns)]}
    return None


def _named(alt, inside: str) -> str:
    return _line(alt) or _line(inside) or ''


def figure_of(code) -> tuple[str | None, str | None]:
    """An SVG out of what the model gave (what's round it left out), or what's wrong with it. A page with a script isn't drawn: what it would run can't be kept from reaching out (.claude/tasks/18_handover_dev22.md, 3a)"""
    code = str(code or '').strip()
    low = code.lower()
    at, end = low.find('<svg'), low.rfind('</svg>')
    if at < 0:
        return None, 'it has no <svg>: only an SVG can be shown, no HTML page and no script'
    if end < at:
        return None, 'its </svg> is missing: give the whole of it'
    return code[at:end + 6], None


def tools(shown: Shown, tongue: str = 'the language of the person') -> list:
    """The two for charts and figures, for one answer"""
    from .tools import Tool
    st = lambda d: {'type': 'string', 'description': d}

    def wrong(why: str) -> str:
        shown.wrong += 1
        return (f'Not shown: {why}. Mend it and call the tool again, once.' if shown.wrong < WRONG else
                f'Not shown: {why}. Do not try again. Say it in words or a short table instead, and that it could not be shown.')

    # (all that's done is done as it's planned: it touches nothing, so there's nothing to ask the person about, in any mode)
    def seen(spec: dict) -> str:
        # (what there is to change in it, as it is: else a small model speaks of sliders that aren't there)
        has = [b['name'] if isinstance(b.get('name'), str) else p.get('name') for p in spec.get('params') or [] if isinstance(p, dict) and isinstance(b := p.get('bind'), dict) and 'input' in b]
        can = f"The person can change in it: {', '.join(map(str, has))}. Say so." if has else 'Nothing in it can be changed, and it has no slider or menu: do not say that it has.'
        return f'The person sees the chart in your answer now. {can} Say in {tongue}, in one to three sentences, what it tells. No code.'

    def function(v, a) -> str:
        if len(shown.figures) >= MOST:
            return 'No more figures in this answer. Go on in words.'
        try:
            spec = curves.spec(a.get('formula'), a.get('from'), a.get('to'), a.get('sliders'), _caption(a.get('alt')), _caption(a.get('x_name'), 60), _caption(a.get('y_name'), 60))
        except curves.Wrong as e:
            return wrong(str(e))
        shown.figure('chart', json.dumps(spec, ensure_ascii=False))
        return seen(spec)

    def chart(v, a) -> str:
        if len(shown.figures) >= MOST:
            return 'No more figures in this answer. Go on in words.'
        spec = _spec(a.get('spec'))
        if isinstance(spec, str):
            return wrong(spec)
        if a.get('pick') and (why := _pick(spec, str(a['pick']).strip())):
            return wrong(why)
        alt = _named(a.get('alt'), spec.get('description') if isinstance(spec.get('description'), str) else '')
        code = json.dumps({**({'description': alt} if alt else {}), **{k: x for k, x in spec.items() if k not in ('description', '$schema')}}, ensure_ascii=False)
        if len(code) > LONG:
            return wrong('it is too long: fewer numbers')
        shown.figure('chart', code)
        return seen(spec)

    def solid(v, a) -> str:
        if len(shown.figures) >= MOST:
            return 'No more figures in this answer. Go on in words.'
        try:
            spec = three.spec(a.get('formula'), a.get('traces'), a.get('x_from'), a.get('x_to'), a.get('y_from'), a.get('y_to'), _caption(a.get('alt')), (_caption(a.get('x_name'), 60), _caption(a.get('y_name'), 60), _caption(a.get('z_name'), 60)))
        except three.Wrong as e:
            return wrong(str(e))
        code = json.dumps(spec, ensure_ascii=False, separators=(',', ':'))
        if len(code) > LONG * 4:
            return wrong('it is too long: fewer points')
        shown.figure('3d', code)
        return f'The person sees the 3D chart in your answer now, and can turn it by dragging. Say in {tongue}, in one to three sentences, what it shows. No code.'

    def figure(v, a) -> str:
        if len(shown.figures) >= MOST:
            return 'No more figures in this answer. Go on in words.'
        code, why = figure_of(a.get('code'))
        if why:
            return wrong(why)
        if len(code) > LONG:
            return wrong('it is too long')
        alt = _named(a.get('alt'), '')
        if alt and '<title' not in code.lower():
            title = f'<title>{alt.replace("&", "&amp;")}</title>'
            code = re.sub(r'(<svg\b[^>]*>)', lambda m: m.group(1) + title, code, count=1, flags=re.I | re.S)
        shown.figure('svg', code)
        return f'The person sees the figure in your answer now. Explain it in {tongue}, briefly. No code.'

    return [
        Tool('show_chart', 'Show a chart or a graph of numbers: bars, lines, parts of a whole, points.',
             {'spec': st('The whole Vega-Lite specification, as JSON, with the data in it: {"data": {"values": [...]}, "mark": ..., "encoding": {...}}'), 'alt': st('One sentence of what it shows, in the language of the person'),
              'pick': st('Only if the person should choose what is shown (a year, a city): the name of the field of the data to choose by. A menu for it comes under the chart')},
             None, 'read', chart, optional=('alt', 'pick')),
        Tool('show_function', 'Plot a formula of x as a curve, with sliders for the letters in it that the person can change.',
             {'formula': st('The formula, with x in it: "a*sin(b*x)", "1000*(1+r/100)^x". Known: + - * / ^, sin, cos, tan, exp, log, sqrt, abs, pi, e. Several curves: with ; between'),
              'from': st('Where x begins: "0", "-pi"'), 'to': st('Where x ends: "10", "2*pi"'),
              'sliders': {'type': 'array', 'description': 'One for each letter the person can change; empty if there is none', 'items': {'type': 'object', 'properties': {
                  'name': st('The letter, as in the formula'), 'label': st('What it is, in the language of the person'), 'min': {'type': 'number'}, 'max': {'type': 'number'}, 'value': {'type': 'number', 'description': 'Where it begins'}}, 'required': ['name', 'min', 'max', 'value']}},
              'x_name': st('What x is, in the language of the person'), 'y_name': st('What y is'), 'alt': st('One sentence of what it shows, in the language of the person')},
             None, 'read', function, optional=('sliders', 'x_name', 'y_name', 'alt')),
        Tool('show_3d', 'Show a chart in three dimensions, which the person can turn: a surface of z = f(x, y), points or lines in space, a solid.',
             {'formula': st('For a surface: z as a formula of x and y, such as "sin(x)*cos(y)" or "x^2 - y^2". Known: + - * / ^, sin, cos, tan, exp, log, sqrt, abs, pi, e'),
              'x_from': st('Where x begins, for a formula: "-5", "-pi"'), 'x_to': st('Where x ends'), 'y_from': st('Where y begins'), 'y_to': st('Where y ends'),
              'traces': st('Instead of a formula, or beside it: the data, as a JSON list of Plotly traces: {"type": "scatter3d", "mode": "markers" or "lines", "x": [...], "y": [...], "z": [...]}; '
                           '{"type": "surface", "z": [[...], ...]} (a row for each y); {"type": "mesh3d", "x", "y", "z", "i", "j", "k"} (corners, and the triangles between them; '
                           'without i, j, k: the solid round the corners). Given numbers, such as people or things measured three ways: one scatter3d, not a formula'),
              'x_name': st('What x is, in the language of the person'), 'y_name': st('What y is'), 'z_name': st('What z is'), 'alt': st('One sentence of what it shows, in the language of the person')},
             None, 'read', solid, optional=('formula', 'x_from', 'x_to', 'y_from', 'y_to', 'traces', 'x_name', 'y_name', 'z_name', 'alt')),
        Tool('show_figure', 'Show a figure that explains, with lines, shapes, arrows and labels: a diagram, a tree, a flow, a cycle, geometry, a layout.',
             {'code': st('The whole SVG: <svg viewBox="0 0 600 400">...</svg>, with the labels in the language of the person. Something that moves: with <animate> and <animateTransform> in it, no script'),
              'alt': st('One sentence of what it shows, in the language of the person')},
             None, 'read', figure, optional=('alt',)),
    ]


# ---------- told again, as the chat goes on ----------
def words(text: str) -> str:
    """An answer's words for a reader of words alone: what's shown in it, as what it shows"""
    text = BLOCK.sub(lambda m: f'({_about(m.group(2), m.group(4))})' if _about(m.group(2), m.group(4)) else '', text)
    return MARK.sub(lambda m: f'({m.group(1)})' if m.group(1) else '', text)


def _call_3d(code: str) -> dict:
    """A 3D chart as the call that would make it again: its formula, if it was made of one, else its traces"""
    try:
        spec = json.loads(code)
        made = spec.get('formula')
        return {**(made if isinstance(made, dict) else {'traces': spec.get('data')}), **({'alt': spec['description']} if isinstance(spec.get('description'), str) else {})}
    except (ValueError, AttributeError):
        return {}


def _about(kind: str, code: str) -> str:
    if kind in ('vega-lite', 'plotly-3d'):
        try:
            return _line(json.loads(code).get('description'))
        except (ValueError, AttributeError):
            return ''
    m = re.search(r'<title[^>]*>(.*?)</title>', code, re.I | re.S)
    return _line(m.group(1)) if m else ''


def history(messages: list, calls: bool, draws: bool, tools: set = frozenset()) -> tuple[list, list[str]]:
    """The chat's messages with what was made in them as the calls that made it, if the model takes calls; and the chat's pictures, in their order (the model is told them by number).
    An answer's `made` {files, figures}: what its own turn says was made, the only things taken so (never what only looks like it). A file is its id, or {node, tool, args}: the tool that made it, told as its call if
    it's among those this answer has (`tools`); files one after another of the same call are one call"""
    out, pictures = [], []
    for m in messages:
        if not isinstance(m, dict):
            out.append(m); continue
        c, made = m.get('content'), m.get('made') if isinstance(m.get('made'), dict) else {}
        m = {k: v for k, v in m.items() if k != 'made'}
        if m.get('role') == 'user' and isinstance(c, list):
            # (numbered as they're shown to it: which are pictures is known once they're read)
            parts = []
            for p in c:
                if isinstance(p, dict) and p.get('type') == 'askcat_file' and p.get('picture') is True and draws:
                    pictures.append(str(p.get('node')))
                    parts.append({'type': 'text', 'text': f'Picture {len(pictures)}, attached:'})
                parts.append({k: v for k, v in p.items() if k != 'picture'} if isinstance(p, dict) else p)
            out.append({**m, 'content': parts}); continue
        if m.get('role') != 'assistant' or not isinstance(c, str) or not (made.get('files') or made.get('figures')):
            out.append(m); continue
        files = {f['node'] if isinstance(f, dict) else f: f if isinstance(f, dict) else {} for f in made.get('files') or [] if isinstance(f, str) or (isinstance(f, dict) and isinstance(f.get('node'), str))}
        figures, was = {x for x in made.get('figures') or [] if isinstance(x, str)}, None
        found = sorted([x for x in MARK.finditer(c) if x.group(2) in files] + [x for x in BLOCK.finditer(c) if x.group(3) in figures], key=lambda x: x.start())
        at, said = 0, []
        for x in found:
            if x.start() < at:
                continue
            before, at = c[at:x.start()].strip(), x.end()
            by = files[x.group(2)].get('tool') if x.re is MARK else None
            if isinstance(by, str) and by != 'draw_picture':
                args = files[x.group(2)].get('args'); args = args if isinstance(args, dict) else {}
                if not before and was == (by, args):
                    continue
                was, name, came = (by, args), by, 'Done: the person sees what it made in your answer.'
            elif x.re is MARK:
                pictures.append(x.group(2))
                name, args, came = 'draw_picture', {'prompt': x.group(1)}, f'Picture {len(pictures)} is drawn, and the person sees it.'
            else:
                name, args, came = ('show_chart', {'spec': x.group(4)}, 'The person sees the chart.') if x.group(2) == 'vega-lite' else ('show_3d', _call_3d(x.group(4)), 'The person sees the 3D chart.') if x.group(2) == 'plotly-3d' else ('show_figure', {'code': x.group(4)}, 'The person sees the figure.')
            if x.re is not MARK or name == 'draw_picture':
                was = None
            if calls and (name in ('show_chart', 'show_figure', 'show_3d') or (draws if name == 'draw_picture' else name in tools)):
                cid = f'call_{len(out)}_{len(said)}'
                said += [{'role': 'assistant', 'content': before, 'tool_calls': [{'id': cid, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args, ensure_ascii=False)}}]},
                         {'role': 'tool', 'tool_call_id': cid, 'name': name, 'content': came}]
            else:
                said.append({'role': 'assistant', 'content': '\n\n'.join(y for y in (before, f"({x.group(1) if x.re is MARK else _about(x.group(2), x.group(4)) or 'a figure'})") if y)})
        rest = c[at:].strip()
        if rest:
            said.append({'role': 'assistant', 'content': rest})
        if said and not any(y.get('role') == 'tool' for y in said):  # (words alone: one message, as it was)
            said = [{'role': 'assistant', 'content': '\n\n'.join(y['content'] for y in said)}]
        if said and m.get('id') is not None and (last := next((y for y in reversed(said) if y.get('role') == 'assistant'), None)):
            last['id'] = m['id']  # (its id kept on its last part: what came of it is told after it, by its id (plugin.py's _with_outcomes))
        out += said or [m]
    return out, pictures
