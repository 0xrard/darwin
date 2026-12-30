"""Combined local planner. Sampled barrier PSS, not hard memory enforcement."""
import argparse
import itertools
import json
import math
import multiprocessing as mp
import random
import statistics as st
import subprocess
import sys
import time
from pathlib import Path
from shard_benchmark import State, evaluate, receive, dispose, cpu_seconds
from shard_resource import sample

METHODS = ('replay', 'shared', 'child-replay', 'fork')
POLICIES = ('fifo', 'lru', 'no-cache')
VERSION = 'combined-v4'


def design(stage):
    if stage == 'calibration':
        return [dict(seed=23101+i, workers=n, docs=d, warm=w, steps=s, isolation=bool(i%2), prefix=[0,0,1,1,2,2], stream=[0,0,1,1,2,2], level='loose') for i,(n,d,w,s) in enumerate(itertools.product((2,4),(128,768),(16,128),(32,128)))]
    if stage != 'holdout':
        raise ValueError('unknown stage')
    patterns=[([0]*6,[0]*6), (list(range(6)),list(range(6))), ([0,0,1,1,2,2],[0,1,2,2,2,2]), (list(range(6)),[0]*6), ([0]*6,list(range(6)))]
    out=[]
    for i in range(50):
        rng=random.Random(23201+i); a,b=patterns[i%5]
        out.append(dict(seed=23201+i,workers=rng.choice((2,3,4)),docs=rng.choice((256,448,640)),warm=rng.choice((32,64,96)),steps=rng.choice((48,80,112)),isolation=bool(i%2),prefix=a,stream=b,level=('tight','middle','loose')[i%3]))
    return out


def features(c):
    n,d,w,s=(c[k] for k in ('workers','docs','warm','steps'))
    if not (2<=n<=4 and 128<=d<=768 and 16<=w<=128 and 32<=s<=128):
        raise ValueError('outside calibration domain')
    return [1.,n/4,n*d/3072,n*w/512,n*s/512]


def eligible(c):
    return METHODS[2:] if c['isolation'] else METHODS


def fit(x,y):
    beta=[0.]*len(x[0]); res=y[:]
    for _ in range(400):
        for j in range(len(beta)):
            col=[r[j] for r in x]; old=beta[j]
            new=max(0.,sum(v*(e+v*old) for v,e in zip(col,res))/(sum(v*v for v in col)+.001))
            res=[e+v*(old-new) for e,v in zip(res,col)]; beta[j]=new
    return beta


def dot(a,b): return sum(x*y for x,y in zip(a,b))


def predict(c,model):
    x=features(c); out={}
    if set(model)!=set(METHODS): raise ValueError('invalid model')
    for m,v in model.items():
        if any(len(v[k])!=len(x) or any(not math.isfinite(a) or a<0 for a in v[k]) for k in ('pss','wall','cold','hit')) or not math.isfinite(v['margin']) or v['margin']<0: raise ValueError('invalid model')
        out[m]={k:dot(v[k],x) for k in ('pss','wall','cold','hit')}; out[m]['upper']=out[m]['pss']+v['margin']
    return out


def admission(c,p):
    a=eligible(c); v=[p[m] for m in a]
    budget={'tight':math.floor(min(r['pss'] for r in v)-2),'middle':math.ceil(st.median(r['pss'] for r in v)),'loose':math.ceil(max(r['upper'] for r in v)+2)}[c['level']]
    guarded=[m for m in a if p[m]['upper']<=budget]; point=[m for m in a if p[m]['pss']<=budget]
    return budget,guarded,point


def decide(p,allowed,history,i,current,changed,last):
    rate=st.mean(history[-5:]); short=st.mean(history[-3:]); lo,hi=(0.,1.) if i<2 or abs(short-rate)>.30 else (max(0.,rate-.35),min(1.,rate+.35))
    h=min(3,6-i)
    def cost(m,q):
        v=p[m]; cold=v['cold']; hit=v['hit'] if m in ('shared','fork') else cold
        first=hit if m==current and not changed else cold
        return first+(h-1)*(q*cold+(1-q)*hit)
    grid=(lo,rate,hi); regret={m:max(cost(m,q)-min(cost(k,q) for k in allowed) for q in grid) for m in allowed}
    best=min(allowed,key=regret.get)
    if current is not None and (i-last<2 or regret[current]-regret[best]<=max(.0005,.1*cost(current,rate))): best=current
    return best,dict(rate=rate,lo=lo,hi=hi,regret=regret)


def child(conn,base,seed,docs,warm,policy,steps):
    try:
        state=base if base is not None else State(seed,docs,warm)
        conn.send(evaluate(state,policy,steps))
        if receive(conn)!= 'release': raise RuntimeError('bad release')
    finally: conn.close()


