"""askcat's own settings as tools (04_ask_everything.md: "askcat itself: its settings a person can change ... read and change by card").
Two tools of askcat's own in a chat:

- `settings` (read): what is set now, for this chat and the account, and what the page alone holds. Never a key or a token: those are
  only "set" or "not set" (the person puts keys in through the page, and makes tokens there).
- `change_settings` (change): many settings at once, shown as one card, a box for each (the person approves all, some or none), done as
  one step of corecat's (askcat's @app.undo: undone at once from the answer, `undo` below).

What a tool never does: show or set a key or token, make an agent token, change the admin's server settings, delete chats. The
permission mode (this chat's, and new chats') only ever becomes stricter by a tool (perm.no_looser); loosening it is the page's, and so
is giving a tool leave for the chat ("allowed in this chat" can only be taken back here). The settings, where each is kept:

  this chat (its record, corecat sync, as the page writes it):  model, reasoning, web, mode, workspace, skills, mcp, allowed
  the account (askcat's tables):  new_chat_mode, memory_use, memory_auto, memory_temp_chats, skills_new_chats,
                                  helper_draw, helper_see, helper_hear, helper_ask, profile_name, profile_job, profile_about,
                                  profile_assistant, profile_style
  the page alone (this browser):  language, default model, text size: corecat 1.13's page tools (page_tools below), answered by the
                                  account's newest open askcat page (web/src/pageTools.ts); read with `settings`, changed with
                                  `change_page_settings` (one card through that page, one step, undone by a page again: page_undo).
                                  No askcat page open: said so in plain words"""
import asyncio
import json
import re
from types import SimpleNamespace

from . import memory, perm, skills, suits

APP = 'askcat'
LEVELS = ('off', 'low', 'medium', 'high')
WEB = ('auto', 'always', 'off')
MODEL = re.compile(r'^[a-z0-9][a-z0-9-]{0,23}/\S.{0,180}\Z')
MOST = 30  # (settings in one change)

LABEL = {
    'model': ('Model of this chat', '이 대화의 모델'),
    'reasoning': ('Reasoning', '추론'),
    'web': ('Web search', '웹 검색'),
    'mode': ('What it may do by itself in this chat', '이 대화에서 스스로 할 수 있는 일'),
    'workspace': ('Workspace', '작업 공간'),
    'skills': ('Skills in this chat', '이 대화의 스킬'),
    'mcp': ('MCP servers in this chat', '이 대화의 MCP 서버'),
    'allowed': ('Allowed in this chat', '이 대화에서 허용함'),
    'new_chat_mode': ('What new chats may do by themselves', '새 대화에서 스스로 할 수 있는 일'),
    'memory_use': ('Use memory', '메모리 사용'),
    'memory_auto': ('Make memories by itself', '스스로 기억하기'),
    'memory_temp_chats': ('Temporary chats use memory', '임시 대화에서 메모리 사용'),
    'skills_new_chats': ('Skills in new chats', '새 채팅의 스킬'),
    'helper_draw': ('Helper model for pictures', '그림 그리기 도우미 모델'),
    'helper_see': ('Helper model for seeing pictures', '그림 보기 도우미 모델'),
    'helper_hear': ('Helper model for sound', '소리 듣기 도우미 모델'),
    'helper_ask': ('Helper model for questions from the apps', '다른 앱에서 온 질문 도우미 모델'),
    'profile_name': ('Your name', '내 이름'),
    'profile_job': ('What you do', '하는 일'),
    'profile_about': ('About you', '나에 대해'),
    'profile_assistant': ("The assistant's name", '어시스턴트 이름'),
    'profile_style': ("How you'd like answers", '원하는 답변 방식'),
}
CHAT = ('model', 'reasoning', 'web', 'mode', 'workspace', 'skills', 'mcp', 'allowed')
PAGE = ('language', 'default_model', 'text_size')  # (the page's alone, in this browser: its page tools)
TEXT_SIZES = ('smallest', 'small', 'normal', 'large', 'largest')
MODE_WORD = {'ask': ('Ask each time', '매번 묻기'), 'read': ('Read by itself', '읽기는 자동'), 'plan': ('Plan only', '계획만'), 'all': ('All by itself', '모두 자동')}
WORDS = {
    'en': {'on': 'on', 'off': 'off', 'none': 'none', 'all': 'all', 'auto': 'automatic', 'always': 'always', 'unset': '(empty)', 'head': 'Change askcat\'s settings',
           'n': '{n} settings', 'one': '1 setting', 'undo': 'It can be undone in one step afterwards.', 'step': "askcat's settings: {names}"},
    'ko': {'on': '켜기', 'off': '끄기', 'none': '없음', 'all': '모두', 'auto': '자동', 'always': '항상', 'unset': '(비어 있음)', 'head': 'askcat 설정 바꾸기',
           'n': '설정 {n}개', 'one': '설정 1개', 'undo': '나중에 한 번에 되돌릴 수 있어요.', 'step': 'askcat 설정: {names}'},
}


