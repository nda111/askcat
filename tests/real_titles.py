"""Chat names and milestones (light.py) with the server's own models, on made-up chats like those of the usability simulations (task 55):
s4's (a chat that turns from being tired to kimchi stew; one about food by season), s7's (a study chat about a paper, a lab meeting, a study
plan), s1's (a paper attached: its title given), and a turn answered with a card only. Not among the tests run each time; nothing goes
to an outside model; Ollama is asked directly (thinking off, as light._ask asks), with the questions light.py makes.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_titles.py

Before task 55 (light.py without _grounded): the small model names each question, the bigger only for a first name it found none for.
After: the model that answered (gemma4:e4b here) first, then the small one, each title grounded in the question, the files' titles and
the answer; the chat named again after its third question. Also each model alone (SMALL=qwen3.5:0.8b, BIG=gemma4:e4b), after.
Scored by a regex (BAD: a particle left alone; words not in the chat) and printed for scoring by hand. RAW: a file of every title."""
import _folder  # (first)
import sys; sys.stdout.reconfigure(line_buffering=True)
import json, os, re
import httpx
from askcat_server import light

URL = os.environ.get('ASKCAT_OLLAMA_URL', 'http://127.0.0.1:11434')
SMALL, BIG = os.environ.get('SMALL', 'qwen3.5:0.8b'), os.environ.get('BIG', 'gemma4:e4b')
AFTER = hasattr(light, '_grounded')

# (made-up chats: (question, the files' titles, the answer); an answer '' is one of cards only)
CHATS = {
    's4-tired-to-stew': [
        ('오늘 너무 피곤하다. 기운 나는 방법 있어?', [], '잠깐 산책하거나 물을 충분히 마시고, 10~20분 낮잠을 자 보세요. 단백질이 든 간식도 도움이 됩니다.'),
        ('저녁에 김치찌개 끓여 먹을까 하는데 어때?', [], '좋은 선택이에요. 김치찌개는 따뜻하고 든든해서 피곤한 날 저녁으로 잘 맞습니다.'),
        ('김치찌개 맛있게 끓이는 비결 알려 줘', [], '잘 익은 김치를 돼지고기와 먼저 볶고, 김칫국물과 멸치 육수를 넣어 끓인 뒤 두부와 파를 넣으세요.'),
        ('묵은지가 없으면 뭘 넣어야 해?', [], '신맛이 덜한 김치라면 식초를 약간 넣거나 설탕 대신 양파를 더 넣어 맛을 맞추세요.')],
    's4-seasons': [
        ('계절마다 먹으면 좋은 음식 알려 줘', [], '봄에는 냉이와 달래, 여름에는 수박과 오이, 가을에는 고구마와 전어, 겨울에는 굴과 귤이 제철입니다.'),
        ('그중에 겨울 음식으로 할 수 있는 요리는?', [], '굴국밥, 굴전, 귤청 같은 요리를 해 볼 수 있어요.'),
        ('굴국밥 레시피 자세히', [], '굴을 소금물에 씻고, 멸치 육수에 무와 두부를 넣어 끓인 뒤 굴과 부추를 넣고 한소끔 더 끓이세요.')],
    's7-study': [
        ('이 논문 핵심만 요약해 줘', ['Deep Residual Learning for Image Recognition'], '이 논문은 잔차 학습(residual learning)으로 아주 깊은 신경망도 학습이 잘 되게 합니다. 지름길 연결(shortcut connection)이 핵심입니다.'),
        ('bottleneck block은 왜 쓰는 거야?', [], 'bottleneck block은 1x1, 3x3, 1x1 합성곱으로 계산량을 줄여서 더 깊은 ResNet(50층 이상)을 만들 수 있게 합니다.'),
        ('degradation problem이 뭐야?', [], '층을 더 쌓았는데 학습 오류가 오히려 커지는 현상입니다. 과적합이 아니라 최적화가 어려워서 생깁니다.'),
        ('지도교수님 랩미팅 때 발표할 내용 정리해 줘. 다음 주 화요일이야.', [], '1) 문제: degradation 2) 방법: residual block과 shortcut 3) 결과: ImageNet top-5 오류 3.57% 4) 질문거리 순서로 발표하세요.'),
        ('뽀모도로 기법을 공부에 적용하면 효과 있어?', [], '25분 집중하고 5분 쉬는 뽀모도로 기법은 집중을 유지하는 데 도움이 됩니다. 네 번마다 길게 쉬세요.'),
        ('이번 주 딥러닝 공부 계획 짜 줘', [], '월: CNN 복습, 화: ResNet 논문, 수: 구현, 목: 실험, 금: 정리와 랩미팅 준비로 계획을 세웠어요.')],
    's1-gpt3': [
        ('이 논문 단계별로 설명해 줘', ['Language Models are Few-Shot Learners'], 'GPT-3는 1750억 개의 매개변수를 가진 언어 모델로, 미세 조정 없이 예시 몇 개만 보고 과제를 푸는 few-shot 학습을 보입니다.'),
        ('Table H.1에서 13B 모델의 TriviaQA few-shot 정확도는?', [], 'Table H.1(63쪽)에 따르면 13B 모델의 TriviaQA few-shot 정확도는 57.5입니다.')],
    'card-only': [
        ('내 bibcat 서재에서 읽을 것 컬렉션 정리해 줘', [], ''),
        ('정리한 결과 보여 줘', [], '읽을 것 컬렉션을 주제별로 나눴습니다: 확산 모델 4편, 음성 인식 3편.')],
    'en-garden': [
        ('How do I keep basil alive indoors?', [], 'Give it six hours of light, water when the top inch of soil is dry, and pinch off the flowers.'),
        ('Why are the leaves turning yellow?', [], 'Yellow leaves usually mean too much water or poor drainage; let the pot dry out and check the holes.'),
        ('By the way, what is a good beginner telescope?', [], 'A 130 mm Dobsonian is a good first telescope: simple to use and bright enough for planets.')],
}
BAD_PART = light.PARTICLES if AFTER else re.compile(r'(^|\s)(은|는|이|가|을|를|의|에|와|과|도|로|으로|에서)(\s|$)|[가-힣](을|를|은|는|에서|으로)$')


