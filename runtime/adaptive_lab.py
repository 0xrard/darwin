"""DARWIN 0.9.2: experimental continue-first scheduler and ablations on real Virtax VMs."""
import argparse, json, random, re, statistics, time, uuid
from pathlib import Path
from multi_lab import MultiVX, verify_advance
from state_lab import timed
from virtax_run import IMAGE, ROOT
from intelligence import MODES as INTELLIGENCE_MODES, decision, choose

LEGACY_MODES=('fixed','diversity','cost')
ABLATION_MODES=(*LEGACY_MODES,'continue-only','scheduled-skip')
MODES=(*ABLATION_MODES,*INTELLIGENCE_MODES)

def comparison_modes(mode):
    if mode=='compare': return list(LEGACY_MODES)
    if mode=='ablation': return list(ABLATION_MODES)
    if mode=='refinement': return ['continue-only','cost',*INTELLIGENCE_MODES]
    return [mode]
class AdaptiveVX(MultiVX):
    def fresh(self, seed, size):
        name=self.prefix+'-'+uuid.uuid4().hex[:8]
        disk,_=self.create('disks','dsk',('disk','from-image',IMAGE,'--name',name+'-boot'),name+'-boot')
        self.cmd('disk','wait',disk)
        return self.machine(name,disk,('--cpus','1','--memory','1G'),('python','-u','-c',(ROOT/'adaptive_guest.py').read_text(),str(seed),str(size)))

def duplicate(a,b):
    return [w['digest'] for w in a['workers']]==[w['digest'] for w in b['workers']]

def plan(mode, history, forks, limit, threshold, overhead_ratio):
    if mode in INTELLIGENCE_MODES: return decision(mode,history,forks,limit,threshold,overhead_ratio)[:2]
    if mode=='continue-only': return 'continue','baseline: never fork'
    if mode=='scheduled-skip' and (len(history)+1)%4==0:
        return 'continue','baseline: skip every fourth round'
    if forks+2>limit: return 'continue','fork budget insufficient'
    if mode!='cost' or not history: return 'fork','scheduled exploration'
    last=history[-1]
    if last['action']=='continue': return 'fork','revisit branching after one continuation'
    if last['duplicate_worker_state']: return 'continue','previous branches converged; avoid immediate repeated fork'
    if last['relative_gain']<threshold and last['fork_overhead_ratio']>=overhead_ratio:
        return 'continue','low prior gain and high measured fork overhead'
    return 'fork','prior evidence supports exploration'

def strategies(mode,temp,history):
    low=max(.01,temp*.5); high=min(100.,temp*2)
    if mode!='fixed' and any(r.get('duplicate_worker_state') is True for r in history[-2:]):
        return [(low,'swap'),(max(4.,high),'relocate')]
    return [(low,'reverse'),(high,'reverse')]

