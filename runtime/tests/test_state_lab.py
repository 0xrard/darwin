import json, socket, subprocess, sys, time, unittest
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError
from state_guest import Placement, MIB

ROOT=Path(__file__).resolve().parents[1]
OPENER=build_opener(ProxyHandler({}))

def request(ip,port,path,data=None):
    raw=None if data is None else json.dumps(data).encode()
    with OPENER.open(Request(f'http://{ip}:{port}{path}',data=raw,headers={'Content-Type':'application/json'}),timeout=15) as r: return json.load(r)

class StateLabTests(unittest.TestCase):
    def test_placement_state_is_used_and_balanced(self):
        s=Placement(1,42); before=s.summary(); s.advance(20000,.7,99); after=s.summary()
        self.assertEqual(after['state_bytes'],MIB); self.assertLess(after['best_cost'],before['best_cost'])
        self.assertEqual(after['steps'],20000); self.assertNotEqual(before['digest'],after['digest'])
        self.assertEqual(s.counts,[s.items.count(i) for i in range(32)])
        self.assertEqual(Placement(1,42).summary()['digest'],before['digest'])
    def test_direct_binary_checkpoint_and_independence(self):
        with socket.socket() as sock: sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
        processes=[]
        try:
            for ip,mode in [('127.0.0.1','app'),('127.0.0.2','app'),('127.0.0.3','virtax')]:
                proc=subprocess.Popen([sys.executable,str(ROOT/'state_guest.py'),'2','42',mode,ip,str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE); processes.append(proc)
                for _ in range(100):
                    try: request(ip,port,'/health'); break
                    except OSError: time.sleep(.05)
                else: self.fail('guest failed to start')
            source=request('127.0.0.1',port,'/advance',dict(steps=5000,bias=.7,seed=52))
            target_before=request('127.0.0.2',port,'/state')
            self.assertNotEqual(source['digest'],target_before['digest'])
            result=request('127.0.0.2',port,'/pull',dict(donor='127.0.0.1'))
            self.assertEqual(result['bytes_transferred'],2*MIB)
            target=request('127.0.0.2',port,'/state')
            for key in ['digest','steps','best_cost','state_bytes']: self.assertEqual(source[key],target[key])
            self.assertEqual(target['token'],target_before['token']); self.assertNotEqual(target['token'],source['token'])
            moved=request('127.0.0.2',port,'/advance',dict(steps=500,bias=.3,seed=53))
            self.assertNotEqual(moved['digest'],source['digest']); self.assertEqual(request('127.0.0.1',port,'/state'),source)
            for path,data in [('/checkpoint',None),('/pull',dict(donor='127.0.0.1'))]:
                with self.assertRaises(HTTPError) as ctx: request('127.0.0.3',port,path,data)
                self.assertEqual(ctx.exception.code,404)
        finally:
            for p in processes: p.terminate(); p.communicate(timeout=5)

if __name__=='__main__': unittest.main()
