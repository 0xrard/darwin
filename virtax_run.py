"""DARWIN 0.3: actual Virtax CLI orchestration; no mock fallback."""
import argparse, concurrent.futures, ipaddress, json, os, random, re, subprocess, time, uuid
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from workloads import get_workload

ROOT=Path(__file__).resolve().parent
IMAGE='docker.io/library/python:3.12-slim'
ANSI=re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')

def extract_id(output,prefix):
    m=re.search(r'^\s*ID:\s*('+prefix+r'_[a-zA-Z0-9]+)\b',ANSI.sub('',output),re.M)
    if not m: raise RuntimeError('Cannot parse '+prefix+' ID; inspect vx output: '+output[:400])
    return m.group(1)

def extract_ip(output,network):
    for line in ANSI.sub('',output).splitlines():
        if network in line and 'eth0' in line:
            for word in re.findall(r'\b(?:\d{1,3}\.){3}\d{1,3}\b',line):
                ip=ipaddress.ip_address(word)
                if ip.is_private: return str(ip)
    raise RuntimeError('No private IP found for eth0; inspect vx machine get')

def guest_source():
    # The existing v0.2 solver is embedded verbatim, except for its CLI entry point.
    return (ROOT/'workload.py').read_text().split("if __name__=='__main__':")[0]+'\n'+(ROOT/'guest.py').read_text()+'\nserve()\n'

