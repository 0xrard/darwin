"""Dynamic refined controller comparison: local JSON worker, never Virtax."""
import argparse
import concurrent.futures as cf
import json
import math
import random
import statistics as stats
import subprocess
import sys
import time
from pathlib import Path

from dynamic_lab import initial, paired, problem, revalidate, save, term, value

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime'
sys.path.insert(0, str(RUNTIME))
from local_intelligence import plan  # noqa: E402

POP, GENS, STEPS = 4, 20, 150
DEV = tuple(range(8101, 8131))
HOLD = tuple(range(9101, 9151))
ARMS = ('refined-inherit', 'refined-adaptive')
VERSION = 'dynamic-refined-v2'


def profiles(workload):
    if workload == 'tsp':
        return [dict(temperature=t, scale=s, operator=o)
                for t in (.25, 1., 4.) for s in (.25, 1.)
                for o in ('reverse', 'swap', 'relocate')]
    return [dict(temperature=t, scale=s, multiscale=True)
            for t in (.1, .4, 1.6, 6.4) for s in (.5, 1., 2.)]


def advance(task):
    workload, env, state, genome, seed = task
    rng = random.Random(seed)
    x, c, b, bc = state
    x, b = x[:], b[:]
    n = len(x)
    for i in range(STEPS):
        t = max(.001, genome['temperature'] * .995**i)
        if workload == 'tsp':
            if genome['scale'] == 1:
                a, z = sorted(rng.sample(range(n), 2))
            else:
                a = rng.randrange(n-1)
                z = rng.randint(a+1, min(n-1, a+max(1, int(n*genome['scale']))))
            op = genome['operator']
            if op == 'reverse':
                if a == 0 and z == n-1:
                    delta = 0
                else:
                    u, v, w, y = x[a-1], x[a], x[z], x[(z+1)%n]
                    delta = env[u][w]+env[v][y]-env[u][v]-env[w][y]
                if delta <= 0 or rng.random() < math.exp(-delta/(t*100)):
                    x[a:z+1] = reversed(x[a:z+1]); c += delta
            else:
                y = x[:]
                if op == 'swap':
                    y[a], y[z] = y[z], y[a]
                elif op == 'relocate':
                    y.insert(z, y.pop(a))
                else:
                    raise ValueError('unknown operator')
                new = value(workload, env, y)
                delta = new-c
                if delta <= 0 or rng.random() < math.exp(-delta/(t*100)):
                    x, c = y, new
        else:
            center, amp, freq = env
            j = rng.randrange(n); old = x[j]
            sigma = min(2., max(.02, math.sqrt(t)*.25)*rng.choice((.25,1.,1.,4.))*genome['scale'])
            new = max(-5.12, min(5.12, old+rng.gauss(0,sigma)))
            delta = term(new,center[j],amp,freq)-term(old,center[j],amp,freq)
            if delta <= 0 or rng.random() < math.exp(-delta/t):
                x[j] = new; c += delta
        if c < bc:
            b, bc = x[:], c
    return [x,c,b,bc]


def worker(task):
    """Same JSON worker entry point as legacy, with explicit dynamic flag."""
    p = subprocess.run([sys.executable, '-S', str(RUNTIME/'worker.py'), '--dynamic-slice'],
                       input=json.dumps(task, allow_nan=False), text=True,
                       capture_output=True, timeout=120)
    if p.returncode:
        raise RuntimeError(f'dynamic worker failed: {p.stderr[-1200:]}')
    return json.loads(p.stdout)


def run(workload, seed, arm, profile, pool=None):
    if arm not in ARMS or profile not in profiles(workload):
        raise ValueError('unknown arm or untuned profile')
    start = time.perf_counter(); n, envs, scales = problem(workload, seed)
    states=[]; genomes=[dict(profile) for _ in range(POP)]
    history=[]; phase_history=[]; sources=[None]*POP
    evaluations=0; changes=0
    for i in range(POP):
        x=initial(workload,n,random.Random(seed*100+i)); c=value(workload,envs[0],x)
        states.append([x,c,x[:],c]); evaluations+=1
    for g in range(GENS):
        phase=g//10; env=envs[phase]
        if g==10:
            states=[revalidate(workload,env,s,False,n,seed*100000+g*POP+i) for i,s in enumerate(states)]
            evaluations+=2*POP; phase_history=[]; sources=[s[3] for s in states]
            genomes=[dict(profile) for _ in range(POP)]
        tasks=[(workload,env,s,genome,seed*100000+g*POP+i+1000) for i,(s,genome) in enumerate(zip(states,genomes))]
        states=list(pool.map(worker,tasks)) if pool else list(map(advance,tasks))
        evaluations+=POP*STEPS
        rank=sorted(range(POP),key=lambda i:(states[i][3],i)); best=states[rank[0]][3]
        next_genomes,trace=plan(genomes,[{'best_cost':s[3]} for s in states],sources,phase_history,workload,arm=='refined-adaptive')
        record=dict(generation=g+1,phase=phase,best=best,normalized=best/scales[phase],evaluations=evaluations,
                    candidates=[dict(genome=dict(q),best_cost=s[3]) for q,s in zip(genomes,states)],local_policy=trace)
        history.append(record); phase_history.append(record)
        if g<GENS-1:
            sources=[s[3] for s in states]
            x,c,b,bc=states[rank[0]]; states[rank[-1]]=[x[:],c,b[:],bc]; sources[rank[-1]]=bc
            changes+=sum(a!=b for a,b in zip(genomes,next_genomes)); genomes=next_genomes
    if evaluations!=12012: raise RuntimeError('evaluation budget mismatch')
    return dict(seed=seed,workload=workload,arm=arm,profile=profile,evaluations=evaluations,
                parameter_changes=changes,final=history[-1]['best'],
                postshift=stats.mean(r['normalized'] for r in history[10:]),history=history,
                seconds=time.perf_counter()-start)


