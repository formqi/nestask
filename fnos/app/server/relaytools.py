"""Local streaming adapter. Tool use remains buffered until review has passed."""
from pathlib import Path
import difflib,json,re,time,datetime
import ops,services
def redact(text):
    return re.sub(r'(?i)(bearer\s+|sk-|(?:token|password|api[-_]?key|secret)\s*[:=]\s*)[^\s,"]+',r'\1***',str(text))
def event(j,title,details=''):
    j.setdefault('trace',[]).append(dict(title=title,details=redact(details)[:4500],at=int(time.time())))
    j['trace']=j['trace'][-30:]
def preview(j,name,args):
    detail=str(args.get('command','')) if name=='bash' else ''
    if name in ('read','read_image','glob','grep'):detail=str(args.get('file_path',args.get('path','')))
    if name in ('write','edit'):
        path=args.get('file_path','')
        detail=str(path)
        try:
            root=Path(j['root']);p=root/path
            if not j['tools']['files'] or root not in p.resolve().parents or p.is_symlink():return event(j,name,detail)
            if p.exists() and (not p.is_file() or p.stat().st_size>120000):return event(j,name,detail)
            old=p.read_text() if p.exists() else ''
            new=args.get('content','') if name=='write' else old.replace(args['old_string'],args['new_string'],-1 if args.get('replace_all') else 1)
            detail='\n'.join(difflib.unified_diff(old.splitlines(),new.splitlines(),fromfile=path,tofile=path,lineterm='')) or path
        except Exception:pass
    elif name=='apply_patch':detail=args.get('input','')
    event(j,'计划修改 · '+name if name in ('write','edit','apply_patch') else name,detail)
