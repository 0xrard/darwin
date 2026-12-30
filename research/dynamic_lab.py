"""Local non-stationary optimization experiment; not a Virtax benchmark."""
import argparse
import concurrent.futures as cf
import json
import math
import multiprocessing as mp
import random
import statistics as stats
import time
from pathlib import Path

POP, GENS, STEPS = 4, 30, 150
DEV = tuple(range(6101, 6131))
HOLD = tuple(range(7101, 7151))
WORKLOADS = ('tsp', 'rastrigin')
PROFILES = ((.1,)*4, (.4,)*4, (1.6,)*4, (6.4,)*4, (.1,.4,1.6,6.4))
ARMS = ('fixed-inherit','fixed-continue','adaptive-inherit','adaptive-continue','scheduled-inherit','restart-inherit','probe-inherit')
VERSION = 'dynamic-v1'


def problem(workload, seed, dynamic=True):
    rng = random.Random(seed + 3317)
    if workload == 'rastrigin':
        n = 20
        centers = [[rng.uniform(-1,1) for _ in range(n)]]
        centers.append([max(-3,min(3,x+rng.choice((-2,2)))) for x in centers[0]])
        centers.append([max(-3,min(3,x+rng.choice((-1.5,1.5)))) for x in centers[1]])
        phases = [(c,a,f) for c,a,f in zip(centers,(10,10,3),(1,1,2))]
        return n, phases if dynamic else [phases[0]]*3, [n*10]*3
    if workload != 'tsp': raise ValueError('unknown workload')
    n = 45
    cities = [(rng.randrange(1000),rng.randrange(1000)) for _ in range(n)]
    base = [[round(math.hypot(x-u,y-v)) for u,v in cities] for x,y in cities]
    phases = [base]
    for factor, fraction in [(4,.15),(3,.25)]:
        matrix = [r[:] for r in base]
        for i in range(n):
            for j in range(i):
                if rng.random()<fraction: matrix[i][j]=matrix[j][i]=base[i][j]*factor
        phases.append(matrix)
    if not dynamic: phases = [base]*3
    scales = [sum(map(sum,m))/(n-1) for m in phases]
    return n, phases, scales


def value(workload, env, x):
    if workload == 'tsp': return sum(env[a][b] for a,b in zip(x,x[1:]+x[:1]))
    center, amp, freq = env
    return sum(term(v,c,amp,freq) for v,c in zip(x,center))


def term(v,c,a,f):
    d=v-c
    return d*d+a*(1-math.cos(2*math.pi*f*d))


def initial(workload, n, rng):
    if workload == 'tsp': return rng.sample(range(n),n)
    return [rng.uniform(-5.12,5.12) for _ in range(n)]


def revalidate(workload, env, state, fresh, n, seed):
    # Both arms use exactly two objective evaluations at each change.
    rng=random.Random(seed)
    x,b = (initial(workload,n,rng),initial(workload,n,rng)) if fresh else (state[0][:],state[2][:])
    c,bc = value(workload,env,x),value(workload,env,b)
    if c<bc: b,bc=x[:],c
    return x,c,b,bc


def advance(task):
    workload,env,state,temp,seed,steps = task
    rng=random.Random(seed)
    x,c,b,bc=state; x=x[:]; b=b[:]; n=len(x)
    for i in range(steps):
        t=max(.001,temp*.995**i)
        if workload=='tsp':
            # Symmetric integer edge costs: exact two-edge reversal delta.
            a,z=sorted(rng.sample(range(n),2))
            if a==0 and z==n-1: delta=0
            else:
                u,v,w,y=x[a-1],x[a],x[z],x[(z+1)%n]
                delta=env[u][w]+env[v][y]-env[u][v]-env[w][y]
            if delta<=0 or rng.random()<math.exp(-delta/(t*100)):
                x[a:z+1]=reversed(x[a:z+1]); c+=delta
        else:
            center,amp,freq=env
            j=rng.randrange(n); old=x[j]
            sigma=min(2.,max(.02,math.sqrt(t)*.25)*rng.choice((.25,1.,1.,4.)))
            new=max(-5.12,min(5.12,old+rng.gauss(0,sigma)))
            delta=term(new,center[j],amp,freq)-term(old,center[j],amp,freq)
            if delta<=0 or rng.random()<math.exp(-delta/t): x[j]=new; c+=delta
        if c<bc: b,bc=x[:],c
    return x,c,b,bc


