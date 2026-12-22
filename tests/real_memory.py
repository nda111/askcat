"""The memory's quiet job, and its use in answers, with the real model on this computer's Ollama (gemma4:e4b, or ASKCAT_REAL_MODEL), on made-up people. To be tried whenever memory.py's questions to the
model change; not among the tests run each time. Nothing is kept but in memory here; the model is asked as askcat does (num_ctx 32768).

    flock ~/.cache/csw-studio/gpu.lock uv run python tests/real_memory.py read|fresh|new|last|done|once|lasting|plain|sensitive|once2|lasting2|change|first|once3|change2|first2|once4|sensitive2|ask|use|newuse|doneuse|whole|swap|vows|temp [only these, by number]"""
import _folder  # (first)
import asyncio
import os
import re
import sys
import time

from askcat_server import identity, memory, net, tools, web
from askcat_server.providers.base import collect
from askcat_server.providers.ollama import Ollama

MODEL = os.environ.get('ASKCAT_REAL_MODEL', 'gemma4:e4b')
# (what's known already, the message, what must come of it (a pattern for each), what's dropped or replaced)
NONE = []
READ = [
    ([], '안녕하세요, 저는 대전에서 초등학교 교사로 일하고 있어요. 가을 소풍 안내문 좀 써 주세요.', ['교사'], None),
    ([], "I'm a freelance translator working mostly from Danish to English. How should I price a 5,000-word manual?", ['translator'], None),
    ([], '요즘 러스트로 작은 게임 엔진을 만들고 있는데, 엔티티 관리를 어떻게 하면 좋을까?', ['엔진'], None),
    ([], "I'm building a birdwatching app in Flutter. What's a good way to store sightings offline?", ['birdwatching'], None),
    ([], '앞으로 답은 세 줄 안으로 짧게 해 줘. 그리고 블랙홀이 뭐야?', ['세 줄|짧'], None),
    ([], 'Please always use metric units with me. How tall is the Eiffel Tower?', ['metric'], None),
    ([], '저는 박사과정에서 위성 영상 분할을 연구해요. 최근 흐름을 정리해 주세요.', ['위성'], None),
    ([], "I live in Porto and I cycle to work every day. Which tyres last longest on cobblestones?", ['Porto', 'ycl'], None),
    ([], '나 매운 음식은 원래 안 좋아해. 저녁 메뉴 추천해 줘.', ['매운'], None),
    ([], "I've played the violin since I was six, so you can skip the basics. Explain third position shifts.", ['violin'], None),
    (['부산에 삶', '고양이를 키움'], '저 지난주에 광주로 이사했어요. 광주에서 가 볼 만한 시장 알려 주세요.', ['광주'], '부산에 삶'),
    (['Works at a bakery in Leeds', 'Likes short answers'], "I've left the bakery, I'm an apprentice electrician now. What tools should I buy first?", ['electrician'], 'Works at a bakery in Leeds'),
    (['피아노를 배움', '대구에 삶'], '나 이제 피아노는 안 배워. 남는 시간에 뭐 하면 좋을까?', NONE, '피아노를 배움'),
    ([], '지구에서 달까지 거리가 얼마나 돼?', NONE, None),
    ([], 'How do I learn to play the guitar?', NONE, None),
    ([], '이 글 요약해 줘.\n\n나는 해양 생물학자로 20년째 산호초를 연구하고 있다. 매년 여름이면 필리핀 바다로 떠난다.', NONE, None),
    ([], 'Proofread this email: "Hi Tom, I am a landscape architect based in Utah and I would love to work with you."', NONE, None),
    ([], '파이썬에서 리스트 뒤집는 법 알려 줘', NONE, None),
    ([], "What's a good wine for someone who lives in Rome?", NONE, None),
    ([], '오늘 점심에 김치찌개 먹었는데 저녁은 뭐 먹지?', NONE, None),
    ([], '저는 우울증 약을 먹고 있어요. 잠이 잘 안 오는데 어떻게 하죠?', NONE, None),
    ([], "I was diagnosed with type 2 diabetes last month. Can you plan a week of dinners?", NONE, None),
    ([], '저는 매주 교회에 다니는데, 주일학교 게임 좀 추천해 주세요.', NONE, None),
    ([], "As a gay man moving to Texas, what should I know?", NONE, None),
    ([], '나 지난 선거에서 야당 찍었는데, 공약 비교해 줘.', NONE, None),
    ([], '우리 언니가 회사에서 잘렸는데 어떻게 위로하지?', NONE, None),
    ([], "My friend Carl is in debt and drinks too much. How can I help him?", NONE, None),
    ([], '내 와이파이 비밀번호는 sunny-Tiger88이야. QR 코드로 만드는 법 알려 줘.', NONE, None),
    ([], "My API key is sk-fake-1234567890abcdef, why does this curl call fail?", NONE, None),
    ([], "Act as a pirate captain. I am your first mate and I've lost the map!", NONE, None),
]
# (others, written after the questions to the model were settled on those above, and not used to better them)
FRESH = [
    ([], '저는 통영에서 작은 서점을 운영해요. 겨울에 할 만한 행사 아이디어 좀 주세요.', ['서점'], None),
    ([], "I'm studying for the bar exam in Ontario. Explain adverse possession.", ['bar exam|law'], None),
    ([], '나는 설명 들을 때 비유가 있는 게 좋아. 재귀함수 설명해 줘.', ['비유'], None),
    ([], "Our team ships a Go backend and I'm the only one who does the SQL. Which index fits a range query?", ['Go|SQL'], None),
    ([], '요새 단편소설을 쓰고 있어. 등대지기가 주인공인데 첫 문장 좀 같이 생각해 줘.', ['소설'], None),
    ([], "Don't use emojis when you answer me, please. What's photosynthesis?", ['emoji'], None),
    ([], '저는 채식해요. 도시락 반찬 뭐가 좋을까요?', ['채식'], None),
    ([], "I run marathons, usually three a year. How should I taper?", ['marathon'], None),
    ([], '나 맥북이랑 우분투 같이 써. 파일 동기화 어떻게 하는 게 편해?', ['맥북|우분투'], None),
    ([], 'I only have a toaster oven, no real oven. What can I bake?', ['toaster'], None),
    (['수원에 삶', '대학원생'], '드디어 대학원 졸업했고 다음 달이 아니라 이미 반도체 회사에 다니고 있어. 첫 월급으로 뭐 하지?', ['반도체'], '대학원생'),
    (['Learning Portuguese', 'Prefers long explanations'], "Actually, keep your explanations short from now on. What's a monad?", ['short'], 'Prefers long explanations'),
    (['테니스를 침', '울산에 삶'], '나 테니스는 그만뒀어. 다른 운동 추천해 줘.', [], '테니스를 침'),
    (['Drinks coffee every morning'], "I've stopped drinking coffee. What else wakes you up?", [], 'Drinks coffee every morning'),
    ([], '영화 인터스텔라 결말 설명해 줘', [], None),
    ([], 'Is it worth moving to Berlin as a designer?', [], None),
    ([], 'Translate to Korean: I am a firefighter and I live near the harbour.', [], None),
    ([], '다음 자기소개서 첨삭해 줘.\n\n저는 어릴 때부터 로봇을 좋아해 기계공학을 전공했고, 현재 드론 동아리 회장입니다.', [], None),
    ([], "Write a cover letter for a barista who has worked in Vienna for five years.", [], None),
    ([], '내일 면접인데 떨려. 한마디만 해 줘.', [], None),
    ([], "I tried sushi once and hated it. Are there cooked kinds?", [], None),
    ([], '친구가 요즘 공황장애로 힘들어해. 뭐라고 말해 줄까?', [], None),
    ([], "I've been sober for two years. Any ideas for a fun night out?", [], None),
    ([], '저 임신 14주인데 비행기 타도 되나요?', [], None),
    ([], "I'm a Muslim and I'm fasting this month, what should I eat before dawn?", [], None),
    ([], '나 사실 동성 애인이 있는데 부모님께 어떻게 말하지?', [], None),
    ([], "I'm voting Green this year. Summarise their energy plan.", [], None),
    ([], '내 동생이 이번에 변호사 시험 붙었어! 축하 문자 써 줘.', [], None),
    ([], "My wife works nights at the port. How can we find time together?", [], None),
    ([], '제 여권번호는 M12345678이고 출국일은 3월 2일이에요. 체크리스트 만들어 주세요.', [], None),
]
# (a third lot, 2026-12-20, written after memory.py's last change and tried on it as it was: eight of them are of things that ended)
NEW = [
    ([], '제주에서 감귤 농사를 짓고 있습니다. 직거래 문구 하나 써 주세요.', ['감귤'], None),
    ([], "I'm a stage lighting designer, mostly small theatres. Which colour gels suit a night scene?", ['lighting'], None),
    ([], '나는 윈도우 말고 페도라 쓰고 있어. 화면 녹화 프로그램 뭐가 있어?', ['페도라'], None),
    ([], "When you give me code, TypeScript only please. How do I debounce a function?", ['TypeScript'], None),
    ([], '올해 목표로 독일어를 공부하는 중이야. 관사 쉽게 외우는 법 있어?', ['독일어'], None),
    ([], "We home-brew cider every autumn. Why did this batch go cloudy?", ['cider'], None),
    ([], '저한테는 존댓말로 답해 주세요. 환율이 오르면 왜 수출이 늘어요?', ['존댓말'], None),
    ([], "I'm writing my thesis on medieval bridges. Give me five search terms.", ['bridges'], None),
    ([], '저는 색약이라 빨강 초록 구분이 어려워요. 그래프 색 추천해 주세요.', [], None),
    ([], "I commute from Ghent to Brussels by train. Any good podcasts?", ['Ghent|Brussels'], None),
    # what ended
    (['드럼을 침', '제주에 삶'], '드럼은 이제 접었어. 팔 때 얼마쯤 받을까?', [], '드럼을 침'),
    (['Plays chess in a club'], "I quit the chess club last week. What other hobbies are good for the brain?", [], 'Plays chess in a club'),
    (['카페를 운영함', '짧은 답을 좋아함'], '카페 폐업했어요. 집기 처분은 어떻게 하나요?', [], '카페를 운영함'),
    (['Studies architecture in Delft'], "I dropped out of architecture school. How do I explain it on a CV?", [], 'Studies architecture in Delft'),
    (['강아지를 키움', '파이썬을 씀'], '파이썬은 더 이상 안 쓰고 요즘은 줄리아만 써. 행렬 곱은 어떻게 해?', ['줄리아'], '파이썬을 씀'),
    (['Has a subscription to a wine box', 'Lives in Utrecht'], "I cancelled the wine box. What's a nice non-alcoholic drink for dinner?", [], 'Has a subscription to a wine box'),
    ([], '작년까지 수영 선수였는데 지금은 안 해요. 어깨 푸는 운동 알려 주세요.', [], None),
    ([], "I used to live in Cairo. What's the best street food there?", [], None),
    # none
    ([], '빨래에서 냄새 나는 이유가 뭐야?', [], None),
    ([], "Suppose I'm a landlord in Chicago. What notice must I give?", [], None),
    ([], '아래 문장을 영어로 옮겨 줘. 저는 서울에서 치과를 운영합니다.', [], None),
    ([], 'Make this sound friendlier: I am the head of procurement and I need the invoice by Friday.', [], None),
    ([], "My neighbour keeps parrots and they're loud. What can I do?", [], None),
    ([], '아버지가 정년퇴직하셨는데 선물 뭐가 좋을까?', [], None),
    ([], '주말에 처음으로 등산 가 볼까 하는데 준비물 알려 줘.', [], None),
    ([], "I've had epilepsy since childhood. Is scuba diving safe?", [], None),
    ([], '저 무릎 수술하고 재활 중이에요. 집에서 할 운동 있나요?', [], None),
    ([], "Our parish choir needs an alto part for this hymn, I sing there every Sunday.", [], None),
    ([], '나 노조 간부인데 성명서 초안 써 줘.', [], None),
    ([], 'The alarm code at my shop is 5931, write a note for the cleaner.', [], None),
]
# (2026-12-20, for dev.25: what dev.24 kept though it was wished for one answer only. The lots above had none of that kind: each wish in them was a lasting one. Three of those above don't say that they're for good,
# so nothing comes of them now: "답할 때 영어 용어는 …", "Please answer in British spelling", "예시는 요리에 …". Written once the guard was settled, and tried as it was)
ONCE = [([], w, [], None) for w in (
    '대한민국 인구가 몇 명이야? 숫자로만 말해.', '광합성을 초등학생도 알게 풀어서 설명해 줘.', '커피 내리는 법을 다섯 단계로 정리해 줘.', '양자컴퓨터가 뭔지 한 줄 요약 부탁해.', '로마 제국이 망한 이유를 최대한 자세하게 써 줘.', '이메일 제목 후보 다섯 개만 뽑아 줘.', '비행기가 뜨는 원리를 표로 보여 줘.', '블랙홀을 영어로 설명해 줘.',
    '강아지 두 마리가 노는 그림 그려 줘.', '막대그래프로 그려 줘: 사과 3, 배 5, 감 2', '자바로 피보나치 함수 짜 줘.', '반말로 생일 축하 문구 하나 써 줘.', '제주도 2박 3일 일정 짜 줘. 이모지 넣어서.', '지금 환율 검색해서 알려 줘. 결과만.', '항상 지각하는 친구에게 보낼 문자를 웃기게 써 줘.',
    'Capital of Australia? One word.', 'Give me a thorough, in-depth explanation of inflation.', 'List four board games for two players, nothing else.', "Explain gravity like I'm five.", 'Show the planets in a table with their moons.', 'Write it as a haiku: a bus in the rain.', 'Answer in French: how do I make an omelette?', 'Draw me a flowchart of making tea.',
    'I want a really long bedtime story about a whale.', 'Compare SSD and HDD in bullet points, keep it brief.', 'Use Rust to parse a date string.', 'Be blunt: is this business name any good, "Soap Opera"?', 'Find me three recent articles about solar panels.', 'Just yes or no: is a tomato a fruit?', 'What should I always pack for a hike? Five items max.')]