def compact(j,body):
    messages=body.get('messages',[])
    if len(messages)<6 or j.get('contextUsed',0)<815000:return
    cut=next((i for i in range(len(messages)//2,len(messages)-2) if messages[i].get('role')=='user' and 'tool_result' not in str(messages[i]['content'])[:500]),None)
    if not cut:return
    bits=[]
    for m in messages[:cut]:
        c=m['content']
        t=c if isinstance(c,str) else ' '.join(v.get('text','') for v in c if v.get('type')=='text')
        if t:bits.append(m['role']+': '+t[:360])
    summary='较早消息摘录，仅供参考。\n'+'\n'.join(bits)[-16000:]
    body['messages']=[dict(role='user',content=summary),dict(role='assistant',content='已记录历史摘要。')]+messages[cut:]
    event(j,'已压缩早期上下文','历史原文仍保存在栖信。')
def record_usage(job,e):
    start=e.get('type')=='message_start'
    usage=(e.get('message') or {}).get('usage') if start else e.get('usage')
    if not isinstance(usage,dict):return
    totals=job.setdefault('usage',{})
    keys=['input_tokens','cache_read_input_tokens','cache_creation_input_tokens'] if start else ['output_tokens']
    for k in keys:
        if type(usage.get(k))==int:totals[k]=totals.get(k,0)+usage[k]
    if start:job['contextUsed']=sum(usage.get(k) or 0 for k in keys)
def stream(r,job,guard):
    raw=bytearray();blocks={};buffer='';last=0
    while True:
        line=r.readline(16000001-len(raw))
        if not line:break
        raw+=line
        if len(raw)>16000000 or not guard():raise ValueError('stream interrupted')
        if not line.startswith(b'data:'):continue
        e=json.loads(line[5:]);t=e['type'];idx=e.get('index',0)
        record_usage(job,e)
        if t=='content_block_start':blocks[idx]=e['content_block'].copy()
        if t=='content_block_delta':
            d=e['delta'];b=blocks[idx];kind=d['type']
            if kind=='text_delta':
                buffer+=d.get('text','');b['text']=b.get('text','')+d.get('text','')
                if time.monotonic()-last>.08:job['result']=buffer;last=time.monotonic()
            elif kind=='thinking_delta':b['thinking']=b.get('thinking','')+d.get('thinking','')
            elif kind=='signature_delta':b['signature']=b.get('signature','')+d.get('signature','')
            elif kind=='input_json_delta':b['_json']=b.get('_json','')+d['partial_json']
        if t=='message_stop':raw.extend(b'\n');break
    if buffer:job['result']=buffer
    for b in blocks.values():
        if b.get('_json'):b['input']=json.loads(b.pop('_json'))
        b.pop('_json',None)
    return bytes(raw),list(blocks.values())
def setup(j,body):
    messages=body.get('messages',[])
    if not messages:return
    content=messages[-1].get('content')
    if isinstance(content,list):
        for block in content:
            if block.get('type')=='tool_result':event(j,'工具结果',str(block.get('content',''))[:2500])
    if j.get('_image'):
        for msg in reversed(messages):
            if msg['role']=='user' and j['_marker'] in str(msg['content']):
                if isinstance(msg['content'],str):msg['content']=[dict(type='text',text=msg['content'])]
                msg['content'].append(j['_image']);break
    compact(j,body)
    if j.get('_service') and j['tools']['other']:body.setdefault('tools',[]).append(services.SPEC)
    if j.get('_action') and j['tools']['other']:
        names=[name for name in ops.OP if name in ops.READ or j['limit']=='danger-full-access']
        desc='飞牛 NAS 本机接口。查询主机、容器、磁盘、应用等优先使用。一次单独调用，不混用其他工具。变更操作必须来自用户明确请求。参数依次为目标标识、版本（SSH 重启为设备名、容器名）。参数数量：'+json.dumps({k:ops.OP[k] for k in names},ensure_ascii=False)
        if ops.grants.PORTABLE:desc='Linux 当前运行环境。仅支持列出的本地操作和已配置 SSH 设备。容器内信息不代表宿主机。参数数量 '+json.dumps({k:ops.OP[k] for k in names},ensure_ascii=False)
        body.setdefault('tools',[]).append(dict(name='fnos',description=desc,input_schema={'type':'object','properties':{'operation':{'type':'string','enum':names},'args':{'type':'array','items':{'type':'string'},'maxItems':2}},'required':['operation'],'additionalProperties':False}))
def local(j,blocks,body,guard):
    results=[]
    for block in blocks:
        if block['type']!='tool_use':continue
        result=dict(type='tool_result',tool_use_id=block['id'])
        try:
            if block['name']=='service':
                if not guard() or not j.get('_service') or sum(b['type']=='tool_use' for b in blocks)!=1:raise ValueError('请单独调用已启用的工具')
                args=block['input']
                output=j['_service'](args)
                title='应用 · '+' / '.join(str(args.get(k,''))[:90] for k in ['action','name','tool'] if args.get(k))
                result['content']=services.clean(json.dumps(output,ensure_ascii=False) if not isinstance(output,str) else output)[:16000] or '无返回内容'
                event(j,title,'已返回工具结果' if args.get('action')=='call' else result['content'][:900])
                results.append(result)
                continue
            if block['name']!='fnos':raise ValueError('并列工具未执行，请在下一轮单独调用')
            args=block['input'];op=args['operation'];items=args.get('args',[])
            if op not in ops.OP or not isinstance(items,list) or len(items)!=ops.OP[op] or not all(isinstance(x,str) and x.split()==[x] for x in items):raise ValueError('飞牛操作参数不正确')
            if not guard() or not j.get('_action') or not j['tools']['other']:raise ValueError('不允许该操作')
            text=' '.join([op]+items)
            ops.validate(text)
            output=j['_action'](text)
            event(j,'飞牛 · '+text,output)
            result['content']=redact(output)[:12000] or '完成'
        except Exception as e:
            if block['name']=='service':
                result.update(is_error=True,content=str(e)[:220] if isinstance(e,services.Problem) else '服务调用未完成，请检查参数、权限或分开调用')
                event(j,'应用 · 未完成',result['content'])
            else:result.update(is_error=True,content=str(e)[:200] if isinstance(e,ValueError) else '飞牛调用未完成')
        results.append(result)
    body['messages'].extend([dict(role='assistant',content=blocks),dict(role='user',content=results)])
