"""Linux and container-only storage, login and directory adapter."""
import os
import secrets
import tempfile
import time
from pathlib import Path

CODE = Path('login-code.txt')
TTL = 900

def issue():
    code = secrets.token_urlsafe(24)
    with tempfile.NamedTemporaryFile(dir='.', mode='w', delete=False) as f:
        f.write(code + '\n')
    os.replace(f.name, CODE)
    return code

def consume(value):
    # Called under the same process lock that guards session issuance.
    try:
        with CODE.open() as f:
            st = os.fstat(f.fileno())
            if not 0 <= time.time() - st.st_mtime < TTL:
                return False
            if not secrets.compare_digest(value.encode(), f.read().strip().encode()):
                return False
        if not os.path.samestat(st, CODE.stat()):
            return False
        CODE.unlink()
        return True
    except OSError:
        return False

def roots():
    from grants import clean
    primary = os.environ['NEST_ROOT']
    extra = os.getenv('NEST_EXTRA_ROOTS', '').split(os.pathsep)
    result = []
    for path in [primary, *extra]:
        if path:
            name = clean(path)
            if name != path:
                raise ValueError('工作目录必须使用真实绝对路径')
            if name not in result:
                result.append(name)
    return result

def linux_ui(html):
    return (html.replace(b'const portable=false', b'const portable=true')
            .replace('从飞牛桌面打开栖信，在设置 → 通用设置获取临时连接码。'.encode(),
                     '请输入数据目录 login-code.txt 中的一次性连接码，15 分钟内有效。'.encode()))
