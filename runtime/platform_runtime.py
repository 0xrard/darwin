"""Persistent single-job launcher. Linux host; no fake Virtax fallback."""
import fcntl, json, os, re, subprocess, sys, time, uuid
from pathlib import Path
from platform_sdk import Experiment, WORKLOADS
ROOT=Path(__file__).resolve().parent

def read(path, default=None):
    try: return json.loads(path.read_text())
    except FileNotFoundError: return default

def write(path,obj):
    tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with os.fdopen(os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:
            json.dump(obj,f,indent=2,allow_nan=False)
        tmp.replace(path)
    finally: tmp.unlink(missing_ok=True)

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
        return read(paths[0]) if len(paths)==1 else None
    def status(self,j):
        p=self.folder(j); m=read(p/'job.json'); report=self.report(j)
        if m['status'] in ('queued','running'):
            # Lock ownership rather than stale PID decides whether runner survived.
            with open(self.root/'active.lock','a+') as lock:
                try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError: pass
                else:
                    m=read(p/'job.json')
                    if m['status'] in ('queued','running'): m['status']='interrupted'; write(p/'job.json',m)
        m['cancel_requested']=(p/'cancel').exists(); m['report_available']=report is not None
        m['progress']=[dict(mode=r['mode'],seed=r['seed'],status=r['status'],rounds=sum(g.get('status')=='completed' for g in r['history']),latest=next((g for g in reversed(r['history']) if g.get('status')=='completed'),None)) for r in (report or {}).get('runs',[])]
        return m
    def list(self): return [self.status(p.name) for p in sorted(self.root.glob('job-*'),reverse=True) if (p/'job.json').is_file()]
    def cancel(self,j):
        p=self.folder(j); m=self.status(j)
        if m['status'] not in ('queued','running'): raise RuntimeError('job is not active')
        (p/'cancel').touch(); return self.status(j)
    def resources(self,j):
        p=self.folder(j); return [read(x) for x in sorted((p/'engine').glob('run-*/*/resources/resources.json'))]

def worker(p,lock_fd):
    # Keep lock fd open throughout worker lifetime and inherited by engine child.
    m=read(p/'job.json'); cfg=Experiment(**m['config']); m.update(status='running',started=time.time()); write(p/'job.json',m)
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
