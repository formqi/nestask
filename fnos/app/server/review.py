"""Per-turn tool review for the SDK Messages endpoint, local to each runtime."""
import risk,relaytools,enhancements
import json,secrets,time,threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import Request,build_opener,HTTPRedirectHandler,ProxyHandler
from urllib.error import HTTPError

UPSTREAM='https://api.deepseek.com/anthropic/v1/messages'
SAFE={'read','read_image','glob','grep','get_goal','schedule_list','schedule_view','list_agents','job_list','job_output','wait_agent'}
GROUPS={'files':{'read','read_image','glob','grep'},'modify':{'write','edit','apply_patch'},'shell':{'bash','job_list','job_output','job_kill','powershell','pwsh'},'web':{'web_fetch','web_search'},'other':set()}
def allowed(job,name):
    group=next((k for k,v in GROUPS.items() if name in v),'other')
    if not job['tools'][group]:return False
    if (job['limit']=='read-only' or job['review']=='readonly') and name not in SAFE:return False
    return True
MODES=('readonly','ask','smart','auto')
class Fixed(HTTPRedirectHandler):
    def redirect_request(self,*a):return None

def decision(job,name,args,guard,service_read=False,device_write=False):
    device_write=bool(device_write and job.get('_ownerControl') and job['tools']['other'] and job['review']!='readonly')
    if not guard() or not (device_write or allowed(job,name) or service_read and job["tools"]["other"]):return False
    if not service_read and not device_write and (job['review']=='readonly' or job['limit']=='read-only'):
        if name not in SAFE or args.get('sandbox_permissions') not in (None,'','use_default'):return False
    if args.get('sandbox_permissions') not in (None,'','use_default') and job['limit']!='danger-full-access':return False
    if job['review'] in ('auto','readonly') or risk.inspect(job,name,args,SAFE):return True
    key,label=risk.scope(job,name,args)
    if key and risk.trusted(key):return True
    card=dict(id=secrets.token_hex(16),tool=name,detail=json.dumps(args,ensure_ascii=False,indent=2),scope=label)
    job['approval']=card
    try:
        until=time.monotonic()+300
        while guard() and time.monotonic()<until:
            a=job.get('decision')
            if a and a[0]==card['id']:
                if a[1] is not True or not guard():return False
                if key and len(a)>2 and a[2] is True:risk.remember(key)
                return True
            time.sleep(.12)
        return False
    finally:job.pop('approval',None)

def calls(raw):
    blocks={}
    complete=False
    for line in raw.decode().splitlines():
        if not line or line.startswith((':','event:')):continue
        if not line.startswith('data:'):raise ValueError('格式错误')
        e=json.loads(line[5:])
        t=e['type']
        if t=='message_stop':complete=True
        if t=='content_block_start':
            b=e['content_block']
            if b['type']=='tool_use':
                if e['index'] in blocks:raise ValueError()
                blocks[e['index']]=[b['name'],b.get('input',{}),'']
            elif b['type'] not in ('text','thinking','redacted_thinking'):raise ValueError()
        if t=='content_block_delta' and e['delta']['type']=='input_json_delta':
            blocks[e['index']][2]+=e['delta']['partial_json']
    if not complete:raise ValueError()
    return [(name,json.loads(part) if part else obj) for name,obj,part in blocks.values()]

@contextmanager
def gateway(job,key,guard):
    ticket=secrets.token_hex(32)
    class Relay(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send(self,status,mime,data):
            self.send_response(status);self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        def do_POST(self):
            if self.path.split('?')[0]!='/v1/messages' or self.headers.get('x-api-key')!=ticket or not guard():
                return self.send_error(403)
            try:
                while job.get('paused') and guard():time.sleep(.2)
                if not guard():return self.send_error(403)
                n=int(self.headers['Content-Length'])
                if not 0<n<64000000:raise ValueError()
                body=json.loads(self.rfile.read(n))
                if not body.get('stream'):raise ValueError()
                if 'tools' in body:body['tools']=[x for x in body['tools'] if allowed(job,x.get('name'))]
                headers={k:v for k,v in self.headers.items() if k.lower() in ('content-type','accept','anthropic-version','anthropic-beta','user-agent')}
                headers['X-Api-Key']=key
                relaytools.setup(job,body)
                for attempt in range(15):
                    if not guard():raise ValueError()
                    req=Request(UPSTREAM,json.dumps(body,ensure_ascii=False).encode(),headers)
                    with build_opener(ProxyHandler({}),Fixed()).open(req,timeout=150) as r:
                        raw,blocks=relaytools.stream(r,job,guard)
                    requested=calls(raw)
                    if not any(name in ('fnos','service') for name,_ in requested):break
                    relaytools.local(job,blocks,body,guard)
                else:raise ValueError('工具调用次数过多')
                for name,params in requested:
                    while job.get('paused') and guard():time.sleep(.2)
                    relaytools.preview(job,name,params)
                    if not decision(job,name,params,guard):
                        job['blocked']='本次工具调用未获允许，已停止。'
                        break
                if job.get('blocked') or not guard():
                    return self.send(403,'application/json',b'{"type":"error","error":{"type":"permission_error","message":"Tool request denied"}}')
                for name,_ in requested:
                    if name not in SAFE:
                        import journal
                        journal.mark(job,'effect',name)
                for name,params in requested:enhancements.capture(job,name,params)
                return self.send(200,'text/event-stream',raw)
            except HTTPError as e:return self.send(e.code,'application/json',e.read(65536))
            except Exception:
                job['blocked']='无法核验模型回复，已停止本轮。'
                self.send_error(400)
    server=ThreadingHTTPServer(('127.0.0.1',0),Relay)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:yield dict(api_key=ticket,base_url='http://127.0.0.1:'+str(server.server_port))
    finally:server.shutdown();server.server_close()
