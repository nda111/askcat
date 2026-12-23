"""Anthropic's Messages (Claude), translated both ways: a Chat Completions request in (system messages, tool calls and their results,
tools, tool_choice; `think`: extended thinking), its stream out as Chat Completions chunks (text, reasoning as reasoning_content, tool
calls, why it stopped, usage). A person's pictures go as image blocks. `base` is https://api.anthropic.com, or another address that speaks the same."""
import json

from .base import Provider, ProviderError, chunk, new_id, sse

VERSION = '2023-06-01'
MAX_TOKENS = 8192  # (Messages needs one; a request without max_tokens gets this)
THINK_BUDGET = 4096  # (tokens of extended thinking, when a chat shows reasoning)
STOPS = {'end_turn': 'stop', 'stop_sequence': 'stop', 'max_tokens': 'length', 'tool_use': 'tool_calls', 'pause_turn': 'stop', 'refusal': 'content_filter'}


def _text(content) -> str:
    """A Chat Completions content (a string, or parts) as plain text (parts other than text left out)."""
    if content is None:
        return ''
    if isinstance(content, str):
        return content
    return ''.join(p.get('text', '') for p in content if isinstance(p, dict) and p.get('type') in ('text', 'input_text'))


def _user_blocks(content) -> list:
    """A person's message: its text, and its pictures (a data: address as base64, else a URL)"""
    if not isinstance(content, list):
        return [{'type': 'text', 'text': _text(content)}]
    out = []
    for p in content:
        if not isinstance(p, dict):
            continue
        if p.get('type') in ('text', 'input_text'):
            out.append({'type': 'text', 'text': p.get('text', '')})
        elif p.get('type') == 'image_url':
            url = (p.get('image_url') or {}).get('url', '') if isinstance(p.get('image_url'), dict) else str(p.get('image_url') or '')
            if url.startswith('data:') and ';base64,' in url:
                media, data = url[5:].split(';base64,', 1)
                out.append({'type': 'image', 'source': {'type': 'base64', 'media_type': media, 'data': data}})
            elif url.startswith('https://'):
                out.append({'type': 'image', 'source': {'type': 'url', 'url': url}})
    return out or [{'type': 'text', 'text': ''}]


def _args(s):
    try:
        v = json.loads(s or '{}')
        return v if isinstance(v, dict) else {'value': v}
    except ValueError:
        return {'raw': s}


def translate(req: dict) -> dict:
    """A Chat Completions request as a Messages one."""
    system, messages = [], []

    def add(role, blocks):
        blocks = [b for b in blocks if not (b.get('type') == 'text' and not b.get('text'))]
        if not blocks:
            return
        if messages and messages[-1]['role'] == role:  # (Messages takes turns: one person's two in a row become one)
            messages[-1]['content'] += blocks
        else:
            messages.append({'role': role, 'content': blocks})

    for m in req.get('messages') or []:
        role = m.get('role')
        if role in ('system', 'developer'):
            system.append(_text(m.get('content')))
        elif role == 'user':
            add('user', _user_blocks(m.get('content')))
        elif role == 'assistant':
            # (its thinking before a tool was asked for goes back as it came, signed: Claude asks for that)
            blocks = [*((m.get('askcat_blocks') or []) if req.get('think') else []), {'type': 'text', 'text': _text(m.get('content'))}]
            for tc in m.get('tool_calls') or []:
                f = tc.get('function') or {}
                blocks.append({'type': 'tool_use', 'id': tc.get('id') or new_id(), 'name': f.get('name', ''), 'input': _args(f.get('arguments'))})
            add('assistant', blocks)
        elif role == 'tool':
            add('user', [{'type': 'tool_result', 'tool_use_id': m.get('tool_call_id', ''), 'content': _text(m.get('content')) or '(empty)'}])
    if messages and messages[0]['role'] != 'user':
        messages.insert(0, {'role': 'user', 'content': [{'type': 'text', 'text': '(continue)'}]})

    out = {'model': req['model'], 'messages': messages, 'max_tokens': req.get('max_completion_tokens') or req.get('max_tokens') or MAX_TOKENS}
    if any(system):
        out['system'] = '\n\n'.join(s for s in system if s)
    for k in ('temperature', 'top_p'):
        if req.get(k) is not None:
            out[k] = req[k]
    if req.get('think'):  # (extended thinking: its blocks come back as reasoning; no temperature with it)
        budget = {'low': 1024, 'medium': THINK_BUDGET, 'high': 16000}.get(req['think'], THINK_BUDGET)
        out['thinking'] = {'type': 'enabled', 'budget_tokens': budget}
        out['max_tokens'] = max(out['max_tokens'], budget + 2048)
        out.pop('temperature', None); out.pop('top_p', None)
    if req.get('stop'):
        out['stop_sequences'] = [req['stop']] if isinstance(req['stop'], str) else list(req['stop'])
    tools = [t['function'] for t in req.get('tools') or [] if t.get('type') == 'function' and t.get('function')]
    if tools:
        out['tools'] = [{'name': f['name'], 'description': f.get('description', ''), 'input_schema': f.get('parameters') or {'type': 'object', 'properties': {}}}
                        for f in tools]
        tc = req.get('tool_choice')
        if tc == 'required' and not req.get('think'):  # (with thinking it can't be made to)
            out['tool_choice'] = {'type': 'any'}
        elif tc == 'none':
            out['tool_choice'] = {'type': 'none'}
        elif isinstance(tc, dict) and (tc.get('function') or {}).get('name'):
            out['tool_choice'] = {'type': 'tool', 'name': tc['function']['name']}
        if req.get('parallel_tool_calls') is False:
            out.setdefault('tool_choice', {'type': 'auto'})['disable_parallel_tool_use'] = True
    return out


