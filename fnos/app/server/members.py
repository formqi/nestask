"""WeChat membership scoped to a single bot binding. No member-supplied identity."""
import secrets,hashlib,time
MODES=('read-only','workspace-write','danger-full-access')
def validate(ok,msg):
    if not ok:raise ValueError(msg)
def fingerprint(s,user):
    return hashlib.sha256((s['salt']+'\0'+user).encode()).hexdigest()[:32]
def reset():
    return dict(members={},channels={},invites={},membership=secrets.token_hex(12))
def profile(s,user):
    if s.get('owner') and user==s['owner']:
        return dict(name='绑定人',admin=True,mode=MODES[-1],commands=True,enabled=True,id='owner')
    return s.get('members',{}).get(fingerprint(s,user))
def effective(s,p):
    validate(p and p['enabled'],'未获授权或已停用')
    return MODES[min(MODES.index(s.get('permission',MODES[0])),MODES.index(p['mode']))]
def roster(s):
    return dict(bound=bool(s['token']),members=list(s.get('members',{}).values()))
def fields(d):
    name=d['name'].strip()
    validate(0<len(name)<=24 and name!='绑定人' and name.isprintable(),'请填写 1 到 24 字的成员备注')
    validate(d['mode'] in MODES and all(type(d[k]) is bool for k in ('admin','commands','enabled')),'权限值无效')
    return dict(name=name,mode=d['mode'],admin=d['admin'],commands=d['commands'],enabled=d['enabled'])
def edit(s,save,d):
    users=dict(s.get('members',{}))
    channels=dict(s.get('channels',{}))
    key=next((k for k,x in users.items() if x['id']==d['id']),None)
    validate(key is not None,'成员不存在')
    if d['op']=='remove':
        users.pop(key)
        channels.pop(key,None)
    elif d['op']=='update':users[key]=dict(fields(d),id=d['id'])
    else:raise ValueError('未知操作')
    save(members=users,channels=channels)
def add(s,save,person,user,token,base,bot):
    validate(user and token and bot,'缺少微信身份信息，请重新扫码')
    validate(not profile(s,user),'该微信已绑定，不能重复添加')
    validate(token!=s.get('token') and bot!=s.get('owner_bot') and not any(c['token']==token or c['bot']==bot for c in s.get('channels',{}).values()),'机器人已被绑定')
    key=fingerprint(s,user)
    record=dict(fields(person),id=secrets.token_hex(6))
    channel=dict(token=token,base=base,bot=bot,cursor='')
    save(members={**s.get('members',{}),key:record},channels={**s.get('channels',{}),key:channel})
def control(s,save,user,q):
    p=profile(s,user)
    mode=effective(s,p)
    if q=='/权限':
        return ('管理员' if p['admin'] else '成员')+' · '+mode+' · 快捷命令'+('已开' if p['commands'] and s['commands'] else '已关')
    if q=='/成员' or q.startswith('/停用 '):
        validate(p['admin'],'仅管理员可管理成员')
        if q=='/成员':
            return '\n'.join(x['id']+' '+x['name']+(' 管理员' if x['admin'] else '')+(' 已停用' if not x['enabled'] else '') for x in s.get('members',{}).values()) or '暂未添加成员'
        target=next((x for x in s.get('members',{}).values() if x['id']==q[4:].strip()),None)
        validate(target and not target['admin'],'仅可停用普通成员')
        edit(s,save,{**target,'op':'update','enabled':False})
        return '已停用 '+target['name']
    if q.startswith('/run '):validate(p['commands'] and s['commands'],'未授权快捷命令')
