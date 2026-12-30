"""Execution boundary. Local checkpoints are application JSON, NOT VM snapshots."""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
import json, subprocess, sys, uuid
from workloads import get_workload

@dataclass(frozen=True)
class Candidate:
    id: str
    parent: str | None = None

class ExecutionProvider(Protocol):
    def start(self, problem_seed:int, n:int, seed:int) -> Candidate: ...
    def advance(self, machine:Candidate, genome:dict, steps:int, seed:int) -> dict: ...
    def snapshot(self, machine:Candidate) -> str: ...
    def fork(self, point:str, parent:Candidate) -> Candidate: ...
    def delete(self, machine:Candidate) -> None: ...
    def release(self, point:str) -> None: ...

class LocalProvider:
    name='local-process / application checkpoint'
    def __init__(self, root, workload="tsp"):
        self.workload=workload
        self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True)
        self.worker=Path(__file__).with_name('worker.py').resolve()
    def _path(self, key): return self.root/f'{key}.json'
    def _write(self,key,state):
        path=self._path(key); tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(state,allow_nan=False)); tmp.replace(path)
    def read(self,machine): return json.loads(self._path(machine.id).read_text())
    def start(self,problem_seed,n,seed):
        m=Candidate(uuid.uuid4().hex); self._write(m.id,get_workload(self.workload).initialize(problem_seed,n,seed)); return m
    def advance(self,machine,genome,steps,seed):
        request=dict(workload=self.workload,state=self.read(machine),genome=genome,steps=steps,seed=seed)
        try:
            result=subprocess.run([sys.executable,"-S",str(self.worker)],input=json.dumps(request),text=True,capture_output=True,check=True,timeout=120)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f'local worker failed (exit {exc.returncode}): {(exc.stderr or "")[-1200:]}') from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError('local worker exceeded 120-second timeout') from exc
        state=json.loads(result.stdout); self._write(machine.id,state); return state
    def snapshot(self,machine):
        point='point-'+uuid.uuid4().hex; self._write(point,self.read(machine)); return point
    def fork(self,point,parent):
        m=Candidate(uuid.uuid4().hex,parent.id); self._write(m.id,json.loads(self._path(point).read_text())); return m
    def delete(self,machine): self._path(machine.id).unlink(missing_ok=True)
    def release(self,point): self._path(point).unlink(missing_ok=True)