class Anthropic(Provider):
    kind = 'anthropic'

    def headers(self) -> dict:
        return {'x-api-key': self.key or '', 'anthropic-version': VERSION}

    async def models(self) -> list[dict]:
        r = await self._send('GET', '/v1/models', headers=self.headers(), params={'limit': 1000})
        try:
            data = r.json().get('data') or []
        except (ValueError, AttributeError):
            raise ProviderError(502, f'{self.label} gave no list of models') from None
        # (max_input_tokens: how much it reads at once, where Anthropic says it)
        return [{'id': m['id'], 'name': m.get('display_name') or m['id'],
                 **({'context': m['max_input_tokens']} if isinstance(m.get('max_input_tokens'), int) and not isinstance(m['max_input_tokens'], bool) and m['max_input_tokens'] > 0 else {})}
                for m in data if isinstance(m, dict) and m.get('id')]

    async def stream(self, req: dict):
        body = translate(req)
        body['stream'] = True
        r = await self._stream('/v1/messages', body, self.headers())
        id, model = new_id(), req['model']
        thinking = {}  # (its thinking blocks as they came, for a round of tools: `keep_blocks`)
        tools = {}  # (a content block's index -> its tool call's index, among the tool calls)
        usage = {'prompt_tokens': 0, 'completion_tokens': 0}
        try:
            yield chunk(id, model, {'role': 'assistant', 'content': ''})
            async for event, data in sse(r):
                try:
                    e = json.loads(data)
                except ValueError:
                    continue
                kind = e.get('type') or event
                if kind == 'message_start':
                    msg = e.get('message') or {}
                    model = msg.get('model') or model
                    u = msg.get('usage') or {}
                    usage['prompt_tokens'] = (u.get('input_tokens') or 0) + (u.get('cache_read_input_tokens') or 0) + (u.get('cache_creation_input_tokens') or 0)
                elif kind == 'content_block_start':
                    b = e.get('content_block') or {}
                    if b.get('type') == 'tool_use':
                        n = tools[e.get('index', 0)] = len(tools)
                        yield chunk(id, model, {'tool_calls': [{'index': n, 'id': b.get('id', ''), 'type': 'function',
                                                                'function': {'name': b.get('name', ''), 'arguments': ''}}]})
                    elif b.get('type') in ('thinking', 'redacted_thinking'):
                        thinking[e.get('index', 0)] = dict(b)
                    elif b.get('type') == 'text' and b.get('text'):
                        yield chunk(id, model, {'content': b['text']})
                elif kind == 'content_block_delta':
                    d = e.get('delta') or {}
                    if d.get('type') == 'text_delta' and d.get('text'):
                        yield chunk(id, model, {'content': d['text']})
                    elif d.get('type') == 'signature_delta' and e.get('index') in thinking:
                        b = thinking[e['index']]; b['signature'] = b.get('signature', '') + d.get('signature', '')
                    elif d.get('type') == 'thinking_delta' and d.get('thinking'):
                        if e.get('index') in thinking:
                            b = thinking[e['index']]; b['thinking'] = b.get('thinking', '') + d['thinking']
                        yield chunk(id, model, {'reasoning_content': d['thinking']})
                    elif d.get('type') == 'input_json_delta' and e.get('index') in tools:
                        yield chunk(id, model, {'tool_calls': [{'index': tools[e['index']], 'function': {'arguments': d.get('partial_json', '')}}]})
                elif kind == 'message_delta':
                    u = e.get('usage') or {}
                    usage['completion_tokens'] = u.get('output_tokens') or usage['completion_tokens']
                    stop = (e.get('delta') or {}).get('stop_reason')
                    if stop:
                        yield chunk(id, model, finish=STOPS.get(stop, 'stop'))
                elif kind == 'error':
                    err = e.get('error') or {}
                    raise ProviderError(502, f"{self.label}: {err.get('message', 'failed')}")
                elif kind == 'message_stop':
                    break
            if thinking and req.get('keep_blocks'):
                yield chunk(id, model, {'askcat_blocks': [thinking[i] for i in sorted(thinking)]})
            usage['total_tokens'] = usage['prompt_tokens'] + usage['completion_tokens']
            yield chunk(id, model, usage=usage)
        finally:
            await r.aclose()
