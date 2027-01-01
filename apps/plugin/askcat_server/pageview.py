"""The asking page's own view tools (next-49, corecat 1.13.0's `page`): what an app's page gives with a question that only changes what's
shown there (going to a page, scrolling, zooming, opening, finding). The model sees each as page_<name>, a read: run at once, no card, no
undo, never light. A call is put in the run's state (`page_calls`), the page that asked runs it and answers (POST _ask/{run}/page: the
provider's page_answer), and the model is told what came of it; the page's done line goes in the run's state (`viewed`), not in `said`.
A page that doesn't answer in WAIT seconds, or one that stopped looking at the run GONE seconds ago (closed, say), is said to have gone:
the answer goes on without it. Only for a question from a person's own page (corecat's _ask, a browser or the hub): never an agent's
token, MCP, /v1 or askcat's command line."""
import asyncio
import contextlib
import json
import re
import secrets
import time

WAIT, GONE = 20.0, 30.0
MOST, RESULT_MOST = 30, 8000
NAME = re.compile(r'^[a-z][a-z0-9_]{0,39}$')
GONE_SAID = "The page didn't answer; it may have been closed. Go on without it."


def specs_of(v) -> list[dict]:
    """The page's tools as askcat takes them (corecat checked them already; again, in case): [{name, about, params, done?}]"""
    out, seen = [], set()
    for t in v if isinstance(v, list) else []:
        if not isinstance(t, dict) or not isinstance(t.get('name'), str) or not NAME.match(t['name']) or t['name'] in seen or not isinstance(t.get('about'), str):
            continue
        seen.add(t['name'])
        params = t.get('params') if isinstance(t.get('params'), dict) else {}
        done = t.get('done') if isinstance(t.get('done'), (dict, str)) else None
        out.append({'name': t['name'], 'about': ' '.join(t['about'].split())[:300], 'params': params, **({'done': done} if done else {})})
    return out[:MOST]


DONE_SAID = {'en': 'Done on the page', 'ko': '화면을 옮겼어요'}


def done_line(spec: dict, args: dict, lang: str) -> str:
    """What the page says it did, in the run's language: its `done` in that language, filled from the call's arguments; else a short
    line of askcat's in that language (never the page's English about or done on a Korean run: the person saw "Went there" once)"""
    d = spec.get('done')
    said = d.get(lang) if isinstance(d, dict) else d if isinstance(d, str) and lang == 'en' else None
    if isinstance(said, str) and said.strip():
        a = args if isinstance(args, dict) else {}
        return re.sub(r'\{(\w+)\}', lambda m: str(a.get(m.group(1), '')) if not isinstance(a.get(m.group(1)), (dict, list)) else '', said).strip()[:200]
    return DONE_SAID.get(lang, DONE_SAID['en'])


# (what the model is told with the page's tools: a question that only moved or showed something gets one short line, as the cat's
# bubble shows it with the window closed: at most 160 characters, two lines, no card)
TOLD = ('The tools named page_… only change what the person sees on the page they asked from. When the question asks only to move to or show '
        'something there, and you used only those tools, answer in one short line in the person\'s language saying what is now shown, '
        'such as "References로 이동했어요 · p. 11" or "Moved to References · p. 11": no list, no headings, no more.')


def tools(state: dict, specs: list[dict], lang: str) -> list:
    """The tools.Tool of the page's tools, for this run (its `state`): each call waits for the page's answer"""
    from .tools import Tool
    state.setdefault('page_calls', [])
    state.setdefault('viewed', [])
    state.setdefault('page_waits', {})
    state.setdefault('polled', time.monotonic())
    out = []
    for s in specs:
        props = s['params'].get('properties') if isinstance(s['params'].get('properties'), dict) else {}
        need = [k for k in s['params'].get('required') or [] if k in props] if isinstance(s['params'].get('required'), list) else []

        async def run(v, a, once, view=None, answer=None, s=s):
            if time.monotonic() - state.get('polled', 0) > GONE:
                return GONE_SAID
            pid = 'pg' + secrets.token_hex(8)
            fut = asyncio.get_running_loop().create_future()
            state['page_waits'][pid] = fut
            call = {'id': pid, 'name': f"page_{s['name']}", 'args': a if isinstance(a, dict) else {}}
            state['page_calls'].append(call)
            try:
                ok, result, error = await asyncio.wait_for(asyncio.shield(fut), WAIT)
            except asyncio.TimeoutError:
                return GONE_SAID
            finally:
                state['page_waits'].pop(pid, None)
                with contextlib.suppress(ValueError):
                    state['page_calls'].remove(call)
            if not ok:
                return f"The page couldn't do it: {error or 'no reason given'}."
            state['viewed'].append({'tool': call['name'], 'text': done_line(s, call['args'], lang)})
            if result is None:
                return 'Done on the page.'
            got = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
            return f'Done on the page. It says: {got[:RESULT_MOST]}'

        out.append(Tool(f"page_{s['name']}", f"{s['about']} (On the page the person is looking at: it only changes what is shown there.)", props, run, 'read',
                        plan=lambda v, a: (json.dumps(a, ensure_ascii=False, sort_keys=True), a), optional=tuple(k for k in props if k not in need), free=True))
    return out


def answer(state: dict, pid: str, ok: bool, result, error) -> bool:
    """The page's answer to one of the run's page calls; False: none such waits (answered already, or gone)"""
    fut = (state.get('page_waits') or {}).get(pid)
    if fut is None or fut.done():
        return False
    fut.set_result((bool(ok), result, error))
    return True


def seen(state: dict) -> None:
    """The asking page looked at the run (its state asked for): it's still there"""
    state['polled'] = time.monotonic()
