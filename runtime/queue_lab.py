"""Local counterfactual workload: deterministic queue recovery after capacity loss.
Linux process fork, replay and trusted in-memory application checkpoint; NOT Virtax.
"""
import argparse
import hashlib
import json
import multiprocessing as mp
import pickle
import random
import statistics
import time
from pathlib import Path

POLICIES = ('fifo', 'deadline', 'shortest')
METHODS = ('replay', 'checkpoint', 'process-fork')


class QueueState:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.tick = self.arrived = self.completed = self.late = self.latency = 0
        self.waiting = []  # (job id, arrival tick, deadline, service ticks)
        self.active = [None] * 12  # (job, remaining service)
        self.ledger = 'genesis'

    def step(self, policy='fifo', capacity=12):
        # The arrival RNG is independent of policy and all jobs are drawn once.
        t = self.tick
        for _ in range(self.rng.randrange(7)):
            duration = self.rng.randint(1, 5)
            job = (self.arrived, t, t + self.rng.randint(8, 45), duration)
            self.arrived += 1
            self.waiting.append(job)
        finished = []
        for i in range(capacity):
            if self.active[i] is None and self.waiting:
                if policy == 'fifo': j = 0
                elif policy == 'deadline': j = min(range(len(self.waiting)), key=lambda k: (self.waiting[k][2], self.waiting[k][0]))
                elif policy == 'shortest': j = min(range(len(self.waiting)), key=lambda k: (self.waiting[k][3], self.waiting[k][0]))
                else: raise ValueError('unknown dispatch policy')
                job = self.waiting.pop(j)
                self.active[i] = (job, job[3])
            if self.active[i] is not None:
                job, left = self.active[i]
                left -= 1
                if left == 0:
                    self.active[i] = None
                    self.completed += 1
                    self.late += (t + 1 > job[2])
                    self.latency += t + 1 - job[1]
                    finished.append(job[0])
                else: self.active[i] = (job, left)
        self.tick += 1
        self.ledger = hashlib.sha256(f'{self.ledger}:{t}:{self.arrived}:{finished}'.encode()).hexdigest()

    def signature(self):
        fields = [self.tick, self.arrived, self.completed, self.late, self.latency,
                  self.waiting, self.active, self.ledger, self.rng.getstate()]
        return hashlib.sha256(json.dumps(fields, separators=(',', ':')).encode()).hexdigest()

    def metrics(self):
        pending = self.waiting + [x[0] for x in self.active if x is not None]
        assert self.arrived == self.completed + len(pending)
        return dict(arrived=self.arrived, completed=self.completed, pending=len(pending),
                    late_completed=self.late, overdue_pending=sum(j[2] < self.tick for j in pending),
                    total_latency=self.latency)


def warm(seed, ticks):
    s = QueueState(seed)
    for _ in range(ticks): s.step()
    return s


