"""Standalone entrypoint. The fnOS package continues to start main.py directly."""
import argparse
import os
from pathlib import Path
import runpy
import sys

BASE = Path(__file__).resolve().parents[1] / 'fnos/app/server'
sys.path.insert(0, str(BASE))
os.umask(0o077)
parser = argparse.ArgumentParser()
parser.add_argument('command', choices=['serve', 'ticket'], nargs='?', default='serve')
args = parser.parse_args()
os.environ['NESTASK_PLATFORM'] = 'linux'
data = Path(os.getenv('NEST_DATA', 'data')).resolve()
work = Path(os.getenv('NEST_ROOT', 'workspace')).resolve()
if data == work or data in work.parents or work in data.parents or data == BASE or data in BASE.parents:
    parser.error('Keep the data directory separate from the workspace and application.')
data.mkdir(mode=0o700, parents=True, exist_ok=True)
os.environ['NEST_ROOT'] = str(work)
os.environ.setdefault('NEST_HOST', '127.0.0.1')
os.chdir(data)
import portable

if args.command == 'ticket':
    print(portable.issue())
else:
    import fcntl
    handle = open('instance.lock', 'a')
    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not os.access(work, os.R_OK | os.X_OK):
        parser.error('Workspace is not readable by this user.')
    portable.issue()
    print('栖信 Linux · 在数据目录 login-code.txt 查看单次连接码，15 分钟有效。', flush=True)
    runpy.run_path(str(BASE / 'main.py'), run_name='__main__')
