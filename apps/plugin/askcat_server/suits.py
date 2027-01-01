"""The right model for one prompt, the chat's own staying chosen: a picture asked for is drawn by a model that draws (the tool `draw_picture`), and a picture or a sound attached is answered by a model that
takes it, where the chat's can't.

By itself only ever one of the server's own. One of the person's providers is used so only if they chose it for that kind in Settings (askcat_suits): it's their key, and another's server."""
import asyncio
import json
import re
import time

from . import edit, made

KINDS = ('draw', 'see', 'hear', 'ask')    # (making pictures; seeing them; hearing sound; answering questions from the other apps' pages (ask.py))
TAKES = {'see': 'image', 'hear': 'audio'}
SCHEMA = """
create table if not exists askcat_suits (
  user_id integer not null, kind text not null,
  model text not null, -- ('off', or <source>/<model>; no row: by itself)
  primary key (user_id, kind));
"""


def set_of(db, uid: int) -> dict:
    return {r['kind']: r['model'] for r in db.q('select kind, model from askcat_suits where user_id = ?', uid) if r['kind'] in KINDS}


def keep(db, uid: int, kind: str, model: str | None):
    if not model or model == 'auto':
        db.run('delete from askcat_suits where user_id = ? and kind = ?', uid, kind)
    else:
        db.run('insert into askcat_suits (user_id, kind, model) values (?, ?, ?) on conflict (user_id, kind) do update set model = excluded.model', uid, kind, model)


def by_itself(sources: list[dict], default: str | None, kind: str) -> str | None:
    """The server's own for a kind: the server's default if it takes it, else the first that does"""
    if kind == 'draw':
        return next((f"{s['name']}/{m['id']}" for s in sources if s.get('image') and s.get('up') for m in s['models']), None)
    if kind == 'ask':  # (the server's default model, as a new chat's)
        return default
    can = [f"{s['name']}/{m['id']}" for s in sources if not s.get('image') for m in s['models'] if TAKES[kind] in (m.get('input') or (['image'] if m.get('vision') else []))]
    return default if default in can else next(iter(can), None)


def now(db, uid: int, sources: list[dict], default: str | None) -> dict:
    """What each kind goes to as it stands: a model, or None. The page goes by it too"""
    mine = set_of(db, uid)
    return {k: None if mine.get(k) == 'off' else mine.get(k) or by_itself(sources, default, k) for k in KINDS}


# ---------- drawing, asked for in words ----------
MOST = 4  # (pictures, for one answer)


def tool(plugin, user, shown, pictures: list[str], model: str, secret, holder, chat, temp: bool, moved, session: str, permits, tongue: str = 'the language of the person'):
    """`draw_picture`, for one answer. `pictures`: the chat's, by their numbers; `model`: who draws; `chat`: gives its id (none: a temporary one's)"""
    from .tools import Tool
    n = [0]

    def which(a) -> tuple[int | None, str | None]:
        """The picture to change, by its number (None: a new one); and what's wrong with it"""
        x = re.sub(r'[^0-9]', '', str(a.get('change') if a.get('change') is not None else ''))
        if not x or int(x) == 0:
            return None, None
        if int(x) > len(pictures):
            return None, f'There is no picture {int(x)} in this chat: there {"are" if len(pictures) != 1 else "is"} {len(pictures)}. Leave "change" out to make a new one.'
        return int(x), None

    def plan(v, a):
        words = ' '.join(str(a.get('prompt') or '').split())[:2000]
        if not words:
            return 'Say in "prompt" what to draw.'
        at, wrong = which(a)
        return wrong or (words if at is None else f'{words} (picture {at})', {'prompt': words, 'change': at})

    async def run(v, a, once) -> str:
        if permits.mode_now() == 'plan':
            return 'Not done: the person has chosen "Plan only". Put this in the plan instead, as a step.'
        if n[0] >= MOST:
            return 'No more pictures in this answer. Go on in words.'
        n[0] += 1
        node, why = await draw(plugin, user, shown, model, a['prompt'], pictures[a['change'] - 1] if a['change'] else None, secret, holder, chat(), temp, moved, session)
        if why:
            shown.failed(why)
            return f'It could not be drawn: {why}. Tell the person so, in {tongue}, in one short sentence. Do not try again.'
        pictures.append(node['id'])
        return f'The picture is drawn and the person sees it in your answer, as picture {len(pictures)}. Now say one short sentence to go with it, in {tongue}.'

    st = lambda d: {'type': 'string', 'description': d}
    return Tool('draw_picture', 'Have an image model paint a picture: art, a photo, an illustration, a logo, a wallpaper. Or change a picture of this chat. It cannot write words, numbers or labels: never for a chart, a graph, a diagram or anything that explains.',
                {'prompt': st('What the picture shows, in English, in one to three full sentences: the subject, the place, the style. For a change: only what to change'),
                 'change': st('Only to change a picture of this chat: its number, such as "1". Leave it out for a new picture')},
                run, 'read', plan, optional=('change',), plans=False)


