"""Rows the person unticked on a change card don't come back as a new card in the same answer (hubcat's check 1229, A2: LoRA unticked on
bibcat_file, and the model at once called bibcat_file for LoRA alone). perm.Permits, without a model or a server: a fake tool with
bibcat's card shape (a text block, then checks('refs') rows with an aside, and a summary), and a tree with checks.
Run: uv run python tests/test_untick.py"""
import _folder  # (first)
import asyncio
import sys
from types import SimpleNamespace

from askcat_server import perm
from corecat import views as V

checks = 0


def check(ok, what):
    global checks
    checks += 1
    if not ok:
        print('FAIL', what, flush=True)
        sys.exit(1)


class Core:
    class db:
        one = staticmethod(lambda sql, *a: {'x': 1} if 'from users' in sql else None)
    sync_head = staticmethod(lambda *a: 0)


PAPERS = {'r1': ('LoRA: Low-Rank Adaptation of Large Language Models', '2021'), 'r2': ('Prefix-Tuning', '2021'), 'r3': ('QLoRA', '2023'), 'r4': ('Adapters', '2019')}


def bib_view(ids, same_ids=True):
    """bibcat_file's card, as bibcat 1.x draws it. `same_ids` False: the same papers under other ids (matched by their words)"""
    head = f'File {len(ids)} references in "PEFT":'
    rows = [{'id': i if same_ids else f'x{i}', 'text': PAPERS[i][0], 'aside': PAPERS[i][1]} for i in ids]
    return V.check(V.view(V.text(head.rstrip(':')), V.checks('refs', rows), summary=head.rstrip(':')))


def tree_view(ids):
    return V.check(V.view(V.tree('t', [{'id': i, 'name': PAPERS[i][0]} for i in ids], checks=True), summary='Tag'))


def tool(name='bibcat_file'):
    return SimpleNamespace(name=name, kind='change', stays=False)


async def card(p, t, view, app='bibcat', untick=(), block='refs'):
    """One may(): the card answered with these unticked. (said, words, the view the card showed (None: no card))"""
    seen = {}

    async def answer():
        while not p.card:
            await asyncio.sleep(0.01)
        seen['view'] = p.card.get('view')
        ticked = [r['id'] for b in seen['view']['blocks'] for r in (b.get('rows') or b.get('nodes') or []) if b.get('id') == block and r['id'] not in untick]
        p.answer(p.card['id'], 'once', answer={block: ticked})
    helper = asyncio.ensure_future(answer())
    got = {}
    said, words = await asyncio.wait_for(p.may(t, f'{t.name} card', also=lambda: {'app': app}, view=view, got=got), 5)
    if not seen:
        helper.cancel()
    return said, words, seen.get('view'), got


def permits():
    return perm.Permits(Core(), 1, 'read')


