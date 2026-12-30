"""Managed real-Virtax TSP comparison with host-observed deadline scoring."""
import argparse
import json
import math
import random
import re
import time
import uuid
from pathlib import Path
from virtax_run import VX, ROOT, IMAGE
from workload import cities, length
from equal_time_guest import check_state, digest

MODES=('continue-only','multi-start','app-checkpoint','fixed-branch','adaptive-branch')
OPERATORS=('reverse','relocate','swap')


def guest_source():
    return (ROOT/'workload.py').read_text().split("if __name__=='__main__':",1)[0]+'\n'+(ROOT/'equal_time_guest.py').read_text().replace('from workload import advance, cities, initialize, length\n','')


class EqualVX(VX):
    def fresh(self, problem, size, seed, mode):
        name=self.prefix+'-'+uuid.uuid4().hex[:8]
        disk,_=self.create('disks','dsk',('disk','from-image',IMAGE,'--name',name+'-boot'),name+'-boot'); self.cmd('disk','wait',disk)
        return self.machine(name,disk,('--cpus','1','--memory','1G'),('python','-u','-c',guest_source(),str(problem),str(size),str(seed),mode))


def verify(s, points):
    r=s['best']
    if not isinstance(r,list) or any(type(x) is not int for x in r) or sorted(r)!=list(range(len(points))) or not math.isfinite(s['best_cost']) or not math.isclose(length(r,points),s['best_cost'],rel_tol=1e-12) or type(s['steps']) is not int or s['steps']<0 or not re.fullmatch(r'[0-9a-f]{64}',s['digest']) or not isinstance(s['token'],str) or not s['token']:
        raise RuntimeError('invalid route witness')


def logical(s): return {k:s[k] for k in ('steps','best_cost','best','digest')}


def record(row, state, elapsed, budget, evaluations, phase, slot):
    eligible=elapsed<=budget
    r=dict(status='completed',phase=phase,slot=slot,elapsed_seconds=elapsed,eligible=eligible,evaluations=evaluations,best_cost=state['best_cost'],state=state)
    row['history'].append(r)
    row['evaluations' if eligible else 'late_evaluations']+=evaluations
    if eligible and (row['best_cost'] is None or state['best_cost']<row['best_cost']):
        row.update(best_cost=state['best_cost'],best_route=state['best'],best_at_seconds=elapsed)
    return eligible


def branch_decision(mode, batch, handoffs, cap, scores, remaining, estimate):
    if mode not in ('app-checkpoint','fixed-branch','adaptive-branch') or batch%4 or handoffs>=cap: return False,'schedule or cap'
    if mode!='adaptive-branch': return True,'fixed interval'
    lo,hi=sorted(scores)
    if (hi-lo)/max(lo,1e-12)<.02: return False,'score gap below 2%'
    if remaining<max(3.,2*estimate): return False,'remaining time below handoff guard'
    return True,'gap and time guard met'


