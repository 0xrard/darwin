import json, tempfile, threading, unittest, fcntl
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from platform_sdk import Experiment
from platform_runtime import Store,write
from platform_api import handler
from adaptive_lab import run
from test_adaptive_lab import Model,settings

class PlatformTests(unittest.TestCase):
    def test_config(self):
        cfg=Experiment('net_test',seeds=[42,7]); self.assertEqual(cfg.seeds,(42,7)); self.assertIn('--confirm',cfg.command('out','cancel'))
        for kw in ({'steps':True},{'warmup':'5'},{'seeds':[42,42]},{'max_evaluations':100},{'mode':'bad'},{'workload':'arbitrary-code'},{'max_seconds':float('nan')}):
            with self.assertRaises(ValueError): Experiment('net_test',**kw)
    def test_ablation_configuration(self):
        for mode in ('continue-only','scheduled-skip','ablation'):
            cfg=Experiment('net_test',mode=mode)
            cmd=cfg.command('out','cancel')
            self.assertEqual(cmd[cmd.index('--mode')+1],mode)

    def test_cancel_at_safe_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cancel'; p.touch(); r={'history':[]}; vx=Model()
            run(vx,settings(cancel_file=str(p)), 'cost',42,r,lambda:None)
            self.assertEqual(r['stop_reason'],'cancelled'); self.assertEqual(r['forks'],0); self.assertEqual(r['evaluations'],40)
    def test_lock_and_interrupted(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d); cfg=Experiment('net_test')
            with open(s.root/'active.lock','a+') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with self.assertRaisesRegex(RuntimeError,'active'): s.start(cfg)
            p=s.root/'job-123456abcdef'; p.mkdir(); write(p/'job.json',dict(id=p.name,status='running',config=cfg.to_dict()))
            self.assertEqual(s.status(p.name)['status'],'interrupted')
            with self.assertRaisesRegex(RuntimeError,'unresolved'): s.start(cfg)
    def test_worker_lifecycle_and_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d); cfg=Experiment('net_test')
            with patch('platform_runtime.subprocess.Popen') as spawn:
                j=s.start(cfg); self.assertTrue(spawn.called)
            p=s.folder(j); self.assertEqual(s.status(j)['status'],'interrupted')
            # Model a running job by holding actual lock while cancelling.
            with open(s.root/'active.lock','a+') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB); write(p/'job.json',dict(id=j,status='running',config=cfg.to_dict()))
                self.assertTrue(s.cancel(j)['cancel_requested'])
            from platform_runtime import worker
            worker(p,0); self.assertEqual(s.status(j)['status'],'cancelled')
    def test_api_real_http(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d); token='test-secret'; srv=ThreadingHTTPServer(('127.0.0.1',0),handler(s,token,'net_test')); t=threading.Thread(target=srv.serve_forever,daemon=True); t.start(); base='http://127.0.0.1:'+str(srv.server_port)
            def request(path,data=None,auth=True):
                headers={'Content-Type':'application/json'}
                if auth: headers['Authorization']='Bearer '+token
                return urlopen(Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=headers),timeout=3)
            try:
                with self.assertRaises(HTTPError) as e: request('/api/health',auth=False)
                self.assertEqual(e.exception.code,401)
                with request('/api/health') as r: self.assertEqual(json.load(r)['api'],'ready')
                with self.assertRaises(HTTPError) as e: request('/api/jobs',{'confirm':False})
                self.assertEqual(e.exception.code,400)
                with self.assertRaises(HTTPError) as e: request('/api/jobs',{'confirm':True,'network':'net_other'})
                self.assertEqual(e.exception.code,400)
                with patch.object(s,'start',return_value='job-123456abcdef') as start:
                    with request('/api/jobs',{'confirm':True}) as r: self.assertEqual(r.status,202); self.assertEqual(json.load(r)['id'],'job-123456abcdef')
                    self.assertEqual(start.call_args.args[0].network,'net_test')
                with request('/api/evidence') as r: self.assertIn('evidence-v0.6/boxd-seed42.json',json.load(r))
                p=s.root/'job-123456abcdef'; p.mkdir(); write(p/'job.json',dict(id=p.name,status='completed'))
                with request('/api/jobs/'+p.name+'/events') as r: self.assertIn(b'event: snapshot',r.read())
            finally: srv.shutdown(); srv.server_close(); t.join()
