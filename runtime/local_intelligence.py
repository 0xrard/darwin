"""Experimental population controller for the local application-checkpoint engine.
Not a Virtax scheduler. Factorial controls keep proposal family and budget matched.
"""
import statistics

MODES=('refined-inherit','refined-continue','refined-adaptive','refined-adaptive-continue')


def bounded(genome, workload):
    g=dict(genome)
    lo,hi=(.25,4.) if workload=='tsp' else (.05,8.)
    g['temperature']=max(lo,min(hi,g['temperature']))
    if workload=='rastrigin': g['multiscale']=True
    return g


def plan(genomes, states, sources, history, workload, adaptive):
    """Only use gains attributable to the actual starting state of each slice."""
    gains=[None if b is None else max(0.,(b-s['best_cost'])/max(abs(b),1e-12))
           for b,s in zip(sources,states)]
    positive=[g for row in history[-3:] for g in row.get('local_policy',{}).get('slice_gains',[]) if g is not None and g>0]
    positive.extend(g for g in gains if g is not None and g>0)
    threshold=max(.001,min(.01,.15*statistics.median(positive))) if positive else .001
    observations={}
    for row in history[-3:]:
        for c,gain in zip(row['candidates'],row.get('local_policy',{}).get('slice_gains',[])):
            if gain is not None: observations.setdefault(c['genome']['temperature'],[]).append(gain)
    for genome,gain in zip(genomes,gains):
        if gain is not None: observations.setdefault(genome['temperature'],[]).append(gain)
    scores={t:statistics.mean(v) for t,v in observations.items()}
    productive=[t for t,v in scores.items() if v>0]
    anchor=min(productive,key=lambda t:(-scores[t],t)) if productive else min(g['temperature'] for g in genomes)
    current=[g for g in gains if g is not None]
    competitive=max(threshold,statistics.median(current)) if current else threshold
    next_genomes=[]; reasons=[]
    for i,g in enumerate(genomes):
        q=dict(g); recent=history[-1]['local_policy']['slice_gains'][i] if history else None
        if not adaptive: reason='fixed bounded proposal'
        elif gains[i] is None: reason='collect slice history'
        elif recent is not None and gains[i]<threshold and recent<threshold:
            # Alternate exploitation and a bounded exploration step, not shuffled-order drift.
            q['temperature']=anchor*(.5 if i%2==0 else 2.)
            if workload=='tsp': q['operator']='reverse' if i%2==0 else ('relocate' if len(history)%2 else 'swap')
            reason='two low-gain slices: bounded exploration'
        elif gains[i]<competitive:
            q['temperature']=anchor*(.5 if i%2==0 else 1.)
            reason='below median slice gain: exploit observed temperature'
        else: reason='retain productive parameters'
        next_genomes.append(bounded(q,workload)); reasons.append(reason)
    return next_genomes,dict(slice_gains=gains,threshold=threshold,competitive_gain=competitive,anchor=anchor,reasons=reasons,
                             temperature_mean_gain={str(t):v for t,v in scores.items()})
