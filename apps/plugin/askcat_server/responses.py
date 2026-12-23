"""OpenAI's Responses API on askcat's endpoint (/api/askcat/v1/responses), as much of it as coding agents use (Codex, which takes other
providers by it only): translated to the Chat Completions askcat speaks inside, and its answer back, so any provider answers it the same way
as /v1/chat/completions (plugin.py's `_asked`: keys, pace, the model's lane and the GPU's turn, usage).

In: `instructions`, `input` (a string, or items: messages, `function_call`, `function_call_output`, `custom_tool_call`(_output);
`reasoning` items are left out, there being nothing of them to send on), `tools` (functions; a `custom` tool, free text, as a function of
one string `input`), `tool_choice`, `parallel_tool_calls`, `max_output_tokens`, `temperature`, `top_p`, `reasoning.effort`, `stream`.
Nothing is kept: `store` is taken as false, `previous_response_id` refused.
Out: the response object, or its events streamed (response.created, .in_progress, output items with their text, reasoning summary and
call arguments as deltas, then response.completed, .incomplete or .failed)."""
import json
import time
import uuid

from .providers.base import ProviderError


def _id(prefix: str) -> str:
    return f'{prefix}_{uuid.uuid4().hex}'


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return ''.join(str(p.get('text') or '') for p in content or [] if isinstance(p, dict) and p.get('type') in ('input_text', 'output_text', 'text', 'refusal'))


def _parts(content):
    """A message's content as Chat Completions takes it: a string, or parts with pictures"""
    if isinstance(content, str):
        return content
    out = []
    for p in content or []:
        if not isinstance(p, dict):
            continue
        t = p.get('type')
        if t in ('input_text', 'output_text', 'text'):
            out.append({'type': 'text', 'text': str(p.get('text') or '')})
        elif t == 'input_image':
            url = p.get('image_url')
            url = url.get('url') if isinstance(url, dict) else url
            if isinstance(url, str) and url:
                out.append({'type': 'image_url', 'image_url': {'url': url}})
    if all(x['type'] == 'text' for x in out):
        return ''.join(x['text'] for x in out)
    return out


def _flat(space: str | None, name: str) -> str:
    return f'{space}__{name}' if space else name


def to_chat(body: dict, model: str) -> tuple[dict, set, dict]:
    """The Chat Completions request a Responses request asks for, the names of its custom (free text) tools, and its tools in namespaces
    (as Codex gives an MCP server's: `{type: namespace, name: mcp__askcat, tools: [...]}`), each sent as one function named
    `<namespace>__<name>`: {that name: (namespace, name)}"""
    if body.get('previous_response_id'):
        raise ProviderError(400, 'previous_response_id: askcat keeps no responses (store is false); send the whole conversation as input', 'invalid_request')
    messages: list[dict] = []
    if body.get('instructions'):
        messages.append({'role': 'system', 'content': str(body['instructions'])})
    given = body.get('input')
    items = [{'type': 'message', 'role': 'user', 'content': given}] if isinstance(given, str) else (given if isinstance(given, list) else [])

    def calls_turn() -> dict:
        last = messages[-1] if messages else None
        if last and last['role'] == 'assistant' and not last.get('_closed'):
            last.setdefault('tool_calls', [])
            return last
        messages.append({'role': 'assistant', 'content': None, 'tool_calls': []})
        return messages[-1]

    for it in items:
        if not isinstance(it, dict):
            continue
        kind = it.get('type') or ('message' if 'role' in it else '')
        if kind == 'message':
            role = {'developer': 'system'}.get(it.get('role'), it.get('role') or 'user')
            if role == 'assistant':
                messages.append({'role': 'assistant', 'content': _text(it.get('content'))})
            elif role in ('system', 'user'):
                messages.append({'role': role, 'content': _parts(it.get('content'))})
        elif kind in ('function_call', 'custom_tool_call'):
            args = it.get('arguments') if kind == 'function_call' else json.dumps({'input': it.get('input') or ''})
            calls_turn()['tool_calls'].append({'id': it.get('call_id') or _id('call'), 'type': 'function', 'function': {'name': _flat(it.get('namespace'), it.get('name') or ''), 'arguments': args or '{}'}})
        elif kind in ('function_call_output', 'custom_tool_call_output'):
            out = it.get('output')
            if not isinstance(out, str):  # (parts: each its own line)
                out = '\n'.join(t for p in out if isinstance(p, dict) and (t := _text([p]))) if isinstance(out, list) else json.dumps(out)
            messages.append({'role': 'tool', 'tool_call_id': it.get('call_id') or '', 'content': out})
        # (reasoning, web search calls and the like: nothing to send on)
    for m in messages:
        if m.get('role') == 'assistant' and m.get('tool_calls') == []:
            m.pop('tool_calls')
    tools, custom, spaces = [], set(), {}
    given_tools = []
    for t in body.get('tools') or []:
        if isinstance(t, dict) and t.get('type') == 'namespace' and t.get('name'):
            for x in t.get('tools') or []:
                if isinstance(x, dict) and x.get('name'):
                    spaces[_flat(t['name'], x['name'])] = (t['name'], x['name'])
                    given_tools.append({**x, 'name': _flat(t['name'], x['name']),
                                        'description': (f"({t['description'].strip()}) " if t.get('description') else '') + (x.get('description') or '')})
        else:
            given_tools.append(t)
    for t in given_tools:
        if not isinstance(t, dict):
            continue
        if t.get('type') == 'function' and t.get('name'):
            tools.append({'type': 'function', 'function': {'name': t['name'], 'description': t.get('description') or '', 'parameters': t.get('parameters') or {'type': 'object', 'properties': {}}}})
        elif t.get('type') == 'custom' and t.get('name'):
            custom.add(t['name'])
            fmt = t.get('format') or {}
            more = f"\n\nThe input follows this {fmt.get('syntax', 'grammar')}:\n{fmt['definition']}" if isinstance(fmt, dict) and fmt.get('definition') else ''
            tools.append({'type': 'function', 'function': {'name': t['name'], 'description': (t.get('description') or '') + more,
                                                           'parameters': {'type': 'object', 'properties': {'input': {'type': 'string', 'description': 'the whole input, as free text'}}, 'required': ['input']}}})
        # (the provider's own tools, web search and the like: none here)
    req = {'model': model, 'messages': messages, 'stream': True, 'stream_options': {'include_usage': True}}
    if tools:
        req['tools'] = tools
        tc = body.get('tool_choice')
        if tc in ('auto', 'none', 'required'):
            req['tool_choice'] = tc
        elif isinstance(tc, dict) and tc.get('name'):
            req['tool_choice'] = {'type': 'function', 'function': {'name': _flat(tc.get('namespace'), tc['name'])}}
        if isinstance(body.get('parallel_tool_calls'), bool):
            req['parallel_tool_calls'] = body['parallel_tool_calls']
    for a, b in (('max_output_tokens', 'max_tokens'), ('temperature', 'temperature'), ('top_p', 'top_p')):
        if isinstance(body.get(a), (int, float)) and not isinstance(body.get(a), bool):
            req[b] = body[a]
    effort = (body.get('reasoning') or {}).get('effort') if isinstance(body.get('reasoning'), dict) else None
    if effort in ('low', 'medium', 'high'):
        req['reasoning_effort'] = effort
    return req, custom, spaces


