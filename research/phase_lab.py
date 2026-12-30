"""Local phase-aware experiment, frozen protocol a7d5358. No cloud operations."""
import argparse
import concurrent.futures as cf
import json
import random
import statistics as st
import time
from pathlib import Path
from dynamic_lab import problem, initial, value, paired, save
from dynamic_refined import advance
from local_intelligence import plan, bounded

DEV=tuple(range(10101,10121)); HOLD=tuple(range(11101,11151))
SCENARIOS=('abrupt','gradual','recurrent','stationary','transient')
ARMS=('fixed-inherit','fixed-continue','scheduled-inherit','refined-inherit','phase-inherit','phase-continue','phase-selective')
SCHEDULES=('fast-hot','mild-hot','cool')
VERSION='phase-v3'


def environments(w,seed,scenario):
    n,phases,_=problem(w,seed)
    base,shift=phases[:2]; onset=7+random.Random(seed+451).randrange(5)
    def interp(a):
        if w=='tsp': return [[round(x+(y-x)*a) for x,y in zip(r,s)] for r,s in zip(base,shift)]
        return ([x+(y-x)*a for x,y in zip(base[0],shift[0])],base[1],base[2])
    envs=[]
    for g in range(20):
        age=g-onset
        if age<0 or scenario=='stationary': e=base
        elif scenario=='gradual': e=interp((age+1)/4) if age<3 else shift
        elif scenario=='transient': e=shift if age<2 else base
        elif scenario=='recurrent': e=shift if age<4 or age>=7 else base
        else: e=shift
        envs.append(e)
    return n,envs


def profile(w,t):
    return dict(temperature=t,scale=1,operator='reverse') if w=='tsp' else dict(temperature=t,scale=2,multiscale=True)


def temps(w,base): return [bounded(profile(w,base*f),w)['temperature'] for f in (.25,.5,1,2)]


def schedule(w,base,name,age):
    factor=1
    if age is not None:
        if name=='fast-hot': factor=4 if age<2 else 2 if age<4 else 1
        elif name=='mild-hot': factor=2 if age<3 else 1
        elif name=='cool': factor=.5 if age<3 else 1
        else: raise ValueError('unknown schedule')
    return bounded(profile(w,base*factor),w)


def recheck(w,env,states):
    out=[]; detected=False
    for x,c,b,bc in states:
        nc,nb=value(w,env,x),value(w,env,b)
        detected |= abs(nc-c)>1e-7 or abs(nb-bc)>1e-7
        out.append([x[:],nc,x[:],nc] if nc<nb else [x[:],nc,b[:],nb])
    return out,detected


def phase_policy(w,base,g,age,history):
    grid=temps(w,base)
    if age is not None and age<2:
        return [profile(w,grid[(i+age)%4]) for i in range(4)],'recovery-probe'
    obs={}
    for row in history[-4:]:
        for t,gain in zip(row['temperatures'],row['gains']): obs.setdefault(t,[]).append(gain)
    valid=[t for t,v in obs.items() if len(v)>=2 and st.mean(v)>0]
    anchor=min(valid,key=lambda t:(-st.mean(obs[t]),t)) if valid else base
    ts=[anchor]*4; reason='exploit'
    if len(history)>=2 and all(r['champion_gain']<.005 for r in history[-2:]):
        ts[g%4]=grid[g%4]; reason='stagnation-probe'
    return [profile(w,t) for t in ts],reason


def run(w,seed,scenario,arm,base,sched='fast-hot',pool=None):
    start=time.perf_counter(); n,envs=environments(w,seed,scenario)
    states=[]; evaluations=0; copies=0; rows=[]; history=[]; genomes=[profile(w,base) for _ in range(4)]; last=None
    for i in range(4):
        x=initial(w,n,random.Random(seed*100+i)); c=value(w,envs[0],x)
        states.append([x,c,x[:],c]); evaluations+=1
    for g,env in enumerate(envs):
        actual=g>0 and env!=envs[g-1]; detected=False
        if g:
            states,detected=recheck(w,env,states); evaluations+=8
        if detected: last=g; history=[]; genomes=[profile(w,base) for _ in range(4)]
        age=None if last is None else g-last
        if arm=='scheduled-inherit': genomes=[schedule(w,base,sched,age) for _ in range(4)]; reason='schedule'
        elif arm.startswith('phase-'): genomes,reason=phase_policy(w,base,g,age,history)
        elif arm.startswith('fixed-'): genomes=[profile(w,base) for _ in range(4)]; reason='fixed'
        else: reason='refined'
        sources=[s[3] for s in states]
        tasks=[(w,env,s,q,seed*100000+g*4+i+1000) for i,(s,q) in enumerate(zip(states,genomes))]
        states=list(pool.map(advance,tasks)) if pool else list(map(advance,tasks)); evaluations+=600
        rank=sorted(range(4),key=lambda i:(states[i][3],i)); best=states[rank[0]][3]
        gains=[max(0.,(b-s[3])/max(abs(b),1e-12)) for b,s in zip(sources,states)]
        champion_gain=max(0.,(min(sources)-best)/max(abs(min(sources)),1e-12))
        scale=sum(map(sum,env))/(n-1) if w=='tsp' else n*10
        row=dict(generation=g+1,actual_change=actual,detected=detected,best=best,normalized=best/scale,evaluations=evaluations,temperatures=[q['temperature'] for q in genomes],gains=gains,champion_gain=champion_gain,reason=reason,candidates=[dict(genome=q.copy(),best_cost=s[3]) for q,s in zip(genomes,states)],copied=False)
        if arm=='refined-inherit':
            next_genomes,trace=plan(genomes,[{'best_cost':s[3]} for s in states],sources,history,w,True); row['local_policy']=trace; genomes=next_genomes
        history.append(row); rows.append(row)
        if g<19:
            donor,loser=rank[0],rank[-1]
            advantage=(states[loser][3]-best)/max(abs(states[loser][3]),1e-12)
            copy=arm.endswith('inherit') or (arm=='phase-selective' and advantage>.02 and (detected or gains[loser]<.005))
            if copy:
                x,c,b,bc=states[donor]; states[loser]=[x[:],c,b[:],bc]; copies+=1; row['copied']=True
    if evaluations!=12156: raise RuntimeError('budget mismatch')
    after=[st.mean(r['normalized'] for r in rows[i:i+3]) for i,r in enumerate(rows) if r['actual_change']]
    return dict(seed=seed,workload=w,scenario=scenario,arm=arm,base=base,schedule=sched,evaluations=evaluations,copies=copies,primary=st.mean(r['normalized'] for r in rows[7:]),final=rows[-1]['best'],postchange=st.mean(after) if after else None,tp=sum(r['actual_change'] and r['detected'] for r in rows),fp=sum(not r['actual_change'] and r['detected'] for r in rows),fn=sum(r['actual_change'] and not r['detected'] for r in rows),history=rows,seconds=time.perf_counter()-start)


