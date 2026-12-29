"""Bound concurrency using user-supplied estimated resource budgets, not enforcement."""
from dataclasses import dataclass
import os
@dataclass(frozen=True)
class Scheduler:
    requested: int
    memory_budget_mb: int=512
    estimated_worker_mb: int=128
    def slots(self,population):
        if min(self.requested,self.memory_budget_mb,self.estimated_worker_mb,population)<1: raise ValueError('Positive resource budgets required')
        cap=self.memory_budget_mb//self.estimated_worker_mb
        if cap<1: raise ValueError('Budget cannot fit one estimated worker')
        cpu=len(os.sched_getaffinity(0)) if hasattr(os,'sched_getaffinity') else (os.cpu_count() or 1)
        return min(self.requested,cap,cpu,population)
