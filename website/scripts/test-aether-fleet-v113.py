import importlib.util
import json
import tempfile
import threading
import time
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from http.server import HTTPServer

spec = importlib.util.spec_from_file_location("fleet_v113", Path(__file__).with_name("aether-fleet-v113.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
v, m = g.v, g.m


def assignment(device="one", revision=0, **kw):
    return {"deviceId":device,"expectedRevision":revision,"customer":"Hotel A","site":"Liverpool","displayName":"Reception",**kw}


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)/"db.sqlite"
        self.r = g.Registry(self.path)
        self.r.initialize(m.new_token())
        for dev in ("one","two"):
            self.r.enroll(dev,m.new_token())
    def tearDown(self):
        self.r.close()
        self.tmp.cleanup()
    def test_unassigned(self):
        self.assertEqual(self.r.metadata("one"),{"customer":"","site":"","displayName":"","revision":0})
        self.assertEqual(len(self.r.fleet(time.time())),2)
    def test_independent_metadata(self):
        self.r.assign(assignment())
        self.r.assign(assignment("two", customer="Hotel B"))
        self.assertEqual(self.r.metadata("one")["customer"],"Hotel A")
        self.assertEqual(self.r.metadata("two")["customer"],"Hotel B")
        self.assertEqual(self.r.status("one")["desiredRevision"],0)
    def test_conflict_and_noop(self):
        self.r.assign(assignment())
        self.assertEqual(self.r.assign(assignment(revision=1))["revision"],1)
        with self.assertRaises(v.Conflict): self.r.assign(assignment(displayName="Other"))
        self.assertEqual(self.r.metadata("one")["displayName"],"Reception")
    def test_invalid(self):
        for req in [assignment(customer=""),assignment(displayName="x"*81),assignment(site="x\n"),assignment(extra=True),assignment(device="unknown"),assignment(revision=True)]:
            with self.subTest(req=req):
                with self.assertRaises((ValueError,KeyError)): self.r.assign(req)
        self.assertEqual(self.r.metadata("one")["revision"],0)
    def test_clear(self):
        self.r.assign(assignment())
        self.r.assign(assignment(revision=1,customer="",site="",displayName=""))
        self.assertEqual(self.r.metadata("one")["revision"],2)
    def test_persistence(self):
        self.r.assign(assignment())
        self.r.close()
        self.r=g.Registry(self.path)
        self.assertEqual(self.r.metadata("one")["site"],"Liverpool")
    def test_config_and_rollback_isolation(self):
        for dev in ("one","two"):
            self.r.publish(dev,0,v.default_config())
            self.r.assign(assignment(dev))
        self.r.publish("one",1,{**v.default_config(),"environment":"hilbre-island"})
        self.r.publish("one",2,rollback=True)
        self.assertEqual(self.r.status("one")["desiredRevision"],3)
        self.assertEqual(self.r.status("two")["desiredRevision"],1)
        self.assertEqual(self.r.metadata("one")["revision"],1)
        self.assertEqual(self.r.desired("one")["config"],v.default_config())
    def test_upgrade_preserves_v112(self):
        self.r.close()
        old=g.f.Registry(self.path)
        try: old.publish("one",0,v.default_config())
        finally: old.close()
        self.r=g.Registry(self.path)
        self.assertEqual(self.r.status("one")["desiredRevision"],1)


class NetworkTests(unittest.TestCase):
    def test_reject_post_consumes_bounded_body(self):
        from email.message import Message
        from io import BytesIO
        from types import SimpleNamespace

        for size, transfer, expected in ((4, None, 4), (4097, None, 0), (4, "chunked", 0)):
            headers = Message()
            headers["Content-Length"] = str(size)
            if transfer:
                headers["Transfer-Encoding"] = transfer
            stream = BytesIO(b"test")
            handler = SimpleNamespace(headers=headers, rfile=stream,
                                      reply=lambda status, data: (status, data))
            self.assertEqual(g.Receiver.reject_post(handler, 403, "local-origin-required"),
                             (403, {"error": "local-origin-required"}))
            self.assertEqual(stream.tell(), expected)

    def test_metadata_http(self):
        with tempfile.TemporaryDirectory() as t:
            admin,device=m.new_token(),m.new_token()
            ready=threading.Event();info={}
            def run():
                r=g.Registry(Path(t)/"db.sqlite")
                try:
                    r.initialize(admin);r.enroll("one",device)
                    with HTTPServer(("127.0.0.1",0),g.Receiver) as server:
                        server.registry=r; info["server"]=server; ready.set();server.serve_forever()
                finally:r.close()
            th=threading.Thread(target=run,daemon=True);th.start()
            self.assertTrue(ready.wait(5));srv=info["server"];base=f"http://127.0.0.1:{srv.server_port}"
            def call(path,token,body=None,origin=base):
                headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"}
                if origin is not None:headers["Origin"]=origin
                req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
                try:
                    with urllib.request.urlopen(req,timeout=5) as r:return r.status,json.load(r)
                except urllib.error.HTTPError as e:
                    with e:return e.code,json.load(e)
            try:
                with urllib.request.urlopen(base+"/",timeout=5) as r:
                    self.assertIn(b"V1.13",r.read());self.assertIn("sha256-",r.headers["Content-Security-Policy"])
                self.assertEqual(call("/v113/fleet",device)[0],401)
                self.assertEqual(call("/v113/metadata",device,assignment())[0],401)
                self.assertEqual(call("/v113/metadata",admin,assignment(),origin="https://example.org")[0],403)
                self.assertEqual(call("/v113/metadata",admin,assignment(),origin=None)[0],403)
                self.assertEqual(call("/v113/metadata",admin,assignment())[0],200)
                self.assertEqual(call("/v113/metadata",admin,assignment())[0],409)
                self.assertEqual(call("/v113/fleet",admin)[1]["devices"][0]["metadata"]["displayName"],"Reception")
                self.assertEqual(call("/v112/fleet",admin)[0],200)
                self.assertEqual(v.call(base,admin,"publish",{"deviceId":"one","expectedRevision":0,"config":v.default_config()},True)[0],200)
            finally:srv.shutdown();th.join(5)

if __name__=="__main__": unittest.main(verbosity=2)
