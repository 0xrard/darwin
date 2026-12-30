"""Reproduce local entrypoint fitness tests using identical run/workload code.
Memory provider isolates search quality; subprocess validation is a separate CLI run.
"""
import argparse, json, statistics, random
from pathlib import Path
from rastrigin_benchmark import MemoryProvider
from darwin import run, MODES, paired
from workloads import get_workload


def compare(workload,size,seeds):
    rows=[]
    for seed in seeds:
        order=list(MODES); random.Random(seed+921).shuffle(order)
        for mode in order:
            p=MemoryProvider(get_workload(workload)); r=run(mode,seed,4,10,150,size,1,p,workload)
            assert not p.states and not p.points
            updates=sum(a['genome']!=b['genome'] for prev,cur in zip(r['history'],r['history'][1:]) for a,b in zip(prev['candidates'],cur['candidates']))
            rows.append({k:r[k] for k in ('mode','seed','best_cost','evaluations','initial_evaluations','branches')}|{'parameter_changes':updates,'exploration_slices':sum(reason.startswith('two low-gain') for g in r['history'][:-1] for reason in g.get('local_policy',{}).get('reasons',[]))})
    summary={m:statistics.mean(r['best_cost'] for r in rows if r['mode']==m) for m in MODES}
    comp={f'{b}_vs_{a}':paired(rows,seeds,a,b) for a,b in [('adaptive','refined-adaptive'),('refined-inherit','refined-adaptive'),('refined-adaptive-continue','refined-adaptive'),('refined-continue','refined-inherit'),('refined-continue','refined-adaptive-continue')]}
    return dict(provider='memory application checkpoint; same run and workload functions; not worker timings',workload=workload,seeds=seeds,population=4,generations=10,steps=150,size=size,summary=summary,comparisons=comp,runs=rows)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--output',type=Path,required=True); p.add_argument('--seed',type=int,required=True); p.add_argument('--seeds',type=int,default=10); a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    for workload,size in [('tsp',45),('rastrigin',20)]:
        report=compare(workload,size,list(range(a.seed,a.seed+a.seeds)))
        (a.output/f'{workload}.json').write_text(json.dumps(report,indent=2,allow_nan=False))
        print(workload,report['summary'],flush=True)
        print({k:(v['wins'],v['ties'],v['losses'],round(v['mean_relative_improvement_pct'],2)) for k,v in report['comparisons'].items()},flush=True)
