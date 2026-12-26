"""Private, per-workspace library snapshots, separate from fnOS backups."""
from pathlib import Path
import json,secrets,time,re,hashlib

def manage(state,save,d,busy):
    root=state['root']
    folder=Path('snapshots')/hashlib.sha256(root.encode()).hexdigest()
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    def capture(reason):
        if len(list(folder.glob('*.json')))>=50:raise ValueError('快照已满，请先删除旧快照')
        path=folder/(secrets.token_hex(12)+'.json')
        temp=path.with_suffix('.tmp')
        rows={k:v for k,v in state.get('desk',{}).items() if v['root']==root}
        with temp.open('x') as f:json.dump(dict(at=int(time.time()),reason=reason,items=rows,model=state['model'],root=root),f,ensure_ascii=False)
        temp.replace(path)
    def read(path):
        data=json.loads(path.read_text())
        if data['root']!=root:raise ValueError('工作目录不匹配')
        return data
    op=d.get('op')
    if op=='create':capture('手动备份')
    elif op in ('restore','delete'):
        key=d.get('id','')
        if not re.fullmatch('[0-9a-f]{24}',key) or d.get('confirm')!=key:raise ValueError('请确认快照')
        path=folder/(key+'.json')
        if op=='delete':path.unlink()
        else:
            if busy:raise ValueError('请先等待任务完成')
            data=read(path)
            items={k:v for k,v in state.get('desk',{}).items() if v['root']!=root}
            for k,v in data['items'].items():
                if k in items or v.get('root')!=root:raise ValueError('快照与当前工作区冲突')
                if v['kind']=='timer':v.update(enabled=False,due=None,status='恢复后已暂停')
                items[k]=v
            if len(items)>150:raise ValueError('恢复后将超过 150 条上限')
            capture('恢复前自动备份')
            save(desk=items,model=data['model'])
    rows=[]
    for path in folder.glob('*.json'):
        data=read(path)
        rows.append(dict(at=data['at'],id=path.stem,model=data['model'],reason=data['reason'],counts=[sum(i['kind']==k for i in data['items'].values()) for k in ('memory','skill','timer')]))
    return dict(rows=sorted(rows,key=lambda r:-r['at']))