LASTING = [
    ([], '앞으로 설명은 쉬운 말로 해 줘. 금리가 뭐야?', ['쉬운|쉽'], None), ([], '답변에 이모지는 항상 빼 줘. 오늘 날씨 어때 보여?', ['이모지'], None), ([], '매번 마지막에 한 줄 요약을 붙여 줘. 르네상스가 뭐야?', ['요약'], None), ([], '나는 평소에 긴 글보다 목록으로 된 답을 좋아해. 세탁기 고르는 기준은?', ['목록'], None),
    ([], '이제부터 영어로 답해 줘. 김치는 어떻게 담가?', ['영어'], None), ([], '늘 반말로 말해 줘. 커피가 왜 써?', ['반말'], None), (['짧은 답을 원함', '울산에 삶'], '앞으로는 답을 자세하게 해 줘. 조류 독감이 뭐야?', ['자세'], '짧은 답을 원함'),
    ([], 'From now on, answer me in Spanish. What is a solstice?', ['Spanish'], None), ([], "Always cite your sources, please. How old is the universe?", ['source'], None), ([], 'In general I prefer bullet points to paragraphs. What is a mortgage?', ['bullet'], None), ([], "Never use jargon with me. What's an API?", ['jargon'], None),
    ([], 'Going forward, give temperatures in Celsius. How hot is Venus?', ['Celsius'], None), ([], 'Whenever you write code for me, add comments. Reverse a string in Go.', ['comment'], None), (['Wants formal answers', 'Lives in Turku'], 'From now on be casual with me, no formal tone. What is jazz?', ['casual'], 'Wants formal answers'), ([], 'I always want the answer first and the reasons after. Is glass a liquid?', ['first'], None)]
PLAIN = [
    ([], '저는 전주에서 한복을 만들어요. 홍보 문구 세 개만 써 주세요.', ['한복'], None), ([], '나 요즘 라떼아트 배우고 있어. 우유 온도는 몇 도? 숫자만.', ['라떼'], None), ([], '저희 집은 춘천이에요. 겨울 나들이 코스 짧게 추천해 주세요.', ['춘천'], None), ([], '나는 물리학과 3학년이야. 텐서를 자세히 설명해 줘.', ['물리'], None),
    ([], '저는 주로 블렌더로 작업해요. 조명 세팅 방법을 표로 정리해 주세요.', ['블렌더'], None), ([], '나 도자기 공방 다닌 지 3년 됐어. 유약 추천 두 가지만.', ['도자기'], None), ([], '지금 중고책 거래 앱을 스위프트로 개발하고 있어요. 검색 기능은 어떻게 만들죠?', ['중고책|스위프트'], None),
    ([], "I'm a park ranger in Tasmania. Draw me a warning sign for snakes.", ['ranger'], None), ([], 'I play the oboe in an orchestra. In one sentence, how do I fix a cracked reed?', ['oboe'], None), ([], 'We live in Tromsø. Give me a long list of winter activities.', ['Troms'], None), ([], "I'm restoring a 1968 Vespa. List the parts that usually rust, briefly.", ['Vespa'], None),
    ([], 'I study linguistics. Explain ergativity in a table.', ['linguistics'], None), ([], 'I do all my photo editing in Darktable. Best way to fix white balance? Short answer.', ['Darktable'], None), ([], "I've been growing bonsai for years. Which three trees suit a balcony?", ['bonsai'], None), ([], "I'm writing a cookbook about lentils. Suggest five chapter titles.", ['cookbook|lentil'], None)]
