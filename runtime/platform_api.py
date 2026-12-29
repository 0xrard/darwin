"""Loopback-only JSON and SSE API. Token required for every request."""
import hmac, json, secrets, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from platform_runtime import Store, ROOT, read
from platform_sdk import Experiment, WORKLOADS

PROJECT_ROOT=ROOT.parent
EVIDENCE={'evidence-'+p.parent.name+'/'+p.name:p for p in PROJECT_ROOT.glob('evidence/v*/*.json')}

def handler(store,token,network):
    class H(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def reply(self,code,data):
            raw=json.dumps(data,allow_nan=False).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
        def authorized(self):
            return hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+token).encode())
        def route(self):
            path=urlsplit(self.path).path; parts=path.strip('/').split('/')
            if self.command=='GET' and path in ('/','/index.html'):
                raw=(PROJECT_ROOT/'web'/'index.html').read_bytes()
                self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(raw))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Frame-Options','DENY'); self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"); self.end_headers(); self.wfile.write(raw); return
            if not self.authorized(): return self.reply(401,{'error':'authorization required'})
            try:
                if self.command=='GET':
                    if path=='/api/health': return self.reply(200,{'version':'0.8','platform':'0.7','provider':'Virtax','api':'ready','virtax_connectivity':'not checked'})
                    if path=='/api/workloads': return self.reply(200,WORKLOADS)
                    if path=='/api/jobs': return self.reply(200,store.list())
                    if path=='/api/evidence': return self.reply(200,list(sorted(EVIDENCE)))
                    if path.startswith('/api/evidence/'):
                        key=path[len('/api/evidence/'):]; return self.reply(200,read(EVIDENCE[key]))
                    if len(parts) in (3,4) and parts[:2]==['api','jobs']:
                        j=parts[2]
                        if len(parts)==3: return self.reply(200,store.status(j))
                        if parts[3]=='resources': return self.reply(200,store.resources(j))
                        if parts[3]=='report':
                            r=store.report(j); return self.reply(200 if r else 404,r or {'error':'report not ready'})
                        if parts[3]=='events': return self.stream(j)
                if self.command=='POST':
                    if path=='/api/jobs':
                        n=int(self.headers.get('Content-Length','0'))
                        if not 0<n<=16384: raise ValueError('invalid body size')
                        if self.headers.get('Content-Type','').split(';')[0]!='application/json': raise ValueError('JSON required')
                        data=json.loads(self.rfile.read(n));
                        if not isinstance(data,dict) or data.pop('confirm',None) is not True: raise ValueError('explicit confirm:true required')
                        if 'network' in data and data['network']!=network: raise ValueError('network not allowed')
                        data['network']=network; return self.reply(202,{'id':store.start(Experiment(**data))})
                    if len(parts)==4 and parts[:2]==['api','jobs'] and parts[3]=='cancel': return self.reply(202,store.cancel(parts[2]))
                return self.reply(404,{'error':'unknown route'})
            except KeyError: return self.reply(404,{'error':'not found'})
            except (ValueError,TypeError,OverflowError) as e: return self.reply(400,{'error':str(e)})
            except RuntimeError as e: return self.reply(409,{'error':str(e)})
            except (BrokenPipeError,ConnectionResetError): return
        def stream(self,j):
            store.status(j); self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.send_header('Cache-Control','no-store'); self.send_header('X-Accel-Buffering','no'); self.end_headers()
            last=None; seq=0
            try:
                while True:
                    snapshot={'job':store.status(j),'resources':store.resources(j),'report':store.report(j)}
                    raw=json.dumps(snapshot,separators=(',',':'),allow_nan=False)
                    if raw!=last:
                        seq+=1; self.wfile.write(f'id: {seq}\nevent: snapshot\ndata: {raw}\n\n'.encode()); last=raw
                    else: self.wfile.write(b': heartbeat\n\n')
                    self.wfile.flush()
                    if snapshot['job']['status'] not in ('queued','running'): break
                    time.sleep(1)
            except (BrokenPipeError,ConnectionResetError): pass
        do_GET=route; do_POST=route
    return H

def serve(store,network,port,token=None):
    token=token or secrets.token_urlsafe(32)
    server=ThreadingHTTPServer(('127.0.0.1',port),handler(store,token,network)); print('DARWIN API: http://127.0.0.1:'+str(server.server_port),flush=True); print('Bearer token (keep private): '+token,flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
