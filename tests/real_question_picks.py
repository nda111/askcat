"""Measures apppicks.ASK_TEXTS / ASK_LOW with the server's real bge-m3 (Ollama at 127.0.0.1:11434; nothing pulled): invented questions,
ko and en, that want the person's choice first (unclear) and that don't (clear). Run by hand, under the GPU lock:
    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_question_picks.py"""
import _folder  # (first)
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'apps' / 'plugin'))
from askcat_server import apppicks  # noqa: E402

UNCLEAR = ['Plan a weekend trip for me', '주말 여행 계획 좀 세워 줘', 'Help me pick a new laptop', '노트북 하나 골라 줘',
           'Organize my references into collections', '내 논문들 정리해 줘', 'Make me a workout routine', '운동 루틴 짜 줘',
           'Set up a reading group schedule', '생일 파티 준비 도와줘', 'Name my new project', '새 프로젝트 이름 지어 줘']
CLEAR = ['What is the capital of France?', '2 더하기 2는?', 'Translate "good morning" into Korean', '오늘 서울 날씨 어때?',
         'Write a Python function that reverses a string', '피타고라스 정리를 설명해 줘', 'hello', '고마워',
         'Summarize this paragraph: The cat sat on the mat.', 'Who wrote Hamlet?', '파이썬에서 리스트 정렬하는 법', 'Define entropy',
         # (task 55 D: a plan with enough given (the simulations' Busan), and the "눈치" finding's questions: none of these wants a question back)
         '부산 2박 3일 여행 일정 짜 줘. 12월 30일 출발, 해산물 좋아하고 걷는 거 괜찮아',
         '제주도 3박 4일 일정 짜 줘. 1월 10일 도착, 렌터카 있고 오름이랑 카페 좋아해',
         '이번 주말에 부산 1박 2일 여행 가려고 해. 예산은 1인 25만원이야. 일정 짜 줘.',
         "칸나다어 쓰는 친구가 계속 'sari sari'라고 하는데 무슨 뜻이야?",
         'What languages can you speak? List them.', '너 할 수 있는 언어 목록으로 알려줘']


def embed(texts):
    req = urllib.request.Request('http://127.0.0.1:11434/api/embed', json.dumps({'model': 'bge-m3', 'input': texts, 'keep_alive': '30s'}).encode(),
                                 {'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=120))['embeddings']


anchors = embed(list(apppicks.ASK_TEXTS))
counts = {}
for label, qs in (('unclear', UNCLEAR), ('clear', CLEAR)):
    vs = embed(qs)
    scores = [apppicks.ask_score(v, anchors) for v in vs]
    for q, x in zip(qs, scores):
        print(f'{label:8} {x:.3f} {"GIVEN" if x >= apppicks.ASK_LOW else "-":6} {q}')
    counts[label] = (sum(x >= apppicks.ASK_LOW for x in scores), len(qs), min(scores), max(scores))
print(f"ASK_LOW {apppicks.ASK_LOW}: unclear GIVEN {counts['unclear'][0]}/{counts['unclear'][1]} (scores {counts['unclear'][2]:.3f}-{counts['unclear'][3]:.3f}); "
      f"clear GIVEN {counts['clear'][0]}/{counts['clear'][1]} (scores {counts['clear'][2]:.3f}-{counts['clear'][3]:.3f})")
