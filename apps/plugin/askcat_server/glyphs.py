"""The letters a PDF askcat makes can show (makefile.py): its fonts are CSW Studio's own (Archivo, then CSW Hangul), then CSW Emoji (Noto
Color Emoji's, fonts/emoji.ttf), whose emoji fpdf2 draws in colour. fpdf2 lays text out one character at a time and applies no ligatures,
so an emoji of several code points (a ZWJ family, a skin tone, a flag, a keycap, one with VS16) is written as the one character its glyph
has in CSW Emoji (fonts/emoji-sequences.txt; both made by tools/emoji_font.py). An emoji that is text unless VS16 follows (©, ↔, ❤)
stays the text fonts' when they have it and no VS16 asks for colour; VS15 asks for text.

A letter no font has would be dropped without a word (s6: a report's 📚 gone), so each is written instead as its name, in brackets, where
it was: "[name]". Joiners and variation selectors left over, which only shape an emoji, go with it."""
import functools
import unicodedata
from pathlib import Path

FONTS = Path(__file__).parent / 'fonts'
TEXT_FONTS = ('latin-regular.ttf', 'korean-regular.ttf')
EMOJI_FONT = 'emoji.ttf'
VS15, VS16 = 0xFE0E, 0xFE0F
SHAPERS = {0x200D, VS15, VS16, 0x20E3} | set(range(0x1F3FB, 0x1F400))  # (zero width joiner, variation selectors, keycap, skin tones)


def _cmap(name: str) -> set:
    from fontTools.ttLib import TTFont
    with TTFont(FONTS / name, lazy=True) as f:
        return set(f.getBestCmap() or {})


@functools.cache
def _has() -> frozenset:
    """What the text fonts have"""
    out = set()
    for name in TEXT_FONTS:
        out |= _cmap(name)
    return frozenset(out)


class Emoji:
    def __init__(self, seqs: dict, text: frozenset, has: frozenset):
        self.seqs = seqs  # (code points without VS16 → the character drawn)
        self.text = text  # (shown as text by default)
        self.has = has  # (every character the font has)
        self.starts = frozenset(k[0] for k in seqs)
        self.longest = max(map(len, seqs), default=0)


@functools.cache
def _emoji() -> Emoji:
    """The emoji font's sequences; none if it can't be read (emoji are then written as their names)"""
    try:
        has = frozenset(_cmap(EMOJI_FONT))
        seqs, text = {}, set()
        for line in (FONTS / 'emoji-sequences.txt').read_text(encoding='utf-8').splitlines():
            if not line or line.startswith('#'):
                continue
            bits = line.split()
            is_text = bits[-1] == 'text'
            key = tuple(int(x, 16) for x in bits[1:len(bits) - is_text])
            seqs[key] = chr(int(bits[0], 16))
            if is_text:
                text.add(key[0])
        return Emoji(seqs, frozenset(text), has)
    except Exception as e:
        print(f'askcat: the PDFs\' emoji font is not there ({type(e).__name__}): emoji are written as their names')
        return Emoji({}, frozenset(), frozenset())


def _named(c: str) -> str:
    name = unicodedata.name(c, '')
    return f"[{name.lower()}]" if name else '[?]'


def _match(cps: list[int], i: int, em: Emoji) -> tuple[tuple, int] | None:
    """The longest emoji at cps[i], VS16 inside it skipped, and where it ends (with a VS16 just after it)"""
    key, ends, j = [], [], i
    while j < len(cps) and len(key) < em.longest:
        if cps[j] == VS16 and key:
            j += 1
            ends[-1] = j
            continue
        if cps[j] in (VS15, VS16):
            break
        key.append(cps[j])
        j += 1
        ends.append(j)
    for n in range(len(key), 0, -1):
        if tuple(key[:n]) in em.seqs:
            return tuple(key[:n]), ends[n - 1]
    return None


def _said(key: tuple) -> str:
    """An emoji as words: its letters' names, without what only shapes it"""
    names = [unicodedata.name(chr(c), '').lower() for c in key if c not in SHAPERS and unicodedata.category(chr(c)) != 'Cf']
    return f"[{', '.join(n for n in names if n) or '?'}]"


def shown(text: str, said: dict | None = None, room: int | None = None) -> str:
    """The text with each emoji as the one character CSW Emoji draws it with, and each letter no font has written as its name, visibly
    (letters they have, spaces and line ends as they are). said, if given, gets each emoji character → what was written (a PDF reader
    copies that). room: how many different emoji at most (fpdf2 draws a colour font as one Type 3 font, of 255 glyphs); the rest as words"""
    try:
        has = _has()
    except Exception:  # (the fonts can't be read: as it is, as before)
        return text
    em = _emoji()
    cps = [ord(c) for c in text]
    out, i = [], 0
    while i < len(cps):
        o = cps[i]
        if o in em.starts and (m := _match(cps, i, em)):
            key, end = m
            colour = len(key) > 1 or end - i > len(key)  # (a sequence, or VS16 asked for it)
            if not colour and end < len(cps) and cps[end] == VS15 and o in has:
                out.append(chr(o))  # (text asked for: the letter, its selector gone)
                i = end + 1
            elif not colour and o in em.text and o in has:
                out.append(chr(o))  # (text unless asked otherwise, and the text fonts have it)
                i = end
            else:
                drawn = em.seqs[key]
                if said is not None and drawn not in said and room is not None and len(said) >= room:
                    out.append(_said(key))  # (no room left in the font for another)
                else:
                    if said is not None:
                        said.setdefault(drawn, text[i:end])
                    out.append(drawn)
                i = end + (end < len(cps) and cps[end] == VS15)  # (text asked for, but only the emoji font has it: in colour, its selector gone)
            continue
        c = text[i]
        i += 1
        if o < 0x80 or o in has:
            out.append(c)
        elif o in SHAPERS:
            continue  # (shows nothing by itself)
        elif (cat := unicodedata.category(c)) in ('Zs', 'Zl', 'Zp', 'Cc', 'Cf'):
            out.append(' ' if cat == 'Zs' else '\n' if cat in ('Zl', 'Zp') else '')
        elif o in em.has and (said is None or room is None or c in said or len(said) < room):
            out.append(c)  # (the emoji font's only, as a regional indicator by itself)
            if said is not None:
                said.setdefault(c, c)
        else:
            out.append(_named(c))
    return ''.join(out)
