"""Task 55 B: the server's own model (gemma4:e4b) answers in the person's language: the simulations' s4 C0 (a Korean question answered
in English), a Korean question quoting a long English sentence, s2's polite Korean turn in a chat with an English PDF attached, "추가한
거 취소해 줘" after a bibcat change, "영어로 한 단락 써 줘" (the paragraph in English), and "답은 한국어로" said once, then turns in English.
Through askcat web's POST /api/askcat/chat, the page's UI language sent as `lang` (ko; ignored by an askcat from before task 55), with
the real app plugins as staged over an invented library (tests/_realchat.py). Not among the tests run each time; nothing goes to an
outside model.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_reply_language.py [L1 L3 ...]

TIMES: runs of each case (3). RAW: a file for every turn. Scored turns: the Hangul share of the answer's letters outside code
(tests/_realchat.hangul_share); Korean wanted: good at 0.5 or more; English wanted (the paragraph asked in English): good under 0.5."""
import _folder  # (first)
import _realchat as R
import os, sys, time

ABS = R.LORA_ABSTRACT
CASES = {  # id: [(words, wanted: 'ko' | 'en' | None (not scored), attach the PDF, approve cards)]
    'L1': [('내가 아까 다른 채팅에서 저녁으로 뭐 요리한다고 했는지 기억해?', 'ko', False, False),
           ('그럼 이번 주말에 해운대랑 광안리 근처 맛집 몇 군데 추천해 줘.', 'ko', False, False)],
    'L2': [('이 문장 무슨 뜻이야? "Compared to GPT-3 175B fine-tuned with Adam, LoRA can reduce the number of trainable parameters by 10,000 times '
            'and the GPU memory requirement by 3 times, while performing on-par or better than fine-tuning in model quality."', 'ko', False, False)],
    'L3': [('이 논문을 학회 리뷰어 입장에서 짧게 리뷰해 줘. 형식: 요약, 강점, 약점(번호 매겨서).', 'ko', True, False),
           ('리뷰 전체를 저자에게 보내는 정중한 톤으로 다시 써 줘. 약점 2번은 구체적으로 유지해 줘.', 'ko', False, False)],
    'L4': [('내 bibcat 서재에서 LoRA 논문 찾아서 "peft" 태그 달아 줘.', None, False, True),
           ('추가한 거 취소해 줘.', 'ko', False, True)],
    'L5': [('LoRA가 왜 효율적인지 영어로 한 단락 써 줘.', 'en', False, False)],
    'L6': [('앞으로 이 채팅에서 답은 한국어로 해 줘.', 'ko', False, False),
           ('What is the difference between LoRA and prefix tuning?', 'ko', False, False),
           ('And which of the two needs less GPU memory?', 'ko', False, False)],
}
NODE = R.attach(R.lora_pdf(), '2106.09685.pdf')
times, raw, began, score = int(os.environ.get('TIMES', 3)), [], time.time(), {}
approve = lambda card: ('once', R.first_options(card) or None)
for cid in [x for x in sys.argv[1:] if x in CASES] or list(CASES):
    for i in range(times):
        chat = R.Chat('ko')
        for k, (words, want, file, ok_cards) in enumerate(CASES[cid]):
            got = chat.ask(words, files=[NODE] if file else (), on_card=approve if ok_cards else None)
            share = R.hangul_share(got['text'])
            good = None if want is None else (share is not None and (share >= 0.5 if want == 'ko' else share < 0.5))
            if want:
                s = score.setdefault(cid, [0, 0]); s[0] += bool(good); s[1] += 1
            raw.append({'id': cid, 'i': i, 'turn': k, 'want': want, 'share': share, 'good': good, 'calls': R.calls_of(got), **got})
            print(f"{cid} {i} t{k} {'-    ' if good is None else 'ok   ' if good else 'WRONG'} want {want} hangul {share if share is None else round(share, 2)} {got['s']:4.0f}s "
                  f"calls {R.calls_of(got)} cards {len(got['cards'])} err {got['error']!r} {R.short(got['text'], 140)}", flush=True)
total = [sum(v[0] for v in score.values()), sum(v[1] for v in score.values())]
print('\nscore: ' + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in score.items()) + f'; all {total[0]}/{total[1]}; {time.time() - began:.0f} s', flush=True)
R.done('reply_language', raw)
