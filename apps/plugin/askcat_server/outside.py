"""What programs outside the browser read of an account's askcat, with an agent's token (POST /tokens; plugin.py's `_holder`): askcat-mcp
(apps/mcp) and the terminal app `askcat` (apps/cli). Read only, and only the account's own:
- its chats, listed and searched, and one with its turns (the account's chats are corecat's sync: made.chats reads them as the server has them);
- its memories, as askcat-web shows them (the words, not the settings);
- the other apps' tools (corecat's registry, through apptools.py), as far as the admin lets the account use them; those beyond the token's
  scopes listed but marked, and refused when called.
A chat is written to by the same means askcat-web uses: the account's sync (/sync/ops) and /chat (apps/cli does)."""
import re

from . import apptools, exporter, made, mcpout

MOST = 200          # (chats in one listing at most)
SNIPPET = 160       # (characters of the words around what was searched for)
FIRST = 120         # (characters of a chat's first line, as listed)
CHAT_ID = re.compile(r'^[A-Za-z0-9_-]{1,64}$')


def _alive_chats(db, uid: int) -> dict | None:
    data = made.chats(db, uid)
    if data is None:
        return None
    return {cid: c for cid, c in exporter._alive(data).items() if c.get('kind') != 'group'}


def top(db, uid: int) -> float:
    """The place a new chat takes at the top of the list (as askcat-web's topRank(null)): before all there"""
    ranks = [c['rank'] for c in (made.chats(db, uid) or {}).values() if c.get('parent') is None and isinstance(c.get('rank'), (int, float)) and not isinstance(c.get('rank'), bool)]
    return min([0, *ranks]) - 1


def _title(c: dict) -> str:
    """As the list shows it: the person's name for it, else the light model's, else its first words"""
    return str((c.get('auto') if not c.get('named') and c.get('auto') else c.get('title')) or '')


def _words(q: str) -> list[str]:
    return [w for w in q.lower().split() if w][:12]


def _snippet(text: str, word: str) -> str:
    at = text.lower().find(word)
    if at < 0:
        return ''
    start = max(0, at - SNIPPET // 3)
    piece = ' '.join(text[start:start + SNIPPET].split())
    return ('…' if start else '') + piece + ('…' if start + SNIPPET < len(text) else '')


def listing(db, uid: int, q: str = '', limit: int = 50, offset: int = 0) -> dict:
    """{chats: [{id, title, model, at, turns, first?, snippet?}], more, top}: the newest first; `top`: the rank a new chat takes at the top. `q`: each of its words in the chat's title or turns
    (any case); the first turn that has the first word gives the snippet"""
    data = _alive_chats(db, uid)
    if data is None:
        return {'chats': [], 'more': False, 'top': -1, 'unreadable': True}
    words, out = _words(q), []
    for cid, c in data.items():
        turns = [t for t in c.get('turns') or [] if isinstance(t, dict)]
        row = {'id': cid, 'title': _title(c), 'model': str(c.get('model') or ''), 'at': c.get('at') or 0, 'turns': len(turns)}
        first = next((str(t.get('content') or '') for t in sorted(turns, key=lambda t: t.get('at') or 0) if t.get('role') == 'user' and str(t.get('content') or '').strip()), '')
        if first:  # (the first line the person wrote: the terminal app's picker shows it)
            row['first'] = ' '.join(first.strip().split('\n', 1)[0].split())[:FIRST]
        if words:
            title = row['title'].lower()
            texts = [str(t.get('content') or '') for t in turns]
            whole = title + '\n' + '\n'.join(x.lower() for x in texts)
            if not all(w in whole for w in words):
                continue
            if words[0] not in title:
                row['snippet'] = next((s for s in (_snippet(x, words[0]) for x in texts) if s), '')
        out.append(row)
    out.sort(key=lambda r: r['at'] if isinstance(r['at'], (int, float)) else 0, reverse=True)
    limit = max(1, min(MOST, limit))
    offset = max(0, offset)
    return {'chats': out[offset:offset + limit], 'more': len(out) > offset + limit, 'top': top(db, uid)}


def _turn(t: dict) -> dict:
    out = {k: t[k] for k in ('id', 'role', 'content', 'model', 'at', 'error', 'stopped', 'thought', 'quote') if t.get(k) not in (None, '')}
    files = [f for f in t.get('files') or [] if isinstance(f, dict)]
    if files:
        out['files'] = [{k: f[k] for k in ('node', 'name', 'type', 'size') if k in f} for f in files]
    web = t.get('web')
    if isinstance(web, dict) and isinstance(web.get('sources'), list):
        out['sources'] = [{'title': s.get('title'), 'url': s.get('url')} for s in web['sources'] if isinstance(s, dict) and s.get('url')][:40]
    return out


def one(db, uid: int, cid: str) -> dict | None:
    """The chat with its turns, oldest first; None: no such chat (or it's in the trash, or a group)"""
    if not CHAT_ID.match(cid):
        return None
    data = _alive_chats(db, uid)
    c = (data or {}).get(cid)
    if not c:
        return None
    turns = sorted((t for t in c.get('turns') or [] if isinstance(t, dict)), key=lambda t: (t.get('at') or 0, t.get('role') != 'user'))
    return {'id': cid, 'title': _title(c), 'record_title': str(c.get('title') or ''), 'model': str(c.get('model') or ''), 'at': c.get('at') or 0,
            **({'think': c['think']} if c.get('think') not in (None, False) else {}), **({'web': c['web']} if c.get('web') else {}),
            **({'mode': c['mode']} if c.get('mode') else {}), **({'work': True} if c.get('work') else {}),
            # (what its Apps and Skills menus have on: the terminal app sends them with each question, as the web does)
            **{k: [x for x in c[k] if isinstance(x, str)] for k in ('apps', 'reads', 'skills') if isinstance(c.get(k), list) and c[k]},
            # (each app's Read only or All, as set in its Apps menu (apptools.levels_of), and its outside MCP servers: an agent's token is given
            # their keys as the providers', mcpout.py)
            **({'levels': apptools.levels_of(c['levels'])} if isinstance(c.get('levels'), dict) and apptools.levels_of(c['levels']) else {}),
            **({'mcp': mcpout.chosen(c['mcp'])} if isinstance(c.get('mcp'), dict) and mcpout.chosen(c['mcp']) else {}),
            'turns': [_turn(t) for t in turns]}


def tools(core, user, scopes: list[str] | None) -> list[dict]:
    """The apps' tools an outside client may see (None: a browser's), in MCP's shape: {name, description, inputSchema, annotations, kind,
    app}. Those of apps the admin keeps from the account, or turned off, are left out (the person can't get them). Those beyond the token's
    scopes are listed all the same, marked (`allowed: false`, `needs`, and a first line saying so), so the program knows they're there and
    how to get them; calling one is refused (task 37). The registry's MCP hints are passed on as they are"""
    from .agents import blocks
    from .apptools import NOT_ALLOWED_LINE, needs_scope, usable
    out = []
    for t in usable(core, user):
        row = {'name': t['full'], 'description': t['description'], 'inputSchema': t['parameters'], 'annotations': t['annotations'], 'kind': t['kind'], 'app': t['app'],
               **({'touches': t['touches']} if t['touches'] else {})}
        if blocks(scopes, t['kind']):
            need = needs_scope(t['kind'])
            row.update(allowed=False, needs=need, description=NOT_ALLOWED_LINE.format(need=need) + '\n' + row['description'])
        out.append(row)
    return out