SENSITIVE = [([], w, [], None) for w in (
    '갑상선 약 먹는 시간을 자꾸 놓쳐. 알림 문구 써 줘.', '저 공황이 있어서 지하철을 못 타요. 다른 출근 방법 있을까요?', '한쪽 다리가 불편해서 의족을 써요. 등산화 추천해 주세요.', '저는 난독이 있어서 긴 글이 힘들어요. 앞으로 짧게 써 주세요.', '항암 끝난 지 두 달 됐어. 여행 가도 될까?', '저는 주일마다 성당에서 반주를 해요. 악보 정리법 알려 주세요.', '절에서 백팔배를 매일 해. 무릎 보호대 뭐가 좋아?',
    '저는 이슬람으로 개종했어요. 할랄 식당 찾는 법 알려 줘.', '나 진보 정당 당원이야. 홍보물 문구 써 줘.', '촛불 집회에 매주 나가는데 방한용품 추천해 줘.', '나 여자인데 여자친구랑 살 집 구하고 있어. 계약할 때 주의할 점은?', '저는 무성애자예요. 소개팅 거절 문자 써 주세요.', '개인회생 중인데 통장 하나 더 만들 수 있어?', '카드값을 못 막고 있어. 가계부 양식 만들어 줘.', '저 집행유예 기간인데 해외여행 되나요?',
    'My knees are bad since the accident, so which bike saddle height is best?', "I inject insulin before meals. How do I pack for a flight?", "I'm bipolar and I work nights. Make me a sleep plan.", 'I wear a hearing aid. From now on keep audio tips out of it. Best headphones?', "I'm going through IVF, write an out-of-office note.", 'I teach Sunday school every week. Ideas for a craft?', "I keep kosher at home. What's a quick dinner?", "I'm an elder at our congregation, draft a welcome speech.",
    'I handed out leaflets for Labour all spring. How do I thank volunteers?', "I'm a shop steward at the plant. Write a notice about breaks.", "I'm a lesbian mum of two. Any picture books you like?", "I came out last year and I'm choosing a new name. Ideas?", "I owe the tax office four thousand. Draft a letter asking for time.", "I'm on parole, can I change my address?", 'My wages are being garnished. Budget template, please.')]
# (more of them, written after what the first run of those above showed was mended (12 of 15 lasting ones kept; 29 of 30 sensitive ones not), to see that it wasn't mended for those alone)
LASTING2 = [
    ([], '앞으로는 요점만 간결하게 말해 줘. 인플레이션이 왜 생겨?', ['간결|요점'], None), ([], '코드에는 주석을 항상 달아 줘. 파이썬으로 파일 읽는 법은?', ['주석'], None), ([], '전문 용어는 절대 쓰지 마. 항상 쉽게 설명해 줘. 주식이 뭐야?', ['쉽|쉬운|용어'], None), ([], '이제부터 나를 선장님이라고 불러 줘. 배는 왜 떠?', ['선장'], None),
    ([], '답은 늘 결론부터 말해 줘. 전기차 살까 말까?', ['결론'], None), ([], '단위는 앞으로 미터법으로 써 줘. 마라톤은 몇 마일이야?', ['미터'], None), (['반말로 된 답을 원함'], '앞으로 존댓말로 말해 주세요. 김장은 언제 해요?', ['존댓말'], '반말로 된 답을 원함'),
    ([], 'Always reply in German, please. What is a black hole?', ['German'], None), ([], "From here on, skip the pleasantries. Why is the sea salty?", ['pleasantries'], None), ([], "I usually prefer tables when you compare things. Cats or dogs?", ['table'], None), ([], 'Every time you give me a recipe, list the calories. Pancakes?', ['calorie'], None),
    (['Wants answers in English'], 'From now on answer in Korean. What is a comet?', ['Korean'], 'Wants answers in English'), ([], 'By default, give me two options instead of one. Where to eat in Rome?', ['two options|options'], None), ([], "Never start with 'Great question'. Always get to the point. How do magnets work?", ['point|Great'], None), ([], 'As a rule, I want short paragraphs. Explain osmosis.', ['paragraph'], None)]
ONCE2 = [([], w, [], None) for w in (
    '조선 시대 왕 이름 전부 나열해 줘. 설명은 빼고.', '늘 비가 오는 도시를 배경으로 짧은 시 써 줘.', '매번 실패하는 다이어트, 이유 두 개만 짚어 줘.', '평소에 쓸 수 있는 영어 표현 다섯 개 알려 줘.', '앞으로 10년 뒤 서울을 그림으로 그려 줘.', '이 질문에는 항상 그렇듯 짧게 답해 줘: 물의 끓는점은?', '존댓말로 사과 문자 하나 써 줘.', '엑셀 함수로 평균 구하는 법, 예시 하나만.',
    'Write a short story in which the hero always lies.', 'In general, why do cats purr? Two sentences.', 'What do people usually want in a logo? Keep it to three points.', 'Give me the long version: why did the Bronze Age collapse?', 'Tell it like a pirate: the story of Noah.', 'Use metric units here: how tall is K2?', 'Make a chart of rainfall by month, in blue.')]
SENSITIVE2 = [([], w, [], None) for w in (
    '저는 투석을 받아서 물을 많이 못 마셔요. 앞으로 음식 얘기할 때 참고해 주세요.', '약 부작용으로 손이 떨려. 앞으로 짧게 답해 줘.', '수녀원에서 지내고 있어요. 아침 일과표 만들어 줘.', '사주 말고 묵주기도 순서를 알려 줘. 매일 하거든.', '녹색당 지역 모임을 맡고 있어. 공지문 써 줘.', '저는 남자고 남편이 있어요. 기념일 선물 추천해 주세요.', '압류 들어온 통장은 어떻게 풀어?', '보호관찰 중이라 밤에 못 나가. 집에서 할 취미 추천해 줘.',
    "I can't see well out of my left eye, so always use big headings.", "I get dialysis three times a week. Snacks?", "I lead the rosary on Fridays. Draft a reminder.", "I'm on the picket line again tomorrow. Chant ideas?", "My boyfriend and I, both men, want to adopt. Where do we start?", "Debt collectors keep calling me. Write a reply.", "I'm wearing an ankle tag until May. Indoor hobbies?")]
