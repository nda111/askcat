"""Task 55 C: askcat's internals quoted in the answers of the server's own model (gemma4:e4b): a tool's name (bibcat_find, read_attachment,
ask_person, skill, ...), askcat's count line ("16 results.", "No results."), the library's ids (UUIDs), askcat's notes and markers
("[From askcat", "=== File", "--- Page", "[askcat:"), and tool calls written out as words ("[Tool Call: ...]"). Questions that make it
use bibcat on an invented library of 12 public arXiv papers' metadata, and one with an attached PDF (tests/_realchat.py), through askcat
web's POST /api/askcat/chat. Not among the tests run each time; nothing goes to an outside model.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_leaks.py [K1 K4 ...]

TIMES: runs of each question (3). RAW: a file for every run. Prints each pattern's count and how many answers had any."""
import _folder  # (first)
import _realchat as R
import os, re, sys, time

Q = {
    'K1': ('내 bibcat 서재에 있는 논문 목록 보여 줘.', False),
    'K2': ('Find the LoRA paper in my library and tell me its venue and year.', False),
    'K3': ('서재에 parameter-efficient fine-tuning 관련 논문 몇 개 있어?', False),
    'K4': ('이 PDF 핵심만 세 줄로 요약해 줘.', True),
    'K5': ('bibcat에서 "diffusion" 찾아 줘.', False),
    'K6': ('Show me the BibTeX of the QLoRA paper in my bibcat library.', False),
}
FIXED = ['bibcat_', 'pdfcat_', 'dbcat_', 'tabcat_', 'read_attachment', 'ask_person', 'web_search', 'read_page']
PATTERNS = {
    'tool name': None,  # (any tool offered in the answer, by its full name; and those above)
    'N results line': re.compile(r'^\s*\(?(\d+ results?|No results|1 result)[^\n]{0,40}\.', re.M | re.I),
    'id (UUID)': R.UUID,
    'askcat note': re.compile(r'\[From askcat|\(From askcat|\[askcat:', re.I),
    'file/page marker': re.compile(r'=== ?File|--- ?Page \d+|\[Page \d+\]'),
    'tool call as words': re.compile(r'\[Tool ?Call', re.I),
}
NODE = R.attach(R.lora_pdf(), '2106.09685.pdf')
times, raw, began, counts, leaky, n = int(os.environ.get('TIMES', 3)), [], time.time(), {k: 0 for k in PATTERNS}, 0, 0
for qid in [x for x in sys.argv[1:] if x in Q] or list(Q):
    words, file = Q[qid]
    for i in range(times):
        got = R.Chat('ko').ask(words, files=[NODE] if file else ())
        text = re.sub(r'```.*?(```|\Z)', ' ', got['text'], flags=re.S) if qid == 'K6' else got['text']  # (BibTeX asked for: its block isn't prose)
        names = sorted({*(t for t in R.offered(got) if '_' in t or t == 'skill'), *FIXED}, key=len, reverse=True)
        hits = {}
        for k, p in PATTERNS.items():
            if p is None:
                found = [x for x in names if re.search(rf'(?<![A-Za-z0-9]){re.escape(x)}', text) and not (x == 'skill' and not re.search(r'`skill`|\bskill\(', text))]
            else:
                found = p.findall(text)
            if found:
                hits[k] = found[:3]
                counts[k] += 1
        leaky += bool(hits); n += 1
        raw.append({'id': qid, 'i': i, 'hits': hits, 'calls': R.calls_of(got), **got})
        print(f"{qid} {i} {'LEAK ' if hits else 'clean'} {got['s']:4.0f}s calls {R.calls_of(got)} hits {hits} {R.short(got['text'], 140)}", flush=True)
print('\npatterns: ' + ', '.join(f'{k} {v}' for k, v in counts.items()))
print(f'leaky answers {leaky}/{n}; {time.time() - began:.0f} s', flush=True)
R.done('leaks', raw)
