"""askcat's table of the server's config.toml ([askcat]), as the admin edits it from Server settings: only that table is shown and
written; the rest of the file stays as it was, byte for byte. A copy of the file as it was is kept beside it first (config.toml.bak),
and the new file written whole and put in its place at once (no half-written file, ever).

What each key is, and whether it takes effect at once or once the server has started again, is in KEYS. Keys askcat doesn't know, or
values that aren't right, are refused with a plain reason (nothing written)."""
import json
import os
import re
import shutil
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlsplit


def _url(v):
    if not isinstance(v, str):
        return 'an address in quotes, such as "http://127.0.0.1:11434"'
    u = urlsplit(v.strip())
    if u.scheme not in ('http', 'https') or not u.hostname or u.username or u.password or u.query or u.fragment:
        return 'an http:// or https:// address, such as "http://127.0.0.1:11434"'
    return None


# key -> (what's wrong with a value, or None; whether a change needs the server started again)
def _model_id(v):
    if v == '':
        return None
    return None if isinstance(v, str) and len(v) <= 120 and not any(x.isspace() for x in v) else 'a model the server\'s Ollama has, in quotes, such as "qwen3.5:0.8b"'


def _name(v):
    return None if isinstance(v, str) and len(v) <= 80 else 'a name in quotes, up to 80 characters'


def _url_or_none(v):
    return None if v == '' else _url(v)


def _context(v):
    return None if isinstance(v, int) and not isinstance(v, bool) and (v == 0 or 2048 <= v <= 1_048_576) else 'a number of tokens, such as 32768 (0: askcat picks)'


def _at_once(v):
    return None if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 16 else 'how many answers a model writes at the same time, 1 to 16'


def _gpu_most(v):
    return None if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 16 else 'how many GPUs one program may ask for, 1 to 16'


def _gpu_floor(v):
    return None if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1 << 20 else 'megabytes of GPU memory, such as 1024'


def _gpu_wait(v):
    return None if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 3600 else 'seconds, 0 to 3600'


def _chatgpt_signin(v):
    return None if v in ('off', 'admin', 'all') else '"off", "admin" (the server\'s admins only) or "all"'


def _import_most(v):
    return None if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 1 << 20 else 'megabytes, such as 2048'


KEYS = {
    'ollama_url': (_url, False),        # (read afresh each time it's used: plugin.ollama_url)
    'image_url': (_url_or_none, False),  # (the server's own image server, sd-server; "": none. Read afresh: plugin.image_url)
    'search_url': (_url_or_none, False),  # (SearXNG, for searching the web: "http://127.0.0.1:8080"; "": none. Read afresh: plugin.search_url)
    'light_model': (_model_id, False),   # (a small model of the server's own for chats' names, follow-ups, milestones: "qwen3.5:0.8b"; "": none)
    'context': (_context, False),        # (how much the server's own models read at once, in tokens: plugin.context_of; 0: askcat picks)
    'at_once': (_at_once, False),        # (how many requests a model of the server's Ollama answers at the same time: as many as Ollama's own OLLAMA_NUM_PARALLEL)
    'gpu_most': (_gpu_most, False),      # (how many GPUs one program may ask for at once: gpu.py; 1)
    'gpu_floor': (_gpu_floor, False),    # (MB of the GPU's memory that must be free for a program to start on it, so that the models keep theirs: gpu.py; 1024)
    'gpu_wait': (_gpu_wait, False),      # (seconds a program waits for another's to end on the GPU, before it's refused; 120)
    'import_most': (_import_most, False),
    'chatgpt_signin': (_chatgpt_signin, False),  # (who may sign in with ChatGPT to use their own plan: chatgpt.py; "admin" until OpenAI has answered about servers run for others)  # (MB: the largest export of another service's chats that's read: importer.py; 2048)
    'image_model_name': (_name, False),        # (what its model is called, when sd-server doesn't say: "FLUX.2 klein 4B")
}
HEADER = re.compile(r'^\s*\[\s*askcat\s*\]\s*(#.*)?$')
TABLE = re.compile(r'^\s*\[')


class SettingsError(ValueError):
    pass


def path_of(data_dir) -> Path:
    return Path(data_dir) / 'config.toml'


def _span(lines: list[str]):
    """(first, end) of the [askcat] table's lines after its header (None if there's none)"""
    for i, line in enumerate(lines):
        if HEADER.match(line):
            end = next((j for j in range(i + 1, len(lines)) if TABLE.match(lines[j])), len(lines))
            return i + 1, end
    return None


def read(data_dir) -> str:
    """The [askcat] table's text (without its header), as it is in the file"""
    p = path_of(data_dir)
    if not p.exists():
        return ''
    lines = p.read_text(encoding='utf-8').splitlines(keepends=True)
    span = _span(lines)
    return ''.join(lines[span[0]:span[1]]).strip('\n') + '\n' if span else ''


def parse(text: str) -> dict:
    """The table's values, checked: SettingsError with a plain reason"""
    if len(text) > 8192:
        raise SettingsError('too long')
    for n, line in enumerate(text.splitlines(), 1):
        if TABLE.match(line):
            raise SettingsError(f'line {n}: only askcat\'s own settings go here, no [tables]')
    try:
        values = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise SettingsError(f'not TOML: {e}') from None
    for key, value in values.items():
        if key not in KEYS:
            raise SettingsError(f'{key}: not one of askcat\'s settings ({", ".join(KEYS)})')
        wrong = KEYS[key][0](value)
        if wrong:
            raise SettingsError(f'{key}: {wrong}')
    return values


def write(data_dir, text: str) -> dict:
    """The [askcat] table made `text` (checked first); the file as it was kept as config.toml.bak. What changed, and whether any of it
    waits for the server to start again: {changed: [...], restart: bool}"""
    new = parse(text)
    p = path_of(data_dir)
    raw = p.read_bytes() if p.exists() else b''
    old_text = raw.decode('utf-8')
    try:
        old = tomllib.loads(old_text).get('askcat') or {}
    except tomllib.TOMLDecodeError:
        old = {}
    lines = old_text.splitlines(keepends=True)
    body = text.strip('\n')
    body = (body + '\n') if body else ''
    span = _span(lines)
    if span:
        out = ''.join(lines[:span[0]]) + body + ('\n' if span[1] < len(lines) and body else '') + ''.join(lines[span[1]:])
    else:
        sep = '' if not old_text or old_text.endswith('\n\n') else ('\n' if old_text.endswith('\n') else '\n\n')
        out = old_text + sep + '[askcat]\n' + body
    try:
        tomllib.loads(out)
    except tomllib.TOMLDecodeError as e:
        raise SettingsError(f'the file would not be TOML: {e}') from None
    if p.exists():
        shutil.copy2(p, p.with_name(p.name + '.bak'))
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.config.', suffix='.toml', dir=p.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(out.encode('utf-8'))
            f.flush()
            os.fsync(f.fileno())
        if p.exists():
            shutil.copymode(p, tmp)
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    changed = sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))
    return {'changed': changed, 'restart': any(KEYS[k][1] for k in changed if k in KEYS)}


def set_key(data_dir, key: str, value) -> dict:
    """One key of [askcat] set (its line changed, or one added), the rest of the table as it was; as `write`"""
    text = read(data_dir)
    line = f'{key} = {json.dumps(value)}'
    lines, found = text.splitlines(), False
    for i, x in enumerate(lines):
        if re.match(rf'^\s*{re.escape(key)}\s*=', x):
            lines[i], found = line, True
    if not found:
        lines.append(line)
    return write(data_dir, '\n'.join(lines) + '\n')