class VX:
    def __init__(self,network,folder,timeout=180):
        self.network=network; self.folder=Path(folder); self.folder.mkdir(parents=True,exist_ok=True)
        self.prefix='darwin04-'+uuid.uuid4().hex[:10]; self.timeout=timeout
        self.resources={'machines':{},'disks':{},'points':{}}; self.events=[]; self.pending=None
        self.remove={}; self.save()
    def save(self):
        p=self.folder/'resources.json'; t=p.with_suffix('.tmp')
        t.write_text(json.dumps(dict(prefix=self.prefix,resources=self.resources,pending=self.pending,events=self.events),indent=2)); t.replace(p)
    def cmd(self,*args):
        t=time.monotonic()
        try:
            p=subprocess.run(['vx',*args],capture_output=True,text=True,timeout=self.timeout,env={**os.environ,'NO_COLOR':'1','TERM':'dumb','COLUMNS':'240'})
            out=ANSI.sub('',p.stdout+'\n'+p.stderr)
            self.events.append({'op':' '.join(args[:2]),'seconds':time.monotonic()-t,'exit':p.returncode}); self.save()
            if p.returncode: raise RuntimeError('vx '+ ' '.join(args[:2])+' failed: '+out[-1200:])
            return out
        except subprocess.TimeoutExpired as e:
            self.events.append({'op':' '.join(args[:2]),'seconds':time.monotonic()-t,'timeout':True}); self.save()
            raise RuntimeError('vx timed out; operation may still be running. Check resource prefix '+self.prefix) from e
    def preflight(self):
        self.cmd('node','list'); self.cmd('machine','list')
        for kind in ('machine','disk','point'):
            for verb in ('remove','rm','delete'):
                try: self.cmd(kind,verb,'--help'); self.remove[kind]=verb; break
                except RuntimeError: continue
            if kind not in self.remove: raise RuntimeError('No supported removal command for '+kind)
        help=self.cmd('machine','stop','--help')
        if '--wait' not in help or '--force' not in help: raise RuntimeError('Cannot confirm stop --force --wait; no resources created')
    def create(self,kind,prefix,args,name):
        self.pending={'kind':kind,'name':name}; self.save()
        out=self.cmd(*args); ident=extract_id(out,prefix)
        self.resources[kind][ident]={'name':name}; self.pending=None; self.save(); return ident,out
    def fresh(self,problem,size,seed,mode):
        name=self.prefix+'-'+uuid.uuid4().hex[:8]
        disk,_=self.create('disks','dsk',('disk','from-image',IMAGE,'--name',name+'-boot'),name+'-boot')
        self.cmd('disk','wait',disk)
        return self.machine(name,disk,('--cpus','1','--memory','1G'),('python','-u','-c',guest_source(),str(problem),str(size),str(seed),mode))
    def machine(self,name,disk,opts,command=()):
        args=['machine','create','--name',name,'--net','eth0='+self.network,*opts,disk]
        if command: args+=['--',*command]
        m,out=self.create('machines','mch',args,name)
        self.resources['machines'][m]['disk']=disk; self.save()
        try: ip=extract_ip(out,self.network)
        except RuntimeError: ip=extract_ip(self.cmd('machine','get',m),self.network)
        self.resources['machines'][m]['ip']=ip; self.save()
        self.ready(m); return m
    def http(self,m,path='/state',data=None,timeout=30):
        ip=self.resources['machines'][m]['ip']; raw=None if data is None else json.dumps(data,allow_nan=False).encode()
        req=Request('http://'+ip+':8080'+path,data=raw,headers={'Content-Type':'application/json','Connection':'close'})
        # Direct internal IP access, no proxy and no retries on state-changing calls.
        with build_opener(ProxyHandler({})).open(req,timeout=timeout) as res: return json.load(res)
    def ready(self,m):
        end=time.monotonic()+90
        while time.monotonic()<end:
            try: return self.http(m,timeout=2)
            except (OSError,ValueError): time.sleep(.5)
        raise RuntimeError('Guest HTTP not ready: '+m)
    def capture(self,m):
        name=self.prefix+'-point-'+uuid.uuid4().hex[:8]
        p,out=self.create('points','pnt',('machine','capture',m,'--name',name),name)
        d=re.search(r'\bboot\s+(dsk_[a-zA-Z0-9]+)',out)
        if not d: raise RuntimeError('Point boot disk missing')
        self.resources['points'][p]['boot']=d.group(1); self.save(); self.cmd('point','wait',p); return p
    def fork(self,p):
        name=self.prefix+'-'+uuid.uuid4().hex[:8]
        disk,_=self.create('disks','dsk',('disk','copy',self.resources['points'][p]['boot'],'--name',name+'-boot'),name+'-boot')
        self.cmd('disk','wait',disk); return self.machine(name,disk,('--point',p))
    def remove_resource(self,kind,ident):
        if ident not in self.resources[kind+'s']: return
        self.cmd(kind,self.remove[kind],ident); del self.resources[kind+'s'][ident]; self.save()
    def delete(self,m):
        if m not in self.resources['machines']: return
        disk=self.resources['machines'][m].get('disk')
        self.cmd('machine','stop',m,'--force','--wait'); self.remove_resource('machine',m)
        if disk: self.remove_resource('disk',disk)
    def cleanup(self):
        errors=[]
        for kind in ('machines','points','disks'):
            for ident in list(self.resources[kind]):
                try:
                    if kind=='machines': self.delete(ident)
                    else: self.remove_resource(kind[:-1],ident)
                except Exception as e: errors.append(str(e))
        self.save(); return errors

