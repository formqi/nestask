"""Typed NAS capabilities and read-only host telemetry."""
import time,json,os,re,shutil,subprocess,hashlib,threading,socket,shlex
from pathlib import Path
import grants,nas
EXTRA={'实时监控':0,'磁盘空间':0,'硬盘列表':0,'硬盘健康':1,'硬盘SMART':1,'Compose列表':0,'容器日志':1,'检查更新':0,'重复文件':0,'整理预览':0,'SSH状态查询':1,'SSH磁盘':1,'SSH容器':1,'配置快照':0,'整理文件':0,'更新应用':2,'启动项目':1,'停止项目':1,'重启项目':1,'SSH重启容器':2}
READ={'实时监控','磁盘空间','硬盘列表','硬盘健康','硬盘SMART','Compose列表','容器日志','检查更新','重复文件','整理预览','SSH状态查询','SSH磁盘','SSH容器'}|grants.QUERY
OP={**{k:v[2] for k,v in grants.OPS.items()},**EXTRA}
if grants.PORTABLE:
    available={'系统信息','网络信息','实时监控','磁盘空间','重复文件','整理文件','整理预览','SSH状态查询','SSH磁盘','SSH容器','SSH重启容器'}
    OP={k:v for k,v in OP.items() if k in available}
    READ=READ.intersection(available)
def parse(q):
    if grants.PORTABLE and q.startswith('/主机 '):return q[4:].strip()
    hit=re.fullmatch(r'(?:请)?(?:帮我)?(启动项目|重启项目|停止项目|容器日志)\s+('+nas.TARGET+r')',q.strip())
    if hit:return ' '.join(hit.groups())
    basic=nas.parse(q)
    if basic is not None:return basic
    s=re.sub(r'\s+','',q.strip('。？！?! ')).lower()
    s=re.sub('^(请)?(帮我|给我)?(看看|查询|查看|查一下|列出|显示|检查一下)?(一下)?(当前|现在|所有|全部)?','',s)
    for op,exp in [('实时监控','(nas)?(cpu|内存|资源|系统负载|网络流量|实时监控)(占用|使用率|状态|情况)?(多少|如何)?'),('系统信息','nas系统信息'),('容器列表','(有哪些)?(docker)?容器(状态|列表|有哪些)?'),('磁盘空间','(硬盘|磁盘|存储)(使用情况|空间|剩余空间)'),('网络信息','(ssh状态|网络配置|ip地址)'),('Compose列表','(docker)?compose(项目)?(列表)?'),('硬盘列表','硬盘列表|有哪些硬盘'),('检查更新','(应用)?检查更新|应用更新'),('重复文件','(查找|扫描)?重复文件')]:
        if re.fullmatch(exp,s):return op
    return None
def meter():
    def sample():
        cpu=list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
        net=[line.split(':')[1].split() for line in Path('/proc/net/dev').read_text().splitlines()[2:] if line.split(':')[0].strip()!='lo']
        return sum(cpu),sum(cpu[3:5]),sum(int(v[0]) for v in net),sum(int(v[8]) for v in net),time.monotonic()
    a=sample();time.sleep(.28);b=sample()
    mem={k:int(v.split()[0]) for k,v in (x.split(':',1) for x in Path('/proc/meminfo').read_text().splitlines())}
    drives=[]
    paths=map(Path,grants.folders()) if grants.PORTABLE else sorted(Path('/').glob('vol[0-9]*'))
    for p in paths:
        try:
            if not p.is_dir():continue
            total,used,free=shutil.disk_usage(p)
            drives.append(dict(path=str(p),used=round(used/total*100,1),free=round(free/2**30,1)))
        except (OSError,ZeroDivisionError):pass
    return dict(cpu=round(100*(1-(b[1]-a[1])/max(1,b[0]-a[0])),1),memory=round(100*(1-mem['MemAvailable']/mem['MemTotal']),1),rx=round((b[2]-a[2])/(b[4]-a[4])/1024,1),tx=round((b[3]-a[3])/(b[4]-a[4])/1024,1),drives=drives,docker=os.access('/var/run/docker.sock',os.R_OK|os.W_OK))
