"""Which of the apps' tools an answer is given, and why (next-42-tools; after task 47's "every app in every chat"). With every app's
pages covered by tools (04_ask_everything.md) one app alone offers dozens (bibcat 36), and every schema given is read with every round:
small models (gemma4:e4b) then pick badly, or write their calls as text. So the tools are chosen, deterministically first:

1. the asking app (a question from an app's AskBox or command window: its scope part is of that app too) gets its tools in full;
2. the apps the chat has already used keep theirs (those it was given before, else those that read);
3. an app the question names, by its name or by one of its item words (item_words: taken from the app's own words, its tools'
   descriptions, labels and `touches` and its skills' descriptions, with askcat's few words of it (apppicks.ABOUT)), gets its tools in full;
4. otherwise, by meaning where there's an embedding model (the server's own models: apppicks.pick, as measured; an outside model:
   each tool by how near its description is to the question), else each app's tools that read, its lists and searches first;
5. and the model can ask for more with askcat's own tool more_tools(app, what), for the rest of that answer.

All within a budget measured in askcat's own token count (window.of_tools): BUDGET_SHARE of what the model reads at once, and the
first and third steps up to FIRST_SHARE. What isn't given is named in one line for each app, with how to ask for it, and still runs if
the model names it (tools.rounds' `spare`). An outside model whose apps' tools all fit is given them all, as before.

Why each tool was given (WHY) is kept with the answer by the tools' names alone (`Choice.by_why`), never shown in the page."""
import re
from collections import Counter

from . import window

BUDGET_SHARE = 0.12   # (of the model's context, in askcat's own count: what the apps' tools may take in all)
FIRST_SHARE = 0.25    # (what the asking app's and the named apps' tools may take, given in full before the rest)
OUTSIDE_CONTEXT = 128_000  # (an outside provider's model: what it reads at once isn't known here; most read this or more)
SMALL_CONTEXT = 8192  # (the least a budget is reckoned from)
SMALL_MOST, SMALL_FIRST = 4000, 5000  # (the server's own models, small: a fixed cap of each share, in tokens (about 13,000 and 16,500 characters))
MORE_MOST = 12        # (tools more_tools adds at once, the nearest to `what` first)
MORE_LINE_MOST = 600  # (characters of the line naming what isn't given)

WHY = ('asking', 'named', 'skill', 'undo', 'used', 'ranked', 'reads', 'asked', 'all')


def budget(context: int, small: bool = False) -> tuple[int, int]:
    """(all the apps' tools, the asking and named apps' share) in tokens, for a model that reads `context` tokens at once; `small`: one of
    the server's own, each share no more than its cap"""
    n = max(SMALL_CONTEXT, int(context or 0))
    most, first = int(n * BUDGET_SHARE), int(n * FIRST_SHARE)
    return (min(most, SMALL_MOST), min(first, SMALL_FIRST)) if small else (most, first)


def cost(s: dict) -> int:
    """A tool's schema in askcat's own count (window.of_tools), as the request's `tools` gives it"""
    return window.of_tools([{'type': 'function', 'function': {'name': s['full'], 'description': s['description'],
                                                              'parameters': s.get('parameters') or {'type': 'object', 'properties': s.get('params') or {}}}}])


def over(specs: list[dict], context: int, small: bool = False) -> bool:
    """These tools don't all fit in the budget of a model that reads `context` tokens at once"""
    return sum(cost(s) for s in specs) > budget(context, small)[0]


def chars(specs: list[dict]) -> int:
    """The schemas' characters, as sent (for the measurements)"""
    import json
    return sum(len(json.dumps({'type': 'function', 'function': {'name': s['full'], 'description': s['description'], 'parameters': s.get('parameters') or {}}}, ensure_ascii=False)) for s in specs)


# ---------- the words an app's items go by ----------
STOP = set('''a an and any are as at be been being but by can do does done each else for from gives give given has have here how if in into is it
its itself just may more most much never no none nor not of off on once one only or other others out over own same so some such than that the
their them then there these they this those through to too under until up upon very was were what when where which while who whom why will with
within without would yes you your yours person people app apps tool tools askcat server account accounts shown show step steps
first last next new old all both many few whole part parts kind kinds way ways time times thing things also ask asked said say tell
told let make made take taken put get got set use used find found list read add change changed remove removed move moved keep kept open opened look call called
less like see seen another again back before after now still even must should could might ids id name named text word value field order card box
undo undone check checked best match matche gave give often common exactly whether except than per page
empty inside title year author manager online top bottom'''.split())
KO_STOP = {'목록', '정보', '이름', '순서', '여러', '한꺼번에', '자세히', '보기', '것', '바뀐', '단계', '한', '개', '전부', '모두', '새', '다시', '다른', '바꾸기', '되돌리',
           '에서', '검색', '확인', '정리', '추가', '찾은', '한꺼번', '완전히', '온라인', '검증', '분류', '중복', '변경', '삭제', '보내기', '공유'}
