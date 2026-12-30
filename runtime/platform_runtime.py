"""Persistent single-job launcher. Linux host; no fake Virtax fallback."""
import fcntl, json, os, re, subprocess, sys, time, uuid
from pathlib import Path
from platform_sdk import Experiment, WORKLOADS
from durable_io import write
ROOT=Path(__file__).resolve().parent

class StoreDataError(RuntimeError):
    """Unreadable or inconsistent persistent state; fail closed."""


def read(path, default=None):
    try: return json.loads(path.read_text())
    except FileNotFoundError: return default
    except (ValueError, OSError) as exc: raise StoreDataError('unreadable persistent data: '+path.name) from exc


def metadata(p):
    m=read(p/'job.json')
    if not isinstance(m,dict) or m.get('id')!=p.name or m.get('status') not in ('queued','running','completed','failed','cancelled','interrupted','cleanup_required'):
        raise StoreDataError('missing or invalid job metadata: '+p.name)
    return m

class Store:
    def __init__(self,root): self.root=Path(root).resolve(); self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
    def folder(self,j):
        if not re.fullmatch(r'job-[0-9a-f]{12}',j): raise KeyError('unknown job')
        p=self.root/j
        if p.is_symlink() or not p.is_dir(): raise KeyError('unknown job')
        return p
    def start(self,cfg):
        if not isinstance(cfg,Experiment): raise TypeError('Experiment required')
        lock=open(self.root/'active.lock','a+')
        try:
            try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError: raise RuntimeError('another experiment is active')
            # Prevent new resource creation if previous job ended without verified cleanup.
            for old in self.list():
                if old['status'] in ('running','interrupted','cleanup_required','queued'): raise RuntimeError('unresolved prior job: '+old['id'])
            j='job-'+uuid.uuid4().hex[:12]; p=self.root/j; p.mkdir(mode=0o700)
            write(p/'job.json',dict(id=j,status='queued',created=time.time(),config=cfg.to_dict()))
            with (p/'runner.log').open('ab') as log:
                try: subprocess.Popen([sys.executable,str(ROOT/'platform_runtime.py'),str(p),str(lock.fileno())],pass_fds=(lock.fileno(),),stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                except Exception:
                    meta=read(p/'job.json'); meta['status']='failed'; write(p/'job.json',meta); raise
            return j
        finally: lock.close() # worker inherits locked open-file description
    def report(self,j):
        p=self.folder(j); paths=list((p/'engine').glob('run-*/report.json'))
        if not paths: return None
        if len(paths)!=1: raise StoreDataError('multiple reports for job: '+j)
        report=read(paths[0])
        if not isinstance(report,dict) or not isinstance(report.get('runs'),list):
            raise StoreDataError('invalid report for job: '+j)
        return report
    def status(self,j):
        p=self.folder(j); m=metadata(p); report=self.report(j)
        if m['status'] in ('queued','running'):
            # Lock ownership rather than stale PID decides whether runner survived.
            with open(self.root/'active.lock','a+') as lock:
                try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError: pass
                else:
                    m=metadata(p)
                    if m['status'] in ('queued','running'): m['status']='interrupted'; write(p/'job.json',m)
        m['cancel_requested']=(p/'cancel').exists(); m['report_available']=report is not None
        m['progress']=[dict(mode=r['mode'],seed=r['seed'],status=r['status'],rounds=sum(g.get('status')=='completed' for g in r['history']),latest=next((g for g in reversed(r['history']) if g.get('status')=='completed'),None)) for r in (report or {}).get('runs',[])]
        return m
    def list(self):
        rows=[]
        for p in sorted(self.root.glob('job-*'),reverse=True):
            if not re.fullmatch(r'job-[0-9a-f]{12}',p.name): continue
            if p.is_symlink() or not p.is_dir(): raise StoreDataError('invalid job directory: '+p.name)
            rows.append(self.status(p.name))
        return rows
    def cancel(self,j):
        p=self.folder(j); m=self.status(j)
        if m['status'] not in ('queued','running'): raise RuntimeError('job is not active')
        (p/'cancel').touch(); return self.status(j)
    def resources(self,j):
        p=self.folder(j); rows=[]
        for x in sorted((p/'engine').glob('run-*/*/resources/resources.json')):
            row=read(x)
            if not isinstance(row,dict) or not isinstance(row.get('resources'),dict) or 'pending' not in row:
                raise StoreDataError('invalid resource journal')
            rows.append(row)
        return rows
    def reconcile(self,j=None,include_clean=False):
        from reconcile import reconcile_job, reconcile_store
        return reconcile_store(self,include_clean=include_clean) if j is None else reconcile_job(self,j)

def worker(p,lock_fd):
    # Keep lock fd open throughout worker lifetime and inherited by engine child.
    m=metadata(p); cfg=Experiment(**m['config']); m.update(status='running',started=time.time()); write(p/'job.json',m)
    try:
        if (p/'cancel').exists(): m['status']='cancelled'; return
        cmd=[sys.executable,'-u',str(ROOT/WORKLOADS[cfg.workload]['engine']),*cfg.command(p/'engine',p/'cancel')]
        with (p/'engine.log').open('ab') as log:
            code=subprocess.call(cmd,stdout=log,stderr=subprocess.STDOUT,cwd=ROOT,pass_fds=(lock_fd,))
        m['exit_code']=code
        r=Store(p.parent).report(p.name); journals=Store(p.parent).resources(p.name)
        dirty=any(x.get('pending') or any(x.get('resources',{}).values()) for x in journals)
        dirty=dirty or any(x.get('cleanup_errors') or x.get('pending') or any(x.get('remaining_resources',{}).values()) for x in (r or {}).get('runs',[]))
        if dirty or not r: m['status']='cleanup_required' if dirty else 'interrupted'
        elif code==0 and r.get('status') in ('completed','cancelled'): m['status']=r['status']
        elif r.get('status')=='failed': m['status']='failed'
        else: m['status']='interrupted'
    except Exception as e: m.update(status='interrupted',error=str(e))
    finally: m['finished']=time.time(); write(p/'job.json',m)
if __name__=='__main__':
    os.umask(0o077)
    worker(Path(sys.argv[1]),int(sys.argv[2]))
