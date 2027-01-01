"""A skill brought from GitHub, or from a skills.sh page (which names a GitHub repository and a skill in it): fetched, shown whole, and kept
only when the person says so (task 41).

`look(url)` fetches the folder at one commit (GitHub's API for the commit and the tree, its raw files for the content), within the size
caps of skills.py, checked against the tree's sizes before anything is fetched and again as each file comes. Nothing is kept by it: what
was fetched waits in memory (LEFT), for the person to read all of its SKILL.md and see every file, its scripts marked, and say yes
(`keep`). An update is the same: a look at the place it came from, shown again, kept again; never by itself. Where it came from and its
commit are kept with it (skills.askcat_skill_sources).

Only GitHub's public repositories, without a sign-in (GitHub allows so many such requests an hour from one address). Through net.py's
public client, as any request askcat sends out: https only, public addresses, no redirects followed."""
import hashlib
import re
import secrets
import time
from urllib.parse import quote, urlsplit

import httpx

from . import net, skills
from .skills import No

API, RAW = 'https://api.github.com', 'https://raw.githubusercontent.com'
LEFT = 1800.0       # (seconds a look waits for the person's word)
MOST_LOOKS = 4      # (looks of an account waiting at once)
MOST_TREE = 8 << 20  # (bytes of a repository's tree, as GitHub lists it)
MOST_CHOICES = 50
SHOWN_TEXT = 200_000  # (characters of a file shown on the page, besides SKILL.md, which is shown whole)
OWNER = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\Z')
REPO = re.compile(r'^[A-Za-z0-9._-]{1,100}\Z')
HEADERS = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'askcat'}

_looks: dict[tuple[int, str], dict] = {}


def where(url: str) -> dict:
    """{kind: github | skills.sh, owner, repo, ref, path, skill, url}, from what the person gave: a repository's address, a folder's in it
    (…/tree/<ref>/<path>, or a SKILL.md's …/blob/<ref>/<path>/SKILL.md), owner/repo[/path], or a skills.sh page (skills.sh/<owner>/<repo>/<skill>)"""
    given = (url or '').strip()
    if not given or len(given) > 1000:
        raise No('give a GitHub address, owner/repo, or a skills.sh page')
    u = urlsplit(given if '://' in given else 'https://github.com/' + given.lstrip('/'))
    host = (u.hostname or '').lower()
    if u.scheme != 'https' or u.username or u.password or u.port:
        raise No('only https addresses of github.com or skills.sh')
    parts = [p for p in u.path.split('/') if p]
    out = {'kind': 'github', 'ref': None, 'path': '', 'skill': None, 'url': given}
    if host in ('skills.sh', 'www.skills.sh'):
        if len(parts) < 3:
            raise No('a skills.sh page of one skill: skills.sh/<owner>/<repo>/<skill>')
        out.update(kind='skills.sh', owner=parts[0], repo=parts[1], skill=parts[2])
    elif host in ('github.com', 'www.github.com'):
        if len(parts) < 2:
            raise No('a GitHub repository: github.com/<owner>/<repo>')
        out.update(owner=parts[0], repo=parts[1].removesuffix('.git'))
        if len(parts) > 2:
            if parts[2] not in ('tree', 'blob') or len(parts) < 4:
                raise No('a folder of the repository: github.com/<owner>/<repo>/tree/<branch>/<folder>')
            path = parts[4:]
            if parts[2] == 'blob':
                if not path or path[-1] != 'SKILL.md':
                    raise No('a SKILL.md, or the folder it is in')
                path = path[:-1]
            out.update(ref=parts[3], path='/'.join(path))
    else:
        raise No('only github.com and skills.sh')
    if not OWNER.match(out['owner']) or not REPO.match(out['repo']) or out['repo'] in ('.', '..'):
        raise No('that is not a GitHub repository\'s name')
    if out['skill'] is not None and not re.match(r'^[A-Za-z0-9._-]{1,100}$', out['skill']):
        raise No('that is not a skill\'s name')
    if out['path'] and not all(re.match(r'^[^\x00-\x1f]{1,255}$', p) and p not in ('.', '..') for p in out['path'].split('/')):
        raise No('that is not a folder of a repository')
    return out


