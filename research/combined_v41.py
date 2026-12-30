"""v4.1: empirical admission margin and conservative switching; sampled PSS only."""
import argparse
import json
import math
import random
import statistics as st
import subprocess
import sys
from pathlib import Path
import combined_v4 as v

VERSION = 'combined-v41'
METHODS = v.METHODS
OLD_DECIDE = v.decide


def design(stage):
    rows = v.design(stage)
    if stage == 'calibration':
        return [dict(c, seed=24101+i) for i,c in enumerate(rows)]
    out=[]
    for i,c in enumerate(rows):
        rng=random.Random(24201+i)
        out.append(dict(c,seed=24201+i,workers=rng.choice((2,3,4)),docs=rng.choice((256,448,640)),warm=rng.choice((32,64,96)),steps=rng.choice((48,80,112))))
    return out


def quantile(values, q):
    return sorted(values)[max(0,math.ceil(q*len(values))-1)]


def actual(row):
    return {m:dict(wall=st.median(r['wall'] for r in a['timing']),pss=max(r['pss'] for r in a['memory']),cpu=st.median(r['cpu'] for r in a['timing'])) for m,a in row['methods'].items()}


def calibrate(rows):
    x=[v.features(r['config']) for r in rows]; model={}
    for m in METHODS:
        a=[actual(r)[m] for r in rows]; y=[z['pss'] for z in a]; b=v.fit(x,y)
        residual=max(0.,max(t-v.dot(b,z) for t,z in zip(y,x)))
        loo=max(0.,max(y[i]-v.dot(v.fit(x[:i]+x[i+1:],y[:i]+y[i+1:]),x[i]) for i in range(len(x))))
        rec=dict(pss=b,wall=v.fit(x,[z['wall'] for z in a]),margin=max(residual,loo)+.25,old_margin=residual+2.,loo=loo)
        for kind in ('cold','hit'):
            groups=[]
            for r in rows:
                trace=[t for run in r['methods'][m]['timing'] for t in run['trace']]
                values=[t['seconds'] for t in trace if t['cold']==(kind=='cold')]
                groups.append(values or [t['seconds'] for t in trace])
            beta=v.fit(x,[st.median(g) for g in groups]); rec[kind]=beta
            errors=[abs(t-max(v.dot(beta,z),1e-9))/max(v.dot(beta,z),1e-9) for z,g in zip(x,groups) for t in g]
            rec[kind+'_error']=max(.1,quantile(errors,.8))
        model[m]=rec
    return model


def predict(c,model):
    p=v.predict(c,model)
    for m in METHODS:
        p[m].update(old_upper=p[m]['pss']+model[m]['old_margin'],cold_error=model[m]['cold_error'],hit_error=model[m]['hit_error'])
    return p


def admission(c,p):
    oldp={m:dict(z,upper=z['old_upper']) for m,z in p.items()}
    budget,old,point=v.admission(c,oldp)
    allowed=[m for m in v.eligible(c) if p[m]['upper']<=budget]
    return budget,allowed,old,point


def decide(p,allowed,history,i,current,changed,last):
    rate=st.mean(history[-5:]); short=st.mean(history[-3:])
    lo,hi=(0.,1.) if i<2 or abs(short-rate)>.30 else (max(0.,rate-.35),min(1.,rate+.35))
    h=min(3,6-i)
    def cost(m,q,side):
        z=p[m]
        def adjusted(k):
            return max(0.,z[k]*(1+side*z[k+'_error']))
        cold=adjusted('cold'); hit=adjusted('hit') if m in ('shared','fork') else cold
        return (hit if m==current and not changed else cold)+(h-1)*(q*cold+(1-q)*hit)
    if current is None:
        best=min(allowed,key=lambda m:p[m]['wall']); gains={}
    else:
        gains={m:min(cost(current,q,-1)-cost(m,q,1) for q in (lo,rate,hi)) for m in allowed if m!=current}
        best=current
        if gains and i-last>=2:
            candidate=max(gains,key=gains.get)
            if gains[candidate]>max(.0005,.1*cost(current,rate,0)): best=candidate
    return best,dict(rate=rate,lo=lo,hi=hi,robust_gains=gains)


def measure(c,stage,model):
    p=predict(c,model) if model else None
    budget,allowed,old,point=admission(c,p) if p else (None,[],[],[])
    methods=METHODS+ (('v41',) if allowed else ())+ (('v4',) if old else ())
    repeats=3 if stage=='calibration' else 5
    order=[(m,k) for m in methods for k in range(repeats+2)]; random.Random(c['seed']).shuffle(order)
    rows={m:dict(timing=[],memory=[]) for m in methods}; ref=None
    for m,k in order:
        if m in ('v4','v41'):
            v.decide=decide if m=='v41' else OLD_DECIDE
            try: r=v.arm(c,'combined',k>=repeats,p,allowed if m=='v41' else old)
            finally: v.decide=OLD_DECIDE
        else: r=v.arm(c,m,k>=repeats)
        if ref is None: ref=r['results']
        if ref!=r['results']: raise RuntimeError('state equivalence failed')
        rows[m]['memory' if k>=repeats else 'timing'].append(r)
    return dict(config=c,budget=budget,allowed=allowed,old=old,point=point,prediction=p,methods=rows,equivalent=True,order=order)


