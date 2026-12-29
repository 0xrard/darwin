"""Single-process TSP workload. State lives in RAM; checkpoint endpoint only in baseline mode."""
import hashlib, json, secrets, sys, math
from http.server import BaseHTTPRequestHandler, HTTPServer

def serve():
    global state, token
    problem_seed, size, seed = map(int, sys.argv[1:4])
    allow_checkpoint = sys.argv[4] == 'app'
    state = initialize(problem_seed, size, seed)
    token = secrets.token_hex(16)
    # Explicitly keep the application state in process memory, never write it to disk.
    def summary():
        return {'token':token,'steps':state['steps'],'best_cost':state['best_cost'],
                'digest':hashlib.sha256(json.dumps(state,sort_keys=True,separators=(',',':')).encode()).hexdigest()}
    class Handler(BaseHTTPRequestHandler):
        def reply(self, obj, status=200):
            b=json.dumps(obj,allow_nan=False).encode(); self.send_response(status)
            self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b)))
            self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            if self.path=='/state': self.reply(summary())
            elif self.path=='/checkpoint' and allow_checkpoint: self.reply(state)
            else: self.send_error(404)
        def do_POST(self):
            global state
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=1000000: raise ValueError('invalid body size')
                d=json.loads(self.rfile.read(n))
                if self.path=='/advance':
                    steps=d['steps']; g=d['genome']; s=d['seed']
                    if type(steps)!=int or not 1<=steps<=100000: raise ValueError('invalid steps')
                    if not (.05<=g['temperature']<=30 and .97<=g['cooling']<=1): raise ValueError('invalid genome')
                    state=advance(state,g,steps,s)
                elif self.path=='/restore' and allow_checkpoint:
                    if d['problem_seed']!=problem_seed or d['n']!=size: raise ValueError('wrong problem')
                    state=d
                else: self.send_error(404); return
                self.reply(summary())
            except (ValueError,KeyError,TypeError,OverflowError) as e: self.reply({'error':str(e)},400)
        def log_message(self,*args): pass
    HTTPServer(('0.0.0.0',8080),Handler).serve_forever()
