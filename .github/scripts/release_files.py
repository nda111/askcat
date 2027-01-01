#!/usr/bin/env python3
"""askcat's release files: the files on a GitHub release are kept, never replaced, and only compared with CI's own build of them.

A release's files are put on it by hand, as a draft, from the local stage: the very files askcat's one full suite ran on, whose sha256
hubcat locks. CI never uploads, re-uploads or deletes a release file. It builds its own copies and compares them, by what they hold:

- a wheel (.whl): its unpacked files and their sha256, RECORD left out (and checked against the kept wheel's own files), WHEEL's
  Generator line left out; the zip's timestamps and order don't count.
- the CLI (askcat-<version>-linux-x86_64): the same bytes, or, built on another computer (a C compiler's small differences: ring),
  the same behaviour: `--version` and `--help` print the same, the same rustc in .comment, the same shared libraries, a size within
  3%, and no home folder's path in it.
- SHA256SUMS: lists every other file on the release, with its sha256.

The release must have exactly those files: one missing, one more, or one that differs fails the job.

  release_files.py check TAG DIST [--publish]   (--publish: a draft that passes is published; a published release stays as it is)
  release_files.py notes VERSION                 (CHANGELOG.md's section for VERSION, for the release's notes)
  release_files.py built-time WHEEL              (the build time the server wheel's page carries, its __BUILT__: release.yml builds
                                                  the page again with ASKCAT_BUILT set to it before comparing)

It asks GitHub only through `gh` (GH_TOKEN from the environment; nothing of it is printed).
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

SUMS = 'SHA256SUMS'
SIZE_RANGE = 0.03
HOME_PATHS = (b'/home/', b'/Users/', b'/root/', b'/runner/', b'C:\\Users\\')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def gh(*args, capture=True):
    r = subprocess.run(['gh', *args], capture_output=capture, text=True)
    return r.returncode, (r.stdout if capture else ''), (r.stderr if capture else '')


# ---- wheels

def wheel_files(path):
    """name -> sha256 of every file in the wheel, RECORD left out and WHEEL without its Generator line"""
    out = {}
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            name = info.filename
            data = z.read(info)
            if re.fullmatch(r'[^/]+\.dist-info/RECORD', name):
                continue
            if re.fullmatch(r'[^/]+\.dist-info/WHEEL', name):
                data = b''.join(l for l in data.splitlines(True) if not l.startswith(b'Generator:'))
            out[name] = hashlib.sha256(data).hexdigest()
    return out


def record_problems(path):
    """what the wheel's own RECORD gets wrong (a file not listed, or listed with another hash): an installer would refuse it"""
    problems = []
    with zipfile.ZipFile(path) as z:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        records = [n for n in names if re.fullmatch(r'[^/]+\.dist-info/RECORD', n)]
        if len(records) != 1:
            return [f'{len(records)} RECORD files']
        listed = {}
        for line in z.read(records[0]).decode().splitlines():
            if line.strip():
                name, digest, _ = line.rsplit(',', 2)
                listed[name] = digest
        for name in names:
            if name == records[0]:
                continue
            if name not in listed:
                problems.append(f'{name}: not in RECORD')
                continue
            want = 'sha256=' + base64.urlsafe_b64encode(hashlib.sha256(z.read(name)).digest()).rstrip(b'=').decode()
            if listed[name] != want:
                problems.append(f'{name}: RECORD says another hash')
        problems += [f'{n}: in RECORD, not in the wheel' for n in listed if n not in names and n != records[0]]
    return problems


BUILT_RE = re.compile(rb'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z')  # (new Date().toISOString()'s form, as vite.config.ts writes __BUILT__)


def built_times(path):
    """the distinct build times in the server wheel's page (askcat_server/web/assets/*.js), sorted: one, in a wheel askcat built"""
    found = set()
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if re.fullmatch(r'askcat_server/web/assets/[^/]+\.js', name):
                found.update(m.decode() for m in BUILT_RE.findall(z.read(name)))
    return sorted(found)


def built_time(path):
    times = built_times(path)
    if len(times) != 1:
        said = 'no build time' if not times else f'{len(times)} build times (' + ', '.join(times) + ')'
        print(f'{Path(path).name}: {said} in its page; one was wanted', file=sys.stderr)
        return 1
    print(times[0])
    return 0