KO_TAIL = re.compile(r'(에서|으로|로|에|의|을|를|은|는|이|가|과|와|도)$')
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9+-]*[A-Za-z0-9]|[A-Za-z]")
_HANGUL = re.compile(r'[\uac00-\ud7a3]{2,}')
_BRACKET = re.compile(r'\(([^()]*[\uac00-\ud7a3][^()]*)\)')


def _norm(w: str) -> str:
    w = w.lower().strip('-+')
    if len(w) > 4 and w.endswith('ies'):
        return w[:-3] + 'y'
    if len(w) > 3 and w.endswith('s') and not w.endswith('ss'):
        return w[:-1]
    return w


GLUE = set('a an and any are as at be by can do for from has have in into is it its of on or so the their them then these they this those to with you your'.split())


def _en(text: str, stop=STOP) -> set[str]:
    return {n for w in _WORD.findall(text or '') if len(n := _norm(w)) >= 3 and n not in stop}


def _ko(text: str) -> set[str]:
    """A text's Korean nouns: verbs made nouns ("넣기") and the commonest left out, a particle at the end taken off"""
    out = set()
    for w in _HANGUL.findall(text or ''):
        w = KO_TAIL.sub('', w) if len(w) > 2 else w
        if len(w) >= 2 and not w.endswith('기') and w not in KO_STOP:
            out.add(w)
    return out


def _texts(app: str, specs: list[dict], skills=()) -> list[str]:
    """Each of an app's own texts: a tool's name, description, label and touches; a skill's description"""
    out = []
    for s in specs:
        if s['app'] != app:
            continue
        label = ' '.join(str(v) for v in (s.get('label') or {}).values())
        touches = ' '.join(str(v) for v in (s.get('touches') or {}).values())
        out.append(f"{s['name'].replace('_', ' ')} {s['description']} {label} {touches}")
    out += [str(k.get('description') or '') for k in skills if k.get('app') == app]
    return out


def item_words(specs: list[dict], skills=(), about=None) -> dict[str, dict[str, set]]:
    """{app: {'en': words, 'ko': words}}: what the app's items go by, from its own words. An English word counts when it's in at least a
    sixth of the app's texts (two or more) and twice as often there as in any other app's; askcat's words of the app (`about`) count
    whatever how often. A Korean word: from the tools' touches and labels, the brackets their descriptions end with and `about`, and in
    no other app's."""
    from .apppicks import ABOUT
    about = ABOUT if about is None else about
    apps = sorted({s['app'] for s in specs})
    texts = {a: _texts(a, specs, skills) for a in apps}
    df = {a: Counter(w for t in texts[a] for w in _en(t)) for a in apps}
    sure_en, sure_ko = {}, {}
    for a in apps:
        mine = [s for s in specs if s['app'] == a]
        sure = ' '.join([about.get(a, ''), *(str(v) for s in mine for v in (s.get('touches') or {}).values()), *(str(v) for s in mine for v in (s.get('label') or {}).values())])
        sure_en[a] = _en(re.sub(r'\([^()]*\)', ' ', about.get(a, '')))
        sure_ko[a] = _ko(sure) | {w for t in texts[a] for m in _BRACKET.findall(t) for w in _ko(m)}
    out = {}
    for a in apps:
        n = max(1, len(texts[a]))
        en = {a.lower()} | sure_en[a]
        for w, k in df[a].items():
            share = k / n
            if k >= 2 and share >= 1 / 6 and all(df[b][w] / max(1, len(texts[b])) * 2 <= share for b in apps if b != a):
                en.add(w)
        ko = {w for w in sure_ko[a] if not any(w in sure_ko[b] for b in apps if b != a)}
        out[a] = {'en': en, 'ko': ko}
    return out


def mentioned(asked: str, words: dict) -> dict[str, str]:
    """{app: the word of it the question has}, for each app the newest question names, by its name or by an item word"""
    asked = asked or ''
    mine = {_norm(w) for w in _WORD.findall(asked)} | {w.lower() for w in _WORD.findall(asked)}
    out = {}
    for a, w in words.items():
        hit = next((x for x in sorted(w['en'], key=lambda x: (x != a.lower(), x)) if x in mine), None)
        hit = hit or next((x for x in sorted(w['ko'], key=lambda x: (-len(x), x)) if x in asked), None)
        if hit:
            out[a] = hit
    return out


# ---------- choosing ----------
FIRST_READS = re.compile(r'^(find|search|list|get|read|info|outline|collections|folders?|tree|look_up|lookup)(_|$)')


