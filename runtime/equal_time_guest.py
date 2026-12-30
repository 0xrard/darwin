"""Private single-process TSP guest. Full route witness; app restore opt-in."""
import hashlib
import json
import math
import secrets
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from workload import advance, cities, initialize, length


def digest(state):
    return hashlib.sha256(json.dumps(state, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def check_state(state, problem, size):
    if set(state) != {'problem_seed','n','route','cost','best','best_cost','steps'} or state['problem_seed'] != problem or state['n'] != size or type(state['steps']) is not int or state['steps'] < 0:
        raise ValueError('invalid state metadata')
    points = cities(problem, size)
    for route, cost in [('route','cost'),('best','best_cost')]:
        r = state[route]
        if not isinstance(r,list) or any(type(x) is not int for x in r) or sorted(r) != list(range(size)) or not math.isclose(length(r,points),state[cost],rel_tol=1e-12):
            raise ValueError('invalid tour or objective')
    if state['best_cost'] > state['cost'] + 1e-9: raise ValueError('invalid best objective')


def serve_equal(problem, size, seed, mode, bind='0.0.0.0', port=8080):
    state = initialize(problem,size,seed); token=secrets.token_hex(16)
    def summary(): return dict(token=token,steps=state['steps'],best_cost=state['best_cost'],best=state['best'],digest=digest(state))
    class Handler(BaseHTTPRequestHandler):
        def reply(self, value):
            body=json.dumps(value,allow_nan=False).encode(); self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path=='/state': self.reply(summary())
            elif self.path=='/checkpoint' and mode=='app-checkpoint': self.reply(state)
            else: self.send_error(404)
        def do_POST(self):
            nonlocal state
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=65536: raise ValueError('invalid body')
                d=json.loads(self.rfile.read(n))
                if self.path=='/advance':
                    steps=d['steps']; g=d['genome']; stream=d['seed']
                    if type(steps) is not int or not 1<=steps<=3000 or type(stream) is not int or not 0<=stream<10**15 or not .05<=g['temperature']<=30 or not .97<=g['cooling']<=1 or g['operator'] not in ('reverse','swap','relocate'): raise ValueError('invalid advance')
                    state=advance(state,g,steps,stream)
                elif self.path=='/restore' and mode=='app-checkpoint':
                    check_state(d,problem,size); state=d
                else: self.send_error(404); return
                self.reply(summary())
            except (ValueError,KeyError,TypeError,OverflowError): self.send_error(400)
        def log_message(self,*args): pass
    with HTTPServer((bind,port),Handler) as server: server.serve_forever()

if __name__=='__main__': serve_equal(int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]),sys.argv[4])
