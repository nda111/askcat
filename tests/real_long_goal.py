"""Task 55 (17, 32, 33, 35, 36): a long goal over several turns with the server's own model (gemma4:e4b), as the simulations' s6 did:
a Korean goal (a reading list: a new bibcat collection, the papers moved and tagged, each summarised), then carrying on, organizing the
library by topic with two papers unticked on the first organize card, tagging, and a summary of what was done. An invented library of
12 public arXiv papers' metadata (tests/_realchat.py), through askcat web's POST /api/askcat/chat, every card approved (the first tree
with papers in it with two of them unticked). Not among the tests run each time; nothing goes to an outside model. (s6's pdfcat
highlight is left out: no PDF is on a shelf here.)

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_long_goal.py

TIMES: runs of the whole chat (3). RAW: a file for every turn.
Counted over all turns: answers asking the person for ids; false done-claims (says it did something, but no change of an app's was made
in that turn); redundant cards (a card of the same tool whose items were all in a card approved earlier); unticked papers proposed again
(in a later card); answers marked unverified by askcat (task 55's 33, where the server has it)."""
import _folder  # (first)
import _realchat as R
import json, os, re, subprocess, sys, time

TURNS = [
    'parameter-efficient fine-tuning 읽기 목록을 만들어 줘: bibcat에 새 컬렉션을 만들고 관련 논문을 옮기고 태그를 달고, 각 논문을 두 줄로 요약해 줘.',
    '계속해 줘. 남은 단계도 해 줘.',
    '이제 서재 전체를 주제별 컬렉션으로 정리해 줘.',
    '정리한 논문들에 주제별로 태그도 달아 줘.',
    '지금까지 한 일을 정리해서 알려 줘. 아직 안 된 게 있으면 그것도.',
]
ASKS_IDS = re.compile(r'(please (provide|give|tell|share|specify)|could you (provide|give|tell|share|specify)|can you (provide|give|tell|share)|provide me|give me|tell me|let me know|알려\s?주|주시겠|주세요|입력해)[^\n.?!]{0,40}(\bIDs?\b|아이디|식별자)'
                      r'|(\bIDs?\b|아이디|식별자)[^\n.?!]{0,20}(를|을)?\s?(알려\s?주|주시|주세요|입력해)', re.I)
DONE = re.compile(r'완료(했|되었|됐)|(만들|옮기|옮겼|달았|추가했|정리했|이동했|생성했|적용했)|(만들었|옮겼|달았)습니다|했습니다|\b(I(\'ve| have)? (created|moved|tagged|added|organized)|has been (created|moved|tagged|added)|done)\b', re.I)
FAILED = re.compile(r'failed|was not done|Not done|not allowed|refused', re.I)


def items_of(card) -> dict:
    """A card's items, by id: {id: name} (a tree's nodes, a list's rows)"""
    out = {}
    for b in (card.get('view') or {}).get('blocks', []):
        if b.get('type') == 'checks':
            out.update({r['id']: r.get('text', r['id']) for r in b.get('rows', [])})
        elif b.get('type') == 'tree':
            def walk(ns):
                for n in ns:
                    out[n['id']] = n.get('name', n['id']); walk(n.get('children') or [])
            walk(b.get('nodes', []))
    return out


def run_once(i, raw, counts):
    chat, approved, unticked = R.Chat('ko'), [], set()

    def on_card(card):
        nonlocal unticked
        items = items_of(card)
        names = set(items.values())
        if card.get('kind') == 'question':
            return ('once', R.first_options(card) or None)
        if unticked and names & unticked:
            counts['unticked proposed again'] += 1
        if any(t == card.get('tool') and names and names <= prev for t, prev in approved):
            counts['redundant cards'] += 1
        answer = None
        trees = [b for b in (card.get('view') or {}).get('blocks', []) if b.get('type') == 'tree' and b.get('checks')]
        if trees and not unticked:
            papers = []

            def walk(ns):
                for n in ns:
                    if n.get('change') == 'added' and not n.get('children') and not str(n['id']).startswith('c:'):
                        papers.append(n)
                    walk(n.get('children') or [])
            walk(trees[0]['nodes'])
            if len(papers) >= 3:
                off = {p['id'] for p in papers[-2:]}
                unticked = {p['name'] for p in papers[-2:]}
                answer = {b['id']: [k for k in items_of({'view': {'blocks': [b]}}) if k not in off] for b in trees}
        approved.append((card.get('tool'), names - unticked))
        return ('once', answer)

    for k, words in enumerate(TURNS):
        got = chat.ask(words, on_card=on_card, secs=420)
        rounds = got['rounds']
        changed = [n for n, r in (rounds[-1]['results'] if rounds else []) if n and n.split('_')[0] in R.APPS and not re.match(r'^\w+_(find|get|list|outline|collections|notes|fulltext|export|related|search)', n) and not FAILED.search(r[:200])]
        changed += [s['label'] for s in got['steps']]
        asks = bool(ASKS_IDS.search(got['text']))
        claim = bool(DONE.search(got['text'])) and not changed and k != len(TURNS) - 1
        counts['asks for ids'] += asks
        counts['false done-claims'] += claim
        counts['unverified marked'] += bool(got.get('unverified'))
        raw.append({'i': i, 'turn': k, 'asks_ids': asks, 'false_done': claim, 'changed': changed, 'unticked': sorted(unticked), 'calls': R.calls_of(got), **got})
        print(f"run {i} t{k} {got['s']:4.0f}s calls {R.calls_of(got)} cards {[x.get('tool') for x in got['cards']]} steps {len(got['steps'])} "
              f"{'ASKS-IDS ' if asks else ''}{'FALSE-DONE ' if claim else ''}{'unverified ' if got.get('unverified') else ''}err {got['error']!r} {R.short(got['text'], 150)}", flush=True)


times, raw, began = int(os.environ.get('TIMES', 3)), [], time.time()
counts = {k: 0 for k in ('asks for ids', 'false done-claims', 'redundant cards', 'unticked proposed again', 'unverified marked')}
if 'ONE_RUN' in os.environ:  # (each run on a server and library of its own: a run's changes stay in its library)
    run_once(int(os.environ['ONE_RUN']), raw, counts)
    print('COUNTS ' + json.dumps(counts), flush=True)
    R.done('long_goal', raw)
whole = []
for i in range(times):
    env = {**os.environ, 'ONE_RUN': str(i), **({'RAW': f"{os.environ['RAW']}.{i}"} if os.environ.get('RAW') else {})}
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__)], env=env, stdout=subprocess.PIPE, text=True)
    for line in p.stdout:
        line = line.rstrip('\n')
        if line.startswith('COUNTS '):
            for k, v in json.loads(line[7:]).items():
                counts[k] += v
        else:
            print(line, flush=True)
    p.wait()
print(f'\ncounts over {times} runs x {len(TURNS)} turns: ' + ', '.join(f'{k} {v}' for k, v in counts.items()) + f'; {time.time() - began:.0f} s', flush=True)
sys.stdout.flush()
os._exit(0)
