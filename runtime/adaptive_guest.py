"""Two isolated search processes and a coordinator, using persistent IPC pipes.
No checkpoint/restore endpoints; all mutable state is in process memory.
"""
import hashlib
import json
import math
import multiprocessing as mp
import os
import random
import secrets
import sys
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def worker(conn, seed, index, n):
    token = secrets.token_hex(16)
    rng = random.Random(seed + index * 7919)
    city_rng = random.Random(seed)
    points = [(city_rng.random()*100, city_rng.random()*100) for _ in range(n)]
    def cost(route):
        return sum(math.dist(points[a], points[b]) for a,b in zip(route, route[1:]+route[:1]))
    route = list(range(n)); rng.shuffle(route)
    score = best = cost(route); best_route = route[:]
    # Real pending work: swap proposals and acceptance draws, consumed during search.
    def proposal():
        a,b=sorted(rng.sample(range(n),2)); return (a,b,rng.random())
    pending = deque(proposal() for _ in range(32))
    steps = 0
    def summary():
        return dict(token=token, pid=os.getpid(), steps=steps, best_cost=best,
                    pending_count=len(pending), pending_digest=digest(list(pending)),
                    digest=digest([route,score,best_route,best,steps,list(pending),rng.getstate()]))
    try:
        while True:
            msg = conn.recv()
            if msg[0] == 'stop': break
            if msg[0] == 'advance':
                _, count, temperature, operator, stream_seed = msg
                if stream_seed is not None:
                    # Existing queued proposals survive; only future draws diverge.
                    rng.seed(stream_seed * 2 + index)
                for _ in range(count):
                    a,b,u=pending.popleft(); pending.append(proposal())
                    if operator == 'reverse':
                        candidate=route[:a]+route[a:b+1][::-1]+route[b+1:]
                    elif operator == 'swap':
                        candidate=route[:]; candidate[a],candidate[b]=candidate[b],candidate[a]
                    else:
                        candidate=route[:]; candidate.insert(b,candidate.pop(a))
                    c=cost(candidate)
                    if c<=score or u<math.exp(-(c-score)/temperature): route,score=candidate,c
                    if score<best: best,best_route=score,route[:]
                    steps+=1
            elif msg[0] != 'state': raise ValueError('unknown IPC command')
            conn.send(summary())
    except EOFError: pass
    finally: conn.close()


class Coordinator:
    def __init__(self, seed, n=45):
        ctx=mp.get_context('fork'); self.token=secrets.token_hex(16); self.rounds=0
        self.links=[]; self.processes=[]; self.ledger=[]
        for index in range(2):
            a,b=ctx.Pipe(); p=ctx.Process(target=worker,args=(b,seed,index,n),daemon=True)
            p.start(); b.close(); self.links.append(a); self.processes.append(p)
    def request(self, msg):
        for c in self.links: c.send(msg)
        rows=[]
        for c in self.links:
            if not c.poll(30): raise TimeoutError('worker IPC timeout')
            rows.append(c.recv())
        return rows
    def summary(self, rows):
        return dict(token=self.token, pid=os.getpid(), rounds=self.rounds, workers=rows,
                    best_cost=min(w['best_cost'] for w in rows),
                    evaluations=sum(w['steps'] for w in rows),
                    ledger_digest=digest(self.ledger),
                    pending_count=sum(w['pending_count'] for w in rows))
    def state(self): return self.summary(self.request(('state',)))
    def advance(self, steps, temp, operator="reverse", stream_seed=None):
        if type(steps) is not int or not 1<=steps<=10000 or not isinstance(temp,(int,float)) or not math.isfinite(temp) or not .01<=temp<=100: raise ValueError('invalid work parameters')
        if operator not in ('reverse','swap','relocate'): raise ValueError('invalid operator')
        if stream_seed is not None and (type(stream_seed) is not int or not 0 <= stream_seed < 2**63): raise ValueError('invalid stream seed')
        rows=self.request(('advance',steps,temp,operator,stream_seed)); self.rounds+=1
        entry=[steps,temp,operator,[w['digest'] for w in rows]]
        if stream_seed is not None: entry.append(stream_seed)
        self.ledger.append(entry)
        return self.summary(rows)
    def close(self):
        for c in self.links:
            try: c.send(('stop',)); c.close()
            except OSError: pass
        for p in self.processes:
            p.join(1)
            if p.is_alive(): p.terminate(); p.join(1)


def serve(seed, n, host='0.0.0.0', port=8080):
    lab=Coordinator(seed,n)
    class Handler(BaseHTTPRequestHandler):
        def reply(self,obj):
            body=json.dumps(obj,allow_nan=False).encode(); self.send_response(200)
            self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path=='/health': self.reply({'ready':True})
            elif self.path=='/state': self.reply(lab.state())
            else: self.send_error(404)
        def do_POST(self):
            if self.path!='/advance': self.send_error(404); return
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=4096: raise ValueError('invalid body size')
                data=json.loads(self.rfile.read(n)); self.reply(lab.advance(data['steps'],data['temperature'],data.get('operator','reverse'),data.get('stream_seed')))
            except (KeyError,ValueError,TypeError): self.send_error(400)
    try:
        with HTTPServer((host,port),Handler) as server: server.serve_forever()
    finally: lab.close()

if __name__=='__main__': serve(int(sys.argv[1]),int(sys.argv[2]),*(sys.argv[3:4]),**({'port':int(sys.argv[4])} if len(sys.argv)>4 else {}))
