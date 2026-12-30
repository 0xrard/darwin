"""Local HTTP and deadline checks. No VM provisioning or mock performance claim."""
import json
import select
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from equal_time import branch_decision, execute, guest_source, record, verify
from platform_sdk import Experiment
from workload import cities


class LocalGuest:
    def __init__(self): self.procs={}; self.starts=0
    def fresh(self,problem,size,seed,mode):
        src=guest_source().replace("bind='0.0.0.0', port=8080", "bind='127.0.0.1', port=0").replace('    with HTTPServer((bind,port),Handler) as server: server.serve_forever()', '    with HTTPServer((bind,port),Handler) as server:\n        print(server.server_address[1],flush=True)\n        server.serve_forever()')
        p=subprocess.Popen([sys.executable,'-u','-c',src,str(problem),str(size),str(seed),mode],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.starts+=1; m=str(self.starts); self.procs[m]=(p,None)
        try:
            if not select.select([p.stdout],[],[],10)[0]: raise RuntimeError('startup timeout')
            self.procs[m]=(p,int(p.stdout.readline())); return m
        except BaseException:
            self.delete(m); raise
    def http(self,m,path='/state',data=None,timeout=5):
        _,port=self.procs[m]; req=Request(f'http://127.0.0.1:{port}{path}',data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=min(timeout,10)) as r: return json.load(r)
    def delete(self,m):
        p,_=self.procs.pop(m); p.terminate()
        try: p.wait(timeout=3)
        except subprocess.TimeoutExpired: p.kill(); p.wait(timeout=3)
        p.stdout.close(); p.stderr.close()
    def close(self):
        for m in list(self.procs): self.delete(m)


class EqualTimeTests(unittest.TestCase):
    def test_deadline_excludes_late_best(self):
        row=dict(history=[],evaluations=0,late_evaluations=0,best_cost=None)
        self.assertTrue(record(row,dict(best_cost=100,best=[0]),15,15,3000,'search',0))
        self.assertFalse(record(row,dict(best_cost=90,best=[0]),15.001,15,3000,'search',0))
        self.assertEqual((row['best_cost'],row['evaluations'],row['late_evaluations']),(100,3000,3000))
    def test_adaptive_gate(self):
        self.assertTrue(branch_decision('adaptive-branch',4,0,6,[100,103],10,1.5)[0])
        self.assertFalse(branch_decision('adaptive-branch',4,0,6,[100,101],10,1.5)[0])
        self.assertFalse(branch_decision('adaptive-branch',4,0,6,[100,103],2,1.5)[0])
        self.assertFalse(branch_decision('fixed-branch',4,6,6,[100,103],10,1.5)[0])
    def test_real_local_http(self):
        with tempfile.TemporaryDirectory() as d:
            a=SimpleNamespace(size=12,warmup=100,steps=100,max_forks=2,max_evaluations=2002,max_seconds=10,cancel_file=str(Path(d)/'cancel'))
            for mode in ('continue-only','multi-start','app-checkpoint'):
                with self.subTest(mode=mode):
                    local=LocalGuest()
                    try:
                        row={}; self.assertTrue(execute(local,a,mode,28101,row,lambda:None)); self.assertEqual(row['stop_reason'],'evaluation_cap'); self.assertEqual(local.starts,1 if mode=='continue-only' else 2)
                        self.assertTrue(row['result_available']); self.assertLessEqual(row['best_at_seconds'],a.max_seconds); self.assertEqual(row['late_evaluations'],0)
                        for r in row['history']: verify(r['state'],cities(28101,a.size))
                        self.assertEqual(len(row['handoffs']),2 if mode=='app-checkpoint' else 0)
                        self.assertTrue(all(x['exact_inheritance'] and x['parent_unchanged'] for x in row['handoffs']))
                    finally: local.close()
    def test_private_checkpoint_validation(self):
        local=LocalGuest(); self.addCleanup(local.close)
        m=local.fresh(28101,12,1,'app-checkpoint'); state=local.http(m,'/checkpoint'); state['best']=[0]*12
        with self.assertRaises(HTTPError): local.http(m,'/restore',state)
        n=local.fresh(28101,12,2,'fixed-branch')
        with self.assertRaises(HTTPError): local.http(n,'/checkpoint')
        bad=local.http(n); bad['best_cost']+=1
        with self.assertRaises(RuntimeError): verify(bad,cities(28101,12))
    def test_cancel_before_provision(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cancel'; p.touch(); a=SimpleNamespace(size=12,max_seconds=15,cancel_file=str(p)); local=LocalGuest(); row={}
            self.assertFalse(execute(local,a,'fixed-branch',28101,row,lambda:None)); self.assertEqual(local.starts,0); self.assertIsNone(row['best_cost'])
    def test_sdk(self):
        cfg=dict(network='net_test',workload='tsp-equal-time',mode='equal-time',size=100,warmup=3000,steps=3000,generations=1,max_forks=6,max_evaluations=3000000,max_seconds=15)
        self.assertIn('--max-seconds',Experiment(**cfg).command('out','cancel'))
        with self.assertRaises(ValueError): Experiment(**(cfg|{'max_seconds':20}))
        with self.assertRaises(ValueError): Experiment(**(cfg|{'max_evaluations':2999999}))

if __name__=='__main__': unittest.main()
