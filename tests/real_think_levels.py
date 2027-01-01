"""How much the server's own models think at each level (off, low, medium, high), as askcat asks them (providers/ollama.py), and what Ollama
itself does with each value of `think`. Not among the tests run each time; nothing goes to an outside model; read-only use of the server's
Ollama (nothing pulled, unloaded or set: each model is asked with the context it's loaded with, so none is loaded again).

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_think_levels.py before
    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_think_levels.py after

1. Raw /api/chat (streamed) to each model with think false, "low", "medium", "high" and true: how long its thinking is (letters, and tokens: what
   Ollama counted it wrote, less the answer's). This says whether Ollama takes the level strings for that model or only on and off.
2. Four prompts (a word problem, a logic puzzle, a trip plan, a code bug) at each level, RUNS times, temperature 0 with a fixed seed,
   through the provider as askcat sends it (reasoning_effort): thinking tokens (the thinking pieces streamed: Ollama streams one token a
   piece), time to the first word of the answer, total time, and right or wrong where it can be checked. Printed as a table, and written
   whole to OUT (default: think-levels-<label>.json beside the work folder)."""
import _folder  # (first)
import sys; sys.stdout.reconfigure(line_buffering=True)
import asyncio, json, os, pathlib, re, statistics, time
import httpx
from askcat_server.providers import ollama as _ollama
from askcat_server.providers.ollama import Ollama

URL = os.environ.get('ASKCAT_OLLAMA_URL', 'http://127.0.0.1:11434')
MODELS = os.environ.get('MODELS', 'gemma4:e4b,qwen3.5:0.8b').split(',')
LEVELS = ['off', 'low', 'medium', 'high']
RUNS = int(os.environ.get('RUNS', '3'))
SEED = 7
MOST = 12000  # (tokens a run may write at most, its thinking too)
LABEL = sys.argv[1] if len(sys.argv) > 1 else 'run'
OUT = pathlib.Path(os.environ.get('OUT', pathlib.Path(__file__).resolve().parents[2] / f'think-levels-{LABEL}.json'))

PROMPTS = {
    'arith': ('A baker makes 14 trays of 18 cookies. She sells three quarters of them and gives away 25 of the rest. How many cookies are left? '
              'Give the number on the last line.', lambda a: '38' in a.strip().splitlines()[-1] if a.strip() else False),
    'logic': ('Alice, Bob and Carol each own exactly one pet: a cat, a dog or a fish, no two the same. Alice does not own the dog. Bob owns neither '
              'the dog nor the fish. Who owns the fish? Give only the name on the last line.', lambda a: 'alice' in a.strip().splitlines()[-1].lower() if a.strip() else False),
    'trip': ('Plan a 3-day trip to Kyoto for someone who likes gardens and food, on a modest budget. Keep it short: a few lines a day.', None),
    'bug': ('This Python function should return the sum of a list, but the result is sometimes wrong. Find the bug and give the fixed function.\n\n'
            'def total(xs):\n    s = 0\n    for i in range(1, len(xs)):\n        s += xs[i]\n    return s',
            lambda a: bool(re.search(r'range\(\s*len\(xs\)\s*\)|range\(\s*0\s*,|for \w+ in xs\b|sum\(xs\)|first element|index 0|xs\[0\]', a, re.I))),
}
PROBE = 'Is 221 a prime number? Answer yes or no, with one line of reason.'
SYSTEM = 'You are a helpful assistant.'  # (with a system message, as askcat always sends one: gemma4 thinks with one)


async def loaded(client) -> dict:
    """The context each model is loaded with, now (so it's asked with the same: none loaded again)"""
    r = await client.get(f'{URL}/api/ps')
    return {m['name']: m.get('context_length') for m in r.json().get('models') or []}


async def ctx_of(client, model: str) -> int:
    return (await loaded(client)).get(model) or 32768