async def main():
    # 1. untick 1 of 3, then the same 1 alone: no card, and told it's final
    p = permits()
    said, _, shown, got = await card(p, tool(), bib_view(['r1', 'r2', 'r3']), untick=('r1',))
    check(said == 'once' and shown and got['answer']['refs'] == ['r2', 'r3'], f'the first card allowed with LoRA unticked: {said}, {got}')
    check('r1' in p.unticked['bibcat']['ids'], 'and LoRA kept as unticked in this answer')
    said, words, shown, _ = await card(p, tool(), bib_view(['r1']))
    check(said == 'no' and shown is None and p.card is None, f'LoRA alone again: no card ({said}, {shown})')
    check(words.startswith('Not done: the person unticked these on the card before, by choice') and 'LoRA: Low-Rank' in words and "don't call it again" in words, f'told: {words!r}')
    # (final, for the follow-ups: a change's result that isn't "<tool>: ", "<tool> failed" or "<tool> was not done" counts as one made)
    check(not words.startswith('bibcat_file') and ('bibcat_file', words) not in {(n, w) for n, w in p.refused}, 'not a refusal the follow-up nudges would push again')
    # the same papers under other ids (another tool's rows): matched by title and year
    said, words, shown, _ = await card(p, tool('bibcat_tag'), bib_view(['r1'], same_ids=False))
    check(said == 'no' and shown is None, f'the same paper by its words, another tool of bibcat: no card ({said})')

    # 2. untick 1, then a card with it and a new one: shown, that row unticked
    said, _, shown, got = await card(p, tool(), bib_view(['r1', 'r4']), untick=('r1',))
    rows = {r['id']: r for r in shown['blocks'][1]['rows']}
    check(said == 'once' and rows['r1'].get('on') is False and rows['r4'].get('on', True), f'LoRA and a new one: card shown, LoRA unticked ({rows})')
    check(V.defaults(shown)['refs'] == ['r4'], 'unticked by the view itself (corecat\'s defaults)')
    check(V.check(shown) == shown, 'the view as changed still one corecat takes')
    # and the person may still tick it
    p2 = permits()
    await card(p2, tool(), bib_view(['r1', 'r2']), untick=('r1',))
    said, _, shown, got = await card(p2, tool(), bib_view(['r1', 'r3']), untick=())
    check(said == 'once' and got['answer']['refs'] == ['r1', 'r3'], f'ticked again by the person: done ({got})')

    # 3. a new question (a new answer, a new Permits): allowed
    p3 = permits()
    said, _, shown, _ = await card(p3, tool(), bib_view(['r1']))
    check(said == 'once' and shown and all(r.get('on', True) for r in shown['blocks'][1]['rows']), 'a new question: the card for LoRA shown, ticked')

    # 4. another app's rows with the same words: not blocked (each app's rows are its own)
    said, _, shown, _ = await card(p, tool('dbcat_move'), bib_view(['r1']), app='dbcat')
    check(said == 'once' and shown and all(r.get('on', True) for r in shown['blocks'][1]['rows']), f'dbcat with the same words: asked as ever ({said})')

    # 5. a tree with checks: the same
    p5 = permits()
    said, _, shown, got = await card(p5, tool('bibcat_tag'), tree_view(['r1', 'r2', 'r3']), untick=('r2',), block='t')
    check(said == 'once' and 'r2' in p5.unticked['bibcat']['ids'], f'a tree, one node unticked ({got})')
    said, words, shown, _ = await card(p5, tool('bibcat_tag'), tree_view(['r2']), block='t')
    check(said == 'no' and shown is None and 'Prefix-Tuning' in words, 'that node alone again: no card')
    said, _, shown, _ = await card(p5, tool('bibcat_tag'), tree_view(['r2', 'r4']), untick=('r2',), block='t')
    nodes = {n['id']: n for n in shown['blocks'][0]['nodes']}
    check(said == 'once' and nodes['r2'].get('on') is False and nodes['r4'].get('on', True), 'with a new node: shown, that node unticked')

    # 6. what's untouched: a card with no rows, a question, reading
    p6 = permits()
    await card(p6, tool(), bib_view(['r1', 'r2']), untick=('r1',))
    field = V.check(V.view(V.field('name', 'Collection name', value='PEFT'), summary='New collection'))

    async def plain(view):
        async def ok():
            while not p6.card:
                await asyncio.sleep(0.01)
            p6.answer(p6.card['id'], 'once', answer={'name': 'PEFT'})
        h = asyncio.ensure_future(ok())
        r = await asyncio.wait_for(p6.may(tool('bibcat_new_collection'), 'new', also=lambda: {'app': 'bibcat'}, view=view, got={}), 5)
        await h
        return r
    check((await plain(field))[0] == 'once', 'a card with no rows: asked as ever')
    check((await p6.may(SimpleNamespace(name='bibcat_find', kind='read', stays=False), 'find'))[0] == 'go', 'reading: as ever')
    check(perm.left_out(bib_view(['r1', 'r2']), {'refs': ['r2']}) == [PAPERS['r1'][0]], 'left_out: words, as before')


asyncio.run(main())
print(f'test_untick: {checks} checks passed')
