#!/usr/bin/env python3
"""release_files.py's check, against a stub `gh` on PATH over a release kept in a folder (no network, no token).

  test_release_files.py ATTACHED [BUILT]

ATTACHED: the release's files as they would be put on it by hand (the server wheel, the mcp wheel and the CLI), e.g. the local stage's.
BUILT: CI's own build of them (default: ATTACHED's copies). CI runs it with its dist as both.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / 'release_files.py'
TAG = 'v9.9.9'
TIME = re.compile(rb'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z')

STUB = r'''#!/usr/bin/env python3
import json, os, shutil, sys
from pathlib import Path
root = Path(os.environ['FAKE_GH'])
with open(root / 'log', 'a') as f:
    f.write(json.dumps(sys.argv[1:]) + '\n')
a = sys.argv[1:]
if a[:1] != ['release']:
    sys.exit('stub gh: only `gh release`')
rel = root / 'releases' / a[2]
if not rel.is_dir():
    print('release not found', file=sys.stderr); sys.exit(1)
assets = rel / 'assets'
draft = (rel / 'draft').is_file()
if a[1] == 'view':
    print(json.dumps({'isDraft': draft, 'assets': [{'name': p.name, 'size': p.stat().st_size} for p in sorted(assets.iterdir())]}))
elif a[1] == 'download':
    d = Path(a[a.index('--dir') + 1]); d.mkdir(parents=True, exist_ok=True)
    for p in sorted(assets.iterdir()):
        if (d / p.name).exists():
            sys.exit(f'{p.name} exists')
        shutil.copyfile(p, d / p.name)
elif a[1] == 'edit' and a[3:] == ['--draft=false']:
    (rel / 'draft').unlink(missing_ok=True)
else:
    sys.exit('stub gh: not allowed here: ' + ' '.join(a))
'''


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def rezip(src, dst, change=None, fix_record=True, date=(2030, 1, 2, 3, 4, 6)):
    """the wheel written again: other timestamps, the files in reverse order; `change` (name, bytes to add) alters one file"""
    with zipfile.ZipFile(src) as z:
        items = [(i.filename, z.read(i)) for i in z.infolist() if not i.is_dir()]
    if change:
        items = [(n, d + change[1] if n == change[0] else d) for n, d in items]
        if fix_record:
            rec = next(n for n, _ in items if n.endswith('.dist-info/RECORD'))
            lines = []
            for n, d in items:
                if n == rec:
                    lines.append(f'{n},,')
                else:
                    h = base64.urlsafe_b64encode(hashlib.sha256(d).digest()).rstrip(b'=').decode()
                    lines.append(f'{n},sha256={h},{len(d)}')
            items = [(n, ('\n'.join(lines) + '\n').encode() if n == rec else d) for n, d in items]
    with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, d in reversed(items):
            z.writestr(zipfile.ZipInfo(n, date_time=date), d)


def main(attached, built):
    attached = sorted(p for p in Path(attached).iterdir() if p.is_file() and not p.name.startswith('.') and p.name != 'SHA256SUMS')
    names = [p.name for p in attached]
    server = next(n for n in names if n.startswith('askcat_server-'))
    mcp = next(n for n in names if n.startswith('askcat_mcp-'))
    cli = next(n for n in names if n.startswith('askcat-') and n.endswith('-linux-x86_64'))
    with zipfile.ZipFile(Path(attached[0]).parent / mcp) as z:
        mcp_py = next(n for n in z.namelist() if n.endswith('.py') and '/' in n)

    tmp = Path(tempfile.mkdtemp(prefix='release-files-test-'))
    bin_dir = tmp / 'bin'
    bin_dir.mkdir()
    (bin_dir / 'gh').write_text(STUB)
    (bin_dir / 'gh').chmod(0o755)
    dist = tmp / 'dist'
    dist.mkdir()
    for n in names:
        shutil.copyfile(Path(built) / n, dist / n)  # (no mode bits, as from an artifact)
    results = []

    def release(files, draft=True, sums=True, make=True):
        """a fake release; files: name -> the path whose bytes it holds"""
        root = tmp / 'gh'
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir()
        if not make:
            return root
        rel = root / 'releases' / TAG
        (rel / 'assets').mkdir(parents=True)
        if draft:
            (rel / 'draft').touch()
        for n, src in files.items():
            shutil.copyfile(src, rel / 'assets' / n)
        if sums is True:
            (rel / 'assets' / 'SHA256SUMS').write_text(''.join(f'{sha(rel / "assets" / n)}  {n}\n' for n in sorted(files)))
        elif isinstance(sums, str):
            (rel / 'assets' / 'SHA256SUMS').write_text(sums)
        return root

    def state(root):
        rel = root / 'releases' / TAG
        if not rel.is_dir():
            return None
        files = {p.name: (sha(p), p.stat().st_mtime_ns, p.stat().st_ino) for p in sorted((rel / 'assets').iterdir())}
        return files, (rel / 'draft').is_file()

    def case(title, root, want_ok, want_draft_after=None, publish=True, want_text=None):
        before = state(root)
        env = dict(os.environ, PATH=f'{bin_dir}:{os.environ["PATH"]}', FAKE_GH=str(root), GH_TOKEN='not-a-token')
        args = [sys.executable, str(SCRIPT), 'check', TAG, str(dist)] + (['--publish'] if publish else [])
        r = subprocess.run(args, capture_output=True, text=True, env=env)
        after = state(root)
        log = [json.loads(l) for l in (root / 'log').read_text().splitlines()] if (root / 'log').exists() else []
        problems = []
        if (r.returncode == 0) != want_ok:
            problems.append(f'exit {r.returncode}, wanted {"0" if want_ok else "not 0"}')
        if before and after and before[0] != after[0]:
            problems.append('the release\'s files changed')
        bad = [c for c in log if c[1] not in ('view', 'download', 'edit') or any('clobber' in x for x in c)]
        if bad:
            problems.append(f'gh asked to {bad}')
        if want_draft_after is not None and after and after[1] != want_draft_after:
            problems.append(f'draft after: {after[1]}, wanted {want_draft_after}')
        if 'not-a-token' in r.stdout + r.stderr:
            problems.append('the token was printed')
        if want_text and want_text not in r.stdout:
            problems.append(f'no "{want_text}" in the output')
        results.append((title, not problems))
        print(f'{"PASS" if not problems else "FAIL"}  {title}' + (f'  ({"; ".join(problems)})' if problems else ''))
        if problems or os.environ.get('VERBOSE'):
            print('    ' + (r.stdout + r.stderr).strip().replace('\n', '\n    '))

    files = {n: Path(attached[0]).parent / n for n in names}
    case('the same files: passes, the draft is published, nothing uploaded', release(files), True, False,
         want_text='the draft is published')
    case('the same files, not publishing: passes, still a draft', release(files), True, True, publish=False)
    case('a published release with the same files: passes, left as it is', release(files, draft=False), True, False)

    zipped = tmp / 'rezipped'
    zipped.mkdir()
    rezip(files[server], zipped / server)
    rezip(files[mcp], zipped / mcp)
    case('wheels written again (other timestamps and order, same files): passes', release({**files, server: zipped / server,
                                                                                            mcp: zipped / mcp}), True, False)
    changed = tmp / 'changed'
    changed.mkdir()
    rezip(files[mcp], changed / mcp, change=(mcp_py, b'\n# changed\n'))
    case('a changed file in a wheel (its RECORD made to match): fails, still a draft', release({**files, mcp: changed / mcp}),
         False, True, want_text=f'differs: {mcp_py}')
    rezip(files[server], changed / server, change=('askcat_server/plugin.py', b'\n# changed\n'), fix_record=False)
    case('a changed file in a wheel (RECORD left): fails', release({**files, server: changed / server}), False, True,
         want_text='RECORD says another hash')

    case('a missing wheel: fails', release({n: p for n, p in files.items() if n != mcp}), False, True,
         want_text=f'{mcp}: not on the release')
    case('a missing CLI: fails', release({n: p for n, p in files.items() if n != cli}), False, True,
         want_text=f'{cli}: not on the release')
    case('no SHA256SUMS: fails', release(files, sums=False), False, True, want_text='SHA256SUMS: not on the release')
    case('a wrong sha256 in SHA256SUMS: fails', release(files, sums=''.join(f'{"0" * 64}  {n}\n' for n in sorted(files))), False,
         True, want_text='another sha256 in SHA256SUMS')
    extra = tmp / 'extra.txt'
    extra.write_text('x')
    case('one file more: fails', release({**files, 'extra.txt': extra}), False, True, want_text='extra.txt: on the release')
    case('a release with no files: fails, nothing uploaded', release({}, sums=False), False, True)
    case('no release: fails, none made', release({}, make=False), False)

    data = files[cli].read_bytes()
    variants = tmp / 'cli'
    variants.mkdir()
    (variants / 'longer').write_bytes(data + b'\0' * 64)
    case('the CLI not the same bytes, the same behaviour: passes', release({**files, cli: variants / 'longer'}), True, False,
         want_text='compared by what it does')
    i = data.find(b'OpenCode on your')
    if i >= 0:
        (variants / 'help').write_bytes(data[:i] + b'OpenCodf' + data[i + 8:])
        case('the CLI with other help text: fails', release({**files, cli: variants / 'help'}), False, True,
             want_text='--help` prints otherwise')
    (variants / 'home').write_bytes(data + b'/home/someone/.cargo/registry')
    case('the CLI with a home folder\'s path in it: fails', release({**files, cli: variants / 'home'}), False, True,
         want_text='home folder')
    (variants / 'big').write_bytes(data + b'\0' * (len(data) // 10))
    case('the CLI 10% bigger: fails', release({**files, cli: variants / 'big'}), False, True, want_text='apart')

    # the build time a server wheel's page carries (release.yml builds the page again with ASKCAT_BUILT set to it)
    def time_case(title, wheel, want):
        r = subprocess.run([sys.executable, str(SCRIPT), 'built-time', str(wheel)], capture_output=True, text=True)
        ok = (r.returncode == 0 and r.stdout.strip() == want) if want else (r.returncode != 0 and not r.stdout.strip())
        results.append((title, ok))
        print(f'{"PASS" if ok else "FAIL"}  {title}' + ('' if ok else f'  (exit {r.returncode}: {(r.stdout + r.stderr).strip()[:300]})'))

    with zipfile.ZipFile(files[server]) as z:
        js = [n for n in z.namelist() if re.fullmatch(r'askcat_server/web/assets/[^/]+\.js', n)]
        times = sorted({m.decode() for n in js for m in TIME.findall(z.read(n))})
    results.append(('the server wheel\'s page: one build time', len(times) == 1))
    print(f'{"PASS" if len(times) == 1 else "FAIL"}  the server wheel\'s page: one build time ({times})')
    if len(times) == 1:
        time_case('built-time: the server wheel\'s, as its page has it', files[server], times[0])
        time_case('built-time: the same in the wheel written again', zipped / server, times[0])
    page = tmp / 'page'
    page.mkdir()
    def page_wheel(name, scripts):
        with zipfile.ZipFile(page / name, 'w') as z:
            z.writestr('askcat_server/__init__.py', '')
            for n, text in scripts.items():
                z.writestr(f'askcat_server/web/assets/{n}', text)
        return page / name
    one = 'var a=`1.0.0 · ${new Date(`2026-12-30T01:02:03.456Z`).toLocaleDateString()}`'
    time_case('built-time: a made-up page with one time', page_wheel('one.whl', {'index-a.js': one, 'other-b.js': 'x'}), '2026-12-30T01:02:03.456Z')
    time_case('built-time: the same time twice is one', page_wheel('twice.whl', {'index-a.js': one, 'more-c.js': one}), '2026-12-30T01:02:03.456Z')
    time_case('built-time: a wheel with no time: fails', page_wheel('none.whl', {'index-a.js': 'var a=1'}), None)
    time_case('built-time: a wheel with two times: fails', page_wheel('two.whl', {'index-a.js': one, 'more-c.js': 'new Date(`2026-12-31T00:00:00.000Z`)'}), None)
    time_case('built-time: a time outside the page\'s scripts doesn\'t count', page_wheel('outside.whl', {'index-a.js': 'var a=1', '../x.txt': one}), None)
    time_case('built-time: the mcp wheel, with no page: fails', files[mcp], None)

    shutil.rmtree(tmp)
    failed = [t for t, ok in results if not ok]
    print(f'{len(results) - len(failed)} of {len(results)} passed')
    return 1 if failed else 0


if __name__ == '__main__':
    if len(sys.argv) not in (2, 3):
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else sys.argv[1]))