def report(m):
    return 'CPU {cpu}% · 内存 {memory}% · 网卡合计 ↓ {rx} ↑ {tx} KiB/s\n'.format(**m)+'\n'.join('{path} · 已用 {used}% · 可用 {free} GiB'.format(**v) for v in m['drives'])
def hosts(s,d):
    rows=dict(s.get('devices',{}))
    if d.get('op')=='add':
        key=d['name'].strip()
        address=d['address'].strip()
        if not re.fullmatch(nas.TARGET,key) or not re.fullmatch(r'[A-Za-z0-9_][\w.-]{0,39}@[a-zA-Z0-9][a-zA-Z0-9.-]{0,180}',address):raise ValueError('请填写设备代号和 用户名@主机')
        pub=d['hostKey'].strip().split()
        if len(pub)<2 or pub[0] not in ('ssh-ed25519','ssh-rsa','ecdsa-sha2-nistp256') or not re.fullmatch('[A-Za-z0-9+/=]{30,1500}',pub[1]):raise ValueError('请提供已核实的主机公钥，不能使用私钥')
        rows[key]=dict(address=address,hostKey=' '.join(pub[:2]))
    if d.get('op')=='remove':rows.pop(d['name'],None)
    return rows
def identity():
    folder=Path('ssh-devices').absolute();folder.mkdir(mode=0o700,exist_ok=True)
    path=folder/'identity'
    if not path.exists():subprocess.run(['/usr/bin/ssh-keygen','-q','-t','ed25519','-N','','-f',str(path)],check=True,timeout=10,stdin=subprocess.DEVNULL)
    return path
def remote(s,name,args):
    node=s.get('devices',{}).get(name)
    if not node:raise ValueError('请先在飞牛管理中添加已授权 SSH 设备')
    key=identity()
    known=key.parent/(hashlib.sha256((node['address']+node['hostKey']).encode()).hexdigest()+'.hosts')
    known.write_text(node['address'].split('@')[1]+' '+node['hostKey']+'\n')
    return run(['/usr/bin/ssh','-F','/dev/null','-o','ConnectTimeout=6','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','GlobalKnownHostsFile=/dev/null','-o','UserKnownHostsFile='+str(known),'-i',str(key),node['address'],shlex.join(args)])
def run(cmd):
    r=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,timeout=60)
    if r.returncode:raise ValueError('命令未完成，请检查授权和目标状态。'+r.stderr.decode(errors='replace')[:130])
    return (r.stdout+r.stderr).decode(errors='replace')[-12000:] or '操作已提交'
def validate(text):
    op,*args=text.split()
    if grants.PORTABLE and op not in OP:raise ValueError('当前环境不支持此操作，请使用已授权的 SSH 设备')
    if op not in OP or len(args)!=OP[op] or any(not re.fullmatch(nas.TARGET if op!='搜索应用' else r'[\w][\w.+-]{0,59}',x) for x in args):raise ValueError('请检查飞牛操作及目标参数')
    if op not in READ and args and args[0].lower()=='nestaskai':raise ValueError('栖信自身请在飞牛桌面管理')
    return op,args
