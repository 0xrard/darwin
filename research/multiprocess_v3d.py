"""Local variable-worker planner: sampled PSS, not enforcement."""
import argparse
import itertools
import json
import math
import multiprocessing as mp
import random
import statistics as st
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from shard_resource import METHODS, POLICIES, worker, sample
from shard_benchmark import receive, dispose, cpu_seconds

VERSION = 'multiprocess-v3d'


def design(stage):
    if stage == 'calibration':
        values = itertools.product((2,4),(1000,5000),(128,512)); start=22101
    elif stage == 'holdout':
        values = [(2,2000,256),(3,2000,256),(4,2000,256),(3,3500,384),(2,3500,384),(4,3500,384),(3,1000,512),(3,5000,128)]; start=22201
    else:
        raise ValueError('unknown stage')
    return [dict(seed=start+i,workers=n,docs=d,warm=w,steps=1000) for i,(n,d,w) in enumerate(values)]


def arm(c,m):
    start=time.perf_counter(); cpu=cpu_seconds(); peers=[]; ctx=mp.get_context('spawn')
    try:
        for i in range(c['workers']):
            rx,tx=ctx.Pipe(); p=ctx.Process(target=worker,args=(tx,c['seed']*100+i,c['docs'],c['warm'],m))
            try: p.start()
            except BaseException:
                rx.close(); tx.close(); raise
            tx.close(); peers.append((p,rx))
        ready=[receive(conn) for _,conn in peers]; prepare=time.perf_counter()-start
        results={}; phases={}
        for policy in POLICIES:
            t=time.perf_counter()
            for _,conn in peers: conn.send((policy,c['steps']))
            results[policy]=[receive(conn) for _,conn in peers]
            phases[policy]=time.perf_counter()-t
        for _,conn in peers: conn.send(None)
        for p,_ in peers:
            p.join(5)
            if p.exitcode!=0: raise RuntimeError('worker shutdown failed')
    finally:
        for p,conn in peers: conn.close(); dispose(p)
    return dict(results=results,prepare_seconds=prepare,phase_seconds=phases,checkpoint_bytes=sum(r['checkpoint_bytes'] for r in ready),wall_seconds=time.perf_counter()-start,cpu_seconds=cpu_seconds()-cpu)


def run(c,m,sampling):
    cmd=[sys.executable,'-S',__file__,'--arm',m,'--config',json.dumps(c)]
    start=time.perf_counter(); samples=[]
    with tempfile.TemporaryFile(mode='w+t') as stdout,tempfile.TemporaryFile(mode='w+t') as stderr:
        p=subprocess.Popen(cmd,stdout=stdout,stderr=stderr,start_new_session=True)
        try:
            while p.poll() is None:
                if time.perf_counter()-start>90: raise TimeoutError('arm timeout')
                if sampling:
                    t=time.perf_counter(); row=sample(p.pid); row.update(seconds=t-start,read_seconds=time.perf_counter()-t)
                    if row['pids']: samples.append(row)
                    time.sleep(max(0,.01-(time.perf_counter()-t)))
                else: time.sleep(.005)
        finally:
            if p.poll() is None:
                import os,signal
                os.killpg(p.pid,signal.SIGKILL); p.wait()
        stdout.seek(0); stderr.seek(0)
        if p.returncode: raise RuntimeError(stderr.read()[-2000:])
        row=json.load(stdout)
    if sampling:
        complete=[s for s in samples if s['complete']]
        minimum=c['workers']+2+(m=='fork')
        if not complete or max(len(s['pids']) for s in complete)<minimum: raise RuntimeError('incomplete PID tree')
        row.update(samples=samples,pss_mib=max(s['Pss'] for s in complete)/1024,max_processes=max(len(s['pids']) for s in complete))
    return row


def measure(c):
    order=[(m,k) for m in METHODS for k in ('timing1','timing2','memory')]
    random.Random(c['seed']).shuffle(order); rows={m:{} for m in METHODS}; ref=None
    for m,k in order:
        r=run(c,m,k=='memory')
        if ref is None: ref=r['results']
        if r['results']!=ref: raise RuntimeError('state mismatch')
        rows[m][k]=r
    if len({tuple(r['ledger'] for r in ref[p]) for p in POLICIES})!=1: raise RuntimeError('query ledgers differ')
    return dict(config=c,methods=rows,order=order,equivalent=True)


def features(c,aware):
    n,d,w=c['workers'],c['docs'],c['warm']
    if not 2<=n<=4 or not 1000<=d<=5000 or not 128<=w<=512 or c['steps']!=1000: raise ValueError('outside domain')
    return [1.,n/4,n*d/20000,n*w/2048] if aware else [1.,d/5000,w/512]


def fit(x,y):
    beta=[0.]*len(x[0]); residual=y[:]
    for _ in range(400):
        for j in range(len(beta)):
            col=[r[j] for r in x]; old=beta[j]
            new=max(0.,sum(v*(e+v*old) for v,e in zip(col,residual))/(sum(v*v for v in col)+.001))
            residual=[e+v*(old-new) for e,v in zip(residual,col)]; beta[j]=new
    return beta


def dot(a,b): return sum(v*w for v,w in zip(a,b))


def actual(row):
    return {m:dict(pss=r['memory']['pss_mib'],wall=st.median(r[k]['wall_seconds'] for k in ('timing1','timing2')),cpu=st.median(r[k]['cpu_seconds'] for k in ('timing1','timing2'))) for m,r in row['methods'].items()}