class Refused(ValueError):
    """A setting a tool may not change so, or a value it can't be: said to the model"""


class Place:
    """What the tools reach, for one answer: the plugin (its db, its profile, its sources), the account, the chat (a getter: None for a
    temporary chat, whose settings are the page's), the page's language, and whether the answer is a browser's (an agent's token never
    gets change_settings)"""

    def __init__(self, plugin, user, chat=lambda: None, ui: str | None = None):
        self.p, self.user, self.chat, self.ui = plugin, user, chat, ui
        self.core, self.uid = plugin.app.core, user['id']

    @property
    def db(self):
        return self.p._db()

    def record(self) -> dict | None:
        cid = self.chat()
        return self.p.trash_of(self.uid, cid) if cid else None


# ---------- reading ----------
def _level(v) -> str:
    return v if v in LEVELS else ('medium' if v is True else 'off')


def chat_now(pl: Place) -> dict | None:
    rec = pl.record()
    if rec is None:
        return None
    default = perm.of(pl.db, pl.uid)['mode']
    return {'model': rec.get('model') or '', 'reasoning': _level(rec.get('think')), 'web': rec.get('web') if rec.get('web') in WEB else 'auto',
            'mode': rec.get('mode') if rec.get('mode') in perm.RULES else default, 'workspace': bool(rec.get('work')),
            'skills': [x for x in rec.get('skills') or [] if isinstance(x, str)], 'mcp': {k: v for k, v in (rec.get('mcp') or {}).items() if v in ('read', 'all')} if isinstance(rec.get('mcp'), dict) else {},
            'allowed': sorted(x for x in rec.get('allowed') or [] if isinstance(x, str))}


def account_now(pl: Place) -> dict:
    m, s, prof = memory.settings(pl.db, pl.uid), suits.set_of(pl.db, pl.uid), pl.p._profile_of(pl.uid)
    return {'new_chat_mode': perm.of(pl.db, pl.uid)['mode'], 'memory_use': m['use'], 'memory_auto': m['auto'], 'memory_temp_chats': m['temp'],
            'skills_new_chats': skills.new_chats(pl.db, pl.uid), **{f'helper_{k}': s.get(k, 'auto') for k in suits.KINDS},
            **{f'profile_{k}': prof.get(k, '') for k in pl.p.PROFILE_KEYS}}


def _set(x) -> str:
    return 'set' if x else 'not set'


def secrets_masked(pl: Place) -> dict:
    """The keys, MCP servers' keys and agents' tokens: only whether each is set, never what it is"""
    db = pl.db
    keys_ = {r['name']: _set(r['sealed']) for r in db.q('select name, sealed from askcat_providers where user_id = ? order by name', pl.uid)}
    try:
        mcp = {r['name']: _set(r['sealed'] or r['k']) for r in db.q('select s.name, s.sealed, (select count(*) from askcat_mcp_keys k where k.server_id = s.id) k from askcat_mcp_servers s where s.user_id = ? order by s.name', pl.uid)}
    except Exception:
        mcp = {}
    try:
        import time
        tokens = _set(db.one("select count(*) n from sessions where user_id = ? and kind = 'token' and client like ? and expires_at > ?", pl.uid, pl.p.CLI + '%', time.time())['n'])
    except Exception:
        tokens = 'not known'
    return {'keys': keys_, 'mcp_server_keys': mcp, 'agent_tokens': tokens}