def in_app_order(mine: list[dict], scores: dict | None = None) -> list[dict]:
    """An app's tools in the order they're given when not all fit: its lists and searches first; then, where how near the question each
    is is known (`scores`), the nearest; else its other reads, then those that change things"""
    first = lambda s: s['kind'] == 'read' and bool(FIRST_READS.match(s['name']))
    if scores:
        return sorted(mine, key=lambda s: (0 if first(s) else 1, -scores.get(s['full'], 0.0)))
    return sorted(mine, key=lambda s: (0 if first(s) else 1 if s['kind'] == 'read' else 2))


class Choice:
    """The tools given (specs, in order), why each (`why`: {name: one of WHY}), and what of each app wasn't (`left`: {app: [names]})"""

    def __init__(self, specs: list[dict], most: int, first: int):
        self.every, self.most, self.first = specs, most, first
        self.given: list[dict] = []
        self.why: dict[str, str] = {}
        self.spent = 0

    def take(self, s: dict, why: str, ceiling: int | None = None) -> bool:
        if s['full'] in self.why:
            return True
        c = cost(s)
        if self.spent + c > (self.most if ceiling is None else ceiling):
            return False
        self.given.append(s)
        self.why[s['full']] = why
        self.spent += c
        return True

    @property
    def left(self) -> dict[str, list[str]]:
        out = {}
        for s in self.every:
            if s['full'] not in self.why:
                out.setdefault(s['app'], []).append(s['name'])
        return out

    @property
    def room(self) -> int:
        """What more_tools may still add: up to the first share"""
        return max(0, self.first - self.spent)

    def by_why(self) -> dict[str, list[str]]:
        """{why: [names]}: what's kept with the answer"""
        out = {}
        for n, w in self.why.items():
            out.setdefault(w, []).append(n)
        return {w: sorted(out[w]) for w in WHY if w in out}


def choose(specs: list[dict], context: int, *, asking: str | None = None, used=(), had=None, named=None, picked=None, scores=None,
           extra=(), small: bool = False, order=None) -> Choice:
    """The tools of an answer. `asking`: the app asked from; `used`: the apps the chat has used, `had`: the tools its last question was
    given (None: not known); `named`: {app: word} (mentioned); `picked`: those chosen by meaning for a small model (apppicks.pick; None:
    none to go by); `scores`: {name: nearness to the question} where known; `extra`: [(spec, why)] given with the first (a skill's tools,
    an app's undo); `small`: one of the server's own models (always chosen for; an outside model whose tools all fit gets them all);
    `order`: {name: nearness}, to order an app's own tools by where not all of them fit (`scores` by default)"""
    order = scores if order is None else order
    most, first = budget(context, small)
    ch = Choice(specs, most, first)
    named = named or {}
    by_app = {}
    for s in specs:
        by_app.setdefault(s['app'], []).append(s)
    if not small and sum(cost(s) for s in specs) <= most:  # (an outside model, all of them fit: all, as before)
        for s in specs:
            ch.take(s, 'all')
        return ch
    # (next-47: a skill's tools and an app's undo first: the asking app's own reads took the whole share before them, so a box's skill
    # named bibcat_organize and it wasn't given (gemma4:e4b called it anyway, its arguments made up))
    for s, why in extra:
        ch.take(s, why, first)
    # 1, 3: the asking app's and the named apps' in full, up to FIRST_SHARE
    for a, why in [*([(asking, 'asking')] if asking in by_app else []), *((a, 'named') for a in sorted(named) if a in by_app and a != asking)]:
        for s in in_app_order(by_app[a], order):
            ch.take(s, why, first)
    # 2: the apps used keep theirs (those given before; not known: those that read)
    had_ = set(had or ())
    for a in sorted(set(used)):
        mine = in_app_order(by_app.get(a, []), order)
        before = [s for s in mine if s['full'] in had_]
        for s in before or [s for s in mine if s['kind'] == 'read']:
            ch.take(s, 'used')
    # 4: by meaning, else each app's tools that read
    if picked is not None:
        for s in picked:
            ch.take(s, 'ranked')
    elif scores:
        for s in sorted(specs, key=lambda s: -scores.get(s['full'], 0.0)):
            ch.take(s, 'ranked')
    else:
        rest = [a for a in sorted(by_app) if a != asking and a not in named]
        each = [in_app_order([s for s in by_app[a] if s['kind'] == 'read']) for a in rest]
        for i in range(max((len(x) for x in each), default=0)):  # (each app's first, then each one's second, ...: no app left out for another's)
            for x in each:
                if i < len(x):
                    ch.take(x[i], 'reads')
    return ch


