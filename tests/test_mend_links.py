"""The page's file links in an answer's words (apps/web/src/shows.ts mendLinks, next-44): a well-formed [name](askcat:<id>) kept, for Markdown.tsx
to draw as the file's chip (or its name); a stray "](askcat:…)" whose "[" is missing taken out with its address; code left as it is.
Run with Node's own TypeScript (types stripped): uv run python tests/test_mend_links.py"""
import _folder  # (first)
import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SHOWS = (ROOT / 'apps/web/src/shows.ts').as_uri()
CASES = [
    ('whiskers_growth_data.csv](askcat:50e6261c0a1b)\n\n![whiskers_growth_data](askcat:50e6261c0a1b)', 'whiskers_growth_data.csv\n\n![whiskers_growth_data](askcat:50e6261c0a1b)'),
    ('See [the file](askcat:n0de1) here.', 'See [the file](askcat:n0de1) here.'),
    ('파일: 보고서.md](askcat:abc_12', '파일: 보고서.md'),
    ('Two: [a](askcat:x1) and b.csv](askcat:x2).', 'Two: [a](askcat:x1) and b.csv.'),
    ('```\nx](askcat:keep)\n```\n`y](askcat:keep)`', '```\nx](askcat:keep)\n```\n`y](askcat:keep)`'),
    ('No links at all.', 'No links at all.'),
]
node = shutil.which('node') or str(ROOT / '.venv/bin/node')
script = f"import {{ mendLinks }} from {json.dumps(SHOWS)}; const cases = {json.dumps([c for c, _ in CASES])}; console.log(JSON.stringify(cases.map(mendLinks)))"
got = json.loads(subprocess.run([node, '--experimental-strip-types', '--no-warnings', '--input-type=module', '-e', script], capture_output=True, text=True, check=True).stdout)
bad = [(c, g, w) for (c, w), g in zip(CASES, got) if g != w]
if bad:
    print('FAIL', bad)
    sys.exit(1)
print(f'test_mend_links: {len(CASES)} checks passed')