def read(pl: Place, page: dict | str | None = None) -> dict:
    """What the `settings` tool gives (`page`: what askcat's open page said of its own settings, or why it couldn't: page_read)"""
    most = perm.of(pl.db, pl.uid)['most']
    return {'chat': chat_now(pl) or 'a temporary chat: its settings are in the page only', 'account': account_now(pl),
            'admin_limit_mode': most or 'all', 'secrets': secrets_masked(pl),
            'page_only': page if page is not None else NO_PAGE,
            'note': ("Keys and tokens are only said to be set or not. Changed with change_settings (one card): every setting above but those under "
                     "secrets and page_only; mode and new_chat_mode only to a stricter one; allowed only by taking tools out. Those under page_only "
                     "(language, default_model, text_size: this browser's) with change_page_settings, through askcat's open page. Keys, tokens, "
                     "the admin's settings and loosening the mode are changed by the person in the page.")}


# ---------- the page's own (corecat 1.13's page tools: web/src/pageTools.ts answers them) ----------
NO_PAGE = ("No askcat page is open in a browser right now, so its language, default model and text size (kept in the browser) can't be "
           "read or changed. Tell the person to open askcat in a tab, then ask again.")
PAGE_WHAT = "Read the settings askcat's open page keeps in this browser: language (auto, en, ko), default model for new chats, text size. (페이지 설정 보기)"
PAGE_CHANGE_WHAT = ("Change the settings askcat's open page keeps in this browser, shown to the person as one card (a box for each) and undone "
                    "as one step: language (auto: as the browser, en, ko), default_model (<source>/<model>, as the model picker names it), "
                    f"text_size ({', '.join(TEXT_SIZES)}). Give only those to change. (페이지 설정 바꾸기)")
PAGE_PARAMS = {'language': {'type': 'string', 'enum': ['auto', 'en', 'ko'], 'description': 'auto (as the browser), en or ko'},
               'default_model': {'type': 'string', 'description': 'The model new chats start with, as <source>/<model>'},
               'text_size': {'type': 'string', 'enum': list(TEXT_SIZES), 'description': "The chats' text size"}}


def page_tools(app):
    """askcat's page tools, said to corecat (App.page_tool): answered by the account's newest open askcat page"""
    app.page_tool('page_settings', PAGE_WHAT, kind='read', limit=20, label={'en': 'Page settings', 'ko': '페이지 설정 보기'})
    app.page_tool('change_page_settings', PAGE_CHANGE_WHAT, PAGE_PARAMS, optional=PAGE, kind='change', limit=30, step=True,
                  label={'en': 'Change page settings', 'ko': '페이지 설정 바꾸기'})


def _tool_error():
    try:
        from corecat.tools import ToolError
        return ToolError
    except ImportError:
        return None


def _page_said(e) -> str:
    """A page tool's failure, in plain words for the model"""
    code, message = getattr(e, 'code', ''), getattr(e, 'message', '') or str(e)
    if code == 'no-page':
        return NO_PAGE
    if code == 'timeout':
        return "askcat's open page didn't answer in time, so this browser's settings weren't read or changed. Tell the person to look at the askcat tab, then ask again."
    return message or 'The page could not do it.'


def _has_page_tools(core) -> bool:
    reg = getattr(core, 'tools', None)
    try:
        return reg is not None and hasattr(reg, 'card_view') and 'change_page_settings' in reg.plugins.apps[APP].tools and _tool_error() is not None
    except Exception:
        return False


async def page_read(pl: Place) -> dict | str:
    """What askcat's open page says of its own settings ({language, default_model, text_size, language_shown}), or why it can't (words)"""
    if not _has_page_tools(pl.core):
        return NO_PAGE
    try:
        res = await pl.core.tools.acall(pl.user, APP, 'page_settings', {}, by=APP, lang=pl.ui or 'en')
        with res:
            got = res.data
    except _tool_error() as e:
        return _page_said(e)
    if not isinstance(got, dict):
        return 'The page said nothing of its settings.'
    out = {k: got[k] for k in PAGE if isinstance(got.get(k), str)}
    if isinstance(got.get('language_shown'), str):
        out['language_shown'] = got['language_shown'][:8]
    return out


