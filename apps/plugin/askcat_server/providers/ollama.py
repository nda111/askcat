"""The server's Ollama, asked its own way (/api/chat): its OpenAI-like endpoint has no field for how much a model reads at once, so a model
was loaded with Ollama's default (4096 tokens), a long chat was cut silently at its start, and the answer ended in mid-sentence when the
rest was used up. Here the size is said with every request (`ctx`, always the same for a model: another would have it loaded again), and a
prompt longer than that is refused (TooLong, with how long it is), for askcat to shorten it whole turns at a time.

A Chat Completions request in, its chunks out, as every provider's: pictures and sounds (Ollama takes both as `images`), tools and
their results, reasoning at a level or off, a schema for the answer, penalties, usage, why it ended."""
import json
import re

import httpx

from .base import ProviderError, chunk, new_id, no_room
from .openai import OpenAI

OPTIONS = ('temperature', 'top_p', 'seed', 'presence_penalty', 'frequency_penalty')
TOO_LONG = re.compile(r'request \((\d+) tokens\) exceeds the available context size \((\d+) tokens\)|exceeds? .*context|context (length|size|window)', re.I)


class TooLong(ProviderError):
    """The prompt is longer than the model reads at once: `tokens` of it, where Ollama says"""

    def __init__(self, e: ProviderError, tokens: int | None):
        super().__init__(413, e.message, 'context_length_exceeded')
        self.tokens = tokens


def _message(m: dict, names: dict) -> dict:
    c = m.get('content')
    out = {'role': 'system' if m.get('role') == 'developer' else m.get('role'), 'content': c if isinstance(c, str) else ''}
    if isinstance(c, list):
        parts = [p for p in c if isinstance(p, dict)]
        out['content'] = '\n'.join(p['text'] for p in parts if p.get('type') == 'text' and p.get('text'))
        data = []
        for p in parts:
            if p.get('type') == 'input_audio':
                data.append((p.get('input_audio') or {}).get('data'))
            elif p.get('type') == 'image_url':
                u = p.get('image_url')
                u = u.get('url') if isinstance(u, dict) else u
                if not isinstance(u, str) or not u.startswith('data:'):
                    raise ProviderError(400, 'a picture for a model on the server has to be in the request itself (a data: address)', 'invalid_request')
                data.append(u.partition(',')[2])
        if data:
            out['images'] = [x for x in data if x]
    if m.get('tool_calls'):
        out['tool_calls'] = []
        for tc in m['tool_calls']:
            f = tc.get('function') or {}
            names[tc.get('id')] = f.get('name', '')
            try:
                given = json.loads(f.get('arguments') or '{}')
            except ValueError:
                given = {}
            out['tool_calls'].append({'id': tc.get('id', ''), 'function': {'name': f.get('name', ''), 'arguments': given if isinstance(given, dict) else {}}})
    if m.get('role') == 'tool':
        out.update(tool_call_id=m.get('tool_call_id', ''), tool_name=m.get('name') or names.get(m.get('tool_call_id')) or '')
    return out


def translate(req: dict, ctx: int) -> dict:
    names: dict = {}
    options = {'num_ctx': ctx, **{k: req[k] for k in OPTIONS if req.get(k) is not None}}
    most = req.get('max_completion_tokens') or req.get('max_tokens')
    if most:
        options['num_predict'] = most
    if req.get('stop'):
        options['stop'] = [req['stop']] if isinstance(req['stop'], str) else req['stop']
    out = {'model': req['model'], 'messages': [_message(m, names) for m in req.get('messages') or [] if isinstance(m, dict)], 'stream': True, 'options': options,
           'truncate': False, 'shift': False}  # (never cut silently: a prompt too long is refused, an answer too long ends with "length")
    if req.get('tools') and req.get('tool_choice') != 'none':
        out['tools'] = req['tools']
    effort = req.get('reasoning_effort')
    if effort:
        out['think'] = False if effort == 'none' else effort
    f = req.get('response_format')
    if isinstance(f, dict) and f.get('type') == 'json_schema':
        out['format'] = (f.get('json_schema') or {}).get('schema') or 'json'
    elif isinstance(f, dict) and f.get('type') == 'json_object':
        out['format'] = 'json'
    return out


async def _lines(r, who: str):
    """Its lines; the connection lost (Ollama's model runner gone, say) told as an error of its own"""
    try:
        async for line in r.aiter_lines():
            yield line
    except httpx.HTTPError:
        raise ProviderError(502, f'{who} stopped in the middle of the answer') from None


class Ollama(OpenAI):
    """`ctx`: how much a model reads at once, by its name (async)"""

    def __init__(self, base, key, client, label='', ctx=None):
        super().__init__(base, key, client, label)
        self.ctx = ctx

    async def embed(self, model: str, texts: list[str]) -> tuple[list[list[float]], int]:
        """Ollama's own /api/embed (a model it has; never pulled here: Ollama doesn't pull for /api/embed)"""
        at, self.base = self.base, self.base.removesuffix('/v1')
        try:
            r = await self._send('POST', '/api/embed', json={'model': model, 'input': texts, 'truncate': True})
        finally:
            self.base = at
        try:
            said = r.json()
            vectors = [[float(x) for x in v] for v in said['embeddings']]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ProviderError(502, f'{self.label} gave no embeddings') from None
        if len(vectors) != len(texts):
            raise ProviderError(502, f'{self.label} gave {len(vectors)} embeddings for {len(texts)} texts')
        return vectors, int(said.get('prompt_eval_count') or 0)

    async def stream(self, req: dict):
        body = translate(req, await self.ctx(req['model']))
        at, self.base = self.base, self.base.removesuffix('/v1')
        try:
            r = await self._stream('/api/chat', body, {})
        except ProviderError as e:
            m = TOO_LONG.search(e.message) if e.status in (400, 413, 502) else None
            if m:
                raise TooLong(e, int(m.group(1)) if m.group(1) else None) from None
            raise (no_room(e.message) or e) from None
        finally:
            self.base = at
        id, calls = new_id(), 0
        try:
            yield chunk(id, req['model'], {'role': 'assistant', 'content': ''})
            async for line in _lines(r, self.label):
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get('error'):
                    raise no_room(str(d['error'])) or ProviderError(502, f"{self.label}: {d['error']}")
                m = d.get('message') or {}
                delta = {**({'content': m['content']} if m.get('content') else {}), **({'reasoning_content': m['thinking']} if m.get('thinking') else {})}
                if m.get('tool_calls'):
                    delta['tool_calls'] = []
                    for tc in m['tool_calls']:
                        f = tc.get('function') or {}
                        delta['tool_calls'].append({'index': calls, 'id': tc.get('id') or f'call_{new_id()[-12:]}', 'type': 'function',
                                                    'function': {'name': f.get('name', ''), 'arguments': json.dumps(f.get('arguments') or {}, ensure_ascii=False)}})
                        calls += 1
                if delta:
                    yield chunk(id, req['model'], delta)
                if d.get('done'):
                    why = d.get('done_reason')
                    yield chunk(id, req['model'], finish='length' if why == 'length' else 'tool_calls' if calls else 'stop')
                    p, c = d.get('prompt_eval_count') or 0, d.get('eval_count') or 0
                    yield chunk(id, req['model'], usage={'prompt_tokens': p, 'completion_tokens': c, 'total_tokens': p + c})
                    return
            raise ProviderError(502, f'{self.label} stopped in the middle of the answer')
        finally:
            await r.aclose()
