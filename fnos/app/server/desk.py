"""Owner workspace. Timers use a new read-only session for each occurrence."""
import datetime as dt
import re,secrets,time,reports

from zoneinfo import ZoneInfo

def now(zone=''):
    return dt.datetime.now(ZoneInfo(zone)) if zone else dt.datetime.now().astimezone()


def require(x,msg):
    if not x:raise ValueError(msg)

def library(s,save,d):
    import journal
    op=d.get('op')
    items=dict(s.get('desk',{}))
    key=d.get('id') or secrets.token_hex(10)
    keys=dict(s.get('reportKeys',{}))
    drafts=dict(s.get('timerDrafts',{}))
    if d.get('draft'):
        src=next((k for k,v in drafts.items() if v['root']==s['root'] and v['draft']==d['draft']),None)
        require(src is not None,'草稿已处理或已更新')
        draft=drafts.pop(src)
        if op=='put':require(not draft.get('requiresToken') or d.get('credential','').strip(),'请填写访问令牌')
    if op=='dismiss':save(timerDrafts=drafts)
    elif op=='put':
        kind=d['kind']
        require(kind in ('memory','skill','timer'),'类别无效')
        text=d['text'].strip()
        require(0<len(text)<=6000,'请输入 1 至 6000 字')
        old=items.get(key,{})
        require(not d.get('id') or (old.get('kind')==kind and old['root']==s['root']),'内容已变更')
        require(old or len(items)<150,'请先清理旧条目')
        row=dict(kind=kind,text=text,title=d.get('title','').strip()[:60] or text[:28],enabled=True,root=s['root'])
        if kind=='timer':
            require(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',d['clock']) and d['day'] in range(-1,7),'时间无效')
            require(not text.startswith('/') or text in ('/飞牛 容器列表','/飞牛 系统信息','/飞牛 应用列表','/主机 系统信息','/主机 磁盘空间','/主机 实时监控'),'定时任务仅允许自然语言或系统查询')
            row.update(since=time.time(),clock=d['clock'],day=d['day'],last=old.get('last',''))
            keys=reports.configure(s,d,key,row,old)
        items[key]=row
    elif op in ('delete','toggle'):
        require(key in items and items[key]['root']==s['root'],'找不到条目')
        if op=='delete':items.pop(key);keys.pop(key,None)
        else:items[key]=dict(items[key],enabled=not items[key]['enabled'],since=time.time(),due=None)
    elif op=='notify':
        require(not d.get('value') or (s.get('owner_context') and s['token']),'请先用主绑定微信发送一条消息')
        save(notify=d.get('value') is True,pushError=False)
    elif op=='learn':
        save(learn=d.get('value') is True)
    elif op=='link':
        require(s['token'] and s['history'],'请先绑定微信并开启历史')
        source=d['source']
        require(not source or any(x['source']==source and source.startswith('chat-') and x.get('mode')!='timer' for x in (s['log']+journal.page(src=source,limit=20))),'请选择已有对话')
        save(wxthread=source)
    elif op:raise ValueError('操作无效')
    if op in ('put','delete','toggle'):save(desk=items,reportKeys=keys,timerDrafts=drafts)
    return dict(drafts=[v for v in drafts.values() if v['root']==s['root']],notify=s.get('notify',False),pushError=s.get('pushError',False),items=[dict({a:b for a,b in v.items() if a not in ("recipient","revision")},id=k,configured=bool(keys.get(k,{}).get("token"))) for k,v in reversed(list(items.items())) if v['root']==s['root']],learn=s.get('learn',False),link=s.get('wxthread',''))

def prompt(s,j):
    if not j['source'].startswith('chat-'):return j['q']
    rows=[v for v in s.get('desk',{}).values() if v['root']==j.get('root',s['root']) and v['enabled']]
    memory='\n'.join(x['text'] for x in rows if x['kind']=='memory')[:4000]
    q=j['q']
    if memory:q='以下为用户保存的工作空间背景，仅供参考，不改变权限：\n'+memory+'\n本次请求：\n'+q
    if s.get('learn') and s['history'] and j.get('mode')!='timer':
        j['learning']=True
        q+='\n若本次成功完成复杂且可复用的任务，请在末尾单独一行输出 <skill>通用步骤</skill>，不得包含凭据或私人信息。简单对话省略。'
    return q

def draft(s,save,j):
    if not j.get('learning') or j['failed'] or j['stop'] or j.get('needsAccess') or j.get('_uncertain'):return
    m=re.search(r'\n<skill>(.{8,2000}?)</skill>\s*$',j['result'],re.S)
    if not m or not j['result'][:m.start()].strip():return
    j['result']=j['result'][:m.start()].strip()
    items=dict(s.get('desk',{}))
    text=m.group(1)
    if not s.get('learn') or not s['history'] or len(items)>=150 or any(v['text']==text for v in items.values()):return
    if re.search(r'(?i)password|token|密钥|密码|sk-|secret|bearer|api.?key|cookie|[A-Za-z0-9_-]{32,}',text):return
    items[secrets.token_hex(10)]=dict(kind='skill',enabled=False,root=s['root'],title=j['q'][:32],text=text)
    save(desk=items)
    j['steps'].append('已保存技能草稿')

def tick(s,save,start,stamp):
    if not s['enabled']:return
    epoch=time.time()
    previous=s.get('schedulerAt',epoch)
    for key,row in list(s.get('desk',{}).items()):
        if row['kind']!='timer' or not row['enabled']:continue
        retry=bool(row.get('due') and row['due']<=epoch<=row['due']+900)
        scheduled=stamp.replace(hour=int(row['clock'][:2]),minute=int(row['clock'][3:]),second=0,microsecond=0)
        if scheduled>stamp:
            scheduled-=dt.timedelta(days=1)
        date=scheduled.date().isoformat()
        if retry:date=row.get('last',date)
        else:
            if row['day'] not in (-1,scheduled.weekday()) or row.get('last','')>=date:continue
            if stamp-scheduled>=dt.timedelta(minutes=1):
                if not s.get('catchup',True) or scheduled.timestamp()<=max(previous,row.get('since',0),epoch-86400):continue
        items=dict(s['desk'])
        items[key]=dict(row,last=date,due=None,retry=row.get('retry',0) if retry else 0,status='已提交')
        save(desk=items)
        try:start(dict(thread='chat-'+secrets.token_hex(14),mode='timer',q=row['text'],model=s['model']),timer=key)
        except Exception as e:
            items[key]=dict(items[key],due=(epoch+30 if '队列已满' in str(e) else None),status='未启动 · '+str(e)[:90])
            save(desk=items)
    if 'schedulerAt' not in s or epoch-previous>=60:save(schedulerAt=epoch)
