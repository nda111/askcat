"""`ask_person`: a model asks the person with a small form (corecat 1.12's views: choices, rows to untick, fields), and their answer
comes back to it as the tool's result. Answering runs nothing (perm.py's kind QUESTION: asked in every mode, never answered by one).

- The arguments are corecat's QUESTION_SCHEMA (summary, blocks), made a view and checked by `views.question` (only text, choice, field
  and flat checks; small). Not one: the model is told what's wrong, nobody is asked.
- The card: kind 'question', its text the view in plain words (`views.as_text`), its view drawn by askcat-web and corecat's AskBox
  ("Send" / "Skip"). The view is kept with the card on the server, and the answer is checked against it only.
- The result: `views.answer_json` with `views.answer_text` beside it. Skipped, or not answered in a day: the model is told so (perm.py).
- Given (plugin.py's start_chat): only where the page that asked can draw it (askcat-web, an app's AskBox: a browser's request, not an
  agent's token); to outside models always, to the server's own when apppicks.asks finds it near the question."""
import json
import re

from . import perm

NAME = 'ask_person'
WHAT = ("Ask the person with a small form, and wait for their answer: options to pick (choice), rows they may untick (checks), or "
        "something to type (field). Use it, rather than asking in words, when what they asked is unclear or has real choices only they "
        "can make (which one, how many, what name, which date), before you go on; ask everything at once, briefly. Not for what you can "
        "look up or decide yourself, and not to confirm a change: changes are asked about by themselves. Their answer comes back as this "
        "tool's result. Each block has a \"type\": text, choice, field or checks. For example: "
        '{"summary": "A few things first", "blocks": [{"type": "choice", "id": "style", "label": "What kind of trip?", "options": '
        '[{"id": "city", "text": "City"}, {"id": "nature", "text": "Nature"}]}, {"type": "field", "id": "days", "label": "How many days?", '
        '"kind": "number"}]}')

# (said with the question to the server's own models when they're given ask_person: gemma4:e4b, given the tool alone, or told so before the
# chat, mostly wrote its questions in its answer instead. Measured on four unclear requests, 10 runs each (tests/real_small_plans.py,
# 2026-12-28): no note 3/40 asked with the tool, the same said before the chat 3/40, NOTE 18/40, NOTE_FIRST 27/40. NOTE_FIRST where
# nothing else says what to do first; NOTE, softer, beside an app skill's instructions, which say when to ask)
# (next-44: also where the open choices can be answered on a change card (an app's change tool given, of an app the question names, the
# scope or the asking app points at, or whose skill fits): NOTE_FIRST there had gemma4:e4b ask in words and never reach bibcat_organize or
# make_collection. A change's card is where they choose among their things; only a value they didn't give is asked for first (dbcat:
# "이 파일 이름 바꿔줘" went to a card renaming it to a name made up))
NOTE = (f"[From askcat, not from the person: if you need their choices or details before you can go on, ask with the tool {NAME} (one "
        "form with all your questions), not in words in your answer. A change's card lets them choose among their things, so don't ask about "
        "those first; ask first only for a value they didn't give and only they know (a new name, a folder to make, a date), never made up. "
        "Once they have asked for a change or agreed to one, don't ask again whether to go on: make the change's call; its card is their approval.]")
NOTE_FIRST = (f"[From askcat, not from the person: if this leaves choices open that only they can make, your first step is a call of "
              f"{NAME}: one form with all your questions (choices, fields). Never write those questions in your answer.]")


def available() -> bool:
    """corecat has views (1.12.0)"""
    V = perm.views()
    return bool(V and hasattr(V, 'question') and hasattr(V, 'QUESTION_SCHEMA'))


def params() -> dict:
    return dict(perm.views().QUESTION_SCHEMA['properties'])


def tool(lang: str):
    from .tools import Tool
    V = perm.views()

    def plan(v, a):
        try:
            view = V.question(read(a))
        except V.ViewError as e:  # (told to the model; nobody is asked)
            return f'{NAME}: {e}. Nothing was asked: fix the question and call {NAME} again.'
        return V.as_text(view, lang), a, view

    async def run(v, a, once, view=None, answer=None):
        if view is None:  # (never answered on a view: nothing to give back)
            return f'{NAME}: no answer came.'
        return answer_for_model(view, answer, lang)
    return Tool(NAME, WHAT, params(), run, perm.QUESTION, plan, optional=('summary',), plans=False)


TWICE = True  # (a block's type written as its kind too: the kind dropped)
BLOCK_ID = re.compile(r'^[a-z0-9_-]{1,40}\Z')
ITEM_ID = re.compile(r'^[A-Za-z0-9_.:@/+=-]{1,100}\Z')


def read(args):
    """The model's arguments as given, but for what small models write otherwise (gemma4:e4b, 2026-12-24): a block's type written as its
    `kind` (or a field's kind as its type, or its type written as its kind too), a text block's words as its `label`, ids in other letters ("스타일": made b1, o1, …). Then
    checked as corecat checks a question: nothing else is taken"""
    if not isinstance(args, dict) or not isinstance(args.get('blocks'), list):
        return args
    types, kinds = ('text', 'choice', 'field', 'checks'), ('text', 'long', 'number', 'date', 'pick')
    out = []
    for n, b in enumerate(args['blocks'], 1):
        if not isinstance(b, dict):
            out.append(b)
            continue
        if TWICE and b.get('type') in types and b.get('kind') in types and b.get('kind') not in kinds:  # (its type written twice: {"type": "field", "kind": "field"})
            b = {k: x for k, x in b.items() if k != 'kind'}
        if 'type' not in b and b.get('kind') in types:
            b = {**{k: x for k, x in b.items() if k != 'kind'}, 'type': b['kind']}
        elif 'type' not in b and b.get('kind') in kinds:
            b = {**b, 'type': 'choice' if b['kind'] == 'pick' and b.get('many') else 'field'}
            if b['type'] == 'choice':
                b.pop('kind')
        if b.get('type') == 'text' and not b.get('text') and isinstance(b.get('label'), str):
            b = {**{k: x for k, x in b.items() if k != 'label'}, 'text': b['label']}
        if b.get('type') in ('choice', 'field', 'checks') and not (isinstance(b.get('id'), str) and BLOCK_ID.match(b['id'])):
            b = {**b, 'id': f'b{n}'}
        for many in ('options', 'rows'):
            if isinstance(b.get(many), list):
                b = {**b, many: [{**o, 'id': f'o{i}'} if isinstance(o, dict) and not (isinstance(o.get('id'), str) and ITEM_ID.match(o['id'])) else o
                                 for i, o in enumerate(b[many], 1)]}
        out.append(b)
    return {**args, 'blocks': out}


def answer_for_model(view: dict, values: dict, lang: str = 'en') -> str:
    """The person's answer as the tool's result: the JSON (answer_json), then the same in words (answer_text)"""
    V = perm.views()
    return ('(From askcat) The person answered your question:\n' + json.dumps(V.answer_json(view, values), ensure_ascii=False)
            + '\n\n' + V.answer_text(view, values, lang))
