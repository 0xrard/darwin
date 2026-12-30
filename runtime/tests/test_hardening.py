import http.client, json, os, tempfile, threading, unittest, fcntl
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from platform_api import handler, serve
from platform_runtime import Store, write, read, worker
from platform_sdk import Experiment

class HardeningTests(unittest.TestCase):
    def test_local_origin_and_body_validation(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d); token='a'*32; srv=ThreadingHTTPServer(('127.0.0.1',0),handler(s,token,'net_test'))
            t=threading.Thread(target=srv.serve_forever,daemon=True); t.start()
            def req(path, headers=None, body=None, method='GET'):
                c=http.client.HTTPConnection('127.0.0.1',srv.server_port,timeout=3)
                try:
                    c.request(method,path,body,{'Authorization':'Bearer '+token,**(headers or {})})
                    r=c.getresponse(); r.read(); return r.status
                finally: c.close()
            try:
                self.assertEqual(req('/api/health'),200)
                self.assertEqual(req('/',{'Host':'evil.example'}),403)
                self.assertEqual(req('/api/health',{'Origin':'https://evil.example'}),403)
                self.assertEqual(req('/api/health',{'Origin':f'http://127.0.0.1:{srv.server_port}'}),200)
                self.assertEqual(req('/api/health',{'Authorization':'Bearer wrong'}),401)
                with patch.object(s,'start') as start:
                    self.assertEqual(req('/api/jobs',{'Content-Type':'application/json'},b'{', 'POST'),400)
                    self.assertEqual(req('/api/jobs',{'Content-Type':'application/json'},b'x'*16385,'POST'),400)
                    self.assertEqual(req('/api/jobs',{'Content-Type':'application/json','Transfer-Encoding':'chunked'},b'{}','POST'),400)
                    start.assert_not_called()
            finally: srv.shutdown(); srv.server_close(); t.join()
    def test_weak_token_refused(self):
        with tempfile.TemporaryDirectory() as d:
            for token in ('','weak','a'*31,'a'*32+'\n','é'*32):
                with self.assertRaises(ValueError): serve(Store(d),'net_test',0,token)
    def test_private_store_and_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(Path(d)/'store'); self.assertEqual(s.root.stat().st_mode&0o777,0o700)
            with patch('platform_runtime.subprocess.Popen'):
                j=s.start(Experiment('net_test'))
            self.assertEqual(s.folder(j).stat().st_mode&0o777,0o700)
            self.assertEqual((s.folder(j)/'job.json').stat().st_mode&0o777,0o600)
            (s.root/'job-abcdef123456').symlink_to(s.folder(j),target_is_directory=True)
            with self.assertRaises(KeyError): s.folder('job-abcdef123456')
    def test_dirty_cleanup_blocks_new_jobs(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d); cfg=Experiment('net_test'); p=s.root/'job-123456abcdef'; p.mkdir()
            write(p/'job.json',dict(id=p.name,status='queued',config=cfg.to_dict()))
            q=p/'engine'/'run-1'; q.mkdir(parents=True)
            write(q/'report.json',dict(status='completed',runs=[]))
            journal=q/'42-cost'/'resources'; journal.mkdir(parents=True)
            write(journal/'resources.json',dict(pending={'name':'unknown'},resources={}))
            with patch('platform_runtime.subprocess.call',return_value=0): worker(p,0)
            self.assertEqual(s.status(p.name)['status'],'cleanup_required')
            with self.assertRaisesRegex(RuntimeError,'unresolved'): s.start(cfg)
