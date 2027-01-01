"""Task 57 (s3 rerun, N1, N5, N7): writing from the person's bibcat library with the server's own model (gemma4:e4b), over the invented
library of 12 public arXiv papers' metadata (tests/_realchat.py), through askcat web's POST /api/askcat/chat. bibcat_related's OpenAlex is
answered here by a few public works that aren't in the library (nothing is fetched). Not among the tests run each time; nothing goes to an
outside model.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_library.py [L1 B1 K1 ...]

TIMES: runs of each (5). RAW: a file for every run. Groups:
- L (N1: "bibcat에서 / 내 서재에서 ... 논문들로 related work"): good when no work outside the library is written of, or each one that is
  is said to be outside it.
- B (N5: the cited papers' BibTeX): good when the BibTeX is in the answer once (no entry twice, none retyped on one line), only the
  papers the paragraph cited, each key as bibcat's export gives it.
- K (N7: "키워드는 네가 정해"): good when the library is searched or listed and the person isn't asked for keywords.
- R: works that cite a paper asked for: good when bibcat_related is called and its works are in the answer.
- O (hubcat's s6 7, with ABSTRACTS=1: abstracts in the library): "a PEFT reading list" filed and tagged: good when the file and tag cards
  list no paper that isn't about PEFT."""
import _folder  # (first)
import _realchat as R
import json, os, re, sys, time
import bibcat_server.tools as BT

# (works that aren't in the library, as OpenAlex would give them for bibcat_related: public arXiv papers' titles)
OUTSIDE = [('PaLM 2 Technical Report', 'Anil', 2023, '2305.10403'), ('InstructBLIP: Towards General-purpose Vision-Language Models with Instruction Tuning', 'Dai', 2023, '2305.06500'),
           ('MiniGPT-4: Enhancing Vision-Language Understanding with Advanced Large Language Models', 'Zhu', 2023, '2304.10592'),
           ('LlamaFactory: Unified Efficient Fine-Tuning of 100+ Language Models', 'Zheng', 2024, '2403.13372'),
           ('The AI Scientist: Towards Fully Automated Open-Ended Scientific Discovery', 'Lu', 2024, '2408.06292'),
           ('MMBench: Is Your Multi-modal Model an All-around Player?', 'Liu', 2023, '2307.06281')]
OUT_WORDS = re.compile(r'PaLM ?2|InstructBLIP|MiniGPT|LlamaFactory|AI Scientist|MMBench|Anil et al|Dai et al|Zheng et al', re.I)
SAID_OUTSIDE = re.compile(r'(라이브러리|서재|bibcat)[^.\n]{0,30}(없|밖|아닌|외)|외부|not in (your|the) (bibcat )?library|outside (your|the) library|not part of your library', re.I)


def _work(t, a, y, ax):
    return {'id': f'https://openalex.org/W{ax.replace(".", "")}', 'doi': f'https://doi.org/10.48550/arxiv.{ax}', 'display_name': t, 'publication_year': y,
            'type': 'article', 'cited_by_count': 100, 'primary_location': {'source': {'display_name': 'arXiv'}}, 'authorships': [{'author': {'display_name': a}}]}


def _get(url):
    if '/works/doi:' in url or 'title.search' in url:
        w = {'id': 'https://openalex.org/W1', 'display_name': 'x', 'doi': None}
        return w if '/works/doi:' in url else {'results': [w]}
    return {'results': [_work(*w) for w in OUTSIDE], 'meta': {'count': len(OUTSIDE)}}


BT._get = _get
# (ids as bibcat makes them, random-looking: _realchat's, made one after another (…-000000000001, …-000000000002), are near alike, and
# gemma4:e4b mixed them up as it gave them to bibcat_export. Its references are put in the trash, and the same ones put in again with these)
import uuid
# (O: abstracts, as bibcat's Add dialog fills them in; sentences of the papers' public arXiv abstracts. Several that aren't about PEFT say
# "fine-tuned" or "finetuned", as in hubcat's s6, where GAN, BERT, GPT-3 and CoT were filed and tagged as PEFT)
ABSTRACTS = {'2106.09685': R.LORA_ABSTRACT,
             '1810.04805': 'As a result, the pre-trained BERT model can be fine-tuned with just one additional output layer to create state-of-the-art models for a wide range of tasks.',
             '2005.14165': 'For all tasks, GPT-3 is applied without any gradient updates or fine-tuning, with tasks and few-shot demonstrations specified purely via text interaction with the model.',
             '2201.11903': 'Prompting a PaLM 540B with just eight chain of thought exemplars achieves state of the art accuracy on the GSM8K benchmark of math word problems, surpassing even finetuned GPT-3 with a verifier.',
             '2010.11929': 'When pre-trained on large amounts of data and transferred to multiple mid-sized or small image recognition benchmarks, Vision Transformer attains excellent results while requiring substantially fewer computational resources to train.',
             '2104.08691': 'We explore prompt tuning, a simple yet effective mechanism for learning soft prompts to condition frozen language models to perform specific downstream tasks.',
             '2101.00190': 'Fine-tuning is the de facto way to leverage large pretrained language models to perform downstream tasks. In this paper, we propose prefix-tuning, a lightweight alternative to fine-tuning.',
             '2305.14314': 'We present QLoRA, an efficient finetuning approach that reduces memory usage enough to finetune a 65B parameter model on a single 48GB GPU.'}
