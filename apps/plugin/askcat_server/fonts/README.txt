The fonts make_file writes PDFs with (makefile.py), made by tools/pdf_fonts.py from the official files CSW Studio's pages use (corecat's
ui/src/fonts): each variable WOFF2 font instanced at weights 400 and 700 and its pieces merged into one TrueType font. The emoji font is
made by tools/emoji_font.py from Noto Color Emoji's official COLRv1 build.

- latin-regular.ttf, latin-bold.ttf: Archivo (Copyright 2020 The Archivo Project Authors), SIL Open Font License 1.1: OFL-archivo.txt.
- korean-regular.ttf, korean-bold.ttf: "CSW Hangul", a Modified Version of Pretendard 1.3.9 (Copyright (c) 2021, Kil Hyung-jin, with
  Reserved Font Name Pretendard), SIL Open Font License 1.1: OFL-pretendard.txt. Renamed, as the licence asks of a Modified Version.
- emoji.ttf: "CSW Emoji", a Modified Version of Noto Color Emoji 2.057 (Copyright 2022 Google Inc.), SIL Open Font License 1.1:
  OFL-noto-emoji.txt. Made from Noto-COLRv1.ttf of the release v2026-09-24-unicode18_0, as Google published it:
  https://github.com/googlefonts/noto-emoji/raw/v2026-09-24-unicode18_0/2D/fonts/Noto-COLRv1.ttf
  (sha256 b8e25ea68db82f9e4d0aee921f4420be2be39887bd5c893a2ad98710531f9d0c), and OFL-noto-emoji.txt is that release's 2D/fonts/LICENSE.
  Changed: a character of its own (U+F0000 on) for each emoji sequence's glyph, in its cmap, so fpdf2, which applies no ligatures, can
  draw it; and its names, so it isn't taken for Google's own. emoji-sequences.txt lists those characters (from Unicode's emoji-test.txt
  18.0). Nothing is fetched when askcat runs.

They stay under the SIL Open Font License 1.1, not askcat's licence.
