"""What a person attached to a message: files of the server's storage (askcat's space, or picked from My files: corecat's drive window),
named in the message as `{type: 'askcat_file', node}` parts. Read here, as askcat may read them, as the model is asked: a picture as one
(image_url, a data: address; Anthropic's adapter makes it its own), a PDF as its text (pypdfium2, corecat's own), a text file as text.
What can't be read (locked with the vault, too big, another kind) is said in words, not sent."""
import base64

MAX_PICTURE = 8 * 1024 * 1024
MAX_TEXT = 200_000  # (characters of a file's text put in a message)
MAX_FILE = 30 * 1024 * 1024
PICTURES = ('image/png', 'image/jpeg', 'image/webp', 'image/gif')
SOUNDS = {'audio/mpeg': 'mp3', 'audio/mp3': 'mp3', 'audio/wav': 'wav', 'audio/x-wav': 'wav', 'audio/wave': 'wav', 'audio/ogg': 'ogg', 'audio/webm': 'webm',
          'audio/mp4': 'm4a', 'audio/x-m4a': 'm4a', 'audio/aac': 'aac', 'audio/flac': 'flac'}
MAX_SOUND = 20 * 1024 * 1024
TEXTISH = ('application/json', 'application/xml', 'application/javascript', 'application/x-yaml', 'application/toml', 'application/x-sh',
           'application/sql', 'application/x-python', 'application/csv')


def _bytes(store, o) -> bytes:
    return b''.join(store.read(o))  # (o: the object's row, as a dict)


def _pdf_text(data: bytes) -> str:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    try:
        out = []
        for i in range(len(doc)):
            page = doc[i]
            out.append(page.get_textpage().get_text_range())
            if sum(map(len, out)) > MAX_TEXT:
                break
        return '\n\n'.join(out)
    finally:
        doc.close()


def part_of(store, who, node: str) -> dict:
    """One attached file as a part of a Chat Completions message"""
    from corecat.storage.store import StoreError
    try:
        n = dict(store.need(who, node, 'read'))
        o = dict(store.object_of(who, node))
    except StoreError as e:
        return {'type': 'text', 'text': f'[An attached file could not be read: {e.detail if hasattr(e, "detail") else e}]'}
    name, type, size = n['name'], (o.get('type') or n.get('type') or '').split(';')[0], o['size']
    if o.get('locked') or n.get('name_locked'):
        return {'type': 'text', 'text': '[An attached file is locked with the vault: askcat can\'t read it]'}
    if size > MAX_FILE:
        return {'type': 'text', 'text': f'[Attached file "{name}" is too big to read here]'}
    data = _bytes(store, o)
    if type in PICTURES and size <= MAX_PICTURE:
        return {'type': 'image_url', 'image_url': {'url': f'data:{type};base64,{base64.b64encode(data).decode()}'}}
    if type in SOUNDS and size <= MAX_SOUND:
        return {'type': 'input_audio', 'input_audio': {'data': base64.b64encode(data).decode(), 'format': SOUNDS[type]}}
    if type == 'application/pdf' or name.lower().endswith('.pdf'):
        try:
            text = _pdf_text(data)
        except Exception:
            return {'type': 'text', 'text': f'[Attached PDF "{name}" could not be read]'}
        return {'type': 'text', 'text': f'Attached file "{name}" (its text):\n```\n{text[:MAX_TEXT]}\n```'}
    if type.startswith('text/') or type in TEXTISH or not type:
        try:
            text = data.decode('utf-8')
        except UnicodeDecodeError:
            return {'type': 'text', 'text': f'[Attached file "{name}" isn\'t text askcat can read]'}
        return {'type': 'text', 'text': f'Attached file "{name}":\n```\n{text[:MAX_TEXT]}\n```'}
    return {'type': 'text', 'text': f'[Attached file "{name}" ({type}) isn\'t a kind askcat can send to a model]'}


def resolve(store, who, messages: list) -> list:
    """The messages with their attached files read in"""
    out = []
    for m in messages:
        c = m.get('content') if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(p, dict) and p.get('type') == 'askcat_file' for p in c):
            parts = [part_of(store, who, str(p.get('node', ''))) if isinstance(p, dict) and p.get('type') == 'askcat_file' else p for p in c]
            m = {**m, 'content': parts}
        out.append(m)
    return out


def without_pictures(messages: list) -> list:
    """The messages with their pictures left out, said in words (a model that can't see them would refuse the whole request)"""
    out = []
    for m in messages:
        c = m.get('content') if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(p, dict) and p.get('type') == 'image_url' for p in c):
            m = {**m, 'content': [{'type': 'text', 'text': '[A picture was attached here; this model can\'t see pictures, so it was left out]'}
                                  if isinstance(p, dict) and p.get('type') == 'image_url' else p for p in c]}
        out.append(m)
    return out


def fit(messages: list, takes: set | None) -> list:
    """The messages with what the model doesn't take (pictures, sounds) left out, said in words. `takes` None: not known, all sent"""
    if takes is None:
        return messages
    drop = {'image_url': 'image', 'input_audio': 'audio'}
    word = {'image': 'a picture', 'audio': 'a sound'}
    out = []
    for m in messages:
        c = m.get('content') if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(p, dict) and drop.get(p.get('type')) and drop[p['type']] not in takes for p in c):
            m = {**m, 'content': [{'type': 'text', 'text': f"[{word[drop[p['type']]].capitalize()} was attached here; this model can't take it, so it was left out]"}
                                  if isinstance(p, dict) and drop.get(p.get('type')) and drop[p['type']] not in takes else p for p in c]}
        out.append(m)
    return out