def run(workload, seed, arm, profile, dynamic=True, pool=None):
    start=time.perf_counter(); n,envs,scales=problem(workload,seed,dynamic)
    states=[]; evaluations=0; rows=[]; scores=[]; changes=0; inheritance=0
    for i in range(POP):
        x=initial(workload,n,random.Random(seed*100+i)); c=value(workload,envs[0],x)
        states.append((x,c,x[:],c)); evaluations+=1
    temperatures=list(profile)
    for g in range(GENS):
        phase=g//10; env=envs[phase]
        if g in (10,20):
            states=[revalidate(workload,env,s,arm=='restart-inherit',n,seed*100000+g*POP+i) for i,s in enumerate(states)]
            evaluations+=2*POP; scores=[]; temperatures=list(profile)
        if arm.startswith('adaptive') and scores:
            # A fixed exploration slot probes one temperature each round.
            # Exploit the strongest mean source-relative gain over 4 rounds.
            obs={t:[] for t in (.1,.4,1.6,6.4)}
            for r in scores[-4:]:
                for t,gain in r: obs[t].append(gain)
            ranked=sorted(obs,key=lambda t:(-stats.mean(obs[t]) if obs[t] else 0,t))
            temps=[ranked[0]]*POP; temps[g%POP]=(.1,.4,1.6,6.4)[g%4]
        elif arm=='probe-inherit' and scores:
            temps=list(profile); temps[g%POP]=(.1,.4,1.6,6.4)[g%4]
        elif arm=='scheduled-inherit':
            # Predeclared high-to-low schedule, reset at phase boundaries.
            temps=[6.4 if g%10<2 else 1.6 if g%10<5 else .4 if g%10<8 else .1]*POP
        else: temps=list(profile)
        changes+=sum(a!=b for a,b in zip(temperatures,temps)); temperatures=temps
        before=[s[3] for s in states]
        tasks=[(workload,env,s,t,seed*100000+g*POP+i+1000,STEPS) for i,(s,t) in enumerate(zip(states,temps))]
        states=list(pool.map(advance,tasks)) if pool else list(map(advance,tasks))
        evaluations+=POP*STEPS
        gains=[max(0.,(b-s[3])/max(abs(b),1e-12)) for b,s in zip(before,states)]
        scores.append(list(zip(temps,gains)))
        rank=sorted(range(POP),key=lambda i:(states[i][3],i))
        best=states[rank[0]][3]
        rows.append(dict(generation=g+1,phase=phase,best=best,normalized=best/scales[phase],evaluations=evaluations,temperatures=temps,gains=gains))
        if g<GENS-1 and arm.endswith('inherit'):
            x,c,b,bc=states[rank[0]]; states[rank[-1]]=(x[:],c,b[:],bc); inheritance+=1
    expected=POP+2*2*POP+GENS*POP*STEPS
    if evaluations!=expected: raise RuntimeError('budget mismatch')
    return dict(seed=seed,workload=workload,arm=arm,profile=profile,dynamic=dynamic,evaluations=evaluations,inheritance=inheritance,parameter_changes=changes,final=rows[-1]['best'],postshift=stats.mean(r['normalized'] for r in rows[10:]),phase_means=[stats.mean(r['normalized'] for r in rows[i:i+10]) for i in (0,10,20)],history=rows,seconds=time.perf_counter()-start)


def tune(workload, seeds):
    candidates=[]
    for profile in PROFILES:
        rows=[run(workload,s,'fixed-inherit',profile) for s in seeds]
        candidates.append(dict(profile=profile,mean=stats.mean(r['postshift'] for r in rows),median=stats.median(r['postshift'] for r in rows),runs=[dict(seed=r['seed'],postshift=r['postshift'],final=r['final'],evaluations=r['evaluations']) for r in rows]))
    best=min(candidates,key=lambda x:(x['median'],x['mean'],x['profile']))
    # Shared phase-specific recovery target, locked using tuned development median end-phase quality.
    refs=[run(workload,s,'fixed-inherit',best['profile']) for s in seeds]
    targets=[stats.median(r['history'][g]['normalized'] for r in refs) for g in (19,29)]
    return dict(profile=best['profile'],targets=targets,candidates=candidates)


