"""Models to get for the server's Ollama, found where they're published: Ollama's library (ollama.com, read from its pages: it has no
API for search) and Hugging Face (its API; GGUF files only, which Ollama pulls as hf.co/<repo>:<quant>). Only the admin searches and
gets them; askcat asks those sites from the server (public https only, as every provider: net.py).

Each found model comes with its variants: what Ollama pulls, its size, and whether it fits this server (its GPU's memory, else its
memory: a model's file and about a fifth more for what it works with).

Before one is opened, its row says the best any of its variants does here (best: 'gpu', 'ram', 'no', 'none' when it has nothing to
pull, '' unknown), asked for the found ones together after they're shown (bests), so a search answers as fast as before.

Each source is asked by itself (the page asks them at the same time, and shows whichever answers first); SOURCES is all there is to add
another. What was found is kept a short while, the popular ones some hours."""
import asyncio
import html
import os
import re
import shutil
import subprocess
import time

import httpx

from . import net

OLLAMA = 'https://ollama.com'
HF = 'https://huggingface.co'
TIMEOUT = httpx.Timeout(15.0)
QUANT = re.compile(r'(?i)(?:^|[-_.])((?:i?q\d(?:_[a-z0-9]+)*)|bf16|f16|f32)(?=\.gguf$)')


class LibraryError(Exception):
    pass


async def _get(client, url, **kw):
    try:
        r = await client.get(url, timeout=TIMEOUT, **kw)
    except httpx.HTTPError as e:
        raise LibraryError(f'{url.split("/")[2]} could not be reached: {type(e).__name__}') from None
    if r.status_code >= 400:
        raise LibraryError(f'{url.split("/")[2]} said {r.status_code}')
    return r


def _json(r) -> list:
    try:
        got = r.json()
    except ValueError:
        got = None
    if not isinstance(got, list):
        raise LibraryError(f'{r.request.url.host} said something askcat can\'t read')
    return got


def _size(text: str) -> int:
    m = re.match(r'([\d.]+)\s*([KMGT]?)B', text.strip())
    if not m:
        return 0
    return int(float(m.group(1)) * {'': 1, 'K': 1e3, 'M': 1e6, 'G': 1e9, 'T': 1e12}[m.group(2)])


# ---------- Ollama's library ----------

async def ollama_search(client, q: str) -> list[dict]:
    page = (await _get(client, f'{OLLAMA}/search', params={'q': q})).text
    out = []
    for m in re.finditer(r'<a href="/library/([a-z0-9._-]+)" class="group[^"]*">([\s\S]*?)</a>', page):
        name, body = m.group(1), m.group(2)
        desc = re.search(r'<p[^>]*>([\s\S]*?)</p>', body)
        pulls = re.search(r'title="([\d,]+) downloads"', body)
        if NO_CHAT.search(name) or 'embedding' in _labels(body):
            continue
        out.append({'source': 'ollama', 'id': name, 'name': name, 'description': html.unescape(re.sub(r'\s+', ' ', desc.group(1))).strip() if desc else '',
                    'downloads': int(pulls.group(1).replace(',', '')) if pulls else None, 'license': None, 'gated': False})
    return out[:20]


def _labels(body: str) -> list[str]:
    """What a page of the library says a model can do (vision, tools, thinking, embedding): its little labels"""
    return [x.strip() for x in re.findall(r'<span[^>]*text-indigo-600[^>]*>([^<]+)</span>', body)]


# (models that don't chat, by their names, where nothing else says so)
NO_CHAT = re.compile(r'(?i)(embed|rerank|(^|[-_/])bge[-_]|minilm)')
POPULAR = 5