async def raw(client, model: str):
    print(f'\n## raw /api/chat, {model}: what Ollama does with each value of think')
    print('| think | thinking letters | thinking tokens | answer letters |')
    print('|---|---|---|---|')
    rows = []
    for think in (False, 'low', 'medium', 'high', True):
        body = {'model': model, 'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': PROBE}], 'stream': True, 'think': think,
                'options': {'temperature': 0, 'seed': SEED, 'num_ctx': await ctx_of(client, model), 'num_predict': MOST}}
        th, an, d, err = '', '', {}, None
        try:  # (streamed, as askcat asks: gemma4 gives no thinking unstreamed)
            async with client.stream('POST', f'{URL}/api/chat', json=body, timeout=600) as r:
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    d = json.loads(line)
                    err = err or d.get('error')
                    th += (d.get('message') or {}).get('thinking') or ''
                    an += (d.get('message') or {}).get('content') or ''
        except (httpx.HTTPError, ValueError) as e:
            err = type(e).__name__
        if err:
            print(f'| {json.dumps(think)} | error: {str(err)[:80]} | | |')
            rows.append({'think': think, 'error': str(err)})
            continue
        rows.append({'think': think, 'thinking': len(th), 'answer': len(an), 'eval': d.get('eval_count')})
        print(f'| {json.dumps(think)} | {len(th)} | ~{max(0, (d.get("eval_count") or 0) - round(len(an) / 4))} (eval {d.get("eval_count")}) | {len(an)} |')
    return rows


async def one(provider, model: str, prompt: str, level: str) -> dict:
    req = {'model': model, 'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt}],
           'temperature': 0, 'seed': SEED, 'max_tokens': MOST, 'reasoning_effort': 'none' if level == 'off' else level, 'stream': True}
    began, first, thought, text, pieces, usage = time.monotonic(), None, '', '', 0, {}
    async for c in provider.stream(req):
        if c.get('usage'):
            usage = c['usage']
        for ch in c.get('choices') or []:
            d = ch.get('delta') or {}
            if d.get('reasoning_content'):
                thought += d['reasoning_content']
                pieces += 1
            if d.get('content'):
                first = first or time.monotonic()
                text += d['content']
    end = time.monotonic()
    return {'thinking_tokens': pieces, 'thinking_letters': len(thought), 'first': (first or end) - began, 'total': end - began,
            'completion': usage.get('completion_tokens'), 'answer': text}


async def levels(client, model: str):
    provider = Ollama(f'{URL}/v1', None, client, label='Ollama', ctx=lambda name: ctx_of(client, name))
    print(f'\n## {model}, as askcat asks it ({LABEL}): {RUNS} runs each, temperature 0, seed {SEED}')
    print('| prompt | level | thinking tokens (median, runs) | first answer word s | total s | right |')
    print('|---|---|---|---|---|---|')
    out = []
    for name, (prompt, ok) in PROMPTS.items():
        for level in LEVELS:
            runs = []
            for _ in range(RUNS):
                try:
                    runs.append(await one(provider, model, prompt, level))
                except Exception as e:  # (said, and on to the next)
                    runs.append({'error': f'{type(e).__name__}: {e}'})
            good = [r for r in runs if 'error' not in r]
            for r in good:
                r['right'] = ok(r['answer']) if ok else None
            out.append({'model': model, 'prompt': name, 'level': level, 'runs': runs})
            if not good:
                print(f'| {name} | {level} | {runs[0]["error"][:60]} | | | |')
                continue
            med = lambda k: statistics.median(r[k] for r in good)
            right = '-' if not ok else f'{sum(r["right"] for r in good)}/{len(good)}'
            print(f'| {name} | {level} | {med("thinking_tokens"):.0f} ({", ".join(str(r["thinking_tokens"]) for r in good)}) | {med("first"):.1f} | {med("total"):.1f} | {right} |')
    return out


async def main():
    async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10)) as client:
        have = {m['name'] for m in (await client.get(f'{URL}/api/tags')).json().get('models') or []}
        models = [m for m in MODELS if m in have]
        print(f'models: {models} (of {MODELS}); Ollama {(await client.get(f"{URL}/api/version")).json().get("version")}; '
              f'askcat keeps the levels itself: {"yes, " + str(_ollama.BUDGET) if hasattr(_ollama, "BUDGET") else "no"} ({_ollama.__file__})')
        got = {'label': LABEL, 'raw': {}, 'levels': []}
        if os.environ.get('RAW', '1') == '1':
            for m in models:
                got['raw'][m] = await raw(client, m)
        for m in models:
            got['levels'] += await levels(client, m)
        OUT.write_text(json.dumps(got, ensure_ascii=False, indent=1))
        print(f'\nwritten: {OUT}')


asyncio.run(main())