def paired(rows,base,target,key='postshift'):
    by={(r['seed'],r['arm']):r[key] for r in rows}
    seeds=sorted({s for s,a in by}); diffs=[by[s,base]-by[s,target] for s in seeds]
    rng=random.Random(1701)
    boot=sorted(stats.median(rng.choices(diffs,k=len(diffs))) for _ in range(4000))
    return dict(n=len(diffs),median_difference=stats.median(diffs),mean_difference=stats.mean(diffs),ci95=[boot[100],boot[3899]],wins=sum(x>1e-10 for x in diffs),ties=sum(abs(x)<=1e-10 for x in diffs),losses=sum(x< -1e-10 for x in diffs))


def recovery(row,targets):
    return [next((i+1 for i,r in enumerate(row['history'][g:g+10]) if r['normalized']<=target),None) for g,target in zip((10,20),targets)]


def save(path,obj):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)); tmp.replace(path)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('stage',choices=('tune','holdout','verify','static')); p.add_argument('--output',type=Path,required=True); p.add_argument('--workload',choices=WORKLOADS,required=True); a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True); lock=a.output/f'{a.workload}-lock.json'
    if a.stage=='tune':
        if lock.exists(): p.error('lock already exists; use a fresh directory for a new experiment')
        result=tune(a.workload,DEV); save(lock,dict(version=VERSION,workload=a.workload,seeds=DEV,**result)); print(a.workload,result['profile'],result['targets']); return
    config=json.loads(lock.read_text())
    if config['version']!=VERSION or config['workload']!=a.workload or tuple(config['seeds'])!=DEV: p.error('invalid lock')
    profile=config['profile']; targets=config['targets']; path=a.output/f'{a.workload}-{a.stage}.json'
    if a.stage=='verify':
        ref=json.loads((a.output/f'{a.workload}-holdout.json').read_text()); lookup={(r['seed'],r['arm']):r for r in ref['runs']}; checks=[]
        with cf.ProcessPoolExecutor(max_workers=2,mp_context=mp.get_context('spawn')) as pool:
            for seed in HOLD[:5]:
                for arm in ('fixed-inherit','adaptive-inherit'):
                    row=run(a.workload,seed,arm,profile,pool=pool); expected=lookup[seed,arm]
                    same={k:v for k,v in row.items() if k!='seconds'}=={k:v for k,v in expected.items() if k not in ('seconds','recovery')}
                    checks.append(dict(seed=seed,arm=arm,identical=same,seconds=row['seconds'])); save(path,checks)
                    if not same: raise RuntimeError('subprocess mismatch')
        print(a.workload,'subprocess',len(checks)); return
    seeds=HOLD if a.stage=='holdout' else HOLD[:10]; dynamic=a.stage=='holdout'
    report=dict(version=VERSION,workload=a.workload,stage=a.stage,profile=profile,targets=targets,seeds=seeds,runs=[],status='partial')
    if path.exists():
        old=json.loads(path.read_text())
        if any(old[k]!=json.loads(json.dumps(report[k])) for k in ('version','workload','stage','profile','targets','seeds')): p.error('resume mismatch')
        report['runs']=old['runs']
    done={(r['seed'],r['arm']) for r in report['runs']}
    for seed in seeds:
        order=list(ARMS); random.Random(seed+918).shuffle(order)
        for arm in order:
            if (seed,arm) in done: continue
            row=run(a.workload,seed,arm,profile,dynamic); row['recovery']=recovery(row,targets); report['runs'].append(row)
        save(path,report); print(a.workload,a.stage,seed,flush=True)
    report['status']='completed'; report['comparisons']={f'{b}_vs_{a}':paired(report['runs'],a,b) for a,b in [('fixed-inherit','adaptive-inherit'),('fixed-continue','adaptive-continue'),('adaptive-continue','adaptive-inherit'),('scheduled-inherit','adaptive-inherit'),('restart-inherit','adaptive-inherit'),('probe-inherit','adaptive-inherit')]}
    save(path,report)


if __name__=='__main__': main()
