"""Integration check with an isolated workspace and a local fake model."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request as http
from urllib.error import HTTPError, URLError

runner = Path(__file__).resolve().parents[1] / 'linux/run.py'


def check(folder):
    data = folder / 'data'
    workspace = folder / 'workspace'
    other = folder / 'documents'
    other.mkdir()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}/'
    env = dict(os.environ, NEST_HOST='127.0.0.1', NEST_PORT=str(port), NEST_DATA=str(data),
               NEST_ROOT=str(workspace), NEST_EXTRA_ROOTS=str(other), HOME=str(folder))
    client = http.build_opener(http.ProxyHandler({}))
    sid = ''

    def api(route, **params):
        req = http.Request(url + route, json.dumps(params).encode(),
                           {'Content-Type': 'application/json', 'Authorization': sid})
        return json.load(client.open(req, timeout=45))

    for cycle in range(2):
        proc = subprocess.Popen([sys.executable, '-B', str(runner)], cwd=folder, env=env)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError('Process stopped')
                try:
                    html = client.open(url, timeout=2).read().decode()
                    break
                except URLError:
                    time.sleep(.2)
            else:
                raise RuntimeError('Startup timeout')
            assert 'const portable=true' in html and 'login-code.txt' in html
            try:
                api('state')
                raise AssertionError('Unauthorized session')
            except HTTPError as exc:
                assert exc.code == 401
            secret = (data / 'login-code.txt').read_text().strip()
            sid = api('login', code=secret)['sid']
            try:
                api('login', code=secret)
                raise AssertionError('Ticket reused')
            except HTTPError as exc:
                assert exc.code == 400
            state = api('state')
            assert state['permission'] == 'read-only' and not state['supported']
            assert len(api('folders')['paths']) == 2
            if cycle == 0:
                assert api('harness-check')['ready']
                api('desk', op='put', kind='memory', text='demo')
            else:
                assert api('desk')['items'][0]['text'] == 'demo'
            assert not (runner.parent.parent/'fnos/app/app.sock').exists()
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    print('Linux login, workspace, Harness and restart OK')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
