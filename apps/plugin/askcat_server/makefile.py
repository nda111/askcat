"""make_file: a file askcat writes for the person, from what it wrote, into their My files (AppData/askcat/Files), to open or download from
the answer. Markdown, plain text, CSV, or a PDF made from Markdown (no program is run for it: markdown-it-py makes it HTML, fpdf2 lays it
out on A4 pages, with CSW Studio's own fonts, so Korean reads as it does in the pages: fonts/, made by tools/pdf_fonts.py; emoji in colour,
in Noto Color Emoji's, made by tools/emoji_font.py).

A change, so its card is asked as any write's (perm.py); approved, the file is one step (corecat 1.12's core.steps): its Undo puts the
file in the trash, and Redo brings it back, as long as nobody has touched it since (made.py's own checks). A name that's there already
gets a number (corecat's). A temporary chat's file is the temporary chat's, as a drawn picture is (made.note's `temp`).

A small model writes a long text as an argument badly (cut short, its quotes wrong): the body may be given by reference instead, `from`:
the answer before this question (`last_answer`), what this answer has said so far (`this_answer`), or an answer's id."""
import contextlib
import csv
import difflib
import io
import re
import time
from pathlib import Path

from . import leaked, made

NAME = 'make_file'
FOLDER = 'Files'      # (in AppData/askcat: made._in_place)
FORMATS = {'md': 'text/markdown', 'txt': 'text/plain', 'csv': 'text/csv', 'pdf': 'application/pdf'}
MOST_TEXT = 1_000_000  # (characters of a file's text)
MOST_PER_ANSWER = 4
FONTS = Path(__file__).parent / 'fonts'
REFS = ('last_answer', 'this_answer', 'this_chat', 'last_file')
# ("지금까지 내용 저장해줘": the chat itself, as its messages are, not as the model remembers it (hubcat's s7: written from the chat's summary,
# the md had no study plan, no email draft and little of the Q&A); "PDF로도": the file just made, in another format, not written anew)
CHAT = re.compile(r'지금까지|여태|이때까지|(이|우리|오늘) ?(대화|채팅)|(대화|채팅) ?(내용|전체|기록|한 것)|\bso far\b|\b(this|the|our|whole) (chat|conversation)\b', re.I)
ALSO = re.compile(r'(pdf|md|txt|csv|마크다운|텍스트)\s*(파일)?\s*(로|으로)\s*도|방금 (그|그것|만든|저장한)|그 (내용|파일|문서)|같은 내용|변환|\b(as well|too|also)\b|\bthe same\b|\bthat (file|one)\b|\bconvert', re.I)
SHOWN = 20000          # (characters of the text on its card: all of it, as a rule, to be read before it's approved; its box scrolls)
SAME = 0.55            # (a text given this near the answer before it is that answer, written out again: the answer itself is saved)
# (the words for keeping, downloading, exporting, but not in compounds that name no file: "코드 저장소" (a repository: "…저장소 찾아 줘" was taken as
# a file request and ended in a make_file note or hung), "저장 공간", "다운로드 링크/수", "내보내기 기능")
KEEP, DOWN, OUT = r'저장(?!소|\s*(?:공간|용량|장치|매체))', r'다운로드(?!\s*(?:링크|주소|수|횟수|속도|페이지|사이트|방법|센터))', r'내보내(?!기\s*(?:기능|버튼|메뉴|옵션|설정))'
# (asked for a file now: a word for one and a word for doing it. "이 PDF에 형광펜", "파일에서 찾아": of a file there, not one to make (hubcat's s6: a highlight
# request made an unasked .md))
# (next-44: a word for making one, never a bare "줘": "이 파일 이름 바꿔줘" was read as asking for a file, and make_file came with it)
ASKS = re.compile(r'만들|' + KEEP + r'|작성|써 ?줘|써 ?주|' + OUT + r'|변환|' + DOWN + r'|내려받|받을 수|뽑아|(?:파일|pdf|csv|txt|md|마크다운|텍스트)\s*(?:로|으로)\s*(?:줘|주세요|줄래|보내|해|받|만들|저장|뽑|변환)|'
                  r'\b(save|export|make|create|download|write|turn|convert|generate)\b|\bas an? (?:pdf|csv|txt|md|markdown|text file|file)\b|\bgive me (?:a|the|it as an?) (?:pdf|csv|txt|md|markdown|file)\b', re.I)
SAVES = re.compile(KEEP + r'|' + OUT + r'|\b(save|export)\b', re.I)  # (a text already written, kept: not written anew)
NEW = re.compile(r'작성|써 ?줘|써 ?주|새로|정리해|\b(write|draft|compose)\b', re.I)
SAVED = 0.2            # (... nearness enough, when the person asked to save it)
SHORTER = re.compile(r'요약|줄여|짧게|간단히|핵심만|summar|shorten|brief|condense', re.I)
WANTS = re.compile(r'(?<![a-z])(?<!this )(?<!the )(?<!that )(?<!my )(?<!이 )(?<!그 )(?<!저 )(pdf|csv|txt|md)(?![a-z])(?!\s*(에서|에|의|를|을|은|는|이|가|도|만|\s*(파일\s*)?(속|안|내용|페이지|쪽|문서)))|파일(?!\s*(에서|에|의|속|안))|' + DOWN + r'|내려받|' + KEEP + r'|' + OUT + r'|마크다운|markdown|텍스트 파일|\bfiles?\b|\bdownload(?!\s+(?:links?|pages?|counts?|speeds?))|\bsave\b|\bexport|\bwrite (it|this|that) (up|down|out)', re.I)  # (Latin letters: not in a word; Korean: one runs on into its particle, "PDF로")

WHAT = ('Make a file the person can open and download: md (Markdown), txt, csv or pdf (written from Markdown: headings, lists, bold, '
        'tables, links). Use it whenever they ask to make, save, export or download something as a file or a PDF (파일, PDF로, 다운로드, '
        '저장, 내보내기, 마크다운으로 저장); only then, never offered otherwise. Write the whole text yourself from this chat (an attached paper, '
        'your earlier answer): never ask them for it. To save an answer that is already written, do not write it again: give '
        'from="last_answer" (your answer before this question) or from="this_answer" (what you have written in this answer), and no content. '
        'To save the chat itself (지금까지 내용, 이 대화, the chat so far), give from="this_chat": askcat writes all its messages into the file. '
        'To make the file you made last in this chat again in another format (PDF로도), give from="last_file".')


# (said before the chat with the tool given: a small model told elsewhere that it can do nothing outside the chat said it couldn't make a file, and offered text to paste into Word)
TOLD = ('You can also make files the person can open and download (md, txt, csv, pdf) with make_file: when they ask for a file, a PDF, or to save or '
        'export something, write it and make it, without asking back what to put in it, its name or its folder. Never say that you cannot make or save files.')



class Bad(ValueError):
    """What's wrong with the call, for the model"""