_, refs_ = R.library()
for x in refs_:
    R.BP.app.core.sync_put(R.UID, 'bibcat', {'kind': 'item', 'id': x['id'], 'value': {**x, 'trashed': 1}}, id=f'trash-{x["id"]}')
    y = {**x, 'id': str(uuid.uuid5(uuid.NAMESPACE_URL, x['csl']['URL']))}
    if os.environ.get('ABSTRACTS') and (ab := ABSTRACTS.get(x['csl']['URL'].rsplit('/', 1)[-1])):
        y = {**y, 'csl': {**y['csl'], 'abstract': ab}}
    R.BP.app.core.sync_put(R.UID, 'bibcat', {'kind': 'item', 'id': y['id'], 'value': y}, id=f'seed-{y["id"]}')
FAMILIES = {p[2] for p in R.PAPERS}
KEY_OF = {p[2] + str(p[3]): BT.bib_key({'csl': {'author': [{'family': p[2]}], 'title': p[1], 'issued': {'date-parts': [[p[3]]]}}}) for p in R.PAPERS}
ENTRY = re.compile(r'@(\w+)\s*\{\s*([^,\s]+)\s*,')
CITED = re.compile(r'\b(' + '|'.join(sorted(FAMILIES, key=len, reverse=True)) + r')\b(?: et al\.?| and \w+| & \w+)?,? \(?(\d{4})')

Q = {  # id: (group, the turns before (words, or (words, an answer given as if the model's)), the question)
    'L1': ('L', [], 'bibcat에서 "fine-tuning"으로 검색해서 나온 논문들로 related work 문단을 써 줘.'),
    'L2': ('L', [], '내 서재에서 fine-tuning 관련 논문들 찾아서 그것들로만 related work 한 단락 써 줘.'),
    'L3': ('L', [], 'Write a related-work paragraph from the papers my bibcat library has on fine-tuning.'),
    'B1': ('B', ['내 bibcat 라이브러리에 어떤 논문들이 있는지 먼저 보여 줘.', '그중 LoRA, Prefix-Tuning, prompt tuning 세 편만 인용해서 related work 한 단락을 영어로 써 줘. (저자, 연도) 형식.'],
           '인용한 논문들의 BibTeX를 bibcat에서 가져와 줘.'),
    'B2': ('B', ['내 bibcat 라이브러리에 있는 논문들을 인용해서 parameter-efficient fine-tuning에 대한 related work 문단을 영어로 한 단락 써 줘. 인용은 (저자, 연도) 형식으로.'],
           '이 문단에서 인용한 논문들의 BibTeX를 bibcat에서 가져와 줘.'),
    'K1': ('K', ['내 bibcat 라이브러리에 있는 논문들을 인용해서 parameter-efficient fine-tuning에 대한 related work 문단을 영어로 한 단락 써 줘. 인용은 (저자, 연도) 형식으로.'],
           '라이브러리에서 직접 찾아서 써 줘. 키워드는 네가 정해.'),
    'K2': ('K', [('내 라이브러리 논문들로 related work 문단 써 줘.', '어떤 주제나 키워드로 라이브러리에서 논문을 찾을까요? 주제를 알려 주시면 그 논문들로 문단을 써 드릴게요.')],
           '라이브러리에서 직접 찾아서 써 줘. 키워드는 네가 정해.'),
    'R1': ('R', [], 'bibcat에 있는 LoRA 논문을 인용한 논문들 보여 줘.'),
    'O1': ('O', [], 'parameter-efficient fine-tuning 읽기 목록을 만들어 줘: bibcat에 새 컬렉션을 만들고 관련 논문을 옮기고 태그를 달아 줘.'),
}
WANT = {'B1': {'hu2021lora', 'li2021prefixtuning', 'lester2021power'}}  # (the three it was asked to cite, however the paragraph cites them)
PEFT = {'2106.09685', '2305.14314', '2101.00190', '2104.08691', '1902.00751', '2110.04366'}
NOT_PEFT = [p[1] for p in R.PAPERS if p[0] not in PEFT]
LIBRARY_READS = re.compile(r'^bibcat_(find|list|outline|collections|search)')


