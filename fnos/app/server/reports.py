"""Read-only HTTPS JSON reports. Each task owns its credentials and baseline."""
import json,re,hashlib,secrets
from urllib import request,error,parse

class Direct(request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def recipient(s):
    if not all(s.get(k) for k in ('token','owner','owner_context')):
        raise ValueError('请先用主绑定微信发一条消息')
    return hashlib.sha256(s['owner'].encode()).hexdigest()

def validate(spec):
    if not isinstance(spec,dict):raise ValueError('请填写数据源')
    base=spec.get('base','').rstrip('/')
    u=parse.urlsplit(base)
    if not re.fullmatch(r'https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9._~-]+)*',base) or not u.hostname or '..' in base:
        raise ValueError('请输入不含密码与查询参数的 HTTPS 地址')
    data=spec.get('sources',{})
    metrics=spec.get('metrics',[])
    if not (isinstance(data,dict) and 1<=len(data)<=8 and isinstance(metrics,list) and 1<=len(metrics)<=24):raise ValueError('需要 1 至 8 个查询和 1 至 24 个指标')
    for path in data.values():
        if not re.fullmatch(r'/[a-zA-Z0-9._/?=&{}~%-]*',path) or '..' in path or path.startswith('//'):raise ValueError('仅允许相对查询路径')
    for m in metrics:
        if m.get('source') not in data or not re.fullmatch(r'[\w.*-]{1,150}',m.get('field','')) or not re.fullmatch(r'[^\r\n]{1,50}',m.get('label','')):raise ValueError('请检查数据源、字段路径与指标名称')
    return base

def configure(s,d,key,row,old):
    credentials=dict(s.get('reportKeys',{}))
    if d.get('push') is True:
        row.update(push=True,recipient=recipient(s))
    spec=d.get('report')
    if spec is not None:
        base=validate(spec)
        prior=credentials.get(key,{})
        same=base==prior.get('base')
        token=d.get('credential','').strip() or (prior.get('token','') if same else '')
        if token and not re.fullmatch(r'[!-~]{1,1000}',token):raise ValueError('访问令牌格式无效')
        if not same and prior.get('token') and not token:raise ValueError('更换地址后需要重新填写令牌')
        baseline=prior.get('previous') if same and old.get('report')==spec else None
        if not old and isinstance(d.get('baseline'),dict):
            b=d['baseline']
            if re.fullmatch(r'\d\d月\d\d日 \d\d:\d\d',b.get('stamp','')):
                baseline={k:v for k,v in b.items() if k=='stamp' or type(v)==int}
        credentials[key]=dict(base=base,token=token,previous=baseline)
        row['report']=spec
    else:credentials.pop(key,None)
    row['revision']=secrets.token_hex(8)
    return credentials

def measure(data,m):
    nodes=[data]
    for part in m['field'].split('.'):
        if part=='*':
            nodes=[child for arr in nodes for child in arr if isinstance(arr,list)]
            if len(nodes)>100000:raise ValueError('统计范围过大')
        else:
            if m.get('filter') and part==m['field'].split('.')[-1]:
                f=m['filter']
                nodes=[v for v in nodes if f.get('contains','') in str(v.get(f['field'],'')).lower() and str(v.get(f['field'],'')).lower().endswith(f.get('suffix',''))]
            nodes=[x[part] for x in nodes]
    if not all(type(x) in (int,float) for x in nodes):raise ValueError('统计字段必须是数字')
    return sum(nodes)

def collect(row,cred,stamp):
    spec=row['report']
    base=validate(spec)
    if not cred or cred['base']!=base:raise ValueError('请重新保存数据源')
    headers={'User-Agent':'Nestask-Daily','Accept':'application/json'}
    if cred['token']:headers['Authorization']='Bearer '+cred['token']
    client=request.build_opener(Direct(),request.ProxyHandler({}))
    budget=24*1024*1024
    stats={'stamp':stamp.strftime('%m月%d日 %H:%M')}
    for name,path in spec['sources'].items():
        batch=[]
        for page in range(1,21):
            req=request.Request(base+path.replace('{page}',str(page)),headers=headers)
            try:
                with client.open(req,timeout=15) as f:raw=f.read(budget+1)
            except error.HTTPError as e:raise ValueError('数据源 HTTP '+str(e.code)+'，请检查地址与授权') from None
            budget-=len(raw)
            if budget<0:raise ValueError('响应过大')
            data=json.loads(raw)
            if '{page}' not in path:break
            if not isinstance(data,list):raise ValueError('分页接口需要返回列表')
            batch.extend(data)
            if len(data)<int(spec.get('pageSize',100)):
                data=batch
                break
        else:raise ValueError('分页过多')
        for m in spec['metrics']:
            if m['source']==name:stats[m['label']]=measure(data,m)
    prev=cred.get('previous') or {}
    lines=[row['title'],stats['stamp']+' 北京时间',row['text'][:150],'']
    for m in spec['metrics']:
        k=m['label']
        delta=f"（{stats[k]-prev[k]:+d}）" if m.get('delta') and type(prev.get(k))==int and type(stats[k])==int else ''
        lines.append(k+' '+str(stats[k])+delta)
    if prev:lines+=['','括号内为较 '+prev['stamp']+' 的变化']
    return '\n'.join(lines),stats

GUIDE="""用户要定时、订阅数据、日报或周期推送时，一律使用栖信定时任务，禁止另装脚本或系统计划。结合多轮消息收集目标、指标、北京时间、推送渠道，缺什么问什么。先核实官方文档，未知接口不要编造。用 service 的 action=plan_timer 提交待配置草稿，arguments 格式为 {title,text,clock:"HH:MM",day:-1每天或0至6表示周一至周日,push:是否推送主微信,report:{base:HTTPS基础地址,sources:{自取查询名:"/相对路径"},metrics:[{label:展示名,source:查询名,field:"a.*.b"数组求和或点分数字路径,delta:true,filter:可选{field:同级字段,contains:小写子串,suffix:小写后缀}}]},authUrl:官方生成令牌的HTTPS链接,scope:最小只读权限和授权步骤,requiresToken:true}。可用 {page} 作为分页参数并在report指定pageSize，默认100。只支持GET数字统计和可选Bearer认证。普通只读任务用text写执行说明，省略report和授权字段。不得包含凭据，不要让用户在微信或对话中发令牌。返回草稿后说明怎么授权，在栖信定时任务填入后自动验证创建，勿宣称已经启用。"""

def plan(s,j,args):
    if not s['history'] or j.get('timer') or j.get('mode') not in ('微信','harness'):raise ValueError('请开启历史并使用主账号')
    p={k:args[k] for k in ('title','text','clock','day','push','report','authUrl','scope','requiresToken') if k in args}
    if not p.get('title') or not p.get('text') or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',p.get('clock','')) or p.get('day') not in range(-1,7):raise ValueError('请补齐名称、说明和执行时间')
    if p.get('report'):validate(p['report'])
    if len(json.dumps(p,ensure_ascii=False))>8500:raise ValueError('草稿过长')
    if p.get('authUrl'):
        u=parse.urlsplit(p['authUrl'])
        if u.scheme!='https' or not u.hostname or u.username is not None or not re.fullmatch(r'https://[a-zA-Z0-9.-]+(?:/[a-zA-Z0-9._~/%?&=+,;-]*)?',p['authUrl']):raise ValueError('请提供官方 HTTPS 授权链接')
    if p.get('requiresToken') and not (p.get('authUrl') and p.get('scope') and p.get('report')):raise ValueError('请提供数据接口、授权链接及最小权限')
    p['draft']=secrets.token_hex(12)
    j['_timerPlan']=p
    return '草稿已准备，尚未启用。请提醒用户在栖信定时任务中核对数据源并填写授权。'
