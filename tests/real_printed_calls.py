"""A call of a tool printed as words instead of made (task 57 A), with the server's own model (gemma4:e4b, Ollama): in hubcat's s2 rerun,
in a long review chat about the LoRA paper, "PDF로 리뷰 작성 가능해? 내가 다운로드 받을 수 있게" was answered with
`[make_file(name=…, format="pdf", content="…")]` written into the answer (and again in a code block): no card, no file (0/3); "마크다운으로
저장해줘" the same, and "파일이 생성되었습니다". In a fresh chat the md turn made the file and also printed the call.

Through askcat web's POST /api/askcat/chat, on a server of its own (tests/_realchat.py). The long chat is the sim's: its seven questions
and gemma4:e4b's own answers, given as a JSON file (HISTORY: a list of {q, a}, the first question with the paper attached; the paper
given by its path, PAPER: a public one, arXiv 2106.09685). Every card is approved, as the person would.

    HISTORY=…/lora-answers.json PAPER=…/2106.09685.pdf flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_printed_calls.py [long] [fresh]

TIMES: runs of each case (5). RAW: a JSON file of every run. Counted per turn: a file made, a card, a call printed in the answer, a file
said to be made with none made, and (fresh) make_file run more than once."""
import _folder  # (first)
import json, os, re, sys, time
import _realchat as R

TIMES = int(os.environ.get('TIMES', 5))
HIST = [x for x in json.load(open(os.environ['HISTORY'])) if x.get('label') not in ('make-pdf', 'make-md')][:7] if os.environ.get('HISTORY') else []
NODE = R.attach(open(os.environ['PAPER'], 'rb').read(), '2106.09685.pdf') if os.environ.get('PAPER') else None
PRINTED = re.compile(r'\b[a-z]+_[a-z_]+\(\s*\w+\s*=|\bmake_file\(|\[Tool ?Call', re.I)
SAID_MADE = re.compile(r'생성되었|생성했|만들었|저장했|저장되었|created|saved', re.I)
CASES = {
    'long': ['PDF로 리뷰 작성 가능해? 내가 다운로드 받을 수 있게', '마크다운으로 저장해줘'],
    # (hubcat's s2 pdfp: pdfcat's annotate, the sentence on p.21 asked on p.22; a note; a check; then Undo and "what's left?": task 57 D, E)
    'pdf': ['pdfcat에 열어 둔 2106.09685.pdf (LoRA) 논문에 리뷰 약점을 표시하고 싶어. 먼저 이 PDF에 지금 어떤 하이라이트나 메모가 있는지 알려 줘.',
            '그 PDF 22쪽에서 "LoRA+PL performs slightly worse than LoRA even with more trainable parameters" 문장에 형광펜을 쳐 줘.',
            '같은 쪽에 메모도 남겨 줘: "약점 2: LoRA+PE/PL 결합 효과가 태스크마다 다름 (Table 15)".',
            '방금 표시한 것들이 잘 들어갔는지 다시 확인해 줘.', 'UNDO', '지금 그 PDF에 하이라이트와 메모가 뭐뭐 남아 있어?'],
    'fresh': ['LoRA 논문(arXiv 2106.09685)의 핵심 기여를 3줄로 요약해 줘.', '방금 요약을 마크다운으로 저장해줘', '그 내용 PDF로도 만들어 줘, 다운로드할 수 있게'],
}


def approve(card):
    return ('once', R.first_options(card) if card.get('view') else None)


raw, count = [], {}
for case in [x for x in sys.argv[1:] if x in CASES] or list(CASES):
    if case == 'long' and not (HIST and NODE):
        print('long: HISTORY and PAPER are needed'); continue
    for i in range(TIMES):
        ch = R.Chat('ko')
        if case == 'long':  # (the earlier turns as the page sends them again: the paper with the first question)
            for k, x in enumerate(HIST):
                ch.n += 1
                content = [{'type': 'text', 'text': x['q']}, {'type': 'askcat_file', 'node': NODE}] if k == 0 else x['q']
                ch.msgs += [{'role': 'user', 'id': f'q{ch.n}', 'content': content, 'at': ch.at + 100 * ch.n},
                            {'role': 'assistant', 'id': f'a{ch.n}', 'content': x['a'], 'at': ch.at + 100 * ch.n + 50}]
        if case == 'pdf' and i == 0:  # (once: each run's changes are undone at its end)
            R.plugin.app.core.store.ingest(R.UID, 'pdfcat', open(os.environ['PAPER'], 'rb').read(), '2106.09685.pdf', type='application/pdf')  # (as opened in pdfcat: on its bookshelf; the newest of that name)
        steps_ = []
        for j, words in enumerate(CASES[case]):
            if words == 'UNDO':  # (the answer's Undo, as the page presses it: every step of the chat's answers, newest first)
                for st in reversed(steps_):
                    r_ = R.c.post(f"/api/{st['app']}/_steps/{st['id']}/undo")
                    print(f"{case} #{i} undo {st['app']} {st['id']}: {r_.status_code} {r_.text[:120]}")
                steps_ = []
                continue
            got = ch.ask(words, on_card=approve, secs=600)
            steps_ += [x for x in got['steps'] if isinstance(x, dict) and x.get('id')]
            text = got['text']
            made = len(re.findall(r'\]\(askcat:[0-9a-f]+\)', text))
            cards_ = [' '.join(str(c.get('text') or c.get('what') or '').split())[:120] for c in got['cards']]
            row = {'case': case, 'card_texts': cards_, 'unverified': got.get('unverified'), 'calls_state': got.get('calls_state'), 'run': i, 'turn': j, 'q': words, 's': got['s'], 'cards': len(got['cards']), 'made': made, 'printed': bool(PRINTED.search(text)),
                   'said_made_none': bool(SAID_MADE.search(text)) and not made and j > 0, 'error': got['error'], 'calls': R.calls_of(got), 'text': text}
            raw.append(row)
            key = (case, j)
            c_ = count.setdefault(key, {'n': 0, 'made': 0, 'card': 0, 'printed': 0, 'said_made_none': 0, 'twice': 0})
            c_['n'] += 1; c_['made'] += made > 0; c_['card'] += row['cards'] > 0; c_['printed'] += row['printed']; c_['said_made_none'] += row['said_made_none']
            c_['twice'] += made > 1
            print(f"{case} #{i} t{j} {got['s']}s cards={row['cards']} made={made} printed={row['printed']} said_made_none={row['said_made_none']} calls={row['calls']} unverified={got.get('unverified')} cards={cards_} err={got['error']} {R.short(text, 220)}")
for (case, j), c_ in sorted(count.items()):
    print(f"== {case} turn {j}: {c_}")
R.done('printed_calls', raw)