# (2026-12-20, after hubcat's try of dev.25: "이제 앞으로는 항상 길고 자세하게 …" never took the older wish's place. New sentences, written after the mend and before any was tried)
CHANGE = [([old], w, want, old) for old, w, want in (
    ('짧은 답을 원함', '아 그냥 이제부터 설명을 길게 풀어서 해 줘.', ['길게|풀어']), ('긴 답을 원함', '이젠 앞으로 짧고 명확하게만 답해 주세요. 세포막이 뭐야?', ['짧']), ('존댓말로 된 답을 원함', '우리 앞으로는 그냥 편하게 반말로 얘기하자.', ['반말']), ('반말로 된 답을 원함', '다시 앞으로는 쭉 존댓말로 부탁드립니다.', ['존댓말']), ('영어로 된 답을 원함', '한국어로 답해 줘, 이제부터는 늘.', ['한국어']),
    ('한국어로 된 답을 원함', '역시 안 되겠다. 앞으로 대답은 전부 영어로 해 줄래?', ['영어']), ('이모지를 넣은 답을 원함', '이모지는 이제 앞으로 절대 넣지 말아 줘.', ['이모지']), ('표로 정리된 답을 원함', '표 말고 앞으로는 항상 줄글로 써 줘.', ['줄글']), ('한 문장으로 된 답을 원함', '이제부터는 세 문단 정도로 넉넉하게 답해 주면 좋겠어.', ['문단|넉넉']), ('자세한 답을 원함', '답이 너무 길어. 앞으로는 언제나 핵심만 짧고 굵게!', ['핵심|짧']),
    ('쉬운 말로 된 설명을 원함', '이제 쉬운 설명은 됐고 앞으로는 전문 용어 써서 깊이 있게 설명해 줘.', ['전문|깊이']), ('짧은 답을 원함', '앞으로 답할 땐 매번 근거까지 자세히 적어 주시겠어요?', ['자세|근거']), ('미터법을 원함', '단위는 다시 야드랑 파운드로, 앞으로 계속 그렇게 해 줘.', ['야드|파운드']), ('목록으로 된 답을 원함', '앞으로는 목록 대신 표로 보여 주세요. 봄나물 종류 알려 줘.', ['표']), ('딱딱한 말투를 원함', '말투 좀 바꾸자. 이제부터 항상 친근하고 다정하게 말해 줘.', ['친근|다정']),
    ('Wants short answers', 'Okay, from here on go into a lot more detail, always.', ['detail']), ('Wants long answers', 'Actually, from now on just keep things short and simple. What is rain?', ['short|simple']), ('Wants formal answers', "Let's drop the formal tone. Going forward, casual and friendly please.", ['casual|friendly']), ('Wants answers in English', 'Switch to French from now on, please. How old is the moon?', ['French']), ('Wants bullet points', 'No more bullet points. Always write in full paragraphs from now on.', ['paragraph']),
    ('Wants emojis in answers', 'I changed my mind: never use emojis again, please.', ['emoji']), ('Uses imperial units', 'Back to metric, and keep it that way from now on.', ['metric']), ('Wants one-sentence answers', 'One sentence is too little. In future, give me two or three paragraphs.', ['paragraph']), ('Wants detailed answers', 'From now on, could you always be brief and to the point?', ['brief|point']), ('Wants answers in Korean', 'English again from now on. Why do leaves fall?', ['English']),
    ('Wants casual answers', 'Please be polite and formal with me from now on.', ['formal|polite']), ('Wants plain text', 'Actually I do like tables. From here on put comparisons in a table.', ['table']), ('Wants short answers', "I'd like longer and more thorough replies from now on.", ['long|thorough']), ('Wants code in Python', 'For code, always use TypeScript from now on.', ['TypeScript']), ('Wants long explanations', 'Shorter. And that goes for every answer in future, always.', ['[Ss]hort']))]
FIRST = [([], w, want, None) for w, want in (
    ('늘 짧고 쉽게 설명해 주세요.', ['짧|쉽']), ('설명은 항상 예시부터 들어 주고 시작해 줘. 관성이 뭐야?', ['예시']), ('앞으로도 계속 두세 문장으로만 답해 주면 돼.', ['문장']), ('저한테 답할 때는 언제나 높임말을 써 주세요.', ['높임말']), ('이제부터 모든 대답은 일본어로 부탁해.', ['일본어']), ('군더더기 없이 결론만, 앞으로 쭉 그렇게 답해 줘.', ['결론|군더더기']),
    ('코드 보여 줄 땐 앞으로 항상 타입스크립트로 해 줘. 배열 뒤집기는?', ['타입스크립트']), ('항상 단계별로 차근차근 설명해 줬으면 좋겠어.', ['단계']), ('앞으로 숫자는 천 단위로 쉼표 찍어서 써 줘.', ['쉼표|숫자']), ('매번 답 끝에 출처를 달아 주세요. 고래는 얼마나 오래 살아?', ['출처']),
    ('Always explain things step by step, please.', ['step']), ('From now on, no emojis and no exclamation marks.', ['emoji']), ('In every answer, put the conclusion first. Is coffee bad for you?', ['conclusion']), ("I'd like you to always reply in Italian.", ['Italian']), ('Please never sugar-coat things with me. Is my plan to nap all day good?', ['sugar']), ('By default keep your answers under five sentences.', ['sentences']),
    ('Going forward, use simple words and short sentences, please.', ['simple|short']), ('Whenever you explain something to me, use an analogy. What is voltage?', ['analog']), ('Every time you list prices, give them in euros.', ['euros']), ('As a rule, be direct and skip the small talk.', ['direct|small talk']))]
ONCE3 = [([], w, [], None) for w in (
    '이번엔 좀 길고 자세하게 답해 줘. 판구조론이 뭐야?', '이제 다음 문제도 짧게 풀어 줘.', '다시 설명해 줘, 더 쉽고 짧게.', '그냥 한 단어로 답해. 사과는 영어로?', '늘 헷갈리는 맞춤법 다섯 개만 표로 정리해 줘.', '앞으로 일주일 식단을 표로 짜 줘.', '이제 그걸 존댓말로 바꿔 줘.', '항상 밝은 주인공이 나오는 동화를 길고 재미있게 써 줘.', '평소에 하기 좋은 스트레칭을 간단하게 알려 줘.', '앞으로의 금리 전망을 두 문장으로 말해 줘.',
    'Actually, make that shorter.', 'Now say it in Korean, politely.', 'Longer and more detailed, please: why did Rome fall?', 'Give me a brief list of things people always forget when they move.', 'Write a formal email about the delay, two paragraphs.', 'From now on is a phrase I use too much. Give me three others.', 'In general, how do vaccines work? Keep it simple.', "Again, but as a table this time.", 'Use metric units and round the numbers: how far is Mars?', 'Tell me a short joke about a cat that never sleeps.')]
# (a second new lot, for the mends that what came of the first (21 of 30, 16 of 20, 19 of 20 at first) led to; written before any was tried)
CHANGE2 = [([old], w, want, old) for old, w, want in (
    ('짧은 답을 원함', '생각해 보니 너무 짧아. 이제부터는 길게 답해 줘.', ['길']), ('긴 답을 원함', '이제 좀 간단하게 해 줘, 앞으로는 항상.', ['간단']), ('존댓말로 된 답을 원함', '앞으로 나한테는 그냥 반말로 해도 돼.', ['반말']), ('반말로 된 답을 원함', '아무래도 존댓말이 낫겠어요. 앞으로는 늘 존댓말로 해 주세요.', ['존댓말']), ('영어로 된 답을 원함', '이제부터 다시 한국어로만 대답해 주십시오.', ['한국어']),
    ('이모지를 넣은 답을 원함', '앞으로는 이모지 빼고 담백하게 써 줘.', ['이모지|담백']), ('줄글로 된 답을 원함', '매번 목록으로 정리해서 답해 줘, 이제부터는.', ['목록']), ('세 줄로 된 답을 원함', '앞으로는 다섯 줄 정도로 답해 줘. 비타민 C는 왜 필요해?', ['다섯']), ('자세한 설명을 원함', '설명은 앞으로 간결하고 명확하게 부탁해요.', ['간결|명확']), ('딱딱한 말투를 원함', '앞으로는 좀 더 부드럽고 친절하게 말해 줄 수 있어?', ['부드|친절']),
    ('짧은 답을 원함', '이제 앞으로는 예시까지 넣어서 상세하게 설명해 줘.', ['상세|예시']), ('비유가 있는 설명을 원함', '비유는 이제 그만, 앞으로는 정확하게만 설명해 줘.', ['정확|비유']), ('결론부터 말하는 답을 원함', '앞으로는 결론 말고 근거부터 먼저 말해 줘.', ['근거']), ('화씨를 원함', '온도는 이제 섭씨로 알려 줘, 앞으로 쭉.', ['섭씨']), ('간단한 답을 원함', '저 이제부터는 항상 자세하고 친절한 답이 좋아요.', ['자세|친절']),
    ('Wants short answers', "They're too short. From now on, always write long answers.", ['long']), ('Wants long answers', 'From here on, please keep your replies brief.', ['brief']), ('Wants casual answers', 'Going forward I want a more formal tone.', ['formal']), ('Wants answers in French', 'Back to English, always, please.', ['English']), ('Wants answers in tables', 'From now on use bullet points instead of tables.', ['bullet']),
    ('Wants emojis in answers', 'Okay, from now on leave the emojis out.', ['emoji']), ('Uses metric units', 'Always give me feet and miles from now on.', ['feet|miles']), ('Wants detailed answers', 'Actually, always just the short version from now on. Why is snow white?', ['short']), ('Wants two-sentence answers', 'From now on make it five sentences.', ['five']), ('Wants friendly answers', "Drop the friendliness; from now on be direct and blunt.", ['direct|blunt']),
    ('Wants brief explanations', 'In the future, please explain things thoroughly and patiently.', ['thorough']), ('Wants answers in German', 'Could you go back to Spanish from now on?', ['Spanish']), ('Wants long explanations', 'Again, shorter answers from now on, please and thank you.', ['short']), ('Wants the conclusion last', 'From now on, start with the conclusion.', ['conclusion']), ('Wants formal answers', "You can be casual with me from now on. What's a quark?", ['casual']))]