def assess(rows):
    cases=[]; coverage={'new':0,'old':0}; switches={k:0 for k in ('v41','v4')}; switching_cases={k:0 for k in switches}
    for r in rows:
        c=r['config']; a=actual(r); p=r['prediction']; budget=r['budget']; elig=v.eligible(c)
        feasible=[m for m in elig if a[m]['pss']<=budget]; oracle=min(feasible,key=lambda m:a[m]['wall']) if feasible else None
        for m in METHODS:
            coverage['new']+=a[m]['pss']<=p[m]['upper']; coverage['old']+=a[m]['pss']<=p[m]['old_upper']
        fastest=lambda ms:min(ms,key=lambda m:p[m]['wall']) if ms else None
        choices=dict(v41='v41' if r['allowed'] else None,v4='v4' if r['old'] else None,static=fastest(r['allowed']),old_static=fastest(r['old']),point=fastest(r['point']),fixed='fork' if c['isolation'] else 'shared')
        policies={}
        for name,m in choices.items():
            bad=m is not None and a[m]['pss']>budget
            isolation=m is not None and any(t['method'] not in elig for run in r['methods'][m]['timing']+r['methods'][m]['memory'] for t in run['trace'])
            policies[name]=dict(choice=m,violation=bad,isolation=isolation,false_abstain=m is None and oracle is not None,correct_abstain=m is None and oracle is None,regret=a[m]['wall']/a[oracle]['wall']-1 if m and oracle and not bad and not isolation else None)
        for k in switches:
            if k in r['methods']:
                n=sum(run['switches'] for run in r['methods'][k]['timing']); switches[k]+=n; switching_cases[k]+=n>0
        cases.append(dict(config=c,budget=budget,oracle=oracle,actual=a,policies=policies))
    totals={}; feasible=sum(r['oracle'] is not None for r in cases)
    for k in cases[0]['policies']:
        x=[r['policies'][k] for r in cases]; rr=[r['regret'] for r in x if r['regret'] is not None]
        totals[k]=dict(accepted=sum(r['choice'] is not None for r in x),violations=sum(r['violation'] for r in x),isolation=sum(r['isolation'] for r in x),false_abstentions=sum(r['false_abstain'] for r in x),correct_abstentions=sum(r['correct_abstain'] for r in x),safe=len(rr),median=st.median(rr) if rr else None,mean=st.mean(rr) if rr else None,maximum=max(rr) if rr else None,within15=sum(y<=.15 for y in rr))
    eq=all(r['equivalent'] for r in rows)
    def gate(k):
        g=totals[k]; return bool(eq and g['violations']==g['isolation']==0 and feasible and g['false_abstentions']/feasible<=.2 and g['safe'] and g['median']<=.05 and g['within15']/g['safe']>=.9 and g['maximum']<=.25)
    paired=[(r['policies']['v41']['regret'],r['policies']['static']['regret']) for r in cases if r['policies']['v41']['regret'] is not None and r['policies']['static']['regret'] is not None]
    delta=st.mean(a-b for a,b in paired) if paired else None
    return dict(cases=cases,totals=totals,feasible=feasible,equivalent=eq,coverage=coverage,switches=switches,switching_cases=switching_cases,paired_n=len(paired),paired_mean_regret_delta=delta,gate=gate('v41') and delta is not None and delta<0,static_gate=gate('static'))


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--stage',choices=('calibration','holdout'),required=True); ap.add_argument('--output',type=Path,required=True); ap.add_argument('--case',type=int); ap.add_argument('--limit',type=int,default=100); a=ap.parse_args()
    a.output.mkdir(parents=True,exist_ok=True); lock=a.output/'model.json'; model=None; configs=design(a.stage)
    if a.stage=='holdout':
        frozen=json.loads(lock.read_text())
        if frozen['version']!=VERSION or frozen['seeds']!=[c['seed'] for c in design('calibration')]: raise ValueError('invalid calibration lock')
        model=frozen['model']
    if a.case is not None:
        print(json.dumps(measure(configs[a.case],a.stage,model),allow_nan=False)); return
    path=a.output/f'{a.stage}.json'; report=dict(version=VERSION,stage=a.stage,design=configs,rows=[],status='partial',python=sys.version)
    if path.exists():
        report=json.loads(path.read_text())
        if report['design']!=configs or report['version']!=VERSION: raise ValueError('resume mismatch')
    done={r['config']['seed'] for r in report['rows']}
    for idx,c in [(i,c) for i,c in enumerate(configs) if c['seed'] not in done][:a.limit]:
        raw=subprocess.run([sys.executable,'-S',__file__,'--stage',a.stage,'--output',str(a.output),'--case',str(idx)],capture_output=True,text=True,check=True,timeout=120)
        report['rows'].append(json.loads(raw.stdout)); v.save(path,report); print(a.stage,c['seed'],flush=True)
    if len(report['rows'])==len(configs):
        report['status']='completed'
        if a.stage=='calibration' and not lock.exists(): v.save(lock,dict(version=VERSION,seeds=[c['seed'] for c in configs],model=calibrate(report['rows'])))
        if a.stage=='holdout': report['assessment']=assess(report['rows']); print(json.dumps({k:w for k,w in report['assessment'].items() if k!='cases'},indent=2),flush=True)
        v.save(path,report)


if __name__=='__main__': main()
