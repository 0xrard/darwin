"""DARWIN v0.4: matched RAM state scaling experiments on actual Virtax microVMs."""
import argparse, concurrent.futures, json, random, re, statistics, time, uuid
from pathlib import Path
from virtax_run import VX, IMAGE, ROOT

class LabVX(VX):
    def fresh(self, mib, seed, mode):
        name=self.prefix+'-'+uuid.uuid4().hex[:8]
        disk,_=self.create('disks','dsk',('disk','from-image',IMAGE,'--name',name+'-boot'),name+'-boot')
        self.cmd('disk','wait',disk)
        return self.machine(name,disk,('--cpus','1','--memory','1G'),('python','-u','-c',(ROOT/'state_guest.py').read_text(),str(mib),str(seed),mode))
    def ready(self,m):
        end=time.monotonic()+180
        while time.monotonic()<end:
            try: return self.http(m,'/health',timeout=2)
            except (OSError,ValueError): time.sleep(.25)
        raise RuntimeError('Guest HTTP not ready: '+m)

def timed(fn,*args):
    t=time.monotonic(); result=fn(*args); return result,time.monotonic()-t

def run(vx,mode,mib,seed,steps,generations):
    begin=time.monotonic(); machines=[]; rows=[]; rng=random.Random(seed)
    biases=[.15,.65]
    for _ in range(2): machines.append(vx.fresh(mib,seed,mode))
    setup=time.monotonic()-begin
    for g in range(generations):
        def work(i): return vx.http(machines[i],'/advance',dict(steps=steps,bias=biases[i],seed=seed*100000+g*2+i),timeout=90)
        t=time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool: states=list(pool.map(work,range(2)))
        row=dict(generation=g+1,fitness=min(s['best_cost'] for s in states),compute_seconds=time.monotonic()-t,
                 candidates=[dict(machine=machines[i],bias=biases[i],**s) for i,s in enumerate(states)])
        rows.append(row)
        print(f'{mib} MiB seed={seed} {mode} gen={g+1} cost={row["fitness"]:.9f}',flush=True)
        if g<generations-1:
            winner=min(range(2),key=lambda i:(states[i]['best_cost'],i)); loser=1-winner
            parent,old=machines[winner],machines[loser]; source=states[winner]
            t=time.monotonic(); start_event=len(vx.events)
            if mode=='virtax':
                point,capture=timed(vx.capture,parent)
                _,retire=timed(vx.delete,old)
                child,restore=timed(vx.fork,point)
                extra=dict(point=point,capture_seconds=capture,retire_seconds=retire,fork_ready_seconds=restore)
            else:
                child=old
                transfer=vx.http(child,'/pull',{'donor':vx.resources['machines'][parent]['ip']},timeout=120)
                extra=dict(point=None,**transfer)
                if transfer['bytes_transferred']!=mib*1024*1024: raise RuntimeError('checkpoint byte count mismatch')
            handoff=time.monotonic()-t
            t=time.monotonic(); inherited=vx.http(child,timeout=60)
            if any(inherited[k]!=source[k] for k in ('steps','digest','best_cost','state_bytes')): raise RuntimeError('state inheritance mismatch')
            if (inherited['token']==source['token']) != (mode=='virtax'): raise RuntimeError('unexpected process identity')
            if vx.http(parent,timeout=60)!=source: raise RuntimeError('parent changed')
            verify=time.monotonic()-t
            row['inheritance']=dict(parent=parent,child=child,source=source,inherited=inherited,handoff_seconds=handoff,
                                    verify_seconds=verify,operations=vx.events[start_event:].copy(),**extra)
            if mode=='virtax': vx.remove_resource('point',point)
            machines[loser]=child
            biases[loser]=min(1.,max(0.,biases[winner]+rng.choice([-.2,.2])))
        (vx.folder/'history.json').write_text(json.dumps(rows,indent=2))
    return dict(mode=mode,mib=mib,seed=seed,history=rows,best_cost=rows[-1]['fitness'],evaluations=2*steps*generations,
                setup_seconds=setup,seconds=time.monotonic()-begin,
                handoff_seconds=sum(r.get('inheritance',{}).get('handoff_seconds',0) for r in rows))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--network',required=True); p.add_argument('--sizes',nargs='+',type=int,default=[1,64,256]); p.add_argument('--seeds',nargs='+',type=int,default=[42]); p.add_argument('--steps',type=int,default=10000); p.add_argument('--generations',type=int,default=2); p.add_argument('--output',default='state-lab-reports'); p.add_argument('--confirm',action='store_true'); a=p.parse_args()
    if not a.confirm or not re.fullmatch(r'net_[a-zA-Z0-9]+',a.network) or not(1<=len(a.sizes)<=5 and len(set(a.sizes))==len(a.sizes) and all(1<=x<=256 for x in a.sizes) and 1<=len(a.seeds)<=5 and len(set(a.seeds))==len(a.seeds) and all(0<=s<1000000 for s in a.seeds) and 1<=a.steps<=1000000 and 2<=a.generations<=5): p.error('invalid settings or missing --confirm')
    folder=Path(a.output)/('run-'+uuid.uuid4().hex[:10]); folder.mkdir(parents=True)
    report=dict(version='0.4',environment='Virtax on Boxd nested environment; not bare-metal',settings=vars(a),runs=[],pairs=[],summary=[])
    def save():
        target=folder/'report.json'; tmp=target.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2,allow_nan=False)); tmp.replace(target)
    for mib in a.sizes:
        for seed in a.seeds:
            modes=['virtax','app']; random.Random(seed+mib).shuffle(modes); pair={}
            for mode in modes:
                vx=LabVX(a.network,folder/f'{mib}-{seed}-{mode}',timeout=240)
                row=dict(mode=mode,mib=mib,seed=seed,status='failed')
                try:
                    vx.preflight(); row.update(run(vx,mode,mib,seed,a.steps,a.generations)); row['status']='completed'
                except Exception as e: row['error']=str(e); print('ERROR:',e,flush=True)
                finally:
                    row['cleanup_errors']=vx.cleanup(); row['remaining_resources']=vx.resources; row['pending']=vx.pending
                    report['runs'].append(row); save()
                print('Report:',folder/'report.json',flush=True)
                if row['status']!='completed' or row['cleanup_errors'] or row['pending'] or any(vx.resources.values()): raise SystemExit(1)
                pair[mode]=row
            v,b=pair['virtax'],pair['app']
            # Match both candidate states and objective, not only final best.
            same=all(all(all(x[k]==y[k] for k in ('digest','steps','best_cost','state_bytes','bias')) for x,y in zip(vg['candidates'],bg['candidates'])) for vg,bg in zip(v['history'],b['history']))
            pr=dict(mib=mib,seed=seed,mode_order=modes,state_equivalent=same,virtax_handoff=v['handoff_seconds'],app_handoff=b['handoff_seconds'],virtax_total=v['seconds'],app_total=b['seconds'])
            report['pairs'].append(pr); save()
            if not same: raise SystemExit('Mismatched comparison; inspect report')
            print(f'PAIR {mib} MiB: VM {v["handoff_seconds"]:.3f}s | binary app {b["handoff_seconds"]:.3f}s; state equivalent',flush=True)
        pairs=[r for r in report['pairs'] if r['mib']==mib]
        report['summary'].append(dict(mib=mib,n=len(pairs),median_virtax_handoff=statistics.median(r['virtax_handoff'] for r in pairs),median_app_handoff=statistics.median(r['app_handoff'] for r in pairs),median_virtax_total=statistics.median(r['virtax_total'] for r in pairs),median_app_total=statistics.median(r['app_total'] for r in pairs)))
        save()
    print('All pairs completed. Report:',folder/'report.json')
if __name__=='__main__': main()
