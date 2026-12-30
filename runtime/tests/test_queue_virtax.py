import copy, json, subprocess, sys, tempfile, time, unittest, socket
from pathlib import Path
from types import SimpleNamespace
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from unittest.mock import patch
from queue_lab import QueueState, scenario
from queue_virtax import execute, equivalent, guest_source
from platform_sdk import Experiment
from platform_runtime import Store, write, worker

class Model:
    def __init__(self): self.m={}; self.p={}; self.n=0; self.peak=0
    def fresh(self,seed):
        self.n+=1; m=f'm{self.n}'; self.m[m]=(m,self.n,QueueState(seed)); self.peak=max(self.peak,len(self.m)); return m
    def http(self,m,path='/state',data=None,timeout=0):
        token,pid,s=self.m[m]
        def snapshot(): return dict(token=token,pid=pid,tick=s.tick,digest=s.signature(),metrics=s.metrics())
        if path=='/warm':
            for _ in range(data['ticks']): s.step()
        elif path=='/scenario': return dict(result=scenario(s,data['policy'],data['horizon']),state=snapshot())
        return snapshot()
    def capture(self,m): self.n+=1; p=f'p{self.n}'; self.p[p]=copy.deepcopy(self.m[m]); return p
    def fork(self,p): self.n+=1; m=f'm{self.n}'; self.m[m]=copy.deepcopy(self.p[p]); self.peak=max(self.peak,len(self.m)); return m
    def delete(self,m): del self.m[m]
    def remove_resource(self,kind,p): del self.p[p]

class QueueVirtaxTests(unittest.TestCase):
    def test_model_equivalence_and_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            a=SimpleNamespace(warmup=100,steps=60,cancel_file=str(Path(d)/'cancel'))
            rows={}
            for mode in ('replay','vm-fork'):
                vx=Model(); row={'history':[]}; self.assertTrue(execute(vx,a,mode,42,row,lambda:None)); rows[mode]=row
                self.assertEqual(vx.m,{}); self.assertEqual(vx.p,{}); self.assertLessEqual(vx.peak,2)
            self.assertTrue(equivalent(rows)); self.assertEqual(rows['replay']['warmup_ticks_executed'],300); self.assertEqual(rows['vm-fork']['warmup_ticks_executed'],100)
            self.assertEqual(rows['vm-fork']['forks'],3)
            self.assertTrue(all(r['parent_unchanged'] and r['exact_inheritance'] for r in rows['vm-fork']['history']))
            rows['vm-fork']['history'][0]['result']['late_completed']+=1
            self.assertFalse(equivalent(rows))
    def test_cancel_and_corrupt_inheritance(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cancel'; a=SimpleNamespace(warmup=20,steps=30,cancel_file=str(p)); p.touch()
            vx=Model(); self.assertFalse(execute(vx,a,'vm-fork',42,{'history':[]},lambda:None)); self.assertFalse(vx.m)
            p.unlink(); vx=Model(); original=vx.fork
            def broken(point):
                m=original(point); vx.m[m][2].step(); return m
            vx.fork=broken
            with self.assertRaisesRegex(RuntimeError,'inheritance'): execute(vx,a,'vm-fork',42,{'history':[]},lambda:None)
    def test_sdk_and_dispatch(self):
        cfg=Experiment('net_test',workload='queue-recovery',mode='queue-compare',generations=1,warmup=100,steps=60,max_forks=3,max_evaluations=480)
        # Queue budget counts ticks, not TSP objective evaluations.
        exact=Experiment(**(cfg.to_dict()|{'warmup':10,'steps':100,'max_evaluations':330}))
        self.assertEqual(exact.max_evaluations,330)
        with self.assertRaises(ValueError): Experiment(**(exact.to_dict()|{'max_evaluations':329}))
        with self.assertRaises(ValueError): Experiment('net_test',workload='queue-recovery')
        with self.assertRaises(ValueError): Experiment('net_test',mode='queue-compare')
        with self.assertRaises(ValueError): Experiment(**(cfg.to_dict()|{'max_forks':2}))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'job-123456abcdef'; p.mkdir(); write(p/'job.json',dict(id=p.name,status='queued',config=cfg.to_dict()))
            with patch('platform_runtime.subprocess.call',return_value=1) as call: worker(p,0)
            self.assertTrue(call.call_args.args[0][2].endswith('queue_virtax.py'))
            self.assertEqual(Store(d).status(p.name)['status'],'interrupted')
    def test_actual_guest_http_payload(self):
        # Run the exact generated guest payload in a real local Python process.
        with socket.socket() as s: s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
        source=guest_source().replace("serve_queue(int(sys.argv[1]))",f"serve_queue(int(sys.argv[1]),'127.0.0.1',{port})")
        p=subprocess.Popen([sys.executable,'-u','-c',source,'42'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        base=f'http://127.0.0.1:{port}'
        def request(path,body=None):
            with urlopen(Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'}),timeout=2) as r: return json.load(r)
        try:
            for _ in range(100):
                try: initial=request('/state'); break
                except OSError: time.sleep(.02)
            else: self.fail('guest did not start')
            self.assertEqual(initial['tick'],0); warmed=request('/warm',{'ticks':100})
            with self.assertRaises(HTTPError): request('/warm',{'ticks':100})
            self.assertEqual(warmed,request('/state'))
            expected=QueueState(42)
            for _ in range(100): expected.step()
            self.assertEqual(warmed['digest'],expected.signature())
            result=request('/scenario',{'policy':'shortest','horizon':60})
            self.assertEqual(result['result'],scenario(expected,'shortest',60))
            self.assertEqual(result['state']['digest'],expected.signature())
            self.assertEqual(result['state']['token'],initial['token'])
        finally: p.terminate(); p.wait(timeout=5)