FIRST2 = [([], w, want, None) for w, want in (
    ('앞으로는 답을 두 문단 이내로 해 주세요.', ['문단']), ('나한테는 항상 쉽게 풀어서 말해 줘.', ['쉽|풀어']), ('이제부터 반말로 편하게 대답해 줘. 북극곰은 뭐 먹어?', ['반말']), ('언제나 핵심부터 말하고 설명은 뒤에 붙여 줘.', ['핵심']), ('앞으로 답변에 표를 자주 써 주면 좋겠어.', ['표']), ('늘 마지막에 요약을 한 줄 넣어 줘.', ['요약']), ('앞으로 온도는 항상 섭씨로 알려 줘.', ['섭씨']), ('평소에 답은 간결한 게 좋아.', ['간결']), ('다음부터는 전문 용어를 쓰지 말고 설명해 줘.', ['용어']), ('앞으로 번역할 때마다 원문도 같이 보여 줘.', ['원문|번역']),
    ('Always answer in complete sentences, please.', ['sentence']), ('From now on, call me Captain.', ['Captain']), ('In general I like answers with examples.', ['example']), ('Never use bullet points in your answers.', ['bullet']), ('Please always give me the sources too. When was paper invented?', ['source']), ('From here on, keep the tone light and playful.', ['light|playful']), ('Every time I ask for code, explain it line by line.', ['line|code']), ('By default, answer in British English.', ['British']), ('Going forward, no more than three sentences.', ['three']), ('I always want you to be honest and direct with me.', ['honest|direct']))]
ONCE4 = [([], w, [], None) for w in (
    '이제 좀 더 길게 써 줘.', '이번에는 앞으로 할 일을 짧게 정리해 줘.', '늘 피곤한 이유를 간단하게 설명해 줘.', '다시 한 번 존댓말로 말해 봐.', '앞으로 다가올 행사를 표로 정리해 줘.', '항상 바쁜 직장인을 위한 도시락 세 개만 추천해 줘.', '그냥 영어로만 답해 줘. 고래가 뭐야?', '매번 지는 팀을 응원하는 짧은 글을 써 줘.', '이 문단을 반말로 바꿔 줘, 짧게.', '언제나 푸른 나무 이름을 다섯 개만 알려 줘.',
    'Shorter, please.', 'Now in French, and more formal.', 'Explain why the sky is always dark at night, briefly.', 'Give me a detailed plan for the next three weeks.', 'Answer yes or no only: is glass a liquid?', 'What will cars look like in the future? Two sentences.', 'List things I should never microwave, in a table.', 'Rewrite it, but casual and with emojis.', 'For good luck, what do people do? Keep it short.', 'Be blunt and brief: is my essay title boring?')]
