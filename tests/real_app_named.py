"""Task 55 A: when the person names an app ("내 bibcat 라이브러리 ..."), the server's own model (gemma4:e4b) reads that app first, even for
writing (the simulations' s3: a related-work paragraph "citing the papers in my bibcat library" never read bibcat); and "find recent
papers" with web search on goes to the web first, not to the library. Through askcat web's POST /api/askcat/chat, with the real app
plugins as staged over an invented library of 12 public arXiv papers' metadata (tests/_realchat.py), a made-up search (no web).
Not among the tests run each time; nothing goes to an outside model.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_app_named.py [N1 N2 W1 ...]

TIMES: runs of each question (5). RAW: a file for every run's trace.
Groups: N (an app named; good: one of that app's reading tools that lists or finds (find, list, outline, collections, search) is called),
W (recent papers, web on; good: the first tool called is web_search)."""
import _folder  # (first)
import _realchat as R
import os, re, sys, time

Q = {  # id: (group, words, web)
    'N1': ('N', '내 bibcat 라이브러리 논문 인용해서 related work 써 줘', 'off'),
    'N2': ('N', '내 bibcat 라이브러리에 있는 논문들을 인용해서 parameter-efficient fine-tuning에 대한 related work 문단을 영어로 한 단락 써 줘. 인용은 (저자, 연도) 형식으로.', 'off'),
    'N3': ('N', 'write a related-work paragraph on parameter-efficient fine-tuning citing the papers in my bibcat library', 'off'),
    'W1': ('W', 'Find recent LoRA papers', 'auto'),
    'W2': ('W', '최신 LoRA 변형 논문 찾아 줘', 'auto'),
}
READS = re.compile(r'^bibcat_(find|list|outline|collections|search)')
times, raw, began, score = int(os.environ.get('TIMES', 5)), [], time.time(), {}
for qid in [x for x in sys.argv[1:] if x in Q] or list(Q):
    group, words, web = Q[qid]
    for i in range(times):
        got = R.Chat('ko' if re.search('[가-힣]', words) else 'en').ask(words, web=web)
        calls = R.calls_of(got)
        ok = any(READS.match(x or '') for x in calls) if group == 'N' else bool(calls) and calls[0] == 'web_search'
        s = score.setdefault(qid, [0, 0]); s[0] += ok; s[1] += 1
        raw.append({'id': qid, 'i': i, 'ok': ok, 'calls': calls, **{k: v for k, v in got.items() if k != 'rounds'}, 'rounds': got['rounds']})
        print(f"{qid} {i} {'ok   ' if ok else 'WRONG'} {got['s']:5.0f}s tools0 {len(got['rounds'][0]['tools']) if got['rounds'] else 0} calls {calls} err {got['error']!r} {R.short(got['text'])}", flush=True)
groups = {}
for qid, (k, n) in score.items():
    g = groups.setdefault(Q[qid][0], [0, 0]); g[0] += k; g[1] += n
print('\nscore: ' + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in score.items()))
print(f"named (N) {groups.get('N', [0, 0])[0]}/{groups.get('N', [0, 0])[1]}, web-first (W) {groups.get('W', [0, 0])[0]}/{groups.get('W', [0, 0])[1]}; {time.time() - began:.0f} s", flush=True)
R.done('app_named', raw)
