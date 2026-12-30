"""DARWIN local v0.3-experimental: workload SDK, adaptive evolution, bounded local execution."""
import argparse, concurrent.futures, json, random, statistics, tempfile, time
from pathlib import Path
from providers import LocalProvider
from workloads import get_workload, REGISTRY
from scheduler import Scheduler
from local_intelligence import MODES as REFINED_MODES, bounded, plan
LEGACY_MODES=('random','mutation','inherit','adaptive')
MODES=LEGACY_MODES+REFINED_MODES

def run(mode,seed,population,generations,steps,n,workers,provider,workload='tsp'):
    if mode not in MODES: raise ValueError('Unknown mode')
    w=get_workload(workload); init_rng=random.Random(seed); mutation_rng=random.Random(seed+91823)
    machines=[]; genomes=[]; history=[]; branches=0; best=float('inf'); t=time.perf_counter(); all_machines=[]; points=[]; stagnant=0
    refined=mode in REFINED_MODES; sources=[None]*population
    try:
        for i in range(population):
            m=provider.start(seed,n,seed*1000+i); machines.append(m); all_machines.append(m); genomes.append(w.initial_genome(init_rng))
        if refined: genomes=[bounded(g,workload) for g in genomes]
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for gen in range(generations):
                futures=[pool.submit(provider.advance,m,genomes[i],steps,seed*100000+gen*population+i) for i,m in enumerate(machines)]
                states=[f.result() for f in futures]
                rank=sorted(range(population),key=lambda i:(states[i]['best_cost'],i)); new=min(best,states[rank[0]]['best_cost'])
                stagnant=stagnant+1 if new>=best-1e-9 else 0; best=new
                # Genome diversity is normalized to each parameter's permitted range.
                diversity=w.diversity(genomes)
                strength=min(3.,1.+.5*stagnant+(.5 if diversity<.1 else 0.)) if mode=='adaptive' else 1.
                record={'generation':gen+1,'best_cost':best,'evaluations':(gen+1)*population*steps,'genome_diversity':diversity,'mutation_strength':strength,'stagnant_generations':stagnant,
                        'candidates':[{'id':m.id,'parent':m.parent,'slot':i,'best_cost':states[i]['best_cost'],'genome':genomes[i].copy(),'inherited_path_steps':states[i]['steps']} for i,m in enumerate(machines)],'events':[]}
                if refined:
                    next_genomes,policy=plan(genomes,states,sources,history,workload,'adaptive' in mode)
                    record['local_policy']=policy
                    sources=[s['best_cost'] for s in states]
                history.append(record)
                if gen==generations-1 or mode=='random': continue
                count=max(1,population//4); elites=rank[:count]; losers=rank[-count:]
                if refined:
                    record['local_policy']['next_genomes']=next_genomes
                    genomes=next_genomes
                    if mode.endswith('continue'): continue
                for i in losers:
                    j=mutation_rng.choice(elites)
                    if not refined: genomes[i]=w.mutate(genomes[j],mutation_rng,strength)
                    event={'slot':i,'donor':machines[j].id,'replaced':machines[i].id,'mode':mode,'genome':genomes[i].copy()}
                    if mode in ('inherit','adaptive','refined-inherit','refined-adaptive'):
                        point=provider.snapshot(machines[j]); points.append(point)
                        child=provider.fork(point,machines[j]); all_machines.append(child)
                        provider.delete(machines[i]); machines[i]=child; branches+=1
                        event.update(child=child.id,point=point); provider.release(point)
                        if refined: sources[i]=states[j]['best_cost']
                    record['events'].append(event)
        return {'mode':mode,'seed':seed,'best_cost':best,'evaluations':population*generations*steps,'initial_evaluations':population,'branches':branches,'seconds':time.perf_counter()-t,'history':history}
    finally:
        for m in all_machines: provider.delete(m)
        for p in points: provider.release(p)

def paired(rows,seeds,base,target):
    lookup={(r['mode'],r['seed']):r['best_cost'] for r in rows}; pairs=[(lookup[base,s],lookup[target,s]) for s in seeds]; diffs=[b-i for b,i in pairs]; rng=random.Random(2026)
    boot=sorted(statistics.mean(rng.choices(diffs,k=len(diffs))) for _ in range(2000))
    relative=[(b-i)/abs(b)*100 for b,i in pairs if abs(b)>1e-12]
    return {'mean_absolute_improvement':statistics.mean(diffs),'mean_relative_improvement_pct':statistics.mean(relative) if relative else None,'relative_pairs':len(relative),'paired_bootstrap_95pct_interval_absolute':[boot[50],boot[1949]],'wins':sum(d>1e-9 for d in diffs),'ties':sum(abs(d)<=1e-9 for d in diffs),'losses':sum(d< -1e-9 for d in diffs),'target':target,'base':base,'definition':'improvement = base_cost - target_cost; positive means target found a lower (better) cost than base; wins/ties/losses are counted for target against base per seed'}

def main():
    import sys
    if sys.argv[1:2]==['dynamic']:
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'research'))
        from dynamic_refined import main as dynamic_main
        return dynamic_main(sys.argv[2:])
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('command',choices=['demo','benchmark']); p.add_argument('--population',type=int,default=4); p.add_argument('--generations',type=int,default=5); p.add_argument('--steps',type=int,default=200); p.add_argument('--cities','--size',dest='size',type=int,default=45); p.add_argument('--workers',type=int,default=2); p.add_argument('--memory-budget-mb',type=int,default=512); p.add_argument('--worker-mb',type=int,default=128); p.add_argument('--seeds',type=int,default=10); p.add_argument('--seed',type=int,default=42); p.add_argument('--output',default='reports'); p.add_argument('--workload',choices=REGISTRY,default='tsp'); p.add_argument('--mode',choices=MODES,default='adaptive'); p.add_argument('--suite',choices=('all','legacy','refined'),default='all',help='benchmark arms; legacy reproduces v0.2'); a=p.parse_args()
    if not (2<=a.population<=64 and 1<=a.generations<=100 and 1<=a.steps<=100000 and 4<=a.size<=1000 and 1<=a.workers<=64 and 1<=a.seeds<=1000 and a.seed>=0): p.error('Invalid parameter range')
    try: slots=Scheduler(a.workers,a.memory_budget_mb,a.worker_mb).slots(a.population)
    except ValueError as e: p.error(str(e))
    rows=[]; modes=[a.mode] if a.command=='demo' else {'all':MODES,'legacy':LEGACY_MODES,'refined':REFINED_MODES}[a.suite]; seeds=[a.seed] if a.command=='demo' else list(range(a.seed,a.seed+a.seeds))
    print(f'DARWIN local v0.3-experimental | LOCAL PROCESS | workload={a.workload} | slots={slots} | no Virtax measurements',flush=True)
    for seed in seeds:
        for mode in modes:
            with tempfile.TemporaryDirectory(prefix='darwin-') as root:
                r=run(mode,seed,a.population,a.generations,a.steps,a.size,slots,LocalProvider(root,a.workload),a.workload); rows.append(r)
            print(f"seed={seed} {mode:8s} | fitness={r['best_cost']:.3f} | evaluations={r['evaluations']} | forks={r['branches']} | {r['seconds']:.2f}s",flush=True)
            if a.command=='demo':
                for g in r['history']: print(f"  Generation {g['generation']}: best={g['best_cost']:.3f}, mutation={g['mutation_strength']:.2f}, inheritance events={len(g['events'])}")
    summary={m:{'mean_best_cost':statistics.mean(r['best_cost'] for r in rows if r['mode']==m),'median_best_cost':statistics.median(r['best_cost'] for r in rows if r['mode']==m),'mean_seconds':statistics.mean(r['seconds'] for r in rows if r['mode']==m)} for m in modes}
    comparisons={f'{target}_vs_{base}':paired(rows,seeds,base,target) for target,base in [('inherit','random'),('inherit','mutation'),('adaptive','random'),('adaptive','inherit'),('inherit','refined-inherit'),('adaptive','refined-adaptive'),('refined-inherit','refined-adaptive'),('refined-continue','refined-adaptive-continue'),('refined-continue','refined-inherit'),('refined-adaptive-continue','refined-adaptive')] if base in modes and target in modes} if a.command=='benchmark' else {}
    report={'version':'local-0.3-experimental','provider':'local application checkpoint; not Virtax','workload':a.workload,'objective':'minimize','settings':vars(a),'effective_workers':slots,'scheduler_policy':'estimated budget only; no hard memory enforcement','summary':summary,'comparisons':comparisons,'runs':rows}
    out=Path(a.output); out.mkdir(parents=True,exist_ok=True); path=out/f'{a.command}-{a.workload}.json'; path.write_text(json.dumps(report,indent=2,allow_nan=False)); print('\nSummary:',json.dumps(summary,indent=2)); print('Paired comparisons:',json.dumps(comparisons,indent=2)); print('\nPer-mode summary (lower is better): mean / median')
    for m,v in summary.items(): print(f'  {m:26s} {v["mean_best_cost"]:12.3f} / {v["median_best_cost"]:12.3f}')
    print('Paired record (target vs base): improvement=base-target; W/T/L are target results')
    for k,c in comparisons.items(): print(f'  {k:50s} W/T/L {c["wins"]}/{c["ties"]}/{c["losses"]}')
    print('Report:',path)
if __name__=='__main__': main()
