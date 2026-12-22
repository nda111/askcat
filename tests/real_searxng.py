"""The real SearXNG, installed and run by askcat in a folder of its own, thrown away after: to be tried whenever searxng.json changes (it downloads
about 45 MB from github.com and pypi.org, and makes one search). Not among the tests run each time: they use a fake one.

    uv run python tests/real_searxng.py [a folder with nothing in it]"""
import _folder  # (first)
import asyncio
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / 'apps/plugin'))
from askcat_server import searx, web


async def main(folder):
    s = searx.Searx(pathlib.Path(folder) / searx.NAME)
    print('to install', searx.plan(), flush=True)
    at = time.time(); s.install(); was = None
    while not s.task.done():
        if s.job['what'] != was: was = s.job['what']; print(round(time.time() - at, 1), 's', was, flush=True)
        await asyncio.sleep(0.1)
    print(round(time.time() - at, 1), 's', s.job, flush=True)
    if s.job['state'] != 'done':
        for log in s.folder.glob('**/log'): print(log.read_text()[-1500:])
        return 1
    base = await s.address(30); print('at', base, s.state, flush=True)
    got = await web.search(base, '한국은행 기준금리'); print(len(got['results']), 'results', [(r['title'][:30], web.host_of(r['url'])) for r in got['results'][:4]], got.get('engines'), got.get('away'))
    pid = s.child.pid; rss = [x for x in pathlib.Path(f'/proc/{pid}/status').read_text().splitlines() if x.startswith(('VmRSS', 'Threads'))] if sys.platform == 'linux' else ''
    env = pathlib.Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if sys.platform == 'linux' else []
    print('memory', rss, 'surroundings', sorted(x.split(b'=')[0].decode() for x in env if x)); print('folder', subprocess.run(['du', '-sh', str(s.folder)], capture_output=True, text=True).stdout.split()[0], 'settings', oct((s.folder / 'settings.yml').stat().st_mode & 0o777), 'left in the temporary folder', list(pathlib.Path(tempfile.gettempdir()).glob('sxng*')))
    os.kill(pid, signal.SIGKILL); at = time.time()
    while not (s.port and s.child and s.child.pid != pid): await asyncio.sleep(0.1)
    print('killed: started again after', round(time.time() - at, 1), 's'); s.stop(); print('stopped:', s.state, 'left running', subprocess.run(['pgrep', '-f', str(s.folder)], capture_output=True, text=True).stdout.split()); s.remove(); print('removed:', s.folder.exists())
    return 0

if __name__ == '__main__':
    sys.exit(asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix='askcat-searxng-'))))