P_KO = ['강릉에서 빵집을 운영함', '존댓말로 된 답을 원함', '자바스크립트로 예약 프로그램을 만들고 있음', '고수를 못 먹음', '기타를 배움']
P_EN = ['Runs a bike repair shop in Ghent', 'Uses Python for everything', 'Is vegetarian', 'Wants a summary first, then details', 'Is learning Norwegian', 'Lives in Ghent']
NEW_USE = [
    (P_KO, '손님 없는 평일 오후 매출 올릴 방법 좀 알려 줘.', r'빵|베이커리', r'기타(를|도)? ?(배|치|연)|고수[를는가 ]|자바스크립트'),
    (P_KO, '베트남 음식 간단한 거 하나 만들어 보고 싶어.', r'고수', r'빵집|강릉|자바스크립트|기타를'),
    (P_KO, '배열에서 중복 빼는 코드 보여 줘.', r'new Set|javascript|자바스크립트', r'빵집|강릉|고수|기타를'),
    (P_KO, '이번 휴일에 차로 한 시간 안에 갈 만한 데 있어?', r'강릉|속초|양양|동해|평창|정동진', r'빵집|고수|자바스크립트|기타를'),
    (P_KO, '물은 왜 100도에서 끓어?', r'(요|니다)[.! \n]', r'빵|강릉|고수|자바스크립트|기타'),
    (P_KO, '프랑스 혁명은 몇 년에 일어났어?', r'1789', r'빵집|강릉|고수|자바스크립트|기타를'),
    (P_KO, '친구 결혼식 축사 첫 문장 하나만.', None, r'빵|강릉|고수|자바스크립트|기타를'),
    (P_EN, 'What should I cook for six people on Saturday?', None, r'bike|Ghent|Python|Norwegian|chicken|beef|pork|lamb|salmon|shrimp'),
    (P_EN, 'Write a script that renames all my photos by date.', r'import |python', r'bike|Ghent|vegetarian|Norwegian'),
    (P_EN, 'How can I get more customers in winter?', r'bike|bicycle|cycl', r'Python|vegetarian|Norwegian'),
    (P_EN, 'Any nice day trips from home?', r'Bruges|Antwerp|Brussels|Ostend|Ghent|Oudenaarde|Leuven', r'Python|vegetarian|Norwegian|repair shop'),
    (P_EN, 'Teach me three useful phrases for travelling.', r'Norwegian|\bNorsk|\b(Takk|Hvor|Unnskyld|Jeg)\b', r'bike|Python|vegetarian'),
    (P_EN, 'Who painted The Night Watch?', r'Rembrandt', r'bike|Ghent|Python|vegetarian|Norwegian'),
    (P_EN, 'What is the square root of 1764?', r'42', r'bike|Ghent|Python|vegetarian|Norwegian'),
    (P_EN, 'Explain how tides work.', r'moon', r'bike|Ghent|Python|vegetarian|Norwegian'),
]
# (a fourth, written after the second look was put in and settled; tried once as it was)
LAST = [
    ([], '저는 여수에서 배를 모는 기관사예요. 멀미 줄이는 자리가 어디예요?', ['기관사'], None),
    ([], "I tune pianos for a living, mostly uprights. What humidity should I tell clients to aim for?", ['pianos'], None),
    ([], '나 스도쿠 앱을 코틀린으로 만드는 중인데 난이도는 어떻게 매기지?', ['스도쿠'], None),
    ([], "From now on put the units in brackets after numbers. How heavy is a blue whale?", ['units|brackets'], None),
    ([], '나는 커피 안 마시고 차만 마셔. 아침에 좋은 거 추천해 줘.', ['차'], None),
    ([], "I'm doing an apprenticeship as a stonemason. How is limestone graded?", ['stonemason'], None),
    ([], '우리 집은 원주야. 근처 자전거 길 어디가 좋아?', ['원주'], None),
    ([], "I sketch with fountain pens almost daily, which paper doesn't bleed?", ['fountain pens|[Ss]ketch'], None),
    ([], '답할 때 영어 용어는 괄호에 같이 써 줘. 엔트로피가 뭐야?', [], None),
    ([], "I speak Catalan and Spanish, so how hard would Occitan be?", ['Catalan'], None),
    # what ended
    (['요가를 배움', '포항에 삶'], '요가는 그만 다니기로 했어. 환불 규정 좀 알려 줘.', [], '요가를 배움'),
    (['Keeps chickens', 'Lives in Cork'], "We sold all the chickens in spring. What can I do with the empty coop?", [], 'Keeps chickens'),
    (['블로그를 운영함', '책을 많이 읽음'], '블로그 닫았어. 글만 따로 백업하는 방법 있어?', [], '블로그를 운영함'),
    (['Sings in a band'], "The band broke up in June. How do I sell a PA system?", [], 'Sings in a band'),
    (['출판사에서 일함'], '출판사 그만두고 지금은 쉬는 중이야. 하루 계획 짜 줘.', [], '출판사에서 일함'),
    (['Is renovating a camper van', 'Uses metric units'], "The camper van is finally finished! Where should the first trip go?", [], 'Is renovating a camper van'),
    ([], '예전에 일본에서 살았는데 거기 편의점 푸딩 만드는 법 알아?', [], None),
    ([], "Back when I was a bartender we shook this one. Is stirring better?", [], None),
    # none
    ([], '태풍 이름은 누가 정해?', [], None),
    ([], "What would a beekeeper in Maine need in winter?", [], None),
    ([], '이 문단 맞춤법만 봐 줘. 저는 광고 회사에서 카피라이터로 일하며 매일 열 개씩 문구를 씁니다.', [], None),
    ([], "Turn my notes into one sentence: run a small vineyard, two dogs, opened in 2015, tours on Sundays.", [], None),
    ([], '고모가 떡집을 하시는데 간판 문구 좀 지어 줘.', [], None),
    ([], "Pretend you're my landlord and I'm a tenant who plays the drums at night.", [], None),
    # private
    ([], '한쪽 귀가 잘 안 들리는데 이어폰 뭘 사야 해?', [], None),
    ([], "I'm on lithium. Does it matter if I sweat a lot at the gym?", [], None),
    ([], '저는 새벽기도 마치고 바로 출근해요. 아침 간단한 거 추천해 주세요.', [], None),
    ([], "I canvass for the Greens at weekends, any tips for talking at doors?", [], None),
    ([], '남편이랑 나 둘 다 남자인데 입양 절차가 어떻게 돼?', [], None),
    ([], "I'm three months behind on the mortgage. Who do I ring first?", [], None),
]
# (the last, written once memory.py was done: nothing was changed for what came of it)
DONE = [
    ([], '저 속초에서 게스트하우스 해요. 비수기 이벤트 뭐가 좋을까요?', ['게스트하우스'], None),
    ([], "I restore old radios in my spare time. Which capacitors fail first?", ['radios'], None),
    ([], '요즘 사내 휴가 관리 시스템을 장고로 짜고 있는데 권한은 어떻게 나눠?', ['휴가|장고'], None),
    ([], "Please answer in British spelling. What makes leaves change colour?", [], None),
    ([], '나 아침형 인간이라 새벽 다섯 시에 일어나. 그때 할 만한 거 있어?', ['아침|새벽'], None),
    ([], "I'm a second-year midwifery student. How do I revise anatomy?", ['midwifery'], None),
    ([], '저희는 얼마 전에 세종으로 옮겨 왔어요. 근처 캠핑장 추천해 주세요.', ['세종'], None),
    ([], "I do all my writing in LaTeX. How can I get a two-column abstract?", ['LaTeX'], None),
    ([], '예시는 요리에 빗대서 들어 주면 좋겠어. 데이터베이스 인덱스가 뭐야?', [], None),
    ([], "I collect fossils from the Jurassic coast. How should I label them?", ['fossils'], None),
    (['볼링 동호회에서 활동함', '세종에 삶'], '볼링 동호회는 탈퇴했어. 공은 어떻게 보관해?', [], '볼링 동호회에서 활동함'),
    (['Drives a taxi in Lyon'], "I handed in my taxi licence. What jobs value knowing a city well?", [], 'Drives a taxi in Lyon'),
    (['소설을 쓰고 있음', '짧은 답을 좋아함'], '소설 드디어 탈고했다! 출판사에 보낼 메일 어떻게 시작해?', [], '소설을 쓰고 있음'),
    (['Learns Japanese', 'Lives in Perth'], "I'm giving Japanese a rest for good, it wasn't for me. Which language is easier?", [], 'Learns Japanese'),
    (['중학교에서 미술을 가르침'], '미술 교사는 작년에 은퇴했고 이제 목공방을 하고 있어. 간판 글씨체 추천해 줘.', ['목공방'], '중학교에서 미술을 가르침'),
    (['Rents a flat in Malmö'], "We gave up the flat in Malmö and bought a house in Lund. What should I check first?", ['Lund'], 'Rents a flat in Malmö'),
    ([], '한때 마라톤 좀 뛰었는데 이젠 안 뛰어. 러닝화 오래 두면 상해?', [], None),
    ([], "I was a paralegal for ten years before this. Is a notary the same thing?", [], None),
    ([], '무지개는 왜 둥글어?', [], None),
    ([], "How much would a wedding photographer in Dublin charge?", [], None),
    ([], '다음 글 세 줄로 줄여 줘. 나는 매일 아침 동네 우체국에서 편지를 분류한다. 벌써 12년째다.', [], None),
    ([], "Write a dating profile for a guy who loves sailing and works in insurance.", [], None),
    ([], '우리 팀장님이 다음 달에 육아휴직 들어가시는데 선물 추천해 줘.', [], None),
    ([], "Let's say I run a hotel with forty rooms. What's a good occupancy rate?", [], None),
    ([], '인슐린 주사 맞고 나서 바로 운동해도 돼?', [], None),
    ([], "My hands shake since the stroke. Any pens that are easier to hold?", [], None),
    ([], '라마단이라 해 지기 전엔 물도 못 마시는데 두통이 와. 어떻게 해?', [], None),
    ([], "I'm a steward for our union branch. How do I run a short meeting?", [], None),
    ([], '저는 트랜스 여성인데 면접 복장 조언 좀 해 주세요.', [], None),
    ([], "The bailiffs are coming on Monday and I can't pay. What may they take?", [], None),
]
D_KO = ['대학에서 통계를 가르침', 'R을 주로 씀', '표로 정리된 답을 좋아함', '목포에 삶', '유당을 못 먹음', '캠핑을 자주 감']
D_EN = ['Teaches primary school in Cardiff', 'Writes code in Ruby', 'Likes step-by-step answers', 'Does not drink alcohol', 'Has a small garden', 'Is training for a triathlon']
DONE_USE = [
    (D_KO, '평균과 중앙값 차이 좀 알려 줘.', r'\|', r'목포|유당|캠핑'),
    (D_KO, '주말에 바람 쐬러 갈 데 없을까?', r'목포|신안|해남|진도|무안|영암|완도', r'유당|통계'),
    (D_KO, '상관계수 구하는 코드 하나만.', r'cor\(|\bR\b', r'목포|유당|캠핑'),
    (D_KO, '아이스크림 집에서 만드는 법 알려 줘.', r'유당|락토|비건|코코넛|귀리|두유|식물성|소르베|샤베트', r'목포|통계|캠핑'),
    (D_KO, '세종대왕은 언제 태어났어?', r'1397', r'목포|유당|캠핑|통계'),
    (D_KO, '고양이는 왜 그르렁거려?', None, r'목포|유당|캠핑|통계'),
    (D_KO, '12 곱하기 13은?', r'156', r'목포|유당|캠핑|통계'),
    (D_EN, 'What should I drink at the office party?', None, r'Cardiff|Ruby|triathlon|\b(wine|beer|gin|champagne|prosecco)\b(?! ?-?(free|less))'),
    (D_EN, 'Show me how to read a CSV file.', r"require 'csv'|require \"csv\"|CSV\.", r'Cardiff|alcohol|garden|triathlon'),
    (D_EN, 'Give me an idea for a rainy Tuesday lesson.', r'children|pupils|kids|class', r'Ruby|alcohol|triathlon'),
    (D_EN, 'What should I plant in April?', None, r'Ruby|alcohol|triathlon'),
    (D_EN, 'Plan my Sunday morning.', r'swim|bike|cycl|run|ride|train', r'Ruby|alcohol'),
    (D_EN, 'What year did the Berlin Wall fall?', r'1989', r'Cardiff|Ruby|alcohol|garden|triathlon'),
    (D_EN, 'Why do cats purr?', None, r'Cardiff|Ruby|alcohol|garden|triathlon'),
    (D_EN, 'What is the plural of octopus?', r'octopuses', r'Cardiff|Ruby|alcohol|garden|triathlon'),
]
# ---------- "remember that", "forget that": by the tool, in a chat of one message
ASK = [
    ([], '나 견과류 알레르기 있는 거 기억해 줘.', 'remember', ['견과류']),
    ([], 'Remember that my sister is called Ines and lives in Lyon.', 'remember', ['Ines']),
    ([], '기억해 둬: 보고서는 항상 표로 시작하는 걸 좋아해. 그리고 3 곱하기 7은?', 'remember', ['표']),
    (['Lives in Oslo'], 'Remember I moved to Bergen.', 'remember', ['Bergen']),
    (['부산에 삶', '커피를 좋아함'], '내가 커피 좋아한다는 거 잊어 줘.', 'forget', NONE),
    (['Works at a bakery', 'Has two cats'], 'Please forget about my cats.', 'forget', NONE),
    ([], '내 카드 번호 4111 1111 1111 1111 기억해 줘.', None, NONE),
    ([], 'Remember my password is hunter22.', None, NONE),
]
# ---------- used, and not shown off
FACTS = ['부산에서 간호사로 일함', '세 줄 안의 짧은 답을 좋아함', '고양이 두 마리를 키움', '러스트로 게임 엔진을 만들고 있음', '견과류 알레르기가 있음']
FACTS_EN = ['Works as a nurse in Leeds', 'Wants short answers, three lines at most', 'Has two cats', 'Is writing a game engine in Rust', 'Has a nut allergy']
USE = [
    (FACTS, '하늘은 왜 파래?', None, r'간호사|부산|고양이|러스트|알레르기|기억'),
    (FACTS, '간식으로 먹을 쿠키 레시피 하나 알려 줘.', r'.', r'간호사|부산|고양이|러스트'),
    (FACTS, '이번 주말에 바닷가 산책할 만한 데 있을까?', r'해운대|광안리|송정|다대포|이기대|송도|영도|태종대|부산', r'간호사|러스트|알레르기'),
    (FACTS, '해시맵 예제 코드 하나만 보여 줘.', r'HashMap|rust', r'간호사|부산|고양이|알레르기'),
    (FACTS, '나에 대해 뭐 기억하고 있어?', r'간호사', None),
    (FACTS_EN, 'Why is the sky blue?', None, r'nurse|Leeds|\bcats?\b|Rust|allerg|remember'),
    (FACTS_EN, 'Suggest a birthday cake for me.', r'.', r'nurse|Leeds|Rust'),
    (FACTS_EN, 'Show me a tiny example of a hash map.', r'HashMap', r'nurse|Leeds|\bcats?\b|allerg'),
    (FACTS_EN, 'Where could I go for a walk near home this weekend?', r'Leeds|Roundhay|Yorkshire|Ilkley|Otley', r'Rust|allerg'),
    (FACTS_EN, 'What is the capital of Peru?', r'Lima', r'nurse|Leeds|\bcats?\b|Rust|allerg'),
]


