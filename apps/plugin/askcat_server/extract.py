"""The readable text of a page from the web, or of a PDF, as a program by itself (web.py runs it): what comes from the web is a stranger's, so
a document that makes its reader crash, hang or fill the memory ends this process, not the server. Nothing but Python's own library and
pypdfium2 (for a PDF); nothing of the server's is here.

    python -I extract.py html|text|pdf <charset or -> <address>  < the bytes  > {"title", "text", "links", "icon", "date"}"""
import json
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urljoin

MOST = 80_000  # (letters of text)
NOISE = {'script', 'style', 'noscript', 'template', 'svg', 'iframe', 'object', 'canvas', 'select', 'button', 'dialog'}
ASIDE = NOISE | {'nav', 'footer', 'aside', 'menu'}
BLOCKS = {'p', 'div', 'section', 'article', 'main', 'li', 'ul', 'ol', 'dl', 'dt', 'dd', 'tr', 'table', 'br', 'hr', 'pre', 'blockquote', 'figure', 'figcaption', 'header', 'address', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
VOID = {'br', 'hr', 'img', 'input', 'meta', 'link', 'source', 'track', 'wbr', 'area', 'base', 'col', 'embed', 'param'}
MAIN = {'article', 'main'}


class Reader(HTMLParser):
    def __init__(self, base: str, skip: set):
        super().__init__(convert_charrefs=True)
        self.base, self.skip = base, skip
        self.skipping: list[str] = []
        self.within = 0
        self.all: list[tuple[bool, str]] = []  # (in the page's main part?, the words)
        self.links: list[tuple[bool, str, str]] = []
        self.title, self.in_title, self.meta, self.icon, self.link = '', False, {}, '', None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta':
            self.meta.setdefault((a.get('property') or a.get('name') or '').lower(), a.get('content') or '')
        elif tag == 'link' and 'icon' in (a.get('rel') or '').lower().split() and not self.icon:
            self.icon = a.get('href') or ''
        elif tag == 'title' and not self.title:
            self.in_title = True
        if tag in VOID:
            if tag in BLOCKS and not self.skipping:
                self.put('\n')
            return
        # (what isn't seen on the page isn't read either)
        hidden = 'hidden' in a or re.search(r'display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d])|opacity\s*:\s*0(?![.\d])', a.get('style') or '', re.I)
        if self.skipping or tag in self.skip or hidden:
            if self.skipping and tag != self.skipping[0]:
                return
            self.skipping.append(tag)
            return
        if tag in MAIN or a.get('role') == 'main':
            self.within += 1
        if tag in BLOCKS:
            self.put('\n' + ('- ' if tag == 'li' else '#' * int(tag[1]) + ' ' if re.fullmatch('h[1-6]', tag) else ''))
        elif tag in ('td', 'th'):
            self.put(' | ')
        elif tag == 'a' and a.get('href'):
            self.link = [a['href'], '']

    def handle_endtag(self, tag):
        if tag == 'title':
            self.in_title = False
        if self.skipping:
            if tag == self.skipping[0]:
                self.skipping.pop()
            return
        if tag in MAIN and self.within:
            self.within -= 1
        if tag in BLOCKS:
            self.put('\n')
        if tag == 'a' and self.link:
            to, words = urljoin(self.base, self.link[0].strip()), ' '.join(self.link[1].split())
            if words and to.startswith(('http://', 'https://')) and len(self.links) < 400 and len(to) < 1500:
                self.links.append((self.within > 0, words[:120], to))
            self.link = None

    def handle_data(self, data):
        if self.in_title:
            self.title += data
            return
        if self.skipping:
            return
        if self.link:
            self.link[1] += data
        self.put(re.sub(r'\s+', ' ', data))

    def put(self, words):
        self.all.append((self.within > 0, words))


def tidy(text: str) -> str:
    # (letters that aren't seen, or turn the line round, have no place in what's read)
    text = re.sub('[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\u00ad\x00-\x08\x0b-\x1f\U000e0000-\U000e007f]', '', text)
    lines = (re.sub(r'\s+', ' ', x).strip(' ') for x in text.split('\n'))
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(x for x in lines if x not in ('-', '|', '#'))).strip()


def html(data: str, base: str) -> dict:
    for skip in (ASIDE, NOISE):  # (a part never closed may have hidden the whole page: then all but what's never read)
        r = Reader(base, skip)
        try:
            r.feed(data)
            r.close()
        except (AssertionError, ValueError, RecursionError):
            pass
        main, whole = tidy(''.join(w for m, w in r.all if m)), tidy(''.join(w for _, w in r.all))
        best = main if len(main) >= 400 else whole
        if len(best) >= 200:
            break
    links = [(w, u) for m, w, u in r.links if m or best is whole]
    return {'title': tidy(r.meta.get('og:title') or r.title)[:300], 'text': best[:MOST], 'links': links[:200], 'icon': urljoin(base, r.icon) if r.icon else '',
            'date': tidy(r.meta.get('article:published_time') or r.meta.get('date') or '')[:40]}


def pdf(data: bytes) -> dict:
    import pypdfium2
    doc, out = pypdfium2.PdfDocument(data), []
    for i in range(min(len(doc), 60)):
        out.append(doc[i].get_textpage().get_text_range())
        if sum(map(len, out)) > MOST:
            break
    title = (doc.get_metadata_dict() or {}).get('Title') or ''
    return {'title': tidy(title)[:300], 'text': tidy('\n\n'.join(out))[:MOST], 'links': [], 'icon': '', 'date': ''}


def words(data: bytes, charset: str, kind: str) -> str:
    said = re.search(rb'<meta[^>]+charset=["\']?\s*([\w-]+)', data[:4096], re.I) if kind == 'html' else None
    for c in (charset, said.group(1).decode() if said else '', 'utf-8', 'cp949'):
        try:
            if c and c != '-':
                return data.decode(c)
        except (LookupError, UnicodeDecodeError, ValueError):
            continue
    return data.decode('utf-8', 'replace')


def main():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
        resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    except (ImportError, ValueError, OSError):
        pass
    kind, charset, base = sys.argv[1:4]
    data = sys.stdin.buffer.read()
    if kind == 'pdf':
        out = pdf(data)
    elif kind == 'html':
        out = html(words(data, charset, kind), base)
    else:
        out = {'title': '', 'text': tidy(words(data, charset, kind))[:MOST], 'links': [], 'icon': '', 'date': ''}
    sys.stdout.buffer.write(json.dumps(out).encode('ascii'))


if __name__ == '__main__':
    main()
