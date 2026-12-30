# Appended to queue_lab's state implementation in the guest payload.
# No state import or restore. Reused-replay reset is explicitly opt-in.
import os, secrets, sys
from http.server import BaseHTTPRequestHandler, HTTPServer


def serve_queue(seed, host='0.0.0.0', port=8080, allow_reset=False):
    state=QueueState(seed); token=secrets.token_hex(16)
    def snapshot(): return dict(token=token,pid=os.getpid(),tick=state.tick,digest=state.signature(),metrics=state.metrics())
    class Handler(BaseHTTPRequestHandler):
        def reply(self,obj):
            body=json.dumps(obj,allow_nan=False).encode(); self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path=='/state': self.reply(snapshot())
            else: self.send_error(404)
        def do_POST(self):
            nonlocal state
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=4096: raise ValueError('invalid body')
                data=json.loads(self.rfile.read(n))
                if self.path=='/reset' and allow_reset:
                    if data!={} or state.tick==0: raise ValueError('invalid reset')
                    state=QueueState(seed)
                    self.reply(snapshot())
                elif self.path=='/warm':
                    ticks=data['ticks']
                    if state.tick!=0 or type(ticks)!=int or not 1<=ticks<=3000: raise ValueError('invalid warmup')
                    for _ in range(ticks): state.step()
                    self.reply(snapshot())
                elif self.path=='/scenario':
                    horizon,policy=data['horizon'],data['policy']
                    if not state.tick or type(horizon)!=int or not 3<=horizon<=3000 or policy not in POLICIES: raise ValueError('invalid scenario')
                    self.reply(dict(result=scenario(state,policy,horizon),state=snapshot()))
                else: self.send_error(404)
            except (ValueError,KeyError,TypeError): self.send_error(400)
    with HTTPServer((host,port),Handler) as server: server.serve_forever()

if __name__=='__main__':
    if sys.argv[2:]==['reuse']: serve_queue(int(sys.argv[1]),allow_reset=True)
    else: serve_queue(int(sys.argv[1]))