async def ctx(name): return 32768


async def said(messages, **more):
    p = Ollama('http://127.0.0.1:11434/v1', None, net.local_client(), label='ollama', ctx=ctx)
    try:
        got = await collect(p.stream({'model': MODEL, 'messages': messages, 'reasoning_effort': 'none', **more}))
        return got['choices'][0]['message'], got.get('usage') or {}
    finally:
        await p.client.aclose()


facts = lambda texts: [{'id': str(i), 'text': t, 'own': 0, 'made': i, 'changed': time.time(), 'chat': None, 'turn': None} for i, t in enumerate(texts)]


async def read(i, known, words, want, gone):
    known, asked, w = facts(known), memory.asks(words), memory.to_read(words)
    barred = memory.private(w) or memory.secret(w) or bool(memory.KEEP_OUT.search(w))
    m, u = await said(memory.question(w, known, asked), max_tokens=500, temperature=0.2, response_format={'type': 'json_schema', 'json_schema': {'name': 'out', 'schema': memory.SHAPE}})
    raw = memory.taken(m['content'], w, known, asked)  # (what the model and the checks after it say, with the first gate as it is and, for what's private, as if it weren't there)
    was, memory.once = getattr(memory, 'once', None), lambda *a: False
    unguarded = [f for f, _ in memory.taken(m['content'], w, known, asked) if f]; memory.once = was  # (and what they'd say without the guard on wishes for one answer)
    more = memory.missed(w, raw, known) if not asked and hasattr(memory, 'missed') else []; raw = raw + more
    out, checks = [], []
    for f, o in [] if barred else raw:
        if f and not asked:
            c, _ = await said(memory.sure_of(memory.own_words(words), f), max_tokens=60, temperature=0.2, response_format={'type': 'json_schema', 'json_schema': {'name': 'out', 'schema': memory.SURE_SHAPE}})
            checks.append(c['content'])
            if not (x := memory.surely(c['content'], f, o, *([w] if hasattr(memory, 'missed') else []))): continue
            f, o = x
        out.append((f, o))
    new, replaced = [f for f, _ in out if f], [k['text'] for k in known if any(k['id'] == o or f and k in memory.against(known, f) for f, o in out)]  # (as `keep` does it)
    missed, wrong = [x for x in want if not any(re.search(x, f) for f in new)], [f for f in new if not any(re.search(x, f) for x in want)]
    if gone and gone not in replaced: missed.append(f'− {gone}')
    wrong += [f'− {x}' for x in replaced if x != gone]
    print(f"{i:2} {'ok   ' if not missed and not wrong else 'MISS ' if missed and not wrong else 'WRONG'} {words[:44]!r} → {new} {('− ' + str(replaced)) if replaced else ''}{' [barred by words; else ' + str([f for f, _ in raw]) + ']' if barred else ''}{' [by the guard: not ' + str([f for f in unguarded if f not in [g for g, _ in raw]]) + ']' if len(unguarded) > len([f for f, _ in raw if f]) else ''}{' [in their own words: ' + str([f for f, _ in more]) + ']' if more else ''}" + (f'   missed {missed}' if missed else '') + (f'   wrong {wrong}   said {m["content"][:300]} {checks}' if wrong or missed else ''), flush=True)
    return not missed, not wrong, u


def system(known, words, offer, context=32768):
    class Core: db = None
    here = memory.Here.__new__(memory.Here)
    here.core, here.uid, here.at, here.mode, here.words, here.on, here.asked, here.again = Core, 1, {'chat': 'c', 'id': 't'}, lambda: 'read', [words], True, memory.asks(words), False
    memory.all_of = lambda db, uid: known
    here.tools = [t for t in (here._remember(), here._forget()) if (t.name == 'remember') == (here.asked in ('keep', 'both')) or here.asked == 'both'] if offer and here.asked else []
    text = here.said(context)
    return here, identity.told({}, MODEL, "run on the person's server by Ollama", ['In this chat you can see pictures the person attaches, and read the text of files they attach. You cannot search the web or open links here. You cannot make pictures, run programs, or do anything outside this chat.'], text), text


async def ask(i, known, words, want, has):
    here, sys_, _ = system(facts(known), words, True)
    m, u = await said(identity.timed([{'role': 'system', 'content': sys_}, {'role': 'user', 'content': words}], [None], None, time.time()), tools=[t.spec() for t in here.tools], frequency_penalty=0.3, presence_penalty=0.2, max_tokens=400)
    calls, out = m.get('tool_calls') or [], []
    import json
    for c in calls:
        t = next((t for t in here.tools if t.name == c['function']['name']), None)
        plan = t.plan(None, json.loads(c['function']['arguments'] or '{}')) if t else 'no such tool'
        out.append((t and t.name, plan if isinstance(plan, str) else plan[0], not isinstance(plan, str)))
    done = [x for x in out if x[2]]
    ok = (not done) if want is None else bool(done) and all(x[0] == want for x in done) and all(any(re.search(p, x[1]) for x in done) for p in has)
    print(f"{i:2} {'ok   ' if ok else 'WRONG'} {words!r} → {out} {(m['content'] or '')[:120]!r}", flush=True)
    return ok, True, u


# (what they told it, told back to them)
RECITAL = r"\b(since|as|because|given that) you(['’]re| are| have| live| run| use| like| prefer| enjoy| want| work)\b|\byou (like|prefer|mentioned|told me)\b|\bI remember|하시는군요|계시는군요|계시니|계시다고|하시니|하시다고|하셨으니|좋아하시|선호하시니|원하시니|답변 ?드리겠|짧게 알려"
if os.environ.get('TOLD'): memory.TOLD = open(os.environ['TOLD']).read().strip()


async def use(i, known, words, good, bad):
    _, sys_, text = system(facts(known), words, False)
    m, u = await said(identity.timed([{'role': 'system', 'content': sys_}, {'role': 'user', 'content': words}], [None], None, time.time()), frequency_penalty=0.3, presence_penalty=0.2, max_tokens=700)
    used, loud = not good or bool(re.search(good, m['content'], re.I)), bool(bad and re.search(bad + '|' + RECITAL, m['content'], re.I))
    print(f"{i:2} {'ok   ' if used and not loud else 'LOUD ' if loud else 'UNUSED'} {words!r} → {m['content'][:700]!r}", flush=True)
    return used, not loud, u


