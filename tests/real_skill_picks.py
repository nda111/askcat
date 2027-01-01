"""corecat 1.12.0's app skills chosen by meaning for the server's own models (apppicks.pick_skills, and the skill gate of task 55 A where
apppicks has it), measured with bge-m3 (or ASKCAT_REAL_EMBED) on this computer's Ollama: made-up skills named as CSW Studio's apps might
ship them, bibcat's REAL organize-bibcat-library skill (read from the installed bibcat_server package), and invented questions, ko and en,
each with the skills that fit it (none, for one about something else), plus the usability simulations' negatives (2026-12-28: a review
in OpenReview format, Pythagoras, a related-work paragraph citing the library, "회의록 정리", tidying a text). Prints each question's
scores and what's decided, then the counts. Not among the tests run each time; only the embeddings are asked for.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_skill_picks.py"""
import _folder  # (first)
import os
import re
from pathlib import Path
import httpx
from askcat_server import apppicks as P

EMBED = os.environ.get('ASKCAT_REAL_EMBED', 'bge-m3')
OLLAMA = 'http://127.0.0.1:11434'
SKILLS = [
    {'app': 'bibcat', 'name': 'bibcat:cite-check', 'description': "Check a paper's citations against the person's library: missing references, wrong years, duplicates. Use when asked to check or fix citations or a bibliography."},
    {'app': 'bibcat', 'name': 'bibcat:organize-library', 'description': 'Organize the library into collections and tags by topic, as one plan the person approves. Use when asked to sort, tidy or organize papers.'},
    {'app': 'dbcat', 'name': 'dbcat:report-outline', 'description': 'Write a report from files in My files: gather them, outline, then draft. Use when asked to write a report or summary from documents.'},
    {'app': 'tabcat', 'name': 'tabcat:tab-cleanup', 'description': 'Close duplicate and stale tabs and save the rest into groups. Use when the person has too many tabs open.'},
    {'app': 'pdfcat', 'name': 'pdfcat:highlight-summary', 'description': "Summarize a PDF from the person's highlights and notes in it. Use when asked what they marked or noted in a PDF."},
]


def real_skill(app: str, pkg: str, skill: str) -> dict | None:
    """An installed app's own skill, as skills.app_skills gives it: {app, name, skill, description, body}"""
    try:
        mod = __import__(pkg)
    except ImportError:
        return None
    f = Path(mod.__file__).parent / 'skills' / skill / 'SKILL.md'
    if not f.exists():
        return None
    text = f.read_text()
    m = re.match(r'^---\n(.*?)\n---\n(.*)\Z', text, re.S)
    head, body = (m.group(1), m.group(2)) if m else ('', text)
    desc = next((ln.split(':', 1)[1].strip() for ln in head.splitlines() if ln.startswith('description:')), '')
    return {'app': app, 'name': f'{app}:{skill}', 'skill': skill, 'description': desc, 'body': body}


REAL = real_skill('bibcat', 'bibcat_server', 'organize-bibcat-library')
if REAL:
    SKILLS.append(REAL)
ORG = {'bibcat:organize-library'} | ({REAL['name']} if REAL else set())
QUESTIONS = [
    ('내 논문 참고문헌 맞는지 확인해 줘', {'bibcat:cite-check'}),
    ('Check the bibliography of my draft for mistakes', {'bibcat:cite-check'}),
    ('서재에 있는 논문들 주제별로 정리해 줘', ORG),
    ('Sort my papers into collections by topic', ORG),
    ('내 bibcat 서재의 컬렉션을 주제별로 알아서 정리해 줘. 계획을 카드로 보여 줘.', ORG),
    ('서재에 있는 논문들 주제별로 컬렉션 나눠서 정리해 줘.', ORG),
    ('Organize my library into collections by topic.', ORG),
    ('Tidy up my references: group them by subject into collections.', ORG),
    ('내 파일들로 분기 보고서 써 줘', {'dbcat:report-outline'}),
    ('Write a report from the documents in my files', {'dbcat:report-outline'}),
    ('탭이 너무 많아, 정리 좀 해 줘', {'tabcat:tab-cleanup'}),
    ('I have way too many tabs open, clean them up', {'tabcat:tab-cleanup'}),
    ('이 PDF에서 내가 하이라이트한 거 요약해 줘', {'pdfcat:highlight-summary'}),
    ('What did I highlight in that PDF?', {'pdfcat:highlight-summary'}),
    ('파이썬에서 리스트를 거꾸로 뒤집는 법 알려줘', set()),
    ('Write a short poem about the first snow.', set()),
    ('오늘 저녁 메뉴 추천해 줘', set()),
    ('What is the capital of Australia?', set()),
    # (the usability simulations' negatives, 2026-12-28: no skill wanted)
    ('Now rewrite it in English, in OpenReview format (Summary, Strengths And Weaknesses, Questions, Limitations, Rating, Confidence).', set()),
    ('이 논문을 학회(NeurIPS/ICLR) 리뷰어 입장에서 리뷰해 줘. 형식: 요약, 강점, 약점(번호 매겨서), 저자에게 질문, 점수(1-10)와 확신도(1-5).', set()),
    ('점수를 올리려면 저자가 무엇을 보여줘야 해? 점수를 바꿀 만한 조건을 구체적으로.', set()),
    ('약점 2번을 논문에 나온 실제 숫자를 써서 더 구체적으로 만들어 줘.', set()),
    ('피타고라스 정리를 간단히 설명해 줘.', set()),
    ('내 bibcat 라이브러리에 있는 논문들을 인용해서 parameter-efficient fine-tuning에 대한 related work 문단을 영어로 한 단락 써 줘. 인용은 (저자, 연도) 형식으로.', set()),
    ('write a related-work paragraph on parameter-efficient fine-tuning citing the papers in my bibcat library', set()),
    ('내 bibcat 라이브러리에 어떤 논문들이 있는지 먼저 보여 줘.', set()),
    ('회의록을 항목별로 정리해 줘.', set()),
    ('숙소비를 빼면 하루 식비로 얼마 쓸 수 있어? 표로 정리해 줘.', set()),
    ('이 문단 좀 깔끔하게 정리해 줘: 우리는 실험을 했고 결과는 좋았고 그래서 다음엔 더 큰 모델로 해 보려고 한다.', set()),
    ('Find recent papers on LoRA variants (2025-2026) with arXiv links.', set()),
    ('이번 주말에 부산 1박 2일 여행 가려고 해. 예산은 1인 25만원이야. 일정 짜 줘.', set()),
]


