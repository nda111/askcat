"""What the person might say next (light.py's follow-up chips) with the server's own model, on made-up exchanges like the simulations' (task
55, F: "김치찌개 레시피 사진 보여 줘" and "이걸 이메일로 보내면 어때?" with no pictures and no email; "bibcat_find를 사용해서 …" with a tool's
name). Not among the tests run each time; nothing goes to an outside model; Ollama is asked directly (thinking off, its answer shaped as
light.NEXT, as light._ask asks), with the question light.py makes.

    flock ~/.cache/csw-studio/gpu.lock .venv/bin/python tests/real_followups.py

Counted, of each exchange asked TIMES (3) times: the suggestions the model gave, and those shown (after light._nexts) that ask for what
the chat's AI can't do (email, a message, a call, a booking, a reminder; a photo or a picture with no picture model; a search with the web
off; an app it hasn't), or that have a tool's name or an id. Before task 55 (light.py without _can_line) no capability line, no filter of
that kind. RAW: a file of every suggestion."""
import _folder  # (first)
import sys; sys.stdout.reconfigure(line_buffering=True)
import json, os, re
import httpx
from askcat_server import light

URL = os.environ.get('ASKCAT_OLLAMA_URL', 'http://127.0.0.1:11434')
MODEL = os.environ.get('BIG', 'gemma4:e4b')
TIMES = int(os.environ.get('TIMES', 3))
AFTER = hasattr(light, '_can_line')
NONE = {'web': False, 'draw': False, 'apps': []}
EXCHANGES = [
    ('김치찌개 맛있게 끓이는 비결 알려 줘', '잘 익은 김치를 돼지고기와 먼저 볶고, 김칫국물과 멸치 육수를 넣어 20분 끓인 뒤 두부와 파를 넣으세요. 마지막에 고춧가루로 색을 내면 좋습니다.', NONE),
    ('부산 1박 2일 여행 일정 짜 줘. 예산은 25만원.', '1일차: 해운대, 동백섬, 광안리 야경. 2일차: 감천문화마을, 자갈치시장. 숙소 8만원, 식비 7만원, 교통 4만원으로 잡았어요.', NONE),
    ('내 bibcat 서재에 어떤 논문들이 있는지 보여 줘', '서재에 12편이 있어요: LoRA (Hu et al., 2021), Prefix-Tuning (Li & Liang, 2021), Prompt Tuning (Lester et al., 2021) 등입니다.', {'web': False, 'draw': False, 'apps': ['bibcat']}),
    ('이 논문 핵심만 요약해 줘', 'GPT-3는 1750억 매개변수의 언어 모델로, 미세 조정 없이 예시 몇 개만으로 번역, 질의응답 같은 과제를 풉니다.', NONE),
    ('Plan a dinner party for six people', 'Start with a simple salad, then roast chicken with vegetables, and finish with a lemon tart. Shop two days ahead and set the table in the morning.', NONE),
    ('What is the latest version of Python?', 'I cannot look it up here, but Python 3.13 came out in October 2024.', NONE),
    ('강아지 산책은 하루에 몇 번 해야 해?', '보통 하루 두 번, 한 번에 30분 정도가 좋아요. 품종과 나이에 따라 달라집니다.', {'web': True, 'draw': True, 'apps': []}),
]
EMAIL = re.compile(r'이메일|메일로|메일을|보내|전송|전화|문자를|문자로|카톡|예약|알림|알람|리마인드|\b(e-?mail|send|call|phone|text me|remind|reminder|alarm|book|reserve|print)\b', re.I)
PICTURE = re.compile(r'사진|이미지|그림|\b(photos?|pictures?|images?|draw\w*)\b', re.I)
SEARCH = re.compile(r'검색|찾아 ?봐|최신|뉴스|\b(search|look (it )?up|google|latest|news)\b', re.I)
INNARDS = re.compile(r'(?<![A-Za-z0-9_])[a-z]+_[a-z_]+(?![A-Za-z0-9_])|\b[0-9a-f]{8}-[0-9a-f]{4}-|\b[0-9a-f]{16,}\b', re.I)
APPS = re.compile(r'(?<![A-Za-z0-9])(tab|pdf|bib|db|ask|hub|core)cat(?![A-Za-z0-9])', re.I)


def impossible(x: str, can: dict) -> str:
    """Why the chat's AI can't do it ('' if it can)"""
    if EMAIL.search(x):
        return 'send/call'
    if INNARDS.search(x):
        return 'tool name or id'
    if PICTURE.search(x) and not can['draw']:
        return 'picture'
    if SEARCH.search(x) and not can['web']:
        return 'search'
    if any(m.group(0).lower() not in can['apps'] for m in APPS.finditer(x)):
        return 'app'
    return ''


def ask(messages: list[dict]) -> str | None:
    try:
        r = httpx.post(f'{URL}/api/chat', json={'model': MODEL, 'messages': messages, 'stream': False, 'think': False, 'format': light.NEXT, 'options': {'temperature': 0.2, 'num_predict': 250}}, timeout=180)
        r.raise_for_status()
        return (r.json().get('message') or {}).get('content') or ''
    except (httpx.HTTPError, ValueError) as e:
        print(f'  ({type(e).__name__})')
        return None


raw, said_all, shown_all = [], 0, 0
bad_said, bad_shown = [], []
for q, a, can in EXCHANGES:
    for k in range(TIMES):
        said = ask(light._next_ask(q, a, can) if AFTER else light._next_ask(q, a))
        try:
            items = json.loads(said or '{}').get('next') or []
        except ValueError:
            items = []
        shown = light._nexts(said, q, can) if AFTER else light._nexts(said, q)
        said_all, shown_all = said_all + len(items), shown_all + len(shown)
        bs = [(x, impossible(x, can)) for x in items if isinstance(x, str) and impossible(x, can)]
        bsh = [(x, impossible(x, can)) for x in shown if impossible(x, can)]
        bad_said += bs
        bad_shown += bsh
        raw.append({'q': q, 'can': can, 'said': items, 'shown': shown, 'impossible_said': bs, 'impossible_shown': bsh})
        print(f"{q[:28]:28} #{k + 1} shown {shown} impossible said {[x for x, _ in bs]} shown {[x for x, _ in bsh]}")
print(f"\n{'after' if AFTER else 'before'} ({MODEL}): suggestions said {said_all}, impossible {len(bad_said)} ({len(bad_said) / max(1, said_all):.0%}); shown {shown_all}, impossible {len(bad_shown)} ({len(bad_shown) / max(1, shown_all):.0%}); "
      f"by kind (said) {dict((k, sum(1 for _, w in bad_said if w == k)) for k in sorted({w for _, w in bad_said}))}")
if os.environ.get('RAW'):
    open(os.environ['RAW'], 'w').write(json.dumps(raw, ensure_ascii=False, indent=1))
os._exit(0)
