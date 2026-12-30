"""Research-only Rastrigin proposal comparison; identical legacy evolution loop.
In-memory application state, not a VM or timing benchmark. No optimum oracle.
"""
import argparse
import copy
import json
import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from darwin import run, paired
from providers import Candidate
from workloads import Rastrigin, REGISTRY


class MultiscaleRastrigin(Rastrigin):
    def advance(self, state, genome, steps, seed):
        rng = random.Random(seed)
        x, cost = state['x'][:], state['cost']
        best, best_cost = state['best'][:], state['best_cost']
        for i in range(steps):
            t = max(.001, genome['temperature'] * genome['cooling'] ** i)
            sigma = min(2., max(.02, math.sqrt(t)*.25))
            # Mix local refinement and larger basin-crossing moves, no extra evaluations.
            scale = rng.choice((.25, 1., 1., 4.))
            y = x[:]; j = rng.randrange(len(y))
            y[j] = max(-5.12, min(5.12, y[j] + rng.gauss(0, min(2., sigma*scale))))
            c = self.objective(y)
            if c <= cost or rng.random() < math.exp(-(c-cost)/t): x, cost = y, c
            if cost < best_cost: best, best_cost = x[:], cost
        return dict(x=x,cost=cost,best=best,best_cost=best_cost,steps=state['steps']+steps)


class MemoryProvider:
    def __init__(self, workload): self.w=workload; self.states={}; self.points={}; self.n=0
    def ident(self): self.n+=1; return str(self.n)
    def start(self, problem_seed, n, seed):
        m=Candidate(self.ident()); self.states[m.id]=self.w.initialize(problem_seed,n,seed); return m
    def advance(self, machine, genome, steps, seed):
        self.states[machine.id]=self.w.advance(self.states[machine.id],genome,steps,seed)
        return self.states[machine.id]
    def snapshot(self, machine):
        p=self.ident(); self.points[p]=copy.deepcopy(self.states[machine.id]); return p
    def fork(self, point, parent):
        m=Candidate(self.ident(),parent.id); self.states[m.id]=copy.deepcopy(self.points[point]); return m
    def delete(self, machine): self.states.pop(machine.id,None)
    def release(self, point): self.points.pop(point,None)


MODES = ('random','inherit','adaptive','multiscale-inherit','multiscale-adaptive')


def compare(seeds, size=20, generations=8, steps=150):
    rows=[]
    for seed in seeds:
        order=list(MODES); random.Random(seed+451).shuffle(order)
        for label in order:
            w=MultiscaleRastrigin() if label.startswith('multiscale-') else Rastrigin()
            key='rastrigin-research'; REGISTRY[key]=w
            try:
                provider=MemoryProvider(w)
                r=run(label.removeprefix('multiscale-'),seed,4,generations,steps,size,1,provider,key)
                assert not provider.states and not provider.points
            finally: REGISTRY.pop(key,None)
            rows.append({k:r[k] for k in ('seed','best_cost','evaluations','initial_evaluations','branches')}|{'mode':label})
    summary={m:statistics.mean(r['best_cost'] for r in rows if r['mode']==m) for m in MODES}
    comparisons={f'{b}_vs_{a}':paired(rows,seeds,a,b) for a,b in [('adaptive','multiscale-adaptive'),('inherit','multiscale-inherit'),('multiscale-inherit','multiscale-adaptive'),('random','multiscale-adaptive')]}
    return dict(seeds=seeds,settings=dict(size=size,generations=generations,steps=steps,population=4),runs=rows,mean_fitness=summary,comparisons=comparisons)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--output',type=Path,required=True); a=p.parse_args()
    # Candidate frozen before both sets. No parameter selection using holdout.
    report=dict(provider='in-memory application checkpoint; legacy evolution loop; not Virtax',development=compare(list(range(2301,2313))),holdout=compare(list(range(3301,3321))))
    a.output.write_text(json.dumps(report,indent=2,allow_nan=False)); print(json.dumps({k:v['mean_fitness'] for k,v in report.items() if isinstance(v,dict)},indent=2))
