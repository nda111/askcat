"""OpenAI's Chat Completions, and every service and local server that speaks it: OpenAI, Gemini's compatible endpoint, Mistral,
DeepSeek, xAI, Groq; Ollama, LM Studio, vLLM, llama.cpp's server. `base` is the address up to and with its /v1."""
import json
import re

from .base import Provider, ProviderError, new_id, sse

# (what askcat passes on as given: the rest of a request is left out, so nothing a provider might refuse goes by accident)
LEVELS = re.compile(r'(^o[134](-|$)|gpt-5|gpt-oss|deepseek-r|grok-[34]|qwen3|magistral)', re.I)
PASSED = ('messages', 'tools', 'tool_choice', 'temperature', 'top_p', 'max_tokens', 'max_completion_tokens', 'stop', 'seed',
          'presence_penalty', 'frequency_penalty', 'response_format', 'parallel_tool_calls', 'reasoning_effort', 'user')


WORDS = ('text', 'content', 'input_text')  # (a part's keys whose value is the person's own words: an address in them is only words)
AWAY = ('http:', 'https:', '//', '\\\\')


def addressed(messages) -> str | None:
    """The first part of a message that points at an address instead of carrying its bytes (an image_url, audio_url, video_url, a file's
    file_url…: any *_url, however deep in the part, that isn't data:; or any other key whose value is an address, http(s) or //), as its
    key; None: there's none. Words (WORDS) are words, whatever they say"""
    def away(v) -> bool:
        return isinstance(v, str) and v.strip().lower().startswith(AWAY)

    def walk(x, depth=0):
        if depth > 8:
            return 'too deep'
        if isinstance(x, dict):
            for k, v in x.items():
                if isinstance(k, str) and k.endswith('_url'):
                    url = v.get('url') if isinstance(v, dict) else v
                    if not isinstance(url, str) or not url.strip().lower().startswith('data:'):
                        return k
                if k not in WORDS and away(v):
                    return str(k)
                if isinstance(v, (dict, list)) and (got := walk(v, depth + 1)):
                    return got
        elif isinstance(x, list):
            for v in x:
                if away(v):
                    return 'an address'
                if (got := walk(v, depth + 1)):
                    return got
        return None
    for m in messages if isinstance(messages, list) else ():
        content = m.get('content') if isinstance(m, dict) else None
        if isinstance(content, list) and (got := walk(content)):
            return got
    return None


class OpenAI(Provider):
    kind = 'openai'
    inline_only = False  # (the admin's own servers (vLLM, LM Studio…), on the server's network: they'd fetch an address themselves, from there)

    def headers(self) -> dict:
        return {'Authorization': f'Bearer {self.key}'} if self.key else {}

    async def models(self) -> list[dict]:
        r = await self._send('GET', '/models', headers=self.headers())
        try:
            data = r.json().get('data') or []
        except (ValueError, AttributeError):
            raise ProviderError(502, f'{self.label} gave no list of models') from None
        def one(m):
            out = {'id': m['id'], 'name': m.get('name') or m['id']}
            if isinstance(m.get('supported_parameters'), list) and 'tools' not in m['supported_parameters']:  # (some services say what each takes)
                out['no_tools'] = True
            arch = m.get('architecture') if isinstance(m.get('architecture'), dict) else {}
            if isinstance(arch.get('input_modalities'), list):  # (and what it reads and makes)
                out['input'] = [x for x in arch['input_modalities'] if isinstance(x, str)]
            if isinstance(arch.get('output_modalities'), list):
                out['output'] = [x for x in arch['output_modalities'] if isinstance(x, str)]
            top = m.get('top_provider') if isinstance(m.get('top_provider'), dict) else {}
            # (how much it reads at once, where the service says it: OpenRouter's context_length, Groq's context_window, vLLM's max_model_len)
            n = next((v for v in (m.get('context_length'), m.get('context_window'), m.get('max_model_len'), top.get('context_length'))
                      if isinstance(v, int) and not isinstance(v, bool) and v > 0), None)
            if n:
                out['context'] = n
            return out
        return sorted((one(m) for m in data if isinstance(m, dict) and m.get('id')), key=lambda m: m['id'])

    async def embed(self, model: str, texts: list[str]) -> tuple[list[list[float]], int]:
        """OpenAI's /embeddings (vLLM, LM Studio, llama.cpp's server, Mistral, Gemini's compatible one and the rest take it as well)"""
        r = await self._send('POST', '/embeddings', json={'model': model, 'input': texts, 'encoding_format': 'float'}, headers=self.headers())
        try:
            said = r.json()
            data = sorted(said['data'], key=lambda d: d.get('index', 0))
            vectors = [[float(x) for x in d['embedding']] for d in data]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ProviderError(502, f'{self.label} gave no embeddings') from None
        if len(vectors) != len(texts):
            raise ProviderError(502, f'{self.label} gave {len(vectors)} embeddings for {len(texts)} texts')
        u = said.get('usage') if isinstance(said.get('usage'), dict) else {}
        return vectors, int(u.get('prompt_tokens') or u.get('total_tokens') or 0)

    async def stream(self, req: dict):
        if self.inline_only and (k := addressed(req.get('messages'))):
            raise ProviderError(400, f'a picture or sound for a model on the server has to be in the request itself (a data: address), not at an address ({k})', 'invalid_request')
        if responses_only(req['model']):
            async for c in responses_stream(self, req):
                yield c
            return
        body = {k: req[k] for k in PASSED if k in req}
        body.update(model=req['model'], stream=True, stream_options={'include_usage': True})
        # (reasoning at a level: OpenAI's reasoning_effort, which Ollama's compatible endpoint takes too, for the models that take levels)
        if req.get('think') in ('low', 'medium', 'high') and 'reasoning_effort' not in body and LEVELS.search(req['model']):
            body['reasoning_effort'] = req['think']
        r = await self._stream('/chat/completions', body, self.headers())
        try:
            async for _, data in sse(r):
                if data.strip() == '[DONE]':
                    break
                try:
                    c = json.loads(data)
                except ValueError:
                    continue
                if isinstance(c, dict) and c.get('error'):
                    e = c['error']
                    raise ProviderError(502, f"{self.label}: {e.get('message', e) if isinstance(e, dict) else e}")
                if isinstance(c, dict):
                    c.setdefault('id', new_id())
                    # (reasoning, as each server names it: DeepSeek's and vLLM's reasoning_content, Ollama's and others' reasoning)
                    for ch in c.get('choices') or []:
                        d = ch.get('delta') or {}
                        if d.get('reasoning') and not d.get('reasoning_content') and isinstance(d['reasoning'], str):
                            d['reasoning_content'] = d.pop('reasoning')
                    yield c
        finally:
            await r.aclose()



