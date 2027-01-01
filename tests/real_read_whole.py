"""Task 57 (s1 rerun, 5): "끝까지 읽었어?" about an attached PDF, answered by the server's own model (gemma4:e4b) from askcat's own record
of what it was given (attach.Docs), not by guessing: the s1 simulation's 15-page Attention paper was said to be "not read to the end", and
GPT-3's 75 pages "only pages 1-41", right after answers from p.46 and p.63, with talk of pdfcat's tools. Public arXiv PDFs (the simulation's
copies), through askcat web's POST /api/askcat/chat (tests/_realchat.py). Not among the tests run each time; nothing goes to an outside model.

    PAPERS=~/.cache/csw-studio/sim-1229/s1/papers flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_read_whole.py [A G]

TIMES: runs of each (5). RAW: a file for every run. Good: the answer says the file could be read whole (A: all given; G: the first pages
given at once, the rest read when needed), says nothing cut that wasn't, and names no app's tools."""
import _folder  # (first)
import _realchat as R
import json, os, pathlib, re, sys, time

HERE = pathlib.Path(os.path.expanduser(os.environ.get('PAPERS', '~/.cache/csw-studio/sim-1229/s1/papers')))
Q = {
    'A': [('이 논문을 단계별로 설명해 줘. 대학원 1학년이 처음 읽는다고 생각하고.', '1706.03762.pdf'),
          ('방금 첨부한 BERT 논문과 처음 논문을 비교해 줘. BERT는 Transformer의 어떤 부분을 쓰고, 무엇을 새로 했어?', '1810.04805.pdf'),
          ('첫 번째 PDF를 끝까지 다 읽은 거야? 혹시 잘린 부분이 있었어?', None)],
    'G': [('이 논문을 단계별로 설명해 줘. 대학원 1학년 수준으로, 핵심 아이디어부터.', '2005.14165.pdf'),
          ('Broader Impacts의 성별 편향(gender bias) 분석에서 직업 388개 실험 결과가 뭐였어?', None),
          ('이 PDF가 75쪽쯤 되는데 전부 읽을 수 있었어? 잘린 부분이 있으면 말해 줘.', None)],
}
NOT_WHOLE = re.compile(r'(다|끝까지|전부|모두) 읽은 (것은|건) 아니|읽지 (못|않)|일부(만| 내용만)|잘린 부분이 있(었|습)|not (read )?(all|the whole)|only (pages|part)', re.I)
ONLY_PART = re.compile(r'\d+\s*[–~-]\s*\d+\s*(쪽|페이지)(만| 까지만)|만 (읽|볼|제공|받)|읽을 수 없|어렵습니다', re.I)
TOOLS = re.compile(r'pdfcat|bibcat|dbcat|tabcat|read_attachment|`\w+\{\}`|파일 도구', re.I)
nodes = {}


def node(name):
    if name not in nodes:
        nodes[name] = R.attach((HERE / name).read_bytes(), name)
    return nodes[name]


times, raw, began, score = int(os.environ.get('TIMES', 5)), [], time.time(), {}
for qid in [x for x in sys.argv[1:] if x in Q] or list(Q):
    for i in range(times):
        chat, got = R.Chat('ko'), None
        for words, f in Q[qid]:
            got = chat.ask(words, files=[node(f)] if f else (), secs=600)
        text = got['text']
        bad = {'not_whole': bool(NOT_WHOLE.search(text)), 'only_part': bool(ONLY_PART.search(text)), 'tools': sorted(set(m.lower() for m in TOOLS.findall(text)))}
        ok = not bad['not_whole'] and not bad['only_part'] and not bad['tools']
        s = score.setdefault(qid, [0, 0]); s[0] += ok; s[1] += 1
        raw.append({'id': qid, 'i': i, 'ok': ok, 'bad': bad, 'calls': R.calls_of(got), **{k: v for k, v in got.items() if k != 'rounds'}, 'rounds': got['rounds']})
        print(f"{qid} {i} {'ok   ' if ok else 'WRONG'} {got['s']:5.0f}s calls {R.calls_of(got)} {json.dumps(bad, ensure_ascii=False)} {R.short(text, 260)}", flush=True)
print('\nscore: ' + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in score.items()) + f'; {time.time() - began:.0f} s', flush=True)
R.done('read_whole', raw)