def page_undo(core, user, changes: list, direction: str) -> dict:
    """askcat's @app.undo for a step change_page_settings made: handed to the account's newest open askcat page (blocking: from a worker
    thread, as corecat's steps run). None open: skipped, saying so"""
    try:
        got = core.on_page(user, APP, 'undo', {'changes': changes, 'direction': direction}, seconds=20)
    except Exception as e:
        why = 'no askcat page is open: open askcat in a tab, then undo again' if getattr(e, 'code', '') == 'no-page' else (getattr(e, 'message', '') or type(e).__name__)
        return {'done': 0, 'skipped': [{'id': str(c.get('name') or ''), 'why': why[:200]} for c in changes]}
    skipped = [{'id': str(x.get('id') or '')[:40], 'why': str(x.get('why') or '')[:200]} for x in got.get('skipped') or [] if isinstance(x, dict)]
    done = got.get('done') if isinstance(got.get('done'), int) and not isinstance(got.get('done'), bool) else 0
    return {'done': max(0, min(done, len(changes))), 'skipped': skipped}


# ---------- checking a change ----------
def _bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.lower() in ('on', 'true', 'yes', '켜기', '켜'):
        return True
    if isinstance(v, str) and v.lower() in ('off', 'false', 'no', '끄기', '꺼'):
        return False
    raise Refused('on or off (true or false)')


def _models_known(pl: Place) -> set:
    db = pl.db
    names = {r['name'] for r in db.q('select name from askcat_sources')} | {r['name'] for r in db.q('select name from askcat_providers where user_id = ?', pl.uid)}
    try:
        from . import groups
        names |= {g['name'] for g in groups.rows(db, None)} | {g['name'] for g in groups.rows(db, pl.uid)}
    except Exception:
        pass
    return names


def _model(pl: Place, v, extra=()) -> str:
    if not isinstance(v, str) or not (v in extra or MODEL.match(v)):
        raise Refused('a model as <source>/<model>, as the model picker names it' + (f", or {', '.join(extra)}" if extra else ''))
    if v not in extra and v.split('/', 1)[0] not in _models_known(pl):
        raise Refused(f"no source {v.split('/', 1)[0]} on this server or among the person's keys")
    return v


def checked(pl: Place, name: str, value, now: dict):
    """The value a setting is changed to, as kept; Refused with why"""
    if name in PAGE:
        raise Refused("this browser's own, in askcat's page: change it with change_page_settings, not here")
    if name not in LABEL:
        raise Refused(f"no such setting. The settings: {', '.join(LABEL)}")
    if name in CHAT and now.get('chat') is None:
        raise Refused('this is a temporary chat: its settings are changed in the page')
    was = (now['chat'] if name in CHAT else now['account'])[name]
    if name == 'model':
        return _model(pl, value)
    if name == 'reasoning':
        v = 'off' if value is False else value
        if v not in LEVELS:
            raise Refused(', '.join(LEVELS))
        return v
    if name == 'web':
        if value not in WEB:
            raise Refused(', '.join(WEB))
        return value
    if name in ('mode', 'new_chat_mode'):
        if value not in perm.RULES:
            raise Refused(', '.join(perm.RULES))
        if not perm.no_looser(value, was):
            raise Refused(f'only a stricter one than "{was}" can be set by a tool: loosening it is the person\'s own, in the page')
        return value
    if name in ('workspace', 'memory_use', 'memory_auto', 'memory_temp_chats'):
        return _bool(value)
    if name == 'skills':
        if not isinstance(value, list) or len(value) > 100 or not all(isinstance(x, str) and 0 < len(x) <= 120 for x in value):
            raise Refused('a list of skill names (["*"]: all of the account\'s; "-<app>:<name>": one of an app\'s turned off)')
        return list(dict.fromkeys(value))
    if name == 'mcp':
        if not isinstance(value, dict) or not all(isinstance(k, str) and v in ('read', 'all', 'off') for k, v in value.items()):
            raise Refused('{server name: "read", "all" or "off"} (a server left out stays as it is)')
        known = {r['name'] for r in pl.db.q('select name from askcat_mcp_servers where user_id = ?', pl.uid)}
        if bad := [k for k in value if k not in known]:
            raise Refused(f"no MCP server {', '.join(bad)} of the person's" + (f" (theirs: {', '.join(sorted(known))})" if known else ''))
        out = dict(was)
        for k, v in value.items():
            if v == 'off':
                out.pop(k, None)
            else:
                out[k] = v
        return out
    if name == 'allowed':
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise Refused('the list of tools still allowed in this chat')
        if more := [x for x in value if x not in was]:
            raise Refused(f"a tool can only be taken out of it here; {', '.join(more)} can be allowed by the person on a card, or in the page")
        return sorted(set(value))
    if name == 'skills_new_chats':
        if value not in skills.NEW_CHATS:
            raise Refused(', '.join(skills.NEW_CHATS))
        return value
    if name.startswith('helper_'):
        return _model(pl, value, ('auto', 'off'))
    if name.startswith('profile_'):
        most = pl.p.PROFILE_KEYS[name[len('profile_'):]]
        if not isinstance(value, str) or len(value) > most:
            raise Refused(f'text, up to {most} characters')
        return value.strip()
    raise Refused('not one a tool changes')


