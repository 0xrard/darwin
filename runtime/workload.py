"""Stateful travelling-salesperson search; one objective evaluation per step."""
import json, math, random, sys

def cities(seed, n):
    rng = random.Random(seed)
    return [(rng.random()*100, rng.random()*100) for _ in range(n)]

def length(route, points):
    return sum(math.dist(points[a], points[b]) for a,b in zip(route, route[1:]+route[:1]))

def initialize(problem_seed, n, seed):
    rng=random.Random(seed); route=list(range(n)); rng.shuffle(route)
    points=cities(problem_seed,n); score=length(route,points)
    return dict(problem_seed=problem_seed,n=n,route=route,cost=score,best=route[:],best_cost=score,steps=0)

def advance(state, genome, steps, seed):
    rng=random.Random(seed); points=cities(state['problem_seed'],state['n'])
    route=state['route'][:]; cost=state['cost']; best=state['best'][:]; best_cost=state['best_cost']
    for i in range(steps):
        a,b=sorted(rng.sample(range(len(route)),2))
        operator=genome.get('operator','reverse')
        if operator=='reverse': candidate=route[:a]+route[a:b+1][::-1]+route[b+1:]
        elif operator=='swap':
            candidate=route[:]; candidate[a],candidate[b]=candidate[b],candidate[a]
        elif operator=='relocate':
            candidate=route[:]; candidate.insert(b,candidate.pop(a))
        else: raise ValueError('unknown TSP operator')
        c=length(candidate,points)
        temp=max(.001,genome['temperature'] * genome['cooling']**i)
        if c<=cost or rng.random()<math.exp(-(c-cost)/temp): route,cost=candidate,c
        if cost<best_cost: best,best_cost=route[:],cost
    return dict(state,route=route,cost=cost,best=best,best_cost=best_cost,steps=state['steps']+steps)

if __name__=='__main__':
    request=json.load(sys.stdin)
    state=advance(request['state'],request['genome'],request['steps'],request['seed'])
    json.dump(state,sys.stdout,allow_nan=False)
