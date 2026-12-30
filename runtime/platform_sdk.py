"""DARWIN 0.7: typed configuration and guest contract for the built-in runtime."""
from dataclasses import dataclass, asdict
from typing import Protocol
import math, re

PLATFORM_VERSION = "0.9.3-rc1"

WORKLOADS = {'multi-tsp': {'title':'Multi-process route optimization','workers':2,'processes':3,'engine':'adaptive_lab.py','provider':'Virtax','memory_mib_per_vm':1024,'max_active_vms':3,'operators':['reverse','swap','relocate']}, 'queue-recovery': {'title':'Queue recovery counterfactual (experimental)','engine':'queue_virtax.py','provider':'Virtax','memory_mib_per_vm':1024,'max_active_vms':2,'policies':['fifo','deadline','shortest']}}

WORKLOADS['placement-recovery'] = {'title':'Shard placement checkpoint comparison (experimental)','engine':'placement_compare.py','provider':'Virtax','memory_mib_per_vm':1024,'max_active_vms':2,'policies':[.15,.65,1.]}

WORKLOADS['tsp-equal-time'] = {'title':'TSP equal-time comparison (experimental)','engine':'equal_time.py','provider':'Virtax','memory_mib_per_vm':1024,'max_active_vms':2}

class GuestContract(Protocol):
    """Host-side adapter contract. Guest state is read, not serialized to restore."""
    def state(self) -> dict: ...
    def advance(self, steps:int, temperature:float, operator:str) -> dict: ...

@dataclass(frozen=True)
class Experiment:
    network: str
    workload: str = 'multi-tsp'
    mode: str = 'cost'
    seeds: tuple = (42,)
    size: int = 45
    warmup: int = 300
    steps: int = 300
    generations: int = 3
    max_forks: int = 6
    max_evaluations: int = 4200
    max_seconds: float = 0
    gain_threshold: float = .02
    overhead_ratio: float = .5
    def __post_init__(self):
        if not isinstance(self.network,str) or not re.fullmatch(r'net_[a-zA-Z0-9]+',self.network): raise ValueError('invalid network ID')
        if self.workload not in WORKLOADS: raise ValueError('unknown workload')
        if self.workload=='queue-recovery':
            if self.mode not in ('queue-compare','queue-reuse-compare'): raise ValueError('queue-recovery requires queue comparison mode')
        elif self.workload=='placement-recovery':
            if self.mode!='placement-compare': raise ValueError('placement-recovery requires placement-compare')
        elif self.workload=='tsp-equal-time':
            if self.mode!='equal-time': raise ValueError('tsp-equal-time requires equal-time')
        elif self.mode not in ('fixed','diversity','cost','continue-only','scheduled-skip','adaptive-continue','continue-first','compare','ablation','refinement'): raise ValueError('unknown workload or mode')
        if not isinstance(self.seeds,(tuple,list)) or not 1<=len(self.seeds)<=5 or any(type(x)!=int or not 0<=x<1000000 for x in self.seeds) or len(set(self.seeds))!=len(self.seeds): raise ValueError('invalid seeds')
        object.__setattr__(self,'seeds',tuple(self.seeds))
        if type(self.warmup)!=int or type(self.steps)!=int: raise ValueError('invalid step counts')
        for name,lo,hi in [('size',4,150),('warmup',1,3000),('steps',1,3000),('generations',1,10),('max_forks',0,20),('max_evaluations',3*(self.warmup+self.steps) if self.workload=='queue-recovery' else 2*self.warmup+4*self.steps,3000000 if self.workload=='tsp-equal-time' else 150000)]:
            val=getattr(self,name)
            if type(val)!=int or not lo<=val<=hi: raise ValueError('invalid '+name)
        for name,hi in [('max_seconds',3600),('gain_threshold',1),('overhead_ratio',1)]:
            v=getattr(self,name)
            if type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=hi: raise ValueError('invalid '+name)
        if self.workload=='tsp-equal-time' and not (self.size==100 and self.warmup==3000 and self.steps==3000 and self.generations==1 and self.max_forks==6 and self.max_evaluations==3000000 and self.max_seconds in (15,30,60)): raise ValueError('invalid frozen equal-time parameters')
        if self.workload=='placement-recovery' and not (4<=self.size<=64 and 1<=self.warmup<=2000 and 1<=self.steps<=20 and self.generations==1 and self.max_forks>=3 and self.max_evaluations>=8*self.warmup+12*self.steps and self.max_seconds==0): raise ValueError('invalid placement comparison limits or budget')
        if self.workload=='queue-recovery' and self.mode=='queue-reuse-compare' and self.max_evaluations<7*self.warmup+9*self.steps: raise ValueError('reused comparison requires total per-seed tick budget')
        if self.workload=='queue-recovery' and (self.generations!=1 or self.steps<3 or self.max_forks<3 or self.max_evaluations<3*(self.warmup+self.steps) or self.max_seconds!=0): raise ValueError('queue requires one generation, three forks, sufficient tick budget, and no soft time limit')
    def command(self, output, cancel_file):
        if self.workload=='tsp-equal-time':
            return ['--network',self.network,'--seeds',*map(str,self.seeds),'--size',str(self.size),'--warmup',str(self.warmup),'--steps',str(self.steps),'--max-forks',str(self.max_forks),'--max-evaluations',str(self.max_evaluations),'--max-seconds',str(self.max_seconds),'--output',str(output),'--cancel-file',str(cancel_file),'--confirm']
        if self.workload=='placement-recovery':
            return ['--network',self.network,'--seeds',*map(str,self.seeds),'--size',str(self.size),'--warmup',str(self.warmup),'--steps',str(self.steps),'--output',str(output),'--cancel-file',str(cancel_file),'--confirm']
        if self.workload=='queue-recovery':
            return ['--network',self.network,'--seeds',*map(str,self.seeds),'--warmup',str(self.warmup),'--steps',str(self.steps),'--output',str(output),'--cancel-file',str(cancel_file),'--confirm',*(['--include-reused'] if self.mode=='queue-reuse-compare' else [])]
        a=['--network',self.network,'--mode',self.mode,'--seeds',*map(str,self.seeds)]
        for k in ('size','warmup','steps','generations','max_forks','max_evaluations','max_seconds','gain_threshold','overhead_ratio'):
            a.extend(['--'+k.replace('_','-'),str(getattr(self,k))])
        return [*a,'--output',str(output),'--cancel-file',str(cancel_file),'--confirm']
    def to_dict(self): return asdict(self)
