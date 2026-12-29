import copy, json, socket, subprocess, sys, time, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError
from multi_guest import Coordinator, digest
from multi_lab import run, verify_advance

ROOT=Path(__file__).resolve().parents[1]
class MultiLabTests(unittest.TestCase):
    def test_real_workers_ipc_and_pending_queue(self):
        a=Coordinator(42); b=Coordinator(42)
        try:
            s=a.state(); t=b.state()
            self.assertEqual(len({s['pid'],*(w['pid'] for w in s['workers'])}),3)
            self.assertEqual(s['pending_count'],64)
            self.assertNotEqual(s['token'],t['token'])
            self.assertEqual([w['digest'] for w in s['workers']],[w['digest'] for w in t['workers']])
            u=a.advance(300,2.); verify_advance(s,u,300)
            self.assertEqual(b.state(),t)
            v=b.advance(300,2.); verify_advance(t,v,300)
            self.assertEqual([w['digest'] for w in u['workers']],[w['digest'] for w in v['workers']])
            self.assertEqual(u['ledger_digest'],v['ledger_digest'])
            x=a.advance(300,.5); y=b.advance(300,8.)
            self.assertNotEqual([w['digest'] for w in x['workers']],[w['digest'] for w in y['workers']])
            self.assertEqual(a.state(),x)
        finally: a.close(); b.close()
    def test_http_no_checkpoint_interface(self):
        with socket.socket() as s: s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
        p=subprocess.Popen([sys.executable,str(ROOT/'multi_guest.py'),'42','45','127.0.0.1',str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        def req(path,data=None):
            r=Request(f'http://127.0.0.1:{port}'+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
            with build_opener(ProxyHandler({})).open(r,timeout=3) as response: return json.load(response)
        try:
            for _ in range(100):
                try: req('/health'); break
                except OSError: time.sleep(.05)
            else: self.fail('server did not start')
            before=req('/state'); after=req('/advance',dict(steps=50,temperature=1.)); verify_advance(before,after,50)
            for path,data in [('/checkpoint',None),('/restore',{}),('/advance',dict(steps=-1,temperature=1.))]:
                with self.assertRaises(HTTPError) as e: req(path,data)
                self.assertEqual(e.exception.code,400 if path=='/advance' else 404)
            self.assertEqual(req('/state'),after)
        finally:
            import os, signal
            os.killpg(p.pid,signal.SIGTERM); p.wait(timeout=5)
    def test_runner_model_not_real_vm(self):
        # Deliberately modeled provider, testing controller invariants only.
        class Model:
            def __init__(self): self.m={}; self.p={}; self.n=0; self.peak=0
            def fresh(self,*_):
                self.m['m0']=dict(token='coord',pid=1,rounds=0,evaluations=0,best_cost=100.,ledger_digest='initial',pending_count=64,workers=[dict(token=f'w{i}',pid=i+2,steps=0,best_cost=100.,digest='initial',pending_count=32,pending_digest='initial') for i in range(2)]); return 'm0'
            def http(self,m,path='/state',data=None,timeout=0):
                s=self.m[m]
                if data:
                    s['rounds']+=1; s['evaluations']+=2*data['steps']; s['best_cost']-=1; s['ledger_digest']=digest([s['ledger_digest'],data])
                    for w in s['workers']:
                        w['steps']+=data['steps']; w['best_cost']-=1; w['digest']=digest([w['digest'],data]); w['pending_digest']=digest([w['pending_digest'],data['steps']])
                return copy.deepcopy(s)
            def capture(self,m): self.n+=1; p=f'p{self.n}'; self.p[p]=copy.deepcopy(self.m[m]); return p
            def fork(self,p): self.n+=1; m=f'm{self.n}'; self.m[m]=copy.deepcopy(self.p[p]); self.peak=max(self.peak,len(self.m)); return m
            def delete(self,m): del self.m[m]
            def remove_resource(self,kind,p): del self.p[p]
        vx=Model(); r={'history':[]}; a=SimpleNamespace(seed=42,size=45,warmup=20,steps=30,generations=3)
        run(vx,a,r,lambda:None)
        self.assertEqual(vx.peak,3); self.assertEqual(len(vx.m),1); self.assertEqual(vx.p,{})
        self.assertEqual(r['evaluations'],400); self.assertEqual(len(r['history']),3)
        self.assertTrue(all(b['exact_inheritance'] for g in r['history'] for b in g['branches']))
        self.assertTrue(r['history'][0]['isolation_after_a'])
        self.assertTrue(all(g['parent_unchanged'] and g['a_unchanged_after_b'] for g in r['history']))

if __name__=='__main__': unittest.main()
