"""askcat-mcp: an MCP server over an askcat server, for any MCP client (OpenCode through `askcat code`, Claude Code, Codex CLI, Gemini CLI,
Goose, Claude Desktop…). It runs on the person's computer and asks their askcat server with an agent's token (made on askcat-web's
settings, or `askcat login`); it keeps nothing.

Tools (all read only; nothing here writes to the account):
- ask: a question to one of the account's models, through the server's OpenAI-compatible endpoint (its keys stay on the server)
- list_models
- search_chats, read_chat: the person's askcat chats
- list_memories: what askcat remembers of the person
- web_search, read_web_page: the web, through the server's SearXNG and its own reader (the client's computer never visits the sites)
- and the tools the server lists for outside clients (GET /api/askcat/tools): the other apps' tools (corecat's registry), those beyond the
  token's scopes marked as not allowed (the server's words on calling one say how to get them), loaded here as they are listed.

Transports: stdio (the default), or streamable HTTP on this computer only (`--http`, 127.0.0.1).

Where the server and the token come from, the first found: ASKCAT_SERVER and ASKCAT_TOKEN; the terminal app's sign-in (config.json, see
`config_path`; `askcat login` writes it)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import mcp.types as types
from mcp.server.lowlevel import Server

try:
    from importlib.metadata import version as _v
    VERSION = _v('askcat-mcp')
except Exception:  # (run from the folder)
    VERSION = '0.0.0'

API = '/api/askcat'
TIMEOUT = httpx.Timeout(30.0, read=600.0)  # (a model's answer may take minutes: the server's own on a CPU)
LISTED_FOR = 60.0  # (seconds the server's list of tools is kept before it's asked again)
MOST_TEXT = 100_000  # (characters of one tool's answer)


# ---------- where ----------
def config_path() -> Path:
    """The terminal app's config.json (the same place as apps/cli's `config_path`)"""
    if os.environ.get('ASKCAT_CONFIG'):
        return Path(os.environ['ASKCAT_CONFIG'])
    if sys.platform == 'win32':
        return Path(os.environ.get('APPDATA') or Path.home() / 'AppData' / 'Roaming') / 'askcat' / 'config.json'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'askcat' / 'config.json'
    return Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'askcat' / 'config.json'


class NotSignedIn(Exception):
    pass


def signed_in() -> tuple[str, str, str]:
    """(server, token, default model or '')"""
    server, token = os.environ.get('ASKCAT_SERVER', '').strip(), os.environ.get('ASKCAT_TOKEN', '').strip()
    model = os.environ.get('ASKCAT_MODEL', '').strip()
    if not (server and token):
        try:
            got = json.loads(config_path().read_text())
        except (OSError, ValueError):
            got = {}
        server, token = server or str(got.get('server') or ''), token or str(got.get('token') or '')
        model = model or str(got.get('model') or '')
    if not (server and token):
        raise NotSignedIn('not signed in: run `askcat login`, or set ASKCAT_SERVER and ASKCAT_TOKEN')
    return server.rstrip('/'), token, model


# ---------- the server ----------
class Askcat:
    def __init__(self, server: str, token: str, model: str = '', transport: httpx.AsyncBaseTransport | None = None):
        self.server, self.model = server, model
        self.http = httpx.AsyncClient(base_url=server, headers={'Authorization': f'Bearer {token}', 'User-Agent': f'askcat-mcp/{VERSION}'},
                                      timeout=TIMEOUT, transport=transport)
        self._listed: tuple[float, list[dict]] = (-LISTED_FOR, [])

    async def get(self, path: str, **params) -> Any:
        return self._answer(await self.http.get(API + path, params={k: v for k, v in params.items() if v not in (None, '')}))

    async def post(self, path: str, body: dict) -> Any:
        return self._answer(await self.http.post(API + path, json=body))

    @staticmethod
    def _answer(r: httpx.Response) -> Any:
        if r.status_code == 401:
            raise RuntimeError('the server did not take the token (ended, or expired): make a new one with `askcat login`')
        if r.status_code >= 400:
            try:
                got = r.json()
                why = got.get('detail') or (got.get('error') or {}).get('message')
            except (ValueError, AttributeError):
                why = None
            if r.status_code == 403 and why:  # (a tool not for this token or account: the server's words say what to do, as they are)
                raise RuntimeError(str(why))
            raise RuntimeError(f'the server said {r.status_code}' + (f': {why}' if why else ''))
        return r.json()

    async def models(self) -> list[dict]:
        return [m for m in (await self.get('/v1/models')).get('data', []) if not m.get('image') and not m.get('offline')]

    async def server_tools(self) -> list[dict]:
        at, tools = self._listed
        if time.monotonic() - at >= LISTED_FOR:
            try:
                tools = [t for t in (await self.get('/tools')).get('tools', []) if isinstance(t, dict) and isinstance(t.get('name'), str)]
            except (RuntimeError, httpx.HTTPError, ValueError):
                tools = []  # (an older server, or none reachable: only this program's own)
            self._listed = (time.monotonic(), tools)
        return tools


# ---------- the tools ----------
def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {'type': 'object', 'properties': props, **({'required': required} if required else {}), 'additionalProperties': False}


READ = types.ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
WEB = types.ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True)
OWN = [
    types.Tool(name='ask', description="Ask one of the person's askcat models a question and get its answer. The model runs on the person's "
               "askcat server, or at a provider the person set up there; nothing is kept as a chat.",
               input_schema=_obj({'prompt': {'type': 'string', 'description': 'The question, with all it needs'},
                                  'model': {'type': 'string', 'description': "A model id from list_models (default: the person's chosen one)"},
                                  'system': {'type': 'string', 'description': 'Instructions for the model, if any'}}, ['prompt']),
               annotations=WEB),
    types.Tool(name='list_models', description="The models the person may use on their askcat server: '<source>/<model>' ids.",
               input_schema=_obj({}), annotations=READ),
    types.Tool(name='search_chats', description="The person's askcat chats, newest first; with a query, those that have all its words (in the title or the messages).",
               input_schema=_obj({'query': {'type': 'string'}, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 20}}), annotations=READ),
    types.Tool(name='read_chat', description='One askcat chat, all its messages, by its id (from search_chats).',
               input_schema=_obj({'chat_id': {'type': 'string'}}, ['chat_id']), annotations=READ),
    types.Tool(name='list_memories', description='What askcat remembers about the person (facts and wishes they told it). Read only.',
               input_schema=_obj({}), annotations=READ),
    types.Tool(name='web_search', description="Search the web through the person's askcat server (its SearXNG). Results: title, address, a few words.",
               input_schema=_obj({'query': {'type': 'string'}}, ['query']), annotations=WEB),
    types.Tool(name='read_web_page', description="A public web page's text, read by the person's askcat server.",
               input_schema=_obj({'url': {'type': 'string'}}, ['url']), annotations=WEB),
]
OWN_NAMES = {t.name for t in OWN}
HINTS = {'title': 'title', 'readOnlyHint': 'read_only_hint', 'destructiveHint': 'destructive_hint', 'idempotentHint': 'idempotent_hint', 'openWorldHint': 'open_world_hint'}


def _fit(text: str) -> str:
    return text if len(text) <= MOST_TEXT else text[:MOST_TEXT] + f'\n\n[cut: {len(text) - MOST_TEXT} more characters]'


def _day(at) -> str:
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(at / 1000)) if isinstance(at, (int, float)) and at > 0 else ''


def chat_text(c: dict) -> str:
    lines = [f"# {c.get('title') or '(untitled)'}", f"id: {c['id']} · model: {c.get('model') or '?'}"]
    # (what its Apps menu has on: each app and outside MCP server, Read only or All; an app with no level set: as its model's default)
    levels, on = c.get('levels') or {}, []
    word = {'read': 'read only', 'all': 'all'}
    on += [f"{a} ({word.get(levels.get(a), 'as the model' + chr(39) + 's default')})" for a in c.get('apps') or []]
    on += [f'{a} (read only, attached from)' for a in c.get('reads') or [] if a not in (c.get('apps') or [])]
    on += [f"{s} (MCP server, {'all' if v == 'all' else 'read only'})" for s, v in (c.get('mcp') or {}).items()]
    if on:
        lines.append('apps on: ' + ', '.join(on))
    lines.append('')
    for t in c.get('turns', []):
        who = 'Person' if t.get('role') == 'user' else f"askcat ({t.get('model') or 'model'})" if t.get('role') == 'assistant' else t.get('role', '?')
        lines.append(f"## {who} · {_day(t.get('at'))}")
        if t.get('quote'):
            lines.append('\n'.join('> ' + x for x in str(t['quote']).split('\n')))
        lines.append(str(t.get('content') or ''))
        for f in t.get('files', []):
            lines.append(f"[attached: {f.get('name')} ({f.get('type')})]")
        if t.get('error'):
            lines.append(f"[error: {t['error']}]")
        for s in t.get('sources', []):
            lines.append(f"- {s.get('title') or ''} {s.get('url')}")
        lines.append('')
    return '\n'.join(lines)


async def call(a: Askcat, name: str, args: dict) -> str:
    """One tool's answer, as text (an error: RuntimeError, said to the client as the tool's error)"""
    if name == 'ask':
        model = str(args.get('model') or a.model or '')
        if not model:
            ms = await a.models()
            if not ms:
                raise RuntimeError('there is no model to ask on this server')
            model = ms[0]['id']
        messages = ([{'role': 'system', 'content': str(args['system'])}] if args.get('system') else []) + [{'role': 'user', 'content': str(args.get('prompt') or '')}]
        got = await a.post('/v1/chat/completions', {'model': model, 'messages': messages, 'stream': False})
        text = ((got.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
        return f'{text}\n\n[{model}]'
    if name == 'list_models':
        return '\n'.join(m['id'] for m in await a.models()) or 'No models.'
    if name == 'search_chats':
        got = await a.get('/chats', q=str(args.get('query') or ''), limit=int(args.get('limit') or 20))
        rows = [f"{c['id']}  {_day(c['at'])}  {c['title'] or '(untitled)'}  [{c['turns']} messages]" + (f"\n    {c['snippet']}" if c.get('snippet') else '') for c in got['chats']]
        return ('\n'.join(rows) + ('\n(more: ask with a larger limit, or a narrower query)' if got.get('more') else '')) if rows else 'No chats found.'
    if name == 'read_chat':
        return chat_text(await a.get('/chats/' + str(args.get('chat_id') or '').strip()))
    if name == 'list_memories':
        got = await a.get('/memories')
        items = got.get('items') or []
        head = '' if got.get('use', True) else '(The person has turned memory off in askcat: these are not used in their chats.)\n'
        return head + ('\n'.join(f"- {m['text']}" for m in items) if items else 'askcat remembers nothing of the person yet.')
    if name == 'web_search':
        got = await a.get('/web/search', q=str(args.get('query') or ''))
        rows = [f"{i}. {r['title']}\n   {r['url']}" + (f" ({r['date']})" if r.get('date') else '') + (f"\n   {r['text']}" if r.get('text') else '') for i, r in enumerate(got['results'], 1)]
        return '\n'.join(rows) or 'Nothing found.'
    if name == 'read_web_page':
        got = await a.get('/web/page', url=str(args.get('url') or ''))
        return f"# {got.get('title') or got['url']}\n{got['url']}\n\n{got['text']}"
    # (one of the apps' tools: asked of the server, which runs it or says why not. Also one it didn't list: kept from the account by the admin,
    # the server says so; else there's no such tool)
    try:
        return _said(await a.post('/tools/call', {'name': name, 'arguments': args}))
    except RuntimeError as e:
        if str(e).startswith('the server said 404'):
            raise RuntimeError(f'no such tool: {name}') from None
        raise


KIND_HINTS = {'read': {'readOnlyHint': True, 'destructiveHint': False}, 'change': {'readOnlyHint': False, 'destructiveHint': True},
              'lasting': {'readOnlyHint': False, 'destructiveHint': True}}


def _listed(t: dict) -> types.Tool:
    """A tool the server listed: its hints passed on as the server gave them (corecat's registry sets them by the tool's kind); a tool with
    none is given its kind's, and one of no known kind is taken as one that changes things, so clients ask first"""
    given = t.get('annotations') if isinstance(t.get('annotations'), dict) and t['annotations'] else KIND_HINTS.get(t.get('kind'), KIND_HINTS['change'])
    hints = {HINTS[k]: v for k, v in given.items() if k in HINTS}
    return types.Tool(name=t['name'], description=str(t.get('description') or ''), input_schema=t.get('inputSchema') or t.get('parameters') or _obj({}),
                      annotations=types.ToolAnnotations(**hints))


