"""Conservative fast path for smart review. Never execute commands here."""
from pathlib import Path
import json,re,shlex,stat,os,hashlib,threading
from collections import OrderedDict

# Grants live in RAM and are bound to one login, thread, directory and permission level.
permits=OrderedDict()
mutex=threading.Lock()
def clear(thread=None,login=None):
    with mutex:
        for key in list(permits):
            if (thread is None or key[0]==thread) and (login is None or key[1]==login):
                del permits[key]
def remember(key):
    with mutex:
        permits[key]=True
        if len(permits)>256:permits.popitem(last=False)
def trusted(key):
    with mutex:return key in permits

def inside(root,target,folder=False):
    if not isinstance(target,str) or not target or any(c in target for c in ('\x00','\n','\r','~','$','\\')):return False
    path=root/target
    if '..' in path.parts or not path.is_relative_to(root):return False
    rel=path.relative_to(root)
    if not rel.parts:return folder
    p=root
    for part in rel.parts:
        if part.startswith('.') or part in ('node_modules','venv','__pycache__'):return False
        p=p/part
        if p.is_symlink():return False
    if not p.resolve().is_relative_to(root):return False
    if folder:return p.is_dir() or not p.exists()
    if not p.exists():return True
    info=p.stat()
    return stat.S_ISREG(info.st_mode) and info.st_nlink==1 and not (info.st_mode & 0o111)

def safe_patch(root,text):
    lines=text.splitlines()
    if not lines or lines[0]!='*** Begin Patch' or lines[-1]!='*** End Patch':return False
    count=0
    for line in lines[1:-1]:
        if line.lstrip().startswith('***'):
            m=re.fullmatch(r'\*\*\* (?:Update|Add) File: (.+)',line)
            if not m or not inside(root,m[1]):return False
            count+=1
        elif not line.startswith((' ','+','-','@@')):return False
    return count>0

def simple(argv,root,tools):
    cmd,*args=argv
    flags=[x for x in args if x.startswith('-')]
    def short(chars):
        return all(re.fullmatch('-['+chars+']+',x) for x in flags)
    if cmd in ('pwd','uptime','whoami','hostname','nproc','id','uname','df','free','lsblk','lscpu','ps','du','stat','ls','wc','realpath','readlink','head','tail','cat','grep'):
        if cmd in ('ls','stat','du','head','tail','cat','grep','wc','realpath','readlink') and not tools.get('files'):return False
        if cmd=='hostname':return not args or args in (['-I'],['-i'],['-f'])
        if cmd=='ps':return not args or args in (['aux'],['-ef'],['-e'],['-eo','pid,comm'])
        if cmd in ('cat','head','tail','grep','wc') and any(x.startswith(('/proc/','/dev/','/sys/')) for x in args):return False
        if cmd in ('head','tail'):return all(re.fullmatch(r'-(?:n|c)?[0-9]*',x) for x in flags)
        if cmd=='grep':return short('iInrREHFvclw0123456789')
        if cmd=='ls':return short('aAlhtrSd1RFiLn')
        if cmd=='du':return all(re.fullmatch(r'-(?:[shkcmx]+|d[0-9]*|-max-depth=[0-9]+)',x) for x in flags)
        if cmd in ('whoami','nproc','lscpu'):return not args
        return short('aAbcdfghiklmnrstuvwxHMTLP')
    if cmd=='ip':return args in (['a'],['addr'],['addr','show'],['route'],['route','show'],['link','show'],['-br','addr'])
    if cmd=='ss':return short('altunpxe')
    if cmd=='systemctl':return bool(args) and args[0] in ('status','is-active','is-enabled','list-units') and '--no-pager' in args and all(x=='--no-pager' for x in flags)
    if cmd=='journalctl':return tools.get('files') and '--no-pager' in args and all(x in ('--no-pager','-u','-n','-b','-p','-r','--since','--until') for x in flags)
    if cmd=='docker':
        if args[:1]==['container']:args=args[1:]
        return bool(args) and ((args[0] in ('ps','ls','images','version','info') and short('aqs')) or
            (args[0]=='logs' and tools.get('files') and all(re.fullmatch(r'--(?:tail(?:=\d+)?|since|timestamps)|-t',x) for x in flags)) or
            (args[0]=='stats' and args[1:]==['--no-stream']))
    if cmd in ('mkdir','touch') and tools.get('modify') and root:
        if cmd=='mkdir' and args[:1]==['-p']:args=args[1:]
        return bool(args) and all(not x.startswith('-') and inside(root,x,cmd=='mkdir') for x in args)
    return False

def bash_ok(command,root,tools):
    if not isinstance(command,str) or not command.strip() or len(command)>4096:return False
    # Do not attempt shell expansion, redirection, script evaluation or background execution.
    if re.search(r'[^\w \t./:,@%+=\x27"\-|&]',command) or command.endswith('\n'):return False
    parts=re.split(r'(&&|\|)',command)
    if any('&' in p or '|' in p for p in parts[::2]):return False
    for p in parts[::2]:
        argv=shlex.split(p)
        if not argv or not simple(argv,root,tools):return False
    return True

def inspect(job,name,args,safe):
    if job['review']!='smart' or args.get('sandbox_permissions') not in (None,'','use_default'):return False
    if name in safe:return True
    try:
        root=Path(job['root']).resolve(strict=True)
        if name in ('write','edit'):return inside(root,args.get('file_path'))
        if name=='apply_patch':return safe_patch(root,args['input'])
        if name=='bash':
            if args.get('run_in_background') or set(args)-{'command','description','timeoutMs','workdir','run_in_background','sandbox_permissions','justification'}:return False
            wd=args.get('workdir') or '.'
            if not inside(root,wd,True):return False
            return bash_ok(args.get('command'),root/wd,job['tools'])
    except (KeyError,ValueError,TypeError,RuntimeError,OSError,AttributeError):pass
    return False

def scope(job,name,args):
    if job['review']!='smart' or not job.get('_login') or args.get('sandbox_permissions') not in (None,'','use_default'):return None,''
    group=''
    if name=='bash' and not args.get('run_in_background'):
        if not isinstance(args.get('command'),str):return None,''
        fields={k:v for k,v in args.items() if k not in ('description','justification')}
        group='相同目录和参数的这条 Bash 命令'
    elif name in ('write','edit') and args.get('file_path'):
        fields={'path':args['file_path']}
        group='对此文件的'+('写入' if name=='write' else '编辑')
    elif name.startswith('飞牛 · ') and name.split()[-1] in ('启动容器','停止容器','重启容器','启动应用','停止应用','重启应用'):
        fields=args
        group='同一目标的'+name.split()[-1]
    else:return None,''
    key=(job['source'],job['_login'],job.get('root'),job['limit'],name,hashlib.sha256(json.dumps(fields,sort_keys=True).encode()).hexdigest())
    return key,group