def worker(conn,c,idx):
    ctx=mp.get_context('fork'); base=payload=previous=current=initial=None
    try:
        while True:
            cmd=receive(conn)
            if cmd is None: break
            m,version,policy=cmd; seed=c['seed']*1000+version*10+idx
            changed=previous!=version or current!=m
            if changed: base=payload=initial=None
            cold=changed or m in ('replay','child-replay')
            if m in ('shared','fork') and base is None:
                base=State(seed,c['docs'],c['warm']); initial=base.signature()
                if m=='shared': payload=base.checkpoint()
            if m in ('fork','child-replay'):
                rx,tx=ctx.Pipe(); proc=ctx.Process(target=child,args=(tx,base if m=='fork' else None,seed,c['docs'],c['warm'],policy,c['steps']))
                try:
                    proc.start(); tx.close(); result=receive(rx)
                    conn.send(dict(result=result,cold=cold,child=proc.pid))
                    if receive(conn)!='release': raise RuntimeError('bad release')
                    rx.send('release'); proc.join(5)
                    if proc.exitcode!=0: raise RuntimeError('child failed')
                finally: rx.close(); tx.close(); dispose(proc)
            else:
                state=base if m=='shared' else State(seed,c['docs'],c['warm'])
                result=evaluate(state,policy,c['steps']); conn.send(dict(result=result,cold=cold,child=None))
                if receive(conn)!='release': raise RuntimeError('bad release')
                if m=='shared': base.reset(payload)
                state=None
            if base is not None and (base.signature()!=initial or result['initial']!=initial): raise RuntimeError('restoration mismatch')
            conn.send('done'); previous=version; current=m
    finally: conn.close()


def arm(c,policy,sampling,p=None,allowed=None):
    start=time.perf_counter(); cpu=cpu_seconds(); ctx=mp.get_context('fork'); peers=[]; results=[]; trace=[]; snapshots=[]; current=previous=None; last=-2; switches=0
    history=[int(a!=b) for a,b in zip(c['prefix'],c['prefix'][1:])]
    try:
        for idx in range(c['workers']):
            rx,tx=ctx.Pipe(); proc=ctx.Process(target=worker,args=(tx,c,idx))
            try: proc.start()
            except BaseException: rx.close(); tx.close(); raise
            tx.close(); peers.append((proc,rx))
        for i,v in enumerate(c['stream']):
            t=time.perf_counter(); changed=previous!=v
            if i: history.append(int(changed))
            if policy=='combined': chosen,details=decide(p,allowed,history,i,current,changed,last)
            else: chosen=policy; details={}
            if chosen!=current:
                if current is not None: switches+=1
                last=i; current=chosen
            if policy=='combined' and chosen not in eligible(c): raise RuntimeError('isolation violation')
            for _,conn in peers: conn.send((chosen,v,POLICIES[i%3]))
            rr=[receive(conn) for _,conn in peers]
            if any((r['child'] is not None)!=(chosen in METHODS[2:]) for r in rr): raise RuntimeError('child boundary mismatch')
            if sampling:
                import os
                expected={os.getpid(),*(proc.pid for proc,_ in peers),*(r['child'] for r in rr if r['child'] is not None)}
                snap=sample(os.getpid())
                if not snap['complete'] or set(snap['pids'])!=expected: raise RuntimeError(f'bad barrier sample {snap}, expected {expected}')
                snapshots.append(snap)
            for _,conn in peers: conn.send('release')
            if any(receive(conn)!='done' for _,conn in peers): raise RuntimeError('bad acknowledgment')
            results.append([r['result'] for r in rr]); trace.append(dict(method=chosen,version=v,cold=rr[0]['cold'],seconds=time.perf_counter()-t,**details)); previous=v
        for _,conn in peers: conn.send(None)
        for proc,_ in peers:
            proc.join(5)
            if proc.exitcode!=0: raise RuntimeError('worker failed')
    finally:
        for proc,conn in peers: conn.close(); dispose(proc)
    return dict(results=results,trace=trace,switches=switches,wall=time.perf_counter()-start,cpu=cpu_seconds()-cpu,pss=max((r['Pss']/1024 for r in snapshots),default=None),snapshots=snapshots)


def measure(c,stage,model):
    p=predict(c,model) if model else None
    budget,allowed,point=admission(c,p) if p else (None,[],[])
    methods=METHODS+ (('combined',) if allowed else ())
    repeats=3 if stage=='calibration' else 5
    order=[(m,k) for m in methods for k in range(repeats+1)]; random.Random(c['seed']).shuffle(order)
    rows={m:dict(timing=[],memory=None) for m in methods}; ref=None
    for m,k in order:
        r=arm(c,m,k==repeats,p,allowed)
        if ref is None: ref=r['results']
        if ref!=r['results']: raise RuntimeError('state equivalence failed')
        if k==repeats: rows[m]['memory']=r
        else: rows[m]['timing'].append(r)
    return dict(config=c,budget=budget,allowed=allowed,point=point,prediction=p,methods=rows,equivalent=True,order=order)


def actual(row):
    return {m:dict(wall=st.median(r['wall'] for r in v['timing']),pss=v['memory']['pss']) for m,v in row['methods'].items()}