def files(s,op,stop):
    grants.verify(s)
    root=Path(s['root']).resolve()
    if op=='配置快照':
        report={'系统':nas.overview('系统信息',grants.version()),'网络':nas.overview('网络信息',grants.version())}
        for k in ['容器列表','应用列表','Compose列表']:
            try:report[k]=perform(s,k)
            except ValueError as e:report[k]=str(e)
        try:
            config=json.loads(grants.local_cli(['app','config','sys']))
            def scrub(o):
                if isinstance(o,dict):return {k:scrub(v) for k,v in o.items() if not re.search('password|token|secret|credential|cookie|auth|key|passwd',k,re.I)}
                if isinstance(o,list):return [scrub(v) for v in o]
                return o
            report['应用中心配置']=scrub(config)
        except (ValueError,TypeError):report['应用中心配置']='无权限或设备未提供'
        path=root/time.strftime('NAS-配置清单-%Y%m%d-%H%M%S.json')
        with path.open('x') as out:json.dump(report,out,ensure_ascii=False,indent=2)
        return '已导出 '+path.name+'（配置清单，不含密码、应用数据或可恢复的系统镜像）'
    if op=='重复文件':
        bysize={};hashes={};count=0;budget=2**30
        for folder,dirs,names in os.walk(root):
            dirs[:]=[x for x in dirs if not x.startswith('.') and not (Path(folder)/x).is_symlink()]
            for name in names:
                if stop():raise ValueError('扫描已停止')
                p=Path(folder)/name
                if name.startswith('.') or p.is_symlink() or not p.is_file():continue
                n=p.stat().st_size
                if n:bysize.setdefault(n,[]).append(p)
                count+=1
                if count>=10000:break
            if count>=10000:break
        for size,paths in bysize.items():
            if len(paths)<2:continue
            for p in paths:
                if stop():raise ValueError('扫描已停止')
                if size>budget:continue
                budget-=size;h=hashlib.sha256()
                with p.open('rb') as f:
                    for chunk in iter(lambda:f.read(1024**2),b''):h.update(chunk)
                hashes.setdefault(h.hexdigest(),[]).append(str(p.relative_to(root)))
        return ('扫描 '+str(count)+' 个文件，最多校验 1 GiB 候选内容。未删除文件。\n'+'\n'.join(' = '.join(v) for v in hashes.values() if len(v)>1))[:8000]
    plan=[]
    for p in root.iterdir():
        if p.name.startswith('.') or p.is_symlink() or not p.is_file():continue
        category=next((k for k,ext in [('图片','jpg jpeg png gif webp'),('视频','mp4 mkv mov'),('文档','docx pdf xlsx pptx txt md csv'),('压缩包','zip rar 7z')] if p.suffix.lower()[1:] in ext.split()),None)
        if not category:continue
        dest=root/category/p.name
        if dest.parent.is_symlink() or dest.exists() or dest.is_symlink():continue
        if op=='整理文件':
            if stop():break
            dest.parent.mkdir(exist_ok=True)
            os.link(p,dest,follow_symlinks=False);p.unlink()
        plan.append(p.name+' → '+category+'/')
        if len(plan)>=200:break
    return ('仅预览' if op=='整理预览' else '已整理')+' · '+str(len(plan))+' 项\n'+'\n'.join(plan)
def perform(s,text,stop=lambda:False):
    op,args=validate(text)
    if not s['enabled'] or s.get('permission')!='danger-full-access':raise ValueError('需要应用全部权限')
    if op not in EXTRA:return grants.perform(s,text)
    if op in ('实时监控','磁盘空间'):return report(meter())
    if op in ('重复文件','配置快照','整理文件','整理预览'):
        if not s.get('tools',{}).get('files',True):raise ValueError('文件读取已关闭')
        if op not in READ and (not s.get('tools',{}).get('modify',True) or grants.mode(s)!='rw'):raise ValueError('工作区只读')
        return files(s,op,stop)
    if op.startswith('SSH'):
        if not s.get('tools',{}).get('shell',True):raise ValueError('终端权限已关闭')
        return remote(s,args[0],{'SSH状态查询':['uptime'],'SSH磁盘':['df','-h'],'SSH容器':['docker','ps','-a'],'SSH重启容器':['docker','restart']+args[1:]}[op])
    if op.endswith('项目') or op=='容器日志':
        import containers
        local='local' in s.get('devices',{}) and s['devices']['local']['address'].split('@')[-1] =='127.0.0.1' and s.get('tools',{}).get('shell',True)
        if op.endswith('项目') and not local and not os.access('/var/run/docker.sock',os.R_OK|os.W_OK):
            return containers.project(op,args[0],stop)
        cmd=['docker','logs','--tail','100',args[0]] if op=='容器日志' else ['docker','compose','-p',args[0],{'启动项目':'start','停止项目':'stop','重启项目':'restart'}[op]]
        if os.access('/var/run/docker.sock',os.R_OK|os.W_OK):return run(['/usr/bin/'+cmd[0]]+cmd[1:])
        if local:return remote(s,'local',cmd)
        return containers.diagnostic(args[0])
    if op=='更新应用':return grants.local_cli(['app','update',args[0],'--version',args[1],'--yes'],180)[:6000] or '已提交更新'
    cmd={'硬盘列表':'storage disks','硬盘健康':'storage health','硬盘SMART':'storage smart','检查更新':'app check-update','Compose列表':'docker compose ls'}[op]
    return grants.local_cli(cmd.split()+args)[:12000]
