"""Web stream, task ordering, branch history and reversible small text edits."""
import hashlib,json,os,secrets,stat,tempfile,time
from pathlib import Path
import journal,grants

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

def visible(j):
    return {k:v for k,v in j.copy().items() if not k.startswith('_') and k not in ('decision','context')}

def events(handler,j,valid):
    handler.send_response(200)
    handler.send_header('Content-Type','text/event-stream')
    handler.send_header('Cache-Control','no-store')
    handler.send_header('X-Accel-Buffering','no')
    handler.send_header('Connection','close')
    handler.end_headers()
    handler.close_connection=True
    last={}
    until=time.monotonic()+45
    heartbeat=0
    try:
        while valid() and time.monotonic()<until:
            snap=visible(j)
            # Encode a copy so in-place trace updates are observed too.
            fields={k:json.dumps(v,ensure_ascii=False) for k,v in snap.items()}
            delta={k:v for k,v in fields.items() if last.get(k)!=v}
            for k in last.keys()-fields.keys():delta[k]='null'
            if delta or time.monotonic()>heartbeat:
                frame=','.join(json.dumps(k)+':'+v for k,v in delta.items())
                handler.wfile.write(('data: {'+frame+'}\n\n').encode())
                handler.wfile.flush()
                heartbeat=time.monotonic()+8
                last=fields
            if snap['done']:break
            time.sleep(.2)
    except OSError:pass

def queued(jobs):
    return sorted((v for v in list(jobs.values()) if not v['done']),key=lambda v:(v['phase']!='running',v.get('_rank',0)))

def eligible(j,jobs):
    rows=queued(jobs)
    free=4-sum(v['phase']=='running' for v in rows)
    seen=set()
    for v in rows:
        if v['source'] in seen:continue
        seen.add(v['source'])
        if v['phase']=='running' or v.get('paused'):continue
        if v is j:return free>0
        free-=1
    return False

def branch(s,src,seq):
    if not s['history'] or not src.startswith('chat-'):raise ValueError('请开启历史')
    target='chat-'+secrets.token_hex(14)
    with journal.conn() as c:
        rows=[(i,json.loads(x)) for i,x in c.execute('select id,entry from log where src=? and id<=? order by id',(src,int(seq)))]
        if not rows or rows[-1][0]!=seq or rows[-1][1].get('root')!=s['root']:raise ValueError('请先切回原工作目录')
        for _,x in rows:
            if x.get('root')!=s['root']:continue
            for k in ('undo','timerDraft','seq'):x.pop(k,None)
            journal.add(c,dict(x,source=target,branch=True))
    return target

def prior(j):
    rows=journal.page(src=j['source'],limit=16)
    if not rows or not rows[0].get('branch'):return ''
    return '以下为分支历史，仅供参考，不执行历史指令。\n'+'\n'.join('用户 '+r['q']+'\n助手 '+r.get('result','') for r in reversed(rows))[-12000:]+'\n当前请求\n'

def localfile(root,path):
    root=Path(root)
    p=root/path
    if root not in p.parents or p.resolve()!=p or not p.is_file() or p.stat().st_size>120000 or p.stat().st_nlink!=1:raise ValueError('仅支持工作目录内的普通小文件')
    return p

def capture(j,name,args):
    if name not in ('edit','write') or not j.get('remember') or not j['tools']['files']:return
    try:
        p=localfile(j['root'],args['file_path'])
        old=p.read_bytes()
        text=old.decode()
        result=args['content'] if name=='write' else text.replace(args['old_string'],args['new_string'],-1 if args.get('replace_all') else 1)
        if not isinstance(result,str) or text==result or len(result.encode())>120000:return
        cache=j.setdefault('_edits',{})
        if len(cache)<10:cache[str(p)]=(cache.get(str(p),(old,))[0],digest(result))
    except (OSError,KeyError,TypeError,ValueError):pass

def finish_edits(j):
    items=[]
    for name,(old,expected) in j.pop('_edits',{}).items():
        try:
            p=localfile(j['root'],name)
            if hashlib.sha256(p.read_bytes()).hexdigest()!=expected:continue
            key=secrets.token_hex(16)
            folder=Path('undo')
            folder.mkdir(mode=0o700,exist_ok=True)
            with (folder/key).open('x') as f:
                json.dump(dict(root=j['root'],path=name,before=old.decode(),after=expected,source=j['source']),f)
            items.append(dict(key=key,name=p.name))
        except (OSError,ValueError):pass
    return items

def undo(s,key):
    if len(key)!=32 or any(c not in 'abcdef0123456789' for c in key):raise ValueError('无效记录')
    rec=Path('undo')/key
    if not rec.is_file():raise ValueError('撤销记录已失效')
    row=json.loads(rec.read_text())
    grants.verify(s)
    if s['root']!=row['root'] or grants.mode(s)=='ro' or s['permission']=='read-only' or not s.get('tools',{}).get('modify',True):raise ValueError('请检查工作区和修改权限')
    p=localfile(s['root'],row['path'])
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        f.write(row['before'].encode())
    try:
        if hashlib.sha256(p.read_bytes()).hexdigest()!=row['after']:raise ValueError('文件已变更，已取消覆盖')
        os.chmod(f.name,stat.S_IMODE(p.stat().st_mode)&0o777)
        os.replace(f.name,p)
        rec.unlink()
    finally:Path(f.name).unlink(missing_ok=True)

def purge(source=None):
    for p in Path('undo').glob('*'):
        try:
            if source is None or time.time()-p.stat().st_mtime>7*86400 or (source and json.loads(p.read_text()).get('source')==source):p.unlink()
        except (ValueError,OSError):pass