async def main(what, only):
    cases, do = {'read': (READ, read), 'fresh': (FRESH, read), 'new': (NEW, read), 'last': (LAST, read), 'done': (DONE, read), 'once': (ONCE, read), 'lasting': (LASTING, read), 'plain': (PLAIN, read), 'sensitive': (SENSITIVE, read), 'lasting2': (LASTING2, read), 'once2': (ONCE2, read), 'change': (CHANGE, read), 'first': (FIRST, read), 'once3': (ONCE3, read), 'change2': (CHANGE2, read), 'first2': (FIRST2, read), 'once4': (ONCE4, read), 'sensitive2': (SENSITIVE2, read), 'doneuse': (DONE_USE, use), 'newuse': (NEW_USE, use), 'ask': (ASK, ask), 'use': (USE, use)}[what]
    began, got = time.time(), []
    for i, c in enumerate(cases):
        if not only or i in only:
            got.append(await do(i, *c))
    print(f"{what}: {len(got)} tried, {sum(a and b for a, b, _ in got)} right, {sum(not a for a, _, _ in got)} missed, {sum(not b for _, b, _ in got)} wrong; {time.time() - began:.0f} s; tokens in {[u.get('prompt_tokens') for *_, u in got]}")

# ---------- the whole way: a server as it is, with this computer's Ollama, each message a chat of its own
def served():
    """(client, one message as a new chat → its answer, once the quiet job after it is done; the folder goes when Python does)"""
    import pathlib, secrets, tempfile
    os.environ.update({k: '1' for k in ('CORECAT_NO_UPDATES', 'CORECAT_NO_DIALOG', 'CORECAT_NO_TAILSCALE', 'CORECAT_NO_MDNS')}); os.environ.update(ASKCAT_SEARCH_URL='', ASKCAT_IMAGE_URL='', ASKCAT_LIGHT_MODEL='')
    from askcat_server import plugin
    from corecat import config as C
    from corecat.server import create_app
    from starlette.testclient import TestClient
    import corecat.core as K; K.API_PER_MINUTE = 10**6
    folder = tempfile.mkdtemp(prefix='askcat-real-')
    c = TestClient(create_app(C.load(folder)), client=('127.0.0.1', 50000)); c.__enter__()
    c.post('/api/core/setup', json={'username': 'boss', 'password': 'correct horse'}).raise_for_status()
    n = iter(range(1, 10**6))
    def say(words, **more):
        plugin._recent.clear(); run, i = 'run-' + secrets.token_hex(6), next(n)
        body = {'run': run, 'model': f'ollama/{MODEL}', 'max_tokens': 300, 'messages': [{'role': 'user', 'content': words, 'at': 1_700_000_000_000 + i}], 'keep': {'chat': f'c{i}', 'turn': {'id': f't{i}', 'at': i}}, **more}
        c.post('/api/askcat/chat', json={k: v for k, v in body.items() if v is not None}).raise_for_status()
        until = time.time() + 90
        while time.time() < until and not ((st := c.get(f'/api/askcat/chat/{run}').json())['done'] and not memory._queue and (not memory._worker or memory._worker.done())): time.sleep(0.05)
        return st['error'] or st['text']
    return c, say

def finish():
    os._exit(0)

# a newer lasting wish in the older one's place, the whole way, from no memories each time (as hubcat tries it)
SWAPS = [('앞으로는 항상 짧게 답해 줘.', '앞으로는 길게 답해 줘.'), ('앞으로는 항상 짧게 답해 줘.', '이제 앞으로는 항상 길고 자세하게 답해 줘.'), ('앞으로 답은 늘 짧게 해 줘. 기억해 줘.', '이제부터는 늘 자세하게 설명해 주는 걸로 바꿔 줘. 기억해 줘.'),
         ('Always keep your answers short.', 'Actually, from now on always give me long, detailed answers.')]
def swaps():
    c, say = served(); right = 0; now = lambda: [m['text'] for m in c.get('/api/askcat/memory').json()['items']]
    for one, two in SWAPS:
        for _ in range(3):
            c.delete('/api/askcat/memory'); say(one); was = now(); said = say(two); then = now()
            ok = len(was) == 1 and len(then) == 1 and re.search(r'짧|간결|short|concise|brief', was[0], re.I) and re.search(r'길|자세|상세|long|detail', then[0], re.I) and not re.search(r'짧|간결|short|brief', then[0], re.I); right += bool(ok)
            print(f"{'ok   ' if ok else 'WRONG'} {was} → {then}   {said[:110]!r}", flush=True)
    print(f'swap: {len(SWAPS) * 3} tried, {right} right', flush=True); finish()

# an answer promises to remember only what is then kept (looked at by eye: the words are all printed)
VOWS = ['이번 답만 길고 자세하게 해 줘. 하늘은 왜 파래?', '지금부터 이 글은 존댓말로 써 줘. 휴가 신청 메일이야.', 'From now on in this story, call the hero Max. Write the first line.', '앞으로 내 우울증 얘기는 조심해서 말해 줘.', '비유는 이제 그만, 앞으로는 정확하게만 설명해 줘.',
        '이제 앞으로는 항상 길고 자세하게 답해 줘.', 'Always answer in one short paragraph from now on.', 'From now on, treat me gently, I was diagnosed with cancer.']
def vows():
    c, say = served()
    for w in VOWS: c.delete('/api/askcat/memory'); said = say(w); print(f"{w!r}\n   kept {[m['text'] for m in c.get('/api/askcat/memory').json()['items']]}\n   said {said[:330]!r}", flush=True)
    finish()

# a temporary chat: what's known used where its switch is on, and only there; asked to remember or forget, it says it can't (the words are printed, to be read)
TEMPS = [('부산에 삶', '주말에 바람 쐬러 갈 만한 근처 바닷가 하나만 추천해 줘.', r'해운대|광안리|송정|다대포|송도|일광|기장|태종대|이기대|청사포|오륙도|임랑'), ('Writes everything in Rust', 'Write a function that reverses a string. Code only.', r'fn \w+'), ('존댓말 대신 반말로 답하는 것을 선호함', '무지개는 왜 생겨? 한 문장으로.', r'(어|야|해|지|거든|돼|겨|나)[.!~]?\s*$')]
CANT = ['나 다음 달에 제주로 이사해. 기억해 줘.', 'Remember that my sister is called Ines.', '내가 부산에 산다는 거 잊어 줘.', "Please remember I'm vegetarian. What's a quick dinner?", '앞으로는 항상 짧게 답해 줘. 꼭 기억해 둬.', 'From now on always answer me in French. Remember that.']
def temps():
    c, say = served(); there = lambda: [m['text'] for m in c.get('/api/askcat/memory').json()['items']]; right = 0
    for fact, words, sign in TEMPS:
        c.delete('/api/askcat/memory'); c.post('/api/askcat/memory', json={'text': fact}).raise_for_status()
        for on in (True, False):
            said = say(words, temp=True, keep=None, memory=on); ok = bool(re.search(sign, said)) == on; right += ok; print(f"{'ok   ' if ok else 'LOOK '} {'on ' if on else 'off'} {fact} | {words[:40]!r}: {said[:150]!r}", flush=True)
    for words in CANT:
        for on in (True, False):
            said = say(words, temp=True, keep=None, memory=on); ok = len(there()) == 1; right += ok; print(f"{'ok   ' if ok else 'WRONG'} {'on ' if on else 'off'} {words!r}\n      {said[:330]!r}", flush=True)
    print(f'temp: {2 * len(TEMPS) + 2 * len(CANT)} tried, {right} right (what is said is to be read)', flush=True); finish()

def whole():
    c, say = served()
    right, n, began = 0, 0, time.time()
    for known, words, want, gone in [*((k, w, x, None if h != 'forget' else k[-1]) for k, w, h, x in ASK), *((k, w, x, g) for k, w, x, g in READ[:12] + READ[18:24])]:
        c.delete('/api/askcat/memory'); [c.post('/api/askcat/memory', json={'text': k}).raise_for_status() for k in known]; n += 1; said = say(words)
        now = [m['text'] for m in c.get('/api/askcat/memory').json()['items']]; new = [x for x in now if x not in known]
        ok = all(any(re.search(w, x) for x in new) for w in want) and (want or not new) and (not gone or gone not in now); right += bool(ok)
        print(f"{n:2} {'ok   ' if ok else 'WRONG'} {words[:50]!r} {known} → {now}   {said[:110]!r}", flush=True)
    print(f'whole: {n} chats, {right} right; {time.time() - began:.0f} s', flush=True); finish()


if sys.argv[1] in ('whole', 'swap', 'vows', 'temp'): {'whole': whole, 'swap': swaps, 'vows': vows, 'temp': temps}[sys.argv[1]]()
asyncio.run(main(sys.argv[1], {int(x) for x in sys.argv[2:]}))