def run(vx,mode,seed,population,generations,steps,size,workers):
    w=get_workload('tsp'); rng=random.Random(seed); mutate=random.Random(seed+91823)
    machines=[]; genomes=[]; history=[]; begin=time.monotonic(); best=float('inf')
    for i in range(population):
        machines.append(vx.fresh(seed,size,seed*1000+i,mode)); genomes.append(w.initial_genome(rng))
    for gen in range(generations):
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            fs=[pool.submit(vx.http,m,'/advance',dict(genome=genomes[i],steps=steps,seed=seed*100000+gen*population+i)) for i,m in enumerate(machines)]
            states=[f.result() for f in fs]
        rank=sorted(range(population),key=lambda i:(states[i]['best_cost'],i)); best=min(best,states[rank[0]]['best_cost'])
        row={'generation':gen+1,'best_cost':best,'evaluations':(gen+1)*population*steps,'candidates':[dict(machine=m,genome=genomes[i].copy(),**states[i]) for i,m in enumerate(machines)]}; history.append(row)
        print(f'{mode} generation {gen+1}: best={best:.4f}',flush=True)
        (vx.folder/'history.json').write_text(json.dumps(history,indent=2))
        if gen==generations-1 or mode=='independent': continue
        donor,loser=rank[0],rank[-1]; parent=machines[donor]; old=machines[loser]; baseline=states[donor]; t=time.monotonic()
        if mode=='virtax': point=vx.capture(parent)
        else: checkpoint=vx.http(parent,'/checkpoint')
        capture_s=time.monotonic()-t
        # VM mode frees the losing slot before replacement; app mode reuses the slot.
        t=time.monotonic()
        if mode=='virtax':
            vx.delete(old); child=vx.fork(point)
        else:
            # Strong baseline: restore directly into the already warm losing VM.
            child=old; vx.http(child,'/restore',checkpoint)
        inherited=vx.http(child); restore_s=time.monotonic()-t
        if any(inherited[k]!=baseline[k] for k in ('digest','steps','best_cost')): raise RuntimeError('Inherited state mismatch')
        if mode=='virtax' and inherited['token']!=baseline['token']: raise RuntimeError('Live process token mismatch')
        if vx.http(parent)!=baseline: raise RuntimeError('Parent state changed unexpectedly')
        genomes[loser]=w.mutate(genomes[donor],mutate,1.); machines[loser]=child
        row['inheritance']=dict(parent=parent,replaced=old,child=child,point=point if mode=='virtax' else None,source=baseline,inherited=inherited,capture_seconds=capture_s,restore_seconds=restore_s,handoff_seconds=capture_s+restore_s,genome=genomes[loser].copy())
        if mode=='virtax': vx.remove_resource('point',point)
        # Preserve partial results even if a future generation fails.
        (vx.folder/'history.json').write_text(json.dumps(history,indent=2))
    return dict(mode=mode,seed=seed,history=history,best_cost=best,evaluations=population*generations*steps,initial_evaluations=population,seconds=time.monotonic()-begin)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--network',required=True); p.add_argument('--mode',choices=['virtax','app','independent','compare'],default='virtax'); p.add_argument('--population',type=int,default=2); p.add_argument('--generations',type=int,default=3); p.add_argument('--steps',type=int,default=300); p.add_argument('--size',type=int,default=45); p.add_argument('--seed',type=int,default=42); p.add_argument('--workers',type=int,default=2); p.add_argument('--output',default='virtax-reports'); p.add_argument('--confirm',action='store_true',help='authorize creation and removal of new experiment-owned resources'); a=p.parse_args()
    if not re.fullmatch(r'net_[a-zA-Z0-9]+',a.network) or not(2<=a.population<=3 and 2<=a.generations<=10 and 1<=a.steps<=100000 and 4<=a.size<=1000 and 1<=a.workers<=a.population and a.seed>=0): p.error('invalid parameters')
    if not a.confirm: p.error('Use --confirm after checking budget and cluster capacity')
    folder=Path(a.output)/('run-'+uuid.uuid4().hex[:10]); folder.mkdir(parents=True)
    modes=['virtax','app','independent'] if a.mode=='compare' else [a.mode]; reports=[]
    for mode in modes:
        vx=VX(a.network,folder/mode); row={'mode':mode,'status':'failed'}; errors=[]
        try:
            vx.preflight(); row.update(run(vx,mode,a.seed,a.population,a.generations,a.steps,a.size,a.workers)); row['status']='completed'
        except Exception as e: row['error']=str(e); print('ERROR:',e,flush=True)
        finally:
            errors=vx.cleanup(); row['cleanup_errors']=errors; row['remaining_resources']=vx.resources; row['pending']=vx.pending; reports.append(row)
            (folder/'report.json').write_text(json.dumps({'version':'0.3','provider':'Virtax CLI, Boxd nested environment; not bare-metal','settings':vars(a),'runs':reports},indent=2,allow_nan=False)); print('Report:',folder/'report.json',flush=True)
        if row['status']!='completed' or errors or vx.pending: raise SystemExit(1)
    print('All requested runs completed.',flush=True)
if __name__=='__main__': main()
