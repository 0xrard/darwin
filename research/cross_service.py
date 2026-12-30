"""Local quiescent cross-service order fulfillment benchmark (stdlib only)."""
import argparse
import collections
import hashlib
import json
import multiprocessing as mp
import pickle
import random
import resource
import sqlite3
import statistics as st
import tempfile
import time
from pathlib import Path

METHODS = ('fresh-replay', 'reused-replay', 'checkpoint')
POLICIES = ('fifo', 'priority', 'shortest')


def rpc(conn, op, arg=None):
    conn.send((op, arg))
    if not conn.poll(30):
        raise TimeoutError(op)
    ok, value = conn.recv()
    if not ok:
        raise RuntimeError(value)
    return value


def serve(conn, handler):
    try:
        while True:
            op, arg = conn.recv()
            if op == 'stop':
                conn.send((True, None))
                return
            try:
                conn.send((True, handler(op, arg)))
            except Exception as exc:
                conn.send((False, repr(exc)))
    finally:
        conn.close()


def cache_service(conn):
    data = collections.OrderedDict(); hits = misses = 0
    def handle(op, arg):
        nonlocal hits, misses
        if op == 'get':
            if arg in data:
                hits += 1; data.move_to_end(arg); return data[arg]
            misses += 1; return None
        if op == 'put':
            k, val = arg; data[k] = val; data.move_to_end(k)
            if len(data) > 32: data.popitem(last=False)
        elif op == 'invalidate': data.pop(arg, None)
        elif op == 'snapshot': return list(data.items()), hits, misses
        elif op == 'restore':
            entries, hits, misses = arg; data.clear(); data.update(entries)
        else: raise ValueError(op)
    serve(conn, handle)


def worker_service(conn, path):
    db = sqlite3.connect(path, timeout=10); count = effort = 0
    def handle(op, arg):
        nonlocal count, effort
        if op == 'snapshot': return count, effort
        if op == 'restore': count, effort = arg; return None
        if op != 'drain': raise ValueError(op)
        policy, limit = arg
        order = {'fifo':'id', 'priority':'priority DESC,id', 'shortest':'effort,id'}[policy]
        with db:
            rows = db.execute(f'SELECT id,effort FROM orders WHERE status=0 ORDER BY {order} LIMIT ?', (limit,)).fetchall()
            for oid, work in rows:
                db.execute('UPDATE orders SET status=1 WHERE id=?', (oid,))
                db.execute('UPDATE outbox SET done=1 WHERE id=?', (oid,))
        count += len(rows); effort += sum(work for _, work in rows)
        return len(rows)
    try: serve(conn, handle)
    finally: db.close()


def orders(seed, n):
    rng = random.Random(seed)
    return [(rng.randrange(64), rng.randrange(1,5), rng.randrange(1,6), rng.randrange(1,21)) for _ in range(n)]


