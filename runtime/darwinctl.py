"""Unified CLI for DARWIN 0.7; actual Virtax execution only."""
import argparse,json,sys,time,os
from pathlib import Path
from platform_sdk import Experiment,WORKLOADS
from platform_runtime import Store,ROOT
from platform_api import serve

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--store',default=str(ROOT/'platform-jobs')); sub=p.add_subparsers(dest='action',required=True)
    r=sub.add_parser('run'); r.add_argument('--network'); r.add_argument('--config',type=Path); r.add_argument('--workload',choices=WORKLOADS); r.add_argument('--warmup',type=int); r.add_argument('--size',type=int); r.add_argument('--mode',choices=['fixed','diversity','cost','continue-only','scheduled-skip','adaptive-continue','continue-first','compare','ablation','refinement','queue-compare','queue-reuse-compare','placement-compare','equal-time']); r.add_argument('--generations',type=int); r.add_argument('--steps',type=int); r.add_argument('--seeds',nargs='+',type=int); r.add_argument('--max-seconds',type=float); r.add_argument('--max-forks',type=int); r.add_argument('--max-evaluations',type=int); r.add_argument('--confirm',action='store_true'); r.add_argument('--detach',action='store_true')
    for cmd in ('status','report','cancel','resources'): sub.add_parser(cmd).add_argument('job')
    rec=sub.add_parser('reconcile',help='read-only reconciliation plan for journals and pending resources (never deletes or calls vx)')
    rec.add_argument('job',nargs='?'); rec.add_argument('--all',action='store_true',help='include clean completed jobs when scanning the whole store')
    sub.add_parser('history'); sub.add_parser('workloads'); s=sub.add_parser('serve'); s.add_argument('--network',required=True); s.add_argument('--port',type=int,default=8787)
    a=p.parse_args(); store=Store(a.store)
    try:
        if a.action=='run':
            if not a.confirm: raise ValueError('--confirm required')
            cfg=json.loads(a.config.read_text()) if a.config else {}
            for k in ('network','workload','warmup','size','mode','generations','steps','seeds','max_forks','max_evaluations','max_seconds'):
                if getattr(a,k) is not None: cfg[k]=getattr(a,k)
            j=store.start(Experiment(**cfg)); print(j,flush=True)
            if a.detach: return 0
            previous=None
            while True:
                m=store.status(j); key=(m['status'],[(r['mode'],r['seed'],r['rounds']) for r in m['progress']])
                if key!=previous:
                    print(json.dumps({'status':m['status'],'progress':[{k:v for k,v in r.items() if k!='latest'} for r in m['progress']]}),flush=True); previous=key
                if m['status'] not in ('queued','running'):
                    print('Report: '+str(store.folder(j)/'engine'),flush=True); return 0 if m['status']=='completed' else 1
                time.sleep(.5)
        elif a.action=='serve':
            Experiment(a.network); serve(store,a.network,a.port,os.getenv('DARWIN_API_TOKEN')); return 0
        else:
            result={'history':store.list,'workloads':lambda:WORKLOADS,'status':lambda:store.status(a.job),'report':lambda:store.report(a.job),'cancel':lambda:store.cancel(a.job),'resources':lambda:store.resources(a.job),'reconcile':lambda:store.reconcile(a.job,include_clean=a.all)}[a.action](); print(json.dumps(result,indent=2)); return 0
    except (ValueError,TypeError,KeyError,RuntimeError,OSError) as e: print('ERROR:',e,file=sys.stderr); return 1
    except KeyboardInterrupt: print('CLI stopped; experiment continues. Use cancel with the job ID.',file=sys.stderr); return 130
if __name__=='__main__': raise SystemExit(main())
