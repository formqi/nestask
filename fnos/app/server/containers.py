import json,re,graphlib
import grants,nas

def cli(*args):
    return json.loads(grants.local_cli(['docker','container',*args]))
def detail(cid):
    if not re.fullmatch(nas.TARGET,cid):raise ValueError('容器 ID 无效')
    data=cli('inspect',cid)
    for _ in range(6):
        if isinstance(data,list) and len(data)==1:data=data[0]
        if isinstance(data,str):data=json.loads(data)
        if not isinstance(data,dict):break
        if 'State' in data or 'Config' in data:return data
        data=next((data[k] for k in ('data','result','container','inspect','info','detail','containerInfo') if k in data),None)
    raise ValueError('飞牛没有返回容器详情')
def inventory():
    rows=nas.records(grants.local_cli(['docker','container','ls','--all']))
    groups={}
    for row in rows:
        name,cid,_,status=nas.row(row)
        labels=row.get('Labels',row.get('labels'))
        if not isinstance(labels,dict) or status.lower() not in ('created','exited','stopped','running','restarting','paused','dead','removing'):
            d=detail(cid)
            labels=(d.get('Config') or {}).get('Labels') or {}
            status=d['State']['Status']
        fields={k.split('compose.',1)[1]:v for k,v in labels.items() if k.startswith('com.docker.compose.')}
        if not fields.get('project') or str(fields.get('oneoff')).lower()=='true':continue
        if not re.fullmatch(nas.TARGET,cid):raise ValueError('容器 ID 无效')
        deps={x.split(':')[0] for x in fields.get('depends_on','').split(',') if x}
        groups.setdefault(fields['project'],{}).setdefault(fields.get('service') or name,[]).append((cid,name,status.lower(),deps))
    return groups
def project(op,name,stop):
    services=inventory().get(name)
    if not services:raise ValueError('找不到带该项目标签的容器。请核对项目名，或先在 Docker 中部署。')
    graph={k:set().union(*(x[3] for x in rows)) & services.keys() for k,rows in services.items()}
    order=list(graphlib.TopologicalSorter(graph).static_order())
    if op=='停止项目':order.reverse()
    action={'启动项目':'start','停止项目':'stop','重启项目':'restart'}[op]
    plan=[(cid,n) for k in order for cid,n,status,_ in services[k] if status in (('created','exited','stopped') if action=='start' else ('running','restarting'))]
    done=[]
    for cid,n in plan:
        try:
            if stop():raise ValueError('已停止')
            grants.local_cli(['docker','container',action,cid,'--yes'],120)
            done.append(n)
        except ValueError as e:raise ValueError('已提交 '+str(len(done))+' 项，在 '+n+' 中断。'+str(e))
    return op+' · '+name+' · 已提交 '+str(len(done))+' 个容器。'+', '.join(done)+'\n仅处理已有且状态匹配的容器。请查看容器列表核实。'
def diagnostic(name):
    cid=nas.container_id(grants.local_cli(['docker','container','ls','--all']),name)
    info=detail(cid);s=info['State'];h=s.get('Health') or {}
    lines=['飞牛容器诊断 · 标准输出及错误流需 Docker 日志访问权限',str(s.get('Status'))+' · 重启 '+str(info.get('RestartCount','?'))+' 次 · 退出码 '+str(s.get('ExitCode','?'))]
    for k in ['StartedAt','FinishedAt','OOMKilled','Error']:
        if s.get(k):lines.append(k+' '+str(s[k])[:600])
    if h:lines.append('健康检查 '+str(h.get('Status')))
    for x in (h.get('Log') or [])[-5:]:lines.append(str(x.get('End'))+' '+str(x.get('Output',''))[:800])
    return '\n'.join(lines)
