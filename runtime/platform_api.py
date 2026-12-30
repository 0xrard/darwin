"""Loopback-only JSON and SSE API. Token required for every request."""
import hmac, json, secrets, time, threading, socket, re, os, tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from platform_runtime import Store, ROOT, read, StoreDataError
from platform_sdk import Experiment, WORKLOADS, PLATFORM_VERSION

PROJECT_ROOT=ROOT.parent
EVIDENCE={'evidence-'+p.parent.name+'/'+p.name:p for p in PROJECT_ROOT.glob('evidence/v*/*.json')}

def handler(store,token,network):
    streams=threading.BoundedSemaphore(4)
    class H(BaseHTTPRequestHandler):
        def setup(self):
            super().setup(); self.connection.settimeout(15)
        def safe_origin(self):
            # Only local HTTP origins are supported, including an SSH-forwarded port.
            hosts=self.headers.get_all('Host',[])
            if len(hosts)!=1 or not re.fullmatch(r'(?:localhost|127\.0\.0\.1)(?::[0-9]{1,5})?',hosts[0],re.I): return False
            origins=self.headers.get_all('Origin',[])
            return not origins or (len(origins)==1 and origins[0].lower()=='http://'+hosts[0].lower())
        def log_message(self,*args): pass
        def reply(self,code,data):
            raw=json.dumps(data,allow_nan=False).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
        def authorized(self):
            return hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+token).encode())
        def route(self):
            if not self.safe_origin(): return self.reply(403,{'error':'local host and origin required'})
            try: path=urlsplit(self.path).path
            except ValueError: return self.reply(400,{'error':'invalid request path'})
            parts=path.strip('/').split('/')
            if self.command=='GET' and path in ('/','/index.html'):
                raw=(PROJECT_ROOT/'web'/'index.html').read_bytes()
                self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(raw))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Frame-Options','DENY'); self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"); self.end_headers(); self.wfile.write(raw); return
            if not self.authorized(): return self.reply(401,{'error':'authorization required'})
            try:
                if self.command=='GET':
                    if path=='/api/health': return self.reply(200,{'version':PLATFORM_VERSION,'platform':PLATFORM_VERSION,'provider':'Virtax','api':'ready','virtax_connectivity':'not checked'})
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
                        lengths=self.headers.get_all('Content-Length',[])
                        if len(lengths)!=1 or self.headers.get('Transfer-Encoding') is not None: raise ValueError('single Content-Length required; transfer encoding unsupported')
                        n=int(lengths[0])
                        if not 0<n<=16384: raise ValueError('invalid body size')
                        if self.headers.get('Content-Type','').split(';')[0]!='application/json': raise ValueError('JSON required')
                        raw=self.rfile.read(n)
                        if len(raw)!=n: raise ValueError('incomplete request body')
                        data=json.loads(raw)
                        if not isinstance(data,dict) or data.pop('confirm',None) is not True: raise ValueError('explicit confirm:true required')
                        if 'network' in data and data['network']!=network: raise ValueError('network not allowed')
                        data['network']=network
                        if data.get('workload','multi-tsp')!='multi-tsp': raise ValueError('queue-recovery is CLI-only in this candidate')
                        return self.reply(202,{'id':store.start(Experiment(**data))})
                    if len(parts)==4 and parts[:2]==['api','jobs'] and parts[3]=='cancel': return self.reply(202,store.cancel(parts[2]))
                return self.reply(404,{'error':'unknown route'})
            except StoreDataError: return self.reply(500,{'error':'persistent state requires operator review'})
            except KeyError: return self.reply(404,{'error':'not found'})
            except (ValueError,TypeError,OverflowError) as e: return self.reply(400,{'error':str(e)})
            except RuntimeError as e: return self.reply(409,{'error':str(e)})
            except (BrokenPipeError,ConnectionResetError,socket.timeout): return
        def stream(self,j):
            store.status(j)
            if not streams.acquire(blocking=False): return self.reply(503,{'error':'too many active event streams'})
            try: self.stream_open(j)
            finally: streams.release()
        def stream_open(self,j):
            self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.send_header('Cache-Control','no-store'); self.send_header('X-Accel-Buffering','no'); self.end_headers()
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
            except (BrokenPipeError,ConnectionResetError,socket.timeout,StoreDataError): pass
        do_GET=route; do_POST=route
    return H

def serve(store,network,port,token=None):
    generated=token is None
    if generated: token=secrets.token_urlsafe(32)
    if len(token)<32 or any(c.isspace() for c in token) or not token.isascii(): raise ValueError('DARWIN_API_TOKEN must be at least 32 ASCII non-whitespace characters')
    server=ThreadingHTTPServer(('127.0.0.1',port),handler(store,token,network))
    token_path=None
    try:
        if generated:
            fd,token_path=tempfile.mkstemp(prefix='api-token-',suffix='.txt',dir=store.root)
            with os.fdopen(fd,'w') as f: f.write(token+'\n')
        print('DARWIN API: http://127.0.0.1:'+str(server.server_port),flush=True)
        if generated: print('Read bearer token privately from: '+token_path,flush=True)
        else: print('Bearer token supplied via DARWIN_API_TOKEN (not printed)',flush=True)
        server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        server.server_close()
        if token_path is not None:
            try: os.unlink(token_path)
            except FileNotFoundError: pass