def execute(vx,a,mode,seed,row,save,clock=time.monotonic):
    if mode not in MODES: raise ValueError('unknown mode')
    row.update(history=[],handoffs=[],decisions=[],evaluations=0,late_evaluations=0,initial_evaluations=0,late_initial_evaluations=0,best_cost=None,best_route=None,best_at_seconds=None,search_batches=0,forks=0)
    points=cities(seed,a.size); machines=[]; states=[]; start=clock(); deadline=start+a.max_seconds
    def elapsed(): return clock()-start
    def cancelled(): return Path(a.cancel_file).exists()
    def active(): return not cancelled() and clock()<deadline
    def used(): return row['evaluations']+row['late_evaluations']+row['initial_evaluations']+row['late_initial_evaluations']
    def observe(s,n,phase,slot):
        verify(s,points); t=elapsed()
        if phase=='initial': row['initial_evaluations' if t<=a.max_seconds else 'late_initial_evaluations']+=1
        ok=record(row,s,t,a.max_seconds,n,phase,slot); save(); return ok
    def advance_slot(slot,batch,steps,phase):
        before=states[slot]; g=dict(temperature=(.5,2.)[slot%2],cooling=.9999,operator=OPERATORS[(batch+slot)%3]); stream=seed*1000000+batch*2+slot
        s=vx.http(machines[slot],'/advance',dict(steps=steps,genome=g,seed=stream),timeout=90)
        if s['token']!=before['token'] or s['steps']!=before['steps']+steps or s['best_cost']>before['best_cost']+1e-9: raise RuntimeError('invalid advance continuity')
        states[slot]=s; return observe(s,steps,phase,slot)
    if active():
        for slot in range(1 if mode=='continue-only' else 2):
            if not active() or used()>=a.max_evaluations: break
            m=vx.fresh(seed,a.size,seed*1000+slot,mode); s=vx.http(m); machines.append(m); states.append(s)
            if s['steps']!=0: raise RuntimeError('initial step mismatch')
            if not observe(s,0,'initial',slot): break
            if active() and used()+a.warmup<=a.max_evaluations:
                if not advance_slot(slot,0,a.warmup,'warmup'): break
    batch=0; estimate=1.5
    while active() and machines and used()+a.steps<=a.max_evaluations:
        slot=batch%len(machines); batch+=1
        if not advance_slot(slot,batch,a.steps,'search'): break
        row['search_batches']+=1
        if len(machines)!=2 or not active(): continue
        yes,reason=branch_decision(mode,batch,len(row['handoffs']),a.max_forks,[s['best_cost'] for s in states],deadline-clock(),estimate)
        if mode in ('app-checkpoint','fixed-branch','adaptive-branch') and batch%4==0:
            row['decisions'].append(dict(batch=batch,branch=yes,reason=reason,elapsed_seconds=elapsed())); save()
        if not yes or not active(): continue
        donor=min(range(2),key=lambda i:(states[i]['best_cost'],i)); loser=1-donor; source=states[donor]; old=states[loser]; t=clock()
        hand=dict(batch=batch,donor_slot=donor,loser_slot=loser,started_seconds=elapsed(),status='started'); row['handoffs'].append(hand); save()
        if mode=='app-checkpoint':
            checkpoint=vx.http(machines[donor],'/checkpoint'); check_state(checkpoint,seed,a.size)
            if digest(checkpoint)!=source['digest']: raise RuntimeError('checkpoint digest mismatch')
            hand['payload_bytes']=len(json.dumps(checkpoint,allow_nan=False).encode())
            inherited=vx.http(machines[loser],'/restore',checkpoint)
            if inherited['token']!=old['token']: raise RuntimeError('app process changed')
        else:
            point=vx.capture(machines[donor]); vx.delete(machines[loser]); machines[loser]=vx.fork(point); row['forks']+=1
            inherited=vx.http(machines[loser]); vx.remove_resource('point',point)
            if inherited!=source: raise RuntimeError('VM inheritance mismatch')
        verify(inherited,points)
        if logical(inherited)!=logical(source) or vx.http(machines[donor])!=source: raise RuntimeError('handoff or donor mismatch')
        states[loser]=inherited; estimate=clock()-t
        hand.update(status='completed',seconds=estimate,completed_seconds=elapsed(),source=source,inherited=inherited,exact_inheritance=True,parent_unchanged=True); save()
    end=elapsed(); row.update(search_seconds=end,overrun_seconds=max(0.,end-a.max_seconds),stop_reason='cancelled' if cancelled() else 'deadline' if clock()>=deadline else 'evaluation_cap',completed_rounds=len(row['history']),result_available=row['best_cost'] is not None); save()
    return not cancelled()


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--network',required=True); p.add_argument('--seeds',nargs='+',type=int,required=True); p.add_argument('--size',type=int,required=True); p.add_argument('--warmup',type=int,required=True); p.add_argument('--steps',type=int,required=True); p.add_argument('--max-forks',type=int,required=True); p.add_argument('--max-evaluations',type=int,required=True); p.add_argument('--max-seconds',type=float,required=True); p.add_argument('--output',required=True); p.add_argument('--cancel-file',required=True); p.add_argument('--confirm',action='store_true'); a=p.parse_args()
    if not a.confirm or not re.fullmatch(r'net_[a-zA-Z0-9]+',a.network) or not (1<=len(a.seeds)<=5 and len(set(a.seeds))==len(a.seeds) and all(0<=s<1000000 for s in a.seeds) and a.size==100 and a.warmup==3000 and a.steps==3000 and a.max_forks==6 and a.max_evaluations==3000000 and a.max_seconds in (15,30,60)): p.error('invalid frozen equal-time parameters or missing --confirm')
    folder=Path(a.output)/('run-'+uuid.uuid4().hex[:10]); folder.mkdir(parents=True)
    report=dict(version='equal-time-v1',workload='tsp-equal-time',settings=vars(a),runs=[],pairs=[],status='started')
    def save():
        target=folder/'report.json'; tmp=target.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2,allow_nan=False)); tmp.replace(target)
    save()
    for seed in a.seeds:
        modes=list(MODES); random.Random(seed+int(a.max_seconds)).shuffle(modes); rows=[]
        for mode in modes:
            if Path(a.cancel_file).exists(): report['status']='cancelled'; save(); return
            vx=EqualVX(a.network,folder/f'{seed}-{mode}'/'resources',timeout=240); row=dict(mode=mode,seed=seed,status='failed',history=[]); report['runs'].append(row); save()
            try:
                t=time.monotonic(); vx.preflight(); row['preflight_seconds']=time.monotonic()-t
                row['status']='completed' if execute(vx,a,mode,seed,row,save) else 'cancelled'
            except Exception as exc: row['error']=str(exc)
            finally:
                t=time.monotonic(); errors=vx.cleanup(); row.update(cleanup_errors=errors,cleanup_seconds=time.monotonic()-t,remaining_resources=vx.resources,pending=vx.pending)
                if 'search_seconds' in row: row['search_plus_cleanup_seconds']=row['search_seconds']+row['cleanup_seconds']
                save()
            if row['status']=='failed' or row['cleanup_errors'] or row['pending'] or any(vx.resources.values()): report['status']='failed'; save(); raise SystemExit(1)
            if row['status']=='cancelled': report['status']='cancelled'; save(); return
            rows.append(row)
        report['pairs'].append(dict(seed=seed,mode_order=modes,budget_seconds=a.max_seconds,metrics={r['mode']:{k:r[k] for k in ('best_cost','best_at_seconds','evaluations','late_evaluations','initial_evaluations','late_initial_evaluations','forks','search_seconds','overrun_seconds','search_plus_cleanup_seconds','stop_reason')} for r in rows})); save()
    report['status']='completed'; save(); print('Completed:',folder/'report.json',flush=True)

if __name__=='__main__': main()
