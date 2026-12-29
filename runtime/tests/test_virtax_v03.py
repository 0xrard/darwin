import copy, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from virtax_run import extract_id, extract_ip, guest_source, run
from workload import initialize, advance

class FakeVX:
    """Unit-test adapter only; never used by the actual CLI."""
    def __init__(self,folder): self.folder=Path(folder); self.states={}; self.points={}; self.count=0; self.max_live=0
    def fresh(self,p,n,s,mode):
        self.count+=1; key=str(self.count); self.states[key]={'state':initialize(p,n,s),'token':key}; self.max_live=max(self.max_live,len(self.states)); return key
    def http(self,m,path='/state',data=None):
        import hashlib
        v=self.states[m]
        if path=='/checkpoint': return copy.deepcopy(v['state'])
        if path=='/restore': v['state']=copy.deepcopy(data)
        if path=='/advance': v['state']=advance(v['state'],data['genome'],data['steps'],data['seed'])
        s=v['state']; return dict(token=v['token'],steps=s['steps'],best_cost=s['best_cost'],digest=hashlib.sha256(json.dumps(s,sort_keys=True).encode()).hexdigest())
    def capture(self,m): self.count+=1; p='p'+str(self.count); self.points[p]=copy.deepcopy(self.states[m]); return p
    def fork(self,p): self.count+=1; key=str(self.count); self.states[key]=copy.deepcopy(self.points[p]); self.max_live=max(self.max_live,len(self.states)); return key
    def delete(self,m): del self.states[m]
    def remove_resource(self,k,p): del self.points[p]

class VirtaxTests(unittest.TestCase):
    def test_parser(self):
        self.assertEqual(extract_id('Creating machine mch_a\n  ID: \x1b[35mmch_a\x1b[0m\n','mch'),'mch_a')
        self.assertEqual(extract_ip('eth0  net net_123 10.64.0.7 out: everything','net_123'),'10.64.0.7')
        with self.assertRaises(RuntimeError): extract_ip('no net','net_123')
    def test_engine_equal_budget_and_state(self):
        with tempfile.TemporaryDirectory() as d:
            out={}
            for mode in ('virtax','app','independent'):
                v=FakeVX(d); out[mode]=run(v,mode,42,2,3,30,20,2)
                self.assertEqual(v.max_live,2); self.assertFalse(v.points)
                self.assertEqual(out[mode]['evaluations'],180)
            self.assertEqual(out['virtax']['best_cost'],out['app']['best_cost'])
            self.assertEqual(len([g for g in out['virtax']['history'] if 'inheritance' in g]),2)
            self.assertEqual(out['virtax']['history'][0]['inheritance']['source'],out['virtax']['history'][0]['inheritance']['inherited'])
    def test_real_guest_http_without_vm(self):
        # Run the exact guest payload locally on an ephemeral port.
        import socket
        with socket.socket() as sock: sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
        src=guest_source().replace("('0.0.0.0',8080)",f"('127.0.0.1',{port})")
        p=subprocess.Popen([sys.executable,'-u','-c',src,'42','20','100','virtax'],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            url=f'http://127.0.0.1:{port}'
            for _ in range(60):
                try:
                    with urlopen(url+'/state',timeout=.5) as res: before=json.load(res)
                    break
                except OSError: time.sleep(.05)
            else: self.fail('guest did not start')
            payload=json.dumps({'genome':{'temperature':1,'cooling':.99},'steps':30,'seed':123}).encode()
            with urlopen(Request(url+'/advance',data=payload,headers={'Content-Type':'application/json'})) as res: after=json.load(res)
            self.assertEqual(before['token'],after['token']); self.assertEqual(after['steps'],30); self.assertNotEqual(before['digest'],after['digest'])
            with self.assertRaises(HTTPError) as ctx: urlopen(url+'/checkpoint')
            self.assertEqual(ctx.exception.code,404)
        finally:
            p.terminate(); p.communicate(timeout=5)

if __name__=='__main__': unittest.main()
