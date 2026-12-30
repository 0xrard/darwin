"""Request-clock temporal planner validation. Protocol d26d867; local only."""
import argparse
import itertools
import json
import math
import random
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

from planner_v2 import build, signature, scenario, fork, save, PAGE

METHODS = ('replay', 'shared', 'undo', 'fork')
VERSION = 'temporal-v3a'


def versions(count, burst):
    if count not in (0, 1, 3, 7):
        raise ValueError('unsupported count')
    changes = set(range(1, count+1)) if burst else {round(8*i/(count+1)) for i in range(1, count+1)}
    return [sum(j <= i for j in changes) for i in range(8)]


def observed(stream):
    return sum(a != b for a, b in zip(stream, stream[1:])) / 7


def design(stage):
    if stage not in ('calibration', 'holdout'):
        raise ValueError('unknown stage')
    start = 19101 if stage == 'calibration' else 19201
    rows = []
    for i, (size, warm, count) in enumerate(itertools.product((2, 8), (0, 512), (0, 1, 3, 7))):
        target = (7, 3, 1, 0)[i-12] if stage == 'holdout' and i >= 12 else count
        burst = bool(i % 2)
        rows.append(dict(seed=start+i, mib=size, warm=warm, dirty=.1, alternatives=3,
                         isolation=False, prefix=versions(count, burst),
                         stream=versions(target, not burst if stage == 'holdout' else burst)))
    return rows


def arm(c, method):
    if method not in METHODS:
        raise ValueError('unknown method')
    start = time.perf_counter()
    base = checkpoint = previous = expected = None
    rows = []; events = []; builds = 0
    for i, version in enumerate(c['stream']):
        changed = previous != version
        if changed:
            events.append(dict(request=i, version=version, seconds=time.perf_counter()-start))
        if changed or method == 'replay':
            base = build(dict(c, seed=c['seed']*100+version)); builds += 1
            expected = signature(base)
            checkpoint = bytes(base[1]) if method == 'shared' else None
        if method == 'fork':
            result = fork(c, base, i)
        elif method == 'undo':
            log = []; result = scenario(c, base, i, log)
            for offset, old in log:
                base[1][offset:offset+PAGE] = old
        else:
            result = scenario(c, base, i)
            if method == 'shared':
                base[1][:] = checkpoint
        if result['initial'] != expected:
            raise RuntimeError('stale version')
        if method != 'replay' and signature(base) != expected:
            raise RuntimeError('restore mismatch')
        rows.append(dict(version=version, **result)); previous = version
    return dict(method=method, builds=builds, events=events, results=rows,
                wall_seconds=time.perf_counter()-start)


def features(c, aware):
    s, w = c['mib']/8, c['warm']/512
    r = observed(c['prefix'])
    return [1., s, w, r, r*s, r*w] if aware else [1., s, w]


def actual(row):
    return {m: st.median(r['wall_seconds'] for r in row['methods'][m]) for m in METHODS}


def fit(rows, aware):
    x = [features(r['config'], aware) for r in rows]; out = {}
    for m in METHODS:
        y = [actual(r)[m] for r in rows]; beta = [0.]*len(x[0]); residual = y[:]
        for _ in range(400):
            for j in range(len(beta)):
                col = [r[j] for r in x]; old = beta[j]
                new = max(0., sum(v*(e+v*old) for v,e in zip(col,residual))/(sum(v*v for v in col)+.001))
                residual = [e+v*(old-new) for v,e in zip(col,residual)]; beta[j] = new
        out[m] = beta
    return out


def choose(c, model, aware):
    x = features(c, aware)
    if set(model) != set(METHODS) or any(len(v) != len(x) or any(not math.isfinite(a) or a < 0 for a in v) for v in model.values()):
        raise ValueError('invalid model')
    scores = {m: sum(a*b for a,b in zip(model[m], x)) for m in METHODS}
    return min(scores, key=scores.get), scores


