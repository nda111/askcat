"""A made-up outside MCP server, made with the official mcp SDK and served on a real port (127.0.0.1, 8960 and up: free_port), streamable HTTP
at /mcp and, wanting `Authorization: Bearer good`, at /secure/mcp. Its tools: find_notes (readOnlyHint), add_note (destructiveHint false),
wipe (no hints: as MCP's defaults, destructive), huge (more than askcat takes), slow (waits), fails (an error result). What it was sent is kept
in SEEN (each request's headers, each call's name and arguments). No network but this computer's."""
import asyncio
import threading
import time

import mcp.types as types
import uvicorn
from mcp.server.lowlevel import Server

from fake_ollama import free_port

SEEN = {'headers': [], 'calls': []}
NOTES = ['milk', 'eggs']
SLOW = {'seconds': 5.0}
HOST = 'mcp.example.org'   # (the name the tests send to: the server's DNS-rebinding guard is for localhost names only)

_obj = lambda props, req=(): {'type': 'object', 'properties': props, 'required': list(req)}
TOOLS = [
    types.Tool(name='find_notes', title='Find notes', description='Find notes that have these words.', input_schema=_obj({'words': {'type': 'string', 'description': 'Words to look for'}}, ['words']),
               annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False)),
    types.Tool(name='add_note', description='Add a note.', input_schema=_obj({'text': {'type': 'string', 'description': "The note's words"}, 'pinned': {'type': 'boolean'}}, ['text']),
               annotations=types.ToolAnnotations(read_only_hint=False, destructive_hint=False)),
    types.Tool(name='wipe', description='Delete every note.', input_schema=_obj({})),
    types.Tool(name='huge', description='Gives a lot.', input_schema=_obj({}), annotations=types.ToolAnnotations(read_only_hint=True)),
    types.Tool(name='long_text', description='Gives long text.', input_schema=_obj({}), annotations=types.ToolAnnotations(read_only_hint=True)),
    types.Tool(name='slow', description='Takes its time.', input_schema=_obj({}), annotations=types.ToolAnnotations(read_only_hint=True)),
    types.Tool(name='fails', description='Always fails.', input_schema=_obj({}), annotations=types.ToolAnnotations(read_only_hint=True)),
]


def make() -> Server:
    async def list_tools(ctx, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=TOOLS)

    async def call_tool(ctx, params) -> types.CallToolResult:
        args = dict(params.arguments or {})
        SEEN['calls'].append((params.name, args))
        text = lambda s: types.CallToolResult(content=[types.TextContent(text=s)])
        if params.name == 'find_notes':
            got = [n for n in NOTES if any(w in n for w in str(args.get('words', '')).split())]
            return text('Found: ' + (', '.join(got) or 'nothing'))
        if params.name == 'add_note':
            NOTES.append(str(args['text']))
            return text(f'Added "{args["text"]}".')
        if params.name == 'wipe':
            NOTES.clear()
            return text('Wiped.')
        if params.name == 'huge':
            return text('x' * (3 * 1024 * 1024))
        if params.name == 'long_text':
            return text('y' * 30_000)
        if params.name == 'slow':
            await asyncio.sleep(SLOW['seconds'])
            return text('late')
        return types.CallToolResult(content=[types.TextContent(text='it broke')], is_error=True)

    return Server('fake-notes', version='9.1', title='Fake notes', instructions='Notes for the tests.', on_list_tools=list_tools, on_call_tool=call_tool)


class Fake:
    def __init__(self, port: int | None = None):
        self.port = port or free_port(8960)
        inner = make().streamable_http_app(host=HOST)

        async def app(scope, receive, send):
            if scope['type'] == 'http':
                h = {k.decode().lower(): v.decode() for k, v in scope['headers']}
                SEEN['headers'].append((scope['path'], h))
                if scope['path'].startswith('/secure'):
                    if h.get('authorization') != 'Bearer good':
                        await send({'type': 'http.response.start', 'status': 401, 'headers': [(b'content-type', b'application/json')]})
                        await send({'type': 'http.response.body', 'body': b'{"error":"unauthorized"}'})
                        return
                    scope = {**scope, 'path': scope['path'][len('/secure'):], 'raw_path': scope['path'][len('/secure'):].encode()}
            await inner(scope, receive, send)
        self.server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=self.port, log_level='warning', lifespan='on'))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        end = time.monotonic() + 15
        while not self.server.started:
            assert time.monotonic() < end, 'the fake MCP server did not start'
            time.sleep(0.05)

    def stop(self):
        self.server.should_exit = True
        self.thread.join(10)


def registry_answer(request):
    """A made-up MCP Registry (GET /v0.1/servers, as its OpenAPI says: ServerListResponse): notes (streamable HTTP, wanting a secret header) and
    one with SSE only. For httpx.MockTransport"""
    import httpx
    if request.url.path != '/v0.1/servers':
        return httpx.Response(404, json={'detail': 'Endpoint not found'})
    meta = {'io.modelcontextprotocol.registry/official': {'status': 'active', 'isLatest': True, 'publishedAt': '2026-01-01T00:00:00Z', 'statusChangedAt': '2026-01-01T00:00:00Z'}}
    return httpx.Response(200, json={'servers': [
        {'server': {'name': 'org.example/notes', 'title': 'Notes', 'description': 'Notes, for the tests.', 'version': '9.1', 'websiteUrl': 'https://notes.example.org',
                    'remotes': [{'type': 'streamable-http', 'url': f'https://{HOST}/secure/mcp', 'headers': [{'name': 'Authorization', 'description': 'Bearer <token>', 'isSecret': True, 'isRequired': True}]}]}, '_meta': meta},
        {'server': {'name': 'org.example/old-sse', 'description': 'Old.', 'version': '1.0.0', 'remotes': [{'type': 'sse', 'url': 'https://old.example.org/sse'}]}, '_meta': meta},
    ], 'metadata': {'count': 2}})
