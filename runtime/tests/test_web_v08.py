import json, threading, tempfile, unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from platform_api import handler
from platform_runtime import Store, ROOT, write

class WebTests(unittest.TestCase):
    def test_embedded_reports_match_source(self):
        html=(ROOT.parent/'web/index.html').read_text()
        raw=html.split('<script id="evidence-data" type="application/json">',1)[1].split('</script>',1)[0]
        reports=json.loads(raw)['sources']
        self.assertEqual(len(reports),8)
        for name,report in reports.items(): self.assertEqual(report,json.loads((ROOT.parent/'evidence'/name.removeprefix('evidence-')).read_text()))
        self.assertEqual(sum(len(r['runs']) for n,r in reports.items() if n.startswith('evidence-v0.6/')),9)
    def test_ui_http_and_protected_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d); jid='job-123456abcdef'; p=s.root/jid; p.mkdir()
            write(p/'job.json',dict(id=jid,status='completed'))
            r=p/'engine'/'run-test'; r.mkdir(parents=True)
            report=json.loads((ROOT.parent/'evidence/v0.7/boxd-platform.json').read_text()); write(r/'report.json',report)
            server=ThreadingHTTPServer(('127.0.0.1',0),handler(s,'test-secret','net_test')); t=threading.Thread(target=server.serve_forever,daemon=True);t.start();base='http://127.0.0.1:'+str(server.server_port)
            try:
                with urlopen(base+'/',timeout=3) as response:
                    self.assertIn('text/html',response.headers['Content-Type']); self.assertIn(b'Living lineage',response.read());self.assertIn("connect-src 'self'",response.headers['Content-Security-Policy'])
                with self.assertRaises(HTTPError) as e: urlopen(base+'/api/jobs',timeout=3)
                self.assertEqual(e.exception.code,401)
                with urlopen(Request(base+'/api/jobs/'+jid+'/events',headers={'Authorization':'Bearer test-secret'}),timeout=3) as response:
                    data=response.read().decode(); snapshot=json.loads(next(x[6:] for x in data.splitlines() if x.startswith('data: ')));self.assertEqual(snapshot['report'],report)
            finally: server.shutdown();server.server_close();t.join()