async def ollama_popular(client) -> list[dict]:
    """The models pulled most from Ollama's library, in its own order, those that chat; each with its size as it's pulled by its name
    alone. Its page read another way than it's made (no figures, or not from the most down): nothing, rather than an order made up"""
    page = (await _get(client, f'{OLLAMA}/library', params={'sort': 'popular'})).text
    all_ = []
    for m in re.finditer(r'<a href="/library/([a-z0-9._-]+)" class="group[^"]*">([\s\S]*?)</a>', page):
        name, body = m.group(1), m.group(2)
        pulls = re.search(r'<span[^>]*>\s*([\d.]+)([KMB]?)\s*</span>\s*<span[^>]*>(?:&nbsp;|\s)*Pulls', body)
        desc = re.search(r'<p[^>]*>([\s\S]*?)</p>', body)
        all_.append({'source': 'ollama', 'id': name, 'name': name, 'description': html.unescape(re.sub(r'\s+', ' ', desc.group(1))).strip() if desc else '',
                     'downloads': round(float(pulls.group(1)) * {'': 1, 'K': 1e3, 'M': 1e6, 'B': 1e9}[pulls.group(2)]) if pulls else None, 'license': None, 'gated': False,
                     'chats': not NO_CHAT.search(name) and 'embedding' not in _labels(body)})
    figures = [m['downloads'] for m in all_[:20]]
    if not figures or None in figures or figures != sorted(figures, reverse=True):
        raise LibraryError('ollama.com gave no order by popularity')
    top = [{k: v for k, v in m.items() if k != 'chats'} for m in all_ if m['chats']][:POPULAR]

    async def size(m):
        try:
            got = await _variants(client, 'ollama', m['id'])
        except LibraryError:
            return 0
        return next((v['size'] for v in got if v['label'] == 'latest'), 0)
    return [{**m, 'rank': i + 1, 'size': s} for i, (m, s) in enumerate(zip(top, await asyncio.gather(*map(size, top))))]


async def ollama_variants(client, name: str) -> list[dict]:
    if not re.fullmatch(r'[a-z0-9._-]+', name):
        raise LibraryError('not a model of Ollama\'s library')
    page = (await _get(client, f'{OLLAMA}/library/{name}/tags')).text
    seen, out = set(), []
    for m in re.finditer(r'href="/library/([a-z0-9._-]+:[a-z0-9._-]+)" class="md:hidden[\s\S]*?</span>\s*•\s*([\d.]+\s*[KMGT]?B)\s*•', page):
        tag, size = m.group(1), _size(m.group(2))
        if tag in seen:
            continue
        seen.add(tag)
        out.append({'pull': tag, 'label': tag.split(':', 1)[1], 'size': size})
    return out


# ---------- Hugging Face ----------

async def hf_search(client, q: str) -> list[dict]:
    data = _json(await _get(client, f'{HF}/api/models', params={'search': q, 'filter': 'gguf', 'sort': 'downloads', 'limit': 20}))
    return [{'source': 'hf', 'id': m['id'], 'name': m['id'], 'description': m.get('pipeline_tag') or '', 'downloads': m.get('downloads'),
             'license': next((t[8:] for t in m.get('tags', []) if t.startswith('license:')), None), 'gated': bool(m.get('gated'))}
            for m in data if isinstance(m, dict) and m.get('id') and not NO_CHAT.search(m['id']) and m.get('pipeline_tag') not in ('feature-extraction', 'sentence-similarity', 'text-ranking')]


async def hf_variants(client, repo: str) -> list[dict]:
    if not re.fullmatch(r'[A-Za-z0-9._-]+/[A-Za-z0-9._-]+', repo):
        raise LibraryError('not a Hugging Face model')
    tree = _json(await _get(client, f'{HF}/api/models/{repo}/tree/main'))
    out = {}
    for f in tree:
        path = f.get('path', '')
        if not path.lower().endswith('.gguf') or re.search(r'-\d{5}-of-\d{5}\.gguf$', path) or 'mmproj' in path.lower():
            continue  # (a model split in parts, or a vision projector: not pulled as one)
        m = QUANT.search(path)
        if not m:
            continue
        quant = m.group(1).upper()
        out.setdefault(quant, {'pull': f'hf.co/{repo}:{quant}', 'label': quant, 'size': int(f.get('size') or 0)})
    return sorted(out.values(), key=lambda v: v['size'])


# ---------- this server ----------

