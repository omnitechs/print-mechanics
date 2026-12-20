"""API boundary checks. Not automatically invoked by the local workbench."""
from pathlib import Path
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import tempfile
import threading
import unittest
from server import Handler, TOKEN
from engine import acquire_worker


class LocalBoundaryTests(unittest.TestCase):
    def setUp(self):
        root=Path(tempfile.gettempdir())
        root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.server.storage=Path(self.temp.name)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=5)
        self.temp.cleanup()

    def request(self,path,headers=None):
        c=HTTPConnection('127.0.0.1',self.server.server_port)
        c.request('GET',path,headers=headers or {})
        r=c.getresponse();status=r.status;body=r.read();c.close()
        return status,body

    def test_api_requires_session_token(self):
        self.assertEqual(self.request('/api/jobs')[0],403)
        status,body=self.request('/api/jobs',{'X-Engineering-Token':TOKEN})
        self.assertEqual(status,200);self.assertEqual(json.loads(body),[])

    def test_cross_origin_and_rebinding_are_rejected(self):
        self.assertEqual(self.request('/api/session',{'Origin':'https://example.com'})[0],403)
        self.assertEqual(self.request('/api/session',{'Host':'example.com'})[0],403)

    def test_navigation_does_not_grant_cross_site_api_access(self):
        self.assertEqual(self.request('/',{'Sec-Fetch-Mode':'navigate','Sec-Fetch-Site':'cross-site'})[0],200)
        self.assertEqual(self.request('/api/session',{'Sec-Fetch-Site':'cross-site'})[0],403)

    def test_invalid_job_identifier_rejected(self):
        self.assertEqual(self.request('/api/jobs/not-a-uuid/report.json',{'X-Engineering-Token':TOKEN})[0],400)

    def test_worker_lock_excludes_concurrent_solver(self):
        lock=acquire_worker(self.server.storage)
        try:
            with self.assertRaises(ValueError):
                acquire_worker(self.server.storage)
        finally:
            lock.close()
        acquire_worker(self.server.storage).close()


if __name__=='__main__':
    unittest.main()
