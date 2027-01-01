"""What a model is told before a chat of askcat's page, whoever makes it: that it's askcat, what Cats Save the World is (identity.txt: facts from the apps' own READMEs, to be
kept right there), which model it is, what it can do in this chat; then the person's own settings. The same words first for every chat, so a model's server can keep them read.

And the time: beside the newest question, not among those words (they'd be new each minute, and the whole chat read again). An earlier question has its own where a while
had gone by before it. An agent's requests (/v1/chat/completions) have none of this: agents bring their own words."""
import datetime
import re
from functools import cache
from pathlib import Path

FIXED = Path(__file__).with_name('identity.txt').read_text('utf-8').strip()
GAP = 30 * 60 * 1000  # (ms between two questions, from which on the later one's time is worth telling)


def told(profile: dict, model: str, by: str, can: list[str], more: str = '') -> str:
    """The words before a chat. `model`, `by`: the one answering, and who runs it; `can`: what it can and can't do here; `more`: how to use its tools"""
    p = profile
    who = f"{p['assistant']}, askcat's assistant" if p.get('assistant') else 'askcat'
    lines = [f'Asked who you are: {who}. Asked which model you are: {who}, answering with the model {model}, {by}. Asked who made you: Cats Save the World made askcat; the model comes from another maker. Never claim to be another assistant.', *can]
    if p.get('assistant'):
        lines.append(f"The person calls you {p['assistant']}: that is your name here, before askcat.")
    if p.get('name'):
        lines.append(f"The person you're talking with is {p['name']}" + (f", {p['job']}." if p.get('job') else '.'))
    elif p.get('job'):
        lines.append(f"The person you're talking with works as: {p['job']}.")
    if p.get('about'):
        lines.append(f"About them, in their words: {p['about']}")
    if p.get('style'):
        lines.append(f"How they'd like you to answer: {p['style']}")
    return '\n'.join([FIXED, '', *lines]) + (f'\n\n{more}' if more else '')


# ---------- the time ----------
@cache
def _zones() -> frozenset:
    import zoneinfo
    return frozenset(zoneinfo.available_timezones())


def zone(name) -> datetime.tzinfo | None:
    """The zone the page says the person is in (None: none said, or none there is: the server's own)"""
    import zoneinfo
    return zoneinfo.ZoneInfo(name) if isinstance(name, str) and len(name) < 64 and name in _zones() else None


def _at(when: datetime.datetime) -> str:
    return when.strftime('%A, %Y-%m-%d, %H:%M')


# (a question of days and dates: the coming days are told by name with it (task 55, 47: gemma4:e4b, told the day alone, got "the day before
# Thursday", "the day after Friday" and the days until New Year wrong 0/5 each, with them 3-5/5). Only then: told with every question, they
# cost its looking with the apps' tools (tests/real_app_picks.py: 6/15 Korean questions looked without them, 2/15 with))
DATEISH = re.compile(r'요일|며칠|몇 ?일|날짜|내일|모레|글피|어제|그제|이번 ?주|다음 ?주|지난 ?주|주말|[월화수목금토일]요일|며칠|\d+ ?일 ?(후|뒤|전)|'
                     r'\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|weekend|tomorrow|yesterday|date|dates|days? (until|till|from|left|ago|after|before)|'
                     r'how many days|next week|this week|last week|what day)\b', re.I)


def stamp(now: datetime.datetime, gap: float = 0, days_ahead: bool = False) -> str:
    """(with the zone's name, how far it is from UTC, how far into the year; `gap`: ms since the question before, told where it's a while: models count badly;
    `days_ahead`: the coming week's days by name and date)"""
    off, name = now.strftime('%z'), getattr(now.tzinfo, 'key', '')
    days = datetime.date(now.year, 12, 31).timetuple().tm_yday
    ahead = '; next: ' + ', '.join((now + datetime.timedelta(days=k)).strftime('%a %m-%d') for k in range(1, 8)) if days_ahead else ''
    return (f"[Time: {_at(now)} ({name + ', ' if name else ''}UTC{off[:3]}:{off[3:5]}), day {now.timetuple().tm_yday} of {days}{ahead}"
            + (f'; {_long(gap)} after the message before' if gap >= GAP else '') + ']')


def _long(ms: float) -> str:
    m = round(ms / 60000)
    n, unit = (m, 'minute') if m < 60 else (round(m / 6) / 10, 'hour') if m < 48 * 60 else (round(m / 144) / 10, 'day')
    return f'{n:g} {unit}{"" if n == 1 else "s"}'


def timed(messages: list, ats: list, tz: datetime.tzinfo | None, now: float) -> list:
    """The messages with the time told: the newest question's is `now` (s: as its answer begins), an earlier one's its own (`ats`: ms, the questions' in their order) where a
    while had gone by. Only so many as `ats` has are the person's: one after them is askcat's own (an answer being carried on)"""
    asks = [i for i, m in enumerate(messages) if m.get('role') == 'user'][:len(ats)]
    out, was = list(messages), None
    for n, (i, at) in enumerate(zip(asks, ats)):
        line = ''
        if n == len(asks) - 1:
            c_ = messages[i].get('content')
            said = c_ if isinstance(c_, str) else ' '.join(p.get('text', '') for p in c_ or [] if isinstance(p, dict) and isinstance(p.get('text'), str))
            line = stamp(datetime.datetime.fromtimestamp(now, tz) if tz else datetime.datetime.fromtimestamp(now).astimezone(), now * 1000 - was if was else 0,
                         bool(DATEISH.search(said[:2000])))
        elif at is not None and (was is None or at - was >= GAP):
            try:
                line = f'[Time: {_at(datetime.datetime.fromtimestamp(at / 1000, tz))}]'
            except (ValueError, OverflowError, OSError):
                pass
        was = at if at is not None else was
        if line:
            c = out[i].get('content')
            out[i] = {**out[i], 'content': f'{line}\n\n{c}' if isinstance(c, str) else [{'type': 'text', 'text': line}, *(c or [])]}
    return out


class Unstamped:
    """An answer's beginning, without such a line, should a model begin with one"""
    LINE = re.compile(r'\s*\[\\?[Tt]ime:[^\]\n]{0,300}\]\s*')  # (a small model writes it a little otherwise now and then)

    def __init__(self):
        self.held, self.done = '', False

    def feed(self, more: str, last: bool = False) -> str:
        if self.done:
            return more
        self.held += more
        t = self.held.lstrip()
        like = re.sub(r'^\[\\?t?', lambda m: '[T' if m[0].endswith('t') else '[', t)
        if not last and ('[Time:'.startswith(like) or (like.startswith('[Time:') and len(t) < 320 and not re.search(r'\]\s*\S|\n\S', t))):
            return ''
        self.done, out = True, self.LINE.sub('', self.held, count=1) if like.startswith('[Time:') else self.held
        self.held = ''
        return out
