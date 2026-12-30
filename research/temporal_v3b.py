"""Local risk-aware temporal planner component; protocol 91bd747."""
import argparse
import itertools
import json
import random
import statistics as st
import subprocess
import sys
import time
from pathlib import Path
from planner_v2 import build, signature, scenario, fork, save, PAGE
from temporal_v3a import versions, choose as old_choose

METHODS = ('replay','shared','undo','fork')
ARMS = METHODS + ('rolling','risk-static','risk-switch')
VERSION = 'temporal-v3b'


def design(stage):
    if stage == 'calibration':
        patterns = [(0,False,0,False),(7,False,7,False)]
        start = 20101
    elif stage == 'holdout':
        patterns = [(0,False,0,False),(7,False,7,False),(3,False,3,True),
                    (7,False,0,False),(0,False,7,False),(3,True,3,False)]
        start = 20201
    else:
        raise ValueError('unknown stage')
    return [dict(seed=start+i,mib=m,warm=w,dirty=.1,alternatives=3,isolation=False,
                 prefix=versions(a,b),stream=versions(c,d))
            for i,(m,w,(a,b,c,d)) in enumerate(itertools.product((2,8),(0,512),patterns))]


def key(c):
    return f"{c['mib']}:{c['warm']}"


def forecast(history, seen):
    p = st.mean(history[-7:])
    if seen < 2 or abs(st.mean(history[-3:])-p) > .30:
        return p,0.,1.
    return p,max(0.,p-.35),min(1.,p+.35)


def decision(cost, history, i, current, cached, changed, last, risk):
    p,lo,hi = forecast(history,i)
    h = min(4,8-i)
    def predicted(m,q):
        cold,hit = cost[m]['cold'],cost[m]['hit']
        first = hit if m == current and cached and not changed and m != 'replay' else cold
        return first + (h-1)*(q*cold+(1-q)*hit)
    expected = {m:predicted(m,p) for m in METHODS}
    grid = (lo,p,hi)
    regrets = {m:max(predicted(m,q)-min(predicted(n,q) for n in METHODS) for q in grid) for m in METHODS}
    scores = regrets if risk else expected
    best = min(METHODS,key=scores.get)
    if risk and current is not None and (i-last < 2 or scores[current]-scores[best] <= max(.001,.1*expected[current])):
        best = current
    return best,dict(p=p,lo=lo,hi=hi,expected=expected,worst_regret=regrets,horizon=h)


def arm(c, policy, calibration=None):
    if policy not in ARMS:
        raise ValueError('unknown policy')
    start = time.perf_counter(); base = checkpoint = expected = previous = current = None
    history = [int(a!=b) for a,b in zip(c['prefix'],c['prefix'][1:])]
    results=[]; trace=[]; builds=switches=0; last=-2
    cost = calibration[key(c)]['cost'] if calibration is not None else None
    for i,version in enumerate(c['stream']):
        t=time.perf_counter(); changed=previous!=version
        if i: history.append(int(changed))
        if policy in METHODS:
            chosen=policy; detail={}
        elif policy=='risk-static' and current is not None:
            chosen=current; detail={}
        else:
            chosen,detail=decision(cost,history,i,current,base is not None,changed,last,policy!='rolling')
        if chosen!=current:
            if current is not None: switches+=1
            base=checkpoint=expected=None; current=chosen; last=i
        cold=changed or base is None or chosen=='replay'
        if cold:
            base=build(dict(c,seed=c['seed']*100+version)); builds+=1
            expected=signature(base); checkpoint=bytes(base[1]) if chosen=='shared' else None
        if chosen=='fork': result=fork(c,base,i)
        elif chosen=='undo':
            log=[]; result=scenario(c,base,i,log)
            for offset,old in log: base[1][offset:offset+PAGE]=old
            log=None
        else:
            result=scenario(c,base,i)
            if chosen=='shared': base[1][:]=checkpoint
        if result['initial']!=expected: raise RuntimeError('stale version')
        if chosen=='replay': base=checkpoint=None
        elif signature(base)!=expected: raise RuntimeError('restore mismatch')
        results.append(dict(version=version,**result)); previous=version
        trace.append(dict(request=i,method=chosen,cold=cold,changed=changed,seconds=time.perf_counter()-t,**detail))
    base=checkpoint=None
    return dict(policy=policy,results=results,trace=trace,builds=builds,switches=switches,wall_seconds=time.perf_counter()-start)


def measure(c,arms,calibration=None):
    rows={m:[] for m in arms}; orders=[]; ref=None
    for rep in range(3):
        order=list(arms); random.Random(c['seed']*10+rep).shuffle(order); orders.append(order)
        for m in order:
            cmd=[sys.executable,'-S',__file__,'--arm',m,'--config',json.dumps(c)]
            if calibration is not None: cmd+=['--cost',json.dumps(calibration)]
            r=json.loads(subprocess.run(cmd,capture_output=True,text=True,check=True,timeout=30).stdout)
            if ref is None: ref=r['results']
            if ref!=r['results']: raise RuntimeError('state equivalence failed')
            rows[m].append(r)
    return dict(config=c,methods=rows,orders=orders,equivalent=True)