class Said(str):
    """A tool's answer as text, with the pictures of its result (askcat's `pictures`: [{type, label, size, data: base64}]), given to the
    client as MCP image content"""
    pictures: tuple = ()


PICTURE_TYPES = ('image/png', 'image/jpeg', 'image/webp')


def _said(got: dict) -> str:
    """A server tool's answer as text: MCP's shape ({content: [{type: text, text}], isError}) or askcat's ({content: text | json, files?,
    pictures?}, or {error}). With pictures: a Said"""
    if isinstance(got.get('error'), dict):
        raise RuntimeError(str(got['error'].get('message') or 'the tool failed'))
    c = got.get('content')
    if isinstance(c, list):
        text = '\n'.join(str(p.get('text') or '') for p in c if isinstance(p, dict) and p.get('type') == 'text')
        if got.get('isError'):
            raise RuntimeError(text or 'the tool failed')
    else:
        text = c if isinstance(c, str) else json.dumps(c, ensure_ascii=False, indent=1)
    for f in got.get('files') or []:
        if isinstance(f, dict):
            text += f"\n\n[file: {f.get('name')} ({f.get('type')}, {f.get('size')} bytes)]" + (f"\n{f['text']}" if isinstance(f.get('text'), str) else '')
    pics = [p for p in got.get('pictures') or [] if isinstance(p, dict) and p.get('type') in PICTURE_TYPES and isinstance(p.get('data'), str)][:8]
    if not pics:
        return text
    out = Said(text)
    out.pictures = tuple(pics)
    return out