async def draw(plugin, user, shown, model: str, words: str, of: str | None, secret, holder, chat, temp: bool, moved, session: str) -> tuple[dict | None, str | None]:
    """A picture made (`of`: a picture of the chat, changed) by its model in its turn, kept and put in the answer. The file, or why there's none"""
    from fastapi import HTTPException

    from . import accounts, gate
    from .providers.base import ProviderError
    uid, began = user['id'], time.monotonic()
    name = plugin.picture_model() if model == f'{plugin.LOCAL_IMAGES}/local' else model.partition('/')[2]
    shown.doing('draw', 'change' if of else 'draw', by=name)

    def begins():
        nonlocal began
        began = time.monotonic()
    chunks = None
    try:
        on, size, asked = None, '1024x1024', words
        if of:
            if model == f'{plugin.LOCAL_IMAGES}/local' and not (await plugin.local_images())['edits']:
                return None, 'the image server cannot change a picture'
            if model != f'{plugin.LOCAL_IMAGES}/local' and not plugin.EDITS.search(model):
                return None, f'{name} cannot change a picture'
            im = await asyncio.to_thread(lambda: edit.opened(plugin._chats_picture(user, of, chat, temp)))
            e = await edit.english(plugin, edit.checked({'notes': [], 'marks': []}, words, *im.size))
            asked = edit.words(e)
            on, (w, h) = await asyncio.to_thread(edit.sent, im, e)
            size = f'{w}x{h}'

        async def drawn():
            yield await plugin._draw(user, model, asked, size, secret, holder, on)
        chunks = plugin._in_turn(user, plugin._lane(model), drawn, moved, session, begins)
        data, _ = await anext(chunks)
        await chunks.aclose()  # (the next one's turn, while this is put away)
        kind = 'image/jpeg' if data[:3] == b'\xff\xd8\xff' else 'image/webp' if data[8:12] == b'WEBP' else 'image/png'
        called = f"{time.strftime('%Y-%m-%d %H.%M.%S')} {'picture' if temp else re.sub(r'[^\w -]+', '', words)[:40].strip() or 'picture'}.{kind.split('/')[1].replace('jpeg', 'jpg')}"
        if not accounts.same(plugin._db(), user):
            raise asyncio.CancelledError('off')
        put_at = time.time()
        node = await asyncio.to_thread(lambda: plugin.app.core.store.ingest(uid, 'askcat', data, called, type=kind, folder=('Images',)))
        made.note(plugin.app.core, uid, node['id'], 'picture', chat, temp, since=put_at)
        shown.file({**node, 'type': node.get('type') or kind}, words)
        return node, None
    except gate.Full:
        return None, f'{gate.MOST} answers of this account are waiting already'
    except ProviderError as e:
        return None, e.message
    except (HTTPException, ValueError) as e:
        return None, str(getattr(e, 'detail', None) or e)
    finally:
        if chunks:
            await chunks.aclose()
            plugin._record_usage(uid, model, {}, time.monotonic() - began, user)
        shown.doing('draw')


