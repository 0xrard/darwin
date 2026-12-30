"""Local sampled-PSS budget selection; advisory, not enforcement."""
import argparse
import itertools
import json
import math
import random
import statistics as st
import subprocess
import sys
from pathlib import Path
from pss_lab import METHODS

VERSION = 'memory-v3c'


def design(stage):
    sizes, fractions, start = ((4,16),(.01,.5),21101) if stage=='calibration' else ((6,10,14),(.1,.3),21201)
    return [dict(seed=start+i,mib=m,dirty=d) for i,(_,m,d) in enumerate(itertools.product(range(2),sizes,fractions))]


def features(c):
    return [1.,c['mib']/16,c['dirty']*c['mib']/16]


def fit(x,y):
    beta=[0.]*3; residual=y[:]
    for _ in range(400):
        for j in range(3):
            col=[r[j] for r in x]; old=beta[j]
            new=max(0.,sum(v*(e+v*old) for v,e in zip(col,residual))/(sum(v*v for v in col)+.001))
            residual=[e+v*(old-new) for v,e in zip(col,residual)]; beta[j]=new
    return beta


def dot(a,b):
    return sum(v*w for v,w in zip(a,b))


def actual(row):
    return {m:dict(pss=max(r['max_sampled_pss_kib'] for r in runs)/1024,
                   wall=st.median(r['wall_seconds'] for r in runs)) for m,runs in row['methods'].items()}


def calibrate(rows):
    x=[features(r['config']) for r in rows]; model={}
    for m in METHODS:
        a=[actual(r)[m] for r in rows]; y=[r['pss'] for r in a]
        b=fit(x,y); w=fit(x,[r['wall'] for r in a])
        model[m]=dict(pss=b,wall=w,margin=max(0.,max(v-dot(b,z) for v,z in zip(y,x)))+1.)
    return model


def predict(c,model):
    if not 4<=c['mib']<=16 or not .01<=c['dirty']<=.5:
        raise ValueError('outside calibrated range')
    if set(model)!=set(METHODS): raise ValueError('invalid model')
    x=features(c); result={}
    for m,r in model.items():
        if any(len(r[k])!=3 or any(not math.isfinite(v) or v<0 for v in r[k]) for k in ('pss','wall')) or not math.isfinite(r['margin']) or r['margin']<0:
            raise ValueError('invalid coefficients')
        p=dot(r['pss'],x); result[m]=dict(pss=p,upper=p+r['margin'],wall=dot(r['wall'],x))
    return result


def choose(pred,budget,mode):
    if not math.isfinite(budget) or budget<0: raise ValueError('invalid budget')
    if mode not in ('guarded','point','unconstrained'): raise ValueError('invalid policy')
    field='upper' if mode=='guarded' else 'pss'
    allowed=[m for m in METHODS if mode=='unconstrained' or pred[m][field]<=budget]
    return min(allowed,key=lambda m:pred[m]['wall']) if allowed else None


def assess(rows,model):
    cases=[]; covered=0
    for r in rows:
        p=predict(r['config'],model); a=actual(r)
        covered+=sum(a[m]['pss']<=p[m]['upper'] for m in METHODS)
        budgets=[max(0,math.floor(min(v['pss'] for v in p.values())-2)),math.ceil(st.median(v['pss'] for v in p.values())),math.ceil(max(v['upper'] for v in p.values())+2)]
        for level,budget in zip(('tight','middle','loose'),budgets):
            eligible=[m for m in METHODS if a[m]['pss']<=budget]
            oracle=min(eligible,key=lambda m:a[m]['wall']) if eligible else None
            policies={}
            for mode in ('guarded','point','unconstrained'):
                m=choose(p,budget,mode); violation=m is not None and a[m]['pss']>budget
                policies[mode]=dict(choice=m,violation=violation,abstain=m is None,
                                    false_abstain=m is None and oracle is not None,
                                    regret=a[m]['wall']/a[oracle]['wall']-1 if m and oracle and not violation else None)
            cases.append(dict(config=r['config'],level=level,budget=budget,prediction=p,actual=a,oracle=oracle,policies=policies))
    def summary(sub):
        out={}; feasible=sum(c['oracle'] is not None for c in sub)
        for mode in ('guarded','point','unconstrained'):
            v=[c['policies'][mode] for c in sub]; regrets=[r['regret'] for r in v if r['regret'] is not None]
            out[mode]=dict(requests=len(v),feasible=feasible,executed=sum(not r['abstain'] for r in v),violations=sum(r['violation'] for r in v),correct_abstentions=sum(r['abstain'] and not r['false_abstain'] for r in v),false_abstentions=sum(r['false_abstain'] for r in v),safe_selections=len(regrets),median_regret=st.median(regrets) if regrets else None,mean_regret=st.mean(regrets) if regrets else None,max_regret=max(regrets) if regrets else None)
        return out
    totals=summary(cases); g=totals['guarded']; equivalent=all(r['equivalent'] for r in rows)
    gate=equivalent and g['violations']==0 and g['feasible']>0 and g['false_abstentions']/g['feasible']<=.2 and g['median_regret'] is not None and g['median_regret']<=.1
    return dict(cases=cases,totals=totals,by_level={l:summary([c for c in cases if c['level']==l]) for l in ('tight','middle','loose')},guarded_coverage=[covered,len(rows)*len(METHODS)],equivalent=equivalent,gate=gate)


def measure(c):
    rows={m:[] for m in METHODS}; ref=None; orders=[]
    for rep in range(2):
        order=list(METHODS); random.Random(c['seed']*10+rep).shuffle(order); orders.append(order)
        for m in order:
            cmd=[sys.executable,'-S',str(Path(__file__).with_name('pss_lab.py')),'--arm',m,'--seed',str(c['seed']),'--mib',str(c['mib']),'--fraction',str(c['dirty'])]
            r=json.loads(subprocess.run(cmd,capture_output=True,text=True,check=True,timeout=45).stdout)
            sig=(r['baseline'],[(s['digest'],s['pages']) for s in r['results']])
            if ref is None: ref=sig
            if sig!=ref: raise RuntimeError('state mismatch')
            rows[m].append(r)
    return dict(config=c,methods=rows,orders=orders,equivalent=True)


def save(path,data):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(data,indent=2,allow_nan=False)); tmp.replace(path)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('stage',choices=('calibration','holdout')); p.add_argument('--output',type=Path,required=True); p.add_argument('--limit',type=int,default=100); a=p.parse_args()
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
        if a.stage=='calibration' and not lock.exists(): save(lock,dict(version=VERSION,seeds=[c['seed'] for c in configs],model=calibrate(report['rows'])))
        if a.stage=='holdout':
            report['assessment']=assess(report['rows'],frozen['model']); print(json.dumps({k:v for k,v in report['assessment'].items() if k!='cases'},indent=2),flush=True)
        save(path,report)


if __name__=='__main__': main()