def ask(model: str, messages: list[dict]) -> str | None:
    try:
        r = httpx.post(f'{URL}/api/chat', json={'model': model, 'messages': messages, 'stream': False, 'think': False, 'options': {'temperature': 0.2, 'num_predict': 40}}, timeout=180)
        r.raise_for_status()
        return (r.json().get('message') or {}).get('content') or ''
    except (httpx.HTTPError, ValueError) as e:
        print(f'  ({model}: {type(e).__name__})')
        return None


def unground(title: str, source: str) -> list[str]:
    """The words of a title not in what it's of (as a reader would check: by how they begin), the words any title has aside"""
    low, flat = source.lower(), re.sub(r'\s+', '', source.lower())
    out = []
    for w in re.findall(r'[가-힣]+|[A-Za-z][A-Za-z-]*|\d+', title):
        if re.match('[가-힣]', w):
            w2 = re.sub(r'(은|는|이|가|을|를|의|에|에서|으로|로|와|과|도|만|하기|하는|한|된|적|들)$', '', w) if len(w) > 2 else w
            if w2 and not (AFTER and light.GENERIC_KO.fullmatch(w2)) and w2[:2] not in flat:
                out.append(w)
        elif w[0].isdigit():
            if w not in source:
                out.append(w)
        elif len(w) > 3 and w.lower()[:4] not in low and not (AFTER and w.lower() in light.GENERIC_EN):
            out.append(w)
    return out


def run(namers: list[str], label: str):
    got = []
    for chat, turns in CHATS.items():
        named = None
        for i, (q, titles, answer) in enumerate(turns):
            source = '\n'.join([q, *titles, answer])
            if AFTER:
                title = kept = None  # (as light.after_answer's name_of: grounded, either's; else the bigger one's as it is)
                for m in namers:
                    plain = light._name(ask(m, light._name_ask(q, titles)), q)
                    if plain and light._grounded(plain, source):
                        title = plain
                        break
                    kept = kept or (plain if m == BIG else None)
                title = title or kept
            elif not answer:  # (as before: an answer of cards only had no small jobs at all)
                title = None
            else:  # (as before: the small model, then the bigger for a first name it found none for)
                title = light._name(ask(SMALL, light._name_ask(q)), q)
                if i == 0 and not title:
                    title = light._name(ask(BIG, light._name_ask(q)), q)
            if i == 0:
                named = title
            got.append({'chat': chat, 'turn': i + 1, 'q': q, 'title': title, 'kind': 'name' if i == 0 else 'milestone'})
            if AFTER and i == light.RENAME_AFTER - 1:
                qs = [t[0] for t in turns[:i + 1]]
                gists = [light._gist(t[2]) for t in turns[:i + 1] if t[2]]
                src = '\n'.join([*qs, *(x for t in turns[:i + 1] for x in t[1]), *(t[2] for t in turns[:i + 1])])
                again = kept = None
                for m in dict.fromkeys([namers[0], SMALL]):
                    plain = light._name(ask(m, light._rename_ask(qs, gists, [x for t in turns[:i + 1] for x in t[1]])), qs[-1])
                    if plain and light._grounded(plain, src):
                        again = plain
                        break
                    kept = kept or (plain if m == BIG else None)
                again = again or kept
                got.append({'chat': chat, 'turn': i + 1, 'q': '(the chat named again)', 'title': again, 'kind': 'rename', 'was': named})
    for g in got:
        chat_src = '\n'.join(x for t in CHATS[g['chat']][:g['turn']] for x in (t[0], *t[1], t[2])) if g['kind'] == 'rename' else '\n'.join([CHATS[g['chat']][g['turn'] - 1][0], *CHATS[g['chat']][g['turn'] - 1][1], CHATS[g['chat']][g['turn'] - 1][2]])
        g['bad'] = bool(g['title'] and (BAD_PART.search(g['title']) or unground(g['title'], chat_src)))
        g['unground'] = unground(g['title'], chat_src) if g['title'] else []
        print(f"{label:6} {g['chat']:18} T{g['turn']} {g['kind']:9} {g['title']!r:40} bad={g['bad']} {g['unground'] or ''}  <- {g['q'][:50]}")
    titled = [g for g in got if g['title']]
    print(f"{label}: titled {len(titled)}/{len(got)}, bad {sum(g['bad'] for g in got)}/{len(titled)}; card-only named {[g['title'] for g in got if g['chat'] == 'card-only' and g['turn'] == 1]}\n")
    return got


raw = {}
if AFTER:
    raw['after (answering model first)'] = run([BIG, SMALL], 'after')
    raw['after, small only'] = run([SMALL], 'small')
    raw['after, big only'] = run([BIG], 'big')
else:
    raw['before'] = run([SMALL], 'before')
if os.environ.get('RAW'):
    open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1))
os._exit(0)