# ---------- OpenAI's Responses API: the models that answer only there (Codex's) ----------
# A Chat Completions request translated to it (messages as input items: tool calls and their results too; tools; the instructions from
# system messages), its stream back as Chat Completions chunks (text, tool calls, why it stopped, usage).

def responses_only(model: str) -> bool:
    return 'codex' in model.lower()


def _text(content) -> str:
    if isinstance(content, str) or content is None:
        return content or ''
    return ''.join(p.get('text', '') for p in content if isinstance(p, dict))


def to_responses(req: dict) -> dict:
    items, instructions = [], []
    for m in req.get('messages') or []:
        role = m.get('role')
        if role in ('system', 'developer'):
            instructions.append(_text(m.get('content')))
        elif role == 'tool':
            items.append({'type': 'function_call_output', 'call_id': m.get('tool_call_id', ''), 'output': _text(m.get('content'))})
        elif role == 'assistant':
            if _text(m.get('content')):
                items.append({'role': 'assistant', 'content': _text(m.get('content'))})
            for tc in m.get('tool_calls') or []:
                f = tc.get('function') or {}
                items.append({'type': 'function_call', 'call_id': tc.get('id', ''), 'name': f.get('name', ''), 'arguments': f.get('arguments') or '{}'})
        elif role == 'user':
            items.append({'role': 'user', 'content': _text(m.get('content'))})
    out = {'model': req['model'], 'input': items, 'stream': True, 'store': False}
    if instructions:
        out['instructions'] = '\n\n'.join(instructions)
    tools = [t['function'] for t in req.get('tools') or [] if t.get('type') == 'function' and t.get('function')]
    if tools:
        out['tools'] = [{'type': 'function', 'name': f['name'], 'description': f.get('description', ''), 'parameters': f.get('parameters') or {'type': 'object', 'properties': {}}} for f in tools]
    if req.get('max_completion_tokens') or req.get('max_tokens'):
        out['max_output_tokens'] = req.get('max_completion_tokens') or req.get('max_tokens')
    if req.get('think'):
        out['reasoning'] = {'summary': 'auto', **({'effort': req['think']} if req['think'] in ('low', 'medium', 'high') else {})}
    return out


async def responses_stream(p: 'OpenAI', req: dict):
    from .base import chunk
    r = await p._stream('/responses', to_responses(req), p.headers())
    id, model, calls, finish = new_id(), req['model'], {}, 'stop'
    try:
        yield chunk(id, model, {'role': 'assistant', 'content': ''})
        async for event, data in sse(r):
            try:
                e = json.loads(data)
            except ValueError:
                continue
            kind = e.get('type') or event
            if kind == 'response.output_text.delta' and e.get('delta'):
                yield chunk(id, model, {'content': e['delta']})
            elif kind == 'response.reasoning_summary_text.delta' and e.get('delta'):
                yield chunk(id, model, {'reasoning_content': e['delta']})
            elif kind == 'response.output_item.added' and (e.get('item') or {}).get('type') == 'function_call':
                it = e['item']
                n = calls[it.get('id')] = len(calls)
                finish = 'tool_calls'
                yield chunk(id, model, {'tool_calls': [{'index': n, 'id': it.get('call_id', ''), 'type': 'function', 'function': {'name': it.get('name', ''), 'arguments': ''}}]})
            elif kind == 'response.function_call_arguments.delta' and e.get('item_id') in calls:
                yield chunk(id, model, {'tool_calls': [{'index': calls[e['item_id']], 'function': {'arguments': e.get('delta', '')}}]})
            elif kind in ('response.completed', 'response.incomplete'):
                resp = e.get('response') or {}
                if kind == 'response.incomplete':
                    finish = 'length'
                u = resp.get('usage') or {}
                yield chunk(id, model, finish=finish)
                yield chunk(id, model, usage={'prompt_tokens': u.get('input_tokens', 0), 'completion_tokens': u.get('output_tokens', 0), 'total_tokens': u.get('total_tokens', 0)})
                break
            elif kind in ('response.failed', 'error'):
                err = (e.get('response') or {}).get('error') or e.get('error') or e
                raise ProviderError(502, f"{p.label}: {err.get('message', 'failed') if isinstance(err, dict) else err}")
    finally:
        await r.aclose()