def batch(w,seeds,arm,base,sched='fast-hot'):
    return [run(w,s,SCENARIOS[i%5],arm,base,sched) for i,s in enumerate(seeds)]


def choose(rows,key): return min(rows,key=lambda r:(r['median'],r['mean'],r[key]))


def score(rows,**kw):
    return dict(**kw,median=st.median(r['primary'] for r in rows),mean=st.mean(r['primary'] for r in rows),runs=[{k:r[k] for k in ('seed','scenario','primary','final','evaluations')} for r in rows])


def tune(w,path):
    if path.exists(): raise ValueError('lock exists')
    profiles=(.25,1,4) if w=='tsp' else (.1,.4,1.6,6.4)
    fixed={arm:[score(batch(w,DEV,arm,t),base=t) for t in profiles] for arm in ARMS[:2]}
    bases={arm:choose(rows,'base')['base'] for arm,rows in fixed.items()}
    schedules=[score(batch(w,DEV,'scheduled-inherit',bases['fixed-inherit'],s),schedule=s) for s in SCHEDULES]
    lock=dict(version=VERSION,workload=w,seeds=DEV,bases=bases,schedule=choose(schedules,'schedule')['schedule'],fixed=fixed,schedules=schedules)
    save(path,lock); print(w,bases,lock['schedule'],flush=True)


def jobs(w,cfg):
    for i,seed in enumerate(HOLD):
        order=list(ARMS); random.Random(seed+918).shuffle(order)
        for arm in order:
            base=cfg['bases']['fixed-continue' if arm.endswith('continue') else 'fixed-inherit']
            yield w,seed,SCENARIOS[i%5],arm,base,cfg['schedule']


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('stage',choices=('tune','holdout','verify')); p.add_argument('--workload',choices=('tsp','rastrigin'),required=True); p.add_argument('--output',type=Path,required=True); p.add_argument('--limit',type=int,default=50); a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True); lock=a.output/f'{a.workload}-lock.json'; path=a.output/f'{a.workload}-{a.stage}.json'
    if a.stage=='tune': tune(a.workload,lock); return
    cfg=json.loads(lock.read_text()); assert cfg['version']==VERSION and cfg['workload']==a.workload and cfg['seeds']==list(DEV)
    report=dict(version=VERSION,workload=a.workload,bases=cfg['bases'],schedule=cfg['schedule'],seeds=HOLD,runs=[],status='partial')
    if a.stage=='verify':
        original=json.loads((a.output/f'{a.workload}-holdout.json').read_text()); lookup={(r['seed'],r['arm']):r for r in original['runs']}; checks=[]
        import multiprocessing as mp
        with cf.ProcessPoolExecutor(max_workers=2,mp_context=mp.get_context('spawn')) as pool:
            for job in jobs(a.workload,cfg):
                if job[1] not in HOLD[:5] or job[3] not in ('fixed-inherit','phase-inherit'): continue
                r=run(*job,pool=pool); expect=lookup[r['seed'],r['arm']]
                same={k:v for k,v in r.items() if k!='seconds'}=={k:v for k,v in expect.items() if k!='seconds'}
                checks.append(dict(seed=r['seed'],scenario=r['scenario'],arm=r['arm'],identical=same,final=r['final'],evaluations=r['evaluations'])); save(path,checks)
                if not same: raise RuntimeError('process mismatch')
        print(a.workload,'verified',len(checks),flush=True); return
    if path.exists():
        old=json.loads(path.read_text()); assert all(old[k]==json.loads(json.dumps(report[k])) for k in ('version','workload','bases','schedule','seeds')); report['runs']=old['runs']
    done={(r['seed'],r['arm']) for r in report['runs']}
    count=0
    for seed in HOLD:
        if all((seed,a) in done for a in ARMS): continue
        if count>=a.limit: break
        for job in jobs(a.workload,cfg):
            if job[1]==seed and (seed,job[3]) not in done: report['runs'].append(run(*job))
        count+=1; save(path,report); print(a.workload,seed,flush=True)
    rows=report['runs']
    if len(rows)==350:
        assert len({(r['seed'],r['arm']) for r in rows})==350
        report['comparisons']={f'{b}_vs_{a}':paired(rows,a,b,key='primary') for a,b in [('fixed-inherit','phase-inherit'),('scheduled-inherit','phase-inherit'),('refined-inherit','phase-inherit'),('phase-continue','phase-inherit'),('phase-inherit','phase-selective')]}
        report['status']='completed'; save(path,report); print(a.workload,'completed',len(rows),flush=True)


if __name__=='__main__': main()
