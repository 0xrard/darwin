import contextlib
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from platform_api import handler, serve
from platform_runtime import ROOT, Store, StoreDataError, read, write
from platform_sdk import Experiment, PLATFORM_VERSION
from providers import LocalProvider
from virtax_run import VX


class AuditReliabilityTests(unittest.TestCase):
    def test_corrupt_or_missing_metadata_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d); p=s.root/'job-123456abcdef'; p.mkdir()
            for content in (None,'{','null','{}'):
                if content is not None: (p/'job.json').write_text(content)
                with self.assertRaises(StoreDataError): s.status(p.name)
                with self.assertRaises(StoreDataError): s.start(Experiment('net_test'))
            self.assertEqual(list(s.root.glob('job-*')),[p])

    def test_api_health_and_corrupt_metadata_status(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d); p=s.root/'job-123456abcdef'; p.mkdir(); (p/'job.json').write_text('{')
            token='t'*32; server=ThreadingHTTPServer(('127.0.0.1',0),handler(s,token,'net_test'))
            t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
            def request(path): return urlopen(Request(f'http://127.0.0.1:{server.server_port}'+path,headers={'Authorization':'Bearer '+token}),timeout=3)
            try:
                with request('/api/health') as r: self.assertEqual(json.load(r)['version'],PLATFORM_VERSION)
                for path,status in (('/api/jobs/'+p.name,500),('/api/jobs',500),('/api/jobs/job-000000000000',404)):
                    with self.assertRaises(HTTPError) as exc: request(path)
                    self.assertEqual(exc.exception.code,status); exc.exception.close()
            finally: server.shutdown(); server.server_close(); t.join()

    def test_token_file_not_stdout(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d); token='x'*43; output=io.StringIO()
            def inspect():
                files=list(s.root.glob('api-token-*.txt')); self.assertEqual(len(files),1)
                self.assertEqual(files[0].stat().st_mode&0o777,0o600)
                self.assertEqual(files[0].read_text().strip(),token)
            with contextlib.redirect_stdout(output), patch('platform_api.secrets.token_urlsafe',return_value=token), patch('platform_api.ThreadingHTTPServer') as server:
                server.return_value.serve_forever.side_effect=inspect; serve(s,'net_test',0)
                server.return_value.serve_forever.side_effect=lambda: self.assertFalse(list(s.root.glob('api-token-*.txt')))
                serve(s,'net_test',0,token)
            self.assertNotIn(token,output.getvalue()); self.assertFalse(list(s.root.glob('api-token-*.txt')))

    def test_journal_survives_worker_crash_at_create_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            script='''from pathlib import Path
import os, sys
from virtax_run import VX
vx=VX('net_test',Path(sys.argv[1]))
vx.cmd=lambda *args: os._exit(23)
vx.create('disks','dsk',('disk','from-image'),'owned-name')
'''
            result=subprocess.run([sys.executable,'-c',script,d],cwd=ROOT,timeout=10)
            self.assertEqual(result.returncode,23)
            p=Path(d)/'resources.json'; row=read(p)
            self.assertEqual(row['pending'],{'kind':'disks','name':'owned-name'})
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            self.assertFalse(list(Path(d).glob('*.tmp')))

    def test_timeout_retains_pending_and_cleanup_failure_retains_id(self):
        with tempfile.TemporaryDirectory() as d:
            vx=VX('net_test',d)
            with patch('virtax_run.subprocess.run',side_effect=subprocess.TimeoutExpired('vx',1)):
                with self.assertRaisesRegex(RuntimeError,'timed out'): vx.create('disks','dsk',('disk','from-image'),'owned-name')
            self.assertEqual(read(Path(d)/'resources.json')['pending']['name'],'owned-name')
            vx.resources['disks']['dsk_test']={'name':'owned-name'}; vx.remove={'disk':'remove'}
            with patch.object(vx,'cmd',side_effect=RuntimeError('mock failure')): self.assertTrue(vx.cleanup())
            self.assertIn('dsk_test',read(Path(d)/'resources.json')['resources']['disks'])

    def test_worker_error_includes_stderr_without_replacing_state(self):
        with tempfile.TemporaryDirectory() as d:
            p=LocalProvider(d); m=p.start(42,5,42); before=p.read(m)
            with patch('providers.subprocess.run',side_effect=subprocess.CalledProcessError(3,'worker',stderr='diagnostic')):
                with self.assertRaisesRegex(RuntimeError,'diagnostic'): p.advance(m,{},10,42)
            self.assertEqual(p.read(m),before)
