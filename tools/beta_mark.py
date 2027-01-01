"""The handwritten "Beta" beside askcat's wordmark, drawn once from a font's outlines into an SVG path, so no font is shipped for it.

Run by hand when the mark is to change (it isn't part of the build):

    python tools/beta_mark.py path/to/Caveat-Bold.ttf

The font is Caveat (SIL Open Font License 1.1), from its own repository, https://github.com/googlefonts/caveat (fonts/ttf). It writes
apps/web/src/betaMark.ts (the path, for the page) and apps/web/public/icons/beta.svg (the same, for privacy.html). Caveat's licence is
kept beside them as apps/web/src/beta-OFL.txt, which the build puts in THIRD_PARTY_NOTICES.txt. Needs fontTools (pip install fonttools).
"""
import sys
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
WORD = 'Beta'


def main(font_path: str) -> None:
    font = TTFont(font_path)
    glyphs, cmap, hmtx = font.getGlyphSet(), font.getBestCmap(), font['hmtx']
    names = [cmap[ord(ch)] for ch in WORD]
    # (the letters side by side by their advances, y turned down as SVG's is; a whole number of font units)
    bounds, x = BoundsPen(glyphs), 0
    for name in names:
        glyphs[name].draw(TransformPen(bounds, (1, 0, 0, 1, x, 0)))
        x += hmtx[name][0]
    x0, y0, x1, y1 = bounds.bounds
    pen, x = SVGPathPen(glyphs, ntos=lambda v: ('%.1f' % v).rstrip('0').rstrip('.')), 0
    for name in names:
        glyphs[name].draw(TransformPen(pen, (1, 0, 0, -1, x - x0, y1)))
        x += hmtx[name][0]
    d, w, h = pen.getCommands(), round(x1 - x0), round(y1 - y0)
    head = f'// Written by tools/beta_mark.py from Caveat Bold (SIL OFL 1.1, apps/web/src/beta-OFL.txt): "{WORD}" as one path. Not by hand.\n'
    (ROOT / 'apps/web/src/betaMark.ts').write_text(f"{head}export const BETA_VIEW = '0 0 {w} {h}'\nexport const BETA_PATH = '{d}'\n")
    (ROOT / 'apps/web/public/icons/beta.svg').write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}"><path d="{d}"/></svg>\n')
    print(f'{WORD}: {w} x {h} units, {len(d)} characters of path')


if __name__ == '__main__':
    main(sys.argv[1])
