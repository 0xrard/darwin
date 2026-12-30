"""Local multi-process search-index experiment. No VM or cloud operations.
Compare replay, portable checkpoint, shared immutable index checkpoint, and
coordinated per-worker Linux fork at a quiescent IPC boundary.
"""
import argparse
from collections import OrderedDict
import hashlib
import json
import multiprocessing as mp
import os
import pickle
import random
import resource
import statistics
import time
from pathlib import Path

METHODS = ('replay', 'portable-checkpoint', 'shared-checkpoint', 'worker-fork')
POLICIES = ('fifo', 'lru', 'no-cache')


def digest(value):
    return hashlib.sha256(json.dumps(value, separators=(',', ':')).encode()).hexdigest()


class State:
    def __init__(self, seed, docs, warm):
        rng = random.Random(seed)
        postings = [set() for _ in range(512)]
        for doc in range(docs):
            for term in rng.sample(range(512), 12): postings[term].add(doc)
        self.index = tuple(frozenset(p) for p in postings)
        self.index_digest = digest(tuple(tuple(sorted(p)) for p in self.index))
        self.rng = random.Random(seed+1000003)
        self.pending = [self.query() for _ in range(32)]
        self.cache = OrderedDict()
        self.hits = self.misses = 0
        self.ledger = 'genesis'
        for _ in range(warm): self.step('lru')

    def query(self):
        return tuple(sorted((self.rng.randrange(32), self.rng.randrange(32))))

    def step(self, policy):
        q = self.pending.pop(0); self.pending.append(self.query())
        if policy != 'no-cache' and q in self.cache:
            self.hits += 1; result = self.cache[q]
            if policy == 'lru': self.cache.move_to_end(q)
        else:
            self.misses += 1; result = tuple(sorted(self.index[q[0]] & self.index[q[1]]))
            if policy != 'no-cache':
                self.cache[q] = result
                if len(self.cache)>64: self.cache.popitem(last=False)
        self.ledger = digest((self.ledger,q,result))

    def checkpoint(self):
        return pickle.dumps((self.rng.getstate(),self.pending,self.cache,self.hits,self.misses,self.ledger),protocol=5)

    def reset(self,payload):
        r,self.pending,self.cache,self.hits,self.misses,self.ledger = pickle.loads(payload)
        self.rng.setstate(r)

    def signature(self):
        return digest((self.index_digest,self.rng.getstate(),self.pending,
                       list(self.cache.items()),self.hits,self.misses,self.ledger))


def evaluate(s,policy,steps):
    initial=s.signature(); before=s.hits,s.misses
    for _ in range(steps): s.step(policy)
    return dict(initial=initial,final=s.signature(),ledger=s.ledger,hits=s.hits-before[0],misses=s.misses-before[1])