def content_of(text: str) -> list:
    """A tool's answer as MCP content: its text, then each picture's label (a text) and the picture ({type: image, data, mimeType})"""
    pics = getattr(text, 'pictures', ())
    out = [types.TextContent(text=_fit(text))] if text or not pics else []
    for p in pics:
        out += [types.TextContent(text=f"Picture: {p.get('label') or 'no label'}"), types.ImageContent(data=p['data'], mime_type=p['type'])]
    return out


def make(a: Askcat | None = None) -> Server:
    """The MCP server (its `askcat`: made on the first call, from the sign-in, unless given)"""
    held: dict[str, Askcat] = {'a': a} if a else {}

    def askcat() -> Askcat:
        if 'a' not in held:
            held['a'] = Askcat(*signed_in())
        return held['a']

    async def list_tools(ctx, params) -> types.ListToolsResult:
        try:
            listed = [_listed(t) for t in await askcat().server_tools() if t['name'] not in OWN_NAMES]
        except NotSignedIn:
            listed = []
        return types.ListToolsResult(tools=[*OWN, *listed])

    async def call_tool(ctx, params) -> types.CallToolResult:
        try:
            return types.CallToolResult(content=content_of(await call(askcat(), params.name, params.arguments or {})))
        except (NotSignedIn, RuntimeError) as e:
            return types.CallToolResult(content=[types.TextContent(text=str(e))], is_error=True)
        except httpx.HTTPError as e:
            return types.CallToolResult(content=[types.TextContent(text=f'the askcat server could not be reached ({type(e).__name__})')], is_error=True)

    return Server('askcat', version=VERSION, title='askcat',
                  instructions="Tools over the person's askcat (their CSW Studio server's LLMs): ask its models, read their chats and memories, search the web through it.",
                  on_list_tools=list_tools, on_call_tool=call_tool)


async def _stdio(server: Server):
    from mcp.server.stdio import stdio_server
    async with stdio_server() as (r, w):
        await server.run(r, w, server.create_initialization_options())


def main(argv: list[str] | None = None):
    p = argparse.ArgumentParser(prog='askcat-mcp', description="An MCP server over your askcat server's models, chats, memories and web search.")
    p.add_argument('--http', action='store_true', help='serve streamable HTTP on 127.0.0.1 (at /mcp) instead of stdio')
    p.add_argument('--port', type=int, default=8737, help='the port for --http (default 8737)')
    p.add_argument('--version', action='version', version=f'askcat-mcp {VERSION}')
    o = p.parse_args(argv)
    server = make()
    if not o.http:
        import anyio
        anyio.run(_stdio, server)
        return
    import uvicorn
    print(f'askcat-mcp: http://127.0.0.1:{o.port}/mcp', file=sys.stderr, flush=True)
    uvicorn.run(server.streamable_http_app(host='127.0.0.1'), host='127.0.0.1', port=o.port, log_level='warning')


if __name__ == '__main__':
    main()