def more_line(left: dict[str, list[str]]) -> str:
    """The one line of what else the apps can do, not given now, and how to have it ('' with nothing left)"""
    if not left:
        return ''
    parts, n = [], 0
    for a in sorted(left):
        names = left[a]
        part = f"{a}: {', '.join(names)}"
        if n + len(part) > MORE_LINE_MOST:
            shown = []
            for x in names:
                if n + len(a) + 2 + len(', '.join([*shown, x])) > MORE_LINE_MOST:
                    break
                shown.append(x)
            part = f"{a}: {', '.join(shown)}{', ' if shown else ''}… ({len(names)} in all)"
        parts.append(part)
        n += len(part) + 2
    return ("More of the apps' tools are there, not given now (call more_tools with the app, and what you need in a few words, to have them for "
            f"this answer): {'; '.join(parts)}.")


# ---------- more_tools: the model asks for more ----------
def _near_words(s: dict, what: str) -> int:
    asked = _en(what, GLUE) | _ko(what)
    own = (_en(f"{s['name'].replace('_', ' ')} {s['description']}", GLUE)
           | _ko(f"{s['description']} {' '.join(str(v) for v in (s.get('label') or {}).values())}"))
    return len(asked & own) + (2 if any(w in s['name'] for w in asked if len(w) >= 3) else 0)


def wanted(left: list[dict], app: str | None, what: str | None) -> list[dict]:
    """Of the tools not given, those more_tools asks for: the app's (all, or those nearest `what`), or with no app those of any app
    nearest `what`; at most MORE_MOST, nearest first"""
    pool = [s for s in left if not app or s['app'] == app]
    if what and what.strip():
        ranked = sorted(((s, _near_words(s, what)) for s in pool), key=lambda p: -p[1])
        near_ = [s for s, k in ranked if k > 0]
        pool = near_ if near_ or not app else in_app_order(pool)
    else:
        pool = in_app_order(pool)
    return pool[:MORE_MOST]


NAME = 'more_tools'
WHAT = ("Have more of the person's apps' tools for the rest of this answer: those of an app, or those for what you need (\"tag references\", "
        '"move a file"). Use it when a tool you need isn\'t given; the line "More of the apps\' tools" says what there is.')
PARAMS = {'app': {'type': 'string', 'description': 'The app, such as bibcat'},
          'what': {'type': 'string', 'description': 'What you need to do, in a few words'}}


class More:
    """askcat's more_tools for one answer: adds the asked tools (tools.Tool, from `spare`) to `given` (the list tools.rounds offers, as it
    is at each round), within `room` tokens, and writes why down in `why`"""

    def __init__(self, given: list, spare: list, specs: list[dict], why: dict, room: int):
        self.given, self.spare, self.why, self.room = given, spare, why, room
        self.specs = {s['full']: s for s in specs}
        self.apps = sorted({s['app'] for s in specs})
        self.added: list[str] = []

    def run(self, app: str | None, what: str | None) -> str:
        app = (app or '').strip().lower() or None
        if app and app not in self.apps:
            return f"{NAME}: there is no app {app} here. The apps are: {', '.join(self.apps)}."
        if not app and not (what or '').strip():
            return f'{NAME}: say which app, or what you need in a few words.'
        on = {t.name for t in self.given}
        left = [self.specs[t.name] for t in self.spare if t.name in self.specs and t.name not in on]
        got = wanted(left, app, what)
        if not got:
            mine = sorted(n for n in on if n in self.specs and (not app or self.specs[n]['app'] == app))
            return (f"{NAME}: nothing more{' of ' + app if app else ''}{' for ' + repr(what) if what else ''}: "
                    + (f"these are given already: {', '.join(mine)}." if mine else 'there is no such tool.'))
        by = {t.name: t for t in self.spare}
        added, over = [], []
        for s in got:
            c = cost(s)
            if c > self.room:
                over.append(s['full'])
                continue
            self.room -= c
            self.given.append(by[s['full']])
            self.why[s['full']] = 'asked'
            added.append(s)
            self.added.append(s['full'])
        if not added:
            return f"{NAME}: no room for more tools in this answer ({', '.join(over)} not given); go on with those given."
        return (f'{NAME}: these are given now, for the rest of this answer: '
                + '; '.join(f"{s['full']}: {' '.join(str(s['description']).split())[:160]}" for s in added)
                + (f". No room for {', '.join(over)}" if over else '') + '. Call the one you need now.')

    def tool(self):
        from .tools import Tool

        async def run(v, a, once):
            return self.run(a.get('app') if isinstance(a.get('app'), str) else None, a.get('what') if isinstance(a.get('what'), str) else None)
        return Tool(NAME, WHAT, PARAMS, run, 'read', lambda v, a: f'{NAME} only gives tools: there is nothing to ask the person.', optional=('app', 'what'), free=True)