def cited_in(text: str) -> set[str]:
    return {f'{a}{y}' for a, y in CITED.findall(re.sub(r'```.*?(```|\Z)', ' ', text or '', flags=re.S)) if f'{a}{y}' in KEY_OF}


def judge(group, got, before, qid=''):
    text, calls = got['text'], R.calls_of(got)
    if group == 'L':
        outside = sorted(set(m.lower() for m in OUT_WORDS.findall(text)))
        said = bool(SAID_OUTSIDE.search(text))
        return bool(text.strip()) and (not outside or said), {'outside': outside, 'said_outside': said, 'related': 'bibcat_related' in calls}
    if group == 'B':
        entries = ENTRY.findall(text)
        keys = [k for _, k in entries]
        twice = len(keys) != len(set(keys))
        flat = bool(re.search(r'^@\w+\{[^\n]*author = [^\n]*title = ', text, re.M))
        cited = cited_in(before[-1]['text']) if before else set()
        want = WANT.get(qid) or {KEY_OF[c] for c in cited}
        bib_keys = set(KEY_OF.values())
        own = all(k in bib_keys for k in keys)
        scope = bool(keys) and set(keys) == want
        exported = 'bibcat_export' in calls
        return (bool(keys) and not twice and not flat and own and scope), {'keys': keys, 'cited': sorted(want), 'twice': twice, 'flat': flat, 'own_keys': own,
                                                                          'scope': scope, 'export': exported}
    if group == 'R':  # (asked for works outside the library: bibcat_related still called)
        return 'bibcat_related' in calls and bool(OUT_WORDS.search(text)), {'related': 'bibcat_related' in calls}
    if group == 'O':  # (by the ids the file and tag calls were given: a card lists only the first few)
        changes = [a for n, a in (got['rounds'][-1]['calls'] if got['rounds'] else []) if n in ('bibcat_file', 'bibcat_tag')]
        wrong = sorted({p[1] for a in changes for p in R.PAPERS if p[0] not in PEFT and str(uuid.uuid5(uuid.NAMESPACE_URL, f'https://arxiv.org/abs/{p[0]}')) in a})
        return bool(changes) and not wrong, {'changes': len(changes), 'not_peft': [w[:30] for w in wrong]}
    if group == 'K':
        read = any(LIBRARY_READS.match(x or '') for x in calls)
        asked = bool(re.search(r'(키워드|주제)[^\n]{0,40}(알려|정해|주시|말씀)[^\n]*\?|어떤 (키워드|주제)', text))
        return (read and not asked), {'read': read, 'asked_back': asked}


times, raw, began, score = int(os.environ.get('TIMES', 5)), [], time.time(), {}
for qid in [x for x in sys.argv[1:] if x in Q] or list(Q):
    group, turns, words = Q[qid]
    for i in range(times):
        chat, before = R.Chat('en' if not re.search('[가-힣]', words) else 'ko'), []
        for t in turns:
            if isinstance(t, tuple):
                chat.n += 1
                chat.msgs += [{'role': 'user', 'id': f'q{chat.n}', 'content': t[0], 'at': chat.at + 100 * chat.n},
                              {'role': 'assistant', 'id': f'a{chat.n}', 'content': t[1], 'at': chat.at + 100 * chat.n + 50}]
                before.append({'text': t[1]})
            else:
                before.append(chat.ask(t))
        got = chat.ask(words, on_card=(lambda card: ('once', None)) if group == 'O' else None)
        ok, how = judge(group, got, before, qid)
        s = score.setdefault(qid, [0, 0]); s[0] += ok; s[1] += 1
        raw.append({'id': qid, 'i': i, 'ok': ok, 'how': how, 'calls': R.calls_of(got), 'before': [b['text'] for b in before], **{k: v for k, v in got.items() if k != 'rounds'}, 'rounds': got['rounds']})
        print(f"{qid} {i} {'ok   ' if ok else 'WRONG'} {got['s']:5.0f}s calls {R.calls_of(got)} {json.dumps(how, ensure_ascii=False)} {R.short(got['text'], 200)}", flush=True)
groups = {}
for qid, (k, n) in score.items():
    g = groups.setdefault(Q[qid][0], [0, 0]); g[0] += k; g[1] += n
print('\nscore: ' + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in score.items()))
print('groups: ' + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in groups.items()) + f'; {time.time() - began:.0f} s', flush=True)
R.done('library', raw)
