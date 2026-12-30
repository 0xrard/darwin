"""Frozen local execution planner experiment. No cloud or production operations."""
import argparse
import hashlib
import itertools
import json
import math
import os
import random
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

METHODS = ('replay', 'shared', 'undo', 'process-replay', 'process-portable', 'fork')
ISOLATED = METHODS[3:]
VERSION = 'planner-v2'
PAGE = os.sysconf('SC_PAGE_SIZE')
MIB = 1024**2


def configurations(stage):
    if stage == 'calibration':
        values = list(itertools.product((2,16), (0,2048), (.01,.5), (2,5)))
        start = 17001
    elif stage == 'holdout':
        values = [(2,0,.1,3),(8,0,.01,2),(16,512,.5,2),(2,2048,.5,3),
                  (8,512,.1,5),(16,2048,.01,3),(8,2048,.5,2),(2,512,.01,5),
                  (16,0,.1,5),(8,0,.5,3),(2,512,.5,2),(16,512,.1,5)]
        start = 18001
    else:
        raise ValueError('unknown stage')
    return [dict(seed=start+i, mib=m, warm=w, dirty=d, alternatives=k, isolation=bool(i%2))
            for i,(m,w,d,k) in enumerate(values)]


def validate(c):
    if (type(c['mib']) is not int or not 2 <= c['mib'] <= 16 or
        type(c['warm']) is not int or not 0 <= c['warm'] <= 2048 or
        type(c['dirty']) not in (float,int) or not .01 <= c['dirty'] <= .5 or
        type(c['alternatives']) is not int or not 2 <= c['alternatives'] <= 5 or
        type(c['isolation']) is not bool or type(c['seed']) is not int):
        raise ValueError('out of domain')


def build(c):
    rng = random.Random(c['seed']); block = rng.randbytes(32768)
    h = hashlib.sha256()
    for _ in range(c['warm']):
        h.update(block)
    token = h.digest()
    # Incorporate computed warmup into the resident state.
    a = hashlib.shake_256(block+token).digest(PAGE)
    b = hashlib.shake_256(token+block).digest(PAGE)
    n = c['mib']*MIB//4
    index = a*(3*n//PAGE); data = bytearray(b*(n//PAGE))
    return index, data, hashlib.sha256(index).digest()


def signature(s):
    return hashlib.sha256(s[2]+s[1]).hexdigest()


def scenario(c, s, i, log=None):
    before = signature(s); data = s[1]; rng = random.Random(c['seed']*100+i)
    pages = len(data)//PAGE
    selected = rng.sample(range(pages), max(1,round(pages*c['dirty'])))
    for page in selected:
        offset=page*PAGE
        if log is not None:
            log.append((offset, bytes(data[offset:offset+PAGE])))
        data[offset] ^= 1+rng.randrange(255)
    return dict(initial=before, final=signature(s), pages=len(selected))


def process(c,i,payload=None):
    args=[sys.executable,'-S',__file__,'--child','portable' if payload is not None else 'replay',
          '--config',json.dumps(c),'--alternative',str(i)]
    p=subprocess.run(args,input=payload or b'',capture_output=True,timeout=20,check=True)
    return json.loads(p.stdout)


def fork(c,s,i):
    rd,wr=os.pipe(); pid=os.fork()
    if pid==0:
        os.close(rd)
        try:
            with os.fdopen(wr,'w') as stream:
                json.dump(scenario(c,s,i),stream)
        except BaseException:
            os._exit(2)
        os._exit(0)
    os.close(wr)
    try:
        with os.fdopen(rd) as stream:
            raw=stream.read()
    finally:
        _,status=os.waitpid(pid,0)
    if status:
        raise RuntimeError('fork failed')
    return json.loads(raw)


def arm(c,method):
    validate(c)
    if method not in METHODS:
        raise ValueError('unknown method')
    t=time.perf_counter(); s=payload=checkpoint=None; expected=None
    if method not in ('replay','process-replay'):
        s=build(c); expected=signature(s)
        if method=='shared':
            checkpoint=bytes(s[1])
        elif method=='process-portable':
            payload=s[0]+s[1]; s=None
    prepare=time.perf_counter()-t; rows=[]; seconds=[]
    for i in range(c['alternatives']):
        start=time.perf_counter()
        if method=='replay':
            s=build(c); result=scenario(c,s,i); s=None
        elif method.startswith('process-'):
            result=process(c,i,payload)
        elif method=='fork':
            result=fork(c,s,i)
        elif method=='shared':
            result=scenario(c,s,i); s[1][:]=checkpoint
        else:
            log=[]; result=scenario(c,s,i,log)
            for offset,old in log:
                s[1][offset:offset+PAGE]=old
        if expected is None:
            expected=result['initial']
        if result['initial']!=expected or (s is not None and signature(s)!=expected):
            raise RuntimeError('state restoration mismatch')
        rows.append(result); seconds.append(time.perf_counter()-start)
    return dict(method=method,results=rows,prepare_seconds=prepare,alternative_seconds=seconds,
                wall_seconds=time.perf_counter()-t)


def features(c):
    validate(c); s=c['mib']/16; w=c['warm']/2048; k=c['alternatives']/5
    return [1.,s,w,k,k*s,k*c['dirty']*s,k*w]


def fit(rows):
    x=[features(r['config']) for r in rows]; model={}
    for method in METHODS:
        y=[st.median(m['wall_seconds'] for m in r['methods'][method]) for r in rows]
        beta=[0.]*len(x[0]); residual=y[:]
        for _ in range(400):
            for j in range(len(beta)):
                old=beta[j]; col=[r[j] for r in x]
                new=max(0.,sum(v*(e+v*old) for v,e in zip(col,residual))/(sum(v*v for v in col)+.001))
                residual=[e+v*(old-new) for v,e in zip(col,residual)]; beta[j]=new
        model[method]=beta
    return model


def eligible(c):
    validate(c); return ISOLATED if c['isolation'] else METHODS


def recommend(c,model):
    x=features(c); allowed=eligible(c)
    if set(model)!=set(METHODS) or any(len(v)!=len(x) or any(not math.isfinite(a) or a<0 for a in v) for v in model.values()):
        raise ValueError('invalid calibration')
    predictions={m:sum(a*b for a,b in zip(model[m],x)) for m in allowed}
    return dict(chosen=min(predictions,key=predictions.get),predicted_seconds=predictions,
                excluded={m:'requires independent process boundary' for m in METHODS if m not in allowed})


def actual(row):
    return {m:st.median(r['wall_seconds'] for r in row['methods'][m]) for m in METHODS}


def baseline(cal):
    return {str(i):min(eligible(dict(cal[0]['config'],isolation=i)),
                key=lambda m:st.mean(actual(r)[m] for r in cal)) for i in (False,True)}


def assess(rows,model,baselines):
    cases=[]
    for row in rows:
        c=row['config']; plan=recommend(c,model); times=actual(row); allowed=eligible(c)
        best=min(allowed,key=times.get); selected=plan['chosen']; fixed=baselines[str(c['isolation'])]
        cases.append(dict(config=c,plan=plan,actual_seconds=times,oracle=best,fixed=fixed,
                          regret=times[selected]/times[best]-1,
                          fixed_regret=times[fixed]/times[best]-1,fork_regret=times['fork']/times[best]-1,
                          eligible=selected in allowed))
    def summarize(key):
        vals=[r[key] for r in cases]
        return dict(median_regret=st.median(vals),max_regret=max(vals),within_15=sum(v<=.15 for v in vals),n=len(vals))
    summary={k:summarize(k) for k in ('regret','fixed_regret','fork_regret')}
    n=len(cases); summary['exact_winners']=sum(r['plan']['chosen']==r['oracle'] for r in cases)
    summary['eligibility_violations']=sum(not r['eligible'] for r in cases)
    summary['gate_pass']=summary['eligibility_violations']==0 and summary['regret']['median_regret']<=.1 and summary['regret']['within_15']/n>=.8
    return dict(cases=cases,summary=summary)


def save(path,obj):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)); tmp.replace(path)