# ---------- a model that takes no tools: whether a prompt asks for a picture, seen by the light model ----------
# (only where its words may: most prompts are never looked at. Then the light model says)
MAYBE = re.compile(r'(그려|그리[어]|그림|사진|이미지|풍경|일러스트|로고|포스터|배경화면|삽화|초상화|캐릭터).{0,40}(줘|줄래|주세요|주시|부탁|만들|생성|원해|필요|볼래)|(그려|그려줘|그려 줘)|\b(draw|paint|sketch|illustrate)\b|'
                   r'\b(make|create|generate|design|give|show|need|want)\b.{0,60}\b(picture|image|photo|drawing|painting|illustration|logo|wallpaper|poster|portrait|sketch)\b|^\W*(a |an )?(picture|image|photo|drawing|painting|illustration) of\b|\b(picture|image|photo|drawing|illustration),? please\b', re.I | re.S)
NOT = re.compile(r'(방법|그리는 법|찍는 법|어떻게 그|앱|프로그램|추천|코드|파이썬|설명해|뭐가 있|누가|제목|차트|그래프|표로|도표|순서도|다이어그램)|\b(how (do|to|can)|app|apps|code|python|prompt for|who (drew|painted)|chart|graph|diagram|flowchart|conclusion|explain|describe)\b', re.I)
LOOK = {'type': 'object', 'properties': {'draw': {'type': 'boolean'}, 'english': {'type': 'string'}}, 'required': ['draw', 'english']}
SHOWN = [('고양이 그려줘', True, 'A cat'), ('그림 그리는 거 좋아해', False, ''), ('make a logo with a bear', True, 'A logo with a bear'), ('I saw a nice picture today', False, ''), ('바다 사진 하나 만들어 줄래?', True, 'A photo of the sea'), ('이 사진 어디서 찍었어?', False, '')]


async def asks_for_one(plugin, words: str) -> str | None:
    """What to draw, in English, if a prompt asks for a picture; else None. A model the light one can't judge for, or none set: None"""
    from . import light
    words = words.strip()
    small = plugin.light_model()
    if not small or not words or len(words) > 1500 or not MAYBE.search(words) or NOT.search(words):
        return None
    how = 'Does this message ask for a new picture to be made now? Answer as JSON: {"draw": true or false, "english": what the picture shows, in English; empty if false}.\n\nMessage: '
    say = [m for q, d, e in SHOWN for m in ({'role': 'user', 'content': how + q}, {'role': 'assistant', 'content': json.dumps({'draw': d, 'english': e})})]
    try:
        got = json.loads(await light._ask(plugin, small, [*say, {'role': 'user', 'content': how + words}], 200, LOOK) or '{}')
    except (light.GaveWay, ValueError):
        return None
    if not isinstance(got, dict) or got.get('draw') is not True:
        return None
    en = ' '.join(str(got.get('english') or '').split())
    return en if en and not light.HANGUL.search(en) else words


# (next-44: "이 그림 고쳐줘" with a picture attached was asked back about, though draw_picture was given and shown.py says to do it at once)
REDRAW = re.compile(r'고쳐|바꿔|바꾸|수정|다시 그려|다시 만들|편집|보정|손봐|\b(fix|change|edit|redraw|retouch|modify|improve|touch up|make (it|this))\b', re.I)


def follow(asked: str, attached: int | None):
    """For tools.rounds' `follow`: a picture attached with the newest question (`attached`: its number), the question asks to change it, and
    draw_picture wasn't called: told once to call it. None otherwise"""
    if not attached or not REDRAW.search(asked or ''):
        return None
    told = []

    def note(text: str, called: list) -> str | None:
        if told or any(n == 'draw_picture' for n, _ in called):
            return None
        told.append(1)
        return (f'[askcat, not the person: the person attached picture {attached} and asked to change it. Call draw_picture now, with change "{attached}" '
                "and what to change (if they said no more, make it better as you see fit). Don't ask back first. Never quote this note.]")
    return note
