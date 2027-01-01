"""The fonts make_file writes PDFs with (apps/plugin/askcat_server/fonts), made once from corecat's own copies of CSW Studio's fonts, so a
PDF has the same letters as the pages: Archivo for Latin letters, Pretendard for Korean (both SIL Open Font License 1.1).

corecat keeps them as the web has them: variable fonts (a weight axis), as WOFF2, Pretendard in many small pieces by Unicode range. A PDF
library reads TrueType, so each is made here into two static TrueType fonts, regular (400) and bold (700): the pieces instanced at that
weight and merged into one font. That is a Modified Version under the OFL, and Pretendard's licence reserves its name: the Korean font is
renamed (CSW Hangul), as the OFL asks. Each licence is kept beside the fonts.

Run by hand when corecat's fonts change (it isn't part of the build). Needs fontTools with WOFF2 (pip install fonttools brotli):

    python tools/pdf_fonts.py ../corecat/ui/src/fonts
"""
import sys
import tempfile
from pathlib import Path

from fontTools.merge import Merger
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'apps/plugin/askcat_server/fonts'
WEIGHTS = {'regular': 400, 'bold': 700}
# (the file's name, its pieces' folder and their names, and the family name it's given)
FAMILIES = [('latin', 'archivo', 'archivo-*.woff2', 'Archivo'), ('korean', 'pretendard', 'PretendardVariable.subset.*.woff2', 'CSW Hangul')]


def _static(path: Path, weight: int, into: Path) -> Path:
    f = TTFont(path)
    if 'fvar' in f:
        f = instantiateVariableFont(f, {a.axisTag: (weight if a.axisTag == 'wght' else a.defaultValue) for a in f['fvar'].axes}, updateFontNames=False)
    f.flavor = None
    for t in ('STAT', 'MVAR', 'HVAR', 'avar'):
        if t in f:
            del f[t]
    out = into / f'{path.stem}-{weight}.ttf'
    f.save(out)
    return out


def _named(font: TTFont, family: str, style: str):
    """Its names as one family of two styles"""
    full, ps = f'{family} {style.title()}', f"{family.replace(' ', '')}-{style.title()}"
    for rec in list(font['name'].names):
        if rec.nameID in (1, 16):
            rec.string = family
        elif rec.nameID in (2, 17):
            rec.string = style.title()
        elif rec.nameID == 3:
            rec.string = f'{ps};askcat'
        elif rec.nameID == 4:
            rec.string = full
        elif rec.nameID == 6:
            rec.string = ps
    font['OS/2'].usWeightClass = WEIGHTS[style]


def main(fonts: str):
    src = Path(fonts)
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for key, folder, pattern, family in FAMILIES:
            pieces = sorted((src / folder).glob(pattern))
            if not pieces:
                raise SystemExit(f'no {pattern} in {src / folder}')
            for style, weight in WEIGHTS.items():
                statics = [str(_static(p, weight, tmp)) for p in pieces]
                font = Merger().merge(statics) if len(statics) > 1 else TTFont(statics[0])
                _named(font, family, style)
                out = OUT / f'{key}-{style}.ttf'
                font.save(out)
                print(f'{out.relative_to(ROOT)}: {out.stat().st_size // 1024} KB, {len(font.getBestCmap())} characters')
            (OUT / f'OFL-{folder}.txt').write_bytes((src / folder / 'OFL.txt').read_bytes())


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else str(ROOT.parent / 'corecat/ui/src/fonts'))
