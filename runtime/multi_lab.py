"""DARWIN 0.5: multi-process branching with actual Virtax Point inheritance."""
import argparse, concurrent.futures, json, random, re, time, uuid
from pathlib import Path
from state_lab import LabVX, timed
from virtax_run import IMAGE, ROOT

class MultiVX(LabVX):
    def fresh(self, seed, size):
        name=self.prefix+'-'+uuid.uuid4().hex[:8]
        disk,_=self.create('disks','dsk',('disk','from-image',IMAGE,'--name',name+'-boot'),name+'-boot')
        self.cmd('disk','wait',disk)
        return self.machine(name,disk,('--cpus','1','--memory','1G'),('python','-u','-c',(ROOT/'multi_guest.py').read_text(),str(seed),str(size)))

def verify_advance(before, after, steps):
    if len(before['workers'])!=2 or len(after['workers'])!=2: raise RuntimeError('expected two workers')
    if before['token']!=after['token'] or before['pid']!=after['pid'] or after['rounds']!=before['rounds']+1 or after['evaluations']!=before['evaluations']+2*steps or after['ledger_digest']==before['ledger_digest']: raise RuntimeError('coordinator state invalid')
    if after['best_cost']>before['best_cost']: raise RuntimeError('best fitness regressed')
    for a,b in zip(before['workers'],after['workers']):
        if a['token']!=b['token'] or a['pid']!=b['pid'] or b['steps']!=a['steps']+steps or b['pending_count']!=32 or b['pending_digest']==a['pending_digest'] or b['digest']==a['digest']: raise RuntimeError('worker progression/queue mismatch')
    if after['pending_count']!=64: raise RuntimeError('pending queue size mismatch')

def run(vx, a, report, save):
    start=time.monotonic(); parent=vx.fresh(a.seed,a.size)
    initial=vx.http(parent); ids=[initial['token']]+[w['token'] for w in initial['workers']]
    if len(set(ids))!=3 or len({initial['pid'],*(w['pid'] for w in initial['workers'])})!=3: raise RuntimeError('expected three distinct processes')
    base=vx.http(parent,'/advance',dict(steps=a.warmup,temperature=2.),timeout=60)
    verify_advance(initial,base,a.warmup)
    report['genesis']=dict(machine=parent,initial=initial,warmed=base); save()
    print('Genesis: coordinator + 2 workers, pending jobs:',base['pending_count'], 'fitness:',base['best_cost'],flush=True)
    rng=random.Random(a.seed); temp=2.; evaluated=2*a.warmup
    for g in range(1,a.generations+1):
        row=dict(generation=g,parent=parent,source=base,branches=[],status='started'); report['history'].append(row); save()
        point,elapsed=timed(vx.capture,parent); row.update(point=point,capture_seconds=elapsed); save()
        temps=[max(.01,min(100.,temp*.5)),max(.01,min(100.,temp*2.))]
        rng.shuffle(temps)
        for value in temps:
            child,elapsed=timed(vx.fork,point); state=vx.http(child,timeout=60)
            b=dict(machine=child,temperature=value,fork_ready_seconds=elapsed,inherited=state,exact_inheritance=state==base); row['branches'].append(b); save()
            if state!=base: raise RuntimeError('full multi-process state mismatch')
        b,c=row['branches']
        def work(branch):
            state=vx.http(branch['machine'],'/advance',dict(steps=a.steps,temperature=branch['temperature']),timeout=90)
            verify_advance(base,state,a.steps); return state
        # First round: explicitly test A's writes cannot alter B or parent before B runs.
        if g==1:
            b['final']=work(b)
            row['isolation_after_a']=(vx.http(c['machine'])==base and vx.http(parent)==base); save()
            if not row['isolation_after_a']: raise RuntimeError('sibling/parent state changed')
            c['final']=work(c)
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                for branch,state in zip((b,c),pool.map(work,(b,c))): branch['final']=state
        row['parent_unchanged']=vx.http(parent)==base
        row['a_unchanged_after_b']=vx.http(b['machine'])==b['final']
        if not row['parent_unchanged'] or not row['a_unchanged_after_b']: raise RuntimeError('branch isolation failure')
        row['strategies_diverged']=b['final']['ledger_digest']!=c['final']['ledger_digest']
        row['worker_states_diverged']=any(x['digest']!=y['digest'] for x,y in zip(b['final']['workers'],c['final']['workers']))
        winner,loser=sorted((b,c),key=lambda x:x['final']['best_cost'])
        evaluated+=4*a.steps
        row.update(winner=winner['machine'],best_cost=winner['final']['best_cost'],total_evaluations=evaluated,status='verified'); save()
        # Keep only champion, remove our old parent and losing sibling, then release Point.
        vx.delete(parent); vx.delete(loser['machine']); vx.remove_resource('point',point)
        parent=winner['machine']; base=winner['final']; temp=winner['temperature']; row['status']='completed'; save()
        print(f'Generation {g}: best={base["best_cost"]:.6f} | exact inheritance=2/2 | parent isolated | pending={base["pending_count"]}',flush=True)
    report.update(champion=parent,final=base,evaluations=evaluated,seconds=time.monotonic()-start)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--network',required=True); p.add_argument('--seed',type=int,default=42); p.add_argument('--size',type=int,default=45); p.add_argument('--warmup',type=int,default=300); p.add_argument('--steps',type=int,default=300); p.add_argument('--generations',type=int,default=3); p.add_argument('--output',default='multi-lab-reports'); p.add_argument('--confirm',action='store_true'); a=p.parse_args()
    if not a.confirm or not re.fullmatch(r'net_[a-zA-Z0-9]+',a.network) or not (0<=a.seed<1000000 and 4<=a.size<=150 and 1<=a.steps<=3000 and 1<=a.warmup<=3000 and 1<=a.generations<=5): p.error('invalid parameters or missing --confirm')
    folder=Path(a.output)/('run-'+uuid.uuid4().hex[:10]); folder.mkdir(parents=True); vx=MultiVX(a.network,folder/'resources',timeout=240)
    report=dict(version='0.5',environment='Virtax on Boxd nested environment; not bare-metal',settings=vars(a),history=[],status='failed')
    def save():
        target=folder/'report.json'; tmp=target.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2,allow_nan=False)); tmp.replace(target)
    save()
    try: vx.preflight(); run(vx,a,report,save); report['status']='completed'
    except Exception as e: report['error']=str(e); print('ERROR:',e,flush=True)
    finally:
        report['cleanup_errors']=vx.cleanup(); report['remaining_resources']=vx.resources; report['pending']=vx.pending; save(); print('Report:',folder/'report.json',flush=True)
    if report['status']!='completed' or report['cleanup_errors'] or report['pending'] or any(vx.resources.values()): raise SystemExit(1)
    print('Multi-process lineage verified; cleanup completed.',flush=True)
if __name__=='__main__': main()
