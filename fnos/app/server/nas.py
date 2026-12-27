"""Explicit fnOS operations. Only complete requests from a trusted caller match."""
import json,os,re,socket,subprocess
from pathlib import Path

TARGET=r'[A-Za-z0-9][A-Za-z0-9_.+-]{0,119}'
def parse(q):
    if q.startswith('/飞牛 '):return q[4:].strip()
    s=re.sub(r'^(?:请|麻烦)?(?:帮我|给我|帮忙)?(?:把|将)?','',q.strip()).rstrip('。！!？?').strip()
    if '\n' in s:return None
    view=re.sub(r'^(?:查看|看看|查询|列出|显示|看下|检查|看一下)(?:一下)?(?:当前|所有|全部|已安装的)?','',s)
    for name,expr in [('容器列表',r'(?:docker\s*)?容器(?:列表|状态|有哪些)?|有哪些容器|docker列表'),('应用列表',r'(?:飞牛)?(?:已安装的?)?应用(?:列表|有哪些)?|安装了哪些应用'),('系统信息',r'(?:飞牛|NAS)?系统(?:信息|概览)|NAS状态'),('网络信息',r'(?:飞牛|NAS)?网络(?:信息|配置|状态)|本机IP|SSH状态')]:
        if re.fullmatch(expr,view,re.I):return name
    m=re.fullmatch(r'(?:搜索|查找)(?:飞牛)?应用\s*([\w.+-]{1,60})',s)
    if m:return '搜索应用 '+m[1]
    m=re.fullmatch(r'(安装)(?:飞牛)?应用\s*('+TARGET+r')\s+(?:版本\s*)?('+TARGET+r')',s)
    if m:return '安装应用 '+m[2]+' '+m[3]
    for typ,verbs in [('容器','启动|停止|重启'),('应用','卸载|重启|启动|停止')]:
        noun=(r'(?:Docker\s*)?' if typ=='容器' else '(?:飞牛)?')+typ
        m=re.fullmatch('('+verbs+r')\s*(?:'+noun+r'\s*('+TARGET+r')|('+TARGET+r')\s*'+noun+')',s,re.I)
        if m:return m[1]+typ+' '+(m[2] or m[3])
        m=re.fullmatch(noun+r'\s*('+TARGET+r')\s*('+verbs+')',s,re.I)
        if m:return m[2]+typ+' '+m[1]
    m=re.fullmatch(r'(开启|打开|启用|关闭|停用)\s*SSH(?:服务)?',s,re.I)
    if m:return ('关闭' if m[1] in ('关闭','停用') else '开启')+'SSH'
    m=re.fullmatch(r'(重启|关闭)\s*(?:NAS|飞牛系统|飞牛主机)',s,re.I)
    if m:return m[1]+'NAS'
    return None

def overview(op,version):
    if op=='系统信息':
        seconds=float(Path('/proc/uptime').read_text().split()[0])
        mem={k:int(v.split()[0]) for k,v in (x.split(':',1) for x in Path('/proc/meminfo').read_text().splitlines())}
        return f"{socket.gethostname()} · fnOS {version}\n运行 {int(seconds//86400)} 天 {int(seconds//3600%24)} 小时\nCPU {os.cpu_count()} 线程 · 负载 {os.getloadavg()[0]:.2f}\n内存可用 {mem['MemAvailable']/1048576:.1f} / {mem['MemTotal']/1048576:.1f} GiB"
    def read(*args):
        return subprocess.check_output(args,timeout=5,stderr=subprocess.DEVNULL,text=True).strip()
    ips=json.loads(read('/usr/sbin/ip' if Path('/usr/sbin/ip').exists() else '/usr/bin/ip','-j','address','show'))
    rows=['网卡与地址']
    for dev in ips:
        if dev['ifname']=='lo':continue
        addrs=[a['local']+'/'+str(a['prefixlen']) for a in dev.get('addr_info',[]) if a['scope']=='global']
        if addrs:rows.append(dev['ifname']+'  '+', '.join(addrs))
    rows.append('默认路由  '+(read('/usr/sbin/ip' if Path('/usr/sbin/ip').exists() else '/usr/bin/ip','route','show','default') or '无'))
    rows.extend('DNS  '+s.split()[1] for s in Path('/etc/resolv.conf').read_text().splitlines() if s.startswith('nameserver ') and len(s.split())>1)
    rows.append('TCP 22 端口  '+('监听中' if read('/usr/bin/ss','-Hlnt','sport = :22') else '未监听'))
    return '\n'.join(rows)

def records(raw):
    try:data=json.loads(raw)
    except ValueError:return []
    for _ in range(5):
        if isinstance(data,list):return [v for v in data if isinstance(v,dict)]
        if not isinstance(data,dict):break
        data=next((data[k] for k in ('data','list','items','apps','containers','records','rows','result','packages','appList') if isinstance(data.get(k),(dict,list))),None)
    return []

def row(v):
    fields={str(k).lower().replace('_',''):z for k,z in v.items()}
    def get(*names):
        for k in names:
            val=fields.get(k)
            if isinstance(val,list) and val:val=val[0]
            if isinstance(val,(str,int)) and str(val):return str(val).strip().lstrip('/')
        return ''
    return get('appname','name','names','containername','package','displayname'),get('containerid','id'),get('version','latestversion','image','displayname'),get('state','status','running')

def display(raw):
    lines=[]
    for v in records(raw):
        name,ident,version,status=row(v)
        if name or ident:lines.append(' · '.join(a for a in (name,version,status,ident[:12]) if a))
    if lines:return ('共 '+str(len(lines))+' 项\n'+'\n'.join(lines))[:6000]
    return raw[:6000] or '飞牛已接收请求'

def container_id(raw,target):
    entries=[row(x) for x in records(raw)]
    exact=[ident for name,ident,*_ in entries if name==target or ident==target]
    matches=exact or [ident for _,ident,*_ in entries if len(target)>=12 and ident.startswith(target)]
    if len(matches)!=1 or not re.fullmatch(TARGET,matches[0]):raise ValueError('未唯一匹配容器，请查看容器列表并使用准确名称或 ID')
    return matches[0]