def compare_wheel(built, kept):
    a, b = wheel_files(built), wheel_files(kept)
    lines = [f'  only in CI\'s build: {n}' for n in sorted(a.keys() - b.keys())]
    lines += [f'  only on the release: {n}' for n in sorted(b.keys() - a.keys())]
    lines += [f'  differs: {n}' for n in sorted(a.keys() & b.keys()) if a[n] != b[n]]
    lines += [f'  the release\'s RECORD: {p}' for p in record_problems(kept)]
    return not lines, lines or [f'  the same {len(a)} files']


# ---- the CLI

def readelf(flag, path):
    r = subprocess.run(['readelf', flag, str(path)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f'readelf {flag} {path.name}: {r.stderr.strip()}')
    return r.stdout


def elf_facts(path):
    head = path.read_bytes()[:20]
    is_x86_64 = head[:4] == b'\x7fELF' and head[4] == 2 and int.from_bytes(head[18:20], 'little') == 0x3E
    try:
        comment = readelf('--string-dump=.comment', path)
    except RuntimeError:
        comment = ''
    rustc = sorted(set(re.findall(r'rustc version [^\n]+', comment)))
    gcc = sorted(set(re.findall(r'GCC: [^\n]+', comment)))
    needed = sorted(re.findall(r'\(NEEDED\)\s+Shared library: \[([^\]]+)\]', readelf('-d', path))) if is_x86_64 else []
    return {'x86_64': is_x86_64, 'rustc': rustc, 'gcc': gcc, 'needed': needed}


def run_cli(path, *args):
    """the program, run with an empty home of its own (so that nothing of the computer's is read), its output"""
    with tempfile.TemporaryDirectory() as home:
        env = {'PATH': '/usr/bin:/bin', 'HOME': home, 'XDG_CONFIG_HOME': home, 'LANG': 'C.UTF-8'}
        try:
            r = subprocess.run([str(path), *args], capture_output=True, env=env, timeout=20, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e:
            return f'(it did not run: {e})'
        return f'exit {r.returncode}\n' + r.stdout.decode(errors='replace') + r.stderr.decode(errors='replace')


def home_paths(path):
    data = path.read_bytes()
    return sorted({m.decode(errors='replace') for m in HOME_PATHS if m in data})


def compare_cli(built, kept, work):
    lines, ok = [], True
    homes = home_paths(kept)
    if homes:
        ok = False
        lines.append(f'  the release\'s has a home folder\'s path in it ({", ".join(homes)})')
    if home_paths(built):
        ok = False
        lines.append(f'  CI\'s build has a home folder\'s path in it (its --remap-path-prefix)')
    if sha256(built) == sha256(kept):
        lines.append('  the same bytes')
        return ok, lines
    lines.append('  not the same bytes: compared by what it does')
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        print(f'::warning::{kept.name}: not the same bytes as CI\'s build; compared by what it does')
    # (an artifact keeps no mode bits: both are copied and made runnable)
    runs = {}
    for side, src in (('built', built), ('kept', kept)):
        dst = work / f'{side}-{src.name}'
        shutil.copyfile(src, dst)
        dst.chmod(0o755)
        runs[side] = dst
    fa, fb = elf_facts(runs['built']), elf_facts(runs['kept'])
    if not fb['x86_64']:
        return False, lines + ['  the release\'s is not an x86-64 ELF program']
    for key, what in (('rustc', 'rustc'), ('needed', 'shared libraries')):
        if fa[key] != fb[key]:
            ok = False
            lines.append(f'  another {what}: CI {fa[key]}, the release {fb[key]}')
    if fa['gcc'] != fb['gcc']:
        lines.append(f'  (another C compiler, allowed: CI {fa["gcc"]}, the release {fb["gcc"]})')
    for args in (('--version',), ('--help',)):
        a, b = run_cli(runs['built'], *args), run_cli(runs['kept'], *args)
        if a != b:
            ok = False
            lines.append(f'  `{" ".join(args)}` prints otherwise: CI {a[:200]!r}, the release {b[:200]!r}')
        elif not a.startswith('exit 0\n'):
            ok = False
            lines.append(f'  `{" ".join(args)}` failed: {a[:200]!r}')
    sa, sb = built.stat().st_size, kept.stat().st_size
    if abs(sa - sb) > SIZE_RANGE * sa:
        ok = False
        lines.append(f'  size {sb} bytes, CI\'s {sa}: more than {SIZE_RANGE:.0%} apart')
    else:
        lines.append(f'  size {sb} bytes, CI\'s {sa}')
    return ok, lines


# ---- the release

def sums_problems(kept_dir, names):
    path = kept_dir / SUMS
    listed = {}
    for line in path.read_text().splitlines():
        if line.strip():
            digest, name = line.split(None, 1)
            listed[name.lstrip('*')] = digest.lower()
    problems = [f'{n}: not in {SUMS}' for n in sorted(set(names) - listed.keys())]
    problems += [f'{n}: in {SUMS}, not on the release' for n in sorted(listed.keys() - set(names))]
    problems += [f'{n}: another sha256 in {SUMS}' for n in sorted(set(names) & listed.keys()) if listed[n] != sha256(kept_dir / n)]
    return problems


def check(tag, dist, publish):
    dist = Path(dist)
    built = sorted(p for p in dist.iterdir() if p.is_file())
    if not built:
        print(f'No files in {dist}')
        return 1
    code, out, err = gh('release', 'view', tag, '--json', 'isDraft,assets')
    if code != 0:
        print(f'There is no release {tag}. Its files are put on a draft by hand, from the local stage (see release.yml); CI never '
              f'uploads them.')
        return 1
    release = json.loads(out)
    have = sorted(a['name'] for a in release.get('assets', []))
    want = sorted([p.name for p in built] + [SUMS])
    print(f'{tag}: {"a draft" if release.get("isDraft") else "published"}, {len(have)} files; they are kept as they are.')
    ok = True
    for n in sorted(set(want) - set(have)):
        ok = False
        print(f'{n}: not on the release')
    for n in sorted(set(have) - set(want)):
        ok = False
        print(f'{n}: on the release, not one of the release\'s files')
    with tempfile.TemporaryDirectory() as tmp:
        kept_dir, work = Path(tmp) / 'kept', Path(tmp) / 'work'
        kept_dir.mkdir()
        work.mkdir()
        if have:
            code, _, err = gh('release', 'download', tag, '--dir', str(kept_dir))
            if code != 0:
                print(f'The release\'s files could not be downloaded: {err.strip()[:300]}')
                return 1
        for p in built:
            print(f'CI     {sha256(p)}  {p.name}')
        for n in have:
            if (kept_dir / n).is_file():
                print(f'kept   {sha256(kept_dir / n)}  {n}')
        for p in built:
            k = kept_dir / p.name
            if not k.is_file():
                continue
            if p.suffix == '.whl':
                same, lines = compare_wheel(p, k)
            elif re.fullmatch(r'askcat-.+-linux-x86_64', p.name):
                same, lines = compare_cli(p, k, work)
            else:
                same = sha256(p) == sha256(k)
                lines = ['  the same bytes' if same else '  not the same bytes']
            print(f'{p.name}: {"the same" if same else "DIFFERS"}')
            print('\n'.join(lines))
            ok = ok and same
        if (kept_dir / SUMS).is_file():
            problems = sums_problems(kept_dir, [n for n in have if n != SUMS])
            for p in problems:
                print(p)
            ok = ok and not problems
    if not ok:
        print(f'{tag}: its files are not those of this build. Nothing was changed on the release.')
        return 1
    print(f'{tag}: the release\'s files hold what this build\'s do.')
    if publish and release.get('isDraft'):
        code, _, err = gh('release', 'edit', tag, '--draft=false')
        if code != 0:
            print(f'The draft could not be published: {err.strip()[:300]}')
            return 1
        print(f'{tag}: the draft is published.')
    return 0


def notes(version, changelog='CHANGELOG.md'):
    lines, on = [], False
    for line in Path(changelog).read_text().splitlines():
        if re.match(rf'## {re.escape(version)}( |$)', line):
            on = True
            continue
        if on and line.startswith('## '):
            break
        if on:
            lines.append(line)
    text = '\n'.join(lines).strip()
    if not text:
        print(f'No section for {version} in {changelog}', file=sys.stderr)
        return 1
    print(text)
    return 0


def main(argv):
    if len(argv) >= 3 and argv[0] == 'check':
        return check(argv[1], argv[2], '--publish' in argv[3:])
    if len(argv) == 2 and argv[0] == 'notes':
        return notes(argv[1])
    if len(argv) == 2 and argv[0] == 'built-time':
        return built_time(argv[1])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