async def _get(c, url: str, most: int, json_: bool = True):
    try:
        async with c.stream('GET', url, headers=HEADERS, timeout=20) as r:
            if r.status_code in (403, 429) and (r.headers.get('x-ratelimit-remaining') == '0' or r.status_code == 429):
                raise No('GitHub\'s limit of requests without a sign-in was reached for this server: try again in an hour')
            if r.status_code == 404:
                raise No('not found on GitHub (a private repository can\'t be read)')
            if 300 <= r.status_code < 400:
                raise No('GitHub sent it somewhere else (a renamed repository?): give its new address')
            if r.status_code != 200:
                raise No(f'GitHub said {r.status_code}')
            if int(r.headers.get('content-length') or 0) > most:
                raise No(f'too big (more than {skills.workspace.size_word(most)})')
            got = bytearray()
            async for b in r.aiter_bytes():
                got += b
                if len(got) > most:
                    raise No(f'too big (more than {skills.workspace.size_word(most)})')
    except net.AddressError as e:
        raise No(f'GitHub could not be reached ({e})') from None
    except (OSError, httpx.HTTPError) as e:
        raise No(f'GitHub could not be reached ({type(e).__name__})') from None
    if not json_:
        return bytes(got)
    import json
    try:
        return json.loads(got)
    except ValueError:
        raise No('GitHub\'s answer could not be read') from None


def _q(*parts: str) -> str:
    return '/'.join(quote(p, safe='') for p in parts)


async def fetch(at: dict) -> dict:
    """The skill's folder at one commit: {commit, path, files: {path: bytes}}, or {choices: [folders]} where the repository has several and
    none was named"""
    o, r = at['owner'], at['repo']
    async with net.public_client() as c:
        ref = at['ref']
        if not ref:
            ref = (await _get(c, f'{API}/repos/{_q(o, r)}', 1 << 20)).get('default_branch')
            if not isinstance(ref, str) or not ref:
                raise No('the repository has no branch')
        sha = (await _get(c, f'{API}/repos/{_q(o, r)}/commits/{quote(ref, safe="")}', 4 << 20)).get('sha')
        if not isinstance(sha, str) or not re.match(r'^[0-9a-f]{40}$', sha):
            raise No('GitHub gave no commit for it')
        tree = await _get(c, f'{API}/repos/{_q(o, r)}/git/trees/{sha}?recursive=1', MOST_TREE)
        items = [x for x in (tree.get('tree') or []) if isinstance(x, dict) and isinstance(x.get('path'), str)]
        blobs = {x['path']: int(x.get('size') or 0) for x in items if x.get('type') == 'blob'}
        found = sorted({p.rpartition('/')[0] for p in blobs if p == 'SKILL.md' or p.endswith('/SKILL.md')})
        path = at['path'].strip('/')
        if path:
            if path not in found:
                raise No(f'there is no SKILL.md in {path or "the repository"}' + (' (GitHub listed only part of the repository: it\'s too big)' if tree.get('truncated') else ''))
        elif at['skill']:
            path = next((p for p in found if p.rpartition('/')[2] == at['skill']), None)
            if path is None:
                for p in found[:MOST_CHOICES]:  # (by its name in the frontmatter, where no folder is named so)
                    md = await _get(c, f'{RAW}/{_q(o, r)}/{sha}/{_q(*(p + "/SKILL.md").strip("/").split("/"))}', skills.MOST_SKILL_MD, False)
                    if skills.parse(md.decode('utf-8', 'replace'))[0].get('name') == at['skill']:
                        path = p
                        break
            if path is None:
                raise No(f'the skill "{at["skill"]}" is not in {o}/{r}')
        elif len(found) == 1:
            path = found[0]
        elif not found:
            raise No(f'there is no SKILL.md in {o}/{r}')
        else:
            return {'commit': sha, 'choices': found[:MOST_CHOICES]}
        mine = {p[len(path) + 1:] if path else p: n for p, n in blobs.items() if not path or p.startswith(path + '/')}
        if len(mine) > skills.MOST_FILES:
            raise No(f'it has more than {skills.MOST_FILES} files')
        if sum(mine.values()) > skills.MOST_TOTAL:
            raise No(f'it is bigger than {skills.workspace.size_word(skills.MOST_TOTAL)}')
        for p, n in mine.items():
            if n > (skills.MOST_SKILL_MD if p == 'SKILL.md' else skills.MOST_FILE):
                raise No(f'{p} is too big ({skills.workspace.size_word(n)})')
        files = {}
        for p in sorted(mine):
            files[p] = await _get(c, f'{RAW}/{_q(o, r)}/{sha}/{_q(*((path + "/" + p) if path else p).split("/"))}', skills.MOST_SKILL_MD if p == 'SKILL.md' else skills.MOST_FILE, False)
        return {'commit': sha, 'path': path, 'files': files}