# ---------- what it writes ----------
def clean_name(name: str, fmt: str) -> str:
    """A file's name: its own words, no folder in it, the format's ending"""
    n = ' '.join(re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', str(name or '')).split()).strip(' .')
    stem = re.sub(rf'\.({"|".join(FORMATS)})$', '', n, flags=re.I).strip(' .')[:120] or 'file'
    return f'{stem}.{fmt}'


def clean_folder(folder) -> tuple[str, ...]:
    """Folders under Files, by their names ("Reviews/2026"): three at most, none empty or a way up"""
    if not folder:
        return ()
    parts = [' '.join(re.sub(r'[\\:*?"<>|\x00-\x1f]+', ' ', p).split()).strip(' .') for p in str(folder).replace('\\', '/').split('/')]
    parts = [p[:80] for p in parts if p and p not in ('.', '..')]
    if parts[:1] and parts[0].lower() == FOLDER.lower():
        parts = parts[1:]
    if len(parts) > 3:
        raise Bad('folder: three folders deep at most, such as "Reviews/2026".')
    return tuple(parts)


def check_csv(text: str) -> str:
    """CSV that a spreadsheet opens: rows of the same number of fields (a table in Markdown, or tab-separated, made CSV)"""
    lines = [x for x in text.strip('\ufeff').splitlines() if x.strip()]
    if lines and all(x.strip().startswith('|') for x in lines):  # (a Markdown table)
        rows = [[c.strip() for c in x.strip().strip('|').split('|')] for x in lines if not re.fullmatch(r'\|?[\s:|-]+\|?', x.strip())]
    elif lines and '\t' in lines[0] and ',' not in lines[0]:
        rows = [x.split('\t') for x in lines]
    else:
        try:
            rows = list(csv.reader(io.StringIO('\n'.join(lines))))
        except csv.Error as e:
            raise Bad(f'content is not CSV ({e}).') from None
    if not rows or (len(rows) < 2 and len(rows[0]) < 2):
        raise Bad('content is not CSV: give a header row and rows of values, separated by commas.')
    if len({len(r) for r in rows}) > 1:
        widths = [len(r) for r in rows]
        raise Bad(f'content is not CSV: its rows have different numbers of fields ({min(widths)} to {max(widths)}). Quote a value that has a comma in it.')
    out = io.StringIO()
    csv.writer(out, lineterminator='\n').writerows(rows)
    return out.getvalue()


# ---------- formulas: as plain italic words, without their dollars (a PDF here draws no maths) ----------
# (the same rule as apps/web/src/md.ts's FORMULA and dollars(): "$137.59에서 $138.49" is two prices, not a formula between them)
# (... but one that is a LaTeX command, "$\sim$100B", is a formula whatever comes after it)
FORMULA = re.compile(r'\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<![\\$])\$\\[A-Za-z]+(?:\{[^{}$\n]*\}|[^$\n]){0,40}?\$|(?<![\\$])\$(?=\S)[^$\n]*[^\s$\\]\$(?![\d$])')
# (bold that CommonMark doesn't take as bold: "**'가상 도구'**을", its closing ** after a quote and before a letter (Korean runs a particle on). Taken as bold here)
STRONG = re.compile(r'(?<![*\\])\*\*(?=\S)([^*\n]*?[^\s*\\])\*\*(?!\*)')
CODE = re.compile(r'(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`\n]+`)')
# (only what the fonts have: Archivo, then CSW Hangul; other commands are written as their names)
TEX = {**dict(zip('alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi rho sigma tau upsilon phi varphi chi psi omega'.split(),
                  'αβγδεεζηθθικλμνξπρστυφφχψω')),
       **dict(zip('Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega'.split(), 'ΓΔΘΛΞΠΣΦΨΩ')),
       'cdot': '·', 'times': '×', 'div': '÷', 'pm': '±', 'leq': '≤', 'le': '≤', 'geq': '≥', 'ge': '≥', 'neq': '≠', 'ne': '≠', 'approx': '≈', 'sim': '~',
       'infty': '∞', 'sum': '∑', 'prod': '∏', 'int': '∫', 'partial': '∂', 'sqrt': '√', 'to': '→', 'rightarrow': '→', 'leftarrow': '←', 'leftrightarrow': '↔',
       'Rightarrow': '⇒', 'mapsto': '→', 'ldots': '…', 'cdots': '…', 'dots': '…', 'prime': '′', 'in': ' in ', 'log': 'log', 'exp': 'exp', 'max': 'max', 'min': 'min',
       ',': ' ', ';': ' ', ':': ' ', '!': '', 'quad': '  ', 'qquad': '   ', 'left': '', 'right': '', 'big': '', 'Big': '', '%': '%', '$': '$', '{': '{', '}': '}', '_': '_'}


def _tex(src: str) -> str:
    """A formula's LaTeX as HTML words: commands as their signs, ^ and _ raised and lowered, \\frac{a}{b} as a/b; the rest as it is"""
    from markdown_it.common.utils import escapeHtml
    t = src
    for _ in range(3):
        t = re.sub(r'\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}', lambda m: (m.group(1) if re.fullmatch(r'\w+', m.group(1)) else f'({m.group(1)})') + '/'
                   + (m.group(2) if re.fullmatch(r'\w+', m.group(2)) else f'({m.group(2)})'), t)
        t = re.sub(r'\\sqrt\s*\{([^{}]*)\}', lambda m: '√' + (m.group(1) if re.fullmatch(r'\w+', m.group(1)) else f'({m.group(1)})'), t)
        t = re.sub(r'\\(?:text|textrm|mathrm|mathbf|mathit|mathcal|mathbb|boldsymbol|operatorname|bm|hat|bar|tilde|vec)\s*\{([^{}]*)\}', r'\1', t)
    t = re.sub(r'\\([A-Za-z]+|[,;:!%${}_])', lambda m: TEX.get(m.group(1), m.group(1)), t)
    out, i = [], 0
    while i < len(t):
        c = t[i]
        if c in '^_' and i + 1 < len(t):
            if t[i + 1] == '{' and (j := t.find('}', i + 2)) > 0:
                bit, i = t[i + 2:j], j + 1
            else:
                bit, i = t[i + 1], i + 2
            tag = 'sup' if c == '^' else 'sub'
            out.append(f'<{tag}>{escapeHtml(bit.replace("{", "").replace("}", ""))}</{tag}>')
        else:
            out.append(escapeHtml(c) if c not in '{}' else '')
            i += 1
    return ' '.join(''.join(out).split())


def _formulas(text: str) -> tuple[str, list[str]]:
    """The Markdown with each formula (outside code) as a mark, and the marks' HTML"""
    if '$' not in text and '\\(' not in text and '\\[' not in text:
        return text, []
    got: list[str] = []

    def mark(m) -> str:
        f = m.group(0)
        two = not f.startswith('$') or f.startswith('$$')
        got.append(f'<i>{_tex(f[2:-2] if two else f[1:-1])}</i>')
        return f'\uE000{len(got) - 1}\uE001'
    parts = CODE.split(text)
    return ''.join(p if i % 2 else FORMULA.sub(mark, p) for i, p in enumerate(parts)), got


def _html(text: str) -> str:
    from markdown_it import MarkdownIt
    md = MarkdownIt('commonmark', {'html': False, 'linkify': False, 'typographer': False}).enable('table').enable('strikethrough')
    from markdown_it.common.utils import escapeHtml
    md.add_render_rule('image', lambda self, tokens, idx, options, env: escapeHtml(tokens[idx].content or ''))  # (a picture: its words; nothing is fetched)
    text, marks = _formulas(text)
    parts = CODE.split(text)
    text = ''.join(p if i % 2 else STRONG.sub('\uE002\\1\uE003', p) for i, p in enumerate(parts))
    html = md.render(text).replace('\uE002', '<b>').replace('\uE003', '</b>')
    html = re.sub('\uE000(\\d+)\uE001', lambda m: marks[int(m.group(1))], html) if marks else html
    html = re.sub(r'<(/?)(del|s)>', r'<\1i>', html)  # (struck through: no such style in a PDF's text)
    html = re.sub(r' style="text-align:\w+"', '', html)
    return CELL.sub(_cell, html)


# (a table's cell: fpdf2 2.9 takes one run of text in each, and raises NotImplementedError ("Unsupported nested HTML tags inside <td>") on a
# second, as in "<b>Day 1</b> (Mon)": the whole PDF was then plain text. Such a cell alone is written as its words; one run, as "<b>x</b>",
# stays as it is)
CELL = re.compile(r'(<t[dh](?:\s[^>]*)?>)([\s\S]*?)(</t[dh]>)')


def _cell(m) -> str:
    inner = m.group(2)
    if sum(1 for run in re.split(r'<[^>]*>', inner) if run.strip()) <= 1:
        return m.group(0)
    inner = re.sub(r'<sup>', '^', inner)
    inner = re.sub(r'<sub>', '_', inner)
    return m.group(1) + ' '.join(re.sub(r'<[^>]*>', '', inner).split()) + m.group(3)


def _emoji(doc, said: dict) -> list[str]:
    """The fonts after Archivo: CSW Hangul, then CSW Emoji (Noto Color Emoji's, in colour) when the text has emoji (said: glyphs.shown's)"""
    from .glyphs import EMOJI_FONT
    if not said:
        return ['CSW Hangul']
    doc.add_font('CSW Emoji', '', str(FONTS / EMOJI_FONT))
    return ['CSW Hangul', 'CSW Emoji']


EMOJI_ROOM = 240  # (different emoji in one PDF at most: fpdf2 writes a colour font as one Type 3 font, which holds 255 glyphs; the rest as words)


def _copied(doc, said: dict):
    """What a PDF reader copies of each emoji: what was written, not the character it was drawn with (fpdf2's ToUnicode, from its glyphs)"""
    font = doc.fonts.get('csw emoji')
    if not font or not said:
        return
    for glyph, _ in font.subset.items():
        if glyph is not None and isinstance(glyph.unicode, tuple) and len(glyph.unicode) == 1 and (was := said.get(chr(glyph.unicode[0]))):
            glyph.unicode = tuple(ord(c) for c in was)


def pdf(text: str, title: str = '') -> bytes:
    """A4 pages of this Markdown, in Archivo and (for Korean, and what Archivo lacks) CSW Hangul (Pretendard's), and emoji in colour in
    CSW Emoji (Noto Color Emoji's)"""
    from fpdf import FPDF
    from fpdf.fonts import FontFace
    from .glyphs import shown
    said: dict = {}  # (each emoji's character in CSW Emoji → what was written: what a PDF reader copies of it)
    text = shown(text, said, room=EMOJI_ROOM)  # (emoji as CSW Emoji's characters; what no font has, as its name: never dropped unseen)

    class Doc(FPDF):
        def _pop_local_stack(self):
            # (the font said again after each Q: fpdf2 writes a font when text first needs it, and that may be inside a q … Q, as a
            # bold paragraph at the top of a page; after the Q it thought the font still set, and the next text had none: not drawn ("No font in show"))
            state = super()._pop_local_stack()
            self.current_font_is_set_on_page = False
            return state

        def footer(self):
            self.set_y(-14)
            self.set_font('Archivo', size=8)
            self.set_text_color(140)
            self.cell(0, 8, str(self.page_no()), align='C')

    doc = Doc(format='A4', unit='mm')
    doc.set_margins(20, 20, 20)
    doc.set_auto_page_break(True, 20)
    for family, key in (('Archivo', 'latin'), ('CSW Hangul', 'korean')):
        for style, weight in (('', 'regular'), ('B', 'bold'), ('I', 'regular'), ('BI', 'bold')):
            doc.add_font(family, style, str(FONTS / f'{key}-{weight}.ttf'))
    doc.set_fallback_fonts(_emoji(doc, said), exact_match=False)
    doc.set_title(title or 'askcat')
    doc.set_creator('askcat')
    doc.add_page()
    doc.set_font('Archivo', size=10.5)
    # (the page's font said once outside any saved state: fpdf2 first writes it inside the first heading's q … Q, where it's lost again,
    # and then thinks it's still set; text after that, such as a list's first line, had no font and wasn't drawn ("No font in show"))
    doc.text(doc.l_margin, doc.t_margin, ' ')
    code = FontFace(family='Archivo', color=(60, 60, 60), fill_color=(244, 244, 245))
    styles = {'code': code, 'pre': FontFace(family='Archivo', color=(60, 60, 60)), 'a': FontFace(color=(29, 95, 191)), 'blockquote': FontFace(color=(90, 90, 90)),
              'h1': FontFace(family='Archivo', emphasis='B', size_pt=20), 'h2': FontFace(family='Archivo', emphasis='B', size_pt=16),
              'h3': FontFace(family='Archivo', emphasis='B', size_pt=13.5), 'h4': FontFace(family='Archivo', emphasis='B', size_pt=12),
              'h5': FontFace(family='Archivo', emphasis='B', size_pt=11), 'h6': FontFace(family='Archivo', emphasis='B', size_pt=10.5)}
    try:
        doc.write_html(_html(text), tag_styles=styles, li_prefix_color=(60, 60, 60), table_line_separators=True, warn_on_tags_not_matching=False, font_family='Archivo')
    except Exception as e:  # (HTML it can't lay out, as a table in a list: the text as it is, rather than nothing)
        print(f'askcat: a PDF was written as plain text ({type(e).__name__})')
        doc = Doc(format='A4', unit='mm')
        doc.set_margins(20, 20, 20)
        doc.set_auto_page_break(True, 20)
        for family, key in (('Archivo', 'latin'), ('CSW Hangul', 'korean')):
            doc.add_font(family, '', str(FONTS / f'{key}-regular.ttf'))
        doc.set_fallback_fonts(_emoji(doc, said), exact_match=False)
        doc.set_title(title or 'askcat')
        doc.add_page()
        doc.set_font('Archivo', size=10.5)
        doc.multi_cell(0, 5.5, text)
    _copied(doc, said)
    return bytes(doc.output())


BOM = '\ufeff'  # (a CSV begins with it: Excel on Windows reads one without it in the computer's own code page, and Hangul comes out garbled)


def body(fmt: str, text: str, title: str) -> bytes:
    if fmt == 'pdf':
        return pdf(text, title)
    if fmt == 'csv':
        return (BOM + check_csv(text)).encode('utf-8')
    return text.encode('utf-8')


# ---------- the tool ----------
def _unshown(text: str) -> str:
    """An answer's words without what askcat put among them (a picture's line, a figure's block: shown.py)"""
    from .shown import BLOCK, MARK
    return re.sub(r'\n{3,}', '\n\n', BLOCK.sub('', MARK.sub('', text))).strip()


def _drafted(text: str) -> str:
    """What this answer wrote to be the file: from its first heading, if words to the person come before it ("Here is the draft:"); one
    Markdown block whole, its fence taken off"""
    m = re.search(r'^(`{3,})(?:markdown|md)?[ \t]*\n(.*?)\n\1[ \t]*$', text, re.M | re.S)
    if m and len(m.group(2)) >= len(text) * 0.4:
        return m.group(2).strip()
    h = re.search(r'^#{1,3} \S', text, re.M)
    return text[h.start():].strip() if h and h.start() > 0 else text


def _name_of(core, nid) -> str:
    try:
        return str(core.store.node(nid)['name'])
    except Exception:
        return ''


def chat_text(messages: list, title: str, tongue: str, name_of=lambda nid: '') -> str | None:
    """The chat as Markdown, its messages as the page sent them (all of them, not what the model reads of a long chat): who said each, the
    files attached named. The newest question (the one that asks for the file) left out"""
    said = [m for m in messages if isinstance(m, dict) and m.get('role') in ('user', 'assistant')]
    if said and said[-1].get('role') == 'user':
        said = said[:-1]
    you = '나' if tongue == 'Korean' else 'You'
    out = []
    for m in said:
        c = m.get('content')
        if m['role'] == 'user':
            parts = [{'type': 'text', 'text': c}] if isinstance(c, str) else [p for p in c or [] if isinstance(p, dict)]
            words = '\n'.join(str(p.get('text') or '') for p in parts if p.get('type') == 'text').strip()
            files = [n for p in parts if p.get('type') == 'askcat_file' and (n := name_of(p.get('node')))]
            text = '\n\n'.join(x for x in (words, ', '.join(f'({"첨부" if tongue == "Korean" else "attached"}: {n})' for n in files)) if x)
        else:
            from . import summary
            text = prose(summary.unheaded(c)) if isinstance(c, str) else ''  # (without calls it printed: as earlier() reads an answer)
        if text.strip():
            out.append(f"**{you if m['role'] == 'user' else 'askcat'}**\n\n{text.strip()}")
    if not out:
        return None
    head = re.sub(r'\.(md|txt|csv|pdf)$', '', ' '.join(str(title or '').split()), flags=re.I).strip()
    return (f'# {head}\n\n' if head else '') + '\n\n---\n\n'.join(out) + '\n'


def last_file(core, user, messages: list, made_now: list | None = None, newest: bool = False) -> str | None:
    """The text of the md or txt file made last in this chat (in this answer first), to be made again in another format. `newest`: only
    one made in this answer, or in the answer before it"""
    for fmt, text in reversed(made_now or []):
        if fmt in ('md', 'txt'):
            return text
    from corecat.storage.store import Who
    answers = [m for m in messages if isinstance(m, dict) and m.get('role') == 'assistant']
    for m in reversed(answers[-1:] if newest else answers):
        files = (m.get('made') or {}).get('files') if isinstance(m.get('made'), dict) else None
        for f in reversed(files or []):
            if not isinstance(f, dict) or f.get('tool') != NAME or not isinstance(f.get('node'), str):
                continue
            args = f.get('args') if isinstance(f.get('args'), dict) else {}
            if str(args.get('format') or '').lower() not in ('md', 'txt') and not str(args.get('name') or '').lower().endswith(('.md', '.txt')):
                continue
            try:
                who = Who(user, made.APP, picks=True)
                core.store.need(who, f['node'], 'read')
                o = dict(core.store.object_of(who, f['node']))
                return b''.join(core.store.read(o)).decode('utf-8')
            except Exception:
                continue
    return None


WHOLE_FENCE = re.compile(r'\A\s*(`{3,}|~{3,})[ \t]*(markdown|md|csv|text|txt|plain)?[ \t]*\n(.*?)\n\1[ \t]*\Z', re.S | re.I)


def unfenced(text: str) -> str:
    """A file's text given as one code block (```markdown … ```, as a small model writes it): its inside. The block's fence is no part of
    the file, nor of what its card shows"""
    m = WHOLE_FENCE.match(text)
    return m.group(3).strip('\n') if m else text


CALL = re.compile(r'(\[\s*)?(`{1,3}[a-z]*\s*)?\b' + NAME + r'\s*\(')
FENCE = re.compile(r'^(`{3,}|~{3,})[^\n]*\n(.*?)\n\1[ \t]*$', re.M | re.S)


def _call_end(text: str, i: int) -> int:
    """Where the call whose "(" is at i ends: past its ")" (quotes and brackets in it gone through); -1: it doesn't"""
    depth, quote, k = 0, '', i
    while k < len(text):
        c = text[k]
        if quote:
            if c == '\\':
                k += 2
                continue
            if c == quote:
                quote = ''
        elif c in '"\'':
            quote = c
        elif c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
            if depth == 0:
                return k + 1
        k += 1
    return -1


def _json_out(text: str) -> tuple[str, str | None]:
    """The text without the calls it wrote as JSON (next-40-leaked: gemma4:e4b's ```json {"tool_name": "make_file", "params": {…}}): of make_file,
    and of any tool where the key that names it says it's a tool ("tool_name", "tool", "function"; "name" alone may be a person's data);
    and the text the last make_file of them gave (its content, text or body), None: none gave one"""
    meant = None
    for start, end, name, args, key in reversed(leaked.json_calls(text)):
        if name != NAME and key == 'name':
            continue
        if name == NAME and meant is None:
            meant = next((v for k in ('content', 'text', 'body') if isinstance(v := args.get(k), str) and v.strip()), None)
        text = text[:start] + text[end:]
    return text, meant


def _printed(text: str) -> tuple[str, str | None]:
    """An answer with the make_file calls it printed as words taken out (a small model writes `[make_file(name=…, content="…")]` as text,
    and again in a code block; or as JSON: _json_out), and the content the last of them gave (that's the text it meant to be the file); None: none gave one"""
    import ast
    text, meant = _json_out(text)
    out, at = [], 0
    for m in CALL.finditer(text):
        if m.start() < at:
            continue
        # (read as leaked.py reads a call a model printed, leniently: quotes inside left unescaped, a string over many lines, the closing
        # bracket left out; else as Python reads it, else its content alone)
        name_at = text.rfind(NAME, m.start(), m.end())
        got = leaked.loose_span(text[name_at:])
        end = name_at + got[2] if got else _call_end(text, m.end() - 1)
        if end < 0:
            out.append(text[at:m.start()])
            at = len(text)
            break
        tail = re.match(r'\s*\]?`{0,3}', text[end:])
        kw: dict = dict(got[1]) if got else {}
        if not got:
            call = text[m.start():end].lstrip('[` \t').removeprefix('python').strip()
            with contextlib.suppress(SyntaxError, ValueError, AttributeError):
                e = ast.parse(call, mode='eval').body
                kw = {k.arg: k.value.value for k in e.keywords if k.arg and isinstance(k.value, ast.Constant)}
            if not kw and (c := re.search(r'\bcontent\s*=\s*(["\'])(.*?)(?<!\\)\1\s*(?:,\s*\w+\s*=|\)\s*$)', call, re.S)):
                kw = {'content': re.sub(r'\\([nt"\'\\])', lambda x: {'n': '\n', 't': '\t'}.get(x.group(1), x.group(1)), c.group(2))}
        if isinstance(kw.get('content'), str) and kw['content'].strip():
            meant = kw['content']
        out.append(text[at:m.start()])
        at = end + (tail.end() if tail else 0)
    out.append(text[at:])
    left = ''.join(out)
    left = FENCE.sub(lambda f: '' if not f.group(2).strip() else f.group(0), left)  # (a code block left empty)
    return re.sub(r'\n{3,}', '\n\n', left).strip(), meant


def _once(text: str) -> str:
    """The text with a paragraph written again right after itself (a small model repeats one, two or three times) once"""
    out: list[str] = []
    for p in re.split(r'\n{2,}', text):
        if not out or ' '.join(p.split()) != ' '.join(out[-1].split()):
            out.append(p)
    return '\n\n'.join(out)


def prose(text: str) -> str:
    """What an earlier answer wrote for the person, to save it: without what askcat put among its words, without calls it printed (the
    content such a call meant, if that's what there was), each paragraph once"""
    text = _unshown(text)
    if called := _json_out(text)[1]:  # (make_file written as JSON: its text is the file's, never the answer's words around it)
        return _once(called).strip()
    text, meant = _printed(text)
    if meant and len(' '.join(text.split())) < len(' '.join(meant.split())) * 0.5:
        text = meant.strip()
    return _once(text).strip()


def with_sources(text: str, sources) -> str:
    """An answer's text with the pages it was taken from (its web sources, as the page sends them) listed at its end, their links whole:
    a file made of it says where it came from. Those it links already aren't listed again"""
    rows = []
    for x in (sources if isinstance(sources, list) else [])[:30]:
        url = str(x.get('url') or '') if isinstance(x, dict) else ''
        if not re.match(r'https?://\S+$', url) or url in text:
            continue
        title = ' '.join(str(x.get('title') or '').replace('[', '(').replace(']', ')').split())[:200] or url
        rows.append(f'{len(rows) + 1}. [{title}]({url})')
    if not rows:
        return text
    korean = len(re.findall(r'[\uac00-\ud7a3]', text)) > len(re.findall(r'[A-Za-z]', text)) / 3
    return f"{text.rstrip()}\n\n## {'출처' if korean else 'Sources'}\n\n" + '\n'.join(rows)


def answers(messages: list) -> list[dict]:
    """The chat's answers as they were sent, oldest first, each {id, text} (prose, with the pages it was taken from)"""
    from . import summary
    said = summary.unheaded_all([m for m in messages if isinstance(m, dict) and m.get('role') == 'assistant' and isinstance(m.get('content'), str) and m['content'].strip()])
    return [{'id': m.get('id'), 'text': with_sources(t, m.get('sources'))} for m in said if (t := prose(m['content']))]


def earlier(messages: list, ref: str) -> str | None:
    """An answer of this chat, as it was sent: the newest (`last_answer`), or by its id. Its prose only: never calls it printed"""
    said = answers(messages)
    if ref == 'last_answer':
        return said[-1]['text'] if said else None
    return next((m['text'] for m in said if m['id'] == ref), None)


def nearest(messages: list, content: str) -> tuple[str, float] | None:
    """The chat's answer the content is nearest to, as (its text, how near): the content written out again from an earlier answer (a
    small model copies, shortens and leaves out as it does), or run together from two of them, a draft and the final one, which is the
    newer of them. None: no answers"""
    said = answers(messages)
    if not said:
        return None
    near = [(_near(content, m['text']), i) for i, m in enumerate(said)]
    best, i = max(near, key=lambda x: (x[0], x[1]))
    # (two or more of them in it, one after another: the newest of those it holds is what was meant ("the final version"))
    held = [j for j, m in enumerate(said) if len(m['text']) >= 80 and _holds(content, m['text'])]
    if len(held) >= 2:
        return said[max(held)]['text'], max(best, SAME)
    return said[i]['text'], best


def _holds(content: str, text: str) -> bool:
    """Most of the text is in the content, word for word (in runs)"""
    a, b = ' '.join(text.split()), ' '.join(content.split())
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(x.size for x in m.get_matching_blocks()) >= 0.8 * len(a)


def _near(a: str, b: str) -> float:
    a, b = ' '.join(a.split())[:20000], ' '.join(b.split())[:20000]
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


# (a file's name in what's asked ("1706.03762.pdf", an app's page sends what's open there above the question): no request for a file)
FILENAME = re.compile(r'[\w.-]+\.(pdf|csv|txt|md)\b', re.I)
# (next-44: a format word that is what's to be found, searched, downloaded, opened, read or checked ("이 논문 PDF 찾아줘", "find the PDF of this
# paper") names a file there is, not one to make: taken out before the request is read. "PDF로 다운로드해 줘" (로: the format to make) stays)
FMT = r'(?:pdf|docx?|csv|txt|md|xlsx?|pptx?|markdown|마크다운)'
OBJECT = re.compile(r'(?<![a-z])' + FMT + r's?(?![a-z])(?:\s*파일)?(?:\s*(?:을|를|이|가|도|는|은|만|좀))?(?:\s*(?:링크|주소|원문|본문|있는지|있나|있는 ?데|어디|위치|좀))*\s*'
                    r'(?:찾|검색|다운|내려받|받아|열어|열기|읽어|읽고|읽기|확인|검증|조회|보여)|'
                    r"\b(?:find|finds|finding|search(?:ing)?(?: for)?|look(?:ing)? (?:up|for)|locate|fetch|download(?:ing)?|open(?:ing)?|read(?:ing)?|check(?:ing)?|verify(?:ing)?|show)\b"
                    r"(?:\s+(?:me|the|this|that|its|a|an|my|their|his|her|full[- ]text|original|for|of|it|whole|paper'?s?|article'?s?|\w+'s))*\s+" + FMT + r's?\b(?:\s+files?)?', re.I)


def _plain(words: str) -> str:
    """The person's words with the names of files, and format words that are what's to be found or opened, taken out"""
    return OBJECT.sub(' ', FILENAME.sub(' ', words or ''))


def wanted(words: list[str], panel: bool = False) -> bool:
    """make_file given to the server's own model: the newest words speak of a file (names of files left out), or the words before them
    did and the newest are a short yes ("응", "1번"). `panel`: a question from an app's page (ask.py), whose words begin with what's open
    there: its last line only, and a clear request (asks) (task 57: the pdfcat panel's "이 페이지 표를 설명해 줘" got a card for a .md 2/2)"""
    plain = [_plain(w) for w in words if isinstance(w, str)]
    if not plain:
        return False
    if panel:
        return asks(plain[-1].strip().split('\n')[-1])
    # (a word for a file, and one for making it, or "PDF로도" (next-44: "이 파일 이름 바꿔줘" is about a file there is))
    said = lambda p: bool(WANTS.search(p) and (ASKS.search(p) or ALSO.search(p)))
    return said(plain[-1]) or (len(plain) > 1 and len(plain[-1].strip()) <= 12 and said(plain[-2]))


def asks(words: str) -> bool:
    """The person's newest words ask for a file now (not only speak of one): to make, save, write, export or convert one; never a format
    word that's what's to be found, opened or read ("PDF 찾아줘": next-44)"""
    words = _plain(words)
    return bool(WANTS.search(words) and ASKS.search(words))


# (an answer that says a file was made or saved now: "마크다운 파일로 저장했습니다", "PDF를 만들었습니다", "파일로 만들어 두었습니다", "saved it as",
# "here is your PDF" (check-1229: 2 of 6 requests in fresh chats, with no file made). Not "저장소", "저장할게요", "저장할 수 있어요", "I can save it")
CLAIMED = re.compile(r'(?:' + KEEP + r'|생성|만들|작성|' + OUT + r'|변환)[가-힣 ]{0,6}?(?:했|었|였|됐|되었|해 ?두었|해 ?뒀|어 ?두었|어 ?뒀|어 ?놓았|어 ?놨|해 ?드렸|어 ?드렸)'
                     r'(?:습니다|어요|어|다|으니|으며|고)|'
                     r'(?:' + KEEP + r'|생성|만들|작성|' + OUT + r'|변환)[가-힣 ]{0,4}?(?:완료|끝났|마쳤)|'
                     r'(?:파일|pdf|md|마크다운|문서)[가-힣 ]{0,4}?(?:생성|저장|작성)\s*(?:완료|됨)|'
                     r"\b(?:I(?:'ve| have)?|has been|have been|was|were|is now|are now)\s+(?:now\s+|successfully\s+|also\s+)?(?:saved|created|made|exported|written|generated|converted)\b|"
                     r"\bsaved (?:it|this|that|them|the \w+|your \w+) (?:as|to|in(?:to)?)\b|"
                     r"\bhere(?:'s| is| are)\s+(?:your|the)\s+(?:\w+\s+){0,2}?(?:pdf|file|markdown|md|csv|txt|document|download)s?\b", re.I)


FILEISH = re.compile(r'파일|(?<![a-z])(?:pdf|md|csv|txt)(?![a-z])|마크다운|다운로드|내려받|\b(?:files?|markdown|download)\b', re.I)  # (a file named in the claim)


def claims_file(text: str) -> bool:
    """The answer's prose (code left out) says a file was made or saved now"""
    return bool(CLAIMED.search(re.sub(r'```.*?(```|$)', ' ', text or '', flags=re.S)))


def made_in(called: list) -> bool:
    """make_file ran in this answer: called, and not sent back for its arguments (a Wrong: "make_file was not done, as its arguments were
    wrong" made nothing; counted as a call, the notes stopped, and "저장했습니다" stood with no file: check-1229)"""
    return any(n == NAME and not str(r or '').startswith(f'{NAME} was not done') for n, r in called)


# (a chat's workspace tools (workspace.py): files there, listed, read, written, changed, deleted or made by a program run)
SPACE = frozenset({'list_files', 'read_file', 'write_file', 'edit_file', 'delete_file', 'run'})


def follow(words: str, last=lambda: None, file=lambda: None, given: bool = True):
    """For tools.rounds' `follow`: asked for a file, an answer that ends in words without make_file (gemma4:e4b wrote the text, said it was made,
    or asked what to put in it) is told to make it now; a second time, to make it of what it wrote; and if it still doesn't, askcat offers the
    make_file card itself (tools.Offer: the chat itself when the request saves the chat (this_chat), the md or txt file made just before (`file()`,
    last_file) when it asks for that one again in another format, the text this answer wrote, or the answer before (`last()`) when that's what
    was to be saved), with the format and name the request gives; the person's word on its card, as ever, before any file. Not asked for a file: only an answer that shows
    an earlier file's line as if it had made one now (`![…](askcat:<old id>)`, task 57) is told so, once. None: no make_file here"""
    # (`given`: make_file is given in this answer; not (next-44: the request isn't for a file), only a false claim of one is told, once)
    wants, told, offered, wrote, last_told = asks(words) and given, [], [], [], []

    def note(text: str, called: list):
        from . import quiet
        if made_in(called):
            return None
        if any(n in SPACE for n, _ in called):  # (the chat's workspace was used for it: "파일 보여 줘" listed its files, "파일 써 줘" wrote one, or was refused: not a file left unmade)
            return None
        wrote.append(text or '')
        if not wants:
            if told:
                return None
            if quiet.chips(text) and quiet.claims_done(text):
                told.append(1)
                return ('(From askcat, not from the person. This note is not part of the chat: never quote it or speak of it.) Your answer shows a file\'s '
                        'line (![…](askcat:…)) as if a file was made now, but make_file was not called in this answer, so no file was made: that line is '
                        'an earlier file\'s. ' + ('If the person asked for a file now, call make_file; else say' if given else 'Say') + ' it is the earlier file, and do not say one was made.')
            if claims_file(text) and FILEISH.search(text or ''):  # (a file said to be made, the request not read as one for a file: told once)
                told.append(1)
                return ('(From askcat, not from the person. This note is not part of the chat: never quote it or speak of it.) Your answer says a file was '
                        'made or saved, but make_file was not ' + ('done in this answer (its call was sent back)' if any(n == NAME for n, _ in called) else 'called in this answer')
                        + ', so no file was made. ' + ('If the person asked for a file now, call make_file now (from="this_answer" or from="last_answer" for a text '
                        'already written); else do' if given else 'Do') + ' not say a file was made.')
            return None
        if len(told) >= 2:
            if not offered:
                offered.append(1)
                if got := offer(words, '\n\n'.join(wrote), last, file):
                    return got
            # (no text to offer a card of: the model is told once more, only if it says a file was made)
            if last_told or not claims_file(text):
                return None
            last_told.append(1)
            return ('(From askcat, not from the person. This note is not part of the chat: never quote it or speak of it.) No file was made: make_file '
                    'was not ' + ('done' if any(n == NAME for n, _ in called) else 'called') + ', so what you said about a file is not true. Call make_file now, '
                    'with the whole text as content. If you cannot, tell the person plainly that no file was made.')
        told.append(1)
        if len(told) == 2 and drafted(text):  # (it wrote the text in words again: that text is the file's)
            return ('(From askcat, not from the person. This note is not part of the chat: never quote it or speak of it.) Still no file was made. Call make_file now, '
                    'with from="this_answer" and no content: what you have written in this answer becomes the file. Write nothing else first.')
        if len(told) == 2:
            return ('(From askcat, not from the person. This note is not part of the chat: never quote it or speak of it.) Still no file was made, and the person '
                    'is not asked anything more. Write the whole text yourself now, from this chat, and call make_file with it as content.')
        return ('(From askcat, not from the person. This note is not part of the chat: never quote it or speak of it.) The person asked for a file, '
                'and make_file was not called, so no file was made. Call make_file now: if you wrote its text in this answer, give from="this_answer"; '
                'to save your answer before this question, from="last_answer"; else write the whole text as content, from this chat. Do not ask what to put in it.')
    return note


# (a request's formats, by the words for them: "md랑 pdf로" gives the one named first)
FORMAT_WORDS = (('pdf', r'pdf'), ('csv', r'csv|엑셀|excel|스프레드시트|spreadsheet'), ('txt', r'txt|텍스트 ?파일|text file|plain text'), ('md', r'(?<![a-z])md(?![a-z])|마크다운|markdown'))
NAMED = re.compile(r'(?:파일 ?)?(?:이름|제목|파일명)(?:은|는|을|를|으로|로)?\s*["“\'‘「『]?([^"”\'’」』\n,]{1,60}?)["”\'’」』]?\s*(?:으로|로|이라고|라고)?\s*(?:해|하고|저장|만들|지어|,|\.|$)|'
                   r'\b(?:named|called|titled)\s+["“\'‘]?([^"”\'’\n,]{1,60}?)["”\'’]?(?=[\s,.]|$)|'
                   r'["“\'‘「『]([^"”\'’」』\n]{1,60})["”\'’」』]\s*(?:이라는|라는)\s*(?:이름|제목|파일)', re.I)


def format_of(words: str) -> str:
    """The format a request names (the one named first), md where none is"""
    plain = FILENAME.sub(' ', words or '')
    at = [(m.start(), fmt) for fmt, w in FORMAT_WORDS if (m := re.search(w, plain, re.I))]
    return min(at)[1] if at else 'md'


def name_of(words: str, text: str) -> str:
    """A file's name: as the request names it; else the text's first heading, or its title line; else 'askcat'"""
    if m := NAMED.search(words or ''):
        if got := next((g for g in m.groups() if g and g.strip()), ''):
            return got.strip()
    if h := re.search(r'^#{1,3}\s+(.+?)\s*#*\s*$', text or '', re.M):
        return re.sub(r'[*_`]', '', h.group(1))[:60].strip() or 'askcat'
    # (a title line ("제목: …", "Title: …", a line all in bold); never the first words of a sentence to the person ("네, 작성하신 리뷰를…": gemma4:e4b)
    if t := re.search(r'^\s*(?:\*\*)?(?:제목|title)(?:\*\*)?\s*[:：]\s*(.+?)\s*$|^\s*\*\*([^*\n]{3,80})\*\*\s*$', text or '', re.M | re.I):
        got = re.sub(r'[*_`"“”]', '', t.group(1) or t.group(2)).strip()
        if got:
            return got[:60]
    return 'askcat'


def offer(words: str, wrote: str, last=lambda: None, file=lambda: None):
    """The make_file call askcat offers itself, once the model was told twice and made none (follow): of the text this answer wrote, or of the
    answer before when the request saves that one and this answer wrote none; None: there's no text to make it of"""
    from .tools import Offer
    plain = not SHORTER.search(words or '') and not NEW.search(words or '')
    if plain and SAVES.search(words or '') and CHAT.search(words or ''):  # (the chat asked to be saved, as text_of reads it: its messages)
        named = NAMED.search(words or '')
        return Offer(NAME, {'name': name_of(words, '') if named else ('대화' if re.search('[가-힣]', words or '') else 'Chat'), 'format': format_of(words), 'from': 'this_chat'})
    if plain and ALSO.search(words or '') and (made_ := file()):  # (the file just made, again in another format)
        return Offer(NAME, {'name': name_of(words, made_), 'format': format_of(words), 'from': 'last_file'})
    if drafted(wrote):  # (a heading, or a Markdown block: a file's text, not words to the person (a refusal, a question back))
        ref, text = 'this_answer', _drafted(prose(wrote))
    elif SAVES.search(words or '') and (before := last()):
        ref, text = 'last_answer', before
    elif (before := last()) and claims_file(wrote) and (drafted(before) or len(before.strip()) >= 40) and not claims_file(before):
        # ("PDF로 만들어 줘" after an answer, a file said made with none made (check-1229): the answer before, the text there is; never
        # an answer that itself only said a file was made)
        ref, text = 'last_answer', before
    else:
        return None
    return Offer(NAME, {'name': name_of(words, text), 'format': format_of(words), 'from': ref})


# (askcat's own instructions written into a file: "askcat의 주요 지침 및 역할 … `read_attachment` 도구를 호출" (task 57, s1 3))
INSTRUCTED = re.compile(r'\b(?:read_attachment|read_page|web_search|ask_person|make_file|show_chart|show_function|show_3d|show_figure|draw_picture)\b|'
                        r'\[askcat[:,]|\(From askcat|From askcat, not|askcat이 덧붙인|askcat의 (?:주요 )?(?:지침|규칙|역할)', re.I)


# (content="[위에서 작성된 영어 리뷰 전문을 여기에 넣습니다.]": a call written out as words, its text left for later (task 57 A))
PLACEHOLDER = re.compile(r'[*_]*(?:[\[<{(][^\n]{0,160}[\]>})]|\.{3}|…)[*_]*')


def instructed(text: str) -> str:
    """What of askcat's instructions to the model a text copies ('' for none)"""
    m = INSTRUCTED.search(text or '')
    return m.group(0) if m else ''


def drafted(text: str) -> bool:
    """Words that are a file's text written out (a heading, or a Markdown block), not only asking back"""
    return bool(re.search(r'^#{1,3} \S', text or '', re.M) or re.search(r'^`{3,}(markdown|md)?[ \t]*$', text or '', re.M))


# (the card's words in the page's language: the drive's own name for My files, as corecat's drive words have it (ui/src/drive/words.ts))
MY_FILES = {'en': 'My files', 'ko': '내 파일'}
MORE_CHARS = {'en': '… ({n} more characters)', 'ko': '… (글자 {n}개 더 있음)'}


def tool(core, user, shown, messages: list, now_text, chat, temp: bool, permits, stepped, tongue: str = 'the language of the person', asked: str = '', lang: str = 'en'):
    """make_file, for one answer. `messages`: the chat as the page sent it (for `from`); `now_text()`: this answer's words so far; `chat()`:
    its id (none: a temporary one's); `stepped(step)`: the answer's Undo told of the step (plugin.py)"""
    from .tools import Tool
    n = [0]

    made_now: list[tuple[str, str]] = []  # (the files made in this answer: (format, text))

    def text_of(a) -> tuple[str, str]:
        ref = str(a.get('from') or '').strip()
        plain = not SHORTER.search(asked) and not NEW.search(asked)
        if not ref and plain and SAVES.search(asked) and CHAT.search(asked):  # (the chat asked to be saved: the chat itself, whatever the model wrote)
            ref = 'this_chat'
        elif not ref and plain and ALSO.search(asked) and last_file(core, user, messages, made_now, newest=True):  # (made just before: in the answer before this question)
            ref = 'last_file'
        if ref == 'this_chat':
            got = chat_text(messages, str(a.get('name') or ''), tongue, lambda nid: _name_of(core, nid))
            if not got:
                raise Bad('from: this chat has nothing in it yet to save. Give the whole text as content instead.')
            return got, ref
        if ref == 'last_file':
            got = last_file(core, user, messages, made_now)
            if not got:
                raise Bad('from: no Markdown or text file was made in this chat yet to take. Give the whole text as content instead.')
            return got, ref
        if ref:
            got = now_text() if ref == 'this_answer' else earlier(messages, ref)
            got = _drafted(prose(got)) if ref == 'this_answer' and got else got
            if not got:
                raise Bad(f'from: there is no {"answer yet in this answer" if ref == "this_answer" else "earlier answer" if ref == "last_answer" else "answer " + repr(ref[:40])} to take. '
                          'Give the whole text as content instead.')
            return got, ref
        content = a.get('content')
        if not isinstance(content, str) or not content.strip():
            raise Bad('Give the whole text as content, or from="last_answer" to save your answer before this question.')
        content = (prose(content) or content) if CALL.search(content) or leaked.json_calls(content) else content  # (a call it printed among the text: never in the file)
        # (an answer before, written out again (a small model shortens it as it copies, and leaves things out; or runs a draft and the
        # final one together): that answer, whole. Asked to save one ("아까 쓴 문단 저장해 줘"), less near is enough)
        if not SHORTER.search(asked) and (got := nearest(messages, content)) and got[1] >= (SAVED if SAVES.search(asked) and not NEW.search(asked) else SAME):
            return got[0], 'last_answer' if got[0] == earlier(messages, 'last_answer') else 'earlier'
        return content, ''

    def plan(v, a):
        try:
            fmt = str(a.get('format') or '').lower().lstrip('.').strip()
            if fmt not in FORMATS:
                m = re.search(r'\.(md|txt|csv|pdf)$', str(a.get('name') or ''), re.I)
                fmt = m.group(1).lower() if m and not fmt else fmt
            if fmt in ('markdown',):
                fmt = 'md'
            if fmt not in FORMATS:
                raise Bad('format is one of: md, txt, csv, pdf.')
            text, ref = text_of(a)
            text = unfenced(text)
            if not ref and PLACEHOLDER.fullmatch(text.strip()):
                raise Bad('content is only a placeholder. Give the whole text as content, or from="last_answer" to save your answer before this question.')
            if not ref and (said := instructed(text)):
                raise Bad(f'The content copies what askcat told you ("{said}"), which is not for the person. Write only what they asked for.')
            if len(text) > MOST_TEXT:
                raise Bad(f'That is too long for one file ({len(text)} characters; {MOST_TEXT} at most).')
            if fmt == 'csv':
                check_csv(text)
            name, folder = clean_name(a.get('name') or '', fmt), clean_folder(a.get('folder'))
            # (a folder only where the person named it: a small model makes one up now and then ("Summary"), and the files of one chat
            # end up in two places)
            if folder and not all(p.lower() in (asked or '').lower() for p in folder):
                folder = ()
        except Bad as e:
            from .tools import Wrong
            return Wrong(f'{NAME} was not done, as its arguments were wrong: {e} Call {NAME} again now with that fixed; do not tell the person it cannot be done.')
        where = '/'.join([MY_FILES.get(lang, MY_FILES['en']), 'AppData', made.APP, FOLDER, *folder, name])
        seen = text if len(text) <= SHOWN else text[:SHOWN] + '\n' + MORE_CHARS.get(lang, MORE_CHARS['en']).format(n=len(text) - SHOWN)
        return f'{where}\n\n{seen}', {'name': name, 'format': fmt, 'text': text, 'folder': list(folder), 'from': ref}

    async def run(v, a, once) -> str:
        import asyncio
        if permits.mode_now() == 'plan':
            return 'Not done: the person has chosen "Plan only". Put this in the plan instead, as a step.'
        if n[0] >= MOST_PER_ANSWER:
            return 'No more files in this answer.'
        n[0] += 1
        try:
            node = await asyncio.to_thread(write, core, user, a['name'], a['format'], a['text'], tuple(a['folder']), chat(), temp, stepped)
        except Bad as e:
            return f'{NAME} failed: {e}'
        except Exception as e:
            from corecat.storage.store import StoreError
            if isinstance(e, (OSError, StoreError)):
                return f'{NAME} failed: there is no room on the server for the file. Tell the person so, in {tongue}.'
            print(f'askcat: a file could not be made: {type(e).__name__}: {e}')
            return f'{NAME} failed ({type(e).__name__}). Tell the person so, in {tongue}, in one sentence.'
        if a['format'] in ('md', 'txt'):
            made_now.append((a['format'], a['text']))
        shown.file(node, node['name'], NAME, {'name': a['name'], 'format': a['format'], **({'from': a['from']} if a['from'] else {})}, chars=len(a['text']))
        return (f'Made "{node["name"]}" ({len(a["text"])} characters of text): the person sees it in your answer, to open or download, and it is in their '
                f'My files (AppData/{made.APP}/{FOLDER}). In later answers, read it with read_attachment. Now say so in one or two short sentences, in {tongue}. Do not write its text again.')

    st = lambda d: {'type': 'string', 'description': d}
    return Tool(NAME, f'{WHAT} Write the file in {tongue}, as the person writes, unless they ask for another language.', {
        'name': st('The file\'s name, such as "ResNet review" or "회의록"'),
        'format': {'type': 'string', 'enum': list(FORMATS), 'description': 'md, txt, csv or pdf'},
        'content': st('The whole text of the file (Markdown for md and pdf; for csv, a header row and rows separated by commas). Leave it out to save an answer already written: give from'),
        'from': st('Instead of content: "last_answer" (your answer before this question), "this_answer" (what you have written in this answer so far), '
                   '"this_chat" (the whole chat, its messages as they are) or "last_file" (the md or txt file made last in this chat)'),
        'folder': st('A folder for it in the person\'s files, only one they named, such as "Reviews"; else left out')},
        run, 'change', plan, optional=('content', 'from', 'folder'),
        # (its card says, before it's approved, that it can be undone: one of corecat's steps, where there are steps)
        also=lambda v, a: {'step': True} if getattr(core, 'steps', None) is not None else None)


def write(core, user, name: str, fmt: str, text: str, folder: tuple, chat: str | None, temp: bool, stepped=None) -> dict:
    """The file put in My files, noted as askcat's own, and (unless it was there already, the person's: corecat answers with that one) made one
    step to undo. The node"""
    from types import SimpleNamespace
    data = body(fmt, text, name.rsplit('.', 1)[0])
    put_at = time.time()
    node = core.store.ingest(user['id'], made.APP, data, name, type=FORMATS[fmt], folder=(FOLDER, *folder))
    node = {**node, 'type': node.get('type') or FORMATS[fmt]}
    if made.note(core, user['id'], node['id'], 'file', chat, temp, since=put_at) and getattr(core, 'steps', None) is not None:
        with core.steps.open(SimpleNamespace(user=user, app=made.APP), {'en': f'Make {node["name"]}', 'ko': f'{node["name"]} 만들기'}) as step:
            step.undo({'k': 'file', 'node': node['id'], 'sha256': made.sha_of(core.db, node['id'])})
        if stepped is not None and step.saved and step.changes:
            from .apptools import step_of
            if s := step_of(step.public()):
                stepped(s)
    return node


def undo(core, user, changes: list, direction: str) -> dict:
    """askcat's steps (corecat's @app.undo): a file make_file made, put in the trash (undo) or brought back (redo); left as it is if it's not
    askcat's own as it was made any more (named, moved, written anew, used by another app)"""
    from corecat.storage.store import StoreError
    who, done, skipped = made._who(core, user['id']), 0, []
    for c in changes:
        nid = c.get('node') if isinstance(c, dict) and c.get('k') == 'file' else None
        if not nid or not who:
            skipped.append({'id': str(nid or ''), 'why': 'not a file'})
            continue
        why = made.still_made(core, user['id'], nid, c.get('sha256'))
        if why:
            skipped.append({'id': nid, 'why': why})
            continue
        try:
            n = core.store.node(nid)
            if direction == 'undo' and not core.store.in_trash(n):
                core.store.trash(who, nid)
            elif direction == 'redo' and core.store.in_trash(n):
                core.store.restore(who, nid)
            done += 1
        except StoreError as e:
            skipped.append({'id': nid, 'why': e.detail})
    return {'done': done, 'skipped': skipped}