class Answer:
    """Chat Completions chunks in, Responses events out (each as (type, body)); `response` the whole object as it stands"""

    def __init__(self, model: str, custom: set, body: dict, spaces: dict | None = None):
        self.custom, self.spaces, self.seq = custom, spaces or {}, 0
        self.response = {'id': _id('resp'), 'object': 'response', 'created_at': int(time.time()), 'status': 'in_progress', 'model': model, 'output': [],
                         'parallel_tool_calls': body.get('parallel_tool_calls', True), 'tool_choice': body.get('tool_choice', 'auto'), 'tools': body.get('tools') or [],
                         'store': False, 'error': None, 'incomplete_details': None, 'usage': None}
        self.text = self.think = None   # (the open message, the open reasoning: their output index)
        self.calls: dict[int, int] = {}  # (a chunk's tool call index -> its output index)
        self.finish = None

    def _e(self, kind: str, **more) -> tuple[str, dict]:
        self.seq += 1
        return kind, {'type': kind, 'sequence_number': self.seq, **more}

    def _snapshot(self) -> dict:
        return json.loads(json.dumps(self.response))

    def begin(self):
        yield self._e('response.created', response=self._snapshot())
        yield self._e('response.in_progress', response=self._snapshot())

    def _close_think(self):
        if self.think is None:
            return
        i, item = self.think, self.response['output'][self.think]
        text = item['summary'][0]['text']
        yield self._e('response.reasoning_summary_text.done', item_id=item['id'], output_index=i, summary_index=0, text=text)
        yield self._e('response.reasoning_summary_part.done', item_id=item['id'], output_index=i, summary_index=0, part={'type': 'summary_text', 'text': text})
        item['status'] = 'completed'
        yield self._e('response.output_item.done', output_index=i, item=item)
        self.think = None

    def _close_text(self):
        if self.text is None:
            return
        i, item = self.text, self.response['output'][self.text]
        part = item['content'][0]
        yield self._e('response.output_text.done', item_id=item['id'], output_index=i, content_index=0, text=part['text'], logprobs=[])
        yield self._e('response.content_part.done', item_id=item['id'], output_index=i, content_index=0, part=part)
        item['status'] = 'completed'
        yield self._e('response.output_item.done', output_index=i, item=item)
        self.text = None

    def _spaced(self, item: dict):
        """A call of a tool in a namespace: its own name, and the namespace's"""
        if item['name'] in self.spaces:
            item['namespace'], item['name'] = self.spaces[item['name']]

    def _add(self, item: dict) -> int:
        self.response['output'].append(item)
        return len(self.response['output']) - 1

    def feed(self, c: dict):
        if c.get('usage'):
            u = c['usage']
            i, o = int(u.get('prompt_tokens') or 0), int(u.get('completion_tokens') or 0)
            self.response['usage'] = {'input_tokens': i, 'input_tokens_details': {'cached_tokens': int((u.get('prompt_tokens_details') or {}).get('cached_tokens') or 0)},
                                      'output_tokens': o, 'output_tokens_details': {'reasoning_tokens': int((u.get('completion_tokens_details') or {}).get('reasoning_tokens') or 0)},
                                      'total_tokens': int(u.get('total_tokens') or i + o)}
        for ch in c.get('choices') or []:
            d = ch.get('delta') or {}
            if d.get('reasoning_content'):
                if self.think is None:
                    yield from self._close_text()
                    self.think = self._add({'id': _id('rs'), 'type': 'reasoning', 'summary': [{'type': 'summary_text', 'text': ''}], 'status': 'in_progress'})
                    item = self.response['output'][self.think]
                    yield self._e('response.output_item.added', output_index=self.think, item={**item, 'summary': []})
                    yield self._e('response.reasoning_summary_part.added', item_id=item['id'], output_index=self.think, summary_index=0, part={'type': 'summary_text', 'text': ''})
                item = self.response['output'][self.think]
                item['summary'][0]['text'] += d['reasoning_content']
                yield self._e('response.reasoning_summary_text.delta', item_id=item['id'], output_index=self.think, summary_index=0, delta=d['reasoning_content'])
            if d.get('content'):
                yield from self._close_think()
                if self.text is None:
                    self.text = self._add({'id': _id('msg'), 'type': 'message', 'role': 'assistant', 'status': 'in_progress', 'content': [{'type': 'output_text', 'text': '', 'annotations': []}]})
                    item = self.response['output'][self.text]
                    yield self._e('response.output_item.added', output_index=self.text, item={**item, 'content': []})
                    yield self._e('response.content_part.added', item_id=item['id'], output_index=self.text, content_index=0, part={'type': 'output_text', 'text': '', 'annotations': []})
                item = self.response['output'][self.text]
                item['content'][0]['text'] += d['content']
                yield self._e('response.output_text.delta', item_id=item['id'], output_index=self.text, content_index=0, delta=d['content'], logprobs=[])
            for tc in d.get('tool_calls') or []:
                yield from self._close_think()
                yield from self._close_text()
                n, f = tc.get('index', 0), tc.get('function') or {}
                if n not in self.calls:
                    self.calls[n] = self._add({'id': _id('fc'), 'type': 'function_call', 'status': 'in_progress', 'call_id': tc.get('id') or _id('call'),
                                               'name': f.get('name') or '', 'arguments': ''})
                    item = self.response['output'][self.calls[n]]
                    self._spaced(item)
                    shown = ({'id': item['id'], 'type': 'custom_tool_call', 'status': 'in_progress', 'call_id': item['call_id'], 'name': item['name'], 'input': ''}
                             if item['name'] in self.custom else dict(item))
                    yield self._e('response.output_item.added', output_index=self.calls[n], item=shown)
                item = self.response['output'][self.calls[n]]
                if f.get('name') and not item['name']:
                    item['name'] = f['name']
                if f.get('arguments'):
                    item['arguments'] += f['arguments']
                    if item['name'] not in self.custom:  # (a free-text tool's input: whole, at its end)
                        yield self._e('response.function_call_arguments.delta', item_id=item['id'], output_index=self.calls[n], delta=f['arguments'])
            if ch.get('finish_reason'):
                self.finish = ch['finish_reason']

    def end(self):
        yield from self._close_think()
        yield from self._close_text()
        for i in sorted(self.calls.values()):
            item = self.response['output'][i]
            item['status'] = 'completed'
            if 'namespace' not in item:
                self._spaced(item)
            if item['name'] in self.custom:  # (a free-text tool: its input as it is, as a custom tool call)
                try:
                    given = json.loads(item['arguments'] or '{}')
                    text = given.get('input', '') if isinstance(given, dict) else str(given)
                except ValueError:
                    text = item['arguments']
                self.response['output'][i] = item = {'id': item['id'], 'type': 'custom_tool_call', 'status': 'completed', 'call_id': item['call_id'], 'name': item['name'], 'input': text}
            else:
                yield self._e('response.function_call_arguments.done', item_id=item['id'], output_index=i, arguments=item['arguments'])
            yield self._e('response.output_item.done', output_index=i, item=item)
        if self.finish == 'length':
            self.response.update(status='incomplete', incomplete_details={'reason': 'max_output_tokens'})
            yield self._e('response.incomplete', response=self._snapshot())
        else:
            self.response['status'] = 'completed'
            yield self._e('response.completed', response=self._snapshot())

    def failed(self, e: ProviderError):
        self.response.update(status='failed', error={'code': e.kind, 'message': e.message})
        yield self._e('response.failed', response=self._snapshot())


def event(kind: str, body: dict) -> str:
    return f'event: {kind}\ndata: {json.dumps(body, ensure_ascii=False)}\n\n'