def child(conn,s,policy,steps):
    try: conn.send(dict(result=evaluate(s,policy,steps),pid=os.getpid(),child_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    finally: conn.close()


def dispose(p):
    if p.pid is not None:
        if p.is_alive(): p.terminate(); p.join(2)
        if p.is_alive(): p.kill(); p.join()
        p.close()


def receive(conn,timeout=45):
    if not conn.poll(timeout): raise TimeoutError('worker timed out')
    return conn.recv()


def branch(s,policy,steps):
    ctx=mp.get_context('fork'); rx,tx=ctx.Pipe(False)
    p=ctx.Process(target=child,args=(tx,s,policy,steps))
    try:
        p.start(); tx.close(); row=receive(rx,30); p.join(5)
        if p.exitcode!=0: raise RuntimeError('branch failed')
        return row
    finally: rx.close(); tx.close(); dispose(p)


def worker(conn,seed,docs,warm,method):
    try:
        base=payload=None
        if method!='replay':
            base=State(seed,docs,warm)
            if method=='portable-checkpoint': payload=pickle.dumps(base,protocol=5)
            if method=='shared-checkpoint': payload=base.checkpoint()
        initial=base.signature() if base is not None else None
        conn.send(dict(pid=os.getpid(),initial=initial,checkpoint_bytes=len(payload) if payload else 0))
        while True:
            cmd=conn.recv()
            if cmd is None: break
            policy,steps=cmd
            if method=='replay': row=dict(result=evaluate(State(seed,docs,warm),policy,steps),pid=os.getpid())
            elif method=='portable-checkpoint': row=dict(result=evaluate(pickle.loads(payload),policy,steps),pid=os.getpid())
            elif method=='shared-checkpoint':
                base.reset(payload); row=dict(result=evaluate(base,policy,steps),pid=os.getpid()); base.reset(payload)
            else: row=branch(base,policy,steps)
            row['parent_unchanged']=base.signature()==initial if base is not None else None
            row['worker_peak_rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if base is not None and (not row['parent_unchanged'] or row['result']['initial']!=initial): raise RuntimeError('initial or parent state mismatch')
            conn.send(row)
    finally: conn.close()


def cpu_seconds():
    usages=[resource.getrusage(x) for x in (resource.RUSAGE_SELF,resource.RUSAGE_CHILDREN)]
    return sum(r.ru_utime+r.ru_stime for r in usages)


def arm(seed,docs,warm,steps,method):
    ctx=mp.get_context('spawn'); peers=[]; start=time.perf_counter(); cpu=cpu_seconds()
    try:
        for shard in range(2):
            rx,tx=ctx.Pipe(); p=ctx.Process(target=worker,args=(tx,seed*100+shard,docs,warm,method))
            try: p.start()
            except BaseException: rx.close(); tx.close(); raise
            tx.close(); peers.append((p,rx))
        ready=[receive(c) for p,c in peers]; prepare=time.perf_counter()-start; rows={}
        for policy in POLICIES:
            t=time.perf_counter()
            for p,c in peers: c.send((policy,steps))
            rows[policy]=dict(shards=[receive(c) for p,c in peers],seconds=time.perf_counter()-t)
        cleanup=time.perf_counter()
        for p,c in peers: c.send(None)
        for p,c in peers:
            p.join(5)
            if p.exitcode!=0: raise RuntimeError('worker shutdown failed')
    finally:
        for p,c in peers: c.close(); dispose(p)
    return dict(ready=ready,scenarios=rows,prepare_seconds=prepare,cleanup_seconds=time.perf_counter()-cleanup,
                wall_seconds=time.perf_counter()-start,cpu_seconds=cpu_seconds()-cpu,
                checkpoint_bytes=sum(r['checkpoint_bytes'] for r in ready),index_builds=6 if method=='replay' else 2,
                worker_process_limit=4 if method=='worker-fork' else 2)


def compare(seed,docs,warm,steps,repeat):
    order=list(METHODS); random.Random(seed*10000+docs+repeat).shuffle(order)
    rows={m:arm(seed,docs,warm,steps,m) for m in order}
    for policy in POLICIES:
        baseline=[r['result'] for r in rows['replay']['scenarios'][policy]['shards']]
        for method in METHODS:
            actual=rows[method]['scenarios'][policy]['shards']
            if [r['result'] for r in actual]!=baseline: raise RuntimeError('scenario equivalence failed')
            if method=='worker-fork' and any(r['pid']==p['pid'] for r,p in zip(actual,rows[method]['ready'])): raise RuntimeError('expected independent child')
    ledgers={tuple(r['result']['ledger'] for r in rows['replay']['scenarios'][p]['shards']) for p in POLICIES}
    if len(ledgers)!=1: raise RuntimeError('policies changed query results')
    return dict(seed=seed,docs_per_shard=docs,repeat=repeat,order=order,equivalent=True,methods=rows)


def summarize(rows):
    out={}
    for d in sorted({r['docs_per_shard'] for r in rows}):
        group=[r for r in rows if r['docs_per_shard']==d]; out[str(d)]={}
        for m in METHODS:
            out[str(d)][m]=dict(n=len(group),**{'median_'+k:statistics.median(r['methods'][m][k] for r in group) for k in ('wall_seconds','cpu_seconds','checkpoint_bytes')})
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seeds',type=int,nargs='+',default=[1901,1902,1903]); p.add_argument('--docs',type=int,nargs='+',default=[4000,20000])
    p.add_argument('--warm',type=int,default=256); p.add_argument('--steps',type=int,default=400); p.add_argument('--repeats',type=int,default=2)
    p.add_argument('--output',type=Path,required=True); p.add_argument('--resume',action='store_true'); a=p.parse_args()
    if min(a.docs)<1 or min(a.warm,a.steps,a.repeats)<1 or len(set(a.seeds))!=len(a.seeds) or len(set(a.docs))!=len(a.docs): p.error('positive unique configurations required')
    tasks=[(s,d,r) for s in a.seeds for d in a.docs for r in range(a.repeats)]; random.Random(1900).shuffle(tasks); rows=[]
    report=dict(status='partial',provider='local Linux cooperating workers; not VM capture',settings=dict(seeds=a.seeds,docs=a.docs,warm=a.warm,steps=a.steps,repeats=a.repeats,shards=2,methods=METHODS,policies=POLICIES),runs=rows)
    if a.resume:
        old=json.loads(a.output.read_text())
        if old.get('settings')!=json.loads(json.dumps(report['settings'])) or old.get('protocol')!='immutable-index-digest-v2': p.error('resume settings/protocol mismatch')
        rows.extend(old['runs'])
    report['protocol']='immutable-index-digest-v2'
    done={(r['seed'],r['docs_per_shard'],r['repeat']) for r in rows}
    def save():
        report['summary']=summarize(rows); tmp=a.output.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2,allow_nan=False)); tmp.replace(a.output)
    for s,d,r in tasks:
        if (s,d,r) in done: continue
        rows.append(compare(s,d,a.warm,a.steps,r)); save(); print(s,d,r,flush=True)
    report['status']='completed'; save(); print(json.dumps(report['summary'],indent=2))


if __name__=='__main__': main()
