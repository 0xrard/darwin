"""Workload contract and built-in implementations. Lower fitness is better."""
from typing import Protocol
import math, random, statistics
import workload as tsp

class Workload(Protocol):
    name: str
    def initialize(self, problem_seed: int, size: int, seed: int) -> dict: ...
    def advance(self, state: dict, genome: dict, steps: int, seed: int) -> dict: ...
    def initial_genome(self, rng: random.Random) -> dict: ...
    def diversity(self, genomes: list[dict]) -> float: ...
    def mutate(self, genome: dict, rng: random.Random, strength: float) -> dict: ...

class AnnealingGenome:
    def diversity(self, genomes):
        return (statistics.pstdev([g["temperature"] for g in genomes])/29.95 + statistics.pstdev([g["cooling"] for g in genomes])/.03)/2
    def initial_genome(self,rng):
        return {'temperature':10**rng.uniform(-1,1.3),'cooling':rng.uniform(.98,1)}
    def mutate(self,g,rng,strength):
        return {'temperature':min(30,max(.05,g['temperature']*rng.choice([.5,.8,1.25,2])**strength)),
                'cooling':min(1,max(.97,g['cooling']+strength*rng.choice([-.005,-.002,.002,.005])))}

class TSP(AnnealingGenome):
    name='tsp'
    initialize=staticmethod(tsp.initialize)
    advance=staticmethod(tsp.advance)

class Rastrigin(AnnealingGenome):
    name='rastrigin'
    @staticmethod
    def objective(x):
        return max(0.,10*len(x)+sum(v*v-10*math.cos(2*math.pi*v) for v in x))
    def initialize(self,problem_seed,size,seed):
        rng=random.Random(seed); x=[rng.uniform(-5.12,5.12) for _ in range(size)]; cost=self.objective(x)
        return dict(x=x,cost=cost,best=x[:],best_cost=cost,steps=0)
    def advance(self,state,genome,steps,seed):
        rng=random.Random(seed); x=state['x'][:]; cost=state['cost']; best=state['best'][:]; best_cost=state['best_cost']
        for i in range(steps):
            t=max(.001,genome['temperature']*genome['cooling']**i)
            sigma=min(2.,max(.02,math.sqrt(t)*.25))
            if genome.get('multiscale',False): sigma=min(2.,sigma*rng.choice((.25,1.,1.,4.)))
            y=x[:]; j=rng.randrange(len(y)); y[j]=max(-5.12,min(5.12,y[j]+rng.gauss(0,sigma)))
            c=self.objective(y)
            if c<=cost or rng.random()<math.exp(-(c-cost)/t): x,cost=y,c
            if cost<best_cost: best,best_cost=x[:],cost
        return dict(x=x,cost=cost,best=best,best_cost=best_cost,steps=state['steps']+steps)

REGISTRY={'tsp':TSP(),'rastrigin':Rastrigin()}
def get_workload(name): return REGISTRY[name]