def plan(pl: Place, args: dict) -> list[tuple[str, object, object]]:
    """[(name, was, to)] of a change_settings call: those that change anything. Refused for the first that can't be"""
    got = args.get('set')
    if not isinstance(got, dict) or not got:
        raise Refused('give `set`: {setting: value, ...}, one or more settings at once')
    if len(got) > MOST:
        raise Refused(f'at most {MOST} settings at once')
    now = {'chat': chat_now(pl), 'account': account_now(pl)}
    out = []
    for name, value in got.items():
        try:
            to = checked(pl, name, value, now)
        except Refused as e:
            raise Refused(f'{name}: {e}') from None
        was = (now['chat'] if name in CHAT else now['account'])[name]
        if to != was:
            out.append((name, was, to))
    return out


# ---------- the card ----------
def said(name: str, v, lang: str) -> str:
    w = WORDS.get(lang, WORDS['en'])
    if isinstance(v, bool):
        return w['on'] if v else w['off']
    if name in ('mode', 'new_chat_mode') and v in MODE_WORD:
        return MODE_WORD[v][lang == 'ko']
    if v in ('auto', 'always', 'off', 'all', 'none') and not name.startswith('profile_'):
        return w[v]
    if isinstance(v, list):
        return ', '.join(v) if v else w['none']
    if isinstance(v, dict):
        return ', '.join(f'{k} ({x})' for k, x in sorted(v.items())) if v else w['none']
    v = ' '.join(str(v).split())
    return (v[:120] + '…' if len(v) > 120 else v) or w['unset']


def card(pl: Place, args: dict, lang: str) -> tuple[str, dict, dict | None]:
    """(the card's text, the arguments, its view: a box for each setting)"""
    changes = plan(pl, args)
    if not changes:
        raise Refused('nothing to change: every one is set so already')
    w = WORDS.get(lang, WORDS['en'])
    rows = [{'id': n, 'text': f"{LABEL[n][lang == 'ko']}: {said(n, a, lang)} → {said(n, b, lang)}"} for n, a, b in changes]
    text = f"{w['head']} ({w['one'] if len(rows) == 1 else w['n'].format(n=len(rows))}):\n" + '\n'.join(f"- {r['text']}" for r in rows)
    try:
        from corecat import views as V
        view = V.view(V.checks('settings', rows), summary=w['head'])
    except Exception:
        view = None
    return f"{text}\n{w['undo']}", args, view


# ---------- making the change, and undoing it ----------
def _put_chat(pl: Place, cid: str, fields: dict):
    """The chat's record changed as the page changes it: its title, model and time as they are, the fields given"""
    from .apptools import sync_put
    rec = pl.p.trash_of(pl.uid, cid) or {}
    body = {'k': 'chat', 'id': cid, 'title': rec.get('title') or '', 'model': fields.pop('model', rec.get('model') or ''), 'at': rec.get('at') or 1,
            **({'named': True} if rec.get('named') else {})}
    for k, v in fields.items():
        body[{'reasoning': 'think', 'workspace': 'work'}.get(k, k)] = (False if v == 'off' else v) if k == 'reasoning' else v
    sync_put(pl.core, pl.uid, body)


