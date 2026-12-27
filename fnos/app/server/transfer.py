"""Portable workspace data. Never import sessions, accounts, permissions or executable settings."""
import hashlib,json,secrets,time
import desk,journal

def export(s):
    rows=[]
    sources=set()
    size=0
    with journal.conn() as c:
        for raw, in c.execute('select entry from log order by id'):
            row=json.loads(raw)
            if row.get('root')!=s['root']:continue
            row={k:row[k] for k in ('q','source','at','result','model','failed','mode') if k in row}
            size+=len(json.dumps(row).encode())
            if size>20000000:raise ValueError('历史超过迁移上限，请使用停服备份')
            rows.append(row)
            sources.add(row['source'])
    items=[{k:v for k,v in obj.items() if k in ('title','kind','text','report','clock','day')} for obj in s.get('desk',{}).values() if obj['root']==s['root']]
    return dict(format='nestask-1',model=s['model'],titles={k:v for k,v in s.get('titles',{}).items() if k in sources},items=items,log=rows)

def restore(s,save,d,models):
    if d.get('format')!='nestask-1':raise ValueError('请选择栖信迁移文件')
    if d['log'] and not s['history']:raise ValueError('请先开启历史')
    fingerprint=hashlib.sha256((s['root']+journal.dump(d)).encode()).hexdigest()
    if fingerprint in s.get('imports',[]):raise ValueError('此备份已经导入')
    tmp=dict(s,desk=dict(s.get('desk',{})))
    for item in d['items']:
        params={k:item[k] for k in ('title','kind','text','report','clock','day') if k in item}
        if params.get('report') and params['kind']!='timer':raise ValueError('无效数据源')
        uid=next(iter(set_after(tmp,params)))
        tmp['desk'][uid]['enabled']=False
    titles=dict(s.get('titles',{}))
    ids={}
    with journal.conn() as c:
        for x in d['log']:
            src=x['source']
            if not isinstance(src,str) or not isinstance(x['q'],str) or not isinstance(x['result'],str) or not 0<int(x['at'])<32503680000:raise ValueError('无效历史记录')
            key=ids.setdefault(src,'chat-'+secrets.token_hex(14))
            titles[key]=str(d['titles'].get(src,x['q']))[:60]
            journal.add(c,dict(source=key,root=s['root'],q=x['q'],result=x['result'],at=int(x['at']),model=str(x.get('model',''))[:90],failed=bool(x.get('failed')),mode='导入',steps=[],branch=True))
        save(desk=tmp['desk'],reportKeys=tmp.get('reportKeys',{}),titles=titles,model=d['model'] if d.get('model') in models else s['model'],imports=s.get('imports',[])+[fingerprint])
    return dict(threads=len(ids),items=len(d['items']))

def set_after(tmp,params):
    before=set(tmp['desk'])
    desk.library(tmp,tmp.update,dict(params,op='put'))
    return set(tmp['desk'])-before