def scenario(state, policy, horizon):
    before = state.metrics()
    for t in range(horizon): state.step(policy, 4 if t < horizon // 3 else 12)
    after = state.metrics()
    return dict(arrivals=after['arrived']-before['arrived'], completed=after['completed']-before['completed'],
                late_completed=after['late_completed']-before['late_completed'], pending=after['pending'],
                overdue_pending=after['overdue_pending'],
                mean_completion_latency=(after['total_latency']-before['total_latency'])/max(1,after['completed']-before['completed']),
                final_digest=state.signature())


def child(conn, method, base, payload, seed, ticks, policy, horizon):
    try:
        start = time.perf_counter()
        if method == 'replay': state = warm(seed, ticks)
        elif method == 'checkpoint': state = pickle.loads(payload)  # only bytes created by this program
        else: state = base
        ready = time.perf_counter()
        sig = state.signature()
        work = time.perf_counter()
        result = scenario(state, policy, horizon)
        conn.send(dict(initial_digest=sig, restore_or_replay_seconds=ready-start,
                       scenario_seconds=time.perf_counter()-work, **result))
    except Exception as exc: conn.send({'error': repr(exc)})
    finally: conn.close()


def launch(ctx, method, base, payload, seed, ticks, policy, horizon):
    rx, tx = ctx.Pipe(duplex=False)
    p = ctx.Process(target=child, args=(tx,method,base,payload,seed,ticks,policy,horizon))
    start = time.perf_counter()
    try:
        p.start(); tx.close()
        if not rx.poll(30): raise TimeoutError('child result timeout')
        result = rx.recv()
        p.join(5)
        if p.exitcode != 0 or 'error' in result: raise RuntimeError(str(result))
        result['child_wall_seconds'] = time.perf_counter()-start
        return result
    finally:
        rx.close(); tx.close()
        if p.pid is not None:
            if p.is_alive(): p.terminate(); p.join(5)
            if p.is_alive(): p.kill(); p.join()
            p.close()


def compare(seed, ticks, horizon):
    ctx = mp.get_context('fork')
    order = list(METHODS); random.Random(seed+ticks).shuffle(order)
    rows = {}
    for method in order:
        start = time.perf_counter(); base = None; payload = None
        warm_seconds = checkpoint_seconds = 0.
        if method != 'replay':
            t = time.perf_counter(); base = warm(seed,ticks); warm_seconds = time.perf_counter()-t
            sig = base.signature(); initial_metrics = base.metrics()
            if method == 'checkpoint':
                t=time.perf_counter(); payload=pickle.dumps(base,protocol=5); checkpoint_seconds=time.perf_counter()-t
        else: sig = None
        results = {}
        for policy in POLICIES:
            row = launch(ctx,method,base if method=='process-fork' else None,payload,seed,ticks,policy,horizon)
            if sig is None: sig=row['initial_digest']
            if row['initial_digest'] != sig: raise RuntimeError('initial state mismatch')
            if base is not None and base.signature()!=sig: raise RuntimeError('parent changed')
            results[policy]=row
        rows[method]=dict(initial_digest=sig, warmup_ticks_executed=ticks*(3 if method=='replay' else 1),
                          parent_warmup_seconds=warm_seconds, checkpoint_seconds=checkpoint_seconds,
                          checkpoint_bytes=len(payload) if payload is not None else None,
                          total_wall_seconds=time.perf_counter()-start, scenarios=results,
                          parent_unchanged=True if base is not None else None)
    def comparable(row): return {k:v for k,v in row.items() if not k.endswith('_seconds')}
    for method in METHODS:
        assert rows[method]['initial_digest']==rows['replay']['initial_digest']
        for policy in POLICIES:
            assert comparable(rows[method]['scenarios'][policy])==comparable(rows['replay']['scenarios'][policy])
    return dict(seed=seed,warmup_ticks=ticks,horizon=horizon,method_order=order,
                equivalent=True,initial_metrics=initial_metrics,methods=rows)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seeds',nargs='+',type=int,default=[301,302,303]); p.add_argument('--warmups',nargs='+',type=int,default=[2000,10000]); p.add_argument('--horizon',type=int,default=600); p.add_argument('--output',type=Path,required=True); a=p.parse_args()
    if min(a.warmups)<1 or a.horizon<3: p.error('invalid horizon or warmup')
    runs=[compare(s,w,a.horizon) for w in a.warmups for s in a.seeds]
    summary={str(w):{m:dict(median_wall_seconds=statistics.median(r['methods'][m]['total_wall_seconds'] for r in runs if r['warmup_ticks']==w),warmup_ticks_executed=w*(3 if m=='replay' else 1)) for m in METHODS} for w in a.warmups}
    report=dict(provider='local Linux process fork; discrete-time queue simulation; not Virtax',policies=POLICIES,methods=METHODS,settings=dict(seeds=a.seeds,warmups=a.warmups,horizon=a.horizon),runs=runs,summary=summary)
    a.output.write_text(json.dumps(report,indent=2)); print(json.dumps(summary,indent=2))

if __name__=='__main__': main()