def measure(c):
    rows={m:[] for m in METHODS}; orders=[]; ref=None
    for rep in range(2):
        order=list(METHODS); random.Random(c['seed']*10+rep).shuffle(order); orders.append(order)
        for m in order:
            p=subprocess.run([sys.executable,'-S',__file__,'--arm',m,'--config',json.dumps(c)],
                             capture_output=True,text=True,timeout=60,check=True)
            row=json.loads(p.stdout)
            if ref is None:
                ref=row['results']
            if row['results']!=ref:
                raise RuntimeError('non-equivalent method')
            rows[m].append(row)
    return dict(config=c,methods=rows,orders=orders,equivalent=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stage',choices=('calibration','holdout')); p.add_argument('--output',type=Path)
    p.add_argument('--arm',choices=METHODS); p.add_argument('--config',type=json.loads)
    p.add_argument('--child',choices=('portable','replay')); p.add_argument('--alternative',type=int)
    p.add_argument('--limit',type=int,default=100); a=p.parse_args()
    if a.child:
        c=a.config
        if a.child=='replay':
            s=build(c)
        else:
            raw=sys.stdin.buffer.read(); n=c['mib']*MIB//4
            if len(raw)!=4*n:
                raise RuntimeError('invalid payload')
            index=raw[:3*n]; s=(index,bytearray(raw[3*n:]),hashlib.sha256(index).digest())
        print(json.dumps(scenario(c,s,a.alternative))); return
    if a.arm:
        print(json.dumps(arm(a.config,a.arm))); return
    if not a.stage or a.output is None:
        p.error('--stage and --output required')
    a.output.mkdir(parents=True,exist_ok=True); path=a.output/f'{a.stage}.json'; lock=a.output/'model.json'
    design=configurations(a.stage)
    report=dict(version=VERSION,stage=a.stage,design=design,rows=[],status='partial',python=sys.version,kernel=os.uname().release)
    if path.exists():
        report=json.loads(path.read_text())
        if report['version']!=VERSION or report['design']!=design:
            p.error('resume mismatch')
    if a.stage=='holdout':
        frozen=json.loads(lock.read_text())
        if frozen['version']!=VERSION or frozen['seeds']!=[c['seed'] for c in configurations('calibration')]:
            p.error('invalid calibration lock')
    done={r['config']['seed'] for r in report['rows']}
    for c in [c for c in design if c['seed'] not in done][:a.limit]:
        report['rows'].append(measure(c)); save(path,report); print(a.stage,c['seed'],flush=True)
    if len(report['rows'])==len(design):
        report['status']='completed'
        if a.stage=='calibration':
            if not lock.exists():
                save(lock,dict(version=VERSION,seeds=[c['seed'] for c in design],model=fit(report['rows']),baseline=baseline(report['rows'])))
        else:
            report['assessment']=assess(report['rows'],frozen['model'],frozen['baseline'])
            print(json.dumps(report['assessment']['summary'],indent=2),flush=True)
        save(path,report)


if __name__=='__main__':
    main()
