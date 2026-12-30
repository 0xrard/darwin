"""Loopback guest tests; never provisions Virtax resources."""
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
from placement_compare import execute, equivalent, guest_source, logical
from platform_sdk import Experiment


class LocalGuest:
    def __init__(self): self.procs = {}; self.starts = 0

    def fresh(self, size, seed, mode):
        source = guest_source().replace("bind='0.0.0.0', port=8080", "bind='127.0.0.1', port=0")
        source = source.replace('        server.serve_forever()', '        print(server.server_address[1], flush=True)\n        server.serve_forever()')
        p = subprocess.Popen([sys.executable, '-u', '-c', source, str(size), str(seed), mode], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.starts += 1; m = str(self.starts); self.procs[m] = (p, None)
        try:
            if not select.select([p.stdout], [], [], 15)[0]: raise RuntimeError('guest startup timeout')
            self.procs[m] = (p, int(p.stdout.readline()))
            return m
        except BaseException:
            self.delete(m); raise

    def http(self, m, path='/state', data=None, timeout=5):
        _, port = self.procs[m]
        req = Request(f'http://127.0.0.1:{port}{path}', data=None if data is None else json.dumps(data).encode(), headers={'Content-Type':'application/json'})
        with urlopen(req, timeout=min(timeout,15)) as response: return json.load(response)

    def delete(self, m):
        p, _ = self.procs.pop(m); p.terminate()
        try: p.wait(timeout=3)
        except subprocess.TimeoutExpired: p.kill(); p.wait(timeout=3)
        p.stdout.close(); p.stderr.close()

    def close(self):
        for m in list(self.procs): self.delete(m)


class PlacementCompareTests(unittest.TestCase):
    def test_http_checkpoint(self):
        local = LocalGuest(); self.addCleanup(local.close)
        m = local.fresh(4, 27, 'app-checkpoint')
        initial = local.http(m, '/warm', {'units':1})
        cap = local.http(m, '/capture', {})
        self.assertEqual(cap['state'], initial); self.assertEqual(cap['payload_bytes'], 4*1048576)
        changed = local.http(m, '/scenario', {'units':1,'policy':2})
        self.assertNotEqual(changed['digest'], initial['digest'])
        self.assertEqual(local.http(m,'/restore',{}), initial)
        self.assertEqual(local.http(m,'/scenario',{'units':1,'policy':2}), changed)
        with self.assertRaises(HTTPError): local.http(m,'/reset',{})

    def test_http_three_methods(self):
        with tempfile.TemporaryDirectory() as d:
            a = SimpleNamespace(size=4,warmup=1,steps=1,cancel_file=str(Path(d)/'cancel'))
            rows = {}
            for mode in ('replay','reused-replay','app-checkpoint'):
                local = LocalGuest()
                try:
                    row={'history':[]}; self.assertTrue(execute(local,a,mode,27,row,lambda:None)); rows[mode]=row
                    self.assertEqual(local.starts,3 if mode=='replay' else 1)
                    self.assertFalse(local.procs)
                finally: local.close()
            ref=rows['replay']
            for row in rows.values():
                self.assertEqual(logical(row['initial']),logical(ref['initial']))
                self.assertEqual([logical(x['final']) for x in row['history']],[logical(x['final']) for x in ref['history']])
            self.assertGreater(len({x['final']['digest'] for x in ref['history']}),1)
            self.assertFalse(equivalent(rows)) # real fork arm missing
            rows['vm-fork']=ref # test comparison function only, not a VM test
            self.assertTrue(equivalent(rows))

    def test_sdk_limits(self):
        cfg=dict(network='net_test',workload='placement-recovery',mode='placement-compare',size=16,warmup=10,steps=3,generations=1,max_forks=3,max_evaluations=116)
        self.assertIn('--size',Experiment(**cfg).command('out','cancel'))
        with self.assertRaises(ValueError): Experiment(**(cfg|{'max_evaluations':115}))
        with self.assertRaises(ValueError): Experiment(**(cfg|{'size':65}))

    def test_cancel_before_start(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cancel'; p.touch(); local=LocalGuest()
            self.assertFalse(execute(local,SimpleNamespace(cancel_file=str(p)),'vm-fork',27,{'history':[]},lambda:None))
            self.assertEqual(local.starts,0)


if __name__=='__main__': unittest.main()
