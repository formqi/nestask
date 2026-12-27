"""SQLite work journal. The web view never lists non-owner IM records."""
import json,sqlite3,time,threading,secrets,datetime
from contextlib import contextmanager
@contextmanager
def conn():
    c=sqlite3.connect('journal.sqlite',timeout=12)
    try:
        with c:yield c
    finally:c.close()
def dump(x):return json.dumps(x,ensure_ascii=False)
def cost(m,u):
    rate={'deepseek-flash':(.006,.3,1.2),'deepseek-v4-flash':(.006,.3,1.2),'deepseek-v4-pro':(.044,1.32,3.96)}.get(m)
    if not rate:return None
    return sum(x*y for x,y in zip(rate,[u.get('cache_read_input_tokens',0),u.get('input_tokens',0)+u.get('cache_creation_input_tokens',0),u.get('output_tokens',0)]))/1e6
def add(c,x):
    if not x['source'].startswith('chat-'):return
    x=dict(x)
    if 'usage' in x:x['usd']=cost(x.get('model'),x['usage'])
    c.execute('insert into log(src,entry) values(?,?)',(x['source'],dump(x)))
def setup(old):
    with conn() as c:
        c.execute('pragma journal_mode=WAL')
        c.executescript('''create table if not exists log(id integer primary key autoincrement,src text,entry text);
        create index if not exists history_source on log(src,id);
        create table if not exists pending(id text primary key,src text,entry text);
        create table if not exists meta(k text primary key,v text);
        create table if not exists outbox(id text primary key,entry text,tries integer default 0);''')
        if c.execute("insert or ignore into meta values('migrated','1')").rowcount:
            for item in reversed(old):add(c,item)
def pending():
    with conn() as c:return [(key,json.loads(raw)) for key,raw in c.execute('select id,entry from pending order by rowid')]
def begin(j):
    if j['remember']:
        rec={k:j.get(k) for k in ('source','q','model','mode','at','review','root','timer','_revision','attachment','_policy','_delivery')}
        rec.update(phase='queued',attempt=0)
        with conn() as c:c.execute('insert into pending values(?,?,?)',(j['id'],j['source'],dump(rec)))
def mark(j,phase,step=''):
    if not j.get('remember'):return
    with conn() as c:
        c.execute('begin immediate')
        row=c.execute('select entry from pending where id=?',(j['id'],)).fetchone()
        if not row:raise ValueError('任务已撤销')
        x=json.loads(row[0])
        if x.get('phase')=='cancelled':raise ValueError('任务已停止')
        x.update(phase=phase,step=step[:100])
        if phase=='running':x['attempt']+=1
        c.execute('update pending set entry=? where id=?',(dump(x),j['id']))
def finish(j,entry):
    with conn() as c:
        if entry:add(c,entry)
        c.execute('delete from pending where id=?',(j['id'],))
def delete(src=None):
    with conn() as c:
        if src:c.execute('delete from log where src=?',(src,))
        else:
            c.execute('delete from log')
            c.execute('delete from pending')
def page(before=0,src=None,limit=40):
    with conn() as c:
        data=c.execute('select id,entry from log where id<? and (? is null or src=?) order by id desc limit ?',(int(before or 2**62),src,src,limit)).fetchall()
        return [dict(json.loads(row),seq=i) for i,row in data]
def summary():
    with conn() as c:
        rows=c.execute("""select l.src,json_extract(l.entry,'$.q'),m.last from log l join
        (select src,min(id) as first,max(id) as last from log group by src) m on m.first=l.id order by m.last desc""")
        return [dict(source=s,title=' '.join(q.split())[:36],last=n) for s,q,n in rows]
def find(text):
    with conn() as c:
        return [s for (s,) in c.execute("select distinct src from log where instr(lower(json_extract(entry,'$.q')||' '||json_extract(entry,'$.result')),lower(?))>0 limit 500",(text,))]
def totals():
    with conn() as c:
        return [dict(model=m,tokens=t,usd=usd,turns=n) for m,t,usd,n in c.execute("""select json_extract(entry,'$.model'),sum(coalesce(json_extract(entry,'$.usage.input_tokens'),0)+coalesce(json_extract(entry,'$.usage.output_tokens'),0)+coalesce(json_extract(entry,'$.usage.cache_read_input_tokens'),0)),sum(json_extract(entry,'$.usd')),count(*) from log where json_extract(entry,'$.usage.input_tokens') is not null group by 1""")]
def enqueue(target,body):
    with conn() as c:c.execute('insert or ignore into outbox values(?,?,0)',(body['client_id'],dump([target,body])))
def flush(send):
    with conn() as c:
        c.execute('delete from outbox where tries>=6')
        pending=c.execute('select * from outbox where tries<6 order by rowid limit 16').fetchall()
    for key,raw,tries in pending:
        try:send(*json.loads(raw))
        except Exception:
            with conn() as c:c.execute('update outbox set tries=tries+1 where id=?',(key,))
        else:
            with conn() as c:c.execute('delete from outbox where id=?',(key,))

def latest():
    with conn() as c:return c.execute('select coalesce(max(id),0) from log').fetchone()[0]

def pause(j):
    with conn() as c:
        c.execute('begin immediate')
        row=c.execute('select entry from pending where id=?',(j['id'],)).fetchone()
        if row:
            x=json.loads(row[0])
            x['paused']=j['paused']
            c.execute('update pending set entry=? where id=?',(dump(x),j['id']))