def measure(c):
    methods = {m: [] for m in METHODS}; orders = []; ref = None
    for rep in range(3):
        order = list(METHODS); random.Random(c['seed']*10+rep).shuffle(order); orders.append(order)
        for m in order:
            p = subprocess.run([sys.executable, '-S', __file__, '--arm', m, '--config', json.dumps(c)], capture_output=True, text=True, check=True, timeout=30)
            row = json.loads(p.stdout)
            if ref is None:
                ref = row['results']
            if row['results'] != ref:
                raise RuntimeError('non-equivalent method')
            methods[m].append(row)
    return dict(config=c, methods=methods, orders=orders, equivalent=True)


def assess(rows, lock):
    cases = []
    for row in rows:
        c = row['config']; times = actual(row); oracle = min(times,key=times.get)
        aware, pred = choose(c, lock['aware'], True); blind, bp = choose(c, lock['blind'], False)
        choices = dict(aware=aware, blind=blind, fixed=lock['fixed'])
        cases.append(dict(config=c, observed_rate=observed(c['prefix']), target_rate=observed(c['stream']),
                          choices=choices, oracle=oracle, times=times, aware_prediction=pred, blind_prediction=bp,
                          regret={k:times[m]/times[oracle]-1 for k,m in choices.items()}))
    def summary(subset):
        out = {}
        for k in ('aware','blind','fixed'):
            vals = [r['regret'][k] for r in subset]
            out[k] = dict(n=len(vals), exact=sum(r['choices'][k]==r['oracle'] for r in subset),
                          median=st.median(vals), mean=st.mean(vals), maximum=max(vals), within15=sum(v<=.15 for v in vals))
        return out
    totals = summary(cases); a,b = totals['aware'], totals['blind']
    equivalent = all(r['equivalent'] for r in rows)
    return dict(cases=cases, totals=totals, stable=summary(cases[:12]), drift=summary(cases[12:]),
                equivalent=equivalent, gate=equivalent and a['median']<=.1 and a['within15']/a['n']>=.8 and a['mean']<b['mean'])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stage',choices=('calibration','holdout')); p.add_argument('--output',type=Path)
    p.add_argument('--arm',choices=METHODS); p.add_argument('--config',type=json.loads); p.add_argument('--limit',type=int,default=16)
    a=p.parse_args()
    if a.arm:
        print(json.dumps(arm(a.config,a.arm))); return
    if not a.stage or a.output is None:
        p.error('--stage and --output required')
    a.output.mkdir(parents=True,exist_ok=True); path=a.output/f'{a.stage}.json'; lock=a.output/'model.json'
    configs=design(a.stage); report=dict(version=VERSION, design=configs, rows=[], status='partial')
    if path.exists():
        report=json.loads(path.read_text())
        if report['version']!=VERSION or report['design']!=configs:
            p.error('resume mismatch')
    if a.stage=='holdout':
        frozen=json.loads(lock.read_text())
        if frozen['version']!=VERSION or frozen['seeds']!=[r['seed'] for r in design('calibration')]:
            p.error('invalid calibration lock')
    done={r['config']['seed'] for r in report['rows']}
    for c in [c for c in configs if c['seed'] not in done][:a.limit]:
        report['rows'].append(measure(c)); save(path,report); print(a.stage,c['seed'],flush=True)
    if len(report['rows'])==len(configs):
        report['status']='completed'
        if a.stage=='calibration' and not lock.exists():
            rows=report['rows']; save(lock,dict(version=VERSION,seeds=[r['seed'] for r in configs],aware=fit(rows,True),blind=fit(rows,False),fixed=min(METHODS,key=lambda m:st.mean(actual(r)[m] for r in rows))))
        if a.stage=='holdout':
            report['assessment']=assess(report['rows'],frozen)
            print(json.dumps(report['assessment']['totals'],indent=2),flush=True)
        save(path,report)


if __name__=='__main__':
    main()