def put(pl: Place, name: str, to, was=None, cid: str | None = None):
    """One setting set to `to` (`was`: what it was, for `allowed`)"""
    db = pl.db
    if name in CHAT:
        cid = cid or pl.chat()
        if not cid:
            raise Refused('no chat')
        if name == 'allowed':
            from .apptools import sync_put
            for t in sorted(set(was or []) - set(to)):
                sync_put(pl.core, pl.uid, {'k': 'allow', 'id': cid, 'tool': t, 'on': False})
            for t in sorted(set(to) - set(was or [])):
                sync_put(pl.core, pl.uid, {'k': 'allow', 'id': cid, 'tool': t, 'on': True})
        else:
            _put_chat(pl, cid, {name: to})
    elif name == 'new_chat_mode':
        perm.keep(db, pl.uid, mode=to)
    elif name.startswith('memory_'):
        memory.choose(db, pl.uid, **{{'memory_use': 'use', 'memory_auto': 'auto', 'memory_temp_chats': 'temp'}[name]: to})
        memory.moved(pl.core, pl.uid)
    elif name == 'skills_new_chats':
        skills.keep_new_chats(db, pl.uid, to)
    elif name.startswith('helper_'):
        suits.keep(db, pl.uid, name[len('helper_'):], to)
    elif name.startswith('profile_'):
        prof = dict(pl.p._profile_of(pl.uid))
        k = name[len('profile_'):]
        if to:
            prof[k] = to
        else:
            prof.pop(k, None)
        import time
        db.run('insert into askcat_profile (user_id, body, changed_at) values (?, ?, ?) on conflict(user_id) do update set body = excluded.body, changed_at = excluded.changed_at',
               pl.uid, json.dumps(prof), time.time())


def do(pl: Place, args: dict, lang: str, keep=None, stepped=None) -> str:
    """change_settings run: those ticked on the card (`keep`: the ids still ticked; None: all), as one step"""
    changes = [c for c in plan(pl, args) if keep is None or c[0] in keep]
    if not changes:
        return 'change_settings was not done: the person approved none of it.'
    w = WORDS.get(lang, WORDS['en'])
    label = {'en': WORDS['en']['step'].format(names=', '.join(LABEL[n][0] for n, _, _ in changes))[:200],
             'ko': WORDS['ko']['step'].format(names=', '.join(LABEL[n][1] for n, _, _ in changes))[:200]}
    cid = pl.chat()
    steps = getattr(pl.core, 'steps', None)
    if steps is not None:
        with steps.open(SimpleNamespace(user=pl.user, app=APP), label) as step:
            for n, a, b in changes:
                step.undo({'k': 'setting', 'name': n, 'before': a, 'after': b, **({'chat': cid} if n in CHAT else {})})
            for n, a, b in changes:
                put(pl, n, b, a, cid)
        if stepped is not None and step.saved and step.changes:
            from .apptools import step_of
            if s := step_of(step.public()):
                stepped(s)
    else:
        for n, a, b in changes:
            put(pl, n, b, a, cid)
    left = [n for n in (args.get('set') or {}) if keep is not None and n not in keep]
    return ('Changed: ' + '; '.join(f'{n}: {said(n, a, "en")} -> {said(n, b, "en")}' for n, a, b in changes) + '.'
            + (f" Left as they were, unticked by the person: {', '.join(left)}." if left else '') + f" ({w['undo']})")


def undo(core, user, changes: list, direction: str, plugin) -> dict:
    """askcat's @app.undo for a step change_settings made: each setting back as it was (undo), or as it was set (redo)"""
    done, skipped = 0, []
    for c in changes:
        n = c.get('name')
        if n not in LABEL:
            skipped.append({'id': str(n or ''), 'why': 'not a setting'})
            continue
        pl = Place(plugin, user, lambda: c.get('chat'))
        to, was = (c.get('before'), c.get('after')) if direction == 'undo' else (c.get('after'), c.get('before'))
        try:
            if n in CHAT and not pl.record():
                raise Refused('the chat is gone')
            put(pl, n, to, was, c.get('chat'))
            done += 1
        except Exception as e:
            skipped.append({'id': n, 'why': str(e)[:200] or type(e).__name__})
    return {'done': done, 'skipped': skipped}


# ---------- the tools ----------
READ_WHAT = ("Read askcat's own settings now: this chat's (model, reasoning, web search, what it may do by itself, workspace, skills, MCP servers, "
             "tools allowed in it), the account's (new chats' mode, memory, skills in new chats, helper models, personal settings) and whether "
             "keys and tokens are set (never what they are), and what askcat's open page keeps in this browser (language, default model, text size). (설정 보기)")