def calibrate(rows,aware):
    x=[features(r['config'],aware) for r in rows]; result={}
    for m in METHODS:
        a=[actual(r)[m] for r in rows]; y=[v['pss'] for v in a]; b=fit(x,y)
        result[m]=dict(pss=b,wall=fit(x,[v['wall'] for v in a]),margin=max(0.,max(v-dot(b,z) for v,z in zip(y,x)))+2.)
    return result


def predict(c,model,aware):
    x=features(c,aware)
    if set(model)!=set(METHODS): raise ValueError('invalid model')
    out={}
    for m,v in model.items():
        if any(len(v[k])!=len(x) or any(not math.isfinite(a) or a<0 for a in v[k]) for k in ('pss','wall')) or not math.isfinite(v['margin']) or v['margin']<0: raise ValueError('invalid model')
        p=dot(v['pss'],x); out[m]=dict(pss=p,upper=p+v['margin'],wall=dot(v['wall'],x))
    return out


def choose(p,budget,guard=True):
    if not math.isfinite(budget) or budget<0: raise ValueError('invalid budget')
    allowed=[m for m in METHODS if p[m]['upper' if guard else 'pss']<=budget]
    return min(allowed,key=lambda m:p[m]['wall']) if allowed else None


def assess(rows,lock):
    cases=[]; coverage={'aware':0,'blind':0}; timing=[]
    for row in rows:
        c=row['config']; a=actual(row); p=predict(c,lock['aware'],True); b=predict(c,lock['blind'],False)
        for label,pred in [('aware',p),('blind',b)]: coverage[label]+=sum(a[m]['pss']<=pred[m]['upper'] for m in METHODS)
        best=min(METHODS,key=lambda m:a[m]['wall']); timing.append(dict(seed=c['seed'],oracle=best,choices={k:min(METHODS,key=lambda m:r[m]['wall']) for k,r in [('aware',p),('blind',b)]}))
        budgets=[max(0,math.floor(min(v['pss'] for v in p.values())-2)),math.ceil(st.median(v['pss'] for v in p.values())),math.ceil(max(v['upper'] for v in p.values())+2)]
        for level,budget in zip(('tight','middle','loose'),budgets):
            allowed=[m for m in METHODS if a[m]['pss']<=budget]; oracle=min(allowed,key=lambda m:a[m]['wall']) if allowed else None
            choices=dict(aware=choose(p,budget),point=choose(p,budget,False),blind=choose(b,budget),fixed=lock['fixed']); policies={}
            for k,m in choices.items():
                bad=m is not None and a[m]['pss']>budget
                policies[k]=dict(choice=m,violation=bad,false_abstain=m is None and oracle is not None,correct_abstain=m is None and oracle is None,regret=a[m]['wall']/a[oracle]['wall']-1 if m and oracle and not bad else None)
            cases.append(dict(config=c,level=level,budget=budget,actual=a,prediction=p,blind_prediction=b,oracle=oracle,policies=policies))
    totals={}; feasible=sum(r['oracle'] is not None for r in cases)
    for k in ('aware','point','blind','fixed'):
        v=[r['policies'][k] for r in cases]; regret=[r['regret'] for r in v if r['regret'] is not None]
        totals[k]=dict(executed=sum(r['choice'] is not None for r in v),violations=sum(r['violation'] for r in v),false_abstentions=sum(r['false_abstain'] for r in v),correct_abstentions=sum(r['correct_abstain'] for r in v),safe=len(regret),median=st.median(regret) if regret else None,mean=st.mean(regret) if regret else None,maximum=max(regret) if regret else None)
    g=totals['aware']; eq=all(r['equivalent'] for r in rows)
    gate=eq and g['violations']==0 and feasible>0 and g['false_abstentions']/feasible<=.2 and g['median'] is not None and g['median']<=.1
    return dict(cases=cases,totals=totals,feasible=feasible,coverage=coverage,timing=timing,equivalent=eq,gate=gate)


def save(path,data):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(data,indent=2,allow_nan=False)); tmp.replace(path)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--stage',choices=('calibration','holdout')); p.add_argument('--output',type=Path); p.add_argument('--arm',choices=METHODS); p.add_argument('--config',type=json.loads); p.add_argument('--limit',type=int,default=100); a=p.parse_args()
    if a.arm: print(json.dumps(arm(a.config,a.arm))); return
    if not a.stage or a.output is None: p.error('--stage and --output required')
    a.output.mkdir(parents=True,exist_ok=True); path=a.output/f'{a.stage}.json'; lock=a.output/'model.json'; configs=design(a.stage)
    report=dict(version=VERSION,design=configs,rows=[],status='partial',python=sys.version)
    if path.exists():
        report=json.loads(path.read_text())
        if report['version']!=VERSION or report['design']!=configs: p.error('resume mismatch')
    if a.stage=='holdout':
        frozen=json.loads(lock.read_text())
        if frozen['version']!=VERSION or frozen['seeds']!=[c['seed'] for c in design('calibration')]: p.error('invalid lock')
    done={r['config']['seed'] for r in report['rows']}
    for c in [c for c in configs if c['seed'] not in done][:a.limit]:
        report['rows'].append(measure(c)); save(path,report); print(a.stage,c['seed'],flush=True)
    if len(report['rows'])==len(configs):
        report['status']='completed'
        if a.stage=='calibration' and not lock.exists():
            rows=report['rows']; save(lock,dict(version=VERSION,seeds=[c['seed'] for c in configs],aware=calibrate(rows,True),blind=calibrate(rows,False),fixed=min(METHODS,key=lambda m:st.mean(actual(r)[m]['wall'] for r in rows))))
        if a.stage=='holdout':
            report['assessment']=assess(report['rows'],frozen); print(json.dumps({k:v for k,v in report['assessment'].items() if k!='cases'},indent=2),flush=True)
        save(path,report)


if __name__=='__main__': main()