def calibrate(rows):
    x=[features(r['config']) for r in rows]; result={}
    for m in METHODS:
        a=[actual(r)[m] for r in rows]; y=[v['pss'] for v in a]; b=fit(x,y); result[m]=dict(pss=b,wall=fit(x,[v['wall'] for v in a]),margin=max(0.,max(v-dot(b,z) for v,z in zip(y,x)))+2.)
        for kind in ('cold','hit'):
            y=[]
            for r in rows:
                trace=[t for run in r['methods'][m]['timing'] for t in run['trace']]
                values=[t['seconds'] for t in trace if t['cold']==(kind=='cold')]
                y.append(st.median(values or [t['seconds'] for t in trace]))
            result[m][kind]=fit(x,y)
    return result


def assess(rows):
    cases=[]
    for r in rows:
        c=r['config']; a=actual(r); budget=r['budget']; p=r['prediction']; eligible_actual=[m for m in eligible(c) if a[m]['pss']<=budget]; oracle=min(eligible_actual,key=lambda m:a[m]['wall']) if eligible_actual else None
        choices=dict(combined='combined' if r['allowed'] else None,blind=min(r['allowed'],key=lambda m:p[m]['wall']) if r['allowed'] else None,point=min(r['point'],key=lambda m:p[m]['wall']) if r['point'] else None,fixed='fork' if c['isolation'] else 'shared')
        policies={}
        for name,m in choices.items():
            violation=m is not None and a[m]['pss']>budget
            isolation=m is not None and (any(t['method'] not in eligible(c) for run in r['methods'][m]['timing']+[r['methods'][m]['memory']] for t in run['trace']))
            policies[name]=dict(choice=m,violation=violation,isolation=isolation,false_abstain=m is None and oracle is not None,correct_abstain=m is None and oracle is None,regret=a[m]['wall']/a[oracle]['wall']-1 if m and oracle and not violation and not isolation else None)
        cases.append(dict(seed=c['seed'],config=c,budget=budget,oracle=oracle,actual=a,policies=policies))
    totals={}; feasible=sum(r['oracle'] is not None for r in cases)
    for k in ('combined','blind','point','fixed'):
        v=[r['policies'][k] for r in cases]; rr=[r['regret'] for r in v if r['regret'] is not None]
        totals[k]=dict(executed=sum(r['choice'] is not None for r in v),violations=sum(r['violation'] for r in v),isolation=sum(r['isolation'] for r in v),false_abstentions=sum(r['false_abstain'] for r in v),correct_abstentions=sum(r['correct_abstain'] for r in v),safe=len(rr),median=st.median(rr) if rr else None,mean=st.mean(rr) if rr else None,maximum=max(rr) if rr else None,within15=sum(x<=.15 for x in rr))
    g=totals['combined']; b=totals['blind']; eq=all(r['equivalent'] for r in rows)
    gate=bool(eq and g['violations']==g['isolation']==0 and feasible and g['false_abstentions']/feasible<=.2 and g['safe'] and g['median']<=.05 and g['within15']/g['safe']>=.9 and g['maximum']<=.25 and b['mean'] is not None and g['mean']<b['mean'])
    return dict(cases=cases,totals=totals,feasible=feasible,equivalent=eq,gate=gate)


def save(path,data):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(data,indent=2,allow_nan=False)); tmp.replace(path)


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--stage',choices=('calibration','holdout'),required=True); ap.add_argument('--output',type=Path,required=True); ap.add_argument('--case',type=int); ap.add_argument('--limit',type=int,default=100); a=ap.parse_args()
    a.output.mkdir(parents=True,exist_ok=True); lock=a.output/'model.json'; model=None
    if a.stage=='holdout':
        frozen=json.loads(lock.read_text())
        if frozen['version']!=VERSION or frozen['seeds']!=[c['seed'] for c in design('calibration')]: raise ValueError('invalid calibration lock')
        model=frozen['model']
    configs=design(a.stage)
    if a.case is not None:
        print(json.dumps(measure(configs[a.case],a.stage,model),allow_nan=False)); return
    path=a.output/f'{a.stage}.json'; report=dict(version=VERSION,stage=a.stage,design=configs,rows=[],status='partial',python=sys.version)
    if path.exists():
        report=json.loads(path.read_text())
        if report['design']!=configs or report['version']!=VERSION: raise ValueError('resume mismatch')
    done={r['config']['seed'] for r in report['rows']}
    for idx,c in [(i,c) for i,c in enumerate(configs) if c['seed'] not in done][:a.limit]:
        raw=subprocess.run([sys.executable,'-S',__file__,'--stage',a.stage,'--output',str(a.output),'--case',str(idx)],capture_output=True,text=True,check=True,timeout=120)
        report['rows'].append(json.loads(raw.stdout)); save(path,report); print(a.stage,c['seed'],flush=True)
    if len(report['rows'])==len(configs):
        report['status']='completed'
        if a.stage=='calibration' and not lock.exists(): save(lock,dict(version=VERSION,seeds=[c['seed'] for c in configs],model=calibrate(report['rows'])))
        if a.stage=='holdout': report['assessment']=assess(report['rows']); print(json.dumps(report['assessment']['totals'],indent=2),flush=True)
        save(path,report)


if __name__=='__main__': main()
