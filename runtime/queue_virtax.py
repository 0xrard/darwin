"""Experimental real Virtax counterfactual queue lab: replay vs VM branching.
Run via managed darwinctl job only; no local fallback. Queue is a simulated workload.
"""
import argparse, json, random, time, uuid, re
from pathlib import Path
from virtax_run import VX, ROOT, IMAGE
from queue_lab import POLICIES


def guest_source():
    return (ROOT/'queue_lab.py').read_text().split('\ndef child(',1)[0]+'\n'+(ROOT/'queue_guest.py').read_text()


class QueueVX(VX):
    def fresh(self, seed, allow_reset=False):
        name=self.prefix+'-'+uuid.uuid4().hex[:8]
        disk,_=self.create('disks','dsk',('disk','from-image',IMAGE,'--name',name+'-boot'),name+'-boot')
        self.cmd('disk','wait',disk)
        return self.machine(name,disk,('--cpus','1','--memory','1G'),('python','-u','-c',guest_source(),str(seed),*(['reuse'] if allow_reset else [])))


def compare_state(state):
    return {k:state[k] for k in ('tick','digest','metrics')}


def execute(vx,a,mode,seed,row,save):
    start=time.monotonic(); parent=None; point=None; reference=None; warm_ticks=0; forks=0; reused=None; genesis=None
    if mode not in ('replay','reused-replay','vm-fork'): raise ValueError('unknown mode')
    def cancelled(): return Path(a.cancel_file).exists()
    def warm(m):
        nonlocal warm_ticks
        initial=vx.http(m)
        state=vx.http(m,'/warm',{'ticks':a.warmup},timeout=120)
        if initial['tick']!=0 or state['tick']!=a.warmup or initial['token']!=state['token'] or initial['pid']!=state['pid']:
            raise RuntimeError('warmup state invalid')
        warm_ticks+=a.warmup
        return state
    if cancelled(): return False
    if mode=='vm-fork':
        parent=vx.fresh(seed); reference=warm(parent)
        t=time.monotonic(); point=vx.capture(parent)
        row.update(parent=parent,source=reference,capture_seconds=time.monotonic()-t); save()
    for i,policy in enumerate(POLICIES,1):
        if cancelled(): return False
        t=time.monotonic(); reset_seconds=0.
        if mode=='vm-fork':
            m=vx.fork(point); forks+=1; initial=vx.http(m)
            if initial!=reference: raise RuntimeError('VM state inheritance mismatch')
        else:
            if mode=='reused-replay':
                if reused is None:
                    reused=vx.fresh(seed,allow_reset=True); genesis=vx.http(reused)
                else:
                    rt=time.monotonic(); reset=vx.http(reused,'/reset',{},timeout=120); reset_seconds=time.monotonic()-rt
                    if reset!=genesis: raise RuntimeError('reused machine reset mismatch')
                m=reused; initial=warm(m)
                if (initial['token'],initial['pid'])!=(genesis['token'],genesis['pid']): raise RuntimeError('reused process identity changed')
            else:
                m=vx.fresh(seed); initial=warm(m)
            if reference is None: reference=initial
            if compare_state(initial)!=compare_state(reference): raise RuntimeError('replay initial state mismatch')
        ready=time.monotonic()-t
        r=dict(generation=i,policy=policy,machine=m,source=initial,status='started',ready_seconds=ready,
               exact_inheritance=True if mode=='vm-fork' else None,reset_seconds=reset_seconds)
        row['history'].append(r); save()
        t=time.monotonic(); result=vx.http(m,'/scenario',{'policy':policy,'horizon':a.steps},timeout=120)
        final=result['state']; metrics=result['result']
        if final['tick']!=initial['tick']+a.steps or final['token']!=initial['token'] or final['pid']!=initial['pid'] or final['digest']!=metrics['final_digest']:
            raise RuntimeError('scenario state invalid')
        isolated=vx.http(parent)==reference if parent else None
        if parent and not isolated: raise RuntimeError('parent state changed')
        r.update(status='completed',final=final,result=metrics,parent_unchanged=isolated,scenario_seconds=time.monotonic()-t)
        save()
        if reused is None: vx.delete(m)
    if reused is not None: vx.delete(reused)
    if parent:
        vx.delete(parent); vx.remove_resource('point',point)
    winner=min(row['history'],key=lambda r:(r['result']['late_completed']+r['result']['overdue_pending'],r['policy']))
    row.update(initial=reference,selected_policy=winner['policy'],warmup_ticks_executed=warm_ticks,
               scenario_ticks_executed=len(POLICIES)*a.steps,forks=forks,fresh_machines=len(POLICIES) if mode=='replay' else 1,seconds=time.monotonic()-start,completed_rounds=len(POLICIES))
    return True


