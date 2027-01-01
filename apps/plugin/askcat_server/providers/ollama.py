"""The server's Ollama, asked its own way (/api/chat): its OpenAI-like endpoint has no field for how much a model reads at once, so a model
was loaded with Ollama's default (4096 tokens), a long chat was cut silently at its start, and the answer ended in mid-sentence when the
rest was used up. Here the size is said with every request (`ctx`, always the same for a model: another would have it loaded again), and a
prompt longer than that is refused (TooLong, with how long it is), for askcat to shorten it whole turns at a time.

A Chat Completions request in, its chunks out, as every provider's: pictures and sounds (Ollama takes both as `images`), tools and
their results, reasoning at a level or off, a schema for the answer, penalties, usage, why it ended.

Reasoning at a level: Ollama takes "low", "medium" and "high" for gpt-oss only (LEVELED); every other model that thinks (gemma4, qwen3.5)
only thinks or doesn't, and thought about as much at every level (tests/real_think_levels.py). For those, askcat keeps the level itself:
thinking on, a line of the system's words for the level (HINT), and so many tokens of thinking at most (BUDGET). When they're used up the
answer is asked again with thinking off, the thought so far given with it (NOTE), and goes on as one: the thought, then the answer."""
import json
import re

import httpx

from .base import ProviderError, chunk, new_id, no_room
from .openai import OpenAI

OPTIONS = ('temperature', 'top_p', 'seed', 'presence_penalty', 'frequency_penalty')
TOO_LONG = re.compile(r'request \((\d+) tokens\) exceeds the available context size \((\d+) tokens\)|exceeds? .*context|context (length|size|window)', re.I)


LEVELED = ('gpt-oss',)  # (models Ollama takes a level of reasoning for, by the start of their names; the rest: on or off)
BUDGET = {'low': 512, 'medium': 2048, 'high': 8192}  # (tokens of thinking at most, for the others: tuned in tests/real_think_levels.py)
HINT = {'low': 'Think briefly, a few short lines at most, then answer.',
        'medium': 'Think the question through step by step before you answer.',
        'high': 'Think carefully and at length: work through it step by step, weigh other readings and approaches, and check your work before you answer.'}
NOTE = 'Your reasoning so far:\n\n{}\n\nNow write the answer for the person{}: one conclusion, the one your reasoning settles on, said once.'
# (askcat's language hint at the end of the question ("[askcat: 답은 한국어로 …]", language.py): kept the last words, after the reasoning: put before
# it, gemma4:e4b answered a Korean puzzle at low in English and with two conclusions, its English reasoning the last thing it read (task 57, 3))
HINTED = re.compile(r'\n*\[askcat: [^\]]*\]\s*$')


def noted(content: str, thought: str) -> str:
    """The question with what was thought so far, for the answer asked again thinking off: in the question's language, askcat's hint kept last"""
    m = HINTED.search(content or '')
    head, hint = (content[:m.start()], m.group(0).strip()) if m else (content or '', '')
    ko, latin = len(re.findall('[가-힣]', head)), len(re.findall('[A-Za-z]', head))
    korean = bool(hint) and '한국어' in hint or (ko >= 4 and ko * 5 >= latin)  # (as language.letters: a Korean sentence around English terms)
    note = NOTE.format(thought.strip(), ', in Korean' if korean else ', in the language of their question')
    return '\n\n'.join(x for x in (head.rstrip(), note, hint) if x)


def leveled(model: str) -> bool:
    return str(model or '').rpartition('/')[2].lower().startswith(LEVELED)


def budget(req: dict, ctx: int) -> int | None:
    """The tokens of thinking askcat keeps a request to (None: it's off, or Ollama keeps the level itself). Never more than a quarter of
    what the model reads at once, nor than three quarters of what it may write"""
    effort = req.get('reasoning_effort')
    if effort not in BUDGET or leveled(req.get('model')):
        return None
    most = req.get('max_completion_tokens') or req.get('max_tokens')
    return max(64, min(BUDGET[effort], ctx // 4, int(most * 0.75) if most else BUDGET[effort]))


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
        out['think'] = False if effort == 'none' else effort if leveled(req['model']) or effort not in BUDGET else True
    if effort in HINT and not leveled(req['model']):  # (the level, said: at the end of the system's words)
        ms = out['messages']
        i = next((i for i, m in enumerate(ms) if m['role'] == 'system'), None)
        out['messages'] = [{**m, 'content': f"{m['content']}\n\n{HINT[effort]}" if m['content'] else HINT[effort]} if j == i else m for j, m in enumerate(ms)] if i is not None \
            else [{'role': 'system', 'content': HINT[effort]}, *ms]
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

    async def embed(self, model: str, texts: list[str], keep_alive: str | None = None) -> tuple[list[list[float]], int]:
        """Ollama's own /api/embed (a model it has; never pulled here: Ollama doesn't pull for /api/embed). `keep_alive`: how long Ollama
        keeps the model loaded after ("30s"; plugin.EMBED_KEEP: an embedding model isn't left in VRAM beside the chat model)"""
        at, self.base = self.base, self.base.removesuffix('/v1')
        try:
            r = await self._send('POST', '/api/embed', json={'model': model, 'input': texts, 'truncate': True, **({'keep_alive': keep_alive} if keep_alive else {})})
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

    async def _open(self, body: dict):
        at, self.base = self.base, self.base.removesuffix('/v1')
        try:
            return await self._stream('/api/chat', body, {})
        except ProviderError as e:
            m = TOO_LONG.search(e.message) if e.status in (400, 413, 502) else None
            if m:
                raise TooLong(e, int(m.group(1)) if m.group(1) else None) from None
            raise (no_room(e.message) or e) from None
        finally:
            self.base = at

    async def stream(self, req: dict):
        ctx = await self.ctx(req['model'])
        body, most = translate(req, ctx), budget(req, ctx)
        r = await self._open(body)
        id, calls = new_id(), 0
        thought, pieces, said, again = '', 0, False, False  # (the thinking so far, in pieces (a token each, as Ollama streams it); a word of the answer yet)
        try:
            yield chunk(id, req['model'], {'role': 'assistant', 'content': ''})
            while True:
                cut = False
                async for line in _lines(r, self.label):
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    if d.get('error'):
                        raise no_room(str(d['error'])) or ProviderError(502, f"{self.label}: {d['error']}")
                    m = d.get('message') or {}
                    if m.get('thinking'):
                        thought, pieces = thought + m['thinking'], pieces + 1
                    said = said or bool(m.get('content'))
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
                        if again:  # (the thought was read with the second: told as written, not read)
                            p, c = max(0, p - pieces), c + pieces
                        yield chunk(id, req['model'], usage={'prompt_tokens': p, 'completion_tokens': c, 'total_tokens': p + c})
                        return
                    if most and not again and not said and not calls and pieces >= most:
                        cut = True
                        break
                if not cut:
                    raise ProviderError(502, f'{self.label} stopped in the middle of the answer')
                # (thought enough for its level: asked again, thinking off, with what it thought; the answer goes on from there)
                await r.aclose()
                ms = body['messages']
                ms = [*ms[:-1], {**ms[-1], 'content': noted(ms[-1]['content'], thought)}] if ms and ms[-1]['role'] == 'user' else [*ms, {'role': 'user', 'content': noted('', thought)}]
                body, again = {**body, 'think': False, 'messages': ms}, True
                try:
                    r = await self._open(body)
                except TooLong as e:  # (what's been told can't be taken back: never asked again, shorter, from the start)
                    raise ProviderError(413, e.message, 'context_length_exceeded') from None
        finally:
            await r.aclose()