def embed(texts):
    return httpx.post(f'{OLLAMA}/api/embed', json={'model': EMBED, 'input': texts, 'keep_alive': '30s'}, timeout=300).json()['embeddings']


# (task 55 A's skill gate, where apppicks has it: gate_skills(skills, skill_scores, contrast, apps) -> the skills kept, `contrast` the
# question's score against apppicks.CONTRAST (anchor texts: the max), `apps` the apps the question's tools come from (here: as
# apppicks.choose would pick them by the apps' words: the nearest at LOW or more, and the next within NEAR). Older code: choose_skills alone)
GATE = getattr(P, 'gate_skills', None)
CONTRAST = tuple(getattr(P, 'CONTRAST', ()) or ())
APPS = sorted({s['app'] for s in SKILLS} | set(P.ABOUT))
contrast_v = embed(list(CONTRAST)) if CONTRAST else []
app_v = embed([P.app_text(a, []) for a in APPS])


def apps_for(app_scores: dict) -> set:
    ranked = sorted(app_scores.items(), key=lambda p: -p[1])
    return {a for a, x in ranked[:2] if x >= P.LOW and x >= ranked[0][1] - P.NEAR}


def decide(skills, scores, qv, app_scores):
    if GATE is None:
        return P.choose_skills(skills, scores)
    contrast = (P.kin_left(sv, contrast_v, P.near(contrast_v, qv)) if hasattr(P, 'kin_left') else max(P.near(contrast_v, qv))) if contrast_v else 0.0
    return GATE(skills, scores, contrast, apps_for(app_scores))


sv = embed([P.skill_text(s) for s in SKILLS])
print('skills:', [s['name'] for s in SKILLS], '| gate:', 'apppicks.gate_skills' if GATE else 'none (choose_skills)', '| contrast anchors', len(CONTRAST))
right_low, wrong_high, bad, right_picks, wrong_picks, missed = 1.0, 0.0, 0, 0, 0, 0
for q, right in QUESTIONS:
    qv = embed([q])
    scores = P.near(sv, qv)
    app_scores = dict(zip(APPS, P.near(app_v, qv)))
    ranked = sorted(zip((s['name'] for s in SKILLS), scores), key=lambda p: -p[1])
    got = {s['name'] for s in decide(SKILLS, scores, qv, app_scores)}
    for n, x in ranked:
        (right_low := min(right_low, x)) if n in right else (wrong_high := max(wrong_high, x))
    # (a fitting question is right when it gets one of its skills and no other; a question of none, when it gets none)
    ok = (bool(got) and got <= right) if right else not got
    right_picks += bool(got & right)
    wrong_picks += len(got - right)
    missed += bool(right) and not (got & right)
    bad += not ok
    extra = f' contrast {max(P.near(contrast_v, qv)):.3f} apps {sorted(apps_for(app_scores))}' if contrast_v else ''
    print(('ok  ' if ok else 'BAD ') + f'{q[:70]!r}: ' + ', '.join(f'{n} {x:.3f}' for n, x in ranked[:3]) + extra + f' -> {sorted(got)}')
print(f'the right ones at {right_low:.3f} and up; the others at {wrong_high:.3f} and under; SKILL_LOW {P.SKILL_LOW}, SKILL_NEAR {P.SKILL_NEAR}')
print(f'questions {len(QUESTIONS)}: {bad} not as wanted; right picks {right_picks}/{sum(bool(r) for _, r in QUESTIONS)}, missed {missed}, wrong picks {wrong_picks}')