def equivalent(rows):
    replay=rows['replay']
    if len(replay['history'])!=len(POLICIES): return False
    for mode in ('vm-fork','reused-replay') if 'reused-replay' in rows else ('vm-fork',):
        other=rows[mode]
        if compare_state(replay['initial'])!=compare_state(other['initial']) or len(other['history'])!=len(POLICIES): return False
        if not all(a['policy']==b['policy'] and a['result']==b['result'] and compare_state(a['source'])==compare_state(b['source']) and compare_state(a['final'])==compare_state(b['final']) for a,b in zip(replay['history'],other['history'])): return False
    return True


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--network',required=True); p.add_argument('--seeds',type=int,nargs='+',required=True)
    p.add_argument('--warmup',type=int,required=True); p.add_argument('--steps',type=int,required=True)
    p.add_argument('--output',required=True); p.add_argument('--cancel-file',required=True); p.add_argument('--confirm',action='store_true')
    p.add_argument('--include-reused',action='store_true',help='include opt-in reused-machine replay baseline')
    a=p.parse_args()
    if not a.confirm or not re.fullmatch(r'net_[a-zA-Z0-9]+',a.network) or not (1<=len(a.seeds)<=5 and len(set(a.seeds))==len(a.seeds) and all(0<=s<1000000 for s in a.seeds) and 1<=a.warmup<=3000 and 3<=a.steps<=3000): p.error('invalid parameters or missing --confirm')
    folder=Path(a.output)/('run-'+uuid.uuid4().hex[:10]); folder.mkdir(parents=True)
    report=dict(version='0.9.3-candidate',workload='queue-recovery',environment='Virtax host; topology not automatically detected',settings=vars(a),policies=POLICIES,runs=[],pairs=[],status='started')
    def save():
        target=folder/'report.json'; tmp=target.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2,allow_nan=False)); tmp.replace(target)
    save()
    for seed in a.seeds:
        modes=['replay','vm-fork']+(['reused-replay'] if a.include_reused else []); random.Random(seed+951).shuffle(modes); rows={}
        for mode in modes:
            if Path(a.cancel_file).exists(): report['status']='cancelled'; save(); return
            vx=QueueVX(a.network,folder/f'{seed}-{mode}'/'resources',timeout=240)
            row=dict(mode=mode,seed=seed,history=[],status='failed'); report['runs'].append(row); save()
            try:
                vx.preflight(); row['status']='completed' if execute(vx,a,mode,seed,row,save) else 'cancelled'
            except Exception as exc: row['error']=str(exc)
            finally:
                row.update(cleanup_errors=vx.cleanup(),remaining_resources=vx.resources,pending=vx.pending); save()
            if row['status']=='failed' or row['cleanup_errors'] or row['pending'] or any(vx.resources.values()): report['status']='failed'; save(); raise SystemExit(1)
            if row['status']=='cancelled': report['status']='cancelled'; save(); return
            rows[mode]=row
        same=equivalent(rows); report['pairs'].append(dict(seed=seed,mode_order=modes,equivalent=same)); save()
        if not same: report['status']='failed'; save(); raise SystemExit(1)
    report['status']='completed'; save(); print('Completed:',folder/'report.json',flush=True)

if __name__=='__main__': main()