def medians(row):
    return {m:st.median(r['wall_seconds'] for r in runs) for m,runs in row['methods'].items()}


def calibrate(rows):
    out={}
    for k in sorted({key(r['config']) for r in rows}):
        subset=[r for r in rows if key(r['config'])==k]; cost={}
        for m in METHODS:
            steps=[t for r in subset for run in r['methods'][m] for t in run['trace']]
            cold=st.median(t['seconds'] for t in steps if t['cold'])
            hit=st.median(t['seconds'] for t in steps if not t['cold']) if m!='replay' else cold
            cost[m]=dict(cold=cold,hit=hit)
        out[k]=dict(cost=cost,fixed=min(METHODS,key=lambda m:st.mean(medians(r)[m] for r in subset)))
    return out


def assess(rows,calibration,old):
    cases=[]
    for row in rows:
        c=row['config']; times=medians(row); oracle=min(METHODS,key=times.get)
        aware,_=old_choose(c,old['aware'],True); blind,_=old_choose(c,old['blind'],False)
        choices=dict(aware=aware,blind=blind,fixed=calibration[key(c)]['fixed'],rolling='rolling',risk_static='risk-static',risk_switch='risk-switch')
        cases.append(dict(config=c,oracle=oracle,times=times,choices=choices,
                          regret={k:times[m]/times[oracle]-1 for k,m in choices.items()},
                          delta_seconds={k:times[m]-times[oracle] for k,m in choices.items()},
                          switches={m:sum(r['switches'] for r in row['methods'][m]) for m in ARMS},
                          builds={m:sum(r['builds'] for r in row['methods'][m]) for m in ARMS}))
    def summarize(subset):
        out={}
        for k in cases[0]['choices']:
            v=[r['regret'][k] for r in subset]; d=[r['delta_seconds'][k] for r in subset]
            out[k]=dict(n=len(v),median=st.median(v),mean=st.mean(v),maximum=max(v),within15=sum(x<=.15 for x in v),exact_or_better=sum(x<=1e-12 for x in v),mean_delta_seconds=st.mean(d),max_delta_seconds=max(d))
        return out
    totals=summarize(cases); r=totals['risk_switch']; eq=all(r['equivalent'] for r in rows)
    gate=eq and r['median']<=.05 and r['within15']/r['n']>=.9 and r['maximum']<=.25 and r['mean']<min(totals['blind']['mean'],totals['fixed']['mean'])
    return dict(cases=cases,totals=totals,stable=summarize([r for r in cases if r['config']['prefix'][-1]==r['config']['stream'][-1]]),drift=summarize([r for r in cases if r['config']['prefix'][-1]!=r['config']['stream'][-1]]),equivalent=eq,gate=gate)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--stage',choices=('calibration','holdout')); p.add_argument('--output',type=Path); p.add_argument('--arm',choices=ARMS); p.add_argument('--config',type=json.loads); p.add_argument('--cost',type=json.loads); p.add_argument('--limit',type=int,default=100)
    a=p.parse_args()
    if a.arm:
        print(json.dumps(arm(a.config,a.arm,a.cost))); return
    if not a.stage or a.output is None: p.error('--stage and --output required')
    a.output.mkdir(parents=True,exist_ok=True); path=a.output/f'{a.stage}.json'; lock=a.output/'calibration-lock.json'; configs=design(a.stage)
    report=dict(version=VERSION,design=configs,rows=[],status='partial',python=sys.version)
    if path.exists():
        report=json.loads(path.read_text())
        if report['version']!=VERSION or report['design']!=configs: p.error('resume mismatch')
    if a.stage=='holdout':
        frozen=json.loads(lock.read_text())
        if frozen['version']!=VERSION or frozen['seeds']!=[c['seed'] for c in design('calibration')]: p.error('invalid calibration lock')
        calibration=frozen['calibration']; old=json.loads((a.output/'v3a-lock.json').read_text())
    else: calibration=None
    done={r['config']['seed'] for r in report['rows']}
    for c in [c for c in configs if c['seed'] not in done][:a.limit]:
        report['rows'].append(measure(c,METHODS if a.stage=='calibration' else ARMS,calibration)); save(path,report); print(a.stage,c['seed'],flush=True)
    if len(report['rows'])==len(configs):
        report['status']='completed'
        if a.stage=='calibration' and not lock.exists(): save(lock,dict(version=VERSION,seeds=[c['seed'] for c in configs],calibration=calibrate(report['rows'])))
        if a.stage=='holdout':
            report['assessment']=assess(report['rows'],calibration,old); print(json.dumps(report['assessment']['totals'],indent=2),flush=True)
        save(path,report)


if __name__=='__main__': main()