def api_service(conn, path, cache, worker):
    db = sqlite3.connect(path, timeout=10); backup = None; saved = None
    db.executescript('CREATE TABLE inventory(sku INTEGER PRIMARY KEY,stock INTEGER); CREATE TABLE orders(id INTEGER PRIMARY KEY,sku INTEGER,qty INTEGER,priority INTEGER,effort INTEGER,status INTEGER); CREATE TABLE outbox(id INTEGER PRIMARY KEY,done INTEGER); CREATE INDEX pending ON orders(status,id);')
    def place(rows):
        for sku, qty, priority, effort in rows:
            stock = rpc(cache, 'get', sku)
            if stock is None:
                stock = db.execute('SELECT stock FROM inventory WHERE sku=?',(sku,)).fetchone()[0]
                rpc(cache, 'put', (sku,stock))
            with db:
                changed = db.execute('UPDATE inventory SET stock=stock-? WHERE sku=? AND stock>=?', (qty,sku,qty)).rowcount
                if changed != 1: raise RuntimeError('insufficient stock')
                oid = db.execute('INSERT INTO orders(sku,qty,priority,effort,status) VALUES(?,?,?,?,0)',(sku,qty,priority,effort)).lastrowid
                db.execute('INSERT INTO outbox VALUES(?,0)',(oid,))
            rpc(cache,'invalidate',sku); rpc(cache,'put',(sku,stock-qty))
    def state():
        inv = db.execute('SELECT * FROM inventory ORDER BY sku').fetchall()
        ords = db.execute('SELECT * FROM orders ORDER BY id').fetchall()
        out = db.execute('SELECT * FROM outbox ORDER BY id').fetchall()
        cached = rpc(cache,'snapshot'); worked = rpc(worker,'snapshot')
        sold = collections.Counter(); completed = [r for r in ords if r[-1]]
        for _,sku,qty,_,_,_ in ords: sold[sku] += qty
        if len(inv)!=64 or any(stock!=10000-sold[sku] or stock<0 for sku,stock in inv): raise RuntimeError('inventory invariant')
        if out != [(r[0],r[-1]) for r in ords]: raise RuntimeError('outbox invariant')
        if worked != (len(completed),sum(r[4] for r in completed)): raise RuntimeError('worker invariant')
        if len(cached[0])>32 or any(dict(inv)[k]!=v for k,v in cached[0]): raise RuntimeError('cache invariant')
        raw = json.dumps([inv,ords,out,cached,worked],separators=(',',':')).encode()
        return dict(digest=hashlib.sha256(raw).hexdigest(), orders=len(ords), completed=len(completed), pending_high=sum(r[3]>=4 and not r[-1] for r in ords), effort=worked[1], cache_hits=cached[1], cache_misses=cached[2])
    def handle(op, arg):
        nonlocal backup, saved
        if op == 'warm':
            seed,n = arg
            with db:
                db.execute('DELETE FROM outbox'); db.execute('DELETE FROM orders'); db.execute('DELETE FROM inventory')
                db.executemany('INSERT INTO inventory VALUES(?,10000)',[(i,) for i in range(64)])
            rpc(cache,'restore',([],0,0)); rpc(worker,'restore',(0,0))
            place(orders(seed,n)); rpc(worker,'drain',('fifo',n//2)); return state()
        if op == 'capture':
            if backup is not None: backup.close()
            backup = sqlite3.connect(':memory:'); db.backup(backup)
            saved = (rpc(cache,'snapshot'),rpc(worker,'snapshot'))
            return backup.execute('PRAGMA page_count').fetchone()[0]*backup.execute('PRAGMA page_size').fetchone()[0]+len(pickle.dumps(saved))
        if op == 'restore':
            if backup is None: raise RuntimeError('no checkpoint')
            backup.backup(db); rpc(cache,'restore',saved[0]); rpc(worker,'restore',saved[1]); return state()
        if op == 'scenario':
            seed,policy = arg; initial=state(); place(orders(seed,30)); rpc(worker,'drain',(policy,40)); return dict(initial=initial,final=state())
        if op == 'state': return state()
        raise ValueError(op)
    try: serve(conn,handle)
    finally:
        if backup is not None: backup.close()
        db.close(); cache.close(); worker.close()


class Stack:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(); self.procs=[]; self.parents=[]
        ctx=mp.get_context('spawn'); path=str(Path(self.tmp.name)/'orders.sqlite')
        try:
            for target,args in ((cache_service,()),(worker_service,(path,)),(api_service,(path,))):
                rx,tx=ctx.Pipe()
                if target is api_service: args += tuple(self.parents)
                p=ctx.Process(target=target,args=(tx,*args)); p.start(); tx.close()
                self.procs.append(p); self.parents.append(rx)
        except BaseException:
            self.__exit__(None,None,None); raise
        return self
    def call(self,op,arg=None): return rpc(self.parents[2],op,arg)
    def __exit__(self,*args):
        errors=[]
        for p,c in reversed(list(zip(self.procs,self.parents))):
            try:
                if p.is_alive(): rpc(c,'stop')
                p.join(3)
                if p.exitcode!=0: errors.append(str(p.exitcode))
            except Exception as exc: errors.append(repr(exc))
            finally:
                c.close()
                if p.is_alive(): p.terminate(); p.join(3)
                if p.is_alive(): p.kill(); p.join()
                p.close()
        self.tmp.cleanup()
        if errors and args[0] is None: raise RuntimeError('cleanup '+str(errors))


def cpu():
    return sum(r.ru_utime+r.ru_stime for r in (resource.getrusage(resource.RUSAGE_SELF),resource.getrusage(resource.RUSAGE_CHILDREN)))


def arm(seed,n,method):
    start=time.perf_counter(); c0=cpu(); results={}; phases=[]; checkpoint_bytes=0
    def execute(stack,policy,restore=False):
        t=time.perf_counter()
        initial=stack.call('restore' if restore else 'warm',None if restore else (seed,n))
        prepare=time.perf_counter()-t; t=time.perf_counter()
        result=stack.call('scenario',(seed+100000,policy))
        if initial!=result['initial']: raise RuntimeError('initial mismatch')
        results[policy]=result; phases.append(dict(policy=policy,prepare=prepare,scenario=time.perf_counter()-t))
    if method=='fresh-replay':
        for policy in POLICIES:
            with Stack() as stack: execute(stack,policy)
    else:
        with Stack() as stack:
            if method=='checkpoint':
                t=time.perf_counter(); stack.call('warm',(seed,n)); warm=time.perf_counter()-t
                t=time.perf_counter(); checkpoint_bytes=stack.call('capture'); capture=time.perf_counter()-t
            elif method!='reused-replay': raise ValueError(method)
            for policy in POLICIES: execute(stack,policy,method=='checkpoint')
    return dict(method=method,results=results,phases=phases,warm_seconds=warm if method=='checkpoint' else None,capture_seconds=capture if method=='checkpoint' else None,checkpoint_bytes=checkpoint_bytes,wall=time.perf_counter()-start,cpu=cpu()-c0)


def measure(seed,n):
    ref=None; arms={m:[] for m in METHODS}; orders_run=[]
    for rep in range(2):
        order=list(METHODS); random.Random(seed*100+n+rep).shuffle(order); orders_run.append(order)
        for method in order:
            row=arm(seed,n,method)
            if ref is None: ref=row['results']
            if row['results']!=ref: raise RuntimeError('cross-method divergence')
            arms[method].append(row)
    return dict(seed=seed,warm=n,methods=arms,order=orders_run,equivalent=True)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--output',type=Path,required=True); p.add_argument('--limit',type=int,default=6); a=p.parse_args()
    rows=json.loads(a.output.read_text()) if a.output.exists() else []
    done={(r['seed'],r['warm']) for r in rows}
    for seed,n in [(s,n) for n in (300,1200) for s in range(25101,25104) if (s,n) not in done][:a.limit]:
        rows.append(measure(seed,n)); tmp=a.output.with_suffix('.tmp'); tmp.write_text(json.dumps(rows,indent=2)); tmp.replace(a.output); print(seed,n,flush=True)
    for n in (300,1200):
        subset=[r for r in rows if r['warm']==n]
        if subset:
            med=lambda r,m:st.median(x['wall'] for x in r['methods'][m])
            print(n,{m:st.median(med(r,m) for r in subset) for m in METHODS},'paired checkpoint reduction',st.median(1-med(r,'checkpoint')/med(r,'reused-replay') for r in subset),flush=True)


if __name__=='__main__': main()