def memory() -> dict:
    """{ram, vram} in bytes (vram 0: no NVIDIA GPU seen)"""
    try:
        ram = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES')
    except (ValueError, OSError, AttributeError):
        ram = 0
    vram = 0
    if shutil.which('nvidia-smi'):
        try:
            out = subprocess.run(['nvidia-smi', '--query-gpu=memory.total', '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=5).stdout
            vram = max((int(x) for x in out.split() if x.isdigit()), default=0) * 1024 * 1024
        except (OSError, subprocess.SubprocessError):
            vram = 0
    return {'ram': ram, 'vram': vram}


def fit(size: int, mem: dict) -> str:
    """'gpu': fits the GPU; 'ram': in memory (slower); 'no': too big for this server ('' unknown)"""
    if not size:
        return ''
    need = size * 1.2
    if mem['vram'] and need <= mem['vram']:
        return 'gpu'
    if mem['ram'] and need <= mem['ram'] * 0.8:
        return 'ram'
    return 'no' if mem['ram'] else ''


# where models are found: how each is searched, and what there is of one to pull
SOURCES = {'ollama': (ollama_search, ollama_variants), 'hf': (hf_search, hf_variants)}
KEPT, KEPT_POPULAR, KEPT_MOST = 600.0, 6 * 3600.0, 200  # (seconds; searches kept)
_found: dict[tuple[str, str], tuple[float, list]] = {}
_variants_kept: dict[tuple[str, str], tuple[float, list]] = {}  # ((source, id): when, its variants)
_popular: list = [0.0, []]  # (when, what)
_asking = asyncio.Lock()


async def search(source: str, q: str) -> list[dict]:
    key, now = (source, q.lower()), time.monotonic()
    hit = _found.get(key)
    if hit and now - hit[0] < KEPT:
        return hit[1]
    async with net.public_client() as c:
        got = await SOURCES[source][0](c, q)
    _found.pop(key, None)
    while len(_found) >= KEPT_MOST:
        _found.pop(next(iter(_found)))
    _found[key] = (now, got)
    return got


async def popular() -> list[dict]:
    """The most popular models, with whether each fits here (its size and fit: as it's pulled by its name alone; best: of all its
    variants). The source away: the list as it was last, or none (asked again in a minute)"""
    async with _asking:
        if time.monotonic() - _popular[0] > KEPT_POPULAR or not _popular[0]:
            try:
                async with net.public_client() as c:
                    _popular[1] = await ollama_popular(c)
                _popular[0] = time.monotonic()
            except LibraryError:
                _popular[0] = time.monotonic() - KEPT_POPULAR + 60
    mem = await asyncio.to_thread(memory)
    best = await bests('ollama', [m['id'] for m in _popular[1]], mem)
    return [{**m, 'fit': fit(m['size'], mem), 'best': best.get(m['id'], '')} for m in _popular[1]]


async def _variants(client, source: str, id: str) -> list[dict]:
    """A model's variants as its source says (kept as long as a search; a source that fails isn't kept)"""
    key, now = (source, id), time.monotonic()
    hit = _variants_kept.get(key)
    if hit and now - hit[0] < KEPT:
        return hit[1]
    got = await SOURCES[source][1](client, id)
    _variants_kept.pop(key, None)
    while len(_variants_kept) >= KEPT_MOST:
        _variants_kept.pop(next(iter(_variants_kept)))
    _variants_kept[key] = (now, got)
    return got


async def variants(source: str, id: str) -> list[dict]:
    mem = await asyncio.to_thread(memory)
    async with net.public_client() as c:
        got = await _variants(c, source, id)
    return [{**v, 'fit': fit(v['size'], mem)} for v in got]


def best(got: list[dict], mem: dict) -> str:
    """The best any variant does here: 'gpu', then 'ram'; 'no' when every one is too big; 'none' when there's nothing to pull; '' when
    some can't be told (their size unknown) and none fits"""
    if not got:
        return 'none'
    fits = {fit(v['size'], mem) for v in got}
    return 'gpu' if 'gpu' in fits else 'ram' if 'ram' in fits else 'no' if fits == {'no'} else ''


BESTS_MOST, BESTS_AT_ONCE = 20, 4  # (models asked of in one go; their sources asked at the same time)


async def bests(source: str, ids: list[str], mem: dict | None = None) -> dict[str, str]:
    """Each model's best (above), a few asked at a time; one whose variants couldn't be had: '' (unknown, not 'no')"""
    mem = mem or await asyncio.to_thread(memory)
    ids = list(dict.fromkeys(ids))[:BESTS_MOST]
    room = asyncio.Semaphore(BESTS_AT_ONCE)
    async with net.public_client() as c:
        async def one(id):
            async with room:
                try:
                    return best(await _variants(c, source, id), mem)
                except LibraryError:
                    return ''
        return dict(zip(ids, await asyncio.gather(*map(one, ids))))
