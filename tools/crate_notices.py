"""The Rust crates the terminal app (apps/cli) is linked with, and their licences, written to apps/cli/THIRD_PARTY_CRATES.txt; the page's
build (apps/web/vite.config.ts) puts that file in THIRD_PARTY_NOTICES.txt after the page's own packages.

Reproducible from the lock alone: `cargo metadata --locked` (the crates as Cargo.lock has them, for Linux x86_64, the one build there is
now), walked from askcat's own crate through its normal dependencies only (not those only for building or testing it), leaving out
procedural macros (they run while it's built and aren't in the program). Each crate's licence as its Cargo.toml says, and the texts of
its own licence files (LICENSE*, LICENCE*, COPYING*, NOTICE*, UNLICENSE), read from Cargo's copy of it; a text word for word the same
as one given above for another crate is said to be so, not written again. Nothing is fetched but what cargo fetches for the lock.

Run (after changing apps/cli/Cargo.toml or Cargo.lock):  python3 tools/crate_notices.py   (--check: only says whether the file is as it
would be written)"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / 'apps/cli'
OUT = CLI / 'THIRD_PARTY_CRATES.txt'
TARGET = 'x86_64-unknown-linux-gnu'
FILES = re.compile(r'^(LICEN[CS]E|COPYING|NOTICE|UNLICENSE)([-_.].*)?$', re.I)


def crates() -> list[dict]:
    meta = json.loads(subprocess.run(['cargo', 'metadata', '--format-version', '1', '--locked', '--filter-platform', TARGET, '--manifest-path', str(CLI / 'Cargo.toml')],
                                     check=True, capture_output=True, text=True).stdout)
    packages = {p['id']: p for p in meta['packages']}
    nodes = {n['id']: n for n in meta['resolve']['nodes']}
    root = meta['resolve']['root']
    seen, todo = set(), [root]
    while todo:
        at = todo.pop()
        for d in nodes[at]['deps']:
            if not any(k['kind'] is None for k in d['dep_kinds']):  # (only for building it, or testing it)
                continue
            if d['pkg'] in seen:
                continue
            p = packages[d['pkg']]
            if any('proc-macro' in t['kind'] for t in p['targets']):  # (run while it's built: not in the program)
                continue
            seen.add(d['pkg'])
            todo.append(d['pkg'])
    return sorted((packages[i] for i in seen), key=lambda p: (p['name'], p['version']))


def text() -> str:
    parts, first = [], {}  # (a licence's text written once: a crate with the same text, word for word, says whose it is)
    for p in crates():
        here = Path(p['manifest_path']).parent
        files = sorted(f for f in here.iterdir() if f.is_file() and FILES.match(f.name))
        head = f"{p['name']} {p['version']} ({p.get('license') or 'see its licence file'})"
        bodies = []
        for f in files:
            b = f.read_text(errors='replace').strip()
            if not b or any(b == x for _, x in bodies):
                continue
            key = ' '.join(b.split())
            bodies.append((f.name, b if key not in first else f'({f.name}: word for word the text given above with {first[key]})'))
            first.setdefault(key, f"{p['name']} {p['version']}")
        bodies = [b for _, b in bodies]
        parts.append('\n\n'.join([head, *bodies]) if bodies else f"{head}\n\n(The crate has no licence file of its own; its licence is {p.get('license') or 'not said'}{', ' + p['repository'] if p.get('repository') else ''}.)")
    return ('askcat (the terminal app, apps/cli) is linked with the Rust crates below, each under its own licence.\n'
            'This part is written by tools/crate_notices.py from apps/cli/Cargo.lock.\n\n' + f"\n\n{'-' * 80}\n\n".join(parts) + '\n')


if __name__ == '__main__':
    now = text()
    if '--check' in sys.argv[1:]:
        same = OUT.exists() and OUT.read_text() == now
        print('as it would be written' if same else f'{OUT.relative_to(ROOT)} is not as it would be written: run python3 tools/crate_notices.py')
        sys.exit(0 if same else 1)
    OUT.write_text(now)
    print(f'{OUT.relative_to(ROOT)}: {now.count(chr(10) + "-" * 80) + 1} crates')