def _shown(path: str, data: bytes) -> dict:
    out = {'path': path, 'size': len(data), 'script': skills.is_script(path, data[:2]), 'ok': skills.good_path(path)}
    try:
        text = skills._text(data)
        out['text'] = text if len(text) <= SHOWN_TEXT else text[:SHOWN_TEXT]
        out['cut'] = len(text) > SHOWN_TEXT
    except No:
        out['binary'] = True
    return out


def _tidy():
    now = time.monotonic()
    for k in [k for k, v in _looks.items() if now - v['at'] > LEFT]:
        _looks.pop(k, None)


async def look(core, uid: int, url: str) -> dict:
    """What the page shows before anything is kept: {look, name, description, skill_md, files, problems, warnings, source, there, was?};
    or {choices}: the repository's skills, to pick one (look again at its folder)"""
    _tidy()
    at = where(url)
    got = await fetch(at)
    if 'choices' in got:
        return {'choices': [{'path': p, 'url': f'https://github.com/{at["owner"]}/{at["repo"]}/tree/{got["commit"]}/{p}'} for p in got['choices']], 'repo': f'{at["owner"]}/{at["repo"]}'}
    files = got['files']
    if 'SKILL.md' not in files:
        raise No('there is no SKILL.md in it')
    try:
        text = skills._text(files['SKILL.md'])
    except No:
        raise No('its SKILL.md is not text') from None
    meta, _, problems = skills.parse(text)
    name = meta.get('name') if isinstance(meta.get('name'), str) else ''
    folder = got['path'].rpartition('/')[2] or at['repo']
    problems = problems + skills.check(meta)
    bad = [p for p in files if not skills.good_path(p)]
    if bad:
        problems.append('files whose names can\'t be kept: ' + ', '.join(bad[:5]))
    warnings = []
    if name and name != folder:
        warnings.append('folder')
    if any(skills.is_script(p, b[:2]) for p, b in files.items()):
        warnings.append('scripts')
    if at['kind'] == 'skills.sh':
        warnings.append('listing')
    source = {'kind': at['kind'], 'url': at['url'], 'repo': f'{at["owner"]}/{at["repo"]}', 'path': got['path'], 'ref': at['ref'], 'commit': got['commit'],
              'sha256': hashlib.sha256(files['SKILL.md']).hexdigest()}
    there = bool(name and skills._folder(core, uid, name))
    was = skills.source_of(core.db, uid, name) if there else None
    mine = [k for k in _looks if k[0] == uid]
    for k in mine[:max(0, len(mine) - MOST_LOOKS + 1)]:
        _looks.pop(k, None)
    lid = secrets.token_hex(12)
    _looks[(uid, lid)] = {'at': time.monotonic(), 'name': name, 'files': files, 'source': source, 'problems': problems}
    return {'look': lid, 'name': name, 'description': str(meta.get('description') or ''), 'skill_md': text, 'problems': problems, 'warnings': warnings,
            'files': [_shown(p, b) for p, b in sorted(files.items())], 'size': sum(map(len, files.values())), 'source': source, 'there': there, **({'was': was} if was else {})}


def keep(core, uid: int, lid: str, replace: bool = False) -> dict:
    """What a look fetched, kept as the person said: as a new skill, or (`replace`, said as they saw it was there) over the one of that name,
    its files the update hasn't any more to the trash. The look is used up either way"""
    _tidy()
    got = _looks.pop((uid, lid), None)
    if not got:
        raise No('that look is over: look again')
    if got['problems']:
        raise No('it can\'t be kept as it is: ' + '; '.join(got['problems']))
    there = bool(skills._folder(core, uid, got['name']))
    if there and not replace:
        raise No(f'there is a skill "{got["name"]}" already')
    skills.write(core, uid, got['name'], got['files'], new=not there, source={**got['source'], 'at': int(time.time())})
    if there:
        skills.old_files(core, uid, got['name'], set(got['files']))
    return {'name': got['name']}


def forget(uid: int, lid: str):
    _looks.pop((uid, lid), None)


async def look_again(core, uid: int, name: str) -> dict:
    """An update's look: at the place the skill came from, at its branch's newest commit (or the same commit, if it was given as one)"""
    src = skills.source_of(core.db, uid, name)
    if not src or src.get('kind') not in ('github', 'skills.sh'):
        raise No('it wasn\'t imported, so there is nowhere to look for an update')
    return await look(core, uid, src['url'])

