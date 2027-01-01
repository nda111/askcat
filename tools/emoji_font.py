"""The colour emoji font make_file writes PDFs with (apps/plugin/askcat_server/fonts/emoji.ttf), made once from Noto Color Emoji's official
COLRv1 build (SIL Open Font License 1.1), and the list of the emoji sequences in it (fonts/emoji-sequences.txt).

fpdf2 draws a COLRv1 font in colour (as Type 3 glyphs), but it lays out text one character at a time: without HarfBuzz it never applies the
font's ligatures, so a sequence (a ZWJ family, a skin tone, a flag, a keycap) would come out as its pieces. So each sequence's glyph is
given a character of its own here, in the Supplementary Private Use Area (from U+F0000), added to the font's cmap; glyphs.py writes a
sequence as that character, and fpdf2 draws its one glyph. Which glyph a sequence is was found by shaping it with HarfBuzz, as a browser
does, for every sequence in Unicode's emoji-test.txt. Nothing else in the font is changed but its names: a Modified Version under the OFL,
renamed (CSW Emoji) so it isn't taken for Google's own Noto Color Emoji (the licence reserves no name, but Noto is Google's).

Run by hand when a new Noto Color Emoji is taken (it isn't part of the build). Needs fontTools and uharfbuzz (pip install fonttools
uharfbuzz), and the two files, each from its official place, checked against SOURCES below:

    python tools/emoji_font.py Noto-COLRv1.ttf emoji-test.txt
"""
import hashlib
import sys
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'apps/plugin/askcat_server/fonts'
FAMILY, PS = 'CSW Emoji', 'CSWEmoji-Regular'
FIRST = 0xF0000  # (the sequences' own characters: Supplementary Private Use Area-A)
VS16 = 0xFE0F
# (the files this font is made from, as they were taken, and where from)
SOURCES = {
    'Noto-COLRv1.ttf': ('b8e25ea68db82f9e4d0aee921f4420be2be39887bd5c893a2ad98710531f9d0c',
                        'https://github.com/googlefonts/noto-emoji/raw/v2026-09-24-unicode18_0/2D/fonts/Noto-COLRv1.ttf'),
    'emoji-test.txt': ('8f3735cda1f92a779d78af67cf86066bb1f07143dc22f2ac29394d9bc57ab21a', 'https://www.unicode.org/Public/18.0.0/emoji/emoji-test.txt'),
}


def _sequences(test: Path):
    """Each emoji in emoji-test.txt, as code points, and whether it's shown as text unless VS16 follows (its fully-qualified form ends
    with VS16 and is one letter besides)"""
    out, text = [], set()
    for line in test.read_text(encoding='utf-8').splitlines():
        if line.startswith('#') or ';' not in line:
            continue
        cps, rest = line.split(';', 1)
        seq = tuple(int(x, 16) for x in cps.split())
        status = rest.split('#')[0].strip()
        out.append(seq)
        if status == 'fully-qualified' and len(seq) == 2 and seq[1] == VS16:
            text.add(seq[0])
    return out, text


def main(font_path: str, test_path: str):
    import uharfbuzz as hb
    for path, (want, where) in zip((font_path, test_path), SOURCES.values()):
        if (got := hashlib.sha256(Path(path).read_bytes()).hexdigest()) != want:
            raise SystemExit(f'{path}: sha256 {got}, not the one taken ({want}). Take it from {where}, or update SOURCES')
    face = hb.Face(hb.Blob.from_file_path(font_path))
    hfont = hb.Font(face)
    font = TTFont(font_path, recalcTimestamp=False)  # (the same file each time it's made)
    order = font.getGlyphOrder()
    seqs, text = _sequences(Path(test_path))
    glyph_of: dict[tuple, str] = {}
    lost = []
    for seq in seqs:
        buf = hb.Buffer()
        buf.add_codepoints(list(seq))
        buf.guess_segment_properties()
        hb.shape(hfont, buf, {})
        drawn = [i.codepoint for i, p in zip(buf.glyph_infos, buf.glyph_positions) if p.x_advance > 0]
        if len(drawn) != 1 or drawn[0] == 0:
            lost.append(seq)
            continue
        key = tuple(c for c in seq if c != VS16)
        name = order[drawn[0]]
        if glyph_of.setdefault(key, name) != name:
            print(f'{" ".join(f"{c:X}" for c in key)}: two glyphs ({glyph_of[key]}, {name}); the first kept')
    cmap = font['cmap']
    best = font.getBestCmap()
    big = cmap.getcmap(3, 10)
    if big is None:
        big = CmapSubtable.newSubtable(12)
        big.platformID, big.platEncID, big.language, big.cmap = 3, 10, 0, dict(best)
        cmap.tables.append(big)
    taken = set(best)
    lines, code = [], FIRST
    for key in sorted(glyph_of, key=lambda k: (len(k), k)):
        while code in taken:
            code += 1
        big.cmap[code] = glyph_of[key]
        lines.append(f'{code:X} {" ".join(f"{c:X}" for c in key)}' + (' text' if len(key) == 1 and key[0] in text else ''))
        code += 1
    for rec in font['name'].names:
        if rec.nameID in (1, 4, 16, 21):
            rec.string = FAMILY
        elif rec.nameID in (2, 17):
            rec.string = 'Regular'
        elif rec.nameID == 3:
            rec.string = f'{PS};askcat'
        elif rec.nameID == 6:
            rec.string = PS
    out = OUT / 'emoji.ttf'
    font.save(out)
    head = ('# The emoji sequences in emoji.ttf (tools/emoji_font.py; not by hand), one a line: the character it is drawn as (U+F0000 on),\n'
            '# then its code points without VS16 (U+FE0F), hex. "text": shown as text unless VS16 follows, if the text fonts have it.\n')
    (OUT / 'emoji-sequences.txt').write_text(head + '\n'.join(lines) + '\n', encoding='utf-8')
    print(f'{out.relative_to(ROOT)}: {out.stat().st_size // 1024} KB, {len(lines)} emoji ({len(seqs)} forms in emoji-test.txt), '
          f'{len(lost)} not one glyph{": " + ", ".join(" ".join(f"{c:X}" for c in s) for s in lost[:10]) if lost else ""}')
    print(f'sha256 of emoji.ttf: {hashlib.sha256(out.read_bytes()).hexdigest()}')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
