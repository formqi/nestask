from pathlib import Path
import nas
import os
PORTABLE=os.getenv('NESTASK_PLATFORM')=='linux'
if PORTABLE:import portable
import os,re,subprocess,shutil
def check(test,msg):
    if not test:raise ValueError(msg)
def clean(raw):
    check(isinstance(raw,str) and raw.startswith('/') and raw.isprintable() and len(raw)<=2048,'请输入绝对目录路径')
    path=Path(raw).resolve()
    check(path!=Path('/') and path!=Path.cwd() and Path.cwd() not in path.parents and path not in Path.cwd().parents,'不可选择系统根目录或栖信私有数据目录')
    return str(path)
def inspect(raw):
    p=clean(raw)
    ok=os.path.isdir(p) and os.access(p,os.R_OK|os.X_OK)
    return dict(path=p,read=ok,write=ok and os.access(p,os.W_OK))
def dirs(s):
    return s.get('directories') or [dict(path=s['root'],mode='rw')]
def mode(s):
    return next((x['mode'] for x in dirs(s) if x['path']==s['root']),'ro')
def version():
    if PORTABLE:return os.uname().release
    try:return Path('/usr/trim/etc/version').read_text().strip()
    except OSError:return '未知'
import socket,http.client,json,secrets
_TOKEN=os.environ.pop('TRIM_API_TOKEN','')
class Gateway(http.client.HTTPConnection):
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.sock.settimeout(3)
        self.sock.connect('/var/run/trim_open_gateway_apiscope.socket')
def folders():
    if PORTABLE:return portable.roots()
    if not _TOKEN:raise ValueError('飞牛未提供共享目录接口授权')
    c=Gateway('localhost')
    try:
        body={'reqId':secrets.token_hex(8),'appName':'nestaskai','req':'trim.file.getSharedAccessibleFolders','data':{}}
        c.request('POST','/api/v1/trimapp',json.dumps(body).encode(),{'Authorization':'Bearer '+_TOKEN,'Content-Type':'application/json'})
        response=c.getresponse()
        check(response.status==200,'飞牛授权接口不可用')
        data=json.loads(response.read(1048576))
        check(data.get('code')==0,'请在应用设置中允许查询共享目录')
        paths=data['data']['paths']
        check(isinstance(paths,list),'共享目录格式不受支持')
        return [clean(x) for x in paths]
    finally:c.close()
def native(s):
    if PORTABLE:
        return dict(paths=[dict(inspect(x),native=True) for x in folders()],synced=True)
    try:
        userdirs=folders();ok=True
    except Exception:
        userdirs=[];ok=False
    builtins=[]
    for link in Path('/var/apps/nestaskai/shares').glob('*'):
        if link.is_dir():builtins.append(str(link.resolve()))
    if not ok and not s.get('nativeFolder'):builtins.append(s['root'])
    rows=[]
    for p in dict.fromkeys(userdirs+builtins):
        try:
            row=inspect(p)
            row['native']=p in userdirs
            rows.append(row)
        except (ValueError,OSError):continue
    return dict(paths=rows,synced=ok)
def select(s,path):
    p=clean(path)
    info=native(s)
    for item in info['paths']:
        if p==item['path'] and item['read']:
            return dict(root=p,nativeFolder=item['native'],directories=[dict(path=p,mode='rw' if item['write'] else 'ro')])
    if PORTABLE:raise ValueError('请选择已挂载且可读的工作目录')
    raise ValueError('请选择飞牛已授权且可读的目录，或刷新授权列表')
def verify(s):
    if PORTABLE or s.get('nativeFolder'):
        check(clean(s['root']) in folders(),'目录授权已撤回或不可用，请重新选择')
    check(inspect(s['root'])['read'],'当前目录不可访问')