CHANGE_WHAT = ("Change askcat's own settings, many at once, shown to the person as one card (a box for each) and undone as one step: `set` is "
               "{setting: value}. Settings: model (<source>/<model>), reasoning (off, low, medium, high), web (auto, always, off), mode (ask, read, "
               "plan, all: only stricter), workspace (true/false), skills (list of names), mcp ({server: read|all|off}), allowed (the tools still "
               "allowed: only taking out), new_chat_mode (only stricter), memory_use, memory_auto, memory_temp_chats (true/false), skills_new_chats "
               "(none, all), helper_draw, helper_see, helper_hear, helper_ask (auto, off or a model), profile_name, profile_job, profile_about, "
               "profile_assistant, profile_style (text). The language, default model and text size: change_page_settings. Keys, tokens and the admin's settings are the person's, in the page. (설정 바꾸기)")


def tools(plugin, user, chat, ui: str | None, lang: str, stepped=None, change: bool = True) -> list:
    from .tools import Tool, Wrong
    pl = Place(plugin, user, chat, ui or lang)  # (next-49: the run's language when the page didn't say it, never English by default)

    async def read_run(v, a, once):
        return json.dumps(read(pl, await page_read(pl)), ensure_ascii=False)

    def change_plan(v, a):
        try:
            return card(pl, a, lang)
        except Refused as e:
            return Wrong(f'change_settings: {e} Nothing was done.') if 'no such setting' in str(e) or 'give `set`' in str(e) else f'change_settings: {e} Nothing was done.'

    async def change_run(v, a, once, view=None, answer=None):
        keep = None
        if view is not None and answer is not None:
            keep = set((answer or {}).get('settings') or [])
        try:
            return do(pl, a, lang, keep, stepped)
        except Refused as e:
            return f'change_settings failed: {e} Nothing was done.'
    async def page_plan(v, a):
        """The card, as askcat's open page words it (corecat's card_view: on a thread, as it waits for the page's answer)"""
        try:
            got = await asyncio.to_thread(pl.core.tools.card_view, user, APP, 'change_page_settings', a, lang)
        except _tool_error() as e:
            said_ = f'change_page_settings: {_page_said(e)} Nothing was done.'
            return Wrong(said_) if getattr(e, 'code', '') == 'bad-args' else said_
        text = str(got.get('text') or '')
        return (text, a, got['view']) if got.get('view') else (text, a)

    async def page_run(v, a, once, view=None, answer=None):
        try:
            res = await pl.core.tools.acall(user, APP, 'change_page_settings', a, by=APP, lang=lang, **({'view': view, 'answer': answer} if view is not None else {}))
        except _tool_error() as e:
            if getattr(e, 'code', '') == 'declined':
                return 'change_page_settings was not done: the person approved none of it.'
            return f'change_page_settings failed: {_page_said(e)} Nothing was done.'
        with res:
            text = res.for_model()
            if getattr(res, 'undo', None) is not None and stepped is not None:
                from .apptools import step_of
                try:
                    s_ = step_of(res.public().get('undo'))
                except Exception:
                    s_ = None
                if s_:
                    stepped(s_)
        return text

    out = [Tool('settings', READ_WHAT, {}, read_run, 'read')]
    if change:
        out.append(Tool('change_settings', CHANGE_WHAT, {'set': {'type': 'object', 'description': '{setting: value, ...}'}}, change_run, 'change', change_plan,
                        also=lambda v, a: {'app': APP, 'step': True}))
        if _has_page_tools(pl.core):
            out.append(Tool('change_page_settings', PAGE_CHANGE_WHAT, PAGE_PARAMS, page_run, 'change', page_plan, optional=PAGE,
                            also=lambda v, a: {'app': APP, 'step': True}))
    return out


# (a question about askcat's own settings: the tools given to the server's own models only then; an outside model always has them)
ASKED = re.compile(r'설정|모델|추론|웹 ?검색|메모리|기억|스킬|권한|작업 ?공간|도우미|내 이름|답변 방식|MCP|스스로|허용|글자 ?크기|언어|'
                   r'\b(settings?|model|reasoning|think(ing)?|web search|memory|skills?|permissions?|mode|workspace|helper|profile|mcp|by itself|allow(ed|ing)?|text size|font size|language)\b', re.I)


def asked(words: str) -> bool:
    return bool(ASKED.search(words or ''))