def tune(workload, output):
    """Only development seeds; persist each completed profile."""
    if output.exists():
        data=json.loads(output.read_text())
        if data['version']!=VERSION or data['workload']!=workload or data['seeds']!=list(DEV): raise ValueError('tuning resume mismatch')
        if data.get('status')=='locked': raise ValueError('profile already locked')
    else:
        data=dict(version=VERSION,workload=workload,seeds=DEV,candidates=[],status='partial')
    for profile in profiles(workload):
        if any(x['profile']==profile for x in data['candidates']): continue
        rows=[run(workload,s,'refined-inherit',profile) for s in DEV]
        data['candidates'].append(dict(profile=profile,median=stats.median(r['postshift'] for r in rows),mean=stats.mean(r['postshift'] for r in rows),runs=[{k:r[k] for k in ('seed','postshift','final','evaluations')} for r in rows]))
        save(output,data); print(workload,'tune',profile,flush=True)
    chosen=min(data['candidates'],key=lambda r:(r['median'],r['mean'],json.dumps(r['profile'],sort_keys=True)))
    data.update(status='locked',profile=chosen['profile']); save(output,data)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=('tune','holdout','verify'))
    p.add_argument('--workload',choices=('tsp','rastrigin'),required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--workers',type=int,choices=(2,),default=2)
    a=p.parse_args(argv); a.output.mkdir(parents=True,exist_ok=True)
    lock=a.output/f'{a.workload}-lock.json'
    if a.stage=='tune': tune(a.workload,lock); return
    cfg=json.loads(lock.read_text())
    if cfg['version']!=VERSION or cfg['workload']!=a.workload or cfg['seeds']!=list(DEV) or cfg['status']!='locked': p.error('invalid tuning lock')
    profile=cfg['profile']; path=a.output/f'{a.workload}-{a.stage}.json'
    if a.stage=='verify':
        ref=json.loads((a.output/f'{a.workload}-holdout.json').read_text())
        if ref['status']!='completed' or ref['profile']!=profile: p.error('holdout not complete or profile mismatch')
        lookup={(r['seed'],r['arm']):r for r in ref['runs']}; checks=[]
        with cf.ThreadPoolExecutor(max_workers=a.workers) as pool:
            for seed in HOLD[:5]:
                for arm in ARMS:
                    row=run(a.workload,seed,arm,profile,pool=pool); expected=lookup[seed,arm]
                    same={k:v for k,v in row.items() if k!='seconds'}=={k:v for k,v in expected.items() if k!='seconds'}
                    checks.append(dict(seed=seed,arm=arm,identical=same,model_final=expected['final'],worker_final=row['final'],evaluations=row['evaluations'],seconds=row['seconds']))
                    save(path,checks); print(a.workload,'verify',seed,arm,same,flush=True)
                    if not same: raise RuntimeError('worker mismatch')
        return
    report=dict(version=VERSION,workload=a.workload,profile=profile,seeds=HOLD,runs=[],status='partial')
    if path.exists():
        old=json.loads(path.read_text())
        if any(old[k]!=json.loads(json.dumps(report[k])) for k in ('version','workload','profile','seeds')): p.error('holdout resume mismatch')
        report['runs']=old['runs']
    done={(r['seed'],r['arm']) for r in report['runs']}
    for seed in HOLD:
        order=list(ARMS); random.Random(seed+918).shuffle(order)
        for arm in order:
            if (seed,arm) not in done: report['runs'].append(run(a.workload,seed,arm,profile))
        save(path,report); print(a.workload,'holdout',seed,flush=True)
    if len(report['runs'])!=len(HOLD)*len(ARMS) or len({(r['seed'],r['arm']) for r in report['runs']})!=len(report['runs']): raise RuntimeError('invalid holdout rows')
    report['summary']={arm:{metric:dict(mean=stats.mean(r[metric] for r in report['runs'] if r['arm']==arm),median=stats.median(r[metric] for r in report['runs'] if r['arm']==arm)) for metric in ('postshift','final')} for arm in ARMS}
    report['comparisons']={metric:paired(report['runs'],*ARMS,key=metric) for metric in ('postshift','final')}
    report['status']='completed'; save(path,report)


if __name__=='__main__': main()