# Only structured operations. No shell, raw passthrough, or user-supplied CLI flags.
OPS={
 '容器列表':('docker','docker container ls --all',0),
 '启动容器':('docker','docker container start',1),
 '停止容器':('docker','docker container stop',1),
 '重启容器':('docker','docker container restart',1),
 '网络信息':('network','local network',0),
 '启动应用':('admin','app start',1),
 '停止应用':('admin','app stop',1),
 '搜索应用':('install','app store search',1),
 '应用列表':('install','app list',0),
 '安装应用':('install','app install',2),
 '卸载应用':('uninstall','app uninstall',1),
 '开启SSH':('network','network ssh switch --enable',0),
 '关闭SSH':('network','network ssh switch --disable',0),
 '系统信息':('admin','system info',0),
 '重启应用':('admin','app restart',1),
 '重启NAS':('admin','power reboot',0),
 '关闭NAS':('admin','power poweroff',0)
}
QUERY={'容器列表','应用列表','系统信息','网络信息','搜索应用'}
def arguments(s,text):
    parts=text.split()
    check(parts and parts[0] in OPS,'操作不支持，请查看系统权限中的指令表')
    op,*args=parts
    group,cmd,count=OPS[op]
    check(len(args)==count and all(re.fullmatch(r'[\w][\w.+-]{0,59}' if op=='搜索应用' else nas.TARGET,x) for x in args),'请检查应用名、版本或容器 ID')
    check(op in QUERY or not args or args[0].lower()!='nestaskai','请在飞牛桌面管理栖信本身')
    if op=='安装应用':args.insert(1,'--version')
    return cmd.split()+args+([] if op in QUERY else ['--yes'])
def compatible():
    if PORTABLE:return False
    try:return tuple(map(int,version().split('.'))) >= (1,2,800)
    except ValueError:return False
def local_cli(args,timeout=30):
    if PORTABLE:raise ValueError("当前环境未接入飞牛系统接口")
    check(compatible(),'请先升级 fnOS 至 1.2.0800 或更高版本')
    home=Path('fnos-profile').absolute();home.mkdir(mode=0o700,exist_ok=True)
    exe=str(Path(__file__).resolve().parent/'fnos-cli')
    env=dict(PATH='/usr/bin:/bin',HOME=str(home),XDG_CONFIG_HOME=str(home/'config'),XDG_DATA_HOME=str(home/'data'),LANG='C.UTF-8')
    for name in ('XDG_RUNTIME_DIR','DBUS_SESSION_BUS_ADDRESS','SSL_CERT_FILE'):
        if name in os.environ:env[name]=os.environ[name]
    try:
        r=subprocess.run([exe,'--profile','nestaskai-local','--host','127.0.0.1','--scheme','http','--port','5666',*args],
            env=env,cwd=home,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    except subprocess.TimeoutExpired:raise ValueError('等待飞牛超时，请核实执行结果后再试')
    if r.returncode:
        error=r.stderr.decode(errors='replace').lower()
        if any(x in error for x in ('login first','unauthorized','session is required','invalid_grant','invalid code','expired')):raise ValueError('请从飞牛管理重新连接账号，使用新的一次性授权码')
        if 'permission denied' in error or 'forbidden' in error:raise ValueError('飞牛拒绝该操作，请检查账号已授权范围')
        if 'connection refused' in error:raise ValueError('本机飞牛服务 5666 端口不可用')
        if any(x in error for x in ('tls','certificate','issuer')):raise ValueError('请检查飞牛 HTTPS 证书与主机地址')
        if any(x in error for x in ('keyring','keychain','secret service','secure storage')):raise ValueError('系统安全存储不可用，未降低凭据保护级别')
        raise ValueError('飞牛未完成操作，请核对官方授权、参数或应用中心状态')
    return r.stdout.decode(errors='replace')
def perform(s,q):
    check(s['enabled'] and s.get('permission')=='danger-full-access','系统操作需要开启应用全部权限')
    if PORTABLE:
        if q=='系统信息':return nas.overview(q,version()).replace('fnOS ','Linux ')
        if q=='网络信息':return nas.overview(q,version())
        raise ValueError('当前环境不支持此系统操作，请使用已授权的 SSH 设备')
    args=arguments(s,q)
    op=q.split()[0]
    if op in ('网络信息','系统信息'):return nas.overview(op,version())
    if op in ('启动容器','停止容器','重启容器'):
        args[-2]=nas.container_id(local_cli(['docker','container','ls','--all']),args[-2])
    result=local_cli(args,180)
    if op in QUERY:return nas.display(result)
    return '已向飞牛提交 '+q+'。请查询实际状态确认结果。\n'+result[:1200]
def authurl():
    from urllib.parse import urlsplit
    result=json.loads(local_cli(['login','--authorize-only','--agent-name','NesTask']))
    url=result.get('authorization_url') or result.get('data',{}).get('authorization_url')
    check(url and urlsplit(url).scheme=='http' and urlsplit(url).netloc=='127.0.0.1:5666' and urlsplit(url).path=='/signin','请检查官方授权地址')
    return urlsplit(url)._replace(scheme='',netloc='').geturl()