def run(vx,a,mode,seed,report,save):
    start=time.monotonic(); history=report['history']; parent=vx.fresh(seed,a.size)
    initial=vx.http(parent); ids=[initial['token']]+[w['token'] for w in initial['workers']]
    if len(set(ids))!=3 or len({initial['pid'],*(w['pid'] for w in initial['workers'])})!=3: raise RuntimeError('expected distinct processes')
    def advance(m,before,steps,temp,operator,stream_seed=None):
        body=dict(steps=steps,temperature=temp,operator=operator)
        if stream_seed is not None: body['stream_seed']=stream_seed
        after=vx.http(m,'/advance',body,timeout=90)
        verify_advance(before,after,steps); return after
    base=advance(parent,initial,a.warmup,2.,'reverse'); temp=2.; evaluated=2*a.warmup; forks=0; rng=random.Random(seed)
    report['genesis']=dict(machine=parent,initial=initial,warmed=base); save()
    for g in range(1,a.generations+1):
        if getattr(a,'cancel_file',None) and Path(a.cancel_file).exists(): report['stop_reason']='cancelled'; break
        if evaluated+4*a.steps>a.max_evaluations: report['stop_reason']='evaluation_budget'; break
        if a.max_seconds and time.monotonic()-start>=a.max_seconds: report['stop_reason']='soft_time_budget'; break
        action,reason=plan(mode,history,forks,a.max_forks,a.gain_threshold,a.overhead_ratio)
        if mode in INTELLIGENCE_MODES:
            action,reason,policy=decision(mode,history,forks,a.max_forks,a.gain_threshold,a.overhead_ratio)
            choices,mutation=choose(temp,history,a.gain_threshold)
        else:
            policy=mutation=None; choices=strategies(mode,temp,history)
        rng.shuffle(choices)
        row=dict(generation=g,parent=parent,source=base,action=action,reason=reason,branches=[],status='started')
        if policy is not None: row.update(policy=policy,mutation=mutation)
        history.append(row); save()
        begin=time.monotonic(); overhead=0.; dup=None
        if action=='fork':
            point,capture=timed(vx.capture,parent); row.update(point=point,capture_seconds=capture); save()
            overhead+=capture
            for t,op in choices:
                child,elapsed=timed(vx.fork,point); forks+=1; overhead+=elapsed
                inherited=vx.http(child,timeout=60)
                row['branches'].append(dict(machine=child,temperature=t,operator=op,fork_ready_seconds=elapsed,inherited=inherited,exact_inheritance=inherited==base)); save()
                if inherited!=base: raise RuntimeError('multi-process inheritance mismatch')
            b,c=row['branches']
            if mode=='continue-first':
                # Distinct deterministic streams only AFTER both exact-inheritance checks.
                for i,branch in enumerate((b,c)):
                    branch['stream_seed']=seed*100000+g*2+i
                save()
            def work(branch): return advance(branch['machine'],base,a.steps,branch['temperature'],branch['operator'],branch.get('stream_seed'))
            # Both policies use same isolation probe and execution order.
            b['final']=work(b)
            row['isolation_after_a']=(vx.http(c['machine'])==base and vx.http(parent)==base)
            if not row['isolation_after_a']: raise RuntimeError('isolation failure after first branch')
            c['final']=work(c)
            row['parent_unchanged']=vx.http(parent)==base; row['a_unchanged_after_b']=vx.http(b['machine'])==b['final']
            if not row['parent_unchanged'] or not row['a_unchanged_after_b']: raise RuntimeError('branch isolation failure')
            dup=duplicate(b['final'],c['final']); winner,loser=sorted((b,c),key=lambda x:x['final']['best_cost'])
            vx.delete(parent); vx.delete(loser['machine']); vx.remove_resource('point',point)
            parent=winner['machine']; next_state=winner['final']; temp=winner['temperature']
        else:
            # Same number of objective calls, no capture or fork, two sequential batches.
            # Diversify operators if previous branching duplicated work.
            next_state=base
            for t,op in choices:
                old=next_state; next_state=advance(parent,old,a.steps,t,op)
                row['branches'].append(dict(machine=parent,temperature=t,operator=op,source=old,final=next_state)); save()
            temp=choices[-1][0]
        evaluated+=4*a.steps
        elapsed=time.monotonic()-begin
        row.update(status='completed',winner=parent,best_cost=next_state['best_cost'],relative_gain=(base['best_cost']-next_state['best_cost'])/max(base['best_cost'],1e-12),duplicate_worker_state=dup,fork_overhead_seconds=overhead,fork_overhead_ratio=overhead/max(elapsed,1e-12),round_seconds=elapsed,total_evaluations=evaluated,total_forks=forks)
        base=next_state; save(); print(f'{mode} seed={seed} gen={g}: {action} | {reason} | fitness={base["best_cost"]:.4f} | forks={forks} | duplicate={dup}',flush=True)
    report.update(champion=parent,final=base,best_cost=base['best_cost'],evaluations=evaluated,forks=forks,seconds=time.monotonic()-start,duplicate_rounds=sum(r['duplicate_worker_state'] is True for r in history),fork_rounds=sum(r['action']=='fork' for r in history),continue_rounds=sum(r['action']=='continue' for r in history),completed_rounds=len(history),stop_reason=report.get('stop_reason','generation_limit'))

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--network',required=True); p.add_argument('--mode',choices=(*MODES,'compare','ablation','refinement'),default='compare'); p.add_argument('--seeds',nargs='+',type=int,default=[42]); p.add_argument('--size',type=int,default=45); p.add_argument('--warmup',type=int,default=300); p.add_argument('--steps',type=int,default=300); p.add_argument('--generations',type=int,default=5); p.add_argument('--max-forks',type=int,default=12); p.add_argument('--max-evaluations',type=int,default=10000); p.add_argument('--max-seconds',type=float,default=0,help='soft per-run limit checked between rounds; zero disables'); p.add_argument('--gain-threshold',type=float,default=.02); p.add_argument('--overhead-ratio',type=float,default=.5); p.add_argument('--output',default='adaptive-lab-reports'); p.add_argument('--cancel-file',help=argparse.SUPPRESS); p.add_argument('--confirm',action='store_true'); a=p.parse_args()
    if not a.confirm or not re.fullmatch(r'net_[a-zA-Z0-9]+',a.network) or not(1<=len(a.seeds)<=5 and len(set(a.seeds))==len(a.seeds) and all(0<=s<1000000 for s in a.seeds) and 4<=a.size<=150 and 1<=a.steps<=3000 and 1<=a.warmup<=3000 and 1<=a.generations<=10 and 0<=a.max_forks<=20 and 2*a.warmup+4*a.steps<=a.max_evaluations<=150000 and 0<=a.max_seconds<=3600 and 0<=a.gain_threshold<=1 and 0<=a.overhead_ratio<=1): p.error('invalid parameters or missing --confirm')
    folder=Path(a.output)/('run-'+uuid.uuid4().hex[:10]); folder.mkdir(parents=True)
    report=dict(version='0.9.2',environment='Virtax host; topology not automatically detected',settings=vars(a),design={'scheduled_skip_every':4,'schedule_origin':'retrospective control matched to historical five-round skip pattern','comparison_modes':comparison_modes(a.mode),'continue_first_window':2,'operator_history_rounds':4},runs=[],pairs=[],status='started')
    def save():
        path=folder/'report.json'; tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2,allow_nan=False)); tmp.replace(path)
    for seed in a.seeds:
        modes=comparison_modes(a.mode); random.Random(seed+640).shuffle(modes); rows=[]
        for mode in modes:
            if a.cancel_file and Path(a.cancel_file).exists(): report['status']='cancelled'; save(); return
            vx=AdaptiveVX(a.network,folder/f'{seed}-{mode}'/'resources',timeout=240); row=dict(mode=mode,seed=seed,history=[],status='failed'); report['runs'].append(row); save()
            try: vx.preflight(); run(vx,a,mode,seed,row,save); row['status']='completed'
            except Exception as e: row['error']=str(e); print('ERROR:',e,flush=True)
            finally:
                row.update(cleanup_errors=vx.cleanup(),remaining_resources=vx.resources,pending=vx.pending); save(); print('Report:',folder/'report.json',flush=True)
            if row['status']!='completed' or row['cleanup_errors'] or row['pending'] or any(vx.resources.values()): report['status']='failed'; save(); raise SystemExit(1)
            if row.get('stop_reason')=='cancelled' or (a.cancel_file and Path(a.cancel_file).exists()): report['status']='cancelled'; save(); return
            rows.append(row)
        if len(rows)>1:
            report['pairs'].append(dict(seed=seed,mode_order=modes,equal_evaluation_budget=len({r['evaluations'] for r in rows})==1,metrics={r['mode']:{k:r[k] for k in ('best_cost','evaluations','forks','seconds','duplicate_rounds','fork_rounds','continue_rounds')} for r in rows})); save()
    report['summary']={mode:{'n':len(rs),**{f'median_{k}':statistics.median(r[k] for r in rs) for k in ('best_cost','evaluations','forks','seconds','duplicate_rounds')}} for mode in MODES if (rs:=[r for r in report['runs'] if r['mode']==mode])}
    report['status']='completed'; save(); print('Completed:',folder/'report.json',flush=True)
if __name__=='__main__': main()
