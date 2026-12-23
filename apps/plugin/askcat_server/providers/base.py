"""What every provider has in common.

askcat speaks one format inside: OpenAI's Chat Completions (a request's `messages`, `tools`, `tool_choice`...; the answer streamed as
`chat.completion.chunk`s). It's what most services and local servers take as they are, what agents (Goose, OpenCode, Codex CLI) send to
askcat's own endpoint, and what askcat-web gets. An adapter for another kind (Anthropic's Messages) translates both ways.

A provider is a service at an address, maybe with a key: `models()` lists what it offers, `stream(req)` yields the answer's chunks."""
import json
import re
import time
import uuid

import httpx

TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=60.0, pool=10.0)  # (a long read: a model may think a while between chunks)


class ProviderError(Exception):
    """The provider refused, failed, or couldn't be reached: `status`, as askcat answers it (the provider's 4xx as they are, but 401/403
    of a key the account gave, as 424: not askcat's own sign-in failing; anything else 502), and a message for the person."""

    def __init__(self, status: int, message: str, kind: str = 'provider'):
        super().__init__(message)
        self.status, self.message, self.kind = status, message, kind

    def body(self) -> dict:
        """In OpenAI's error shape, which the agents understand."""
        return {'error': {'message': self.message, 'type': self.kind, 'code': self.status}}


# (a server of one's own with no room left: Ollama's words, llama.cpp's, stable-diffusion.cpp's, CUDA's)
NO_ROOM = re.compile(r'out of memory|cudamalloc|(failed|unable) to allocate|alloc\w* .{0,40}(failed|buffer)|requires more (system |gpu |v?ram)?memory|insufficient memory', re.I)


def no_room(text: str) -> 'ProviderError | None':
    return ProviderError(503, "the server's GPU has no room for this now: ask again in a moment", 'no_room') if NO_ROOM.search(text or '') else None


def error_of(status: int, text: str, who: str) -> ProviderError:
    """A provider's error answer as a ProviderError: its own message when it gives one (OpenAI's and Anthropic's shapes)."""
    msg = ''
    try:
        data = json.loads(text)
        err = data.get('error') if isinstance(data, dict) else None
        msg = err.get('message', '') if isinstance(err, dict) else (err if isinstance(err, str) else data.get('message', ''))
    except (ValueError, AttributeError):
        pass
    msg = (msg or text or f'HTTP {status}').strip()[:500]
    if status in (401, 403):
        return ProviderError(424, f'{who} refused the key: {msg}', 'key')
    if status == 429:
        return ProviderError(429, f'{who} is busy or the quota is used up: {msg}', 'rate_limit')
    if 400 <= status < 500:
        return ProviderError(status, f'{who}: {msg}', 'invalid_request')
    return ProviderError(502, f'{who} failed: {msg}', 'provider')


async def sse(response: httpx.Response):
    """A server-sent event stream's events, as (event, data) pairs (event '' when unnamed)."""
    event, data = '', []
    async for line in response.aiter_lines():
        if line == '':
            if data:
                yield event, '\n'.join(data)
            event, data = '', []
        elif line.startswith(':'):
            continue
        else:
            field, _, value = line.partition(':')
            value = value[1:] if value.startswith(' ') else value
            if field == 'event':
                event = value
            elif field == 'data':
                data.append(value)
    if data:
        yield event, '\n'.join(data)


def chunk(id: str, model: str, delta: dict | None = None, finish: str | None = None, usage: dict | None = None, created: int | None = None) -> dict:
    """One `chat.completion.chunk` (a usage-only chunk has no choices, as OpenAI's own last one)."""
    out = {'id': id, 'object': 'chat.completion.chunk', 'created': created or int(time.time()), 'model': model,
           'choices': [] if delta is None and finish is None else [{'index': 0, 'delta': delta or {}, 'finish_reason': finish}]}
    if usage is not None:
        out['usage'] = usage
    return out


def new_id() -> str:
    return 'chatcmpl-' + uuid.uuid4().hex[:24]


async def collect(chunks) -> dict:
    """A stream's chunks put together as the one `chat.completion` a request without `stream` gets."""
    id, model, created = new_id(), '', int(time.time())
    text, calls, finish, usage = [], {}, None, None
    async for c in chunks:
        id, model, created = c.get('id', id), c.get('model', model), c.get('created', created)
        usage = c.get('usage') or usage
        for ch in c.get('choices') or []:
            d = ch.get('delta') or {}
            if d.get('content'):
                text.append(d['content'])
            for tc in d.get('tool_calls') or []:
                at = calls.setdefault(tc.get('index', 0), {'id': '', 'type': 'function', 'function': {'name': '', 'arguments': ''}})
                at['id'] = tc.get('id') or at['id']
                f = tc.get('function') or {}
                at['function']['name'] += f.get('name') or ''
                at['function']['arguments'] += f.get('arguments') or ''
            finish = ch.get('finish_reason') or finish
    message = {'role': 'assistant', 'content': ''.join(text) or (None if calls else '')}
    if calls:
        message['tool_calls'] = [calls[i] for i in sorted(calls)]
    out = {'id': id, 'object': 'chat.completion', 'created': created, 'model': model,
           'choices': [{'index': 0, 'message': message, 'finish_reason': finish or 'stop'}]}
    if usage:
        out['usage'] = usage
    return out


class Provider:
    """A service at `base`, maybe with a key. `client`: the httpx client to send with (askcat's, which checks where it goes: see
    addresses.py)."""
    kind = ''

    def __init__(self, base: str, key: str | None, client: httpx.AsyncClient, label: str = ''):
        self.base, self.key, self.client = base.rstrip('/'), key or None, client
        self.label = label or self.kind
        self.limits: dict = {}  # (what's left this minute, as the provider's last answer said: its rate-limit headers)

    async def models(self) -> list[dict]:
        """[{'id': ..., 'name': ...}]"""
        raise NotImplementedError

    def stream(self, req: dict):
        """The answer to a Chat Completions request (its `model` the provider's own name), as chunks: an async iterator."""
        raise NotImplementedError

    async def embed(self, model: str, texts: list[str]) -> tuple[list[list[float]], int]:
        """Each text as a vector, in order, by an embedding model (its own name): (vectors, tokens read; 0 if not said)"""
        raise ProviderError(400, f'{self.label} has no embeddings', 'no_embeddings')

    async def _send(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            r = await self.client.request(method, self.base + path, timeout=TIMEOUT, **kw)
        except httpx.HTTPError as e:
            raise ProviderError(502, f'{self.label} could not be reached: {type(e).__name__}', 'unreachable') from None
        if r.status_code >= 400:
            raise error_of(r.status_code, r.text, self.label)
        return r

    async def _stream(self, path: str, body: dict, headers: dict):
        """A streamed POST, opened: its response, which the caller closes. A provider's error read whole and raised."""
        try:
            req = self.client.build_request('POST', self.base + path, json=body, headers=headers, timeout=TIMEOUT)
            r = await self.client.send(req, stream=True)
        except httpx.HTTPError as e:
            raise ProviderError(502, f'{self.label} could not be reached: {type(e).__name__}', 'unreachable') from None
        self.limits = {k.lower(): v for k, v in r.headers.items() if k.lower().startswith(('anthropic-ratelimit-', 'x-ratelimit-'))}
        if r.status_code >= 400:
            text = (await r.aread()).decode('utf-8', 'replace')
            await r.aclose()
            raise error_of(r.status_code, text, self.label)
        return r
